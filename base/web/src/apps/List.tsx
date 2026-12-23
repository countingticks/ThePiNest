import type { ReactNode } from "react";
import type { App, Installed, Store } from "@/apps/types";
import { Mark } from "@/components/Drawing";
import { Fade } from "@/components/Moves";
import { Arrow, Dots } from "@/components/icons";
import { buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { appPath, Link, SIGN_IN } from "@/nav";

/** An installed app's row opens it, like on the home page. What else it can do sits on top of that. */
function Row({ app, text, home, url, children }: { app: App; text: string; home?: number; url?: string; children: ReactNode }) {
  return (
    <li
      data-row
      className={cn(
        "relative -mx-7 flex min-h-19 items-center gap-4 px-7 py-3.5 phone:-mx-5 phone:gap-2.5 phone:px-5",
        "not-first:before:absolute not-first:before:inset-x-7 not-first:before:top-0 not-first:before:border-t phone:not-first:before:inset-x-5",
        url && "transition-[background-color] hover:bg-primary/12",
      )}
    >
      <Mark index={home} />
      <div className="min-w-0 flex-1">
        <p className="text-lg leading-[26px] font-medium wrap-anywhere">
          {url ? (
            <a href={url} className="covers">
              {app.name}
            </a>
          ) : (
            app.name
          )}
        </p>
        <Fade as="p" value={text} className="text-[15px] leading-[22px] wrap-anywhere text-muted-foreground">
          {text}
        </Fade>
      </div>
      <div className="flex items-center gap-4.5 phone:gap-1">{children}</div>
    </li>
  );
}

function InstalledRow({ app, home, signedIn, offline }: { app: Installed; home: number; signedIn: boolean; offline: boolean }) {
  const manage = {
    href: signedIn || app.fixed ? appPath(app.id) : SIGN_IN,
    state: signedIn || app.fixed ? null : { from: appPath(app.id) },
  };
  return (
    <Row app={app} home={home} url={app.url} text={app.available ? (app.fixed ? "A new version is available." : `Version ${app.available} is available.`) : app.description}>
      {!offline && (
        <>
          <Link
            {...manage}
            aria-label={`${app.available ? "Update" : "Manage"} ${app.name}`}
            className={cn(buttonVariants({ variant: app.available ? "solid" : "soft" }), "relative phone:hidden")}
          >
            {app.available ? "Update" : "Manage"}
          </Link>
          <Link {...manage} aria-label={`Manage ${app.name}`} className={cn(buttonVariants({ variant: "icon" }), "relative hidden phone:inline-flex")}>
            <Dots />
          </Link>
          <Arrow />
        </>
      )}
    </Row>
  );
}

const Part = ({ title, children }: { title: string; children: ReactNode }) => (
  <section data-row aria-label={title} className="not-first:mt-3.5 not-first:border-t not-first:pt-5.5">
    <h2 className="mb-1 font-serif text-[22px] leading-[30px] font-medium">{title}</h2>
    {children}
  </section>
);

const Line = ({ children }: { children: ReactNode }) => (
  <p data-row className="pt-3 pb-3.5 text-base leading-[25px] text-pretty text-muted-foreground">{children}</p>
);

const Loading = () => (
  <ul aria-label="Loading">
    {[0, 1].map((i) => (
      <li key={i} className="flex min-h-19 items-center gap-4 not-first:border-t">
        <Skeleton className="size-9" />
        <div className="grid gap-2">
          <Skeleton className="h-[17px] w-[90px]" />
          <Skeleton className="h-3.5 w-[220px]" />
        </div>
      </li>
    ))}
  </ul>
);

/** What's installed, and then what could be. */
export function List({ store, offline }: { store: Store | null; offline: boolean }) {
  const some = !!store?.installed.length;
  const own = !!store?.installed.some((app) => !app.fixed);
  // One that's moving in isn't here any more.
  const listed = store?.listed.filter((app) => !(store.work.state === "running" && store.work.id === app.id)) ?? [];
  return (
    <div aria-busy={!store} className="surface sheet rounded-b-2xl bg-card px-7 pt-6.5 pb-3.5 text-foreground phone:px-5">
      <Part title="Installed">
        {!store && <Loading />}
        {store && !some && <Line>No apps yet.{listed.length > 0 && " Pick the first one below, and it moves in next door."}</Line>}
        {some && (
          <ul>
            {store.installed.map((app, i) => (
              <InstalledRow key={app.id} app={app} home={i} signedIn={store.signedIn} offline={offline} />
            ))}
          </ul>
        )}
      </Part>
      <Part title="You can install">
        {listed.length > 0 && (
          <ul>
            {listed.map((app) => (
              <Row key={app.id} app={app} text={app.description}>
                {!offline && (
                  <Link href={appPath(app.id)} aria-label={`Install ${app.name}`} className={cn(buttonVariants({ variant: "soft" }), "phone:px-[15px]")}>
                    <svg aria-hidden="true" width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" className="-ml-1">
                      <path d="M7 2v10M2 7h10" />
                    </svg>
                    Install
                  </Link>
                )}
              </Row>
            ))}
          </ul>
        )}
        {(!store || store.loading) && <Loading />}
        {store?.problem && (
          <Line>
            {store.problem.replaceAll("'", "’")}
            {some && " What’s installed keeps running."}
          </Line>
        )}
        {store && !store.loading && !store.problem && !listed.length && (
          <Line>{own ? "You have all of them." : "There are no apps yet."}</Line>
        )}
      </Part>
    </div>
  );
}
