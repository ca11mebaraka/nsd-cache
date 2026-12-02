# Дорожная карта

| Этап | Контрольный результат | Владелец | Задачи |
|---|---|---|---|
| Foundation | Требования, дизайн, ADR, независимая оценка | Lead, Architect, Reviewer | NC-001, NC-002 |
| 00 — API Discovery | Внутренний контракт и подтверждение свойств реального источника | Integration | NC-003, NC-010 |
| 01 — Storage Core | Миграции, raw, проекции и единый writer | Backend/Storage | NC-004A |
| 02 — Synchronization | Full, incremental, продолжение и удаление | Backend/Storage | NC-004B |
| 03 — Backend API & CLI | Локальные REST, CLI и расписание | Lead/Backend | NC-005 |
| 04 — Web UI | Страницы управления, читающие данные backend | Frontend | NC-007 |
| 05 — Observability | Статус, журнал, аудит, метрики, диагностика | Lead/Backend | NC-005B |
| 06 — Maintenance & Security | Backup/restore, проверка целостности, bearer и DPAPI | Security & Reliability | NC-006 |
| 07 — Client Integrations | Примеры Python, PowerShell, Node.js и локальных агентов | Integration, Lead | NC-011 |
| 08 — Final Acceptance | Автоматические проверки, ревью, эксплуатационная готовность | QA, Technical Writer, Reviewer, Lead | NC-008, NC-009, NC-012 |

Первым проходит общий контракт мок-источника, затем хранение и синхронизация. UI, тестовые сценарии и обслуживание параллельно используют согласованные границы. Локальная техническая проверка и корпоративная приёмка имеют разные доказательства. Состояние этапов фиксируется в [отчётах](reports/).
