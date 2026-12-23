export class ApiError extends Error {
  constructor(
    readonly code: number,
    readonly body: { error?: string; seconds?: number; problem?: string },
  ) {
    super(`The API answered ${code}`);
  }
}

/** The Pi answers, but doesn't know this page's question: a version before 0.3.0 is back there, whose pages had other addresses. */
export const isFromBefore = (e: unknown) => e instanceof ApiError && e.code === 404;

async function send<T>(url: string, init: RequestInit, timeout: number): Promise<T> {
  const res = await fetch(url, { cache: "no-store", ...init, signal: AbortSignal.timeout(timeout) });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new ApiError(res.status, body);
  return body as T;
}

export const get = <T>(url: string, timeout = 8000) => send<T>(url, {}, timeout);

export const post = <T = { ok: boolean }>(url: string, body: object = {}) =>
  send<T>(
    url,
    { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) },
    30_000,
  );

/** What happened to the password of Pi-hole's page. */
export type PiholeResult = "changed" | "none" | "separate";

export const changePassword = (current: string, next: string) =>
  post<{ pihole: PiholeResult }>("/api/dashboard/password", { current, new: next });

// The pages ask by themselves all the time, and that isn't activity. Only a click, a key or a scroll keeps someone signed in.
let active = false;
for (const event of ["pointerdown", "keydown", "wheel", "touchmove"]) {
  window.addEventListener(event, () => (active = true), { passive: true, capture: true });
}

/** For what a page asks again and again: also says whether someone did something since the last time. */
export async function poll<T>(url: string, timeout = 8000) {
  const wasActive = active;
  active = false;
  try {
    return await send<T>(url, wasActive ? { headers: { "X-User-Active": "1" } } : {}, timeout);
  } catch (e) {
    active ||= wasActive;
    throw e;
  }
}
