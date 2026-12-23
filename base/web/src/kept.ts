// The Pi's last answers, kept in this tab. After a refresh the page then looks as it did right away, and the next answers bring it up to date.
// Another version of the pages doesn't read them, and old ones don't count. What only the admin sees goes when they sign out, see `forget`.

const PREFIX = "pinest:", MAX_AGE_MS = 5 * 60_000;
const VERSION = import.meta.url;

export function remember(name: string, data: unknown) {
  try {
    sessionStorage.setItem(PREFIX + name, JSON.stringify({ version: VERSION, at: Date.now(), data }));
  } catch {
    // Full, or switched off. Then the page waits for the Pi, as on a first visit.
  }
}

export function recall<T>(name: string): { data: T; at: number } | null {
  try {
    const { version, at, data } = JSON.parse(sessionStorage.getItem(PREFIX + name) ?? "{}");
    return version === VERSION && Date.now() - at < MAX_AGE_MS ? { data, at } : null;
  } catch {
    return null;
  }
}

export function forget() {
  try {
    for (const key of Object.keys(sessionStorage)) if (key.startsWith(PREFIX)) sessionStorage.removeItem(key);
  } catch {
    // Nothing was kept either.
  }
}
