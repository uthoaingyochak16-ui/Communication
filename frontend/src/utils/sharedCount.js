import { useEffect, useState } from "react";

// One request feeds every badge that shows the same number. The sidebar, the
// phone bottom bar and the home screen used to fetch each count separately
// (2–3 identical requests every time), now they share one fetch.
const stores = new Map();

function store(key, fetcher) {
  let s = stores.get(key);
  if (!s) {
    s = { value: 0, subs: new Set(), inflight: null, last: 0, fetcher };
    stores.set(key, s);
  }
  return s;
}

export function refreshShared(key, { force = false } = {}) {
  const s = stores.get(key);
  if (!s) return Promise.resolve();
  // coalesce bursts (several components mounting / realtime events at once)
  if (s.inflight) return s.inflight;
  if (!force && Date.now() - s.last < 1500) return Promise.resolve(s.value);
  s.inflight = s.fetcher()
    .then((v) => {
      s.value = Number(v) || 0;
      s.last = Date.now();
      s.subs.forEach((fn) => fn(s.value));
    })
    .catch(() => { /* badge is best-effort */ })
    .finally(() => { s.inflight = null; });
  return s.inflight;
}

export function useSharedCount(key, fetcher, { enabled = true, events = [], intervalMs = 0 } = {}) {
  const s = store(key, fetcher);
  const [value, setValue] = useState(s.value);
  useEffect(() => {
    if (!enabled) return undefined;
    s.subs.add(setValue);
    setValue(s.value);
    refreshShared(key);
    const onEvent = () => refreshShared(key, { force: true });
    events.forEach((e) => window.addEventListener(e, onEvent));
    let timer;
    if (intervalMs && s.subs.size === 1) {
      timer = window.setInterval(() => { if (!document.hidden) refreshShared(key); }, intervalMs);
      s.timer = timer;
    }
    return () => {
      s.subs.delete(setValue);
      events.forEach((e) => window.removeEventListener(e, onEvent));
      if (s.subs.size === 0 && s.timer) {
        window.clearInterval(s.timer);
        s.timer = null;
      }
    };
  }, [enabled, key]); // eslint-disable-line react-hooks/exhaustive-deps
  return enabled ? value : 0;
}
