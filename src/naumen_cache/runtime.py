from __future__ import annotations

import json
import logging
import sqlite3
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from threading import Condition, Event, Lock, Thread
from typing import Any, Literal

from .config import Config, SchedulerSettings
from .source import Source
from .storage import Storage, StorageError
from .sync import SyncEngine, SyncError

Mode = Literal["full", "incremental"]
logger = logging.getLogger("naumen_cache")


class Audit:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.lock = Lock()

    def record(self, event: str, **fields: str) -> None:
        entry = {"at": datetime.now(UTC).isoformat(), "event": event, **fields}
        line = json.dumps(entry, ensure_ascii=False)
        logger.info("%s", line)
        with self.lock:
            try:
                if self.path.is_file() and self.path.stat().st_size >= 1_048_576:
                    self.path.replace(self.path.with_suffix(".1.log"))
                with self.path.open("a+b") as file:
                    file.seek(0, 2)
                    if file.tell():
                        file.seek(-1, 2)
                        if file.read(1) != b"\n":
                            file.write(b"\n")
                    file.write((line + "\n").encode())
            except OSError:
                logger.warning('{"event":"audit.write_failed"}')

    def list(self) -> list[dict[str, Any]]:
        with self.lock:
            if not self.path.is_file():
                return []
            with self.path.open("rb") as file:
                lines = deque(file, maxlen=100)
        records: list[dict[str, Any]] = []
        for line in reversed(lines):
            try:
                entry = json.loads(line)
            except (UnicodeDecodeError, json.JSONDecodeError):
                logger.warning('{"event":"audit.invalid_entry"}')
                continue
            if isinstance(entry, dict):
                records.append(entry)
        return records


class Runtime:
    def __init__(self, config: Config, storage: Storage, source: Source | None, token: str) -> None:
        self.config = config
        self.storage = storage
        self.source = source
        self.token = token
        self.engine = SyncEngine(storage, source) if source is not None else None
        self.audit = Audit(config.audit_path)
        self.settings = config.read_settings()
        self.changed = Condition()
        self.closed = Event()
        self.jobs_lock = Lock()
        self.jobs = ThreadPoolExecutor(max_workers=1, thread_name_prefix="sync")
        self.job: Future[None] | None = None
        self.scheduler = Thread(target=self._schedule, name="scheduler", daemon=True)

    def start(self) -> None:
        self.audit.record("service.start", source=self.config.source)
        self.scheduler.start()

    def close(self) -> None:
        self.closed.set()
        with self.changed:
            self.changed.notify_all()
        self.scheduler.join()
        self.jobs.shutdown(wait=True)
        self.audit.record("service.stop")

    def get_settings(self) -> SchedulerSettings:
        with self.changed:
            return self.settings

    def update_settings(self, settings: SchedulerSettings) -> None:
        with self.changed:
            self.config.write_settings(settings)
            self.settings = settings
            self.changed.notify_all()
        self.audit.record("settings.update")

    def active(self) -> bool:
        with self.jobs_lock:
            return self.job is not None and not self.job.done()

    def submit(self, entity: str, mode: Mode, *, restart: bool = False) -> str | None:
        with self.jobs_lock:
            if self.engine is None or self.closed.is_set():
                return "synchronization is not available"
            if self.job is not None and not self.job.done():
                return "a synchronization is in progress"
            conflict = self._validate_submission(entity, mode, restart)
            if conflict is not None:
                return conflict
            self.job = self.jobs.submit(self._run, entity, mode, restart)
            return None

    def _validate_submission(self, entity: str, mode: Mode, restart: bool) -> str | None:
        if self.source is None:
            return "source is disabled"
        pending = self.storage.pending_run(entity, self.source.identity)
        if pending is not None and not restart:
            if pending["mode"] != mode:
                return f"resume the pending {pending['mode']} run or request a restart"
            if pending["error"] == "invalid_cursor":
                return "the saved cursor expired; request a restart"
            return None
        if mode == "incremental":
            states = self.storage.status()["entities"]
            if not any(row["entity"] == entity and row["watermark"] for row in states):
                return "complete a full synchronization before running incremental"
        return None

    def _run(self, entity: str, mode: Mode, restart: bool) -> None:
        if self.engine is None:
            return
        self.audit.record("sync.start", entity=entity, mode=mode)
        try:
            self.engine.run(entity, mode, restart=restart)
        except SyncError as exc:
            self.audit.record("sync.finish", entity=entity, mode=mode, outcome=type(exc).__name__)
        else:
            self.audit.record("sync.finish", entity=entity, mode=mode, outcome="completed")

    def _schedule(self) -> None:
        while not self.closed.is_set():
            with self.changed:
                if self.closed.is_set():
                    return
                settings = self.settings
                woke = self.changed.wait(
                    timeout=settings.interval_seconds if settings.enabled else None
                )
            if woke or self.closed.is_set() or self.source is None:
                continue
            try:
                self._schedule_next(self.source)
            except (StorageError, sqlite3.Error) as exc:
                self.audit.record("scheduler.error", outcome=type(exc).__name__)

    def _schedule_next(self, source: Source) -> None:
        if self.active():
            return
        states = {row["entity"]: row for row in self.storage.status()["entities"]}
        for entity in source.entities:
            checkpoint = states.get(entity, {})
            pending = self.storage.pending_run(entity, source.identity)
            if pending is not None:
                if pending["error"] == "invalid_cursor":
                    continue
                mode: Mode = "incremental" if pending["mode"] == "incremental" else "full"
            elif source.capabilities.incremental and checkpoint.get("watermark"):
                mode = "incremental"
            else:
                mode = "full"
            if self.closed.is_set():
                break
            if self.submit(entity, mode) is None:
                with self.jobs_lock:
                    job = self.job
                if job is not None:
                    job.result()
