# Передача Naumen Cache локальной модели

Состояние на 2 декабря 2026 г. Базовая реализация 0.1.0 находится в `main`. Последний коммит реализации, прошедший локальную приёмку, — `83f7055`. Проект использует Python 3.12, SQLite, FastAPI и React/TypeScript. Целевая среда — Windows 11 без прав администратора, с существующим локальным inference endpoint в Kilo Code.

## Что передано

- SQLite WAL, хранение исходного JSON и проекций, пакетная запись и возобновление синхронизации по checkpoint.
- Полный и инкрементальный проходы с `MockSource`. По умолчанию источник отключён. Производственный адаптер ожидает подтверждённого API-контракта.
- Локальный REST API, CLI, планировщик, административный UI, диагностика, метрики, аудит, backup и остановленное восстановление.
- Код Windows DPAPI, локальной блокировки и упаковки. Установку, DPAPI, восстановление и PowerShell-клиент предстоит проверить на целевой Windows.

На Linux прошли 68 тестов, включая Chromium и CLI. Пропущен один тест Windows DPAPI. Line coverage — 89,02% в целом, 93,4% для storage, 96,8% для sync, 91,2% для maintenance. Ruff, mypy и TypeScript прошли. Проверена установка из локальных колес в Linux. [Отчёт QA](project/reports/tests/QA.md) · [Независимое ревью](project/reports/reviews/NC-012-independent-code-review.md) · [Статус гейтов](project/progress.md)

## Возобновить работу

Начните с `AGENTS.md`. Команды выполняются из корня клона. Установку зависимостей выполняйте через разрешённые источники или подготовленный кеш.

```text
git status --short --branch
uv sync --locked --python 3.12
npm --prefix frontend ci
npm --prefix frontend run build
uv run --locked python scripts/verify.py
```

Для локальной демонстрации получите токен в закрытом терминале, затем запустите приложение.

```text
uv run --locked naumen-cache --data-dir state/demo init-token
uv run --locked naumen-cache --data-dir state/demo serve --source mock
```

Откройте `http://127.0.0.1:8876` на той же машине. Для проверки API в другом терминале используйте тот же каталог состояния.

```text
uv run --locked naumen-cache --data-dir state/demo sync requests full
uv run --locked naumen-cache --data-dir state/demo runs
uv run --locked naumen-cache --data-dir state/demo objects requests
```

Дождитесь `completed` в журнале проходов перед чтением объектов. Для подготовки автономного комплекта в подходящей Windows-среде используйте `scripts/build.ps1`. Процедура установки описана в [руководстве](docs/operations/installation.md).

## Порядок следующих задач

| Задача | Первый ограниченный шаг | Критерий окончания |
|---|---|---|
| NC-010 · Discovery | Сверить версию Naumen, документацию и согласованный read-only тестовый контур. Заполнить матрицу для одной разрешённой сущности. | Зафиксированы подтверждённые семантика страниц, версии, верхней границы, удаления и видимости. Без входных материалов задача остаётся BLOCKED. |
| NC-006 / NC-011 · Windows | В независимом проходе собрать или получить набор wheel-файлов и установить его в чистом пользовательском профиле Windows 11. | В отчёте фактические результаты установки, DPAPI, второй блокировки, backup/restore и PowerShell-клиента. |
| NC-010 · Адаптер | После подтверждения контракта реализовать чтение одной сущности за интерфейсом `Source`. Проверить ошибки авторизации, лимиты, повторы и повреждённые ответы. | Контракт и сценарии восстановления подтверждены на согласованном контуре. Incremental и сверка удалений включаются только при доказанных гарантиях. |
| NC-012 · Приёмка | Повторить regression и замер на согласованном объёме. Пройти независимое ревью и сопоставить результаты с матрицей приёмки. | Гейты Windows и Naumen закрыты до производственного релиза. |

Начальная постановка для локальной модели:

> Прочитай AGENTS.md и HANDOVER.md. Выбери NC-010 Discovery при наличии разрешённых материалов или Windows-проверку NC-006 при наличии целевой среды. Подтверди входные данные и критерии выбранной задачи. Выполни один проверяемый шаг. Зафиксируй изменённые файлы, команды, фактические результаты и блокеры.

## Где читать дальше

| Область | Файл |
|---|---|
| Источник и границы контракта | [source.py](src/naumen_cache/source.py), [API Discovery](docs/api/naumen-discovery.md) |
| Атомарность и восстановление | [storage.py](src/naumen_cache/storage.py), [sync.py](src/naumen_cache/sync.py), [ADR-0006](docs/adr/ADR-0006-checkpoint-recovery.md) |
| API, CLI и UI | [Справочник API](docs/api/reference.md), [руководство](docs/user-guide/README.md) |
| План и критерии | [Roadmap](project/roadmap.md), [backlog](project/backlog.md), [матрица приёмки](project/acceptance-matrix.md) |
