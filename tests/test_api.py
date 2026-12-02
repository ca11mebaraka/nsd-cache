"""Exercise the local HTTP API with a real SQLite database and synthetic source."""

import time
from pathlib import Path
from threading import Event
from typing import Any

import pytest
from fastapi.testclient import TestClient

from naumen_cache.api import create_app
from naumen_cache.config import Config
from naumen_cache.runtime import Runtime
from naumen_cache.security import ensure_token
from naumen_cache.source import MockSource, Page, Record, SourceError
from naumen_cache.storage import Storage
from naumen_cache.sync import SyncEngine, SyncError


@pytest.fixture
def local_api(tmp_path: Path) -> tuple[Config, dict[str, str]]:
    config = Config(data_dir=tmp_path, source="mock")
    return config, {"Authorization": f"Bearer {ensure_token(config.token_path)}"}


def wait_for_run(client: TestClient, headers: dict[str, str]) -> dict[str, Any]:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        response = client.get("/api/v1/runs", headers=headers)
        assert response.status_code == 200
        items = response.json()["items"]
        if items and items[0]["status"] in {"completed", "failed"}:
            return dict(items[0])
        time.sleep(0.02)
    pytest.fail("The submitted synchronization did not finish")


def test_health_and_host_and_auth(local_api: tuple[Config, dict[str, str]]) -> None:
    config, headers = local_api
    with TestClient(create_app(config), base_url="http://localhost") as client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/v1/status").status_code == 401
        assert (
            client.get(
                "/api/v1/status", headers={"Authorization": "Bearer invalid-local-token"}
            ).status_code
            == 401
        )
        allowed = client.get("/api/v1/status", headers={**headers, "Origin": "http://localhost"})
        assert allowed.status_code == 200
        assert allowed.headers["Cache-Control"] == "no-store"
        assert (
            client.get(
                "/api/v1/status", headers={**headers, "Origin": "https://unexpected.example"}
            ).status_code
            == 403
        )
        assert (
            client.get(
                "/api/v1/status", headers={**headers, "Host": "unexpected.example"}
            ).status_code
            >= 400
        )


def test_mock_sync_to_read_api(local_api: tuple[Config, dict[str, str]]) -> None:
    config, headers = local_api
    with TestClient(create_app(config), base_url="http://localhost") as client:
        assert client.get("/api/v1/status", headers=headers).json()["source"] == "mock"
        entities = client.get("/api/v1/entities", headers=headers).json()["items"]
        assert "requests" in entities
        collection = "/api/v1/entities/requests/objects"
        assert client.get(collection, headers=headers).json()["items"] == []
        response = client.post(
            "/api/v1/sync",
            headers=headers,
            json={"entity": "requests", "mode": "full"},
        )
        assert response.status_code == 202
        assert wait_for_run(client, headers)["status"] == "completed"

        response = client.get(collection, params={"limit": 1}, headers=headers)
        assert response.status_code == 200
        items = response.json()["items"]
        assert len(items) == 1
        stored = items[0]
        assert isinstance(stored["payload"], dict)
        fetched = client.get(f"{collection}/{stored['id']}", headers=headers)
        assert fetched.status_code == 200
        assert fetched.json()["id"] == stored["id"]
        assert client.get(collection, params={"limit": 0}, headers=headers).status_code == 422


def test_settings_validation_and_persistence(
    local_api: tuple[Config, dict[str, str]],
) -> None:
    config, headers = local_api
    path = "/api/v1/settings"
    enabled = {"enabled": False, "interval_seconds": 900}
    with TestClient(create_app(config), base_url="http://localhost") as client:
        response = client.put(
            path,
            headers=headers,
            json={"enabled": True, "interval_seconds": -1},
        )
        assert response.status_code == 422
        assert client.put(path, headers=headers, json=enabled).status_code == 200
        assert client.get(path, headers=headers).json()["scheduler"] == enabled

    with TestClient(create_app(config), base_url="http://localhost") as client:
        assert client.get(path, headers=headers).json()["scheduler"] == enabled


def test_safe_non_sync_default(tmp_path: Path) -> None:
    config = Config(data_dir=tmp_path)
    headers = {"Authorization": f"Bearer {ensure_token(config.token_path)}"}
    with TestClient(create_app(config), base_url="http://localhost") as client:
        status = client.get("/api/v1/status", headers=headers)
        assert status.status_code == 200
        assert status.json()["source"] == "none"
        response = client.post(
            "/api/v1/sync",
            headers=headers,
            json={"entity": "requests", "mode": "full"},
        )
        assert 400 <= response.status_code < 500


def test_maintenance_and_audit(local_api: tuple[Config, dict[str, str]]) -> None:
    config, headers = local_api
    with TestClient(create_app(config), base_url="http://localhost") as client:
        path = "/api/v1/maintenance/backup"
        assert client.post(path).status_code == 401
        result = client.post(path, headers=headers)
        assert result.status_code in {200, 201}
        name = result.json()["file"]
        assert Path(name).name == name
        assert list(config.data_dir.rglob(name))
        integrity = client.get("/api/v1/maintenance/integrity", headers=headers)
        assert integrity.status_code == 200
        assert integrity.json()["ok"] is True
        audit = client.get("/api/v1/audit", headers=headers)
        assert audit.status_code == 200
        assert audit.json()["items"]
        assert headers["Authorization"].split()[-1] not in audit.text


def test_scheduler_resumes_pending_full_even_with_prior_watermark(tmp_path: Path) -> None:
    class InterruptedSource(MockSource):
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
                raise SourceError("temporary synthetic outage")
            return super().page(entity, since=since, until=until, token=token, limit=limit)

    config = Config(data_dir=tmp_path, source="mock")
    storage = Storage(config.db_path)
    storage.initialize()
    old = Record("initial", "2026-01-02T00:00:00Z", {})
    history = [old, *(Record(f"new-{i}", "2026-01-03T00:00:00Z", {}) for i in range(101))]
    SyncEngine(storage, MockSource({"requests": [old]})).run("requests", "full")
    with pytest.raises(SyncError):
        SyncEngine(storage, InterruptedSource({"requests": history})).run("requests", "full")
    pending = storage.list_runs()[0]
    assert pending["status"] == "failed"
    assert pending["page_token"]

    source = MockSource({"requests": history})
    runtime = Runtime(config, storage, source, ensure_token(config.token_path))
    runtime.start()
    try:
        runtime._schedule_next(source)
    finally:
        runtime.close()
    completed = storage.list_runs()[0]
    assert completed["id"] == pending["id"]
    assert completed["mode"] == "full"
    assert completed["status"] == "completed"
    assert storage.status()["entities"][0]["active"] == len(history)


def test_sync_conflicts_and_slash_safe_object_id(
    local_api: tuple[Config, dict[str, str]],
) -> None:
    config, headers = local_api
    entered = Event()
    released = Event()
    key = "queue/request #1?"

    class PausedSource(MockSource):
        def page(
            self,
            entity: str,
            *,
            since: str | None,
            until: str,
            token: str | None,
            limit: int,
        ) -> Page:
            entered.set()
            if not released.wait(timeout=5):
                raise TimeoutError("test failed to release sync thread")
            return super().page(entity, since=since, until=until, token=token, limit=limit)

    source = PausedSource(
        {"requests": [Record(key, "2026-01-02T00:00:00Z", {"title": "Synthetic"})]}
    )
    with TestClient(create_app(config, source=source), base_url="http://localhost") as client:
        incremental = {"entity": "requests", "mode": "incremental"}
        full = {"entity": "requests", "mode": "full"}
        assert client.post("/api/v1/sync", headers=headers, json=incremental).status_code == 409
        try:
            assert client.post("/api/v1/sync", headers=headers, json=full).status_code == 202
            assert entered.wait(timeout=5)
            assert client.post("/api/v1/sync", headers=headers, json=full).status_code == 409
            assert client.get("/api/v1/status", headers=headers).json()["sync_active"] is True
        finally:
            released.set()
        assert wait_for_run(client, headers)["status"] == "completed"
        response = client.get(
            "/api/v1/entities/requests/object", headers=headers, params={"object_id": key}
        )
        assert response.status_code == 200
        assert response.json()["id"] == key


def test_audit_survives_torn_utf8_entry(
    local_api: tuple[Config, dict[str, str]],
) -> None:
    config, headers = local_api
    with TestClient(create_app(config), base_url="http://localhost") as client:
        with config.audit_path.open("ab") as audit:
            audit.write(b'{"event":"torn-entry","entity":"\xd0')
        updated = client.put(
            "/api/v1/settings",
            headers=headers,
            json={"enabled": False, "interval_seconds": 900},
        )
        assert updated.status_code == 200
        response = client.get("/api/v1/audit", headers=headers)
        assert response.status_code == 200
        events = {item["event"] for item in response.json()["items"]}
        assert {"service.start", "settings.update"} <= events
        assert "torn-entry" not in events
