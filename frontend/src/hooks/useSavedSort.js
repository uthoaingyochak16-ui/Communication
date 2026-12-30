import { useState } from "react";

// A list's "সাজান" choice that stays until the person changes it again:
// kept in this browser (per page + per user), so a page reload, a filter
// reset or leaving and coming back never changes it.
const PREFIX = "qf-sort:";

function storageKey(page, userId) {
  return `${PREFIX}${page}:${userId || "me"}`;
}

export default function useSavedSort(page, fallback, allowed, userId) {
  const key = storageKey(page, userId);
  const [value, setValue] = useState(() => {
    try {
      const saved = localStorage.getItem(key);
      if (saved && (!allowed || allowed.includes(saved))) return saved;
    } catch { /* storage blocked */ }
    return fallback;
  });
  function change(next) {
    setValue(next);
    try { localStorage.setItem(key, next); } catch { /* storage blocked */ }
  }
  return [value, change];
}
