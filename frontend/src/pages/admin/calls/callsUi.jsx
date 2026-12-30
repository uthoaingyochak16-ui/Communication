// Shared components of the কল ম্যানেজমেন্ট section: period picker, KPI tile, status badge, card (formatters: callsFormat.js).
// Phone first: every tap target is ≥ 44px below `sm`.
import ProfileAvatar from "../../../components/ProfileAvatar.jsx";
import { STATUS, presetRange, dayMonth, shortDate } from "./callsFormat.js";

const PRESETS = [
  ["today", "আজ"], ["yesterday", "গতকাল"], ["7d", "৭ দিন"], ["month", "এই মাস"], ["30d", "৩০ দিন"], ["last_month", "গত মাস"],
];

const dateCls = "min-h-[44px] w-full min-w-0 rounded-lg border border-[#D0D5DD] bg-white px-2.5 text-[16px] text-[#344054] outline-none focus:border-[#2554C7] focus:ring-2 focus:ring-[#2554C7]/15 sm:min-h-[36px] sm:w-auto sm:text-[12.5px]";


/** value: { preset, start, end } — one dropdown (আজ / ৭ দিন / ৩০ দিন …); “নির্দিষ্ট তারিখ” shows the two date boxes. */
export function PeriodPicker({ value, onChange }) {
  const custom = value.preset === "custom";
  function pick(key) {
    if (key === "custom") onChange({ preset: "custom", start: value.start, end: value.end });
    else onChange({ preset: key, ...presetRange(key) });
  }
  return (
    <div className="flex flex-wrap items-center gap-1.5 sm:gap-2" role="group" aria-label="সময়কাল">
      <label className="relative min-w-0 flex-1 sm:flex-none">
        <span className="sr-only">সময়কাল</span>
        <i className="ti ti-calendar pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[16px] text-[#667085]" aria-hidden="true" />
        <select value={custom ? "custom" : value.preset} onChange={(e) => pick(e.target.value)}
          className="min-h-[44px] w-full appearance-none rounded-xl border border-[#D0D5DD] bg-white pl-9 pr-9 text-[16px] font-semibold text-[#101828] outline-none focus:border-[#2554C7] focus:ring-2 focus:ring-[#2554C7]/15 sm:min-h-[38px] sm:w-[196px] sm:text-[13px]">
          {PRESETS.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          <option value="custom">নির্দিষ্ট তারিখ…</option>
        </select>
        <i className="ti ti-chevron-down pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-[15px] text-[#667085]" aria-hidden="true" />
      </label>
      {!custom && (
        <span className="whitespace-nowrap text-[12px] tabular-nums text-[#667085]">
          {/* phones: day/month only (no room for the year) */}
          <span className="sm:hidden">{value.start === value.end ? dayMonth(value.start) : `${dayMonth(value.start)} – ${dayMonth(value.end)}`}</span>
          <span className="hidden sm:inline">{value.start === value.end ? shortDate(value.start) : `${shortDate(value.start)} – ${shortDate(value.end)}`}</span>
        </span>
      )}
      {custom && (
        <div className="grid w-full grid-cols-[1fr_auto_1fr] items-center gap-1.5 sm:flex sm:w-auto">
          <label className="min-w-0">
            <span className="sr-only">শুরুর তারিখ</span>
            <input type="date" value={value.start} max={value.end}
              onChange={(e) => e.target.value && onChange({ preset: "custom", start: e.target.value, end: value.end })} className={dateCls} />
          </label>
          <span className="text-[12px] text-[#98A2B3]" aria-hidden="true">থেকে</span>
          <label className="min-w-0">
            <span className="sr-only">শেষ তারিখ</span>
            <input type="date" value={value.end} min={value.start}
              onChange={(e) => e.target.value && onChange({ preset: "custom", start: value.start, end: e.target.value })} className={dateCls} />
          </label>
        </div>
      )}
    </div>
  );
}

/** KPI tile: small label, the number, a short note. `tone` only colours a small dot before the label. */
const TONES = { blue: "#2554C7", green: "#12B76A", red: "#F04438", amber: "#F79009", violet: "#7A5AF8", teal: "#15B79E", gray: "#98A2B3" };

// eslint-disable-next-line no-unused-vars -- `icon` stays in the props so every caller keeps working
export function Kpi({ icon, label, value, sub, tone = "blue" }) {
  return (
    <div className="min-w-0 rounded-xl border border-[#E4E7EC] bg-white px-3 py-2.5 sm:px-3.5 sm:py-3">
      <div className="flex items-center gap-1.5 text-[12px] text-[#667085]">
        <span className="h-1.5 w-1.5 flex-shrink-0 rounded-full" style={{ background: TONES[tone] || TONES.blue }} aria-hidden="true" />
        <span className="line-clamp-2 leading-snug">{label}</span>
      </div>
      <div className="mt-0.5 truncate text-[18px] font-bold leading-tight sm:mt-1 sm:text-[20px] text-[#101828] tabular-nums">{value}</div>
      {sub && <div className="mt-0.5 truncate text-[11px] sm:line-clamp-2 sm:text-[11.5px] leading-snug text-[#98A2B3]">{sub}</div>}
    </div>
  );
}

/** ↙ ইনকামিং (a guest called us) / ↗ আউটগোয়িং (we called). */
export function DirectionTag({ direction }) {
  const incoming = direction === "in";
  return (
    <span title={incoming ? "ইনকামিং কল — অতিথি কল করেছেন" : "আউটগোয়িং কল — আমরা কল করেছি"}
      className={`inline-flex items-center gap-0.5 whitespace-nowrap rounded-md px-1.5 py-px font-sans text-[10.5px] font-bold ${incoming ? "bg-[#ECFDF3] text-[#027A48]" : "bg-[#EEF4FF] text-[#2554C7]"}`}>
      <i className={`ti ${incoming ? "ti-arrow-down-left" : "ti-arrow-up-right"} text-[11px]`} aria-hidden="true" />
      {incoming ? "ইনকামিং" : "আউটগোয়িং"}
    </span>
  );
}

/** Call-log arrow for a row (like a phone's call list): direction, coloured by the call's status. */
export function CallIcon({ status, direction, size = "text-[18px]" }) {
  const color = status === "answered" || status === "talking" ? "#12B76A" : status === "missed" ? "#F79009" : status === "calling" ? "#2554C7" : "#F04438";
  const icon = status === "missed" || status === "failed" ? "ti-phone-x" : direction === "in" ? "ti-phone-incoming" : "ti-phone-outgoing";
  return <i className={`qf-tone ti ${icon} ${size} flex-shrink-0`} style={{ "--tone": color }} aria-hidden="true" />;
}

export function StatusBadge({ status }) {
  const s = STATUS[status] || STATUS.failed;
  return (
    <span className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-[11px] font-bold ${s.cls}`}>
      <i className={`ti ${s.icon} text-[12px]`} aria-hidden="true" />{s.label}
    </span>
  );
}

export function Person({ name, image, sub }) {
  return (
    <div className="flex min-w-0 items-center gap-2">
      <ProfileAvatar name={name} imageUrl={image} className="h-8 w-8" />
      <div className="min-w-0">
        <div className="truncate font-semibold text-[#101828]">{name || "—"}</div>
        {sub && <div className="truncate text-[11px] text-[#98A2B3]">{sub}</div>}
      </div>
    </div>
  );
}

// eslint-disable-next-line no-unused-vars -- `icon` kept so callers need no change
export function Card({ title, icon, action, children, className = "" }) {
  return (
    <section className={`rounded-xl border border-[#E4E7EC] bg-white p-3 sm:p-4 ${className}`}>
      {(title || action) && (
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2 sm:mb-3">
          <h2 className="text-[14px] font-bold text-[#101828]">{title}</h2>
          {action}
        </div>
      )}
      {children}
    </section>
  );
}

export function Empty({ icon = "ti-phone", text }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 px-4 py-10 text-center text-[13px] text-[#667085]">
      <i className={`ti ${icon} text-[24px] text-[#D0D5DD]`} aria-hidden="true" />
      <span className="max-w-xs">{text}</span>
    </div>
  );
}

export function Loading() {
  return (
    <div className="flex min-h-[30vh] items-center justify-center" aria-busy="true" aria-live="polite">
      <div className="h-7 w-7 animate-spin rounded-full border-2 border-[#C7D7FE] border-t-[#2554C7] motion-reduce:animate-none" />
      <span className="sr-only">লোড হচ্ছে…</span>
    </div>
  );
}

export function ErrorNote({ text }) {
  if (!text) return null;
  return (
    <div role="alert" className="mb-3 rounded-lg bg-[#FEF3F2] px-3 py-2 text-[12.5px] text-[#B42318]">
      {text}
    </div>
  );
}
