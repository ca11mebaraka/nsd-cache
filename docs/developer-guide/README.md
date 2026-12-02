# Руководство разработчика

Используйте Python 3.12, uv, Node.js и npm. Lock-файлы позволяют воспроизвести окружение. Для корпоративной сборки используйте согласованный кеш зависимостей или зеркало.

```text
uv sync --locked --python 3.12
npm --prefix frontend ci
npm --prefix frontend run build
uv run naumen-cache --data-dir state/demo serve --source mock
```

В другом локальном терминале используйте тот же каталог для получения токена, чтения состояния и ручной синхронизации.

```text
uv run naumen-cache --data-dir state/demo init-token
uv run naumen-cache --data-dir state/demo entities
uv run naumen-cache --data-dir state/demo sync requests full
uv run naumen-cache --data-dir state/demo runs
```

| Каталог | Назначение |
|---|---|
| `src/naumen_cache/` | Python-приложение, источник, SQLite, синхронизация, безопасность и CLI |
| `frontend/` | React и типизированный API-клиент |
| `tests/` | Python и Playwright |
| `examples/` | Потребители локального API |
| `scripts/` | Сборка и автономная установка Windows |
| `docs/` | Контракты и инструкции |
| `project/` | Управление задачами и свидетельства |

Подключайте реализации источника по [контракту](../architecture/06-api-adapter.md). Сетевую интеграцию начинайте после подтверждения [API Discovery](../api/naumen-discovery.md). Для обратимых изменений миграции проверяют версию и ограничения схемы. Новую версию схемы добавляйте отдельной миграцией и сохраните совместимый тест существующей базы. Работа с Kilo Code использует существующую конфигурацию инструмента и модели.

Перед передачей изменений запустите команды из [тестовой стратегии](../testing/README.md). Связь между задачами и критериями находится в [матрице требований](../requirements/traceability.md).
