import { useEffect, useState } from "react";
import { getStages } from "../api/guest.js";
import { useRealtimeRefresh } from "../realtime/RealtimeContext.jsx";

// Guest stage list (Settings → Guest Stages). Shared by every stage dropdown;
// fetched once per page load, refreshed when an admin changes it.
const FALLBACK = {
  stages: ["Interested", "Dropped", "Counselling", "Associate", "Course Acc", "Potential Batch",
    "QG", "Quantier", "QPM", "Ardentiar", "Organier", "Foreigner"],
  new_stage: "",
  drop_stage: "Dropped",
};

let cached = null;
let inflight = null;
const listeners = new Set();

function load(force = false) {
  if (inflight && !force) return inflight;
  inflight = getStages()
    .then((res) => { cached = { ...FALLBACK, ...res.data }; listeners.forEach((fn) => fn(cached)); return cached; })
    .catch(() => cached || FALLBACK)
    .finally(() => { inflight = null; });
  return inflight;
}

export default function useStages() {
  const [value, setValue] = useState(cached || FALLBACK);
  useEffect(() => {
    listeners.add(setValue);
    if (!cached) load();
    return () => listeners.delete(setValue);
  }, []);
  useRealtimeRefresh(["app_settings"], () => load(true));
  return {
    stages: value.stages,
    newStage: value.new_stage,
    dropStage: value.drop_stage,
    reload: () => load(true),
  };
}
