import { useEffect, useState } from "react";
import { Dots, Down } from "@/components/icons";
import { Fade } from "@/components/Moves";
import { Button, buttonVariants } from "@/components/ui/button";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/menu";
import { Skeleton } from "@/components/ui/skeleton";
import { isBroken, when } from "@/dashboard/headline";
import type { DialogState, Service } from "@/dashboard/types";
import { cn } from "@/lib/utils";
import { still } from "@/motion";
import { Link, LOGS, navigate } from "@/nav";

type Open = (dialog: DialogState) => void;

function whatsWrong(s: Service) {
  if (s.restartFailed) return "Didn’t start again. The logs may say why.";
  if (s.gaveUp) return "Not answering. It was restarted 3 times, and that didn’t help.";
  if (s.state === "unanswering") return "Not answering";
  return s.since ? `Stopped ${when(s.since)}` : "Stopped";
}

function BrokenRow({ service: s, admin, open }: { service: Service; admin: boolean; open: Open }) {
  return (
    <li data-row className="flex items-center gap-x-6 gap-y-3 rounded-xl bg-broken px-5 py-4.5 phone:flex-col phone:items-stretch phone:p-4">
      <div className="min-w-0 flex-1">
        <p className="text-lg leading-[26px] font-medium">{s.name}</p>
        <p role="status" className="mt-0.5 text-[15px] leading-[22px] text-destructive">
          {whatsWrong(s)}
        </p>
      </div>
      {admin && (
        <div className="flex gap-2.5 phone:*:flex-1">
          <Link href={LOGS + s.id} aria-label={`${s.name} logs`} className={buttonVariants({ variant: "soft" })}>
            Logs
          </Link>
          <Button aria-label={`Restart ${s.name}`} onClick={() => open({ type: "restart", service: s })}>
            Restart
          </Button>
        </div>
      )}
    </li>
  );
}

// Two columns on a computer and one on a phone. There's no line above the first row.
const CELL = "flex min-h-15 items-center gap-3 border-t py-1 pr-2 first:border-t-0 min-[761px]:nth-2:border-t-0";

function ServiceRow({ service: s, admin, open }: { service: Service; admin: boolean; open: Open }) {
  const running = s.state === "running";
  return (
    <li data-row className={cn(CELL, admin && "pr-0")}>
      <span className="min-w-0 flex-1 text-base leading-[23px] font-medium wrap-anywhere">{s.name}</span>
      <span role="status" className={cn("text-[15px] leading-[22px]", running && "text-muted-foreground")}>
        <Fade value={s.state}>{running ? "Running" : s.state === "starting" ? "Starting…" : "Restarting…"}</Fade>
      </span>
      {admin && running && (
        <Menu>
          <MenuTrigger aria-label={`${s.name} actions`} className={buttonVariants({ variant: "icon" })}>
            <Dots />
          </MenuTrigger>
          <MenuContent>
            <MenuItem onClick={() => open({ type: "restart", service: s })}>Restart</MenuItem>
            <MenuItem onClick={() => navigate(LOGS + s.id)}>Logs</MenuItem>
          </MenuContent>
        </Menu>
      )}
    </li>
  );
}

/** What's broken is always at the top. On a phone the others are behind one line that opens. */
export function Services({ services, admin, offline, open }: { services?: Service[]; admin: boolean; offline: boolean; open: Open }) {
  const [unfolded, setUnfolded] = useState(false);
  // While it closes, the rows stay for the card's edge to pass over them, without a place of their own.
  const [closing, setClosing] = useState(false);
  useEffect(() => {
    if (!closing) return;
    const timer = window.setTimeout(() => setClosing(false), 320);
    return () => clearTimeout(timer);
  }, [closing]);
  const broken = services?.filter(isBroken) ?? [];
  const others = services?.filter((s) => !isBroken(s));
  const running = others?.filter((s) => s.state === "running").length ?? 0;
  const were = offline ? "were" : running === 1 ? "is" : "are";
  const sentence = running === services?.length ? `All ${running} services ${were} running` : `The other ${running} ${were} running`;

  return (
    <section
      aria-label="Services"
      aria-busy={!services}
      className={cn("surface sheet rounded-b-2xl bg-card px-7 py-3.5 text-foreground phone:px-5 phone:py-3", broken.length > 0 && "pt-7 phone:pt-5")}
    >
      {broken.length > 0 && (
        <ul aria-label="Not working" className="mb-3.5 flex flex-col gap-2.5 phone:mb-1.5">
          {broken.map((s) => (
            <BrokenRow key={s.id} service={s} admin={admin} open={open} />
          ))}
        </ul>
      )}
      {others?.length !== 0 && (
        <button
          type="button"
          aria-expanded={unfolded}
          aria-controls="services"
          onClick={() => {
            setUnfolded(!unfolded);
            setClosing(unfolded && !still());
          }}
          className="hidden min-h-13 w-full items-center gap-3 text-left text-[17px] leading-6 font-medium phone:flex"
        >
          {services ? sentence : <Skeleton className="h-[18px] w-[190px]" />}
          {services && (
            <span className={cn("ml-auto transition-transform", unfolded && "rotate-180")}>
              <Down />
            </span>
          )}
        </button>
      )}
      <div className="relative">
        <ul
          id="services"
          inert={closing}
          className={cn("grid grid-cols-2 gap-x-10 phone:grid-cols-1", closing ? "phone:absolute phone:inset-x-0 phone:top-0" : !unfolded && "phone:hidden")}
        >
          {others
            ? others.map((s) => <ServiceRow key={s.id} service={s} admin={admin} open={open} />)
            : [0, 1, 2, 3, 4, 5, 6, 7].map((i) => (
                <li key={i} className={cn(CELL, "justify-between")}>
                  <Skeleton className="h-[17px] w-[120px]" />
                  <Skeleton className="h-[15px] w-16" />
                </li>
              ))}
        </ul>
      </div>
    </section>
  );
}
