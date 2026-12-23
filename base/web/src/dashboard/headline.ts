import type { Alert, Offline, Readings, Service, Status } from "@/dashboard/types";

export type Headline = { title: string; under?: string };
type Problem = Headline & { also: string };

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
            under: `It happened since the last restart. ${SUPPLY}`,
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
            under: "It happened since the last restart, usually from heat or weak power.",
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
      return { title: "The Pi’s Wi-Fi is weak", under: "Pages and ad blocking may be slow to answer.", also: "The Pi’s Wi-Fi is also weak." };
  }
}

/** The one sentence at the top: the worst thing, with everything else in the line under it. */
export function headline(status: Status | null, offline: Offline): Headline | null {
  if (offline) return OFFLINE[offline];
  if (!status) return null;
  if (status.update?.state === "running") {
    return { title: "Updating ThePiNest", under: "Websites and these pages may not load for a moment." };
  }

  const problems: Problem[] = status.services.filter(isBroken).map((s) =>
    s.state === "unanswering"
      ? {
          title: `${capital(s.the)} isn’t answering`,
          under: s.gaveUp ? "Restarting it automatically didn’t help." : undefined,
          also: `${capital(s.the)} also isn’t answering.`,
        }
      : { title: `${capital(s.the)} is down`, also: `${capital(s.the)} is also down.` },
  );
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
  if (!worst) return { title: "Everything is running" };
  return { title: worst.title, under: rest.length ? also(rest) : worst.under };
}
