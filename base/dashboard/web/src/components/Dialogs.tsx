import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, get, post } from "@/api";
import { Button } from "@/components/ui/button";
import { Dialog, DialogButtons, DialogText, DialogTitle } from "@/components/ui/dialog";
import { cn } from "@/lib/utils";
import type { DialogState, Service } from "@/types";

type Close = () => void;

function ErrorLine({ children }: { children: string }) {
  return (
    <p role="alert" className="mt-1.5 text-sm text-destructive">
      {children}
    </p>
  );
}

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

function SignIn({ expired, onSignedIn, close }: { expired: boolean; onSignedIn: () => Promise<void>; close: Close }) {
  const [error, setError] = useState<{ text: string; wrong?: boolean; lockedUntil?: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const field = useRef<HTMLInputElement>(null);
  const lockedUntil = error?.lockedUntil;

  useEffect(() => {
    if (!lockedUntil) return;
    const timer = window.setTimeout(() => setError(null), lockedUntil - Date.now());
    return () => clearTimeout(timer);
  }, [lockedUntil]);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const input = field.current!;
    if (!input.value || busy) return input.focus();
    setBusy(true);
    try {
      await post("/api/sign-in", { password: input.value });
      await onSignedIn();
      return close();
    } catch (err) {
      const { code, body } = err instanceof ApiError ? err : new ApiError(0, {});
      if (code === 429) {
        const seconds = body.seconds ?? 300;
        const minutes = Math.ceil(seconds / 60);
        input.value = "";
        setError({
          text: `Too many attempts. Try again in ${minutes} ${minutes === 1 ? "minute" : "minutes"}.`,
          lockedUntil: Date.now() + seconds * 1000,
        });
      } else if (code === 401) {
        setError({ text: "Wrong password", wrong: true });
        input.select();
      } else if (body.error === "setup") {
        setError({ text: "No admin password is set yet. On the Pi, run: sudo pinest password admin" });
      } else {
        setError({ text: "The Pi didn’t answer. Try again." });
      }
    }
    setBusy(false);
  };

  return (
    <form onSubmit={submit}>
      <DialogTitle>Sign in</DialogTitle>
      {expired && <DialogText>You were signed out after a while without activity.</DialogText>}
      {/* Tells password managers which login this is. */}
      <input type="text" name="username" autoComplete="username" value="admin" readOnly hidden />
      <label htmlFor="password" className="mt-5 block text-sm font-medium">
        Password
      </label>
      <input
        ref={field}
        id="password"
        type="password"
        autoComplete="current-password"
        disabled={!!lockedUntil}
        aria-invalid={error?.wrong}
        aria-describedby="password-error"
        className={cn(
          "mt-1.5 h-11 w-full rounded-lg border bg-card px-3 text-base text-foreground [color-scheme:light] disabled:opacity-50",
          error?.wrong ? "border-destructive" : "border-foreground/40",
        )}
      />
      <div id="password-error">{error && <ErrorLine>{error.text}</ErrorLine>}</div>
      <DialogButtons>
        <Button variant="outline" onClick={close}>
          Cancel
        </Button>
        <Button type="submit" disabled={busy || !!lockedUntil}>
          Sign in
        </Button>
      </DialogButtons>
    </form>
  );
}

function Logs({ service, onSignedOut, close }: { service: Service; onSignedOut: () => void; close: Close }) {
  const [lines, setLines] = useState<string[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  const box = useRef<HTMLPreElement>(null);

  const load = useCallback(async () => {
    setBusy(true);
    try {
      setLines((await get<{ lines: string[] }>(`/api/logs?service=${service.id}`, 20_000)).lines);
      setFailed(false);
    } catch (e) {
      if (e instanceof ApiError && e.code === 401) return onSignedOut();
      setFailed(true);
    }
    setBusy(false);
  }, [service.id, onSignedOut]);

  useEffect(() => void load(), [load]);
  useEffect(() => {
    if (box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [lines]);

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <DialogTitle>{service.name} logs</DialogTitle>
        <div className="flex gap-2 phone:w-full phone:*:flex-1">
          <Button variant="outline" disabled={busy} onClick={load}>
            Refresh
          </Button>
          <Button onClick={close}>Close</Button>
        </div>
      </div>
      <p className="mt-0.5 text-sm text-muted-foreground">Last 100 lines, newest at the bottom</p>
      {failed && <ErrorLine>Can’t read the logs right now.</ErrorLine>}
      <pre
        ref={box}
        tabIndex={0}
        aria-label={`${service.name} logs`}
        className="mt-4 max-h-[440px] overflow-auto rounded-lg bg-logs p-4 font-mono text-[13px] leading-5 wrap-anywhere whitespace-pre-wrap [color-scheme:light]"
      >
        {lines ? lines.join("\n") || "No log lines." : failed ? "" : "Loading…"}
      </pre>
    </>
  );
}

export function Dialogs({ dialog, close, onSignedIn, onSignedOut, onRestart, onRestartPi }: {
  dialog: DialogState;
  close: Close;
  onSignedIn: () => Promise<void>;
  onSignedOut: () => void;
  onRestart: (service: Service) => void;
  onRestartPi: () => void;
}) {
  return (
    <Dialog open={!!dialog} onClose={close} wide={dialog?.type === "logs"}>
      {dialog?.type === "restart" && (
        <Confirm
          title={`Restart ${dialog.service.the}?`}
          text={dialog.service.restart}
          button="Restart"
          close={close}
          onSignedOut={onSignedOut}
          run={async () => {
            await post("/api/restart", { service: dialog.service.id });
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
            await post("/api/restart-pi");
            onRestartPi();
          }}
        />
      )}
      {dialog?.type === "sign-in" && <SignIn expired={dialog.expired} onSignedIn={onSignedIn} close={close} />}
      {dialog?.type === "logs" && <Logs service={dialog.service} onSignedOut={onSignedOut} close={close} />}
    </Dialog>
  );
}
