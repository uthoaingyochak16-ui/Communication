import { useCallback, useEffect, useRef, useState } from "react";

const PREFIX = "qf:draft:";
const MAX_AGE_MS = 14 * 24 * 60 * 60 * 1000; // drafts older than two weeks are dropped

function read(key) {
  try {
    const raw = localStorage.getItem(PREFIX + key);
    if (!raw) return undefined;
    const { v, t } = JSON.parse(raw);
    if (!t || Date.now() - t > MAX_AGE_MS) {
      localStorage.removeItem(PREFIX + key);
      return undefined;
    }
    return v;
  } catch {
    return undefined;
  }
}

/** Like useState, but what is typed survives closing the form or reloading the page (this browser only):
 *  nothing is lost and nothing has to be typed twice. Call `clear()` after the form was sent / saved.
 *  `key` null = no draft (e.g. while the form's starting data is not known yet). Never use it for secrets. */
export default function useDraft(key, initial) {
  const [value, setValue] = useState(() => {
    const saved = key ? read(key) : undefined;
    return saved !== undefined ? saved : initial;
  });
  const [restored, setRestored] = useState(() => Boolean(key && read(key) !== undefined));
  const keyRef = useRef(key);

  // another form (a different guest / message) opened in the same component: load its own draft
  useEffect(() => {
    if (keyRef.current === key) return;
    keyRef.current = key;
    const saved = key ? read(key) : undefined;
    setValue(saved !== undefined ? saved : initial);
    setRestored(saved !== undefined);
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps

  // write a moment after typing stops
  useEffect(() => {
    if (!key) return undefined;
    const timer = setTimeout(() => {
      try {
        const empty = value === "" || value === null || value === undefined;
        if (empty) localStorage.removeItem(PREFIX + key);
        else localStorage.setItem(PREFIX + key, JSON.stringify({ v: value, t: Date.now() }));
      } catch {
        // storage full / blocked: the form still works, only without a draft
      }
    }, 400);
    return () => clearTimeout(timer);
  }, [key, value]);

  const clear = useCallback(() => {
    try {
      if (keyRef.current) localStorage.removeItem(PREFIX + keyRef.current);
    } catch {
      // ignore
    }
    setRestored(false);
  }, []);

  return [value, setValue, { clear, restored }];
}
