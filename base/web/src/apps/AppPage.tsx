import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { ApiError, post } from "@/api";
import { ErrorLine, Page, PageText } from "@/components/Page";
import { Button, buttonVariants } from "@/components/ui/button";
import { Dialog, DialogButtons, DialogText, DialogTitle } from "@/components/ui/dialog";
import { cn } from "@/lib/utils";
import { Link, SIGN_IN } from "@/nav";
import type { App, Installed, Store, Work } from "@/apps/types";

type Start = (work: Work) => void;
const LOST = "That didn’t get through to the Pi. Try again.";

/** Asks the Pi to do something. The page for the work takes over once it says yes. */
function useAsk(app: App, onStarted: Start, onSignedOut: () => void) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ask = async (what: "install" | "move" | "remove", more: { address: string } | { data: boolean }) => {
    setBusy(true);
    setError(null);
    try {
      await post(`/api/apps/${what}`, { id: app.id, ...more });
      return onStarted({ state: "running", do: what, id: app.id, name: app.name, address: "address" in more ? more.address : null, percent: 0 });
    } catch (e) {
      const { code, body } = e instanceof ApiError ? e : new ApiError(0, {});
      if (code === 401) onSignedOut();
      else if (body.error === "address") setError(`This address ${body.problem}.`);
      else if (code === 409) setError("The Pi is busy with something else. Try again when that’s finished.");
      else if (body.error === "dashboard") setError("The dashboard checks who’s signed in, and it doesn’t answer. Try again in a moment.");
      else setError(LOST);
    }
    setBusy(false);
  };
  return { ask, busy, error, clear: () => setError(null) };
}

function AddressField({ start, domain, error, disabled, field }: {
  start: string;
  domain: string;
  error: string | null;
  disabled: boolean;
  field: React.RefObject<HTMLInputElement | null>;
}) {
  return (
    <div className="mt-5">
      <label htmlFor="address" className="block text-sm font-medium">
        Address
      </label>
      <div className={cn("mt-1.5 flex h-11 items-center rounded-lg border bg-card focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-ring", error ? "border-destructive" : "border-foreground/40")}>
        <input
          ref={field}
          id="address"
          defaultValue={start}
          autoCapitalize="none"
          autoComplete="off"
          autoCorrect="off"
          spellCheck={false}
          maxLength={63}
          required
          disabled={disabled}
          aria-invalid={!!error}
          aria-describedby="address-end address-note"
          className="h-full min-w-0 flex-1 bg-transparent pl-3 text-base text-foreground outline-none [color-scheme:light]"
        />
        <span id="address-end" className="shrink-0 pr-3 text-base text-muted-foreground">
          .{domain}
        </span>
      </div>
      <div id="address-note">{error && <ErrorLine>{error}</ErrorLine>}</div>
    </div>
  );
}

/** Something about an installed app, and what changes it. */
const Row = ({ name, value, children }: { name: string; value: string; children?: ReactNode }) => (
  <div className="flex min-h-16 items-center justify-between gap-4 py-3 not-first:border-t">
    <div className="min-w-0">
      <div className="text-sm text-muted-foreground">{name}</div>
      <div className="text-base wrap-anywhere">{value}</div>
    </div>
    {children}
  </div>
);

type Props<T> = { app: T; store: Store; onStarted: Start; onSignedOut: () => void };

export function NewApp({ app, store, onStarted, onSignedOut }: Props<App>) {
  const { ask, busy, error } = useAsk(app, onStarted, onSignedOut);
  const field = useRef<HTMLInputElement>(null);
  const install = (e: FormEvent) => {
    e.preventDefault();
    void ask("install", { address: field.current!.value.trim().toLowerCase() });
  };
  return (
    <Page title={app.name}>
      <PageText>{app.description}</PageText>
      {app.author && <p className="mt-1 text-sm text-muted-foreground">By {app.author}</p>}
      {store.signedIn ? (
        <form onSubmit={install}>
          <AddressField start={app.address} domain={store.domain} error={error} disabled={busy} field={field} />
          <Button type="submit" className="mt-7 w-full" disabled={busy || store.work.state === "running"}>
            {store.work.state === "running" ? "The Pi is busy with another one" : "Install"}
          </Button>
        </form>
      ) : (
        <Link href={SIGN_IN} state={{ from: location.pathname }} className={cn(buttonVariants(), "mt-7 w-full")}>
          Sign in to install it
        </Link>
      )}
    </Page>
  );
}

function Move({ app, store, onStarted, onSignedOut, close }: Props<Installed> & { close: () => void }) {
  const { ask, busy, error, clear } = useAsk(app, onStarted, onSignedOut);
  const field = useRef<HTMLInputElement>(null);
  const move = (e: FormEvent) => {
    e.preventDefault();
    const address = field.current!.value.trim().toLowerCase();
    clear();
    if (address === app.address) close();
    else void ask("move", { address });
  };
  return (
    <form onSubmit={move}>
      <DialogTitle>Change the address</DialogTitle>
      <DialogText>What’s saved in {app.name} stays.</DialogText>
      <AddressField start={app.address} domain={store.domain} error={error} disabled={busy} field={field} />
      <DialogButtons>
        <Button type="button" variant="outline" onClick={close}>
          Cancel
        </Button>
        <Button type="submit" disabled={busy}>
          Change
        </Button>
      </DialogButtons>
    </form>
  );
}

function Remove({ app, onStarted, onSignedOut, close }: Props<Installed> & { close: () => void }) {
  const { ask, busy, error } = useAsk(app, onStarted, onSignedOut);
  const [data, setData] = useState(false);
  return (
    <>
      <DialogTitle>Remove {app.name}?</DialogTitle>
      <DialogText>
        {data ? "Everything saved in it is deleted for good." : "What’s saved in it stays, for when you install it again."}
      </DialogText>
      <label className="mt-5 flex min-h-11 items-center gap-3 text-base">
        <input type="checkbox" checked={data} onChange={(e) => setData(e.target.checked)} className="size-5 shrink-0 accent-foreground [color-scheme:light]" />
        Also delete what’s saved in it
      </label>
      {error && <ErrorLine>{error}</ErrorLine>}
      <DialogButtons>
        <Button variant="outline" onClick={close}>
          Cancel
        </Button>
        <Button variant={data ? "danger" : "solid"} disabled={busy} onClick={() => ask("remove", { data })}>
          {data ? "Remove and delete" : "Remove"}
        </Button>
      </DialogButtons>
    </>
  );
}

export function InstalledApp(props: Props<Installed>) {
  const { app, store, onStarted, onSignedOut } = props;
  const { ask, busy, error } = useAsk(app, onStarted, onSignedOut);
  const [dialog, setDialog] = useState<"move" | "remove" | null>(null);
  const close = () => setDialog(null);
  const working = store.work.state === "running";
  useEffect(() => {
    if (working) setDialog(null);
  }, [working]);
  if (!store.signedIn) {
    return (
      <Page title={app.name}>
        <PageText>Sign in to move, update or remove it.</PageText>
        <Link href={SIGN_IN} state={{ from: location.pathname }} className={cn(buttonVariants(), "mt-7 w-full")}>
          Sign in
        </Link>
      </Page>
    );
  }
  return (
    <Page title={app.name}>
      <div className="mt-4 border-y">
        <Row name="Address" value={`${app.address}.${store.domain}`}>
          <Button variant="outline" disabled={working} onClick={() => setDialog("move")}>
            Change
          </Button>
        </Row>
        <Row name="Version" value={app.version}>
          {app.available && (
            <Button disabled={busy || working} onClick={() => ask("install", { address: app.address })}>
              Update to {app.available}
            </Button>
          )}
        </Row>
      </div>
      {error && !dialog && <ErrorLine>{error}</ErrorLine>}
      <Button variant="outline" className="mt-5 w-full" disabled={working} onClick={() => setDialog("remove")}>
        Remove {app.name}
      </Button>
      <Dialog open={!!dialog} onClose={close}>
        {dialog === "move" && <Move {...props} close={close} />}
        {dialog === "remove" && <Remove {...props} close={close} />}
      </Dialog>
    </Page>
  );
}
