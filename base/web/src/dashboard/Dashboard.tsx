import { useCallback, useEffect, useState } from "react";
import { Header } from "@/components/Header";
import { NothingHere } from "@/components/NothingHere";
import { Actions } from "@/dashboard/Actions";
import { ChangePassword } from "@/dashboard/ChangePassword";
import { Dialogs } from "@/dashboard/Dialogs";
import { Health } from "@/dashboard/Health";
import { Login } from "@/dashboard/Login";
import { Logs } from "@/dashboard/Logs";
import { Pihole } from "@/dashboard/Pihole";
import { Services } from "@/dashboard/Services";
import { UpdateNotice, UpdatePage } from "@/dashboard/Update";
import { headline } from "@/dashboard/headline";
import { DASHBOARD, LOGS, navigate, PASSWORD, SIGN_IN, signInAgain, UPDATE, usePlace, useTitle } from "@/nav";
import type { DialogState, Service } from "@/dashboard/types";
import { useDashboard } from "@/dashboard/useDashboard";

const needsAdmin = (path: string) => path === PASSWORD || path === UPDATE || path.startsWith(LOGS);

/** The dashboard, and the admin's own pages: signing in, the password, logs and updates. */
export function Dashboard() {
  const { path, state } = usePlace();
  const [dialog, setDialog] = useState<DialogState>(null);
  const close = useCallback(() => setDialog(null), []);
  const { status, offline, refresh, patch } = useDashboard(signInAgain);
  const signedIn = !!status?.signedIn;
  const top = headline(status, offline);
  const overview = path === DASHBOARD;
  useTitle(overview ? "Pi dashboard" : null);

  /** The Pi said this session is over, before the next status did. */
  const sessionEnded = useCallback(() => {
    patch({ signedIn: false, actions: undefined });
    setDialog(null);
    signInAgain();
  }, [patch]);

  useEffect(() => {
    if (!status) return;
    if (signedIn && path === SIGN_IN) navigate(state?.from ?? DASHBOARD, { replace: true });
    else if (!signedIn && needsAdmin(path)) navigate(SIGN_IN, { replace: true, state: { from: path } });
  }, [status, signedIn, path, state]);

  // A confirmation doesn't outlive its page.
  useEffect(() => close, [path, close]);

  const onSignedOut = () => {
    patch({ signedIn: false, actions: undefined });
    void refresh();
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
    if (path === SIGN_IN) return <Login expired={state?.expired} onSignedIn={refresh} />;
    if (needsAdmin(path) && !signedIn) return null; // still loading, or on the way to signing in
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
    return status ? <NothingHere /> : null;
  };

  return (
    <>
      <Header signedIn={status && !offline ? signedIn : null} onSignedOut={onSignedOut} />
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
