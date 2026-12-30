import { useCallback } from "react";
import { useSearchParams } from "react-router-dom";

/**
 * A tab / view value kept in the page URL (?key=value) instead of component
 * state. Every change is a new history entry, so the app's Back / Forward
 * buttons (and the browser's) step through tabs exactly the way the user went,
 * instead of leaving the page. Other query params are kept.
 *
 *   const [tab, setTab] = useUrlState("tab", "pending");
 */
export default function useUrlState(key, fallback, allowed) {
  const [params, setParams] = useSearchParams();
  const raw = params.get(key);
  const value = raw != null && raw !== "" && (!allowed || allowed.includes(raw)) ? raw : fallback;

  const setValue = useCallback(
    (next, { replace = false, extra } = {}) => {
      const current = new URLSearchParams(window.location.search);
      const out = new URLSearchParams(current);
      const resolved = typeof next === "function" ? next(out.get(key) ?? fallback) : next;
      if (resolved == null || resolved === "" || resolved === fallback) out.delete(key);
      else out.set(key, String(resolved));
      Object.entries(extra || {}).forEach(([k, v]) => {
        if (v == null || v === "") out.delete(k);
        else out.set(k, String(v));
      });
      if (out.toString() === current.toString()) return; // same tab again: no duplicate history step
      setParams(out, { replace });
    },
    [key, fallback, setParams],
  );

  return [value, setValue];
}
