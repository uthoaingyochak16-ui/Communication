import axios from "axios";
import { createOfflineReads, clearOfflineReads } from "../utils/offlineCache.js";

// Empty = same origin (a reverse proxy forwards /api and /uploads to the backend).
// Set VITE_API_URL at build time (e.g. https://api.example.com) when the frontend
// is served by a static server and the backend lives on another address.
export const API_BASE = (import.meta.env.VITE_API_URL || "").replace(/\/+$/, "");

const client = axios.create({
  baseURL: API_BASE || undefined,
  // a request that hangs (network drop) ends with an error instead of a spinner forever
  timeout: 80000,
});
const offlineReads = createOfflineReads();

// One failed request (a slow read that timed out, a request the browser dropped
// while changing page…) is not "no internet". Before the offline banner shows,
// the server's health check is asked twice; only when that fails too is the
// connection really gone.
let probing = null;
export function confirmNetwork() {
  if (probing) return probing;
  probing = (async () => {
    if (!navigator.onLine) return false;
    for (let attempt = 0; attempt < 2; attempt += 1) {
      try {
        const ctrl = new AbortController();
        const timer = setTimeout(() => ctrl.abort(), 7000);
        const res = await fetch(`${API_BASE}/api/health`, { cache: "no-store", signal: ctrl.signal });
        clearTimeout(timer);
        if (res.status < 500) return true;
      } catch { /* try once more */ }
      await new Promise((r) => setTimeout(r, 1500));
    }
    return false;
  })().then((online) => {
    probing = null;
    window.dispatchEvent(new Event(online ? "qf:network-available" : "qf:network-unavailable"));
    return online;
  });
  return probing;
}
const networkAdapter = axios.getAdapter(client.defaults.adapter);
client.defaults.adapter = async (config) => {
  const token = sessionStorage.getItem("qf_admin_token");
  config.offlineSession = token;
  const cached = () => offlineReads.get(config, token);
  try {
    if (!navigator.onLine) {
      const saved = cached();
      if (saved) return saved;
      throw new axios.AxiosError("নেটওয়ার্ক নেই। এই তথ্য আগে লোড হয়নি; সংযোগ ফিরে এলে চেষ্টা করুন।", "ERR_NETWORK", config);
    }
    // Reads should fall back promptly when a connection silently drops.
    if ((config.method || "get").toLowerCase() === "get" && config.timeout === 80000) config.timeout = 15000;
    return await networkAdapter(config);
  } catch (error) {
    if (!error.response && !axios.isCancel(error)) {
      confirmNetwork();
      const saved = cached();
      if (saved) return saved;
      error.response = { status: 503, data: { detail: "সংযোগ পাওয়া যাচ্ছে না। পরিবর্তন সংরক্ষিত হয়নি; নেটওয়ার্ক ফিরে এলে আবার চেষ্টা করুন।" } };
    }
    throw error;
  }
};
window.addEventListener("qf:auth-changed", clearOfflineReads);

client.interceptors.request.use((config) => {
  // file uploads on a slow mobile connection may take longer
  if (typeof FormData !== "undefined" && config.data instanceof FormData && config.timeout === 80000) {
    config.timeout = 0;
  }
  const token = sessionStorage.getItem("qf_admin_token");

  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }

  return config;
});

client.interceptors.response.use(
  (response) => {
    if (!response.offline) {
      if (response.config.offlineSession === sessionStorage.getItem("qf_admin_token")) {
        offlineReads.put(response, response.config.offlineSession);
      }
      window.dispatchEvent(new Event("qf:network-available"));
    }
    return response;
  },
  (error) => {
    if (error.response?.status === 401) {
      clearOfflineReads();
      const hadSession = Boolean(sessionStorage.getItem("qf_admin_token"));
      sessionStorage.removeItem("qf_admin_token");
      sessionStorage.removeItem("qf_current_user");
      sessionStorage.removeItem("qf_perf_session_id");
      if (hadSession) {
        window.dispatchEvent(new Event("qf:auth-changed"));
      }
    }

    return Promise.reject(error);
  }
);

export default client;

export const getMyTodos = (targetDate, userId, dateTo) =>
  client.get("/api/tasks/my-todos", {
    params: {
      ...(targetDate ? { target_date: targetDate } : {}),
      ...(dateTo ? { date_to: dateTo } : {}),
      ...(userId ? { user_id: userId } : {}),
    },
  });

/* =====================================================
   Authentication
===================================================== */

export const login = (identifier, password) =>
  client.post("/api/auth/login", {
    username: identifier,
    email: identifier,
    password,
  });

export const requestPasswordReset = (email) =>
  client.post("/api/auth/forgot-password", { email });

export const resetPasswordWithToken = (token, new_password) =>
  client.post("/api/auth/reset-password", { token, new_password });

export const logout = () => client.post("/api/auth/logout");

export const getMe = () => client.get("/api/auth/me");

export const changeOwnPassword = (
  current_password,
  new_password
) =>
  client
    .post("/api/auth/change-password", { current_password, new_password })
    .then((res) => {
      // the password change ends older sessions; keep this one with the new token
      if (res.data?.access_token) {
        try { sessionStorage.setItem("qf_admin_token", res.data.access_token); } catch { /* ignore */ }
      }
      return res;
    });

export const updateOwnProfile = (payload) =>
  client.patch("/api/auth/profile", payload);

export const uploadOwnProfileImage = (file, original) => {
  const formData = new FormData();
  formData.append("file", file);
  if (original) formData.append("original", original);
  return client.post("/api/auth/profile-image", formData);
};

/* =====================================================
   User Management
===================================================== */

export const listUsers = () => client.get("/api/users");

export const createUser = (payload) =>
  client.post("/api/users", payload);

export const updateUser = (id, payload) =>
  client.patch(`/api/users/${id}`, payload);

// daily task / follow-up limits (permission users.set_limits)
export const setUserLimits = (id, payload) =>
  client.patch(`/api/users/${id}/limits`, payload);

export const deleteUser = (id) =>
  client.delete(`/api/users/${id}`);
export const getUserAccountLog = (id) =>
  client.get(`/api/users/${id}/account-log`);

export const resetUserPassword = (id, new_password) =>
  client.post(`/api/users/${id}/reset-password`, {
    new_password,
  });

export const listUserPermissions = (id) =>
  client.get(`/api/users/${id}/permissions`);

export const replaceUserPermissions = (
  id,
  permissions
) =>
  client.put(`/api/users/${id}/permissions`, permissions);

/* =====================================================
   Projects
===================================================== */

export const listProjects = () =>
  client.get("/api/projects");
// who added how many entries to each program: { [projectId]: { total, users: [{ user_id, name, count }] } }
export const getProgramContributors = () => client.get("/api/projects/contributors");

export const createProject = (name, groupId = null) =>
  client.post("/api/projects", { name, group_id: groupId || null });
export const getEventCreateOptions = () => client.get("/api/projects/create-options");
export const changeProjectGroup = (id, groupId) => client.patch(`/api/projects/${id}/group`, { group_id: groupId || null });

// short registration link: { code } → <site>/s/<code>
// mode: "ads" (every form = a new lead) | "individual" (only added to the guest's programs)
export const getProjectShortLink = (id, mode = "") =>
  client.post(`/api/projects/${id}/short-link`, null, { params: mode ? { mode } : {} });
export const resolveShortLink = (code) => client.get(`/api/public/s/${encodeURIComponent(code)}`);
// Program / registration links live on their own domain when one is set (PUBLIC_LINK_BASE_URL, put into the page
// by the frontend server); the control panel then runs on another address.
export const publicOrigin = () =>
  document.querySelector('meta[name="qf-public-base"]')?.getAttribute("content") || window.location.origin;
export const shortLinkUrl = (code) => `${publicOrigin()}/s/${code}`;

export const getProject = (id) =>
  client.get(`/api/projects/${id}`);

export const renameProject = (id, name) =>
  client.patch(`/api/projects/${id}/rename`, {
    name,
  });

export const updateEvent = (id, payload) =>
  client.patch(`/api/projects/${id}/event`, payload);

export const getPaymentGatewayStatus = () => client.get("/api/projects/payment-gateway/status");

export const togglePublish = (id) =>
  client.patch(`/api/projects/${id}/publish`);

export const deleteProject = (id) =>
  client.delete(`/api/projects/${id}`);

export const uploadEcard = (id, file) => {
  const form = new FormData();

  form.append("file", file);

  // no manual Content-Type: the browser must add the multipart boundary
  return client.post(`/api/projects/${id}/ecard`, form, { timeout: 120000 });
};

export const removeEcard = (id) =>
  client.delete(`/api/projects/${id}/ecard`);

/* =====================================================
   Project Form Fields
===================================================== */

export const listFields = (id) =>
  client.get(`/api/projects/${id}/fields`);

export const replaceFields = (id, fields) =>
  client.put(`/api/projects/${id}/fields`, fields);

/* =====================================================
   Registrations
===================================================== */

// export const listRegistrations = (id) =>
//   client.get(`/api/projects/${id}/registrations`);

// পরে (ঠিক) ✅
export const listRegistrations = (projectId, params = {}) =>
  client.get(`/api/projects/${projectId}/registrations`, { params });


// Programs → Registrations: change a registration's answers ({ field_key: value })
export const updateRegistration = (projectId, registrationId, data) =>
  client.patch(`/api/projects/${projectId}/registrations/${registrationId}`, { data });
export const confirmDeviceRegistration = (projectId, registrationId) =>
  client.post(`/api/projects/${projectId}/registrations/${registrationId}/device-review/confirm`);
export const denyDeviceRegistration = (projectId, registrationId) =>
  client.post(`/api/projects/${projectId}/registrations/${registrationId}/device-review/deny`);

export const deleteRegistration = (id, registrationId) =>
  client.delete(
    `/api/projects/${id}/registrations/${registrationId}`
  );


// clearRegistrationCache is no longer needed — react-query handles caching
export function clearRegistrationCache(_projectId) {
  // no-op, kept for backward compatibility
}

/* =====================================================
   Tasks
===================================================== */

// ── Tasks ──
export const listTasks = (params = {}) => client.get("/api/tasks", { params: Object.fromEntries(Object.entries(params).filter(([, v]) => v !== "" && v != null)) });
// প্রগ্রেস: guests who registered through a program-form link this person sent (own only)
export const listTaskProgress = (params = {}) => client.get("/api/tasks/progress", { params });
export const getTaskCounts = (params = {}) => client.get("/api/tasks/counts", { params });
export const getTaskHistory = (id) => client.get(`/api/tasks/${id}/history`);

// ── Claude AI connect (Settings) ──
export const getClaudeStatus = () => client.get("/api/claude/status");
export const listClaudeConnections = () => client.get("/api/claude/connections");
export const createClaudeConnection = (payload) => client.post("/api/claude/connections", payload);
export const revokeClaudeConnection = (id) => client.delete(`/api/claude/connections/${id}`);
export const getClaudeActivity = () => client.get("/api/claude/activity");

// ── Guest stages (configurable list) ──
export const getStages = () => client.get("/api/stages");
export const updateStages = (stages) => client.put("/api/stages", { stages });
// the follow-up form's dropdowns: সমস্যা (problem) / পরামর্শ (suggestion) — kind = "problem" | "suggestion"
export const getFollowupOptions = () => client.get("/api/stages/followup-options");
export const updateFollowupOptions = (kind, options) => client.put(`/api/stages/followup-options/${kind}`, { options });
export const createTask = (payload) => client.post("/api/tasks", payload);
export const createManualLead = (payload) => client.post("/api/tasks/manual-lead", payload);
export const editManualLead = (id, data) => client.patch(`/api/tasks/manual-lead/${id}`, { data });
// live duplicate check (phone / e-mail) for the manual-lead form
export const checkManualLeadDuplicate = (params) => client.get("/api/tasks/manual-lead/check", { params });
// who entered how many leads by hand: { total, users: [{ user_id, name, count, last_at }] }
export const getManualEntrySummary = (params = {}) =>
  client.get("/api/tasks/manual-entries/summary", { params: Object.fromEntries(Object.entries(params).filter(([, v]) => v !== "" && v != null)) });
export const updateTask = (id, payload) => client.patch(`/api/tasks/${id}`, payload);
// the lead form of any lead (program / manual / social / partner): entry person, Super Admin or admin edit it
export const getLeadForm = (taskId) => client.get(`/api/tasks/${taskId}/lead-form`);
export const saveLeadForm = (taskId, data) => client.put(`/api/tasks/${taskId}/lead-form`, { data });
// a filled follow-up form, changed later — only by the person who filled it
export const editFollowupForm = (taskId, payload) => client.patch(`/api/tasks/${taskId}/followup-form`, payload);
// guest profile → All Leads: one lead dragged onto another
export const mergeGuestLeads = (customerId, source, target) => client.post(`/api/customers/${customerId}/leads/merge`, { source, target });
export const deleteTask = (id) => client.delete(`/api/tasks/${id}`);
export const bulkDeleteTasks = (taskIds) => client.post("/api/tasks/bulk-delete", { task_ids: taskIds });
export const bulkAssignTasks = (taskIdsOrPayload, execId) => {
  const payload = Array.isArray(taskIdsOrPayload)
    ? { task_ids: taskIdsOrPayload, assigned_to: execId }
    : taskIdsOrPayload;
  return client.patch("/api/tasks/bulk-assign", payload);
};
export const getExecutiveWorkload = () => client.get("/api/tasks/executive-workload");

/* =====================================================
   Dashboard
===================================================== */

// Overview → time filter: programs, manual entries, communication for one period
// range: { from, to } (YYYY-MM-DD) — the Overview's date range; replaces `period`
// notifications: a page opened directly marks its notifications seen; Web Push on this device
// side-menu "new" numbers per section
export const getNavBadges = () => client.get("/api/nav/badges");
export const markNavSeen = (section) => client.post("/api/nav/seen", { section });
export const markNotificationsSeen = (url) => client.post("/api/notifications/seen", { url });
export const markAllNotificationsRead = () => client.post("/api/notifications/mark-read");
export const getPushPublicKey = () => client.get("/api/notifications/push/public-key");
export const savePushSubscription = (subscription) =>
  client.post("/api/notifications/push/subscribe", { subscription, user_agent: navigator.userAgent });
export const removePushSubscription = (endpoint) => client.post("/api/notifications/push/unsubscribe", { endpoint });

export const getDashboardActivity = (period = "today", range = null) =>
  client.get("/api/dashboard/activity", { params: range?.from ? { period, date_from: range.from, date_to: range.to || range.from } : { period } });
export const getDashboardSuggestions = (range) =>
  client.get("/api/dashboard/suggestions", { params: range?.from ? { date_from: range.from, date_to: range.to || range.from } : {} });
export const getDashboardOverview = (params = {}) =>
  client.get("/api/dashboard/overview", { params });

/* =====================================================
   Customers
===================================================== */

/** One page of guests: listCustomers({ q, stage, sort, limit, cursor }). A plain
 * string still works (search term) for older callers. */
// fields of the guest list's "ফিল্টার" button: [{ key, label, type, options? }]
export const getCustomerFilterFields = () => client.get("/api/customers/filter-fields");
export const listCustomers = (params = {}) =>
  client.get("/api/customers", {
    params: typeof params === "string" ? (params ? { q: params } : {}) : Object.fromEntries(Object.entries(params).filter(([, v]) => v !== "" && v != null)),
  });

// guest profile page: personal info, programs, follow-up timeline, current plan
export const getCustomerProfile = (id) => client.get(`/api/customers/${id}/profile`);
// অগ্রগতি tab: every lead + its whole contact / follow-up flow (scheduled ones too)
export const getCustomerProgress = (id) => client.get(`/api/customers/${id}/progress`);
// Super Admin: the guest's "সব গ্রুপ (Global)" switch
export const setCustomerGlobal = (id, isGlobal) => client.put(`/api/customers/${id}/global`, { is_global: isGlobal });
export const changeFollowupDate = (customerId, payload) => client.patch(`/api/customers/${customerId}/followup-date`, payload);
export const addProgramEntry = (customerId, payload) => client.post(`/api/customers/${customerId}/programs`, payload);
export const updateProgramEntry = (customerId, entryId, payload) => client.patch(`/api/customers/${customerId}/programs/${entryId}`, payload);
export const deleteProgramEntry = (customerId, entryId) => client.delete(`/api/customers/${customerId}/programs/${entryId}`);
// many notes per program row (Programs tab "+ নোট")
export const addProgramNote = (customerId, payload) => client.post(`/api/customers/${customerId}/program-notes`, payload);
export const deleteProgramNote = (customerId, noteId) => client.delete(`/api/customers/${customerId}/program-notes/${noteId}`);
// program-type sheets (Programs → শিট → ধরন অনুযায়ী): one sheet per type = the guests' program entries + registrations
export const listProgramSheets = () => client.get("/api/program-sheets");
export const getProgramSheetRows = (programType) => client.get("/api/program-sheets/rows", { params: { program_type: programType } });
export const editProgramSheetEntry = (entryId, payload) => client.patch(`/api/program-sheets/entries/${entryId}`, payload);
// names typed under অন্যান্য (Other) before — offered again in the profile's program dropdown
export const listSavedProgramNames = () => client.get("/api/program-sheets/program-names");
export const setProgramSheetAttendance = (payload) => client.patch("/api/program-sheets/attendance", payload);
export const setRegistrationAttendance = (customerId, registrationId, payload) =>
  client.patch(`/api/customers/${customerId}/registrations/${registrationId}/attendance`, payload);
export const getCustomer = (id) =>
  client.get(`/api/customers/${id}`);

export const listCustomerFollowups = (id) =>
  client.get(`/api/customers/${id}/followups`);

export const createCustomerFollowup = (id, payload) =>
  client.post(`/api/customers/${id}/followups`, payload);

export const updateCustomerFollowup = (customerId, followupId, payload) =>
  client.patch(`/api/customers/${customerId}/followups/${followupId}`, payload);

export const createCustomer = (payload) =>
  client.post("/api/customers", payload);

// merge another profile of the same person into this one
export const mergeCustomer = (id, otherId) => client.post(`/api/customers/${id}/merge`, { other_id: otherId });
// family links between guest profiles (saved on both profiles)
export const getCustomerFamily = (id) => client.get(`/api/customers/${id}/family`);
export const addCustomerFamily = (id, relatedId, relation, reverseRelation = "") =>
  client.post(`/api/customers/${id}/family`, { related_id: relatedId, relation, reverse_relation: reverseRelation });
export const removeCustomerFamily = (id, relatedId) => client.delete(`/api/customers/${id}/family/${relatedId}`);
export const updateCustomer = (id, payload) =>
  client.patch(`/api/customers/${id}`, payload);

export const uploadCustomerProfileImage = (id, file, original) => {
  const formData = new FormData();
  formData.append("file", file);
  if (original) formData.append("original", original);
  return client.post(`/api/customers/${id}/profile-image`, formData);
};

export const deleteCustomer = (id) =>
  client.delete(`/api/customers/${id}`);

export const listCustomerFields = () =>
  client.get("/api/customer-fields");

export const replaceCustomerFields = (fields) =>
  client.put("/api/customer-fields", fields);

/* =====================================================
   Settings
===================================================== */

export const listSettings = () =>
  client.get("/api/settings");

export const getResourceUsage = (days = 7) =>
  client.get("/api/admin/resource-usage", { params: { days } });
// who used which AI model, how much, when (graph) — params: days, user_id ("system" = guest replies / jobs), model
export const getAiModelUsage = (params) => client.get("/api/admin/resource-usage/ai-models", { params });

export const getDataCompression = () => client.get("/api/admin/data-compression");
export const saveDataCompression = (changes) => client.put("/api/admin/data-compression", changes);
export const runDataCompression = () => client.post("/api/admin/data-compression/run");
export const restoreDataCompression = () => client.post("/api/admin/data-compression/restore");

export const replaceSettings = (settings) =>
  client.put("/api/settings", settings);

export const sendTestEmail = (email) =>
  client.post("/api/settings/email/test", { email });

export const getLoginAppearance = () =>
  client.get("/api/public/appearance/login");

export const uploadLoginImage = (file) => {
  const formData = new FormData();
  formData.append("file", file);
  return client.post("/api/settings/login-image", formData);
};

export const saveLoginImageUrl = (url) =>
  client.put("/api/settings/login-image-url", { url });

/* =====================================================
   Public Registration
===================================================== */

export const getPublicConfig = (projectRef, deviceId = "") =>
  client.get(`/api/public/config/${projectRef}`, { params: deviceId ? { device_id: deviceId } : {} });

export const submitRegistration = (projectRef, data, deviceId, shareToken = "") =>
  client.post(`/api/public/registrations/${projectRef}`, {
    data,
    device_id: deviceId || undefined,
    share_token: shareToken || undefined,
  });
// instant phone / e-mail check while the guest types (format + already registered?)
// and the per-device limit (max 3 registrations from one device for one program)
export const checkRegistration = (projectRef, { mobile = "", email = "", deviceId = "" }, signal) =>
  client.post(`/api/public/registrations/${projectRef}/check`, { mobile, email, device_id: deviceId || undefined }, { signal });

export const verifyRegistrationPayment = (projectId, registrationId) =>
  client.post(`/api/projects/${projectId}/registrations/${registrationId}/verify-payment`, {});

export const getRegistrationEmailStatus = (projectRef, regId) =>
  client.get(`/api/public/registrations/${projectRef}/${regId}/email-status`);

// ── Reports ──
export const getMyReports = (params = {}) => client.get("/api/reports/mine", { params });
export const createReport = (payload) => client.post("/api/reports", payload);
export const listAllReports = (params = {}) => client.get("/api/reports", { params });
export const listReportGroups = () => client.get("/api/reports/groups");
export const submitFeedback = (reportId, feedback) =>
  client.post(`/api/reports/${reportId}/feedback`, { feedback });
export const deleteReport = (reportId) => client.delete(`/api/reports/${reportId}`);
export const getReport = (reportId) => client.get(`/api/reports/${reportId}`);
export const updateReport = (reportId, payload) => client.patch(`/api/reports/${reportId}`, payload);

// ── Notifications ──
export const listNotifications = () => client.get("/api/notifications");
export const getUnreadCount = () => client.get("/api/notifications/unread-count");
export const listSoftwareFeedback = () => client.get("/api/software-feedback");
export const getSoftwareFeedbackUnreadCount = () => client.get("/api/software-feedback/unread-count");
export const createSoftwareFeedback = (payload) => client.post("/api/software-feedback", payload);
export const replySoftwareFeedback = (id, reply) => client.patch(`/api/software-feedback/${id}/reply`, { reply });
export const markNotificationsRead = () => client.post("/api/notifications/mark-read");
export const markNotificationRead = (notificationId) =>
  client.post(`/api/notifications/${notificationId}/read`);

// ── Email Templates ──
export const listEmailTemplates = () => client.get("/api/email-templates");
export const createEmailTemplate = (payload) => client.post("/api/email-templates", payload);
export const listBuiltinEmailTemplates = () => client.get("/api/email-templates/builtin");
export const updateEmailTemplate = (id, payload) => client.patch(`/api/email-templates/${id}`, payload);
export const deleteEmailTemplate = (id) => client.delete(`/api/email-templates/${id}`);

export const getPaymentByRegistration = (registrationId) =>
  client.get(`/api/payment/by-registration/${registrationId}`);


export const createCallLog = (payload) => client.post("/api/call-logs", payload);
export const getCallConfig = () => client.get("/api/call-logs/config");
export const listCallProviders = () => client.get("/api/call-logs/providers");
export const saveCallProviders = (payload) => client.put("/api/call-logs/providers", payload);
export const dialCall = (payload) => client.post("/api/call-logs/dial", payload);
export const getMySip = () => client.get("/api/call-logs/my-sip");
export const setMySip = (payload) => client.put("/api/call-logs/my-sip", payload);
export const setMyForward = (payload) => client.put("/api/call-logs/my-sip/forward", payload);
export const listSipNumbers = () => client.get("/api/call-logs/sip-numbers");
// an admin / Super Admin sets a user's extension, switches it on / off, removes it
export const setUserSip = (userId, payload) => client.put(`/api/call-logs/sip-numbers/${userId}`, payload);
export const switchUserSip = (userId, enabled) => client.patch(`/api/call-logs/sip-numbers/${userId}/enabled`, { enabled });
export const removeUserSip = (userId) => client.delete(`/api/call-logs/sip-numbers/${userId}`);
export const getSipSession = (providerId) => client.get("/api/call-logs/sip-session", { params: providerId ? { provider_id: providerId } : {} });
export const startCallRecord = (payload) => client.post("/api/call-logs/records/start", payload);
export const incomingCallLookup = (phone) => client.get("/api/call-logs/incoming-lookup", { params: { phone } }); // ইনকামিং কল: কে কল করছেন
export const connectedCallRecord = (id) => client.post(`/api/call-logs/records/${id}/connected`); // কল ম্যানেজমেন্ট → লাইভ কল
export const holdCallRecord = (id, on) => client.post(`/api/call-logs/records/${id}/hold`, { on }); // who waits on the live board
export const uploadCallRecordAudio = (id, file) => { const form = new FormData(); form.append("file", file); return client.post(`/api/call-logs/records/${id}/audio`, form); };
export const getCallRecordingSettings = () => client.get("/api/call-logs/recording-settings");
export const saveCallRecordingSettings = (payload) => client.put("/api/call-logs/recording-settings", payload);
export const listCallRecords = () => client.get("/api/call-logs/records");
export const listCallLogsByTask = (taskId) => client.get(`/api/call-logs/by-task/${taskId}`);

export const listCallLogsByCustomer = (customerId) => client.get(`/api/call-logs/by-customer/${customerId}`);
export const listAllFollowups = (params = {}) => client.get("/api/followups", { params });
export const createCustomerField = (payload) => client.post("/api/customer-fields", payload);

// frontend/src/api/client.js — append
export const startPerfSession = () => client.post("/api/performance/session/start");
export const perfHeartbeat = (sessionId) => client.post(`/api/performance/session/${sessionId}/heartbeat`);
export const endPerfSession = (sessionId) => client.post(`/api/performance/session/${sessionId}/end`);
export const logActivity = (payload) => client.post("/api/performance/activity", payload);
export const createCommunication = (payload) => client.post("/api/performance/communications", payload);
export const listCommunications = (customerId) => client.get("/api/performance/communications", { params: customerId ? { customer_id: customerId } : {} });
export const getPerfSummary = (params) => client.get("/api/performance/summary", { params });
// the person's OWN যোগাযোগে পরামর্শ / লিড সোর্স / করণীয় (আমার পারফরম্যান্স)
export const getMyOverview = (range) =>
  client.get("/api/performance/my-overview", { params: range?.from ? { date_from: range.from, date_to: range.to || range.from } : {} });
export const getPerfTrend = (params = {}) => client.get("/api/performance/trend", { params });
export const getLeaderboard = (params) =>
  client.get("/api/performance/leaderboard", { params: typeof params === "string" ? { period: params } : params });
// each person's own column choice for the team performance table (saved on the server, per user)
export const getPerfColumns = () => client.get("/api/performance/columns");
export const setPerfColumns = (hidden) => client.put("/api/performance/columns", { hidden });
export const getPerfPoints = (params = {}) => client.get("/api/performance/points", { params });
export const getPointRules = () => client.get("/api/performance/point-rules");
export const setPointRules = (rules) => client.put("/api/performance/point-rules", rules);
export const setTarget = (userId, payload) => client.put(`/api/performance/targets/${userId}`, payload);
export const getTargets = (userId) => client.get(`/api/performance/targets/${userId}`);
export const giveFeedback = (userId, feedback) => client.post(`/api/performance/feedback/${userId}`, { feedback });
export const listFeedback = (userId) => client.get(`/api/performance/feedback/${userId}`);
// report form's extra fields: { builtin, custom, can_manage } · admins save the custom list
export const getReportFields = () => client.get("/api/reports/fields");
export const saveReportFields = (fields) => client.put("/api/reports/fields", fields);
export const getReportPrefill = (reportDate, groupId) => client.get("/api/reports/prefill", { params: { report_date: reportDate, group_id: groupId } });
// the form as the person left it — kept on the server for the 12:00am auto-submit (backend report_autosubmit.py)
export const getReportDraft = (reportDate) => client.get("/api/reports/draft", { params: { report_date: reportDate } });
export const getReportAutoDraft = (reportDate) => client.get("/api/reports/auto-draft", { params: { report_date: reportDate } });
export const getReportGuestTypes = () => client.get("/api/reports/guest-types");
export const saveReportGuestTypes = (map) => client.put("/api/reports/guest-types", { map });
export const saveReportDraft = (reportDate, groupId, data) => client.put("/api/reports/draft", { report_date: reportDate, group_id: groupId || null, data });

/* =====================================================
   Feed / Posts
===================================================== */

export const listFeed = (params = {}) => client.get("/api/feed", { params });
export const createPost = (payload) => client.post("/api/feed", payload);
export const updatePost = (postId, payload) => client.patch(`/api/feed/${postId}`, payload);
export const deletePost = (postId) => client.delete(`/api/feed/${postId}`);
export const savePost = (postId) => client.post(`/api/feed/${postId}/save`);
export const hidePost = (postId) => client.post(`/api/feed/${postId}/hide`);
export const reactToPost = (postId, reactionType = "like") =>
  client.post(`/api/feed/${postId}/react`, null, { params: { reaction_type: reactionType } });
export const listPostComments = (postId) => client.get(`/api/feed/${postId}/comments`);
export const addPostComment = (postId, content) =>
  client.post(`/api/feed/${postId}/comments`, { content });
export const votePoll = (optionId) => client.post(`/api/feed/poll-options/${optionId}/vote`);
export const togglePinPost = (postId) => client.patch(`/api/feed/${postId}/pin`);

/* =====================================================
    Feed Ads
===================================================== */

export const listFeedAds = () =>
  client.get("/api/feed/ads").catch((err) => {
    const status = err?.response?.status;
    // Some reverse proxies or hosting configs may respond with 405
    // when the ads endpoint isn't available. Treat 405 as empty
    // result to avoid repeated console errors in the client.
    if (status === 405) {
      return { data: [] };
    }
    // Let other errors (401 etc.) propagate to the global interceptor
    throw err;
  });
export const createFeedAd = (payload) => client.post("/api/feed/ads", payload);
export const updateFeedAd = (adId, payload) => client.patch(`/api/feed/ads/${adId}`, payload);
export const deleteFeedAd = (adId) => client.delete(`/api/feed/ads/${adId}`);
/* =====================================================
   Signup, directory, groups, roles, access grants, chat
===================================================== */

export const registerAccount = (payload) => client.post("/api/auth/register", payload);

// Directory ("All User List")
export const listDirectory = (params = {}) => client.get("/api/directory", { params });

// Groups
export const listGroups = () => client.get("/api/groups");
export const createGroup = (payload) => client.post("/api/groups", payload);
export const updateGroup = (id, payload) => client.patch(`/api/groups/${id}`, payload);
export const uploadGroupImage = (id, file, original) => {
  const formData = new FormData();
  formData.append("file", file);
  if (original) formData.append("original", original);
  return client.post(`/api/groups/${id}/image`, formData);
};
export const deleteGroup = (id, password) => client.post(`/api/groups/${id}/delete`, { password });
export const getGroup = (id) => client.get(`/api/groups/${id}`);
export const updateGroupDetails = (id, payload) => client.put(`/api/groups/${id}/details`, payload);
export const listGroupMembers = (id) => client.get(`/api/groups/${id}/members`);
export const addGroupMember = (id, payload) => client.post(`/api/groups/${id}/members`, payload);
export const changeGroupMemberRole = (id, userId, roleId) =>
  client.patch(`/api/groups/${id}/members/${userId}`, { role_id: roleId });
export const updateGroupMemberPermissions = (id, userId, permissions) =>
  client.put(`/api/groups/${id}/members/${userId}/permissions`, { permissions });
// extra permissions for one member in ONE program of the group
export const getMemberProjectPermissions = (id, userId) =>
  client.get(`/api/groups/${id}/members/${userId}/project-permissions`);
export const setMemberProjectPermissions = (id, userId, projectId, permissions) =>
  client.put(`/api/groups/${id}/members/${userId}/project-permissions/${projectId}`, { permissions });
export const removeGroupMember = (id, userId) => client.delete(`/api/groups/${id}/members/${userId}`);

// Join requests
export const sendJoinRequest = (groupId, message = "") =>
  client.post(`/api/groups/${groupId}/join-requests`, { message });
export const listMyJoinRequests = () => client.get("/api/groups/join-requests/mine");
export const listPendingJoinRequests = () => client.get("/api/groups/join-requests/pending");
export const approveJoinRequest = (reqId, roleId) =>
  client.post(`/api/groups/join-requests/${reqId}/approve`, { role_id: roleId });
export const rejectJoinRequest = (reqId) => client.post(`/api/groups/join-requests/${reqId}/reject`);
export const cancelJoinRequest = (reqId) => client.post(`/api/groups/join-requests/${reqId}/cancel`);

// Roles & permission catalog
export const listRoles = () => client.get("/api/roles");
export const listPermissionCatalog = () => client.get("/api/roles/permissions");
// Roles → AI অ্যাক্সেস → ইউজার অনুযায়ী (Super Admin): a person's own AI rules on top of the role
export const getAiUserAccess = (userId = "") => client.get("/api/roles/ai-user-access", { params: userId ? { user_id: userId } : {} });
export const setAiUserAccess = (userId, key, value) => client.put("/api/roles/ai-user-access", { user_id: userId, key, value });
export const createRole = (payload) => client.post("/api/roles", payload);
export const updateRole = (id, payload) => client.put(`/api/roles/${id}`, payload);
export const deleteRole = (id) => client.delete(`/api/roles/${id}`);

// Temporary data access grants (Super Admin)
export const listAccessGrants = () => client.get("/api/access-grants");
export const createAccessGrant = (payload) => client.post("/api/access-grants", payload);
export const revokeAccessGrant = (id) => client.delete(`/api/access-grants/${id}`);
export const listMyAccessGrants = () => client.get("/api/access-grants/mine");

// One-to-one chat
export const listConversations = () => client.get("/api/chat/conversations");
export const startConversation = (userId) => client.post("/api/chat/conversations", { user_id: userId });
export const listChatMessages = (conversationId, params = {}) =>
  client.get(`/api/chat/conversations/${conversationId}/messages`, { params });
export const sendChatMessage = (conversationId, payload) =>
  client.post(`/api/chat/conversations/${conversationId}/messages`, typeof payload === "string" ? { body: payload } : payload);
export const markConversationRead = (conversationId, throughId) =>
  client.post(`/api/chat/conversations/${conversationId}/read`, { through_id: throughId });
export const acknowledgeChatReceived = (payload) => client.post('/api/chat/received', payload);
export async function receivePendingChat() {
  // Fetch the actual messages before acknowledging them, including reconnects.
  for (let batch = 0; batch < 20; batch++) {
    const response = await client.get('/api/chat/pending-delivery', { offlineCache: false });
    const direct = response.data.direct || [];
    const group = response.data.group || [];
    if (!direct.length && !group.length) return;
    await acknowledgeChatReceived({ direct_ids: direct.map(m => m.id), group_ids: group.map(m => m.id) });
    if (direct.length < 100 && group.length < 100) return;
  }
}
export const editChatMessage = (scope, id, body) => client.patch(`/api/chat/messages/${scope}/${id}`, { body });
export const deleteChatMessage = (scope, id) => client.delete(`/api/chat/messages/${scope}/${id}`);
export const reactChatMessage = (scope, id, emoji) => client.put(`/api/chat/messages/${scope}/${id}/reaction`, { emoji });
// WhatsApp-style tools: pin a message for the chat, pin a chat in my own list, forward a copy elsewhere
export const pinChatMessage = (scope, id, pinned) => client.post(`/api/chat/messages/${scope}/${id}/pin`, { pinned });
export const listPinnedChatMessages = (scope, threadId) =>
  client.get(scope === "direct" ? `/api/chat/conversations/${threadId}/pinned` : `/api/chat/groups/${threadId}/pinned`);
export const pinChatThread = (kind, refId, pinned) => client.put("/api/chat/pins", { kind, ref_id: String(refId), pinned });
export const forwardChatMessage = (scope, id, targets) => client.post(`/api/chat/messages/${scope}/${id}/forward`, targets);
export const downloadChatFile = (scope, id, index = 0) => client.get(`/api/chat/messages/${scope}/${id}/download`, { params: index ? { index } : {}, responseType: 'blob' });
export const getChatUnreadCount = () => client.get("/api/chat/unread-count");
export const uploadChatAttachment = (file, onUploadProgress) => {
  const formData = new FormData();
  formData.append("file", file);
  return client.post("/api/chat/upload", formData, { onUploadProgress });
};

// Group chat
export const listGroupThreads = () => client.get("/api/chat/groups");
export const listGroupMessages = (groupId, params = {}) => client.get(`/api/chat/groups/${groupId}/messages`, { params });
export const sendGroupMessage = (groupId, payload) => client.post(`/api/chat/groups/${groupId}/messages`, payload);
export const markGroupRead = (groupId, throughId) => client.post(`/api/chat/groups/${groupId}/read`, { through_id: throughId });


// Global profile custom fields
export const listUserFields = () => client.get("/api/user-fields");
export const replaceUserFields = (fields) => client.put("/api/user-fields", fields);

// AI agent: what the user lets their own agent read (never more than their own permissions)
export const getMyAgentAccess = () => client.get("/api/agent/my-access");
export const setMyAgentAccess = (resources) => client.put("/api/agent/my-access", { resources });

// Profile cards
export const getDirectoryUser = (id) => client.get(`/api/directory/${id}`);
export const updateDirectoryUser = (id, payload) => client.patch(`/api/directory/${id}`, payload);

// Super Admins (several allowed, role can be handed over)
export const listSuperAdmins = () => client.get("/api/super-admins");
export const addSuperAdmin = (userId) => client.post("/api/super-admins", { user_id: userId });
export const removeSuperAdmin = (userId) => client.delete(`/api/super-admins/${userId}`);
export const handoverSuperAdmin = (userId, password) => client.post("/api/super-admins/handover", { user_id: userId, password });

// Sheets (registrations grid) — view: sheets.view, edit: sheets.edit
export const listSheets = () => client.get("/api/sheets");
export const listImportedSheets = () => client.get("/api/sheets/imported");
export const previewImportedSheet = (formData) => client.post("/api/sheets/imported/preview", formData);
export const commitImportedSheet = (jobId) => client.post(`/api/sheets/imported/commit/${jobId}`);
export const getImportedSheet = (sheetId) => client.get(`/api/sheets/imported/${sheetId}`);
export const syncImportedSheet = (sheetId) => client.post(`/api/sheets/imported/${sheetId}/sync`);
export const deleteImportedSheet = (sheetId) => client.delete(`/api/sheets/imported/${sheetId}`);
export const renameImportedSheet = (sheetId, name) => client.patch(`/api/sheets/imported/${sheetId}/name`, { name });
export const updateImportedSheetCell = (sheetId, payload) => client.patch(`/api/sheets/imported/${sheetId}/cell`, payload);
export const renameImportedSheetColumn = (sheetId, columnIndex, name) => client.patch(`/api/sheets/imported/${sheetId}/column`, { column_index: columnIndex, name });
export const sendImportedSheetLeads = (sheetId, payload) => client.post(`/api/sheets/imported/${sheetId}/send-leads`, payload);
export const testPaymentGateway = () => client.post("/api/projects/payment-gateway/test");
export const getSheet = (projectId, params = {}) => client.get(`/api/sheets/${projectId}`, { params });
/** Full (filtered) sheet as CSV — streamed by the server, any size. */
export async function downloadSheetCsv(projectId, params = {}, filename = "registrations.csv") {
  const res = await client.get(`/api/sheets/${projectId}/export.csv`, { params, responseType: "blob", timeout: 0 });
  const url = URL.createObjectURL(res.data);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
export const updateSheetRow = (projectId, rowId, data) => client.patch(`/api/sheets/${projectId}/rows/${rowId}`, { data });
export const listSheetAccess = (projectId) => client.get(`/api/sheets/${projectId}/access`);
export const setSheetAccess = (projectId, userId, payload) => client.put(`/api/sheets/${projectId}/access/${userId}`, payload);

// Partner API keys & MCP (api_keys.manage)
export const listApiKeyScopes = () => client.get("/api/api-keys/scopes");
export const listAiTargets = () => client.get("/api/api-keys/ai-targets");
export const listApiKeys = () => client.get("/api/api-keys");
export const createApiKey = (payload) => client.post("/api/api-keys", payload);
export const updateApiKey = (id, payload) => client.patch(`/api/api-keys/${id}`, payload);
export const revokeApiKey = (id) => client.post(`/api/api-keys/${id}/revoke`);
export const deleteApiKey = (id) => client.delete(`/api/api-keys/${id}`);

/* Front-page banners (Settings → ব্যানার) */
export const listActiveBanners = () => client.get("/api/banners/active");
export const listBanners = () => client.get("/api/banners");
export const createBanner = (payload) => client.post("/api/banners", payload);
export const updateBanner = (id, payload) => client.patch(`/api/banners/${id}`, payload);
export const deleteBanner = (id) => client.delete(`/api/banners/${id}`);
export const reorderBanners = (ids) => client.post("/api/banners/reorder", { ids });
export const setBannerAuto = (auto) => client.put("/api/banners/settings", { auto });
export const setBannerDisplay = (payload) => client.put("/api/banners/settings", payload);
export const getBannerDisplay = () => client.get("/api/banners/display");
export const uploadBannerImage = (file) => {
  const formData = new FormData();
  formData.append("file", file);
  return client.post("/api/banners/image", formData);
};

/* AI agent tools — filtered tables, Google Sheets, bulk import */
export const agentFilter = (spec) => client.post("/api/agent-tools/filter", { spec });
export const readGoogleSheet = (url) => client.post("/api/agent-tools/sheets/read", { url });
export const createGoogleSheet = (payload) => client.post("/api/agent-tools/sheets/create", payload);
export const updateGoogleSheet = (payload) => client.post("/api/agent-tools/sheets/update", payload);
export const getGoogleSheetsConfig = () => client.get("/api/agent-tools/sheets/config");
export const saveGoogleSheetsConfig = (jsonKey) => client.put("/api/agent-tools/sheets/config", { json_key: jsonKey });
export const previewImport = (payload) => client.post("/api/agent-tools/import/preview", payload);
export const commitImport = (payload) => client.post("/api/agent-tools/import/commit", payload);

/* type-ahead suggestions for any input box: { kind, items } */
export const getSuggestions = (kind, q) => client.get("/api/suggest", { params: { kind, q } });

// Settings → SIP নম্বর তালিকা → PBX সার্ভার (calls.manage_providers)
export const getPbx = () => client.get("/api/pbx");
export const savePbx = (payload) => client.put("/api/pbx", payload);
export const makePbxToken = () => client.post("/api/pbx/token");
export const usePbxAsTrunk = () => client.post("/api/pbx/use-as-trunk");
export const givePbxExtensions = (userIds) => client.post("/api/pbx/extensions", { user_ids: userIds });
export const newPbxPassword = (userId) => client.post(`/api/pbx/extensions/${userId}/new-password`);
export const uploadPbxGreeting = (file) => {
  const form = new FormData();
  form.append("file", file);
  return client.post("/api/pbx/greeting", form, { timeout: 0 });
};
export const removePbxGreeting = (voice) => client.delete(`/api/pbx/greeting/${voice}`);
export const getPbxGreeting = (voice) => client.get("/api/pbx/greeting", { params: { voice }, responseType: "blob", offlineCache: false });
export const previewPbxConfig = () => client.get("/api/pbx/config-preview");
