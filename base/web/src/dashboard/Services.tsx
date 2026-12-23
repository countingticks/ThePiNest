import { HouseScene } from "@/components/HouseScene";
import { Button, buttonVariants } from "@/components/ui/button";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/menu";
import { Skeleton } from "@/components/ui/skeleton";
import { clock, date, isToday } from "@/dashboard/format";
import { isBroken } from "@/dashboard/headline";
import { cn } from "@/lib/utils";
import { Link, LOGS, navigate } from "@/nav";
import type { DialogState, Service } from "@/dashboard/types";

type Open = (dialog: DialogState) => void;

function stateText(s: Service) {
  if (s.state === "restarting") return "Restarting…";
  if (s.state === "starting") return "Starting…";
  if (s.state === "running") return "Running";
  if (s.restartFailed) return "Didn’t start again. The logs may say why.";
  if (s.gaveUp) return "Not answering. Gave up after 3 restarts.";
  if (s.state === "unanswering") return "Not answering";
  if (!s.since) return "Stopped";
  return isToday(s.since) ? `Stopped at ${clock(s.since)}` : `Stopped on ${date(s.since)} at ${clock(s.since)}`;
}

function ServiceRow({ service: s, signedIn, open }: { service: Service; signedIn: boolean; open: Open }) {
  const broken = isBroken(s);
  const restart = () => open({ type: "restart", service: s });
  const logs = LOGS + s.id;

  return (
    <li className="flex items-center gap-2 px-5 py-3.5 not-first:border-t">
      <div className="flex min-w-0 flex-1 flex-col">
        <span className="text-base font-medium">{s.name}</span>
        <span role="status" className={cn("text-sm", broken ? "text-destructive" : "text-muted-foreground")}>
          {stateText(s)}
        </span>
      </div>
      {signedIn && broken && (
        <>
          <Link href={logs} className={buttonVariants({ variant: "outline" })}>
            Logs
          </Link>
          <Button onClick={restart}>Restart</Button>
        </>
      )}
      {signedIn && s.state === "running" && (
        <Menu>
          <MenuTrigger aria-label={`${s.name} actions`} className={cn(buttonVariants({ variant: "icon" }), "-mr-2")}>
            <svg aria-hidden="true" width="20" height="20" viewBox="0 0 20 20" fill="currentColor">
              <circle cx="4" cy="10" r="1.6" />
              <circle cx="10" cy="10" r="1.6" />
              <circle cx="16" cy="10" r="1.6" />
            </svg>
          </MenuTrigger>
          <MenuContent className="surface-light">
            <MenuItem onClick={restart}>Restart</MenuItem>
            <MenuItem onClick={() => navigate(logs)}>Logs</MenuItem>
          </MenuContent>
        </Menu>
      )}
    </li>
  );
}

function LoadingRow() {
  return (
    <li className="px-5 py-3.5 not-first:border-t">
      <Skeleton className="my-1 h-4 w-24" />
      <Skeleton className="mt-2 mb-0.5 h-3.5 w-16" />
    </li>
  );
}

export function Services({ services, signedIn, open }: { services?: Service[]; signedIn: boolean; open: Open }) {
  // Broken ones first. Sorting keeps the rest in the order the API sends.
  const sorted = services && [...services].sort((a, b) => Number(isBroken(b)) - Number(isBroken(a)));
  return (
    <section
      aria-label="Services"
      className="surface-light mx-auto mb-18 w-[calc(100%-32px)] max-w-[1040px] rounded-2xl bg-panel px-4 pt-8 pb-12 text-foreground phone:mb-14 phone:w-[calc(100%-24px)] phone:px-3 phone:pt-5 phone:pb-3"
    >
      <div className="mx-auto max-w-[760px]">
        <HouseScene />
        <ul aria-busy={!sorted} className="rounded-xl bg-card text-card-foreground">
          {sorted
            ? sorted.map((s) => <ServiceRow key={s.id} service={s} signedIn={signedIn} open={open} />)
            : [0, 1, 2, 3].map((i) => <LoadingRow key={i} />)}
        </ul>
      </div>
    </section>
  );
}
