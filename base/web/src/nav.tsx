import { useEffect, useSyncExternalStore, type AnchorHTMLAttributes, type MouseEvent } from "react";
import { leaving, still } from "@/motion";

// Where everything is. Old addresses lead to these, see pages_site in pinest/generate.py. A new one has to be in its list too.
export const HOME = "/";
export const APPS = "/apps";
export const DASHBOARD = "/dashboard";
export const LOGS = "/dashboard/logs/";
export const SIGN_IN = "/sign-in";
export const PASSWORD = "/password";
export const UPDATE = "/update";
export const WORK = "/work";
export const appPath = (id: string) => `${APPS}/${id}`;

const under = (path: string, page: string) => path === page || path.startsWith(`${page}/`);
export const isApps = (path: string) => under(path, APPS) || path === WORK;
export const isDashboard = (path: string) => under(path, DASHBOARD) || [SIGN_IN, PASSWORD, UPDATE].includes(path);

/** The page that this one belongs to. For signing in and the password that's where someone came from. */
export function pageAbove({ path, state }: Place) {
  const from = (path === SIGN_IN || path === PASSWORD ? state?.from : path) ?? DASHBOARD;
  if (isApps(from)) return { href: APPS, text: "Back to the apps" };
  if (isDashboard(from)) return { href: DASHBOARD, text: "Back to the dashboard" };
  return { href: HOME, text: "Back to the home page" };
}

/** Kept with the page in the browser's history, so it survives a reload. */
export type NavState = {
  /** Where to go after signing in. */
  from?: string;
  /** Came here because the session ended. */
  expired?: boolean;
  /** For the dashboard: ask whether to restart the Pi. */
  restart?: boolean;
} | null;

type Place = { path: string; state: NavState };

const here = (): Place => ({ path: location.pathname.replace(/(.)\/+$/, "$1"), state: history.state });
const listeners = new Set<() => void>();
let place = here();

function arrive() {
  place = here();
  listeners.forEach((changed) => changed());
}
window.addEventListener("popstate", () => {
  if (here().path !== place.path) leaving();
  arrive();
});

export function navigate(path: string, { state = null, replace = false }: { state?: NavState; replace?: boolean } = {}) {
  const same = path === place.path;
  if (!same) leaving();
  history[replace ? "replaceState" : "pushState"](state, "", path);
  // To another page, motion.ts makes it look like scrolling.
  scrollTo({ top: 0, behavior: same && !still() ? "smooth" : "instant" });
  arrive();
}

function watch(changed: () => void) {
  listeners.add(changed);
  return () => listeners.delete(changed);
}

export const usePlace = () => useSyncExternalStore(watch, () => place);

/** The session ended while someone was using it. Sign in, and then back to here. */
export function signInAgain() {
  if (location.pathname !== SIGN_IN) navigate(SIGN_IN, { state: { from: location.pathname, expired: true } });
}

/** What the tab says. null leaves it to someone else. */
export function useTitle(title: string | null) {
  useEffect(() => {
    if (title !== null) document.title = title;
  }, [title]);
}

/** A normal link, so it can also be opened in a new tab. */
export function Link({ href, state, ...props }: AnchorHTMLAttributes<HTMLAnchorElement> & { href: string; state?: NavState }) {
  const onClick = (e: MouseEvent) => {
    if (e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    navigate(href, { state });
  };
  return <a href={href} onClick={onClick} {...props} />;
}
