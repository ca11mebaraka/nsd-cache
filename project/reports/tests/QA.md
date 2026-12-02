# NC-009 — Отчёт QA

Проверка 2 декабря 2026 г., Europe/Moscow. Naumen Cache 0.1.0, текущая интеграционная рабочая копия поверх коммита `f4f21a0` на момент первого прогона. Окружение Linux, Python 3.12.14, Node.js 24.22.3 и Chromium 156.0.8078.79. Все задачи и объекты получены из синтетических источников и временных SQLite.

## Проверки

| Команда | Результат |
| --- | --- |
| `.venv/bin/ruff check tests/test_api.py tests/test_sync.py tests/e2e/test_admin_ui.py` | PASS |
| `.venv/bin/pytest -q --cov=naumen_cache --cov-report=term-missing` | PASS на проверенной рабочей копии. 68 тестов прошли, один Windows DPAPI пропущен. Общее покрытие 89%, SQLite 93%, синхронизация и checkpoints 97%, обслуживание 91%. |
| `.venv/bin/pytest -q tests/e2e` после `npm run build` в `frontend/` | PASS, 2 теста. Headless Chromium проверил вход, полный обход, появление карточки, создание backup, integrity и отсутствие горизонтального переполнения интерфейса при ширине 390 px. CLI проверил токен, статус, чтение и ошибку 404 на том же сервере. |
| `.venv/bin/pytest -q tests/test_api.py` после добавления регрессии UTF-8 | PASS, 8 тестов. Конфликты запуска завершаются 409, идентификатор со слешем и спецсимволами доступен через query, повреждённая строка аудита не мешает чтению предыдущих и добавлению новых записей. |

В зафиксированных прогонах нет упавших тестов. TestClient выдал предупреждение Starlette о переходе с `httpx` для тестового транспорта. Для точных имён сценариев см. [синхронизацию](../../../tests/test_sync.py), [HTTP и планировщик](../../../tests/test_api.py), [браузер и CLI](../../../tests/e2e/test_admin_ui.py).

SQLite проверен с настоящей блокировкой `BEGIN IMMEDIATE`. Ошибка нехватки места, падение до commit и после него моделировались в точке записи. Проверены сохранение подтверждённого watermark, возобновление с тем же размером страницы после изменения настройки, явное возобновление с начала после утраты cursor, повтор данных на границе окна, удаление только после авторитетного завершения и восстановление видимости без изменения версии. Проверена атомарность ошибочной миграции и сохранение несовместимой пользовательской БД. Планировщик возобновляет незавершённый полный обход при наличии watermark предыдущего обхода.

## Производительность в Linux

Временная БД, 20 000 записей по 256 символов тела и 250 записей на страницу. Полный обход занял 1,132 с (80 страниц). Инкрементальный обход с 1 000 обновлений и 200 tombstones занял 0,898 с (85 страниц). Он повторно считал все 20 000 старых объектов, поскольку они разделяли включительную границу времени. p95 чтения 50 записей по 200 выборкам с offset составил 1,243 мс. Размер БД на диске составил 11 997 184 байта. Это один локальный замер с mock-источником и без HTTP latency.

```bash
.venv/bin/python - <<'PY'
from pathlib import Path
from statistics import quantiles
from tempfile import TemporaryDirectory
from time import perf_counter

from naumen_cache.source import MockSource, Record
from naumen_cache.storage import Storage
from naumen_cache.sync import SyncEngine

entity = "requests"
first, second = "2026-01-02T00:00:00Z", "2026-01-03T00:00:00Z"
initial = [
    Record(f"R-{i:05d}", first, {"title": f"Record {i}", "status": "open", "body": "x" * 256})
    for i in range(20_000)
]
changes = [Record(item.id, second, {**item.payload, "status": "closed"}) for item in initial[:1000]]
deletions = [Record(item.id, second, {}, True) for item in initial[1000:1200]]
with TemporaryDirectory() as directory:
    store = Storage(Path(directory) / "bench.sqlite3")
    store.initialize()
    full = SyncEngine(store, MockSource({entity: initial}), page_size=250)
    incremental = SyncEngine(
        store, MockSource({entity: [*initial, *changes, *deletions]}), page_size=250
    )
    start = perf_counter()
    full_result = full.run(entity, "full")
    full_s = perf_counter() - start
    start = perf_counter()
    incremental_result = incremental.run(entity, "incremental")
    increment_s = perf_counter() - start
    samples = []
    for i in range(200):
        start = perf_counter()
        assert len(store.list_objects(entity, limit=50, offset=i * 50)) == 50
        samples.append((perf_counter() - start) * 1000)
    state = store.status()["entities"][0]
    assert (state["active"], state["deleted"]) == (19_800, 200)
    print(
        f"full_s={full_s:.3f} full_pages={full_result['pages']} "
        f"incremental_s={increment_s:.3f} incremental_pages={incremental_result['pages']} "
        f"read_p95_ms={quantiles(samples, n=20)[18]:.3f} bytes={store.path.stat().st_size}"
    )
PY
```

## Границы приёмки

- BLOCKED — интеграционные HTTP-проверки конкретного Naumen, включая 429, 5xx, 401/403 и невалидный JSON источника. Нужен контракт реального адаптера. Mock покрывает общий сбой источника и некорректные страницы/записи.
- BLOCKED — Windows 11 без прав администратора, настоящий DPAPI, Windows-блокировка и развёртывание из offline wheelhouse. Текущий доступный исполнитель Linux.
- NOT_RUN — фактически заполненный диск, производственная нагрузка и восстановление после потери питания. Моделирование прерывания процесса и ошибки записи проверено.
