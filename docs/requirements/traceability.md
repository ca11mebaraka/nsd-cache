# Трассировка требований

Статусы доказательств обновляются в [матрице приёмки](../../project/acceptance-matrix.md) и [отчётах](../../project/reports/).

| Requirement | Component | Task | Test | Status |
|---|---|---|---|---|
| FR-001, CON-002 | Source | NC-003, NC-010 | Контракт mock, проверка установки Naumen | Производственный контракт BLOCKED |
| FR-002, NFR-002 | Storage | NC-004A | Миграция, пакетный rollback, WAL и конкуренция | См. A-02, A-05 |
| FR-003, FR-004, FR-005 | Sync Engine | NC-004B | Full, incremental, границы, восстановление, удаление | См. A-03–A-05 |
| FR-006, FR-007 | REST, CLI и scheduler | NC-005 | HTTP/CLI, валидация, управление | См. A-06 |
| FR-008 | React UI | NC-007 | Playwright с backend | См. A-07 |
| FR-009 | Observability | NC-005B | Метрики, история, аудит, диагностика | См. A-08 |
| FR-010 | Maintenance | NC-006 | SQLite backup/restore, невалидные файлы | См. A-09 |
| FR-011 | Client integrations | NC-011 | Синтетическая запись через каждый пример | См. A-10 |
| FR-012 | Documentation | NC-008 | Проверка команд, ссылок, соответствия коду | См. A-11 |
| NFR-001, NFR-003 | Deployment | NC-012 | Чистая установка Windows из локальных пакетов | Windows BLOCKED |
| NFR-004, NFR-005, NFR-006 | Engineering verification | NC-002, NC-009, NC-012 | Линтеры, покрытие, Playwright, нагрузка, независимое ревью | См. A-11–A-13 |
| CON-001, CON-003 | Deployment, Source | NC-001, NC-010 | Проверка ограничений окружения | См. A-01, A-13 |
| CON-004 | Maintenance, Storage | NC-004A, NC-006 | Отказ неподдерживаемой схемы, копия перед заменой | См. A-02, A-09 |
| SEC-001, SEC-002, SEC-003, SEC-004 | Security | NC-006, NC-009 | Bearer, loopback, токен, DPAPI, журналы | См. A-09, A-12 |
