import { useEffect, type InputHTMLAttributes, type ReactNode, type Ref } from "react";
import { HouseScene } from "@/components/HouseScene";
import { cn } from "@/lib/utils";

/** A page under /admin: one white card on the panel, with the house on it unless it's wide. */
export function AdminPage({ title, wide, actions, children }: {
  title: string;
  wide?: boolean;
  actions?: ReactNode;
  children?: ReactNode;
}) {
  useEffect(() => {
    document.title = `${title} · Pi dashboard`;
    return () => void (document.title = "Pi dashboard");
  }, [title]);
  return (
    <section
      className={cn(
        "surface-light mx-auto mb-18 w-[calc(100%-32px)] max-w-[1040px] rounded-2xl bg-panel px-4 pb-12 text-foreground phone:mb-14 phone:w-[calc(100%-24px)] phone:px-3 phone:pb-3",
        wide ? "pt-12 phone:pt-3" : "pt-8 phone:pt-5",
      )}
    >
      <div className={cn("mx-auto", wide ? "max-w-[880px]" : "max-w-[440px]")}>
        {!wide && <HouseScene whole />}
        <div className="rounded-xl bg-card p-7 text-card-foreground phone:px-5 phone:py-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h1 className="font-serif text-2xl leading-8 font-medium tracking-[-0.01em]">{title}</h1>
            {actions}
          </div>
          {children}
        </div>
      </div>
    </section>
  );
}

export function PageText({ children }: { children: ReactNode }) {
  return <p className="mt-2 text-base text-pretty text-muted-foreground">{children}</p>;
}

export function ErrorLine({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="mt-1.5 text-sm text-destructive">
      {children}
    </p>
  );
}

/** Tells password managers which login a form is about. */
export function AdminName() {
  return <input type="text" name="username" autoComplete="username" value="admin" readOnly hidden />;
}

export function PasswordField({ id, label, hint, error, ref, ...props }: InputHTMLAttributes<HTMLInputElement> & {
  id: string;
  label: string;
  hint?: string;
  error?: string;
  ref: Ref<HTMLInputElement>;
}) {
  return (
    <div className="mt-5">
      <label htmlFor={id} className="block text-sm font-medium">
        {label}
      </label>
      <input
        ref={ref}
        id={id}
        type="password"
        aria-invalid={!!error}
        aria-describedby={`${id}-note`}
        className={cn(
          "mt-1.5 h-11 w-full rounded-lg border bg-card px-3 text-base text-foreground [color-scheme:light] disabled:opacity-50",
          error ? "border-destructive" : "border-foreground/40",
        )}
        {...props}
      />
      <div id={`${id}-note`}>
        {error ? <ErrorLine>{error}</ErrorLine> : hint && <p className="mt-1.5 text-sm text-muted-foreground">{hint}</p>}
      </div>
    </div>
  );
}

/** What went wrong with a password, in words. */
export function lockedText(seconds = 300) {
  const minutes = Math.ceil(seconds / 60);
  return `Too many attempts. Try again in ${minutes} ${minutes === 1 ? "minute" : "minutes"}.`;
}
