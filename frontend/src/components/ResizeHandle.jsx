import { useCallback, useState } from "react";

/** A width the user sets by dragging, remembered on this device. */
export function useStoredWidth(key, initial, min, max) {
  const [width, setWidth] = useState(() => {
    try { const v = Number(localStorage.getItem(key)); return v >= min && v <= max ? v : initial; } catch { return initial; }
  });
  const set = useCallback((v) => {
    const next = Math.round(Math.min(max, Math.max(min, v)));
    setWidth(next);
    try { localStorage.setItem(key, String(next)); } catch { /* private mode */ }
  }, [key, min, max]);
  return [width, set];
}

/**
 * A thin bar between two panes: drag it with the mouse (or finger) to make the pane wider / narrower, double-click
 * to go back to the default, ← / → with the keyboard. `side`: which edge of the pane it sits on ("right" = the pane
 * is to its left and grows when dragged right).
 */
export default function ResizeHandle({ width, onWidth, initial, side = "right", label = "প্যানেলের মাপ বদলান", className = "" }) {
  const [dragging, setDragging] = useState(false);
  function start(e) {
    e.preventDefault();
    const x0 = e.clientX;
    const w0 = width;
    setDragging(true);
    const move = (ev) => onWidth(w0 + (side === "right" ? ev.clientX - x0 : x0 - ev.clientX));
    const up = () => {
      setDragging(false);
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      document.body.style.userSelect = "";
      document.body.style.cursor = "";
    };
    document.body.style.userSelect = "none";
    document.body.style.cursor = "col-resize";
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  }
  function key(e) {
    const step = e.shiftKey ? 48 : 16;
    if (e.key === "ArrowLeft") { e.preventDefault(); onWidth(width + (side === "right" ? -step : step)); }
    if (e.key === "ArrowRight") { e.preventDefault(); onWidth(width + (side === "right" ? step : -step)); }
  }
  return (
    <div role="separator" aria-orientation="vertical" aria-label={label} aria-valuenow={width} tabIndex={0}
      title="টেনে ছোট / বড় করুন · ডাবল-ক্লিকে আগের মাপ"
      onPointerDown={start} onDoubleClick={() => onWidth(initial)} onKeyDown={key}
      className={`group relative w-px flex-none cursor-col-resize bg-[#E4E7EC] outline-none focus-visible:bg-[#2554C7] ${className}`}>
      {/* a wider invisible grip, and a visible bar while hovering / dragging */}
      <span className="absolute inset-y-0 -left-1.5 -right-1.5 z-10" aria-hidden="true" />
      <span className={`absolute inset-y-0 -left-px w-[3px] transition-colors ${dragging ? "bg-[#2554C7]" : "bg-transparent group-hover:bg-[#84ADFF]"}`} aria-hidden="true" />
    </div>
  );
}
