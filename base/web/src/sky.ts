// Light and dark are day and night. The sun and the moon sit opposite each other on a wheel whose hub is under the ground, and it only ever turns forwards:
// 0 degrees is noon, 180 midnight. The colours follow the angle and not the clock, through two numbers that index.css mixes all colours with.
import { cancel, play, still } from "@/motion";

const HALF_TURN_MS = 1150;
const root = document.documentElement;

type Spin = { animation: Animation; path: (t: number) => { at: number; speed: number }; ms: number; goal: number };
let spin: Spin | null = null;

const smooth = (x: number) => {
  const t = Math.min(1, Math.max(0, x));
  return t * t * (3 - 2 * t);
};
const bell = (x: number, middle: number) => Math.exp(-(((x - middle) / 26) ** 2));

/** How far the night is, and how much warm light there is while the sun is low. */
function light(degrees: number) {
  const angle = degrees % 360, evening = angle < 180;
  const far = smooth(((angle % 180) - 30) / 105);
  return { "--night": (evening ? far : 1 - far).toFixed(4), "--glow": Math.min(1, bell(angle, 66) + 0.85 * bell(angle, 294)).toFixed(4) };
}

/** From one angle and speed to standing still at another, without a jump in either. t goes from 0 to 1. */
const travel = (from: number, v: number, to: number) => (t: number) => {
  const d = to - from, c3 = 10 * d - 6 * v, c4 = -15 * d + 8 * v, c5 = 6 * d - 3 * v;
  return { at: from + v * t + c3 * t ** 3 + c4 * t ** 4 + c5 * t ** 5, speed: v + 3 * c3 * t ** 2 + 4 * c4 * t ** 3 + 5 * c5 * t ** 4 };
};

/** Call it right before the theme changes. Pressed again on the way, the goal moves on and the speed stays. */
export function turnSky(wasDark: boolean) {
  const wheel = document.querySelector(".wheel");
  let at = wasDark ? 180 : 0, goal = at + 180, speed = 0;
  if (spin) {
    const now = spin.path(Math.min(1, Number(spin.animation.currentTime ?? 0) / spin.ms));
    at = now.at;
    speed = now.speed / spin.ms;
    goal = spin.goal + 180;
    // Never more than about one turn.
    while (goal - at > 400) goal -= 360;
    if (goal - at < 60) goal += 360;
  }
  spin = null;
  cancel(root, "turn");
  cancel(wheel, "turn");
  if (!wheel || still()) return;

  const way = goal - at, ms = HALF_TURN_MS * Math.min(1.5, Math.max(0.75, Math.sqrt(way / 180)));
  // It answers at once, instead of starting slowly.
  const path = travel(at, (speed || (0.75 * way) / ms) * ms, goal);
  const count = Math.ceil(way / 5);
  const steps = Array.from({ length: count + 1 }, (_, i) => path(i / count).at);
  const animation = play(wheel, "turn", steps.map((angle) => ({ transform: `rotate(${angle.toFixed(2)}deg)` })), { duration: ms });
  play(root, "turn", steps.map((angle) => light(angle) as Keyframe), { duration: ms });
  const mine = (spin = { animation, path, ms, goal });
  animation.finished.then(() => spin === mine && (spin = null), () => {});
}

/** It changed somewhere else, so there's nothing to see. */
export function stopSky() {
  spin = null;
  cancel(root, "turn");
  cancel(document.querySelector(".wheel"), "turn");
}
