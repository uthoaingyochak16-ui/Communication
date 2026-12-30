import { useSyncExternalStore } from "react";

/* Light / dark mode for the whole app. Choice: "light" (the default) | "dark", kept in this browser. There is no
   "follow the device" mode any more (the user's choice, 2026-11-21): a new browser always starts light.
   index.html applies it before the first paint (no flash); this module keeps it in step afterwards: the theme
   buttons in the profile card and Settings → চেহারা. An old saved "system" (never stored) counts as light. */
export const THEME_KEY = "qf_theme";
export const THEMES = [["light", "লাইট", "ti-sun"], ["dark", "ডার্ক", "ti-moon"]];
const DARK_BAR = "#1b1d1f";

const listeners = new Set();

export function getTheme() {
  try {
    return window.localStorage.getItem(THEME_KEY) === "dark" ? "dark" : "light";
  } catch {
    return "light";
  }
}

export function isDark(choice = getTheme()) {
  return choice === "dark";
}

const LIGHT_BAR = "#faf9f5"; // light mode: the warm page background instead of plain white

function paintBar(dark) {
  const meta = document.querySelector('meta[name="theme-color"]');
  if (!meta) return;
  const now = meta.content.toLowerCase();
  if (dark && now !== DARK_BAR) meta.content = DARK_BAR;
  else if (!dark && (now === "#ffffff" || now === "#fff" || now === DARK_BAR)) meta.content = LIGHT_BAR;
}

export function applyTheme() {
  const dark = isDark();
  const root = document.documentElement;
  root.classList.toggle("dark", dark);
  root.style.colorScheme = dark ? "dark" : "light";
  paintBar(dark);
  listeners.forEach((fn) => fn());
}

export function setTheme(choice) {
  try {
    window.localStorage.setItem(THEME_KEY, choice === "dark" ? "dark" : "light");
  } catch { /* storage blocked: still switches for this visit */ }
  applyTheme();
}

if (typeof window !== "undefined") {
  window.addEventListener("storage", (e) => { if (e.key === THEME_KEY) applyTheme(); }); // another tab
  // pages set the phone's bar colour for light (white / brand); in dark it stays dark
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta && typeof MutationObserver !== "undefined") {
    new MutationObserver(() => paintBar(isDark())).observe(meta, { attributes: true, attributeFilter: ["content"] });
  }
  applyTheme();
}

function subscribe(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

/** [choice, dark?, setTheme] — re-renders when the theme changes. */
export function useTheme() {
  const choice = useSyncExternalStore(subscribe, getTheme, () => "light");
  const dark = useSyncExternalStore(subscribe, () => isDark(), () => false);
  return [choice, dark, setTheme];
}
