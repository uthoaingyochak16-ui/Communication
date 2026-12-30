import { DISPOSITION_LABELS } from "./calls/callsFormat.js";

const to12 = (hhmm) => {
  const [h, m] = String(hhmm || "").split(":").map(Number);
  if (!Number.isFinite(h) || !Number.isFinite(m)) return hhmm || "";
  return `${((h + 11) % 12) + 1}:${String(m).padStart(2, "0")} ${h < 12 ? "AM" : "PM"}`;
};

/** The day's AI call summaries in a daily report (backend report_autofill.call_summaries): put in by the server —
 *  in the form as a read-only preview, in a submitted report as saved then. */
export default function ReportCallSummaries({ items, preview = false }) {
  const list = Array.isArray(items) ? items : [];
  if (!list.length) return preview ? null : <p className="text-xs text-slate-400">এই দিনের কোনো কলের AI সারাংশ নেই।</p>;
  return (
    <div>
      {preview && (
        <p className="mb-2 rounded-lg bg-indigo-50 px-2.5 py-1.5 text-[11.5px] text-indigo-800">
          <i className="ti ti-sparkles mr-1" aria-hidden="true" />আজকের কল রেকর্ডিংয়ের AI সারাংশ — জমা দিলে রিপোর্টে নিজে থেকে যাবে (বদলানো যায় না; কলের নোটে ঠিক করুন)।
        </p>
      )}
      <ul className="space-y-2">
        {list.map((c) => (
          <li key={c.id} className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-600">
            <div className="mb-0.5 flex flex-wrap items-center gap-x-2 font-bold text-slate-800">
              <span>{to12(c.at)}</span><span>· {c.guest}</span>
              {c.disposition && <span className="rounded-full bg-white px-2 py-0.5 text-[10.5px] font-semibold text-slate-600 ring-1 ring-slate-200">{DISPOSITION_LABELS[c.disposition] || c.disposition}</span>}
            </div>
            <p className="whitespace-pre-wrap leading-relaxed">{c.summary}</p>
            {c.next_step && <p className="mt-0.5"><strong className="font-bold text-slate-700">পরের কাজ:</strong> {c.next_step}</p>}
          </li>
        ))}
      </ul>
    </div>
  );
}
