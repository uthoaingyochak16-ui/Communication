import { createContext, useContext, useEffect, useRef, useState } from "react";

/** Phone top / bottom bars that hide on scroll (AdminApp). The value is { pin, focus }: counter setters —
 *  pin: pages that keep the bars on screen; focus: pages that take the whole screen (bars away). */
export const MobileBarsContext = createContext(null);

function useCount(kind, active) {
  const ctx = useContext(MobileBarsContext);
  const change = ctx?.[kind];
  useEffect(() => {
    if (!active || !change) return undefined;
    change((count) => count + 1);
    return () => change((count) => count - 1);
  }, [active, change]);
}

/** Keeps the phone bars on screen while this page is open (e.g. a form where they must not move).
 *  Pages listed in AdminApp's MOBILE_BARS_STAY need nothing. */
export function useKeepMobileBars(active = true) {
  useCount("pin", active);
}

/** While `active` (e.g. a chat conversation is open on a phone) the top and bottom bars go away and the page
 *  gets the whole screen; when it turns false (back to the list) they come back. No effect on a PC. */
export function useHideMobileBars(active = true) {
  useCount("focus", active);
}

/** true when keyboard focus (not a tap) is inside the bar, or one of its menus is open: the bar must not hide. */
export function barIsBusy(el) {
  if (!el) return false;
  if (el.querySelector('[aria-expanded="true"]')) return true;
  try {
    return Boolean(el.querySelector(":focus-visible"));
  } catch {
    return false;
  }
}

/** A page whose list scrolls inside its own box (Social Inbox, user 19 Dec 2026): scrolling any box inside
 *  `ref` down hides the phone's top and bottom bars and gives their room to the page; a small scroll up (or the
 *  very top) brings them back. Same feel as the other pages (hooks/useHideOnScroll.js). Phones only. */
export function useHideMobileBarsOnScroll(ref, enabled = true, { threshold = 24, revealDelta = 10, topZone = 48 } = {}) {
  const [away, setAway] = useState(false);
  const awayRef = useRef(false);
  useEffect(() => {
    const el = ref.current;
    const phone = typeof window !== "undefined" && window.matchMedia?.("(max-width: 767px)").matches;
    const set = (value) => { if (awayRef.current !== value) { awayRef.current = value; setAway(value); } };
    if (!enabled || !el || !phone) { set(false); return undefined; }
    const seen = new WeakMap(); // per scrolling box: {last, anchor, dir, height}
    let frame = 0;
    let target = null;
    const read = () => {
      frame = 0;
      const box = target;
      if (!box || box === document || !box.isConnected) return;
      const y = Math.min(Math.max(box.scrollTop, 0), Math.max(0, box.scrollHeight - box.clientHeight));
      // a box seen for the first time started at the top (one fast fling can be a single scroll event)
      const s = seen.get(box) || { last: 0, anchor: 0, dir: 0, height: box.clientHeight };
      seen.set(box, s);
      if (box.clientHeight !== s.height) { s.height = box.clientHeight; s.last = s.anchor = y; s.dir = 0; return; }
      if (y <= 0) { s.last = s.anchor = 0; s.dir = 0; set(false); return; }
      const delta = y - s.last;
      if (!delta) return;
      const dir = delta > 0 ? 1 : -1;
      if (dir !== s.dir) { s.dir = dir; s.anchor = s.last; }
      s.last = y;
      if (dir > 0 && y > topZone && y - s.anchor >= threshold) set(true);
      else if (dir < 0 && s.anchor - y >= revealDelta) set(false);
    };
    const onScroll = (event) => {
      if (event.target?.closest?.("[data-ai-panel]")) return;
      target = event.target;
      if (!frame) frame = window.requestAnimationFrame(read);
    };
    el.addEventListener("scroll", onScroll, { capture: true, passive: true });
    return () => {
      el.removeEventListener("scroll", onScroll, { capture: true });
      if (frame) window.cancelAnimationFrame(frame);
      set(false);
    };
  }, [ref, enabled, threshold, revealDelta, topZone]);
  return away;
}
