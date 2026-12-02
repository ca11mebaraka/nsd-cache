"""Browser acceptance for the real FastAPI/React application in mock mode."""

import json
import os
import shutil
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

import pytest

from naumen_cache.cli import main
from naumen_cache.config import Config
from naumen_cache.security import ensure_token

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[str, str, Path]]:
    dist = ROOT / "frontend" / "dist"
    if not (dist / "index.html").is_file():
        pytest.skip("Build React first with npm run build in frontend/")
    data_dir = tmp_path_factory.mktemp("browser")
    config = Config(data_dir=data_dir, source="mock", web_dir=dist)
    token = ensure_token(config.token_path)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    command = [
        sys.executable,
        "-m",
        "naumen_cache",
        "--data-dir",
        str(data_dir),
        "serve",
        "--source",
        "mock",
        "--web-dir",
        str(dist),
        "--port",
        str(port),
    ]
    address = f"http://127.0.0.1:{port}"
    log = data_dir / "e2e-server.log"
    with (
        log.open("wb") as stream,
        subprocess.Popen(command, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT) as process,
    ):
        try:
            for _ in range(120):
                if process.poll() is not None:
                    pytest.fail(f"API exited during startup:\n{log.read_text(encoding='utf-8')}")
                try:
                    with urlopen(f"{address}/api/health", timeout=0.25) as health:
                        if health.status == 200:
                            break
                except (URLError, TimeoutError):
                    time.sleep(0.1)
            else:
                pytest.fail(f"API did not start:\n{log.read_text(encoding='utf-8')}")
            yield address, token, data_dir
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


def test_authenticated_mock_sync_and_maintenance(
    server: tuple[str, str, Path],
) -> None:
    playwright = pytest.importorskip("playwright.sync_api")
    browser_path = os.environ.get("CHROMIUM_PATH") or shutil.which("chromium")
    address, token, _ = server
    errors: list[str] = []
    with playwright.sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=browser_path)
        page = browser.new_page(viewport={"width": 1366, "height": 900})
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(address)
        login = page.get_by_label("Токен доступа")
        playwright.expect(login).to_be_visible()
        login.fill(token)
        page.get_by_role("button", name="Войти").click()
        playwright.expect(page.get_by_role("heading", name="Обзор", exact=True)).to_be_visible()

        page.get_by_role("link", name="Синхронизация", exact=True).click()
        page.get_by_label("Сущность").select_option("requests")
        page.get_by_label("Режим").select_option("full")
        with page.expect_response(
            lambda response: (
                response.url.endswith("/api/v1/sync") and response.request.method == "POST"
            )
        ) as sync_request:
            page.get_by_role("button", name="Запустить синхронизацию").click()
        assert sync_request.value.status == 202
        playwright.expect(page.get_by_text("Завершён", exact=True).first).to_be_visible(
            timeout=12_000
        )

        objects_response = page.request.get(
            f"{address}/api/v1/entities/requests/objects",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert objects_response.ok
        objects = objects_response.json()["items"]
        assert objects
        page.get_by_role("link", name="Объекты", exact=True).click()
        page.get_by_label("Сущность").select_option("requests")
        playwright.expect(page.get_by_text(objects[0]["id"], exact=True).first).to_be_visible()

        page.get_by_role("link", name="Обслуживание", exact=True).click()
        with page.expect_response(
            lambda response: response.url.endswith("/api/v1/maintenance/backup")
        ) as backup_request:
            page.get_by_role("button", name="Создать резервную копию").click()
        assert backup_request.value.ok
        backup = backup_request.value.json()["file"]
        playwright.expect(page.get_by_text(backup, exact=False)).to_be_visible()

        with page.expect_response(
            lambda response: response.url.endswith("/api/v1/maintenance/integrity")
        ) as integrity_request:
            page.get_by_role("button", name="Проверить целостность").click()
        assert integrity_request.value.json()["ok"] is True

        page.set_viewport_size({"width": 390, "height": 844})
        playwright.expect(
            page.get_by_role("heading", name="Обслуживание", exact=True)
        ).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        assert errors == []
        browser.close()


def test_cli_queries_the_same_running_backend(
    server: tuple[str, str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    address, token, data_dir = server
    port = address.rpartition(":")[2]
    base = ["--data-dir", str(data_dir), "--port", port]
    assert main([*base, "init-token"]) == 0
    assert capsys.readouterr().out.strip() == token
    assert main([*base, "status"]) == 0
    assert json.loads(capsys.readouterr().out)["source"] == "mock"
    assert main([*base, "objects", "requests", "--limit", "1"]) == 0
    assert isinstance(json.loads(capsys.readouterr().out)["items"], list)
    assert main([*base, "objects", "missing"]) == 1
    failure = capsys.readouterr()
    assert "HTTP 404" in failure.err
    assert json.loads(failure.out)["detail"] == "entity not found"
