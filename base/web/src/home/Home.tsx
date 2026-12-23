import { get, isFromBefore, poll } from "@/api";
import { AccountProvider, heard, session as known } from "@/components/account";
import { LOST, type Scene } from "@/components/Drawing";
import { LINK, Overview } from "@/components/Landscape";
import { clock } from "@/dashboard/format";
import { Services } from "@/home/Services";
import type { ServicesResponse } from "@/home/types";
import { usePoll } from "@/home/usePoll";
import { DASHBOARD, Link, useTitle } from "@/nav";

const REFRESH_MS = 10_000;
const getSession = async () => {
  const answer = await poll<{ signedIn: boolean }>("/api/dashboard/session");
  heard(answer.signedIn);
  return answer;
};
const getServices = () => get<ServicesResponse>("/api/services");

const list = new Intl.ListFormat("en-GB");

export function Home() {
  useTitle("Home");
  const session = usePoll("session", getSession, REFRESH_MS, (kept) => ({ signedIn: known.signedIn ?? kept.signedIn }));
  const { data, at, error } = usePoll("services", getServices, REFRESH_MS);
  // Without the dashboard, Caddy knows nothing about sessions and the apps page isn't there either.
  const alone = isFromBefore(session.error);
  const services = data?.services;
  const down = services?.filter((s) => s.status === "down") ?? [];

  const under = () => {
    if (error) return "The Pi isn’t answering right now.";
    if (!services) return "\u00a0";
    if (!services.length) return "The Pi is ready.";
    if (!down.length) return "Everything is running.";
    const names = list.format(down.map((s) => s.name));
    return (
      <>
        {down.length > 1 ? `${names} aren’t answering.` : `${names} isn’t answering.${services.length > 1 ? " Everything else is running." : ""}`}{" "}
        {!alone && (
          <Link href={DASHBOARD} className={LINK}>
            See the dashboard
          </Link>
        )}
      </>
    );
  };
  const scene: Scene = error ? LOST : down.length ? { lights: "one", led: "bad", smoke: down.length === 1 } : {};

  return (
    <AccountProvider
      value={{ signedIn: session.data && !error ? session.data.signedIn : null, onSignedOut: () => session.setData({ signedIn: false }), alone }}
    >
      <Overview title="Welcome home" big under={under()} scene={scene} nobody={!!error} loading={!services && !error}>
        <Services services={services} failed={!!error} lastSeen={at ? clock(at / 1000) : null} />
      </Overview>
    </AccountProvider>
  );
}
