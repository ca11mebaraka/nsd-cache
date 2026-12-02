import { useCallback, useEffect, useRef, useState } from "react";

interface Resource<T> {
  data: T | null;
  error: Error | null;
  loading: boolean;
}

export function asError(value: unknown): Error {
  return value instanceof Error ? value : new Error("Возникла непредвиденная ошибка.");
}

export function useResource<T>(load: (() => Promise<T>) | null, intervalMs = 0) {
  const [state, setState] = useState<Resource<T>>({ data: null, error: null, loading: Boolean(load) });
  const sequence = useRef(0);
  const pending = useRef<{ load: () => Promise<T>; result: Promise<void> } | null>(null);

  const refresh = useCallback((): Promise<void> => {
    if (!load) return Promise.resolve();
    if (pending.current?.load === load) return pending.current.result;
    const request = ++sequence.current;
    const result = Promise.resolve().then(load).then(
      (data) => {
        if (request === sequence.current) setState({ data, error: null, loading: false });
      },
      (reason: unknown) => {
        if (request === sequence.current) {
          setState((previous) => ({ data: previous.data, error: asError(reason), loading: false }));
        }
      },
    ).finally(() => {
      if (request === sequence.current) pending.current = null;
    });
    pending.current = { load, result };
    return result;
  }, [load]);

  useEffect(() => {
    setState({ data: null, error: null, loading: Boolean(load) });
    void refresh();
    const timer = load && intervalMs ? window.setInterval(() => { void refresh(); }, intervalMs) : 0;
    return () => {
      ++sequence.current;
      pending.current = null;
      if (timer) window.clearInterval(timer);
    };
  }, [load, intervalMs, refresh]);

  return { ...state, refresh };
}
