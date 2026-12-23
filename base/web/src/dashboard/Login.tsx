import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, post } from "@/api";
import { AdminName, ErrorLine, Field, lockedText, Page, PageButtons, PageText } from "@/components/Page";
import { Button } from "@/components/ui/button";
import { typeAgain } from "@/lib/utils";

/** The app leaves this page by itself once the status says someone is signed in. */
export function Login({ expired, onSignedIn }: { expired?: boolean; onSignedIn: () => Promise<void> }) {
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
    if (busy) return;
    if (!input.value) return setError({ text: "Type the password first", wrong: true });
    setBusy(true);
    try {
      await post("/api/dashboard/sign-in", { password: input.value });
      setError(null);
      await onSignedIn();
    } catch (err) {
      const { code, body } = err instanceof ApiError ? err : new ApiError(0, {});
      if (code === 429) {
        input.value = "";
        setError({ text: lockedText(body.seconds), lockedUntil: Date.now() + (body.seconds ?? 300) * 1000 });
      } else if (code === 401) {
        setError({ text: "Wrong password", wrong: true });
        typeAgain(input);
      } else if (body.error === "setup") {
        setError({ text: "No admin password is set yet. On the Pi, run: sudo pinest password admin" });
      } else {
        setError({ text: "The Pi didn’t answer. Try again." });
      }
    }
    setBusy(false);
  };

  return (
    <Page title="Sign in" scene={{ lock: true }}>
      {expired && <PageText>You were signed out after a while without activity.</PageText>}
      <form onSubmit={submit}>
        <AdminName />
        <Field
          type="password"
          ref={field}
          id="password"
          label="Password"
          autoComplete="current-password"
          disabled={!!lockedUntil}
          error={error?.wrong ? error.text : undefined}
        />
        {error && !error.wrong && <ErrorLine>{error.text}</ErrorLine>}
        <PageButtons>
          <Button type="submit" disabled={busy || !!lockedUntil}>
            {busy ? "Signing in…" : "Sign in"}
          </Button>
        </PageButtons>
      </form>
    </Page>
  );
}
