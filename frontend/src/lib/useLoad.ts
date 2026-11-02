import { useCallback, useEffect, useRef, useState } from "react";

/** Load data on mount (and when deps change); optionally refresh on an interval while `poll` is set. */
export function useLoad<T>(load: () => Promise<T>, deps: unknown[], poll?: number | false) {
  const [data, setData] = useState<T | undefined>(undefined);
  const [error, setError] = useState<string | null>(null);
  const loadRef = useRef(load);
  loadRef.current = load;

  const reload = useCallback(async () => {
    try {
      setData(await loadRef.current());
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, []);

  useEffect(() => {
    setData(undefined);
    reload();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  useEffect(() => {
    if (!poll) return;
    const id = window.setInterval(() => {
      if (document.visibilityState === "visible") reload();
    }, poll);
    return () => window.clearInterval(id);
  }, [poll, reload]);

  return { data, error, reload, setData };
}
