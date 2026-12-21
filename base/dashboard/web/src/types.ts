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

export type AlertId = "temp" | "cpu" | "memory" | "disk" | "lowVoltage" | "slowed" | "fan" | "wifi";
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
  services: Service[];
  pihole: PiholeStatus;
  actions?: Action[];
};

export type Range = "1h" | "24h" | "7d";
/** time, temperature, CPU, memory, disk */
export type Point = [number, number | null, number | null, number | null, number | null];
export type History = { range: Range; now: number; length: number; step: number; points: Point[] };

/** Why the page can't be used right now. */
export type Offline = "pi" | "dashboard" | "web" | "lost" | null;

export type DialogState =
  | { type: "sign-in"; expired: boolean }
  | { type: "restart"; service: Service }
  | { type: "restart-pi" }
  | { type: "logs"; service: Service }
  | null;
