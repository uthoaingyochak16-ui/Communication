import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { incomingCallLookup } from "../../../api/guest.js";
import CallButton from "../../../components/CallButton.jsx";
import PhoneKeys, { cleanNumber, phoneInputCls } from "../../../components/PhoneKeys.jsx";

const POS_KEY = "qf_dialpad_pos";
const clean = (text) => cleanNumber(text).slice(0, 20);

function readPos() {
  try {
    const p = JSON.parse(localStorage.getItem(POS_KEY));
    return Number.isFinite(p?.x) && Number.isFinite(p?.y) ? p : null;
  } catch { return null; }
}

/** Phone: a floating icon that opens the dial pad; both move with a finger, the place is remembered. (PC: FloatingDock.) */
export default function DialPad() {
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState(readPos); // null = the default corner
  const [number, setNumber] = useState("");
  const box = useRef(null);
  const drag = useRef(null);
  const moved = useRef(false);
  const iconPos = useRef(null); // where the icon was before the pad opened

  const clamp = (x, y) => ({
    x: Math.min(Math.max(4, x), Math.max(4, window.innerWidth - (box.current?.offsetWidth || 56) - 4)),
    y: Math.min(Math.max(4, y), Math.max(4, window.innerHeight - (box.current?.offsetHeight || 56) - 4)),
  });
  // the pad is bigger than the icon, and the window may shrink: keep it on the screen
  useLayoutEffect(() => {
    const fit = () => setPos((p) => p && clamp(p.x, p.y));
    fit();
    window.addEventListener("resize", fit);
    return () => window.removeEventListener("resize", fit);
  }, [open]);

  const dragProps = {
    onPointerDown: (e) => {
      if (e.button !== 0 || (open && e.target.closest("button"))) return;
      const rect = box.current.getBoundingClientRect();
      drag.current = { dx: e.clientX - rect.left, dy: e.clientY - rect.top, x: e.clientX, y: e.clientY };
      moved.current = false;
      e.currentTarget.setPointerCapture?.(e.pointerId);
    },
    onPointerMove: (e) => {
      const d = drag.current;
      if (!d) return;
      if (!moved.current && Math.hypot(e.clientX - d.x, e.clientY - d.y) < 5) return; // a click, not a drag
      moved.current = true;
      setPos(clamp(e.clientX - d.dx, e.clientY - d.dy));
    },
    onPointerUp: (e) => {
      if (!drag.current) return;
      const d = drag.current;
      drag.current = null;
      if (!moved.current) return;
      iconPos.current = null; // dragged while open: the icon stays where the pad is now
      try { localStorage.setItem(POS_KEY, JSON.stringify(clamp(e.clientX - d.dx, e.clientY - d.dy))); } catch { /* not remembered */ }
    },
    onPointerCancel: () => { drag.current = null; },
  };

  const show = () => {
    if (moved.current) { moved.current = false; return; } // this click ended a drag
    iconPos.current = pos;
    setOpen(true);
  };
  const close = () => {
    if (iconPos.current) setPos(iconPos.current);
    setOpen(false);
  };

  return createPortal(
    <div ref={box} style={pos ? { left: pos.x, top: pos.y } : undefined} className={`fixed z-[55] ${pos ? "" : "bottom-[112px] right-5"}`}>
      {!open ? (
        <button type="button" {...dragProps} onClick={show} aria-label="ডায়াল প্যাড খুলুন" title="ডায়াল প্যাড — চেপে ধরে সরানো যায়"
          className="flex h-14 w-14 cursor-grab touch-none items-center justify-center rounded-full bg-[#027A48] text-white shadow-lg hover:bg-[#05603A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#027A48]/50 focus-visible:ring-offset-2 active:cursor-grabbing">
          <i className="ti ti-dialpad text-[26px]" aria-hidden="true" />
        </button>
      ) : (
        <DialPadCard number={number} setNumber={setNumber} onClose={close} dragProps={dragProps} />
      )}
    </div>,
    document.body,
  );
}

/** The pad itself: number box, keys, the guest's name for the number, call button. Drag it by its top line. */
export function DialPadCard({ number, setNumber, onClose, dragProps, maxHeight }) {
  const [guest, setGuest] = useState(null);
  const [error, setError] = useState("");
  const callBox = useRef(null);

  // the guest's name for the typed number (only a guest this person may see)
  useEffect(() => {
    setGuest(null);
    if (number.replace(/\D/g, "").length < 10) return undefined;
    let alive = true;
    const t = setTimeout(() => incomingCallLookup(number).then((r) => alive && r.data.customer_id && setGuest(r.data)).catch(() => {}), 350);
    return () => { alive = false; clearTimeout(t); };
  }, [number]);

  const type = (key) => { setError(""); setNumber((n) => clean(n + key)); };

  return (
    <div role="dialog" aria-label="ডায়াল প্যাড" onKeyDown={(e) => e.key === "Escape" && onClose()} style={{ maxHeight: maxHeight || "calc(100vh - 120px)" }}
      className="w-[280px] overflow-y-auto rounded-3xl border border-[#E4E7EC] bg-white p-3 shadow-2xl">
      <div {...dragProps} className="flex cursor-grab touch-none select-none items-center justify-between active:cursor-grabbing">
        <span className="flex items-center gap-1.5 pl-1 text-[13px] font-bold text-[#475467]"><i className="ti ti-grip-vertical" aria-hidden="true" />ডায়াল প্যাড</span>
        <button type="button" onClick={onClose} aria-label="ডায়াল প্যাড বন্ধ করুন" className="flex h-11 w-11 items-center justify-center rounded-full text-[#667085] hover:bg-[#F2F4F7]"><i className="ti ti-x text-[18px]" aria-hidden="true" /></button>
      </div>
      <div data-no-drag="">
        <div className="flex items-center">
          <input autoFocus type="tel" value={number} onChange={(e) => { setError(""); setNumber(clean(e.target.value)); }} aria-label="ফোন নম্বর" placeholder="নম্বর লিখুন"
            onKeyDown={(e) => e.key === "Enter" && callBox.current?.querySelector("button")?.click()}
            className={`${phoneInputCls} pl-11`} />
          <button type="button" disabled={!number} onClick={() => setNumber((n) => n.slice(0, -1))} aria-label="শেষ সংখ্যা মুছুন"
            className="flex h-11 w-11 flex-shrink-0 items-center justify-center rounded-full text-[#475467] hover:bg-[#F2F4F7] disabled:opacity-30"><i className="ti ti-backspace text-[20px]" aria-hidden="true" /></button>
        </div>
        <p className="min-h-[20px] truncate text-center text-[12.5px] font-semibold text-[#027A48]" aria-live="polite">{guest?.name || ""}</p>
        <PhoneKeys onKey={type} plus />
        {error && <p role="alert" className="mt-2 text-center text-[12px] text-[#B42318]">{error}</p>}
        <div ref={callBox} className="mt-3 [&>div>span]:w-full [&>div]:w-full">
          <CallButton phone={number.replace(/\D/g, "").length >= 3 ? number : ""} name={guest?.name || ""} customerId={guest?.customer_id} onError={setError} onStarted={() => { setNumber(""); onClose(); }} label="কল করুন"
            className="flex min-h-[48px] w-full items-center justify-center gap-2 rounded-full bg-[#027A48] text-[15px] font-bold text-white hover:bg-[#05603A] disabled:opacity-40" />
        </div>
      </div>
    </div>
  );
}
