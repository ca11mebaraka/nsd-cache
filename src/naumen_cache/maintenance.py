"""Consistent online backups and guarded offline restores."""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from .security import database_lease
from .storage import Storage, StorageError, validate_database_schema

_CHECKSUM_FORMAT = re.compile(rb"[0-9a-f]{64}\n?")
_SIDECAR_SUFFIXES = ("-wal", "-shm", "-journal")
_SQLITE_HEADER = b"SQLite format 3\x00"


class MaintenanceError(RuntimeError):
    """The backup or restore could not be completed."""


def _checksum_path(path: Path) -> Path:
    return path.with_name(f"{path.name}.sha256")


def _checksum(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _read_checksum(path: Path) -> str:
    try:
        with _checksum_path(path).open("rb") as handle:
            value = handle.read(66)
    except FileNotFoundError as exc:
        raise MaintenanceError("Backup checksum file is missing") from exc
    if _CHECKSUM_FORMAT.fullmatch(value) is None:
        raise MaintenanceError("Backup checksum file has an invalid format")
    return value.rstrip(b"\n").decode("ascii")


def _verify_database(path: Path) -> None:
    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro&immutable=1", uri=True)) as connection:
        connection.execute("PRAGMA trusted_schema = OFF")
        validate_database_schema(connection)
        for (result,) in connection.execute("PRAGMA integrity_check"):
            if result != "ok":
                raise MaintenanceError("Backup failed SQLite integrity check")
        if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise MaintenanceError("Backup failed SQLite foreign key check")


def _flush_file(path: Path) -> None:
    with path.open("rb+") as handle:
        os.fsync(handle.fileno())


def _flush_directory(path: Path) -> None:
    if os.name != "nt":
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def _publish(source: Path, destination: Path) -> None:
    # Reserve the name independently of the platform's rename overwrite semantics.
    descriptor = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    try:
        os.replace(source, destination)
    except OSError:
        destination.unlink(missing_ok=True)
        raise


def _copy_durable(source: Path, destination: Path) -> None:
    descriptor = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(descriptor, "wb") as target, source.open("rb") as original:
        shutil.copyfileobj(original, target)
        target.flush()
        os.fsync(target.fileno())


def _sidecars(path: Path) -> tuple[Path, ...]:
    return tuple(
        sidecar
        for suffix in _SIDECAR_SUFFIXES
        if (sidecar := path.with_name(f"{path.name}{suffix}")).exists() or sidecar.is_symlink()
    )


def create_backup(storage: Storage, destination: Path) -> dict[str, str]:
    """Publish a verified, standalone SQLite image and then its SHA-256 manifest."""
    destination = destination.absolute()
    manifest = _checksum_path(destination)
    try:
        if destination.exists() or manifest.exists() or _sidecars(destination):
            raise MaintenanceError("Backup destination already exists")
        destination.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".backup-", dir=destination.parent) as temp:
            image = Path(temp) / "backup.sqlite3"
            storage.backup_to(image)
            _verify_database(image)
            if _sidecars(image):
                raise MaintenanceError("Backup must be a standalone SQLite image")
            image.chmod(0o600)
            _flush_file(image)
            checksum = _checksum(image)
            staged_manifest = Path(temp) / "backup.sha256"
            staged_manifest.write_text(f"{checksum}\n", encoding="ascii", newline="\n")
            staged_manifest.chmod(0o600)
            _flush_file(staged_manifest)
            _publish(image, destination)
            try:
                _publish(staged_manifest, manifest)
            except OSError:
                destination.unlink(missing_ok=True)
                raise
            _flush_directory(destination.parent)
    except (OSError, sqlite3.Error, StorageError) as exc:
        raise MaintenanceError("Could not create a verified SQLite backup") from exc
    return {"backup": str(destination), "manifest": str(manifest), "sha256": checksum}


def _clear_empty_journal_files(path: Path) -> bool:
    sidecars = _sidecars(path)
    transient_index = path.with_name(f"{path.name}-shm")
    for sidecar in sidecars:
        if sidecar.is_symlink() or not sidecar.is_file():
            return False
        if sidecar != transient_index and sidecar.stat().st_size != 0:
            return False
    for sidecar in sidecars:
        sidecar.unlink()
    return True


def _prepare_existing_database(path: Path) -> None:
    if not _sidecars(path):
        return
    if not path.is_file():
        raise MaintenanceError("Current database is missing and has SQLite sidecars")
    with path.open("rb") as current:
        valid_header = current.read(len(_SQLITE_HEADER)) == _SQLITE_HEADER
    if not valid_header:
        # SQLite can discard malformed journals even when it cannot read the database.
        if _clear_empty_journal_files(path):
            return
        raise MaintenanceError("Could not checkpoint the current database sidecars")
    try:
        with closing(sqlite3.connect(f"{path.as_uri()}?mode=rw", uri=True, timeout=1)) as conn:
            conn.execute("PRAGMA schema_version").fetchone()
            status, _, _ = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
            if status != 0:
                raise MaintenanceError("Current database is busy")
            (journal_mode,) = conn.execute("PRAGMA journal_mode=DELETE").fetchone()
            if journal_mode != "delete":
                raise MaintenanceError("Could not close the current database journal")
    except sqlite3.Error as exc:
        error_code = getattr(exc, "sqlite_errorcode", 0) & 0xFF
        # Empty WAL/rollback files and the WAL index contain no recoverable page data.
        if error_code in {
            sqlite3.SQLITE_NOTADB,
            sqlite3.SQLITE_CORRUPT,
        } and _clear_empty_journal_files(path):
            return
        raise MaintenanceError("Could not checkpoint the current database sidecars") from exc
    if _sidecars(path):
        raise MaintenanceError("Current SQLite sidecars could not be safely closed")


def _preserve_previous(database: Path, workdir: Path) -> Path | None:
    if not database.exists():
        return None
    if not database.is_file():
        raise MaintenanceError("Current database path is not a file")

    stage = workdir / "preserved"
    stage.mkdir(mode=0o700)
    _copy_durable(database, stage / database.name)
    for sidecar in _sidecars(database):
        if sidecar.is_symlink() or not sidecar.is_file():
            raise MaintenanceError("Current SQLite sidecar must be a regular file")
        if not sidecar.name.endswith("-shm"):
            # The WAL index is transient; WAL and rollback journals can contain page data.
            _copy_durable(sidecar, stage / sidecar.name)
    _flush_directory(stage)

    preserved = database.with_name(f"{database.stem}.pre-restore-{uuid4().hex}")
    os.replace(stage, preserved)
    _flush_directory(database.parent)
    return preserved / database.name


def restore_backup(db_path: Path, backup: Path) -> dict[str, str]:
    """Verify a copy, preserve current data and install it while holding the database lease."""
    database = db_path.resolve()
    backup = backup.resolve()
    if database == backup:
        raise MaintenanceError("Backup and database paths must be different")
    try:
        with (
            database_lease(db_path),
            tempfile.TemporaryDirectory(prefix=".restore-", dir=database.parent) as temp,
        ):
            image = Path(temp) / "restored.sqlite3"
            expected = _read_checksum(backup)
            _copy_durable(backup, image)
            if not hmac.compare_digest(_checksum(image), expected):
                raise MaintenanceError("Backup checksum does not match the SQLite image")
            _verify_database(image)
            # Opening the current database may let SQLite discard an unreadable journal.
            previous = _preserve_previous(database, Path(temp))
            _prepare_existing_database(database)
            os.replace(image, database)
            _flush_directory(database.parent)
    except (OSError, sqlite3.Error, StorageError) as exc:
        raise MaintenanceError("Could not restore the verified SQLite backup") from exc
    return {
        "database": str(database),
        "previous": str(previous) if previous is not None else "",
        "sha256": expected,
    }
