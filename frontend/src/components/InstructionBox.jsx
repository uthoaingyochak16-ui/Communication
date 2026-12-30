import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { sanitizeInstructionHtml } from "./RichInstructionEditor.jsx";

/**
 * Registration instructions ("রেজিস্ট্রেশন নির্দেশনা") — compact and dynamic.
 *
 * - Size adapts to the text: a short note is shown a little larger, a long
 *   one smaller and tighter, so it always fits the card neatly.
 * - Lists become tidy numbered / dotted steps (styles in index.css,
 *   `.qf-instruction`); long links and words wrap instead of overflowing.
 * - The card stays compact: only a short preview (3-4 lines, soft fade) is
 *   shown; "সম্পূর্ণ নির্দেশনা দেখুন" opens the whole text in a popup, so the
 *   card never grows taller.
 */
function plainText(html) {
  return html.replace(/<[^>]*>/g, " ").replace(/&nbsp;/gi, " ").replace(/\s+/g, " ").trim();
}

function sizing(length, compact) {
  // [font px, line-height px, preview lines]
  if (compact) {
    if (length < 120) return [12, 18, 3];
    if (length < 400) return [11.5, 17, 3];
    return [11, 16, 3];
  }
  if (length < 120) return [13.5, 20, 4];
  if (length < 400) return [13, 19, 4];
  return [12.5, 18, 4];
}

// previewLines: lines shown on the card (default by length); alwaysPopup: the
// "সম্পূর্ণ নির্দেশনা দেখুন" button is always there (PC card), not only when cut
export default function InstructionBox({ html, className = "", compact = false, title = "রেজিস্ট্রেশন নির্দেশনা", previewLines = 0, alwaysPopup = false }) {
  const safeHtml = useMemo(() => sanitizeInstructionHtml(html), [html]);
  const text = useMemo(() => plainText(safeHtml || ""), [safeHtml]);
  const steps = useMemo(() => (safeHtml.match(/<li[\s>]/gi) || []).length, [safeHtml]);
  const bodyRef = useRef(null);
  const [expanded, setExpanded] = useState(false);
  const [overflowing, setOverflowing] = useState(false);
  const [fontPx, linePx, defaultLines] = sizing(text.length, compact);
  const lines = previewLines || defaultLines;
  const collapsedHeight = linePx * lines;

  useLayoutEffect(() => {
    const el = bodyRef.current;
    if (!el) return undefined;
    const check = () => setOverflowing(el.scrollHeight > collapsedHeight + 2);
    check();
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(check) : null;
    ro?.observe(el);
    return () => ro?.disconnect();
  }, [safeHtml, collapsedHeight, linePx]);

  if (!safeHtml || !text) return null;
  const clamped = alwaysPopup || overflowing;

  return (
    <aside className={`qf-instruction-card overflow-hidden rounded-xl border border-[#D1E0FF] bg-gradient-to-b from-[#F5F8FF] to-white text-left ${className}`}>
      <div className={`flex items-center gap-2 border-b border-[#E0EAFF] ${compact ? "px-3 py-1.5" : "px-3.5 py-2"}`}>
        <span className={`flex flex-none items-center justify-center rounded-md bg-[#2554C7] text-white ${compact ? "h-5 w-5" : "h-6 w-6"}`} aria-hidden="true">
          <i className={`ti ti-clipboard-list ${compact ? "text-[12px]" : "text-[14px]"}`} />
        </span>
        <span className={`font-black text-[#17368F] ${compact ? "text-[12px]" : "text-[13px]"}`}>{title}</span>
        {steps > 1 && (
          <span className="ml-auto rounded-full bg-[#E0EAFF] px-2 py-0.5 text-[10px] font-bold text-[#2554C7]">{steps}টি ধাপ</span>
        )}
      </div>
      <div className={compact ? "px-3 pb-2 pt-1.5" : "px-3.5 pb-2.5 pt-2"}>
        <div className="relative">
          <div
            ref={bodyRef}
            className="qf-instruction qf-instruction-preview text-[#344054]"
            style={{
              fontSize: `${fontPx}px`,
              lineHeight: `${linePx}px`,
              maxHeight: clamped ? collapsedHeight : "none",
              overflow: "hidden",
            }}
            dangerouslySetInnerHTML={{ __html: safeHtml }}
          />
          {clamped && (
            <div className="pointer-events-none absolute inset-x-0 bottom-0 h-3 bg-gradient-to-t from-white/90 to-transparent" aria-hidden="true" />
          )}
        </div>
        {alwaysPopup ? (
          /* PC card: a clear button — the full text opens in the pop card */
          <button
            type="button"
            onClick={() => setExpanded(true)}
            aria-haspopup="dialog"
            className="mt-1.5 flex w-full items-center justify-center gap-1.5 rounded-lg border border-[#2554C7] bg-white py-1.5 text-[11.5px] font-bold text-[#2554C7] transition hover:bg-[#2554C7] hover:text-white"
          >
            <i className="ti ti-file-description text-[13px]" aria-hidden="true" />
            সম্পূর্ণ নির্দেশনা দেখুন
          </button>
        ) : overflowing && (
          <button
            type="button"
            onClick={() => setExpanded(true)}
            aria-haspopup="dialog"
            className={`mt-1 inline-flex items-center gap-1 font-bold text-[#2554C7] hover:underline ${compact ? "text-[11px]" : "text-xs"}`}
          >
            সম্পূর্ণ নির্দেশনা দেখুন
            <i className="ti ti-arrows-maximize text-[12px]" aria-hidden="true" />
          </button>
        )}
      </div>
      {expanded && <InstructionModal title={title} html={safeHtml} onClose={() => setExpanded(false)} />}
    </aside>
  );
}

/** The whole text in a popup. Rendered into <body> (portal): the mobile card is
 *  CSS-scaled, so a fixed popup inside it would be scaled / clipped too. */
function InstructionModal({ title, html, onClose }) {
  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape") onClose(); };
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = prev;
    };
  }, [onClose]);
  return createPortal(
    <div className="qf-pop-backdrop fixed inset-0 z-[200] flex items-end justify-center bg-slate-950/55 backdrop-blur-[2px] sm:items-center sm:p-6" onMouseDown={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        onMouseDown={(e) => e.stopPropagation()}
        className="qf-pop-card flex max-h-[85dvh] w-full max-w-lg flex-col overflow-hidden rounded-t-2xl bg-white shadow-2xl ring-1 ring-black/5 sm:max-h-[80vh] sm:max-w-xl sm:rounded-2xl"
      >
        <div className="mx-auto mt-2 h-1 w-10 flex-none rounded-full bg-slate-300 sm:hidden" aria-hidden="true" />
        <div className="flex items-center gap-2 border-b border-[#E0EAFF] bg-[#F5F8FF] px-4 py-3">
          <span className="flex h-6 w-6 flex-none items-center justify-center rounded-md bg-[#2554C7] text-white" aria-hidden="true">
            <i className="ti ti-clipboard-list text-[14px]" />
          </span>
          <span className="flex-1 text-sm font-black text-[#17368F]">{title}</span>
          <button type="button" onClick={onClose} aria-label="বন্ধ করুন"
            className="flex h-8 w-8 items-center justify-center rounded-full text-[#667085] hover:bg-white hover:text-[#101828]">
            <i className="ti ti-x text-lg" aria-hidden="true" />
          </button>
        </div>
        <div className="qf-instruction overflow-y-auto overscroll-contain px-4 py-3 text-[14px] leading-[22px] text-[#344054] sm:px-6 sm:py-4 sm:text-[14.5px] sm:leading-[24px]" dangerouslySetInnerHTML={{ __html: html }} />
        <div className="border-t border-[#F2F4F7] px-4 py-2.5">
          <button type="button" onClick={onClose} className="w-full rounded-xl bg-[#2554C7] py-2 text-sm font-bold text-white hover:bg-[#17368F]">
            বুঝেছি
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
