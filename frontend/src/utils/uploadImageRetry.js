// Profile / group / guest pictures live under /uploads. Until 14 Dec 2026 the server sent even an ERROR for such a
// picture with a 7-day cache header, so one failed load (a deploy, a network blip) kept the picture "gone" in that
// browser for a week (user: "profile image hothat hariye jacche"). The server no longer caches errors; this retries a
// failed /uploads picture ONCE with a fresh query, which also skips a copy the browser or Cloudflare already kept.
const RETRY_MARK = "qfr";
let lastRefresh = 0;

export function retryUrl(src, now = Date.now()) {
  const url = new URL(src, window.location.href);
  if (!url.pathname.startsWith("/uploads/") || url.searchParams.has(RETRY_MARK)) return "";
  url.searchParams.set(RETRY_MARK, String(now));
  return url.origin === window.location.origin ? `${url.pathname}${url.search}` : url.toString();
}

export function installUploadImageRetry() {
  window.addEventListener("error", (event) => {
    const img = event.target;
    if (!(img instanceof HTMLImageElement) || !img.getAttribute("src")) return;
    const src = img.getAttribute("src");
    const next = retryUrl(src);
    if (next) {
      img.setAttribute("src", next);
      return;
    }
    if (!src.includes(`${RETRY_MARK}=`)) return;
    // the fresh try failed too: the file is really not there (e.g. an old link this tab still had after the person
    // changed their picture elsewhere). Mark it for the avatar (it shows the initial instead of a broken picture) and
    // fetch the signed-in user again, at most every 30 s, so a new picture of their own appears by itself.
    img.dataset.qfFailed = "1";
    if (Date.now() - lastRefresh > 30000) {
      lastRefresh = Date.now();
      window.dispatchEvent(new Event("qf:refresh-current-user"));
    }
  }, true); // image errors do not bubble: listen in the capture phase
}
