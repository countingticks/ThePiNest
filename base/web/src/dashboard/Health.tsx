import { useEffect, useLayoutEffect, useRef, useState, type PointerEvent } from "react";
import { get } from "@/api";
import { Chosen, Fade, useFade } from "@/components/Moves";
import { Skeleton } from "@/components/ui/skeleton";
import { clock, date, duration, gb, wholeGb } from "@/dashboard/format";
import { Topic } from "@/dashboard/Topic";
import { recall, remember } from "@/kept";
import { cn } from "@/lib/utils";
import { still } from "@/motion";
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

/** The last answer for each period, for when it's chosen or the page is opened again. */
const kept = new Map<Range, History>();
for (const { id } of PERIODS) {
  const recalled = recall<History>(`history-${id}`);
  if (recalled) kept.set(id, recalled.data);
}

/** The chosen period, fetched again every minute and after a reconnect. Until the first answer it's still the one before. */
function useHistory(range: Range, connected: boolean) {
  const [history, setHistory] = useState<History | null>(null);
  useEffect(() => {
    if (!connected) return;
    let alive = true;
    const load = () =>
      get<History>(`/api/dashboard/history?range=${range}`).then(
        (h) => {
          kept.set(h.range, h);
          remember(`history-${h.range}`, h);
          if (alive) setHistory(h);
        },
        () => {}, // keep the last graph; the status says when the connection is lost
      );
    load();
    const timer = window.setInterval(load, 60_000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [range, connected]);
  return kept.get(range) ?? history;
}

/** x and y are percentages of the graph. */
type Dot = { t: number; v: number; x: number; y: number };
type Spot = Pick<Dot, "x" | "y">;

const MORPH_MS = 420;
const outline = (line: Spot[]) => "M" + line.map((d) => `${(d.x * 10).toFixed(1)} ${d.y.toFixed(2)}`).join("L") + (line.length === 1 ? "h0" : "");
const draw = (lines: Spot[][]) => lines.map(outline).join("");
const fill = (lines: Spot[][]) =>
  lines.filter((line) => line.length > 1).map((line) => `${outline(line)}L${(line.at(-1)!.x * 10).toFixed(1)} 100L${(line[0].x * 10).toFixed(1)} 100Z`).join("");

/** How far each point is along its line, from 0 to 1. */
const along = (line: Spot[]) => {
  const start = line[0].x, way = line.at(-1)!.x - start;
  return line.map((d) => (way ? (d.x - start) / way : 0));
};

/** The same line with points at other places, which have to be in order. */
function pointsAt(line: Spot[], places: number[]): Spot[] {
  const own = along(line);
  let i = 0;
  return places.map((place) => {
    while (i < line.length - 2 && own[i + 1] < place) i++;
    const a = line[i], b = line[Math.min(i + 1, line.length - 1)], way = (own[i + 1] ?? own[i]) - own[i];
    const part = way ? Math.min(1, Math.max(0, (place - own[i]) / way)) : 0;
    return { x: a.x + (b.x - a.x) * part, y: a.y + (b.y - a.y) * part };
  });
}

/** Cuts the widest line until there are as many as `others`, where those have a gap if possible. It looks the same as before. */
function cutLike(lines: Spot[][], others: Spot[][]): Spot[][] {
  const pieces = [...lines], wide = (line: Spot[]) => line.at(-1)!.x - line[0].x;
  const gaps = others.slice(1).map((line, i) => (others[i].at(-1)!.x + line[0].x) / 2);
  while (pieces.length < others.length) {
    const i = pieces.reduce((most, line, n) => (wide(line) > wide(pieces[most]) ? n : most), 0), line = pieces[i];
    const way = wide(line), middle = line[0].x + way / 2;
    const gap = gaps.filter((x) => x > line[0].x && x < line.at(-1)!.x).sort((a, b) => Math.abs(a - middle) - Math.abs(b - middle))[0] ?? middle;
    const at = way ? (gap - line[0].x) / way : 0, own = along(line), [cut] = pointsAt(line, [at]);
    pieces.splice(i, 1, [...line.filter((_, n) => own[n] < at), cut], [cut, ...line.filter((_, n) => own[n] > at)]);
  }
  return pieces;
}

/** Draws the lines. When `what` changes they bend from the old ones into the new ones, from wherever they are right then. */
function useLines(lines: Spot[][], what: string) {
  const line = useRef<SVGPathElement>(null), area = useRef<SVGPathElement>(null);
  const shown = useRef<{ what: string; lines: Spot[][]; moving: boolean } | null>(null);
  const [changes, setChanges] = useState(0);
  const end = draw(lines);
  useLayoutEffect(() => {
    let frame = 0;
    const put = (now: Spot[][], moving: boolean) => {
      shown.current = { what, lines: now, moving };
      line.current!.setAttribute("d", draw(now));
      area.current!.setAttribute("d", fill(now));
    };
    const was = shown.current;
    if (!was || still() || (was.what === what && !was.moving)) return put(lines, false);
    // Without a line before, there's nothing to bend. Then the new one fades in.
    if (!was.lines.length || !lines.length) {
      put(lines, false);
      return setChanges((n) => n + 1);
    }
    // Points of both, so that neither loses a corner.
    // One with more gaps than the other is cut there first.
    const before = cutLike(was.lines, lines), after = cutLike(lines, before);
    const pairs = after.map((to, i) => {
      const from = before[i], places = [...new Set([...along(from), ...along(to)])].sort((a, b) => a - b);
      return [pointsAt(from, places), pointsAt(to, places)];
    });
    const start = performance.now();
    const step = () => {
      const t = Math.min(1, (performance.now() - start) / MORPH_MS), part = 1 - (1 - t) ** 3;
      if (t === 1) return put(lines, false);
      put(pairs.map(([from, to]) => from.map((a, i) => ({ x: a.x + (to[i].x - a.x) * part, y: a.y + (to[i].y - a.y) * part }))), true);
      frame = requestAnimationFrame(step);
    };
    step();
    return () => cancelAnimationFrame(frame);
  }, [end, what]);
  return { line, area, changes };
}

function Graph({ metric, period, waiting, status, readings, history }: {
  metric: Metric;
  period: Period;
  /** Another period was chosen, and its numbers are on the way. */
  waiting: boolean;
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

  const { line, area, changes } = useLines(lines, `${metric.id} ${history?.range} ${history?.now}`);
  const svg = useRef<SVGSVGElement>(null);
  useFade(svg, changes);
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
        aria-busy={waiting}
        className={cn("relative mr-12.5 h-58 touch-pan-y transition-opacity phone:h-44", waiting && "opacity-45 delay-300")}
        onPointerMove={point}
        onPointerDown={point}
        onPointerLeave={leave}
        onPointerCancel={leave}
      >
        {[high, (low + high) / 2, low].map((v, i) => (
          <div key={i} className="absolute inset-x-0 border-t border-foreground/12" style={{ top: `${i * 50}%` }}>
            <Fade value={metric.id} className="absolute left-[calc(100%+10px)] -translate-y-1/2 text-[13px] leading-[18px] whitespace-nowrap text-muted-foreground tabular-nums">
              {metric.tick(v)}
            </Fade>
          </div>
        ))}
        <svg
          ref={svg}
          role="img"
          aria-label={`${metric.name} over the last ${period.name}, now ${metric.reading(readings).join(" ")}`}
          viewBox="0 0 1000 100"
          preserveAspectRatio="none"
          className="absolute inset-0 size-full overflow-visible"
        >
          <path ref={area} fill="var(--graph)" fillOpacity="0.12" />
          <path
            ref={line}
            fill="none"
            stroke="var(--graph)"
            strokeWidth="2.25"
            strokeLinejoin="round"
            strokeLinecap="round"
            vectorEffect="non-scaling-stroke"
          />
        </svg>
        {over && (
          <Fade as="div" appear value={metric.id} className="pointer-events-none absolute inset-x-0" style={{ top: `${height(metric.limit(limit, readings))}%` }}>
            <svg aria-hidden="true" width="100%" height="2" className="absolute -top-px">
              <line x1="0" y1="1" x2="100%" y2="1" stroke="var(--over)" strokeWidth="1.5" strokeDasharray="6 4" />
            </svg>
            <span className="absolute bottom-1.5 text-[13px] leading-[18px] text-over">
              Warning at {limit}
              {metric.limitUnit}
            </span>
          </Fade>
        )}
        {near && (
          <div className="pointer-events-none absolute inset-y-0 border-l border-foreground/40" style={{ left: `${near.x}%` }}>
            <span
              className="absolute -left-[5.5px] size-2.5 -translate-y-1/2 rounded-full bg-graph ring-2 ring-deep"
              style={{ top: `${near.y}%` }}
            />
            {/* Shifts with the position, so it never runs off the edge of a phone. */}
            <span
              className="absolute bottom-[calc(100%+6px)] text-sm leading-5 whitespace-nowrap tabular-nums"
              style={{ transform: `translateX(-${near.x}%)` }}
            >
              {period.id === "7d" && `${date(near.t)} `}
              {clock(near.t)}, {metric.tip(near.v)}
            </span>
          </div>
        )}
      </div>
      <Fade as="div" value={period.id} className="mt-2.5 mr-12.5 flex justify-between text-[13px] leading-[18px] text-muted-foreground tabular-nums">
        <span>{period.id === "7d" ? date(start) : `${period.id === "24h" ? "Yesterday " : ""}${clock(start)}`}</span>
        <span>{period.id === "7d" ? date(middle) : clock(middle)}</span>
        <span>Now</span>
      </Fade>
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
  // What's chosen stays after a refresh, too.
  const [{ metricId, range }, setChosen] = useState<{ metricId: MetricId; range: Range }>(() => recall<{ metricId: MetricId; range: Range }>("graph")?.data ?? { metricId: "temp", range: "1h" });
  const choose = (change: { metricId?: MetricId; range?: Range }) => {
    const next = { metricId, range, ...change };
    remember("graph", next);
    setChosen(next);
  };
  const history = useHistory(range, !!status && !offline);
  const metric = METRICS.find((m) => m.id === metricId)!;
  // The line and the times under it always belong together.
  const period = PERIODS.find((p) => p.id === (history?.range ?? range))!;
  const readings = status?.readings;

  return (
    <section data-below aria-label="Pi health" className="column pt-16">
      <Topic title="How the Pi is doing" drawing="pi">
        <div role="group" aria-label="Graph period" className="flex gap-1 phone:w-full phone:*:flex-1">
          {PERIODS.map((p) => (
            <button
              key={p.id}
              type="button"
              aria-pressed={p.id === range}
              onClick={() => choose({ range: p.id })}
              className="relative isolate min-h-11 rounded-full px-4 text-[15px] whitespace-nowrap transition-opacity hover:opacity-80"
            >
              {p.id === range && <Chosen group="period" className="rounded-full" />}
              {p.name}
            </button>
          ))}
        </div>
      </Topic>
      <div className="mt-5 grid grid-cols-[280px_minmax(0,1fr)] gap-10 phone:grid-cols-1 phone:gap-4.5">
        <div className="flex flex-col gap-1.5 phone:grid phone:grid-cols-2">
          {METRICS.map((m) => {
            const over = status?.alerts.some((a) => a.id === m.id);
            const [value, unit] = readings ? m.reading(readings) : ["", ""];
            return (
              <button
                key={m.id}
                type="button"
                aria-pressed={m.id === metricId}
                onClick={() => choose({ metricId: m.id })}
                className="relative isolate flex min-h-15 items-baseline justify-between gap-x-3 gap-y-1 rounded-xl px-4 py-3 text-left text-[15px] leading-[22px] transition-opacity hover:opacity-80 phone:flex-col phone:justify-start"
              >
                {m.id === metricId && <Chosen group="metric" className="rounded-xl" />}
                <span className="text-muted-foreground">{m.name}</span>
                {readings ? (
                  <span className={cn("whitespace-nowrap", over ? "text-over" : "text-muted-foreground")}>
                    <span className={cn("text-[27px] leading-[34px] font-medium tracking-[-0.01em]", !over && "text-foreground")}>{value}</span> {unit}
                  </span>
                ) : (
                  <Skeleton className="h-6.5 w-18" />
                )}
              </button>
            );
          })}
        </div>
        <div className="min-w-0 pt-2.5">
          {status && readings ? (
            <Graph metric={metric} period={period} waiting={period.id !== range} status={status} readings={readings} history={history} />
          ) : (
            <div className="h-65 phone:h-51" />
          )}
        </div>
      </div>
      <p data-row className="mt-4.5 ml-4 text-[15px] leading-[22px] text-muted-foreground phone:ml-0">{status ? uptimeLine(status) : "\u00a0"}</p>
    </section>
  );
}
