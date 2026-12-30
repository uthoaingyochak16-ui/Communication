import { useEffect, useRef, useState } from "react";
import { DialPadCard } from "../pages/admin/calls/DialPad.jsx";

// PC: the dial pad, the new-lead button and the AI button sit in ONE see-through card and move together (user, 22 Dec
// 2026). Right-click the card to change its view (horizontal / vertical) and size — both are saved as the default for
// this browser (user, 23 Dec 2026). A phone keeps its own places: AI in the bottom bar, the dial pad on the call list.
const POS_KEY = "qf_dock_pos";
const BTN_KEY = "qf_dock_btn";       // icon button size in px (the card scales from it)
const ORIENT_KEY = "qf_dock_orient"; // "h" | "v"
const GAP = 6;
const PAD = 6;
const EDGE = 8; // never closer than this to the window's edge
const CORNER = { right: 20, bottom: 20 };
const DIAL_W = 280;
const DIAL_H = 450;
const MIN_BTN = 30;
const MAX_BTN = 76;
const DEF_BTN = 44;
const PRESETS = [["ছোট", 38], ["মাঝারি", 44], ["বড়", 54]];

function readPos() {
  try {
    const p = JSON.parse(localStorage.getItem(POS_KEY));
    return Number.isFinite(p?.right) && Number.isFinite(p?.bottom) ? p : CORNER;
  } catch { return CORNER; }
}
function clampBtn(n) { return Math.min(MAX_BTN, Math.max(MIN_BTN, Math.round(n) || DEF_BTN)); }
function readBtn() {
  try { return clampBtn(Number(localStorage.getItem(BTN_KEY)) || DEF_BTN); } catch { return DEF_BTN; }
}
function readOrient() {
  try { return localStorage.getItem(ORIENT_KEY) === "v" ? "v" : "h"; } catch { return "h"; }
}

/** `onOpenAi` empty = no AI button (no permission, or the panel is open already); `onNewLead` empty = no lead button;
 *  `inset` = the docked AI panel's width. */
export default function FloatingDock({ canCall, onOpenAi, onNewLead, aiRef, inset = 0 }) {
  const [pos, setPos] = useState(readPos); // distance from the right / bottom edge: stays in the corner when the window grows
  const [btn, setBtnState] = useState(readBtn);     // the saved default icon size
  const [orient, setOrientState] = useState(readOrient); // the saved default view
  const [dragging, setDragging] = useState(false);
  const [dialOpen, setDialOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [number, setNumber] = useState("");
  const [, setWin] = useState("");
  const moved = useRef(false);
  const dialRef = useRef(null);

  useEffect(() => {
    const onResize = () => setWin(`${window.innerWidth}x${window.innerHeight}`);
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  const count = (canCall ? 1 : 0) + (onNewLead ? 1 : 0) + (onOpenAi ? 1 : 0);
  if (!count) return null;

  const vertical = orient === "v";
  const grip = Math.max(11, Math.round(btn * 0.3));
  const iconSize = Math.round(btn * 0.5);
  const along = grip + count * (btn + GAP) + 2 * PAD + 2; // length down the row / column
  const across = btn + 2 * PAD + 2;
  const width = vertical ? across : along;
  const height = vertical ? along : across;
  const clamp = (p) => ({
    right: Math.min(Math.max(EDGE, window.innerWidth - width - EDGE), Math.max(EDGE + inset, p.right)),
    bottom: Math.min(Math.max(EDGE, window.innerHeight - height - EDGE), Math.max(EDGE, p.bottom)),
  });
  const at = clamp(pos);
  const save = (p) => {
    setPos(p);
    try { localStorage.setItem(POS_KEY, JSON.stringify(p)); } catch { /* storage blocked: this page only */ }
  };
  const setBtn = (n) => {
    const v = clampBtn(n);
    setBtnState(v);
    try { localStorage.setItem(BTN_KEY, String(v)); } catch { /* storage blocked */ }
  };
  const setOrient = (o) => {
    setOrientState(o);
    try { localStorage.setItem(ORIENT_KEY, o); } catch { /* storage blocked */ }
  };

  // press anywhere on the card (an icon too) and drag; a short press on an icon is a click
  const startMove = (e) => {
    if (e.button !== 0 || e.target.closest("[data-no-drag]")) return;
    const from = { x: e.clientX, y: e.clientY, ...at };
    moved.current = false;
    const move = (ev) => {
      if (!moved.current && Math.hypot(ev.clientX - from.x, ev.clientY - from.y) < 5) return;
      moved.current = true;
      setDragging(true);
      save(clamp({ right: from.right - (ev.clientX - from.x), bottom: from.bottom - (ev.clientY - from.y) }));
    };
    const up = () => {
      setDragging(false);
      setTimeout(() => { moved.current = false; }, 0); // after the click that ends a drag
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", up);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", up);
  };
  // keyboard: Shift + arrows move the card; Shift + Home puts it back in the corner
  const keyMove = (e) => {
    if (!e.shiftKey || e.target.closest("[data-no-drag]")) return;
    const d = 24;
    const next = { ArrowLeft: { ...at, right: at.right + d }, ArrowRight: { ...at, right: at.right - d },
      ArrowUp: { ...at, bottom: at.bottom + d }, ArrowDown: { ...at, bottom: at.bottom - d }, Home: CORNER }[e.key];
    if (!next) return;
    e.preventDefault();
    save(clamp(next));
  };
  const closeDial = () => { setDialOpen(false); setTimeout(() => dialRef.current?.focus(), 0); };

  // the pad opens beside the card: left of it when there is room, else right; always inside the window
  const padLeft = at.right + width + GAP + DIAL_W + EDGE <= window.innerWidth;
  const padBottom = Math.max(EDGE, Math.min(at.bottom, window.innerHeight - DIAL_H - EDGE));
  const button = "flex flex-none items-center justify-center rounded-full text-white shadow-md transition-colors focus-visible:outline-none focus-visible:ring-4";
  const btnStyle = { width: btn, height: btn };
  const iconStyle = { fontSize: iconSize };
  // keep the right-click menu fully on screen (above the dock by default; clamped when the dock sits near an edge)
  const MENU_W = 208, MENU_H = 220; // w-52; approx menu height
  const menuRight = Math.max(EDGE, Math.min(at.right, window.innerWidth - EDGE - MENU_W));
  const menuBottom = Math.max(EDGE, Math.min(at.bottom + height + GAP, window.innerHeight - EDGE - MENU_H));

  return (
    <div data-ai-launcher="" data-testid="floating-dock" onPointerDown={startMove} onKeyDown={keyMove}
      onContextMenu={(e) => { e.preventDefault(); setMenuOpen((v) => !v); }}
      onClickCapture={(e) => { if (moved.current) { e.preventDefault(); e.stopPropagation(); } }}>
      {canCall && dialOpen && (
        <div className="fixed z-[56]" style={{ width: DIAL_W, right: padLeft ? at.right + width + GAP : at.right - GAP - DIAL_W, bottom: padBottom }}>
          <DialPadCard number={number} setNumber={setNumber} onClose={closeDial} maxHeight={window.innerHeight - padBottom - EDGE} />
        </div>
      )}
      {menuOpen && (
        <>
          <div className="fixed inset-0 z-[56]" onPointerDown={(e) => { e.stopPropagation(); setMenuOpen(false); }} />
          <div data-no-drag onPointerDown={(e) => e.stopPropagation()} className="fixed z-[57] flex w-52 flex-col overflow-hidden rounded-xl border border-slate-200 bg-white py-1 text-sm shadow-xl"
            style={{ right: menuRight, bottom: menuBottom }}>
            <span className="px-3 py-1 text-[11px] font-bold text-slate-400">ভিউ</span>
            <div className="flex gap-1 px-2 pb-1">
              {[["অনুভূমিক", "h"], ["উল্লম্ব", "v"]].map(([label, key]) => (
                <button key={key} type="button" onClick={() => setOrient(key)}
                  className={`flex-1 rounded-lg border px-2 py-1 text-xs font-bold ${orient === key ? "border-[#2554C7] bg-[#EEF4FF] text-[#2554C7]" : "border-slate-200 text-slate-600 hover:bg-slate-50"}`}>
                  {label}
                </button>
              ))}
            </div>
            <span className="px-3 pt-1 text-[11px] font-bold text-slate-400">আকার (px)</span>
            <div className="flex items-center gap-2 px-3 py-1">
              <input type="range" min={MIN_BTN} max={MAX_BTN} value={btn} onChange={(e) => setBtn(e.target.value)} className="flex-1 accent-[#2554C7]" aria-label="আকার" />
              <input type="number" min={MIN_BTN} max={MAX_BTN} value={btn} onChange={(e) => setBtn(e.target.value)}
                className="w-14 rounded-lg border border-slate-200 px-2 py-1 text-xs" aria-label="আকার সংখ্যায়" />
            </div>
            <div className="flex gap-1 px-2 pb-1">
              {PRESETS.map(([label, px]) => (
                <button key={px} type="button" onClick={() => setBtn(px)} className={`flex-1 rounded-lg border px-1 py-1 text-xs ${btn === px ? "border-[#2554C7] bg-[#EEF4FF] text-[#2554C7]" : "border-slate-200 text-slate-600 hover:bg-slate-50"}`}>
                  {label}
                </button>
              ))}
            </div>
            <span className="px-3 pb-1 pt-0.5 text-[10px] text-slate-400">আকার ও ভিউ এই ব্রাউজারে ডিফল্ট হিসেবে থাকে।</span>
          </div>
        </>
      )}
      <div role="group" aria-label="ডায়াল প্যাড ও Quantum AI"
        style={{ right: at.right, bottom: at.bottom, width, height, padding: PAD, gap: GAP }}
        className={`fixed z-[55] flex touch-none select-none items-center rounded-full border border-slate-400/40 bg-white/30 shadow-lg backdrop-blur-md ${vertical ? "flex-col" : ""} ${dragging ? "cursor-grabbing ring-4 ring-[#B2CCFF]" : "cursor-grab"}`}>
        <span onDoubleClick={() => save(CORNER)} title="টেনে সরান · দুবার চাপলে কোণে ফেরে · ডান-ক্লিকে ভিউ ও আকার বদলান"
          style={vertical ? { height: grip } : { width: grip }}
          className={`flex flex-none items-center justify-center text-[#475467] ${vertical ? "w-full" : "h-full"}`}>
          <i className={`ti ${vertical ? "ti-grip-horizontal" : "ti-grip-vertical"}`} style={{ fontSize: Math.round(grip * 1.15) }} aria-hidden="true" />
        </span>
        {canCall && (
          <button ref={dialRef} type="button" onClick={() => setDialOpen((v) => !v)} aria-expanded={dialOpen}
            aria-label={dialOpen ? "ডায়াল প্যাড বন্ধ করুন" : "ডায়াল প্যাড খুলুন"} title="ডায়াল প্যাড — টেনে সরানো যায়"
            style={btnStyle} className={`${button} bg-[#027A48] hover:bg-[#05603A] focus-visible:ring-[#027A48]/40`}>
            <i className="ti ti-dialpad" style={iconStyle} aria-hidden="true" />
          </button>
        )}
        {onNewLead && (
          <button type="button" onClick={onNewLead} aria-label="নতুন লিড এন্ট্রি" title="নতুন লিড এন্ট্রি"
            style={btnStyle} className={`${button} bg-[#5925DC] hover:bg-[#4A1FB8] focus-visible:ring-[#5925DC]/40`}>
            <i className="ti ti-plus" style={iconStyle} aria-hidden="true" />
          </button>
        )}
        {onOpenAi && (
          <button ref={aiRef} type="button" onClick={onOpenAi}
            aria-label="AI প্যানেল খুলুন (Alt+I)। সরাতে টেনে নিন বা Shift + তীর চাপুন; Shift + Home কোণে ফেরায়।"
            title="Quantum AI — চাপলে প্যানেল খোলে (Alt+I) · টেনে সরানো যায়"
            style={btnStyle} className={`${button} bg-[#2554C7] hover:bg-[#1D45A6] focus-visible:ring-[#B2CCFF]`}>
            <i className="ti ti-quantum-ai" style={iconStyle} aria-hidden="true" />
          </button>
        )}
      </div>
    </div>
  );
}
