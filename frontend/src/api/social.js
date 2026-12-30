import client from "./guest.js";

export const listSocialContacts = (params = {}) => client.get("/api/social/contacts", { params });
export const getSocialUnreadCount = () => client.get("/api/social/unread-count");
export const listSocialAccounts = () => client.get("/api/social/accounts"); // Pages / numbers for the inbox switcher
export const getSocialOldSummary = (id) => client.get(`/api/social/contacts/${id}/old-summary`);
export const listSocialMessages = (id) => client.get(`/api/social/contacts/${id}/messages`);
export const markSocialRead = (id) => client.post(`/api/social/contacts/${id}/read`);
// Edit / delete change the copy kept in this software only; Meta cannot alter a delivered message.
// notifyGuest: Meta cannot change / unsend a delivered message, so the guest gets a correction / a notice instead
export const editSocialMessage = (id, body, notifyGuest = true) =>
  client.patch(`/api/social/messages/${id}`, { body, notify_guest: notifyGuest });
export const deleteSocialMessage = (id, notifyGuest = true) =>
  client.delete(`/api/social/messages/${id}`, { params: { notify_guest: notifyGuest } });
export const sendSocialReply = (id, body, replyToId = null) =>
  client.post(`/api/social/contacts/${id}/messages`, { body, reply_to_id: replyToId || undefined });
// pin a message (top of the chat) / a conversation (top of the list) — for the whole team
export const pinSocialMessage = (id, pinned) => client.post(`/api/social/messages/${id}/pin`, { pinned });
export const pinSocialContact = (id, pinned) => client.post(`/api/social/contacts/${id}/pin`, { pinned });
// send the text of a message to other guests (each on their own platform)
export const forwardSocialMessage = (id, contactIds, note = "") => client.post(`/api/social/messages/${id}/forward`, { contact_ids: contactIds, note });
export const updateSocialContact = (id, data) => client.patch(`/api/social/contacts/${id}`, data);
export const continueSocialAi = (id) => client.post(`/api/social/contacts/${id}/continue`);
export const getContactAiLog = (id) => client.get(`/api/social/contacts/${id}/ai-log`);
export const socialContactToGuest = (id) => client.post(`/api/social/contacts/${id}/to-guest`);
export const socialContactToTask = (id) => client.post(`/api/social/contacts/${id}/to-task`);
export const listBlockedContacts = () => client.get("/api/social/blocked");
export const blockSocialContact = (id, reason) => client.post(`/api/social/contacts/${id}/block`, { reason });
export const unblockSocialContact = (id) => client.post(`/api/social/contacts/${id}/unblock`);
export const deleteSocialContact = (id) => client.delete(`/api/social/contacts/${id}`);

// a guest's details (তথ্য): platform + conversation data filled in automatically, personal details by staff
export const getSocialContactInfo = (id) => client.get(`/api/social/contacts/${id}/info`);
export const saveSocialContactInfo = (id, data) => client.put(`/api/social/contacts/${id}/info`, data);
export const getMetaChatLink = (id) => client.get(`/api/social/contacts/${id}/meta-link`, { timeout: 12000 });
export const refreshSocialProfile = (id) => client.post(`/api/social/contacts/${id}/refresh-profile`); // ask Meta again
// lead entries: one per guest per day (the draft says whether today's exists), editable, sendable to Tasks
export const getSocialLeadDraft = (contactId) => client.get(`/api/social/contacts/${contactId}/lead-draft`);
export const createSocialLead = (data) => client.post("/api/social/leads", data);
export const updateSocialLead = (id, data) => client.patch(`/api/social/leads/${id}`, data);
export const deleteSocialLead = (id) => client.delete(`/api/social/leads/${id}`);
export const listSocialLeads = (params = {}) => client.get("/api/social/leads", { params });
export const socialLeadToTask = (id) => client.post(`/api/social/leads/${id}/to-task`);
export const socialLeadsToTask = (ids) => client.post("/api/social/leads/to-task", { ids });
export const checkSocialLeadPhone = (phone, contactId) => client.get("/api/social/leads/check-phone", { params: { phone, contact_id: contactId } });
// which fields make a lead complete (reading: everyone; changing: Super Admin / Admin)
export const getLeadRequirements = () => client.get("/api/social/lead-requirements");
export const saveLeadRequirements = (data) => client.put("/api/social/lead-requirements", data);
// এন্ট্রির সীমা (Super Admin): days between two social lead entries; program form: re-register days, per-device limit
export const getEntryLimits = () => client.get("/api/social/entry-limits");
export const saveEntryLimits = (data) => client.put("/api/social/entry-limits", data);
// guest profiles: one per person across platforms; duplicates can be merged
export const listSocialGuests = (params = {}) => client.get("/api/social/guests", { params });
export const getSocialGuest = (id) => client.get(`/api/social/guests/${id}`);
export const updateSocialGuest = (id, data) => client.put(`/api/social/guests/${id}`, data);
// Super Admin: the guest's "সব গ্রুপ (Global)" switch
export const setSocialGuestGlobal = (id, isGlobal) => client.put(`/api/social/guests/${id}/global`, { is_global: isGlobal });
// what the AI agent keeps about one guest: the team's note for it, and its own running notes
export const saveSocialGuestAiNote = (id, note) => client.put(`/api/social/guests/${id}/ai-note`, { note });
export const clearSocialGuestAiMemory = (id) => client.delete(`/api/social/guests/${id}/ai-memory`);
export const mergeSocialGuests = (targetId, sourceId) => client.post(`/api/social/guests/${targetId}/merge`, { source_id: sourceId });
// who looks after a guest: the inbox assignment (admins set it) and their task in the Task section
export const getSocialAssignment = (contactId) => client.get(`/api/social/contacts/${contactId}/assignment`);
export const assignSocialGuest = (contactId, userId) => client.put(`/api/social/contacts/${contactId}/assign`, { user_id: userId || null });
export const listSocialAssignableUsers = () => client.get("/api/social/assignable-users");
// the numbers on the Social Inbox tabs
export const getSocialCounts = () => client.get("/api/social/counts");
// one automatic-message switch for the whole inbox (on / off for every conversation at once)
export const getAutoMessages = () => client.get("/api/social/auto-messages");
export const setAutoMessages = (enabled) => client.put("/api/social/auto-messages", { enabled });
// an image / file to the guest, and a reaction to their message (both reach them on their platform)
export const sendSocialFile = (contactId, file, caption = "", replyToId = null) => {
  const form = new FormData();
  form.append("file", file);
  form.append("caption", caption);
  if (replyToId) form.append("reply_to_id", String(replyToId));
  return client.post(`/api/social/contacts/${contactId}/files`, form);
};
export const reactSocialMessage = (messageId, emoji) => client.post(`/api/social/messages/${messageId}/react`, { emoji });
export const getSocialAutomation = () => client.get("/api/social/automation");
export const saveSocialAutomation = (data) => client.put("/api/social/automation", data);
export const getStaffIdentity = () => client.get("/api/social/staff-identity");
export const saveStaffIdentity = (data) => client.put("/api/social/staff-identity", data);
export const getSocialSetup = () => client.get("/api/social/setup");

// Comments on Facebook Page / Instagram posts (Social Inbox -> কমেন্ট). Hide / delete act on the platform itself.
export const listSocialComments = (params = {}) => client.get("/api/social/comments", { params });
export const replySocialComment = (id, text, like = false, mentions = []) =>
  client.post(`/api/social/comments/${id}/reply`, { text, like, mentions });
// who can be tagged with @ in a reply to this comment: the people who commented on the same post
export const getCommentPeople = (id) => client.get(`/api/social/comments/${id}/people`);
export const likeSocialComment = (id) => client.post(`/api/social/comments/${id}/like`);
export const messageSocialCommenter = (id, text) => client.post(`/api/social/comments/${id}/message`, { text });
export const moderateSocialComment = (id, action) => client.post(`/api/social/comments/${id}/${action}`);
export const scanSocialComments = (data = {}) => client.post("/api/social/comments/scan", data);
// Pages whose token may not read / answer comments, and the missing Meta permissions
export const getCommentPermissions = () => client.get("/api/social/comments/permissions");

// AI auto-reply agent (workflow, restrictions, Q&A knowledge base, log). The model key is server-side only.
export const getAiConfig = () => client.get("/api/social/ai/config");
export const getAiLiveData = () => client.get("/api/social/ai/live-data");
export const saveAiConfig = (config) => client.put("/api/social/ai/config", config);
export const listAiQa = (params = {}) => client.get("/api/social/ai/qa", { params });
export const createAiQa = (data) => client.post("/api/social/ai/qa", data);
export const updateAiQa = (id, data) => client.patch(`/api/social/ai/qa/${id}`, data);
export const deleteAiQa = (id) => client.delete(`/api/social/ai/qa/${id}`);
export const bulkCreateAiQa = (items) => client.post("/api/social/ai/qa/bulk", { items });
export const testAiRetrieval = (query) => client.post("/api/social/ai/qa/test", { query });
export const listAiLogs = (params = {}) => client.get("/api/social/ai/logs", { params });
// loading data into the knowledge base
export const getAiKnowledgeSummary = () => client.get("/api/social/ai/knowledge/summary");
export const loadShippedAiKnowledge = () => client.post("/api/social/ai/knowledge/load-shipped");
export const importAiKnowledgeText = (text, category = "") => client.post("/api/social/ai/knowledge/import-text", { text, category });
export const aiKnowledgeCategoryAction = (category, action) => client.post("/api/social/ai/knowledge/category", { category, action });
// training: a private test conversation with the AI (never sent anywhere) and the questions it could not answer
export const getAiTestChat = () => client.get("/api/social/ai/test-chat");
export const sendAiTestChat = (text) => client.post("/api/social/ai/test-chat", { text });
export const resetAiTestChat = () => client.delete("/api/social/ai/test-chat");
// edit a question of the test chat: it and everything after it go (the page then sends the edited text)
export const rewindAiTestChat = (fromId) => client.post("/api/social/ai/test-chat/rewind", { from_id: fromId });
// a file in the test chat, as if a guest sent it (picture / voice / video / document) — app/test_chat_files.py
export const sendAiTestChatFile = (file, text = "", thumb = "") => {
  const form = new FormData();
  form.append("file", file);
  form.append("text", text);
  if (thumb) form.append("thumb", thumb); // the small picture shown in the test chat (the file itself is not kept)
  return client.post("/api/social/ai/test-chat/file", form, { timeout: 180000 });
};
export const listAiUnanswered = (status = "open") => client.get("/api/social/ai/unanswered", { params: { status } });
export const answerAiUnanswered = (id, data) => client.post(`/api/social/ai/unanswered/${id}/answer`, data);
export const markAiUnanswered = (id, action) => client.post(`/api/social/ai/unanswered/${id}/${action}`);
// the access control board: what the AI may read and do (inbox + comments)
export const getAiAccessBoard = () => client.get("/api/social/ai/access");
export const saveAiAccessBoard = (changes) => client.put("/api/social/ai/access", changes);
// lessons the team taught the AI ("when a guest says this, do that")
export const listAiLessons = (kind = "") => client.get("/api/social/ai/lessons", { params: { kind } });
// a process (skill) for a question that has no single answer; a staff verdict on one AI reply; how the AI is doing
export const teachAiUnansweredProcess = (id, data) => client.post(`/api/social/ai/unanswered/${id}/skill`, data);
export const sendAiLogFeedback = (id, value) => client.post(`/api/social/ai/logs/${id}/feedback`, { value });
// উত্তর যাচাই ও স্কোরকার্ড (ai_review.py)
export const getAiReviewQueue = (params = {}) => client.get("/api/social/ai/review", { params });
export const saveAiReview = (id, body) => client.post(`/api/social/ai/review/${id}`, body);
export const getAiScorecard = (params = {}) => client.get("/api/social/ai/scorecard", { params });
export const getAiImprove = (days = 30) => client.get("/api/social/ai/improve", { params: { days } });
export const getAiLearningSettings = () => client.get("/api/social/ai/learning-settings");
export const saveAiLearningSettings = (data) => client.put("/api/social/ai/learning-settings", data);
export const listAiGuestMemory = () => client.get("/api/social/ai/guest-memory");
// the trainer chat: plain-language instructions → a manager model saves rules / lessons / skills (a turn can take a minute)
export const getAiTrainerModels = () => client.get("/api/social/ai/trainer/models");
export const sendAiTrainerRound = (data) => client.post("/api/social/ai/trainer/round", data, { timeout: 90000 });
// a file for the trainer chat, read to text (nothing stored) — the same reading as the AI chat's 📎
export const attachTrainerFile = (file) => {
  const form = new FormData();
  form.append("file", file);
  return client.post("/api/social/ai/trainer/attach", form, { timeout: 120000 });
};
export const createAiLesson = (data) => client.post("/api/social/ai/lessons", data);
export const updateAiLesson = (id, data) => client.patch(`/api/social/ai/lessons/${id}`, data);
export const deleteAiLesson = (id) => client.delete(`/api/social/ai/lessons/${id}`);
// every version of one taught entry, and bringing one back (ai_learning.history / restore)
export const getAiLessonHistory = (id) => client.get(`/api/social/ai/lessons/${id}/history`);
// how often each rule / workflow matched, was used and still went to staff (ai_lesson_usage.py — same as the AI chat)
export const getAiLessonsUsage = (days = 14) => client.get("/api/social/ai/lessons/usage", { params: { days } });
export const getAiLessonUsage = (id, days = 14) => client.get(`/api/social/ai/lessons/${id}/usage`, { params: { days } });
export const restoreAiLesson = (id, changeId) => client.post(`/api/social/ai/lessons/${id}/restore`, { change_id: changeId });
export const testAiLessons = (text) => client.post("/api/social/ai/lessons/test", { text });
// built-in data (contact list, books, website links) and its refresh from the website
export const getAiBuiltin = () => client.get("/api/social/ai/builtin");
export const saveAiBuiltin = (data) => client.put("/api/social/ai/builtin", data);
export const syncAiBuiltin = () => client.post("/api/social/ai/builtin/sync");

// Credentials are entered in Settings -> Social Inbox Setup (stored in the database, not .env)
export const getSocialCredentials = () => client.get("/api/social/credentials");
export const saveSocialCredentials = (values, clear = []) => client.put("/api/social/credentials", { values, clear });
export const testSocialCredentials = () => client.post("/api/social/credentials/test");
export const subscribeMessengerPage = () => client.post("/api/social/credentials/subscribe-page");
export const listSocialChannels = () => client.get("/api/social/channels");
export const createSocialChannel = (values) => client.post("/api/social/channels", values);
export const updateSocialChannel = (id, values) => client.patch(`/api/social/channels/${id}`, values);
export const deleteSocialChannel = (id) => client.delete(`/api/social/channels/${id}`);
export const testSocialChannel = (id) => client.post(`/api/social/channels/${id}/test`);
export const subscribeSocialChannel = (id) => client.post(`/api/social/channels/${id}/subscribe`);
// one setup per platform (messenger | instagram | whatsapp): shared App Secret / Verify Token / token + many Pages / numbers
export const getPlatformSetup = (channel) => client.get(`/api/social/platforms/${channel}`);
export const savePlatformSetup = (channel, body) => client.put(`/api/social/platforms/${channel}`, body);
export const startMetaLogin = (app = {}) => client.post("/api/social/platforms/messenger/login", { origin: window.location.origin, ...app });
export const discoverPlatformPages = (channel) => client.post(`/api/social/platforms/${channel}/discover`);
export const importPlatformPages = (channel, externalIds, move = false) =>
  client.post(`/api/social/platforms/${channel}/import`, { external_ids: externalIds, move });
// the Page's "সব পুরোনো চ্যাট আনা" switch: { on, job: { running, done, new_messages, new_guests, finished_at, error } }
export const getChannelHistoryAll = (id) => client.get(`/api/social/channels/${id}/history-all`);
export const setChannelHistoryAll = (id, on) => client.put(`/api/social/channels/${id}/history-all`, { on });
// "আবার চেষ্টা": load the old chats again (only the missing ones are added)
export const retryChannelHistory = (id) => client.post(`/api/social/channels/${id}/history-all/retry`);
export const importContactHistory = (contactId) => client.post(`/api/social/contacts/${contactId}/import-history`, null, { timeout: 0 });
export const sendSocialTyping = (contactId, on = true) => client.post(`/api/social/contacts/${contactId}/typing`, { on });
export const exportSocialChats = (params) => client.get("/api/social/export", { params, responseType: "blob", timeout: 0, offlineCache: false });
// before a bulk download: the conversations whose earlier chats Meta can still give
export const getHistoryTargets = (params = {}) => client.get("/api/social/export/history-targets", { params, offlineCache: false });

// Omni Agent bridge (separate AI agent app): settings, connection test (Social Inbox → সেটআপ, AI এজেন্ট → Omni Agent)
export const getOmniConfig = () => client.get("/api/social/omni/config");
export const saveOmniConfig = (data) => client.put("/api/social/omni/config", data);
export const testOmni = () => client.post("/api/social/omni/test");

// AI knowledge files (PDF, Word, Excel, PowerPoint, CSV, text, HTML, JSON): the text is kept so staff can read it
export const listAiFiles = () => client.get("/api/social/ai/knowledge/files");
export const getAiFile = (id) => client.get(`/api/social/ai/knowledge/files/${id}`);
export const uploadAiFile = (file, category = "", onUploadProgress) => {
  const form = new FormData();
  form.append("file", file);
  form.append("category", category);
  return client.post("/api/social/ai/knowledge/files", form, { timeout: 0, onUploadProgress });
};
export const updateAiFile = (id, data) => client.patch(`/api/social/ai/knowledge/files/${id}`, data);
export const replaceAiFile = (id, file) => {
  const form = new FormData();
  form.append("file", file);
  return client.post(`/api/social/ai/knowledge/files/${id}/replace`, form, { timeout: 0 });
};
export const deleteAiFile = (id) => client.delete(`/api/social/ai/knowledge/files/${id}`);
// what guests really asked in the Social Inbox (with the staff reply after it) — to teach the AI
export const listInboxQuestions = (params = {}) => client.get("/api/social/ai/knowledge/inbox-questions", { params, offlineCache: false });
export const addAiQaWording = (id, wording) => client.post(`/api/social/ai/qa/${id}/wording`, { wording });

// the one AI provider of this app (Super Admin): key, model, endpoint, and a connection test
export const getAiProvider = () => client.get("/api/agent/config");
export const saveAiProvider = (data) => client.put("/api/agent/config", data);
export const testAiProvider = () => client.post("/api/agent/config/test", null, { timeout: 60000 });
// every model the key can use, asked from the provider (the typed key, or the saved one of `source`)
export const listAiModels = (data) => client.post("/api/agent/models", data, { timeout: 30000 });
// the main AI key list (name / project no., provider, model, on-off switch, order = main first, others backup)
export const getAiKeys = () => client.get("/api/agent/keys");
// which model does which work (সেটিংস → AI মডেল ও API কী → কোন কাজে কোন মডেল)
export const getAiTaskModels = () => client.get("/api/agent/task-models");
export const saveAiTaskModels = (choices) => client.put("/api/agent/task-models", { choices });
export const addAiKey = (data) => client.post("/api/agent/keys", data);
export const editAiKey = (id, data) => client.put(`/api/agent/keys/${id}`, data);
export const switchAiKey = (id, enabled) => client.patch(`/api/agent/keys/${id}/enabled`, { enabled });
export const moveAiKey = (id, direction) => client.post(`/api/agent/keys/${id}/move`, { direction });
export const deleteAiKey = (id) => client.delete(`/api/agent/keys/${id}`);
export const testAiKey = (id) => client.post(`/api/agent/keys/${id}/test`, null, { timeout: 60000 });
// a key's models + who may use each (সেটিংস → AI মডেল ও API কী → "মডেল")
export const loadKeyModels = (id) => client.post(`/api/agent/keys/${id}/models/load`, null, { timeout: 60000 });
export const updateKeyModel = (id, data) => client.patch(`/api/agent/keys/${id}/models`, data);
export const bulkKeyModels = (id, data) => client.post(`/api/agent/keys/${id}/models/bulk`, data);
export const getModelAccessOptions = () => client.get("/api/agent/model-access-options");
// the AI chat's model menu: provider → the models this person may use
export const getModelCatalog = () => client.get("/api/agent/model-catalog");
// AI চ্যাট access (personal / group / everyone), optionally following the main key
export const getAiServices = () => client.get("/api/agent/service-settings");
// Settings → আমার AI কী: every account's own key, or the Super Admin's (the key itself never comes back)
export const getMyAiKey = () => client.get("/api/agent/my-key");
export const saveMyAiKey = (data) => client.put("/api/agent/my-key", data);
export const deleteMyAiKey = () => client.delete("/api/agent/my-key");
export const testMyAiKey = () => client.post("/api/agent/my-key/test", null, { timeout: 60000 });
export const saveAiService = (data) => client.put("/api/agent/service-settings", data);

// Social Inbox → পোস্ট: every connected Page's / Instagram account's posts, their comment threads
export const listSocialPosts = (params = {}) => client.get("/api/social/posts", { params });
export const syncSocialPosts = (data = {}) => client.post("/api/social/posts/sync", data);
// FormData: channel_ids (repeat), message, link, scheduled_at, files (repeat). Returns { results: [...] } per Page.
export const createSocialPost = (form, onUploadProgress) => client.post("/api/social/posts", form, { onUploadProgress });
export const getPostAiSettings = () => client.get("/api/social/posts/ai-settings");
export const savePostAiSettings = (data) => client.put("/api/social/posts/ai-settings", data);
export const suggestPostReplies = (id, commentId) =>
  client.post(`/api/social/posts/${id}/comments/${encodeURIComponent(commentId)}/suggest`, undefined, { timeout: 60000 });
export const editPageComment = (id, commentId, text) =>
  client.patch(`/api/social/posts/${id}/comments/${encodeURIComponent(commentId)}`, { text });
export const getSocialPost = (id) => client.get(`/api/social/posts/${id}`);
export const refreshSocialPost = (id) => client.post(`/api/social/posts/${id}/refresh`);
export const getSocialPostComments = (id) => client.get(`/api/social/posts/${id}/comments`);
export const commentOnSocialPost = (id, data) => client.post(`/api/social/posts/${id}/comments`, data);
// a fresh playable video link (Meta's expire) + the platform's own player as the fallback
export const getPostVideo = (id) => client.get(`/api/social/posts/${id}/video`);
export const likeSocialPost = (id) => client.post(`/api/social/posts/${id}/like`);
export const markSocialPostSeen = (id) => client.post(`/api/social/posts/${id}/seen`);
export const socialPostCommentAction = (id, commentId, action, text) =>
  client.post(`/api/social/posts/${id}/comments/${encodeURIComponent(commentId)}/${action}`, text ? { text } : undefined);

// AI এজেন্ট → অর্থ মিলিয়ে খোঁজা (semantic search for the inbox AI)
export const getSemantic = () => client.get("/api/social/ai/semantic", { offlineCache: false });
export const saveSemantic = (data) => client.put("/api/social/ai/semantic", data, { timeout: 30000 });
export const reindexSemantic = () => client.post("/api/social/ai/semantic/reindex", undefined, { timeout: 600000 });
export const testSemantic = (question) => client.post("/api/social/ai/semantic/test", { question }, { timeout: 30000 });

// AI রিপ্লাই সাজেশন while staff write a reply (needs the suggestions switch on)
export const suggestForContact = (id) => client.post(`/api/social/suggest/contact/${id}`, undefined, { timeout: 60000 });
export const suggestForComment = (id) => client.post(`/api/social/suggest/comment/${id}`, undefined, { timeout: 60000 });

// demo data for trying the AI agent, knowledge base and Social Inbox (marked, removable)
export const getDemoData = () => client.get("/api/demo-data", { offlineCache: false });
export const addDemoData = () => client.post("/api/demo-data", undefined, { timeout: 60000 });
export const removeDemoData = () => client.delete("/api/demo-data", { timeout: 60000 });

// Social Inbox → জানানোর তালিকা: guests waiting to be told later, one list per topic (/api/social/notify)
export const getNotifySettings = () => client.get("/api/social/notify/settings");
export const saveNotifySettings = (data) => client.put("/api/social/notify/settings", data);
export const getOptinSettings = () => client.get("/api/social/notify/optin");
export const saveOptinSettings = (data) => client.put("/api/social/notify/optin", data);
export const getContactOptin = (contactId) => client.get(`/api/social/notify/optin/contact/${contactId}`);
export const askContactOptin = (contactId, text = "") => client.post(`/api/social/notify/optin/contact/${contactId}/ask`, { text });
export const getLeadAsk = (contactId) => client.get(`/api/social/notify/lead-ask/contact/${contactId}`);
export const sendLeadAsk = (contactId, text = "") => client.post(`/api/social/notify/lead-ask/contact/${contactId}`, { text });
export const listNotifyTopics = (status = "open") => client.get("/api/social/notify/topics", { params: { status } });
export const createNotifyTopic = (data) => client.post("/api/social/notify/topics", data);
export const updateNotifyTopic = (id, data) => client.patch(`/api/social/notify/topics/${id}`, data);
export const listNotifyRequests = (topicId) => client.get(`/api/social/notify/topics/${topicId}/requests`);
export const addNotifyRequest = (topicId, data) => client.post(`/api/social/notify/topics/${topicId}/requests`, data);
export const checkNotifyTopic = (topicId) => client.post(`/api/social/notify/topics/${topicId}/check`);
export const shareNotifyTopic = (topicId, text, requestIds = null) =>
  client.post(`/api/social/notify/topics/${topicId}/share`, { text, request_ids: requestIds || undefined });
export const notifyRequestAction = (id, action) => client.post(`/api/social/notify/requests/${id}/${action}`); // done | reopen | cancel

// Meta Business Suite tools (routers/social_meta.py)
// conversation labels: everyone with the inbox puts them on; social.manage creates / renames / deletes
export const listSocialLabels = () => client.get("/api/social/labels");
export const createSocialLabel = (data) => client.post("/api/social/labels", data);
export const updateSocialLabel = (id, data) => client.patch(`/api/social/labels/${id}`, data);
export const deleteSocialLabel = (id) => client.delete(`/api/social/labels/${id}`);
export const setSocialContactLabels = (contactId, labelIds) => client.put(`/api/social/contacts/${contactId}/labels`, { label_ids: labelIds });
// a guest profile's labels: the same labels go on every conversation of the guest
export const setSocialGuestLabels = (guestId, labelIds) => client.put(`/api/social/guests/${guestId}/labels`, { label_ids: labelIds });
// chat start buttons: ice breakers, persistent menu, Get Started, greeting (per Page / Instagram account)
export const listChatButtons = () => client.get("/api/social/chat-buttons");
export const saveChatButtons = (channelId, data) => client.put(`/api/social/chat-buttons/${channelId}`, data);
export const pushChatButtons = (channelId) => client.post(`/api/social/chat-buttons/${channelId}/push`);
export const removeChatButtons = (channelId) => client.post(`/api/social/chat-buttons/${channelId}/remove`);
// read what Meta really keeps for the account now (changes nothing on Meta)
export const checkChatButtons = (channelId) => client.post(`/api/social/chat-buttons/${channelId}/check`);
// comment keyword filter
export const getCommentFilter = () => client.get("/api/social/comment-filter");
export const saveCommentFilter = (data) => client.put("/api/social/comment-filter", data);
export const testCommentFilter = (text) => client.post("/api/social/comment-filter/test", { text });
// Facebook Lead Ads → অতিথি লিড
export const syncLeadAds = () => client.post("/api/social/lead-ads/sync", null, { timeout: 75000 });
// Page insights
export const getPageInsights = (params = {}) => client.get("/api/social/page-insights", { params });
export const refreshPageInsights = (params = {}) => client.post("/api/social/page-insights/refresh", null, { params, timeout: 75000 });
// Page reviews
export const listPageReviews = (params = {}) => client.get("/api/social/reviews", { params });
export const syncPageReviews = () => client.post("/api/social/reviews/sync", null, { timeout: 75000 });
export const replyPageReview = (id, text) => client.post(`/api/social/reviews/${id}/reply`, { text });
