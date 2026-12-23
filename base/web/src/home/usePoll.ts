import { useEffect, useState } from "react";

const TRY_AGAIN_MS = 3000;

/** Asks now and every `everyMs`, keeping the last good result and when it came. */
export function usePoll<T>(ask: () => Promise<T>, everyMs: number) {
  const [data, setData] = useState<T | null>(null);
  const [at, setAt] = useState(0);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    let alive = true;
    let timer: number;
    let answered = false;
    let failures = 0;
    const load = async () => {
      try {
        const next = await ask();
        if (!alive) return;
        answered = true;
        failures = 0;
        setData(next);
        setAt(Date.now());
        setError(null);
      } catch (e) {
        failures++;
        // One missed answer happens on Wi-Fi. Two in a row mean something.
        if (alive && (failures > 1 || !answered)) setError(e);
      } finally {
        if (alive) timer = window.setTimeout(load, failures ? TRY_AGAIN_MS : everyMs);
      }
    };
    load();
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [ask, everyMs]);

  return { data, at, error, setData };
}
