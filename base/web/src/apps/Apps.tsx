import { useCallback, useEffect } from "react";
import { FixedApp, InstalledApp, NewApp } from "@/apps/AppPage";
import { List } from "@/apps/List";
import { doing, WorkNotice, WorkPage } from "@/apps/WorkPage";
import { streetOf } from "@/apps/street";
import type { Work } from "@/apps/types";
import { useStore } from "@/apps/useStore";
import { AccountProvider } from "@/components/account";
import { LOST } from "@/components/Drawing";
import { LINK, Overview } from "@/components/Landscape";
import { NothingHere } from "@/components/NothingHere";
import { LoadingPage } from "@/components/Page";
import { Progress } from "@/components/ui/progress";
import { APPS, Link, navigate, SIGN_IN, signInAgain, usePlace, useTitle, WORK } from "@/nav";

const AWAY = { title: "The Pi doesn’t answer", under: "This page reconnects by itself." };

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
    if (!store) return <LoadingPage scene={streetOf(store)} />;
    if (path === WORK) return signedIn && <WorkPage store={store} offline={offline} />;
    const id = path.match(/^\/apps\/([^/]+)$/)?.[1];
    const same = { store, onStarted, onSignedOut: sessionEnded };
    const installed = store.installed.find((app) => app.id === id);
    if (installed?.fixed) return <FixedApp key={id} app={installed} {...same} />;
    if (installed) return <InstalledApp key={id} app={installed} {...same} />;
    const listed = store.listed.find((app) => app.id === id);
    if (listed) return <NewApp key={id} app={listed} {...same} />;
    if (id && store.loading) return <LoadingPage scene={streetOf(store)} />;
    return <NothingHere>{id && "There’s no app with this name."}</NothingHere>;
  };

  const front = () => {
    const scene = streetOf(store);
    const work = store?.work;
    if (offline) return { title: AWAY.title, under: AWAY.under, nobody: true, scene: { ...LOST, ...scene } };
    if (work?.do && work.state === "running") {
      return {
        title: doing(work),
        under: (
          <div className="mt-5 max-w-[360px]">
            <Progress label="Progress" percent={work.percent} />
            <p role="status" className="mt-2.5 text-[15px] leading-[22px]">
              {work.step ?? "Starting"}.{" "}
              <Link href={WORK} className={LINK}>
                See more
              </Link>
            </p>
          </div>
        ),
        scene,
      };
    }
    return {
      title: "Apps",
      under: store && !store.installed.length ? "Nobody lives next door yet." : "Every app you install moves in next door.",
      above: work && <WorkNotice work={work} />,
      scene,
    };
  };

  return (
    <AccountProvider
      value={{ signedIn: store && !offline ? signedIn : null, onSignedOut, noRestart: store?.work.state === "running", away: offline ? AWAY : null }}
    >
      {overview ? (
        <Overview {...front()} loading={!store && !offline}>
          {/* While offline, the last known list stays visible but can't be used. */}
          <div inert={offline} className={offline ? "brightness-[.72] saturate-[.3]" : undefined}>
            <List store={store} offline={offline} />
          </div>
        </Overview>
      ) : (
        page()
      )}
    </AccountProvider>
  );
}
