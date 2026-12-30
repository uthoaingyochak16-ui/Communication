import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import client from "../../api/guest.js";

// AI Agent task inside the chat: asks for what it needs (form), shows the
// approval card, then live progress and the final report. Everything here is
// plain API calls — no AI runs except the optional "AI দিয়ে লিখুন" button.

const STATUS = {
  planning: ["প্রস্তুত হচ্ছে…", "bg-slate-100 text-slate-600"],
  awaiting_input: ["তথ্য দিন", "bg-amber-50 text-amber-700"],
  awaiting_approval: ["অনুমোদনের অপেক্ষায়", "bg-violet-50 text-violet-700"],
  queued: ["পাঠানোর লাইনে", "bg-blue-50 text-blue-700"],
  running: ["পাঠানো হচ্ছে…", "bg-blue-50 text-blue-700"],
  completed: ["সম্পন্ন", "bg-emerald-50 text-emerald-700"],
  failed: ["ব্যর্থ", "bg-red-50 text-red-700"],
  cancelled: ["বাতিল", "bg-slate-100 text-slate-500"],
  rejected: ["প্রত্যাখ্যাত", "bg-red-50 text-red-700"],
};
const LIVE = new Set(["queued", "running", "awaiting_approval", "planning"]);

export default function WorkflowCard({ run: initial, compact = false }) {
  const [run, setRun] = useState(initial);
  const [values, setValues] = useState({});
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const timer = useRef(null);

  useEffect(() => {
    const init = {};
    (run?.form?.fields || []).forEach((f) => { init[f.key] = f.value ?? f.default ?? ""; });
    setValues(init);
  }, [run?.form?.step_id, run?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  // live status while waiting for approval / sending
  useEffect(() => {
    if (!run || !LIVE.has(run.status)) return undefined;
    const every = run.status === "awaiting_approval" ? 8000 : 2000;
    timer.current = window.setTimeout(async () => {
      try {
        const r = await client.get(`/api/workflows/runs/${run.id}`);
        setRun(r.data);
      } catch { /* keep the last state */ }
    }, every);
    return () => window.clearTimeout(timer.current);
  }, [run]);

  if (!run) return null;
  const [label, tone] = STATUS[run.status] || [run.status, "bg-slate-100 text-slate-600"];
  const rec = run.recipients;
  const action = run.action;
  const progress = run.progress;

  async function call(kind, fn) {
    setBusy(kind);
    setError("");
    try {
      const r = await fn();
      setRun(r.data.run || r.data);
    } catch (err) {
      setError(err.response?.data?.detail || "কাজটি করা যায়নি।");
    } finally {
      setBusy("");
    }
  }

  async function aiDraft() {
    setBusy("draft");
    setError("");
    try {
      const r = await client.post(`/api/workflows/runs/${run.id}/draft`, { values });
      setValues((v) => ({ ...v, subject: r.data.subject, body: r.data.body }));
    } catch (err) {
      setError(err.response?.data?.detail || "AI দিয়ে খসড়া করা যায়নি।");
    } finally {
      setBusy("");
    }
  }

  const text = compact ? "text-[12px]" : "text-[13px]";
  return (
    <div className={`mt-2 whitespace-normal rounded-xl border border-[#D6E0F5] bg-[#F8FAFF] p-3 ${text} text-[#1D2939]`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="font-bold">🤖 {run.template?.name}</div>
        <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${tone}`}>{label}</span>
      </div>

      {rec && (
        <div className="mt-1.5 text-[11px] text-[#475467]">
          {rec.event_name ? <b>{rec.event_name}</b> : null} {rec.event_name ? "· " : ""}{rec.source_label}: <b>{rec.count}</b> জন
          {rec.no_email ? ` · ইমেইল নেই ${rec.no_email}` : ""}
          {rec.opted_out ? ` · আনসাবস্ক্রাইব ${rec.opted_out}` : ""}
          {rec.duplicates ? ` · একই ইমেইল ${rec.duplicates}` : ""}
          {rec.capped ? ` · সর্বোচ্চ ${rec.limit} জন (বাকিরা বাদ)` : ""}
        </div>
      )}

      {run.status === "awaiting_input" && run.form && (
        <form
          className="mt-2.5 space-y-2"
          onSubmit={(e) => {
            e.preventDefault();
            call("input", () => client.post(`/api/workflows/runs/${run.id}/input`, { values }));
          }}
        >
          {run.form.fields.map((f) => (
            <label key={f.key} className="block">
              <span className="mb-0.5 block text-[11px] font-semibold text-[#475467]">{f.label}</span>
              {f.type === "event" ? (
                <select className="w-full rounded-lg border border-[#D0D5DD] bg-white px-2.5 py-2" value={values[f.key] || ""}
                  onChange={(e) => setValues((v) => ({ ...v, [f.key]: e.target.value }))} required>
                  <option value="">— প্রোগ্রাম বেছে নিন —</option>
                  {(f.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                </select>
              ) : f.type === "textarea" ? (
                <textarea rows={compact ? 5 : 7} className="w-full rounded-lg border border-[#D0D5DD] bg-white px-2.5 py-2 font-[inherit]"
                  value={values[f.key] || ""} onChange={(e) => setValues((v) => ({ ...v, [f.key]: e.target.value }))} required />
              ) : (
                <input type={f.type === "datetime" ? "datetime-local" : "text"} className="w-full rounded-lg border border-[#D0D5DD] bg-white px-2.5 py-2"
                  value={values[f.key] || ""} onChange={(e) => setValues((v) => ({ ...v, [f.key]: e.target.value }))} required />
              )}
            </label>
          ))}
          {run.form.placeholders && (
            <p className="text-[10px] text-[#667085]">
              ব্যবহার করতে পারেন: {run.form.placeholders.map((p) => `{{${p}}}`).join(" ")} — প্রত্যেকের জন্য নিজে থেকে বসে যাবে।
            </p>
          )}
          <div className="flex flex-wrap gap-2">
            <button type="submit" disabled={!!busy} className="rounded-lg bg-[#2554C7] px-3 py-1.5 text-xs font-bold text-white disabled:opacity-60">
              {busy === "input" ? "…" : run.form.step_id === "params" ? "এগিয়ে যান" : "প্রিভিউ দেখে অনুমোদনের জন্য পাঠান"}
            </button>
            {run.form.can_ai_draft && (
              <button type="button" onClick={aiDraft} disabled={!!busy} className="rounded-lg border border-[#C7D7FE] bg-white px-3 py-1.5 text-xs font-bold text-[#2554C7] disabled:opacity-60">
                {busy === "draft" ? "লিখছে…" : "✨ AI দিয়ে লিখুন"}
              </button>
            )}
            <button type="button" disabled={!!busy} onClick={() => call("cancel", () => client.post(`/api/workflows/runs/${run.id}/cancel`))}
              className="rounded-lg px-2 py-1.5 text-xs font-semibold text-[#667085]">বাতিল</button>
          </div>
        </form>
      )}

      {action && (run.status === "awaiting_approval" || action.status !== "pending") && (
        <div className="mt-2.5 rounded-lg border border-[#E4E7EC] bg-white p-2.5">
          <div className="text-[11px] font-semibold text-[#344054]">{action.summary}</div>
          {(action.samples || []).slice(0, compact ? 1 : 2).map((s, i) => (
            <div key={i} className="mt-1.5 rounded-md bg-[#F9FAFB] p-2 text-[11px]">
              <div className="text-[#667085]">প্রাপক: {s.to}</div>
              <div className="font-semibold">{s.subject}</div>
              <div className="mt-0.5 line-clamp-4 whitespace-pre-wrap text-[#475467]">{s.body}</div>
            </div>
          ))}
          {action.status === "pending" && action.can_review && (
            <div className="mt-2 flex gap-2">
              <button disabled={!!busy} onClick={() => call("approve", () => client.post(`/api/agent-actions/${action.id}/approve`, {}))}
                className="rounded-lg bg-[#039855] px-3 py-1.5 text-xs font-bold text-white disabled:opacity-60">
                {busy === "approve" ? "…" : `✓ অনুমোদন — ${action.recipient_count} জনকে পাঠান`}
              </button>
              <button disabled={!!busy} onClick={() => call("reject", () => client.post(`/api/agent-actions/${action.id}/reject`, {}))}
                className="rounded-lg border border-[#FDA29B] bg-white px-3 py-1.5 text-xs font-bold text-[#D92D20] disabled:opacity-60">প্রত্যাখ্যান</button>
            </div>
          )}
          {action.status === "pending" && !action.can_review && (
            <p className="mt-1.5 text-[11px] text-[#6941C6]">
              {action.needs_other_reviewer ? "১,০০০+ জনের কাজ — অন্য একজন রিভিউয়ার অনুমোদন করবেন।" : "রিভিউয়ার অনুমোদন করলে পাঠানো শুরু হবে।"}{" "}
              <Link to="/admin/agent-actions" className="underline">অনুমোদনের তালিকা</Link>
            </p>
          )}
          {action.status !== "pending" && (
            <p className="mt-1.5 text-[11px] text-[#475467]">
              {action.auto_approved ? "স্বয়ংক্রিয় অনুমোদন (ছোট, নিরাপদ কাজ)" : action.status === "rejected" ? "প্রত্যাখ্যান করা হয়েছে" : "অনুমোদিত হয়েছে"}
              {action.review_note ? ` — ${action.review_note}` : ""}
            </p>
          )}
        </div>
      )}

      {progress && (run.status === "running" || run.status === "queued" || run.status === "completed") && (
        <div className="mt-2">
          <div className="h-1.5 overflow-hidden rounded-full bg-[#E4E7EC]">
            <div className="h-full bg-[#2554C7] transition-all"
              style={{ width: `${Math.round(((progress.sent + progress.failed + progress.skipped) / Math.max(1, progress.sent + progress.failed + progress.skipped + progress.queued)) * 100)}%` }} />
          </div>
          <div className="mt-1 text-[11px] text-[#475467]">
            পাঠানো {progress.sent} · ব্যর্থ {progress.failed} · বাকি {progress.queued}{progress.skipped ? ` · বাদ ${progress.skipped}` : ""}
          </div>
        </div>
      )}

      {run.report && (
        <div className="mt-2 text-[11px] font-semibold text-[#027A48]">
          {run.report.message}
          {(run.report.reasons || []).length > 0 && (
            <ul className="mt-1 list-disc pl-4 font-normal text-[#B42318]">
              {run.report.reasons.map((r, i) => <li key={i}>{r.reason} — {r.count} জন</li>)}
            </ul>
          )}
        </div>
      )}
      {run.error && <div className="mt-2 text-[11px] font-semibold text-[#B42318]">{run.error}</div>}
      {error && <div className="mt-2 text-[11px] font-semibold text-[#B42318]">{error}</div>}
      {(run.status === "completed" || run.status === "running") && run.recipients && (
        <Link to={`/admin/agent-actions?run=${run.id}`} className="mt-1.5 inline-block text-[11px] font-semibold text-[#2554C7] underline">
          বিস্তারিত রিপোর্ট (কে পেল / কে পেল না)
        </Link>
      )}
    </div>
  );
}
