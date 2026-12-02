"""Transactional SQLite repositories and single-process write coordination."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from naumen_cache.source import Page, Record

APPLICATION_ID = 0x4E434348
SCHEMA_VERSION = 1

_SCHEMA = (
    """
    CREATE TABLE sync_state (
        entity TEXT PRIMARY KEY NOT NULL,
        source_identity TEXT NOT NULL,
        watermark TEXT,
        baseline INTEGER NOT NULL DEFAULT 0 CHECK (baseline IN (0, 1))
    ) STRICT
    """,
    """
    CREATE TABLE objects (
        entity TEXT NOT NULL REFERENCES sync_state(entity),
        id TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        source_deleted INTEGER NOT NULL CHECK (source_deleted IN (0, 1)),
        reconciled_at TEXT,
        deleted INTEGER GENERATED ALWAYS AS (source_deleted OR reconciled_at IS NOT NULL) STORED,
        payload_json TEXT NOT NULL,
        projection_json TEXT NOT NULL,
        PRIMARY KEY (entity, id)
    ) STRICT
    """,
    "CREATE INDEX objects_live ON objects(entity, deleted, id)",
    "CREATE INDEX objects_version ON objects(entity, updated_at)",
    """
    CREATE TABLE sync_runs (
        id INTEGER PRIMARY KEY,
        entity TEXT NOT NULL REFERENCES sync_state(entity),
        mode TEXT NOT NULL CHECK (mode IN ('full', 'incremental')),
        status TEXT NOT NULL CHECK (status IN ('running', 'failed', 'completed', 'abandoned')),
        since TEXT,
        until TEXT NOT NULL,
        page_token TEXT,
        page_size INTEGER NOT NULL CHECK (page_size BETWEEN 1 AND 1000),
        authoritative INTEGER NOT NULL CHECK (authoritative IN (0, 1)),
        pages INTEGER NOT NULL DEFAULT 0,
        records INTEGER NOT NULL DEFAULT 0,
        started_at TEXT NOT NULL,
        finished_at TEXT,
        error TEXT
    ) STRICT
    """,
    """
    CREATE UNIQUE INDEX sync_runs_pending ON sync_runs(entity)
    WHERE status IN ('running', 'failed')
    """,
    "CREATE INDEX sync_runs_watermark ON sync_runs(entity, until)",
    """
    CREATE TABLE full_seen (
        run_id INTEGER NOT NULL REFERENCES sync_runs(id) ON DELETE CASCADE,
        object_id TEXT NOT NULL,
        PRIMARY KEY (run_id, object_id)
    ) STRICT
    """,
    """
    CREATE TABLE sync_page_tokens (
        run_id INTEGER NOT NULL REFERENCES sync_runs(id) ON DELETE CASCADE,
        token TEXT NOT NULL,
        PRIMARY KEY (run_id, token)
    ) STRICT
    """,
)

_RUN_FIELDS = (
    "id, entity, mode, status, since, until, page_token, page_size, authoritative, "
    "pages, records, started_at, finished_at, error"
)
_OBJECT_FIELDS = "entity, id, updated_at, deleted, payload_json, projection_json"


class StorageError(RuntimeError):
    """Storage is missing, invalid or inconsistent with a requested operation."""


class RepeatedCursor(StorageError):
    """The opaque cursor would revisit a page already queued in this run."""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def validate_database_schema(connection: sqlite3.Connection) -> None:
    """Verify markers and DDL, including constraints and indexes used by the writer."""
    application_id = connection.execute("PRAGMA application_id").fetchone()[0]
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    if application_id != APPLICATION_ID or version != SCHEMA_VERSION:
        raise StorageError("Unsupported Naumen Cache database schema or application ID.")
    definitions = connection.execute(
        "SELECT sql FROM sqlite_schema WHERE name NOT GLOB 'sqlite_*'"
    ).fetchall()
    if {" ".join(row[0].split()) for row in definitions} != {
        " ".join(statement.split()) for statement in _SCHEMA
    }:
        raise StorageError("Naumen Cache database definitions do not match the expected schema.")


class Storage:
    """The application process owns one instance and acquires its process lease externally."""

    def __init__(self, path: str | Path, *, busy_timeout: float = 5.0) -> None:
        self.path = Path(path).resolve()
        self._busy_timeout = busy_timeout
        self._write_lock = threading.Lock()
        self.sync_lock = threading.Lock()

    @contextmanager
    def _connect(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        destination = str(self.path) if write else f"{self.path.as_uri()}?mode=ro"
        connection = sqlite3.connect(
            destination, uri=not write, timeout=self._busy_timeout, isolation_level=None
        )
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("PRAGMA trusted_schema=OFF")
            if write:
                connection.execute("PRAGMA synchronous=FULL")
            yield connection
        finally:
            connection.close()

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        with self._write_lock, self._connect(write=True) as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
                connection.commit()
            except BaseException:
                if connection.in_transaction:
                    connection.rollback()
                raise

    def initialize(self) -> None:
        """Create schema version 1 atomically. Reject unrecognized databases in place."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._write() as connection:
            application_id = connection.execute("PRAGMA application_id").fetchone()[0]
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            objects = connection.execute(
                "SELECT 1 FROM sqlite_schema WHERE name NOT GLOB 'sqlite_*' LIMIT 1"
            ).fetchone()
            if application_id == 0 and version == 0 and objects is None:
                for statement in _SCHEMA:
                    connection.execute(statement)
                connection.execute(f"PRAGMA application_id={APPLICATION_ID}")
                connection.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            validate_database_schema(connection)

        with self._write_lock, self._connect(write=True) as connection:
            journal_mode = connection.execute("PRAGMA journal_mode=WAL").fetchone()[0]
            if journal_mode != "wal":
                raise StorageError("SQLite WAL mode is required.")

    def status(self) -> dict[str, Any]:
        with self._connect() as connection:
            connection.execute("BEGIN")
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            journal_mode = connection.execute("PRAGMA journal_mode").fetchone()[0]
            entities = connection.execute(
                """
                SELECT state.entity, state.watermark,
                       COUNT(CASE WHEN object.deleted = 0 THEN 1 END) AS active,
                       COUNT(CASE WHEN object.deleted = 1 THEN 1 END) AS deleted
                FROM sync_state AS state
                LEFT JOIN objects AS object USING (entity)
                GROUP BY state.entity ORDER BY state.entity
                """
            ).fetchall()
            pending = connection.execute(
                "SELECT COUNT(*) FROM sync_runs WHERE status IN ('running', 'failed')"
            ).fetchone()[0]
            return {
                "schema_version": version,
                "journal_mode": journal_mode,
                "entities": [dict(row) for row in entities],
                "pending_runs": pending,
            }

    @staticmethod
    def _object(row: sqlite3.Row) -> dict[str, Any]:
        result = dict(row)
        result["deleted"] = bool(result["deleted"])
        result["payload"] = json.loads(result.pop("payload_json"))
        result["projection"] = json.loads(result.pop("projection_json"))
        return result

    def list_objects(
        self, entity: str, limit: int = 50, offset: int = 0, include_deleted: bool = False
    ) -> list[dict[str, Any]]:
        if not 1 <= limit <= 1000 or offset < 0:
            raise ValueError("Invalid object listing bounds.")
        with self._connect() as connection:
            deleted_clause = "" if include_deleted else "AND deleted = 0"
            rows = connection.execute(
                f"""
                SELECT {_OBJECT_FIELDS} FROM objects
                WHERE entity = ? {deleted_clause} ORDER BY id LIMIT ? OFFSET ?
                """,
                (entity, limit, offset),
            )
            return [self._object(row) for row in rows]

    def get_object(self, entity: str, object_id: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                f"SELECT {_OBJECT_FIELDS} FROM objects WHERE entity = ? AND id = ?",
                (entity, object_id),
            ).fetchone()
            return None if row is None else self._object(row)

    @staticmethod
    def _run(row: sqlite3.Row) -> dict[str, Any]:
        return dict(row)

    def list_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        if not 1 <= limit <= 1000:
            raise ValueError("Invalid run listing limit.")
        with self._connect() as connection:
            rows = connection.execute(
                f"SELECT {_RUN_FIELDS} FROM sync_runs ORDER BY id DESC LIMIT ?", (limit,)
            )
            return [self._run(row) for row in rows]

    @staticmethod
    def _entity_state(
        connection: sqlite3.Connection, entity: str, identity: str
    ) -> sqlite3.Row | None:
        state: sqlite3.Row | None = connection.execute(
            "SELECT source_identity, watermark, baseline FROM sync_state WHERE entity = ?",
            (entity,),
        ).fetchone()
        if state is not None and state["source_identity"] != identity:
            raise StorageError("The cached entity belongs to a different source identity.")
        return state

    def pending_run(self, entity: str, identity: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            self._entity_state(connection, entity, identity)
            row = connection.execute(
                f"""
                SELECT {_RUN_FIELDS} FROM sync_runs
                WHERE entity = ? AND status IN ('running', 'failed')
                """,
                (entity,),
            ).fetchone()
            return self._run(row) if row is not None else None

    @staticmethod
    def _load_run(connection: sqlite3.Connection, run_id: int) -> dict[str, Any]:
        row = connection.execute(
            f"SELECT {_RUN_FIELDS} FROM sync_runs WHERE id = ?", (run_id,)
        ).fetchone()
        if row is None:
            raise StorageError("Synchronization run is missing.")
        return Storage._run(row)

    def start_run(
        self,
        entity: str,
        identity: str,
        mode: str,
        until: str,
        *,
        authoritative: bool,
        page_size: int,
        abandon_run_id: int | None,
    ) -> dict[str, Any]:
        with self._write() as connection:
            state = self._entity_state(connection, entity, identity)
            if mode == "incremental" and (state is None or not state["baseline"]):
                raise StorageError("A completed full sync is required before incremental sync.")
            latest = connection.execute(
                "SELECT MAX(until) FROM sync_runs WHERE entity = ?", (entity,)
            ).fetchone()[0]
            if latest is not None and until < latest:
                raise StorageError("The source watermark moved backwards.")
            if abandon_run_id is not None:
                result = connection.execute(
                    """
                    UPDATE sync_runs SET status = 'abandoned', finished_at = ?, page_token = NULL
                    WHERE id = ? AND entity = ? AND status IN ('running', 'failed')
                    """,
                    (_now(), abandon_run_id, entity),
                )
                if result.rowcount != 1:
                    raise StorageError("The pending synchronization run has changed.")
                self._clear_run_state(connection, abandon_run_id)

            if state is None:
                connection.execute(
                    "INSERT INTO sync_state (entity, source_identity) VALUES (?, ?)",
                    (entity, identity),
                )
            since = state["watermark"] if state is not None and mode == "incremental" else None
            result = connection.execute(
                """
                INSERT INTO sync_runs
                    (entity, mode, status, since, until, authoritative, page_size, started_at)
                VALUES (?, ?, 'running', ?, ?, ?, ?, ?)
                """,
                (entity, mode, since, until, authoritative, page_size, _now()),
            )
            run_id = result.lastrowid
            if run_id is None:
                raise StorageError("Could not allocate a synchronization run.")
            return self._load_run(connection, run_id)

    def resume_run(self, run_id: int) -> dict[str, Any]:
        with self._write() as connection:
            result = connection.execute(
                """
                UPDATE sync_runs SET status = 'running', error = NULL, finished_at = NULL
                WHERE id = ? AND status IN ('running', 'failed')
                """,
                (run_id,),
            )
            if result.rowcount != 1:
                raise StorageError("The pending synchronization run cannot be resumed.")
            return self._load_run(connection, run_id)

    def fail_run(self, run_id: int, code: str) -> None:
        with self._write() as connection:
            connection.execute(
                """
                UPDATE sync_runs SET status = 'failed', error = ?, finished_at = ?
                WHERE id = ? AND status = 'running'
                """,
                (code, _now(), run_id),
            )

    @staticmethod
    def _apply_record(connection: sqlite3.Connection, entity: str, record: Record) -> None:
        payload = json.dumps(record.payload, ensure_ascii=False, sort_keys=True, allow_nan=False)
        projection: dict[str, str | None] = {"id": record.id}
        for field in ("title", "status"):
            value = record.payload.get(field)
            projection[field] = value if isinstance(value, str) else None
        projected = json.dumps(projection, ensure_ascii=False, sort_keys=True, allow_nan=False)
        current = connection.execute(
            """
            SELECT updated_at, source_deleted, payload_json
            FROM objects WHERE entity = ? AND id = ?
            """,
            (entity, record.id),
        ).fetchone()
        if current is not None and record.updated_at <= current["updated_at"]:
            if record.updated_at == current["updated_at"] and (
                bool(current["source_deleted"]) != record.deleted
                or current["payload_json"] != payload
            ):
                raise StorageError("The source supplied conflicting versions of the same object.")
            return
        connection.execute(
            """
            INSERT INTO objects
                (entity, id, updated_at, source_deleted, payload_json, projection_json)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(entity, id) DO UPDATE SET
                updated_at = excluded.updated_at,
                source_deleted = excluded.source_deleted,
                reconciled_at = CASE WHEN excluded.updated_at > objects.reconciled_at
                    THEN NULL ELSE objects.reconciled_at END,
                payload_json = excluded.payload_json,
                projection_json = excluded.projection_json
            """,
            (entity, record.id, record.updated_at, record.deleted, payload, projected),
        )

    @staticmethod
    def _clear_run_state(connection: sqlite3.Connection, run_id: int) -> None:
        connection.execute("DELETE FROM full_seen WHERE run_id = ?", (run_id,))
        connection.execute("DELETE FROM sync_page_tokens WHERE run_id = ?", (run_id,))

    @staticmethod
    def _finish_run(connection: sqlite3.Connection, run: dict[str, Any]) -> None:
        if run["authoritative"]:
            # A completed authoritative snapshot proves presence without changing source versions.
            connection.execute(
                """
                UPDATE objects SET reconciled_at = NULL
                WHERE entity = ? AND updated_at <= ? AND reconciled_at IS NOT NULL
                AND EXISTS (SELECT 1 FROM full_seen WHERE run_id = ? AND object_id = objects.id)
                """,
                (run["entity"], run["until"], run["id"]),
            )
            connection.execute(
                """
                UPDATE objects SET reconciled_at = ?
                WHERE entity = ? AND updated_at <= ? AND source_deleted = 0
                AND NOT EXISTS (
                    SELECT 1 FROM full_seen WHERE run_id = ? AND object_id = objects.id
                )
                """,
                (run["until"], run["entity"], run["until"], run["id"]),
            )
        connection.execute(
            """
            UPDATE sync_state SET watermark = ?, baseline = MAX(baseline, ?)
            WHERE entity = ?
            """,
            (run["until"], run["mode"] == "full", run["entity"]),
        )
        Storage._clear_run_state(connection, run["id"])

    def apply_page(self, run: dict[str, Any], page: Page) -> dict[str, Any]:
        """Publish the page, its checkpoint and any final reconciliation in one commit."""
        with self._write() as connection:
            saved = self._load_run(connection, run["id"])
            if saved["status"] != "running" or saved["pages"] != run["pages"]:
                raise StorageError("The synchronization checkpoint changed.")
            if page.next_token is not None:
                result = connection.execute(
                    "INSERT OR IGNORE INTO sync_page_tokens (run_id, token) VALUES (?, ?)",
                    (saved["id"], page.next_token),
                )
                if result.rowcount != 1:
                    raise RepeatedCursor("The source repeated a pagination token.")

            for record in page.records:
                self._apply_record(connection, saved["entity"], record)
                if saved["authoritative"] and not record.deleted:
                    connection.execute(
                        "INSERT OR IGNORE INTO full_seen (run_id, object_id) VALUES (?, ?)",
                        (saved["id"], record.id),
                    )

            finished = page.next_token is None
            if finished:
                self._finish_run(connection, saved)
            connection.execute(
                """
                UPDATE sync_runs SET pages = pages + 1, records = records + ?,
                    page_token = ?, status = ?, finished_at = ?
                WHERE id = ?
                """,
                (
                    len(page.records),
                    page.next_token,
                    "completed" if finished else "running",
                    _now() if finished else None,
                    saved["id"],
                ),
            )
            return self._load_run(connection, saved["id"])

    def integrity_check(self) -> list[str]:
        with self._connect() as connection:
            validate_database_schema(connection)
            results = [row[0] for row in connection.execute("PRAGMA integrity_check")]
            if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
                results.append("Foreign key violations detected.")
            return results

    def backup_to(self, path: str | Path) -> None:
        """Copy a consistent read snapshot to a new standalone SQLite file."""
        destination = Path(path)
        descriptor = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(descriptor)
        deadline = time.monotonic() + 30

        def check_progress(status: int, _: int, __: int) -> None:
            if (
                status in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}
                and time.monotonic() >= deadline
            ):
                raise StorageError("SQLite backup remained busy.")

        try:
            with self._connect() as source:
                source.execute("BEGIN")
                validate_database_schema(source)
                backup = sqlite3.connect(destination, timeout=self._busy_timeout)
                try:
                    source.backup(backup, pages=128, progress=check_progress, sleep=0.05)
                    if backup.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
                        raise StorageError("A standalone backup could not be created.")
                    validate_database_schema(backup)
                finally:
                    backup.close()
        except BaseException:
            destination.unlink(missing_ok=True)
            raise
