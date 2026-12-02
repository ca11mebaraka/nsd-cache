# Установка на Windows 11

Понадобятся Python 3.12 с локальным Python Launcher для `py -3.12`, PowerShell и доступ на запись в пользовательский каталог. Сборка требует Node.js, npm, uv и Python 3.12 в `PATH`. Оператору готового автономного пакета достаточно Python и PowerShell.

## Подготовить автономный пакет

Соберите пакет в разрешённой среде для архитектуры целевой Windows 11. npm и uv используют зафиксированные lock-файлы. Если в контуре требуется внутреннее зеркало, подготовьте доверенный кэш или согласуйте lock-файлы и настройки зеркала перед загрузкой зависимостей.

```powershell
.\scripts\build.ps1 -Bundle dist/offline
```

Сценарий собирает UI, создаёт колесо приложения и загружает зафиксированные совместимые wheel-файлы. Переносится весь `dist/offline`, включая `runtime-requirements.txt` и `install.ps1`. Сборка Windows и автономная установка входят в приёмку целевой среды.

## Установить и запустить

В каталоге пакета выполните команду под пользователем, который будет запускать приложение.

```powershell
.\install.ps1
$python = Join-Path $env:LOCALAPPDATA 'NaumenCacheApp/.venv/Scripts/python.exe'
& $python -m naumen_cache --version
& $python -m naumen_cache serve
```

В другом локальном терминале этой же учётной записи получите токен и откройте UI по адресу `http://127.0.0.1:8876`.

```powershell
$python = Join-Path $env:LOCALAPPDATA 'NaumenCacheApp/.venv/Scripts/python.exe'
& $python -m naumen_cache init-token
& $python -m naumen_cache status
```

`init-token` выводит секрет в терминал. Выполняйте его в закрытой сессии без сохранения вывода. Данные и конфигурация находятся отдельно от установленных пакетов. См. [настройку и запуск](configuration.md) и [резервное копирование](backup-restore.md).
