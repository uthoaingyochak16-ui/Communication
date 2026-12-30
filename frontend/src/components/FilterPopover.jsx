import { useEffect, useRef, useState } from "react";

/**
 * "ফিল্টার" button + pop card with the page's filters.
 *  - phones: the card is fixed to the viewport below (or above) the button, so
 *    scrolling and overflow containers cannot hide it
 *  - wider screens: a card under the button, right-aligned
 * The card stays mounted while closed, so filters keep what they show.
 * A click outside (or Esc) closes it.
 */
/** iconOnly: the button shows only the icon (the label stays as its accessible name / tooltip). */
export default function FilterPopover({ activeCount = 0, onReset, children, label = "ফিল্টার", footer = null, iconOnly = false }) {
  const [open, setOpen] = useState(false);
  const [alignLeft, setAlignLeft] = useState(false); // button on the left half → open the card to the right
  const [mobilePosition, setMobilePosition] = useState(null);
  const boxRef = useRef(null);
  const toggle = () => {
    const rect = boxRef.current?.getBoundingClientRect();
    if (rect) setAlignLeft(rect.left + rect.width / 2 < window.innerWidth / 2);
    const nextOpen = !open;
    if (nextOpen && rect && window.matchMedia("(max-width: 639px)").matches) {
      const viewportHeight = window.innerHeight;
      const spaceBelow = viewportHeight - rect.bottom - 8;
      const minHeight = Math.min(viewportHeight * 0.75, 420);
      const openAbove = spaceBelow < Math.min(260, minHeight) && rect.top > spaceBelow;
      const top = openAbove ? null : rect.bottom + 4;
      const bottom = openAbove ? viewportHeight - rect.top + 4 : null;
      const availableHeight = openAbove ? rect.top - 8 : viewportHeight - top - 8;
      setMobilePosition({
        top,
        bottom,
        maxHeight: Math.max(120, Math.min(viewportHeight * 0.75, availableHeight)),
      });
    } else {
      setMobilePosition(null);
    }
    setOpen(nextOpen);
  };
  useEffect(() => {
    if (!open) return undefined;
    const close = (e) => {
      if (boxRef.current?.contains(e.target) || e.target.closest?.("[data-autosuggest-list]")) return;
      setOpen(false);
    };
    const onKey = (e) => { if (e.key === "Escape") setOpen(false); };
    const onScroll = (e) => {
      if (!boxRef.current?.contains(e.target)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", onKey);
    document.addEventListener("scroll", onScroll, true);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("scroll", onScroll, true);
    };
  }, [open]);
  const mobileOpen = open && mobilePosition !== null;
  return (
    <div className="shrink-0 sm:relative" ref={boxRef}>
      <button type="button" onClick={toggle} aria-expanded={open} aria-haspopup="dialog"
        aria-label={iconOnly ? label : undefined} title={iconOnly ? label : undefined}
        className={`relative flex h-[38px] items-center gap-1.5 rounded-lg border text-sm font-semibold transition ${iconOnly ? "w-[38px] justify-center px-0" : "px-3"} ${activeCount || open ? "border-blue-500 bg-blue-50 text-blue-700" : "border-slate-200 bg-white text-slate-700 hover:border-blue-300"}`}>
        <i className={`ti ti-adjustments-horizontal ${iconOnly ? "text-lg" : "text-base"}`} aria-hidden="true" />
        {!iconOnly && <span>{label}</span>}
        {activeCount > 0 && <span className={`rounded-full bg-blue-600 px-1.5 text-[10px] font-bold leading-4 text-white ${iconOnly ? "absolute -right-1.5 -top-1.5" : ""}`}>{activeCount}</span>}
      </button>
      {/* kept mounted while closed (filters keep their state); "hidden" must not
          sit next to "flex" — flex would win and the card could never close */}
      <div role="dialog" aria-label={label} aria-hidden={!open}
        style={mobilePosition ? {
          top: mobilePosition.top ?? undefined,
          bottom: mobilePosition.bottom ?? undefined,
          maxHeight: `${mobilePosition.maxHeight}px`,
        } : undefined}
        className={`${mobileOpen ? "fixed left-2 right-2" : "absolute left-0 right-0 top-full"} z-50 flex-col overflow-hidden rounded-xl border border-slate-200 bg-white shadow-2xl sm:mt-2 sm:max-h-[75vh] sm:w-[380px] ${open ? "flex" : "hidden"} ${alignLeft ? "sm:left-0 sm:right-auto" : "sm:left-auto sm:right-0"}`}>
        <div className="flex items-center justify-between border-b border-slate-100 px-4 py-2.5">
          <span className="text-sm font-black text-slate-900">{label}</span>
          <div className="flex items-center gap-3">
            {activeCount > 0 && onReset && <button type="button" onClick={onReset} className="text-xs font-semibold text-rose-600 hover:underline">সব মুছুন</button>}
            <button type="button" onClick={() => setOpen(false)} aria-label="বন্ধ" className="rounded-full p-0.5 text-slate-400 hover:bg-slate-100">
              <i className="ti ti-x" aria-hidden="true" />
            </button>
          </div>
        </div>
        <div className="space-y-3 overflow-y-auto px-4 py-3">{children}</div>
        {footer && <div className="border-t border-slate-100 px-4 py-2.5">{footer}</div>}
      </div>
    </div>
  );
}

/** A labelled box inside the filter card. */
export function FilterField({ label, children }) {
  return (
    <div className="min-w-0">
      {label && <div className="mb-1 text-xs font-bold text-slate-600">{label}</div>}
      {children}
    </div>
  );
}
