import { ChevronLeft, ChevronRight, CircleAlert, CircleCheck, Info, LoaderCircle } from "lucide-react";
import type { ReactNode } from "react";
import type { SyncRun } from "./api";

export function formatCount(value: number): string {
  return new Intl.NumberFormat("ru-RU").format(value);
}

export function formatTime(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat("ru-RU", {
    day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit",
  }).format(date);
}

export function Notice({ children, tone = "info" }: {
  children: ReactNode;
  tone?: "info" | "error" | "success";
}) {
  const Icon = tone === "error" ? CircleAlert : tone === "success" ? CircleCheck : Info;
  return <div className={`notice notice-${tone}`} role={tone === "error" ? "alert" : "status"}>
    <Icon aria-hidden="true" size={18} />
    <div>{children}</div>
  </div>;
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>;
}

export function Loading() {
  return <div className="empty loading" role="status"><LoaderCircle aria-hidden="true" size={17} /> Загрузка…</div>;
}

export function StatusPill({ status }: { status: string }) {
  const statuses: Record<string, [string, string]> = {
    completed: ["Завершён", "success"],
    running: ["Выполняется", "info"],
    failed: ["Ошибка", "error"],
    abandoned: ["Прерван", "neutral"],
  };
  const [label, tone] = statuses[status] ?? [status, "neutral"];
  return <span className={`pill pill-${tone}`}><i aria-hidden="true" />{label}</span>;
}

export function RunTable({ runs, compact = false }: { runs: SyncRun[]; compact?: boolean }) {
  if (!runs.length) return <Empty>Запусков пока нет.</Empty>;
  return <div className="table-scroll">
    <table>
      <thead><tr>
        <th scope="col">Сущность</th><th scope="col">Режим</th><th scope="col">Результат</th>
        <th scope="col">Начало</th>
        {!compact && <><th scope="col">Записей</th><th scope="col">Сведения</th></>}
      </tr></thead>
      <tbody>{runs.map((run) => <tr key={run.id}>
        <td className="table-key">{run.entity}</td>
        <td>{run.mode === "full" ? "Полный" : "Инкрементальный"}</td>
        <td><StatusPill status={run.status} /></td>
        <td>{formatTime(run.started_at)}</td>
        {!compact && <><td>{formatCount(run.records)}</td><td>{run.error ?? "—"}</td></>}
      </tr>)}</tbody>
    </table>
  </div>;
}

export function Pagination({ offset, size, more, onChange }: {
  offset: number;
  size: number;
  more: boolean;
  onChange: (offset: number) => void;
}) {
  return <div className="pagination">
    <button className="button secondary" onClick={() => onChange(offset - size)} disabled={!offset}>
      <ChevronLeft aria-hidden="true" size={15} /> Предыдущая
    </button>
    <span>Страница {Math.floor(offset / size) + 1}</span>
    <button className="button secondary" onClick={() => onChange(offset + size)} disabled={!more}>
      Следующая <ChevronRight aria-hidden="true" size={15} />
    </button>
  </div>;
}

export function Panel({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) {
  return <section className="panel" aria-label={title}>
    <div className="panel-heading"><h2>{title}</h2>{action}</div>
    {children}
  </section>;
}
