# Зависимости задач

```mermaid
flowchart TD
  NC001[NC-001 Требования и дизайн] --> NC002[NC-002 Ревью]
  NC002 --> NC003[NC-003 Контракт источника]
  NC002 --> NC004A[NC-004A Storage]
  NC003 --> NC004B[NC-004B Sync]
  NC004A --> NC004B
  NC004A --> NC006[NC-006 Security and maintenance]
  NC004B --> NC005[NC-005 REST, scheduler and CLI]
  NC006 --> NC005
  NC005 --> NC007[NC-007 UI]
  NC005 --> NC005B[NC-005B Observability]
  NC005 --> NC011[NC-011 Clients]
  NC007 --> NC009[NC-009 Verification]
  NC005B --> NC009
  NC011 --> NC009
  NC009 --> NC012[NC-012 Acceptance]
  NC003 --> NC010[NC-010 Production contract]
  NC010 -. "Корпоративная приёмка" .-> NC012
  NC005 --> NC008[NC-008 Documentation]
  NC008 --> NC012
```
