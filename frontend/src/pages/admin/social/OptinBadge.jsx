import { useEffect, useRef, useState } from "react";
import { askContactOptin, getContactOptin, getLeadAsk, sendLeadAsk } from "../../../api/social.js";
import { Btn, errorText } from "../ui.jsx";
import { PopCard } from "./leadParts.jsx";

// The guest's news permission beside the chat (Social Inbox): আছে (until …) / চাওয়া হয়েছে / দেননি / বন্ধ / মেয়াদ শেষ.
const LOOK = {
  active: ["ti-bell-check", "অনুমতি আছে", "bg-[#ECFDF3] text-[#067647]"],
  asked: ["ti-bell-question", "অনুমতি চাওয়া হয়েছে", "bg-[#FFFAEB] text-[#B54708]"],
  declined: ["ti-bell-x", "অনুমতি দেননি", "bg-[#F2F4F7] text-[#475467]"],
  stopped: ["ti-bell-off", "খবর বন্ধ করেছেন", "bg-[#F2F4F7] text-[#475467]"],
  expired: ["ti-bell-minus", "অনুমতির মেয়াদ শেষ", "bg-[#FFFAEB] text-[#B54708]"],
};

function useOptin(contactId, refreshKey) {
  const [state, setState] = useState(null);
  useEffect(() => {
    let alive = true;
    if (!contactId) return undefined;
    getContactOptin(contactId).then(({ data }) => alive && setState(data)).catch(() => alive && setState(null));
    return () => { alive = false; };
  }, [contactId, refreshKey]);
  return state;
}

export default function OptinBadge({ contactId, refreshKey }) {
  const state = useOptin(contactId, refreshKey);
  const look = state && LOOK[state.status];
  if (!look) return null;
  // user, 14 Dec 2026: only the date beside the name; the words come on hover
  const date = state.status === "active" && state.expires_at ? new Date(state.expires_at).toLocaleDateString("bn-BD") : "";
  const full = `খবর জানানোর অনুমতি (opt-in): ${look[1]}${date ? ` · ${date} পর্যন্ত` : ""}`;
  return (
    <span className={`inline-flex flex-shrink-0 cursor-help items-center gap-1 rounded-full px-2 py-0.5 text-[10.5px] font-bold ${look[2]}`}
      title={full} aria-label={full}>
      <i className={`ti ${look[0]}`} aria-hidden="true" />{date || look[1]}
    </span>
  );
}

const CONFIRM = {
  active: "এই অতিথির অনুমতি এখনো চালু আছে। তবুও আবার জিজ্ঞেস করবেন?",
  stopped: "এই অতিথি নিজে \"বন্ধ\" লিখে খবর থামিয়েছিলেন। তবুও আবার অনুমতি চাইবেন?",
  declined: "এই অতিথি আগে অনুমতি দেননি। তবুও আবার চাইবেন?",
};


// "অনুমতি চান": a staff member sends the opt-in question with its three buttons now (user's request 12 Dec 2026).
// One request button beside "লিড" (user, 14 Dec 2026): it opens a small menu — "খবর জানানোর অনুমতি চান" and
// "নাম ও নম্বর চান"; each opens a pop-card (never a browser alert) that says what goes and asks to send.
export function GuestAskButton({ contactId, refreshKey, windowOpen = false, onAsked, onError }) {
  const state = useOptin(contactId, refreshKey);
  const [menu, setMenu] = useState(false);
  const [card, setCard] = useState(""); // "" | "optin" | "lead"
  const ref = useRef(null);
  useEffect(() => {
    if (!menu) return undefined;
    const outside = (e) => { if (ref.current && !ref.current.contains(e.target)) setMenu(false); };
    const onKey = (e) => e.key === "Escape" && setMenu(false);
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("pointerdown", outside); document.removeEventListener("keydown", onKey); };
  }, [menu]);
  const closed = "২৪ ঘণ্টার সময়সীমা শেষ — অতিথি নতুন মেসেজ দিলে তবেই চাওয়া যাবে";
  const pick = (kind) => { setMenu(false); setCard(kind); };
  return (
    <div ref={ref} className="relative inline-flex">
      <Btn variant="outline" className="!px-2 sm:!px-3" onClick={() => setMenu((v) => !v)} disabled={!windowOpen}
        aria-label="অতিথির কাছে চান" aria-haspopup="menu" aria-expanded={menu}
        title={windowOpen ? "অতিথির কাছে চান: খবর জানানোর অনুমতি, বা নাম ও মোবাইল নম্বর (লিড)" : closed}>
        <i className="ti ti-hand-finger" aria-hidden="true" /><i className="ti ti-chevron-down -ml-1 text-[10px]" aria-hidden="true" />
      </Btn>
      {menu && (
        <div role="menu" className="absolute right-0 top-full z-40 mt-1 w-64 overflow-hidden rounded-xl border border-[#E4E7EC] bg-white py-1 shadow-xl">
          <button type="button" role="menuitem" onClick={() => pick("optin")}
            className="flex w-full items-start gap-2 px-3 py-2 text-left hover:bg-[#F5F8FF]">
            <i className="ti ti-bell-plus mt-0.5 text-base text-[#2554C7]" aria-hidden="true" />
            <span><span className="block text-sm font-bold text-[#101828]">খবর জানানোর অনুমতি চান</span>
              <span className="block text-[11px] text-[#667085]">২৪ ঘণ্টা পরেও নতুন খবর পাঠানোর জন্য (opt-in)</span></span>
          </button>
          <button type="button" role="menuitem" onClick={() => pick("lead")}
            className="flex w-full items-start gap-2 px-3 py-2 text-left hover:bg-[#F5F8FF]">
            <i className="ti ti-id-badge-2 mt-0.5 text-base text-[#0E9384]" aria-hidden="true" />
            <span><span className="block text-sm font-bold text-[#101828]">নাম ও নম্বর চান (লিড)</span>
              <span className="block text-[11px] text-[#667085]">লিডের জন্য অতিথির পূর্ণ নাম ও মোবাইল নম্বর</span></span>
          </button>
        </div>
      )}
      {card === "optin" && <OptinAskCard contactId={contactId} state={state} onClose={() => setCard("")} onAsked={onAsked} />}
      {card === "lead" && <LeadAskCard contactId={contactId} onClose={() => setCard("")} onAsked={onAsked} onError={onError} />}
    </div>
  );
}

function AskCardBody({ lines, text, onText, initial, tail, max, note }) {
  return (
    <div className="space-y-3 text-sm text-[#344054]">
      {lines.map((l) => <p key={l[0]}><b className="text-[#101828]">{l[0]}</b> {l[1]}</p>)}
      {onText && (
        <div>
          <div className="mb-1 flex items-center justify-between gap-2">
            <label htmlFor="guest-ask-text" className="text-xs font-bold text-[#667085]">অতিথি যা পাবেন (চাইলে বদলান):</label>
            {text !== initial && (
              <button type="button" onClick={() => onText(initial)} className="text-[11px] font-bold text-[#2554C7] hover:underline">আগের লেখা</button>
            )}
          </div>
          <textarea id="guest-ask-text" value={text} maxLength={max} rows={3} onChange={(e) => onText(e.target.value)}
            className="max-h-48 min-h-20 w-full resize-y rounded-xl border border-[#D0D5DD] bg-white px-3 py-2 text-[13px] leading-5 text-[#101828] outline-none focus:border-[#84ADFF] focus:ring-2 focus:ring-[#EEF4FF]" />
          <div className="mt-0.5 flex items-start justify-between gap-2 text-[10.5px] text-[#98A2B3]">
            <span>{tail}</span><span className="flex-none">{text.length}/{max}</span>
          </div>
        </div>
      )}
      {note && <p className="rounded-lg border border-[#FEC84B] bg-[#FFFAEB] px-3 py-2 text-xs text-[#B54708]"><i className="ti ti-alert-triangle mr-1" aria-hidden="true" />{note}</p>}
    </div>
  );
}

function OptinAskCard({ contactId, state, onClose, onAsked }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const initial = state?.ask_text || "";
  const [text, setText] = useState(initial);
  async function send() {
    setBusy(true);
    setError("");
    try { await askContactOptin(contactId, text.trim() === initial.trim() ? "" : text); onAsked?.(); onClose(); }
    catch (err) { setError(errorText(err)); } finally { setBusy(false); }
  }
  return (
    <PopCard title="খবর জানানোর অনুমতি চাওয়া" subtitle="অতিথির কাছে এখনই প্রশ্ন যাবে" icon="ti-bell-plus" onClose={onClose} busy={busy} width="max-w-md"
      footer={(<><Btn variant="outline" onClick={onClose} disabled={busy}>বাতিল</Btn>
        <Btn onClick={send} disabled={busy || !text.trim()}><i className={`ti ${busy ? "ti-loader-2 animate-spin" : "ti-send-2"}`} aria-hidden="true" /> পাঠান</Btn></>)}>
      <AskCardBody lines={ASK_LINES} text={text} onText={setText} initial={initial} max={600}
        tail={'সঙ্গে তিনটি বোতাম নিজে থেকে যাবে: "হ্যাঁ, জানাবেন" / "না" / "কেন?"'} note={(state && CONFIRM[state.status]) || ""} />
      {error && <p className="mt-3 text-xs font-semibold text-[#B42318]">{error}</p>}
    </PopCard>
  );
}

const ASK_LINES = [
  ["এটা কেন:", "Meta-র নিয়মে অতিথির শেষ মেসেজের ২৪ ঘণ্টা পার হলে আর মেসেজ পাঠানো যায় না। অনুমতি দিলে তখনও নতুন কোর্স, প্রোগ্রাম ও গুরুত্বপূর্ণ খবর পাঠানো যায় (জানানোর তালিকা)।"],
  ["কী যাবে:", "অনুমতির প্রশ্ন, সঙ্গে তিনটি বোতাম — \"হ্যাঁ, জানাবেন\" / \"না\" / \"কেন?\"। \"হ্যাঁ\" চাপলে চ্যাটের উপরে তারিখ দেখাবে; \"বন্ধ\" লিখে তিনি যেকোনো সময় থামাতে পারবেন।"],
  ["কখন:", "অতিথি আগ্রহ দেখালেন কিন্তু এখনই ভর্তি / রেজিস্ট্রেশন করছেন না — পরে খবর দেওয়ার জন্য।"],
];

const FIELD_BN = { name: "নাম", phone: "মোবাইল নম্বর", email: "ইমেইল" };

function LeadAskCard({ contactId, onClose, onAsked, onError }) {
  const [info, setInfo] = useState(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    getLeadAsk(contactId).then(({ data }) => { setInfo(data); setText(data.text || ""); }).catch((err) => setError(errorText(err)));
  }, [contactId]);
  async function send() {
    setBusy(true);
    setError("");
    try { await sendLeadAsk(contactId, text.trim() === (info?.text || "").trim() ? "" : text); onAsked?.(); onClose(); }
    catch (err) { setError(errorText(err)); onError?.(""); } finally { setBusy(false); }
  }
  const has = info?.has || [];
  const lines = [
    ["কেন:", "লিডের জন্য অতিথির পূর্ণ নাম ও মোবাইল নম্বর। অতিথির উত্তর থেকে নাম, নম্বর ও জেলা নিজে থেকে প্রোফাইলে বসে — তারপর \"লিড\" বোতামে ফর্ম আগেই ভরা থাকে।"],
    ["কী চাওয়া হবে:", (info?.asks || []).map((f) => FIELD_BN[f]).join(" ও ") || "…"],
  ];
  if (info?.share?.length) {
    lines.push(["এক চাপে পাঠানো:", `Messenger-এ অতিথি নিজের Facebook-এ থাকা ${info.share.map((f) => FIELD_BN[f]).join(" / ")} একটি বোতামে চেপেই পাঠাতে পারবেন (দেবেন কি না তাঁর ইচ্ছা)।`]);
  }
  const note = info?.blocked || (has.length ? `প্রোফাইলে ${has.map((f) => FIELD_BN[f]).join(" ও ")} আগেই আছে — তবুও চাইবেন?` : "");
  return (
    <PopCard title="নাম ও নম্বর চাওয়া (লিড)" subtitle="অতিথির কাছে এখনই প্রশ্ন যাবে" icon="ti-id-badge-2" iconClass="bg-[#0E9384]" onClose={onClose} busy={busy} width="max-w-md"
      footer={(<><Btn variant="outline" onClick={onClose} disabled={busy}>বাতিল</Btn>
        <Btn variant="teal" onClick={send} disabled={busy || !info || Boolean(info.blocked) || !text.trim()}>
          <i className={`ti ${busy ? "ti-loader-2 animate-spin" : "ti-send-2"}`} aria-hidden="true" /> পাঠান</Btn></>)}>
      {!info && !error && <p className="text-sm text-[#667085]">লোড হচ্ছে…</p>}
      {info && <AskCardBody lines={lines} text={text} onText={setText} initial={info.text} max={1000} note={note}
        tail={info.consent ? `শেষে নিজে থেকে যোগ হবে: "${info.consent}" আর এক-চাপের বোতাম` : ""} />}
      {error && <p className="mt-3 text-xs font-semibold text-[#B42318]">{error}</p>}
    </PopCard>
  );
}
