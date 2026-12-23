import type { ReactNode } from "react";
import { streetOf } from "@/apps/street";
import type { Store, Work } from "@/apps/types";
import { LINK, Notice } from "@/components/Landscape";
import { Fade } from "@/components/Moves";
import { Page, PageButtons, PageText } from "@/components/Page";
import { buttonVariants } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { appPath, APPS, Link, WORK } from "@/nav";

const DOING = { install: "Installing", move: "Moving", remove: "Removing", update: "Updating" };
export const doing = ({ do: what, name }: Work) => `${DOING[what!]} ${name}`;

const failedText = ({ do: what, name }: Work) =>
  what === "install" ? `${name} couldn’t be installed` : what === "move" ? `${name} couldn’t be moved` : what === "update" ? `${name} couldn’t be updated` : `${name} couldn’t be removed`;

/** How the last one ended, over the title. */
export function WorkNotice({ work }: { work: Work }) {
  const see = (text: string) => (
    <Link href={WORK} className={LINK}>
      {text}
    </Link>
  );
  if (!work.do) return work.state === "running" ? <Notice text="The Pi is changing something. This takes a minute." /> : null;
  if (work.state === "failed") return <Notice text={failedText(work)}>{see("See why")}</Notice>;
  if (work.state === "interrupted") return <Notice text={`${doing(work)} was interrupted`}>{see("See what to do")}</Notice>;
  return null;
}

/** How far it is and how it ended. All of it comes from the Pi, so it survives a reload. */
export function WorkPage({ store, offline }: { store: Store; offline: boolean }) {
  const { work } = store;
  const link = (href: string, text: string, variant?: "soft") => (
    <Link href={href} className={buttonVariants({ variant })}>
      {text}
    </Link>
  );
  const there = [...store.installed, ...store.listed].some((app) => app.id === work.id);
  const again = work.id && there ? link(appPath(work.id), "Try again") : link(APPS, "Back to the apps");
  const card = (title: string, text: ReactNode, buttons?: ReactNode) => (
    <Page title={title} state={work.do ? work.state : "idle"} scene={streetOf(store)} waits={work.state === "running"}>
      {text}
      {buttons && <PageButtons>{buttons}</PageButtons>}
    </Page>
  );

  if (work.do && work.state === "running") {
    return card(
      doing(work),
      <>
        <PageText>{work.do === "update" && "Ad blocking can stop for a moment. "}You can close this page, and it goes on.</PageText>
        <div className="mt-6.5">
          <Progress label="Progress" percent={work.percent} />
        </div>
        <p role="status" className="mt-3 text-[15px] leading-[22px] text-muted-foreground">
          <Fade value={offline ? "away" : work.step}>{offline ? "The Pi doesn’t answer. The page reconnects by itself." : (work.step ?? "Starting")}</Fade>
        </p>
      </>,
    );
  }
  if (work.do && work.state === "done") {
    const app = store.installed.find((a) => a.id === work.id);
    return card(
      work.do === "install" ? `${work.name} is ready` : work.do === "move" ? `${work.name} has moved` : work.do === "update" ? `${work.name} is updated` : `${work.name} is removed`,
      app && <PageText>{work.do === "update" ? app.version : `${app.address}.${store.domain}`}</PageText>,
      app ? (
        <>
          <a href={app.url} className={buttonVariants()}>
            Open {app.name}
          </a>
          {link(APPS, "Back to the apps", "soft")}
        </>
      ) : (
        link(APPS, "Back to the apps")
      ),
    );
  }
  if (work.do && work.state === "failed") {
    const lines = (work.error ?? "It stopped without saying why. On the Pi, sudo pinest doctor may know more.").replaceAll("'", "’").split("\n");
    // After this line come the program's own words.
    const own = lines.findIndex((line) => line.startsWith("The last things it said")) + 1 || lines.length;
    return card(
      failedText(work),
      <>
        {lines.slice(0, own).map((line, i) => (
          <PageText key={i}>{line}</PageText>
        ))}
        {own < lines.length && (
          <pre tabIndex={0} aria-label="The last things it said" className="mt-2.5 rounded-[10px] bg-logs px-3.5 py-3 font-mono text-[13.5px] leading-[21px] wrap-anywhere whitespace-pre-wrap">
            {(work.error ?? "").split("\n").slice(own).join("\n")}
          </pre>
        )}
      </>,
      again,
    );
  }
  if (work.do && work.state === "interrupted") {
    return card(`${doing(work)} was interrupted`, <PageText>Maybe the Pi restarted meanwhile. {work.do === "update" ? "The version from before comes back by itself, and then you can try again." : "Do it once more, and it’s finished then."}</PageText>, again);
  }
  return card("Nothing is going on", <PageText>No app is being installed or changed right now.</PageText>, link(APPS, "Back to the apps"));
}
