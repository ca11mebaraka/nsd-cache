"""Synchronization invariants checked across transaction and source failure boundaries."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

import pytest

from naumen_cache.source import (
    Capabilities,
    MockSource,
    Page,
    Record,
    SourceError,
    normalize_timestamp,
)
from naumen_cache.storage import Storage, StorageError
from naumen_cache.sync import SyncBusyError, SyncEngine, SyncError, SyncStateError

ENTITY = "requests"
START = "2026-01-02T00:00:00Z"
NEXT = "2026-01-03T00:00:00Z"
END = "2026-01-04T00:00:00Z"


class AbruptExit(BaseException):
    """Simulated process exit with no exception handling in the engine."""


class UnavailableOnSecondPage(MockSource):
    def page(
        self,
        entity: str,
        *,
        since: str | None,
        until: str,
        token: str | None,
        limit: int,
    ) -> Page:
        if token is not None:
            raise SourceError("synthetic transport outage")
        return super().page(entity, since=since, until=until, token=token, limit=limit)


class PartialSource(MockSource):
    capabilities = Capabilities(incremental=True, authoritative_full=False)


class PausedSource(MockSource):
    entered: Event
    released: Event

    def page(
        self,
        entity: str,
        *,
        since: str | None,
        until: str,
        token: str | None,
        limit: int,
    ) -> Page:
        self.entered.set()
        if not self.released.wait(timeout=5):
            raise TimeoutError("test failed to release sync thread")
        return super().page(entity, since=since, until=until, token=token, limit=limit)


def row(
    identifier: str, updated_at: str = START, *, title: str | None = None, deleted: bool = False
) -> Record:
    return Record(identifier, updated_at, {"title": title or identifier}, deleted)


@pytest.fixture
def storage(tmp_path: Path) -> Storage:
    store = Storage(tmp_path / "cache.sqlite3")
    store.initialize()
    return store


def stored_ids(storage: Storage) -> set[str]:
    return {item["id"] for item in storage.list_objects(ENTITY)}


def test_inclusive_lower_bound_and_same_timestamp_page_boundary(storage: Storage) -> None:
    initial = [row("a"), row("b")]
    SyncEngine(storage, MockSource({ENTITY: initial}), page_size=1).run(ENTITY, "full")
    assert stored_ids(storage) == {"a", "b"}
    new_history = [
        *initial,
        row("same-timestamp"),
        row("a", NEXT, title="new title"),
        row("b", NEXT, deleted=True),
        row("c", NEXT),
    ]
    engine = SyncEngine(storage, MockSource({ENTITY: new_history}), page_size=1)
    first = engine.run(ENTITY, "incremental")
    second = engine.run(ENTITY, "incremental")
    assert first["status"] == second["status"] == "completed"
    assert first["since"] == normalize_timestamp(START)
    assert stored_ids(storage) == {"a", "same-timestamp", "c"}
    result = storage.get_object(ENTITY, "a")
    assert result is not None
    assert result["payload"] == {"title": "new title"}
    assert result["projection"]["title"] == "new title"
    removed = {
        item["id"] for item in storage.list_objects(ENTITY, include_deleted=True) if item["deleted"]
    }
    assert removed == {"b"}
    assert storage.status()["entities"][0]["watermark"] == normalize_timestamp(NEXT)


def test_mid_batch_fault_rolls_back_data_and_checkpoint(
    storage: Storage, monkeypatch: pytest.MonkeyPatch
) -> None:
    history = [row("a"), row("b")]
    source = MockSource({ENTITY: history})
    apply_record = storage._apply_record

    def apply_then_abort(connection: sqlite3.Connection, entity: str, record: Record) -> None:
        apply_record(connection, entity, record)
        if record.id == "b":
            raise AbruptExit

    with monkeypatch.context() as fault:
        fault.setattr(storage, "_apply_record", apply_then_abort)
        with pytest.raises(AbruptExit):
            SyncEngine(storage, source).run(ENTITY, "full")
    interrupted = storage.list_runs()[0]
    assert interrupted["pages"] == 0
    assert interrupted["page_token"] is None
    assert storage.list_objects(ENTITY, include_deleted=True) == []
    completed = SyncEngine(storage, source).run(ENTITY, "full")
    assert completed["id"] == interrupted["id"]
    assert stored_ids(storage) == {"a", "b"}


def test_restart_after_commit_resumes_from_persisted_cursor(
    storage: Storage, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = MockSource({ENTITY: [row("a"), row("b", NEXT)]})
    apply_page = storage.apply_page

    def commit_then_abort(*args: object, **kwargs: object) -> None:
        apply_page(*args, **kwargs)
        raise AbruptExit

    with monkeypatch.context() as fault:
        fault.setattr(storage, "apply_page", commit_then_abort)
        with pytest.raises(AbruptExit):
            SyncEngine(storage, source, page_size=1).run(ENTITY, "full")
    interrupted = storage.list_runs()[0]
    assert interrupted["pages"] == 1
    assert interrupted["page_token"]
    assert stored_ids(storage) == {"a"}

    completed = SyncEngine(storage, source, page_size=1).run(ENTITY, "full")
    assert completed["id"] == interrupted["id"]
    assert completed["pages"] == 2
    assert completed["records"] == 2
    assert stored_ids(storage) == {"a", "b"}


def test_missing_deletions_wait_for_authoritative_final_page(storage: Storage) -> None:
    old = [row("seen"), row("missing")]
    SyncEngine(storage, MockSource({ENTITY: old})).run(ENTITY, "full")
    history = [row("seen"), row("added", NEXT)]

    partial = PartialSource({ENTITY: history})
    SyncEngine(storage, partial, page_size=1).run(ENTITY, "full")
    assert stored_ids(storage) == {"seen", "missing", "added"}

    failing = UnavailableOnSecondPage({ENTITY: history}, as_of=END)
    with pytest.raises((SyncError, SourceError)):
        SyncEngine(storage, failing, page_size=1).run(ENTITY, "full")
    assert storage.status()["entities"][0]["watermark"] == normalize_timestamp(NEXT)
    assert stored_ids(storage) == {"seen", "missing", "added"}

    working = MockSource({ENTITY: history}, as_of=END)
    SyncEngine(storage, working, page_size=1).run(ENTITY, "full")
    assert stored_ids(storage) == {"seen", "added"}
    assert storage.status()["entities"][0]["watermark"] == normalize_timestamp(END)


def test_stale_record_still_marks_the_id_seen(storage: Storage) -> None:
    initial = MockSource({ENTITY: [row("a", NEXT), row("b")]})
    SyncEngine(storage, initial).run(ENTITY, "full")

    stale = MockSource({ENTITY: [row("a", START, title="stale")]}, as_of=END)
    SyncEngine(storage, stale).run(ENTITY, "full")
    assert stored_ids(storage) == {"a"}
    stored = storage.get_object(ENTITY, "a")
    assert stored is not None
    assert stored["updated_at"] == normalize_timestamp(NEXT)
    assert stored["payload"] == {"title": "a"}


def test_lost_snapshot_requires_explicit_restart(storage: Storage) -> None:
    failing = UnavailableOnSecondPage({ENTITY: [row("a"), row("b", NEXT)]})
    with pytest.raises((SyncError, SourceError)):
        SyncEngine(storage, failing, page_size=1).run(ENTITY, "full")
    interrupted = storage.list_runs()[0]
    assert interrupted["page_token"]

    changed = MockSource({ENTITY: [row("a"), row("replacement", NEXT)]})
    engine = SyncEngine(storage, changed, page_size=1)
    with pytest.raises((SyncError, SourceError)):
        engine.run(ENTITY, "full")
    assert stored_ids(storage) == {"a"}
    original = MockSource({ENTITY: [row("a"), row("b", NEXT)]})
    with pytest.raises(SyncStateError, match="Restart this entity"):
        SyncEngine(storage, original, page_size=1).run(ENTITY, "full")
    completed = engine.run(ENTITY, "full", restart=True)
    assert completed["id"] != interrupted["id"]
    assert stored_ids(storage) == {"a", "replacement"}


def test_incompatible_source_identity_is_rejected(storage: Storage) -> None:
    SyncEngine(storage, MockSource({ENTITY: [row("a")]})).run(ENTITY, "full")
    alternate = MockSource({ENTITY: [row("b", NEXT)]}, identity="different-dataset")
    with pytest.raises((SyncError, StorageError)):
        SyncEngine(storage, alternate).run(ENTITY, "full")
    assert stored_ids(storage) == {"a"}


def test_concurrent_reader_and_second_sync(storage: Storage) -> None:
    source = PausedSource({ENTITY: [row("a")]})
    source.entered = Event()
    source.released = Event()
    engine = SyncEngine(storage, source)
    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(engine.run, ENTITY, "full")
        try:
            assert source.entered.wait(timeout=5)
            assert storage.status()["journal_mode"].lower() == "wal"
            assert stored_ids(storage) == set()
            with pytest.raises(SyncBusyError):
                engine.run(ENTITY, "full")
        finally:
            source.released.set()
        assert running.result(timeout=5)["status"] == "completed"


def test_rejects_incremental_without_baseline_and_regressed_watermark(storage: Storage) -> None:
    current = MockSource({ENTITY: [row("a", NEXT)]})
    with pytest.raises(SyncStateError):
        SyncEngine(storage, current).run(ENTITY, "incremental")
    SyncEngine(storage, current).run(ENTITY, "full")

    regressed = MockSource({ENTITY: [row("b", START)]})
    with pytest.raises(SyncStateError):
        SyncEngine(storage, regressed).run(ENTITY, "incremental")
    assert stored_ids(storage) == {"a"}
    assert storage.status()["entities"][0]["watermark"] == normalize_timestamp(NEXT)


def test_real_sqlite_busy_keeps_checkpoint_resumable(tmp_path: Path) -> None:
    store = Storage(tmp_path / "cache.sqlite3", busy_timeout=0.01)
    store.initialize()
    source = MockSource({ENTITY: [row("a")]})
    engine = SyncEngine(store, source)
    holder = sqlite3.connect(store.path, isolation_level=None)
    try:
        holder.execute("BEGIN IMMEDIATE")
        with pytest.raises(SyncError, match="SQLite"):
            engine.run(ENTITY, "full")
        assert stored_ids(store) == set()
        assert store.list_runs() == []
    finally:
        holder.close()
    assert engine.run(ENTITY, "full")["status"] == "completed"
    assert stored_ids(store) == {"a"}


def test_disk_full_during_write_can_recover(
    storage: Storage, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = MockSource({ENTITY: [row("a"), row("b", NEXT)]})
    apply_record = storage._apply_record

    def write_until_full(connection: sqlite3.Connection, entity: str, record: Record) -> None:
        if record.id == "b":
            raise sqlite3.OperationalError("database or disk is full")
        apply_record(connection, entity, record)

    with monkeypatch.context() as fault:
        fault.setattr(storage, "_apply_record", write_until_full)
        with pytest.raises(SyncError, match="SQLite"):
            SyncEngine(storage, source).run(ENTITY, "full")
    saved = storage.list_runs()[0]
    assert saved["status"] == "failed"
    assert saved["pages"] == 0
    assert saved["error"] == "sqlite_error"
    assert stored_ids(storage) == set()
    assert SyncEngine(storage, source).run(ENTITY, "full")["id"] == saved["id"]
    assert stored_ids(storage) == {"a", "b"}


def test_same_version_conflict_cannot_overwrite_committed_object(storage: Storage) -> None:
    baseline = MockSource({ENTITY: [row("a")]})
    SyncEngine(storage, baseline).run(ENTITY, "full")
    conflicting = MockSource({ENTITY: [row("a", title="conflicting payload"), row("b", NEXT)]})
    with pytest.raises(SyncStateError, match="conflicting versions"):
        SyncEngine(storage, conflicting).run(ENTITY, "incremental")
    result = storage.get_object(ENTITY, "a")
    assert result is not None
    assert result["payload"] == {"title": "a"}
    assert stored_ids(storage) == {"a"}
    assert storage.status()["entities"][0]["watermark"] == normalize_timestamp(START)


@pytest.mark.parametrize("defect", ["long_page", "empty_token", "out_of_window", "repeated_token"])
def test_malformed_page_stops_without_partial_page_commit(storage: Storage, defect: str) -> None:
    class BrokenSource(MockSource):
        def page(
            self,
            entity: str,
            *,
            since: str | None,
            until: str,
            token: str | None,
            limit: int,
        ) -> Page:
            if defect == "long_page":
                return Page((row("a"), row("b")), None)
            if defect == "empty_token":
                return Page((row("a"),), "")
            if defect == "out_of_window":
                return Page((row("b", NEXT),), None)
            return Page((row("a" if token is None else "b"),), "same-token")

    source = BrokenSource({ENTITY: [row("a")]})
    with pytest.raises(SyncStateError):
        SyncEngine(storage, source, page_size=1).run(ENTITY, "full")
    assert storage.status()["entities"][0]["watermark"] is None
    assert stored_ids(storage) == ({"a"} if defect == "repeated_token" else set())


def test_initialization_rolls_back_partial_failed_migration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from naumen_cache import storage as storage_module

    store = Storage(tmp_path / "cache.sqlite3")
    schema = storage_module._SCHEMA
    with monkeypatch.context() as fault:
        fault.setattr(storage_module, "_SCHEMA", (*schema[:1], schema[0]))
        with pytest.raises(sqlite3.OperationalError):
            store.initialize()
    with sqlite3.connect(store.path) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 0
        assert list(connection.execute("SELECT name FROM sqlite_schema")) == []
    store.initialize()
    assert store.integrity_check() == ["ok"]


def test_foreign_database_is_rejected_without_overwrite(tmp_path: Path) -> None:
    store = Storage(tmp_path / "existing.sqlite3")
    with sqlite3.connect(store.path) as connection:
        connection.execute("CREATE TABLE unrelated (value TEXT)")
        connection.execute("INSERT INTO unrelated VALUES (?)", ("preserved",))
    with pytest.raises(StorageError, match="schema"):
        store.initialize()
    with sqlite3.connect(store.path) as connection:
        assert connection.execute("SELECT value FROM unrelated").fetchone() == ("preserved",)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("updated_at", "2026-01-02T00:00:00Z"),
        ("updated_at", "invalid"),
        ("id", "invalid\x00id"),
        ("payload", ["incorrect", "container"]),
    ],
)
def test_malformed_record_stops_before_writing(storage: Storage, field: str, value: object) -> None:
    class BrokenSource(MockSource):
        def page(
            self,
            entity: str,
            *,
            since: str | None,
            until: str,
            token: str | None,
            limit: int,
        ) -> Page:
            record = row("corrupted")
            object.__setattr__(record, field, value)
            return Page((record,), None)

    with pytest.raises(SyncStateError):
        SyncEngine(storage, BrokenSource({ENTITY: [row("valid")]})).run(ENTITY, "full")
    assert storage.list_objects(ENTITY, include_deleted=True) == []
    run = storage.list_runs()[0]
    assert run["status"] == "failed"
    assert run["pages"] == 0


def test_rejects_source_and_mode_mismatches_before_writing(storage: Storage) -> None:
    class FullOnlySource(MockSource):
        capabilities = Capabilities(incremental=False, authoritative_full=True)

    source = FullOnlySource({ENTITY: [row("a")]})
    engine = SyncEngine(storage, source)
    with pytest.raises(SyncStateError, match="entity"):
        engine.run("unconfigured", "full")
    with pytest.raises(SyncStateError, match="mode"):
        engine.run(ENTITY, "unsupported")
    with pytest.raises(SyncStateError, match="does not support"):
        engine.run(ENTITY, "incremental")
    with pytest.raises(ValueError, match="page size"):
        SyncEngine(storage, source, page_size=0)
    assert storage.list_runs() == []


def test_pending_run_requires_matching_mode(storage: Storage) -> None:
    failing = UnavailableOnSecondPage({ENTITY: [row("a"), row("b", NEXT)]})
    engine = SyncEngine(storage, failing, page_size=1)
    with pytest.raises(SyncError):
        engine.run(ENTITY, "full")
    interrupted = storage.list_runs()[0]
    with pytest.raises(SyncStateError, match="pending mode"):
        engine.run(ENTITY, "incremental")
    assert storage.list_runs()[0] == interrupted


def test_reconciliation_preserves_version_and_waits_to_restore_presence(storage: Storage) -> None:
    initial = MockSource({ENTITY: [row("a")]})
    SyncEngine(storage, initial).run(ENTITY, "full")
    missing = MockSource({ENTITY: []}, as_of=NEXT)
    SyncEngine(storage, missing).run(ENTITY, "full")
    tombstone = storage.get_object(ENTITY, "a")
    assert tombstone is not None
    assert tombstone["deleted"] is True
    assert tombstone["updated_at"] == normalize_timestamp(START)

    history = [row("a"), row("b", END)]
    unavailable = UnavailableOnSecondPage({ENTITY: history})
    with pytest.raises(SyncError):
        SyncEngine(storage, unavailable, page_size=1).run(ENTITY, "full")
    assert stored_ids(storage) == set()

    source = MockSource({ENTITY: history})
    resumed = SyncEngine(storage, source, page_size=2).run(ENTITY, "full")
    assert resumed["pages"] == 2
    assert stored_ids(storage) == {"a", "b"}
    restored = storage.get_object(ENTITY, "a")
    assert restored is not None
    assert restored["updated_at"] == normalize_timestamp(START)
    assert restored["deleted"] is False
