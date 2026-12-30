import { useCallback, useEffect, useRef, useState } from "react";

/**
 * Crop & adjust an image before upload.
 *  - drag (or arrow keys) to move · wheel / pinch / slider / +− to zoom (down to "fit")
 *  - rotate 90° either way, fine rotation ±45°, flip horizontally / vertically
 *  - brightness, contrast, saturation, one-tap looks (সাদা-কালো, উষ্ণ …)
 *  - colour for any empty area · rule-of-thirds grid · live preview of the result
 *
 * <ImageCropModal file={file} shape="circle" aspect={1} onClose={(err?) => …} onDone={async (croppedFile, originalFile) => …} />
 * shape: "circle" (profile photos) | "rect" (covers). aspect = width / height.
 */
const FRAME_W = 280;
const MAX_ZOOM = 5;
const DEFAULT_ADJUST = { brightness: 100, contrast: 100, saturate: 100, look: "none" };
const LOOKS = [
  { key: "none", label: "স্বাভাবিক", css: "" },
  { key: "bw", label: "সাদা-কালো", css: "grayscale(100%)" },
  { key: "warm", label: "উষ্ণ", css: "sepia(28%) saturate(115%)" },
  { key: "cool", label: "শীতল", css: "hue-rotate(-12deg) saturate(92%)" },
  { key: "vivid", label: "উজ্জ্বল রং", css: "saturate(135%) contrast(106%)" },
  { key: "soft", label: "নরম", css: "contrast(90%) brightness(106%)" },
];
const BACKGROUNDS = [
  { key: "#ffffff", label: "সাদা" },
  { key: "#f2f4f7", label: "হালকা ধূসর" },
  { key: "#101828", label: "কালো" },
  { key: "#eef4ff", label: "হালকা নীল" },
];

function filterCss(a) {
  const look = LOOKS.find((l) => l.key === a.look)?.css || "";
  return `brightness(${a.brightness}%) contrast(${a.contrast}%) saturate(${a.saturate}%) ${look}`.trim();
}

export default function ImageCropModal({ file, onClose, onDone, shape = "circle", aspect = 1, title = "ছবি ক্রপ করুন", outputWidth = 800 }) {
  const [source, setSource] = useState("");
  const [natural, setNatural] = useState({ w: 0, h: 0 });
  const [zoom, setZoom] = useState(1);
  const [offset, setOffset] = useState({ x: 0, y: 0 }); // px inside the frame
  const [quarter, setQuarter] = useState(0); // 0 | 90 | 180 | 270
  const [fine, setFine] = useState(0); // −45 … 45
  const [flip, setFlip] = useState({ x: 1, y: 1 });
  const [adjust, setAdjust] = useState(DEFAULT_ADJUST);
  const [background, setBackground] = useState("#ffffff");
  const [grid, setGrid] = useState(true);
  const [dragging, setDragging] = useState(false);
  const [preview, setPreview] = useState("");
  const [busy, setBusy] = useState(false);
  const imgRef = useRef(null);
  const pointers = useRef(new Map());
  const gesture = useRef(null);

  const frameW = FRAME_W;
  const frameH = Math.round(frameW / aspect);

  useEffect(() => {
    const url = URL.createObjectURL(file);
    setSource(url);
    const img = new Image();
    img.onload = () => {
      imgRef.current = img;
      setNatural({ w: img.naturalWidth, h: img.naturalHeight });
    };
    img.src = url;
    return () => URL.revokeObjectURL(url);
  }, [file]);

  // zoom 1 = the picture covers the frame (for the current quarter turn)
  const sideways = quarter % 180 === 90;
  const effW = sideways ? natural.h : natural.w;
  const effH = sideways ? natural.w : natural.h;
  const coverScale = natural.w ? Math.max(frameW / effW, frameH / effH) : 1;
  const fitScale = natural.w ? Math.min(frameW / effW, frameH / effH) : 1;
  const minZoom = Math.min(1, fitScale / coverScale);
  const dispW = natural.w * coverScale * zoom;
  const dispH = natural.h * coverScale * zoom;
  const degrees = quarter + fine;
  const filter = filterCss(adjust);

  const clamp = useCallback((next, w = dispW, h = dispH) => {
    // keep at least part of the picture inside the frame
    const maxX = Math.max(0, (Math.max(w, h) + frameW) / 2 - 24);
    const maxY = Math.max(0, (Math.max(w, h) + frameH) / 2 - 24);
    return { x: Math.min(maxX, Math.max(-maxX, next.x)), y: Math.min(maxY, Math.max(-maxY, next.y)) };
  }, [dispW, dispH, frameW, frameH]);

  const changeZoom = useCallback((z) => {
    const nz = Math.min(MAX_ZOOM, Math.max(minZoom, Number(z.toFixed(3))));
    setZoom(nz);
    setOffset((o) => clamp(o, natural.w * coverScale * nz, natural.h * coverScale * nz));
  }, [minZoom, clamp, natural, coverScale]);

  // the one drawing routine — used for the live preview AND the final file
  const draw = useCallback((outW) => {
    const img = imgRef.current;
    if (!img) return null;
    const outH = Math.round(outW / aspect);
    const canvas = document.createElement("canvas");
    canvas.width = outW;
    canvas.height = outH;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = background;
    ctx.fillRect(0, 0, outW, outH);
    const k = outW / frameW;
    ctx.save();
    ctx.translate(outW / 2 + offset.x * k, outH / 2 + offset.y * k);
    ctx.rotate((degrees * Math.PI) / 180);
    ctx.scale(flip.x, flip.y);
    ctx.filter = filter;
    ctx.drawImage(img, (-dispW * k) / 2, (-dispH * k) / 2, dispW * k, dispH * k);
    ctx.restore();
    return canvas;
  }, [aspect, background, frameW, offset, degrees, flip, filter, dispW, dispH]);

  // small live preview of the exact result
  useEffect(() => {
    if (!natural.w) return undefined;
    const t = setTimeout(() => {
      const c = draw(160);
      if (c) setPreview(c.toDataURL("image/jpeg", 0.85));
    }, 60);
    return () => clearTimeout(t);
  }, [draw, natural.w]);

  function resetAll() {
    setZoom(1);
    setOffset({ x: 0, y: 0 });
    setQuarter(0);
    setFine(0);
    setFlip({ x: 1, y: 1 });
    setAdjust(DEFAULT_ADJUST);
    setBackground("#ffffff");
  }

  function rotateBy(step) {
    setQuarter((q) => (q + step + 360) % 360);
    setZoom((z) => Math.max(z, 1));
    setOffset({ x: 0, y: 0 });
  }

  // pointer: one finger / mouse drags, two fingers pinch-zoom
  function onPointerDown(e) {
    e.currentTarget.setPointerCapture(e.pointerId);
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    const pts = [...pointers.current.values()];
    gesture.current = pts.length === 2
      ? { pinch: Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y), zoom }
      : { x: e.clientX, y: e.clientY, start: offset };
    setDragging(true);
  }
  function onPointerMove(e) {
    if (!pointers.current.has(e.pointerId) || !gesture.current) return;
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    const pts = [...pointers.current.values()];
    const g = gesture.current;
    if (g.pinch && pts.length === 2) {
      changeZoom(g.zoom * (Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y) / g.pinch));
    } else if (!g.pinch) {
      setOffset(clamp({ x: g.start.x + (e.clientX - g.x), y: g.start.y + (e.clientY - g.y) }));
    }
  }
  function onPointerUp(e) {
    pointers.current.delete(e.pointerId);
    if (pointers.current.size === 0) {
      gesture.current = null;
      setDragging(false);
    } else {
      const [p] = [...pointers.current.values()];
      gesture.current = { x: p.x, y: p.y, start: offset };
    }
  }
  function onKeyDown(e) {
    const step = e.shiftKey ? 20 : 4;
    const moves = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
    if (moves[e.key]) {
      e.preventDefault();
      setOffset((o) => clamp({ x: o.x + moves[e.key][0], y: o.y + moves[e.key][1] }));
    } else if (e.key === "+" || e.key === "=") changeZoom(zoom + 0.1);
    else if (e.key === "-") changeZoom(zoom - 0.1);
    else if (e.key.toLowerCase() === "r") rotateBy(e.shiftKey ? -90 : 90);
  }

  async function crop() {
    if (!natural.w) return;
    setBusy(true);
    try {
      const canvas = draw(outputWidth);
      const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.92));
      if (!blob) throw new Error("crop failed");
      const base = (file.name || "image").replace(/\.[^.]+$/, "");
      await onDone(new File([blob], `${base}-crop.jpg`, { type: "image/jpeg" }), file);
    } catch {
      onClose("ছবি ক্রপ করা যায়নি।");
    } finally {
      setBusy(false);
    }
  }

  const tool = "flex h-8 w-8 items-center justify-center rounded-lg border border-[#E4E7EC] bg-white text-[#344054] hover:border-[#2554C7] hover:text-[#2554C7] disabled:opacity-40";
  const toolOn = "border-[#2554C7] bg-[#EEF4FF] text-[#2554C7]";
  const round = shape === "circle" ? "rounded-full" : "rounded-xl";
  const adjusted = adjust.brightness !== 100 || adjust.contrast !== 100 || adjust.saturate !== 100 || adjust.look !== "none";

  return (
    <div className="fixed inset-0 z-[80] flex items-center justify-center bg-black/55 p-3" role="dialog" aria-modal="true" aria-label={title}>
      <div className="flex max-h-[94vh] w-full max-w-[440px] flex-col rounded-2xl bg-white shadow-xl">
        <div className="flex items-center justify-between border-b border-[#EAECF0] px-4 py-3">
          <h2 className="text-sm font-black text-[#101828]">{title}</h2>
          <button type="button" onClick={() => onClose()} aria-label="বন্ধ" className="rounded-lg px-2 py-1 text-[#667085] hover:bg-[#F2F4F7]">✕</button>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto px-4 py-3">
          {/* frame */}
          <div
            tabIndex={0}
            aria-label="ছবির অংশ — টেনে সরান, অ্যারো কী দিয়েও সরানো যায়"
            className={`relative mx-auto touch-none select-none overflow-hidden outline-none ring-4 ring-[#EEF4FF] focus-visible:ring-[#B2CCFF] ${round}`}
            style={{ width: frameW, height: frameH, maxWidth: "100%", background, cursor: dragging ? "grabbing" : "grab" }}
            onPointerDown={onPointerDown}
            onPointerMove={onPointerMove}
            onPointerUp={onPointerUp}
            onPointerCancel={onPointerUp}
            onWheel={(e) => changeZoom(zoom * (e.deltaY < 0 ? 1.08 : 1 / 1.08))}
            onDoubleClick={() => setOffset({ x: 0, y: 0 })}
            onKeyDown={onKeyDown}
          >
            {source && natural.w > 0 && (
              <img
                src={source}
                alt="ক্রপের প্রিভিউ"
                draggable={false}
                className="pointer-events-none absolute left-1/2 top-1/2 max-w-none"
                style={{
                  width: dispW,
                  height: dispH,
                  filter,
                  transform: `translate(-50%, -50%) translate(${offset.x}px, ${offset.y}px) rotate(${degrees}deg) scale(${flip.x}, ${flip.y})`,
                }}
              />
            )}
            {grid && (
              <div className="pointer-events-none absolute inset-0" aria-hidden="true"
                style={{
                  opacity: dragging ? 0.9 : 0.45,
                  backgroundImage: "linear-gradient(to right, rgba(255,255,255,.75) 1px, transparent 1px), linear-gradient(to bottom, rgba(255,255,255,.75) 1px, transparent 1px)",
                  backgroundSize: `${frameW / 3}px ${frameH / 3}px`,
                  backgroundPosition: `${frameW / 3}px ${frameH / 3}px`,
                  transition: "opacity .2s",
                }}
              />
            )}
          </div>
          <p className="mt-2 text-center text-[10.5px] text-[#667085]">টেনে সরান · চাকা / দুই আঙুলে জুম · ডাবল-ক্লিকে মাঝখানে · অ্যারো কী, + − , R</p>

          {/* toolbar */}
          <div className="mt-3 flex flex-wrap items-center justify-center gap-1.5">
            <button type="button" className={tool} title="ছোট করুন" onClick={() => changeZoom(zoom / 1.15)} disabled={zoom <= minZoom}><i className="ti ti-zoom-out" /></button>
            <button type="button" className={tool} title="বড় করুন" onClick={() => changeZoom(zoom * 1.15)} disabled={zoom >= MAX_ZOOM}><i className="ti ti-zoom-in" /></button>
            <button type="button" className={tool} title="পুরো ছবি ফ্রেমে আনুন" onClick={() => { changeZoom(minZoom); setOffset({ x: 0, y: 0 }); }}><i className="ti ti-arrows-maximize" /></button>
            <span className="mx-0.5 h-5 w-px bg-[#EAECF0]" />
            <button type="button" className={tool} title="বাঁয়ে ৯০° ঘোরান" onClick={() => rotateBy(-90)}><i className="ti ti-rotate-2" /></button>
            <button type="button" className={tool} title="ডানে ৯০° ঘোরান" onClick={() => rotateBy(90)}><i className="ti ti-rotate-clockwise-2" /></button>
            <button type="button" className={`${tool} ${flip.x < 0 ? toolOn : ""}`} title="ডান-বাঁ উল্টান" onClick={() => setFlip((f) => ({ ...f, x: -f.x }))}><i className="ti ti-flip-vertical" /></button>
            <button type="button" className={`${tool} ${flip.y < 0 ? toolOn : ""}`} title="উপর-নিচ উল্টান" onClick={() => setFlip((f) => ({ ...f, y: -f.y }))}><i className="ti ti-flip-horizontal" /></button>
            <span className="mx-0.5 h-5 w-px bg-[#EAECF0]" />
            <button type="button" className={`${tool} ${grid ? toolOn : ""}`} title="গ্রিড দেখান / লুকান" onClick={() => setGrid((g) => !g)}><i className="ti ti-grid-3x3" /></button>
            <button type="button" className={tool} title="মাঝখানে আনুন" onClick={() => setOffset({ x: 0, y: 0 })}><i className="ti ti-focus-centered" /></button>
            <button type="button" className={tool} title="সব আগের মতো করুন" onClick={resetAll}><i className="ti ti-refresh" /></button>
          </div>

          {/* size & angle */}
          <div className="mt-3 space-y-2 rounded-xl border border-[#EAECF0] p-3">
            <Slider label="জুম" value={zoom} min={minZoom} max={MAX_ZOOM} step={0.01} display={`${Math.round(zoom * 100)}%`} onChange={changeZoom} />
            <Slider label="ঘোরানো" value={fine} min={-45} max={45} step={0.5} display={`${degrees % 360 === 0 ? 0 : ((degrees + 540) % 360) - 180}°`} onChange={setFine} onReset={() => setFine(0)} />
          </div>

          {/* light & colour */}
          <div className="mt-2 space-y-2 rounded-xl border border-[#EAECF0] p-3">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-black uppercase tracking-wide text-[#667085]">আলো ও রং</span>
              {adjusted && <button type="button" onClick={() => setAdjust(DEFAULT_ADJUST)} className="text-[11px] font-bold text-[#2554C7] hover:underline">আগের মতো</button>}
            </div>
            <Slider label="উজ্জ্বলতা" value={adjust.brightness} min={50} max={150} step={1} display={`${adjust.brightness - 100 > 0 ? "+" : ""}${adjust.brightness - 100}`} onChange={(v) => setAdjust((a) => ({ ...a, brightness: v }))} onReset={() => setAdjust((a) => ({ ...a, brightness: 100 }))} />
            <Slider label="কনট্রাস্ট" value={adjust.contrast} min={50} max={150} step={1} display={`${adjust.contrast - 100 > 0 ? "+" : ""}${adjust.contrast - 100}`} onChange={(v) => setAdjust((a) => ({ ...a, contrast: v }))} onReset={() => setAdjust((a) => ({ ...a, contrast: 100 }))} />
            <Slider label="রঙের গাঢ়তা" value={adjust.saturate} min={0} max={200} step={1} display={`${adjust.saturate - 100 > 0 ? "+" : ""}${adjust.saturate - 100}`} onChange={(v) => setAdjust((a) => ({ ...a, saturate: v }))} onReset={() => setAdjust((a) => ({ ...a, saturate: 100 }))} />
            <div className="flex flex-wrap gap-1.5 pt-1">
              {LOOKS.map((look) => (
                <button key={look.key} type="button" onClick={() => setAdjust((a) => ({ ...a, look: look.key }))}
                  className={`rounded-full border px-2.5 py-1 text-[11px] font-bold ${adjust.look === look.key ? "border-[#2554C7] bg-[#EEF4FF] text-[#2554C7]" : "border-[#E4E7EC] text-[#475467] hover:border-[#98A2B3]"}`}>
                  {look.label}
                </button>
              ))}
            </div>
          </div>

          {/* empty-area colour + result */}
          <div className="mt-2 flex items-center gap-3 rounded-xl border border-[#EAECF0] p-3">
            <div className="min-w-0 flex-1">
              <div className="text-[11px] font-black uppercase tracking-wide text-[#667085]">খালি জায়গার রং</div>
              <div className="mt-1.5 flex gap-1.5">
                {BACKGROUNDS.map((b) => (
                  <button key={b.key} type="button" title={b.label} aria-label={b.label} onClick={() => setBackground(b.key)}
                    className={`h-6 w-6 rounded-full border ${background === b.key ? "ring-2 ring-[#2554C7] ring-offset-1" : "border-[#D0D5DD]"}`}
                    style={{ background: b.key }} />
                ))}
              </div>
              <div className="mt-1 text-[10px] text-[#98A2B3]">ছবি ছোট করলে বা ঘোরালে ফাঁকা অংশে এই রং বসবে।</div>
            </div>
            <div className="flex flex-shrink-0 flex-col items-center gap-1">
              {preview
                ? <img src={preview} alt="ফলাফল" className={`h-16 border border-[#E4E7EC] object-cover ${round}`} style={{ width: shape === "circle" ? 64 : Math.round(64 * aspect) }} />
                : <div className={`h-16 w-16 animate-pulse bg-[#F2F4F7] ${round}`} />}
              <span className="text-[10px] font-semibold text-[#667085]">ফলাফল</span>
            </div>
          </div>
        </div>

        <div className="flex justify-end gap-2 border-t border-[#EAECF0] px-4 py-3">
          <button type="button" onClick={() => onClose()} className="rounded-lg border border-[#D0D5DD] px-4 py-2 text-xs font-bold text-[#344054]">বাতিল</button>
          <button type="button" onClick={crop} disabled={busy || !natural.w} className="rounded-lg bg-[#2554C7] px-4 py-2 text-xs font-bold text-white disabled:opacity-50">
            {busy ? "প্রস্তুত হচ্ছে…" : "ক্রপ করে সেট করুন"}
          </button>
        </div>
      </div>
    </div>
  );
}

function Slider({ label, value, min, max, step, display, onChange, onReset }) {
  return (
    <label className="flex items-center gap-2.5 text-[12px] font-bold text-[#344054]">
      <span className="w-20 flex-shrink-0">{label}</span>
      <input className="min-w-0 flex-1 accent-[#2554C7]" type="range" min={min} max={max} step={step} value={value}
        onChange={(e) => onChange(Number(e.target.value))} onDoubleClick={onReset} />
      <span className="w-11 flex-shrink-0 text-right text-[11px] tabular-nums text-[#667085]">{display}</span>
    </label>
  );
}
