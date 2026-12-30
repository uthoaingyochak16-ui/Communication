import { useEffect, useState } from "react";
import { getFollowupOptions, updateFollowupOptions } from "../api/guest.js";
import { useRealtimeRefresh } from "../realtime/RealtimeContext.jsx";

// The follow-up form's two dropdown lists (সমস্যা / পরামর্শ), shared by every form on the page.
// Fetched once per page load; refreshed when someone edits a list (here or on another computer).
const EMPTY = { problem: [], suggestion: [], keys: { problem: "Problem", suggestion: "Suggestion" }, can_edit: false };

let cached = null;
let inflight = null;
const listeners = new Set();

function publish(value) {
  cached = { ...EMPTY, ...value };
  listeners.forEach((fn) => fn(cached));
  return cached;
}

function load(force = false) {
  if (inflight && !force) return inflight;
  inflight = getFollowupOptions()
    .then((res) => publish(res.data))
    .catch(() => cached || EMPTY)
    .finally(() => { inflight = null; });
  return inflight;
}

export default function useFollowupOptions() {
  const [value, setValue] = useState(cached || EMPTY);
  useEffect(() => {
    listeners.add(setValue);
    if (!cached) load();
    return () => listeners.delete(setValue);
  }, []);
  useRealtimeRefresh(["app_settings"], () => load(true));
  return {
    ...value,
    /** Replace one list ("problem" | "suggestion"); every open form gets it at once. */
    save: async (kind, options) => publish((await updateFollowupOptions(kind, options)).data),
  };
}
