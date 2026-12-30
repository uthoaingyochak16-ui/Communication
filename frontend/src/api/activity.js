import client from "./guest.js";

// রিপোর্ট → দৈনিক পরিবর্তন (backend/app/activity_journal.py) — always the person's own scope
export const getActivityDigest = (date) => client.get("/api/activity/digest", { params: date ? { date } : {} });
export const getActivityDays = (limit = 30) => client.get("/api/activity/days", { params: { limit } });
export const getActivityEvents = (params) => client.get("/api/activity/events", { params });
export const getActivityReleases = (limit = 20) => client.get("/api/activity/releases", { params: { limit } });
export const getActivitySettings = () => client.get("/api/activity/settings");
export const saveActivitySettings = (keepDays) => client.put("/api/activity/settings", { keep_days: keepDays });
