import { type InputHTMLAttributes, type ReactNode, type Ref } from "react";
import { useAccount } from "@/components/account";
import { LOST, type Scene } from "@/components/Drawing";
import { Landscape, LINK } from "@/components/Landscape";
import { Fade } from "@/components/Moves";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { Link, pageAbove, usePlace, useTitle } from "@/nav";

/** A page with one thing on it: a card, and the house stands on it. */
export function Page({ title, state, wide, actions, scene = {}, noWayBack, waits, loading, children }: {
  title: string;
  /** What the page is about right now. When it changes, everything on the card is new. */
  state?: string;
  wide?: boolean;
  actions?: ReactNode;
  scene?: Scene;
  noWayBack?: boolean;
  /** It says itself that nobody answers, and goes on by itself. */
  waits?: boolean;
  loading?: boolean;
  children?: ReactNode;
}) {
  useTitle(`${title} · ThePiNest`);
  const back = pageAbove(usePlace());
  const { away } = useAccount();
  const stuck = away && !waits;
  return (
    <Landscape
      middle
      nobody={!!away}
      loading={loading}
      scene={stuck ? { ...LOST, street: scene.street } : scene}
      sky={
        !noWayBack && (
          <p className="column relative z-2 -mt-[11px] phone:-mt-[15px]">
            <Link href={back.href} className={cn(LINK, "inline-flex min-h-11 items-center")}>
              {back.text}
            </Link>
          </p>
        )
      }
    >
      <section className={cn("surface sheet rounded-b-2xl bg-card p-8 text-foreground phone:px-5 phone:py-6.5", !wide && "max-w-[560px]")}>
        {stuck && (
          <p role="status" className="mb-5 text-[15px] leading-[22px]">
            <span className="font-medium">{away.title}.</span> {away.under}
          </p>
        )}
        <div key={state} inert={!!stuck} className={stuck ? "opacity-45" : undefined}>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h1 className="font-serif text-[30px] leading-9 font-medium tracking-[-0.015em] text-balance wrap-anywhere">{title}</h1>
            {actions}
          </div>
          {children}
        </div>
      </section>
    </Landscape>
  );
}

/** Until the Pi has said what belongs on it. */
export const LoadingPage = ({ scene }: { scene?: Scene }) => (
  <Page title="Loading…" scene={scene} loading>
    <Skeleton className="mt-4 h-5 w-3/5" />
  </Page>
);

export function PageText({ children }: { children: ReactNode }) {
  return <p data-row className="mt-2.5 text-base leading-[25px] text-pretty wrap-anywhere text-muted-foreground">{children}</p>;
}

/** The buttons at the end of a card, each as wide as the card. */
export function PageButtons({ children }: { children: ReactNode }) {
  return <div data-row className="mt-7 flex flex-col gap-2.5">{children}</div>;
}

export function ErrorLine({ children }: { children: ReactNode }) {
  return (
    <Fade as="p" appear role="alert" className="mt-2 flex gap-2 text-[15px] leading-[21px] text-destructive">
      <svg aria-hidden="true" width="18" height="18" viewBox="0 0 18 18" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" className="mt-[1.5px] shrink-0">
        <circle cx="9" cy="9" r="7.2" />
        <path d="M9 5.2v4.6M9 12.6v.1" />
      </svg>
      <span className="min-w-0 wrap-anywhere">{children}</span>
    </Fade>
  );
}

/** Tells password managers which login a form is about. */
export function AdminName() {
  return <input type="text" name="username" autoComplete="username" value="admin" readOnly hidden />;
}

/** `end` stands behind what someone types, and belongs to it. */
export function Field({ id, label, hint, error, end, disabled, ref, ...props }: InputHTMLAttributes<HTMLInputElement> & {
  id: string;
  label: string;
  hint?: string;
  error?: string | null;
  end?: string;
  ref: Ref<HTMLInputElement>;
}) {
  return (
    <div data-row className="mt-5">
      <label htmlFor={id} className="block text-[15px] leading-5 font-medium">
        {label}
      </label>
      <div
        className={cn(
          "mt-[7px] flex h-12 items-center rounded-[10px] border-2 bg-card",
          error ? "border-destructive" : "border-input focus-within:border-foreground",
          disabled && "opacity-45",
        )}
      >
        <input
          ref={ref}
          id={id}
          disabled={disabled}
          aria-invalid={!!error}
          aria-describedby={end ? `${id}-end ${id}-note` : `${id}-note`}
          className="h-full min-w-0 flex-1 rounded-[10px] bg-transparent px-3.5 text-base text-foreground outline-none"
          {...props}
        />
        {end && (
          <span id={`${id}-end`} className="shrink-0 pr-3.5 text-base text-muted-foreground">
            {end}
          </span>
        )}
      </div>
      <div id={`${id}-note`}>
        {error ? <ErrorLine>{error}</ErrorLine> : hint && <p className="mt-2 text-sm leading-5 text-muted-foreground">{hint}</p>}
      </div>
    </div>
  );
}

/** What went wrong with a password, in words. */
export function lockedText(seconds = 300) {
  const minutes = Math.ceil(seconds / 60);
  return `Too many attempts. Try again in ${minutes} ${minutes === 1 ? "minute" : "minutes"}.`;
}
