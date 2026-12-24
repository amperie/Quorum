import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { q } from "./runtime";
import type { ApiError } from "./types";

export function Tabs({
  labels,
  value,
  onChange,
  label,
}: {
  labels: string[];
  value: string;
  onChange: (value: string) => void;
  label: string;
}) {
  return (
    <nav className="workspace-tabs" aria-label={label}>
      {labels.map((name) => (
        <button
          key={name}
          className={value === name ? "active" : ""}
          aria-pressed={value === name}
          onClick={() => onChange(name)}
        >
          {name}
        </button>
      ))}
    </nav>
  );
}

export function Panel({
  mount,
  id,
  className = "",
}: {
  mount: (root: HTMLElement, current: () => boolean) => Promise<unknown>;
  id?: string;
  className?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    let active = true;
    const root = ref.current!;
    root.replaceChildren();
    root.inert = false;
    delete root.dataset.stale;
    setError("");
    mount(root, () => active).catch((e: ApiError) => {
      if (active && !e.stale) {
        setError(e.message);
        q.failure(e);
      }
    });
    return () => {
      active = false;
      root.replaceChildren();
    };
  }, [mount, retry]);
  return (
    <>
      {error && (
        <div role="alert">
          {error}{" "}
          <button onClick={() => setRetry((n) => n + 1)}>Retry view</button>
        </div>
      )}
      <div ref={ref} id={id} className={className} />
    </>
  );
}

export function useResource<T>(
  load: (signal: AbortSignal) => Promise<T>,
  deps: unknown[],
) {
  const [state, setState] = useState<{
    data?: T;
    error?: string;
    loading: boolean;
  }>({ loading: true });
  useEffect(() => {
    const controller = new AbortController();
    setState({ loading: true });
    load(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setState({ data, loading: false });
      },
      (e: Error) => {
        if (!controller.signal.aborted)
          setState({ error: e.message, loading: false });
      },
    );
    return () => controller.abort();
  }, deps);
  return state;
}

export function Status({
  loading,
  error,
  children,
  localRetry = false,
}: {
  loading: boolean;
  error?: string;
  children: ReactNode;
  localRetry?: boolean;
}) {
  if (loading) return <p role="status">Loading recorded data…</p>;
  if (error) return <p role="alert">{error}{localRetry ? " Use the retry control above." : " Use Refresh to retry."}</p>;
  return <>{children}</>;
}
