import { useEffect, useState } from "react";
import { getNavBadges, markNavSeen } from "../api/guest.js";
import { useRealtimeRefresh } from "../realtime/RealtimeContext.jsx";

// "What is new in each side-menu section since I last opened it" — one
// request for every menu on screen (sidebar, phone bar), refreshed live.
const state = { value: {}, subs: new Set(), inflight: null, timer: null, revision: 0 };

export function refreshNavBadges() {
  if (state.inflight) return state.inflight;
  const revision = state.revision;
  const request = getNavBadges()
    .then((res) => {
      if (revision !== state.revision) return;
      state.value = res.data || {};
      state.subs.forEach((fn) => fn(state.value));
    })
    .catch(() => { /* best effort */ })
    .finally(() => {
      if (state.inflight === request) state.inflight = null;
    });
  state.inflight = request;
  return request;
}

// the menu section a page belongs to (its number is cleared when opened)
const SECTION_OF = [
  ["/admin/tasks", "tasks"], ["/admin/followups", "followups"], ["/admin/customers", "customers"],
  ["/admin/reports", "reports"], ["/admin/events", "events"], ["/admin/projects", "events"],
  ["/admin/sheets", "sheets"], ["/admin/groups", "groups"],
];

export function sectionOfPath(path) {
  const hit = SECTION_OF.find(([prefix]) => path === prefix || path.startsWith(`${prefix}/`));
  return hit ? hit[1] : "";
}

/** Opening a section clears its number (join requests stay until decided). */
export function markSectionSeen(path) {
  const section = sectionOfPath(path);
  if (!section) return Promise.resolve();
  state.revision += 1;
  state.inflight = null;
  if (state.value[section] && section !== "groups") {
    state.value = { ...state.value, [section]: 0 };
    state.subs.forEach((fn) => fn(state.value));
  }
  return markNavSeen(section)
    .then(() => refreshNavBadges())
    .catch(() => refreshNavBadges());
}

export default function useNavBadges(enabled = true) {
  const [value, setValue] = useState(state.value);
  useEffect(() => {
    if (!enabled) return undefined;
    state.subs.add(setValue);
    refreshNavBadges();
    if (!state.timer) {
      state.timer = window.setInterval(() => { if (!document.hidden) refreshNavBadges(); }, 10000);
    }
    return () => {
      state.subs.delete(setValue);
      if (!state.subs.size && state.timer) { window.clearInterval(state.timer); state.timer = null; }
    };
  }, [enabled]);
  // something new was saved anywhere → the numbers follow at once
  useRealtimeRefresh(["tasks", "customers", "registrations", "daily_reports", "join_requests"], refreshNavBadges);
  return enabled ? value : {};
}
