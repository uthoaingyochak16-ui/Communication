import DateInput from "./DateInput.jsx";
import { localDate } from "../utils/localTime.js";
// Performance date filter: one date range (থেকে – পর্যন্ত, days). The old
// daily / weekly / monthly / yearly choice is gone; `period` is kept in the
// props only so the pages using this component did not have to change.

function today() {
  return localDate();
}

/** The starting range: today only. */
export function defaultAnchor() {
  const day = today();
  return { from: day, to: day };
}

/** { from, to } (YYYY-MM-DD) → the API's custom period (the `to` day included). */
export function performanceRangeParams(_period, anchor) {
  const range = anchor && typeof anchor === "object" ? anchor : defaultAnchor();
  let from = range.from || range.to || today();
  let to = range.to || range.from || today();
  if (from > to) [from, to] = [to, from];
  const [year, month, day] = to.split("-").map(Number);
  const end = new Date(Date.UTC(year, month - 1, day + 1));
  const endText = `${end.getUTCFullYear()}-${String(end.getUTCMonth() + 1).padStart(2, "0")}-${String(end.getUTCDate()).padStart(2, "0")}`;
  return { period: "custom", start: `${from}T00:00:00`, end: `${endText}T00:00:00` };
}

export default function PerformancePeriodFilter({ period = "custom", anchor, onChange }) {
  const range = anchor && typeof anchor === "object" ? anchor : defaultAnchor();
  const input = "h-[34px] rounded-lg border border-[#D0D5DD] bg-white px-2.5 text-xs text-[#344054] outline-none focus:border-[#2554C7] focus:ring-2 focus:ring-[#EEF4FF]";
  const isToday = range.from === today() && range.to === today();
  return (
    <div className="flex max-w-full flex-wrap items-center gap-1.5">
      <DateInput aria-label="থেকে" value={range.from} max={range.to || undefined}
        onChange={(e) => onChange(period, { ...range, from: e.target.value })} className={input} />
      <span className="text-xs text-[#98A2B3]">–</span>
      <DateInput aria-label="পর্যন্ত" value={range.to} min={range.from || undefined}
        onChange={(e) => onChange(period, { ...range, to: e.target.value })} className={input} />
      {!isToday && (
        <button type="button" onClick={() => onChange(period, defaultAnchor())}
          className="h-[34px] rounded-lg border border-[#D0D5DD] bg-white px-2.5 text-xs font-semibold text-[#344054] hover:border-[#2554C7] hover:text-[#2554C7]">
          আজ
        </button>
      )}
    </div>
  );
}
