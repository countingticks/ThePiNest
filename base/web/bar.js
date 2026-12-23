// The bar over every app that leads back to ThePiNest. pinest fills in `pages`, and Caddy serves it at the app's own address.
// It isn't inside the app's <body>, and has a shadow around it, so an app's own layout and colours don't change it or the other way around.
(() => {
  const pages = [];
  const root = document.documentElement;
  if (document.querySelector("pinest-bar")) return;

  // Light or dark, as chosen here or on ThePiNest's own pages, see src/theme.ts. An app can follow it: <html data-pinest-theme="dark">.
  const home = new URL(pages[0][1]).hostname;
  const everywhere = location.hostname.endsWith(`.${home}`) ? `; Domain=${home}` : "";
  const saved = () => /(?:^|; )pinest-theme=dark(?:;|$)/.test(document.cookie);
  const save = (dark) => (document.cookie = `pinest-theme=${dark ? "dark" : "light"}; Path=/; Max-Age=31536000; SameSite=Lax${everywhere}`);

  const bar = document.createElement("pinest-bar");
  const inside = bar.attachShadow({ mode: "open" });
  const style = document.createElement("style");
  style.textContent = `
    :host { all: initial !important; display: block !important; background: #ebc9b8 !important; color-scheme: light !important; }
    nav { display: flex; align-items: center; box-sizing: border-box; height: 52px; width: min(1040px, calc(100% - 48px)); margin: 0 auto; }
    a, button { display: inline-flex; align-items: center; min-height: 44px; padding: 0 12px; border-radius: 10px; color: #141413;
      font: 400 15px/1 "ThePiNest", system-ui, sans-serif; text-decoration: none; }
    button { margin: 0 -12px 0 auto; border: 0; background: none; cursor: pointer; -webkit-tap-highlight-color: transparent; }
    svg { display: block; }
    a:first-child { margin-left: -12px; }
    a + a { margin-left: 4px; }
    a:hover, button:hover { opacity: 0.8; }
    a:focus-visible, button:focus-visible { outline: 3px solid #a8482a; outline-offset: -3px; }
    @media (max-width: 760px) { nav { width: calc(100% - 40px); } }
    :host([dark]) { background: #2b2925 !important; color-scheme: dark !important; }
    :host([dark]) :is(a, button) { color: #faf9f5; outline-color: #d97757; }
    @media print { :host { display: none !important; } }`;
  const nav = document.createElement("nav");
  nav.setAttribute("aria-label", "ThePiNest");
  for (const [name, href] of pages) {
    const link = document.createElement("a");
    link.textContent = name;
    link.href = href;
    nav.append(link);
  }

  const button = document.createElement("button");
  button.type = "button";
  const show = (dark) => {
    root.dataset.pinestTheme = dark ? "dark" : "light";
    bar.toggleAttribute("dark", dark);
    button.title = dark ? "Use the light theme" : "Use the dark theme";
    button.setAttribute("aria-label", button.title);
    // The same two drawings as in src/components/icons.tsx.
    const sun = '<circle cx="10" cy="10" r="3.4"/><path d="M10 2v1.6M10 16.4V18M2 10h1.6M16.4 10H18M4.3 4.3l1.2 1.2M14.5 14.5l1.2 1.2M4.3 15.7l1.2-1.2M14.5 5.5l1.2-1.2"/>';
    const moon = '<path d="M16.5 12.2A7 7 0 0 1 7.8 3.5a7 7 0 1 0 8.7 8.7z"/>';
    button.innerHTML = `<svg aria-hidden="true" width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">${dark ? sun : moon}</svg>`;
  };
  button.addEventListener("click", () => {
    const dark = !bar.hasAttribute("dark");
    save(dark);
    show(dark);
  });
  nav.append(button);
  show(saved());
  if (saved()) save(true); // some browsers only keep it for a week after it was written
  addEventListener("pageshow", () => show(saved()));
  document.addEventListener("visibilitychange", () => show(saved()));

  inside.append(style, nav);
  root.style.setProperty("--pinest-bar", "52px");
  document.fonts.add(new FontFace("ThePiNest", "url(/.pinest/font.woff2)", { weight: "100 900" }));
  // From the <head> there's no <body> yet, and the browser then puts that after the bar.
  root.insertBefore(bar, document.body);
})();
