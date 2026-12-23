import { useCallback, useEffect, useState } from "react";
import { recall, remember } from "@/kept";

const TRY_AGAIN_MS = 3000;

/** The last good result of each question, for when its page is opened again. */
const kept = new Map<string, { data: unknown; at: number }>();

/**
 * Asks now and every `everyMs`, keeping the last good result and when it came, also after the page is closed. `again` brings a kept one up to date.
 * `ask` has to be the same function every time, and `name` is what its result is kept as.
 */
export function usePoll<T>(name: string, ask: () => Promise<T>, everyMs: number, again?: (kept: T) => T) {
  const [{ data, at }, setResult] = useState(() => {
    const last = (kept.get(name) ?? recall(name)) as { data: T; at: number } | null;
    return last ? { data: again ? again(last.data) : last.data, at: last.at } : { data: null, at: 0 };
  });
  const [error, setError] = useState<unknown>(null);

  const keep = useCallback((next: T) => {
    const result = { data: next, at: Date.now() };
    kept.set(name, result);
    remember(name, next);
    setResult(result);
  }, [name]);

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
        keep(next);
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
  }, [ask, everyMs, keep]);

  return { data, at, error, setData: keep };
}
