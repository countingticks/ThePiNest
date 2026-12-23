import { useEffect, useRef, useState, type FormEvent, type ReactNode, type RefObject } from "react";
import { ApiError, post } from "@/api";
import { streetOf } from "@/apps/street";
import type { App, Installed, Store, Work } from "@/apps/types";
import { Fade } from "@/components/Moves";
import { ErrorLine, Field, Page, PageButtons, PageText } from "@/components/Page";
import { Button, buttonVariants } from "@/components/ui/button";
import { Dialog, DialogButtons, DialogText, DialogTitle } from "@/components/ui/dialog";
import { typeAgain } from "@/lib/utils";
import { Link, SIGN_IN } from "@/nav";

type Start = (work: Work) => void;
type Problem = { text: string; address?: boolean };
const LOST = "That didn’t get through to the Pi. Try again.";

/** Asks the Pi to do something. The page for the work takes over once it says yes. */
function useAsk(app: App, onStarted: Start, onSignedOut: () => void) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<Problem | null>(null);
  const field = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (problem?.address) typeAgain(field.current);
  }, [problem]);

  const ask = async (what: "install" | "move" | "remove" | "update", more: { address?: string; data?: boolean } = {}) => {
    setBusy(true);
    setProblem(null);
    try {
      await post(`/api/apps/${what}`, { id: app.id, ...more });
      return onStarted({ state: "running", do: what, id: app.id, name: app.name, address: more.address ?? null, percent: 0 });
    } catch (e) {
      const { code, body } = e instanceof ApiError ? e : new ApiError(0, {});
      if (code === 401) onSignedOut();
      else if (body.error === "address") setProblem({ text: `This address ${body.problem}.`, address: true });
      else if (code === 409) setProblem({ text: "The Pi is busy with something else. Try again when that’s finished." });
      else if (body.error === "dashboard") setProblem({ text: "The dashboard checks who’s signed in, and it doesn’t answer. Try again in a moment." });
      else setProblem({ text: LOST });
    }
    setBusy(false);
  };
  return { ask, busy, problem, field };
}

const typed = (field: RefObject<HTMLInputElement | null>) => field.current!.value.trim().toLowerCase();

/** What comes before the home's domain, and under it what's wrong with that or with anything else. */
function AddressField({ app, store, problem, disabled, field }: {
  app: App;
  store: Store;
  problem: Problem | null;
  disabled: boolean;
  field: RefObject<HTMLInputElement | null>;
}) {
  return (
    <>
      <Field
        ref={field}
        id="address"
        label="Address"
        defaultValue={app.address}
        end={`.${store.domain}`}
        error={problem?.address ? problem.text : null}
        disabled={disabled}
        autoCapitalize="none"
        autoComplete="off"
        autoCorrect="off"
        spellCheck={false}
        maxLength={63}
        required
      />
      {problem && !problem.address && <ErrorLine>{problem.text}</ErrorLine>}
    </>
  );
}

/** Something about an installed app, and what changes it. */
const Row = ({ name, value, children }: { name: string; value: string; children?: ReactNode }) => (
  <div data-row className="flex min-h-19 flex-wrap items-center justify-between gap-x-4 gap-y-2 py-3 not-first:border-t">
    <div className="min-w-0">
      <p className="text-[15px] leading-[21px] text-muted-foreground">{name}</p>
      <Fade as="p" value={value} className="text-[17px] leading-[25px] wrap-anywhere">
        {value}
      </Fade>
    </div>
    {children}
  </div>
);

type Props<T> = { app: T; store: Store; onStarted: Start; onSignedOut: () => void };

const SignIn = ({ children }: { children: ReactNode }) => (
  <PageButtons>
    <Link href={SIGN_IN} state={{ from: location.pathname }} className={buttonVariants()}>
      {children}
    </Link>
  </PageButtons>
);

export function NewApp({ app, store, onStarted, onSignedOut }: Props<App>) {
  const { ask, busy, problem, field } = useAsk(app, onStarted, onSignedOut);
  const working = store.work.state === "running";
  const install = (e: FormEvent) => {
    e.preventDefault();
    void ask("install", { address: typed(field) });
  };
  return (
    <Page title={app.name} scene={streetOf(store)}>
      <PageText>{app.description}</PageText>
      {app.author && <p className="mt-1 text-[15px] leading-[22px] text-muted-foreground">By {app.author}</p>}
      {store.signedIn ? (
        <form onSubmit={install}>
          <AddressField app={app} store={store} problem={problem} disabled={busy || working} field={field} />
          <PageButtons>
            <Button type="submit" disabled={busy || working}>
              {working ? "The Pi is busy with another one" : "Install"}
            </Button>
          </PageButtons>
        </form>
      ) : (
        <SignIn>Sign in to install it</SignIn>
      )}
    </Page>
  );
}

function Move({ app, store, onStarted, onSignedOut, close }: Props<Installed> & { close: () => void }) {
  const { ask, busy, problem, field } = useAsk(app, onStarted, onSignedOut);
  const move = (e: FormEvent) => {
    e.preventDefault();
    const address = typed(field);
    if (address === app.address) close();
    else void ask("move", { address });
  };
  return (
    <form onSubmit={move}>
      <DialogTitle>Change the address</DialogTitle>
      <DialogText>What’s saved in {app.name} stays.</DialogText>
      <AddressField app={app} store={store} problem={problem} disabled={busy} field={field} />
      <DialogButtons>
        <Button type="button" variant="soft" onClick={close}>
          Cancel
        </Button>
        <Button type="submit" disabled={busy}>
          Change
        </Button>
      </DialogButtons>
    </form>
  );
}

function Remove({ app, onStarted, onSignedOut, close, cancel }: Props<Installed> & { close: () => void; cancel: RefObject<HTMLButtonElement | null> }) {
  const { ask, busy, problem } = useAsk(app, onStarted, onSignedOut);
  const [data, setData] = useState(false);
  return (
    <>
      <DialogTitle>Remove {app.name}?</DialogTitle>
      <DialogText>
        <Fade value={data}>{data ? "Everything saved in it is deleted for good." : "What’s saved in it stays, for when you install it again."}</Fade>
      </DialogText>
      <label className="mt-4.5 flex min-h-11 items-center gap-3 text-base">
        <input type="checkbox" checked={data} onChange={(e) => setData(e.target.checked)} className="size-5.5 shrink-0 accent-foreground" />
        Also delete what’s saved in it
      </label>
      {problem && <ErrorLine>{problem.text}</ErrorLine>}
      <DialogButtons>
        <Button ref={cancel} variant="soft" onClick={close}>
          Cancel
        </Button>
        <Button variant={data ? "danger" : "solid"} disabled={busy} onClick={() => ask("remove", { data })}>
          <Fade value={data}>{data ? "Remove and delete" : "Remove"}</Fade>
        </Button>
      </DialogButtons>
    </>
  );
}

function Update({ app, onStarted, onSignedOut, close }: Props<Installed> & { close: () => void }) {
  const { ask, busy, problem } = useAsk(app, onStarted, onSignedOut);
  return (
    <>
      <DialogTitle>Update {app.name}?</DialogTitle>
      <DialogText>
        This takes about a minute. Ad blocking can stop for a moment, and your devices may use the backup DNS meanwhile. If the new version doesn’t work here, the one from before comes back.
      </DialogText>
      {problem && <ErrorLine>{problem.text}</ErrorLine>}
      <DialogButtons>
        <Button type="button" variant="soft" onClick={close}>
          Cancel
        </Button>
        <Button disabled={busy} onClick={() => ask("update")}>
          Update
        </Button>
      </DialogButtons>
    </>
  );
}

/** Pi-hole: a part of the base, so all there is to do is open and update it. */
export function FixedApp(props: Props<Installed>) {
  const { app, store } = props;
  const [asking, setAsking] = useState(false);
  const close = () => setAsking(false);
  const working = store.work.state === "running";
  useEffect(() => {
    if (working) setAsking(false);
  }, [working]);
  return (
    <Page title={app.name} scene={streetOf(store)}>
      <PageText>{app.description} It’s a part of ThePiNest, so it’s always here.</PageText>
      <div className="mt-3.5">
        <Row name="Address" value={`${app.address}.${store.domain}`} />
        <Row name="Version" value={app.version || "Unknown"} />
        {app.available && (
          <Row name="New" value={app.available}>
            {store.signedIn && (
              <Button disabled={working} onClick={() => setAsking(true)}>
                Update
              </Button>
            )}
          </Row>
        )}
      </div>
      <div data-row className="mt-3.5 flex flex-col gap-2.5">
        {app.available && !store.signedIn && (
          <Link href={SIGN_IN} state={{ from: location.pathname }} className={buttonVariants()}>
            Sign in to update it
          </Link>
        )}
        <a href={app.url} className={buttonVariants({ variant: app.available ? "soft" : "solid" })}>
          Open {app.name}
        </a>
      </div>
      <Dialog open={asking} onClose={close}>
        {asking && <Update {...props} close={close} />}
      </Dialog>
    </Page>
  );
}

export function InstalledApp(props: Props<Installed>) {
  const { app, store, onStarted, onSignedOut } = props;
  const { ask, busy, problem } = useAsk(app, onStarted, onSignedOut);
  const [dialog, setDialog] = useState<"move" | "remove" | null>(null);
  const cancel = useRef<HTMLButtonElement>(null);
  const close = () => setDialog(null);
  const working = store.work.state === "running";
  useEffect(() => {
    if (working) setDialog(null);
  }, [working]);
  if (!store.signedIn) {
    return (
      <Page title={app.name} scene={streetOf(store)}>
        <PageText>Sign in to move, update or remove it.</PageText>
        <SignIn>Sign in</SignIn>
      </Page>
    );
  }
  return (
    <Page title={app.name} scene={streetOf(store)}>
      <PageText>{app.description}</PageText>
      <div className="mt-3.5">
        <Row name="Address" value={`${app.address}.${store.domain}`}>
          <Button variant="soft" disabled={working} onClick={() => setDialog("move")}>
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
      {problem && !dialog && <ErrorLine>{problem.text}</ErrorLine>}
      <div data-row className="mt-3.5 flex flex-col gap-2.5">
        <a href={app.url} className={buttonVariants({ variant: app.available ? "soft" : "solid" })}>
          Open {app.name}
        </a>
        <Button variant="remove" disabled={working} onClick={() => setDialog("remove")}>
          Remove {app.name}
        </Button>
      </div>
      <Dialog open={!!dialog} onClose={close} start={dialog === "remove" ? cancel : undefined}>
        {dialog === "move" && <Move {...props} close={close} />}
        {dialog === "remove" && <Remove {...props} close={close} cancel={cancel} />}
      </Dialog>
    </Page>
  );
}
