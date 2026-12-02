from __future__ import annotations

import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated, Any, cast
from uuid import uuid4

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import __version__
from .config import Config, SchedulerSettings, SettingsError
from .maintenance import MaintenanceError, create_backup
from .runtime import Mode, Runtime
from .security import database_lease, ensure_token, verify_bearer
from .source import MockSource, Source
from .storage import Storage, StorageError


class SyncRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    entity: str = Field(min_length=1, max_length=128)
    mode: Mode
    restart: bool = False


def runtime_for(request: Request) -> Runtime:
    return cast(Runtime, request.app.state.runtime)


def require_token(request: Request) -> Runtime:
    runtime = runtime_for(request)
    if not verify_bearer(request.headers.get("authorization"), runtime.token):
        raise HTTPException(
            401, "invalid or missing bearer token", headers={"WWW-Authenticate": "Bearer"}
        )
    return runtime


Authorized = Annotated[Runtime, Depends(require_token)]
Limit = Annotated[int, Query(ge=1, le=500)]
Offset = Annotated[int, Query(ge=0, le=1_000_000_000)]
router = APIRouter(prefix="/api/v1")


def available_entities(runtime: Runtime) -> list[str]:
    cached = {row["entity"] for row in runtime.storage.status()["entities"]}
    if runtime.source is not None:
        cached.update(runtime.source.entities)
    return sorted(cached)


def safe_runs(runtime: Runtime, limit: int) -> list[dict[str, Any]]:
    return [
        {key: value for key, value in run.items() if key != "page_token"}
        for run in runtime.storage.list_runs(limit)
    ]


@router.get("/status")
def status(runtime: Authorized) -> dict[str, Any]:
    summary = runtime.storage.status()
    summary.update(
        source=runtime.config.source,
        scheduler=runtime.get_settings().model_dump(),
        sync_active=runtime.active(),
    )
    return summary


@router.get("/entities")
def entities(runtime: Authorized) -> dict[str, list[str]]:
    return {"items": available_entities(runtime)}


@router.get("/entities/{entity}/objects")
def objects(
    entity: str,
    runtime: Authorized,
    limit: Limit = 50,
    offset: Offset = 0,
    include_deleted: bool = False,
) -> dict[str, list[dict[str, Any]]]:
    if entity not in available_entities(runtime):
        raise HTTPException(404, "entity not found")
    return {
        "items": runtime.storage.list_objects(
            entity, limit=limit, offset=offset, include_deleted=include_deleted
        )
    }


@router.get("/entities/{entity}/objects/{object_id}")
def object_by_id(entity: str, object_id: str, runtime: Authorized) -> dict[str, Any]:
    item = runtime.storage.get_object(entity, object_id)
    if item is None:
        raise HTTPException(404, "object not found")
    return item


@router.get("/runs")
def runs(runtime: Authorized, limit: Limit = 20) -> dict[str, list[dict[str, Any]]]:
    return {"items": safe_runs(runtime, limit)}


@router.post("/sync", status_code=202)
def synchronize(body: SyncRequest, runtime: Authorized) -> dict[str, str]:
    source = runtime.source
    if source is None:
        raise HTTPException(409, "source is disabled")
    if body.entity not in source.entities:
        raise HTTPException(404, "entity not found in source")
    if body.mode == "incremental" and not source.capabilities.incremental:
        raise HTTPException(409, "source does not support incremental sync")
    conflict = runtime.validate_submission(body.entity, body.mode, body.restart)
    if conflict is not None:
        raise HTTPException(409, conflict)
    if not runtime.submit(body.entity, body.mode, restart=body.restart):
        raise HTTPException(409, "a synchronization is in progress")
    return {"status": "accepted"}


@router.get("/settings")
def settings(runtime: Authorized) -> dict[str, Any]:
    return {
        "source": runtime.config.source,
        "entities": available_entities(runtime),
        "scheduler": runtime.get_settings().model_dump(),
        "auth": "bearer",
    }


@router.put("/settings")
def set_settings(body: SchedulerSettings, runtime: Authorized) -> dict[str, Any]:
    runtime.update_settings(body)
    return settings(runtime)


@router.get("/diagnostics")
def diagnostics(runtime: Authorized) -> dict[str, Any]:
    summary = runtime.storage.status()
    return {
        "version": __version__,
        "sqlite_version": sqlite3.sqlite_version,
        "schema_version": summary["schema_version"],
        "journal_mode": summary["journal_mode"],
        "sync_active": runtime.active(),
        "source": runtime.config.source,
        "frontend_available": (runtime.config.assets / "index.html").is_file(),
    }


@router.post("/maintenance/backup", status_code=201)
def backup(runtime: Authorized) -> dict[str, str]:
    now = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = runtime.config.backup_dir / f"cache-{now}-{uuid4().hex[:8]}.sqlite3"
    create_backup(runtime.storage, path)
    runtime.audit.record("maintenance.backup", file=path.name)
    return {"file": path.name}


@router.get("/maintenance/integrity")
def integrity(runtime: Authorized) -> dict[str, Any]:
    messages = runtime.storage.integrity_check()
    return {"ok": messages == ["ok"], "messages": messages}


@router.get("/model")
def model(runtime: Authorized) -> dict[str, Any]:
    return {
        "schema_version": runtime.storage.status()["schema_version"],
        "fields": {
            "entity": "Код сущности",
            "id": "Идентификатор записи в источнике",
            "updated_at": "Время версии записи в UTC",
            "deleted": "Признак удаления",
            "payload": "Исходный объект JSON",
            "projection": "Поля, извлечённые для чтения",
        },
    }


@router.get("/audit")
def audit(runtime: Authorized) -> dict[str, list[dict[str, Any]]]:
    return {"items": runtime.audit.list()}


@router.get("/metrics", response_class=PlainTextResponse)
def metrics(runtime: Authorized) -> str:
    summary = runtime.storage.status()
    fields = {
        "naumen_cache_objects": sum(item["active"] for item in summary["entities"]),
        "naumen_cache_deleted_objects": sum(item["deleted"] for item in summary["entities"]),
        "naumen_cache_pending_runs": int(summary["pending_runs"]),
        "naumen_cache_sync_active": int(runtime.active()),
    }
    return "".join(f"# TYPE {key} gauge\n{key} {value}\n" for key, value in fields.items())


def create_app(config: Config, *, source: Source | None = None) -> FastAPI:
    chosen_source = (
        source if source is not None else (MockSource() if config.source == "mock" else None)
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        with database_lease(config.db_path):
            storage = Storage(config.db_path)
            storage.initialize()
            runtime = Runtime(config, storage, chosen_source, ensure_token(config.token_path))
            app.state.runtime = runtime
            runtime.start()
            try:
                yield
            finally:
                runtime.close()

    app = FastAPI(
        title="Naumen Cache",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @app.middleware("http")
    async def guard(request: Request, call_next: Any) -> Response:
        origin = request.headers.get("origin")
        expected = f"http://{request.headers.get('host')}"
        if origin is not None and origin != expected:
            response = JSONResponse({"detail": "origin is not allowed"}, status_code=403)
        else:
            response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self'; img-src 'self' data:; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        return response

    @app.exception_handler(SettingsError)
    @app.exception_handler(StorageError)
    @app.exception_handler(sqlite3.Error)
    @app.exception_handler(MaintenanceError)
    async def operational_error(request: Request, error: Exception) -> JSONResponse:
        runtime_for(request).audit.record("api.operation_failed", outcome=type(error).__name__)
        return JSONResponse({"detail": "local operation failed"}, status_code=503)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(router)

    @app.get("/")
    def web_index() -> Response:
        index = config.assets / "index.html"
        if not index.is_file():
            raise HTTPException(404, "administration UI has not been built")
        return FileResponse(index)

    assets = config.assets / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")
    return app
