import { HEADING, Section } from "@/dashboard/Section";
import { Button } from "@/components/ui/button";
import { clock, date, isToday } from "@/dashboard/format";
import type { Action } from "@/dashboard/types";

export function Actions({ actions, updating, onRestartPi }: { actions: Action[]; updating: boolean; onRestartPi: () => void }) {
  return (
    <Section label="Recent actions" band>
      <div className="flex flex-wrap items-start justify-between gap-6 phone:flex-col">
        <div>
          <h2 className={HEADING}>Recent actions</h2>
          {actions.length ? (
            <ul className="mt-3.5 text-sm">
              {actions.map((a, i) => (
                <li key={i} className="flex py-1.5">
                  <span className="w-18 shrink-0 text-muted-foreground tabular-nums">{isToday(a.at) ? clock(a.at) : date(a.at)}</span>
                  <span>{a.what}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-1.5 text-base text-muted-foreground">Nothing yet.</p>
          )}
        </div>
        <Button variant="outline" disabled={updating} onClick={onRestartPi}>
          Restart the Pi
        </Button>
      </div>
    </Section>
  );
}
