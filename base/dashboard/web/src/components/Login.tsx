import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, post } from "@/api";
import { AdminName, AdminPage, ErrorLine, lockedText, PageText, PasswordField } from "@/components/AdminPage";
import { Button } from "@/components/ui/button";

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
    if (!input.value || busy) return input.focus();
    setBusy(true);
    try {
      await post("/api/sign-in", { password: input.value });
      setError(null);
      await onSignedIn();
    } catch (err) {
      const { code, body } = err instanceof ApiError ? err : new ApiError(0, {});
      if (code === 429) {
        input.value = "";
        setError({ text: lockedText(body.seconds), lockedUntil: Date.now() + (body.seconds ?? 300) * 1000 });
      } else if (code === 401) {
        setError({ text: "Wrong password", wrong: true });
        input.select();
      } else if (body.error === "setup") {
        setError({ text: "No admin password is set yet. On the Pi, run: sudo pinest password admin" });
      } else {
        setError({ text: "The Pi didn’t answer. Try again." });
      }
    }
    setBusy(false);
  };

  return (
    <AdminPage title="Sign in">
      {expired && <PageText>You were signed out after a while without activity.</PageText>}
      <form onSubmit={submit}>
        <AdminName />
        <PasswordField
          ref={field}
          id="password"
          label="Password"
          autoComplete="current-password"
          autoFocus
          disabled={!!lockedUntil}
          error={error?.wrong ? error.text : undefined}
        />
        {error && !error.wrong && <ErrorLine>{error.text}</ErrorLine>}
        <Button type="submit" className="mt-7 w-full" disabled={busy || !!lockedUntil}>
          Sign in
        </Button>
      </form>
    </AdminPage>
  );
}
