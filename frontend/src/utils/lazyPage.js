import { lazy } from "react";

// Route-level code splitting: each page is downloaded the first time it is
// opened (the public registration page no longer downloads the whole admin
// panel). `.preload()` fetches it ahead of time, e.g. while the browser is idle
// or when the user hovers a menu link, so opening it still feels instant.
// A stale chunk after a new deploy (404) reloads the page once.
export default function lazyPage(loader) {
  let promise;
  const load = () => {
    if (!promise) {
      promise = loader().catch((err) => {
        promise = undefined;
        const key = "qf_chunk_reload";
        try {
          if (navigator.onLine && Date.now() - Number(sessionStorage.getItem(key) || 0) > 60000) {
            sessionStorage.setItem(key, String(Date.now()));
            window.location.reload();
          }
        } catch { /* storage blocked */ }
        throw err;
      });
    }
    return promise;
  };
  const Component = lazy(load);
  Component.preload = load;
  return Component;
}

export function preloadWhenIdle(pages) {
  // on a slow / data-saver connection, download pages only when opened
  const conn = navigator.connection;
  if (conn && (conn.saveData || /(^|-)2g$|^3g$/.test(conn.effectiveType || ""))) return;
  const run = () => pages.forEach((p, i) => window.setTimeout(() => p?.preload?.()?.catch(() => {}), i * 150));
  if ("requestIdleCallback" in window) window.requestIdleCallback(run, { timeout: 4000 });
  else window.setTimeout(run, 2500);
}
