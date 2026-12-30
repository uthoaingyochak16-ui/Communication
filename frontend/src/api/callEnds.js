// "The call is over" must reach the server, or the call has no minutes and no price. It is kept in this browser first and
// removed only when the server took it: a closed tab or a lost network sends it later (the server ignores a second one).
import { API_BASE } from "./guest.js";

const KEY = "qf_call_ends";
const sending = new Set();
const me = () => { try { return JSON.parse(sessionStorage.getItem("qf_current_user") || "null")?.id || ""; } catch { return ""; } };
const read = () => { try { return JSON.parse(localStorage.getItem(KEY) || "[]"); } catch { return []; } };
const write = (list) => { try { localStorage.setItem(KEY, JSON.stringify(list.slice(-50))); } catch { /* storage blocked: sent once */ } };

async function send({ id, at, by: _by, ...result }) {
  if (sending.has(id)) return;
  sending.add(id);
  try {
    const late = Math.min(30 * 86400, Math.max(0, Math.round((Date.now() - at) / 1000)));
    // keepalive: goes out even while the page is closing (axios requests are cut off then)
    const { ok, status } = await fetch(`${API_BASE}/api/call-logs/records/${id}/finish`, {
      method: "POST", keepalive: true, body: JSON.stringify({ ...result, late_seconds: late }),
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${sessionStorage.getItem("qf_admin_token") || ""}` },
    });
    // signed out, too many requests or a server problem: tried again; any other refusal is final
    if (ok || (status < 500 && status !== 401 && status !== 429)) write(read().filter((e) => e.id !== id));
  } catch { /* no network: tried again */ } finally { sending.delete(id); }
}

export function finishCallRecord(id, { answered, seconds, cause }) {
  const entry = { id, answered, seconds, cause: String(cause || "").slice(0, 255), at: Date.now(), by: me() };
  write([...read().filter((e) => e.id !== id), entry]);
  return send(entry);
}

// the app reached the server: what is left from before goes now (10 s: another tab may be sending it at this moment)
window.addEventListener("qf:network-available", () => {
  const by = me();
  read().filter((e) => e.by === by && Date.now() - e.at > 10000).forEach(send);
});
