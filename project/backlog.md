# Backlog

Стадии задач обновляются при передаче доказательств. Статус DONE требует независимого ревью, тестов, документации и Git-коммита.

## NC-001 — Требования, проектное пространство и ADR

    Task ID: NC-001
    Title: Требования, проектное пространство и ADR
    Owner: Lead / Architect
    Reviewer: Independent Reviewer
    Priority: P0
    Dependencies: —
    Status: DONE

    Context: MASTER_TASK.md и текущий каталог
    Objective: Требования, проектное пространство и ADR
    Scope: Зафиксировать границы, интерфейсы, риски, дорожную карту и критерии
    Out of Scope: Изменения Kilo Code, интеграция с целевым Naumen

    Inputs: MASTER_TASK.md и текущий каталог
    Expected Outputs: Зафиксировать границы, интерфейсы, риски, дорожную карту и критерии

    Files Allowed To Change: AGENTS.md, MASTER_TASK.md, docs/architecture/, docs/adr/, docs/requirements/, project/
    Architecture Constraints: Контракт источника и независимость ядра от UI

    Acceptance Criteria: Дизайн покрывает этапы и критические транзакции
    Required Tests: Проверка структуры и связей документов
    Definition of Done: Дизайн зафиксирован в Git и передан на NC-002

## NC-002 — Независимая оценка архитектуры и реализации

    Task ID: NC-002
    Title: Независимая оценка архитектуры и реализации
    Owner: Independent Reviewer
    Reviewer: Lead
    Priority: P0
    Dependencies: NC-001, повтор после реализации
    Status: DONE

    Context: ADR, дифф, результаты тестов и матрица
    Objective: Независимая оценка архитектуры и реализации
    Scope: Проверить архитектурные гейты, безопасность и критерии
    Out of Scope: Правки реализации

    Inputs: ADR, дифф, результаты тестов и матрица
    Expected Outputs: Проверить архитектурные гейты, безопасность и критерии

    Files Allowed To Change: project/reports/reviews/
    Architecture Constraints: Отдельный проверяющий по отношению к авторам кода

    Acceptance Criteria: Замечания классифицированы и имеют доказательства
    Required Tests: Инспекция кода и воспроизводимые проверки
    Definition of Done: Открытые BLOCKER/CRITICAL препятствуют приёмке

## NC-003 — Внутренний контракт источника и mock

    Task ID: NC-003
    Title: Внутренний контракт источника и mock
    Owner: Integration
    Reviewer: Independent Reviewer
    Priority: P0
    Dependencies: NC-001
    Status: DONE

    Context: ADR-0002/0005, нормализованная запись и окно
    Objective: Внутренний контракт источника и mock
    Scope: Реализовать заменяемый интерфейс и воспроизводимые синтетические данные
    Out of Scope: Использование токенов или предположенных URL целевого Naumen

    Inputs: ADR-0002/0005, нормализованная запись и окно
    Expected Outputs: Реализовать заменяемый интерфейс и воспроизводимые синтетические данные

    Files Allowed To Change: src/naumen_cache/source.py, tests/test_source.py, docs/api/naumen-discovery.md
    Architecture Constraints: Стабильный token и фиксированная верхняя граница

    Acceptance Criteria: Одинаковые параметры воспроизводят страницу после повтора
    Required Tests: Контракт страниц, фильтрация, дубли, недопустимый token
    Definition of Done: Тесты выполнены, discovery отмечает подтверждённые возможности

## NC-004A — SQLite, миграции и проекции

    Task ID: NC-004A
    Title: SQLite, миграции и проекции
    Owner: Backend/Storage
    Reviewer: Independent Reviewer
    Priority: P0
    Dependencies: NC-001
    Status: DONE

    Context: ADR-0003/0004, типы записи
    Objective: SQLite, миграции и проекции
    Scope: Схема, индексы, миграции, raw, проекции и reader/writer
    Out of Scope: Поиск произвольным SQL

    Inputs: ADR-0003/0004, типы записи
    Expected Outputs: Схема, индексы, миграции, raw, проекции и reader/writer

    Files Allowed To Change: src/naumen_cache/storage.py, тесты Storage
    Architecture Constraints: WAL и пакетные транзакции с единым writer

    Acceptance Criteria: Список читается во время работы writer, ошибочный пакет откатывается
    Required Tests: Миграция, дубли, SQLITE_BUSY, rollback
    Definition of Done: Схема и проверка целостности документированы

## NC-004B — Full, incremental, recovery и удаления

    Task ID: NC-004B
    Title: Full, incremental, recovery и удаления
    Owner: Backend/Storage
    Reviewer: Independent Reviewer
    Priority: P0
    Dependencies: NC-003, NC-004A
    Status: DONE

    Context: ADR-0005/0006, интерфейсы Source и Storage
    Objective: Full, incremental, recovery и удаления
    Scope: Реализовать два режима и безопасное продолжение
    Out of Scope: Чтение неподтверждённого сетевого источника

    Inputs: ADR-0005/0006, интерфейсы Source и Storage
    Expected Outputs: Реализовать два режима и безопасное продолжение

    Files Allowed To Change: src/naumen_cache/sync.py, тесты Storage/Sync
    Architecture Constraints: Checkpoint записывается вместе с данными, завершение фиксирует верхнюю границу

    Acceptance Criteria: Повтор пакета идемпотентен, удаление требует полного авторитетного обхода
    Required Tests: Отказы до/после commit, одинаковые метки, изменения, завершение и повтор
    Definition of Done: Тесты сценариев пройдены, ограничения источника описаны

## NC-005 — REST, CLI и планировщик

    Task ID: NC-005
    Title: REST, CLI и планировщик
    Owner: Lead / Backend
    Reviewer: Independent Reviewer
    Priority: P1
    Dependencies: NC-004B, NC-006
    Status: DONE

    Context: Контракты Storage, Engine и локальной безопасности
    Objective: REST, CLI и планировщик
    Scope: Чтение, операции управления, CLI, расписание
    Out of Scope: Удалённая публикация службы

    Inputs: Контракты Storage, Engine и локальной безопасности
    Expected Outputs: Чтение, операции управления, CLI, расписание

    Files Allowed To Change: src/naumen_cache/, docs/api/reference.md, тесты API
    Architecture Constraints: Один диспетчер и одна служба под эксклюзивным lock

    Acceptance Criteria: Клиенты чтения и управления видят подтверждённые результаты
    Required Tests: HTTP auth, ограничения параметров, CLI и конкурентный запуск
    Definition of Done: Маршруты и команды проверены, тестовые результаты сохранены

## NC-005B — Наблюдаемость

    Task ID: NC-005B
    Title: Наблюдаемость
    Owner: Lead / Backend
    Reviewer: Independent Reviewer
    Priority: P1
    Dependencies: NC-005
    Status: DONE

    Context: Статусы, события и документация интерфейсов
    Objective: Наблюдаемость
    Scope: Журнал, статистика, метрики, аудит и диагностика
    Out of Scope: Внешняя телеметрия

    Inputs: Статусы, события и документация интерфейсов
    Expected Outputs: Журнал, статистика, метрики, аудит и диагностика

    Files Allowed To Change: src/naumen_cache/, тесты API, docs/architecture/11-observability.md
    Architecture Constraints: Логи не раскрывают секреты и raw JSON

    Acceptance Criteria: Оператор видит результат прохода и действия управления
    Required Tests: Запись аудита, панель статуса и проверка отсутствия секретов
    Definition of Done: Поля и операционные сценарии документированы

## NC-006 — Аутентификация, DPAPI, backup и restore

    Task ID: NC-006
    Title: Аутентификация, DPAPI, backup и restore
    Owner: Security & Reliability
    Reviewer: Independent Reviewer
    Priority: P0
    Dependencies: NC-004A
    Status: BLOCKED

    Context: ADR-0007/0008 и интерфейсы хранилища
    Objective: Аутентификация, DPAPI, backup и restore
    Scope: Секрет, lease, резервная копия, restore, integrity
    Out of Scope: Восстановление поверх открытой базы и изменение админских прав

    Inputs: ADR-0007/0008 и интерфейсы хранилища
    Expected Outputs: Секрет, lease, резервная копия, restore, integrity

    Files Allowed To Change: Модули безопасности/копирования, тесты и docs/security/
    Architecture Constraints: Windows current-user DPAPI и верификация перед заменой

    Acceptance Criteria: Копия содержит WAL-данные, повреждение отклоняется без замены
    Required Tests: Создание/проверка/restore, конфликт активной службы, тест Windows
    Definition of Done: Тесты доступной среды сохранены, Windows учтён в NC-012

## NC-007 — React Admin UI

    Task ID: NC-007
    Title: React Admin UI
    Owner: Frontend
    Reviewer: Independent Reviewer
    Priority: P1
    Dependencies: NC-005
    Status: DONE

    Context: REST API и UX-маршруты
    Objective: React Admin UI
    Scope: Обзор, сущности, синхронизация, настройки, модель и обслуживание
    Out of Scope: Встроенные фиктивные данные и отправка токена внешним адресатам

    Inputs: REST API и UX-маршруты
    Expected Outputs: Обзор, сущности, синхронизация, настройки, модель и обслуживание

    Files Allowed To Change: frontend/, связанная документация
    Architecture Constraints: Строгий TypeScript, same-origin API

    Acceptance Criteria: Основные действия видны в API, предусмотрены loading/error/empty
    Required Tests: Сборка TypeScript и Playwright против службы
    Definition of Done: Все страницы проверены, ошибки отображаются оператору

## NC-008 — Документация для оператора, разработчика и сопровождения

    Task ID: NC-008
    Title: Документация для оператора, разработчика и сопровождения
    Owner: Technical Writer
    Reviewer: Independent Reviewer
    Priority: P1
    Dependencies: NC-001, NC-005, NC-006, NC-007
    Status: DONE

    Context: Рабочие команды, примеры и отчёты
    Objective: Документация для оператора, разработчика и сопровождения
    Scope: Описать установку, эксплуатацию, модель, API, диагностику и восстановление
    Out of Scope: Утверждения о непроверенных функциях

    Inputs: Рабочие команды, примеры и отчёты
    Expected Outputs: Описать установку, эксплуатацию, модель, API, диагностику и восстановление

    Files Allowed To Change: docs/, project/ без progress.md и reports/
    Architecture Constraints: Ссылаться на фактические команды и актуальную схему

    Acceptance Criteria: Основные сценарии представлены однозначно и покрыты отчётами
    Required Tests: Проверка локальных ссылок и команд
    Definition of Done: Соответствие реализации подтверждено диффом

## NC-009 — Контрактные, интеграционные, негативные и E2E-проверки

    Task ID: NC-009
    Title: Контрактные, интеграционные, негативные и E2E-проверки
    Owner: QA
    Reviewer: Independent Reviewer
    Priority: P0
    Dependencies: NC-003–NC-007
    Status: DONE

    Context: Тестовая стратегия и матрица
    Objective: Контрактные, интеграционные, негативные и E2E-проверки
    Scope: Запуск линтинга, типизации, тестов, coverage и контрольной нагрузки
    Out of Scope: Доступ к боевым данным

    Inputs: Тестовая стратегия и матрица
    Expected Outputs: Запуск линтинга, типизации, тестов, coverage и контрольной нагрузки

    Files Allowed To Change: tests/, E2E-тесты, project/reports/tests/
    Architecture Constraints: Изолированные данные и повторяемые команды

    Acceptance Criteria: Проверки фиксируют реальные результаты и ограничения
    Required Tests: Ruff, mypy, pytest, npm build, Playwright, нагрузочный smoke
    Definition of Done: Результаты воспроизводимы, стадию проверяет независимый агент

## NC-010 — Подтверждённый контракт Naumen и боевой адаптер

    Task ID: NC-010
    Title: Подтверждённый контракт Naumen и боевой адаптер
    Owner: Integration
    Reviewer: Independent Reviewer
    Priority: P0
    Dependencies: NC-003, материалы целевой установки и подтверждённый доступ
    Status: BLOCKED

    Context: Внутренняя документация, версия и безопасный тестовый доступ
    Objective: Подтверждённый контракт Naumen и боевой адаптер
    Scope: Подтвердить возможности и реализовать адаптер под выданные права
    Out of Scope: Подбор endpoint, отключение TLS, обход полномочий

    Inputs: Внутренняя документация, версия и безопасный тестовый доступ
    Expected Outputs: Подтвердить возможности и реализовать адаптер под выданные права

    Files Allowed To Change: docs/api/naumen-discovery.md, адаптер и контракты
    Architecture Constraints: Возможности включать только после подтверждения гарантий

    Acceptance Criteria: Каждая возможность подтверждена безопасным тестом и документацией
    Required Tests: 401/403/429/5xx, rate limit, retry, JSON, пагинация и удаление
    Definition of Done: Проверено в целевой среде без публикации секретов

## NC-011 — Локальные интеграции потребителей

    Task ID: NC-011
    Title: Локальные интеграции потребителей
    Owner: Lead / Integration
    Reviewer: Independent Reviewer
    Priority: P2
    Dependencies: NC-005
    Status: BLOCKED

    Context: REST, синтетический набор и local token
    Objective: Локальные интеграции потребителей
    Scope: Примеры Python, PowerShell, Node.js и локального AI-агента
    Out of Scope: Внешний inference endpoint и передача образцов наружу

    Inputs: REST, синтетический набор и local token
    Expected Outputs: Примеры Python, PowerShell, Node.js и локального AI-агента

    Files Allowed To Change: examples/, docs/user-guide/
    Architecture Constraints: Loopback и bearer из локального ввода

    Acceptance Criteria: Каждый клиент читает синтетическую запись или состояние
    Required Tests: Smoke через HTTP и статическая проверка примеров
    Definition of Done: Примеры и проверенные ограничения документированы

## NC-012 — Финальные гейты, поставка и эксплуатационная приёмка

    Task ID: NC-012
    Title: Финальные гейты, поставка и эксплуатационная приёмка
    Owner: Lead / QA
    Reviewer: Independent Reviewer
    Priority: P0
    Dependencies: NC-002, NC-008, NC-009, NC-011; для боевой приёмки NC-010 и Windows 11
    Status: BLOCKED

    Context: Все свидетельства, целевая среда и локальный набор зависимостей
    Objective: Финальные гейты, поставка и эксплуатационная приёмка
    Scope: Сборка, regression, аудит документации, критерии выпуска
    Out of Scope: Объявление production-релиза без требуемых доказательств

    Inputs: Все свидетельства, целевая среда и локальный набор зависимостей
    Expected Outputs: Сборка, regression, аудит документации, критерии выпуска

    Files Allowed To Change: README.md, CHANGELOG.md, scripts/, project/reports/
    Architecture Constraints: SemVer, ветка main работоспособна, нет секретов

    Acceptance Criteria: Выполнены проверяемые задачи целевого профиля поставки
    Required Tests: Локальная сборка и clean install Windows со штатной учётной записью
    Definition of Done: В отчёте явно указаны пропуски и blockers

NC-006 закрывается после запуска DPAPI и Windows-ветвей блокировки и восстановления. Linux-реализация принята.
NC-011 закрывается после запуска PowerShell-примера на целевой платформе. Python и Node.js проверены.
NC-012 закрывается после эксплуатационной приёмки. Независимое ревью и локальные гейты пройдены.
