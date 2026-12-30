import { Link } from "react-router-dom";
import MobileTabSelect from "./MobileTabSelect.jsx";

/**
 * One page header for the Social Inbox and AI এজেন্ট sections, so every page says the same three things in the
 * same place: which section you are in (eyebrow), what this page is (title + one line), and what its settings
 * affect (scope). `actions` sit on the right; `children` (usually the page's tabs) go underneath.
 */
const SECTION_TONE = {
  social: { label: "ইনবক্স", icon: "ti-brand-messenger", dot: "bg-[#2554C7]" },
  ai: { label: "AI এজেন্ট", icon: "ti-sparkles", dot: "bg-[#7A5AF8]" },
};

export default function SectionHeader({ section, group, title, description, scope, actions, children, className = "", compact = false }) {
  const tone = SECTION_TONE[section] || SECTION_TONE.ai;
  if (compact) {
    // one line: where / what, the page's purpose cut to one line (all of it on hover), actions on the right
    return (
      <header className={`flex-shrink-0 border-b border-[#EAECF0] pb-2 ${className}`}>
        <div className="flex min-w-0 items-center gap-3">
          <h1 className="flex-shrink-0 text-[15px] font-black leading-tight text-[#101828]">
            {group && <span className="font-semibold text-[#98A2B3]">{group} / </span>}{title}
          </h1>
          {description && (
            <p className="min-w-0 flex-1 truncate text-xs text-[#667085]" title={scope ? `${description} (প্রভাব: ${scope})` : description}>{description}</p>
          )}
          {actions && <div className="flex flex-shrink-0 items-center gap-2">{actions}</div>}
        </div>
        {children && <div className="mt-2">{children}</div>}
      </header>
    );
  }
  return (
    <header className={`flex-shrink-0 border-b border-[#EAECF0] pb-3 ${className}`}>
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5 text-[11px] font-bold text-[#667085]">
            <span className={`h-1.5 w-1.5 rounded-full ${tone.dot}`} aria-hidden="true" />
            <span>{tone.label}</span>
            {group && <><i className="ti ti-chevron-right text-[10px] text-[#98A2B3]" aria-hidden="true" /><span>{group}</span></>}
          </div>
          <h1 className="mt-0.5 text-[17px] font-black leading-tight tracking-tight text-[#101828] sm:text-lg">{title}</h1>
          {(description || scope) && (
            <p className="mt-0.5 max-w-3xl text-xs leading-relaxed text-[#667085]">
              {description}
              {scope && (
                <span className="ml-1.5 inline-flex items-center gap-1 whitespace-nowrap rounded-md bg-[#F2F4F7] px-1.5 py-px align-middle text-[10.5px] font-bold text-[#475467]">
                  <i className="ti ti-target-arrow text-[11px]" aria-hidden="true" />প্রভাব: {scope}
                </span>
              )}
            </p>
          )}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
      {children && <div className="mt-3">{children}</div>}
    </header>
  );
}

/** Underline tabs used by both sections. items: [{ key, label, short?, count?, hint? }] */
export function SectionTabs({ items, value, onChange, label = "পেজের অংশ", variant = "underline" }) {
  return (
    <>
    {/* a phone: one dropdown (every option visible, no sideways scroll) */}
    <MobileTabSelect className="sm:hidden" items={items} value={value} onChange={onChange} label={label} />
    <div className="-mx-1 hidden overflow-x-auto px-1 sm:block" role="tablist" aria-label={label}>
      <div className={variant === "pill"
        ? "flex max-w-full flex-wrap gap-0.5 rounded-2xl bg-[#F2F4F7] p-0.5"
        : "flex w-max gap-4 sm:gap-5"}>
        {items.map((t) => {
          const on = t.key === value;
          return (
            <button key={t.key} type="button" role="tab" aria-selected={on} onClick={() => onChange(t.key)}
              title={t.hint && t.count ? `${t.count} ${t.hint}` : t.hint}
              className={variant === "pill"
                ? `inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-3 py-1 text-[13px] font-bold transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF] ${
                  on ? "bg-white text-[#1D3FA8] shadow-sm" : "text-[#667085] hover:text-[#101828]"}`
                : `relative -mb-3 inline-flex items-center gap-1.5 whitespace-nowrap border-b-2 pb-2.5 pt-0.5 text-[13px] font-bold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF] ${
                  on ? "border-[#2554C7] text-[#1D3FA8]" : "border-transparent text-[#667085] hover:border-[#D0D5DD] hover:text-[#101828]"}`}>
              {t.short ? <><span className="sm:hidden">{t.short}</span><span className="hidden sm:inline">{t.label}</span></> : t.label}
              {t.count > 0 && (
                <span className={`min-w-[1.15rem] rounded-full px-1.5 text-center text-[10px] font-bold leading-4 ${on ? "bg-[#2554C7] text-white" : variant === "pill" ? "bg-[#E4E7EC] text-[#475467]" : "bg-[#D92D20] text-white"}`}>
                  {t.count > 99 ? "99+" : t.count}
                </span>
              )}
            </button>
          );
        })}
      </div>
    </div>
    </>
  );
}

/** A quiet line pointing to where a related feature lives (instead of copying it here). */
export function ContextLink({ to, icon = "ti-arrow-up-right", children }) {
  return (
    <Link to={to}
      className="inline-flex items-center gap-1 rounded-lg border border-[#E4E7EC] bg-white px-2.5 py-1.5 text-xs font-bold text-[#344054] transition-colors hover:border-[#84ADFF] hover:text-[#1D3FA8]">
      <i className={`ti ${icon} text-[14px]`} aria-hidden="true" />{children}
    </Link>
  );
}
