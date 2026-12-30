import client from "./guest.js";

// কল ম্যানেজমেন্ট (/admin/calls) — backend/app/routers/call_center.py
const B = "/api/calls";

// কল তালিকা (Recents) — backend/app/routers/call_recents.py
export const listRecents = (params) => client.get(`${B}/recents`, { params });
export const getNumberHistory = (phone) => client.get(`${B}/recents/history`, { params: { phone } });
export const listCallTags = () => client.get(`${B}/tags`);
export const addCallTag = (phone, label) => client.post(`${B}/tags`, { phone, label });
export const removeCallTag = (phone, label) => client.delete(`${B}/tags`, { params: { phone, label } });
export const addCallContact = (payload) => client.post(`${B}/contacts`, payload);

export const getCallAccess = () => client.get(`${B}/me`);
export const getCallSummary = (params) => client.get(`${B}/summary`, { params });
export const listCalls = (params) => client.get(`${B}/records`, { params });
export const getCall = (id) => client.get(`${B}/records/${id}`);
export const editCall = (id, payload) => client.patch(`${B}/records/${id}`, payload);
export const uploadCallRecording = (formData) => client.post(`${B}/records/upload`, formData, { timeout: 0 });
export const makeCallSummary =(id) => client.post(`${B}/records/${id}/summary`);
export const applyCallSummary = (id, payload) => client.post(`${B}/records/${id}/summary/apply`, payload);
export const getCallAudio =(id) => client.get(`${B}/records/${id}/audio`, { responseType: "blob", timeout: 0, offlineCache: false });
export const exportCalls = (params) => client.get(`${B}/records/export.csv`, { params, responseType: "blob", timeout: 0, offlineCache: false });
export const getLiveCalls = () => client.get(`${B}/live`, { offlineCache: false });
export const listCallEmployees = (params) => client.get(`${B}/employees`, { params });
export const getCallEmployee = (userId, params) => client.get(`${B}/employees/${userId}`, { params });
export const getCallBilling = (month) => client.get(`${B}/billing`, { params: { month } });
export const exportCallBilling = (month) => client.get(`${B}/billing/export.csv`, { params: { month }, responseType: "blob", timeout: 0, offlineCache: false });
export const getCallRates = () => client.get(`${B}/rates`);
export const saveCallRates = (payload) => client.put(`${B}/rates`, payload);
export const recalculateCallRates = (month) => client.post(`${B}/rates/recalculate`, { month });
export const getCallLimits = () => client.get(`${B}/limits`);
export const saveCallLimit = (userId, monthlyMinutes) => client.put(`${B}/limits/${userId}`, { monthly_minutes: monthlyMinutes });
