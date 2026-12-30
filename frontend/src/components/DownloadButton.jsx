import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { formatTotal } from "./Pager.jsx";

/**
 * Download icon button → a pop card in the middle of the screen (blurred
 * background): pick CSV or PDF. The WHOLE list is downloaded (every page),
 * not only the page on screen:
 *   · filtered   → every row that matches the search / filter
 *   · unfiltered → first a warning that the list is big and can be filtered
 *                  first; "সব ডাউনলোড" then takes the full list.
 * onCsv / onPdf may be async and get ({ onProgress(done, total) }).
 * Rendered into <body>, so a sticky / blurred toolbar can't pull it up.
 * autoRun: a new non-empty token = the AI widget asked for a sheet of this (already filtered) list → the CSV
 * download starts by itself once (backend app/agent/actions.py page_plan, the page's ?ai_sheet=1).
 */
export default function DownloadButton({ onCsv, onPdf, filtered = false, total = null, label = "", buttonClassName = "", autoRun = "" }) {
  const [open, setOpen] = useState(false);
  const [step, setStep] = useState("pick"); // pick | warn | busy
  const [choice, setChoice] = useState(null);
  const [progress, setProgress] = useState(null);
  const [error, setError] = useState("");
  const [fromAi, setFromAi] = useState(false);
  const autoDone = useRef("");
  useEffect(() => {
    if (!autoRun || autoDone.current === autoRun || !onCsv) return;
    autoDone.current = autoRun;
    setFromAi(true);
    setOpen(true);
    run(onCsv);
  }, [autoRun]); // eslint-disable-line react-hooks/exhaustive-deps

  const close = () => { if (step === "busy") return; setOpen(false); setStep("pick"); setError(""); };
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => { if (e.key === "Escape") close(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }); // eslint-disable-line react-hooks/exhaustive-deps

  const totalText = total == null ? "" : typeof total === "object" ? formatTotal(total) : String(total);

  async function run(fn) {
    setStep("busy"); setError(""); setProgress(null);
    try {
      await fn?.({ onProgress: (done, all) => setProgress({ done, all }) });
      setOpen(false); setStep("pick"); setFromAi(false);
    } catch (err) {
      setError(err?.response?.data?.detail || err?.message || "ডাউনলোড করা যায়নি।");
      setStep("pick");
    }
  }
  const pick = (fn) => {
    setChoice(() => fn);
    if (filtered) run(fn); else setStep("warn");
  };

  return (
    <>
      <button type="button" onClick={() => setOpen(true)} title="ডাউনলোড (CSV / PDF)" aria-label="ডাউনলোড"
        className={buttonClassName || "flex h-[38px] min-w-[38px] shrink-0 items-center justify-center gap-1 rounded-lg border border-slate-200 bg-white px-2 text-slate-700 hover:border-blue-300 hover:text-blue-700"}>
        <i className="ti ti-download text-lg" aria-hidden="true" />{label && <span className="text-xs font-bold">{label}</span>}
      </button>
      {open && createPortal(
        <div className="qf-pop-backdrop fixed inset-0 z-[200] flex items-center justify-center bg-slate-950/40 p-4 backdrop-blur-sm" onMouseDown={close}>
          <div role="dialog" aria-label="ডাউনলোড" className="qf-pop-card w-full max-w-sm rounded-2xl bg-white p-4 shadow-2xl" onMouseDown={(e) => e.stopPropagation()}>
            <div className="mb-1 flex items-center justify-between">
              <h3 className="text-sm font-black text-slate-900">ডাউনলোড</h3>
              {step !== "busy" && (
                <button type="button" onClick={close} aria-label="বন্ধ" className="rounded-full p-1 text-slate-400 hover:bg-slate-100">
                  <i className="ti ti-x" aria-hidden="true" />
                </button>
              )}
            </div>

            {step === "pick" && (
              <>
                <p className="mb-3 text-[12px] leading-snug text-slate-500">
                  {filtered
                    ? <>খোঁজা / ফিল্টার অনুযায়ী <b className="text-slate-700">সব{totalText ? ` ${totalText} টি` : ""}</b> তথ্য (সব পেজের) ডাউনলোড হবে।</>
                    : <>পুরো তালিকা{totalText ? ` (${totalText} টি)` : ""} — সব পেজের তথ্য ডাউনলোড হবে।</>}
                </p>
                <div className="grid grid-cols-2 gap-2">
                  <button type="button" onClick={() => pick(onCsv)}
                    className="flex flex-col items-center gap-1 rounded-xl border border-slate-200 px-3 py-3 text-sm font-bold text-slate-700 hover:border-emerald-400 hover:bg-emerald-50">
                    <i className="ti ti-file-spreadsheet text-2xl text-emerald-600" aria-hidden="true" />
                    CSV
                    <span className="text-[10px] font-normal text-slate-400">Excel-এ খোলে</span>
                  </button>
                  <button type="button" onClick={() => pick(onPdf)}
                    className="flex flex-col items-center gap-1 rounded-xl border border-slate-200 px-3 py-3 text-sm font-bold text-slate-700 hover:border-rose-400 hover:bg-rose-50">
                    <i className="ti ti-file-type-pdf text-2xl text-rose-600" aria-hidden="true" />
                    PDF
                    <span className="text-[10px] font-normal text-slate-400">প্রিন্ট → Save as PDF</span>
                  </button>
                </div>
              </>
            )}

            {step === "warn" && (
              <>
                <div className="mb-3 flex gap-2 rounded-xl border border-amber-200 bg-amber-50 p-3 text-[12px] leading-snug text-amber-900">
                  <i className="ti ti-alert-triangle mt-0.5 text-lg text-amber-600" aria-hidden="true" />
                  <span>
                    আপনার এই তালিকাটি অনেক বড়{totalText ? ` (${totalText} টি)` : ""}। ফিল্টার ছাড়া ডাউনলোড করলে পুরো তালিকা — পরের সব পেজের তথ্যসহ — নামবে, সময় লাগতে পারে।
                    <br />আপনি চাইলে তালিকা ফিল্টার করে ডাউনলোড করতে পারেন।
                  </span>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <button type="button" onClick={close}
                    className="rounded-lg border border-slate-200 px-3 py-2 text-xs font-bold text-slate-700 hover:bg-slate-50">
                    <i className="ti ti-filter" aria-hidden="true" /> ফিল্টার করব
                  </button>
                  <button type="button" onClick={() => run(choice)}
                    className="rounded-lg bg-[#2554C7] px-3 py-2 text-xs font-bold text-white hover:bg-[#17368F]">
                    <i className="ti ti-download" aria-hidden="true" /> সব ডাউনলোড
                  </button>
                </div>
              </>
            )}

            {step === "busy" && (
              <div className="py-3 text-center">
                {fromAi && <p className="mb-2 rounded-lg bg-emerald-50 px-2 py-1.5 text-[11.5px] font-semibold text-emerald-800">
                  <i className="ti ti-sparkles mr-1" aria-hidden="true" />AI এজেন্টের অনুরোধে — এই পেজের ফিল্টার করা তালিকা থেকে sheet (CSV) তৈরি হচ্ছে
                </p>}
                <i className="ti ti-loader-2 animate-spin text-2xl text-[#2554C7]" aria-hidden="true" />
                <p className="mt-2 text-xs font-semibold text-slate-600">
                  তথ্য আনা হচ্ছে…{progress ? ` ${progress.done}${progress.all ? ` / ${progress.all}` : ""} টি` : ""}
                </p>
                {progress?.all > 0 && (
                  <div className="mx-auto mt-2 h-1.5 w-48 overflow-hidden rounded-full bg-slate-100">
                    <div className="h-full bg-[#2554C7] transition-all" style={{ width: `${Math.min(100, (progress.done / progress.all) * 100)}%` }} />
                  </div>
                )}
              </div>
            )}

            {error && <p className="mt-2 rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs text-[#B42318]">{error}</p>}
          </div>
        </div>,
        document.body,
      )}
    </>
  );
}
