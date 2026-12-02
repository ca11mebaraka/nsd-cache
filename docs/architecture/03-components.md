# Компоненты службы

```mermaid
flowchart TD
  HTTP[FastAPI] --> Core[Управление синхронизацией]
  Scheduler[Планировщик] --> Core
  Core --> Engine[Sync Engine]
  Engine --> Source[Source protocol]
  Engine --> Storage[Storage]
  Storage --> Projection[Проекция]
  Storage --> SQLite[(SQLite)]
  HTTP --> Storage
  Maintenance[Обслуживание] --> SQLite
  HTTP --> Policy[Авторизация]
```

В точке запуска соединяются конфигурация, выбранный источник, хранилище, HTTP и фоновый диспетчер. Ядро работает с интерфейсом источника. Storage владеет миграциями, запросами и транзакциями. Projection Engine извлекает поля без сетевых обращений. HTTP и планировщик используют один диспетчер, чтобы не запустить конкурирующий проход. Обслуживание проверяет владельца базы перед заменой файла.
