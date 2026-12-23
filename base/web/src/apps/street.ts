import type { Store } from "@/apps/types";
import type { Scene } from "@/components/Drawing";

/** From here on the street stays as it is. */
const FULL = 10;

/** Who lives next door. */
export function streetOf(store: Store | null): Scene {
  if (!store) return { street: { apps: 0, plot: true } };
  const { work, installed, listed, loading, problem } = store;
  // Someone who isn't signed in only hears that something is going on.
  const moving = work.state === "running" && (!work.do || work.do === "remove" || !installed.some((app) => app.id === work.id));
  const more = listed.length > 0 || loading || !!problem;
  return { street: { apps: installed.length, moving, plot: more && installed.length < FULL } };
}
