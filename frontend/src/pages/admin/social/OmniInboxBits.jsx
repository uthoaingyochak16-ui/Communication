// Social Inbox + Omni Agent: what the Omni AI knows about a conversation, shown right in this inbox —
// AI analysis under each guest message ("AI কেন?" = the AI's decision steps), the knowledge sources of AI replies,
// AI replies waiting for approval (approve / edit / reject), AI on/off per conversation, an AI panel (priority,
// intent, sentiment, status, summary, memory) and list badges / filters.
// Data comes through this app's backend (/api/omni → Omni Agent). Nothing shows when Omni is not connected.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useCallback, useEffect, useState } from "react";
import useAutoGrow from "../../../hooks/useAutoGrow.js";
import { del, get, patch, post } from "../../../omni/api.js";
import SessionTimeline from "../../../omni/components/SessionTimeline.jsx";
import { Badge, Btn, ErrorLine, INPUT, Modal, errorText } from "../ui.jsx";

const P = "/api/v1/main-app";

export const INTENT_BN = {
  general_inquiry: "সাধারণ প্রশ্ন", product_inquiry: "পণ্য জানতে চান", service_inquiry: "সেবা জানতে চান",
  price_inquiry: "দাম / ফি জানতে চান", purchase_intent: "ভর্তি / কিনতে চান", payment_related: "পেমেন্ট",
  order_related: "অর্ডার", complaint: "অভিযোগ", technical_support: "টেকনিক্যাল সাহায্য", information_request: "তথ্য চান",
  feedback: "মতামত", appreciation: "প্রশংসা", negative_feedback: "অসন্তুষ্টি", spam: "স্প্যাম", advertisement: "বিজ্ঞাপন",
  promotional_message: "প্রচার", abuse_harassment: "গালাগালি", threat: "হুমকি", irrelevant: "অপ্রাসঙ্গিক",
  suspicious_activity: "সন্দেহজনক", human_support_request: "মানুষের সাথে কথা বলতে চান", other: "অন্যান্য",
};
export const SENTIMENT = {
  positive: ["ইতিবাচক", "text-[#067647]"], neutral: ["নিরপেক্ষ", "text-[#667085]"],
  negative: ["নেতিবাচক", "text-[#D92D20]"], mixed: ["মিশ্র", "text-[#0B6E63]"],
};
const PRIORITY = { urgent: ["জরুরি", "red"], high: ["গুরুত্বপূর্ণ", "teal"], normal: ["সাধারণ", "gray"], low: ["কম", "gray"] };
const STATUS = { open: "খোলা", pending: "অপেক্ষমাণ", escalated: "মানুষের কাছে", resolved: "সমাধান হয়েছে", closed: "বন্ধ" };
const intentBn = (i) => INTENT_BN[i] || i;

// is Omni connected? asked once per page load (a failed answer = feature hidden, never an error here)
let readyPromise = null;
function omniReady() {
  if (!readyPromise) readyPromise = get("/me").then((m) => (m.configured ? m : null)).catch(() => null);
  return readyPromise;
}

/** List badges / filters: { [contactId]: { handler, priority, status, last_intent, last_sentiment, pending } } */
export function useOmniInbox(contactIds) {
  const [map, setMap] = useState({});
  const key = contactIds.slice(0, 300).join(",");
  useEffect(() => {
    let stop = false;
    let timer;
    const load = async () => {
      const me = await omniReady();
      if (!me || stop || !key) return;
      try {
        const data = await get(`${P}/contacts-ai`, { ids: key.split(",") });
        if (!stop) setMap(data || {});
      } catch { /* Omni down: keep the last badges */ }
      if (!stop) timer = setTimeout(load, 15000);
    };
    load();
    return () => { stop = true; clearTimeout(timer); };
  }, [key]);
  return map;
}

/** One conversation's Omni data; refreshed when the chat changes and every 10 s. */
export function useOmniContact(contactId, version) {
  const [state, setState] = useState({ data: null, me: null });
  const reload = useCallback(async () => {
    const me = await omniReady();
    if (!me || !contactId) return setState({ data: null, me });
    try {
      const data = await get(`${P}/contacts/${contactId}/ai`);
      setState({ data: data.found ? data : null, me });
    } catch {
      setState((s) => ({ ...s, me }));
    }
  }, [contactId]);
  useEffect(() => { setState({ data: null, me: null }); }, [contactId]);
  useEffect(() => {
    reload();
    const t = setInterval(reload, 10000);
    return () => clearInterval(t);
  }, [reload, version]);
  return { ...state, reload, canAct: ["agent", "senior", "admin", "owner"].includes(state.me?.role),
    isAdmin: ["admin", "owner"].includes(state.me?.role) };
}

// ── list ──────────────────────────────────────────────────────────────

export function OmniListBadges({ info }) {
  if (!info) return null;
  return (
    <>
      {info.is_important && <Badge tone="teal"><i className="ti ti-star mr-0.5" aria-hidden="true" />গুরুত্বপূর্ণ</Badge>}
      {info.pending > 0 && <Badge tone="blue"><i className="ti ti-message-check mr-0.5" aria-hidden="true" />অনুমোদন বাকি{info.pending > 1 ? ` ${info.pending}` : ""}</Badge>}
      {["urgent", "high"].includes(info.priority) && <Badge tone={PRIORITY[info.priority][1]}><i className="ti ti-flame mr-0.5" aria-hidden="true" />{PRIORITY[info.priority][0]}</Badge>}
      {info.handler === "human" && <Badge tone="teal"><i className="ti ti-headset mr-0.5" aria-hidden="true" />স্টাফ দেখছেন</Badge>}
      {info.last_sentiment === "negative" && <Badge tone="red">নেতিবাচক</Badge>}
      {["resolved", "closed", "pending"].includes(info.status) && <Badge tone="gray">{STATUS[info.status]}</Badge>}
    </>
  );
}

/** Extra list filters (Omni + this inbox's own "staff needed" flag and assignment). test(contact, omniInfo, { meId }) */
export const OMNI_FILTERS = [
  { key: "approval", label: "অনুমোদন বাকি", icon: "ti-message-check", title: "Omni AI-এর উত্তর অনুমোদনের অপেক্ষায়",
    test: (c, o) => (o?.pending || 0) > 0 },
  { key: "urgent", label: "জরুরি", icon: "ti-flame", title: "AI যেগুলো জরুরি / গুরুত্বপূর্ণ বলেছে",
    test: (c, o) => ["urgent", "high"].includes(o?.priority) },
  { key: "staff", label: "স্টাফ দরকার", icon: "ti-user-exclamation", title: "যেসব কথোপকথনে মানুষ দরকার বা স্টাফ দেখছেন",
    test: (c, o) => Boolean(c.needs_agent) || o?.handler === "human" },
  { key: "important", label: "গুরুত্বপূর্ণ", icon: "ti-star", title: "তারা দেওয়া কথোপকথন", test: (c, o) => Boolean(o?.is_important) },
  { key: "mine", label: "শুধু আমার", icon: "ti-user-check", title: "যেসব অতিথি আমাকে এসাইন করা",
    test: (c, o, ctx) => Boolean(ctx?.meId) && c.assigned_to === ctx.meId },
];

/** Omni conversation state filter (select). */
export const OMNI_STATES = [
  { value: "", label: "AI অবস্থা: সব" },
  { value: "ai", label: "AI উত্তর দিচ্ছে", test: (o) => o?.handler === "ai" },
  { value: "pending", label: "অপেক্ষমাণ", test: (o) => o?.status === "pending" },
  { value: "escalated", label: "মানুষের কাছে", test: (o) => o?.status === "escalated" },
  { value: "resolved", label: "সমাধান হয়েছে", test: (o) => o?.status === "resolved" },
  { value: "closed", label: "বন্ধ", test: (o) => o?.status === "closed" },
];
const RANK = { urgent: 0, high: 1, normal: 2, low: 3 };
/** "অগ্রাধিকার আগে": stable sort by Omni priority. */
export const byPriority = (list, map) => list.map((c, i) => [c, i])
  .sort((a, b) => (RANK[map[a[0].id]?.priority] ?? 2) - (RANK[map[b[0].id]?.priority] ?? 2) || a[1] - b[1]).map(([c]) => c);

export function OmniListControls({ state, onState, sort, onSort }) {
  const cls = "h-6 rounded-full border border-[#B2DDFF] bg-white px-2 text-[11px] font-semibold text-[#17368F] outline-none focus:border-[#2554C7]";
  return (
    <>
      <select aria-label="AI অবস্থা" value={state} onChange={(e) => onState(e.target.value)} className={cls}>
        {OMNI_STATES.map((x) => <option key={x.value} value={x.value}>{x.label}</option>)}
      </select>
      <select aria-label="সাজানো" value={sort} onChange={(e) => onSort(e.target.value)} className={cls}>
        <option value="recent">নতুন আগে</option>
        <option value="priority">অগ্রাধিকার আগে</option>
      </select>
    </>
  );
}

export function OmniFilterChips({ value, onChange, counts }) {
  return OMNI_FILTERS.map((f) => (
    <button key={f.key} type="button" onClick={() => onChange(value === f.key ? "" : f.key)}
      title={f.title}
      className={`flex-shrink-0 rounded-full px-2.5 py-1 text-[11px] font-semibold transition ${value === f.key ? "bg-gradient-to-r from-[#2554C7] to-[#0E9384] text-white shadow-sm" : "bg-[#EEF4FF] text-[#17368F] hover:bg-[#D1E0FF]"}`}>
      <i className={`ti ${f.icon} mr-1`} aria-hidden="true" />{f.label}{counts?.[f.key] ? ` (${counts[f.key]})` : ""}
    </button>
  ));
}

// ── thread ────────────────────────────────────────────────────────────

/** Under a message: guest → intent · sentiment · "AI কেন?"; AI reply → its knowledge sources. */
export function OmniMessageMeta({ a, mine, onWhy }) {
  if (!a) return null;
  const s = SENTIMENT[a.sentiment];
  return (
    <div className={`mt-0.5 flex max-w-[85%] flex-wrap items-center gap-1 px-1 text-[10px] lg:max-w-[70%] ${mine ? "justify-end" : ""}`}>
      {!mine && a.intent && <span className="font-semibold text-[#17368F]">{intentBn(a.intent)}</span>}
      {!mine && s && <span className={`font-semibold ${s[1]}`}>· {s[0]}</span>}
      {mine && a.citations?.map((c, i) => (
        <span key={i} className="inline-flex items-center gap-0.5 rounded-full bg-[#F2F4F7] px-1.5 py-0.5 text-[#475467]" title="এই তথ্যের উৎস (নলেজ বেস)">
          <i className="ti ti-file-text" aria-hidden="true" />{c.title}{c.page ? ` পৃ.${c.page}` : ""}
        </span>
      ))}
      {a.session_id && (
        <button type="button" onClick={() => onWhy(a.session_id)} title="AI কী বুঝেছে, কী খুঁজেছে, কেন এই সিদ্ধান্ত"
          className="inline-flex items-center gap-0.5 font-bold text-[#2554C7] hover:underline">
          <i className="ti ti-sparkles" aria-hidden="true" />AI কেন?
        </button>
      )}
    </div>
  );
}

/** Omni AI replies waiting for approval: approve, edit then send, or reject. */
export function OmniApprovals({ data, canAct, onDone }) {
  const [edit, setEdit] = useState(null); // { id, text }
  const editRef = useAutoGrow(edit?.text || "", 160);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const pending = data?.pending || [];
  if (!pending.length) return null;
  const act = async (id, body) => {
    setBusy(id + body.action); setError("");
    try {
      await post(`/api/v1/approvals/${id}`, body);
      setEdit(null);
      onDone();
    } catch (err) { setError(errorText(err)); }
    setBusy("");
  };
  return (
    <div className="space-y-2 border-t border-[#B2DDFF] bg-[#F5FAFF] px-3 py-2.5">
      {pending.map((p) => (
        <div key={p.id} className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-1.5 text-[11px] font-bold text-[#17368F]">
            <i className="ti ti-sparkles" aria-hidden="true" />Omni AI-এর উত্তর অনুমোদনের অপেক্ষায়
            {p.reason && <span className="font-medium text-[#475467]">· {p.reason}</span>}
          </div>
          {edit?.id === p.id ? (
            <textarea ref={editRef} autoFocus rows={1} maxLength={4000} className={`${INPUT} max-h-40 min-h-10 resize-none`} value={edit.text}
              onChange={(e) => setEdit({ id: p.id, text: e.target.value })} aria-label="উত্তর সম্পাদনা" />
          ) : (
            <p className="whitespace-pre-wrap rounded-lg border border-dashed border-[#84ADFF] bg-white px-3 py-2 text-sm text-[#101828] [overflow-wrap:anywhere]">{p.text}</p>
          )}
          {p.citations?.length > 0 && (
            <div className="flex flex-wrap gap-1 text-[10px]">
              {p.citations.map((c, i) => <span key={i} className="rounded-full bg-white px-1.5 py-0.5 text-[#475467]"><i className="ti ti-file-text mr-0.5" aria-hidden="true" />{c.title}</span>)}
            </div>
          )}
          {canAct ? (
            <div className="flex flex-wrap justify-end gap-1.5">
              {edit?.id === p.id ? (
                <>
                  <Btn variant="outline" onClick={() => setEdit(null)}>বাতিল</Btn>
                  <Btn disabled={!edit.text.trim() || Boolean(busy)} onClick={() => act(p.id, { action: "approve", text: edit.text.trim() })}>
                    <i className="ti ti-send" aria-hidden="true" />{busy === p.id + "approve" ? "পাঠানো হচ্ছে…" : "এডিট করে পাঠান"}
                  </Btn>
                </>
              ) : (
                <>
                  <Btn variant="danger" disabled={Boolean(busy)} onClick={() => act(p.id, { action: "reject" })}>
                    <i className="ti ti-x" aria-hidden="true" />{busy === p.id + "reject" ? "…" : "বাতিল করুন"}
                  </Btn>
                  <Btn variant="outline" disabled={Boolean(busy)} onClick={() => setEdit({ id: p.id, text: p.text || "" })}>
                    <i className="ti ti-pencil" aria-hidden="true" />এডিট
                  </Btn>
                  <Btn variant="teal" disabled={Boolean(busy)} onClick={() => act(p.id, { action: "approve" })}>
                    <i className="ti ti-check" aria-hidden="true" />{busy === p.id + "approve" ? "পাঠানো হচ্ছে…" : "অনুমোদন দিন ও পাঠান"}
                  </Btn>
                </>
              )}
            </div>
          ) : (
            <p className="text-right text-[10px] text-[#475467]">অনুমোদন দিতে "রিপ্লাই" অনুমতি লাগবে।</p>
          )}
        </div>
      ))}
      <ErrorLine>{error}</ErrorLine>
    </div>
  );
}

/** Header: Omni AI on / off for this conversation, and the AI panel button. */
export function OmniHeaderButtons({ data, canAct, onChanged, onPanel }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  if (!data) return null;
  const conv = data.conversation;
  const ai = conv.handler === "ai";
  const toggle = async () => {
    setBusy(true); setError("");
    try {
      await post(`/api/v1/conversations/${conv.id}/handler`, { handler: ai ? "human" : "ai", reason: ai ? "ইনবক্স থেকে স্টাফ নিলেন" : "ইনবক্স থেকে AI-কে ফেরত" });
      onChanged();
    } catch (err) { setError(errorText(err)); }
    setBusy(false);
  };
  const star = async () => {
    setError("");
    try { await patch(`/api/v1/conversations/${conv.id}`, { is_important: !conv.is_important }); onChanged(); } catch (err) { setError(errorText(err)); }
  };
  return (
    <>
      {canAct && (
        <button type="button" onClick={star} aria-label={conv.is_important ? "গুরুত্বপূর্ণ থেকে সরান" : "গুরুত্বপূর্ণ"}
          title={conv.is_important ? "গুরুত্বপূর্ণ থেকে সরান" : "গুরুত্বপূর্ণ হিসেবে তারা দিন"}
          className={`flex h-9 w-9 items-center justify-center rounded-lg border transition ${conv.is_important ? "border-[#99F6E0] bg-[#E6F7F5] text-[#0B6E63]" : "border-[#D0D5DD] text-[#667085] hover:bg-[#F9FAFB]"}`}>
          <i className={`ti ti-star`} aria-hidden="true" />
        </button>
      )}
      {canAct && (
        <button type="button" onClick={toggle} disabled={busy} title={error || (ai ? "Omni AI এই কথোপকথনে উত্তর দিচ্ছে — বন্ধ করলে স্টাফ উত্তর দেবেন" : "এখন স্টাফ দেখছেন — চালু করলে Omni AI আবার উত্তর দেবে")}
          className={`inline-flex h-9 items-center gap-1.5 rounded-lg border px-2 text-xs font-bold transition sm:px-3 ${ai ? "border-[#B2DDFF] bg-[#EEF4FF] text-[#17368F] hover:bg-[#D1E0FF]" : "border-[#99F6E0] bg-[#F0FDF9] text-[#107569] hover:bg-[#CCFBEF]"} ${error ? "ring-1 ring-[#D92D20]" : ""}`}>
          <i className={`ti ${busy ? "ti-loader-2 animate-spin" : ai ? "ti-sparkles" : "ti-headset"}`} aria-hidden="true" />
          <span className="hidden sm:inline">{ai ? "AI চালু" : "স্টাফ দেখছেন"}</span>
        </button>
      )}
      <button type="button" onClick={onPanel} title="Omni AI: অগ্রাধিকার, উদ্দেশ্য, অনুভূতি, সারসংক্ষেপ, মেমরি" aria-label="AI প্যানেল"
        className="flex h-9 w-9 items-center justify-center rounded-lg border border-[#B2DDFF] text-[#2554C7] hover:bg-[#EEF4FF]">
        <i className="ti ti-brain" aria-hidden="true" />
      </button>
    </>
  );
}

/** AI panel: what Omni knows about this guest / conversation. */
export function OmniPanel({ data, canAct, isAdmin, onClose, onWhy, onChanged }) {
  const [error, setError] = useState("");
  const [purge, setPurge] = useState(false);
  const [busy, setBusy] = useState(false);
  const doPurge = async () => {
    setBusy(true); setError("");
    try { await del(`/api/v1/customers/${data.customer_id}`); onChanged(); onClose(); } catch (err) { setError(errorText(err)); }
    setBusy(false);
  };
  const conv = data.conversation;
  const s = SENTIMENT[conv.last_sentiment];
  const setStatus = async (status) => {
    setError("");
    try { await post(`/api/v1/conversations/${conv.id}/status`, { status }); onChanged(); } catch (err) { setError(errorText(err)); }
  };
  const Row = ({ label, children }) => (
    <div className="flex items-center justify-between gap-3 border-b border-[#F2F4F7] py-2 text-xs"><span className="text-[#667085]">{label}</span><span className="text-right font-semibold text-[#101828]">{children}</span></div>
  );
  return (
    <Modal title="Omni AI — এই কথোপকথন" onClose={onClose} width="max-w-md">
      <div className="space-y-4">
        <div>
          <Row label="উত্তর দিচ্ছে">{conv.handler === "ai" ? <Badge tone="pink">Omni AI</Badge> : <Badge tone="teal">স্টাফ</Badge>}</Row>
          <Row label="অগ্রাধিকার"><Badge tone={(PRIORITY[conv.priority] || PRIORITY.normal)[1]}>{(PRIORITY[conv.priority] || [conv.priority])[0]}</Badge></Row>
          <Row label="অতিথি কী চান">{conv.last_intent ? intentBn(conv.last_intent) : "—"}</Row>
          <Row label="অনুভূতি">{s ? <span className={s[1]}>{s[0]}</span> : "—"}</Row>
          <Row label="অবস্থা">
            {canAct ? (
              <select value={conv.status} onChange={(e) => setStatus(e.target.value)}
                className="rounded-lg border border-[#D0D5DD] bg-white px-2 py-1 text-xs font-semibold outline-none focus:border-[#2554C7]">
                {Object.entries(STATUS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            ) : (STATUS[conv.status] || conv.status)}
          </Row>
        </div>
        {conv.summary && (
          <div>
            <div className="mb-1 text-[11px] font-black text-[#475467]">সারসংক্ষেপ</div>
            <p className="rounded-lg bg-[#F9FAFB] p-2.5 text-xs leading-relaxed text-[#344054]">{conv.summary}</p>
          </div>
        )}
        <div>
          <div className="mb-1 text-[11px] font-black text-[#475467]">AI-এর মনে রাখা তথ্য ({data.memories?.length || 0})</div>
          {data.memories?.length ? (
            <ul className="space-y-1">
              {data.memories.map((m, i) => <li key={i} className="flex gap-1.5 text-xs text-[#344054]"><i className="ti ti-point mt-0.5 text-[12px] text-[#0E9384]" aria-hidden="true" />{m.content}</li>)}
            </ul>
          ) : <p className="text-xs text-[#98A2B3]">এখনো কিছু মনে রাখেনি।</p>}
        </div>
        {data.rejected?.length > 0 && (
          <div>
            <div className="mb-1 text-[11px] font-black text-[#475467]">বাতিল করা AI উত্তর ({data.rejected.length}) — অতিথি পাননি</div>
            <ul className="space-y-1">
              {data.rejected.map((r) => (
                <li key={r.id} className="rounded-lg bg-[#F9FAFB] px-2.5 py-1.5 text-xs text-[#667085] line-through decoration-[#D0D5DD]">{r.text}</li>
              ))}
            </ul>
          </div>
        )}
        {data.last_session_id && (
          <Btn variant="outline" className="w-full" onClick={() => onWhy(data.last_session_id)}>
            <i className="ti ti-sparkles" aria-hidden="true" />শেষ মেসেজে AI কী করেছে
          </Btn>
        )}
        {isAdmin && data.customer_id && (
          <div className="border-t border-[#F2F4F7] pt-3">
            {!purge ? (
              <Btn variant="danger" className="w-full" onClick={() => setPurge(true)}>
                <i className="ti ti-trash" aria-hidden="true" />অতিথির AI ডেটা মুছুন
              </Btn>
            ) : (
              <div className="space-y-2 rounded-lg border border-[#FDA29B] bg-[#FEF3F2] p-3 text-xs text-[#B42318]">
                <p>Omni-তে এই অতিথির সব কথোপকথন, AI বিশ্লেষণ ও মনে রাখা তথ্য স্থায়ীভাবে মুছে যাবে (তথ্য মুছে ফেলার অনুরোধের জন্য)। এই ইনবক্সের চ্যাট থাকবে।</p>
                <div className="flex justify-end gap-2">
                  <Btn variant="outline" onClick={() => setPurge(false)}>না</Btn>
                  <Btn variant="danger" disabled={busy} onClick={doPurge}>{busy ? "মোছা হচ্ছে…" : "হ্যাঁ, মুছুন"}</Btn>
                </div>
              </div>
            )}
          </div>
        )}
        <ErrorLine>{error}</ErrorLine>
      </div>
    </Modal>
  );
}

const timelineClient = new QueryClient({ defaultOptions: { queries: { retry: 1, staleTime: 30000 } } });

/** "AI কেন?": the AI's decision steps for one message. */
export function OmniWhy({ sessionId, onClose }) {
  return (
    <Modal title="AI কেন এই সিদ্ধান্ত নিল" onClose={onClose} width="max-w-xl">
      <div className="text-ink">
        <QueryClientProvider client={timelineClient}>
          <SessionTimeline sessionId={sessionId} />
        </QueryClientProvider>
      </div>
    </Modal>
  );
}

// ── AI অনুমোদন tab: every Omni AI reply waiting for approval, in one place ──

/** { count, ready }: AI replies waiting for approval; ready = Omni Agent is connected. */
export function useOmniApprovalCount() {
  const [n, setN] = useState(0);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    let stop = false;
    let timer;
    const load = async () => {
      if (!(await omniReady()) || stop) return;
      setReady(true);
      try { const rows = await get(`${P}/approvals`); if (!stop) setN(rows.length); } catch { /* keep */ }
      if (!stop) timer = setTimeout(load, 20000);
    };
    load();
    return () => { stop = true; clearTimeout(timer); };
  }, []);
  return { count: n, ready };
}

function QueueCard({ it, canAct, onDone, onWhy, onOpenChat }) {
  const [text, setText] = useState(it.content_text || "");
  const textRef = useAutoGrow(text, 160);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const edited = text.trim() !== (it.content_text || "").trim();
  const act = async (action) => {
    setBusy(action); setError("");
    try {
      await post(`/api/v1/approvals/${it.id}`, action === "approve" && edited ? { action, text: text.trim() } : { action });
      onDone();
    } catch (err) { setError(errorText(err)); setBusy(""); }
  };
  const ch = { messenger: "Messenger", instagram_dm: "Instagram", whatsapp: "WhatsApp" }[it.channel] || it.channel;
  return (
    <div className="overflow-hidden rounded-xl border border-[#E4E7EC] bg-white">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#F2F4F7] px-4 py-2.5">
        <div className="min-w-0">
          <div className="truncate text-sm font-black text-[#101828]">{it.customer || "অতিথি"}</div>
          <div className="text-[11px] text-[#667085]">{ch}</div>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {["urgent", "high"].includes(it.priority) && <Badge tone={PRIORITY[it.priority][1]}><i className="ti ti-flame mr-0.5" aria-hidden="true" />{PRIORITY[it.priority][0]}</Badge>}
          <Badge tone="blue"><i className="ti ti-clock mr-0.5" aria-hidden="true" />অনুমোদনের অপেক্ষায়</Badge>
          <Btn variant="ghost" onClick={() => onOpenChat(it.contact_id)}><i className="ti ti-message-circle" aria-hidden="true" />চ্যাট খুলুন</Btn>
        </div>
      </div>
      {it.approval_reason && (
        <div className="border-b border-[#B2DDFF] bg-[#F5FAFF] px-4 py-1.5 text-xs text-[#17368F]"><b>কেন অনুমোদন: </b>{it.approval_reason}</div>
      )}
      <div className="grid gap-3 p-4 lg:grid-cols-2">
        <div>
          <div className="mb-1 text-[11px] font-black text-[#475467]">অতিথির মেসেজ</div>
          <p className="whitespace-pre-wrap rounded-2xl rounded-bl-md border border-[#E4E7EC] bg-[#F9FAFB] px-3.5 py-2.5 text-sm text-[#101828] [overflow-wrap:anywhere]">{it.customer_message || "—"}</p>
        </div>
        <div>
          <div className="mb-1 flex items-center justify-between text-[11px] font-black text-[#475467]">
            <span>Omni AI-এর উত্তর {canAct && <span className="font-normal text-[#98A2B3]">(দরকার হলে এখানেই বদলান)</span>}</span>
            {edited && <Badge tone="blue">এডিট করা</Badge>}
          </div>
          <textarea ref={textRef} rows={1} maxLength={4000} disabled={!canAct} className={`${INPUT} max-h-40 min-h-10 resize-none`} value={text} onChange={(e) => setText(e.target.value)} aria-label="AI-এর উত্তর" />
          {it.citations?.length > 0 && (
            <div className="mt-1 flex flex-wrap gap-1 text-[10px]">
              {it.citations.map((c, i) => <span key={i} className="rounded-full bg-[#F2F4F7] px-1.5 py-0.5 text-[#475467]"><i className="ti ti-file-text mr-0.5" aria-hidden="true" />{c.title}</span>)}
            </div>
          )}
        </div>
      </div>
      <ErrorLine>{error}</ErrorLine>
      <div className="flex flex-wrap items-center justify-end gap-2 border-t border-[#F2F4F7] bg-[#F9FAFB] px-4 py-2.5">
        {it.session_id && <Btn variant="ghost" onClick={() => onWhy(it.session_id)}><i className="ti ti-sparkles" aria-hidden="true" />AI কেন এটা লিখল?</Btn>}
        {canAct && (
          <>
            <Btn variant="danger" disabled={Boolean(busy)} onClick={() => act("reject")}><i className="ti ti-x" aria-hidden="true" />{busy === "reject" ? "…" : "বাতিল করুন"}</Btn>
            <Btn variant="teal" disabled={Boolean(busy) || !text.trim()} onClick={() => act("approve")}>
              <i className="ti ti-send" aria-hidden="true" />{busy === "approve" ? "পাঠানো হচ্ছে…" : edited ? "এডিট করে পাঠান" : "অনুমোদন দিন ও পাঠান"}
            </Btn>
          </>
        )}
      </div>
    </div>
  );
}

export function OmniApprovalQueue({ onOpenChat }) {
  const [rows, setRows] = useState(null);
  const [me, setMe] = useState(undefined);
  const [error, setError] = useState("");
  const [why, setWhy] = useState(null);
  const load = useCallback(async () => {
    const m = await omniReady();
    setMe(m);
    if (!m) return;
    try { setRows(await get(`${P}/approvals`)); setError(""); } catch (err) { setError(errorText(err)); }
  }, []);
  useEffect(() => {
    load();
    const t = setInterval(load, 15000);
    return () => clearInterval(t);
  }, [load]);
  if (me === undefined) return <div className="p-6 text-sm text-[#667085]">লোড হচ্ছে…</div>;
  if (me === null) return <div className="rounded-xl border border-dashed border-[#D0D5DD] bg-white px-4 py-10 text-center text-sm text-[#667085]">Omni Agent সংযুক্ত নয় — AI এজেন্ট → Omni এজেন্ট → Omni সংযোগ।</div>;
  const canAct = ["agent", "senior", "admin", "owner"].includes(me.role);
  return (
    <div className="space-y-3">
      <ErrorLine>{error}</ErrorLine>
      {rows && rows.length === 0 && (
        <div className="rounded-xl border border-dashed border-[#D0D5DD] bg-white px-4 py-10 text-center text-sm text-[#667085]">
          <i className="ti ti-circle-check mb-1 block text-2xl text-[#12B76A]" aria-hidden="true" />কোনো উত্তর অনুমোদনের অপেক্ষায় নেই।
        </div>
      )}
      {rows?.map((it) => <QueueCard key={it.id} it={it} canAct={canAct} onDone={load} onWhy={setWhy} onOpenChat={onOpenChat} />)}
      {why && <OmniWhy sessionId={why} onClose={() => setWhy(null)} />}
    </div>
  );
}
