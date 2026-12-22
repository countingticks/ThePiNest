import type { ReactNode } from "react";
import { HouseScene } from "@/components/HouseScene";
import { buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { Link } from "@/nav";
import type { App, Store } from "@/types";

export const appPath = (id: string) => `/app/${id}`;

function Row({ app, note, children }: { app: App; note?: string | null; children: ReactNode }) {
  return (
    <li className="flex items-center gap-4 px-5 py-3.5 not-first:border-t">
      <div className="flex min-w-0 flex-1 flex-col">
        <span className="text-base font-medium wrap-anywhere">{app.name}</span>
        <span className="text-sm text-pretty wrap-anywhere text-muted-foreground">{app.description}</span>
        {note && <span className="text-sm">{note}</span>}
      </div>
      <div className="flex shrink-0 gap-2 phone:flex-col">{children}</div>
    </li>
  );
}

function Rows({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section aria-label={title} className="mt-10">
      <h2 className="mb-3 px-1 font-serif text-xl leading-[26px] font-medium">{title}</h2>
      <ul className="rounded-xl bg-card text-card-foreground">{children}</ul>
    </section>
  );
}

const Note = ({ children }: { children: ReactNode }) => (
  <li className="px-5 py-4 text-base text-pretty text-muted-foreground not-first:border-t">{children}</li>
);

const LoadingRow = () => (
  <li className="px-5 py-3.5">
    <Skeleton className="my-1 h-4 w-24" />
    <Skeleton className="mt-2 mb-0.5 h-3.5 w-52" />
  </li>
);

/** What's installed, and then what could be. */
export function List({ store }: { store: Store | null }) {
  return (
    <div className="surface-light mx-auto mb-18 w-[calc(100%-32px)] max-w-[1040px] rounded-2xl bg-panel px-4 pt-8 pb-12 text-foreground phone:mb-14 phone:w-[calc(100%-24px)] phone:px-3 phone:pt-5 phone:pb-3">
      <div className="mx-auto max-w-[760px]">
        <HouseScene />
        {/* The house stands on the first card, so that one has no title above it. */}
        <ul aria-label="Installed" aria-busy={!store} className="rounded-xl bg-card text-card-foreground">
          {!store && <LoadingRow />}
          {store?.installed.map((app) => (
            <Row key={app.id} app={app} note={app.available && "Update available"}>
              <Link
                href={store.signedIn ? appPath(app.id) : "/login"}
                state={store.signedIn ? null : { from: appPath(app.id) }}
                className={buttonVariants({ variant: "outline" })}
              >
                Manage
              </Link>
              <a href={app.url} className={cn(buttonVariants(), "phone:order-first")}>
                Open
              </a>
            </Row>
          ))}
          {store && !store.installed.length && <Note>No apps are installed yet.</Note>}
        </ul>
        {store && (
          <Rows title="You can install">
            {store.listed.map((app) => (
              <Row key={app.id} app={app}>
                <Link href={appPath(app.id)} className={buttonVariants({ variant: "outline" })}>
                  Install
                </Link>
              </Row>
            ))}
            {store.loading && <LoadingRow />}
            {store.problem && <Note>{store.problem}</Note>}
            {!store.loading && !store.problem && !store.listed.length && (
              <Note>{store.installed.length ? "You have all of them." : "There are no apps yet."}</Note>
            )}
          </Rows>
        )}
      </div>
    </div>
  );
}
