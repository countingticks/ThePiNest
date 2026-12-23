import { useRef, useState, type FormEvent } from "react";
import { ApiError, changePassword, type PiholeResult } from "@/api";
import { AdminName, ErrorLine, Field, lockedText, Page, PageButtons, PageText } from "@/components/Page";
import { Button, buttonVariants } from "@/components/ui/button";
import { typeAgain } from "@/lib/utils";
import { Link, pageAbove, usePlace } from "@/nav";

const MIN_LENGTH = 10; // as in server/auth.py

const DONE: Record<PiholeResult, string> = {
  changed: "It works for the dashboard and Pi-hole’s page.",
  none: "It works for the dashboard. Pi-hole’s page has no password, and that stays so.",
  separate: "It works for the dashboard. Pi-hole’s page keeps its own password, as chosen in the setup.",
};

/** Why nothing was changed. */
const FAILED: Record<string, string> = {
  unavailable: "Pi-hole didn’t take it, so nothing was changed. Try again when Pi-hole is running.",
  "two-step": "Pi-hole uses two-step sign-in, so change it on Pi-hole’s own page. The dashboard then uses the new one too.",
};

type Problem = { field?: "current" | "new" | "again"; text: string };

export function ChangePassword({ onChanged, onSignedOut }: { onChanged: () => void; onSignedOut: () => void }) {
  const current = useRef<HTMLInputElement>(null);
  const fresh = useRef<HTMLInputElement>(null);
  const again = useRef<HTMLInputElement>(null);
  const [problem, setProblem] = useState<Problem | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<PiholeResult | null>(null);

  const above = pageAbove(usePlace());
  const fields = { current, new: fresh, again };
  const show = (p: Problem) => {
    setProblem(p);
    if (p.field) typeAgain(fields[p.field].current);
  };
  const error = (field: Problem["field"]) => (problem?.field === field ? problem?.text : undefined);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (busy) return;
    const [old, next] = [current.current!.value, fresh.current!.value];
    if (!old) return show({ field: "current", text: "Type the password you use now" });
    // Counted like the server does: an emoji is one character.
    if ([...next].length < MIN_LENGTH) return show({ field: "new", text: `Use at least ${MIN_LENGTH} characters` });
    if (next !== again.current!.value) return show({ field: "again", text: "This isn’t the same as the new password" });
    setBusy(true);
    try {
      setDone((await changePassword(old, next)).pihole);
      return onChanged();
    } catch (err) {
      const { code, body } = err instanceof ApiError ? err : new ApiError(0, {});
      if (body.error === "signed-out") return onSignedOut();
      if (body.error === "wrong") show({ field: "current", text: "Wrong password" });
      else if (code === 429) show({ text: lockedText(body.seconds) });
      else if (body.error === "length") show({ field: "new", text: "That password is too long" });
      else if (body.error && FAILED[body.error]) show({ text: FAILED[body.error] });
      else show({ text: "Something went wrong. If the old password no longer works, the new one was saved." });
    }
    setBusy(false);
  };

  if (done) {
    return (
      <Page title="Password changed" state="done" scene={{ lock: true }}>
        <div role="status">
          <PageText>{DONE[done]}</PageText>
          <PageText>Other devices that were signed in are signed out.</PageText>
        </div>
        <PageButtons>
          <Link href={above.href} className={buttonVariants()}>
            {above.text}
          </Link>
        </PageButtons>
      </Page>
    );
  }
  return (
    <Page title="Change password" scene={{ lock: true }}>
      <PageText>For the dashboard and Pi-hole’s page.</PageText>
      <form onSubmit={submit}>
        <AdminName />
        <Field type="password" ref={current} id="current" label="Current password" autoComplete="current-password" error={error("current")} />
        <Field
          type="password"
          ref={fresh}
          id="new"
          label="New password"
          autoComplete="new-password"
          hint={`At least ${MIN_LENGTH} characters. Don’t use it anywhere else: it crosses the home network unencrypted.`}
          error={error("new")}
        />
        <Field type="password" ref={again} id="again" label="New password again" autoComplete="new-password" error={error("again")} />
        {problem && !problem.field && <ErrorLine>{problem.text}</ErrorLine>}
        <PageButtons>
          <Button type="submit" disabled={busy}>
            Change password
          </Button>
        </PageButtons>
      </form>
    </Page>
  );
}
