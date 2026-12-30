import { useEffect } from "react";
import { INPUT } from "../ui.jsx";

/** A centred card over a blurred page (Esc / backdrop / ✕ close it). */
export function PopCard({ title, subtitle, icon = "ti-user", iconClass = "bg-[#2554C7]", onClose, busy = false, footer, children, width = "max-w-2xl" }) {
  useEffect(() => {
    const onKey = (event) => event.key === "Escape" && !busy && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, busy]);
  return (
    <div className="fixed inset-0 z-[70] flex items-center justify-center bg-[#101828]/40 p-3 backdrop-blur-sm sm:p-6"
      onMouseDown={(event) => event.target === event.currentTarget && !busy && onClose()}>
      <div role="dialog" aria-modal="true" aria-label={title}
        className={`flex max-h-[92vh] w-full ${width} flex-col overflow-hidden rounded-2xl bg-white shadow-2xl ring-1 ring-black/5`}>
        <div className="flex items-center gap-3 border-b border-[#F2F4F7] px-5 py-3.5">
          <span className={`flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-xl text-white ${iconClass}`}>
            <i className={`ti ${icon} text-lg`} aria-hidden="true" />
          </span>
          <div className="min-w-0 flex-1">
            <h3 className="truncate text-base font-black text-[#101828]">{title}</h3>
            {subtitle && <p className="truncate text-xs text-[#667085]">{subtitle}</p>}
          </div>
          <button type="button" onClick={onClose} disabled={busy} aria-label="বন্ধ করুন"
            className="rounded-lg p-1.5 text-[#667085] transition hover:bg-[#F2F4F7] hover:text-[#101828]">
            <i className="ti ti-x text-lg" aria-hidden="true" />
          </button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">{children}</div>
        {footer && <div className="flex flex-wrap items-center justify-end gap-2 border-t border-[#F2F4F7] bg-[#FCFCFD] px-5 py-3">{footer}</div>}
      </div>
    </div>
  );
}

/** Red ✱ after the label of a field a complete lead needs (set in লিডের শর্ত). */
export function RequiredMark() {
  return <span className="ml-0.5 text-[#D92D20]" title="সম্পূর্ণ লিডের জন্য দরকার">*</span>;
}

/** A switch with a label, e.g. to show / hide a group of fields. */
export function Switch({ checked, onChange, label, onColor = "bg-[#2554C7]" }) {
  return (
    <button type="button" role="switch" aria-checked={checked} onClick={() => onChange(!checked)}
      className="inline-flex items-center gap-2 text-xs font-bold text-[#344054]">
      <span className={`relative h-5 w-9 rounded-full transition ${checked ? onColor : "bg-[#D0D5DD]"}`}>
        <span className={`absolute top-0.5 h-4 w-4 rounded-full bg-white shadow transition ${checked ? "left-[18px]" : "left-0.5"}`} />
      </span>
      {label}
    </button>
  );
}

/** A small "স্বয়ংক্রিয়" tag next to a label whose value was filled in automatically. */
export function AutoTag({ show }) {
  if (!show) return null;
  return <span className="ml-1 rounded bg-[#E6F7F5] px-1 py-px text-[9px] font-bold text-[#0B6E63]" title="তথ্য / কথোপকথন থেকে স্বয়ংক্রিয়ভাবে এসেছে">স্বয়ংক্রিয়</span>;
}

/** Labelled inputs in a two-column grid. `values[key]`, `onChange(key, value)`. */
export function FieldGrid({ fields, values, onChange, auto = [], required = [] }) {
  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
      {fields.map((f) => (
        <label key={f.key} className={`block text-xs font-bold text-[#344054] ${f.wide ? "sm:col-span-2" : ""}`}>
          {f.label}{required.includes(f.key) && <RequiredMark />}<AutoTag show={auto.includes(f.key)} />
          {f.options ? (
            <select className={`${INPUT} mt-1`} value={values[f.key] || ""} onChange={(e) => onChange(f.key, e.target.value)}>
              {f.options.map((o) => <option key={o} value={o}>{o || "—"}</option>)}
            </select>
          ) : f.textarea ? (
            <textarea className={`${INPUT} mt-1 min-h-[4.5rem]`} maxLength={4000} value={values[f.key] || ""} placeholder={f.placeholder}
              onChange={(e) => onChange(f.key, e.target.value)} />
          ) : (
            <input type={f.type || "text"} className={`${INPUT} mt-1`} maxLength={300} value={values[f.key] || ""} placeholder={f.placeholder}
              onChange={(e) => onChange(f.key, e.target.value)} />
          )}
        </label>
      ))}
    </div>
  );
}

/** Fields the staff add themselves: [{label, value}] rows with remove, plus "নতুন ফিল্ড". */
export function ExtraFields({ items, onChange }) {
  const set = (index, patch) => onChange(items.map((item, i) => (i === index ? { ...item, ...patch } : item)));
  return (
    <div className="space-y-2">
      {items.map((item, index) => (
        <div key={index} className="flex items-start gap-2">
          <input className={`${INPUT} w-36 flex-shrink-0 font-semibold sm:w-44`} maxLength={60} placeholder="ফিল্ডের নাম" value={item.label}
            onChange={(e) => set(index, { label: e.target.value })} aria-label="ফিল্ডের নাম" />
          <input className={`${INPUT} min-w-0 flex-1`} maxLength={1000} placeholder="মান" value={item.value}
            onChange={(e) => set(index, { value: e.target.value })} aria-label={`${item.label || "ফিল্ড"}-এর মান`} />
          <button type="button" onClick={() => onChange(items.filter((_, i) => i !== index))} title="ফিল্ড সরান" aria-label="ফিল্ড সরান"
            className="inline-flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-lg text-[#D92D20] hover:bg-[#FEF3F2]">
            <i className="ti ti-trash" aria-hidden="true" />
          </button>
        </div>
      ))}
      {items.length < 30 && (
        <button type="button" onClick={() => onChange([...items, { label: "", value: "" }])}
          className="inline-flex items-center gap-1.5 rounded-lg border border-dashed border-[#84ADFF] px-3 py-1.5 text-xs font-bold text-[#2554C7] hover:bg-[#F5F8FF]">
          <i className="ti ti-plus" aria-hidden="true" /> নতুন ফিল্ড যোগ করুন
        </button>
      )}
    </div>
  );
}

/** Shown when a form opened with a saved draft: the unfinished text came back; "বাতিল" throws it away. */
export function DraftNotice({ show, onDiscard }) {
  if (!show) return null;
  return (
    <div className="mb-3 flex items-center justify-between gap-2 rounded-lg bg-[#F5F8FF] px-3 py-1.5 text-[11px] font-semibold text-[#17368F]">
      <span><i className="ti ti-file-pencil mr-1" aria-hidden="true" />আগের অসমাপ্ত লেখা (খসড়া) ফিরিয়ে আনা হয়েছে</span>
      {onDiscard && <button type="button" onClick={onDiscard} className="text-[#667085] underline hover:text-[#101828]">খসড়া বাতিল</button>}
    </div>
  );
}

export function SectionTitle({ icon, children, hint }) {
  return (
    <div className="mb-2 mt-1">
      <h4 className="flex items-center gap-1.5 text-xs font-black uppercase tracking-wide text-[#475467]">
        <i className={`ti ${icon} text-sm text-[#98A2B3]`} aria-hidden="true" />{children}
      </h4>
      {hint && <p className="mt-0.5 text-[11px] text-[#98A2B3]">{hint}</p>}
    </div>
  );
}
