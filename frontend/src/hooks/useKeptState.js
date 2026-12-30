import { useEffect, useState } from "react";

// A list's filter / search that survives opening a profile and coming back (user's rule 2026-12-03:
// "ফিল্টার করে প্রোফাইল প্রসেস করে ফিরে এলেও আগের ফিল্টার ও তালিকার অবস্থান থাকবে").
// Kept in sessionStorage per page + per user: back on the list (browser Back, the page's own back button or the
// side menu) the same filter and — through usePagedList's persistKey — the same page shows again. Closing the
// browser tab starts clean. A value from the link (?q=… / ?stage=…, e.g. the AI widget) wins over the kept one.
const PREFIX = "qf-filter:";

export function keptKey(page, userId) {
  return `${PREFIX}${page}:${userId || "me"}`;
}

export function readKept(page, userId, fallback) {
  try {
    const saved = sessionStorage.getItem(keptKey(page, userId));
    if (saved != null) return JSON.parse(saved);
  } catch { /* storage blocked / bad JSON */ }
  return fallback;
}

/** [value, setValue] like useState. `fromLink` (not undefined / null) = the link's value, used instead of the kept one. */
export default function useKeptState(page, userId, fallback, fromLink = null) {
  const key = keptKey(page, userId);
  const [value, setValue] = useState(() => (fromLink != null ? fromLink : readKept(page, userId, fallback)));
  useEffect(() => {
    try { sessionStorage.setItem(key, JSON.stringify(value)); } catch { /* storage blocked */ }
  }, [key, value]);
  return [value, setValue];
}
