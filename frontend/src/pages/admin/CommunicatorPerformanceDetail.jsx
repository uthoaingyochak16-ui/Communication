// frontend/src/pages/admin/ExecutivePerformanceDetail.jsx — new file
import { formatSeconds } from "../../utils/duration.js";
import { useBackTo } from "../../hooks/useAppHistory.js";
import { useAdminPageTitle } from "../../components/AdminPageTitleContext.jsx";
import { useEffect, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { getPerfSummary, getPerfTrend, getPerfPoints, listCommunications, listFeedback, giveFeedback } from "../../api/guest.js";
import PerformanceDocumentationModal from "../../components/PerformanceDocumentationModal.jsx";
import PerformanceCharts, { CATEGORY_LABELS } from "../../components/PerformanceCharts.jsx";
import PerformancePeriodFilter, { defaultAnchor, performanceRangeParams } from "../../components/PerformancePeriodFilter.jsx";
import { useRealtimeRefresh } from "../../realtime/RealtimeContext.jsx";
import { formatDate, formatDateTime } from "../../utils/format.js";
import useStages from "../../hooks/useStages.js";

export default function ExecutivePerformanceDetail({ onLoggedOut }) {
  const { userId } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const { stages } = useStages();
  const backTo = useBackTo();
  const [period, setPeriod] = useState("weekly");
  const [anchor, setAnchor] = useState(() => {
    const from = searchParams.get("from"), to = searchParams.get("to");
    return /^\d{4}-\d{2}-\d{2}$/.test(from || "") && /^\d{4}-\d{2}-\d{2}$/.test(to || "") && from <= to ? { from, to } : defaultAnchor();
  });
  const [summary, setSummary] = useState(null);
  const [trend, setTrend] = useState([]);
  const [comms, setComms] = useState([]);
  const [feedbackList, setFeedbackList] = useState([]);
  const [newFeedback, setNewFeedback] = useState("");
  const [points, setPoints] = useState(null);
  const [showDocumentation, setShowDocumentation] = useState(false);
  useAdminPageTitle(summary?.name || null);

  function load() {
    const params = performanceRangeParams(period, anchor);
    getPerfSummary({ ...params, user_id: userId }).then((r) => setSummary(r.data)).catch((err) => { if (err.response?.status === 401) onLoggedOut(); });
    getPerfTrend({ start: params.start, end: params.end, user_id: userId }).then((r) => setTrend(r.data)).catch(() => {});
    listCommunications().then((r) => setComms(r.data.filter((c) => c.executive_id === userId).slice(0, 20)));
    listFeedback(userId).then((r) => setFeedbackList(r.data));
    getPerfPoints({ ...params, user_id: userId }).then((r) => setPoints(r.data)).catch(() => {});
  }
  useEffect(load, [period, anchor, userId]); // eslint-disable-line react-hooks/exhaustive-deps
  useRealtimeRefresh(
    ["tasks", "users", "call_logs", "customer_communications", "executive_targets", "admin_performance_feedback"],
    load,
  );

  async function submitFeedback() {
    if (!newFeedback.trim()) return;
    await giveFeedback(userId, newFeedback.trim());
    setNewFeedback("");
    listFeedback(userId).then((r) => setFeedbackList(r.data));
  }

  if (!summary) return <div className="p-10 text-center text-sm text-[#667085]">লোড হচ্ছে…</div>;

  return (
    <div className="mx-auto max-w-6xl px-3 py-3">
      <button onClick={() => backTo("/admin/performance")} className="back-button mb-4">সব বাণীবাহক</button>

      <div className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#E4E7EC] bg-white p-5">
        <div>
          <div className="mt-1 text-xs text-[#98A2B3]">
            {summary.status === "online" ? "● সক্রিয়" : `শেষ সক্রিয়: ${summary.last_active ? formatDateTime(summary.last_active) : "—"}`}
          </div>
        </div>
        <div className="flex max-w-full flex-wrap items-center gap-2">
          <button onClick={() => setShowDocumentation(true)} className="rounded-lg border border-[#D0D5DD] bg-white px-3 py-2 text-xs font-semibold text-[#344054] hover:border-[#2554C7] hover:text-[#2554C7]">
            নির্দেশিকা
          </button>
          <PerformancePeriodFilter
            period={period}
            anchor={anchor}
            onChange={(nextPeriod, nextAnchor) => {
              setPeriod(nextPeriod);
              setAnchor(nextAnchor);
              setSearchParams({ from: nextAnchor.from, to: nextAnchor.to }, { replace: true });
            }}
          />
        </div>
      </div>

      <PerformanceCharts summary={summary} trend={trend} />

      <section className="mb-5 mt-4 rounded-xl border border-[#E4E7EC] bg-[#F5F8FF] p-3 sm:p-5">
        <h2 className="mb-1 text-base font-extrabold text-[#101828]">পারফরম্যান্সের সব হিসাব</h2>
        <p className="mb-4 text-xs text-[#667085]">{formatDate(anchor.from)} – {formatDate(anchor.to)} · তালিকার একই সময়সীমার হিসাব</p>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
          <Stat label="অবস্থা" value={{ online: "সক্রিয়", idle: "আইডল", offline: "অফলাইন" }[summary.status] || "অফলাইন"} />
          <Stat label="সক্রিয় সময়" value={formatSeconds(summary.active_seconds ?? (summary.active_hours || 0) * 3600)} />
          <Stat label="কলের সময়" value={formatSeconds(summary.contact_seconds ?? (summary.total_contact_minutes || 0) * 60)} />
          <Stat label="সম্পন্ন করণীয়" value={summary.completed_tasks ?? 0} />
          <Stat label="পয়েন্ট" value={summary.total_points ?? 0} />
          <Stat label="স্কোর" value={summary.performance_score ?? 0} />
          <Stat label="পারফরম্যান্সের মান" value={CATEGORY_LABELS[summary.performance_category] || summary.performance_category} />
          <Stat label="মোট কল / রিসিভ" value={`${summary.calls_total || 0} / ${summary.calls_received || 0}`} />
        </div>
        <h3 className="mb-3 mt-5 text-sm font-bold text-[#17368F]">স্টেজ অনুযায়ী সম্পন্ন করণীয়</h3>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
          {[...new Set([...stages, ...Object.keys(summary.stage_counts || {})])].map((stage) => <Stat key={stage} label={stage} value={summary.stage_counts?.[stage] ?? 0} />)}
        </div>
      </section>

      <div className="mb-5 grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-6">
        <Stat label="স্কোর" value={`${summary.performance_score} (${CATEGORY_LABELS[summary.performance_category] || summary.performance_category})`} />
        <Stat label="লক্ষ্যভিত্তিক পয়েন্ট / সম্ভাব্য পয়েন্ট" value={`${points?.points_earned ?? summary.total_points} / ${points?.points_possible ?? 100}`} />
        <Stat label="সক্রিয় সময়" value={formatSeconds(summary.active_seconds ?? (summary.active_hours || 0) * 3600)} />
        <Stat label="যোগাযোগ (কল) সময়" value={formatSeconds(summary.contact_seconds ?? (summary.total_contact_minutes || 0) * 60)} />
        <Stat label="সম্পন্ন করণীয়" value={summary.completed_tasks} />
        <Stat label="যোগাযোগ" value={`${summary.total_contacted} (${summary.unique_contacted} জন আলাদা)`} />
        <Stat label="Interested" value={`${summary.interested} (${summary.interest_conversion_rate}%)`} />
        <Stat label="যোগদান" value={`${summary.joined} (${summary.join_conversion_rate}%)`} />
        <Stat label="গ্র্যাজুয়েট" value={`${summary.graduated} (${summary.graduation_conversion_rate}%)`} />
        <Stat label="ফলোআপের হার" value={`${summary.followup_completion_rate}%`} />
        <Stat label="সাড়ার হার" value={`${summary.response_rate}%`} />
        <Stat label="গড় কলের সময়" value={formatSeconds((summary.avg_duration_minutes || 0) * 60)} />
        <Stat label="No Response" value={summary.no_response} />
      </div>

      <div className="mb-5 border border-[#E4E7EC] bg-white p-5">
        <div className="mb-3 text-sm font-bold text-[#101828]">সাম্প্রতিক যোগাযোগ</div>
        {comms.length === 0 ? <div className="py-4 text-center text-xs text-[#98A2B3]">কোনো যোগাযোগ নেই।</div> : (
          <div className="flex flex-col gap-2">
            {comms.map((c) => (
              <div key={c.id} className="flex items-center justify-between rounded-lg border border-[#E4E7EC] px-3 py-2 text-xs">
                <span className="font-semibold text-[#101828]">{c.method} — {c.outcome}</span>
                <span className="text-[#98A2B3]">{formatDate(c.communication_at)}</span>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="rounded-xl border border-[#E4E7EC] bg-white p-5">
        <div className="mb-3 text-sm font-bold text-[#101828]">এডমিনের মতামত</div>
        <div className="mb-3 flex flex-col gap-2">
          {feedbackList.map((f) => (
            <div key={f.id} className="rounded-lg bg-slate-50 px-3 py-2 text-xs text-[#344054]">
              {f.feedback}
              <div className="mt-1 text-[10px] text-[#98A2B3]">{formatDate(f.created_at)}</div>
            </div>
          ))}
        </div>
        <div className="flex gap-2">
          <input className="input flex-1" placeholder="মতামত লিখুন…" value={newFeedback} onChange={(e) => setNewFeedback(e.target.value)} />
          <button onClick={submitFeedback} className="rounded-full bg-[#027A48] px-4 py-2 text-xs font-bold text-white">পাঠান</button>
        </div>
      </div>

      <PerformanceDocumentationModal open={showDocumentation} onClose={() => setShowDocumentation(false)} canEdit />

      <style>{`.input{width:100%;border:1px solid #E4E7EC;border-radius:8px;padding:8px 11px;font-size:13px;outline:none}.input:focus{border-color:#2554C7;box-shadow:0 0 0 3px #EEF4FF}`}</style>
    </div>
  );
}

function Stat({ label, value }) {
  return (
    <div className="min-w-0 rounded-lg border border-[#E4E7EC] bg-white px-3 py-3">
      <div className="mb-1 break-words text-sm font-bold leading-normal text-[#667085]">{label}</div>
      <div className="break-words font-display text-lg font-black leading-normal text-[#101828]">{value}</div>
    </div>
  );
}
