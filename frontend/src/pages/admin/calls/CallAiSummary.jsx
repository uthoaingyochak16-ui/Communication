import { useEffect, useState } from "react";
import { applyCallSummary, getCall, makeCallSummary } from "../../../api/calls.js";
import { DISPOSITION_LABELS, btnGhost, btnPrimary, dateTime, errText, inputCls } from "./callsFormat.js";

const pad = (n) => String(n).padStart(2, "0");
const localInput = (iso) => {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
};

/** AI সারাংশ of a call recording (backend call_summary.py): a suggestion only — the note, result and follow-up change
 *  only when a person presses a button here. */
export default function CallAiSummary({ call, onCall }) {
  const data = call.ai_summary;
  const status = data?.status || "";
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [when, setWhen] = useState(localInput(data?.followup_at));
  const [showText, setShowText] = useState(false);

  useEffect(() => { setWhen(localInput(data?.followup_at)); }, [data?.followup_at]);

  // while it is being made: ask again every 4 s
  useEffect(() => {
    if (status !== "working") return undefined;
    const timer = setInterval(() => { getCall(call.id).then((res) => onCall(res.data)).catch(() => {}); }, 4000);
    return () => clearInterval(timer);
  }, [status, call.id, onCall]);

  if (!call.recording_available || (!data && !call.can_summarize)) {
    if (call.recording_available && !call.ai_summary_on) {
      return <p className="text-[11.5px] text-[#98A2B3]">AI সারাংশ বন্ধ — চালু করতে: কল ম্যানেজমেন্ট → সেটিংস → কল রেকর্ডিং।</p>;
    }
    return null;
  }

  async function run(kind, fn) {
    setBusy(kind);
    setError("");
    try {
      const res = await fn();
      onCall(res.data);
    } catch (err) {
      setError(errText(err, "করা যায়নি"));
    } finally {
      setBusy("");
    }
  }

  const applied = data?.applied || [];
  const make = () => run("make", () => makeCallSummary(call.id));
  const applyNote = () => run("note", () => applyCallSummary(call.id, { note: true, disposition: true }));
  const applyFollowup = () => run("followup", () => applyCallSummary(call.id, {
    followup: true, followup_at: when || null, // Bangladesh local time, as every follow-up date
  }));

  return (
    <section className="rounded-2xl border border-[#D1E0FF] bg-[#F5F8FF] p-3" aria-live="polite">
      <div className="mb-2 flex items-center justify-between gap-2">
        <h3 className="flex items-center gap-1.5 text-[12.5px] font-black text-[#1D3FA8]">
          <i className="ti ti-sparkles" aria-hidden="true" />AI সারাংশ
        </h3>
        {call.can_summarize && status !== "working" && (
          <button type="button" onClick={make} disabled={!!busy} className={btnGhost}>
            <i className="ti ti-refresh" aria-hidden="true" />{data ? "আবার তৈরি করুন" : "সারাংশ তৈরি করুন"}
          </button>
        )}
      </div>

      {status === "working" && (
        <p className="flex items-center gap-2 text-[12.5px] text-[#344054]">
          <i className="ti ti-loader-2 animate-spin motion-reduce:animate-none" aria-hidden="true" />AI রেকর্ডিং শুনে সারাংশ লিখছে… (এক-দুই মিনিট লাগতে পারে)
        </p>
      )}
      {status === "failed" && <p className="text-[12.5px] text-[#B42318]">{data.error || "সারাংশ করা যায়নি"}</p>}
      {!data && <p className="text-[12px] text-[#667085]">এই কলের এখনও সারাংশ নেই।</p>}

      {status === "done" && (
        <div className="space-y-2 text-[12.5px] text-[#101828]">
          {data.summary && <p className="whitespace-pre-wrap leading-relaxed">{data.summary}</p>}
          {data.error && <p className="text-[12px] text-[#B54708]">{data.error}</p>}
          <dl className="grid grid-cols-[92px_1fr] gap-x-2 gap-y-1">
            {data.wants && (<><dt className="text-[#667085]">অতিথি চান</dt><dd>{data.wants}</dd></>)}
            {data.next_step && (<><dt className="text-[#667085]">পরের কাজ</dt><dd>{data.next_step}</dd></>)}
            {data.disposition && (<><dt className="text-[#667085]">ফলাফল</dt><dd>{DISPOSITION_LABELS[data.disposition] || data.disposition}</dd></>)}
            {data.followup_at && (<><dt className="text-[#667085]">ফলোআপ</dt><dd>{dateTime(data.followup_at)}</dd></>)}
          </dl>

          {call.can_edit && (
            <div className="space-y-2 border-t border-[#D1E0FF] pt-2">
              <p className="text-[11.5px] text-[#667085]">এগুলো AI-এর প্রস্তাব — আপনি বোতাম চাপলে তবেই সেভ হবে।</p>
              <button type="button" onClick={applyNote} disabled={!!busy || applied.includes("note")} className={btnGhost}>
                <i className={`ti ${applied.includes("note") ? "ti-check" : "ti-notes"}`} aria-hidden="true" />
                {applied.includes("note") ? "নোটে বসানো হয়েছে" : busy === "note" ? "বসানো হচ্ছে…" : "নোট ও ফলাফলে বসান"}
              </button>
              {call.can_followup && (
                <div className="flex flex-wrap items-end gap-2">
                  <label className="block text-[12px] font-bold text-[#344054]">ফলোআপের সময়
                    <input type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} className={`${inputCls} mt-1`} />
                  </label>
                  <button type="button" onClick={applyFollowup} disabled={!!busy || !when || applied.includes("followup")} className={btnPrimary}>
                    <i className={`ti ${applied.includes("followup") ? "ti-check" : "ti-calendar-plus"}`} aria-hidden="true" />
                    {applied.includes("followup") ? "ফলোআপ তৈরি হয়েছে" : busy === "followup" ? "তৈরি হচ্ছে…" : "ফলোআপ তৈরি করুন"}
                  </button>
                </div>
              )}
            </div>
          )}

          {data.transcript && (
            <div>
              <button type="button" onClick={() => setShowText((v) => !v)} aria-expanded={showText}
                className="inline-flex min-h-[44px] items-center gap-1 text-[12.5px] font-bold text-[#2554C7] hover:underline sm:min-h-[32px]">
                {showText ? "কথোপকথনের লেখা লুকান" : "পুরো কথোপকথনের লেখা দেখুন"}
              </button>
              {showText && (
                <pre className="mt-1 max-h-64 overflow-y-auto whitespace-pre-wrap rounded-xl bg-white p-2 font-sans text-[12px] leading-relaxed text-[#344054]">{data.transcript}</pre>
              )}
            </div>
          )}
        </div>
      )}
      {error && <p className="mt-2 text-[12px] text-[#B42318]" role="alert">{error}</p>}
    </section>
  );
}
