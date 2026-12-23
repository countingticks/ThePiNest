// How things move from one page to another. The landscape stays, see Landscape.tsx, and only what's different moves. Everything that counts for a keyboard or
// a screen reader is already done by then: the page that left is only a picture, and each movement starts where things are on the screen right now.
// Only made with what browsers have. With reduced motion, nothing here starts at all.

export const SMOOTH = "cubic-bezier(0.35, 0, 0.1, 1)";
const OUT = "cubic-bezier(0.2, 0.7, 0.2, 1)";
const PICTURE_MS = 170;

export const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

type What = "fade" | "glide" | "clip" | "go" | "come" | "turn";
const running = new WeakMap<Element, Partial<Record<What, Animation>>>();
const isRunning = (el: Element, what: What) => running.get(el)?.[what]?.playState === "running";
export const cancel = (el: Element | null, what: What) => el && running.get(el)?.[what]?.cancel();

/** One animation for each thing and purpose, so a new one takes over from the old one. */
export function play(el: Element, what: What, frames: Keyframe[] | PropertyIndexedKeyframes, options: KeyframeAnimationOptions) {
  cancel(el, what);
  const animation = el.animate(frames, { fill: "backwards", ...options });
  running.set(el, { ...running.get(el), [what]: animation });
  return animation;
}

// ---------- what's on the screen ----------

const one = <T extends Element = HTMLElement>(selector: string, from: ParentNode = document) => from.querySelector<T>(selector);
const all = (selector: string, from: ParentNode) => [...from.querySelectorAll<HTMLElement>(selector)];
const words = () => one(".words:not(.leaving)")!;
const view = () => one(".view:not(.leaving)")!;
const drawing = () => one<SVGElement>("svg.drawing:not(.leaving)")!;
const heaven = () => one(".heaven")!;
const parts = (svg: Element) => new Map([...svg.querySelectorAll<SVGElement>("[data-part]")].map((el) => [el.dataset.part!, el]));

/** What fades: the words in the sky, what's on the card, what's under it, and the dark layer behind that. */
const pieces = (sky: Element, page: Element) => ({
  words: [...sky.children] as HTMLElement[],
  rows: [...(one(".sheet", page)?.children ?? [])] as HTMLElement[],
  below: all("[data-below]", page),
  deep: all("[data-deep]", page),
});
const flat = (p: ReturnType<typeof pieces>) => [...p.words, ...p.rows, ...p.below, ...p.deep];

/** The visible part of a card: how far its sides are from the window's, and how high it is. */
type Edge = { left: number; right: number; height: number };
/** A point of the drawing on the screen, up or down from the ground line, and how big the drawing is there. */
type Spot = { x: number; y: number; size: number };

const width = () => document.documentElement.clientWidth;

function boxOf(card: Element): Edge {
  const r = card.getBoundingClientRect();
  return { left: r.left, right: width() - r.right, height: r.height };
}

function spotOf(el: Element, [x, y]: number[]): Spot {
  const r = el.getBoundingClientRect(), size = r.width / 1400;
  return { x: r.left + x * size, y: (y - 300) * size, size };
}
const houseIn = (svg: SVGElement) => spotOf(svg, [Number(svg.dataset.at), 300]);
const sunOrMoon = () => {
  const el = heaven();
  return spotOf(el, (document.documentElement.dataset.pinestTheme === "dark" ? el.dataset.moon! : el.dataset.sun!).split(" ").map(Number));
};

function edgeNow(): Edge | null {
  const edge = one(".edge")!;
  const clip = isRunning(edge, "clip") && getComputedStyle(edge).clipPath.match(/-?[\d.]+(?=px)/g);
  if (clip) {
    const [, right, bottom, left = right] = clip.map(Number);
    return { left, right, height: edge.offsetHeight - bottom };
  }
  const card = one(".sheet", view());
  return card && boxOf(card);
}

const look = () => ({
  edge: edgeNow(),
  ground: one(".ground")!.getBoundingClientRect().top + scrollY,
  house: houseIn(drawing()),
  body: sunOrMoon(),
  theme: one(".theme-button")!.getBoundingClientRect().left,
  width: width(),
});

// ---------- a page leaves ----------

/** What the page says about itself. `place` is which of the names in the menu it belongs to. */
export type PageInfo = { path: string; place: number; middle: boolean; nobody: boolean; loading: boolean };

/** A copy that nobody can press, hear or find. */
function picture<T extends Element>(el: T) {
  const copy = el.cloneNode(true) as T;
  for (const x of [copy, ...copy.querySelectorAll("*")]) for (const name of ["id", "aria-live", "role"]) x.removeAttribute(name);
  copy.classList.add("leaving");
  copy.setAttribute("aria-hidden", "true");
  copy.setAttribute("inert", "");
  return copy;
}

function photograph(page: PageInfo) {
  const sky = words(), rows = view(), now = look();
  const faded = flat(pieces(sky, rows)).map((el) => {
    const { opacity, translate } = getComputedStyle(el);
    return isRunning(el, "fade") ? { opacity, translate } : { opacity: 1, translate: "0px 0px" };
  });
  const skyCopy = picture(sky);
  skyCopy.style.cssText = `left:${sky.offsetLeft}px;top:${sky.offsetTop}px;width:${sky.offsetWidth}px;height:${sky.offsetHeight}px`;
  return { page, ...now, marker: one(".marker")?.getBoundingClientRect(), faded, words: skyCopy, view: picture(rows), drawing: picture(drawing()) };
}

let here: PageInfo | null = null;
let before: ReturnType<typeof photograph> | null = null;
let turn = 0;
/** How things were the last time something changed, for what changes without going to another page. */
let last: ReturnType<typeof look> | null = null;
let seen = new WeakSet<Element>();

/** Right before the address changes, while the old page is still there. */
export function leaving() {
  if (!before && here && !still()) before = photograph(here);
}

// ---------- the next one is there ----------

type Time = { duration: number; easing: string };

/** From one spot to another, for something that rests at `rest`. */
function glide(el: Element, rest: Spot, from: Spot, to: Spot, time: Time) {
  const origin = el.getBoundingClientRect().left + parseFloat(getComputedStyle(el).transformOrigin) * rest.size;
  const at = (s: Spot) => {
    const scale = s.size / rest.size;
    return { translate: `${s.x - origin - (rest.x - origin) * scale}px ${s.y - rest.y * scale}px`, scale: `${scale}` };
  };
  if (Math.abs(from.x - to.x) + Math.abs(from.y - to.y) > 0.5 || el.classList.contains("leaving")) play(el, "glide", [at(from), at(to)], time);
}

/** The card isn't scaled. Its white is one area as high as the taller one, and only the edge of what's visible of it moves. */
function moveEdge(a: Edge, b: Edge, views: Element[], time: Time) {
  const edge = one(".edge")!, earth = one(".earth")!, mine = ++turn;
  const clip = (r: Edge, own: Edge) =>
    `inset(0px ${r.right - own.right}px ${own.height - r.height}px ${r.left - own.left}px round 0 0 16px 16px)`;
  edge.style.height = `${Math.max(a.height, b.height)}px`;
  earth.classList.add("moving");
  const whole = { left: 0, right: 0, height: edge.offsetHeight };
  const done = () => mine === turn && earth.classList.remove("moving");
  play(edge, "clip", { clipPath: [clip(a, whole), clip(b, whole)] }, time).finished.then(done, () => {});
  for (const v of views) {
    const card = one(".sheet", v);
    if (card) play(card, "clip", { clipPath: [clip(a, boxOf(card)), clip(b, boxOf(card))] }, time);
  }
}

const comes = (els: Element[], from: string, duration: number, delay: number) => {
  for (const el of els) play(el, "fade", { opacity: [0, 1], translate: [from, "0px 0px"] }, { duration, delay, easing: OUT });
};

function removePictures() {
  for (const el of document.querySelectorAll(".leaving")) el.remove();
}

function move(old: NonNullable<typeof before>, page: PageInfo) {
  removePictures();
  const ground = one(".ground")!, svg = drawing(), sky = words(), rows = view();
  for (const el of [ground, svg, heaven(), one(".theme-button")]) cancel(el, "glide");
  cancel(one(".edge"), "clip");
  one(".earth")!.classList.remove("moving");
  const now = look();
  const walk = !old.page.middle && !page.middle, big = old.page.middle !== page.middle;
  const time = { duration: big ? 520 : 380, easing: SMOOTH };

  // The ground is one piece with everything on it.
  if (Math.abs(old.ground - now.ground) > 0.5) play(ground, "glide", { translate: [`0 ${old.ground - now.ground}px`, "0 0"] }, time);
  glide(svg, now.house, old.house, now.house, time);
  glide(heaven(), now.body, old.body, now.body, time);
  if (old.drawing.innerHTML !== svg.innerHTML) {
    // What isn't on this page fades out while it goes along, and what's new fades in.
    svg.after(old.drawing);
    glide(old.drawing, houseIn(old.drawing), old.house, now.house, time);
    play(old.drawing, "fade", { opacity: [1, 0] }, { duration: PICTURE_MS, fill: "both" });
    const had = parts(old.drawing);
    for (const [name, el] of parts(svg)) {
      if (name === "lock" && !had.has(name)) play(el, "come", { opacity: [0, 1], translate: ["0 -7px", "0 0"] }, { duration: 240, delay: 330, easing: OUT });
      else if (!had.has(name)) play(el, "come", { opacity: [0, 1] }, { duration: 300, delay: 90, easing: OUT });
    }
  }

  const marker = one(".marker");
  if (marker && old.marker) {
    cancel(marker, "go");
    const r = marker.getBoundingClientRect();
    play(marker, "go", { transform: [`translateX(${old.marker.left - r.left}px) scaleX(${old.marker.width / r.width})`, "none"] }, { duration: 340, easing: SMOOTH });
  }

  const side = Math.sign(page.place - old.page.place), coming = pieces(sky, rows);
  comes(coming.words, walk ? `${44 * side}px 0px` : "0px 10px", walk ? 340 : 300, 90);
  comes(coming.rows, walk ? `${44 * side}px 0px` : "0px 8px", walk ? 340 : 280, walk ? 90 : 150);
  comes(coming.below, "0px 14px", 340, 150);
  comes(coming.deep, "0px 0px", 260, 60);

  sky.after(old.words);
  // Without colour, the page can't be used and sits behind a filter. Then the cards only change.
  if (!old.page.nobody && !page.nobody) {
    rows.before(old.view);
    if (old.edge && now.edge) moveEdge(old.edge, now.edge, [old.view, rows], time);
  }
  const going = pieces(old.words, old.view), aside = walk ? [...going.words, ...going.rows] : [];
  flat(going).forEach((el, i) => {
    if (!el.isConnected) return;
    const to = { opacity: 0, translate: aside.includes(el) ? `${-28 * side}px 0px` : "0px 0px" };
    play(el, "fade", [{ ...old.faded[i] }, to], { duration: walk && aside.includes(el) ? 150 : 110, fill: "both" });
  });
  const mine = [old.words, old.view, old.drawing];
  setTimeout(() => mine.forEach((el) => el.remove()), PICTURE_MS);
}

/** The first answers came, and take the place of the grey bars. */
function fill(was: NonNullable<typeof last>) {
  const old = edgeNow(), ground = one(".ground")!, edge = one(".edge")!;
  const from = isRunning(edge, "clip") ? old : was.edge;
  if (!isRunning(ground, "glide")) {
    const up = was.ground - look().ground;
    if (Math.abs(up) > 0.5) play(ground, "glide", { translate: [`0 ${up}px`, "0 0"] }, { duration: 380, easing: SMOOTH });
  }
  cancel(edge, "clip");
  const card = one(".sheet", view());
  if (from && card) moveEdge(from, boxOf(card), [view()], { duration: 380, easing: SMOOTH });
  const { words: sky, rows, below } = pieces(words(), view());
  comes([...sky, ...rows, ...below].filter((el) => !seen.has(el)), "0px 0px", 240, 0);
}

/** After each change of the page, before anyone sees it. */
export function arrived(page: PageInfo) {
  const was = here, old = before;
  here = page;
  before = null;
  if (still()) removePictures();
  else if (old && old.page.path !== page.path) move(old, page);
  else if (was?.path === page.path && was.loading && !page.loading && !page.nobody && !was.nobody && last?.width === width()) fill(last);

  const button = one(".theme-button")!, from = old?.theme ?? last?.theme;
  if (!still() && !isRunning(button, "glide")) {
    const aside = from === undefined || last?.width !== width() ? 0 : from - button.getBoundingClientRect().left;
    if (Math.abs(aside) > 0.5) play(button, "glide", { translate: [`${aside}px 0`, "0 0"] }, { duration: old ? 520 : 300, easing: SMOOTH });
  }

  const card = one(".sheet", view());
  last = { ...look(), edge: card && boxOf(card) };
  if (isRunning(button, "glide")) last.theme = button.offsetLeft + (button.offsetParent?.getBoundingClientRect().left ?? 0);
  seen = new WeakSet(flat(pieces(words(), view())));
}
