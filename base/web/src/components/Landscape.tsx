import type { ReactNode } from "react";
import { post } from "@/api";
import { restartOnDashboard, useAccount } from "@/components/account";
import { Drawing, Hills, Soil, type Scene } from "@/components/Drawing";
import { Moon, Sun } from "@/components/icons";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/menu";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { APPS, DASHBOARD, HOME, Link, navigate, pageAbove, PASSWORD, SIGN_IN, usePlace } from "@/nav";
import { useTheme } from "@/theme";

const ITEM = "inline-flex min-h-11 items-center rounded-[10px] px-3 text-[15px] transition-opacity hover:opacity-80 max-[385px]:px-[7px] max-[340px]:px-1";
const PAGES = [
  [HOME, "Home"],
  [APPS, "Apps"],
  [DASHBOARD, "Dashboard"],
] as const;

function ThemeButton() {
  const { dark, change } = useTheme();
  const label = dark ? "Use the light theme" : "Use the dark theme";
  return (
    <button type="button" aria-label={label} title={label} onClick={change} className="inline-flex size-11 items-center justify-center rounded-[10px] transition-opacity hover:opacity-80">
      {dark ? <Sun /> : <Moon />}
    </button>
  );
}

/** The three pages, the theme, and signing in or the admin's menu. The same on every page. */
function PageMenu() {
  const { signedIn, onSignedOut, onRestartPi = restartOnDashboard, noRestart, alone } = useAccount();
  const place = usePlace();
  const { path } = place;
  const above = pageAbove(place).href;

  const signOut = async () => {
    await post("/api/dashboard/sign-out").catch(() => {});
    onSignedOut?.();
    if (path !== above) navigate(above);
  };

  return (
    <nav aria-label="Pages" className="column relative z-10 flex min-h-19 items-center">
      <div className="-ml-3 flex gap-1 max-[385px]:-ml-[7px] max-[340px]:-ml-1 max-[340px]:gap-0">
        {PAGES.filter(([href]) => !alone || href === HOME).map(([href, name]) => (
          <Link
            key={href}
            href={href}
            aria-current={href === path ? "page" : href === above ? "true" : undefined}
            className={cn(ITEM, href === above ? "font-semibold" : "text-muted-foreground")}
          >
            {name}
          </Link>
        ))}
      </div>
      <div className="-mr-3 ml-auto flex items-center max-[385px]:-mr-[7px] max-[340px]:-mr-1">
        <ThemeButton />
        {signedIn && (
          <Menu>
            <MenuTrigger className={cn(ITEM, "gap-1.5")}>
              Admin
              <svg className="max-[340px]:hidden" aria-hidden="true" width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
                <path d="M2.5 4.5 6 8l3.5-3.5" />
              </svg>
            </MenuTrigger>
            <MenuContent>
              <MenuItem onClick={() => navigate(PASSWORD, { state: { from: path } })}>Change password</MenuItem>
              <MenuItem disabled={noRestart} onClick={onRestartPi}>
                Restart the Pi
              </MenuItem>
              <MenuItem onClick={signOut}>Sign out</MenuItem>
            </MenuContent>
          </Menu>
        )}
        {signedIn === false && path !== SIGN_IN && (
          <Link href={SIGN_IN} state={{ from: path }} className={ITEM}>
            Sign in
          </Link>
        )}
      </div>
    </nav>
  );
}

/** The sky with the menu, the house on the ground line, and everything else under it. */
export function Landscape({ nobody, scene, middle, sky, children }: {
  /** Nobody answers, so the colour is gone. */
  nobody?: boolean;
  scene: Scene;
  /** One card, with the house in the middle on top of it. */
  middle?: boolean;
  /** What stands in the sky. */
  sky?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className={cn("flex min-h-screen flex-col", nobody && "nobody")}>
      <header
        className={cn(
          "sky relative flex shrink-0 flex-col overflow-hidden bg-(--sky) text-foreground",
          middle ? "min-h-[340px] phone:min-h-[262px]" : "min-h-[440px] phone:min-h-[336px]",
        )}
      >
        <Hills />
        <Drawing scene={scene} middle={middle} />
        <PageMenu />
        {sky}
      </header>
      <main className="relative isolate flex flex-1 flex-col pb-18">
        <div aria-hidden="true" className="absolute inset-0 -z-20 overflow-hidden">
          <Soil />
        </div>
        {children}
      </main>
    </div>
  );
}

/** One of the three pages, with its sentence in the sky. */
export function Overview({ title, under, above, big, ...rest }: {
  /** undefined while it isn't known yet. */
  title?: string;
  under?: ReactNode;
  /** News, over the title. */
  above?: ReactNode;
  big?: boolean;
  nobody?: boolean;
  scene: Scene;
  children: ReactNode;
}) {
  return (
    <Landscape
      {...rest}
      sky={
        <div
          aria-live="polite"
          className="column relative z-2 flex flex-1 flex-col justify-center pt-2 pb-21 min-[761px]:max-[1087px]:pb-44 phone:justify-start phone:pt-1 phone:pb-[158px]"
        >
          <div className="max-w-[540px]">
            {above}
            {title ? (
              <h1
                className={cn(
                  big ? "text-[clamp(38px,5vw,72px)]" : "text-[clamp(38px,5vw,60px)]",
                  "font-serif leading-[1.08] font-medium tracking-[-0.022em] text-balance",
                )}
              >
                {title}
              </h1>
            ) : (
              <Skeleton aria-label="Loading" className="h-14 w-[min(420px,80%)]" />
            )}
            {under && <div className="mt-3.5 max-w-[470px] text-lg leading-[27px] text-pretty text-muted-foreground">{under}</div>}
          </div>
        </div>
      }
    />
  );
}

/** One line over the title, only when there's something to say. */
export function Notice({ text, children }: { text: string; children?: ReactNode }) {
  return (
    <p role="status" className="mb-3.5 flex flex-wrap gap-x-4 gap-y-0.5 text-[15px] leading-[22px] text-muted-foreground [&_a]:-my-[11px] [&_a]:py-[11px]">
      <span>{text}</span>
      {children}
    </p>
  );
}

/** For a link in a sentence. */
export const LINK = "text-foreground underline decoration-1 underline-offset-4 transition-opacity hover:opacity-80";
