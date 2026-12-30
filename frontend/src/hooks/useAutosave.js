import { useState, useEffect, useRef, useCallback } from "react";

/**
 * Autosave: whenever `data` changes (and `enabled` is true) it is saved automatically
 * after `debounceTime` ms of inactivity — no Save button or page reload needed.
 * Pending changes are also flushed when the component unmounts or the tab closes.
 *
 * @param {object} data The form data object to watch for changes.
 * @param {function} saveFn async (data) => savedData. May return the server copy.
 * @param {number} debounceTime Wait after the last change before saving (ms). 0 = manual only.
 * @param {boolean} enabled While false nothing is saved and the current data becomes the
 *   new baseline (use it while loading, or while the form is invalid).
 * @returns {{isSaving, isSaved, isDirty, saveError, triggerSave}}
 */
function errorMessage(err, fallback) {
  const detail = err?.response?.data?.detail;
  if (Array.isArray(detail)) return detail.map((item) => item?.msg || String(item)).join(", ");
  if (typeof detail === "string" && detail) return detail;
  return err?.message || fallback;
}

export function useAutosave(data, saveFn, debounceTime = 1000, enabled = true) {
  const [isSaving, setIsSaving] = useState(false);
  const [isSaved, setIsSaved] = useState(false);
  const [saveError, setSaveError] = useState(null);
  const dataRef = useRef(data);
  const saveFnRef = useRef(saveFn);
  const enabledRef = useRef(enabled);
  const dirtyRef = useRef(false);
  // Snapshots that are known to match the server (what we sent + what came back).
  const savedRef = useRef([]);
  const inFlightRef = useRef(null);
  const currentSnapshot = data == null ? null : JSON.stringify(data);

  useEffect(() => {
    dataRef.current = data;
    saveFnRef.current = saveFn;
    enabledRef.current = enabled;
  }, [data, saveFn, enabled]);

  const remember = useCallback((snapshot) => {
    if (snapshot == null) return;
    const list = savedRef.current.filter((item) => item !== snapshot);
    list.push(snapshot);
    savedRef.current = list.slice(-6);
  }, []);

  const runSave = useCallback(async () => {
    // Serialise saves: wait for a running save, then save the latest data.
    while (inFlightRef.current) {
      try { await inFlightRef.current; } catch { /* handled by its caller */ }
    }
    const nextData = dataRef.current;
    const sentSnapshot = nextData == null ? null : JSON.stringify(nextData);
    setIsSaving(true);
    setIsSaved(false);
    const promise = (async () => {
      const savedData = await saveFnRef.current(nextData);
      remember(sentSnapshot);
      if (savedData !== undefined && savedData !== null && typeof savedData === "object") {
        remember(JSON.stringify(savedData));
      }
      const latest = dataRef.current == null ? null : JSON.stringify(dataRef.current);
      dirtyRef.current = latest != null && !savedRef.current.includes(latest);
      setIsSaved(!dirtyRef.current);
      setSaveError(null);
      return savedData;
    })();
    inFlightRef.current = promise;
    try {
      return await promise;
    } finally {
      if (inFlightRef.current === promise) inFlightRef.current = null;
      setIsSaving(false);
    }
  }, [remember]);

  useEffect(() => {
    if (currentSnapshot == null) return undefined;
    if (!enabled || savedRef.current.length === 0) {
      // Loading / disabled: whatever is on screen now is the baseline.
      savedRef.current = [currentSnapshot];
      dirtyRef.current = false;
      return undefined;
    }
    const dirty = !savedRef.current.includes(currentSnapshot);
    dirtyRef.current = dirty;
    if (!dirty) return undefined;
    setIsSaved(false);
    if (!debounceTime || debounceTime <= 0) return undefined;
    const timer = setTimeout(() => {
      runSave().catch((err) => {
        setSaveError(errorMessage(err, "সংরক্ষণ করা যায়নি।"));
      });
    }, debounceTime);
    return () => clearTimeout(timer);
  }, [currentSnapshot, enabled, debounceTime, runSave]);

  useEffect(() => {
    const saveOnExit = () => {
      if (enabledRef.current && dirtyRef.current) {
        dirtyRef.current = false;
        void Promise.resolve(saveFnRef.current(dataRef.current)).catch(() => {});
      }
    };
    window.addEventListener("pagehide", saveOnExit);
    return () => {
      window.removeEventListener("pagehide", saveOnExit);
      saveOnExit();
    };
  }, []);

  async function triggerSave() {
    if (!enabled) return dataRef.current;
    setSaveError(null);
    try {
      return await runSave();
    } catch (err) {
      setSaveError(errorMessage(err, "পরিবর্তন সংরক্ষণ করা যায়নি।"));
      throw err;
    }
  }

  return { isSaving, isSaved, isDirty: dirtyRef.current, saveError, triggerSave };
}

/** Small inline status text for autosaving forms. */
export function autosaveLabel({ isSaving, isSaved, saveError }) {
  if (saveError) return { tone: "error", text: saveError };
  if (isSaving) return { tone: "saving", text: "Saving…" };
  if (isSaved) return { tone: "saved", text: "✓ Auto-saved" };
  return null;
}
