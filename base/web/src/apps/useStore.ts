import { useCallback, useEffect, useRef, useState } from "react";
import { isFromBefore, poll as ask } from "@/api";
import type { Store } from "@/apps/types";
import { heard, session } from "@/components/account";
import { forget, recall, remember } from "@/kept";

const POLL_MS = 5000;
const POLL_BUSY_MS = 1500;

/** The last answer, for when the page is opened again. */
const recalled = recall<Store>("store");
let kept: { store: Store; offline: boolean } | null = recalled && { store: recalled.data, offline: false };

const keptStore = () => kept && { ...kept.store, signedIn: session.signedIn ?? kept.store.signedIn };

/** Keeps the list fresh, notices when the Pi stops answering and reconnects by itself. */
export function useStore(onSessionEnded: () => void) {
  const [store, setStore] = useState(keptStore);
  const [offline, setOffline] = useState(() => !!kept?.offline);
  const last = useRef(store);
  const poll = useRef<() => Promise<void>>(async () => {});

  useEffect(() => {
    if (!store) return;
    kept = { store, offline };
    if (!offline) remember("store", store);
  }, [store, offline]);

  /** Show a change right away, before the next answer from the Pi. */
  const patch = useCallback((change: Partial<Store>) => {
    if (!last.current) return;
    if (change.signedIn !== undefined) heard(change.signedIn);
    last.current = { ...last.current, ...change };
    setStore(last.current);
  }, []);

  useEffect(() => {
    let alive = true;
    let timer = 0;
    let latest = 0;
    let failures = 0;

    poll.current = async () => {
      clearTimeout(timer);
      const mine = ++latest;
      let quick = true;
      try {
        const next = await ask<Store>("/api/apps");
        if (!alive || mine !== latest) return;
        const before = last.current;
        // Another version runs there now, and it has its own page.
        if (before && before.version !== next.version) {
          forget();
          return location.reload();
        }
        heard(next.signedIn);
        last.current = next;
        failures = 0;
        setStore(next);
        setOffline(false);
        quick = next.loading || next.work.state === "running";
        if (before?.signedIn && !next.signedIn) onSessionEnded();
      } catch (e) {
        if (!alive || mine !== latest) return;
        if (isFromBefore(e)) return location.replace("/");
        // One missed answer happens on Wi-Fi. Two in a row mean something.
        if (++failures >= 2) setOffline(true);
      }
      timer = window.setTimeout(() => poll.current(), quick ? POLL_BUSY_MS : POLL_MS);
    };

    const onVisible = () => {
      if (document.visibilityState === "visible") void poll.current();
    };
    document.addEventListener("visibilitychange", onVisible);
    void poll.current();
    return () => {
      alive = false;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [onSessionEnded]);

  const refresh = useCallback(() => poll.current(), []);
  return { store, offline, refresh, patch };
}
