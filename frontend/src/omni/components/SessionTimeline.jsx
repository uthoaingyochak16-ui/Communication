import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { get } from "../api";
import { ErrorLine, Icon, Loading } from "./ui";

const STEP = {
  message_received: "Message received", understanding_message: "Understanding message", detecting_intent: "Detecting intent",
  searching_knowledge_base: "Searching knowledge base", analyzing_context: "Analyzing context", generating_response: "Generating response",
  applying_moderation_policy: "Policy & grounding check", waiting_for_approval: "Waiting for approval", sending_response: "Sending response",
  completed: "Completed", failed: "Failed",
};
const DOT = { completed: "bg-ok", failed: "bg-bad", skipped: "bg-ink-faint", started: "bg-warn" };

function Mini({ label, value }) {
  return (
    <div className="rounded-lg border border-line bg-surface-subtle px-2.5 py-1.5">
      <div className="text-[10px] font-bold uppercase tracking-wide text-ink-muted">{label}</div>
      <div className="truncate text-xs font-bold text-ink">{value ?? "—"}</div>
    </div>
  );
}

export default function SessionTimeline({ sessionId }) {
  const q = useQuery({ queryKey: ["session", sessionId], queryFn: () => get(`/api/v1/agent/sessions/${sessionId}`), enabled: !!sessionId });
  const [open, setOpen] = useState(null);
  if (!sessionId) return null;
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorLine>{q.error.message}</ErrorLine>;
  const s = q.data;
  const a = s.analysis || {};
  return (
    <div className="space-y-3">
      <div className="rounded-lg bg-brand-tint px-3 py-2 text-xs text-ink-body"><span className="font-bold text-ink">Siddhanto: </span>{s.decision_summary || "—"}</div>
      {a.primary_intent && (
        <div className="grid grid-cols-2 gap-2">
          <Mini label="Intent" value={a.primary_intent} />
          <Mini label="Confidence" value={a.confidence !== undefined ? `${Math.round(a.confidence * 100)}%` : "—"} />
          <Mini label="Sentiment" value={a.sentiment} />
          <Mini label="Priority" value={a.priority} />
        </div>
      )}
      <ol className="relative ml-1.5 border-l border-line pl-4">
        {s.steps.map((st, i) => (
          <li key={i} className="relative pb-3 last:pb-0">
            <span className={`absolute -left-[21.5px] top-1 h-2.5 w-2.5 rounded-full ring-2 ring-white ${DOT[st.status] || "bg-ink-faint"}`} />
            <div className="flex items-baseline justify-between gap-2">
              <span className="text-xs font-bold text-ink">{STEP[st.step] || st.step}</span>
              {st.duration_ms ? <span className="text-[10.5px] text-ink-faint">{st.duration_ms} ms</span> : null}
            </div>
            <p className="text-[11.5px] leading-snug text-ink-muted">{st.summary}</p>
            {st.evidence && Object.keys(st.evidence).length > 0 && (
              <button type="button" onClick={() => setOpen(open === i ? null : i)} className="mt-0.5 text-[11px] font-semibold text-brand hover:underline">
                {open === i ? "Proman lukan" : "Proman dekhun"}
              </button>
            )}
            {open === i && <pre className="qf-scroll mt-1 max-h-48 overflow-auto rounded-lg bg-surface-subtle p-2 text-[10.5px] text-ink-body">{JSON.stringify(st.evidence, null, 2)}</pre>}
          </li>
        ))}
      </ol>
      {s.tools?.length > 0 && (
        <div className="rounded-lg border border-line">
          <div className="flex items-center gap-1.5 border-b border-line-row px-3 py-2 text-xs font-bold text-ink"><Icon name="tool" size={14} /> Tool call ({s.tools.length})</div>
          {s.tools.map((t, i) => (
            <div key={i} className="flex items-center justify-between border-b border-line-row px-3 py-1.5 text-[11.5px] last:border-0">
              <span className="font-semibold text-ink-body">{t.tool_name}</span>
              <span className="text-ink-muted">{t.status} · {t.duration_ms || 0} ms</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
