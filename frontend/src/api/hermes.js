import client from "./guest.js";

// AI এজেন্ট → Hermes এজেন্ট (Super Admin only) — backend/app/routers/hermes_agent.py
export const getHermesStatus = () => client.get("/api/hermes/status");
export const saveHermesSettings = (data) => client.put("/api/hermes/settings", data);
export const setHermesMode = (mode, reason) => client.post("/api/hermes/mode", { mode, reason });
export const hermesEmergency = (reason) => client.post("/api/hermes/emergency", { reason });
export const getHermesModeHistory = () => client.get("/api/hermes/mode-history");
export const newHermesServiceToken = () => client.post("/api/hermes/service-token");
export const getHermesRuns = (params) => client.get("/api/hermes/runs", { params });
export const sendHermesFeedback = (id, good, note) => client.post(`/api/hermes/runs/${id}/feedback`, { good, note });
export const getHermesToolCalls = () => client.get("/api/hermes/tool-calls");
export const getHermesSummary = (days = 7) => client.get("/api/hermes/summary", { params: { days } });
export const getHermesReportPreview = () => client.get("/api/hermes/report/preview");
export const sendHermesReportToday = () => client.post("/api/hermes/report/send-today", null, { timeout: 120000 });
export const getHermesReports = () => client.get("/api/hermes/reports");
export const askHermesAnalysis = (question) => client.post("/api/hermes/analysis", { question }, { timeout: 120000 });
export const testHermesGuest = (text) => client.post("/api/hermes/test-guest", { text }, { timeout: 90000 });
export const sendHermesWeeklyNow = () => client.post("/api/hermes/report/weekly-now");
export const testHermesWhatsapp = () => client.post("/api/hermes/report/whatsapp-test", null, { timeout: 60000 });
export const testHermesMessenger = () => client.post("/api/hermes/report/messenger-test", null, { timeout: 60000 });
export const testHermesTelegram = () => client.post("/api/hermes/report/telegram-test", null, { timeout: 60000 });
export const findHermesMessengerContacts = (q, channelId = "") =>
  client.get("/api/hermes/report/messenger-contacts", { params: { q, channel_id: channelId } });
// one item of the report's list: what came IN from there (bot / Page messages, or e-mail delivery state)
export const changeHermesDestinationChats = (id, change) => client.post(`/api/hermes/report/destinations/${encodeURIComponent(id)}/chats`, change);
export const getHermesDestinationInbox = (id) => client.get(`/api/hermes/report/destinations/${encodeURIComponent(id)}/inbox`, { timeout: 30000 });
// one item of the report's list: today's numbers to its first recipient only
export const testHermesDestination = (id) => client.post(`/api/hermes/report/destinations/${encodeURIComponent(id)}/test`, null, { timeout: 60000 });
export const makeHermesProposals = () => client.post("/api/hermes/proposals", null, { timeout: 150000 });
// Social Inbox: the Hermes draft of a conversation (draft mode) — staff with Social Inbox access
export const getHermesContactDraft = (contactId) => client.get(`/api/hermes/contacts/${contactId}/draft`);
export const sendHermesContactFeedback = (contactId, runId, good, note = "") =>
  client.post(`/api/hermes/contacts/${contactId}/draft/${runId}/feedback`, { good, note });
// Tool switchboard (Super Admin): every Hermes tool with on / off; harmful ones need confirm_risk to switch on
export const getHermesTools = () => client.get("/api/hermes/tools-config");
export const setHermesTool = (key, enabled, confirmRisk = false) =>
  client.put(`/api/hermes/tools-config/${encodeURIComponent(key)}`, { enabled, confirm_risk: confirmRisk });
// সব চ্যাট → Hermes (internal chat profile): access flag, history, one message / command
export const getHermesChatAccess = () => client.get("/api/hermes/chat/access");
// Hermes সকালের সারাংশ (morning brief): settings (Super Admin) and my own preview
export const getBriefSettings = () => client.get("/api/hermes/brief/settings");
export const saveBriefSettings = (data) => client.put("/api/hermes/brief/settings", data);
export const getMyBrief = () => client.get("/api/hermes/brief/me");
export const getHermesChat = () => client.get("/api/hermes/chat");
export const sendHermesChat = (text) => client.post("/api/hermes/chat", { text }, { timeout: 150000 });
// Hermes chat: its model (key + model; only Super Admin may change it) and the AI model menu
export const getHermesChatModel = () => client.get("/api/hermes/chat/model");
export const getModelCatalog = () => client.get("/api/agent/model-catalog");
// sending from the Hermes chat (Super Admin): preview first — only confirm sends
export const findHermesRecipients = (platform, q = "") => client.get("/api/hermes/chat/recipients", { params: { platform, q } });
export const previewHermesSend = (data) => client.post("/api/hermes/chat/send/preview", data);
export const confirmHermesSend = (id, text) => client.post(`/api/hermes/chat/send/${id}/confirm`, { text }, { timeout: 60000 });
export const cancelHermesSend = (id) => client.post(`/api/hermes/chat/send/${id}/cancel`);
