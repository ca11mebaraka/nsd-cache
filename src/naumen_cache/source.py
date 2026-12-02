"""Contracts for cache sources and a deterministic synthetic adapter."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any, Protocol

_TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)
_CURSOR = re.compile(r"([0-9a-f]{64}):([1-9][0-9]{0,18})")
_EPOCH = "1970-01-01T00:00:00.000000Z"


def normalize_timestamp(value: str | datetime) -> str:
    """Return a timestamp ordered chronologically by normal string comparison."""
    if isinstance(value, str):
        if not _TIMESTAMP.fullmatch(value):
            raise ValueError(
                "Expected an ISO UTC or offset timestamp with at most six fractional digits"
            )
        value = datetime.fromisoformat(value)
    if value.utcoffset() is None:
        raise ValueError("Snapshot and record timestamps require a timezone")
    return value.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


class SourceError(RuntimeError):
    """The source could not satisfy the requested synchronization operation."""


class InvalidCursor(SourceError):
    """The source could not resume pagination at the supplied position."""


@dataclass(frozen=True, slots=True)
class Record:
    id: str
    updated_at: str
    payload: dict[str, Any]
    deleted: bool = False

    def __post_init__(self) -> None:
        if not self.id:
            raise ValueError("Source record id is required")
        object.__setattr__(self, "updated_at", normalize_timestamp(self.updated_at))


@dataclass(frozen=True, slots=True)
class Capabilities:
    incremental: bool
    authoritative_full: bool


@dataclass(frozen=True, slots=True)
class Page:
    records: tuple[Record, ...]
    next_token: str | None


class Source(Protocol):
    """A read-only source with stable pagination across a bounded scan."""

    @property
    def identity(self) -> str:
        """Return a stable, non-secret identifier for this data source and scope."""
        ...

    @property
    def entities(self) -> tuple[str, ...]: ...

    @property
    def capabilities(self) -> Capabilities: ...

    def watermark(self) -> str:
        """Return the inclusive upper bound for a newly opened scan."""
        ...

    def page(
        self,
        entity: str,
        *,
        since: str | None,
        until: str,
        token: str | None,
        limit: int,
    ) -> Page:
        """Return a full snapshot or a page in the inclusive incremental window."""
        ...


@dataclass(frozen=True, slots=True)
class _Snapshot:
    records: tuple[Record, ...]
    fingerprint: str


def _record_data(record: Record) -> tuple[str, str, bool, dict[str, Any]]:
    return record.id, record.updated_at, record.deleted, record.payload


def _encode(data: object) -> bytes:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _prepare_history(records: Iterable[Record]) -> tuple[Record, ...]:
    history = tuple(sorted(deepcopy(tuple(records)), key=lambda row: (row.updated_at, row.id)))
    previous_revision: tuple[str, str] | None = None
    previous_value: bytes | None = None
    for row in history:
        revision = (row.updated_at, row.id)
        encoded = _encode(_record_data(row))
        if revision == previous_revision and encoded != previous_value:
            raise ValueError("Conflicting fixture records share the same id and version")
        previous_revision, previous_value = revision, encoded
    return history


class MockSource:
    """Synthetic history. Construct the same fixture again to replay a cursor."""

    name = "mock"
    capabilities = Capabilities(incremental=True, authoritative_full=True)

    def __init__(
        self,
        records: Mapping[str, Iterable[Record]] | None = None,
        *,
        as_of: str | None = None,
        identity: str = "mock",
    ) -> None:
        if not identity:
            raise ValueError("Source identity is required")
        self._identity = identity
        if records is None:
            records = _demo_records()
        self._history = {entity: _prepare_history(history) for entity, history in records.items()}
        timestamps = (row.updated_at for history in self._history.values() for row in history)
        self._as_of = (
            normalize_timestamp(as_of) if as_of is not None else max(timestamps, default=_EPOCH)
        )
        self._snapshot = lru_cache(maxsize=8)(self._prepare_snapshot)

    @property
    def entities(self) -> tuple[str, ...]:
        return tuple(sorted(self._history))

    @property
    def identity(self) -> str:
        return self._identity

    def watermark(self) -> str:
        return self._as_of

    def page(
        self,
        entity: str,
        *,
        since: str | None,
        until: str,
        token: str | None,
        limit: int,
    ) -> Page:
        if entity not in self._history:
            raise SourceError("Unknown synthetic entity")
        if limit < 1:
            raise SourceError("Page size must be positive")
        lower = normalize_timestamp(since) if since is not None else None
        upper = normalize_timestamp(until)
        if upper > self._as_of or (lower is not None and lower > upper):
            raise SourceError("Invalid snapshot bounds")
        snapshot = self._snapshot(entity, lower, upper, limit)
        offset = 0 if token is None else self._cursor_offset(token, snapshot, limit)
        end = offset + limit
        next_token = f"{snapshot.fingerprint}:{end}" if end < len(snapshot.records) else None
        return Page(deepcopy(snapshot.records[offset:end]), next_token)

    @staticmethod
    def _cursor_offset(token: str, snapshot: _Snapshot, limit: int) -> int:
        match = _CURSOR.fullmatch(token)
        if match is None or match[1] != snapshot.fingerprint:
            raise InvalidCursor("Cursor does not match the requested synthetic snapshot")
        offset = int(match[2])
        if offset >= len(snapshot.records) or offset % limit:
            raise InvalidCursor("Invalid cursor position")
        return offset

    def _prepare_snapshot(
        self, entity: str, since: str | None, until: str, limit: int
    ) -> _Snapshot:
        history = self._history[entity]
        if since is None:
            latest = {row.id: row for row in history if row.updated_at <= until}
            ordered = sorted(latest.values(), key=lambda row: (row.updated_at, row.id))
            selected = tuple(row for row in ordered if not row.deleted)
        else:
            selected = tuple(row for row in history if since <= row.updated_at <= until)

        digest = hashlib.sha256(_encode((self.identity, entity, since, until, limit)))
        for row in selected:
            digest.update(_encode(_record_data(row)))
        return _Snapshot(selected, digest.hexdigest())


def _demo_records() -> dict[str, tuple[Record, ...]]:
    timestamp = "2026-01-01T09:00:00Z"
    return {
        "requests": (
            Record(
                "demo-101",
                timestamp,
                {"title": "Доступ к учебному порталу", "status": "in_progress"},
            ),
            Record("demo-102", timestamp, {"title": "Настройка тестовой очереди", "status": "new"}),
            Record("demo-103", timestamp, {"title": "Проверка уведомлений", "status": "closed"}),
            Record("demo-104", timestamp, {"title": "Обновление инструкции", "status": "new"}),
        ),
        "services": (
            Record("demo-s1", timestamp, {"title": "Учебный портал", "status": "available"}),
            Record("demo-s2", timestamp, {"title": "Тестовая очередь", "status": "available"}),
        ),
        "users": (
            Record("demo-u1", timestamp, {"title": "Оператор демостенда", "status": "active"}),
            Record("demo-u2", timestamp, {"title": "Пользователь демостенда", "status": "active"}),
        ),
    }
