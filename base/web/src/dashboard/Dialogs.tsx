import { useState } from "react";
import { ApiError, post } from "@/api";
import { ErrorLine } from "@/components/Page";
import { Button } from "@/components/ui/button";
import { Dialog, DialogButtons, DialogText, DialogTitle } from "@/components/ui/dialog";
import type { DialogState, Service } from "@/dashboard/types";

type Close = () => void;

function Confirm({ title, text, button, danger, run, onSignedOut, close }: {
  title: string;
  text: string;
  button: string;
  danger?: boolean;
  run: () => Promise<void>;
  onSignedOut: () => void;
  close: Close;
}) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const confirm = async () => {
    setBusy(true);
    setFailed(false);
    try {
      await run();
      close();
    } catch (e) {
      const code = e instanceof ApiError ? e.code : 0;
      if (code === 401) onSignedOut();
      else if (code === 409) close(); // it's already restarting
      else {
        setFailed(true);
        setBusy(false);
      }
    }
  };
  return (
    <>
      <DialogTitle>{title}</DialogTitle>
      <DialogText>{text}</DialogText>
      {failed && <ErrorLine>That didn’t get through to the Pi. Try again.</ErrorLine>}
      <DialogButtons>
        <Button variant="outline" onClick={close}>
          Cancel
        </Button>
        <Button variant={danger ? "danger" : "solid"} disabled={busy} onClick={confirm}>
          {button}
        </Button>
      </DialogButtons>
    </>
  );
}

export function Dialogs({ dialog, close, onSignedOut, onRestart, onRestartPi }: {
  dialog: DialogState;
  close: Close;
  onSignedOut: () => void;
  onRestart: (service: Service) => void;
  onRestartPi: () => void;
}) {
  return (
    <Dialog open={!!dialog} onClose={close}>
      {dialog?.type === "restart" && (
        <Confirm
          title={`Restart ${dialog.service.the}?`}
          text={dialog.service.restart}
          button="Restart"
          close={close}
          onSignedOut={onSignedOut}
          run={async () => {
            await post("/api/dashboard/restart", { service: dialog.service.id });
            onRestart(dialog.service);
          }}
        />
      )}
      {dialog?.type === "restart-pi" && (
        <Confirm
          title="Restart the Pi?"
          text="Everything goes offline for a minute or two: ad blocking, the home page and this dashboard. If it doesn’t come back, someone has to unplug it and plug it in again."
          button="Restart the Pi"
          danger
          close={close}
          onSignedOut={onSignedOut}
          run={async () => {
            await post("/api/dashboard/restart-pi");
            onRestartPi();
          }}
        />
      )}
    </Dialog>
  );
}
