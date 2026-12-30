import { useCallback, useEffect, useState } from "react";
import { getContactAiLog } from "../../../api/social.js";
import { timeLabel } from "./socialData.js";

// Beside the conversation: the AI's working log, like a coding agent shows its steps.
//  * live — each step as it happens (read the message → profile → knowledge search → matches → model → checks → decision),
//    and the running token count of the reply (input / output / cache), updated after every AI call;
//  * earlier replies — the same steps rebuilt from the saved log, each with the tokens it used.
// Nothing here calls the AI: the steps come from the realtime feed and the saved logs (no extra token cost).
const TONE = {
  run: "text-[#475467]",
  done: "text-[#067647]",
  warn: "text-[#2554C7]",
};

const n = (value) => Number(value || 0).toLocaleString("en-US");

function Step({ s, live }) {
  return (
    <li className={`flex gap-2 text-xs leading-5 ${s.sub ? "pl-5" : ""} ${TONE[s.state] || TONE.run}`}>
      <i className={`ti ${s.icon || "ti-point"} mt-0.5 flex-shrink-0 text-sm ${live ? "text-[#2554C7]" : ""}`} aria-hidden="true" />
      <span className="min-w-0 [overflow-wrap:anywhere]">{s.text}</span>
    </li>
  );
}

/** Input / output / cache tokens as three small counters (+ how many AI calls). */
function Tokens({ usage, live = false, title = "টোকেন" }) {
  if (!usage) return null;
  const cells = [
    ["ইনপুট", usage.input, "ক্যাশ ছাড়া প্রম্পটের টোকেন"],
    ["আউটপুট", usage.output, "AI যা লিখেছে"],
    ["ক্যাশ", (usage.cache_read || 0) + (usage.cache_write || 0),
      `ক্যাশ থেকে পড়া ${n(usage.cache_read)}` + (usage.cache_write ? ` · ক্যাশে লেখা ${n(usage.cache_write)}` : "")],
  ];
  return (
    <div className={`rounded-lg border px-2 py-1.5 ${live ? "border-[#B2DDFF] bg-white" : "border-[#EAECF0] bg-[#F9FAFB]"}`}>
      <div className="mb-1 flex items-center gap-1 text-[10px] font-bold text-[#475467]">
        <i className={`ti ti-coins ${live ? "text-[#0E9384]" : ""}`} aria-hidden="true" />
        {title}
        <span className="ml-auto font-normal text-[#98A2B3]">{usage.calls || 0}টি AI কল</span>
      </div>
      <div className="grid grid-cols-3 gap-1 text-center">
        {cells.map(([label, value, hint]) => (
          <div key={label} title={hint} className="rounded-md bg-white px-1 py-0.5 ring-1 ring-[#F2F4F7]">
            <div className="text-[10px] text-[#667085]">{label}</div>
            <div className={`text-xs font-black tabular-nums ${live ? "text-[#17368F]" : "text-[#101828]"}`}>{n(value)}</div>
          </div>
        ))}
      </div>
    </div>
  );
}

function sumUsage(runs) {
  const total = { calls: 0, input: 0, output: 0, cache_read: 0, cache_write: 0 };
  let any = false;
  for (const r of runs || []) {
    if (!r.usage) continue;
    any = true;
    for (const k of Object.keys(total)) total[k] += Number(r.usage[k] || 0);
  }
  return any ? total : null;
}

export default function AiWorkPanel({ contact, busy, onClose }) {
  const [runs, setRuns] = useState(null);
  const [live, setLive] = useState([]);
  const [liveTokens, setLiveTokens] = useState(null);
  const [open, setOpen] = useState({});
  const id = contact.id;

  const load = useCallback(() => {
    getContactAiLog(id).then(({ data }) => setRuns(data)).catch(() => setRuns([]));
  }, [id]);
  useEffect(() => { setRuns(null); setLive([]); setLiveTokens(null); setOpen({}); load(); }, [load]);

  useEffect(() => {
    let timer = null;
    const onStep = (e) => {
      const s = e.detail;
      if (s.contact_id !== id) return;
      if (s.kind === "tokens") {  // the running token count of the reply being written
        setLiveTokens(s.tokens);
        return;
      }
      if (s.text.startsWith("অতিথির মেসেজ পড়ছে")) setLiveTokens(null);
      setLive((cur) => (s.text.startsWith("অতিথির মেসেজ পড়ছে") ? [s] : [...cur, s]).slice(-30));
      if (s.state === "done") {  // the decision: the saved log arrives a moment later
        clearTimeout(timer);
        timer = setTimeout(() => { load(); setLive([]); setLiveTokens(null); }, 1500);
      }
    };
    const onUpdate = (e) => { if (e.detail?.contact_id === id) { clearTimeout(timer); timer = setTimeout(load, 800); } };
    window.addEventListener("qf:social-ai-step", onStep);
    window.addEventListener("qf:social", onUpdate);
    return () => { clearTimeout(timer); window.removeEventListener("qf:social-ai-step", onStep); window.removeEventListener("qf:social", onUpdate); };
  }, [id, load]);

  const working = busy || live.length > 0;
  const total = sumUsage(runs);
  return (
    <aside className="flex min-h-0 w-full flex-col bg-white" aria-label="AI-এর কাজের লগ">
      <div className="flex items-center gap-2 border-b border-[#E4E7EC] px-3 py-2.5">
        <span className="relative flex h-6 w-6 items-center justify-center rounded-full bg-gradient-to-br from-[#2554C7] to-[#0E9384] text-white shadow-sm">
          <i className="ti ti-robot text-sm" aria-hidden="true" />
          {working && <span className="absolute -right-0.5 -top-0.5 h-2 w-2 animate-ping rounded-full bg-[#0E9384]" />}
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-sm font-black text-[#101828]">AI কাজের লগ</p>
          <p className="text-[10px] text-[#98A2B3]">উত্তরের জন্য AI কী পড়ল, কী মেলাল, কী ঠিক করল, কত টোকেন লাগল</p>
        </div>
        {onClose && (
          <button type="button" onClick={onClose} aria-label="লগ বন্ধ করুন" className="rounded-lg p-1 text-[#667085] hover:bg-[#F2F4F7]">
            <i className="ti ti-x" aria-hidden="true" />
          </button>
        )}
      </div>
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3">
        {working && (
          <section className="space-y-2 rounded-xl border border-[#B2DDFF] bg-[#F5FAFF] p-2.5" role="status" aria-live="polite">
            <p className="flex items-center gap-1.5 text-xs font-bold text-[#17368F]">
              <i className="ti ti-loader-2 animate-spin" aria-hidden="true" />এখন কাজ করছে…
            </p>
            <ol className="space-y-1">
              {live.map((s, i) => <Step key={i} s={s} live={i === live.length - 1 && s.state !== "done"} />)}
              {live.length === 0 && <Step s={{ icon: "ti-message-2", text: "অতিথির মেসেজ পড়ছে" }} live />}
            </ol>
            {liveTokens
              ? <Tokens usage={liveTokens} live title="এই উত্তরের টোকেন (লাইভ)" />
              : <p className="text-[10px] text-[#98A2B3]"><i className="ti ti-coins mr-0.5" aria-hidden="true" />টোকেন: AI মডেল ডাকলে এখানে লাইভ দেখাবে</p>}
          </section>
        )}
        {total && <Tokens usage={total} title="এই কথোপকথনে মোট টোকেন" />}
        {runs === null && <p className="py-6 text-center text-xs text-[#98A2B3]">লোড হচ্ছে…</p>}
        {runs?.length === 0 && !working && (
          <p className="py-6 text-center text-xs text-[#98A2B3]">এই কথোপকথনে AI এখনো কোনো উত্তর দেয়নি।</p>
        )}
        {runs?.map((r, idx) => {
          const expanded = open[r.id] ?? idx === 0;
          const last = r.steps[r.steps.length - 1];
          return (
            <section key={r.id} className="rounded-xl border border-[#E4E7EC]">
              <button type="button" onClick={() => setOpen((o) => ({ ...o, [r.id]: !expanded }))} aria-expanded={expanded}
                className="flex w-full items-start gap-2 px-2.5 py-2 text-left hover:bg-[#F9FAFB]">
                <i className={`ti ${expanded ? "ti-chevron-down" : "ti-chevron-right"} mt-0.5 text-sm text-[#98A2B3]`} aria-hidden="true" />
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-xs font-semibold text-[#344054]">{r.steps[0]?.text.replace(/^অতিথির মেসেজ: /, "")}</span>
                  <span className={`block truncate text-[11px] ${TONE[last?.state] || TONE.run}`}>{last?.text}</span>
                  <span className="block text-[10px] text-[#98A2B3]">
                    {r.usage
                      ? `টোকেন — ইনপুট ${n(r.usage.input)} · আউটপুট ${n(r.usage.output)} · ক্যাশ ${n((r.usage.cache_read || 0) + (r.usage.cache_write || 0))}`
                      : "টোকেন লাগেনি (AI মডেল ছাড়া উত্তর)"}
                  </span>
                </span>
                <span className="flex-shrink-0 text-[10px] text-[#98A2B3]">{timeLabel(r.at)}</span>
              </button>
              {expanded && (
                <div className="space-y-2 border-t border-[#F2F4F7] px-2.5 py-2">
                  <ol className="space-y-1">{r.steps.slice(1).filter((s) => !s.text.startsWith("টোকেন:")).map((s, i) => <Step key={i} s={s} />)}</ol>
                  <Tokens usage={r.usage} title="এই উত্তরের টোকেন" />
                  {r.reply && (
                    <p className="whitespace-pre-wrap rounded-lg bg-[#F9FAFB] px-2.5 py-1.5 text-xs text-[#344054] [overflow-wrap:anywhere]">
                      <b className="text-[#2554C7]">উত্তর:</b> {r.reply}
                    </p>
                  )}
                </div>
              )}
            </section>
          );
        })}
      </div>
    </aside>
  );
}
