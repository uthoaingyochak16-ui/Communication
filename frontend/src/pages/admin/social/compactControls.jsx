import { useState } from "react";

// Small, dense controls for the Social Inbox list pages (leads, post comments): one 32px-high toolbar row.

const FIELD =
  "h-8 rounded-lg border border-[#D0D5DD] bg-white text-xs font-semibold text-[#344054] outline-none transition " +
  "hover:border-[#98A2B3] focus:border-[#2554C7] focus:ring-2 focus:ring-[#EEF4FF]";

/** A compact dropdown: optional leading icon, its own chevron, highlighted while a filter is chosen. */
export function MiniSelect({ value, onChange, options, icon, label, className = "" }) {
  const active = value !== "" && value !== undefined && value !== null;
  return (
    <label className={`relative inline-flex flex-shrink-0 items-center ${className}`}>
      <span className="sr-only">{label}</span>
      {icon && <i className={`ti ${icon} pointer-events-none absolute left-2.5 text-sm ${active ? "text-[#2554C7]" : "text-[#98A2B3]"}`} aria-hidden="true" />}
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        aria-label={label}
        className={`${FIELD} w-full cursor-pointer appearance-none pr-7 ${icon ? "pl-8" : "pl-2.5"} ${active ? "border-[#84ADFF] bg-[#F5F8FF] text-[#17368F]" : ""}`}
      >
        {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
      <i className="ti ti-chevron-down pointer-events-none absolute right-2 text-xs text-[#98A2B3]" aria-hidden="true" />
    </label>
  );
}

export function SearchBox({ value, onChange, placeholder, className = "" }) {
  return (
    <label className={`relative inline-flex min-w-0 items-center ${className}`}>
      <i className="ti ti-search pointer-events-none absolute left-2.5 text-sm text-[#98A2B3]" aria-hidden="true" />
      <input type="search" value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} aria-label={placeholder}
        className={`${FIELD} w-full pl-8 pr-2.5 font-normal placeholder:text-[#98A2B3]`} />
    </label>
  );
}

/** Pill tabs with counts, e.g. নতুন 6 · উত্তর দেওয়া 4. */
export function Segmented({ items, value, onChange }) {
  return (
    <div className="inline-flex h-8 flex-shrink-0 items-center rounded-lg bg-[#F2F4F7] p-0.5">
      {items.map((it) => (
        <button
          key={it.value || "all"}
          type="button"
          title={it.hint}
          onClick={() => onChange(it.value)}
          className={`inline-flex h-7 items-center gap-1 rounded-md px-2.5 text-xs font-bold transition ${value === it.value ? "bg-white text-[#2554C7] shadow-sm" : "text-[#667085] hover:text-[#101828]"}`}
        >
          {it.label}
          {it.count != null && (
            <span className={`rounded-full px-1.5 text-[10px] leading-4 ${it.alert && it.count ? "bg-[#F79009] text-white" : value === it.value ? "bg-[#EEF4FF] text-[#2554C7]" : "bg-[#E4E7EC] text-[#475467]"}`}>{it.count}</span>
          )}
        </button>
      ))}
    </div>
  );
}

const ICON_TONES = {
  gray: "text-[#667085] hover:bg-[#F2F4F7] hover:text-[#101828]",
  blue: "text-[#2554C7] hover:bg-[#EEF4FF]",
  teal: "text-[#0E9384] hover:bg-[#E6F7F5]",
  red: "text-[#D92D20] hover:bg-[#FEF3F2]",
};

/** A 28px square icon button for row actions. */
export function IconBtn({ icon, title, onClick, tone = "gray", disabled = false }) {
  return (
    <button type="button" title={title} aria-label={title} onClick={onClick} disabled={disabled}
      className={`inline-flex h-7 w-7 items-center justify-center rounded-md text-[15px] transition disabled:cursor-not-allowed disabled:opacity-40 ${ICON_TONES[tone]}`}>
      <i className={`ti ${icon}`} aria-hidden="true" />
    </button>
  );
}

/** A compact text button for the toolbar (same 32px height as the fields). */
export function ToolBtn({ icon, children, onClick, disabled = false, variant = "outline", title }) {
  const tones = {
    outline: "border border-[#D0D5DD] bg-white text-[#344054] hover:border-[#84ADFF] hover:bg-[#F5F8FF]",
    primary: "bg-[#2554C7] text-white hover:bg-[#17368F]",
    teal: "bg-[#0E9384] text-white hover:bg-[#107569]",
  };
  return (
    <button type="button" onClick={onClick} disabled={disabled} title={title}
      className={`inline-flex h-8 flex-shrink-0 items-center gap-1.5 rounded-lg px-3 text-xs font-bold transition disabled:cursor-not-allowed disabled:opacity-50 ${tones[variant]}`}>
      {icon && <i className={`ti ${icon} text-sm`} aria-hidden="true" />}{children}
    </button>
  );
}

/** Filters that fold away on a phone: there a "ফিল্টার (n)" button opens them; on wider screens they stay in
 *  the toolbar row as they are. `count` = how many filters are set. */
export function MobileFilters({ count = 0, children }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open}
        className={`inline-flex h-8 flex-shrink-0 items-center gap-1 rounded-lg border px-2.5 text-xs font-bold sm:hidden ${count ? "border-[#84ADFF] bg-[#F5F8FF] text-[#17368F]" : "border-[#D0D5DD] bg-white text-[#344054]"}`}>
        <i className="ti ti-adjustments-horizontal text-sm" aria-hidden="true" />ফিল্টার{count ? ` (${count})` : ""}
        <i className={`ti ${open ? "ti-chevron-up" : "ti-chevron-down"} text-xs`} aria-hidden="true" />
      </button>
      <div className={`${open ? "flex" : "hidden"} w-full flex-wrap gap-1.5 sm:contents`}>{children}</div>
    </>
  );
}
