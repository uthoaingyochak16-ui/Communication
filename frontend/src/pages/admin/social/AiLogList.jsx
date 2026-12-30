import { useCallback, useEffect, useState } from "react";
import { listAiLogs, sendAiLogFeedback } from "../../../api/social.js";
import { Badge, Btn, Empty, ErrorLine, errorText } from "../ui.jsx";
import { timeLabel } from "./socialData.js";
import { LearnModal } from "./AiLearnPages.jsx";

const MODE = {
  care: { label: "অভিযোগ / স্বাস্থ্য — যত্নের উত্তর", tone: "amber" },
  directory: { label: "ঠিকানা / বই / লিংকের তালিকা থেকে", tone: "teal" },
  schedule: { label: "প্রোগ্রামের তালিকা থেকে", tone: "teal" },
  lesson: { label: "শেখানো উত্তর", tone: "teal" },
  links: { label: "উত্তর জানে না — লিংক দিয়েছে", tone: "amber" },
  restricted: { label: "গোপন তথ্যের অনুরোধ — দেয়নি", tone: "red" },
  action: { label: "কাজ (রেজিস্ট্রেশন ইত্যাদি)", tone: "blue" },
  records: { label: "অতিথির নিজের রেকর্ড", tone: "blue" },
  rag: { label: "Q&A থেকে উত্তর", tone: "teal" },
  general: { label: "AI নিজে উত্তর দিয়েছে", tone: "blue" },
  workflow: { label: "ওয়ার্কফ্লো", tone: "gray" },
  smalltalk: { label: "রেডি উত্তর", tone: "teal" },
  fallback: { label: "নিরাপদ ফলব্যাক", tone: "amber" },
  handoff: { label: "মানুষের হাতে", tone: "red" },
  error: { label: "ত্রুটি", tone: "red" },
};

const n = (value) => Number(value || 0).toLocaleString("en-US");

/** Tokens of the AI calls for one reply: input (not cached), output, cache. Nothing when no model was used. */
export function TokenUsage({ usage }) {
  if (!usage || !usage.calls) return null;
  const items = [
    ["ইনপুট", usage.input, "ক্যাশ ছাড়া প্রম্পটের টোকেন"],
    ["আউটপুট", usage.output, "AI যা লিখেছে"],
    ["ক্যাশ", usage.cache_read, "ক্যাশ থেকে পড়া প্রম্পটের টোকেন (কম খরচ)"],
  ];
  if (usage.cache_write) items.push(["ক্যাশে লেখা", usage.cache_write, "এই কলে ক্যাশে রাখা টোকেন"]);
  return (
    <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
      <span className="font-bold text-[#344054]"><i className="ti ti-coins mr-0.5" aria-hidden="true" />টোকেন:</span>
      {items.map(([label, value, hint]) => (
        <span key={label} title={hint} className="rounded-full bg-[#F2F4F7] px-2 py-0.5 text-[#344054]">
          {label} <b className="tabular-nums">{n(value)}</b>
        </span>
      ))}
      <span className="text-[#98A2B3]" title="একটি উত্তরে কতবার AI মডেল ডাকা হয়েছে (উত্তর, যাচাই, আবার লেখা)">
        মোট {n((usage.input || 0) + (usage.output || 0) + (usage.cache_read || 0) + (usage.cache_write || 0))} · {usage.calls}টি কল
      </span>
    </div>
  );
}

function LogRow({ log, onTeach }) {
  const [verdict, setVerdict] = useState(log.feedback || "");
  const rate = (value) => {
    const next = verdict === value ? "none" : value;
    setVerdict(next === "none" ? "" : next);
    sendAiLogFeedback(log.id, next).catch(() => setVerdict(log.feedback || ""));
    if (next === "bad") onTeach?.(log);
  };
  const mode = MODE[log.mode] || { label: log.mode, tone: "gray" };
  return (
    <li className="space-y-1.5 px-4 py-3 text-xs">
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge tone={mode.tone}>{mode.label}</Badge>
        {log.handoff && <Badge tone="red">হিউম্যান হ্যান্ডঅফ</Badge>}
        {log.regenerated && <Badge tone="amber">রিস্ট্রিকশনের কারণে আবার লেখা</Badge>}
        {log.bypassed && <Badge tone="gray">ওয়ার্কফ্লো বাদ</Badge>}
        {log.workflow_step && <Badge tone="blue">ধাপ: {log.workflow_step}</Badge>}
        {log.failed_attempts > 0 && <Badge tone="gray">ব্যর্থ চেষ্টা {log.failed_attempts}</Badge>}
        <span className="ml-auto text-[#98A2B3]">
          {timeLabel(log.created_at)}{log.latency_ms ? ` · ${log.latency_ms}ms` : ""}{log.model ? ` · ${log.model}` : ""}
        </span>
      </div>
      <p className="text-[#475467]"><span className="font-bold text-[#344054]">অতিথি:</span> {log.guest_text || "—"}</p>
      <p className="text-[#101828]"><span className="font-bold text-[#344054]">উত্তর:</span> {log.reply || "—"}</p>
      <TokenUsage usage={log.usage} />
      <div className="text-[#475467]">
        <span className="font-bold text-[#344054]">ব্যবহৃত Q&amp;A:</span>{" "}
        {log.qa.length === 0 ? "কোনো মিল পাওয়া যায়নি" : log.qa.map((q) => (
          <span key={q.id} className={`mr-1.5 inline-block rounded bg-[#F2F4F7] px-1.5 py-0.5 ${log.used_qa_ids.includes(q.id) ? "ring-1 ring-[#12B76A]" : ""}`}>
            #{q.id} {q.question.slice(0, 40)} <span className="text-[#98A2B3]">({q.score})</span>
          </span>
        ))}
      </div>
      {log.violations.length > 0 && <p className="text-[#B54708]">ভঙ্গ হওয়া নিয়ম: {log.violations.join(", ")}</p>}
      {log.error && <p className="break-words text-[#B42318]">ত্রুটি: {log.error}</p>}
      {onTeach && log.guest_text && (
        <div className="flex flex-wrap items-center justify-end gap-1">
          <Btn variant={verdict === "good" ? "teal" : "ghost"} className="h-7" onClick={() => rate("good")}><i className="ti ti-thumb-up" aria-hidden="true" /> ঠিক</Btn>
          <Btn variant={verdict === "bad" ? "danger" : "ghost"} className="h-7" onClick={() => rate("bad")}><i className="ti ti-thumb-down" aria-hidden="true" /> ভুল — শেখান</Btn>
        </div>
      )}
    </li>
  );
}

/** AI reply log - for one conversation (contactId) or for everything. Green ring = entry the model said it used. */
export default function AiLogList({ contactId }) {
  const [logs, setLogs] = useState(null);
  const [error, setError] = useState("");
  const [teach, setTeach] = useState(null);

  const load = useCallback(async () => {
    try {
      const res = await listAiLogs({ contact_id: contactId || undefined, limit: 100 });
      setLogs(res.data);
      setError("");
    } catch (err) {
      setError(errorText(err));
    }
  }, [contactId]);

  useEffect(() => {
    load();
    window.addEventListener("qf:social", load);
    return () => window.removeEventListener("qf:social", load);
  }, [load]);

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs font-semibold text-[#475467]">{logs ? `সর্বশেষ ${logs.length}টি উত্তর` : ""}</span>
        <Btn variant="outline" className="h-8" onClick={load}><i className="ti ti-refresh" aria-hidden="true" /> রিফ্রেশ</Btn>
      </div>
      <ErrorLine>{error}</ErrorLine>
      {logs === null && !error && <div className="p-4 text-sm text-[#667085]">লোড হচ্ছে…</div>}
      {logs && logs.length === 0 && <Empty>এখনো AI কোনো উত্তর দেয়নি।</Empty>}
      {logs?.length > 0 && (
        <ul className="divide-y divide-[#F2F4F7] overflow-hidden rounded-xl border border-[#E4E7EC] bg-white">
          {logs.map((log) => <LogRow key={log.id} log={log} onTeach={setTeach} />)}
        </ul>
      )}
      {teach && (
        <LearnModal kind="lesson" entry={{ situation: teach.guest_text, wrong_reply: teach.reply, source_log_id: teach.id }}
          onClose={() => setTeach(null)} onSaved={() => setTeach(null)} />
      )}
    </div>
  );
}
