import client from "./guest.js";

// AI knowledge management (AI এজেন্ট → নলেজ বেস). Every change is versioned and audited on the server.
const B = "/api/knowledge";
export const kbDashboard = () => client.get(`${B}/dashboard`, { offlineCache: false });
export const kbFacets = () => client.get(`${B}/facets`);
export const kbItems = (params) => client.get(`${B}/items`, { params, offlineCache: false });
export const kbItem = (id) => client.get(`${B}/items/${id}`, { offlineCache: false });
export const kbCreateItem = (data) => client.post(`${B}/items`, data);
export const kbUpdateItem = (id, data) => client.patch(`${B}/items/${id}`, data);
export const kbDeleteItem = (id, reason) => client.delete(`${B}/items/${id}`, { params: { reason } });
export const kbRestoreItem = (id, reason = "") => client.post(`${B}/items/${id}/restore`, { reason });
export const kbApproveItem = (id, approve, reason = "") => client.post(`${B}/items/${id}/approve`, { reason }, { params: { approve } });
export const kbRollbackItem = (id, version, reason = "") => client.post(`${B}/items/${id}/rollback`, { version, reason });
export const kbReviewItem = (id) => client.post(`${B}/items/${id}/review`);
export const kbReindexItem = (id) => client.post(`${B}/items/${id}/reindex`);
export const kbItemHistory = (id) => client.get(`${B}/items/${id}/history`, { offlineCache: false });
export const kbBulk = (data) => client.post(`${B}/items/bulk`, data);

export const kbVariables = (params) => client.get(`${B}/variables`, { params, offlineCache: false });
export const kbCreateVariable = (data) => client.post(`${B}/variables`, data);
export const kbUpdateVariable = (id, data) => client.patch(`${B}/variables/${id}`, data);
export const kbConfirmVariable = (id) => client.post(`${B}/variables/${id}/confirm`);
export const kbDeleteVariable = (id, reason) => client.delete(`${B}/variables/${id}`, { params: { reason } });
export const kbRestoreVariable = (id) => client.post(`${B}/variables/${id}/restore`, {});
export const kbRollbackVariable = (id, version) => client.post(`${B}/variables/${id}/rollback`, { version });
export const kbVariableHistory = (id) => client.get(`${B}/variables/${id}/history`, { offlineCache: false });
export const kbSyncEvents = () => client.post(`${B}/variables/sync-events`);

export const kbChanges = (params) => client.get(`${B}/changes`, { params, offlineCache: false });
export const kbImportPreview = (file, target) => {
  const form = new FormData();
  form.append("file", file);
  form.append("target", target);
  return client.post(`${B}/import/preview`, form, { timeout: 0 });
};
export const kbImportCommit = (id, data) => client.post(`${B}/import/${id}/commit`, data, { timeout: 0 });
export const kbExport = (params) => client.get(`${B}/export`, { params, responseType: "blob", timeout: 0, offlineCache: false });
export const kbViews = (page) => client.get(`${B}/views`, { params: { page } });
export const kbSaveView = (data) => client.post(`${B}/views`, data);
export const kbDeleteView = (id) => client.delete(`${B}/views/${id}`);
export const kbTest = (question) => client.post(`${B}/test`, { question }, { timeout: 90000 });
export const kbAiLog = (limit = 30) => client.get(`${B}/ai-log`, { params: { limit }, offlineCache: false });

// knowledge sheets: tables (typed columns + rows) edited like a spreadsheet
const S = `${B}/sheets`;
export const kbSheets = (deleted = false) => client.get(S, { params: { deleted }, offlineCache: false });
// the search box above the sheet list: which sheets hold the text, and in how many rows
export const kbFindInSheets = (q) => client.get(`${S}/find`, { params: { q }, offlineCache: false });
export const kbSheet = (id, deletedRows = false, q = "", offset = 0) => client.get(`${S}/${id}`, { params: { deleted_rows: deletedRows, ...(q ? { q } : {}), ...(offset ? { offset } : {}) }, offlineCache: false });
export const kbCreateSheet = (data) => client.post(S, data);
export const kbUpdateSheet = (id, data) => client.patch(`${S}/${id}`, data);
export const kbDeleteSheet = (id, reason) => client.delete(`${S}/${id}`, { params: { reason } });
export const kbRestoreSheet = (id) => client.post(`${S}/${id}/restore`);
export const kbReviewSheet = (id) => client.post(`${S}/${id}/review`);
export const kbSheetHistory = (id) => client.get(`${S}/${id}/history`, { offlineCache: false });
export const kbSaveRows = (id, data) => client.post(`${S}/${id}/rows/save`, data);
export const kbRestoreRow = (rowId) => client.post(`${S}/rows/${rowId}/restore`);
export const kbRowHistory = (rowId) => client.get(`${S}/rows/${rowId}/history`, { offlineCache: false });
export const kbRollbackRow = (rowId, version) => client.post(`${S}/rows/${rowId}/rollback`, { version });
export const kbQuerySheet = (id, params) => client.get(`${S}/${id}/query`, { params, offlineCache: false });
export const kbSheetImportPreview = (id, file) => { const f = new FormData(); f.append("file", file); return client.post(`${S}/${id}/import/preview`, f, { timeout: 0 }); };
export const kbSheetFromFile = (file, name, description = "") => { const f = new FormData(); f.append("file", file); f.append("name", name); f.append("description", description); return client.post(`${S}/from-file`, f, { timeout: 0 }); };
export const kbSheetImportCommit = (jobId) => client.post(`${S}/import/${jobId}/commit`, null, { timeout: 0 });
// every sheet in one .zip (one file per sheet + 00_সূচিপত্র)
export const kbSheetExport = (id, format) => client.get(`${S}/${id}/export`, { params: { format }, responseType: "blob", timeout: 0, offlineCache: false });

// the permanent, self-updating program sheet and its waiting list
export const kbPrograms = () => client.get(`${B}/programs`, { offlineCache: false });
export const kbProgramsSync = () => client.post(`${B}/programs/sync`, undefined, { timeout: 120000 });
export const kbProgramsSource = (url) => client.put(`${B}/programs/source`, { url });
export const kbProgramsWaitlist = (done = false) => client.get(`${B}/programs/waitlist`, { params: { done }, offlineCache: false });
export const kbProgramsWaiterDelete = (id) => client.delete(`${B}/programs/waitlist/${id}`);

// AI-এর বানানো নলেজ: drafts the AI made from new / repeated guest topics, waiting for review
export const kbBuilder = (status = "pending") => client.get(`${B}/builder`, { params: { status }, offlineCache: false });
export const kbBuilderSettings = (data) => client.put(`${B}/builder/settings`, data);
export const kbBuilderRun = () => client.post(`${B}/builder/run`);
export const kbBuilderDecide = (id, data) => client.post(`${B}/builder/${id}/decide`, data);

// AI-এর টপিক ডকুমেন্ট: the AI's own topic database, its preset role / limits, review queue
export const kbTopics = () => client.get(`${B}/topics`, { offlineCache: false });
export const kbTopicSettings = (data) => client.put(`${B}/topics/settings`, data);
export const kbTopicRun = () => client.post(`${B}/topics/run`);
export const kbTopicDecide = (key, data) => client.post(`${B}/topics/review/${encodeURIComponent(key)}`, data);
export const kbTopicEdit = (id, data) => client.put(`${B}/topics/docs/${id}`, data);
export const kbTopicDelete = (id) => client.delete(`${B}/topics/docs/${id}`);

// ভিডিও লাইব্রেরি: videos from the channel / playlist / video links the team adds (sheet qf_videos)
export const kbVideos = () => client.get(`${B}/videos`, { offlineCache: false });
export const kbVideoAdd = (url) => client.post(`${B}/videos/sources`, { url });
export const kbVideoRemove = (sid) => client.delete(`${B}/videos/sources/${encodeURIComponent(sid)}`);
export const kbVideoSync = () => client.post(`${B}/videos/sync`);
export const kbVideoSettings = (data) => client.put(`${B}/videos/settings`, data);

// ট্রেন ডেটা: everything the AI was taught, as one file, from this app to another one (Super Admin)
const T = `${B}/training`;
export const trainingStatus = () => client.get(T, { offlineCache: false });
export const trainingExport = () => client.get(`${T}/export`, { responseType: "blob", timeout: 0, offlineCache: false });
export const trainingBefore = () => client.get(`${T}/before/download`, { responseType: "blob", timeout: 0, offlineCache: false });
export const trainingPreview = (file) => {
  const form = new FormData();
  form.append("file", file);
  return client.post(`${T}/import/preview`, form, { timeout: 0 });
};
export const trainingCommit = (token) => client.post(`${T}/import/commit`, { token });
