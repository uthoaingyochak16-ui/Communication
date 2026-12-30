import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { kbDashboard } from "../../../api/knowledge.js";
import { ErrorBox, Loading } from "./kbUi.jsx";

// AI এজেন্ট → নলেজ বেস → ড্যাশবোর্ড: what the AI knows, and what needs a person now. Every number opens its list.
const ITEMS = "/admin/agent-actions?tab=social&s=items";
const VARS = "/admin/agent-actions?tab=social&s=vars";
const SHEETS = "/admin/agent-actions?tab=social&s=sheets";

/** One number as a small linked chip; zero is quiet, a problem is coloured. */
function Stat({ label, value, tone = "gray", to, hint }) {
  const n = value ?? 0;
  const tones = { red: "border-[#FECDCA] bg-[#FEF3F2] text-[#B42318]", amber: "border-[#FEDF89] bg-[#FFFAEB] text-[#B54708]",
    gray: "border-[#EAECF0] bg-white text-[#344054]" };
  const cls = `inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-xs transition hover:border-[#84ADFF] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF] ${n ? tones[tone] : "border-[#F2F4F7] bg-white text-[#98A2B3]"}`;
  return (
    <Link to={to} className={cls} title={hint}>
      <b className="font-black tabular-nums">{n.toLocaleString("bn-BD")}</b>{label}
    </Link>
  );
}

export default function KnowledgeDashboard() {
  const [d, setD] = useState(null);
  const [error, setError] = useState("");
  const load = useCallback(() => { setError(""); kbDashboard().then(({ data }) => setD(data)).catch(() => setError("লোড হয়নি")); }, []);
  useEffect(() => { load(); }, [load]);
  if (error) return <ErrorBox onRetry={load}>{error}</ErrorBox>;
  if (!d) return <Loading />;
  const q = d.qa;
  const attention = q.expired + q.review_overdue + q.pending + q.conflicts + q.index_failed + d.variables.stale + d.variables.missing;
  const problems = [
    ["মেয়াদ শেষ", q.expired, "red", `${ITEMS}&flag=expired`, "AI ব্যবহার করছে না"],
    ["যাচাই বাকি", q.review_overdue, "amber", `${ITEMS}&flag=review_overdue`],
    ["অনুমোদন বাকি", q.pending, "amber", `${ITEMS}&flag=pending`],
    ["পরস্পরবিরোধী", q.conflicts, "red", `${ITEMS}&flag=conflicts`, "একই প্রশ্ন, ভিন্ন উত্তর"],
    ["পুরনো ভেরিয়েবল", d.variables.stale, "amber", VARS, "AI মানটি বলছে না"],
    ["মানহীন ভেরিয়েবল", d.variables.missing, "red", VARS],
    ["ইনডেক্স ব্যর্থ", q.index_failed, "red", `${ITEMS}&flag=index_failed`],
    ["একই প্রশ্ন দুবার", q.duplicates, "amber", `${ITEMS}&flag=duplicates`],
    ["শিট যাচাই বাকি", d.sheets?.review_overdue, "amber", SHEETS],
  ].filter((p) => p[1]);
  return (
    <div className="space-y-3">
      <div className={`flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border px-3 py-2 ${attention ? "border-[#FEDF89] bg-[#FFFAEB]" : "border-[#ABEFC6] bg-[#ECFDF3]"}`}>
        <p className="text-sm font-bold text-[#101828]">{attention ? `${attention.toLocaleString("bn-BD")}টি জিনিস দেখা দরকার` : "সব ঠিক আছে, দেখার মতো কিছু বাকি নেই"}</p>
        <p className="text-xs text-[#475467]">AI এখন {q.used_by_ai.toLocaleString("bn-BD")}টি তথ্য ব্যবহার করছে, গত ৭ দিনে {d.changes_7d.toLocaleString("bn-BD")}টি পরিবর্তন</p>
      </div>
      {problems.length > 0 && (
        <section aria-labelledby="kb-now">
          <h2 id="kb-now" className="mb-1.5 text-xs font-bold text-[#344054]">এখনই দেখুন</h2>
          <div className="flex flex-wrap gap-1.5">{problems.map(([l, v, t, to, h]) => <Stat key={l} label={l} value={v} tone={t} to={to} hint={h} />)}</div>
        </section>
      )}
      <section aria-labelledby="kb-all">
        <h2 id="kb-all" className="mb-1.5 text-xs font-bold text-[#344054]">যা আছে</h2>
        <div className="flex flex-wrap gap-1.5">
          <Stat label="মোট তথ্য" value={q.total} to={ITEMS} />
          <Stat label="স্থির" value={q.static} to={`${ITEMS}&data_class=static`} hint="প্রায় কখনো বদলায় না" />
          <Stat label="মাঝে মাঝে বদলায়" value={q.slow} to={`${ITEMS}&data_class=slow`} hint="সপ্তাহ / মাসে" />
          <Stat label="ভেরিয়েবল" value={d.variables.total} to={VARS} hint="রোজ বদলায়" />
          <Stat label={`শিট (${(d.sheets?.rows ?? 0).toLocaleString("bn-BD")} সারি)`} value={d.sheets?.total} to={SHEETS} />
          <Stat label="কখনো যাচাই হয়নি" value={q.never_reviewed} to={`${ITEMS}&flag=never_reviewed`} />
          <Stat label="AI ব্যবহার করছে না" value={q.disabled} to={`${ITEMS}&flag=disabled`} />
          <Stat label="মুছে ফেলা" value={q.deleted} to={`${ITEMS}&deleted=1`} hint="ফেরানো যায়" />
          <Stat label="এখনো শুরু হয়নি" value={q.not_yet} to={`${ITEMS}&flag=not_yet`} />
        </div>
      </section>
      {d.duplicate_groups?.length > 0 && (
        <section aria-labelledby="kb-dup" className="rounded-xl border border-[#EAECF0] bg-white">
          <h2 id="kb-dup" className="border-b border-[#EAECF0] px-4 py-2.5 text-sm font-bold text-[#101828]">একই প্রশ্ন একাধিকবার</h2>
          <ul className="divide-y divide-[#F2F4F7]">
            {d.duplicate_groups.slice(0, 10).map((g) => (
              <li key={g.ids.join("-")} className="flex flex-wrap items-center gap-2 px-4 py-2 text-xs">
                <span className={`rounded-full px-2 py-0.5 font-bold ${g.conflict ? "bg-[#FEF3F2] text-[#B42318]" : "bg-[#FFFAEB] text-[#B54708]"}`}>{g.conflict ? "ভিন্ন উত্তর" : "একই উত্তর"}</span>
                <span className="min-w-0 flex-1 truncate font-semibold text-[#101828]">{g.question}</span>
                <span className="text-[#667085]">{g.ids.map((i) => `#${i}`).join(", ")}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
