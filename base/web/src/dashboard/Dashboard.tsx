import { useCallback, useEffect, useState } from "react";
import { AccountProvider } from "@/components/account";
import { Layer } from "@/components/Drawing";
import { LINK, Overview } from "@/components/Landscape";
import { NothingHere } from "@/components/NothingHere";
import { LoadingPage } from "@/components/Page";
import { Actions } from "@/dashboard/Actions";
import { ChangePassword } from "@/dashboard/ChangePassword";
import { Dialogs } from "@/dashboard/Dialogs";
import { Health } from "@/dashboard/Health";
import { Login } from "@/dashboard/Login";
import { Logs } from "@/dashboard/Logs";
import { Pihole } from "@/dashboard/Pihole";
import { Services } from "@/dashboard/Services";
import { UpdateNotice, UpdatePage } from "@/dashboard/Update";
import { headline, sceneOf } from "@/dashboard/headline";
import { cn } from "@/lib/utils";
import { DASHBOARD, Link, LOGS, navigate, PASSWORD, SIGN_IN, signInAgain, UPDATE, usePlace, useTitle } from "@/nav";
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
  useTitle(overview ? "Dashboard" : null);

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

  // From the menu of another page. Once, so a reload doesn't ask again.
  const askRestart = overview && signedIn && !!state?.restart;
  useEffect(() => {
    if (!askRestart) return;
    navigate(DASHBOARD, { replace: true });
    setDialog({ type: "restart-pi" });
  }, [askRestart]);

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
  const updating = status?.update?.state === "running";
  const restartPi = () => setDialog({ type: "restart-pi" });

  const page = () => {
    if (path === SIGN_IN) return <Login expired={state?.expired} onSignedIn={refresh} />;
    if (needsAdmin(path) && !signedIn) return <LoadingPage />; // still loading, or on the way to signing in
    if (path === PASSWORD) return <ChangePassword onChanged={refresh} onSignedOut={sessionEnded} />;
    if (path === UPDATE && status) {
      return (
        <UpdatePage
          status={status}
          offline={offline}
          onStarted={onUpdateStarted}
          onSignedOut={sessionEnded}
          onRestartPi={restartPi}
        />
      );
    }
    const service = path.startsWith(LOGS) && status?.services.find((s) => s.id === path.slice(LOGS.length));
    if (service) return <Logs key={service.id} service={service} onSignedOut={sessionEnded} />;
    return status ? <NothingHere /> : <LoadingPage />;
  };

  const under = top && (top.under || top.link) && (
    <>
      {top.under}{" "}
      {top.link === "sign-in" && (
        <Link href={SIGN_IN} state={{ from: DASHBOARD }} className={LINK}>
          Sign in to restart it
        </Link>
      )}
      {top.link === "update" && (
        <Link href={UPDATE} className={LINK}>
          See how far it is
        </Link>
      )}
    </>
  );
  const { update } = status ?? {};

  return (
    <AccountProvider
      value={{
        signedIn: status && !offline ? signedIn : null,
        onSignedOut,
        onRestartPi: restartPi,
        noRestart: updating,
        away: offline ? top : null,
      }}
    >
      {overview ? (
        <Overview
          title={top?.title}
          under={under}
          above={!offline && update && <UpdateNotice update={update} signedIn={signedIn} />}
          scene={sceneOf(status, offline)}
          nobody={!!offline}
          loading={!status && !offline}
        >
          {/* While offline, the last known values stay visible but can't be used. */}
          <div inert={!!offline} className={offline ? "brightness-[.72] saturate-[.3]" : undefined}>
            <Layer>
              <Services services={status?.services} admin={signedIn && !updating && !offline} offline={!!offline} open={setDialog} />
              <Health status={status} offline={offline} />
            </Layer>
            {status && (
              <div data-below className={cn("column pt-9", status.actions && "grid grid-cols-[minmax(0,1fr)_300px] gap-22 max-[962px]:grid-cols-1 max-[962px]:gap-16")}>
                <Pihole status={status} offline={!!offline} refresh={refresh} />
                {status.actions && <Actions actions={status.actions} offline={!!offline} updating={updating} onRestartPi={restartPi} />}
              </div>
            )}
          </div>
        </Overview>
      ) : (
        page()
      )}
      <Dialogs dialog={dialog} close={close} onSignedOut={sessionEnded} onRestart={onRestart} onRestartPi={onRestartPi} />
    </AccountProvider>
  );
}
