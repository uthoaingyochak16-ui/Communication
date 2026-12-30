import { useCallback, useEffect, useState } from "react";
import { kbChanges } from "../../../api/knowledge.js";
import { ACTION, Btn, Diff, Empty, ErrorBox, Loading, Pill, errText, when, CTRL } from "./kbUi.jsx";

// AI এজেন্ট → নলেজ বেস → অডিট লগ: who changed what, when, why, from where — with the exact before / after.
const ENTITY = { qa: "তথ্য", variable: "ভেরিয়েবল", file: "ফাইল", sheet: "শিট", row: "শিটের সারি" };
const SOURCE = { ui: "পেজ থেকে", import: "ইমপোর্ট", api: "পুরনো পেজ", "inbox-learn": "ইনবক্স থেকে শেখা", file: "ফাইল", system: "স্বয়ংক্রিয়" };
const PAGE = 100;
// the dot on the timeline: icon + colour by what happened
const DOT = {
  create: ["ti-plus", "bg-[#EEF4FF] text-[#2554C7]"], import: ["ti-file-import", "bg-[#EEF4FF] text-[#2554C7]"],
  update: ["ti-pencil", "bg-[#F4F3FF] text-[#5925DC]"], rollback: ["ti-arrow-back-up", "bg-[#F4F3FF] text-[#5925DC]"],
  delete: ["ti-trash", "bg-[#FEF3F2] text-[#B42318]"], reject: ["ti-x", "bg-[#FEF3F2] text-[#B42318]"],
  restore: ["ti-restore", "bg-[#ECFDF3] text-[#067647]"], approve: ["ti-check", "bg-[#ECFDF3] text-[#067647]"],
  propose: ["ti-bulb", "bg-[#FFFAEB] text-[#B54708]"], review: ["ti-eye", "bg-[#F2F4F7] text-[#475467]"],
};

export default function KnowledgeAudit() {
  const [f, setF] = useState({ entity: "", action: "", days: 0, q: "" });
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState(null);
  const [open, setOpen] = useState(null);
  const [error, setError] = useState("");
  const load = useCallback(() => {
    setError("");
    kbChanges({ ...Object.fromEntries(Object.entries(f).filter(([, v]) => v)), limit: PAGE, offset }).then(({ data: d }) => setData(d)).catch((err) => setError(errText(err)));
  }, [f, offset]);
  useEffect(() => { const t = setTimeout(load, 250); return () => clearTimeout(t); }, [load]);
  const set = (k) => (e) => { setF({ ...f, [k]: e.target.value }); setOffset(0); };

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-[12rem] flex-1">
          <i className="ti ti-search pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-[#98A2B3]" aria-hidden="true" />
          <input className={`${CTRL} w-full pl-8`} value={f.q} onChange={set("q")} placeholder="কারণে খুঁজুন" aria-label="কারণে খুঁজুন" />
        </div>
        <select className={CTRL} value={f.entity} onChange={set("entity")} aria-label="কী"><option value="">সব কিছু</option>{Object.entries(ENTITY).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        <select className={CTRL} value={f.action} onChange={set("action")} aria-label="কাজ"><option value="">সব কাজ</option>{Object.entries(ACTION).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}</select>
        <select className={CTRL} value={f.days} onChange={set("days")} aria-label="সময়"><option value={0}>সব সময়</option><option value={1}>আজ</option><option value={7}>৭ দিন</option><option value={30}>৩০ দিন</option></select>
      </div>
      <ErrorBox onRetry={load}>{error}</ErrorBox>
      <section aria-label="অডিট লগ" className="overflow-hidden rounded-xl border border-[#E4E7EC] bg-white">
        {!data ? <Loading /> : data.items.length === 0 ? <Empty icon="ti-history" title="কোনো পরিবর্তন নেই" /> : (
          <ol className="divide-y divide-[#F2F4F7]">
            {data.items.map((c) => {
              const [icon, dot] = DOT[c.action] || ["ti-point", "bg-[#F2F4F7] text-[#475467]"];
              const isOpen = open === c.id;
              return (
                <li key={c.id}>
                  <button type="button" onClick={() => setOpen(isOpen ? null : c.id)} aria-expanded={isOpen}
                    className="flex w-full items-start gap-3 px-4 py-2.5 text-left motion-safe:transition-colors hover:bg-[#FCFCFD] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#84ADFF]">
                    <span className={`mt-0.5 flex h-7 w-7 flex-shrink-0 items-center justify-center rounded-full ${dot}`} aria-hidden="true"><i className={`ti ${icon}`} style={{ fontSize: 14 }} /></span>
                    <span className="min-w-0 flex-1">
                      <span className="flex min-w-0 items-center gap-2">
                        <span className="min-w-0 truncate text-sm font-semibold text-[#101828]" title={c.title}>{c.title}</span>
                        <Pill tone={ACTION[c.action]?.[1]}>{ACTION[c.action]?.[0] || c.action}</Pill>
                      </span>
                      <span className="mt-0.5 block truncate text-[11px] text-[#667085]">
                        <b className="font-semibold text-[#475467]">{c.user_name}</b> · {ENTITY[c.entity]} #{c.entity_id} · v{c.version} · {SOURCE[c.source] || c.source}
                      </span>
                      {c.reason && <span className="mt-0.5 block truncate text-[11px] text-[#475467]" title={c.reason}>কারণ: {c.reason}</span>}
                    </span>
                    <span className="flex flex-shrink-0 items-center gap-1.5 whitespace-nowrap text-[11px] tabular-nums text-[#98A2B3]">
                      {when(c.at)}
                      <i className={`ti ti-chevron-down motion-safe:transition-transform motion-safe:duration-200 ${isOpen ? "rotate-180" : ""}`} aria-hidden="true" />
                    </span>
                  </button>
                  {isOpen && <div className="border-t border-[#EAECF0] bg-[#FCFCFD] px-4 py-3 sm:pl-14"><Diff before={c.before} after={c.after} /></div>}
                </li>
              );
            })}
          </ol>
        )}
      </section>
      {data && data.total > PAGE && (
        <nav className="flex items-center justify-between text-xs" aria-label="পাতা">
          <span className="tabular-nums text-[#667085]">{offset + 1}–{Math.min(offset + PAGE, data.total)} / {data.total}</span>
          <span className="flex gap-2">
            <Btn tone="outline" disabled={!offset} onClick={() => setOffset(offset - PAGE)}><i className="ti ti-chevron-left" aria-hidden="true" />আগের</Btn>
            <Btn tone="outline" disabled={offset + PAGE >= data.total} onClick={() => setOffset(offset + PAGE)}>পরের<i className="ti ti-chevron-right" aria-hidden="true" /></Btn>
          </span>
        </nav>
      )}
    </div>
  );
}
