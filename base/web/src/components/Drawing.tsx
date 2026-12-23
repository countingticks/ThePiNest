import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

/** What the drawing says. The title next to it always says the same in words. */
export type Scene = {
  /** "one" is dark: something is down. */
  lights?: "on" | "one" | "off";
  smoke?: boolean;
  /** Pulled out: nobody answers. */
  unplugged?: boolean;
  /** The light on the Pi. "again" is an arrow: it's restarting. */
  led?: "ok" | "bad" | "off" | "again";
  sun?: "sun" | "hot" | "none";
  /** Updating. */
  ladder?: boolean;
  /** Signing in. */
  lock?: boolean;
  /** No such page. */
  sign?: boolean;
  /** The homes next door: one for each app, a box on wheels for one that moves, or an empty plot for the next. */
  street?: { apps: number; moving?: boolean; plot?: boolean };
};

export const LOST: Scene = { lights: "off", unplugged: true, led: "off", sun: "none" };

const GROUND = 299;
const HOMES = ["#bcd1ca", "#f3dfa8", "#e3a48b", "#c3cca4"];
const LED = { ok: "#788c5d", bad: "#c2401f", off: "none", again: "var(--lit)" };

/**
 * The first two apps get a house each, and from the third on they share a block of flats: one lit window for each app, and it gets
 * a floor higher when it's full, up to four. So the street never gets wider.
 */
function AppHome({ index, flats = 4, dark }: { index: number; flats?: number; dark?: boolean }) {
  const window = dark ? "var(--unlit)" : "#faf9f5";
  if (index === 0) {
    return (
      <g stroke="#141413">
        <path d="M-30 0V-44L0-70 30-44V0Z" fill={HOMES[0]} />
        <path d="M-38-38 0-72 38-38" />
        <path d="M-8 0v-22H8V0" fill="var(--door)" />
        <path d="M-6-46H6v12H-6z" fill={window} />
      </g>
    );
  }
  if (index === 1) {
    return (
      <g stroke="#141413">
        <path d="M-30 0V-52H30V0Z" fill={HOMES[1]} />
        <path d="M-36-52H36l-5-13H-31Z" fill="var(--door)" />
        <path d="M-20 0v-28H-4V0" fill="var(--wall)" />
        <path d="M5-36H21v16H5z" fill={window} />
      </g>
    );
  }
  const floors = Math.max(2, Math.min(4, Math.ceil(flats / 2)));
  const top = 36 + floors * 22;
  return (
    <g stroke="#141413">
      <path d={`M-24 0V-${top}H24V0Z`} fill={HOMES[2]} />
      <path d={`M-30-${top}H30`} />
      <path d="M-8 0v-20H8V0" fill="var(--door)" />
      {Array.from({ length: floors * 2 }, (_, i) => (
        <path
          key={i}
          d={`M${i % 2 ? 3 : -14}-${46 + (i >> 1) * 22}h11v11h-11z`}
          fill={dark ? "var(--unlit)" : i < flats ? "#fbe9b4" : "none"}
        />
      ))}
    </g>
  );
}

/** Drawn from the middle outwards on both sides, so the left and the right are the same. */
const Plot = () => (
  <>
    <path d="M0-70-30-44M0-70 30-44" strokeDasharray="5.4 6.03" />
    <path d="M-30-44V0M30-44V0" strokeDasharray="5.4 7.47" />
    <path d="M0-34v18M-9-25H9" />
  </>
);

/** In front of an app's name: the home it lives in, or an empty plot when it isn't installed. */
export function Mark({ index }: { index?: number }) {
  return (
    <svg aria-hidden="true" width="36" height="36" viewBox="-42 -84 84 86" className="block shrink-0 max-[350px]:hidden">
      <g fill="none" stroke="var(--muted-foreground)" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round">
        {index === undefined ? <Plot /> : <AppHome index={index} />}
      </g>
    </svg>
  );
}

function House({ lights, smoke, unplugged, led, ladder, lock, sign, street }: Scene & Required<Pick<Scene, "lights" | "led">>) {
  return (
    <>
      {/* Its lower end is the line of the roof. */}
      <path d="M340 59.2V32h14v38.9Z" fill="var(--wall)" />
      <path d="M262 129V78l48-40 48 40v51Z" fill="var(--wall)" />
      <path d="M248 86l62-52 62 52" />
      <path d="M298 129v-31h23v31" fill="var(--door)" />
      <path d="M316.5 114v1" />
      <path d="M333 92h13v13h-13z" fill={lights === "on" ? "var(--lit)" : "var(--unlit)"} />
      <path d="M274 92h13v13h-13z" fill={lights === "off" ? "var(--unlit)" : "var(--lit)"} />
      {smoke && <path d="M347 24c-5-6 6-9 1-16" />}
      {lock && (
        <g data-part="lock">
          <path d="M305 113v-3.5a4.5 4.5 0 0 1 9 0v3.5" />
          <path d="M302.5 113h14v10h-14z" fill="var(--lit)" />
          <path d="M309.5 117v2" />
        </g>
      )}
      {ladder && <path data-part="ladder" d="M232 129l27-62M242 129l27-62M236 120h10M240 110h10M245 99h10M249 89h10M254 78h10" />}
      <g data-part="tree" className={street && "phone:hidden"}>
        <path d="M212 52c17 0 21 16 18 28-3 11-10 14-18 14s-15-3-18-14c-3-12 1-28 18-28Z" fill="var(--leaf)" />
        <path d="M212 129V78M212 104l9-9" />
      </g>
      {!street && !sign && (
        <g data-part="pi">
          <path
            d={
              unplugged
                ? "M358 118c14 0 10 9 22 9h4M424 114c-8 0-8 13-16 13h-3"
                : "M358 118c20 0 18 10 36 10s14-14 30-14"
            }
          />
          {unplugged && (
            <g fill="var(--wall)">
              <path d="M384 123h7v8h-7zM391 125h4M391 129h4" />
              <path d="M398 122h7v9h-7z" />
            </g>
          )}
          <path d="M424 105h62v18h-62zM431 123v6M479 123v6" fill={led === "off" ? "var(--unlit)" : "var(--case)"} />
          <path d="M434 114h12M454 114h6" />
          <circle cx="475" cy="114" r="3.2" fill={LED[led]} />
          {led === "again" && <path d="M454.7 95.2A8 8 0 1 1 453.5 88.3M454.6 83.3v5.2h-5.2" />}
        </g>
      )}
    </>
  );
}

/** Where the middle of the house is. */
function houseAt({ street }: Scene, middle?: boolean) {
  const homes = Math.min(street?.apps ?? 0, 3), last = street?.moving || street?.plot;
  if (middle) return homes || last ? Math.round(700 - (92 * (homes + (last ? 1 : 0)) - 86) / 2) : 607;
  if (street) return street.apps > 2 && last ? 758 : 780;
  return 860;
}

/** Where something that's drawn next to the house is, in the whole drawing. */
const beside = (at: number) => (inHouse: number) => Math.round(at + (inHouse - 310) * 1.5);

const classes = (scene: Scene, middle?: boolean) => cn("drawing block max-w-none", scene.street && "street", middle && "middle");

/** The sun and the moon, on opposite sides of a wheel that turns when the theme changes, see sky.ts. Both rest in the sky where they belong. */
export function Heaven({ scene, middle }: { scene: Scene; middle?: boolean }) {
  const { sun = "sun", street } = scene;
  const at = houseAt(scene, middle), x = beside(at);
  // Both have the same place. Over the street it's higher and further right, so they wander when the page changes.
  const [moonX, moonY] = street ? [at + 260, 78] : [x(452), 106];
  const [sunX, sunY] = sun === "hot" ? [x(446), 98] : [moonX, moonY];
  return (
    <div aria-hidden="true" data-sun={`${sunX} ${sunY}`} data-moon={`${moonX} ${moonY}`} className={cn(classes(scene, middle), "heaven", sun === "none" && "invisible")}>
      <div className="wheel" style={{ left: sunX, top: `calc(${sunY}px + var(--wheel))` }}>
        <svg width="140" height="140" viewBox="-70 -70 140 140" className="absolute -left-[70px] max-w-none" style={{ top: "calc(-70px - var(--wheel))" }}>
          <circle r={sun === "hot" ? 38 : 25} fill={sun === "hot" ? "#c9502f" : "#d97757"} />
          {sun === "hot" && (
            <g stroke="#c9502f" strokeWidth="4" strokeLinecap="round">
              {[0, 45, 90, 135, 180, 225, 270, 315].map((angle) => (
                <path key={angle} d="M0-52v-14" transform={`rotate(${angle})`} />
              ))}
            </g>
          )}
        </svg>
        <svg
          width="80"
          height="80"
          viewBox="-34 -47 80 80"
          className="absolute max-w-none rotate-180"
          style={{ left: sunX - moonX - 40, top: `calc(var(--wheel) + ${sunY - moonY - 40}px)` }}
        >
          <path d="M14-32a26 26 0 1 0 14 38 21 21 0 0 1-14-38Z" fill="var(--lit)" />
        </svg>
      </div>
    </div>
  );
}

/** The house on the ground line, with everything around it. `middle` is for pages with one card, which is right under it. */
export function Drawing({ scene, middle }: { scene: Scene; middle?: boolean }) {
  const { lights = "on", led = "ok", street, sign } = scene;
  const smoke = scene.smoke ?? lights !== "off";
  const apps = street?.apps ?? 0;
  const homes = Math.min(apps, 3);
  const last = street?.moving || street?.plot;
  const at = houseAt(scene, middle);
  const x = beside(at);
  const next = at + 150 + homes * 92;

  return (
    <svg
      aria-hidden="true"
      width="1400"
      height="300"
      viewBox="0 0 1400 300"
      data-at={at}
      className={classes(scene, middle)}
    >
      <g fill="none" stroke="var(--outline)" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round">
        <g strokeWidth="1.75" transform={`translate(${at - 465} 105.5) scale(1.5)`}>
          <House {...scene} lights={lights} led={led} smoke={smoke} />
        </g>
        {Array.from({ length: homes }, (_, i) => (
          <g key={i} data-part={`home-${i}`} transform={`translate(${at + 150 + i * 92} ${GROUND})`}>
            <AppHome index={i} flats={apps - 2} dark={lights === "off"} />
          </g>
        ))}
        {last && (
          <g data-part="next" transform={`translate(${next} ${GROUND})`}>
            {street?.moving ? (
              <>
                <path d="M-22-6H22V-44H-22Z" fill={HOMES[homes]} />
                <path d="M-22-32H22M0-44v12" />
                <circle cx="-13" cy="-3" r="4" fill="var(--wall)" />
                <circle cx="13" cy="-3" r="4" fill="var(--wall)" />
              </>
            ) : (
              <Plot />
            )}
          </g>
        )}
        {sign && (
          <g data-part="sign" transform={`translate(${x(410)} ${GROUND})`}>
            <path d="M0 0V-96" />
            <path d="M-6-90H42l11 10-11 10H-6Z" fill="var(--lit)" />
            <path d="M6-60H-38l-11 10 11 10H6Z" fill="var(--wall)" />
          </g>
        )}
        {!street && (
          <g data-part="right-tree" transform={`translate(${at + 335} ${GROUND})`} className="phone:hidden">
            <path d="M0-100c21 0 27 21 22 38-3 13-12 18-22 18s-19-5-22-18c-5-17 1-38 22-38Z" fill="var(--leaf)" />
            <path d="M0 0V-64M0-28l-9.5-9.5" />
          </g>
        )}
      </g>
    </svg>
  );
}

const Wide = ({ viewBox, className, children }: { viewBox: string; className: string; children: ReactNode }) => (
  <svg aria-hidden="true" viewBox={viewBox} preserveAspectRatio="none" className={cn("absolute left-0 block w-full", className)}>
    {children}
  </svg>
);

export const FarHill = () => (
  <Wide viewBox="0 0 1000 100" className="far-hill bottom-full h-[170px]">
    <path d="M0 100V62C140 30 260 34 420 66S760 6 1000 40V100Z" fill="var(--hill-far)" />
  </Wide>
);

export const NearHill = () => (
  <Wide viewBox="0 0 1000 100" className="z-3 bottom-full h-[170px]">
    <path d="M0 100V86C180 60 330 70 520 88S820 34 1000 66V100Z" fill="var(--hill-near)" />
  </Wide>
);

/** The way from the landscape down into the dark, one layer after the other. */
export const Soil = () => (
  <Wide viewBox="0 0 1000 150" className="top-0 h-[150px]">
    <path d="M0 0H1000V128C860 156 760 118 610 134S330 154 200 132 60 124 0 140Z" fill="var(--soil-4)" />
    <path d="M0 0H1000V98C900 82 800 112 660 96S400 84 270 104 90 86 0 102Z" fill="var(--soil-3)" />
    <path d="M0 0H1000V54C880 74 780 48 640 60S360 74 220 54 70 66 0 50Z" fill="var(--soil-2)" />
    <path d="M0 0H1000V22C920 12 820 30 700 20S420 14 300 26 110 12 0 24Z" fill="var(--soil-1)" />
  </Wide>
);

/** A deeper layer of the same earth. It holds one topic, and its wavy edge is where the next one begins. */
export function Layer({ children }: { children: ReactNode }) {
  return (
    <div className="relative pb-[104px] phone:pb-[84px]">
      <div data-deep aria-hidden="true" className="absolute inset-x-0 top-0 bottom-10 -z-10 bg-deep">
        <Soil />
        <Wide viewBox="0 0 1000 40" className="top-[calc(100%-1px)] h-10">
          <path d="M0 0H1000V12C880 44 760 2 610 20S350 46 210 18 70 8 0 26Z" fill="var(--deep)" />
        </Wide>
      </div>
      {children}
    </div>
  );
}
