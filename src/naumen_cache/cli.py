from __future__ import annotations

import argparse
import json
import logging
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any, cast
from urllib.parse import quote

import httpx
import uvicorn

from . import __version__
from .api import create_app
from .config import Config, SettingsError
from .maintenance import MaintenanceError, restore_backup
from .security import SecurityError, ensure_token


def port_number(value: str) -> int:
    port = int(value)
    if not 1024 <= port <= 65535:
        raise argparse.ArgumentTypeError("port must be between 1024 and 65535")
    return port


def default_directory() -> Path:
    if os.name == "nt":
        local = os.environ.get("LOCALAPPDATA")
        return Path(local or Path.home() / "AppData" / "Local") / "NaumenCache"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "naumen-cache"


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="naumen-cache")
    root.add_argument("--version", action="version", version=__version__)
    root.add_argument("--data-dir", type=Path, default=default_directory())
    root.add_argument("--port", type=port_number, default=8876)
    commands = root.add_subparsers(dest="command", required=True)

    serve = commands.add_parser("serve", help="start the loopback API and admin UI")
    serve.add_argument("--source", choices=("none", "mock"), default="none")
    serve.add_argument("--web-dir", type=Path)
    serve.add_argument("--port", type=port_number, default=argparse.SUPPRESS)

    commands.add_parser("init-token", help="print the access token to the local terminal")
    restore = commands.add_parser(
        "restore", help="restore a verified backup with the server stopped"
    )
    restore.add_argument("backup_file", type=Path)
    for name in ("status", "entities", "runs", "backup", "integrity", "diagnostics"):
        commands.add_parser(name)

    sync = commands.add_parser("sync", help="enqueue synchronization")
    sync.add_argument("entity")
    sync.add_argument("mode", choices=("full", "incremental"))
    sync.add_argument("--restart", action="store_true")

    objects = commands.add_parser("objects", help="read a page of cached objects")
    objects.add_argument("entity")
    objects.add_argument("--limit", type=int, default=50)
    objects.add_argument("--offset", type=int, default=0)
    objects.add_argument("--include-deleted", action="store_true")
    return root


def request(client: httpx.Client, args: argparse.Namespace) -> httpx.Response:
    paths = {
        "status": "/status",
        "entities": "/entities",
        "runs": "/runs",
        "integrity": "/maintenance/integrity",
        "diagnostics": "/diagnostics",
    }
    if args.command in paths:
        return client.get(paths[args.command])
    if args.command == "backup":
        return client.post("/maintenance/backup")
    if args.command == "sync":
        return client.post(
            "/sync",
            json={
                "entity": args.entity,
                "mode": args.mode,
                "restart": args.restart,
            },
        )
    return client.get(
        f"/entities/{quote(args.entity, safe='')}/objects",
        params={
            "limit": args.limit,
            "offset": args.offset,
            "include_deleted": args.include_deleted,
        },
    )


def print_json(result: Any) -> None:
    print(json.dumps(result, ensure_ascii=False, indent=2))


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    config = Config(
        args.data_dir.absolute(),
        source=getattr(args, "source", "none"),
        web_dir=getattr(args, "web_dir", None),
    )
    try:
        if args.command == "serve":
            logging.getLogger("naumen_cache").setLevel(logging.INFO)
            logging.getLogger("naumen_cache").addHandler(logging.StreamHandler())
            server = uvicorn.Server(
                uvicorn.Config(
                    create_app(config),
                    host="127.0.0.1",
                    port=args.port,
                    access_log=False,
                    proxy_headers=False,
                )
            )
            server.run()
            return 0 if server.started else 1
        if args.command == "restore":
            print_json(restore_backup(config.db_path, args.backup_file))
            return 0

        token = ensure_token(config.token_path)
        if args.command == "init-token":
            print(token)
            return 0

        with httpx.Client(
            base_url=f"http://127.0.0.1:{args.port}/api/v1",
            headers={"Authorization": f"Bearer {token}"},
            timeout=60.0,
            trust_env=False,
        ) as client:
            response = request(client, args)
        if response.is_error:
            print(f"HTTP {response.status_code}", file=sys.stderr)
            print_json(response.json())
            return 1
        result = response.json()
        print_json(result)
        if args.command == "integrity" and not cast(dict[str, Any], result).get("ok"):
            return 1
        return 0
    except (OSError, sqlite3.Error, SecurityError, SettingsError, MaintenanceError) as exc:
        print(f"Local operation failed ({type(exc).__name__})", file=sys.stderr)
        return 1
    except httpx.HTTPError as exc:
        print(f"Local API request failed ({type(exc).__name__})", file=sys.stderr)
        return 1
