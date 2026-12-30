// frontend/src/pages/admin/MyPerformancePage.jsx — new file (executive self-view)
import { formatSeconds } from "../../utils/duration.js";
import { useEffect, useState } from "react";
import { getPerfSummary, getPerfPoints } from "../../api/guest.js";
import PerformanceDocumentationModal from "../../components/PerformanceDocumentationModal.jsx";
import { CATEGORY_LABELS } from "../../components/PerformanceCharts.jsx";
import MyOverviewCards from "./MyOverviewCards.jsx";
import PerformancePeriodFilter, { defaultAnchor, performanceRangeParams } from "../../components/PerformancePeriodFilter.jsx";
import { useRealtimeRefresh } from "../../realtime/RealtimeContext.jsx";
import BannerSlideshow from "../../components/banners/BannerSlideshow.jsx";

export default function MyPerformancePage({ onLoggedOut, embedded = false }) {
  const [period, setPeriod] = useState("weekly");
  const [anchor, setAnchor] = useState(() => defaultAnchor("weekly"));
  const [summary, setSummary] = useState(null);
  const [showDocumentation, setShowDocumentation] = useState(false);
  const [points, setPoints] = useState(null);

  useEffect(() => {
    const params = performanceRangeParams(period, anchor);
    getPerfSummary(params).then((r) => setSummary(r.data)).catch((err) => { if (err.response?.status === 401) onLoggedOut(); });
    getPerfPoints(params).then((r) => setPoints(r.data)).catch(() => {});
  }, [period, anchor, onLoggedOut]);

  useRealtimeRefresh(
    ["tasks", "call_logs", "customer_communications", "executive_targets", "admin_performance_feedback"],
    () => {
      const params = performanceRangeParams(period, anchor);
      getPerfSummary(params).then((r) => setSummary(r.data));
    },
  );

  if (!summary) return <div className={`text-center text-sm text-[#667085] ${embedded ? "px-3 py-8" : "p-10"}`}>লোড হচ্ছে…</div>;

  return (
    <section className={`mx-auto w-full max-w-6xl px-3 py-3 ${embedded ? "border-t border-[#E4E7EC]" : ""}`}>
      {/* banners (Settings → ব্যানার), one at a time — this is the communicator's front page */}
      {!embedded && <BannerSlideshow className="mb-4 hidden md:block" />}
      <div className="mb-6 flex flex-wrap items-center gap-3">
        {embedded && <h2 className="font-display text-base font-black text-[#101828]">আমার পারফরম্যান্স</h2>}
        <div className="flex items-center">
          <PerformancePeriodFilter
            period={period}
            anchor={anchor}
            allowedPeriods={["daily", "weekly", "monthly", "yearly"]}
            onChange={(nextPeriod, nextAnchor) => {
              setPeriod(nextPeriod);
              setAnchor(nextAnchor);
            }}
          />
        </div>
        <button onClick={() => setShowDocumentation(true)} className="ml-auto rounded-lg border border-[#D0D5DD] bg-white px-3 py-2 text-xs font-semibold text-[#344054] hover:border-[#2554C7] hover:text-[#2554C7]">
          নির্দেশিকা
        </button>
      </div>

      {/* the "কাজের সময়" chart was removed (user, 19 Dec 2026); the person's own পরামর্শ / লিড সোর্স / করণীয় instead */}
      {!embedded && <MyOverviewCards range={anchor} onLoggedOut={onLoggedOut} />}

      <div className="mb-5 grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-8">
        <Stat label="স্কোর" value={summary.performance_score} sub={CATEGORY_LABELS[summary.performance_category] || summary.performance_category} />
        <Stat label="পয়েন্ট" value={`${points?.points_earned ?? summary.total_points} / ${points?.points_possible ?? 100}`} />
        <Stat label="যোগাযোগ" value={summary.total_contacted} />
        <Stat label="Interested" value={summary.interested} />
        <Stat label="ফলোআপ সম্পন্ন" value={`${summary.followup_completion_rate}%`} />
        <Stat label="সক্রিয় সময়" value={formatSeconds(summary.active_seconds ?? (summary.active_hours || 0) * 3600)} />
        <Stat label="সম্পন্ন করণীয়" value={summary.completed_tasks} />
        <Stat label="যোগদান" value={summary.joined} />
      </div>

      <div className="rounded-xl border border-[#E4E7EC] bg-white p-5 text-xs text-[#667085]">
        নিজের পারফরম্যান্সের বিস্তারিত ইতিহাস দেখতে এডমিনের সাথে যোগাযোগ করুন। এখানে শুধু আপনার নিজের তথ্য দেখা যায় — অন্য কোনো বাণীবাহকের তথ্য এখানে দেখা যায় না।
      </div>

      <PerformanceDocumentationModal open={showDocumentation} onClose={() => setShowDocumentation(false)} />
    </section>
  );
}

function Stat({ label, value, sub }) {
  return (
    <div className="rounded-lg border border-[#E4E7EC] bg-white px-3 py-2.5">
      <div className="font-display text-lg font-black text-[#2554C7]">{value}</div>
      <div className="mt-1 text-[11px] font-semibold text-[#667085]">{label}{sub ? ` · ${sub}` : ""}</div>
    </div>
  );
}
