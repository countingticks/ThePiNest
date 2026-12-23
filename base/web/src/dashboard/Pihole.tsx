import { useEffect, useReducer, useState } from "react";
import { ApiError, post } from "@/api";
import { HEADING, Section } from "@/dashboard/Section";
import { Button, buttonVariants } from "@/components/ui/button";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/menu";
import { countdown, number } from "@/dashboard/format";
import { isBroken } from "@/dashboard/headline";
import type { Count, Status } from "@/dashboard/types";

const PAUSES = [
  [5, "For 5 minutes"],
  [30, "For 30 minutes"],
  [60, "For 1 hour"],
] as const;

/** Seconds left until a time on the Pi's clock, updated every second. The clock here may differ. */
function useSecondsLeft(until: number | null | undefined, piTime: number) {
  const [, tick] = useReducer((n: number) => n + 1, 0);
  const [synced, setSynced] = useState({ piTime, here: Date.now() });
  if (synced.piTime !== piTime) setSynced({ piTime, here: Date.now() });
  useEffect(() => {
    if (!until) return;
    const timer = window.setInterval(tick, 1000);
    return () => clearInterval(timer);
  }, [until]);
  return until ? Math.max(0, Math.round(until - synced.piTime - (Date.now() - synced.here) / 1000)) : null;
}

function Table({ title, label, rows }: { title: string; label: string; rows: Count[] }) {
  return (
    <div>
      <h3 className="mb-1.5 text-sm text-muted-foreground">{title}</h3>
      {rows.length ? (
        <table aria-label={label} className="w-full table-fixed text-sm">
          <tbody>
            {rows.map((row) => (
              <tr key={row.name}>
                <th scope="row" className="w-[76%] py-1.5 pr-3 text-left font-normal wrap-anywhere">
                  {row.name}
                </th>
                <td className="py-1.5 text-right text-muted-foreground tabular-nums">{number(row.count)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="py-1.5 text-sm">Nothing yet today</p>
      )}
    </div>
  );
}

function whyNoNumbers(status: Status, down: boolean) {
  if (down) return "No numbers while Pi-hole is down.";
  switch (status.pihole.state) {
    case "loading":
      return "Reading Pi-hole’s numbers…";
    case "setup":
      return status.signedIn ? "The numbers need a Pi-hole app password. On the Pi, run: sudo pinest password pihole" : "No numbers yet.";
    case "refused":
      return status.signedIn
        ? "Pi-hole refused the app password. On the Pi, run: sudo pinest password pihole"
        : "No numbers right now.";
    default:
      return "Can’t read Pi-hole’s numbers right now.";
  }
}

export function Pihole({ status, refresh }: { status: Status; refresh: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const p = status.pihole;
  const service = status.services.find((s) => s.id === "pihole");
  const down = !!service && isBroken(service);
  const ok = !down && p.state === "ok" && p.total !== undefined && p.blocked !== undefined;
  const left = useSecondsLeft(p.pausedUntil, status.time);
  const paused = p.paused && left !== 0;

  const pause = async (minutes: number) => {
    setBusy(true);
    setFailed(false);
    try {
      await post("/api/dashboard/blocking", { minutes });
    } catch (e) {
      // Signed out: the refresh below brings up the sign-in form.
      setFailed(!(e instanceof ApiError && e.code === 401));
    }
    await refresh();
    setBusy(false);
  };

  return (
    <Section label="Pi-hole">
      <div className="flex flex-col gap-9">
        <div className="flex flex-wrap items-start justify-between gap-4 phone:flex-col">
          <div>
            <h2 className={HEADING}>Pi-hole</h2>
            <p className="mt-1.5 text-base text-muted-foreground">
              {ok ? (
                <>
                  Blocked <span className="text-foreground">{number(p.blocked!)}</span> of {number(p.total!)} requests today, {p.percent}%
                </>
              ) : (
                whyNoNumbers(status, down)
              )}
            </p>
            {ok && paused && (
              <p className="mt-0.5 text-base">
                Blocking is paused{left !== null && <span className="tabular-nums"> for {countdown(left)}</span>}
              </p>
            )}
            {failed && (
              <p role="alert" className="mt-0.5 text-base text-over">
                Pi-hole didn’t answer. Try again.
              </p>
            )}
          </div>
          {status.signedIn && ok && !paused && (
            <Menu>
              <MenuTrigger disabled={busy} className={buttonVariants({ variant: "outline" })}>
                Pause blocking
              </MenuTrigger>
              <MenuContent>
                {PAUSES.map(([minutes, text]) => (
                  <MenuItem key={minutes} onClick={() => pause(minutes)}>
                    {text}
                  </MenuItem>
                ))}
              </MenuContent>
            </Menu>
          )}
          {status.signedIn && ok && paused && (
            <Button variant="outline" disabled={busy} onClick={() => pause(0)}>
              Resume now
            </Button>
          )}
        </div>
        {ok && p.domains && p.devices && (
          <div className="grid grid-cols-[repeat(auto-fit,minmax(260px,1fr))] gap-x-16 gap-y-8">
            <Table title="Most blocked" label="Most blocked today" rows={p.domains} />
            <Table title="Busiest devices" label="Busiest devices today, by requests" rows={p.devices} />
          </div>
        )}
      </div>
    </Section>
  );
}
