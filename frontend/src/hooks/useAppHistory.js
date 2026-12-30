import { useCallback, useEffect, useState } from "react";
import { useLocation, useNavigate, useNavigationType } from "react-router-dom";

const MAX_KEY = "qf_history_max_idx";

function currentIdx() {
  const idx = window.history.state?.idx;
  return typeof idx === "number" ? idx : 0;
}

function readMax() {
  try { return Number(sessionStorage.getItem(MAX_KEY)) || 0; } catch { return 0; }
}

function writeMax(value) {
  try { sessionStorage.setItem(MAX_KEY, String(value)); } catch { /* storage blocked */ }
}

const URL_KEY = "qf_history_urls";

function readUrls() {
  try { return JSON.parse(sessionStorage.getItem(URL_KEY) || "{}") || {}; } catch { return {}; }
}

function rememberUrl(idx, url) {
  try {
    const urls = readUrls();
    urls[idx] = url;
    Object.keys(urls).forEach((k) => { if (Number(k) < idx - 200) delete urls[k]; });
    sessionStorage.setItem(URL_KEY, JSON.stringify(urls));
  } catch { /* storage blocked */ }
}

/**
 * For in-page "← Back to …" buttons: when the parent page is right behind the
 * current page's own steps (its tabs / sections) in history, step back to it
 * (so Forward still works and nothing is duplicated); otherwise open it.
 */
export function useBackTo() {
  const navigate = useNavigate();
  return useCallback((path) => {
    const idx = currentIdx();
    const urls = readUrls();
    const clean = (u) => (u || "").replace(/\/$/, "");
    const matches = (u) => clean(u) === clean(path);
    // the nearest earlier step on this path that is that parent page
    for (let j = idx - 1; j >= Math.max(0, idx - 30); j -= 1) {
      if (!urls[j]) break;
      if (matches(urls[j])) { navigate(j - idx); return; }
      if (!urls[j].startsWith(window.location.pathname)) break; // came from elsewhere: open the parent instead
    }
    navigate(path);
  }, [navigate]);
}

/**
 * Back / forward that behave like a browser inside this app only.
 * React Router keeps a position (`idx`) in every history entry; we remember the
 * furthest position reached so "Forward" is only enabled when there really is a
 * page ahead, and "Back" never leaves the app (no jumping to another site or to
 * a page from before login).
 */
export default function useAppHistory() {
  const location = useLocation();
  const navType = useNavigationType();
  const navigate = useNavigate();
  const [state, setState] = useState({ idx: currentIdx(), max: readMax() });

  useEffect(() => {
    const idx = currentIdx();
    let max = readMax();
    if (navType === "PUSH") max = idx; // a new page drops everything that was "ahead"
    else if (idx > max) max = idx;
    writeMax(max);
    rememberUrl(idx, location.pathname + location.search);
    setState({ idx, max });
  }, [location.key, navType]); // eslint-disable-line react-hooks/exhaustive-deps

  const canGoBack = state.idx > 0;
  const canGoForward = state.idx < state.max;
  const goBack = useCallback(() => { if (canGoBack) navigate(-1); }, [canGoBack, navigate]);
  const goForward = useCallback(() => { if (canGoForward) navigate(1); }, [canGoForward, navigate]);
  return { canGoBack, canGoForward, goBack, goForward };
}
