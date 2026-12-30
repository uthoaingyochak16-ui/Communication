import client, { API_BASE } from "./guest.js";

// AI চ্যাট (the widget's full view) — backend/app/routers/ai_chat_store.py (history + memory, per user) and
// routers/agent.py (/chat, /chat-models). Never sends or returns an API key.
export const sendAiChat = (data, signal) => client.post("/api/agent/chat", data, { signal });
// the tool-using agent (same as the widget), one round per request; surface "page" = pages come as buttons
// a file / picture / audio from the person's computer → its text (nothing stored) — backend/app/agent/attachments.py
export const attachAiFile = (file) => {
  const form = new FormData();
  form.append("file", file);
  return client.post("/api/agent/attach", form, { timeout: 120000 });
};
// a preview card for a link in the chat (title, site, a line, the server's copy of the picture) — routers/agent.py
export const getLinkPreview = (url) => client.get("/api/agent/link-preview", { params: { url } });
export const runAiAgent = (data, signal) => client.post("/api/agent/run", { ...data, surface: "page" }, { signal });

/** One agent round, STREAMED (user's request 18 Dec 2026): `onSay(text so far)` while the model writes; returns the
 *  same answer as /api/agent/run (`{data}`). When streaming is not possible (old server, a proxy error) the ordinary
 *  request answers. Errors look like axios errors (error.response.data.detail) so the callers stay the same. */
export async function streamAiAgent(data, { signal, onSay } = {}) {
  const token = sessionStorage.getItem("qf_admin_token");
  let response;
  try {
    response = await fetch(`${API_BASE}/api/agent/run/stream`, {
      method: "POST", signal,
      headers: { "Content-Type": "application/json", Accept: "text/event-stream", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
      body: JSON.stringify(data),
    });
  } catch (error) {
    if (signal?.aborted) throw error;
    return client.post("/api/agent/run", data, { signal });
  }
  if (response.status === 404 || response.status === 405 || !response.body) return client.post("/api/agent/run", data, { signal });
  if (!response.ok) {
    let detail = "";
    try { detail = (await response.json())?.detail; } catch { /* not JSON */ }
    if (response.status === 401) window.dispatchEvent(new Event("qf:auth-changed"));
    const error = new Error(String(detail || response.status));
    error.response = { status: response.status, data: { detail } };
    throw error;
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let said = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let cut;
    while ((cut = buffer.indexOf("\n\n")) >= 0) {
      const chunk = buffer.slice(0, cut);
      buffer = buffer.slice(cut + 2);
      const line = chunk.split("\n").find((l) => l.startsWith("data:"));
      if (!line) continue; // a keep-alive comment
      let item;
      try { item = JSON.parse(line.slice(5)); } catch { continue; }
      if (item.type === "say") {
        said = item.add != null ? said + item.add : item.say || ""; // "add" = only the new words
        onSay?.(said);
      }
      else if (item.type === "result") return { data: item.data };
      else if (item.type === "error") {
        const error = new Error(String(item.detail || "error"));
        error.response = { status: item.status || 500, data: { detail: item.detail } };
        throw error;
      }
    }
  }
  const error = new Error("stream ended");
  error.response = { status: 503, data: { detail: "সংযোগ মাঝপথে কেটে গেছে — আবার চেষ্টা করুন।" } };
  throw error;
}
export const getAiChatModels = () => client.get("/api/agent/chat-models");

export const listAiChats = (q = "") => client.get("/api/agent/chats", { params: q ? { q } : {} });
export const getAiChat = (id) => client.get(`/api/agent/chats/${encodeURIComponent(id)}`);
export const saveAiChat = (id, data) => client.put(`/api/agent/chats/${encodeURIComponent(id)}`, data);
export const patchAiChat = (id, data) => client.patch(`/api/agent/chats/${encodeURIComponent(id)}`, data);
export const deleteAiChat = (id) => client.delete(`/api/agent/chats/${encodeURIComponent(id)}`);

export const listAiMemory = () => client.get("/api/agent/memory");
export const addAiMemory = (text) => client.post("/api/agent/memory", { text });
export const updateAiMemory = (id, text) => client.put(`/api/agent/memory/${encodeURIComponent(id)}`, { text });
export const deleteAiMemory = (id) => client.delete(`/api/agent/memory/${encodeURIComponent(id)}`);
export const clearAiMemory = () => client.delete("/api/agent/memory");

// the model chip's choice, shared by the full view and the small widget (this browser)
const KEY_PREF = "qf_ai_chat_key";
// the AI chat's model menu: the last choice of this person in this browser ({key_id, model})
const MODEL_PREF = "qf_ai_model_pref:";
export function readModelPref(userId) {
  try { return JSON.parse(localStorage.getItem(MODEL_PREF + (userId || "")) || "null"); } catch { return null; }
}
export function writeModelPref(userId, value) {
  try { localStorage.setItem(MODEL_PREF + (userId || ""), JSON.stringify(value)); } catch { /* storage blocked */ }
}

export function readKeyPref() {
  try { return localStorage.getItem(KEY_PREF) || ""; } catch { return ""; }
}
export function writeKeyPref(id) {
  try { if (id) localStorage.setItem(KEY_PREF, id); else localStorage.removeItem(KEY_PREF); } catch { /* storage blocked */ }
}
