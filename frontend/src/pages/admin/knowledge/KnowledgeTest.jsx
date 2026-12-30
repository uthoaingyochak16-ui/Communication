import { useEffect, useState } from "react";
import { kbAiLog, kbTest } from "../../../api/knowledge.js";
import { Link } from "react-router-dom";
import { Btn, CLASS_LABEL, Empty, ErrorBox, FLAG, INPUT, Loading, Pill, VAR_STATE, errText, when } from "./kbUi.jsx";

// AI এজেন্ট → নলেজ বেস → AI পরীক্ষা ও উৎস: ask like a guest and see the answer with every source and how fresh it
// is (nothing is sent or stored); and, for real replies, what the AI used then (versions / values at that moment).
const MODE = { rag: "নলেজ থেকে (AI)", general: "AI (নলেজে মিল নেই)", fallback: "AI ছাড়া, নলেজ থেকে", schedule: "প্রোগ্রামের তালিকা থেকে",
  smalltalk: "তৈরি উত্তর", workflow: "লিডের প্রশ্ন", handoff: "মানুষের কাছে", error: "সমস্যা" };

function Sources({ sources }) {
  if (!sources?.length) return <p className="text-xs text-[#667085]">কোনো উৎস ব্যবহার হয়নি।</p>;
  return (
    <ul className="space-y-1.5">
      {sources.map((s, i) => s.type === "variable" ? (
        <li key={`v${i}`} className="flex flex-wrap items-center gap-2 rounded-lg border border-[#EAECF0] px-2 py-1.5 text-xs">
          <Pill tone="purple">ভেরিয়েবল</Pill><b className="font-mono">{`{{${s.key}}}`}</b>
          <span>= {s.value ?? "—"}</span><Pill tone={VAR_STATE[s.state]?.[1] || "red"}>{VAR_STATE[s.state]?.[0] || "নেই"}</Pill>
          {s.version && <span className="text-[#667085]">v{s.version} · {when(s.updated_at)}</span>}
        </li>
      ) : (
        <li key={`q${s.id}`} className="flex flex-wrap items-center gap-2 rounded-lg border border-[#EAECF0] px-2 py-1.5 text-xs">
          <Pill tone={s.used ? "green" : "gray"}>{s.used ? "ব্যবহৃত" : "দেখা হয়েছে"}</Pill>
          <Link className="font-semibold text-[#1D3FA8] hover:underline" to={`/admin/agent-actions?tab=social&s=items&open=${s.id}`}>#{s.id}</Link>
          <span className="min-w-0 flex-1 truncate">{s.title}</span>
          {s.score !== undefined && <span className="tabular-nums text-[#667085]">{Math.round(s.score * 100)}% মিল</span>}
          {s.version && <span className="text-[#667085]">v{s.version}</span>}
          {s.data_class && <Pill tone={s.data_class === "slow" ? "purple" : "gray"}>{CLASS_LABEL[s.data_class]}</Pill>}
          {(s.flags || []).filter((f) => !["never_reviewed"].includes(f)).map((f) => <Pill key={f} tone={FLAG[f]?.[1]}>{FLAG[f]?.[0] || f}</Pill>)}
        </li>
      ))}
    </ul>
  );
}

export default function KnowledgeTest() {
  const [tab, setTab] = useState("one");
  const [question, setQuestion] = useState("");
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [log, setLog] = useState(null);
  useEffect(() => { if (tab === "log") kbAiLog(40).then(({ data }) => setLog(data)).catch(() => setLog([])); }, [tab]);

  async function ask(e) {
    e.preventDefault();
    if (!question.trim()) return;
    setBusy(true); setError(""); setResult(null);
    try { setResult((await kbTest(question.trim())).data); } catch (err) { setError(errText(err)); } finally { setBusy(false); }
  }

  return (
    <div className="space-y-3">
      <div className="inline-flex rounded-lg bg-[#F2F4F7] p-0.5" role="tablist">
        {[["one", "প্রশ্ন ও উৎস"], ["log", "আসল উত্তরের উৎস"]].map(([k, l]) => (
          <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => setTab(k)} className={`rounded-md px-3 py-1.5 text-xs font-bold ${tab === k ? "bg-white text-[#1D3FA8] shadow-sm" : "text-[#475467]"}`}>{l}</button>
        ))}
      </div>
      {tab === "one" && (
        <>
          <form onSubmit={ask} className="flex flex-col gap-2 sm:flex-row sm:items-center">
            <input className={`${INPUT} h-9 py-0`} value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="অতিথির মতো প্রশ্ন লিখুন — যেমন: course fee koto?" aria-label="প্রশ্ন" />
            <Btn type="submit" className="h-9" title="কাউকে পাঠানো হয় না, কোথাও জমা থাকে না" disabled={busy || !question.trim()}>{busy ? "উত্তর তৈরি হচ্ছে…" : "জিজ্ঞেস করুন"}</Btn>
          </form>
          <ErrorBox>{error}</ErrorBox>
          {result && (
            <div className="space-y-3 rounded-xl border border-[#E4E7EC] bg-white p-4">
              {!result.ai_enabled && <p className="rounded-lg bg-[#FFFAEB] px-3 py-2 text-xs text-[#B54708]">অটো-রিপ্লাই এখন বন্ধ।</p>}
              <div className="flex flex-wrap items-center gap-2 text-xs"><Pill tone="blue">{MODE[result.mode] || result.mode}</Pill>{result.handoff && <Pill tone="amber">স্টাফকে জানানো হবে</Pill>}<span className="text-[#667085]">{result.model || "মডেল ছাড়া"} · {result.ms} ms</span></div>
              <p className="whitespace-pre-wrap rounded-lg bg-[#F5F8FF] p-3 text-sm text-[#101828]">{result.reply}</p>
              {result.error && <p className="text-[11px] text-[#667085]">মডেল: {result.error}</p>}
              <h3 className="text-xs font-bold text-[#344054]">উৎস</h3>
              <Sources sources={result.sources} />
            </div>
          )}
        </>
      )}
      <p className="text-xs text-[#667085]">পুরো কথোপকথন চালিয়ে দেখতে: <Link to="/admin/agent-actions?tab=chat&mode=guest" className="font-semibold text-[#2554C7] hover:underline">AI চ্যাট → অতিথি হয়ে টেস্ট</Link></p>
      {tab === "log" && (!log ? <Loading /> : log.length === 0 ? <Empty icon="ti-message-off" title="এখনো কোনো AI উত্তর নেই" /> : (
        <ul className="space-y-2">
          {log.map((l) => (
            <li key={l.id} className="space-y-2 rounded-xl border border-[#E4E7EC] bg-white p-3">
              <div className="flex flex-wrap items-center gap-2 text-[11px] text-[#667085]"><Pill tone="blue">{MODE[l.mode] || l.mode}</Pill>{when(l.at)}{l.model && ` · ${l.model}`}</div>
              <p className="text-xs"><b>অতিথি:</b> {l.guest_text}</p>
              <p className="whitespace-pre-wrap text-xs text-[#344054]"><b>AI:</b> {l.reply}</p>
              <Sources sources={l.sources} />
            </li>
          ))}
        </ul>
      ))}
    </div>
  );
}
