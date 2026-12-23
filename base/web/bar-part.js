// Brings the bar (bar.js) to the pages of a part that makes them itself, such as Pi-hole, without changing its files or pages. Caddy sends this in place of
// the script that `bar` in part.toml names. It loads that script itself, in the same moment as before, and then the bar.
(() => {
  const its = new URL(document.currentScript.src);
  its.searchParams.set("pinest", "1"); // so Caddy knows to ask the part
  document.write(`<script src="${its.href}"></script><script src="/.pinest/bar.js" data-part></script>`);
})();
