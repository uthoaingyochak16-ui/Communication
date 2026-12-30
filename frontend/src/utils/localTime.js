// API datetime values are Dhaka wall time without a zone.

const pad = (value) => String(value).padStart(2, "0");
const dhakaParts = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Dhaka",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
});

function parts(date) {
  return Object.fromEntries(dhakaParts.formatToParts(date).map(({ type, value }) => [type, value]));
}

/** "YYYY-MM-DD" of today (or of the given instant) in Dhaka. */
export function localDate(date = new Date()) {
  const value = parts(date);
  return `${value.year}-${pad(value.month)}-${pad(value.day)}`;
}

/** "YYYY-MM-DDTHH:MM:SS" Dhaka wall time — the server's format. */
export function localDateTime(date = new Date()) {
  const value = parts(date);
  return `${value.year}-${pad(value.month)}-${pad(value.day)}T${pad(value.hour)}:${pad(value.minute)}:${pad(value.second)}`;
}
