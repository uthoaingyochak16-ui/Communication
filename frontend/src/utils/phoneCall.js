// Direct cellular / softphone calling helpers (tel:, sip:, sips:, callto:).

const BN_DIGITS = { "০": "0", "১": "1", "২": "2", "৩": "3", "৪": "4", "৫": "5", "৬": "6", "৭": "7", "৮": "8", "৯": "9" };
const ALLOWED_SCHEMES = /^(tel|sip|sips|callto):/i;

/** "০১৭১-২৩৪ ৫৬৭৮" -> "01712345678" (keeps one leading "+"). */
export function cleanPhone(raw) {
  const ascii = String(raw || "").replace(/[০-৯]/g, (d) => BN_DIGITS[d]).trim();
  const plus = ascii.startsWith("+");
  const digits = ascii.replace(/\D/g, "");
  return digits ? `${plus ? "+" : ""}${digits}` : "";
}

/** Apply the default country code: 017… -> +88017…, 88017… -> +88017…, +… unchanged. */
export function normalizePhone(raw, countryCode = "") {
  const phone = cleanPhone(raw);
  if (!phone || phone.startsWith("+")) return phone;
  const cc = cleanPhone(countryCode).replace(/^\+/, "");
  if (!cc) return phone;
  if (phone.startsWith(cc) && phone.length > cc.length + 6) return `+${phone}`;
  return `+${cc}${phone.replace(/^0+/, "")}`;
}

/** Build the dial URI from the admin's template (Settings → Direct Call). */
export function buildCallUri(raw, config = {}) {
  const phone = normalizePhone(raw, config.country_code);
  if (!phone) return { error: "ফোন নম্বর পাওয়া যায়নি।" };
  const template = (config.uri_template || "tel:{phone}").trim();
  const uri = template.includes("{phone}") ? template.replaceAll("{phone}", phone) : `${template}${phone}`;
  if (!ALLOWED_SCHEMES.test(uri)) {
    return { error: "Call URI Template অবশ্যই tel:, sip:, sips: অথবা callto: দিয়ে শুরু হতে হবে।" };
  }
  return { uri, phone };
}

/** Open the dialer. An <a> click works in installed PWAs and on iOS where
 * assigning window.location for tel: is sometimes ignored. */
export function openDialer(uri) {
  const a = document.createElement("a");
  a.href = uri;
  a.rel = "noopener";
  a.style.display = "none";
  document.body.appendChild(a);
  a.click();
  a.remove();
}

/** Phones/tablets open tel: in the SIM dialer; a desktop browser usually
 * cannot place a cellular call itself, so we also offer "scan to call". */
export function isHandheld() {
  if (typeof navigator === "undefined") return false;
  return /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent || "") || (navigator.maxTouchPoints > 1 && window.innerWidth < 1024);
}
