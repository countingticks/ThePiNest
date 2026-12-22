import { useCallback, useEffect } from "react";
import { post } from "@/api";
import { InstalledApp, NewApp } from "@/components/AppPage";
import { List } from "@/components/List";
import { Login } from "@/components/Login";
import { Page, PageText } from "@/components/Page";
import { WORK, WorkNotice, WorkPage } from "@/components/WorkPage";
import { Button, buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { Link, navigate, usePlace } from "@/nav";
import type { Work } from "@/types";
import { useStore } from "@/useStore";

const LOGIN = "/login";

const toLogin = () => {
  if (location.pathname !== LOGIN) navigate(LOGIN, { state: { from: location.pathname, expired: true } });
};

export default function App() {
  const { path, state } = usePlace();
  const { store, offline, refresh, patch } = useStore(toLogin);
  const signedIn = !!store?.signedIn;
  const overview = path === "/";

  /** The Pi said this session is over, before the next answer did. */
  const sessionEnded = useCallback(() => {
    patch({ signedIn: false });
    toLogin();
  }, [patch]);

  useEffect(() => {
    if (!store) return;
    if (signedIn && path === LOGIN) navigate(state?.from ?? "/", { replace: true });
    else if (!signedIn && path === WORK) navigate(LOGIN, { replace: true, state: { from: path } });
  }, [store, signedIn, path, state]);

  const signOut = async () => {
    await post("/api/sign-out").catch(() => {});
    patch({ signedIn: false });
    navigate("/");
    await refresh();
  };

  const onStarted = (work: Work) => {
    patch({ work });
    navigate(WORK);
    void refresh();
  };

  const page = () => {
    if (path === LOGIN) return <Login expired={state?.expired} onSignedIn={refresh} />;
    if (!store) return null;
    if (path === WORK) return signedIn ? <WorkPage store={store} offline={offline} /> : null;
    const id = path.match(/^\/app\/([^/]+)$/)?.[1];
    const same = { store, onStarted, onSignedOut: sessionEnded };
    const installed = store.installed.find((app) => app.id === id);
    if (installed) return <InstalledApp key={id} app={installed} {...same} />;
    const listed = store.listed.find((app) => app.id === id);
    if (listed) return <NewApp key={id} app={listed} {...same} />;
    if (id && store.loading) return null;
    return (
      <Page title="Nothing here">
        <PageText>{id ? "There’s no app with this name." : "This address doesn’t lead to a page."}</PageText>
        <Link href="/" className={cn(buttonVariants(), "mt-7 w-full")}>
          Back to the apps
        </Link>
      </Page>
    );
  };

  const link = buttonVariants({ variant: "text" });
  return (
    <>
      <header className="mx-auto flex h-19 max-w-[1088px] items-center px-6 text-sm">
        {!overview ? (
          <Link href="/" className={cn(link, "-ml-3")}>
            Back to the apps
          </Link>
        ) : (
          store && (
            <a href={`http://${store.domain}`} className={cn(link, "-ml-3")}>
              Home page
            </a>
          )
        )}
        {store && !offline && (
          <div className="-mr-3 ml-auto flex">
            {signedIn ? (
              <Button variant="text" onClick={signOut}>
                Sign out
              </Button>
            ) : (
              path !== LOGIN && (
                <Link href={LOGIN} state={{ from: path }} className={link}>
                  Sign in
                </Link>
              )
            )}
          </div>
        )}
      </header>
      <main>
        {overview && !offline && store && <WorkNotice work={store.work} />}
        {(overview || (offline && path !== WORK)) && (
          <div aria-live="polite" className="px-6 pt-9 pb-10 text-center">
            <h1 className="min-h-[1.12em] font-serif text-[clamp(36px,4.4vw,52px)] leading-[1.12] font-medium tracking-[-0.02em] text-balance">
              {offline ? "The Pi doesn’t answer" : "Apps"}
            </h1>
            <p className="mx-auto mt-2.5 max-w-[520px] text-[17px] leading-[26px] text-balance text-muted-foreground">
              {offline ? "This page reconnects by itself." : "What else your Pi can do for everyone at home."}
            </p>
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
