import {
  Activity, Box, CircuitBoard, Database, Fingerprint, FlaskConical, Gauge, LockKeyhole,
  LogOut, RefreshCcw, Settings as SettingsIcon, Shield, Wrench,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import type { FormEvent } from "react";
import { createRoot } from "react-dom/client";
import { Api, ApiError } from "./api";
import { Loading, Notice } from "./components";
import { Audit, Maintenance, Model, Objects, Overview, SettingsPage, Synchronization } from "./pages";
import { asError, useResource } from "./use-resource";
import "./style.css";

const routes = [
  { id: "overview", label: "Обзор", summary: "Состояние локального кеша и последние запуски.", icon: Gauge },
  { id: "objects", label: "Объекты", summary: "Просмотр сохранённых объектов и их проекций.", icon: Box },
  { id: "sync", label: "Синхронизация", summary: "Ручной запуск и история импорта данных.", icon: RefreshCcw },
  { id: "settings", label: "Настройки", summary: "Источник данных и расписание синхронизации.", icon: SettingsIcon },
  { id: "model", label: "Модель данных", summary: "Поля объектов и версия схемы.", icon: CircuitBoard },
  { id: "maintenance", label: "Обслуживание", summary: "Резервное копирование, проверка SQLite и диагностика.", icon: Wrench },
  { id: "audit", label: "Аудит", summary: "Последние административные операции.", icon: Shield },
] as const;

function currentRoute() {
  const hash = window.location.hash.slice(1);
  return routes.find((route) => route.id === hash) ?? routes[0];
}

function Brand() {
  return <div className="brand">
    <span className="brand-icon"><Database size={22} aria-hidden="true" /></span>
    <div><strong>Naumen Cache</strong><small>Панель администратора</small></div>
  </div>;
}

function Login({ onLogin }: { onLogin: (token: string) => void }) {
  const [value, setValue] = useState("");
  const [error, setError] = useState<Error | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const token = value.trim();
    if (busy || !token) return;
    if (/\s/.test(token)) {
      setError(new Error("В токене не должно быть пробелов."));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await new Api(token).status();
      onLogin(token);
    } catch (reason) {
      setError(asError(reason));
    } finally {
      setBusy(false);
    }
  }

  return <div className="login-layout">
    <aside className="login-brand">
      <Brand />
      <div className="login-art" aria-hidden="true">
        <div className="login-grid" /><div className="login-rings" />
        <div className="login-glyph"><Database size={66} strokeWidth={1.35} /></div>
      </div>
      <div className="login-foot"><Fingerprint aria-hidden="true" size={17} /> Локальный доступ</div>
    </aside>
    <main className="login-main">
      <div className="login-card">
        <div className="login-symbol"><LockKeyhole aria-hidden="true" size={23} /></div>
        <h1>Вход в Naumen Cache</h1>
        <p>Введите токен, выданный при настройке локального API.</p>
        <form className="form" onSubmit={(event) => { void submit(event); }}>
          <label className="field">Токен доступа
            <input type="password" autoComplete="off" autoCapitalize="none" spellCheck={false}
              value={value} onChange={(event) => setValue(event.target.value)} required />
          </label>
          {error && <Notice tone="error">{error.message}</Notice>}
          <button className="button primary" disabled={!value.trim() || busy}>
            {busy ? "Подключение…" : "Войти"}
          </button>
        </form>
      </div>
    </main>
  </div>;
}

function Dashboard({ api, onLogout }: { api: Api; onLogout: () => void }) {
  const [route, setRoute] = useState(currentRoute);
  const load = useCallback(() => api.status(), [api]);
  const { data: status, loading, error, refresh } = useResource(load, 5000);

  useEffect(() => {
    const change = () => setRoute(currentRoute());
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);

  useEffect(() => {
    if (error instanceof ApiError && error.status === 401) onLogout();
  }, [error, onLogout]);

  return <div className="app">
    <a className="skip-link" href="#content" onClick={(event) => {
      event.preventDefault();
      document.getElementById("content")?.focus();
    }}>Перейти к содержимому</a>
    <aside className="sidebar">
      <Brand />
      <nav aria-label="Основная навигация">{routes.map(({ id, label, icon: Icon }) =>
        <a href={`#${id}`} key={id} aria-current={route.id === id ? "page" : undefined}>
          <Icon aria-hidden="true" size={18} /> {label}
        </a>
      )}</nav>
      <div className="sidebar-footer">
        <LockKeyhole aria-hidden="true" size={16} /> Локальный доступ
      </div>
    </aside>
    <div className="workspace">
      <header className="topbar">
        <div className="breadcrumb"><span>Naumen Cache</span><span aria-hidden="true">/</span><strong>{route.label}</strong></div>
        <div className="topbar-actions">
          <span className={`pill pill-${error ? "error" : status ? "success" : "neutral"}`}>
            <i aria-hidden="true" />{error ? "API недоступен" : status ? "API подключён" : "Подключение"}
          </span>
          <button className="button text-button" onClick={onLogout}><LogOut size={16} aria-hidden="true" /> Выйти</button>
        </div>
      </header>
      <main className="content" id="content" tabIndex={-1}>
        <div className="page-heading">
          <div><h1>{route.label}</h1><p>{route.summary}</p></div>
          {route.id === "overview" && <>
            <button className="button secondary" onClick={() => { void refresh(); }}><RefreshCcw aria-hidden="true" size={16} /> Обновить</button>
            {status?.source !== "none" && status && <a className="button primary" href="#sync">
              <Activity aria-hidden="true" size={17} /> К синхронизации
            </a>}
          </>}
        </div>
        {status?.source === "mock" && <div className="source-banner">
          <span className="source-icon"><FlaskConical size={18} aria-hidden="true" /></span>
          <div><strong>Тестовый источник</strong><p>Кеш использует mock-адаптер с синтетическими записями.</p></div>
        </div>}
        {error && <Notice tone="error">{error.message}</Notice>}
        {loading && <Loading />}
        {status && route.id === "overview" && <Overview api={api} status={status} />}
        {status && route.id === "objects" && <Objects api={api} />}
        {status && route.id === "sync" && <Synchronization api={api} status={status} refreshStatus={refresh} />}
        {status && route.id === "settings" && <SettingsPage api={api} refreshStatus={refresh} />}
        {status && route.id === "model" && <Model api={api} />}
        {status && route.id === "maintenance" && <Maintenance api={api} />}
        {status && route.id === "audit" && <Audit api={api} />}
      </main>
    </div>
  </div>;
}

function App() {
  const [token, setToken] = useState<string | null>(null);
  const api = useMemo(() => token ? new Api(token) : null, [token]);
  const logout = useCallback(() => setToken(null), []);
  return api ? <Dashboard api={api} onLogout={logout} /> : <Login onLogin={setToken} />;
}

createRoot(document.getElementById("root")!).render(<App />);
