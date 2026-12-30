// A random id this browser keeps, sent with public registrations. The server
// treats a re-submit from the same device for the same event within 10
// minutes as a correction of the earlier entry (no duplicate sheet rows after
// a payment error / double tap / refresh).
const KEY = "qf_device_id";

function randomId() {
  if (typeof crypto !== "undefined" && crypto.randomUUID) return crypto.randomUUID();
  return `d${Date.now().toString(36)}${Math.random().toString(36).slice(2, 12)}`;
}

let memoryId = "";

function readCookie() {
  try {
    const m = document.cookie.match(new RegExp(`(?:^|; )${KEY}=([A-Za-z0-9_-]{8,80})`));
    return m ? m[1] : "";
  } catch {
    return "";
  }
}

function writeCookie(id) {
  try {
    document.cookie = `${KEY}=${id}; path=/; max-age=${60 * 60 * 24 * 365}; SameSite=Lax`;
  } catch { /* cookies blocked */ }
}

// localStorage first, a first-party cookie as backup (some in-app browsers
// clear or block localStorage), memory as the last resort.
export function getDeviceId() {
  let id = "";
  try { id = localStorage.getItem(KEY) || ""; } catch { id = ""; }
  if (!id) id = readCookie() || memoryId || randomId();
  memoryId = id;
  try { localStorage.setItem(KEY, id); } catch { /* storage blocked */ }
  if (readCookie() !== id) writeCookie(id);
  return id;
}
