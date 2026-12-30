import client from "./guest.js";

// বিশ্লেষণ (backend/app/insights.py) — every answer is the person's own scope
const get = (path, params) => client.get(`/api/insights/${path}`, { params });
export const getInsightsOverview = (params) => get("overview", params);
export const getFunnel = (params) => get("funnel", params);
export const getSources = (params) => get("sources", params);
export const getCohorts = (months) => get("cohorts", { months });
export const getLeadScores = (params) => get("lead-scores", params);
export const getNextAction = (customerId) => get(`next-action/${encodeURIComponent(customerId)}`);
export const getTeam = (params) => get("team", params);
export const getProgress = (params) => get("progress", params);
export const getProgressSettings = () => get("progress/settings");
export const saveProgressSettings = (body) => client.put("/api/insights/progress/settings", body);
export const saveProgressTarget = (body) => client.put("/api/insights/progress/targets", body);
export const progressFollowups = (body) => client.post("/api/insights/progress/followups", body);
export const getProgressHint = (problem) => get("progress/hint", { problem });
export const getGrowth = (params) => get("growth", params);
export const saveGrowthSettings = (body) => client.put("/api/insights/growth/settings", body);
export const getJourney = (customerId) => get(`journey/${encodeURIComponent(customerId)}`);
export const getForecast = () => get("forecast");
export const getDistricts = (params) => get("districts", params);
export const getTopics = (params) => get("topics", params);
export const getDuplicates = () => get("duplicates");
export const dismissDuplicate = (ids) => client.post("/api/insights/duplicates/dismiss", { ids });
export const getSla = () => get("sla");
export const getInsightSettings = () => get("settings");
export const saveInsightSettings = (body) => client.put("/api/insights/settings", body);
export const runSegment = (filters, limit = 200) => client.post("/api/insights/segment", { filters, limit });
export const downloadSegment = (filters) => client.post("/api/insights/segment/csv", { filters }, { responseType: "blob" });
export const segmentFollowups = (body) => client.post("/api/insights/segment/followups", body);
export const getTeamMembers = () => get("team-members");
export const getInsightPrograms = () => get("programs");
export const makeFeedbackLinks = (projectId, attendedOnly) =>
  client.post("/api/insights/feedback/links", { project_id: projectId, attended_only: attendedOnly });
export const getFeedback = (projectId) => get("feedback", projectId ? { project_id: projectId } : {});
export const getInsightViews = () => get("views");
export const saveInsightView = (body) => client.post("/api/insights/views", body);
export const deleteInsightView = (id) => client.delete(`/api/insights/views/${id}`);
