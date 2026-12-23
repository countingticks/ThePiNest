import { useSyncExternalStore } from "react";
import { stopSky, turnSky } from "@/sky";

// Light for everyone who didn't press the button, also when their device is dark. The choice is in a cookie for every address at home, because the
// bar over apps (bar.js) has the same button and can't see what this page saves. It isn't a secret: apps may see and change it.
const NAME = "pinest-theme", YEAR = 31536000;
const root = document.documentElement;

const saved = () => new RegExp(`(?:^|; )${NAME}=dark(?:;|$)`).test(document.cookie);

function save(dark: boolean) {
  const everywhere = location.hostname.includes(".") ? `; Domain=${location.hostname}` : "";
  document.cookie = `${NAME}=${dark ? "dark" : "light"}; Path=/; Max-Age=${YEAR}; SameSite=Lax${everywhere}`;
}

function show(dark: boolean) {
  root.dataset.pinestTheme = dark ? "dark" : "light";
  document.querySelector<HTMLMetaElement>("meta[name=theme-color]")!.content = dark ? "#2b2925" : "#ebc9b8";
}

const isDark = () => root.dataset.pinestTheme === "dark";

/** Before the page is drawn. */
export function startTheme() {
  show(saved());
  if (isDark()) save(true); // some browsers only keep it for a week after it was written
  // It can change in an app or another tab meanwhile.
  const look = () => {
    if (saved() === isDark()) return;
    stopSky();
    show(saved());
  };
  addEventListener("pageshow", look);
  document.addEventListener("visibilitychange", look);
}

function watch(changed: () => void) {
  const observer = new MutationObserver(changed);
  observer.observe(root, { attributeFilter: ["data-pinest-theme"] });
  return () => observer.disconnect();
}

export function useTheme() {
  const dark = useSyncExternalStore(watch, isDark);
  const change = () => {
    turnSky(dark);
    save(!dark);
    show(!dark);
  };
  return { dark, change };
}
