import type { Store } from "@/types";

export class ApiError extends Error {
  constructor(
    readonly code: number,
    readonly body: { error?: string; seconds?: number; problem?: string },
  ) {
    super(`The API answered ${code}`);
  }
}

async function send<T>(url: string, init: RequestInit, timeout: number): Promise<T> {
  const res = await fetch(url, { cache: "no-store", ...init, signal: AbortSignal.timeout(timeout) });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new ApiError(res.status, body);
  return body as T;
}

export const post = <T = { ok: boolean }>(url: string, body: object = {}) =>
  send<T>(
    url,
    { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) },
    30_000,
  );

// Asking for the list isn't activity. Only a click, a key or a scroll keeps someone signed in.
let active = false;
for (const event of ["pointerdown", "keydown", "wheel", "touchmove"]) {
  window.addEventListener(event, () => (active = true), { passive: true, capture: true });
}

export async function getStore() {
  const wasActive = active;
  active = false;
  try {
    return await send<Store>("/api/apps", wasActive ? { headers: { "X-User-Active": "1" } } : {}, 8000);
  } catch (e) {
    active ||= wasActive;
    throw e;
  }
}
