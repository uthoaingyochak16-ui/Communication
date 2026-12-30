// Web Push on this device: notifications on the phone / computer even when
// the app is closed (the service worker /sw.js shows them).
import { getPushPublicKey, removePushSubscription, savePushSubscription } from "../api/guest.js";

export const pushSupported = () =>
  typeof window !== "undefined" && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

/** "granted" | "denied" | "default" | "unsupported" */
export const pushPermission = () => (pushSupported() ? Notification.permission : "unsupported");

function keyBytes(base64) {
  const pad = "=".repeat((4 - (base64.length % 4)) % 4);
  const raw = atob((base64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

async function registration() {
  const existing = await navigator.serviceWorker.getRegistration();
  return existing || navigator.serviceWorker.register("/sw.js");
}

async function subscribe() {
  const reg = await registration();
  await navigator.serviceWorker.ready;
  let sub = await reg.pushManager.getSubscription();
  if (!sub) {
    const { data } = await getPushPublicKey();
    sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(data.public_key) });
  }
  await savePushSubscription(sub.toJSON());
  return true;
}

/** Ask once (from a button click) and subscribe. Returns the permission. */
export async function enablePush() {
  if (!pushSupported()) return "unsupported";
  const permission = await Notification.requestPermission();
  if (permission === "granted") await subscribe();
  return permission;
}

/** On app start: already allowed → make sure this device is tied to the logged-in user. */
export async function syncPush() {
  if (pushPermission() !== "granted") return;
  try { await subscribe(); } catch { /* push service unreachable: try again next time */ }
}

/** Logout / turn off: this device stops getting this user's notifications. */
export async function disablePush() {
  if (!pushSupported()) return;
  try {
    const reg = await navigator.serviceWorker.getRegistration();
    const sub = await reg?.pushManager.getSubscription();
    if (sub) {
      await removePushSubscription(sub.endpoint).catch(() => {});
      await sub.unsubscribe();
    }
  } catch { /* nothing to undo */ }
}
