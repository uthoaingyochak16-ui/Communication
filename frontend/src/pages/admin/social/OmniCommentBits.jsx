// Post comments + Omni Agent moderation, right in this comment list: the AI's category (spam, complaint, threat …),
// alert, reason, confidence / spam / abuse, risk and action, "কেন?" (its decision steps), review (agree, hide,
// show, correct the category — Omni learns from it) and the AI's draft public reply (approve / edit / reject).
// Data comes through this app's backend (/api/omni → Omni Agent). Nothing shows when Omni is not connected.
import { useCallback, useEffect, useState } from "react";
import { get, post } from "../../../omni/api.js";
import { Badge, Btn, ErrorLine, INPUT, errorText } from "../ui.jsx";
import { OmniWhy } from "./OmniInboxBits.jsx";

export const CATEGORY = {
  positive: ["ইতিবাচক", "teal"], neutral: ["সাধারণ", "gray"], genuine_negative_feedback: ["নেতিবাচক মতামত", "amber"],
  complaint: ["অভিযোগ", "amber"], organization_risk: ["সুনামের ঝুঁকি", "red"], spam: ["স্প্যাম", "gray"],
  abuse: ["গালাগালি", "red"], threat: ["হুমকি", "red"],
};
const HIDEABLE = ["spam", "abuse", "threat"]; // a genuine complaint / criticism is never hidden (Omni enforces it too)
const ACTION = {
  keep: "রেখে দেওয়া", reply: "উত্তর", reply_and_review: "উত্তর + রিভিউ", human_review: "মানুষ দেখবে", hide: "লুকানো", alert: "সতর্কতা",
};
const actionBn = (a) => (a || "").split(/[+,]/).map((x) => ACTION[x.trim()] || x.trim()).filter(Boolean).join(" + ") || "—";
const pct = (v) => `${Math.round((Number(v) || 0) * 100)}%`;

export const COMMENT_FILTERS = [
  { key: "review", label: "রিভিউ বাকি", icon: "ti-clipboard-check", test: (e) => e?.review_status === "pending" },
  { key: "draft", label: "AI ড্রাফট", icon: "ti-message-check", test: (e) => e?.reply_status === "awaiting_approval" },
  { key: "complaints", label: "অভিযোগ", icon: "ti-message-report",
    test: (e) => ["complaint", "genuine_negative_feedback", "organization_risk"].includes(e?.category) },
  { key: "threats", label: "হুমকি / সতর্কতা", icon: "ti-alert-octagon", test: (e) => e?.category === "threat" || Boolean(e?.alert) },
  { key: "spam_abuse", label: "স্প্যাম / গালাগালি", icon: "ti-ban", test: (e) => ["spam", "abuse"].includes(e?.category) },
];

let ready = null;
const omniReady = () => (ready ||= get("/me").then((m) => (m.configured ? m : null)).catch(() => null));

/** { map: {commentId: event}, me, reload } — refreshed every 20 s. */
export function useOmniComments(ids) {
  const [map, setMap] = useState({});
  const [me, setMe] = useState(null);
  const key = ids.slice(0, 300).join(",");
  const load = useCallback(async () => {
    const m = await omniReady();
    setMe(m);
    if (!m || !key) return;
    try { setMap(await get("/api/v1/main-app/comments-ai", { ids: key.split(",") })); } catch { /* keep */ }
  }, [key]);
  useEffect(() => {
    load();
    const t = setInterval(load, 20000);
    return () => clearInterval(t);
  }, [load]);
  return { map, me, reload: load, canAct: ["agent", "senior", "admin", "owner"].includes(me?.role) };
}

export function OmniCommentFilterChips({ value, onChange, map, items }) {
  return COMMENT_FILTERS.map((f) => {
    const n = items.filter((c) => f.test(map[c.id])).length;
    return (
      <button key={f.key} type="button" onClick={() => onChange(value === f.key ? "" : f.key)}
        className={`flex-shrink-0 rounded-full px-2.5 py-1 text-[11px] font-semibold transition ${value === f.key ? "bg-[#7A5AF8] text-white" : "bg-[#F4F3FF] text-[#5925DC] hover:bg-[#EBE9FE]"}`}>
        <i className={`ti ${f.icon} mr-1`} aria-hidden="true" />{f.label}{n ? ` (${n})` : ""}
      </button>
    );
  });
}

/** Small badges on the collapsed row. */
export function OmniCommentBadges({ ev }) {
  if (!ev) return null;
  const c = CATEGORY[ev.category];
  return (
    <>
      {ev.alert && <Badge tone="red"><i className="ti ti-alarm mr-0.5" aria-hidden="true" />সতর্কতা</Badge>}
      {c && <Badge tone={c[1]}><i className="ti ti-sparkles mr-0.5" aria-hidden="true" />{c[0]}</Badge>}
      {ev.review_status === "pending" && <Badge tone="amber">রিভিউ বাকি</Badge>}
      {ev.reply_status === "awaiting_approval" && <Badge tone="pink">AI ড্রাফট</Badge>}
    </>
  );
}

function Meter({ label, value, danger }) {
  const v = Math.max(0, Math.min(1, Number(value) || 0));
  const color = danger && v >= 0.7 ? "bg-[#D92D20]" : v >= 0.7 ? "bg-[#2554C7]" : "bg-[#98A2B3]";
  return (
    <div className="min-w-0">
      <div className="flex items-center justify-between gap-1 text-[10px]"><span className="text-[#667085]">{label}</span><b className="text-[#101828]">{pct(v)}</b></div>
      <div className="mt-0.5 h-1.5 overflow-hidden rounded-full bg-[#F2F4F7]"><div className={`h-full rounded-full ${color}`} style={{ width: `${v * 100}%` }} /></div>
    </div>
  );
}

/** The AI's view of one comment + review controls (inside the opened row). */
export function OmniCommentPanel({ ev, canAct, onDone }) {
  const awaiting = ev.reply_status === "awaiting_approval";
  const [draft, setDraft] = useState(awaiting ? ev.reply_text || "" : "");
  const [category, setCategory] = useState("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [why, setWhy] = useState(false);
  const cat = category || ev.category;
  const hidden = ["hidden", "hide_requested"].includes(ev.visibility);
  const edited = awaiting && draft.trim() !== (ev.reply_text || "").trim();
  const review = async (name, decision, reply = "none") => {
    setBusy(name); setError("");
    const body = { decision, corrected_category: category || null, reply };
    if (reply === "approve" && edited) body.reply_text = draft.trim();
    try { await post(`/api/v1/moderation/events/${ev.id}/review`, body); onDone(); } catch (err) { setError(errorText(err)); }
    setBusy("");
  };
  const keepVisibility = hidden ? "hide" : "keep";
  return (
    <div className="space-y-2.5 rounded-xl border border-[#D9D6FE] bg-[#FCFAFF] p-3">
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="text-[11px] font-black text-[#5925DC]"><i className="ti ti-sparkles mr-0.5" aria-hidden="true" />Omni AI মডারেশন</span>
        {CATEGORY[ev.category] && <Badge tone={CATEGORY[ev.category][1]}>{CATEGORY[ev.category][0]}</Badge>}
        {ev.alert && <Badge tone="red">সতর্কতা</Badge>}
        {hidden && <Badge tone="gray">AI লুকিয়েছে</Badge>}
        {ev.review_status === "pending" ? <Badge tone="amber">রিভিউ বাকি</Badge> : <Badge tone="teal">রিভিউ হয়েছে</Badge>}
        {ev.session_id && (
          <button type="button" onClick={() => setWhy(true)} className="ml-auto text-[11px] font-bold text-[#7A5AF8] hover:underline">
            <i className="ti ti-sparkles mr-0.5" aria-hidden="true" />কেন?
          </button>
        )}
      </div>
      <p className="text-xs text-[#344054]">{ev.reason || "AI কোনো কারণ লেখেনি"}</p>
      <div className="grid grid-cols-3 gap-3">
        <Meter label="নিশ্চয়তা" value={ev.confidence} />
        <Meter label="স্প্যাম" value={ev.spam_probability} danger />
        <Meter label="গালাগালি" value={ev.abuse_probability} danger />
      </div>
      <div className="flex flex-wrap gap-x-3 gap-y-0.5 text-[11px] text-[#667085]">
        <span>ঝুঁকি: <b className="text-[#101828]">{{ high: "বেশি", medium: "মাঝারি", low: "কম" }[ev.organization_risk] || "নেই"}</b></span>
        <span>AI যা করেছে: <b className="text-[#101828]">{actionBn(ev.final_action || ev.recommended_action)}</b></span>
      </div>

      {(awaiting || (ev.reply_text && !awaiting)) && (
        <div>
          <div className="mb-1 flex items-center justify-between text-[11px] font-black text-[#475467]">
            <span>{awaiting ? "AI-এর ড্রাফট উত্তর (পাবলিক)" : "AI / মডারেটরের উত্তর"}</span>
            {edited && <Badge tone="blue">এডিট করা</Badge>}
            {!awaiting && <Badge tone="gray">{{ sent: "পাঠানো", pending: "পাঠানো হচ্ছে", failed: "পাঠানো যায়নি", cancelled: "বাতিল" }[ev.reply_status] || ev.reply_status}</Badge>}
          </div>
          {awaiting && canAct ? (
            <textarea rows={2} maxLength={2000} className={`${INPUT} resize-y py-1.5`} value={draft} onChange={(e) => setDraft(e.target.value)} aria-label="AI-এর ড্রাফট উত্তর" />
          ) : (
            <p className="whitespace-pre-wrap rounded-lg border border-dashed border-[#D0D5DD] bg-white px-2.5 py-1.5 text-xs text-[#344054]">{ev.reply_text}</p>
          )}
        </div>
      )}

      {canAct && (
        <div className="flex flex-wrap items-center gap-1.5 border-t border-[#EBE9FE] pt-2">
          <select aria-label="ক্যাটাগরি ঠিক করুন" value={category} onChange={(e) => setCategory(e.target.value)}
            className="h-8 rounded-lg border border-[#D0D5DD] bg-white px-2 text-xs font-semibold text-[#344054] outline-none focus:border-[#7A5AF8]">
            <option value="">ক্যাটাগরি ঠিক আছে</option>
            {Object.entries(CATEGORY).filter(([k]) => k !== ev.category).map(([k, v]) => <option key={k} value={k}>আসলে: {v[0]}</option>)}
          </select>
          <span className="flex-1" />
          {awaiting && (
            <>
              <Btn variant="outline" disabled={Boolean(busy)} onClick={() => review("rejectReply", keepVisibility, "reject")}>
                <i className="ti ti-x" aria-hidden="true" />{busy === "rejectReply" ? "…" : "ড্রাফট বাতিল"}
              </Btn>
              <Btn variant="teal" disabled={Boolean(busy) || !draft.trim()} onClick={() => review("approveReply", keepVisibility, "approve")}>
                <i className="ti ti-send" aria-hidden="true" />{busy === "approveReply" ? "পাঠানো হচ্ছে…" : edited ? "এডিট করে পাঠান" : "উত্তর অনুমোদন"}
              </Btn>
            </>
          )}
          {hidden ? (
            <Btn variant="outline" disabled={Boolean(busy)} onClick={() => review("unhide", "unhide")} title="AI ভুল লুকিয়েছে — আবার দেখান">
              <i className="ti ti-eye" aria-hidden="true" />{busy === "unhide" ? "…" : "আবার দেখান"}
            </Btn>
          ) : HIDEABLE.includes(cat) && (
            <Btn variant="danger" disabled={Boolean(busy)} onClick={() => review("hide", "hide")}>
              <i className="ti ti-eye-off" aria-hidden="true" />{busy === "hide" ? "…" : "লুকান"}
            </Btn>
          )}
          {ev.review_status === "pending" && (
            <Btn disabled={Boolean(busy)} onClick={() => review("agree", keepVisibility)} title="AI-এর সিদ্ধান্ত ঠিক (ক্যাটাগরি বদলালে সেটাও সংরক্ষণ হবে)">
              <i className="ti ti-check" aria-hidden="true" />{busy === "agree" ? "…" : category ? "ক্যাটাগরি ঠিক করে সংরক্ষণ" : "AI ঠিক বলেছে"}
            </Btn>
          )}
        </div>
      )}
      <ErrorLine>{error}</ErrorLine>
      {why && <OmniWhy sessionId={ev.session_id} onClose={() => setWhy(false)} />}
    </div>
  );
}
