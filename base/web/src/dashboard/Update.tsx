import { useState } from "react";
import { ApiError, post } from "@/api";
import { LINK, Notice } from "@/components/Landscape";
import { Fade } from "@/components/Moves";
import { ErrorLine, Page, PageButtons, PageText } from "@/components/Page";
import { Button, buttonVariants } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { DASHBOARD, Link, UPDATE } from "@/nav";
import type { Offline, Status, Update } from "@/dashboard/types";

const WhatsNew = ({ update }: { update: Update }) => (
  <a href={update.notes} target="_blank" rel="noreferrer" className={LINK}>
    What’s new
  </a>
);

/** One line over the title, only when there's something to say. While it's updating, the title says so. */
export function UpdateNotice({ update, signedIn }: { update: Update; signedIn: boolean }) {
  const more = (text: string) => (
    <Link href={UPDATE} className={LINK}>
      {text}
    </Link>
  );
  if (update.state === "running") return null;
  if (update.state === "interrupted") return <Notice text={`The update to ${update.to} was interrupted.`}>{more("Finish it")}</Notice>;
  if (update.state === "failed") return <Notice text={`The update to ${update.to ?? update.available} didn’t work.`}>{more("See why")}</Notice>;
  if (update.state === "done") {
    return (
      <Notice text={`ThePiNest was updated to ${update.to}.`}>
        <WhatsNew update={update} />
      </Notice>
    );
  }
  if (!update.available) return null;
  return (
    <Notice text={`ThePiNest ${update.available} is available`}>
      <WhatsNew update={update} />
      {signedIn && more("Update")}
    </Notice>
  );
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
      await post("/api/dashboard/update");
      onStarted();
    } catch (e) {
      const code = e instanceof ApiError ? e.code : 0;
      if (code === 401) onSignedOut();
      // After these, the status says what's going on.
      else if (code !== 409 && code !== 503) setFailed(true);
    }
    setBusy(false);
  };

  const again = (text: string) => (
    <Button disabled={busy} onClick={start}>
      {text}
    </Button>
  );
  const lost = failed && <ErrorLine>That didn’t get through to the Pi. Try again.</ErrorLine>;
  const back = (text: string, variant?: "soft") => (
    <Link href={DASHBOARD} className={buttonVariants({ variant })}>
      {text}
    </Link>
  );

  if (!update) return null;
  switch (update.state) {
    case "running":
      return (
        <Page title="Updating ThePiNest" state="running" scene={{ ladder: true, led: "again" }} waits>
          <PageText>
            {update.back ? `Version ${update.to} didn’t work here, so ${update.from} is coming back.` : `To version ${update.to ?? update.available}.`} You
            can close this page, and it goes on.
          </PageText>
          <div className="mt-6.5">
            <Progress label="Update" percent={update.percent} />
          </div>
          <p role="status" className="mt-3 text-[15px] leading-[22px] text-muted-foreground">
            <Fade value={offline ? "away" : update.step}>
              {offline ? "The dashboard is away for a moment. The page reconnects by itself." : (update.step ?? "Starting")}
            </Fade>
          </p>
        </Page>
      );
    case "done":
      return (
        <Page title="ThePiNest is updated" state="done">
          <PageText>
            This is version {update.to} now. <WhatsNew update={update} />
          </PageText>
          {status.restartNeeded && <PageText>To finish, the Pi has to restart.</PageText>}
          <PageButtons>
            {status.restartNeeded ? (
              <>
                <Button onClick={onRestartPi}>Restart the Pi</Button>
                {back("Later", "soft")}
              </>
            ) : (
              back("Back to the dashboard")
            )}
          </PageButtons>
        </Page>
      );
    case "failed":
      return (
        <Page title="The update didn’t work" state="failed">
          {update.error ? (
            update.error.split("\n").map((line, i) => <PageText key={i}>{line}</PageText>)
          ) : (
            <PageText>It didn’t start. If that happens again, run on the Pi: sudo pinest update</PageText>
          )}
          {lost}
          <PageButtons>
            {again("Try again")}
            {update.error && back("Back to the dashboard", "soft")}
          </PageButtons>
        </Page>
      );
    case "interrupted":
      return (
        <Page title="The update was interrupted" state="interrupted">
          <PageText>Maybe the Pi restarted meanwhile. Version {update.to} isn’t completely installed yet, and this goes on from there.</PageText>
          {lost}
          <PageButtons>{again("Finish the update")}</PageButtons>
        </Page>
      );
  }
  if (!update.available) {
    return (
      <Page title="No update waiting">
        <PageText>This is ThePiNest {update.version}. The Pi looks for a new version about once a day.</PageText>
        <PageButtons>{back("Back to the dashboard")}</PageButtons>
      </Page>
    );
  }
  return (
    <Page title={`Update to ${update.available}?`}>
      <PageText>
        This is {update.version}. <WhatsNew update={update} />
      </PageText>
      <PageText>
        It takes a few minutes. DNS and these pages can be away for a moment, and this page reconnects by itself.
      </PageText>
      <PageText>If the new version doesn’t work here, {update.version} comes back.</PageText>
      {lost}
      <PageButtons>{again("Update now")}</PageButtons>
    </Page>
  );
}
