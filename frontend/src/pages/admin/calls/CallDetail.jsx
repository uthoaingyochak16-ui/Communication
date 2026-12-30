import { useCallback, useEffect, useRef, useState } from "react";
import CallAiSummary from "./CallAiSummary.jsx";
import { createPortal } from "react-dom";
import { Link } from "react-router-dom";
import { editCall, getCall, getCallAudio } from "../../../api/calls.js";
import { CallIcon, ErrorNote, Loading, DirectionTag, Person, StatusBadge } from "./callsUi.jsx";
import { DISPOSITION_LABELS, btnGhost, btnPrimary, clock, dateTime, errText, inputCls, money, num, timeOnly } from "./callsFormat.js";

/** Side panel with everything about one call: who, whom, timeline, price, recording, result + note, earlier calls. */
export default function CallDetail({ id, currency, dispositions, onClose, onChanged, onOpenCall }) {
  const [call, setCall] = useState(null);
  const [error, setError] = useState("");
  const [form, setForm] = useState({ disposition: "", note: "" });
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [audio, setAudio] = useState({ url: "", loading: false, error: "" });
  const panel = useRef(null);

  useEffect(() => {
    setCall(null);
    setAudio((a) => { if (a.url) URL.revokeObjectURL(a.url); return { url: "", loading: false, error: "" }; });
    getCall(id)
      .then((res) => { setCall(res.data); setForm({ disposition: res.data.disposition || "", note: res.data.note || "" }); setError(""); })
      .catch((err) => setError(errText(err)));
  }, [id]);

  useEffect(() => {
    const esc = (e) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", esc);
    panel.current?.focus();
    return () => document.removeEventListener("keydown", esc);
  }, [onClose]);
  useEffect(() => () => { if (audio.url) URL.revokeObjectURL(audio.url); }, [audio.url]);

  async function loadAudio() {
    setAudio({ url: "", loading: true, error: "" });
    try {
      const res = await getCallAudio(id);
      setAudio({ url: URL.createObjectURL(res.data), loading: false, error: "" });
    } catch (err) {
      setAudio({ url: "", loading: false, error: err.response?.status === 404 ? "রেকর্ডিং ফাইল পাওয়া যায়নি" : "রেকর্ডিং খোলা যায়নি" });
    }
  }

  // the AI summary panel got a fresh call (made / applied): note + result may have changed too
  const callRef = useRef(null);
  callRef.current = call;
  const takeCall = useCallback((next) => {
    const prev = callRef.current;
    setCall(next);
    if (prev && (prev.note !== next.note || prev.disposition !== next.disposition)) {
      setForm({ disposition: next.disposition || "", note: next.note || "" });
      onChanged?.();
    }
  }, [onChanged]);

  async function save(event) {
    event.preventDefault();
    setSaving(true);
    setSaved(false);
    try {
      const res = await editCall(id, form);
      setCall(res.data);
      setSaved(true);
      onChanged?.();
    } catch (err) {
      setError(errText(err, "সংরক্ষণ করা যায়নি"));
    } finally {
      setSaving(false);
    }
  }

  const cur = currency || "৳";
  return createPortal(
    <div className="fixed inset-0 z-[60] flex items-end justify-end bg-[#101828]/40 sm:items-stretch" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <aside ref={panel} tabIndex={-1} role="dialog" aria-modal="true" aria-label="কলের বিস্তারিত"
        className="flex h-[94dvh] w-full flex-col overflow-hidden rounded-t-2xl bg-white shadow-2xl outline-none sm:h-full sm:max-w-md sm:rounded-none">
        <div className="flex justify-center pt-2 sm:hidden" aria-hidden="true"><span className="h-1.5 w-10 rounded-full bg-[#D0D5DD]" /></div>
        <header className="flex items-center justify-between gap-2 border-b border-[#EAECF0] px-4 py-2.5 sm:py-3">
          <h2 className="text-[15px] font-black text-[#101828]">কলের বিস্তারিত {call && <span className="font-mono text-[12px] text-[#98A2B3]">#{call.id}</span>}</h2>
          <button type="button" onClick={onClose} aria-label="বন্ধ করুন"
            className="flex h-[44px] w-[44px] items-center justify-center rounded-full text-[#475467] hover:bg-[#F2F4F7] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2554C7]/40">
            <i className="ti ti-x text-lg" aria-hidden="true" />
          </button>
        </header>
        <div className="flex-1 space-y-5 overflow-y-auto overscroll-contain p-4 pb-[max(1rem,env(safe-area-inset-bottom))]">
          <ErrorNote text={error} />
          {!call ? (!error && <Loading />) : (
            <>
              <div>
                <div className="flex items-start gap-2.5">
                  <span className="mt-1"><CallIcon status={call.status} direction={call.direction} size="text-[20px]" /></span>
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-[17px] font-black text-[#101828]">{call.customer_name || call.phone}</div>
                    <div className="mt-0.5 flex flex-wrap items-center gap-1.5 font-mono text-[12.5px] text-[#475467]">{call.phone} <DirectionTag direction={call.direction} /></div>
                    <div className="mt-1.5"><StatusBadge status={call.status} /></div>
                  </div>
                </div>
                <div className="mt-3 grid grid-cols-3 divide-x divide-[#EAECF0] rounded-lg bg-[#F9FAFB] py-2 text-center">
                  <Stat label="কথা" value={clock(call.duration_seconds)} />
                  <Stat label="বিল হয়েছে" value={clock(call.billable_seconds)} />
                  <Stat label="খরচ" value={money(call.cost, cur)} />
                </div>
              </div>

              <dl className="grid grid-cols-[104px_1fr] items-center gap-x-3 gap-y-2.5 border-y border-[#F2F4F7] py-3 text-[13px] sm:text-[12.5px]">
                <dt className="text-[#667085]">কে কল করেছেন</dt>
                <dd><Person name={call.user_name} image={call.user_image} sub={call.sip_number ? `SIP ${call.sip_number}` : ""} /></dd>
                <dt className="text-[#667085]">সময়</dt><dd className="text-[#101828]">{dateTime(call.started_at)}</dd>
                <dt className="text-[#667085]">ট্রাঙ্ক</dt><dd className="text-[#101828]">{call.provider || "—"}</dd>
                <dt className="text-[#667085]">রেট</dt>
                <dd className="text-[#101828]">{call.rate_name ? `${call.rate_name} — ${money(call.rate_per_min, cur)}/মিনিট` : "—"}</dd>
                {call.end_cause && (<><dt className="text-[#667085]">শেষের কারণ</dt><dd className="text-[#101828]">{call.end_cause}</dd></>)}
                {call.customer && (
                  <><dt className="text-[#667085]">অতিথি</dt>
                    <dd><Link to={`/admin/customers/${call.customer.id}`} className="font-bold text-[#2554C7] hover:underline">{call.customer.name} — প্রোফাইল খুলুন</Link></dd></>
                )}
                {call.task_id && (
                  <><dt className="text-[#667085]">করণীয়</dt>
                    <dd><Link to={`/admin/tasks?q=${encodeURIComponent(call.phone)}`} className="font-bold text-[#2554C7] hover:underline">{call.task_title || `#${call.task_id}`}</Link></dd></>
                )}
              </dl>

              <section>
                <h3 className="mb-2 text-[13px] font-semibold text-[#344054]">সময়রেখা</h3>
                <ol className="relative ml-2 space-y-2.5 border-l-2 border-[#EAECF0] pl-4">
                  {call.timeline.map((e) => (
                    <li key={e.label} className="relative text-[12.5px]">
                      <span className="absolute -left-[22px] top-1 h-2.5 w-2.5 rounded-full border-2 border-white bg-[#2554C7]" aria-hidden="true" />
                      <span className="font-bold text-[#101828]">{timeOnly(e.at)}</span> <span className="text-[#475467]">{e.label}</span>
                    </li>
                  ))}
                </ol>
              </section>

              <section>
                <h3 className="mb-2 text-[13px] font-semibold text-[#344054]">কল রেকর্ডিং</h3>
                {!call.recording_available ? (
                  <p className="text-[12px] text-[#98A2B3]">{call.record_requested ? "রেকর্ডিং চালু ছিল, কিন্তু ফাইল আসেনি।" : "এই কলে রেকর্ডিং চালু ছিল না।"}</p>
                ) : !call.can_listen ? (
                  <p className="text-[12px] text-[#98A2B3]">রেকর্ডিং আছে — শুনতে “কলের ইতিহাস ও কল রেকর্ড” অনুমতি লাগে।</p>
                ) : audio.url ? (
                  <audio controls src={audio.url} className="w-full" autoPlay>আপনার ব্রাউজার অডিও চালাতে পারে না।</audio>
                ) : (
                  <>
                    <button type="button" onClick={loadAudio} disabled={audio.loading} className={`${btnGhost} w-full sm:w-auto`}>
                      <i className="ti ti-player-play" aria-hidden="true" />{audio.loading ? "খুলছে…" : `রেকর্ডিং শুনুন (${num((call.recording_size || 0) / 1024 / 1024, 1)} MB)`}
                    </button>
                    {audio.error && <p className="mt-1 text-[12px] text-[#B42318]">{audio.error}</p>}
                  </>
                )}
              </section>

              <CallAiSummary call={call} onCall={takeCall} />

              {call.can_edit && (
                <form onSubmit={save} className="space-y-2 border-t border-[#F2F4F7] pt-4">
                  <h3 className="text-[13px] font-semibold text-[#344054]">কলের ফলাফল ও নোট</h3>
                  <label className="block text-[12px] font-bold text-[#344054]">ফলাফল
                    <select value={form.disposition} onChange={(e) => { setForm((f) => ({ ...f, disposition: e.target.value })); setSaved(false); }} className={`${inputCls} mt-1`}>
                      <option value="">— বাছুন —</option>
                      {dispositions.map((d) => <option key={d} value={d}>{DISPOSITION_LABELS[d] || d}</option>)}
                    </select>
                  </label>
                  <label className="block text-[12px] font-bold text-[#344054]">নোট
                    <textarea value={form.note} rows={3} maxLength={4000} onChange={(e) => { setForm((f) => ({ ...f, note: e.target.value })); setSaved(false); }}
                      className={`${inputCls} mt-1 py-2`} placeholder="কী কথা হলো…" />
                  </label>
                  <div className="flex items-center justify-end gap-2">
                    {saved && <span className="text-[12px] font-bold text-[#027A48]" role="status">সংরক্ষিত হয়েছে</span>}
                    <button type="submit" disabled={saving} className={`${btnPrimary} min-w-[120px]`}>{saving ? "সংরক্ষণ হচ্ছে…" : "সংরক্ষণ"}</button>
                  </div>
                </form>
              )}

              {call.history.length > 0 && (
                <section>
                  <h3 className="mb-2 text-[13px] font-semibold text-[#344054]">এই নম্বরে আগের কল ({num(call.history.length)})</h3>
                  <ul className="divide-y divide-[#F2F4F7] rounded-lg border border-[#E4E7EC]">
                    {call.history.map((h) => (
                      <li key={h.id}>
                        <button type="button" onClick={() => onOpenCall(h.id)}
                          className="flex min-h-[52px] w-full items-center justify-between gap-2 px-3 py-2 text-left text-[12.5px] hover:bg-[#F9FAFB] active:bg-[#F2F4F7]">
                          <span className="min-w-0">
                            <span className="block truncate font-bold text-[#101828]">{h.user_name || "—"}</span>
                            <span className="text-[#98A2B3]">{dateTime(h.started_at)}{h.disposition ? ` · ${DISPOSITION_LABELS[h.disposition] || h.disposition}` : ""}</span>
                          </span>
                          <span className="flex flex-shrink-0 items-center gap-2"><span className="font-mono tabular-nums text-[#475467]">{clock(h.duration_seconds)}</span><StatusBadge status={h.status} /></span>
                        </button>
                      </li>
                    ))}
                  </ul>
                </section>
              )}
            </>
          )}
        </div>
      </aside>
    </div>,
    document.body,
  );
}

function Stat({ label, value }) {
  return (
    <div className="px-2">
      <div className="text-[10.5px] font-semibold text-[#667085]">{label}</div>
      <div className="truncate font-mono text-[14px] font-semibold tabular-nums text-[#101828]">{value}</div>
    </div>
  );
}
