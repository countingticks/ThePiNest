import { useState, type ReactNode } from "react";
import { ApiError, post } from "@/api";
import { AdminPage, ErrorLine, PageText } from "@/components/AdminPage";
import { Button, buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { Link } from "@/nav";
import type { Offline, Status, Update } from "@/types";

export const UPDATE = "/admin/update";

const LINK = "underline decoration-line underline-offset-4 transition-opacity hover:opacity-80";

const WhatsNew = ({ update }: { update: Update }) => (
  <a href={update.notes} target="_blank" rel="noreferrer" className={LINK}>
    What’s new
  </a>
);

/** One line at the top, only when there's something to say. */
export function UpdateNotice({ update, signedIn }: { update: Update; signedIn: boolean }) {
  const more = (text: string) => (
    <Link href={UPDATE} className={LINK}>
      {text}
    </Link>
  );
  const line = (text: string, ...links: ReactNode[]) => (
    <div className="flex flex-wrap items-center justify-center gap-x-4 gap-y-1 px-6 pt-2 text-sm phone:gap-y-0 phone:[&_a]:py-3">
      <span className="text-center text-muted-foreground phone:basis-full">{text}</span>
      {links.map((link, i) => (
        <span key={i} className="flex">
          {link}
        </span>
      ))}
    </div>
  );
  if (update.state === "running") return signedIn ? line("This takes a few minutes", more("See how far it is")) : null;
  if (update.state === "interrupted") return line(`The update to ThePiNest ${update.to} was interrupted`, more("Finish it"));
  if (update.state === "failed") return line(`The update to ThePiNest ${update.to ?? update.available} didn’t work`, more("See why"));
  if (update.state === "done") return line(`ThePiNest was updated to ${update.to}`, <WhatsNew update={update} />);
  if (!update.available) return null;
  return line(`ThePiNest ${update.available} is available`, <WhatsNew update={update} />, ...(signedIn ? [more("Update")] : []));
}

/** What will happen, how far it is, and how it ended. All of it comes from the Pi, so it survives a reload. */
export function UpdatePage({ status, offline, onStarted, onSignedOut, onRestartPi }: {
  status: Status;
  offline: Offline;
  onStarted: () => void;
  onSignedOut: () => void;
  onRestartPi: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const update = status.update;

  const start = async () => {
    setBusy(true);
    setFailed(false);
    try {
      await post("/api/update");
      onStarted();
    } catch (e) {
      const code = e instanceof ApiError ? e.code : 0;
      if (code === 401) onSignedOut();
      // After these, the status says what's going on.
      else if (code !== 409 && code !== 503) setFailed(true);
    }
    setBusy(false);
  };

  const button = (text: string) => (
    <>
      {failed && <ErrorLine>That didn’t get through to the Pi. Try again.</ErrorLine>}
      <Button className="mt-7 w-full" disabled={busy} onClick={start}>
        {text}
      </Button>
    </>
  );
  const back = (
    <Link href="/" className={cn(buttonVariants(), "mt-7 w-full")}>
      Back to the dashboard
    </Link>
  );

  if (!update) return null;
  switch (update.state) {
    case "running":
      return (
        <AdminPage title="Updating ThePiNest">
          <PageText>
            {update.back ? `Version ${update.to} didn’t work here, so ${update.from} is coming back.` : `To version ${update.to ?? update.available}.`} You
            can close this page, and it goes on.
          </PageText>
          <div
            role="progressbar"
            aria-label="Update"
            aria-valuenow={update.percent ?? undefined}
            aria-valuemin={0}
            aria-valuemax={100}
            className="mt-6 h-1.5 overflow-hidden rounded-full bg-muted"
          >
            <div
              className={cn("h-full rounded-full bg-foreground transition-[width] duration-700", update.percent == null && "animate-pulse")}
              style={{ width: `${update.percent ?? 100}%` }}
            />
          </div>
          <p role="status" className="mt-3 text-sm text-muted-foreground">
            {offline ? "The dashboard is away for a moment. The page reconnects by itself." : (update.step ?? "Starting")}
          </p>
        </AdminPage>
      );
    case "done":
      return (
        <AdminPage title="ThePiNest is updated">
          <PageText>
            This is version {update.to} now. <WhatsNew update={update} />
          </PageText>
          {status.restartNeeded && <PageText>To finish, the Pi has to restart.</PageText>}
          {status.restartNeeded ? (
            <Button className="mt-7 w-full" onClick={onRestartPi}>
              Restart the Pi
            </Button>
          ) : (
            back
          )}
        </AdminPage>
      );
    case "failed":
      return (
        <AdminPage title="The update didn’t work">
          {update.error ? (
            <div className="mt-2 space-y-2 text-base text-muted-foreground wrap-anywhere">
              {update.error.split("\n").map((line, i) => (
                <p key={i}>{line}</p>
              ))}
            </div>
          ) : (
            <PageText>It didn’t start. If that happens again, run on the Pi: sudo pinest update</PageText>
          )}
          {button("Try again")}
        </AdminPage>
      );
    case "interrupted":
      return (
        <AdminPage title="The update was interrupted">
          <PageText>Maybe the Pi restarted meanwhile. Version {update.to} isn’t completely installed yet, and this goes on from there.</PageText>
          {button("Finish the update")}
        </AdminPage>
      );
  }
  if (!update.available) {
    return (
      <AdminPage title="No update waiting">
        <PageText>This is ThePiNest {update.version}. The Pi looks for a new version about once a day.</PageText>
        {back}
      </AdminPage>
    );
  }
  return (
    <AdminPage title={`Update to ThePiNest ${update.available}?`}>
      <PageText>
        This is {update.version}. <WhatsNew update={update} />
      </PageText>
      <PageText>
        It takes a few minutes. DNS and these pages can be away for a moment, and this page reconnects by itself. If the new version doesn’t
        work here, {update.version} comes back.
      </PageText>
      {button("Update now")}
    </AdminPage>
  );
}
