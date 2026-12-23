import { post } from "@/api";
import { Button, buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { APPS, DASHBOARD, HOME, Link, navigate, pageAbove, PASSWORD, SIGN_IN, usePlace } from "@/nav";

/** The way back, and signing in and out. It's the same session on every page. signedIn is null while nobody knows. */
export function Header({ signedIn, onSignedOut }: { signedIn: boolean | null; onSignedOut?: () => void }) {
  const place = usePlace();
  const { path } = place;
  const above = pageAbove(place);
  const overview = path === HOME || path === APPS || path === DASHBOARD;
  const link = buttonVariants({ variant: "text" });

  const signOut = async () => {
    await post("/api/dashboard/sign-out").catch(() => {});
    onSignedOut?.();
    if (path !== above.href) navigate(above.href);
  };

  return (
    <header className="mx-auto flex h-19 w-full max-w-[1088px] items-center px-6 text-sm">
      {path !== HOME && (
        <Link href={overview ? HOME : above.href} className={cn(link, "-ml-3")}>
          {overview ? "Home page" : above.text}
        </Link>
      )}
      <div className="-mr-3 ml-auto flex">
        {signedIn && overview && (
          <Link href={PASSWORD} state={{ from: path }} className={link}>
            Change password
          </Link>
        )}
        {signedIn && (
          <Button variant="text" onClick={signOut}>
            Sign out
          </Button>
        )}
        {signedIn === false && path !== SIGN_IN && (
          <Link href={SIGN_IN} state={{ from: path }} className={link}>
            Sign in
          </Link>
        )}
      </div>
    </header>
  );
}
