import { useEffect, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { API_BASE } from "../api/guest.js";
import { arrangeDataKeys } from "../utils/dataArrangement.js";
import { formatDateTime } from "../utils/format.js";

const WEBSITE_URL = "https://quantummethod.org.bd/bn";
const HIDE = new Set(["project_id", "source", "manual_field_labels"]);

const ANIM_CSS = `
@keyframes vr-pop { 0% { opacity: 0; transform: translateY(14px) scale(.96) } 100% { opacity: 1; transform: none } }
@keyframes vr-ring { 0% { transform: scale(.7); opacity: .55 } 100% { transform: scale(1.9); opacity: 0 } }
@keyframes vr-badge { 0% { transform: scale(0) rotate(-20deg) } 70% { transform: scale(1.12) rotate(4deg) } 100% { transform: scale(1) rotate(0) } }
@keyframes vr-draw { to { stroke-dashoffset: 0 } }
@keyframes vr-up { 0% { opacity: 0; transform: translateY(8px) } 100% { opacity: 1; transform: none } }
@keyframes vr-shake { 0%,100% { transform: translateX(0) } 20%,60% { transform: translateX(-7px) } 40%,80% { transform: translateX(7px) } }
@keyframes vr-scan { 0% { top: 6% } 50% { top: 88% } 100% { top: 6% } }
@keyframes vr-shine { 0% { transform: translateX(-120%) } 100% { transform: translateX(220%) } }
.vr-card { animation: vr-pop .45s cubic-bezier(.2,.8,.2,1) both }
.vr-ring { position: absolute; inset: 0; border-radius: 9999px; animation: vr-ring 1.8s ease-out infinite }
.vr-ring.d2 { animation-delay: .6s }
.vr-badge { animation: vr-badge .6s .15s cubic-bezier(.2,.9,.3,1.3) both }
.vr-mark { stroke-dasharray: 40; stroke-dashoffset: 40; animation: vr-draw .5s .55s ease-out forwards }
.vr-up { animation: vr-up .45s ease-out both }
.vr-shake { animation: vr-shake .5s .6s ease-in-out both }
.vr-scan-line { position: absolute; left: 8%; right: 8%; height: 3px; border-radius: 3px; background: #2554C7; box-shadow: 0 0 14px 3px #2554C755; animation: vr-scan 1.6s ease-in-out infinite }
.vr-shine { position: absolute; inset: 0; width: 40%; background: linear-gradient(90deg, transparent, #ffffff99, transparent); animation: vr-shine 2.4s 1.2s ease-in-out infinite }
@media (prefers-reduced-motion: reduce) {
  .vr-card, .vr-ring, .vr-badge, .vr-mark, .vr-up, .vr-shake, .vr-scan-line, .vr-shine { animation: none !important; stroke-dashoffset: 0 !important; opacity: 1 !important }
}
`;

function titleize(key) {
  return String(key || "").replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

/** Opened by scanning the QR on a registration card: VALID / INVALID + all data. */
export default function VerifyRegistration() {
  const { regId } = useParams();
  const [params] = useSearchParams();
  const [state, setState] = useState({ loading: true });

  useEffect(() => {
    const minScan = new Promise((resolve) => setTimeout(resolve, 900));
    Promise.all([
      fetch(`${API_BASE}/api/public/verify/${encodeURIComponent(regId)}?s=${encodeURIComponent(params.get("s") || "")}`)
        .then((r) => r.json())
        .then((d) => ({ loading: false, ...d }))
        .catch(() => ({ loading: false, valid: false, reason: "network", message: "সার্ভারের সাথে সংযোগ হয়নি — আবার চেষ্টা করুন।" })),
      minScan,
    ]).then(([next]) => setState(next));
  }, [regId, params]);

  const valid = state.valid === true;
  const data = state.data || {};
  const labels = state.labels || {};
  const keys = arrangeDataKeys([
    ...Object.keys(labels).filter((k) => k in data),
    ...Object.keys(data).filter((k) => !(k in labels)),
  ]).filter((k) => !HIDE.has(k) && data[k] !== "" && data[k] != null);
  const pay = state.payment || {};
  const color = valid ? "#15803D" : "#B42318";
  const soft = valid ? "#ECFDF3" : "#FEF3F2";

  return (
    <div className="flex min-h-screen items-start justify-center p-3 sm:items-center sm:p-6" style={{ background: "#F5F7FB", fontFamily: "'DM Sans', 'Noto Sans Bengali', sans-serif" }}>
      <style>{ANIM_CSS}</style>
      <div key={state.loading ? "scan" : "result"} className={`vr-card w-full max-w-[440px] overflow-hidden rounded-[22px] border bg-white ${!state.loading && !valid ? "vr-shake" : ""}`} style={{ borderColor: "#E2E8F0", boxShadow: "0 24px 60px -20px rgba(15,23,42,.2)" }}>
        {state.loading ? (
          <div className="flex flex-col items-center px-6 py-10">
            <div className="relative h-28 w-28 overflow-hidden rounded-2xl border-2 border-[#C7D7FE] bg-[#F5F8FF]">
              <svg viewBox="0 0 24 24" className="absolute inset-4 text-[#2554C7]/40" fill="currentColor" aria-hidden="true">
                <path d="M3 3h7v7H3zM5 5v3h3V5zM14 3h7v7h-7zm2 2v3h3V5zM3 14h7v7H3zm2 2v3h3v-3zM14 14h3v3h-3zM18 18h3v3h-3zM18 14h3v2h-3zM14 18h2v3h-2z" />
              </svg>
              <div className="vr-scan-line" />
            </div>
            <div className="mt-4 text-sm font-bold text-slate-700">যাচাই করা হচ্ছে…</div>
            <div className="mt-1 text-[11px] text-slate-400">রেজিস্ট্রেশনের তথ্য মিলিয়ে দেখা হচ্ছে</div>
          </div>
        ) : (
          <>
            <div className="relative overflow-hidden px-5 pb-5 pt-7 text-center" style={{ background: soft }}>
              {valid && <div className="vr-shine" aria-hidden="true" />}
              <div className="relative mx-auto h-16 w-16">
                <span className="vr-ring" style={{ background: `${color}33` }} aria-hidden="true" />
                <span className="vr-ring d2" style={{ background: `${color}22` }} aria-hidden="true" />
                <div className="vr-badge relative flex h-16 w-16 items-center justify-center rounded-full bg-white" style={{ color, boxShadow: `0 0 0 6px ${color}22` }}>
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" className="h-8 w-8">
                    {valid ? <path className="vr-mark" d="M20 6L9 17l-5-5" /> : <path className="vr-mark" d="M18 6L6 18M6 6l12 12" />}
                  </svg>
                </div>
              </div>
              <div className="vr-up mt-3 text-2xl font-black tracking-wide" style={{ color, animationDelay: ".45s" }}>{valid ? "সঠিক (VALID)" : "অবৈধ (INVALID)"}</div>
              <div className="vr-up mt-1 text-[13px] font-semibold" style={{ color, animationDelay: ".55s" }}>{state.message}</div>
              {state.reg_id && <div className="vr-up mt-2 inline-block rounded-full bg-white px-3 py-1 font-mono text-xs font-bold text-slate-700" style={{ animationDelay: ".65s" }}>{state.reg_id}</div>}
            </div>

            {state.event_title && (
              <div className="vr-up border-b px-5 py-3 text-center" style={{ borderColor: "#E2E8F0", animationDelay: ".75s" }}>
                <div className="text-base font-black text-slate-900">{state.event_title}</div>
                <div className="text-[12px] text-slate-500">{[state.event_date, state.event_time, state.place].filter(Boolean).join(" · ")}</div>
              </div>
            )}

            {keys.length > 0 && (
              <div className="px-5 py-3">
                {keys.map((k, i) => (
                  <div key={k} className="vr-up grid gap-2 py-2" style={{ gridTemplateColumns: "minmax(0,42%) minmax(0,1fr)", borderBottom: i === keys.length - 1 ? "none" : "1px solid #E2E8F0", animationDelay: `${0.85 + i * 0.06}s` }}>
                    <span className="text-[11.5px] text-slate-500">{labels[k] || titleize(k)}</span>
                    <span className="break-words text-right text-[13px] font-semibold text-slate-800">{typeof data[k] === "object" ? JSON.stringify(data[k]) : String(data[k])}</span>
                  </div>
                ))}
                {state.registered_at && (
                  <div className="grid gap-2 border-t py-2" style={{ gridTemplateColumns: "minmax(0,42%) minmax(0,1fr)", borderColor: "#E2E8F0" }}>
                    <span className="text-[11.5px] text-slate-500">রেজিস্ট্রেশনের তারিখ</span>
                    <span className="text-right text-[13px] font-semibold text-slate-800">{formatDateTime(state.registered_at)}</span>
                  </div>
                )}
                {pay.required && (
                  <div className="mt-2 rounded-xl px-3 py-2 text-[12px] font-semibold" style={{ background: pay.status === "success" ? "#ECFDF3" : "#FFFAEB", color: pay.status === "success" ? "#067647" : "#B54708" }}>
                    পেমেন্ট: {pay.status === "success" ? `পরিশোধিত ৳${pay.amount}` : `বাকি (৳${pay.amount})`}{pay.tran_id ? ` · ${pay.tran_id}` : ""}{pay.method ? ` · ${pay.method}` : ""}
                  </div>
                )}
              </div>
            )}

            <div className="flex justify-center gap-2 px-5 pb-5 pt-1">
              <a href={WEBSITE_URL} target="_blank" rel="noreferrer" className="rounded-full px-4 py-2 text-[12px] font-bold text-white" style={{ background: "#2554C7" }}>ওয়েবসাইট দেখুন</a>
            </div>
            <div className="pb-4 text-center text-[10px] text-slate-400">যাচাইয়ের সময়: {formatDateTime(new Date())}</div>
          </>
        )}
      </div>
    </div>
  );
}
