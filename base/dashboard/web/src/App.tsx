import { useCallback, useEffect, useState } from "react";
import { post } from "@/api";
import { Actions } from "@/components/Actions";
import { AdminPage, PageText } from "@/components/AdminPage";
import { ChangePassword } from "@/components/ChangePassword";
import { Dialogs } from "@/components/Dialogs";
import { Health } from "@/components/Health";
import { Login } from "@/components/Login";
import { Logs } from "@/components/Logs";
import { Pihole } from "@/components/Pihole";
import { Services } from "@/components/Services";
import { UPDATE, UpdateNotice, UpdatePage } from "@/components/Update";
import { Button, buttonVariants } from "@/components/ui/button";
import { headline } from "@/headline";
import { cn } from "@/lib/utils";
import { Link, navigate, usePlace } from "@/nav";
import type { DialogState, Service } from "@/types";
import { useDashboard } from "@/useDashboard";

const LOGIN = "/admin/login";
const PASSWORD = "/admin/password";
const LOGS = "/admin/logs/";

const toLogin = () => {
  if (location.pathname !== LOGIN) navigate(LOGIN, { state: { from: location.pathname, expired: true } });
};

export default function App() {
  const { path, state } = usePlace();
  const [dialog, setDialog] = useState<DialogState>(null);
  const close = useCallback(() => setDialog(null), []);
  const { status, offline, refresh, patch } = useDashboard(toLogin);
  const signedIn = !!status?.signedIn;
  const top = headline(status, offline);
  const overview = path === "/";

  /** The Pi said this session is over, before the next status did. */
  const sessionEnded = useCallback(() => {
    patch({ signedIn: false, actions: undefined });
    setDialog(null);
    toLogin();
  }, [patch]);

  useEffect(() => {
    if (!status) return;
    if (signedIn && (path === LOGIN || path === "/admin")) navigate(state?.from ?? "/", { replace: true });
    else if (!signedIn && path !== LOGIN && /^\/admin(\/|$)/.test(path)) navigate(LOGIN, { replace: true, state: { from: path } });
  }, [status, signedIn, path, state]);

  // A confirmation doesn't outlive its page.
  useEffect(() => close, [path, close]);

  const signOut = async () => {
    await post("/api/sign-out").catch(() => {});
    patch({ signedIn: false, actions: undefined });
    navigate("/");
    await refresh();
  };

  const onRestart = (service: Service) => {
    if (service.id === "dashboard") patch({ goingAway: "dashboard" });
    else {
      patch({
        services: status?.services.map((s) => (s.id === service.id ? { ...s, state: "restarting", restartFailed: false } : s)),
      });
    }
    void refresh();
  };
  const onRestartPi = () => {
    patch({ goingAway: "pi" });
    void refresh();
  };

  const onUpdateStarted = () => {
    if (status?.update) patch({ update: { ...status.update, state: "running", step: null, percent: 0, back: false } });
    void refresh();
  };
  // Its page says itself that the dashboard is away.
  const updating = status?.update?.state === "running";
  const covered = offline === "update" && path === UPDATE;

  const page = () => {
    if (path === LOGIN) return <Login expired={state?.expired} onSignedIn={refresh} />;
    if (path.startsWith("/admin") && !signedIn) return null; // still loading, or on the way to signing in
    if (path === PASSWORD) return <ChangePassword onChanged={refresh} onSignedOut={sessionEnded} />;
    if (path === UPDATE && status) {
      return (
        <UpdatePage
          status={status}
          offline={offline}
          onStarted={onUpdateStarted}
          onSignedOut={sessionEnded}
          onRestartPi={() => setDialog({ type: "restart-pi" })}
        />
      );
    }
    const service = path.startsWith(LOGS) && status?.services.find((s) => s.id === path.slice(LOGS.length));
    if (service) return <Logs key={service.id} service={service} onSignedOut={sessionEnded} />;
    if (path === "/admin") return null;
    return (
      <AdminPage title="Nothing here">
        <PageText>This address doesn’t lead to a page.</PageText>
        <Link href="/" className={cn(buttonVariants(), "mt-7 w-full")}>
          Back to the dashboard
        </Link>
      </AdminPage>
    );
  };

  const link = buttonVariants({ variant: "text" });
  return (
    <>
      <header className="mx-auto flex h-19 max-w-[1088px] items-center px-6 text-sm">
        {!overview && (
          <Link href="/" className={cn(link, "-ml-3")}>
            Back to the dashboard
          </Link>
        )}
        {status && !offline && (
          <div className="-mr-3 ml-auto flex">
            {signedIn && overview && (
              <Link href={PASSWORD} className={link}>
                Change password
              </Link>
            )}
            {signedIn && (
              <Button variant="text" onClick={signOut}>
                Sign out
              </Button>
            )}
            {!signedIn && overview && (
              <Link href={LOGIN} className={link}>
                Sign in
              </Link>
            )}
          </div>
        )}
      </header>
      <main>
        {overview && !offline && status?.update && <UpdateNotice update={status.update} signedIn={signedIn} />}
        {(overview || (offline && !covered)) && (
          <div aria-live="polite" className="px-6 pt-9 pb-10 text-center">
            <h1 className="min-h-[1.12em] font-serif text-[clamp(36px,4.4vw,52px)] leading-[1.12] font-medium tracking-[-0.02em] text-balance">
              {top?.title}
            </h1>
            {top?.under && (
              <p className="mx-auto mt-2.5 max-w-[520px] text-[17px] leading-[26px] text-balance text-muted-foreground">{top.under}</p>
            )}
          </div>
        )}
        {/* While offline, the last known values stay visible but can't be used. */}
        <div inert={!!offline} className={offline && !covered ? "opacity-40" : undefined}>
          {overview ? (
            <>
              <Services services={status?.services} signedIn={signedIn && !updating} open={setDialog} />
              <Health status={status} offline={offline} />
              {status && <Pihole status={status} refresh={refresh} />}
              {status?.actions && <Actions actions={status.actions} updating={updating} onRestartPi={() => setDialog({ type: "restart-pi" })} />}
            </>
          ) : (
            page()
          )}
        </div>
      </main>
      <Dialogs dialog={dialog} close={close} onSignedOut={sessionEnded} onRestart={onRestart} onRestartPi={onRestartPi} />
    </>
  );
}
