from datetime import UTC, datetime

import pytest

from naumen_cache.source import (
    Capabilities,
    InvalidCursor,
    MockSource,
    Record,
    SourceError,
    normalize_timestamp,
)

FIRST = "2026-01-01T10:00:00Z"
SECOND = "2026-01-01T10:00:01Z"
THIRD = "2026-01-01T10:00:02Z"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (FIRST, "2026-01-01T10:00:00.000000Z"),
        ("2026-01-01T13:00:00.435+03:00", "2026-01-01T10:00:00.435000Z"),
        ("2026-01-01T07:00:00-03:00", "2026-01-01T10:00:00.000000Z"),
        (datetime(2026, 1, 1, 10, tzinfo=UTC), "2026-01-01T10:00:00.000000Z"),
    ],
)
def test_normalizes_timestamp(value: str | datetime, expected: str) -> None:
    assert normalize_timestamp(value) == expected
    assert normalize_timestamp(expected) == expected


@pytest.mark.parametrize(
    "value",
    [
        "2026-01-01T10:00:00",
        "2026-01-01T10:00:00.0000001Z",
        "2026-01-01T10:00:00+00:60",
        "2026-02-31T10:00:00Z",
        datetime(2026, 1, 1, 10),
    ],
)
def test_rejects_ambiguous_or_invalid_versions(value: str | datetime) -> None:
    with pytest.raises(ValueError):
        normalize_timestamp(value)


def test_default_source_has_consistent_identity_and_explicit_synthetic_entities() -> None:
    source = MockSource()
    assert source.name == source.identity == "mock"
    assert source.capabilities == Capabilities(incremental=True, authoritative_full=True)
    assert source.entities == ("requests", "services", "users")
    results = source.page("requests", since=None, until=source.watermark(), token=None, limit=1)
    assert len(results.records) == 1
    assert results.records[0].id.startswith("demo-")
    assert results.next_token


def test_replays_full_cursor_after_restart_and_later_update() -> None:
    old_a = Record("a", FIRST, {"title": "old"})
    old_b = Record("b", FIRST, {"title": "old"})
    gone = Record("c", FIRST, {})
    history = [gone, old_b, old_a, Record("c", SECOND, {}, deleted=True)]
    original = MockSource({"tickets": history})
    first_page = original.page("tickets", since=None, until=SECOND, token=None, limit=1)
    assert first_page.records == (old_a,)
    assert first_page.next_token is not None

    history.extend([Record("b", THIRD, {"title": "new"}), Record("d", THIRD, {})])
    restarted = MockSource({"tickets": reversed(history)})
    resumed = restarted.page(
        "tickets", since=None, until=SECOND, token=first_page.next_token, limit=1
    )
    assert resumed.records == (old_b,)
    assert resumed.next_token is None
    current = restarted.page("tickets", since=None, until=THIRD, token=None, limit=10)
    assert [row.id for row in current.records] == ["a", "b", "d"]
    assert current.records[1].payload == {"title": "new"}


def test_inclusive_incremental_page_handles_same_timestamp_duplicates_and_deletions() -> None:
    lower = Record("a", FIRST, {"title": "new"})
    tie = Record("b", FIRST, {})
    upper = Record("a", SECOND, {}, deleted=True)
    source = MockSource({"tickets": [Record("d", THIRD, {}), upper, lower, tie, lower]})

    first = source.page("tickets", since=FIRST, until=SECOND, token=None, limit=2)
    assert first.records == (lower, lower)
    assert first.next_token is not None
    second = source.page("tickets", since=FIRST, until=SECOND, token=first.next_token, limit=2)
    assert second.records == (tie, upper)
    assert second.next_token is None


def test_does_not_share_mutable_record_payload_with_callers() -> None:
    original = Record("a", FIRST, {"nested": ["old"]})
    source = MockSource({"tickets": [original]})
    original.payload["nested"].append("caller")
    page = source.page("tickets", since=None, until=FIRST, token=None, limit=5)
    page.records[0].payload["nested"].append("page")
    reread = source.page("tickets", since=None, until=FIRST, token=None, limit=5)
    assert reread.records[0].payload == {"nested": ["old"]}


def test_rejects_mismatched_cursor_query_identity_and_snapshot() -> None:
    two_records = [Record("a", FIRST, {}), Record("b", FIRST, {})]
    source = MockSource({"tickets": two_records, "other": two_records}, as_of=SECOND)
    first = source.page("tickets", since=None, until=FIRST, token=None, limit=1)
    assert first.next_token
    changed = MockSource({"tickets": [two_records[0], Record("b", FIRST, {"changed": True})]})
    other = MockSource({"tickets": two_records}, identity="different-source")
    for candidate in (changed, other):
        with pytest.raises(InvalidCursor):
            candidate.page("tickets", since=None, until=FIRST, token=first.next_token, limit=1)
    with pytest.raises(InvalidCursor):
        source.page("other", since=None, until=FIRST, token=first.next_token, limit=1)
    with pytest.raises(InvalidCursor):
        source.page("tickets", since=FIRST, until=FIRST, token=first.next_token, limit=1)
    with pytest.raises(InvalidCursor):
        source.page("tickets", since=None, until=SECOND, token=first.next_token, limit=1)
    with pytest.raises(InvalidCursor):
        source.page("tickets", since=None, until=FIRST, token=first.next_token, limit=2)
    with pytest.raises(InvalidCursor):
        source.page("tickets", since=None, until=FIRST, token="invalid", limit=1)
    prefix = first.next_token.split(":")[0]
    with pytest.raises(InvalidCursor):
        source.page("tickets", since=None, until=FIRST, token=f"{prefix}:2", limit=1)


def test_rejects_conflicting_history_and_invalid_scan() -> None:
    a = Record("a", FIRST, {"visible": True})
    conflicting_a = Record("a", FIRST, {"visible": 1})
    with pytest.raises(ValueError, match="Conflicting"):
        MockSource({"tickets": [a, conflicting_a]})
    with pytest.raises(ValueError, match="identity"):
        MockSource(identity="")
    with pytest.raises(ValueError, match="id"):
        Record("", FIRST, {})
    with pytest.raises(ValueError):
        MockSource({"tickets": [Record("a", FIRST, {"bad": float("nan")})]})

    source = MockSource({"tickets": [a, Record("b", SECOND, {})]}, as_of=FIRST)
    with pytest.raises(SourceError, match="Unknown"):
        source.page("unknown", since=None, until=FIRST, token=None, limit=1)
    with pytest.raises(SourceError, match="size"):
        source.page("tickets", since=None, until=FIRST, token=None, limit=0)
    with pytest.raises(SourceError, match="bounds"):
        source.page("tickets", since=None, until=SECOND, token=None, limit=1)
    with pytest.raises(SourceError, match="bounds"):
        source.page("tickets", since=SECOND, until=FIRST, token=None, limit=1)


def test_empty_snapshot_is_a_valid_completed_scan() -> None:
    source = MockSource({"tickets": []})
    result = source.page("tickets", since=None, until=source.watermark(), token=None, limit=1)
    assert result.records == ()
    assert result.next_token is None
