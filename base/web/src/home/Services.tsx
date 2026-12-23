import type { ReactNode } from "react";
import { get } from "@/api";
import { buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { Link } from "@/nav";
import type { Service, ServicesResponse } from "@/home/types";
import { usePoll } from "@/home/usePoll";

const REFRESH_MS = 10_000;
const getServices = () => get<ServicesResponse>("/api/services");

/** Websites first, then everything else; within each, services that are down go last. */
const rank = (s: Service) => (s.url ? 0 : 2) + (s.status === "down" ? 1 : 0);

function ServiceRow({ service: s }: { service: Service }) {
  const open = { "aria-label": `Open ${s.name}`, className: cn(buttonVariants(), "h-10 w-18 px-0"), children: "Open" };
  return (
    <li className="flex items-center gap-4 px-5 py-4 not-first:border-t">
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span className="text-base leading-snug font-medium">{s.name}</span>
        <span className="text-sm leading-5 wrap-anywhere text-muted-foreground">{s.url ? s.description : (s.address ?? s.description)}</span>
      </div>
      <div className="flex shrink-0 items-center gap-4">
        <span
          className={cn(
            "inline-flex h-5 items-center rounded-full px-2 text-xs font-medium",
            s.status === "up" ? "bg-up text-up-foreground" : "bg-down text-destructive",
          )}
        >
          {s.status === "up" ? "Up" : "Down"}
        </span>
        {s.url?.startsWith(`${location.origin}/`) ? (
          <Link href={s.url.slice(location.origin.length)} {...open} />
        ) : s.url ? (
          <a href={s.url} {...open} />
        ) : (
          // Keeps the badges in one column when there's room for it.
          <span className="hidden w-18 min-[600px]:block" />
        )}
      </div>
    </li>
  );
}

function Message({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div role="status" className="flex flex-col gap-0.5 px-5 py-4 not-first:border-t">
      <p className="text-base font-medium">{title}</p>
      <p className="text-sm text-muted-foreground">{children}</p>
    </div>
  );
}

function LoadingRow() {
  return (
    <div role="status" aria-label="Loading services" className="flex items-center gap-4 px-5 py-4">
      <div className="flex flex-1 flex-col gap-2 py-1">
        <Skeleton className="h-4 w-24" />
        <Skeleton className="h-3.5 w-3/5" />
      </div>
      <Skeleton className="h-10 w-18" />
    </div>
  );
}

export function Services() {
  const { data, error } = usePoll(getServices, REFRESH_MS);
  const services = data && [...data.services].sort((a, b) => rank(a) - rank(b));

  return (
    <div className="rounded-xl bg-card text-card-foreground">
      {services && services.length > 0 && (
        <ul>
          {services.map((s) => (
            <ServiceRow key={s.id} service={s} />
          ))}
        </ul>
      )}
      {services?.length === 0 && !error && <Message title="Nothing here yet">Installed services and your own links show up here.</Message>}
      {error &&
        (data ? (
          <Message title="Can’t refresh right now">This list may be out of date. Trying again every few seconds.</Message>
        ) : (
          <Message title="Can’t load the services">The Pi didn’t answer properly. Trying again every few seconds.</Message>
        ))}
      {!data && !error && <LoadingRow />}
    </div>
  );
}
