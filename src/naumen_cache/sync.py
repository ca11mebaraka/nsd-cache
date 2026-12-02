"""Explicit, resumable execution of bounded source windows."""

from __future__ import annotations

import sqlite3
from contextlib import suppress
from typing import Any

from naumen_cache.source import InvalidCursor, Page, Source, SourceError, normalize_timestamp
from naumen_cache.storage import RepeatedCursor, Storage, StorageError


class SyncError(RuntimeError):
    """A safe synchronization error suitable for local operation reporting."""


class SyncBusyError(SyncError):
    """Another synchronization is already active."""


class SyncStateError(SyncError):
    """The requested mode or source state is incompatible with the local cache."""


class SyncEngine:
    def __init__(self, storage: Storage, source: Source, *, page_size: int = 100) -> None:
        if not 1 <= page_size <= 1000:
            raise ValueError("Synchronization page size must be in 1..1000.")
        self.storage = storage
        self.source = source
        self.page_size = page_size

    def run(self, entity: str, mode: str, *, restart: bool = False) -> dict[str, Any]:
        if not self.storage.sync_lock.acquire(blocking=False):
            raise SyncBusyError("Another synchronization is active.")
        try:
            return self._run(entity, mode, restart=restart)
        finally:
            self.storage.sync_lock.release()

    def _run(self, entity: str, mode: str, *, restart: bool) -> dict[str, Any]:
        if entity not in self.source.entities:
            raise SyncStateError("The entity is not configured in the source.")
        if mode not in {"full", "incremental"}:
            raise SyncStateError("The synchronization mode is unsupported.")
        if mode == "incremental" and not self.source.capabilities.incremental:
            raise SyncStateError("The source does not support incremental synchronization.")
        identity = self.source.identity
        if not isinstance(identity, str) or not identity:
            raise SyncStateError("The source identity is not configured.")

        run: dict[str, Any] | None = None
        try:
            pending = self.storage.pending_run(entity, identity)
            authoritative = mode == "full" and self.source.capabilities.authoritative_full
            if pending is None or restart:
                until = normalize_timestamp(self.source.watermark())
                run = self.storage.start_run(
                    entity,
                    identity,
                    mode,
                    until,
                    authoritative=authoritative,
                    page_size=self.page_size,
                    abandon_run_id=pending["id"] if pending is not None else None,
                )
            else:
                if pending["mode"] != mode or bool(pending["authoritative"]) != authoritative:
                    raise SyncStateError("Resume must use the pending mode and capabilities.")
                if pending["error"] == "invalid_cursor":
                    raise SyncStateError("The saved page cursor expired. Restart this entity.")
                run = self.storage.resume_run(pending["id"])

            while run["status"] == "running":
                page = self.source.page(
                    entity,
                    since=run["since"],
                    until=run["until"],
                    token=run["page_token"],
                    limit=run["page_size"],
                )
                self._validate_page(page, run)
                run = self.storage.apply_page(run, page)
            return run
        except InvalidCursor:
            self._fail(run, "invalid_cursor")
            raise SyncStateError("The saved page cursor expired. Restart this entity.") from None
        except RepeatedCursor:
            self._fail(run, "invalid_cursor")
            raise SyncStateError(
                "The source repeated a page cursor. Restart this entity."
            ) from None
        except SyncStateError:
            self._fail(run, "invalid_window")
            raise
        except StorageError as error:
            self._fail(run, "storage_state")
            raise SyncStateError(str(error)) from None
        except SourceError:
            self._fail(run, "source_error")
            raise SyncError(
                "The synchronization source could not provide the requested page."
            ) from None
        except sqlite3.Error:
            self._fail(run, "sqlite_error")
            raise SyncError("SQLite could not complete the synchronization transaction.") from None
        except Exception:  # noqa: BLE001 - Isolate unexpected errors from source adapters.
            self._fail(run, "unexpected_error")
            raise SyncError(
                "Synchronization stopped before completing the current window."
            ) from None

    def _fail(self, run: dict[str, Any] | None, code: str) -> None:
        if run is not None:
            # SQLite may still be unavailable. A running checkpoint also resumes safely.
            with suppress(StorageError, sqlite3.Error):
                self.storage.fail_run(run["id"], code)

    @staticmethod
    def _validate_page(page: Page, run: dict[str, Any]) -> None:
        if len(page.records) > run["page_size"]:
            raise SyncStateError("The source returned more records than requested.")
        if page.next_token is not None and (
            not isinstance(page.next_token, str) or not page.next_token
        ):
            raise SyncStateError("The source returned an invalid pagination token.")
        for record in page.records:
            if not isinstance(record.id, str) or not record.id or "\x00" in record.id:
                raise SyncStateError("The source returned an invalid object identifier.")
            if not isinstance(record.deleted, bool) or not isinstance(record.payload, dict):
                raise SyncStateError("The source returned an invalid record body.")
            try:
                canonical = normalize_timestamp(record.updated_at)
            except ValueError:
                raise SyncStateError("The source returned an invalid record time.") from None
            if canonical != record.updated_at:
                raise SyncStateError("The source returned a noncanonical record time.")
            if canonical > run["until"] or (run["since"] is not None and canonical < run["since"]):
                raise SyncStateError(
                    "The source returned an object outside the synchronization window."
                )
