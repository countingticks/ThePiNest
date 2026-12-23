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
  /** Which entry of the history this is, see `tops`. */
  entry?: string;
} | null;

type Place = { path: string; state: NavState };

const here = (): Place => ({ path: location.pathname.replace(/(.)\/+$/, "$1"), state: history.state });
const listeners = new Set<() => void>();
let place = here();

function arrive() {
  place = here();
  listeners.forEach((changed) => changed());
}

// How far each page in the history was scrolled. Browsers put that back themselves, but only when the next page is already moving, and then all of it jumps.
// So they only do it after a reload.
const TOPS = "pinest-tops";
let tops: Record<string, number> = {};
try {
  tops = JSON.parse(sessionStorage.getItem(TOPS) ?? "{}");
} catch {
  // Then they begin at the top.
}
const named = (state: NavState): NavState => ({ ...state, entry: `${Date.now()}-${Math.random()}` });
if (!history.state?.entry) history.replaceState(named(history.state), "");
let entry: string = history.state.entry;
history.scrollRestoration = "auto";
const ours = () => {
  history.scrollRestoration = "manual";
};
window.addEventListener("pagehide", () => {
  history.scrollRestoration = "auto";
  tops[entry] = scrollY;
  try {
    sessionStorage.setItem(TOPS, JSON.stringify(tops));
  } catch {
    // The same.
  }
});

window.addEventListener("popstate", (e) => {
  // Without a state it's a new entry, from an address with a # that someone typed.
  if (!history.state?.entry) history.replaceState(named(history.state), "");
  tops[entry] = scrollY;
  entry = history.state.entry;
  ours();
  const top = tops[entry] ?? 0;
  // A swipe from the edge of a phone already slides the page in, and a second movement after that looks broken. Not every browser says that it did, so on touch screens there's never one.
  if (here().path !== place.path) leaving({ top, still: e.hasUAVisualTransition || matchMedia("(pointer: coarse)").matches });
  else scrollTo({ top, behavior: "instant" });
  arrive();
});

export function navigate(path: string, { state = null, replace = false }: { state?: NavState; replace?: boolean } = {}) {
  const same = path === place.path;
  if (!same) leaving();
  ours();
  tops[entry] = scrollY;
  const next = named(state);
  history[replace ? "replaceState" : "pushState"](next, "", path);
  entry = next!.entry!;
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
