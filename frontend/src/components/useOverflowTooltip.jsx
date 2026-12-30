import { useCallback, useState } from "react";
import { createPortal } from "react-dom";

// a cell (or anything inside it) whose text does not fit and is cut
function isCut(cell) {
  if (cell.scrollWidth > cell.clientWidth + 1 || cell.scrollHeight > cell.clientHeight + 1) return true;
  return [...cell.querySelectorAll("*")].some((el) => el.clientWidth > 0 && el.scrollWidth > el.clientWidth + 1);
}

/**
 * Full text of a cut table cell, shown right away on mouse hover.
 * Spread `handlers` on the <table>, render `tooltip` anywhere.
 */
export default function useOverflowTooltip() {
  const [tip, setTip] = useState(null);

  const onMouseOver = useCallback((event) => {
    const cell = event.target.closest?.("td");
    if (!cell || cell.closest("[data-no-tooltip]")) { setTip(null); return; }
    if (tip?.cell === cell) return;
    const text = cell.innerText.trim();
    if (!text || text === "—" || !isCut(cell)) { setTip(null); return; }
    const box = cell.getBoundingClientRect();
    const below = window.innerHeight - box.bottom > 140;
    setTip({
      cell, text,
      left: Math.max(8, Math.min(box.left, window.innerWidth - 368)),
      top: below ? box.bottom + 4 : undefined,
      bottom: below ? undefined : window.innerHeight - box.top + 4,
    });
  }, [tip]);

  const hide = useCallback(() => setTip(null), []);

  const tooltip = tip && createPortal(
    <div role="tooltip" style={{ left: tip.left, top: tip.top, bottom: tip.bottom }}
      className="pointer-events-none fixed z-[1200] max-h-[50vh] max-w-[360px] overflow-hidden whitespace-pre-line break-words rounded-lg bg-slate-900 px-3 py-2 text-xs font-medium leading-5 text-white shadow-xl">
      {tip.text}
    </div>,
    document.body,
  );

  return { handlers: { onMouseOver, onMouseLeave: hide, onWheel: hide, onMouseDown: hide }, hide, tooltip };
}
