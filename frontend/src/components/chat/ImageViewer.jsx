import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

/**
 * Full-screen image viewer for chat pictures — inside the app, no new tab.
 *
 *  images: [{ id, src (original), thumb, name, caption, sender, time }]
 *  · the preview (thumb) shows at once, the original replaces it when loaded
 *  · zoom: mouse wheel, double-click / double-tap, pinch, + / − buttons
 *  · pan: drag when zoomed · swipe / ← → for the previous / next picture
 *  · the phone's Back button (and Esc) closes the viewer — it adds a history
 *    entry, so Back never leaves the chat or the app
 */
export default function ImageViewer({ images, index, onIndex, onClose, onDownload }) {
  const image = images[index];
  const [scale, setScale] = useState(1);
  const [offset, setOffset] = useState({ x: 0, y: 0 });
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const pointers = useRef(new Map());
  const gesture = useRef(null);
  const lastTap = useRef(0);
  const closedByBack = useRef(false);

  const reset = useCallback(() => { setScale(1); setOffset({ x: 0, y: 0 }); }, []);
  useEffect(() => { reset(); setLoaded(false); }, [index, reset]);

  // Back button closes the viewer instead of navigating away
  useEffect(() => {
    window.history.pushState({ ...(window.history.state || {}), qfImageViewer: true }, "");
    const onPop = () => { closedByBack.current = true; onClose(); };
    window.addEventListener("popstate", onPop);
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("popstate", onPop);
      document.body.style.overflow = prevOverflow;
      if (!closedByBack.current && window.history.state?.qfImageViewer) window.history.back();
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const go = useCallback((step) => {
    const next = index + step;
    if (next >= 0 && next < images.length) onIndex(next);
  }, [index, images.length, onIndex]);

  useEffect(() => {
    const onKey = (e) => {
      if (e.key === "Escape") onClose();
      else if (e.key === "ArrowLeft") go(-1);
      else if (e.key === "ArrowRight") go(1);
      else if (e.key === "+" || e.key === "=") setScale((s) => Math.min(6, s * 1.4));
      else if (e.key === "-") setScale((s) => { const n = Math.max(1, s / 1.4); if (n === 1) setOffset({ x: 0, y: 0 }); return n; });
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [go, onClose]);

  function zoomTo(next) {
    const clamped = Math.max(1, Math.min(6, next));
    setScale(clamped);
    if (clamped === 1) setOffset({ x: 0, y: 0 });
  }

  function onWheel(e) {
    zoomTo(scale * (e.deltaY < 0 ? 1.2 : 1 / 1.2));
  }

  function onPointerDown(e) {
    e.currentTarget.setPointerCapture?.(e.pointerId);
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    const pts = [...pointers.current.values()];
    if (pts.length === 2) {
      gesture.current = { kind: "pinch", dist: Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y), scale };
    } else {
      gesture.current = { kind: scale > 1 ? "pan" : "swipe", x: e.clientX, y: e.clientY, offset, moved: false };
    }
  }

  function onPointerMove(e) {
    if (!pointers.current.has(e.pointerId)) return;
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    const g = gesture.current;
    if (!g) return;
    if (g.kind === "pinch") {
      const pts = [...pointers.current.values()];
      if (pts.length < 2) return;
      zoomTo(g.scale * (Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y) / g.dist));
    } else if (g.kind === "pan") {
      setOffset({ x: g.offset.x + e.clientX - g.x, y: g.offset.y + e.clientY - g.y });
      g.moved = true;
    } else {
      g.dx = e.clientX - g.x;
      if (Math.abs(g.dx) > 8) g.moved = true;
    }
  }

  function onPointerUp(e) {
    pointers.current.delete(e.pointerId);
    const g = gesture.current;
    if (pointers.current.size) return;
    gesture.current = null;
    if (g?.kind === "swipe" && Math.abs(g.dx || 0) > 60) { go(g.dx < 0 ? 1 : -1); return; }
    if (g?.moved) return;
    // double-tap / double-click toggles zoom
    const now = Date.now();
    if (now - lastTap.current < 300) { zoomTo(scale > 1 ? 1 : 2.5); lastTap.current = 0; }
    else lastTap.current = now;
  }

  async function download() {
    setBusy(true);
    try { await onDownload(image); } finally { setBusy(false); }
  }

  if (!image) return null;
  const btn = "flex h-10 w-10 items-center justify-center rounded-full bg-white/10 text-white transition hover:bg-white/20 disabled:opacity-40";

  return createPortal(
    <div className="fixed inset-0 z-[1200] flex flex-col bg-[#0B0B0F] text-white" role="dialog" aria-label="ছবি দেখা" aria-modal="true">
      <div className="flex items-center gap-3 px-3 py-2 sm:px-4">
        <button type="button" onClick={onClose} className={btn} aria-label="বন্ধ"><i className="ti ti-arrow-left text-xl" aria-hidden="true" /></button>
        <div className="min-w-0 flex-1">
          <div className="truncate text-sm font-bold">{image.sender || image.name || "ছবি"}</div>
          <div className="truncate text-[11px] text-white/60">{image.time}{images.length > 1 ? ` · ${index + 1} / ${images.length}` : ""}</div>
        </div>
        <button type="button" onClick={() => zoomTo(scale / 1.4)} disabled={scale <= 1} className={`${btn} hidden sm:flex`} aria-label="ছোট করুন"><i className="ti ti-zoom-out text-xl" aria-hidden="true" /></button>
        <button type="button" onClick={() => zoomTo(scale * 1.4)} disabled={scale >= 6} className={`${btn} hidden sm:flex`} aria-label="বড় করুন"><i className="ti ti-zoom-in text-xl" aria-hidden="true" /></button>
        <button type="button" onClick={download} disabled={busy} className={btn} aria-label="ডাউনলোড" title="আসল ছবি ডাউনলোড">
          <i className={`ti ${busy ? "ti-loader-2 animate-spin" : "ti-download"} text-xl`} aria-hidden="true" />
        </button>
      </div>

      <div className="relative min-h-0 flex-1 overflow-hidden">
      <div
        className="absolute inset-0 touch-none select-none"
        onWheel={onWheel}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
      >
        <div className="absolute inset-0 flex items-center justify-center p-2"
          style={{ transform: `translate(${offset.x}px, ${offset.y}px) scale(${scale})`, transition: gesture.current ? "none" : "transform 120ms ease-out" }}>
          {image.thumb && !loaded && (
            <img src={image.thumb} alt="" className="absolute max-h-full max-w-full object-contain blur-[1px]" draggable={false} />
          )}
          <img
            key={image.src}
            src={image.src}
            alt={image.name || "ছবি"}
            onLoad={() => setLoaded(true)}
            className={`max-h-full max-w-full object-contain transition-opacity ${loaded ? "opacity-100" : "opacity-0"}`}
            draggable={false}
          />
        </div>
      </div>
        {!loaded && (
          <div className="pointer-events-none absolute bottom-4 left-1/2 -translate-x-1/2 rounded-full bg-black/60 px-3 py-1 text-[11px] text-white/80">
            <i className="ti ti-loader-2 mr-1 animate-spin" aria-hidden="true" />আসল ছবি লোড হচ্ছে…
          </div>
        )}
        {index > 0 && (
          <button type="button" onClick={() => go(-1)} className={`${btn} absolute left-3 top-1/2 hidden -translate-y-1/2 sm:flex`} aria-label="আগের ছবি">
            <i className="ti ti-chevron-left text-2xl" aria-hidden="true" />
          </button>
        )}
        {index < images.length - 1 && (
          <button type="button" onClick={() => go(1)} className={`${btn} absolute right-3 top-1/2 hidden -translate-y-1/2 sm:flex`} aria-label="পরের ছবি">
            <i className="ti ti-chevron-right text-2xl" aria-hidden="true" />
          </button>
        )}
      </div>

      {image.caption && (
        <div className="max-h-24 overflow-y-auto px-4 py-3 text-center text-sm text-white/90">{image.caption}</div>
      )}
    </div>,
    document.body,
  );
}
