import {
  Activity, ArrowRight, Clock3, Database, Download, Layers3, Play,
  RefreshCcw, ShieldCheck, TimerReset,
} from "lucide-react";
import { useCallback, useState } from "react";
import type { FormEvent } from "react";
import type { Api, CacheObject, IntegrityResult, JsonObject, Status, SyncMode } from "./api";
import { Empty, Loading, Notice, Pagination, Panel, RunTable, formatCount, formatTime } from "./components";
import { asError, useResource } from "./use-resource";

export function SourceName({ source }: { source: string }) {
  if (source === "mock") return "Тестовый источник";
  if (source === "none") return "Источник отключён";
  return source;
}

export function Overview({ api, status }: { api: Api; status: Status }) {
  const loadRuns = useCallback(() => api.runs(), [api]);
  const runs = useResource(loadRuns, 5000);
  const recent = runs.data?.items.slice(0, 5) ?? [];
  const last = runs.data?.items.find((run) => run.status === "completed");
  const count = status.entities.reduce((total, entity) => total + entity.active, 0);
  const removed = status.entities.reduce((total, entity) => total + entity.deleted, 0);
  const metrics = [
    { label: "Активные объекты", value: formatCount(count), icon: Database },
    { label: "Удалённые объекты", value: formatCount(removed), icon: Layers3 },
    { label: "Незавершённые запуски", value: formatCount(status.pending_runs), icon: TimerReset },
    { label: "Последний успешный запуск", value: formatTime(last?.finished_at), icon: Clock3 },
  ];

  return <>
    <div className="metrics" aria-label="Сводка кеша">
      {metrics.map(({ label, value, icon: Icon }) => <article className="metric" key={label}>
        <div className="metric-label"><Icon aria-hidden="true" size={17} /> {label}</div>
        <div className={`metric-number${value.length > 10 ? " metric-date" : ""}`}>{value}</div>
      </article>)}
    </div>
    <div className="columns">
      <Panel title="Состояние кеша">
        {status.entities.length ? <div className="table-scroll"><table>
          <thead><tr><th scope="col">Сущность</th><th scope="col">Активные</th><th scope="col">Watermark</th></tr></thead>
          <tbody>{status.entities.map((entity) => <tr key={entity.entity}>
            <td className="table-key">{entity.entity}</td><td>{formatCount(entity.active)}</td>
            <td>{formatTime(entity.watermark)}</td>
          </tr>)}</tbody>
        </table></div> : <Empty>После синхронизации здесь появятся сущности и их watermark.</Empty>}
      </Panel>
      <Panel title="Конфигурация">
        <dl className="properties">
          <div><dt>Источник</dt><dd><SourceName source={status.source} /></dd></div>
          <div><dt>Схема SQLite</dt><dd>{status.schema_version ?? "—"}</dd></div>
          <div><dt>Журнал SQLite</dt><dd>{status.journal_mode.toUpperCase()}</dd></div>
          <div><dt>Расписание</dt><dd>{status.scheduler.enabled
            ? `Каждые ${formatCount(status.scheduler.interval_seconds)} с` : "Отключено"}</dd></div>
        </dl>
      </Panel>
    </div>
    <Panel title="Последние запуски" action={<a className="quiet-link" href="#sync">История <ArrowRight size={15} aria-hidden="true" /></a>}>
      {runs.error && <Notice tone="error">{runs.error.message}</Notice>}
      {runs.loading ? <Loading /> : runs.data && <RunTable runs={recent} compact />}
    </Panel>
  </>;
}

const pageSize = 25;

export function Objects({ api }: { api: Api }) {
  const loadEntities = useCallback(() => api.entities(), [api]);
  const { data: entities, loading, error } = useResource(loadEntities);
  const [picked, setPicked] = useState("");
  const [includeDeleted, setIncludeDeleted] = useState(false);
  const [offset, setOffset] = useState(0);
  const [opened, setOpened] = useState<CacheObject | null>(null);
  const entity = picked || entities?.items[0] || "";
  const load = useCallback(
    () => api.objects(entity, pageSize + 1, offset, includeDeleted),
    [api, entity, offset, includeDeleted],
  );
  const items = useResource(entity ? load : null);
  const loaded = items.data?.items;

  return <>
    {error && <Notice tone="error">{error.message}</Notice>}
    <Panel title="Объекты в SQLite">
      <div className="filters">
        <label className="field">Сущность
          <select value={entity} onChange={(event) => {
            setPicked(event.target.value); setOffset(0); setOpened(null);
          }} disabled={!entities?.items.length}>
            {!entities?.items.length && <option value="">Нет сущностей</option>}
            {entities?.items.map((name) => <option key={name}>{name}</option>)}
          </select>
        </label>
        <label className="check"><input type="checkbox" checked={includeDeleted} onChange={(event) => {
          setIncludeDeleted(event.target.checked); setOffset(0); setOpened(null);
        }} /> Показывать удалённые</label>
        <button className="button secondary" onClick={() => { void items.refresh(); }} disabled={!entity}>
          <RefreshCcw size={15} aria-hidden="true" /> Обновить
        </button>
      </div>
      {items.error && <Notice tone="error">{items.error.message}</Notice>}
      {(loading || items.loading) && <Loading />}
      {!loading && !items.loading && !items.error && (!loaded?.length
        ? <Empty>{entity ? "Объектов на этой странице нет." : "В локальном кеше нет доступных сущностей."}</Empty>
        : <div className="table-scroll"><table>
          <thead><tr>
            <th scope="col">Идентификатор</th><th scope="col">Изменён</th><th scope="col">Статус</th><th scope="col">Просмотр</th>
          </tr></thead>
          <tbody>{loaded.slice(0, pageSize).map((item) => <tr key={item.id}>
            <td className="table-key">{item.id}</td><td>{formatTime(item.updated_at)}</td>
            <td><span className={`pill pill-${item.deleted ? "neutral" : "success"}`}><i aria-hidden="true" />
              {item.deleted ? "Удалён" : "Активен"}</span></td>
            <td><button className="button text-button" onClick={() => setOpened(item)}>
              Открыть <span className="sr-only">{item.id}</span><ArrowRight aria-hidden="true" size={15} /></button></td>
          </tr>)}</tbody>
        </table></div>)}
      {!!(offset || (loaded?.length ?? 0) > pageSize) && <Pagination
        offset={offset} size={pageSize} more={(loaded?.length ?? 0) > pageSize}
        onChange={(next) => { setOffset(next); setOpened(null); }}
      />}
    </Panel>
    {opened && <Panel title={`Объект ${opened.id}`} action={<button className="button text-button"
      onClick={() => setOpened(null)}>Закрыть</button>}>
      <div className="json-panes">
        <section><h3>Проекция</h3><JsonView value={opened.projection} /></section>
        <section><h3>Исходный объект</h3><JsonView value={opened.payload} /></section>
      </div>
    </Panel>}
  </>;
}

export function Synchronization({ api, status, refreshStatus }: {
  api: Api; status: Status; refreshStatus: () => Promise<void>;
}) {
  const loadEntities = useCallback(() => api.entities(), [api]);
  const entities = useResource(loadEntities);
  const loadRuns = useCallback(() => api.runs(), [api]);
  const runs = useResource(loadRuns, 2000);
  const [picked, setPicked] = useState("");
  const [mode, setMode] = useState<SyncMode>("full");
  const [restart, setRestart] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Error | string | null>(null);
  const entity = picked || entities.data?.items[0] || "";

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!entity || busy) return;
    setBusy(true);
    setNotice(null);
    try {
      await api.sync(entity, mode, restart);
      setNotice("Синхронизация запущена.");
      await Promise.all([runs.refresh(), refreshStatus()]);
    } catch (reason) {
      setNotice(asError(reason));
    } finally {
      setBusy(false);
    }
  }

  return <>
    <Panel title="Ручной запуск">
      {entities.error && <Notice tone="error">{entities.error.message}</Notice>}
      {status.source === "none" && <Notice>Источник отключён. Ручной запуск недоступен.</Notice>}
      <form className="form" onSubmit={(event) => { void submit(event); }}>
        <div className="filters">
          <label className="field">Сущность
            <select value={entity} onChange={(event) => setPicked(event.target.value)} disabled={!entities.data?.items.length}>
              {!entities.data?.items.length && <option value="">Нет сущностей</option>}
              {entities.data?.items.map((name) => <option key={name}>{name}</option>)}
            </select>
          </label>
          <label className="field">Режим
            <select value={mode} onChange={(event) => setMode(event.target.value === "full" ? "full" : "incremental")}>
              <option value="full">Полная</option><option value="incremental">Инкрементальная</option>
            </select>
          </label>
        </div>
        <label className="check"><input type="checkbox" checked={restart}
          onChange={(event) => setRestart(event.target.checked)} />
          Начать заново и сбросить checkpoint этого запуска
        </label>
        <div>
          <button type="submit" className="button primary"
            disabled={busy || status.sync_active || !entity || status.source === "none"}>
            <Play size={16} aria-hidden="true" /> Запустить синхронизацию
          </button>
        </div>
        {status.sync_active && <p className="inline-status"><Activity size={17} aria-hidden="true" /> Идёт синхронизация</p>}
        {notice && <Notice tone={notice instanceof Error ? "error" : "success"}>
          {notice instanceof Error ? notice.message : notice}</Notice>}
      </form>
    </Panel>
    <Panel title="История запусков" action={<button className="button text-button" onClick={() => { void runs.refresh(); }}>
      <RefreshCcw size={15} aria-hidden="true" /> Обновить
    </button>}>
      {runs.error && <Notice tone="error">{runs.error.message}</Notice>}
      {runs.loading ? <Loading /> : runs.data && <RunTable runs={runs.data.items} />}
    </Panel>
  </>;
}

export function SettingsPage({ api, refreshStatus }: { api: Api; refreshStatus: () => Promise<void> }) {
  const load = useCallback(() => api.settings(), [api]);
  const settings = useResource(load);
  const [draftEnabled, setEnabled] = useState<boolean | null>(null);
  const [draftInterval, setIntervalValue] = useState<string | null>(null);
  const [notice, setNotice] = useState<Error | string | null>(null);
  const [busy, setBusy] = useState(false);
  const enabled = draftEnabled ?? settings.data?.scheduler.enabled ?? false;
  const interval = draftInterval ?? String(settings.data?.scheduler.interval_seconds ?? "");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setNotice(null);
    try {
      await api.updateSettings({ enabled, interval_seconds: Number(interval) });
      await Promise.all([settings.refresh(), refreshStatus()]);
      setEnabled(null);
      setIntervalValue(null);
      setNotice("Расписание сохранено.");
    } catch (reason) {
      setNotice(asError(reason));
    } finally {
      setBusy(false);
    }
  }

  return <>
    {settings.error && <Notice tone="error">{settings.error.message}</Notice>}
    {settings.loading && <Loading />}
    {settings.data && <>
      <Panel title="Источник данных">
        <dl className="properties">
          <div><dt>Тип источника</dt><dd><SourceName source={settings.data.source} /></dd></div>
          <div><dt>Сущности</dt><dd>{settings.data.entities.join(", ") || "—"}</dd></div>
        </dl>
      </Panel>
      <Panel title="Автоматическая синхронизация">
        <form className="form" onSubmit={(event) => { void submit(event); }}>
          <label className="check"><input type="checkbox" checked={enabled}
            onChange={(event) => setEnabled(event.target.checked)} disabled={busy} /> Включить расписание</label>
          <label className="field">Интервал, секунд
            <input type="number" min={10} max={86400} required value={interval} disabled={busy}
              onChange={(event) => setIntervalValue(event.target.value)} />
          </label>
          <div><button className="button primary" disabled={busy}>Сохранить</button></div>
          {notice && <Notice tone={notice instanceof Error ? "error" : "success"}>
            {notice instanceof Error ? notice.message : notice}</Notice>}
        </form>
      </Panel>
    </>}
  </>;
}

function JsonView({ value }: { value: JsonObject }) {
  return <pre tabIndex={0}>{JSON.stringify(value, null, 2)}</pre>;
}

export function Model({ api }: { api: Api }) {
  const load = useCallback(() => api.model(), [api]);
  const model = useResource(load);
  return <>
    <Panel title="Схема локального API">
      {model.error && <Notice tone="error">{model.error.message}</Notice>}
      {model.loading ? <Loading /> : model.data && <>
        <div className="panel-body"><p>Версия схемы SQLite: {model.data.schema_version}</p></div>
        <div className="table-scroll"><table>
          <thead><tr><th scope="col">Поле</th><th scope="col">Описание</th></tr></thead>
          <tbody>{Object.entries(model.data.fields).map(([field, meaning]) => <tr key={field}>
            <td><code>{field}</code></td><td>{meaning}</td>
          </tr>)}</tbody>
        </table></div>
      </>}
    </Panel>
    <Panel title="Хранение объектов">
      <div className="panel-body prose">
        <p>Кеш хранит полученный JSON и проекцию, которую локальный API возвращает вместе с метаданными. Объект идентифицируется парой «сущность и идентификатор».</p>
        <p>Состояние синхронизации записывается вместе с данными пакета. Для инкрементального запуска используется последняя успешно подтверждённая граница (watermark).</p>
      </div>
    </Panel>
  </>;
}

export function Maintenance({ api }: { api: Api }) {
  const load = useCallback(() => api.diagnostics(), [api]);
  const diagnostics = useResource(load);
  const [busy, setBusy] = useState<"backup" | "integrity" | null>(null);
  const [problem, setProblem] = useState<Error | null>(null);
  const [backup, setBackup] = useState<string | null>(null);
  const [integrity, setIntegrity] = useState<IntegrityResult | null>(null);

  async function perform(kind: "backup" | "integrity") {
    if (busy) return;
    setBusy(kind);
    setProblem(null);
    try {
      if (kind === "backup") setBackup((await api.backup()).file);
      else setIntegrity(await api.integrity());
    } catch (reason) {
      setProblem(asError(reason));
    } finally {
      setBusy(null);
    }
  }

  return <>
    {problem && <Notice tone="error">{problem.message}</Notice>}
    <div className="columns maintenance">
      <Panel title="Резервная копия">
        <div className="panel-body action-panel">
          <p>SQLite создаст согласованную копию данных локального кеша.</p>
          <button className="button primary" disabled={Boolean(busy)} onClick={() => { void perform("backup"); }}>
            <Download aria-hidden="true" size={17} /> Создать резервную копию
          </button>
          {backup && <Notice tone="success">Резервная копия создана. <code>{backup}</code></Notice>}
        </div>
      </Panel>
      <Panel title="Целостность базы">
        <div className="panel-body action-panel">
          <p>Проверка структуры и связей в текущей базе SQLite.</p>
          <button className="button secondary" disabled={Boolean(busy)} onClick={() => { void perform("integrity"); }}>
            <ShieldCheck aria-hidden="true" size={17} /> Проверить целостность
          </button>
          {integrity && <Notice tone={integrity.ok ? "success" : "error"}>
            {integrity.ok ? "Проверка целостности пройдена." : "Проверка обнаружила проблемы."}
            {integrity.messages.length > 0 && <ul>{integrity.messages.map((message, index) => <li key={index}>{message}</li>)}</ul>}
          </Notice>}
        </div>
      </Panel>
    </div>
    <Panel title="Диагностика" action={<button className="button text-button" onClick={() => { void diagnostics.refresh(); }}>
      <RefreshCcw size={15} aria-hidden="true" /> Обновить
    </button>}>
      {diagnostics.error && <Notice tone="error">{diagnostics.error.message}</Notice>}
      {diagnostics.loading ? <Loading /> : diagnostics.data && <dl className="properties">
        <div><dt>Версия Naumen Cache</dt><dd>{diagnostics.data.version}</dd></div>
        <div><dt>Версия SQLite</dt><dd>{diagnostics.data.sqlite_version}</dd></div>
        <div><dt>Версия схемы</dt><dd>{diagnostics.data.schema_version}</dd></div>
        <div><dt>Режим журнала</dt><dd>{diagnostics.data.journal_mode.toUpperCase()}</dd></div>
        <div><dt>Источник</dt><dd><SourceName source={diagnostics.data.source} /></dd></div>
        <div><dt>Синхронизация</dt><dd>{diagnostics.data.sync_active ? "Выполняется" : "Нет активных запусков"}</dd></div>
        <div><dt>Веб-интерфейс</dt><dd>{diagnostics.data.frontend_available ? "Сборка доступна" : "Сборка отсутствует"}</dd></div>
      </dl>}
    </Panel>
  </>;
}

export function Audit({ api }: { api: Api }) {
  const load = useCallback(() => api.audit(), [api]);
  const audit = useResource(load, 5000);
  return <Panel title="Журнал операций">
    {audit.error && <Notice tone="error">{audit.error.message}</Notice>}
    {audit.loading && <Loading />}
    {audit.data && (audit.data.items.length ? <div className="table-scroll"><table>
      <thead><tr><th scope="col">Время</th><th scope="col">Операция</th><th scope="col">Сущность</th>
        <th scope="col">Режим</th><th scope="col">Результат</th><th scope="col">Файл</th></tr></thead>
      <tbody>{audit.data.items.map((event, index) => <tr key={`${event.at}-${event.event}-${index}`}>
        <td>{formatTime(event.at)}</td><td className="table-key">{event.event}</td><td>{event.entity ?? "—"}</td>
        <td>{event.mode ?? "—"}</td><td>{event.outcome ?? "—"}</td><td>{event.file ?? "—"}</td>
      </tr>)}</tbody>
    </table></div> : <Empty>Операций пока нет.</Empty>)}
  </Panel>;
}
