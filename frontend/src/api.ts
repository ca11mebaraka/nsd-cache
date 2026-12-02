export type Json = null | boolean | number | string | Json[] | { [key: string]: Json };
export type JsonObject = { [key: string]: Json };

export interface Scheduler {
  enabled: boolean;
  interval_seconds: number;
}

export interface EntityStats {
  entity: string;
  active: number;
  deleted: number;
  watermark: string | null;
}

export interface Status {
  source: string;
  entities: EntityStats[];
  pending_runs: number;
  schema_version: number | null;
  journal_mode: string;
  scheduler: Scheduler;
  sync_active: boolean;
}

export interface Settings {
  source: string;
  entities: string[];
  scheduler: Scheduler;
}

export interface CacheObject {
  entity: string;
  id: string;
  updated_at: string;
  deleted: boolean;
  payload: JsonObject;
  projection: JsonObject;
}

export type SyncMode = "full" | "incremental";

export interface SyncRun {
  id: string | number;
  entity: string;
  mode: SyncMode;
  status: string;
  since: string | null;
  until: string;
  pages: number;
  records: number;
  started_at: string;
  finished_at: string | null;
  error: string | null;
}

export interface IntegrityResult {
  ok: boolean;
  messages: string[];
}

export interface ModelInfo {
  schema_version: number;
  fields: Record<string, string>;
}

export interface Diagnostics {
  version: string;
  sqlite_version: string;
  schema_version: number;
  journal_mode: string;
  sync_active: boolean;
  source: string;
  frontend_available: boolean;
}

interface Items<T> {
  items: T[];
}

export interface AuditEvent {
  at: string;
  event: string;
  entity?: string;
  mode?: string;
  outcome?: string;
  file?: string;
}

export class ApiError extends Error {
  constructor(public readonly status: number, message: string) {
    super(message);
  }
}

function errorMessage(status: number, detail: unknown): string {
  if (status === 401 || status === 403) return "Проверьте токен доступа.";
  if (detail === "source is disabled") return "Источник отключён.";
  if (detail === "a synchronization is in progress") return "Синхронизация уже выполняется.";
  if (detail === "entity not found in source") return "Сущность отсутствует в источнике.";
  if (detail === "source does not support incremental sync") return "Источник не поддерживает инкрементальную синхронизацию.";
  if (typeof detail === "string" && status < 500) return detail;
  if (status === 409) return "Операция недоступна в текущем состоянии.";
  if (status === 422) return "Проверьте значения полей.";
  return `Ошибка API (HTTP ${status}).`;
}

export class Api {
  constructor(private readonly token: string) {}

  private async request<T>(path: string, method = "GET", data?: object): Promise<T> {
    const headers: Record<string, string> = {
      Accept: "application/json",
      Authorization: `Bearer ${this.token}`,
    };
    if (data) headers["Content-Type"] = "application/json";
    let response: Response;
    try {
      response = await fetch(`/api/v1${path}`, {
        method,
        headers,
        body: data ? JSON.stringify(data) : undefined,
        cache: "no-store",
        credentials: "same-origin",
      });
    } catch {
      throw new Error("Связь с локальным API потеряна. Проверьте, запущена ли служба.");
    }
    const result: unknown = await response.json().catch(() => undefined);
    if (!response.ok) {
      const detail = result && typeof result === "object" && "detail" in result
        ? result.detail
        : undefined;
      throw new ApiError(response.status, errorMessage(response.status, detail));
    }
    if (result === undefined) throw new Error("API вернул ответ в неподдерживаемом формате.");
    return result as T;
  }

  status() { return this.request<Status>("/status"); }
  entities() { return this.request<Items<string>>("/entities"); }

  objects(entity: string, limit: number, offset: number, includeDeleted: boolean) {
    const query = new URLSearchParams({
      limit: String(limit),
      offset: String(offset),
      include_deleted: String(includeDeleted),
    });
    return this.request<Items<CacheObject>>(
      `/entities/${encodeURIComponent(entity)}/objects?${query}`,
    );
  }

  runs() { return this.request<Items<SyncRun>>("/runs"); }
  sync(entity: string, mode: SyncMode, restart: boolean) {
    return this.request<{ status: string }>("/sync", "POST", { entity, mode, restart });
  }

  settings() { return this.request<Settings>("/settings"); }
  updateSettings(settings: Scheduler) { return this.request<Settings>("/settings", "PUT", settings); }
  diagnostics() { return this.request<Diagnostics>("/diagnostics"); }
  model() { return this.request<ModelInfo>("/model"); }
  audit() { return this.request<Items<AuditEvent>>("/audit"); }
  backup() { return this.request<{ file: string }>("/maintenance/backup", "POST"); }
  integrity() { return this.request<IntegrityResult>("/maintenance/integrity"); }
}
