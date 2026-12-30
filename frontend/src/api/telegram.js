import client from "./guest.js";

// সেটিংস → সোশ্যাল প্ল্যাটফর্ম সংযোগ → Telegram bot — backend/app/routers/telegram_setup.py (social.setup)
export const getTelegramBot = () => client.get("/api/social/telegram");
export const connectTelegramBot = (token) => client.put("/api/social/telegram", { token });
export const disconnectTelegramBot = () => client.delete("/api/social/telegram");
export const getTelegramChats = () => client.get("/api/social/telegram/chats");
export const testTelegramBot = (chatId) => client.post("/api/social/telegram/test", { chat_id: chatId });
export const setTelegramInbox = (on) => client.put("/api/social/telegram/inbox", { on });
// more bots, only for guests' chats in the Social Inbox (19 Dec 2026)
export const addTelegramBot = (token) => client.post("/api/social/telegram/bots", { token });
export const setTelegramBotInbox = (botId, on) => client.put(`/api/social/telegram/bots/${encodeURIComponent(botId)}/inbox`, { on });
export const removeTelegramBot = (botId) => client.delete(`/api/social/telegram/bots/${encodeURIComponent(botId)}`);
