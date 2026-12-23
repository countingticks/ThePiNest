// How things move from one page to another, and when something on a page changes. The landscape stays, see Landscape.tsx, and only what's different moves. Everything that counts for a keyboard or
// a screen reader is already done by then: the page that left is only a picture, and each movement starts where things are on the screen right now.
// Only made with what browsers have. With reduced motion, nothing here starts at all.

export const SMOOTH = "cubic-bezier(0.35, 0, 0.1, 1)";
const OUT = "cubic-bezier(0.2, 0.7, 0.2, 1)";
const PICTURE_MS = 170;

export const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

type What = "fade" | "glide" | "clip" | "go" | "come" | "turn" | "shift" | "change" | "rise";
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

// ---------- the page opens ----------

const LONGEST_WAIT_MS = 700;
let opened = false;
/** Before that nobody sees the page, so nothing on it moves. */
export const isOpen = () => opened;

function open() {
  if (opened) return;
  // Everything counts from how it is now.
  if (here) arrived(here);
  opened = true;
  document.documentElement.classList.remove("opening");
}

const fonts = Promise.all(['16px "Geist Variable"', '500 40px "Source Serif 4 Variable"'].map((font) => document.fonts.load(font))).catch(() => {});

/** The page is complete, except maybe for its fonts. */
export const ready = () => void (opened || fonts.then(open));

/** When the Pi takes long, grey bars are better than nothing. */
export const openSoon = () => void setTimeout(open, LONGEST_WAIT_MS);

// ---------- what's on the screen ----------

const one = <T extends Element = HTMLElement>(selector: string, from: ParentNode = document) => from.querySelector<T>(selector);
const all = (selector: string, from: ParentNode) => [...from.querySelectorAll<HTMLElement>(selector)];
const words = () => one(".words:not(.leaving)")!;
const view = () => one(".view:not(.leaving)")!;
const drawing = () => one<SVGElement>("svg.drawing:not(.leaving)")!;
const landscape = () => one(".landscape")!;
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

/** How far the page is moved up or down right now, while it glides to its beginning. */
const risen = () => (isRunning(landscape(), "rise") ? new DOMMatrix(getComputedStyle(landscape()).transform).f : 0);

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
  // Browsers leave out sides that repeat, as in "inset(0px 120px 80px round 0px 0px 16px 16px)". What comes after "round" are the corners.
  const clip = isRunning(edge, "clip") && getComputedStyle(edge).clipPath.match(/^inset\((.*?)(?: round |\)$)/);
  if (clip) {
    const [top, right = top, bottom = top, left = right] = clip[1].split(" ").map(parseFloat);
    return { left, right, height: edge.offsetHeight - bottom };
  }
  const card = one(".sheet", view());
  return card && boxOf(card);
}

const look = () => ({
  edge: edgeNow(),
  ground: one(".ground")!.getBoundingClientRect().top - landscape().getBoundingClientRect().top,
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
  return { page, ...now, scrolled: scrollY - risen(), marker: one(".marker")?.getBoundingClientRect(), faded, words: skyCopy, view: picture(rows), drawing: picture(drawing()) };
}

let here: PageInfo | null = null;
let before: ReturnType<typeof photograph> | null = null;
let turn = 0;
/** How things rested the last time something changed, for what changes without going to another page. */
let last: ReturnType<typeof rest> | null = null;

/** Where the next page has to be scrolled to, when it isn't its beginning. */
let goal: number | null = null;
/** The next page is just there, without any movement. */
let atOnce = false;

/** Right before the address changes, while the old page is still there. */
export function leaving(back?: { top: number; still: boolean }) {
  goal = back?.top ?? null;
  atOnce = !!back?.still;
  if (atOnce) before = null;
  else if (!before && here && !still()) before = photograph(here);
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

/** The house goes to its new place. What isn't there any more fades out while it goes along, and what's new fades in. */
function redraw(old: SVGElement, from: Spot, rest: Spot, time: Time) {
  const svg = drawing();
  glide(svg, rest, from, rest, time);
  if (old.innerHTML === svg.innerHTML) return;
  svg.after(old);
  glide(old, houseIn(old), from, rest, time);
  play(old, "fade", { opacity: [1, 0] }, { duration: PICTURE_MS, fill: "both" });
  setTimeout(() => old.remove(), PICTURE_MS);
  // On phones, some of it isn't shown on every page.
  const had = new Map([...parts(old)].filter(([, el]) => getComputedStyle(el).display !== "none"));
  for (const [name, el] of parts(svg)) {
    if (name === "lock" && !had.has(name)) play(el, "come", { opacity: [0, 1], translate: ["0 -7px", "0 0"] }, { duration: 240, delay: 330, easing: OUT });
    // The place next door is another one when someone moves in.
    else if (!had.has(name) || (name === "next" && had.get(name)!.outerHTML !== el.outerHTML)) play(el, "come", { opacity: [0, 1] }, { duration: 300, delay: 90, easing: OUT });
  }
}

/** What's still moving from the change before. */
function stop() {
  removePictures();
  for (const el of [one(".ground"), drawing(), heaven(), one(".theme-button")]) cancel(el, "glide");
  cancel(one(".edge"), "clip");
  one(".earth")!.classList.remove("moving");
}

function move(old: NonNullable<typeof before>, page: PageInfo) {
  stop();
  const ground = one(".ground")!, sky = words(), rows = view();
  const now = look();
  const walk = !old.page.middle && !page.middle, big = old.page.middle !== page.middle;
  const time = { duration: big ? 520 : 380, easing: SMOOTH };

  // The ground is one piece with everything on it.
  if (Math.abs(old.ground - now.ground) > 0.5) play(ground, "glide", { translate: [`0 ${old.ground - now.ground}px`, "0 0"] }, time);
  redraw(old.drawing, old.house, now.house, time);
  glide(heaven(), now.body, old.body, now.body, time);

  // The new page is at its beginning already, and looks as if it got there from where the old one was scrolled to.
  cancel(landscape(), "rise");
  const up = scrollY - old.scrolled;
  if (Math.abs(up) > 1) play(landscape(), "rise", { transform: [`translateY(${up}px)`, "translateY(0px)"] }, { duration: Math.min(700, time.duration + Math.abs(up) / 4), easing: SMOOTH });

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
  const mine = [old.words, old.view];
  setTimeout(() => mine.forEach((el) => el.remove()), PICTURE_MS);
}

// ---------- something on the page changed ----------

/** What can move or be new on its own. Rows say it with `data-row`. */
const MOVING = ".sheet > *, [data-below], [data-row]";
type Place = { x: number; y: number };

/** Where it is on the page without any movement, which rectangles on the screen would include. */
function placeOf(el: HTMLElement): Place {
  let x = 0, y = 0;
  for (let e: Element | null = el; e instanceof HTMLElement; e = e.offsetParent) {
    x += e.offsetLeft;
    y += e.offsetTop;
  }
  return { x, y };
}

/** Each one's place in the one around it, because it goes along with that one anyway. What isn't shown is left out. */
function places() {
  const page = view(), whole = new Map<Element, Place>([[page, placeOf(page)]]), found = new Map<HTMLElement, Place>();
  for (const el of all(MOVING, page)) {
    if (!el.offsetParent) continue;
    const at = placeOf(el), around = whole.get(el.parentElement!.closest(MOVING) ?? page) ?? whole.get(page)!;
    whole.set(el, at);
    found.set(el, { x: at.x - around.x, y: at.y - around.y });
  }
  return found;
}

function rest() {
  const card = one(".sheet", view()), { at } = drawing().dataset, { sun, moon } = heaven().dataset;
  return {
    edge: card && boxOf(card),
    sky: one(".ground")!.offsetTop,
    // What it lies behind, because its own height changes while it moves.
    deep: new Map(all("[data-deep]", view()).map((el) => [el, el.parentElement!.offsetHeight])),
    places: places(),
    words: new Set<Element>(words().children),
    drawing: picture(drawing()),
    at: Number(at),
    sun: sun!,
    moon: moon!,
    theme: one(".theme-button")!.getBoundingClientRect().left,
    width: width(),
  };
}

/** From where things are on the screen to where they rest now. Called after each answer from the Pi, so most of the time nothing is different. */
function settle(was: NonNullable<typeof last>, now: NonNullable<typeof last>, filled: boolean) {
  const time = { duration: filled ? 380 : 320, easing: SMOOTH };

  const ground = one(".ground")!, up = was.sky - now.sky;
  if (up) {
    const on = isRunning(ground, "glide") ? parseFloat(getComputedStyle(ground).translate.split(" ")[1] ?? "0") : 0;
    play(ground, "glide", { translate: [`0 ${on + up}px`, "0 0"] }, time);
  }

  const svg = drawing(), sky = heaven();
  if (was.at !== now.at || was.drawing.innerHTML !== svg.innerHTML) {
    const from = spotOf(svg, [was.at, 300]);
    if (was.at !== now.at) cancel(svg, "glide");
    redraw(was.drawing, from, isRunning(svg, "glide") ? from : houseIn(svg), time);
  }
  if (was.sun !== now.sun || was.moon !== now.moon) {
    const dark = document.documentElement.dataset.pinestTheme === "dark";
    const from = spotOf(sky, (dark ? was.moon : was.sun).split(" ").map(Number));
    cancel(sky, "glide");
    const to = sunOrMoon();
    glide(sky, to, from, to, time);
  }

  const a = was.edge, b = now.edge;
  if (a && b && Math.abs(a.height - b.height) + Math.abs(a.left - b.left) + Math.abs(a.right - b.right) > 0.5) {
    const from = isRunning(one(".edge")!, "clip") ? edgeNow()! : a;
    moveEdge(from, b, [view()], time);
  }
  for (const [el, height] of now.deep) {
    const more = height - (was.deep.get(el) ?? height), { bottom } = getComputedStyle(el);
    if (!more) continue;
    cancel(el, "shift");
    play(el, "shift", { bottom: [`${parseFloat(bottom) + more}px`, getComputedStyle(el).bottom] }, time);
  }

  const fresh: Element[] = [...words().children].filter((el) => !was.words.has(el));
  for (const [el, at] of now.places) {
    const old = was.places.get(el);
    // One that goes to another column would cross the others on its way.
    if (!old || Math.abs(old.x - at.x) > 40) {
      const around = el.parentElement!.closest<HTMLElement>(MOVING);
      if (!around || was.places.has(around)) fresh.push(el);
      continue;
    }
    const x = old.x - at.x, y = old.y - at.y;
    // One pixel is only rounding.
    if (Math.abs(x) + Math.abs(y) < 2) continue;
    const on = new DOMMatrix(isRunning(el, "shift") ? getComputedStyle(el).transform : undefined);
    play(el, "shift", { transform: [`translate(${on.e + x}px, ${on.f + y}px)`, "translate(0, 0)"] }, time);
  }
  comes(fresh, filled ? "0px 0px" : "0px 6px", 240, 0);
}

let watching: ResizeObserver | null = null;

/** After each change of the page, before anyone sees it. */
export function arrived(page: PageInfo) {
  const was = here, old = before;
  here = page;
  before = null;
  const another = !!was && was.path !== page.path;
  if (another && goal !== null) {
    // Before anything is measured. The new page is there already, so it's high enough.
    scrollTo({ top: goal, behavior: "instant" });
    goal = null;
  }
  if (!opened) {
    last = still() ? null : rest();
    return watch();
  }
  if (still()) removePictures();
  else if (atOnce && another) {
    stop();
    cancel(landscape(), "rise");
    cancel(one(".marker"), "go");
    for (const el of parts(drawing()).values()) cancel(el, "come");
    last = null;
    atOnce = false;
  } else if (old && old.page.path !== page.path) move(old, page);

  const now = rest();
  if (!still() && !old && last && was?.path === page.path && !page.nobody && !was.nobody && last.width === now.width) settle(last, now, was.loading);

  const button = one(".theme-button")!, from = old?.theme ?? last?.theme;
  if (!still() && !isRunning(button, "glide")) {
    const aside = from === undefined || last?.width !== width() ? 0 : from - button.getBoundingClientRect().left;
    if (Math.abs(aside) > 0.5) play(button, "glide", { translate: [`${aside}px 0`, "0 0"] }, { duration: old ? 520 : 300, easing: SMOOTH });
  }

  last = now;
  if (isRunning(button, "glide")) last.theme = button.offsetLeft + (button.offsetParent?.getBoundingClientRect().left ?? 0);

  watch();
}

/** Some things change without a word to the landscape, such as a list that opens. This also comes before anyone sees it. */
function watch() {
  if (watching) return;
  watching = new ResizeObserver(() => here && !before && arrived(here));
  watching.observe(view());
}
