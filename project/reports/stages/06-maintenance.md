# Stage 06 — Maintenance & Security

**Статус** PASS Linux, BLOCKED Windows runtime. NC-006, Security & Reliability, проверяющий Independent Reviewer.

Проверены bearer, частный рабочий каталог, блокировка процессов, hot backup SQLite, хеш, несовместимая схема и остановленное восстановление. Перед открытием текущей БД restore сохраняет исходные байты базы и необходимые журналы. Тест с повреждённым WAL подтвердил сохранение этих байтов. Покрытие maintenance 91,2%.

Реальная Windows-блокировка, DPAPI, наследование ACL и восстановление проверяются на Windows 11 в пользовательском профиле.

[Безопасность](../../../docs/security/README.md) · [Восстановление](../../../docs/operations/backup-restore.md) · [Ревью](../reviews/NC-012-independent-code-review.md)
