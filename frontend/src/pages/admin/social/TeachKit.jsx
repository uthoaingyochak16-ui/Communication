import { useId } from "react";
import MobileTabSelect from "../../../components/MobileTabSelect.jsx";
import { INPUT } from "../ui.jsx";
import { FOCUS, bn } from "./teachUtil.js";

// One look for every page under AI এজেন্ট → AI-কে শেখানো (user's request 18 Dec 2026: "text, content-er alignment
// thik na, UI/UX thik nai"). Every page is built the same way:
//   TeachHeader   top row: the main button(s) on the right + figures (no title / description card any more)
//                 (under the text on a phone), optional small status figures in a row below
//   TeachLayout   the work (lists) on the left; status + settings on the right from xl — below the work on smaller
//                 screens, so the work always comes first
//   TeachTabs     one tab row (with counts) — never two rows of pills on top of each other
//   Panel         a titled card for the side column (or a section of the main column)
//   EmptyState    icon + one line of what it means + what to do next
//   Field / NumberField   label always above the control (one column, nothing drifts), unit inside the box
//   LabeledText   "label: text" blocks whose labels sit in one fixed-width column, so every text starts at one line
//   IconAction    an icon button with a name for screen readers + a tooltip; 44 px on a phone, 36 px with a mouse
// Motion: colours only, 150 ms, off for people who ask for reduced motion.


/** Top row of an AI-কে শেখানো page: its buttons (right) and figures. No title / description card (user, 18 Dec 2026:
 *  "ai ke sekhan sub section e erokom joto top bar sob remove kore daw") — the menu already names the page.
 *  Renders nothing when the page has no buttons, figures or notes. */
export function TeachHeader({ actions, stats, children }) {
  const hasStats = stats?.length > 0;
  if (!actions && !hasStats && !children) return null;
  return (
    <div className="space-y-3">
      {actions && <div className="flex flex-wrap items-center justify-end gap-2">{actions}</div>}
      {hasStats && (
        <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          {stats.map((s) => (
            <div key={s.label} className="min-w-0 rounded-xl border border-[#EAECF0] bg-white px-3 py-2">
              <dt className="truncate text-[11px] font-medium text-[#667085]">{s.label}</dt>
              <dd className={`mt-0.5 text-lg font-bold tabular-nums leading-6 ${s.tone || "text-[#101828]"}`}>{s.value}</dd>
            </div>
          ))}
        </dl>
      )}
      {children}
    </div>
  );
}

export function TeachLayout({ main, side }) {
  if (!side) return <div className="min-w-0 space-y-3">{main}</div>;
  return (
    <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_22rem]">
      <div className="min-w-0 space-y-3">{main}</div>
      <aside className="min-w-0 space-y-3 xl:sticky xl:top-0">{side}</aside>
    </div>
  );
}

/** One row of tabs. `tabs`: [{key, label, count?, icon?}]. Scrolls sideways on a phone instead of wrapping. */
export function TeachTabs({ tabs, value, onChange, label }) {
  const hasCount = (t) => t.count !== undefined && t.count !== null;
  return (
    <>
    {/* a phone: the same section switcher as every other section (components/MobileTabSelect.jsx) */}
    <MobileTabSelect className="sm:hidden" label={label} value={value} onChange={onChange}
      items={tabs.map((t) => ({ key: t.key, icon: t.icon, label: hasCount(t) ? `${t.label} (${bn(t.count)})` : t.label }))} />
    <div className="hidden overflow-x-auto [scrollbar-width:none] sm:block [&::-webkit-scrollbar]:hidden">
      <div className="flex min-w-max gap-1 border-b border-[#EAECF0]" role="tablist" aria-label={label}>
        {tabs.map((t) => {
          const on = value === t.key;
          return (
            <button key={t.key} type="button" role="tab" aria-selected={on} onClick={() => onChange(t.key)}
              className={`-mb-px inline-flex min-h-[44px] items-center gap-2 border-b-2 px-3 text-[13px] font-semibold motion-safe:transition-colors motion-safe:duration-150 sm:min-h-[40px] ${FOCUS} ${
                on ? "border-[#2554C7] text-[#1D3FA8]" : "border-transparent text-[#475467] hover:border-[#D0D5DD] hover:text-[#101828]"}`}>
              {t.icon && <i className={`ti ${t.icon} text-base`} aria-hidden="true" />}
              {t.label}
              {t.count !== undefined && t.count !== null && (
                <span className={`rounded-full px-1.5 py-px text-[11px] tabular-nums ${on ? "bg-[#EEF4FF] text-[#1D3FA8]" : "bg-[#F2F4F7] text-[#475467]"}`}>{bn(t.count)}</span>
              )}
            </button>
          );
        })}
      </div>
    </div>
    </>
  );
}

export function Panel({ title, icon, hint, actions, children, flush = false }) {
  return (
    <section className="overflow-hidden rounded-2xl border border-[#E4E7EC] bg-white">
      {(title || actions) && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#F2F4F7] px-4 py-3">
          <div className="flex min-w-0 items-center gap-2">
            {icon && <i className={`ti ${icon} text-base text-[#2554C7]`} aria-hidden="true" />}
            <div className="min-w-0">
              <h3 className="text-sm font-bold text-[#101828]">{title}</h3>
              {hint && <p className="mt-0.5 text-xs leading-5 text-[#667085]">{hint}</p>}
            </div>
          </div>
          {actions && <div className="flex flex-shrink-0 items-center gap-2">{actions}</div>}
        </div>
      )}
      <div className={flush ? "" : "space-y-3 p-4"}>{children}</div>
    </section>
  );
}

export function EmptyState({ icon = "ti-inbox", title, text, action }) {
  return (
    <div className="flex flex-col items-center rounded-2xl border border-dashed border-[#D0D5DD] bg-white px-6 py-10 text-center">
      <span className="flex h-12 w-12 items-center justify-center rounded-full bg-[#F2F4F7] text-[#667085]" aria-hidden="true">
        <i className={`ti ${icon} text-2xl`} />
      </span>
      <p className="mt-3 text-sm font-semibold text-[#101828]">{title}</p>
      {text && <p className="mt-1 max-w-md text-[13px] leading-5 text-[#667085]">{text}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function Loading({ text = "লোড হচ্ছে…" }) {
  return (
    <div className="flex items-center justify-center gap-2 rounded-2xl border border-[#E4E7EC] bg-white px-4 py-10 text-sm text-[#667085]" role="status">
      <i className="ti ti-loader-2 animate-spin" aria-hidden="true" />{text}
    </div>
  );
}

/** A note after an action (saved / sent …) — green, read out by screen readers. */
export function Notice({ children, tone = "ok" }) {
  if (!children) return null;
  const look = tone === "ok" ? "bg-[#ECFDF3] text-[#067647]" : "bg-[#FFFAEB] text-[#B54708]";
  return (
    <p role="status" className={`flex items-start gap-2 rounded-xl px-3 py-2 text-[13px] font-medium ${look}`}>
      <i className={`ti ${tone === "ok" ? "ti-circle-check" : "ti-info-circle"} mt-0.5`} aria-hidden="true" />{children}
    </p>
  );
}

/** Label above, the control below, an optional hint under the label — the same in every form of the section. */
export function Field({ label, hint, children, htmlFor }) {
  return (
    <div className="min-w-0">
      <label htmlFor={htmlFor} className="block text-[13px] font-semibold text-[#344054]">{label}</label>
      {hint && <p className="mt-0.5 text-xs leading-5 text-[#667085]">{hint}</p>}
      <div className="mt-1.5">{children}</div>
    </div>
  );
}

/** A number with its unit inside the box ("২৪ | ঘণ্টা"). */
export function NumberField({ label, hint, value, onChange, min, max, unit, disabled }) {
  const id = useId();
  return (
    <Field label={label} hint={hint} htmlFor={id}>
      <div className={`flex h-10 items-stretch overflow-hidden rounded-lg border border-[#D0D5DD] bg-white focus-within:border-[#2554C7] focus-within:ring-2 focus-within:ring-[#EEF4FF] ${disabled ? "bg-[#F9FAFB]" : ""}`}>
        <input id={id} type="number" inputMode="numeric" min={min} max={max} value={value} disabled={disabled}
          onChange={(e) => onChange(Number(e.target.value))}
          className="min-w-0 flex-1 bg-transparent px-3 text-sm tabular-nums text-[#101828] outline-none disabled:text-[#667085]" />
        {unit && <span className="flex items-center border-l border-[#EAECF0] bg-[#F9FAFB] px-3 text-xs font-medium text-[#475467]">{unit}</span>}
      </div>
    </Field>
  );
}

export function TextArea({ label, hint, value, onChange, rows = 3, disabled, placeholder }) {
  const id = useId();
  return (
    <Field label={label} hint={hint} htmlFor={id}>
      <textarea id={id} rows={rows} value={value || ""} disabled={disabled} placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)} className={`${INPUT} leading-6`} />
    </Field>
  );
}

/** Label + text rows with the labels in one column (stacked on a phone). `rows`: [[label, node]] — empty ones skipped. */
export function LabeledText({ rows }) {
  const shown = rows.filter(([, v]) => v !== null && v !== undefined && v !== "" && v !== false);
  if (!shown.length) return null;
  return (
    <dl className="grid gap-x-4 gap-y-1.5 text-[13px] leading-6 sm:grid-cols-[7.5rem_minmax(0,1fr)]">
      {shown.map(([label, value]) => (
        <div key={label} className="contents">
          <dt className="pt-px text-xs font-semibold text-[#667085] sm:text-right sm:leading-6">{label}</dt>
          <dd className="min-w-0 whitespace-pre-line break-words text-[#101828]">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

const ICON_TONES = {
  gray: "text-[#475467] hover:bg-[#F2F4F7] hover:text-[#101828]",
  red: "text-[#B42318] hover:bg-[#FEF3F2]",
  teal: "text-[#067647] hover:bg-[#ECFDF3]",
  blue: "text-[#2554C7] hover:bg-[#EEF4FF]",
};

export function IconAction({ icon, label, onClick, tone = "gray", disabled }) {
  return (
    <button type="button" onClick={onClick} disabled={disabled} aria-label={label} title={label}
      className={`inline-flex h-11 w-11 items-center justify-center rounded-lg motion-safe:transition-colors motion-safe:duration-150 disabled:cursor-not-allowed disabled:opacity-40 sm:h-9 sm:w-9 ${ICON_TONES[tone]} ${FOCUS}`}>
      <i className={`ti ${icon} text-lg`} aria-hidden="true" />
    </button>
  );
}

/** A search box for a list (filters in the browser). */
export function SearchBox({ value, onChange, placeholder = "খুঁজুন…", label = "তালিকায় খুঁজুন" }) {
  return (
    <div className="relative min-w-0 flex-1 sm:max-w-xs">
      <i className="ti ti-search pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[#98A2B3]" aria-hidden="true" />
      <input type="search" value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} aria-label={label}
        className={`${INPUT} h-10 pl-9`} />
    </div>
  );
}

/** Small round filter buttons (সব / চালু / বন্ধ …) with counts. `items`: [[key, label, count]]. */
export function FilterChips({ items, value, onChange, label }) {
  return (
    <div className="flex flex-wrap gap-1.5" role="group" aria-label={label}>
      {items.map(([key, text, count]) => {
        const on = value === key;
        return (
          <button key={key} type="button" aria-pressed={on} onClick={() => onChange(key)}
            className={`inline-flex min-h-[36px] items-center gap-1.5 rounded-full border px-3 text-xs font-semibold motion-safe:transition-colors motion-safe:duration-150 ${FOCUS} ${
              on ? "border-[#2554C7] bg-[#EEF4FF] text-[#1D3FA8]" : "border-[#E4E7EC] bg-white text-[#475467] hover:border-[#D0D5DD]"}`}>
            {text}{count !== undefined && <span className="tabular-nums opacity-80">{bn(count)}</span>}
          </button>
        );
      })}
    </div>
  );
}
