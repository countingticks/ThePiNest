// The bar over every app that leads back to ThePiNest. pinest fills in `pages`, and Caddy serves it at the app's own address.
// It isn't inside the app's <body>, and has a shadow around it, so an app's own layout and colours don't change it or the other way around.
(() => {
  const pages = [];
  const root = document.documentElement;
  if (document.querySelector("pinest-bar")) return;
  const bar = document.createElement("pinest-bar");
  const inside = bar.attachShadow({ mode: "open" });
  const style = document.createElement("style");
  style.textContent = `
    :host { all: initial !important; display: block !important; background: #ebc9b8 !important; color-scheme: light dark !important; }
    nav { display: flex; align-items: center; box-sizing: border-box; height: 52px; width: min(1040px, calc(100% - 48px)); margin: 0 auto; }
    a { display: inline-flex; align-items: center; min-height: 44px; padding: 0 12px; border-radius: 10px; color: #141413;
      font: 400 15px/1 "ThePiNest", system-ui, sans-serif; text-decoration: none; }
    a:first-child { margin-left: -12px; }
    a + a { margin-left: 4px; }
    a:hover { opacity: 0.8; }
    a:focus-visible { outline: 3px solid #a8482a; outline-offset: -3px; }
    @media (max-width: 760px) { nav { width: calc(100% - 40px); } }
    @media (prefers-color-scheme: dark) { :host { background: #2b2925 !important; } a { color: #faf9f5; } a:focus-visible { outline-color: #d97757; } }
    @media print { :host { display: none !important; } }`;
  const nav = document.createElement("nav");
  nav.setAttribute("aria-label", "ThePiNest");
  for (const [name, href] of pages) {
    const link = document.createElement("a");
    link.textContent = name;
    link.href = href;
    nav.append(link);
  }
  inside.append(style, nav);
  root.style.setProperty("--pinest-bar", "52px");
  document.fonts.add(new FontFace("ThePiNest", "url(/.pinest/font.woff2)", { weight: "100 900" }));
  // From the <head> there's no <body> yet, and the browser then puts that after the bar.
  root.insertBefore(bar, document.body);
})();
