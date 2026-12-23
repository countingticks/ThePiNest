import { useEffect, useState } from "react";

/** Asks now and every `everyMs`, keeping the last good result. */
export function usePoll<T>(ask: () => Promise<T>, everyMs: number) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    let timer: number;
    const load = async () => {
      try {
        const next = await ask();
        if (!alive) return;
        setData(next);
        setError(null);
      } catch (e) {
        if (alive) setError(e instanceof Error ? e.message : String(e));
      } finally {
        if (alive) timer = window.setTimeout(load, everyMs);
      }
    };
    load();
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [ask, everyMs]);

  return { data, error, setData };
}
