import { useEffect, useState, type AnchorHTMLAttributes, type MouseEvent } from "react";

/** Kept with the page in the browser's history, so it survives a reload. */
export type NavState = {
  /** Where to go after signing in. */
  from?: string;
  /** Came here because the session ended. */
  expired?: boolean;
} | null;

type Place = { path: string; state: NavState };

const here = (): Place => ({ path: location.pathname.replace(/(.)\/+$/, "$1"), state: history.state });
const listeners = new Set<() => void>();

export function navigate(path: string, { state = null, replace = false }: { state?: NavState; replace?: boolean } = {}) {
  history[replace ? "replaceState" : "pushState"](state, "", path);
  scrollTo(0, 0);
  listeners.forEach((changed) => changed());
}

export function usePlace() {
  const [place, setPlace] = useState(here);
  useEffect(() => {
    const changed = () => setPlace(here());
    listeners.add(changed);
    window.addEventListener("popstate", changed);
    return () => {
      listeners.delete(changed);
      window.removeEventListener("popstate", changed);
    };
  }, []);
  return place;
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
