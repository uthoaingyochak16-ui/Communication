import { Card } from "../ui.jsx";

// The building blocks of the AI এজেন্ট settings pages — one look everywhere:
//   Section   a titled card; title (+ one short hint) left, the card's buttons right
//   FieldRow  one setting: label + hint in a left column, the control on the right (stacks on a phone)
//   Toggle    an on/off setting: label + hint left, a switch right — the whole row is clickable
//   Switch    the switch itself
//   StatTile  one number with its label (and an optional trend / note)
// Motion: colour / transform only, 150–200 ms, off for people who ask for reduced motion.

const FOCUS = "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF] focus-visible:ring-offset-1";

export function Switch({ checked, onChange, disabled, label }) {
  return (
    <button type="button" role="switch" aria-checked={Boolean(checked)} aria-label={label} disabled={disabled}
      onClick={(e) => { e.preventDefault(); e.stopPropagation(); onChange?.(!checked); }}
      className={`relative inline-flex h-5 w-9 flex-shrink-0 items-center rounded-full motion-safe:transition-colors motion-safe:duration-200 disabled:cursor-not-allowed disabled:opacity-50 ${FOCUS} ${checked ? "bg-[#2554C7]" : "bg-[#D0D5DD]"}`}>
      <span className={`inline-block h-4 w-4 rounded-full bg-white shadow-sm motion-safe:transition-transform motion-safe:duration-200 ${checked ? "translate-x-[18px]" : "translate-x-0.5"}`} />
    </button>
  );
}

/** One on/off setting: label (+ one short hint) on the left, the switch on the right. */
export function Toggle({ label, hint, checked, onChange, disabled }) {
  return (
    <div onClick={() => !disabled && onChange(!checked)}
      className={`flex items-center justify-between gap-4 rounded-lg border px-3 py-2.5 motion-safe:transition-colors motion-safe:duration-150 ${checked ? "border-[#C7D7FE] bg-[#F5F8FF]" : "border-[#E4E7EC] bg-white"} ${disabled ? "opacity-60" : "cursor-pointer hover:border-[#B2CCFF]"}`}>
      <span className="min-w-0">
        <span className="block text-sm font-semibold text-[#101828]">{label}</span>
        {hint && <span className="mt-0.5 block text-xs leading-5 text-[#667085]">{hint}</span>}
      </span>
      <Switch checked={checked} onChange={onChange} disabled={disabled} label={typeof label === "string" ? label : undefined} />
    </div>
  );
}

/** A titled card: title (and one short hint) on the left, the card's own buttons on the right of the same row. */
export function Section({ title, hint, actions, icon, children, flush = false }) {
  return (
    <Card className="overflow-hidden">
      <div className="flex min-h-[3rem] flex-wrap items-center justify-between gap-x-3 gap-y-2 border-b border-[#F2F4F7] px-4 py-2.5">
        <div className="flex min-w-0 items-center gap-2.5">
          {icon && (
            <span className="flex h-7 w-7 flex-shrink-0 items-center justify-center rounded-lg bg-[#EEF4FF] text-[#2554C7]" aria-hidden="true">
              <i className={`ti ${icon}`} style={{ fontSize: 15 }} />
            </span>
          )}
          <div className="min-w-0">
            <h3 className="text-sm font-bold text-[#101828]">{title}</h3>
            {hint && <p className="mt-0.5 text-xs text-[#667085]">{hint}</p>}
          </div>
        </div>
        {actions && <div className="flex flex-shrink-0 flex-wrap items-center gap-2">{actions}</div>}
      </div>
      <div className={flush ? "" : "space-y-3 p-4"}>{children}</div>
    </Card>
  );
}

/** One setting inside a `flush` Section: label + hint in a left column, the control on the right. Rows get dividers. */
export function FieldRow({ label, hint, htmlFor, children, aside }) {
  return (
    <div className="grid gap-x-6 gap-y-1.5 border-b border-[#F2F4F7] px-4 py-3.5 last:border-b-0 sm:grid-cols-[minmax(0,15rem)_minmax(0,1fr)]">
      <div className="min-w-0 sm:pt-1.5">
        <label htmlFor={htmlFor} className="flex items-center gap-2 text-sm font-semibold text-[#101828]">{label}{aside}</label>
        {hint && <p className="mt-0.5 text-xs leading-5 text-[#667085]">{hint}</p>}
      </div>
      <div className="min-w-0">{children}</div>
    </div>
  );
}

/** One on/off row inside a `flush` Section (same columns as FieldRow, switch on the far right). */
export function SwitchRow({ label, hint, checked, onChange, disabled }) {
  return (
    <div className="flex items-center justify-between gap-4 border-b border-[#F2F4F7] px-4 py-3.5 last:border-b-0">
      <div className="min-w-0">
        <p className="text-sm font-semibold text-[#101828]">{label}</p>
        {hint && <p className="mt-0.5 text-xs leading-5 text-[#667085]">{hint}</p>}
      </div>
      <Switch checked={checked} onChange={onChange} disabled={disabled} label={typeof label === "string" ? label : undefined} />
    </div>
  );
}

const TONES = {
  blue: "text-[#1D3FA8]", teal: "text-[#067647]", amber: "text-[#B54708]", red: "text-[#B42318]", gray: "text-[#101828]",
};

/** One number: label above, the value large, an optional note (trend, share …) below. */
export function StatTile({ label, value, note, tone = "gray", icon }) {
  return (
    <div className="min-w-0 rounded-xl border border-[#E4E7EC] bg-white px-4 py-3">
      <p className="flex items-center gap-1.5 truncate text-xs font-medium text-[#667085]">
        {icon && <i className={`ti ${icon}`} aria-hidden="true" />}{label}
      </p>
      <p className={`mt-1 text-2xl font-bold tabular-nums leading-tight ${TONES[tone] || TONES.gray}`}>{value}</p>
      {note && <p className="mt-0.5 truncate text-[11px] text-[#98A2B3]">{note}</p>}
    </div>
  );
}

/** Small segmented tabs (2–5 choices). `items`: [[key, label]]. */
export function Segmented({ items, value, onChange, label }) {
  return (
    <div className="inline-flex max-w-full overflow-x-auto rounded-lg bg-[#F2F4F7] p-0.5" role="tablist" aria-label={label}>
      {items.map(([key, text]) => (
        <button key={key} type="button" role="tab" aria-selected={value === key} onClick={() => onChange(key)}
          className={`whitespace-nowrap rounded-md px-3 py-1.5 text-xs font-bold motion-safe:transition-colors motion-safe:duration-150 ${FOCUS} ${value === key ? "bg-white text-[#1D3FA8] shadow-sm" : "text-[#475467] hover:text-[#101828]"}`}>{text}</button>
      ))}
    </div>
  );
}
