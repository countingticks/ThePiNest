// The slim bar over every app and Pi-hole: one link back to ThePiNest, and nothing else, so it doesn't get in the way. pinest fills in `pages`, and Caddy
// serves it at the app's own address. It isn't inside the app's <body>, and has a shadow around it, so an app's own layout and colours don't change it or
// the other way around.
(() => {
  const pages = [];
  const root = document.documentElement;
  // Over Pi-hole, see bar-part.js. It's opened from the home page, and apps from the apps page, which is the last one here.
  const part = "part" in (document.currentScript?.dataset ?? {});
  if (document.querySelector("pinest-bar")) return;

  // Light or dark, as chosen on ThePiNest's own pages, see src/theme.ts. An app can follow it: <html data-pinest-theme="dark">.
  const home = new URL(pages[0][1]).hostname;
  const everywhere = location.hostname.endsWith(`.${home}`) ? `; Domain=${home}` : "";
  const saved = () => /(?:^|; )pinest-theme=dark(?:;|$)/.test(document.cookie);

  const bar = document.createElement("pinest-bar");
  const inside = bar.attachShadow({ mode: "open" });
  const style = document.createElement("style");
  // Pi-hole doesn't know that choice. Unless someone changed its own setting, it follows the device, so the bar does the same there.
  const dark = "background: #1f1e1c !important; color: #b0aea5 !important; color-scheme: dark !important;";
  style.textContent = `
    :host { all: initial !important; display: block !important; background: #f0eee6 !important; color: #6b675f !important; color-scheme: light !important; }
    ${part ? `@media (prefers-color-scheme: dark) { :host { ${dark} } }` : `:host([dark]) { ${dark} }`}
    a { display: inline-flex; align-items: center; gap: 5px; box-sizing: border-box; height: 28px; padding: 0 14px 0 10px; color: inherit;
      font: 400 13px/1 "ThePiNest", system-ui, sans-serif; text-decoration: none; -webkit-tap-highlight-color: transparent; }
    nav { height: 28px; }
    svg { display: block; }
    a:hover { text-decoration: underline; text-underline-offset: 3px; }
    a:focus-visible { outline: none; background: color-mix(in oklab, currentColor 20%, transparent); }
    @media (forced-colors: active) { a:focus-visible { outline: 2px solid; outline-offset: -2px; } }
    @media print { :host { display: none !important; } }`;
  const nav = document.createElement("nav");
  nav.setAttribute("aria-label", "ThePiNest");
  const [name, href] = part ? pages[0] : pages.at(-1);
  const link = document.createElement("a");
  link.href = href;
  link.setAttribute("aria-label", `Back to ${name}`);
  link.innerHTML = '<svg aria-hidden="true" width="14" height="14" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="M16 10H4M9 5l-5 5 5 5"/></svg>';
  link.append(name);
  nav.append(link);

  const show = () => {
    root.dataset.pinestTheme = saved() ? "dark" : "light";
    bar.toggleAttribute("dark", saved());
  };
  show();
  // Some browsers only keep it for a week after it was written.
  if (saved()) document.cookie = `pinest-theme=dark; Path=/; Max-Age=31536000; SameSite=Lax${everywhere}`;
  addEventListener("pageshow", show);
  document.addEventListener("visibilitychange", show);

  inside.append(style, nav);
  root.style.setProperty("--pinest-bar", "28px");
  document.fonts.add(new FontFace("ThePiNest", "url(/.pinest/font.woff2)", { weight: "100 900" }));
  // From the <head> there's no <body> yet, and the browser then puts that after the bar.
  root.insertBefore(bar, document.body);
})();
