const DHAKA_TIME_ZONE = "Asia/Dhaka";
const pad = (value) => String(value).padStart(2, "0");

const datePartsFormatter = new Intl.DateTimeFormat("en-GB", {
  timeZone: DHAKA_TIME_ZONE,
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
});

/** Parse API timestamps as Dhaka wall time unless they include an explicit zone. */
export function parseDhakaDate(value) {
  if (value === null || value === undefined || value === "") return null;
  if (value instanceof Date) return Number.isNaN(value.getTime()) ? null : value;
  const text = String(value).trim();
  const day = text.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  const hasZone = /(?:[zZ]|[+-]\d{2}:\d{2})$/.test(text);
  const normalized = day
    ? `${text}T00:00:00+06:00`
    : hasZone
      ? text
      : `${text.replace(" ", "T")}+06:00`;
  const date = new Date(normalized);
  return Number.isNaN(date.getTime()) ? null : date;
}

export function dhakaDateParts(value) {
  const date = parseDhakaDate(value);
  if (!date) return null;
  const parts = Object.fromEntries(datePartsFormatter.formatToParts(date).map(({ type, value: part }) => [type, part]));
  return {
    year: Number(parts.year),
    month: Number(parts.month),
    day: Number(parts.day),
    hour: Number(parts.hour),
    minute: Number(parts.minute),
    second: Number(parts.second),
  };
}

export function dhakaDateKey(value) {
  const parts = dhakaDateParts(value);
  return parts ? `${parts.year}-${pad(parts.month)}-${pad(parts.day)}` : "";
}

/** 13/10/2026 */
export function formatDate(value, fallback = "") {
  const parts = dhakaDateParts(value);
  return parts ? `${pad(parts.day)}/${pad(parts.month)}/${parts.year}` : fallback;
}

/** 3:50 PM */
export function formatTime(value, fallback = "") {
  const parts = dhakaDateParts(value);
  if (!parts) return fallback;
  const hour = parts.hour;
  return `${hour % 12 || 12}:${pad(parts.minute)} ${hour >= 12 ? "PM" : "AM"}`;
}

/** 13/10/2026, 3:50 PM */
export function formatDateTime(value, fallback = "") {
  const parts = dhakaDateParts(value);
  return parts ? `${formatDate(value)}, ${formatTime(value)}` : fallback;
}

/** "HH:MM" (24 h, as a time box stores it) → "3:50 PM" */
export function formatClock(value) {
  const [hour, minute] = String(value || "").split(":").map(Number);
  if (Number.isNaN(hour) || Number.isNaN(minute)) return value || "";
  return `${hour % 12 || 12}:${pad(minute)} ${hour >= 12 ? "PM" : "AM"}`;
}
