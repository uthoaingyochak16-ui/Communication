import { useEffect, useRef, useState } from "react";

// Round floating button (mobile). Tap = onClick; press and drag = move it anywhere on the screen.
// The place is kept per `storageKey` (offset from the right / bottom edge, so it survives rotation).
const SIZE = 56;
const EDGE = 8;

function readPos(key, fallback) {
  try {
    const saved = JSON.parse(localStorage.getItem(key) || "null");
    if (saved && Number.isFinite(saved.right) && Number.isFinite(saved.bottom)) return saved;
  } catch { /* storage blocked */ }
  return fallback;
}

function clamp(pos) {
  const maxRight = Math.max(EDGE, window.innerWidth - SIZE - EDGE);
  const maxBottom = Math.max(EDGE, window.innerHeight - SIZE - EDGE);
  return {
    right: Math.min(Math.max(EDGE, pos.right), maxRight),
    bottom: Math.min(Math.max(EDGE, pos.bottom), maxBottom),
  };
}

export default function DraggableFab({ storageKey, onClick, label, title, className = "", defaultPos = { right: 16, bottom: 110 }, children }) {
  const [pos, setPos] = useState(() => clamp(readPos(storageKey, defaultPos)));
  const [dragging, setDragging] = useState(false);
  const drag = useRef(null);
  const lastDragEnd = useRef(0);

  useEffect(() => {
    const onResize = () => setPos((p) => clamp(p));
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  const onPointerDown = (event) => {
    if (event.button !== undefined && event.button !== 0) return;
    drag.current = { id: event.pointerId, x: event.clientX, y: event.clientY, start: pos, moved: false };
    event.currentTarget.setPointerCapture?.(event.pointerId);
  };

  const onPointerMove = (event) => {
    const d = drag.current;
    if (!d || d.id !== event.pointerId) return;
    const dx = event.clientX - d.x;
    const dy = event.clientY - d.y;
    if (!d.moved && Math.hypot(dx, dy) < 6) return;
    if (!d.moved) { d.moved = true; setDragging(true); }
    setPos(clamp({ right: d.start.right - dx, bottom: d.start.bottom - dy }));
  };

  const endDrag = (event) => {
    const d = drag.current;
    if (!d || d.id !== event.pointerId) return;
    drag.current = null;
    event.currentTarget.releasePointerCapture?.(event.pointerId);
    if (d.moved) {
      setDragging(false);
      setPos((p) => {
        try { localStorage.setItem(storageKey, JSON.stringify(p)); } catch { /* storage blocked */ }
        return p;
      });
      lastDragEnd.current = Date.now();
    }
  };

  const handleClick = () => {
    // a drag ends with a click event on most browsers — ignore it
    if (Date.now() - lastDragEnd.current < 300) return;
    onClick?.();
  };

  return (
    <button
      type="button"
      aria-label={label}
      title={title || label}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={endDrag}
      onPointerCancel={endDrag}
      onClick={handleClick}
      style={{ right: pos.right, bottom: pos.bottom, width: SIZE, height: SIZE, touchAction: "none" }}
      className={`fixed z-[45] flex select-none items-center justify-center rounded-full shadow-lg transition-[transform,box-shadow] ${dragging ? "scale-110 cursor-grabbing shadow-2xl" : "active:scale-95"} ${className}`}
    >
      {children}
    </button>
  );
}
