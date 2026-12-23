export type App = {
  id: string;
  name: string;
  description: string;
  version: string;
  author?: string;
  /** The first part of its web address. */
  address: string;
};

export type Installed = App & {
  url: string;
  /** From someone's own folder, not from the list. */
  own: boolean;
  /** A newer version in the list. */
  available: string | null;
  /** A part of the base that's always there: nobody can move or remove it. It has several versions, one for each of its parts. */
  fixed?: boolean;
};

export type Work = {
  state: "idle" | "running" | "done" | "failed" | "interrupted";
  // These only when signed in.
  do?: "install" | "move" | "remove" | "update";
  id?: string;
  name?: string | null;
  address?: string | null;
  step?: string | null;
  percent?: number | null;
  error?: string | null;
};

export type Store = {
  signedIn: boolean;
  version: string;
  domain: string;
  installed: Installed[];
  listed: App[];
  /** GitHub hasn't answered yet. */
  loading: boolean;
  /** Why the list on GitHub couldn't be read. */
  problem: string | null;
  work: Work;
};
