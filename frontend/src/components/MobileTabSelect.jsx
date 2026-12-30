import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";

/**
 * The section switcher of a phone (every section: AI এজেন্ট, ইনবক্স, করণীয়, SectionHeader pages …).
 * ONE button on top (user, 18 Dec 2026): icon tile, "group › n/N" in small letters over the current part's name, a round
 * ⌄ on the right (red dot when another part has something new). Tapping it opens every part — a bottom sheet on a phone
 * (grabber, title, close, search when > 8, group headings, 48 px rows, current ticked), a popover list on wide screens.
 * items: [{ key, label, group?, count?, icon? }]
 */

const bnNum = (n) => String(n ?? 0).replace(/\d/g, (d) => "০১২৩৪৫৬৭৮৯"[d]);
const badge = (n) => (n > 99 ? "৯৯+" : bnNum(n));
const FOCUS = "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF] focus-visible:ring-offset-1";

export function useIsPhone() {
  const query = "(max-width: 767px)";
  const [phone, setPhone] = useState(() => typeof window !== "undefined" && window.matchMedia?.(query).matches);
  useEffect(() => {
    const mq = window.matchMedia?.(query);
    if (!mq) return undefined;
    const on = () => setPhone(mq.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return phone;
}

function OptionList({ items, value, onPick, query }) {
  const q = query.trim().toLowerCase();
  const shown = q ? items.filter((t) => `${t.group || ""} ${t.label}`.toLowerCase().includes(q)) : items;
  if (!shown.length) return <p className="px-4 py-8 text-center text-sm text-[#667085]">কিছু পাওয়া যায়নি</p>;
  const groups = [];
  shown.forEach((t) => {
    const name = t.group || "";
    const last = groups[groups.length - 1];
    if (last && last.name === name) last.items.push(t); else groups.push({ name, items: [t] });
  });
  return groups.map((g) => (
    <div key={g.name || "_"} role="group" aria-label={g.name || undefined} className="pb-1">
      {g.name && <p className="sticky top-0 z-[1] bg-white px-3 pb-1 pt-3 text-[11px] font-bold uppercase tracking-wide text-[#667085]">{g.name}</p>}
      {g.items.map((t) => {
        const on = t.key === value;
        return (
          <button key={t.key} type="button" role="option" aria-selected={on} onClick={() => onPick(t.key)}
            className={`flex min-h-[48px] w-full items-center gap-3 rounded-xl px-3 text-left text-[15px] motion-safe:transition-colors motion-safe:duration-150 ${FOCUS} ${
              on ? "bg-[#EEF4FF] font-bold text-[#1D3FA8]" : "font-medium text-[#344054] active:bg-[#F2F4F7] md:hover:bg-[#F9FAFB]"}`}>
            {t.icon && (
              <span className={`flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-lg ${on ? "bg-white text-[#2554C7]" : "bg-[#F2F4F7] text-[#475467]"}`} aria-hidden="true">
                <i className={`ti ${t.icon} text-[17px]`} />
              </span>
            )}
            <span className="min-w-0 flex-1 break-words leading-5">{t.label}</span>
            {t.count > 0 && (
              <span className={`rounded-full px-2 py-0.5 text-[11px] font-bold leading-4 text-white ${on ? "bg-[#2554C7]" : "bg-[#D92D20]"}`}>{badge(t.count)}</span>
            )}
            {on && <i className="ti ti-check text-lg text-[#2554C7]" aria-hidden="true" />}
          </button>
        );
      })}
    </div>
  ));
}

function Sheet({ title, items, value, onPick, onClose }) {
  const [query, setQuery] = useState("");
  const panel = useRef(null);
  const many = items.length > 8;
  useEffect(() => {
    const esc = (e) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", esc);
    const old = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    // the current part in view, focus inside the sheet
    const current = panel.current?.querySelector('[aria-selected="true"]');
    current?.scrollIntoView({ block: "center" });
    (many ? panel.current?.querySelector("input") : current)?.focus({ preventScroll: true });
    return () => { document.removeEventListener("keydown", esc); document.body.style.overflow = old; };
  }, [onClose, many]);
  return createPortal(
    <div className="fixed inset-0 z-[80] flex flex-col justify-end" role="dialog" aria-modal="true" aria-label={title}>
      <button type="button" aria-label="বন্ধ করুন" tabIndex={-1} onClick={onClose}
        className="absolute inset-0 bg-[#101828]/45 motion-safe:animate-[qf-pop-fade_150ms_ease-out]" />
      <div ref={panel}
        className={`relative flex ${many ? "h-[82vh]" : "max-h-[82vh]"} flex-col rounded-t-3xl bg-white pb-[max(0.75rem,env(safe-area-inset-bottom))] shadow-2xl motion-safe:animate-[qf-pop-up_220ms_cubic-bezier(0.2,0.8,0.2,1)]`}>
        <div className="flex justify-center pt-2.5" aria-hidden="true"><span className="h-1.5 w-10 rounded-full bg-[#D0D5DD]" /></div>
        <div className="flex items-center justify-between gap-3 px-4 pb-2 pt-1.5">
          <div className="min-w-0">
            <h2 className="truncate text-base font-bold text-[#101828]">{title}</h2>
            <p className="text-xs text-[#667085]">{bnNum(items.length)}টি অংশ — যেটিতে যেতে চান সেটি চাপুন</p>
          </div>
          <button type="button" onClick={onClose} aria-label="বন্ধ করুন"
            className={`flex h-11 w-11 flex-shrink-0 items-center justify-center rounded-full bg-[#F2F4F7] text-[#475467] active:bg-[#EAECF0] ${FOCUS}`}>
            <i className="ti ti-x text-xl" aria-hidden="true" />
          </button>
        </div>
        {many && (
          <div className="px-4 pb-2">
            <div className="relative">
              <i className="ti ti-search pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-lg text-[#98A2B3]" aria-hidden="true" />
              <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="অংশ খুঁজুন…" aria-label="অংশ খুঁজুন"
                className="h-11 w-full rounded-xl border border-[#D0D5DD] bg-[#F9FAFB] pl-10 pr-3 text-[15px] text-[#101828] outline-none focus:border-[#2554C7] focus:bg-white focus:ring-2 focus:ring-[#EEF4FF]" />
            </div>
          </div>
        )}
        <div role="listbox" aria-label={title} className="min-h-0 flex-1 overflow-y-auto overscroll-contain border-t border-[#F2F4F7] px-2 pt-1">
          <OptionList items={items} value={value} onPick={onPick} query={query} />
        </div>
      </div>
    </div>,
    document.body,
  );
}

export default function MobileTabSelect({ items, value, onChange, label = "অংশ বাছাই", className = "", buttonClassName = "", variant = "button", title = "" }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  const phone = useIsPhone();
  const current = items.find((t) => t.key === value) || items[0];
  const others = useMemo(() => items.reduce((n, t) => n + (t.key !== current?.key && t.count > 0 ? t.count : 0), 0), [items, current]);

  useEffect(() => {  // the popover (wide screens) closes on a tap outside / Escape; the sheet handles its own
    if (!open || phone) return undefined;
    const close = (e) => { if (!ref.current?.contains(e.target)) setOpen(false); };
    const esc = (e) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("pointerdown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("pointerdown", close); document.removeEventListener("keydown", esc); };
  }, [open, phone]);

  if (!current) return null;
  const pick = (key) => { setOpen(false); if (key !== current.key) onChange(key); };
  const sheet = open && (phone ? (
    <Sheet title={label} items={items} value={current.key} onPick={pick} onClose={() => setOpen(false)} />
  ) : (
    <div role="listbox" aria-label={label}
      className="absolute left-0 right-0 top-full z-40 mt-1.5 max-h-[60vh] overflow-y-auto rounded-2xl border border-[#E4E7EC] bg-white p-1.5 shadow-xl motion-safe:animate-[qf-pop-fade_120ms_ease-out]">
      <OptionList items={items} value={current.key} onPick={pick} query="" />
    </div>
  ));

  // variant "title" (user, 18 Dec 2026: "ekdom notun idea"): the switcher IS the page title in the phone's top bar —
  // no separate row under it. Small line: section · group; big line: the part's name with a ⌄ right after it.
  if (variant === "title") {
    return (
      <div className={`relative min-w-0 ${className}`}>
        <button type="button" onClick={() => setOpen((v) => !v)} aria-haspopup="dialog" aria-expanded={open}
          aria-label={`${label}: ${current.label}। সব অংশ দেখতে চাপুন`}
          className={`flex h-11 w-full min-w-0 flex-col items-start justify-center rounded-xl px-2 text-left motion-safe:transition-colors motion-safe:duration-150 ${FOCUS} ${
            open ? "bg-[#EEF4FF]" : "active:bg-[#F2F4F7]"}`}>
          <span className="flex max-w-full items-center gap-1 truncate text-[11px] font-semibold leading-4 text-[#667085]">
            {title && <span className="truncate">{title}</span>}
            {title && current.group && <span className="text-[#D0D5DD]" aria-hidden="true">/</span>}
            {current.group && <span className="truncate text-[#2554C7]">{current.group}</span>}
          </span>
          <span className="flex max-w-full items-center gap-1">
            <span className="truncate text-[15px] font-bold leading-5 text-[#101828]">{current.label}</span>
            <span className={`relative flex h-5 w-5 flex-shrink-0 items-center justify-center rounded-md motion-safe:transition-colors ${open ? "bg-[#2554C7] text-white" : "bg-[#EEF4FF] text-[#2554C7]"}`} aria-hidden="true">
              <i className={`ti ti-chevron-down text-sm motion-safe:transition-transform motion-safe:duration-200 ${open ? "rotate-180" : ""}`} />
              {others > 0 && <span className="absolute -right-1 -top-1 h-2 w-2 rounded-full bg-[#D92D20] ring-2 ring-white" />}
            </span>
          </span>
        </button>
        {open && <Sheet title={label} items={items} value={current.key} onPick={pick} onClose={() => setOpen(false)} />}
      </div>
    );
  }

  // ONE button (user, 18 Dec 2026: "top e ekta single button rakho, click korle list show korbe"): the part's icon in a
  // soft tile, the group in small grey letters above the part's name, and a round ⌄ on the right that turns when the list
  // is open. Where am I (group › part) reads at a glance; the whole bar is the tap target (≥ 52 px high).
  const position = items.findIndex((t) => t.key === current.key) + 1;
  return (
    <div ref={ref} className={`relative w-full ${className}`}>
      <button type="button" onClick={() => setOpen((v) => !v)} aria-haspopup={phone ? "dialog" : "listbox"} aria-expanded={open}
        aria-label={`${label}: ${current.group ? `${current.group} — ` : ""}${current.label}। সব অংশ দেখতে চাপুন`}
        className={`group flex min-h-[52px] w-full items-center gap-3 rounded-2xl border bg-white py-2 pl-2 pr-2.5 text-left motion-safe:transition-[border-color,box-shadow,transform] motion-safe:duration-150 active:scale-[0.99] ${FOCUS} ${
          open ? "border-[#84ADFF] shadow-[0_0_0_3px_#EEF4FF]" : "border-[#E4E7EC] shadow-[0_1px_2px_rgba(16,24,40,0.06)]"} ${buttonClassName}`}>
        <span className="flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-[#EEF4FF] to-[#E0EAFF] text-[#2554C7]" aria-hidden="true">
          <i className={`ti ${current.icon || "ti-layout-list"} text-[19px]`} />
        </span>
        <span className="min-w-0 flex-1">
          {current.group ? (
            <span className="flex items-center gap-1 truncate text-[11px] font-semibold leading-4 text-[#667085]">
              {current.group}<i className="ti ti-chevron-right text-[10px] text-[#98A2B3]" aria-hidden="true" />
              <span className="font-medium tabular-nums text-[#98A2B3]">{bnNum(position)}/{bnNum(items.length)}</span>
            </span>
          ) : (
            <span className="block text-[11px] font-semibold leading-4 text-[#667085]">{label}</span>
          )}
          <span className="block truncate text-[15px] font-bold leading-5 text-[#101828]">{current.label}</span>
        </span>
        {current.count > 0 && <span className="rounded-full bg-[#2554C7] px-2 py-0.5 text-[11px] font-bold leading-4 text-white">{badge(current.count)}</span>}
        <span className={`relative flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-full motion-safe:transition-colors motion-safe:duration-150 ${
          open ? "bg-[#2554C7] text-white" : "bg-[#F2F4F7] text-[#344054] group-active:bg-[#E4E7EC]"}`} aria-hidden="true">
          <i className={`ti ti-chevron-down text-lg motion-safe:transition-transform motion-safe:duration-200 ${open ? "rotate-180" : ""}`} />
          {others > 0 && <span className="absolute -right-0.5 -top-0.5 h-2.5 w-2.5 rounded-full bg-[#D92D20] ring-2 ring-white" />}
        </span>
      </button>
      {sheet}
    </div>
  );
}
