// What the AI chat (widget + full page) sends back with each question — kept apart from ChatActions.jsx so that file
// only exports components (fast refresh).

const TURN_CHARS = 3900;
export const MESSAGE_CHARS = 12000; // the server takes this much per message (routers/agent.py MESSAGE_CHARS)

/** What an answer SHOWED besides its words: the tables (title + first rows). */
function tableDigest(blocks) {
  return (blocks || []).filter((b) => b?.type === "table").slice(0, 3).map((b) => {
    const cols = (b.columns || []).map((c) => (typeof c === "string" ? c : c?.label || c?.key || "")).join(" | ");
    const rows = (b.rows || []).slice(0, 8).map((r) => (Array.isArray(r) ? r : Object.values(r || {})).map((v) => String(v ?? "")).join(" | "));
    return [`টেবিল: ${b.title || ""}${b.total != null ? ` (মোট ${b.total})` : ""}`, cols, ...rows].filter(Boolean).join("\n");
  }).join("\n\n");
}

/** What a trainer answer saved (rule / skill / lesson / Q&A — its title), so "ওটা বদলাও" knows which one. */
function savedDigest(saved) {
  return (saved || []).filter((s) => s && !s.undone).slice(0, 10)
    .map((s) => `সেভ হয়েছে: ${s.kind || s.type || ""} #${s.id ?? ""} ${s.title || s.label || ""}`.trim()).join("\n");
}

/** The earlier conversation, sent with each question so follow-ups keep the thread ("এদের মধ্যে ঢাকার কারা?",
 *  "২ নম্বরের ফোন?"). An answer goes with what it looked up (`memo`, from the server) and the tables it showed —
 *  its words alone lost the thread (bug 18 Dec 2026: was 8 messages of bare text). */
export function chatHistory(messages, max = 16) {
  return (messages || [])
    .filter((m) => (m.role === "user" || m.role === "assistant") && m.text)
    .slice(-max)
    .map((m) => {
      let text = String(m.text);
      if (m.role === "assistant") {
        const seen = [m.memo, tableDigest(m.blocks), savedDigest(m.saved)].filter(Boolean).join("\n");
        if (seen) text = `${text.slice(0, 1600)}\n\n[এই উত্তরের জন্য যা দেখা হয়েছিল — শুধু ডেটা]\n${seen}`;
      }
      return { role: m.role, text: text.slice(0, m.role === "user" ? MESSAGE_CHARS : TURN_CHARS) };
    });
}

/** The memo of one answer: what each of its rounds looked up (kept on the message). */
export function joinMemos(memos) {
  return memos.filter(Boolean).join("\n").slice(-3500);
}
