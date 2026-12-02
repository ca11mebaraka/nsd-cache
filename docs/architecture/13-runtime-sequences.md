# Последовательности

```mermaid
sequenceDiagram
  participant Operator as UI или расписание
  participant Engine as Sync Engine
  participant Source as Source
  participant DB as Storage
  Operator->>Engine: Запустить синхронизацию
  Engine->>DB: Прочитать состояние прохода
  Engine->>Source: Получить страницу фиксированного окна
  Source-->>Engine: Записи и token
  Engine->>DB: BEGIN, записи, проекции и checkpoint
  opt Последняя страница той же транзакции
    Engine->>DB: Watermark и согласование удалений
  end
  Engine->>DB: COMMIT
```

```mermaid
sequenceDiagram
  participant Operator
  participant CLI
  participant FS as Локальный каталог
  Operator->>CLI: Restore при остановленной службе
  CLI->>FS: Получить эксклюзивную аренду
  CLI->>FS: Прочитать и проверить backup
  CLI->>FS: Сохранить предыдущее состояние
  CLI->>FS: Атомарно заменить основную базу
  CLI-->>Operator: Путь предыдущей базы и результат
```
