import { LOST, type Scene } from "@/components/Drawing";
import { clock, date, isToday } from "@/dashboard/format";
import type { Alert, Offline, Readings, Service, Status } from "@/dashboard/types";

/** `link` is what the line under the title ends with. */
export type Headline = { title: string; under?: string; link?: "sign-in" | "update" };
/** `also` is for when something else is worse. `advice` says that the line under it stays when there’s more, because it’s how to solve it. */
type Problem = Headline & { also: string; advice?: boolean };

const capital = (text: string) => text[0].toUpperCase() + text.slice(1);

export const isBroken = (s: Service) => s.state === "stopped" || s.state === "failed" || s.state === "unanswering";

const OFFLINE: Record<NonNullable<Offline>, Headline> = {
  pi: { title: "The Pi is restarting", under: "This takes a minute or two. The page reconnects by itself." },
  dashboard: { title: "The dashboard is restarting", under: "The page reconnects by itself in a few seconds." },
  web: { title: "The web server is restarting", under: "The page reconnects by itself in a few seconds." },
  update: { title: "Updating ThePiNest", under: "The page reconnects by itself." },
  lost: { title: "Connection lost", under: "The Pi or its web server isn’t answering. The page reconnects by itself." },
};

const SUPPLY = "Its power supply may be weak or loose.";

/** For each warning: the headline, the line under it, and the sentence for when something else is worse. */
function describe(alert: Alert, readings: Readings): Problem {
  const now = alert.level === "problem";
  const temp = `${Math.round(alert.value ?? readings.temp ?? 0)} °C`;
  switch (alert.id) {
    case "internet":
      return {
        title: "The Pi can’t reach the internet",
        under: "If other devices can’t either, restart the router.",
        also: "The Pi also can’t reach the internet.",
        advice: true,
      };
    case "encryptedDns":
      return {
        title: "Websites may not open",
        under: "The internet provider or the router blocks encrypted DNS. To go on without it, run “sudo pinest setup” on the Pi.",
        also: "Websites may also not open, because encrypted DNS is blocked.",
        advice: true,
      };
    case "lookups":
      return {
        title: "Websites may not open",
        under: "The Pi gets no answers when it looks up their addresses. To find out why, run “pinest doctor” on the Pi.",
        also: "Websites may also not open, because the Pi can’t look up their addresses.",
        advice: true,
      };
    case "temp":
      return {
        title: "The Pi is running hot",
        under: now ? `It’s at ${temp}, and is slowing itself down.` : `It’s at ${temp}, and slows itself down at 80 °C.`,
        also: `The Pi is also running hot, at ${temp}.`,
      };
    case "lowVoltage":
      return now
        ? { title: "The Pi isn’t getting enough power", under: SUPPLY, also: "The Pi also isn’t getting enough power." }
        : {
            title: "The Pi was short on power",
            under: "Since the last restart. Its supply may be weak or loose.",
            also: "The Pi was also short on power since the last restart.",
          };
    case "slowed":
      return now
        ? {
            title: "The Pi is slowing itself down",
            under: "Usually from heat or weak power.",
            also: "The Pi is also slowing itself down.",
          }
        : {
            title: "The Pi slowed itself down",
            under: "Since the last restart, usually from heat or weak power.",
            also: "The Pi also slowed itself down since the last restart.",
          };
    case "memory":
      return { title: "The Pi is low on memory", under: `${alert.value}% is in use.`, also: `Memory is also ${alert.value}% used.` };
    case "disk":
      return { title: "The disk is filling up", under: `It’s ${alert.value}% full.`, also: `The disk is also ${alert.value}% full.` };
    case "cpu":
      return {
        title: "The Pi is working hard",
        under: `The CPU has been above 90% for ${alert.value} minutes.`,
        also: `The CPU has also been above 90% for ${alert.value} minutes.`,
      };
    case "fan":
      return { title: "The fan has stopped", under: "The Pi may run hot until it turns again.", also: "The fan has also stopped." };
    case "wifi":
      return { title: "The Pi’s Wi-Fi is weak", under: "Pages and ad blocking may be slow.", also: "The Pi’s Wi-Fi is also weak." };
  }
}

/** "at 14:26", or with the day when that wasn't today. */
export const when = (at: number) => (isToday(at) ? `at ${clock(at)}` : `on ${date(at)} at ${clock(at)}`);

function brokenService(s: Service, signedIn: boolean): Problem {
  const name = capital(s.the);
  const link = signedIn ? undefined : ("sign-in" as const);
  if (s.state === "unanswering") {
    return {
      title: `${name} isn’t answering`,
      under: s.gaveUp ? "It was restarted 3 times, and that didn’t help." : signedIn ? "The rest is running." : undefined,
      link,
      also: `${name} also isn’t answering.`,
    };
  }
  const stopped = s.since && !s.restartFailed ? `It stopped ${when(s.since)}.` : "";
  return { title: `${name} is down`, under: `${stopped}${signedIn ? " The rest is running." : ""}`.trim(), link, also: `${name} is also down.` };
}

/** The one sentence at the top: the worst thing, with everything else in the line under it. */
export function headline(status: Status | null, offline: Offline): Headline | null {
  if (offline === "lost" && status) {
    return {
      ...OFFLINE.lost,
      under: `The Pi or its web server isn’t answering. This is how it was at ${clock(status.time)}, and the page reconnects by itself.`,
    };
  }
  if (offline) return OFFLINE[offline];
  if (!status) return null;
  if (status.update?.state === "running") {
    return { title: "Updating ThePiNest", under: "Websites and these pages may not load for a moment.", link: status.signedIn ? "update" : undefined };
  }

  const problems = status.services.filter(isBroken).map((s) => brokenService(s, status.signedIn));
  const down = problems.length > 0;
  // Heat already explains a slowdown.
  const hot = status.alerts.some((a) => a.id === "temp");
  for (const alert of status.alerts) {
    if (status.readings && !(alert.id === "slowed" && hot)) problems.push(describe(alert, status.readings));
  }

  const also = (list: Problem[]) => list.map((p) => p.also).join(" ");
  const busy = status.services.find((s) => s.state === "restarting" || s.state === "starting");
  if (busy && !down) {
    return { title: `${busy.state === "restarting" ? "Restarting" : "Starting"} ${busy.the}`, under: also(problems) };
  }
  const [worst, ...rest] = problems;
  if (!worst) {
    const { paused, pausedUntil } = status.pihole;
    return { title: "Everything is running", under: paused ? `Ad blocking is paused${pausedUntil ? " for a few minutes" : ""}.` : undefined };
  }
  return rest.length ? { title: worst.title, under: worst.advice ? `${worst.under} ${also(rest)}` : also(rest) } : { title: worst.title, under: worst.under, link: worst.link };
}

/** The same in the drawing. */
export function sceneOf(status: Status | null, offline: Offline): Scene {
  if (offline === "lost") return LOST;
  if (offline === "update") return { ladder: true, lights: "off", led: "again", sun: "none" };
  if (offline) return { lights: "off", led: "again", sun: "none" };
  if (!status) return {};
  if (status.update?.state === "running") return { ladder: true, led: "again" };
  const down = status.services.filter(isBroken).length;
  const weak = status.alerts.some((a) => a.id === "lowVoltage" && a.level === "problem");
  // Hot, or short on power a while ago, is a warning. Everything else needs a look.
  const wrong = status.alerts.some((a) => a.level === "problem" || !["temp", "lowVoltage", "slowed"].includes(a.id));
  const busy = status.services.some((s) => s.state === "restarting" || s.state === "starting");
  return {
    lights: down || weak ? "one" : "on",
    smoke: down < 2 && !weak,
    led: down || wrong ? "bad" : busy ? "again" : "ok",
    sun: status.alerts.some((a) => a.id === "temp") ? "hot" : "sun",
  };
}
