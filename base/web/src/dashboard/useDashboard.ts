import { useCallback, useEffect, useRef, useState } from "react";
import { isFromBefore, poll as ask } from "@/api";
import { heard, session } from "@/components/account";
import { forget, recall, remember } from "@/kept";
import type { Offline, Status } from "@/dashboard/types";
import { UPDATE } from "@/nav";

const POLL_MS = 5000;
const POLL_BUSY_MS = 1500;

/** How long an announced restart may take before the page calls it a lost connection. */
const PATIENCE_MS = { pi: 5 * 60_000, dashboard: 60_000, web: 60_000, update: 10 * 60_000 };

const goingAway = (s: Status): Exclude<Offline, "lost"> =>
  s.goingAway ?? (s.services.some((x) => x.id === "web" && x.state === "restarting") ? "web" : null);

const updating = (s: Status) => s.update?.state === "running";

/** The last answer, for when the page is opened again. */
const recalled = recall<Status>("status");
let kept: { status: Status; offline: Offline } | null = recalled && { status: recalled.data, offline: goingAway(recalled.data) };

const seenBy = (signedIn: boolean, status: Status): Status =>
  signedIn ? { ...status, signedIn } : { ...status, signedIn, actions: undefined, pihole: { ...status.pihole, domains: undefined, devices: undefined } };

/** Someone may have signed in or out on another page meanwhile. What only the admin sees goes away with that. */
function keptStatus(): Status | null {
  if (!kept) return null;
  return seenBy(session.signedIn ?? kept.status.signedIn, kept.status);
}

/** Keeps the status fresh, notices when the Pi stops answering and reconnects by itself. */
export function useDashboard(onSessionEnded: () => void) {
  const [status, setStatus] = useState(keptStatus);
  const [offline, setOffline] = useState<Offline>(() => kept?.offline ?? null);
  const last = useRef(status);
  const failures = useRef({ count: 0, since: 0 });
  const poll = useRef<() => Promise<void>>(async () => {});

  useEffect(() => {
    if (!status) return;
    kept = { status, offline };
    if (offline !== "lost") remember("status", seenBy(status.signedIn, status));
  }, [status, offline]);

  /** Show a change right away, before the next answer from the Pi. */
  const patch = useCallback((change: Partial<Status>) => {
    if (!last.current) return;
    if (change.signedIn !== undefined) heard(change.signedIn);
    last.current = { ...last.current, ...change };
    setStatus(last.current);
    setOffline(goingAway(last.current));
  }, []);

  useEffect(() => {
    let alive = true;
    let timer = 0;
    let latest = 0;

    poll.current = async () => {
      clearTimeout(timer);
      const mine = ++latest;
      let quick = false;
      try {
        const next = await ask<Status>("/api/dashboard/status", failures.current.count ? 4000 : 8000);
        if (!alive || mine !== latest) return;
        const before = last.current;
        const away = goingAway(next);
        // Another version runs there now, and it has its own pages.
        if (before?.update && next.update && before.update.version !== next.update.version) {
          forget();
          return location.reload();
        }
        heard(next.signedIn);
        last.current = next;
        failures.current = { count: 0, since: 0 };
        setStatus(next);
        setOffline(away ?? (next.stale ? "lost" : null));
        quick = !!away || updating(next) || next.services.some((s) => s.state === "restarting" || s.state === "starting");
        if (before?.signedIn && !next.signedIn) onSessionEnded();
      } catch (e) {
        if (!alive || mine !== latest) return;
        if (isFromBefore(e)) {
          // Its update page says why the new version didn't stay. Anything else begins at its home page.
          if (location.pathname === UPDATE || (last.current && updating(last.current))) location.replace(`http://dashboard.${location.host}/admin/update`);
          else location.replace("/");
          return;
        }
        const f = failures.current;
        f.count++;
        f.since ||= Date.now();
        quick = true;
        const away = last.current && (goingAway(last.current) ?? (updating(last.current) ? "update" : null));
        // One missed answer happens on Wi-Fi. Two in a row mean something.
        if (away && Date.now() - f.since < PATIENCE_MS[away]) setOffline(away);
        else if (f.count >= 2) setOffline("lost");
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
  return { status, offline, refresh, patch };
}
