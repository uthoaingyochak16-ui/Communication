import "./utils/sessionKeep.js"; // first: brings back the login an installed app lost
import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { QueryClient as QueryGuest, QueryClientProvider as QueryGuestProvider } from "@tanstack/react-query";
import ErrorBoundary from "./components/ErrorBoundary.jsx";
import App from "./App.jsx";
import { RealtimeProvider } from "./realtime/RealtimeContext.jsx";
import "./styles/fonts.js"; // fixed bundled fonts (not the browser default)
import "./index.css";
import "./styles/dark-base.css";
import "./styles/dark-theme.css";
import "./theme/theme.js"; // light / dark mode (applied before the app draws)
import { installEnterToNext } from "./utils/enterToNext.js";
import { installUploadImageRetry } from "./utils/uploadImageRetry.js";
import OfflineStatus from "./components/OfflineStatus.jsx";

installEnterToNext(); // Enter in a form box → the next box (last box: submit)
installUploadImageRetry(); // a picture from /uploads that fails once is fetched again with a fresh link

if (import.meta.env.PROD && "serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  });
} else if ("serviceWorker" in navigator) {
  // A production worker can otherwise keep controlling localhost during
  // development and serve stale application files.
  navigator.serviceWorker.getRegistrations().then((registrations) => {
    registrations.forEach((registration) => registration.unregister());
  });
  if ("caches" in window) {
    caches.keys().then((keys) => {
      keys.filter((key) => key.startsWith("quantum-crm-shell-")).forEach((key) => caches.delete(key));
    });
  }
}

// After a new deploy an open tab may ask for a code chunk that no longer exists.
// Reload once (not in a loop) so the tab picks up the new version.
window.addEventListener("vite:preloadError", (event) => {
  try {
    const last = Number(sessionStorage.getItem("qf_chunk_reload") || 0);
    if (navigator.onLine && Date.now() - last > 60000) {
      sessionStorage.setItem("qf_chunk_reload", String(Date.now()));
      event.preventDefault();
      window.location.reload();
    }
  } catch {
    /* storage blocked: let the error boundary show */
  }
});

const queryGuest = new QueryGuest({
  defaultOptions: {
    queries: {
      // Let the API adapter supply cached reads instead of pausing forever.
      networkMode: "always",
      retry: (count) => navigator.onLine && count < 1,
      staleTime: 1000 * 60 * 5,
      gcTime: 1000 * 60 * 10,
      refetchOnWindowFocus: false,
    },
    mutations: { networkMode: "always", retry: false },
  },
});

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <OfflineStatus />
    <ErrorBoundary>
      <QueryGuestProvider client={queryGuest}>
        <RealtimeProvider>
          <BrowserRouter>
            <App />
          </BrowserRouter>
        </RealtimeProvider>
      </QueryGuestProvider>
    </ErrorBoundary>
  </React.StrictMode>
);
