# Состояние Naumen Cache 0.1.0

Дата проверки — 2 декабря 2026 г., Europe/Moscow. Предварительная сборка принята независимым ревью для локального режима чтения и явного тестового источника. Корпоративная приёмка требует подтверждения контракта установленного Naumen и Windows 11. [Требования, доказательства и статусы](acceptance-matrix.md)

## Доказательства

- 68 тестов прошли на Python 3.12.14 в Linux, включая Chromium и CLI. Один тест Windows DPAPI пропущен. Общее line coverage 89,02%, SQLite 93,4%, Sync 96,8%, обслуживание 91,2%. Ruff, mypy и TypeScript прошли. [Протокол QA](reports/tests/QA.md)
- Ревьюер отдельно подтвердил исправление восстановления после повреждения WAL, повторного появления записи с прежней версией, возобновления полного прохода и контроля доступа к каталогу состояния. [Независимое ревью](reports/reviews/NC-012-independent-code-review.md)
- Пакет приложения включает собранный UI. Проверена установка из локальных wheel-файлов на Linux. Собран предварительный автономный комплект для CPython 3.12 Windows x64, включая Windows-колесо pydantic-core и PowerShell-установщик. Запуск комплекта проверяется на целевой Windows.
- Python и Node.js получили одинаковые четыре синтетические записи через авторизованный локальный API. Запуск PowerShell-примера ожидает Windows.
- Синтетический тест QA обработал 20 000 записей за 1,132 с. p95 чтения 50 объектов на 200 запросах SQLite составил 1,243 мс. Это локальные замеры Linux без сетевого времени Naumen. [Методика замера](reports/tests/QA.md)

## Гейты

| Gate | Статус | Доказательство | Вывод или блокер | Проверяющий | Дата |
|---|---|---|---|---|---|
| 1 Requirements | PASS локально, BLOCKED для подключения | [Требования](../docs/requirements/traceability.md) | Нужен контракт установленного Naumen | Reviewer | 2026-12-02 |
| 2 Architecture | PASS mock | [Ревью архитектуры](reports/reviews/NC-002-architecture.md) | Транзакции, адаптер, writer и совместимость отражены в ADR | Reviewer | 2026-12-02 |
| 3 Implementation | PASS mock | [Ревью кода](reports/reviews/NC-012-independent-code-review.md) | Критичные замечания устранены | Reviewer | 2026-12-02 |
| 4 Automated Testing | PASS Linux, BLOCKED Windows и Naumen | [QA](reports/tests/QA.md) | HTTP-ошибки настоящего источника и Windows DPAPI требуют цели | QA / Reviewer | 2026-12-02 |
| 5 Security | PASS локально, BLOCKED для Windows и Naumen | [Ревью, восстановление и аудит](reports/reviews/NC-012-independent-code-review.md) | Runtime DPAPI, Windows ACL и полномочия Naumen проверяются в контуре | Reviewer | 2026-12-02 |
| 6 Documentation | PASS для сборки 0.1.0 | [Руководства](../README.md), [отчёты этапов](reports/stages/) | Команды, ссылки и smoke сверены | Technical Writer / Lead | 2026-12-02 |
| 7 Release Readiness | BLOCKED | [План Windows-установки](../docs/operations/installation.md), [матрица Naumen](../docs/api/naumen-discovery.md) | Целевые acceptance gates остаются открыты | QA / Reviewer | 2026-12-02 |

История задач и их владельцы находятся в [backlog](backlog.md), зависимости в [карте](dependency-map.md), решения в [ADR](../docs/adr/README.md), открытые риски в [реестре](risks.md). Протоколы передачи и срезы по этапам находятся в [отчётах этапов](reports/stages/).
