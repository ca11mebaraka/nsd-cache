# Stage 01 — Storage Core

**Статус** PASS для локальной сборки. NC-004A, Backend/Storage, проверяющий Independent Reviewer.

SQLite получает версионированную схему, WAL, координируемую запись и раздельное конкурентное чтение. Raw JSON и проекция публикуются транзакционно. Тесты проверили rollback миграции, отказ несовместимой схемы и конкуренцию SQLite. Покрытие storage 93,4%.

[Код](../../../src/naumen_cache/storage.py) · [Схема](../../../docs/architecture/04-data-model.md) · [Тесты](../tests/QA.md) · [Ревью](../reviews/NC-012-independent-code-review.md)
