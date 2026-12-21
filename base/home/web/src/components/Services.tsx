import type { ReactNode } from "react";
import { Badge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import { Item, ItemActions, ItemContent, ItemDescription, ItemGroup, ItemTitle } from "@/components/ui/item";
import { Skeleton } from "@/components/ui/skeleton";
import type { Service, ServicesResponse } from "@/types";
import { usePoll } from "@/usePoll";

const REFRESH_MS = 10_000;

/** Websites first, then everything else; within each, services that are down go last. */
const rank = (s: Service) => (s.url ? 0 : 2) + (s.status === "down" ? 1 : 0);

function ServiceRow({ service: s }: { service: Service }) {
  return (
    <Item role="listitem" variant="outline" className="flex-nowrap gap-4 rounded-none border-0 px-5 py-4 not-first:border-t">
      <ItemContent className="min-w-0 gap-0.5">
        <ItemTitle className="text-base">{s.name}</ItemTitle>
        <ItemDescription className="line-clamp-none leading-5 wrap-anywhere">
          {s.url ? s.description : (s.address ?? s.description)}
        </ItemDescription>
      </ItemContent>
      <ItemActions className="shrink-0 gap-4">
        <Badge variant={s.status}>{s.status === "up" ? "Up" : "Down"}</Badge>
        {s.url ? (
          <a href={s.url} aria-label={`Open ${s.name}`} className={buttonVariants({ size: "row" })}>
            Open
          </a>
        ) : (
          // Keeps the badges in one column when there's room for it.
          <span className="hidden w-18 min-[600px]:block" />
        )}
      </ItemActions>
    </Item>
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
  const { data, error } = usePoll<ServicesResponse>("/api/services", REFRESH_MS);
  const services = data && [...data.services].sort((a, b) => rank(a) - rank(b));

  return (
    <div className="rounded-xl bg-card text-card-foreground">
      {services && services.length > 0 && (
        <ItemGroup className="gap-0">
          {services.map((s) => (
            <ServiceRow key={s.id} service={s} />
          ))}
        </ItemGroup>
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
