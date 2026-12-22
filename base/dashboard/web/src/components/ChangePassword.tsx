import { useRef, useState, type FormEvent } from "react";
import { ApiError, changePassword, type PiholeResult } from "@/api";
import { AdminName, AdminPage, ErrorLine, lockedText, PageText, PasswordField } from "@/components/AdminPage";
import { Button, buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { Link } from "@/nav";

const MIN_LENGTH = 10; // as in server/auth.py

const PIHOLE: Record<PiholeResult, string> = {
  changed: "It works for the dashboard and Pi-hole’s page.",
  different: "It works for the dashboard. Pi-hole’s page didn’t have the same password, so nothing changed there. To use one for both, run this on the Pi: sudo pinest password admin",
  failed: "It works for the dashboard, but Pi-hole didn’t take it, so its page probably still has the old one. To try again, run this on the Pi: sudo pinest password admin",
};

type Problem = { field?: "current" | "new" | "again"; text: string };

export function ChangePassword({ onChanged, onSignedOut }: { onChanged: () => void; onSignedOut: () => void }) {
  const current = useRef<HTMLInputElement>(null);
  const fresh = useRef<HTMLInputElement>(null);
  const again = useRef<HTMLInputElement>(null);
  const [problem, setProblem] = useState<Problem | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<PiholeResult | null>(null);

  const fields = { current, new: fresh, again };
  const show = (p: Problem) => {
    setProblem(p);
    if (p.field) fields[p.field].current?.select();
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
      else if (code) show({ text: "The Pi couldn’t save it, so nothing was changed." });
      else show({ text: "The Pi didn’t answer. If the old password no longer works, the new one was saved." });
    }
    setBusy(false);
  };

  if (done) {
    return (
      <AdminPage title="Password changed">
        <div role="status">
          <PageText>{PIHOLE[done]}</PageText>
          <PageText>Other devices that were signed in to the dashboard are signed out.</PageText>
        </div>
        <Link href="/" className={cn(buttonVariants(), "mt-7 w-full")}>
          Back to the dashboard
        </Link>
      </AdminPage>
    );
  }
  return (
    <AdminPage title="Change password">
      <PageText>For the dashboard, and for Pi-hole’s page if it has the same one.</PageText>
      <form onSubmit={submit}>
        <AdminName />
        <PasswordField ref={current} id="current" label="Current password" autoComplete="current-password" autoFocus error={error("current")} />
        <PasswordField
          ref={fresh}
          id="new"
          label="New password"
          autoComplete="new-password"
          hint={`At least ${MIN_LENGTH} characters. Don’t use it anywhere else: it crosses the home network unencrypted.`}
          error={error("new")}
        />
        <PasswordField ref={again} id="again" label="New password again" autoComplete="new-password" error={error("again")} />
        {problem && !problem.field && <ErrorLine>{problem.text}</ErrorLine>}
        <Button type="submit" className="mt-7 w-full" disabled={busy}>
          Change password
        </Button>
      </form>
    </AdminPage>
  );
}
