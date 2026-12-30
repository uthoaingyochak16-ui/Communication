import { useLayoutEffect, useRef, useState } from "react";
import { formatDate } from "../utils/format.js";

// width / flex classes belong on the wrapper so the box keeps its size
const SIZE = /^(?:[a-z]+:)*(?:w-|min-w-|max-w-|flex-|basis-|shrink|grow|col-span-|self-|order-)/;

/**
 * A date box that always shows the day as 13/10/2026 (day/month/year),
 * whatever language the browser uses. It is the browser's own date input
 * underneath (its text hidden), so the usual calendar opens on click and the
 * value stays "YYYY-MM-DD" like <input type="date">.
 */
export default function DateInput({ value, onChange, className = "", placeholder = "দিন/মাস/বছর", style, type: _type, ...rest }) {
  const ref = useRef(null);
  const [look, setLook] = useState(null); // the box's own padding / font, copied onto the shown text
  const classes = String(className).split(/\s+/).filter(Boolean);
  const outer = classes.filter((c) => SIZE.test(c)).join(" ");
  const inner = classes.filter((c) => !SIZE.test(c)).join(" ");
  useLayoutEffect(() => {
    if (!ref.current) return;
    const cs = getComputedStyle(ref.current);
    setLook({ paddingLeft: `calc(${cs.paddingLeft} + ${cs.borderLeftWidth})`, fontSize: cs.fontSize, fontWeight: cs.fontWeight, fontFamily: cs.fontFamily });
  }, [className]);
  return (
    <span className={`relative inline-flex min-w-0 ${outer}`}>
      <input
        {...rest}
        ref={ref}
        type="date"
        value={value || ""}
        onChange={onChange}
        onClick={(e) => { try { e.currentTarget.showPicker?.(); } catch { /* not allowed here */ } }}
        className={`qf-date-native w-full ${inner}`}
        style={style}
      />
      <span aria-hidden="true" style={look || { paddingLeft: "0.75rem" }}
        className={`pointer-events-none absolute inset-y-0 left-0 flex items-center whitespace-nowrap ${value ? "text-slate-700" : "text-slate-400"}`}>
        {value ? formatDate(value) : placeholder}
      </span>
    </span>
  );
}
