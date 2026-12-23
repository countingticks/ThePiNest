import { useEffect, useRef, useState, type ReactNode } from "react";
import { Fade } from "@/components/Moves";
import { Arrow, Copy, Tick } from "@/components/icons";
import { buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import type { Service } from "@/home/types";
import { cn } from "@/lib/utils";
import { Link } from "@/nav";

// The line takes 1px of its own, so that the icons stay on whole pixels.
const ROW =
  "relative grid min-h-19 grid-cols-[230px_minmax(0,1fr)_120px_84px] items-center gap-x-6 gap-y-1 px-7 py-3.5 max-[1087px]:grid-cols-[170px_minmax(0,1fr)_auto_44px] phone:grid-cols-[minmax(0,1fr)_auto] phone:py-[13px] phone:pr-2 phone:pl-5";
const ITEM = "not-first:min-h-[77px] not-first:border-t";

/** Copies what's written in the element. Browsers only give a page without HTTPS the old way, and that needs a selection. */
function copyText(from: HTMLElement) {
  const selection = getSelection();
  selection?.selectAllChildren(from);
  const copied = document.execCommand("copy");
  // When it can't, the address stays selected for the keyboard.
  if (copied) selection?.removeAllRanges();
  return copied;
}

function ServiceRow({ service: s }: { service: Service }) {
  const address = useRef<HTMLSpanElement>(null);
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(false), 2000);
    return () => clearTimeout(timer);
  }, [copied]);

  const inside = (
    <>
      <span className="text-lg leading-[26px] font-medium wrap-anywhere phone:col-start-1">{s.name}</span>
      <span className="text-[15px] leading-[22px] text-pretty wrap-anywhere text-muted-foreground phone:col-start-1">
        {s.description?.replace(/^([^.]*)\.$/, "$1")}
        {!s.url && s.address && (
          <span ref={address} className="block font-mono text-sm leading-[22px] text-foreground">
            {s.address}
          </span>
        )}
      </span>
      <span className="phone:col-start-1 phone:empty:hidden">
        {s.status === "down" && (
          <Fade appear className="inline-flex items-center gap-[7px] text-[15px] font-medium whitespace-nowrap text-destructive">
            <span className="size-[9px] rounded-full bg-current" />
            Not answering
          </Fade>
        )}
      </span>
    </>
  );
  const end = "flex justify-end phone:col-start-2 phone:row-span-3 phone:row-start-1";

  if (!s.url) {
    return (
      <li data-row className={cn(ROW, ITEM)}>
        {inside}
        <span className={end}>
          {s.address && (
            <button
              type="button"
              title="Copy the address"
              aria-label={`Copy the address of ${s.name}`}
              onClick={() => setCopied(copyText(address.current!))}
              className={buttonVariants({ variant: "icon" })}
            >
              <Fade value={copied}>{copied ? <Tick /> : <Copy />}</Fade>
            </button>
          )}
          <span role="status" className="sr-only">
            {copied && "Copied"}
          </span>
        </span>
      </li>
    );
  }
  const row = {
    className: cn(ROW, "transition-[background-color] hover:bg-primary/12"),
    children: (
      <>
        {inside}
        <span className={cn(end, "pr-3")}>
          <Arrow />
        </span>
      </>
    ),
  };
  return (
    <li data-row className={cn(ITEM, "last:[&>a]:rounded-b-2xl")}>
      {s.url.startsWith(`${location.origin}/`) ? <Link href={s.url.slice(location.origin.length)} {...row} /> : <a href={s.url} {...row} />}
    </li>
  );
}

const Message = ({ title, children }: { title: string; children: ReactNode }) => (
  <div role="status" className="px-7 py-6.5 phone:px-5">
    <p className="text-lg leading-[26px] font-medium">{title}</p>
    <p className="mt-1 text-[15px] leading-[22px] text-muted-foreground">{children}</p>
  </div>
);

const LoadingRow = () => (
  <div className={cn(ROW, ITEM)}>
    <Skeleton className="h-[18px] w-[110px]" />
    <Skeleton className="h-[15px] w-[min(300px,100%)]" />
  </div>
);

/** Websites first, then what only has an address. */
export function Services({ services, failed, lastSeen }: { services?: Service[]; failed: boolean; lastSeen: string | null }) {
  const sorted = services && [...services].sort((a, b) => Number(!a.url) - Number(!b.url));
  return (
    <section aria-label="Services" aria-busy={!services && !failed} className="surface sheet rounded-b-2xl bg-card text-foreground">
      {!sorted &&
        (failed ? (
          <Message title="Can’t load the list">The Pi didn’t answer properly. This page tries again every few seconds.</Message>
        ) : (
          [0, 1, 2, 3].map((i) => <LoadingRow key={i} />)
        ))}
      {sorted?.length === 0 && <Message title="Nothing here yet">Installed services and your own links show up here.</Message>}
      {!!sorted?.length && (
        <ul>
          {sorted.map((s) => (
            <ServiceRow key={s.id} service={s} />
          ))}
        </ul>
      )}
      {sorted && failed && (
        <p role="status" className="rounded-b-2xl border-t bg-muted px-7 py-3.5 text-[15px] leading-[22px] phone:px-5">
          Last checked at {lastSeen}. The Pi isn’t answering, and this page tries again every few seconds.
        </p>
      )}
    </section>
  );
}
