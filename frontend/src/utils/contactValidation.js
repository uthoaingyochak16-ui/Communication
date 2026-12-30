// Same rules as backend/app/contact_keys.py (valid_phone / valid_email) —
// the server checks again on submit, this only gives instant feedback.

const BN_DIGITS = { "০": "0", "১": "1", "২": "2", "৩": "3", "৪": "4", "৫": "5", "৬": "6", "৭": "7", "৮": "8", "৯": "9" };

const toAscii = (value) => String(value ?? "").replace(/[০-৯]/g, (d) => BN_DIGITS[d]);

/** "+880 1712-345678", "01712345678", "1712345678" → "1712345678" */
export function phoneKey(value) {
  let digits = toAscii(value).replace(/\D/g, "");
  if (digits.startsWith("00")) digits = digits.slice(2);
  if (digits.startsWith("880") && digits.length > 10) digits = digits.slice(3);
  return digits.replace(/^0+/, "");
}

export function isValidPhone(value) {
  const text = toAscii(value).trim();
  if (!/^[+\d\s().-]+$/.test(text)) return false;
  if (/^1[3-9]\d{8}$/.test(phoneKey(text))) return true;
  const digits = text.replace(/\D/g, "");
  const international = text.startsWith("+") || digits.startsWith("00");
  const national = digits.replace(/^0+/, "");
  return international && !national.startsWith("880") && national.length >= 8 && national.length <= 15;
}

const EMAIL_RE = /^[^@\s]+@[^@\s.]+(\.[^@\s.]+)*\.[A-Za-z]{2,}$/;

export function isValidEmail(value) {
  const text = String(value ?? "").trim();
  return text.length <= 254 && EMAIL_RE.test(text);
}

// A helpline / contact number may also be a landline or a short hotline (16XXX):
// same rule as the backend's helpline_number check (schemas.py).
export function isValidHelpline(value) {
  return /^\+?[0-9][0-9 ()-]{2,38}$/.test(String(value ?? "").trim());
}

export const PHONE_HINT = "সঠিক মোবাইল নম্বর দিন (যেমন 01XXXXXXXXX)";
export const EMAIL_HINT = "সঠিক ইমেইল ঠিকানা দিন (যেমন name@example.com)";
export const HELPLINE_HINT = "সঠিক নম্বর দিন — শুধু ইংরেজি সংখ্যা, +, space, - (যেমন 01XXXXXXXXX বা 16XXX)";

/** "" when the value is empty or valid for its kind ("phone" | "helpline" | "email"), otherwise the hint to show. */
export function contactError(kind, value) {
  if (!String(value ?? "").trim()) return "";
  if (kind === "phone") return isValidPhone(value) ? "" : PHONE_HINT;
  if (kind === "helpline") return isValidHelpline(value) ? "" : HELPLINE_HINT;
  return isValidEmail(value) ? "" : EMAIL_HINT;
}
