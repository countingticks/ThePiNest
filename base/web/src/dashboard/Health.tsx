import { useEffect, useState, type PointerEvent } from "react";
import { get } from "@/api";
import { Section } from "@/dashboard/Section";
import { Skeleton } from "@/components/ui/skeleton";
import { clock, date, duration, gb, wholeGb } from "@/dashboard/format";
import { cn } from "@/lib/utils";
import type { History, Offline, Range, Readings, Status } from "@/dashboard/types";

type MetricId = "temp" | "cpu" | "memory" | "disk";

type Metric = {
  id: MetricId;
  name: string;
  /** Where it is in a history point. */
  column: 1 | 2 | 3 | 4;
  reading: (r: Readings) => [value: string, unit: string];
  scale: (r: Readings) => [low: number, high: number];
  tick: (v: number) => string;
  tip: (v: number) => string;
  /** The warning limit on this graph's scale. */
  limit: (limit: number, r: Readings) => number;
  limitUnit: string;
};

const short = (v: number) => String(Number(v.toFixed(1)));

const METRICS: Metric[] = [
  {
    id: "temp",
    name: "Temperature",
    column: 1,
    reading: (r) => (r.temp === null ? ["–", ""] : [String(Math.round(r.temp)), "°C"]),
    scale: () => [30, 90],
    tick: (v) => `${v}°`,
    tip: (v) => `${short(v)} °C`,
    limit: (l) => l,
    limitUnit: " °C",
  },
  {
    id: "cpu",
    name: "CPU",
    column: 2,
    reading: (r) => [String(Math.round(r.cpu)), "%"],
    scale: () => [0, 100],
    tick: (v) => `${v}%`,
    tip: (v) => `${short(v)}%`,
    limit: (l) => l,
    limitUnit: "%",
  },
  {
    id: "memory",
    name: "Memory",
    column: 3,
    reading: (r) => [gb(r.memory), `of ${wholeGb(r.memoryTotal)} GB`],
    scale: (r) => [0, r.memoryTotal],
    tick: (v) => `${wholeGb(v)} GB`,
    tip: (v) => `${gb(v)} GB`,
    limit: (l, r) => (l / 100) * r.memoryTotal,
    limitUnit: "%",
  },
  {
    id: "disk",
    name: "Disk",
    column: 4,
    reading: (r) => [gb(r.disk), `of ${wholeGb(r.diskTotal)} GB`],
    scale: (r) => [0, r.diskTotal],
    tick: (v) => `${wholeGb(v)} GB`,
    tip: (v) => `${gb(v)} GB`,
    limit: (l, r) => (l / 100) * r.diskTotal,
    limitUnit: "%",
  },
];

type Period = { id: Range; name: string; seconds: number };

const PERIODS: Period[] = [
  { id: "1h", name: "1 hour", seconds: 3600 },
  { id: "24h", name: "24 hours", seconds: 24 * 3600 },
  { id: "7d", name: "7 days", seconds: 7 * 24 * 3600 },
];

/** The chosen period, fetched again every minute and after a reconnect. */
function useHistory(range: Range, connected: boolean) {
  const [history, setHistory] = useState<History | null>(null);
  useEffect(() => {
    if (!connected) return;
    let alive = true;
    const load = () =>
      get<History>(`/api/dashboard/history?range=${range}`).then(
        (h) => alive && setHistory(h),
        () => {}, // keep the last graph; the status says when the connection is lost
      );
    load();
    const timer = window.setInterval(load, 60_000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [range, connected]);
  return history?.range === range ? history : null;
}

/** x and y are percentages of the graph. */
type Dot = { t: number; v: number; x: number; y: number };

function Graph({ metric, period, status, readings, history }: {
  metric: Metric;
  period: Period;
  status: Status;
  readings: Readings;
  history: History | null;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const [low, high] = metric.scale(readings);
  const now = status.time;
  const height = (v: number) => 100 - ((Math.min(high, Math.max(low, v)) - low) / (high - low)) * 100;

  // A line stops where the Pi was off, so a gap stays a gap.
  const lines: Dot[][] = [];
  const add = (t: number, v: number | null) => {
    if (v === null || t > now) return;
    // The API sends one point from just before the period, so the line starts at the edge.
    const dot = { t, v, x: Math.max(0, 100 - ((now - t) / period.seconds) * 100), y: height(v) };
    const line = lines.at(-1);
    if (line && t - line[line.length - 1].t <= history!.step * 2.5) line.push(dot);
    else lines.push([dot]);
  };
  if (history) {
    for (const point of history.points) add(point[0], point[metric.column]);
    add(now, readings[metric.id]);
  }

  const path = (line: Dot[]) =>
    "M" + line.map((d) => `${(d.x * 10).toFixed(1)} ${d.y.toFixed(2)}`).join("L") + (line.length === 1 ? "h0" : "");
  const dots = lines.flat();
  const near =
    hover === null || !dots.length ? null : dots.reduce((a, b) => (Math.abs(b.x - hover) < Math.abs(a.x - hover) ? b : a));

  const over = status.alerts.some((a) => a.id === metric.id);
  const limit = status.limits[metric.id].warning;
  const point = (e: PointerEvent<HTMLDivElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    setHover(((e.clientX - box.left) / box.width) * 100);
  };
  const leave = () => setHover(null);

  const start = now - period.seconds;
  const middle = now - period.seconds / 2;

  return (
    <>
      <div
        className="relative mt-9 mr-11 h-44 touch-pan-y"
        onPointerMove={point}
        onPointerDown={point}
        onPointerLeave={leave}
        onPointerCancel={leave}
      >
        {[high, (low + high) / 2, low].map((v, i) => (
          <div key={i} className="absolute inset-x-0 border-t border-foreground/12" style={{ top: `${i * 50}%` }}>
            <span className="absolute left-[calc(100%+10px)] -translate-y-1/2 text-xs whitespace-nowrap text-muted-foreground tabular-nums">
              {metric.tick(v)}
            </span>
          </div>
        ))}
        <svg
          role="img"
          aria-label={`${metric.name} over the last ${period.name}, now ${metric.reading(readings).join(" ")}`}
          viewBox="0 0 1000 100"
          preserveAspectRatio="none"
          className="absolute inset-0 size-full overflow-visible"
        >
          {lines.map((line, i) => (
            <g key={i}>
              {line.length > 1 && (
                <path
                  d={`${path(line)}L${(line[line.length - 1].x * 10).toFixed(1)} 100L${(line[0].x * 10).toFixed(1)} 100Z`}
                  fill="var(--panel)"
                  fillOpacity="0.1"
                />
              )}
              <path
                d={path(line)}
                fill="none"
                stroke="var(--panel)"
                strokeWidth="2"
                strokeLinejoin="round"
                strokeLinecap="round"
                vectorEffect="non-scaling-stroke"
              />
            </g>
          ))}
        </svg>
        {over && (
          <div className="pointer-events-none absolute inset-x-0" style={{ top: `${height(metric.limit(limit, readings))}%` }}>
            <svg aria-hidden="true" width="100%" height="2" className="absolute -top-px">
              <line x1="0" y1="1" x2="100%" y2="1" stroke="var(--muted-foreground)" strokeWidth="1.5" strokeDasharray="6 4" />
            </svg>
            <span className="absolute bottom-1.5 text-xs text-muted-foreground">
              Warning at {limit}
              {metric.limitUnit}
            </span>
          </div>
        )}
        {near && (
          <div className="pointer-events-none absolute inset-y-0 border-l border-foreground/40" style={{ left: `${near.x}%` }}>
            <span
              className="absolute -left-[4.5px] size-2 -translate-y-1/2 rounded-full bg-panel ring-2 ring-band"
              style={{ top: `${near.y}%` }}
            />
            {/* Shifts with the position, so it never runs off the edge of a phone. */}
            <span
              className="absolute bottom-[calc(100%+6px)] text-[13px] leading-[18px] whitespace-nowrap tabular-nums"
              style={{ transform: `translateX(-${near.x}%)` }}
            >
              {period.id === "7d" && `${date(near.t)} `}
              {clock(near.t)}, {metric.tip(near.v)}
            </span>
          </div>
        )}
      </div>
      <div className="mt-2.5 mr-11 flex justify-between text-xs text-muted-foreground tabular-nums">
        <span>{period.id === "7d" ? date(start) : `${period.id === "24h" ? "Yesterday " : ""}${clock(start)}`}</span>
        <span>{period.id === "7d" ? date(middle) : clock(middle)}</span>
        <span>Now</span>
      </div>
    </>
  );
}

function uptimeLine(status: Status) {
  const parts = [`Up for ${duration(status.uptime)}`];
  if (status.updates) parts.push(`${status.updates} ${status.updates === 1 ? "update" : "updates"} waiting`);
  if (status.restartNeeded) parts.push("restart needed");
  return parts.join(", ");
}

export function Health({ status, offline }: { status: Status | null; offline: Offline }) {
  const [metricId, setMetricId] = useState<MetricId>("temp");
  const [range, setRange] = useState<Range>("1h");
  const history = useHistory(range, !!status && !offline);
  const metric = METRICS.find((m) => m.id === metricId)!;
  const period = PERIODS.find((p) => p.id === range)!;
  const readings = status?.readings;

  return (
    <Section label="Pi health" band>
      <div className="grid grid-cols-4 gap-x-6 gap-y-5 phone:grid-cols-2">
        {METRICS.map((m) => {
          const on = m.id === metricId;
          const over = status?.alerts.some((a) => a.id === m.id);
          const [value, unit] = readings ? m.reading(readings) : ["", ""];
          return (
            <button
              key={m.id}
              type="button"
              aria-pressed={on}
              onClick={() => setMetricId(m.id)}
              className={cn(
                "border-b-2 pb-3.5 text-left transition-opacity hover:opacity-80",
                on ? "border-panel text-foreground" : "text-idle",
                over && "text-over",
              )}
            >
              <span className="block text-sm text-muted-foreground">{m.name}</span>
              <span className="mt-1 block text-[32px] leading-10 font-medium tracking-[-0.01em] whitespace-nowrap">
                {readings ? value : <Skeleton className="h-10 w-20" />}
                {unit && <span className="text-base font-normal tracking-normal text-muted-foreground"> {unit}</span>}
              </span>
            </button>
          );
        })}
      </div>
      {status && readings ? (
        <Graph metric={metric} period={period} status={status} readings={readings} history={history} />
      ) : (
        <div className="mt-9 h-[202px]" />
      )}
      <div className="mt-7 flex flex-wrap items-center justify-between gap-x-6 gap-y-3 text-sm text-muted-foreground">
        <div role="group" aria-label="Graph period" className="-ml-3 flex gap-1">
          {PERIODS.map((p) => (
            <button
              key={p.id}
              type="button"
              aria-pressed={p.id === range}
              onClick={() => setRange(p.id)}
              className={cn(
                "h-9 rounded-lg px-3 whitespace-nowrap transition-opacity hover:opacity-80 phone:h-11",
                p.id === range && "bg-foreground/10 text-foreground",
              )}
            >
              {p.name}
            </button>
          ))}
        </div>
        {status && <span>{uptimeLine(status)}</span>}
      </div>
    </Section>
  );
}
