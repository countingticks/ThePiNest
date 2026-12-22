export type Item = { id: number; text: string };

export async function ask<T>(method: string, path: string, body?: object): Promise<T> {
  const answer = await fetch(path, { method, body: body && JSON.stringify(body) }).catch(() => null);
  const data = await answer?.json().catch(() => null);
  if (!answer?.ok) throw new Error(data?.error ?? "Can't reach the app right now.");
  return data;
}
