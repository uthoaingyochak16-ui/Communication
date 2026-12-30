import { useLayoutEffect, useRef } from "react";

/**
 * A text box that starts `minRows` lines high and grows with the text — no inner scrollbar
 * (user, 14 Dec 2026: every text box of the daily report form). `onChange` gets the text.
 */
export default function GrowingText({ value, onChange, minRows = 1, className = "input w-full", ...rest }) {
  const ref = useRef(null);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    const border = el.offsetHeight - el.clientHeight;
    el.style.height = `${el.scrollHeight + border}px`;
  }, [value]);
  return (
    <textarea {...rest} ref={ref} rows={minRows} value={value ?? ""} onChange={(e) => onChange(e.target.value)}
      data-grow="1" className={`${className} qf-grow resize-none overflow-hidden`} />
  );
}
