"""Online backup and offline recovery against real SQLite databases."""

from __future__ import annotations

import errno
import hashlib
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

from naumen_cache.maintenance import MaintenanceError, create_backup, restore_backup
from naumen_cache.security import LeaseBusy, database_lease
from naumen_cache.source import MockSource, Record
from naumen_cache.storage import Storage
from naumen_cache.sync import SyncEngine

_ENTITY = "requests"
_FIRST = "2026-01-02T00:00:00Z"
_SECOND = "2026-01-03T00:00:00Z"


@pytest.fixture
def database(tmp_path: Path) -> Storage:
    store = Storage(tmp_path / "cache.sqlite3")
    store.initialize()
    initial = Record("request-1", _FIRST, {"title": "first"})
    SyncEngine(store, MockSource({_ENTITY: [initial]})).run(_ENTITY, "full")
    return store


def _change_title(database: Storage) -> None:
    change = Record("request-1", _SECOND, {"title": "changed"})
    SyncEngine(database, MockSource({_ENTITY: [change]})).run(_ENTITY, "incremental")


def _title(database: Storage) -> str:
    row = database.get_object(_ENTITY, "request-1")
    assert row is not None
    return row["payload"]["title"]


def test_online_backup_sees_committed_wal_and_restore_preserves_previous(
    database: Storage, tmp_path: Path
) -> None:
    backup = tmp_path / "backups" / "snapshot.sqlite3"
    result = create_backup(database, backup)
    manifest = Path(result["manifest"])
    assert manifest.read_text(encoding="ascii").strip() == result["sha256"]
    assert not Path(f"{backup}-wal").exists()
    assert not Path(f"{backup}-shm").exists()

    with closing(sqlite3.connect(database.path)) as reader:
        reader.execute("BEGIN")
        reader.execute("SELECT COUNT(*) FROM objects").fetchone()
        _change_title(database)
        assert _title(database) == "changed"
        assert Path(f"{database.path}-wal").stat().st_size > 0
        second = tmp_path / "backups" / "later.sqlite3"
        create_backup(database, second)
        assert _title(Storage(second)) == "changed"

    restored = restore_backup(database.path, backup)
    assert Path(restored["database"]) == database.path
    assert restored["sha256"] == result["sha256"]
    assert _title(Storage(database.path)) == "first"
    assert _title(Storage(Path(restored["previous"]))) == "changed"


def test_restore_refuses_active_server_lease(database: Storage, tmp_path: Path) -> None:
    backup = tmp_path / "snapshot.sqlite3"
    create_backup(database, backup)
    with database_lease(database.path), pytest.raises(LeaseBusy):
        restore_backup(database.path, backup)
    assert _title(database) == "first"
    assert not list(tmp_path.glob("*.pre-restore-*"))


def test_corrupt_backup_does_not_change_live_database(database: Storage, tmp_path: Path) -> None:
    backup = tmp_path / "snapshot.sqlite3"
    create_backup(database, backup)
    backup.write_bytes(b"corrupt")
    with pytest.raises(MaintenanceError, match="checksum does not match"):
        restore_backup(database.path, backup)
    assert _title(database) == "first"
    assert not list(tmp_path.glob("*.pre-restore-*"))


def test_matching_digest_does_not_make_wrong_sqlite_schema_restorable(
    database: Storage, tmp_path: Path
) -> None:
    wrong = tmp_path / "wrong.sqlite3"
    with closing(sqlite3.connect(wrong)) as connection:
        connection.execute("CREATE TABLE unrelated (id INTEGER PRIMARY KEY)")
    checksum = hashlib.sha256(wrong.read_bytes()).hexdigest()
    Path(f"{wrong}.sha256").write_text(checksum, encoding="ascii")
    with pytest.raises(MaintenanceError, match="Could not restore"):
        restore_backup(database.path, wrong)
    assert _title(database) == "first"


def test_missing_or_invalid_checksum_aborts_before_restore(
    database: Storage, tmp_path: Path
) -> None:
    backup = tmp_path / "snapshot.sqlite3"
    create_backup(database, backup)
    manifest = Path(f"{backup}.sha256")
    manifest.unlink()
    with pytest.raises(MaintenanceError, match="checksum file is missing"):
        restore_backup(database.path, backup)
    manifest.write_text("arbitrary", encoding="ascii")
    with pytest.raises(MaintenanceError, match="checksum file has an invalid format"):
        restore_backup(database.path, backup)
    assert _title(database) == "first"


def test_backup_never_overwrites_or_publishes_partial_data(
    database: Storage, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backup = tmp_path / "snapshot.sqlite3"
    create_backup(database, backup)
    original_image = backup.read_bytes()
    with pytest.raises(MaintenanceError, match="destination already exists"):
        create_backup(database, backup)
    assert backup.read_bytes() == original_image

    def disk_full(staging: Path) -> None:
        staging.write_bytes(b"incomplete")
        raise OSError(errno.ENOSPC, "simulated full volume")

    monkeypatch.setattr(database, "backup_to", disk_full)
    second = tmp_path / "second.sqlite3"
    with pytest.raises(MaintenanceError, match="Could not create"):
        create_backup(database, second)
    assert not second.exists()
    assert not Path(f"{second}.sha256").exists()
    assert not list(tmp_path.glob(".backup-*"))


def _abandon_wal(db_path: Path) -> Path:
    command = (
        "import os, sqlite3, sys\n"
        "db = sqlite3.connect(sys.argv[1]); db.execute('PRAGMA journal_mode=WAL')\n"
        "db.execute('PRAGMA wal_autocheckpoint=0'); db.execute('PRAGMA user_version=11')\n"
        "db.commit(); os._exit(0)"
    )
    subprocess.run([sys.executable, "-c", command, str(db_path)], check=True, timeout=5)
    wal = Path(f"{db_path}-wal")
    assert wal.stat().st_size > 32
    return wal


def test_restore_copies_old_database_after_recovering_abandoned_wal(
    database: Storage, tmp_path: Path
) -> None:
    backup = tmp_path / "snapshot.sqlite3"
    create_backup(database, backup)
    _abandon_wal(database.path)
    restored = restore_backup(database.path, backup)
    assert not Path(f"{database.path}-wal").exists()
    assert not Path(f"{database.path}-shm").exists()
    with closing(sqlite3.connect(restored["previous"])) as preserved:
        assert preserved.execute("PRAGMA user_version").fetchone() == (11,)
    assert _title(Storage(database.path)) == "first"


def test_restore_over_corrupt_database_preserves_its_bytes(
    database: Storage, tmp_path: Path
) -> None:
    backup = tmp_path / "snapshot.sqlite3"
    create_backup(database, backup)
    database.path.write_bytes(b"damaged database")
    result = restore_backup(database.path, backup)
    assert Path(result["previous"]).read_bytes() == b"damaged database"
    assert _title(Storage(database.path)) == "first"


def test_restore_never_discards_unrecoverable_nonempty_wal(
    database: Storage, tmp_path: Path
) -> None:
    backup = tmp_path / "snapshot.sqlite3"
    create_backup(database, backup)
    database.path.write_bytes(b"damaged database")
    wal = Path(f"{database.path}-wal")
    wal.write_bytes(b"uncheckpointed data")
    with pytest.raises(MaintenanceError, match="Could not checkpoint"):
        restore_backup(database.path, backup)
    assert database.path.read_bytes() == b"damaged database"
    assert wal.read_bytes() == b"uncheckpointed data"


def test_backup_removes_published_image_if_manifest_cannot_be_published(
    database: Storage, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backup = tmp_path / "snapshot.sqlite3"
    manifest = Path(f"{backup}.sha256")
    replace = os.replace

    def fail_manifest(source: str | Path, destination: str | Path) -> None:
        if destination == manifest:
            raise OSError(errno.ENOSPC, "simulated publication failure")
        replace(source, destination)

    monkeypatch.setattr(os, "replace", fail_manifest)
    with pytest.raises(MaintenanceError, match="Could not create"):
        create_backup(database, backup)
    assert not backup.exists()
    assert not manifest.exists()


def test_restore_refuses_database_with_unattached_wal(database: Storage, tmp_path: Path) -> None:
    backup = tmp_path / "snapshot.sqlite3"
    create_backup(database, backup)
    target = tmp_path / "missing.sqlite3"
    orphaned_wal = Path(f"{target}-wal")
    orphaned_wal.write_bytes(b"orphaned journal data")
    with pytest.raises(MaintenanceError, match="is missing and has SQLite sidecars"):
        restore_backup(target, backup)
    assert orphaned_wal.read_bytes() == b"orphaned journal data"
    assert not target.exists()


def test_restore_keeps_damaged_wal_bytes_even_if_sqlite_discards_them(
    database: Storage, tmp_path: Path
) -> None:
    backup = tmp_path / "snapshot.sqlite3"
    create_backup(database, backup)
    wal = _abandon_wal(database.path)
    damaged = b"\0" + wal.read_bytes()[1:]
    wal.write_bytes(damaged)
    original_main = database.path.read_bytes()

    restored = restore_backup(database.path, backup)
    preserved = Path(restored["previous"])
    assert preserved.read_bytes() == original_main
    assert Path(f"{preserved}-wal").read_bytes() == damaged
    assert _title(Storage(database.path)) == "first"
