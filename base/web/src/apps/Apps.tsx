import { useCallback, useEffect } from "react";
import { InstalledApp, NewApp } from "@/apps/AppPage";
import { Header } from "@/components/Header";
import { NothingHere } from "@/components/NothingHere";
import { List } from "@/apps/List";
import { WorkNotice, WorkPage } from "@/apps/WorkPage";
import { APPS, navigate, SIGN_IN, signInAgain, usePlace, useTitle, WORK } from "@/nav";
import type { Work } from "@/apps/types";
import { useStore } from "@/apps/useStore";

/** The apps: the list, each one, and what the Pi is doing with them. */
export function Apps() {
  const { path } = usePlace();
  const { store, offline, refresh, patch } = useStore(signInAgain);
  const signedIn = !!store?.signedIn;
  const overview = path === APPS;
  useTitle(overview ? "Apps" : null);

  /** The Pi said this session is over, before the next answer did. */
  const sessionEnded = useCallback(() => {
    patch({ signedIn: false });
    signInAgain();
  }, [patch]);

  useEffect(() => {
    if (store && !signedIn && path === WORK) navigate(SIGN_IN, { replace: true, state: { from: path } });
  }, [store, signedIn, path]);

  const onSignedOut = () => {
    patch({ signedIn: false });
    void refresh();
  };

  const onStarted = (work: Work) => {
    patch({ work });
    navigate(WORK);
    void refresh();
  };

  const page = () => {
    if (!store) return null;
    if (path === WORK) return signedIn ? <WorkPage store={store} offline={offline} /> : null;
    const id = path.match(/^\/apps\/([^/]+)$/)?.[1];
    const same = { store, onStarted, onSignedOut: sessionEnded };
    const installed = store.installed.find((app) => app.id === id);
    if (installed) return <InstalledApp key={id} app={installed} {...same} />;
    const listed = store.listed.find((app) => app.id === id);
    if (listed) return <NewApp key={id} app={listed} {...same} />;
    if (id && store.loading) return null;
    return <NothingHere>{id && "There’s no app with this name."}</NothingHere>;
  };

  return (
    <>
      <Header signedIn={store && !offline ? signedIn : null} onSignedOut={onSignedOut} />
      <main>
        {overview && !offline && store && <WorkNotice work={store.work} />}
        {(overview || (offline && path !== WORK)) && (
          <div aria-live="polite" className="px-6 pt-9 pb-10 text-center">
            <h1 className="min-h-[1.12em] font-serif text-[clamp(36px,4.4vw,52px)] leading-[1.12] font-medium tracking-[-0.02em] text-balance">
              {offline ? "The Pi doesn’t answer" : "Apps"}
            </h1>
            {offline && <p className="mt-2.5 text-[17px] leading-[26px] text-muted-foreground">This page reconnects by itself.</p>}
          </div>
        )}
        {/* While offline, the last known list stays visible but can't be used. */}
        <div inert={offline} className={offline && path !== WORK ? "opacity-40" : undefined}>
          {overview ? <List store={store} /> : page()}
        </div>
      </main>
    </>
  );
}
