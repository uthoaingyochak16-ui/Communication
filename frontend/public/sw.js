const CACHE_NAME = "quantum-crm-shell-__BUILD_VERSION__";
const APP_SHELL = ["/", "/admin", "/manifest.webmanifest", "/icon-192.png", "/icon-512.png"];

// No saved shell and no answer (no internet, or the server restarts after an update): the page tries again by itself.
const WAIT_PAGE = `<!doctype html><html lang="bn"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<meta http-equiv="refresh" content="5"><title>অপেক্ষা করুন</title>
<p style="font:16px sans-serif;margin:20vh 24px;text-align:center">সার্ভারে সংযোগ পাওয়া যাচ্ছে না — ইন্টারনেট নেই, অথবা অ্যাপ আপডেট হচ্ছে। পেজটি ৫ সেকেন্ড পরপর নিজেই আবার চেষ্টা করবে।</p></html>`;

self.addEventListener("install", (event) => {
  // Atomic install: an incomplete download must not replace the working shell.
  event.waitUntil((async () => {
    const manifest = await fetch("/offline-assets.json", { cache: "no-store" });
    if (!manifest.ok) throw new Error("Offline asset manifest unavailable");
    const assets = await manifest.json();
    const cache = await caches.open(CACHE_NAME);
    await cache.addAll([...APP_SHELL, ...assets]);
    // Leave a new version waiting while old tabs still use their old chunks.
  })());
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((key) => key.startsWith("quantum-crm-shell-") && key !== CACHE_NAME).map((key) => caches.delete(key))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin || url.pathname.startsWith("/api/") || url.pathname.startsWith("/uploads/")) return;

  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request)
        .then(async (response) => {
          if (!response.ok) throw new Error("Page unavailable");
          // Don't overwrite the installed shell with HTML from another deploy.
          return response;
        })
        .catch(async () => (await (await caches.open(CACHE_NAME)).match("/")) || new Response(WAIT_PAGE, {
          status: 503,
          headers: { "Content-Type": "text/html; charset=utf-8" },
        })),
    );
    return;
  }

  // Hashed build files never change: cache-first. Everything else (icons,
  // manifest, fonts list …): network-first so a new deploy is seen at once.
  if (url.pathname.startsWith("/assets/")) {
    event.respondWith(
      caches.open(CACHE_NAME).then(cache => cache.match(request)).then((cached) => cached || fetch(request).then((response) => {
        if (response.ok) {
          // Clone synchronously, before the response is returned to the page and
          // its body becomes consumed by the browser.
          const cacheCopy = response.clone();
          caches.open(CACHE_NAME).then(async (cache) => {
            await cache.put(request, cacheCopy);
          });
        }
        return response;
      }).catch(() => new Response("", { status: 503 }))),
    );
    return;
  }

  event.respondWith((async () => {
    const cache = await caches.open(CACHE_NAME);
    try {
      const response = await fetch(request);
      if (!response.ok) throw new Error("Asset unavailable");
      await cache.put(request, response.clone());
      return response;
    } catch {
      return (await cache.match(request)) || new Response("", { status: 503 });
    }
  })());
});

// ── Push notifications: shown even when the app is closed ────────────────
self.addEventListener("push", (event) => {
  let data = {};
  try { data = event.data ? event.data.json() : {}; } catch { data = { body: event.data ? event.data.text() : "" }; }
  const title = data.title || "Quantum Foundation";
  event.waitUntil(self.registration.showNotification(title, {
    body: data.body || "নতুন নোটিফিকেশন",
    icon: "/icon-192.png",
    badge: "/icon-192.png",
    tag: data.tag || undefined,
    renotify: Boolean(data.tag),
    data: { url: data.url || "/admin" },
    vibrate: [80, 40, 80],
  }));
});

// a tap opens (or focuses) the app right at the notification's place
self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const target = new URL(event.notification.data?.url || "/admin", self.location.origin).href;
  event.waitUntil((async () => {
    const windows = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    for (const client of windows) {
      if (new URL(client.url).origin === self.location.origin && "focus" in client) {
        await client.focus();
        if ("navigate" in client) return client.navigate(target);
        client.postMessage({ type: "qf-open", url: target });
        return undefined;
      }
    }
    return self.clients.openWindow(target);
  })());
});
