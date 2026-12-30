import defaultPanelImage from "../assets/login-gate.jpg";

// The bundled fallback is also used by Settings → লগইন পেজের ছবি.
export const DEFAULT_PANEL_IMAGE = defaultPanelImage;
export const LEGACY_DEFAULT_PANEL_IMAGE_URLS = [
  "https://i.pinimg.com/736x/d1/0b/44/d10b44153cdc57af0be0f8489ef024eb.jpg",
  "https://i.pinimg.com/1200x/21/7d/85/217d8547e5cb47262600499dc9502ed7.jpg",
];
// ── Offline copy of what was set in Settings ──────────────────────────────
// The login card used to show the defaults above (and an internet image)
// until the server answered — and for good when there was no network. The
// last saved text and the image itself (as a small data URL) are kept in this
// browser, so the card shows exactly what was set, at once, even offline.
const APPEARANCE_KEY = "qf_login_appearance_v1";
const IMAGE_KEY = "qf_login_panel_image_v1";
const MAX_IMAGE_WIDTH = 1400;

export function readCachedAppearance() {
  try {
    const value = JSON.parse(localStorage.getItem(APPEARANCE_KEY) || "null");
    if (!value || typeof value !== "object") return null;
    const image = JSON.parse(localStorage.getItem(IMAGE_KEY) || "null");
    return { ...value, imageData: image && image.url === value.imageUrl ? image.data : "" };
  } catch {
    return null;
  }
}

export function cacheAppearance({ imageUrl = "", title = "", subtitle = "" }) {
  try {
    localStorage.setItem(APPEARANCE_KEY, JSON.stringify({ imageUrl, title, subtitle }));
  } catch { /* storage blocked */ }
}

/** Keep a resized copy of the image (data URL) for offline use. */
export async function cacheImageData(url) {
  if (!url) return "";
  try {
    const cached = JSON.parse(localStorage.getItem(IMAGE_KEY) || "null");
    if (cached && cached.url === url && cached.data) return cached.data;
  } catch { /* ignore */ }
  try {
    const response = await fetch(url, { mode: "cors", credentials: "omit", referrerPolicy: "no-referrer" });
    if (!response.ok) return "";
    const blob = await response.blob();
    const bitmap = await createImageBitmap(blob);
    const scale = Math.min(1, MAX_IMAGE_WIDTH / bitmap.width);
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    const data = canvas.toDataURL("image/jpeg", 0.85);
    localStorage.setItem(IMAGE_KEY, JSON.stringify({ url, data }));
    return data;
  } catch {
    return ""; // another site's image without CORS, or storage full: the URL is used as before
  }
}
