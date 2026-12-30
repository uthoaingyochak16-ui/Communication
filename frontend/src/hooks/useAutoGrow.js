import { useLayoutEffect, useRef } from "react";

/** A textarea that grows with what is typed (up to `maxPx`, then it scrolls), so a long message stays readable
 *  while it is written. Returns the ref to put on the <textarea>. */
export default function useAutoGrow(value, maxPx = 160, targetRef = null) {
  const internalRef = useRef(null);
  const ref = targetRef || internalRef;
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight + 2, maxPx)}px`;
    el.style.overflowY = el.scrollHeight + 2 > maxPx ? "auto" : "hidden";
  }, [value, maxPx, ref]);
  return ref;
}
