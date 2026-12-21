import { useCallback, useRef, useState } from "react";
import { post } from "@/api";
import { Actions } from "@/components/Actions";
import { Dialogs } from "@/components/Dialogs";
import { Health } from "@/components/Health";
import { Pihole } from "@/components/Pihole";
import { Services } from "@/components/Services";
import { Button } from "@/components/ui/button";
import { headline } from "@/headline";
import type { DialogState, Service } from "@/types";
import { useDashboard } from "@/useDashboard";

export default function App() {
  const [dialog, setDialog] = useState<DialogState>(null);
  const signingOut = useRef(false);

  const sessionEnded = useCallback(() => {
    if (!signingOut.current) setDialog({ type: "sign-in", expired: true });
  }, []);
  const { status, offline, refresh, patch } = useDashboard(sessionEnded);
  const close = useCallback(() => setDialog(null), []);
  const signedIn = !!status?.signedIn;
  const top = headline(status, offline);

  const signOut = async () => {
    signingOut.current = true;
    await post("/api/sign-out").catch(() => {});
    await refresh();
    signingOut.current = false;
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

  return (
    <>
      <header className="mx-auto flex h-19 max-w-[1088px] items-center justify-end px-6 text-sm">
        {status && !offline && (
          <Button variant="text" className="-mr-3" onClick={signedIn ? signOut : () => setDialog({ type: "sign-in", expired: false })}>
            {signedIn ? "Sign out" : "Sign in"}
          </Button>
        )}
      </header>
      <main>
        <div aria-live="polite" className="px-6 pt-9 pb-10 text-center">
          <h1 className="min-h-[1.12em] font-serif text-[clamp(36px,4.4vw,52px)] leading-[1.12] font-medium tracking-[-0.02em] text-balance">
            {top?.title}
          </h1>
          {top?.under && (
            <p className="mx-auto mt-2.5 max-w-[520px] text-[17px] leading-[26px] text-balance text-muted-foreground">{top.under}</p>
          )}
        </div>
        {/* While offline, the last known values stay visible but can't be used. */}
        <div inert={!!offline} className={offline ? "opacity-40" : undefined}>
          <Services services={status?.services} signedIn={signedIn} open={setDialog} />
          <Health status={status} offline={offline} />
          {status && <Pihole status={status} refresh={refresh} />}
          {status?.actions && <Actions actions={status.actions} onRestartPi={() => setDialog({ type: "restart-pi" })} />}
        </div>
      </main>
      <Dialogs
        dialog={dialog}
        close={close}
        onSignedIn={refresh}
        onSignedOut={sessionEnded}
        onRestart={onRestart}
        onRestartPi={onRestartPi}
      />
    </>
  );
}
