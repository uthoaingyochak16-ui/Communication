import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

/** Snipping-tool style picture (user, 19 Dec 2026: "screenshort tools te snipping tools type er koro. ami joto tuku chai
 *  toto tuku cut kore nite parbo"). The page picture lies exactly where the page is; drag (mouse / finger / pen) to
 *  mark a part, move or redraw it, then "এই অংশ নিন" → only that part. "পুরো পাতা" takes all of it; Esc / বাতিল = none.
 *  Keyboard: Enter takes the marked part (or the whole page when nothing is marked).
 *
 *  shot = { canvas, rect: {left, top, width, height} (screen place of the picture), scale (canvas px per css px) }
 *       or { canvas, fit: true } (the real screen picture): over the whole window, where everything is
 *  onDone(File | null) */
const MIN = 8; // a smaller drag is a click, not a part

function cropFile(shot, sel) {
  const { canvas, scale } = shot;
  const out = document.createElement("canvas");
  const sx = Math.round(sel.x * scale);
  const sy = Math.round(sel.y * scale);
  out.width = Math.max(1, Math.round(sel.w * scale));
  out.height = Math.max(1, Math.round(sel.h * scale));
  out.getContext("2d").drawImage(canvas, sx, sy, out.width, out.height, 0, 0, out.width, out.height);
  return out;
}

function toFile(canvas, part) {
  return new Promise((resolve) => canvas.toBlob((blob) => {
    if (!blob) { resolve(null); return; }
    const stamp = new Date().toISOString().slice(11, 19).replace(/:/g, "");
    resolve(new File([blob], `${part ? "part" : "page"}-${stamp}.jpg`, { type: "image/jpeg" }));
  }, "image/jpeg", 0.85));
}

/** The real screen picture lies over the whole window, exactly where everything is (like a snipping tool: the screen
 *  "freezes"); its height follows the picture's own shape so nothing is stretched. */
function fullWindow(canvas) {
  const width = window.innerWidth;
  const height = Math.round(width * (canvas.height / Math.max(1, canvas.width)));
  return { rect: { left: 0, top: 0, width, height }, scale: canvas.width / width };
}

export default function SnipOverlay({ shot: given, onDone }) {
  const [shot] = useState(() => (given.fit ? { ...given, ...fullWindow(given.canvas) } : given));
  const [sel, setSel] = useState(null); // {x, y, w, h} in css px inside the picture
  const drag = useRef(null);
  const boxRef = useRef(null);
  const [url] = useState(() => shot.canvas.toDataURL("image/jpeg", 0.9));
  const { rect } = shot;

  const finish = async (part) => {
    const usePart = part && sel && sel.w >= MIN && sel.h >= MIN;
    onDone(await toFile(usePart ? cropFile(shot, sel) : shot.canvas, usePart));
  };

  useEffect(() => {
    const key = (e) => {
      if (e.key === "Escape") { e.preventDefault(); onDone(null); }
      if (e.key === "Enter") { e.preventDefault(); finish(true); }
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  });

  const point = (e) => {
    const r = boxRef.current.getBoundingClientRect();
    return { x: Math.min(Math.max(e.clientX - r.left, 0), r.width), y: Math.min(Math.max(e.clientY - r.top, 0), r.height) };
  };
  const inside = (p) => sel && p.x >= sel.x && p.x <= sel.x + sel.w && p.y >= sel.y && p.y <= sel.y + sel.h;

  const down = (e) => {
    if (e.button !== undefined && e.button !== 0) return;
    e.preventDefault();
    e.currentTarget.setPointerCapture?.(e.pointerId);
    const p = point(e);
    drag.current = inside(p) ? { kind: "move", from: p, start: sel } : { kind: "draw", from: p };
    if (drag.current.kind === "draw") setSel({ x: p.x, y: p.y, w: 0, h: 0 });
  };
  const move = (e) => {
    const d = drag.current;
    if (!d) return;
    const p = point(e);
    const r = boxRef.current.getBoundingClientRect();
    if (d.kind === "draw") {
      setSel({ x: Math.min(d.from.x, p.x), y: Math.min(d.from.y, p.y), w: Math.abs(p.x - d.from.x), h: Math.abs(p.y - d.from.y) });
    } else {
      const x = Math.min(Math.max(d.start.x + p.x - d.from.x, 0), r.width - d.start.w);
      const y = Math.min(Math.max(d.start.y + p.y - d.from.y, 0), r.height - d.start.h);
      setSel({ ...d.start, x, y });
    }
  };
  const up = () => {
    if (drag.current?.kind === "draw" && sel && (sel.w < MIN || sel.h < MIN)) setSel(null);
    drag.current = null;
  };

  const marked = sel && sel.w >= MIN && sel.h >= MIN;
  // the bar sits under the marked part when there is room, otherwise at the top of the screen
  const barTop = marked ? Math.min(rect.top + sel.y + sel.h + 8, window.innerHeight - 56) : null;
  const half = Math.min(170, window.innerWidth / 2);
  const barLeft = marked ? Math.min(Math.max(rect.left + sel.x + sel.w / 2, half), window.innerWidth - half) : null;

  return createPortal(
    <div className="fixed inset-0 z-[300] select-none" data-ai-panel="" role="dialog" aria-modal="true"
      aria-label="ছবির যে অংশ চান টেনে বেছে নিন">
      {/* ONE clear picture; only a light shade around the part being chosen (user, 19 Dec 2026: "multi layer keno?
          direct ekta clear snip") */}
      <div className={`absolute inset-0 ${shot.fit ? "bg-white" : "bg-[#101828]/45"}`} />
      <div ref={boxRef} className="absolute cursor-crosshair touch-none overflow-hidden"
        style={{ left: rect.left, top: rect.top, width: rect.width, height: rect.height }}
        onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}>
        <img src={url} alt="" draggable={false} className="pointer-events-none block h-full w-full" />
        {!marked && <div className="pointer-events-none absolute inset-0 bg-[#101828]/25" />}
        {marked && (
          <div className="absolute cursor-move border-2 border-[#2554C7]"
            style={{ left: sel.x, top: sel.y, width: sel.w, height: sel.h, boxShadow: "0 0 0 9999px rgba(16,24,40,0.45)" }}>
            <span className="absolute -top-6 left-0 rounded bg-[#2554C7] px-1.5 py-0.5 text-[10px] font-bold text-white">
              {Math.round(sel.w)} × {Math.round(sel.h)}
            </span>
          </div>
        )}
      </div>
      {!marked && (
        <div className="pointer-events-none absolute left-1/2 top-4 -translate-x-1/2 rounded-full bg-[#101828]/85 px-4 py-2 text-center text-xs font-semibold text-white shadow-lg">
          <i className="ti ti-crop mr-1" aria-hidden="true" />যতটুকু চান মাউস / আঙুল দিয়ে টেনে বেছে নিন
        </div>
      )}
      <div className="absolute left-1/2 flex -translate-x-1/2 flex-wrap items-center justify-center gap-1.5 rounded-xl bg-white p-1.5 shadow-2xl ring-1 ring-black/10"
        style={marked ? { top: barTop, left: barLeft } : { bottom: 16, left: rect.left + rect.width / 2 }}>
        {marked && (
          <button type="button" onClick={() => finish(true)} autoFocus
            className="flex h-9 items-center gap-1.5 rounded-lg bg-[#2554C7] px-3 text-xs font-bold text-white hover:bg-[#17368F]">
            <i className="ti ti-check" aria-hidden="true" />এই অংশ নিন
          </button>
        )}
        {marked && (
          <button type="button" onClick={() => setSel(null)}
            className="flex h-9 items-center gap-1.5 rounded-lg px-3 text-xs font-semibold text-[#344054] hover:bg-[#F2F4F7]">
            <i className="ti ti-refresh" aria-hidden="true" />আবার বাছুন
          </button>
        )}
        <button type="button" onClick={() => finish(false)}
          className="flex h-9 items-center gap-1.5 rounded-lg px-3 text-xs font-semibold text-[#344054] hover:bg-[#F2F4F7]">
          <i className="ti ti-photo" aria-hidden="true" />পুরো পাতা
        </button>
        <button type="button" onClick={() => onDone(null)}
          className="flex h-9 items-center gap-1.5 rounded-lg px-3 text-xs font-semibold text-[#B42318] hover:bg-[#FEF3F2]">
          <i className="ti ti-x" aria-hidden="true" />বাতিল
        </button>
      </div>
    </div>,
    document.body,
  );
}
