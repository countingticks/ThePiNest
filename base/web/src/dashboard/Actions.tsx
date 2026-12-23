import { Button } from "@/components/ui/button";
import { clock, date, isToday } from "@/dashboard/format";
import { Topic } from "@/dashboard/Topic";
import type { Action } from "@/dashboard/types";

export function Actions({ actions, offline, updating, onRestartPi }: { actions: Action[]; offline: boolean; updating: boolean; onRestartPi: () => void }) {
  return (
    <section aria-label="Recent actions">
      <Topic title="Recent actions" drawing="clock" />
      {actions.length ? (
        <ul className="mt-2 text-[15px] leading-[22px]">
          {actions.map((a) => (
            <li key={`${a.at} ${a.what}`} data-row className="flex py-[7px]">
              <span className="w-16.5 shrink-0 text-muted-foreground tabular-nums">{isToday(a.at) ? clock(a.at) : date(a.at)}</span>
              <span>{a.what}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-2 text-base leading-[25px] text-muted-foreground">Nothing yet.</p>
      )}
      {!offline && (
        <Button data-row variant="soft" className="mt-5" disabled={updating} onClick={onRestartPi}>
          Restart the Pi
        </Button>
      )}
    </section>
  );
}
