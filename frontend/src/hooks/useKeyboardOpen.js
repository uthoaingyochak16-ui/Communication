import { useEffect, useState } from "react";

const KEYBOARD_MIN = 150; // px the visible area must shrink by to count as an on-screen keyboard

function typesText(el) {
  if (!el || el.disabled || el.readOnly) return false;
  if (el.isContentEditable || el.tagName === "TEXTAREA") return true;
  if (el.tagName !== "INPUT") return false;
  return !/^(button|submit|reset|checkbox|radio|range|color|file|image|hidden)$/i.test(el.type || "text");
}

/**
 * true while the phone's on-screen keyboard is open.
 * Main signal: window.visualViewport shrinking (its `resize` event) compared with the tallest height seen for
 * this screen width (a rotation starts a new baseline; pinch zoom is undone with vv.scale).
 * Without visualViewport: a text box having focus (focusin / focusout).
 */
export default function useKeyboardOpen(enabled = true) {
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!enabled || typeof window === "undefined") {
      setOpen(false);
      return undefined;
    }
    const vv = window.visualViewport;
    if (vv) {
      let tallest = 0;
      let width = 0;
      const check = () => {
        const height = vv.height * (vv.scale || 1);
        if (Math.abs(window.innerWidth - width) > 1) {
          width = window.innerWidth;
          tallest = height;
        }
        if (height > tallest) tallest = height;
        setOpen(tallest - height > KEYBOARD_MIN);
      };
      check();
      vv.addEventListener("resize", check);
      return () => vv.removeEventListener("resize", check);
    }
    const onFocusIn = (event) => setOpen(typesText(event.target));
    const onFocusOut = () => window.setTimeout(() => setOpen(typesText(document.activeElement)), 0);
    document.addEventListener("focusin", onFocusIn);
    document.addEventListener("focusout", onFocusOut);
    return () => {
      document.removeEventListener("focusin", onFocusIn);
      document.removeEventListener("focusout", onFocusOut);
    };
  }, [enabled]);

  return open;
}
