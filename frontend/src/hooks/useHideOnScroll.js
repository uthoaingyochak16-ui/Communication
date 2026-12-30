import { useCallback, useEffect, useRef, useState } from "react";

/**
 * Phone bars that slide away while the work area is scrolled down and come back on a small scroll up.
 *
 * Listens to real `scroll` events of `ref.current` (passive, read once per animation frame) and sets
 * React state only when hidden ↔ shown changes.
 * - hides after `threshold` px of scrolling down, and only below `topZone` (the top bar's height)
 * - shows again after `revealDelta` px up, or at the very top
 * - scrollTop is clamped to 0…max, so an iOS rubber-band bounce is not read as a scroll
 * - a change of the box's height (address bar / keyboard) is not a scroll: the start point is just reset
 * - `isBlocked()` true (a menu open, focus in a bar): never hides
 * - `isFrozen()` true (keyboard open): nothing changes, only the start point follows
 * Returns [hidden, reveal]; reveal() shows the bars at once.
 */
export default function useHideOnScroll(ref, { enabled = true, threshold = 20, revealDelta = 8, topZone = 48, isBlocked, isFrozen } = {}) {
  const [hidden, setHidden] = useState(false);
  const hiddenRef = useRef(false);
  const blockedRef = useRef(isBlocked);
  const frozenRef = useRef(isFrozen);
  blockedRef.current = isBlocked;
  frozenRef.current = isFrozen;

  const apply = useCallback((value) => {
    if (hiddenRef.current === value) return;
    hiddenRef.current = value;
    setHidden(value);
  }, []);
  const reveal = useCallback(() => apply(false), [apply]);

  useEffect(() => {
    const el = ref.current;
    if (!enabled || !el) {
      apply(false);
      return undefined;
    }
    const position = () => Math.min(Math.max(el.scrollTop, 0), Math.max(0, el.scrollHeight - el.clientHeight));
    let last = position();
    let anchor = last; // where the current direction started
    let dir = 0;
    let boxHeight = el.clientHeight;
    let frame = 0;

    const read = () => {
      frame = 0;
      const y = position();
      if (el.clientHeight !== boxHeight || frozenRef.current?.()) {
        // the viewport changed size (address bar, keyboard) — not the person scrolling
        boxHeight = el.clientHeight;
        last = anchor = y;
        dir = 0;
        return;
      }
      if (y <= 0) {
        last = anchor = 0;
        dir = 0;
        apply(false);
        return;
      }
      const delta = y - last;
      if (delta === 0) return;
      const nextDir = delta > 0 ? 1 : -1;
      if (nextDir !== dir) {
        dir = nextDir;
        anchor = last;
      }
      last = y;
      if (dir > 0) {
        if (!hiddenRef.current && y > topZone && y - anchor >= threshold && !blockedRef.current?.()) apply(true);
      } else if (hiddenRef.current && anchor - y >= revealDelta) {
        apply(false);
      }
    };
    const onScroll = () => {
      if (!frame) frame = window.requestAnimationFrame(read);
    };
    el.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      el.removeEventListener("scroll", onScroll);
      if (frame) window.cancelAnimationFrame(frame);
    };
  }, [ref, enabled, threshold, revealDelta, topZone, apply]);

  return [hidden, reveal];
}
