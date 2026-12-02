# Naumen Cache

Локальный кеш Naumen Service Desk для Windows 11 и Python 3.12. SQLite хранит исходный JSON и выделенные поля для чтения. FastAPI предоставляет локальный API, CLI и административный интерфейс React.

Сборка 0.1.0 поддерживает режим чтения и явный тестовый режим `mock` с синтетическими записями. Подключение к конкретной установке Naumen ожидает подтверждённого контракта API. [Матрица возможностей и запрос на уточнение](docs/api/naumen-discovery.md)

## Запуск из исходников

Нужны Python 3.12, uv, Node.js 22+ и Git. Установка зависимостей использует реестры, настроенные в корпоративном контуре. Команды запускаются из корня проекта.

```powershell
uv sync --locked --python 3.12
npm --prefix frontend ci
npm --prefix frontend run build
uv run naumen-cache --data-dir state init-token
uv run naumen-cache --data-dir state serve --source mock
```

Откройте `http://127.0.0.1:8876` и введите локальный токен, показанный командой `init-token`. В разделе «Синхронизация» можно запустить полный обход сущности `requests`. На Windows токен хранится с шифрованием DPAPI текущего пользователя. Каталог `state` здесь задан явно для демонстрации. При обычном запуске используется каталог в профиле пользователя.

Для синхронизации и чтения из CLI при запущенном сервере:

```powershell
uv run naumen-cache --data-dir state sync requests full
uv run naumen-cache --data-dir state runs
uv run naumen-cache --data-dir state objects requests
uv run naumen-cache --data-dir state backup
```

`sync` ставит операцию в очередь. Перед чтением результата дождитесь статуса `completed` в журнале проходов. Полный проход создаёт базовую отметку для последующего инкрементального прохода.

## Проверки

```powershell
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked pytest --cov=naumen_cache --cov-report=term-missing
npm --prefix frontend run build
```

Результаты проверок и границы приёмки задокументированы в [отчётах проекта](project/progress.md). В Windows можно собрать автономный набор колес и установщик с помощью `scripts/build.ps1`. На целевой машине `install.ps1` использует локальные файлы пакетов. Инструкция и журнал изменений [в руководстве эксплуатации](docs/operations/installation.md) и [CHANGELOG](CHANGELOG.md).

## Документация

- [Передача проекта локальной модели](HANDOVER.md) и [инструкции для агента](AGENTS.md)
- [Архитектура](docs/architecture/00-overview.md) и [решения ADR](docs/adr/)
- [Требования и критерии приёмки](docs/requirements/traceability.md)
- [Справочник API](docs/api/reference.md) и [примеры клиентов](examples/)
- [Резервное копирование и восстановление](docs/architecture/12-backup-recovery.md)
