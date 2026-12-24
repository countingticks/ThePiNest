export type ServiceState = "running" | "starting" | "restarting" | "unanswering" | "stopped" | "failed";

export type Service = {
  id: string;
  name: string;
  /** The name in the middle of a sentence: "the home page". */
  the: string;
  /** What a restart does, for the confirmation. */
  restart: string;
  state: ServiceState;
  since: number | null;
  restartFailed: boolean;
  /** Stuck, and the watchdog stopped restarting it. */
  gaveUp: boolean;
};

/** The first three: names on the internet can’t be found, and why. */
export type AlertId = "internet" | "encryptedDns" | "lookups" | "temp" | "cpu" | "memory" | "disk" | "lowVoltage" | "slowed" | "fan" | "wifi";
export type Alert = { id: AlertId; level: "problem" | "warning"; value: number | null };

export type Readings = {
  temp: number | null;
  cpu: number;
  memory: number;
  memoryTotal: number;
  disk: number;
  diskTotal: number;
};

export type Count = { name: string; count: number };

export type PiholeStatus = {
  state: "loading" | "setup" | "refused" | "unavailable" | "ok";
  total?: number;
  blocked?: number;
  percent?: number;
  paused?: boolean;
  pausedUntil?: number | null;
  domains?: Count[];
  devices?: Count[];
};

export type Action = { at: number; what: string };

/** ThePiNest itself. Signed out, there's only the first part, and state is "idle" or "running". */
export type Update = {
  version: string | null;
  available: string | null;
  /** The address with what's new in it. */
  notes: string;
  state: "idle" | "running" | "interrupted" | "failed" | "done";

  from?: string | null;
  to?: string | null;
  /** What it's doing now, and about how far it is. */
  step?: string | null;
  percent?: number | null;
  /** Going back to the version before, or gone back to it. */
  back?: boolean | null;
  error?: string | null;
};

export type Status = {
  /** The Pi's clock, in seconds. */
  time: number;
  stale: boolean;
  goingAway: "pi" | "dashboard" | null;
  signedIn: boolean;
  uptime: number;
  readings: Readings | null;
  limits: Record<"temp" | "cpu" | "memory" | "disk", { warning: number }>;
  alerts: Alert[];
  updates: number | null;
  restartNeeded: boolean;
  /** Not there for a moment while 0.1.0 is being updated. */
  update?: Update;
  services: Service[];
  pihole: PiholeStatus;
  actions?: Action[];
};

export type Range = "1h" | "24h" | "7d";
/** time, temperature, CPU, memory, disk */
export type Point = [number, number | null, number | null, number | null, number | null];
export type History = { range: Range; now: number; length: number; step: number; points: Point[] };

/** Why the page can't be used right now. */
export type Offline = "pi" | "dashboard" | "web" | "update" | "lost" | null;

export type DialogState =
  | { type: "restart"; service: Service }
  | { type: "restart-pi" }
  | null;
