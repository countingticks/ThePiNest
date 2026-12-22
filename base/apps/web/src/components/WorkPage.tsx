import { appPath } from "@/components/List";
import { Page, PageText } from "@/components/Page";
import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { Link } from "@/nav";
import type { Store, Work } from "@/types";

export const WORK = "/work";

const DOING = { install: "Installing", move: "Moving", remove: "Removing" };
const LINK = "underline decoration-line underline-offset-4 transition-opacity hover:opacity-80";

const failedText = ({ do: what, name }: Work) =>
  what === "install" ? `${name} couldn’t be installed` : what === "move" ? `${name} couldn’t be moved` : `${name} couldn’t be removed`;

/** One line at the top, only when there's something to say. */
export function WorkNotice({ work }: { work: Work }) {
  if (!work.do) return work.state === "running" ? <Line text="The Pi is changing something. This takes a minute." /> : null;
  if (work.state === "running") return <Line text={`${DOING[work.do]} ${work.name}`} link="See how far it is" />;
  if (work.state === "failed") return <Line text={failedText(work)} link="See why" />;
  if (work.state === "interrupted") return <Line text={`${DOING[work.do]} ${work.name} was interrupted`} link="See what to do" />;
  return null;
}

const Line = ({ text, link }: { text: string; link?: string }) => (
  <div className="flex flex-wrap items-center justify-center gap-x-4 px-6 pt-2 text-sm phone:[&_a]:py-3">
    <span className="text-center text-muted-foreground phone:basis-full">{text}</span>
    {link && (
      <Link href={WORK} className={LINK}>
        {link}
      </Link>
    )}
  </div>
);

/** How far it is and how it ended. All of it comes from the Pi, so it survives a reload. */
export function WorkPage({ store, offline }: { store: Store; offline: boolean }) {
  const { work } = store;
  const main = (href: string, text: string) => (
    <Link href={href} className={cn(buttonVariants(), "mt-7 w-full")}>
      {text}
    </Link>
  );
  const there = [...store.installed, ...store.listed].some((app) => app.id === work.id);
  const again = work.id && there ? main(appPath(work.id), "Try again") : main("/", "Back to the apps");

  if (work.do && work.state === "running") {
    return (
      <Page title={`${DOING[work.do]} ${work.name}`}>
        <PageText>This takes a minute or so. You can close this page, and it goes on.</PageText>
        <div
          role="progressbar"
          aria-label="Progress"
          aria-valuenow={work.percent ?? undefined}
          aria-valuemin={0}
          aria-valuemax={100}
          className="mt-6 h-1.5 overflow-hidden rounded-full bg-muted"
        >
          <div className="h-full rounded-full bg-foreground transition-[width] duration-700" style={{ width: `${work.percent ?? 0}%` }} />
        </div>
        <p role="status" className="mt-3 text-sm text-muted-foreground">
          {offline ? "The Pi doesn’t answer. The page reconnects by itself." : (work.step ?? "Starting")}
        </p>
      </Page>
    );
  }
  if (work.do && work.state === "done") {
    const app = store.installed.find((a) => a.id === work.id);
    return (
      <Page title={work.do === "install" ? `${work.name} is ready` : work.do === "move" ? `${work.name} has moved` : `${work.name} is removed`}>
        {app ? (
          <>
            <PageText>It’s at {`${app.address}.${store.domain}`}, for everyone at home.</PageText>
            <a href={app.url} className={cn(buttonVariants(), "mt-7 w-full")}>
              Open {app.name}
            </a>
            <Link href="/" className={cn(buttonVariants({ variant: "outline" }), "mt-2 w-full")}>
              Back to the apps
            </Link>
          </>
        ) : (
          main("/", "Back to the apps")
        )}
      </Page>
    );
  }
  if (work.do && work.state === "failed") {
    return (
      <Page title={failedText(work)}>
        <div className="mt-2 space-y-2 text-base text-muted-foreground wrap-anywhere">
          {(work.error ?? "It stopped without saying why. On the Pi, sudo pinest doctor may know more.").split("\n").map((line, i) => (
            <p key={i}>{line}</p>
          ))}
        </div>
        {again}
      </Page>
    );
  }
  if (work.do && work.state === "interrupted") {
    return (
      <Page title={`${DOING[work.do]} ${work.name} was interrupted`}>
        <PageText>Maybe the Pi restarted meanwhile. Do it once more, and it’s finished then.</PageText>
        {again}
      </Page>
    );
  }
  return (
    <Page title="Nothing is going on">
      <PageText>No app is being installed or changed right now.</PageText>
      {main("/", "Back to the apps")}
    </Page>
  );
}
