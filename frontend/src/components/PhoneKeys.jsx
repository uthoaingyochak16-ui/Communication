import { useEffect, useRef } from "react";

const KEYS = [["1", ""], ["2", "ABC"], ["3", "DEF"], ["4", "GHI"], ["5", "JKL"], ["6", "MNO"], ["7", "PQRS"], ["8", "TUV"], ["9", "WXYZ"], ["*", ""], ["0", "+"], ["#", ""]];

export const phoneInputCls = "min-h-[48px] w-full min-w-0 bg-transparent text-center text-[22px] font-semibold text-[#101828] outline-none placeholder:text-[15px] placeholder:font-normal placeholder:text-[#667085]";
/** Bangla digits → English; only what a phone number may hold. */
export const cleanNumber = (text) => text.replace(/[০-৯]/g, (d) => "০১২৩৪৫৬৭৮৯".indexOf(d)).replace(/[^\d+*#]/g, "");

/** The 12 phone keys: the dial pad and the keypad of a running call. `plus` = holding 0 gives "+". */
export default function PhoneKeys({ onKey, plus = false }) {
  const hold = useRef(null);
  useEffect(() => () => clearTimeout(hold.current), []);
  const press = (key) => {
    if (!plus || key !== "0") return;
    hold.current = setTimeout(() => { hold.current = "plus"; onKey("+"); }, 500);
  };
  const release = () => { if (hold.current !== "plus") clearTimeout(hold.current); };
  const click = (key) => {
    if (key === "0" && hold.current === "plus") { hold.current = null; return; }
    onKey(key);
  };
  return (
    <div className="grid grid-cols-3 gap-1.5">
      {KEYS.map(([key, sub]) => (
        <button key={key} type="button" onPointerDown={() => press(key)} onPointerUp={release} onPointerLeave={release} onMouseDown={(e) => e.preventDefault() /* typing stays in the number box */} onClick={() => click(key)}
          aria-label={plus && key === "0" ? "0, চেপে ধরলে +" : key}
          className="flex h-[52px] touch-manipulation select-none flex-col items-center justify-center rounded-2xl bg-[#F2F4F7] text-[21px] font-semibold leading-none text-[#101828] hover:bg-[#E4E7EC] active:bg-[#D0D5DD]">
          {key}{sub && (plus || key !== "0") && <span className="mt-1 text-[10px] font-semibold tracking-wider text-[#667085]">{sub}</span>}
        </button>
      ))}
    </div>
  );
}
