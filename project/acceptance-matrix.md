# Матрица приёмки

Итоговые результаты и команды проверок фиксируются в [отчётах тестов](reports/tests/), [ревью](reports/reviews/) и [отчётах этапов](reports/stages/). Внутренние проверки с mock выполняются независимо от наличия корпоративной среды.

| ID | Проверяемый результат | Требования | Доказательство | Статус |
|---|---|---|---|---|
| A-01 | Документы и ADR существуют, режим источника выбирается явно, Kilo Code не меняется | FR-001, CON-001, CON-002 | Структура репозитория, stage 00 | PASS mock/Linux |
| A-02 | Migration с нуля, ограничение схемы и безопасная пакетная запись | FR-002, NFR-002, CON-004 | Storage integration и fault injection | PASS mock/Linux |
| A-03 | Полный проход по нескольким пакетам, обычное чтение с WAL | FR-002, FR-003, NFR-002 | Mock, Storage, Sync integration | PASS mock/Linux |
| A-04 | Успех incremental после baseline, одинаковые метки, повтор страницы | FR-004, NFR-002 | Source contract и Sync tests | PASS mock/Linux |
| A-05 | Сбой посреди прохода, продолжение с checkpoint, корректное reconciliation | FR-003, FR-004, FR-005 | Fault injection, replay и Delete tests | PASS mock/Linux |
| A-06 | Авторизованное чтение и запуск через HTTP/CLI, валидация, управление расписанием | FR-006, FR-007, SEC-001, SEC-004 | HTTP integration, CLI smoke | PASS mock/Linux |
| A-07 | UI читает реальные ответы, запускает sync и показывает результат, сохраняет настройки, выполняет backup и integrity | FR-008 | Playwright с временным рабочим каталогом | PASS mock/Linux |
| A-08 | Оператор видит статус, аудит, историю, метрики и безопасные диагностические данные | FR-009, SEC-003 | HTTP и проверка сообщений | PASS mock/Linux |
| A-09 | SQLite backup содержит committed WAL, невалидные файлы отклоняются, валидная копия возвращает данные | FR-010, NFR-002, SEC-003 | Maintenance tests и runbook | PASS mock/Linux |
| A-10 | Примеры вызывают API по loopback с bearer и обрабатывают сбой HTTP | FR-011 | Smoke доступных runtime | PASS Python/Node.js, BLOCKED PowerShell |
| A-11 | README, API и guides соответствуют командам, Git содержит решения и ревью | FR-012, NFR-005 | Documentation audit и Git log | PASS mock/Linux |
| A-12 | Линтинг, типизация, regression, нагрузка, покрытие | NFR-004, NFR-006, SEC-001 | Ruff, mypy, pytest, Playwright, benchmark | PASS mock/Linux |
| A-13 | Windows 11 без admin, offline startup, DPAPI и целевой Naumen | FR-001, NFR-001, NFR-003, CON-002, CON-003, SEC-002 | BLOCKED без целевой среды и подтверждённого контракта | BLOCKED |
