import React, { useEffect, useLayoutEffect, useRef, useState } from "react";
import { SearchIcon } from "./Icons.jsx";
import useDebounced from "../hooks/useDebounced.js";

function XIcon({ className }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" className={className} aria-hidden="true">
      <path d="M18 6 6 18M6 6l12 12" />
    </svg>
  );
}

/** Search box for lists that filter while typing: the page's list filters on
 *  `value` as before; this adds the icon, a clear button, a small spinner while
 *  the (debounced) search catches up, and Esc to clear.
 *
 *   <LiveSearch value={q} onChange={setQ} placeholder="..." />
 *  rounded: the box's corner class (default "rounded-lg"; the guest / task / follow-up lists use "rounded-full").
 *  pin: ONLY the search box stays at the top of the page while the list scrolls (user, 18 Dec 2026: "sudu search box
 *  te fix thakbe") — the rest of the bar scrolls away; the box keeps its own place and width, so nothing jumps.
 *  autoGrow: the box grows downward with a long search instead of hiding it to the side (empty: one line, the hint
 *  ends in "…") —
 *  up to 4 lines, then it scrolls (user, 19 Dec 2026: the task / user / guest / follow-up search boxes). Enter adds no
 *  new line; pasted lines become one search. */
const PIN_GAP = 6;

/** Where the scrolling page area starts on screen (the app's <main>; the window when there is none). On phones the
 *  top bar (header.qf-mtop) lies OVER <main> and slides away while scrolling down: the box sits under it while shown. */
function areaTop(el) {
  const main = el?.closest("main");
  let top = main ? main.getBoundingClientRect().top : 0;
  const bar = document.querySelector("header.qf-mtop");
  if (bar && bar.getAttribute("data-mbars") !== "hidden" && getComputedStyle(bar).display !== "none") {
    top = Math.max(top, bar.offsetTop + bar.offsetHeight);
  }
  return Math.max(0, top);
}

function usePinned(on, outerRef) {
  const [pin, setPin] = useState(null); // {top, left, width} while pinned
  useEffect(() => {
    if (!on) return undefined;
    let frame = 0;
    const measure = () => {
      frame = 0;
      const el = outerRef.current;
      if (!el) return;
      const rect = el.getBoundingClientRect();
      const top = areaTop(el) + PIN_GAP;
      const next = rect.top < top && rect.width > 0 ? { top, left: Math.round(rect.left), width: Math.round(rect.width) } : null;
      setPin((cur) => (cur?.top === next?.top && cur?.left === next?.left && cur?.width === next?.width ? cur : next));
    };
    const ask = () => { if (!frame) frame = requestAnimationFrame(measure); };
    window.addEventListener("scroll", ask, true); // the page area (<main>) scrolls, not the window
    window.addEventListener("resize", ask);
    // the phone top bar shows / hides (data-mbars): move the box with it
    const bar = document.querySelector("header.qf-mtop");
    const watch = bar ? new MutationObserver(ask) : null;
    watch?.observe(bar, { attributes: true, attributeFilter: ["data-mbars"] });
    measure();
    return () => {
      watch?.disconnect();
      window.removeEventListener("scroll", ask, true);
      window.removeEventListener("resize", ask);
      if (frame) cancelAnimationFrame(frame);
    };
  }, [on, outerRef]);
  return pin;
}
const GROW_MAX = 112; // ≈ 4 lines

/** The textarea's height for what is typed (one line while empty). */
function useGrow(ref, on, value) {
  useLayoutEffect(() => {
    const el = ref.current;
    if (!on || !el) return undefined;
    const fit = () => {
      el.style.height = "auto";
      const h = el.scrollHeight + 2;
      el.style.height = `${Math.min(h, GROW_MAX)}px`;
      el.style.overflowY = h > GROW_MAX ? "auto" : "hidden";
    };
    fit();
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(() => fit()) : null;
    ro?.observe(el.parentElement || el); // a wider / narrower box wraps differently
    return () => ro?.disconnect();
  }, [ref, on, value]);
}

export default function LiveSearch({
  value, onChange, placeholder, className = "", inputClassName = "", autoFocus = false, delay = 150, ariaLabel, rounded = "rounded-lg",
  pin = false, autoGrow = false,
}) {
  const outerRef = useRef(null);
  const fieldRef = useRef(null);
  useGrow(fieldRef, autoGrow, value);
  const pinned = usePinned(pin, outerRef);
  const settled = useDebounced((value || "").trim(), delay);
  const typing = (value || "").trim() !== settled;

  return (
    <div ref={outerRef} className={`relative ${className}`} style={pinned ? { minHeight: fieldRef.current?.offsetHeight || 38 } : undefined}>
      <div className={pinned ? `z-[45] ${rounded} shadow-lg` : "relative"} data-pinned={pinned ? "true" : undefined}
        style={pinned ? { position: "fixed", top: pinned.top, left: pinned.left, width: pinned.width } : undefined}>
      <SearchIcon className={`pointer-events-none absolute left-3 h-4 w-4 -translate-y-1/2 text-slate-400 ${autoGrow ? "top-[19px]" : "top-1/2"}`} />
      {autoGrow ? (
        <textarea
          ref={fieldRef}
          rows={1}
          value={value}
          autoFocus={autoFocus}
          placeholder={placeholder}
          aria-label={ariaLabel || placeholder}
          onChange={(e) => onChange(e.target.value.replace(/\s*\n\s*/g, " "))}
          onKeyDown={(e) => { if (e.key === "Escape") onChange(""); if (e.key === "Enter") e.preventDefault(); }}
          // a pill shape stays round on one line and does not cut the corners of a taller box
          className={`block w-full resize-none overflow-x-hidden ${rounded === "rounded-full" ? "rounded-[19px]" : rounded} border border-slate-200 bg-white py-[9px] pl-9 pr-9 text-sm leading-[18px] outline-none placeholder:text-slate-400 placeholder:truncate focus:border-blue-500 focus:ring-2 focus:ring-blue-50 ${inputClassName.replace(/(^|\s)h-\[(\d+)px\]/, " min-h-[$2px]")}`}
        />
      ) : (
      <input
        type="text"
        value={value}
        autoFocus={autoFocus}
        placeholder={placeholder}
        aria-label={ariaLabel || placeholder}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Escape") onChange(""); }}
        className={`w-full ${rounded} border border-slate-200 bg-white py-2 pl-9 pr-9 text-sm outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-50 ${inputClassName}`}
      />
      )}
      <span className={`absolute right-2 flex -translate-y-1/2 items-center gap-1 ${autoGrow ? "top-[19px]" : "top-1/2"}`}>
        {typing && value && <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-slate-300 border-t-blue-500" aria-hidden="true" />}
        {value && (
          <button type="button" aria-label="খোঁজা মুছুন" onClick={() => onChange("")}
            className="flex h-6 w-6 items-center justify-center rounded-full text-slate-400 hover:bg-slate-100 hover:text-slate-600">
            <XIcon className="h-3.5 w-3.5" />
          </button>
        )}
      </span>
      </div>
    </div>
  );
}
