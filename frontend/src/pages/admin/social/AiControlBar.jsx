import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { continueSocialAi, getAiConfig, updateSocialContact } from "../../../api/social.js";
import { errorText } from "../ui.jsx";

// One compact row under the conversation header:
//  * AI status — "AI উত্তর দিচ্ছে" (animated while it is working on a reply) with "থামান" so staff can answer themselves
//    (a reply being written is dropped), or "AI বন্ধ" with "চালু";
//  * when the AI called for a person: why, and "কাজ শেষ" once a staff member has dealt with it.
let aiConfigCache = null;

// what the AI calls a person for (the same kinds as backend/app/handoff_text.py)
const STAFF_REASONS = [
  ["ti-phone-call", "কল-ব্যাক", "অতিথি ফোন করতে বলেছেন"],
  ["ti-calendar-event", "অ্যাপয়েন্টমেন্ট", "দেখা করার / সময় নেওয়ার অনুরোধ"],
  ["ti-heart-handshake", "সেবার অনুরোধ", "কোনো সেবা চেয়েছেন"],
  ["ti-coin", "অনুদান", "দান / অনুদান বিষয়ে জানতে চান"],
  ["ti-alert-triangle", "অভিযোগ", "অভিযোগ করেছেন — অগ্রাধিকারসহ"],
  ["ti-bell-ringing", "পরে জানানো", "পছন্দের প্রোগ্রাম এলে জানাতে বলেছেন"],
  ["ti-repeat", "ফলো-আপ", "সমালোচনা / স্বাস্থ্য প্রশ্ন — মানুষের কথা বলা দরকার"],
  ["ti-help-circle", "উত্তর পায়নি", "নলেজে নিশ্চিত তথ্য নেই বা AI মডেল কাজ করছে না"],
  ["ti-shield-exclamation", "সংবেদনশীল বিষয়", "নিষিদ্ধ / সংবেদনশীল প্রশ্ন — AI উত্তর দেয় না"],
  ["ti-list-check", "মিলিয়ে দেখা", "অন্য প্রোফাইলের নম্বর, অনিশ্চিত তথ্য, ভেতরের তথ্য"],
  ["ti-urgent", "জরুরি", "আত্মক্ষতি / বিপদের কথা — এখনই"],
];
const bnNum = (n) => String(n).replace(/\d/g, (d) => "০১২৩৪৫৬৭৮৯"[d]);
const whoLabel = (by) => ({ ai: "AI এজেন্ট", omni_agent: "Omni Agent" }[by] || "সিস্টেম");
const when = (at) => new Date(at + (at.length <= 19 ? "+06:00" : "")).toLocaleString("bn-BD", { dateStyle: "medium", timeStyle: "short" });

// "AI থামান" without writing anything: the AI turns itself back on after 2 minutes (a staff message keeps it off)
function ResumeIn({ at, onDone }) {
  const end = new Date(at).getTime();
  const [left, setLeft] = useState(() => Math.max(0, Math.round((end - Date.now()) / 1000)));
  useEffect(() => {
    const t = setInterval(() => {
      const s = Math.max(0, Math.round((end - Date.now()) / 1000));
      setLeft(s);
      if (s === 0) { clearInterval(t); setTimeout(() => onDone?.(), 35000); }
    }, 1000);
    return () => clearInterval(t);
  }, [end, onDone]);
  return (
    <span className="font-normal" title="আপনি ২ মিনিটের মধ্যে কোনো মেসেজ না লিখলে AI নিজে আবার চালু হবে; লিখলে বন্ধই থাকবে">
      · {left > 0 ? `কিছু না লিখলে ${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")} পরে AI আবার চালু` : "AI আবার চালু হচ্ছে…"}
    </span>
  );
}

const PILL = "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold";
const BTN = "rounded-full px-2 py-0.5 text-[11px] font-bold disabled:opacity-50";

export default function AiControlBar({ contact, canAct, onChanged, working, logOpen, onToggleLog }) {
  const [aiOn, setAiOn] = useState(aiConfigCache);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [whyOpen, setWhyOpen] = useState(false);
  // where the card opens: under the button on a wide screen, kept inside the window; a phone gets a sheet from the
  // bottom. It is put on top of the page (portal) so the chat header can never cut it off.
  const pillRef = useRef(null);
  const [spot, setSpot] = useState(null);
  const openWhy = () => {
    const r = pillRef.current?.getBoundingClientRect();
    const width = Math.min(416, window.innerWidth - 16);
    setSpot(r ? { top: r.bottom + 6, left: Math.max(8, Math.min(r.left, window.innerWidth - width - 8)), width } : null);
    setWhyOpen((v) => !v);
  };
  useEffect(() => {
    if (!whyOpen) return undefined;
    const close = (e) => { if (e.key === "Escape") setWhyOpen(false); };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [whyOpen]);
  useEffect(() => {
    if (aiConfigCache !== null) return;
    getAiConfig().then(({ data }) => { aiConfigCache = data.config; setAiOn(data.config); }).catch(() => setAiOn(false));
  }, []);

  async function patch(name, data) {
    setBusy(name);
    setError("");
    try { await updateSocialContact(contact.id, data); onChanged?.(); } catch (err) { setError(errorText(err)); } finally { setBusy(""); }
  }

  const aiAnswersHere = Boolean(aiOn?.enabled && aiOn?.channels?.[contact.channel] !== false);
  if (!aiAnswersHere && !contact.needs_agent && !onToggleLog) return null;
  const h = contact.handoff || {};
  const items = h.items?.length ? h.items : (contact.needs_agent ? [{ ...h, id: h.id || "0", text: h.text || contact.handoff_reason }] : []);

  return (
    <div className="flex flex-wrap items-center gap-1.5 border-b border-[#E4E7EC] bg-[#FCFCFD] px-2 py-1 md:px-3">
      {aiAnswersHere && (contact.ai_enabled ? (
        <span className={`${PILL} ${working ? "bg-gradient-to-r from-[#2554C7] to-[#0E9384] text-white shadow-sm" : "bg-[#EEF4FF] text-[#17368F] max-md:!bg-transparent max-md:!px-1 max-md:text-[#475467]"}`}
          title="AI এই অতিথির উত্তর দিচ্ছে — নিজে উত্তর দিতে চাইলে আগে থামান">
          {working ? (
            <span className="flex items-end gap-0.5" aria-hidden="true">
              {[0, 150, 300].map((d) => <span key={d} className="h-1.5 w-1 animate-bounce rounded-full bg-white" style={{ animationDelay: `${d}ms` }} />)}
            </span>
          ) : <i className="ti ti-robot" aria-hidden="true" />}
          {working ? "AI মেসেজ প্রসেস করছে…" : "AI উত্তর দিচ্ছে"}
          {canAct && (
            <button type="button" disabled={!!busy} onClick={() => patch("stop", { ai_enabled: false })}
              className={`${BTN} ml-0.5 ${working ? "bg-white/20 hover:bg-white/30" : "bg-white text-[#17368F] ring-1 ring-[#84ADFF] hover:bg-[#D1E0FF]"}`}
              title="AI থামান, আমি উত্তর দেব">
              {busy === "stop" ? "…" : "থামান"}
            </button>
          )}
        </span>
      ) : (
        <span className={`${PILL} bg-[#F2F4F7] text-[#475467]`} title="এই কথোপকথনে AI বন্ধ — স্টাফ উত্তর দিচ্ছেন">
          <i className="ti ti-robot-off" aria-hidden="true" />AI বন্ধ · স্টাফ উত্তর দিচ্ছেন
          {contact.ai_resume_at && <ResumeIn at={contact.ai_resume_at} onDone={onChanged} />}
          {canAct && (
            <>
              <button type="button" disabled={!!busy} onClick={() => patch("start", { ai_enabled: true })}
                className={`${BTN} ml-0.5 bg-white text-[#344054] ring-1 ring-[#D0D5DD] hover:bg-[#F9FAFB]`}>
                <i className="ti ti-player-play mr-0.5" aria-hidden="true" />
                {busy === "start" ? "…" : "চালু"}
              </button>
              <button type="button" disabled={!!busy} onClick={async () => {
                setBusy("continue");
                setError("");
                try { await continueSocialAi(contact.id); onChanged?.(); }
                catch (err) { setError(errorText(err)); }
                finally { setBusy(""); }
              }} title="শেষ উত্তর না-পাওয়া মেসেজটির উত্তর দিয়ে AI চালু রাখুন"
                className={`${BTN} ml-0.5 bg-[#2554C7] text-white shadow-sm hover:bg-[#1D46A8]`}>
                <i className="ti ti-player-play-filled mr-0.5" aria-hidden="true" />
                {busy === "continue" ? "…" : "চালিয়ে যান"}
              </button>
            </>
          )}
        </span>
      ))}
      {contact.needs_agent && (
        // phone: one soft red strip across the top (user, 30 Dec 2026); wide screen: the pill
        <span className="relative max-md:-order-1 max-md:-mx-2 max-md:-mt-1 max-md:flex max-md:w-[calc(100%+1rem)] max-md:items-center max-md:gap-2 max-md:bg-[#FEF3F2] max-md:px-3 max-md:py-1.5">
          <button type="button" ref={pillRef} onClick={openWhy} aria-expanded={whyOpen}
            className="inline-flex items-center gap-1 text-[11px] font-semibold max-md:min-h-8 max-md:min-w-0 max-md:flex-1 max-md:text-left max-md:text-[13px] max-md:text-[#B42318] md:animate-[pulse_2s_ease-in-out_3] md:rounded-full md:bg-[#D92D20] md:px-2 md:py-0.5 md:text-white md:hover:bg-[#B42318]"
            title="কেন স্টাফ দরকার — বিস্তারিত দেখুন">
            <i className={`ti ${h.icon || "ti-user-exclamation"}`} aria-hidden="true" />
            স্টাফ দরকার{items.length > 1 ? ` (${bnNum(items.length)})` : h.kind && h.kind !== "other" ? ` · ${h.title}` : ""}
            <i className={`ti ti-chevron-down transition-transform ${whyOpen ? "rotate-180" : ""}`} aria-hidden="true" />
          </button>
          {canAct && aiAnswersHere && contact.ai_enabled && (
            <button type="button" disabled={!!busy} onClick={() => patch("stop", { ai_enabled: false })} title="AI থামান, আমি উত্তর দেব"
              className="h-8 flex-shrink-0 rounded-lg border border-[#FDA29B] bg-white px-3 text-[12.5px] font-bold text-[#B42318] disabled:opacity-50 md:hidden">
              {busy === "stop" ? "…" : "আমি দেখছি"}
            </button>
          )}
          {whyOpen && createPortal(
            <>
            <button type="button" aria-label="বন্ধ করুন" className="fixed inset-0 z-[90] cursor-default bg-black/20 sm:bg-transparent" onClick={() => setWhyOpen(false)} />
            <div role="dialog" aria-label="কেন স্টাফ দরকার"
              style={spot && window.innerWidth >= 640 ? { top: spot.top, left: spot.left, width: spot.width, maxHeight: `calc(100vh - ${Math.round(spot.top)}px - 12px)` } : undefined}
              className="fixed inset-x-2 bottom-2 z-[100] max-h-[80vh] space-y-2.5 overflow-y-auto rounded-2xl border border-[#FECDCA] bg-white p-3 text-xs shadow-2xl sm:inset-x-auto sm:bottom-auto sm:rounded-xl">
              <div className="flex items-center gap-2">
                <p className="min-w-0 flex-1 text-sm font-black text-[#101828]">কেন স্টাফ দরকার <span className="font-semibold text-[#667085]">({bnNum(items.length)}টি কাজ)</span></p>
                <button type="button" onClick={() => setWhyOpen(false)} aria-label="বন্ধ" className="rounded p-0.5 text-[#667085] hover:bg-[#F2F4F7]"><i className="ti ti-x" aria-hidden="true" /></button>
              </div>
              <ol className="space-y-2">
                {items.map((it, n) => (
                  <li key={it.id || n} className="rounded-lg border border-[#FEE4E2] bg-[#FFFBFA] p-2.5">
                    <div className="flex items-start gap-2">
                      <span className="flex h-7 w-7 flex-shrink-0 items-center justify-center rounded-full bg-[#FEF3F2] text-[#D92D20]">
                        <i className={`ti ${it.icon || "ti-user-exclamation"} text-sm`} aria-hidden="true" />
                      </span>
                      <div className="min-w-0 flex-1">
                        <p className="font-bold text-[#912018]">{bnNum(n + 1)}. {it.title}{it.ref ? ` · ${it.ref}` : ""}</p>
                        <p className="mt-0.5 text-[12px] leading-relaxed text-[#344054]">{it.text}</p>
                        {Object.keys(it.details || {}).length > 0 && (
                          <dl className="mt-1 grid grid-cols-[auto,1fr] gap-x-3 gap-y-0.5">
                            {Object.entries(it.details).map(([k, v]) => (
                              <div key={k} className="contents"><dt className="font-semibold text-[#667085]">{k}</dt><dd className="text-[#101828] [overflow-wrap:anywhere]">{String(v)}</dd></div>
                            ))}
                          </dl>
                        )}
                        <p className="mt-1 text-[10px] text-[#98A2B3]">{whoLabel(it.by)} ডেকেছে{it.at ? ` · ${when(it.at)}` : ""}</p>
                      </div>
                      {canAct && (
                        <button type="button" disabled={!!busy} onClick={() => patch(`done-${it.id}`, { handoff_done: String(it.id ?? "0") })}
                          title="এই কাজটি শেষ" className="flex-shrink-0 rounded-lg border border-[#ABEFC6] bg-[#ECFDF3] px-2 py-1 text-[11px] font-bold text-[#067647] hover:bg-[#DCFAE6] disabled:opacity-50">
                          {busy === `done-${it.id}` ? "…" : "✓ শেষ"}
                        </button>
                      )}
                    </div>
                  </li>
                ))}
              </ol>
              {canAct && items.length > 1 && (
                <button type="button" disabled={!!busy} onClick={async () => { await patch("done", { clear_handoff: true }); setWhyOpen(false); }}
                  className="w-full rounded-lg bg-[#067647] px-3 py-2 text-xs font-bold text-white hover:bg-[#05603A] disabled:opacity-50">
                  {busy === "done" ? "…" : "✓ সব কাজ শেষ — স্টাফ আর লাগবে না"}
                </button>
              )}
              <details className="rounded-lg bg-[#F9FAFB] px-2.5 py-1.5">
                <summary className="cursor-pointer text-[11px] font-bold text-[#475467]">AI কোন কোন কারণে স্টাফ ডাকে</summary>
                <ul className="mt-1.5 space-y-1 text-[11px] text-[#475467]">
                  {STAFF_REASONS.map(([icon, title, hint]) => (
                    <li key={title} className="flex gap-1.5"><i className={`ti ${icon} mt-0.5 text-[13px] text-[#D92D20]`} aria-hidden="true" /><span><b>{title}</b> — {hint}</span></li>
                  ))}
                </ul>
              </details>
            </div>
            </>,
            document.body,
          )}
        </span>
      )}
      {onToggleLog && (
        <button type="button" onClick={onToggleLog} aria-pressed={logOpen}
          className={`${PILL} ml-auto ${logOpen ? "bg-[#EEF4FF] text-[#2554C7]" : "bg-[#F2F4F7] text-[#475467] hover:bg-[#EEF4FF]"}`}
          title="AI কী পড়ল, কী মেলাল, কী ঠিক করল">
          <i className="ti ti-list-details" aria-hidden="true" />AI লগ
        </button>
      )}
      {error && <span className="w-full text-[11px] font-semibold text-[#B42318]">{error}</span>}
    </div>
  );
}
