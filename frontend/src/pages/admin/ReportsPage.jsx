import { useCallback, useEffect, useRef, useState } from "react";
import GrowingText from "../../components/GrowingText.jsx";
import { Link, useLocation } from "react-router-dom";
import useUrlState from "../../hooks/useUrlState.js";
import { createReport, getMyReports, getReport, getReportAutoDraft, getReportDraft, getReportPrefill, listAllReports, listReportGroups, saveReportDraft, updateReport } from "../../api/guest.js";
import guest from "../../api/guest.js";
import { useRealtimeRefresh } from "../../realtime/RealtimeContext.jsx";
import { useAdminPageTitle } from "../../components/AdminPageTitleContext.jsx";
import PeriodRangeFilter from "../../components/PeriodRangeFilter.jsx";
import LiveSearch from "../../components/LiveSearch.jsx";
import FilterPopover, { FilterField } from "../../components/FilterPopover.jsx";
import { localDate } from "../../utils/localTime.js";
import { ExtraFieldsForm, ExtraFieldsView, StageCountsForm, useReportFields } from "./reportExtraFields.jsx";
import {
  InfoIcon, PhoneIcon, HistoryIcon, ClipboardIcon, PlusIcon, LoaderIcon,
} from "../../components/Icons.jsx";
import { formatClock, formatDate, formatDateTime, formatTime } from "../../utils/format.js";
import DateInput from "../../components/DateInput.jsx";
import { formatSeconds } from "../../utils/duration.js";
import ReportCallSummaries from "./reportCallSummaries.jsx";

const submitFeedback = (reportId, feedback) =>
  guest.patch(`/api/reports/${reportId}/feedback`, { admin_feedback: feedback });
// the owner has the feedback on screen: reviewers see "মতামত দেখেছেন" in their list
const markFeedbackSeen = (reportId) => guest.post(`/api/reports/${reportId}/feedback/seen`);
const feedbackUnseen = (report) => Boolean(report?.admin_feedback && !report.feedback_seen_at);

/** "মতামত দেওয়া" list: did the report's owner open the feedback? */
function FeedbackSeenChip({ report, compact = false }) {
  if (!report?.admin_feedback) return null;
  const seen = Boolean(report.feedback_seen_at);
  return (
    <span title={seen ? `রিপোর্টদাতা মতামত দেখেছেন · ${formatDateTime(report.feedback_seen_at)}` : "রিপোর্টদাতা এখনো মতামত দেখেননি"}
      className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-[10px] font-bold ${seen ? "bg-sky-100 text-sky-800" : "bg-slate-100 text-slate-500"}`}>
      <i className={`ti ${seen ? "ti-checks" : "ti-check"}`} aria-hidden="true" />
      {seen ? (compact ? "দেখেছেন" : "মতামত দেখেছেন") : (compact ? "দেখেননি" : "মতামত দেখেননি")}
    </span>
  );
}

const REPORT_CHUNK = 30;

// submit_kind: manual | auto (submitted for the person at 12:00am from their work + draft) | absent (no work, no report)
const KIND_CHIP = {
  auto: { label: "স্বয়ংক্রিয় জমা", badge: "bg-sky-100 text-sky-800", title: "রাত ১২টায় কাজের হিসাব ও খসড়া থেকে নিজে জমা হয়েছে" },
  absent: { label: "অনুপস্থিত", badge: "bg-rose-100 text-rose-800", title: "এই দিন কোনো কাজ বা রিপোর্ট পাওয়া যায়নি" },
};
// the owner edits their own submitted report (manual or 12:00am auto); an "absent" day has nothing to edit
const canEditReport = (report, user) => Boolean(report && user && report.executive_id === user.id && report.submit_kind !== "absent");
function EditReportButton({ onClick }) {
  return (
    <button type="button" onClick={onClick}
      className="flex items-center gap-1 rounded-lg border border-indigo-200 bg-indigo-50 px-3 py-2 text-xs font-bold text-indigo-700 hover:bg-indigo-100">
      <i className="ti ti-edit" aria-hidden="true" /> সম্পাদনা করুন
    </button>
  );
}

function KindChip({ kind }) {
  const chip = KIND_CHIP[kind];
  if (!chip) return null;
  return <span title={chip.title} className={`inline-flex whitespace-nowrap rounded-full px-2 py-0.5 text-[10px] font-bold ${chip.badge}`}>{chip.label}</span>;
}

// রিপোর্ট → দৈনিক পরিবর্তন (ActivityPage): what changed on each day, in this person's own scope
function ActivityLink() {
  return (
    <Link to="/admin/activity"
      aria-label="দৈনিক পরিবর্তন"
      title="দৈনিক পরিবর্তন"
      className="ml-auto flex h-[38px] w-[38px] shrink-0 items-center justify-center rounded-lg border border-slate-200 bg-white text-base text-slate-600 hover:bg-slate-50">
      <i className="ti ti-history" aria-hidden="true" />
    </Link>
  );
}

// daily call counts (as the report form had before): per guest type, received / not received
const GUEST_TYPES = [["promaster", "প্রো-মাস্টার"], ["graduate", "গ্র্যাজুয়েট"], ["associate", "অ্যাসোসিয়েট"], ["brandnew", "নিউ"]];
const EMPTY_COUNTS = Object.fromEntries(GUEST_TYPES.flatMap(([k]) => [[`received_${k}`, ""], [`notreceived_${k}`, ""]]));

/** "স্বয়ংক্রিয় খসড়া": exactly what 12:00am would submit for the day (the saved draft + the system's numbers). */
function AutoDraftDialog({ date, onClose, onOpenForm }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let cancelled = false;
    getReportAutoDraft(date).then(({ data: body }) => { if (!cancelled) setData(body); })
      .catch((err) => { if (!cancelled) setError(err.response?.data?.detail || "স্বয়ংক্রিয় খসড়া আনা যায়নি।"); });
    return () => { cancelled = true; };
  }, [date]);
  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  let status = "";
  let tone = "border-sky-200 bg-sky-50 text-sky-800";
  if (data?.existing_report_id) {
    status = data.existing_kind === "absent" ? "এই দিন অনুপস্থিত গণ্য হয়েছে।" : "এই দিনের রিপোর্ট জমা হয়ে গেছে — নিচে শুধু সিস্টেমের হিসাব দেখানো হচ্ছে।";
    tone = "border-slate-200 bg-slate-50 text-slate-700";
  } else if (data && !data.auto_submit_on) {
    status = "স্বয়ংক্রিয় জমা এখন বন্ধ — নিজে জমা না দিলে রিপোর্ট যাবে না।";
    tone = "border-amber-200 bg-amber-50 text-amber-800";
  } else if (data?.will_submit) {
    status = "নিজে জমা না দিলে রাত ১২টায় ঠিক এই রিপোর্টটি জমা হবে (শেষ সংরক্ষিত খসড়া + সিস্টেমের হিসাব)।";
  } else if (data) {
    status = "এখনো কোনো কাজ পাওয়া যায়নি — এভাবে থাকলে রাত ১২টায় এই দিন অনুপস্থিত গণ্য হবে।";
    tone = "border-amber-200 bg-amber-50 text-amber-800";
  }
  return (
    <div role="dialog" aria-modal="true" aria-label="স্বয়ংক্রিয় খসড়া" onClick={onClose}
      className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/40 p-2 sm:p-6">
      <div className="w-full max-w-4xl rounded-2xl bg-white p-3 shadow-xl sm:p-5" onClick={(e) => e.stopPropagation()}>
        <div className="mb-3 flex items-start justify-between gap-3">
          <div>
            <h2 className="text-base font-bold text-slate-900"><i className="ti ti-bolt mr-1 text-emerald-600" aria-hidden="true" />স্বয়ংক্রিয় খসড়া — {formatDate(date)}</h2>
            <p className="mt-0.5 text-xs text-slate-500">সিস্টেম যা নিজে গুনেছে আর আপনি যা লিখেছেন — মিলিয়ে তৈরি।</p>
          </div>
          <button type="button" onClick={onClose} aria-label="বন্ধ করুন" className="rounded-lg px-2 text-xl font-bold text-slate-500 hover:bg-slate-100">×</button>
        </div>
        {!data && !error && <div className="flex items-center gap-2 py-10 text-sm text-slate-500"><LoaderIcon className="h-4 w-4 animate-spin" /> লোড হচ্ছে…</div>}
        {error && <div role="alert" className="rounded-xl bg-rose-50 p-3 text-xs text-rose-600">{error}</div>}
        {data && (
          <>
            <div role="status" className={`mb-3 rounded-xl border p-3 text-xs font-semibold ${tone}`}>{status}</div>
            <ReportCard r={data.report} />
            <div className="mt-4 flex flex-wrap justify-end gap-2">
              <button type="button" onClick={onClose} className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-bold text-slate-600">বন্ধ করুন</button>
              {onOpenForm && !data.existing_report_id && (
                <button type="button" onClick={onOpenForm} className="rounded-lg bg-[#2554C7] px-4 py-2 text-sm font-bold text-white">
                  ফর্মে দেখে নিশ্চিত করুন
                </button>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
}

function CallCountsView({ r }) {
  const total = (prefix) => GUEST_TYPES.reduce((sum, [k]) => sum + Number(r[`${prefix}_${k}`] || 0), 0);
  if (!total("received") && !total("notreceived")) return null;
  return (
    <div className="mt-3 border-t border-slate-100 pt-2">
      <p className="mb-1 text-[10px] font-bold text-slate-600">দৈনিক কল হিসাব</p>
      <table className="w-full text-[11px]">
        <thead><tr className="text-slate-600"><th className="text-left font-bold"></th><th className="text-right font-bold">রিসিভ</th><th className="text-right font-bold">রিসিভ হয়নি</th></tr></thead>
        <tbody>
          {GUEST_TYPES.map(([k, label]) => (
            <tr key={k} className="border-t border-slate-50"><td className="py-0.5 font-bold text-slate-600">{label}</td>
              <td className="text-right font-bold text-emerald-700">{r[`received_${k}`] || 0}</td>
              <td className="text-right font-bold text-rose-600">{r[`notreceived_${k}`] || 0}</td></tr>
          ))}
          <tr className="border-t border-slate-200 font-black"><td className="py-0.5">মোট</td><td className="text-right text-emerald-700">{total("received")}</td><td className="text-right text-rose-600">{total("notreceived")}</td></tr>
        </tbody>
      </table>
    </div>
  );
}

/** Search box: every word must appear in the report (purpose, program, communicator, group, centre, date …). */
function matchesSearch(report, term) {
  const words = String(term || "").toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return true;
  const hay = [report.purpose, report.specific_program, report.executive_name, report.group_name, report.center,
    report.designation, report.mobile, report.contact_target, report.report_date ? formatDate(report.report_date) : ""]
    .join(" ").toLowerCase();
  return words.every((w) => hay.includes(w));
}

function ReportPager({ page, setPage, total }) {
  const pages = Math.max(1, Math.ceil(total / REPORT_CHUNK));
  if (pages <= 1) return null; // one page only: no pager
  const from = page * REPORT_CHUNK + 1;
  const to = Math.min(total, (page + 1) * REPORT_CHUNK);
  const button = "rounded-lg bg-[#039855] px-3 py-1.5 text-xs font-bold text-white hover:bg-[#027A48] disabled:bg-slate-100 disabled:text-slate-400";
  // 30 reports a page; the next 30 on "পরের"
  return (
    <div className="mt-3 flex flex-wrap items-center justify-end gap-2">
      <span className="mr-auto text-xs text-slate-500">{from}–{to} / মোট {total}টি রিপোর্ট</span>
      <button className={button} disabled={page === 0} onClick={() => setPage((value) => Math.max(0, value - 1))}>‹ আগের</button>
      <span className="text-xs font-bold text-slate-600">পেজ {page + 1} / {pages}</span>
      <button className={button} disabled={page + 1 >= pages} onClick={() => setPage((value) => Math.min(pages - 1, value + 1))}>পরের ›</button>
    </div>
  );
}

// silent = a background (realtime) refresh: the list on screen stays as it is
// and is swapped once, when every page has arrived — no blank list, no jump
async function streamReportPages(request, versionRef, version, setRows, setLoading, onLoggedOut, silent = false) {
  let cursor;
  let first = true;
  const collected = [];
  try {
    do {
      const response = await request({ limit: REPORT_CHUNK, ...(cursor ? { cursor } : {}) });
      if (versionRef.current !== version) return;
      const chunk = Array.isArray(response.data) ? response.data : [];
      if (silent) {
        const known = new Set(collected.map((row) => row.id));
        collected.push(...chunk.filter((row) => !known.has(row.id)));
      } else {
        setRows((current) => {
          if (first) return chunk;
          const known = new Set(current.map((row) => row.id));
          return [...current, ...chunk.filter((row) => !known.has(row.id))];
        });
        if (first) setLoading(false);
      }
      first = false;
      cursor = response.headers?.["x-next-cursor"] || "";
      // Yield between chunks so React can paint each available page immediately.
      if (cursor) await new Promise((resolve) => window.setTimeout(resolve, 0));
    } while (cursor && versionRef.current === version);
    if (silent && versionRef.current === version) setRows(collected);
  } catch (error) {
    if (error.response?.status === 401 && typeof onLoggedOut === "function") onLoggedOut();
  } finally {
    if (versionRef.current === version) setLoading(false);
  }
}

export default function ReportsPage({ currentUser, onLoggedOut }) {
  const canReview = !currentUser?.is_super_admin && currentUser?.effective_permissions?.includes("reports.feedback");
  return currentUser?.is_super_admin || canReview
    ? <AdminReports currentUser={currentUser} onLoggedOut={onLoggedOut} readOnly={Boolean(currentUser?.is_super_admin)} />
    : <ExecutiveReports currentUser={currentUser} onLoggedOut={onLoggedOut} />;
}

/* ══════════════════════════════════════════
   EXECUTIVE VIEW
══════════════════════════════════════════ */
/** ?r=<id> (e.g. from a notification) for a report that is not in the loaded
 *  list (another group filter, still loading): fetched on its own. */
function useLinkedReport(selectedId, rows) {
  const [linked, setLinked] = useState(null);
  const inList = rows.some((item) => String(item.id) === String(selectedId));
  useEffect(() => {
    if (!selectedId || inList) { setLinked(null); return undefined; }
    let cancelled = false;
    getReport(selectedId).then((res) => { if (!cancelled) setLinked(res.data); }).catch(() => { if (!cancelled) setLinked(null); });
    return () => { cancelled = true; };
  }, [selectedId, inList]);
  return linked && String(linked.id) === String(selectedId) ? linked : null;
}

function ExecutiveReports({ currentUser, onLoggedOut }) {
  // view / open report / tab live in the URL: Back & Forward step through them
  const [view, setView] = useUrlState("view", "list", ["list", "form", "detail"]); // list | form | detail
  const [reports, setReports] = useState([]);
  const [selectedId] = useUrlState("r", "");
  const linked = useLinkedReport(selectedId, reports);
  const reportsForList = reports.filter((report) => report.submit_kind !== "absent");
  const selected = reportsForList.find((item) => String(item.id) === String(selectedId))
    || (linked?.submit_kind === "absent" ? null : linked);
  const [loading, setLoading] = useState(true);
  const loadVersion = useRef(0);
  const logoutRef = useRef(onLoggedOut);
  logoutRef.current = onLoggedOut;
  const [activeTab, setActiveTab] = useUrlState("rt", "report", ["report", "feedback"]); // report | feedback
  const [filterRange, setFilterRange] = useState({ dateFrom: "", dateTo: "" });
  const [minePeriodKey, setMinePeriodKey] = useState(0);
  const [reportPage, setReportPage] = useState(0);
  const [mineSearch, setMineSearch] = useState("");
  const [editing, setEditing] = useState(null); // a submitted report being edited
  const [autoDraftOpen, setAutoDraftOpen] = useState(false);
  useEffect(() => { setReportPage(0); }, [filterRange.dateFrom, filterRange.dateTo, mineSearch]);

  const fetchReports = useCallback((silent = false) => {
    const version = ++loadVersion.current;
    if (!silent) setLoading(true);
    return streamReportPages(getMyReports, loadVersion, version, setReports, setLoading, logoutRef.current, silent);
  }, []);

  useEffect(() => {
    fetchReports();
    return () => { loadVersion.current += 1; };
  }, [fetchReports]);
  useRealtimeRefresh(["reports", "report_feedbacks"], () => fetchReports(true));

  function openDetail(r) {
    setView("detail", { extra: { r: r.id, rt: "" } });
    getReport(r.id).then((response) => setReports((rows) => rows.map((row) => row.id === r.id ? response.data : row))).catch(() => {});
  }

  const filteredReports = reportsForList.filter((report) =>
    matchesSearch(report, mineSearch) &&
    (!filterRange.dateFrom || report.report_date?.slice(0, 10) >= filterRange.dateFrom) &&
    (!filterRange.dateTo || report.report_date?.slice(0, 10) <= filterRange.dateTo)
  );
  const pagedReports = filteredReports.slice(reportPage * REPORT_CHUNK, (reportPage + 1) * REPORT_CHUNK);

  // the feedback tab is open with a feedback not yet marked seen: tell the server once
  const seenSent = useRef(new Set());
  const unseenId = view === "detail" && activeTab === "feedback" && feedbackUnseen(selected) ? selected.id : null;
  useEffect(() => {
    if (!unseenId) return;
    const key = `${unseenId}:${selected?.feedback_at || ""}`;
    if (seenSent.current.has(key)) return;
    seenSent.current.add(key);
    markFeedbackSeen(unseenId).then((response) => setReports((rows) => rows.map((row) => row.id === unseenId ? response.data : row))).catch(() => {});
  }, [unseenId, selected?.feedback_at]);

  if (editing) return (
    <SubmitForm currentUser={currentUser} onLoggedOut={onLoggedOut} editReport={editing}
      onSuccess={(r) => { setReports((p) => p.map((row) => (row.id === r.id ? r : row))); setEditing(null); }}
      onCancel={() => setEditing(null)} />
  );

  if (view === "form") return (
    <SubmitForm currentUser={currentUser} onLoggedOut={onLoggedOut}
      onSuccess={(r) => { setReports((p) => (p.some((row) => row.id === r.id) ? p.map((row) => (row.id === r.id ? r : row)) : [r, ...p])); setView("list", { replace: true }); }}
      onCancel={() => setView("list")} />
  );

  if (view === "detail" && selected) return (
    <div className="mx-auto max-w-4xl px-1 py-1 sm:px-3 sm:py-3">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <button onClick={() => setView("list", { extra: { r: "", rt: "" } })} className="back-button">
          ফিরে যান
        </button>
        {canEditReport(selected, currentUser) && <EditReportButton onClick={() => setEditing(selected)} />}
      </div>
      {/* Sub tabs */}
      <div className="mb-5 inline-flex gap-1 rounded-full bg-slate-100 p-1">
        {[["report", "রিপোর্ট"], ["feedback", "মতামত"]].map(([k, l]) => (
          <button key={k} onClick={() => setActiveTab(k)}
            className={`flex items-center gap-1.5 rounded-full px-4 py-2 text-xs font-bold transition-all ${activeTab === k ? "bg-white text-indigo-600 shadow-sm" : "text-slate-500 hover:text-slate-700"}`}>
            {l}
            {k === "feedback" && selected.admin_feedback && <span className="rounded-full bg-amber-400 px-1.5 py-0.5 text-[9px] text-white">1</span>}
          </button>
        ))}
      </div>
      {activeTab === "report" ? <ReportCard r={selected} /> : (
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          {selected.admin_feedback
            ? <div className="rounded-xl border border-amber-100 bg-amber-50/60 px-4 py-3">
                <div className="mb-1 text-[10px] font-bold text-amber-700">এডমিনের মতামত</div>
                <div className="text-sm text-slate-700">{selected.admin_feedback}</div>
              </div>
            : <div className="py-10 text-center text-sm text-slate-400">এখনো কোনো মতামত নেই।</div>}
        </div>
      )}
    </div>
  );

  return (
    <div className="w-full max-w-none py-1 sm:py-2">
      {/* top bar: ফিল্টার (date) · নতুন রিপোর্ট */}
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <LiveSearch className="min-w-[180px] flex-1 sm:max-w-sm" inputClassName="h-[38px] text-[13px]" value={mineSearch} onChange={setMineSearch}
          placeholder="উদ্দেশ্য, প্রোগ্রাম, সেন্টার, তারিখ দিয়ে খুঁজুন…" />
        <button type="button" onClick={() => setAutoDraftOpen(true)} title="আজ জমা না দিলে রাত ১২টায় যা জমা হবে"
          className="ml-auto flex items-center gap-1 rounded-lg border border-emerald-300 bg-emerald-50 px-3 py-2 text-xs font-bold text-emerald-800 hover:bg-emerald-100">
          <i className="ti ti-bolt" aria-hidden="true" /> আজকের স্বয়ংক্রিয় খসড়া
        </button>
        <button onClick={() => setView("form")}
          className="flex items-center gap-1 rounded-lg bg-indigo-600 px-3 py-2 text-xs font-bold text-white hover:bg-indigo-500">
          <PlusIcon className="h-3.5 w-3.5" /> নতুন রিপোর্ট
        </button>
        <FilterPopover activeCount={filterRange.dateFrom || filterRange.dateTo ? 1 : 0}
          onReset={() => { setFilterRange({ dateFrom: "", dateTo: "" }); setMinePeriodKey((k) => k + 1); }}>
          <FilterField label="রিপোর্টের তারিখ">
            <PeriodRangeFilter key={minePeriodKey} hideClear stacked onChange={setFilterRange} />
          </FilterField>
        </FilterPopover>
        <ActivityLink />
      </div>

      {loading && (
        <div className="flex items-center justify-center gap-2 py-14 text-sm font-semibold text-slate-500">
          <LoaderIcon className="h-4 w-4 animate-spin text-indigo-600" /> লোড হচ্ছে…
        </div>
      )}
      {!loading && reportsForList.length === 0 && (
        <div className="rounded-2xl border border-slate-200 bg-white py-16 text-center text-sm text-slate-400 shadow-sm">
          কোনো রিপোর্ট নেই। নতুন রিপোর্ট জমা দিন।
        </div>
      )}
      {!loading && reports.length > 0 && filteredReports.length === 0 && (
        <div className="rounded-2xl border border-slate-200 bg-white py-12 text-center text-sm text-slate-400 shadow-sm">
          নির্বাচিত তারিখে কোনো রিপোর্ট নেই।
        </div>
      )}

      {!loading && filteredReports.length > 0 && (
        <ReportTable
          reports={pagedReports}
          mode="executive"
          onOpen={openDetail}
          startIndex={reportPage * REPORT_CHUNK}
        />
      )}
      {!loading && <ReportPager page={reportPage} setPage={setReportPage} total={filteredReports.length} />}
      {autoDraftOpen && <AutoDraftDialog date={localDate()} onClose={() => setAutoDraftOpen(false)}
        onOpenForm={() => { setAutoDraftOpen(false); setView("form"); }} />}
      <style>{`
        .input { border: 1px solid #E2E8F0; border-radius: 10px; padding: 8px 11px; font-size: 12.5px; outline: none; background: #F8FAFC; transition: border-color .15s, box-shadow .15s, background .15s; }
        .input:focus { border-color: #A5B4FC; box-shadow: 0 0 0 3px #EEF2FF; background: #fff; }
      `}</style>
    </div>
  );
}

/* ══════════════════════════════════════════
   ADMIN VIEW
══════════════════════════════════════════ */
function AdminReports({ currentUser, onLoggedOut, readOnly = false }) {
  const [allReports, setAllReports] = useState([]);
  const [executives, setExecutives] = useState([]);
  const [groups, setGroups] = useState([]);
  const [groupsLoaded, setGroupsLoaded] = useState(false);
  const [filterGroup, setFilterGroup] = useState("");
  const [loading, setLoading] = useState(true);
  const loadVersion = useRef(0);
  const logoutRef = useRef(onLoggedOut);
  logoutRef.current = onLoggedOut;
  // all = reports still waiting for feedback (a column shows দেখা হয়েছে / হয়নি) · feedback = done
  const [tab, setTab] = useUrlState("tab", "all", ["all", "feedback", "summary"]);
  const [selectedId, setSelectedId] = useUrlState("r", "");
  const linked = useLinkedReport(selectedId, allReports);
  const reportsForList = allReports.filter((report) => report.submit_kind !== "absent");
  const selected = reportsForList.find((item) => String(item.id) === String(selectedId))
    || (linked?.submit_kind === "absent" ? null : linked);
  const setSelected = (r) => setSelectedId(r ? r.id : "");
  const [fbText, setFbText] = useState("");
  useEffect(() => {
    // back / forward onto a report: its feedback box shows that report's text
    setFbText(allReports.find((item) => String(item.id) === String(selectedId))?.admin_feedback || "");
  }, [selectedId]); // eslint-disable-line react-hooks/exhaustive-deps
  const [fbSaving, setFbSaving] = useState(false);
  const [filterExec, setFilterExec] = useState("");
  const [filterRange, setFilterRange] = useState({ dateFrom: "", dateTo: "" });
  const [periodKey, setPeriodKey] = useState(0);
  const reportFields = useReportFields();
  const [reportPage, setReportPage] = useState(0);
  // a reminder notification links to ?view=form: the form opens at once (reviewers submit their own report too)
  const [editingOwn, setEditingOwn] = useState(null);
  const [submittingOwnReport, setSubmittingOwnReport] = useState(() => !readOnly && new URLSearchParams(window.location.search).get("view") === "form");
  // the same link while this page is already open (the AI chat opens the form)
  const { search: urlSearch, key: urlKey } = useLocation();
  useEffect(() => {
    if (!readOnly && new URLSearchParams(urlSearch).get("view") === "form") setSubmittingOwnReport(true);
  }, [urlSearch, urlKey, readOnly]);
  const [search, setSearch] = useState("");
  useEffect(() => { setReportPage(0); }, [tab, filterExec, filterGroup, filterRange.dateFrom, filterRange.dateTo, search]);

  const fetchReports = useCallback((silent = false) => {
    const version = ++loadVersion.current;
    if (!silent) {
      setLoading(true);
      setAllReports([]);
    }
    const summaryRange = filterRange.dateFrom || filterRange.dateTo
      ? { ...(filterRange.dateFrom ? { date_from: filterRange.dateFrom } : {}), ...(filterRange.dateTo ? { date_to: filterRange.dateTo } : {}) }
      : { date_from: localDate(), date_to: localDate() };
    const request = (params) => listAllReports({ ...params, ...(filterGroup ? { group_id: filterGroup } : {}), ...(tab === "summary" ? { ...summaryRange, include_summary: true } : {}) });
    return streamReportPages(request, loadVersion, version, setAllReports, setLoading, logoutRef.current, silent || tab === "summary");
  }, [filterGroup, tab, filterRange.dateFrom, filterRange.dateTo]);

  useEffect(() => {
    let active = true;
    listReportGroups().then((response) => {
      if (!active) return;
      const available = response.data || [];
      setGroups(available);
      if (!readOnly && available.length) setFilterGroup(available[0].id);
    }).catch((error) => {
      if (error.response?.status === 401) logoutRef.current?.();
    }).finally(() => {
      if (active) setGroupsLoaded(true);
    });
    return () => { active = false; };
  }, [readOnly]);
  useEffect(() => {
    if (!groupsLoaded) return undefined;
    fetchReports();
    return () => { loadVersion.current += 1; };
  }, [fetchReports, groupsLoaded]);
  useRealtimeRefresh(["reports", "report_feedbacks"], () => fetchReports(true));
  useEffect(() => {
    const byId = new Map();
    for (const report of allReports) {
      if (report.submit_kind === "absent") continue;
      if (report.executive_id) byId.set(report.executive_id, { id: report.executive_id, name: report.executive_name || "" });
    }
    setExecutives([...byId.values()].sort((a, b) => a.name.localeCompare(b.name)));
  }, [allReports]);

  function openDetail(r) {
    // opening it marks it "দেখা হয়েছে" on the server (the response carries who / when)
    setSelected(r); setFbText(r.admin_feedback || "");
    getReport(r.id).then((response) => setAllReports((rows) => rows.map((row) => row.id === r.id ? response.data : row))).catch(() => {});
    // a reviewer's own report: its feedback is shown on this page, so they have seen it
    if (r.executive_id === currentUser?.id && feedbackUnseen(r)) {
      markFeedbackSeen(r.id).then((response) => setAllReports((rows) => rows.map((row) => row.id === r.id ? response.data : row))).catch(() => {});
    }
  }

  async function handleFeedback() {
    if (!fbText.trim() || !selected) return;
    setFbSaving(true);
    try {
      const res = await submitFeedback(selected.id, fbText.trim());
      const updated = res.data;
      setAllReports((p) => p.map((r) => r.id === updated.id ? updated : r));
    } finally { setFbSaving(false); }
  }

  const filtered = allReports.filter((r) => {
    if (!matchesSearch(r, search)) return false;
    if (filterExec && r.executive_id !== filterExec) return false;
    if (filterGroup && r.group_id !== filterGroup) return false;
    const reportDate = r.report_date?.slice(0, 10) || "";
    if (filterRange.dateFrom && reportDate < filterRange.dateFrom) return false;
    if (filterRange.dateTo && reportDate > filterRange.dateTo) return false;
    return true;
  });

  const reportsForListAfterFilters = filtered.filter((report) => report.submit_kind !== "absent");
  const tabs = {
    all: reportsForListAfterFilters.filter((r) => !r.admin_feedback),
    feedback: reportsForListAfterFilters.filter((r) => !!r.admin_feedback),
    summary: filtered.filter((r) => (filterRange.dateFrom || filterRange.dateTo) || r.report_date?.slice(0, 10) === localDate()),
  };
  const pagedTabReports = tabs[tab].slice(reportPage * REPORT_CHUNK, (reportPage + 1) * REPORT_CHUNK);

  if (editingOwn) return (
    <SubmitForm currentUser={currentUser} onLoggedOut={onLoggedOut} editReport={editingOwn}
      onSuccess={(r) => { setEditingOwn(null); setSelected(r); fetchReports(true); }}
      onCancel={() => setEditingOwn(null)} />
  );

  if (submittingOwnReport) return (
    <SubmitForm currentUser={currentUser} onLoggedOut={onLoggedOut}
      onSuccess={() => { setSubmittingOwnReport(false); fetchReports(true); }}
      onCancel={() => setSubmittingOwnReport(false)} />
  );

  if (selected) return (
    <div className="mx-auto max-w-4xl px-1 py-1 sm:px-3 sm:py-3">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <button onClick={() => setSelected(null)} className="back-button">
          ফিরে যান
        </button>
        {canEditReport(selected, currentUser) && <EditReportButton onClick={() => setEditingOwn(selected)} />}
      </div>
      <ReportCard r={selected} />
      {/* Feedback box: group admins for their groups, a Super Admin for every report */}
      {(!readOnly || currentUser?.is_super_admin) && <div className="mt-5 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <h3 className="mb-3 text-sm font-bold text-slate-700">এডমিনের মতামত</h3>
        {selected.admin_feedback && (
          <div className="mb-3 rounded-xl border border-amber-100 bg-amber-50/60 px-4 py-3">
            <div className="mb-1 flex flex-wrap items-center gap-2 text-[10px] font-bold text-amber-700">পাঠানো মতামত <FeedbackSeenChip report={selected} /></div>
            <div className="text-sm text-slate-700">{selected.admin_feedback}</div>
          </div>
        )}
        <textarea rows={3} placeholder="মতামত লিখুন…" value={fbText}
          onChange={(e) => setFbText(e.target.value)}
          className="input mb-3 w-full resize-none" />
        <button onClick={handleFeedback} disabled={fbSaving || !fbText.trim()}
          className="rounded-full bg-indigo-600 px-6 py-2.5 text-xs font-bold text-white hover:bg-indigo-500 disabled:opacity-50">
          {fbSaving ? "পাঠানো হচ্ছে…" : "মতামত পাঠান"}
        </button>
      </div>}
      <style>{`
        .input { width: 100%; border: 1px solid #E2E8F0; border-radius: 10px; padding: 8px 11px; font-size: 12.5px; outline: none; background: #F8FAFC; transition: border-color .15s, box-shadow .15s, background .15s; }
        .input:focus { border-color: #A5B4FC; box-shadow: 0 0 0 3px #EEF2FF; background: #fff; }
      `}</style>
    </div>
  );

  return (
    <div className="w-full max-w-none py-1 sm:py-2">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="inline-flex max-w-full gap-1 rounded-full bg-slate-100 p-1">
          {[["all", "রিপোর্ট"], ["feedback", "মতামত দেওয়া"], ["summary", "সারসংক্ষেপ"]].map(([k, l]) => (
            <button key={k} onClick={() => setTab(k)}
              className={`flex items-center justify-center gap-1.5 whitespace-nowrap rounded-full px-3 py-2 text-xs font-bold transition-all sm:px-4 ${tab === k ? "bg-white text-indigo-600 shadow-sm" : "text-slate-500 hover:text-slate-700"}`}>
              {l}
              {tabs[k].length > 0 && <span className={`rounded-full px-1.5 py-0.5 text-[10px] font-bold ${tab === k ? "bg-indigo-50 text-indigo-600" : "bg-slate-200 text-slate-500"}`}>{tabs[k].length}</span>}
            </button>
          ))}
        </div>
        <LiveSearch className="min-w-[180px] flex-1 sm:ml-auto sm:max-w-sm" inputClassName="h-[38px] text-[13px]" value={search} onChange={setSearch}
          placeholder="উদ্দেশ্য, বাণীবাহক, গ্রুপ, সেন্টার, তারিখ দিয়ে খুঁজুন…" />
        {!readOnly && <button type="button" onClick={() => setSubmittingOwnReport(true)} className="flex items-center gap-1 rounded-lg bg-indigo-600 px-3 py-2 text-xs font-bold text-white hover:bg-indigo-500">
          <PlusIcon className="h-3.5 w-3.5" /> নতুন রিপোর্ট
        </button>}
        <FilterPopover
          activeCount={[filterExec, filterRange.dateFrom || filterRange.dateTo, readOnly && filterGroup].filter(Boolean).length}
          onReset={() => { setFilterExec(""); if (readOnly) setFilterGroup(""); setFilterRange({ dateFrom: "", dateTo: "" }); setPeriodKey((k) => k + 1); }}
        >
          <FilterField label="গ্রুপ">
            <select value={filterGroup} onChange={(event) => { setSelected(null); setFilterGroup(event.target.value); }} className="input w-full">
              {readOnly && <option value="">সব গ্রুপ</option>}
              {groups.map((group) => <option key={group.id} value={group.id}>{group.name}</option>)}
            </select>
          </FilterField>
          <FilterField label="বাণীবাহক">
            <select value={filterExec} onChange={(e) => setFilterExec(e.target.value)} className="input w-full">
              <option value="">সব বাণীবাহক</option>
              {executives.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
            </select>
          </FilterField>
          <FilterField label="রিপোর্টের তারিখ">
            <PeriodRangeFilter key={periodKey} hideClear stacked onChange={setFilterRange} />
          </FilterField>
        </FilterPopover>
        <ActivityLink />
      </div>

      {loading && (
        <div className="flex items-center justify-center gap-2 py-14 text-sm font-semibold text-slate-500">
          <LoaderIcon className="h-4 w-4 animate-spin text-indigo-600" /> লোড হচ্ছে…
        </div>
      )}
      {!loading && tabs[tab].length === 0 && (
        <div className="rounded-2xl border border-slate-200 bg-white py-14 text-center text-sm text-slate-400 shadow-sm">কোনো রিপোর্ট নেই।</div>
      )}

      {!loading && tab === "summary" && <ReportSummary reports={tabs.summary} fields={reportFields} onOpen={openDetail} />}
      {!loading && tab !== "summary" && tabs[tab].length > 0 && (
        <ReportTable
          reports={pagedTabReports}
          mode={readOnly ? "readonly" : "admin"}
          showFeedbackBy={tab === "feedback"}
          onOpen={openDetail}
          startIndex={reportPage * REPORT_CHUNK}
        />
      )}
      {!loading && tab !== "summary" && <ReportPager page={reportPage} setPage={setReportPage} total={tabs[tab].length} />}
      <style>{`
        .input { border: 1px solid #E2E8F0; border-radius: 10px; padding: 8px 11px; font-size: 12.5px; outline: none; background: #F8FAFC; transition: border-color .15s, box-shadow .15s, background .15s; }
        .input:focus { border-color: #A5B4FC; box-shadow: 0 0 0 3px #EEF2FF; background: #fff; }
      `}</style>
    </div>
  );
}

const shortTime = (value) => (value ? formatDateTime(value) : "");

function reportMinutes(r) {
  const saved = r.extra_data?.connection_times;
  if (Array.isArray(saved) && saved.length) return getTotalDuration(...saved.map((row) => [row.start, row.end]));
  const pairs = [[r.time1_start, r.time1_end], [r.time2_start, r.time2_end], [r.time3_start, r.time3_end]];
  return getTotalDuration(...pairs);
}

function ReportSummary({ reports, fields, onOpen }) {
  const numericFields = [...(fields.builtin || []), ...(fields.custom || [])].filter((f) => f.type === "number");
  const days = [...new Set(reports.map((r) => r.report_date?.slice(0, 10)))].filter(Boolean).sort().reverse();
  const sum = (rows, key) => rows.reduce((n, r) => n + (Number(r[key]) || 0), 0);
  const callKeys = Object.keys(EMPTY_COUNTS);
  return <div className="space-y-5">
    <p className="text-xs text-slate-500">তারিখের ফিল্টার না দিলে আজকের রিপোর্ট দেখানো হচ্ছে। ব্যক্তিগত রিপোর্ট খুলতে নামের সারিতে ক্লিক করুন।</p>
    {days.map((day) => {
      const latestByUser = new Map();
      for (const r of reports.filter((r) => r.report_date?.slice(0, 10) === day).sort((a, b) => String(b.created_at || "").localeCompare(String(a.created_at || "")) || b.id - a.id)) {
        if (!latestByUser.has(r.executive_id)) latestByUser.set(r.executive_id, r);
      }
      const absentCount = [...latestByUser.values()].filter((r) => r.submit_kind === "absent").length;
      const autoCount = [...latestByUser.values()].filter((r) => r.submit_kind === "auto").length;
      const rows = [...latestByUser.values()].filter((r) => r.submit_kind !== "absent");
      const total = Object.fromEntries(callKeys.map((key) => [key, sum(rows, key)]));
      const users = [...new Set(rows.map((r) => r.executive_id))];
      const stageTotals = new Map();
      const conversionTotals = new Map();
      const customTotals = new Map();
      for (const r of rows) {
        for (const item of r.extra_data?._custom || []) {
          const label = String(item.label || "").trim();
          const value = String(item.value || "").trim();
          if (label && value && Number.isFinite(Number(value))) customTotals.set(label, (customTotals.get(label) || 0) + Number(value));
        }
      }
      const seen = new Set();
      for (const r of rows) {
        const key = `${r.executive_id}:${r.group_id || ""}`;
        if (seen.has(key)) continue;
        seen.add(key);
        for (const item of r.stage_summary || []) stageTotals.set(item.stage, (stageTotals.get(item.stage) || 0) + item.count);
        for (const item of r.stage_conversions || []) {
          const key = `${item.from_stage}:${item.to_stage}`;
          conversionTotals.set(key, { ...item, count: (conversionTotals.get(key)?.count || 0) + item.count });
        }
      }
      return <Section key={day} title={`${formatDate(day)} — দৈনিক সারসংক্ষেপ`}>
        <div className="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7">
          {[["রিপোর্ট", rows.length], ["রিপোর্টদাতা", users.length], ["স্বয়ংক্রিয় জমা", autoCount], ["অনুপস্থিত", absentCount], ["মোট কলের সময়", formatSeconds(rows.reduce((n, r) => n + (r.call_seconds || 0), 0))], ["সংযোগায়নের মোট সময়সীমা", formatDuration(rows.reduce((n, r) => n + reportMinutes(r), 0))], ["মেডিটেশন / প্রার্থনা করেছেন", `${rows.filter((r) => r.meditation_before === "হ্যাঁ").length} / ${rows.filter((r) => r.prayer_after === "হ্যাঁ").length}`]].map(([label, value]) => <div key={label} className="rounded-lg bg-[#EEF4FF] p-3"><p className="text-[11px] text-slate-600">{label}</p><p className="mt-1 text-lg font-bold text-[#2554C7]">{value}</p></div>)}
        </div>
        <h4 className="text-xs font-bold text-slate-700">সবার মোট হিসাব</h4>
        <CallCountsView r={total} />
        <div className="mt-4"><StageSummary stages={[...stageTotals].map(([stage, count]) => ({ stage, count }))} conversions={[...conversionTotals.values()]} /></div>
        <div className="my-4 grid grid-cols-2 gap-2 sm:grid-cols-3">
          {numericFields.map((f) => <div key={f.key} className="rounded-lg border border-slate-200 p-2 text-xs"><span className="text-slate-600">{f.label}</span><span className="ml-2 font-bold">{rows.reduce((n, r) => n + (Number(r.extra_data?.[f.key]) || 0), 0)}</span></div>)}
          {[...customTotals].map(([label, value]) => <div key={label} className="rounded-lg border border-slate-200 p-2 text-xs"><span className="text-slate-600">{label}</span><span className="ml-2 font-bold">{value}</span></div>)}
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead><tr className="bg-slate-50 text-slate-600">{["নাম", "গ্রুপ", "প্রোগ্রাম/উদ্দেশ্য", "যাদের সাথে যোগাযোগ", "রিসিভ", "রিসিভ হয়নি", "কলের সময়", "সংযোগায়নের সময়সীমা", ...numericFields.map((f) => f.label)].map((label, i) => <th key={i} className="whitespace-nowrap border border-slate-200 p-2">{label}</th>)}</tr></thead>
            <tbody>{rows.map((r) => <tr key={r.id} role="button" tabIndex={0} onClick={() => onOpen(r)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onOpen(r); } }} className="cursor-pointer transition hover:bg-indigo-50 hover:shadow-md hover:outline hover:outline-1 hover:outline-indigo-500 focus-visible:bg-indigo-50">
              {[r.executive_name, r.group_name, r.specific_program || r.purpose, r.contact_target, GUEST_TYPES.reduce((n, [k]) => n + Number(r[`received_${k}`] || 0), 0), GUEST_TYPES.reduce((n, [k]) => n + Number(r[`notreceived_${k}`] || 0), 0), formatSeconds(r.call_seconds), formatDuration(reportMinutes(r)), ...numericFields.map((f) => r.extra_data?.[f.key] || 0)].map((value, i) => <td key={i} className="border border-slate-200 p-2">{value === "" || value == null ? "—" : value}</td>)}
            </tr>)}</tbody>
          </table>
        </div>
      </Section>;
    })}
  </div>;
}

// showFeedbackBy: the "মতামত দেওয়া" list — an extra column with who gave the feedback
function ReportTable({ reports, mode, showFeedbackBy = false, onOpen, startIndex = 0 }) {
  function statusFor(report) {
    if (report.submit_kind === "absent") return { label: "অনুপস্থিত", badge: "bg-rose-100 text-rose-800" };
    if (report.admin_feedback) {
      return { label: "মতামত দেওয়া", badge: "bg-emerald-100 text-emerald-800" };
    }
    return { label: "মতামতের অপেক্ষায়", badge: "bg-amber-100 text-amber-800" };
  }
  // seen by a reviewer of the group or not (saved on the server, same for everyone)
  function seenFor(report) {
    return report.seen_at
      ? { label: "দেখা হয়েছে", badge: "bg-violet-100 text-violet-800", who: report.seen_by_name || "", when: shortTime(report.seen_at) }
      : { label: "দেখা হয়নি", badge: "bg-slate-100 text-slate-600", who: "", when: "" };
  }

  return (
    <>
    {/* phones: one card per report */}
    <div className="qf-edge space-y-2 md:hidden">
      {reports.map((report, index) => {
        const status = statusFor(report);
        return (
          <button key={report.id} type="button" onClick={() => onOpen(report)}
            className="block w-full border-y border-slate-200 bg-white p-3 text-left shadow-sm transition-all duration-200 hover:scale-[1.02] hover:border-indigo-500 hover:bg-indigo-50 hover:shadow-xl active:scale-[.99] active:bg-indigo-100">
            <div className="flex items-start gap-2">
              <span className="mt-0.5 font-mono text-[11px] font-bold text-indigo-700">{startIndex + index + 1}</span>
              <div className="min-w-0 flex-1">
                <div className="whitespace-normal break-words text-[14px] font-bold leading-snug text-slate-900">{report.submit_kind === "absent" ? "অনুপস্থিত" : (report.purpose || report.specific_program || "দৈনিক রিপোর্ট")} <KindChip kind={report.submit_kind === "auto" ? "auto" : ""} /></div>
                {report.specific_program && report.purpose && <div className="mt-0.5 whitespace-normal break-words text-[11px] text-slate-500">{report.specific_program}</div>}
              </div>
              <span className="flex flex-shrink-0 flex-col items-end gap-1">
                <span className={`whitespace-nowrap rounded-full px-2 py-0.5 text-[10px] font-bold ${status.badge}`}>{status.label}</span>
                {report.admin_feedback && <FeedbackSeenChip report={report} compact />}
              </span>
            </div>
            <div className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1 pl-5 text-[11.5px]">
              <span className="truncate text-slate-700"><i className="ti ti-user mr-1 text-slate-400" />{report.executive_name || "নিজের রিপোর্ট"}</span>
              <span className="truncate text-slate-500"><i className="ti ti-calendar mr-1 text-slate-400" />{report.report_date ? formatDate(report.report_date) : "—"}</span>
              {mode === "readonly" && <span className="truncate text-slate-500"><i className="ti ti-users-group mr-1 text-slate-400" />{report.group_name || "—"}</span>}
              <span className="truncate text-slate-500"><i className="ti ti-building mr-1 text-slate-400" />{report.center || "—"}</span>
              <span className="col-span-2 truncate text-[10.5px] text-slate-400">জমা: {report.created_at ? formatDateTime(report.created_at) : "—"}</span>
              <span className="col-span-2 flex flex-wrap items-center gap-1.5 text-[10.5px]">
                <span className={`rounded-full px-2 py-0.5 font-bold ${seenFor(report).badge}`}>{seenFor(report).label}</span>
                {seenFor(report).who && <span className="truncate text-slate-500">{seenFor(report).who} · {seenFor(report).when}</span>}
              </span>
              {showFeedbackBy && <span className="col-span-2 truncate text-[10.5px] font-semibold text-emerald-700"><i className="ti ti-message-check mr-1" />মতামত: {report.feedback_by_name || "—"}{report.feedback_at ? ` · ${shortTime(report.feedback_at)}` : ""}</span>}            </div>
          </button>
        );
      })}
    </div>
    <div className="qf-edge hidden border-y border-slate-200 bg-white md:block">
      <div className="overflow-visible">
        {/* table-auto: each column takes the room its content needs */}
        <table className="w-full min-w-0 table-auto border-collapse text-left">
          <thead className="qf-sticky-column-head qf-head-indigo">
            <tr className="border-b border-indigo-700 bg-indigo-600 text-white">
              <th className="w-10 px-3 py-3 whitespace-nowrap text-[11.5px] font-black tracking-wide text-white">ক্রম</th>
              <th className="w-[34%] px-4 py-3 whitespace-nowrap text-[11.5px] font-black tracking-wide text-white">রিপোর্ট / উদ্দেশ্য</th>
              {mode === "readonly" && <th className="px-4 py-3 whitespace-nowrap text-[11.5px] font-black tracking-wide text-white">গ্রুপ</th>}
              <th className="px-4 py-3 whitespace-nowrap text-[11.5px] font-black tracking-wide text-white">বাণীবাহক</th>
              <th className="px-4 py-3 whitespace-nowrap text-[11.5px] font-black tracking-wide text-white">রিপোর্টের তারিখ</th>
              <th className="px-4 py-3 whitespace-nowrap text-[11.5px] font-black tracking-wide text-white">সেন্টার</th>
              <th className="px-4 py-3 whitespace-nowrap text-[11.5px] font-black tracking-wide text-white">অবস্থা</th>
              <th className="px-4 py-3 whitespace-nowrap text-[11.5px] font-black tracking-wide text-white">দেখা হয়েছে কি</th>
              {showFeedbackBy && <th className="px-4 py-3 whitespace-nowrap text-[11.5px] font-black tracking-wide text-white">মতামত দিয়েছেন</th>}
              <th className="px-4 py-3 whitespace-nowrap text-[11.5px] font-black tracking-wide text-white">জমার সময়</th>
            </tr>
          </thead>
          <tbody>
            {reports.map((report, index) => {
              const status = statusFor(report);
              return (
                <tr
                  key={report.id}
                  onClick={() => onOpen(report)}
                  className="cursor-pointer border-b border-slate-100 transition-all duration-200 last:border-b-0 hover:scale-[1.01] hover:bg-indigo-50 hover:shadow-lg hover:[&>td]:border-y hover:[&>td]:border-indigo-500 hover:[&>td:first-child]:border-l hover:[&>td:first-child]:border-l-indigo-500 hover:[&>td:last-child]:border-r hover:[&>td:last-child]:border-r-indigo-500"
                >
                  <td className="px-3 py-3 font-mono text-[11px] font-bold text-indigo-700">{startIndex + index + 1}</td>
                  <td className="px-4 py-3">
                    {/* long purpose: 2 lines then "…" (full text on hover / in the report itself on click) */}
                    <div className="line-clamp-2 max-w-[34vw] break-words text-sm font-bold text-slate-900" title={report.purpose || report.specific_program || ""}>
                      {report.submit_kind === "absent" ? "অনুপস্থিত" : (report.purpose || report.specific_program || "দৈনিক রিপোর্ট")}
                    </div>
                    {report.submit_kind === "auto" && <div className="mt-1"><KindChip kind="auto" /></div>}
                    {report.specific_program && report.purpose && (
                      <div className="mt-0.5 max-w-[34vw] truncate text-[10px] text-slate-500" title={report.specific_program}>{report.specific_program}</div>
                    )}
                  </td>
                  {mode === "readonly" && <td className="px-4 py-3 text-xs font-semibold text-slate-700"><div className="max-w-[9rem] truncate" title={report.group_name || ""}>{report.group_name || "—"}</div></td>}
                  <td className="px-4 py-3 text-xs font-semibold text-slate-700">
                    <div className="max-w-[9rem] truncate" title={report.executive_name || ""}>{report.executive_name || "নিজের রিপোর্ট"}</div>
                  </td>
                  <td className="whitespace-nowrap px-4 py-3 text-xs text-slate-500">
                    {report.report_date ? formatDate(report.report_date) : "—"}
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-500"><div className="max-w-[7rem] truncate" title={report.center || ""}>{report.center || "—"}</div></td>
                  <td className="px-4 py-3">
                    <span className={`inline-flex whitespace-nowrap rounded-full px-2.5 py-1 text-[10px] font-bold ${status.badge}`}>
                      {status.label}
                    </span>
                    {/* under "মতামত দেওয়া": did the owner see the feedback (no extra column) */}
                    {report.admin_feedback && (
                      <div className="mt-1" title={report.feedback_seen_at ? shortTime(report.feedback_seen_at) : ""}>
                        <FeedbackSeenChip report={report} compact />
                      </div>
                    )}
                  </td>
                  <td className="px-4 py-3">
                    <span className={`inline-flex whitespace-nowrap rounded-full px-2.5 py-1 text-[10px] font-bold ${seenFor(report).badge}`}>{seenFor(report).label}</span>
                    {seenFor(report).who && <div className="mt-0.5 truncate text-[10px] text-slate-500" title={seenFor(report).when}>{seenFor(report).who}</div>}
                  </td>
                  {showFeedbackBy && (
                    <td className="px-4 py-3 text-xs">
                      <div className="truncate font-semibold text-emerald-700">{report.feedback_by_name || "—"}</div>
                      {report.feedback_at && <div className="text-[10px] text-slate-400">{shortTime(report.feedback_at)}</div>}
                    </td>
                  )}
                  <td className="w-px whitespace-nowrap px-3 py-3 text-[11px] text-slate-500">
                    {report.created_at ? formatDateTime(report.created_at) : "—"}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
    </>
  );
}

/* ══════════════════════════════════════════
   SHARED: Report Detail Card
══════════════════════════════════════════ */
function ReportCard({ r }) {
  const savedTimes = Array.isArray(r.extra_data?.connection_times) ? r.extra_data.connection_times : [];
  const connectionTimes = savedTimes.length ? savedTimes : [
    { start: r.time1_start, end: r.time1_end, note: "" },
    { start: r.time2_start, end: r.time2_end, note: "" },
    { start: r.time3_start, end: r.time3_end, note: "" },
  ].filter((row) => row.start || row.end);
  return (
    <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
      {/* Header — flat single color, no gradient */}
      {/* slim title bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 bg-[#2554C7] px-4 py-2 text-white">
        <div className="flex items-baseline gap-2">
          <div className="text-sm font-black tracking-wide">সংযোগায়ন সারাংশ</div>
          <div className="text-[10.5px] text-[#EEF4FF]">জমা দেওয়া যোগাযোগ রিপোর্ট</div>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <KindChip kind={r.submit_kind} />
          {r.edited_at && <span title="জমার পর সম্পাদনা করা হয়েছে" className="inline-flex whitespace-nowrap rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-bold text-amber-800">সম্পাদিত · {formatDateTime(r.edited_at)}</span>}
          <div className="rounded-full border border-white/25 bg-white/10 px-2.5 py-0.5 text-[11px] text-[#EEF4FF]">
            তারিখ: {r.report_date ? formatDate(r.report_date) : "—"}
          </div>
        </div>
      </div>

      <div className="space-y-4 p-5">
        {/* Basic Info + Contact + Time — 3 col */}
        <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
          {/* 1. Basic */}
          <CardSection icon={InfoIcon} title="১. মূল তথ্য">
            <InfoRow label="নাম" value={r.executive_name} />
            <InfoRow label="পদবী" value={r.designation} />
            <InfoRow label="মোবাইল" value={r.mobile} />
            <InfoRow label="সেক্টর/শাখা/সেল" value={r.center} />
            <InfoRow label="প্রোগ্রাম/উদ্দেশ্য" value={r.purpose} />
            <InfoRow label="সুনির্দিষ্ট প্রোগ্রাম" value={r.specific_program} />
            <InfoRow label="যাদের সাথে যোগাযোগ" value={r.contact_target} />
          </CardSection>

          {/* 2. Contact */}
          <CardSection icon={PhoneIcon} title="২. যোগাযোগের সারাংশ">
            <StageSummary stages={r.stage_summary} conversions={r.stage_conversions} />
            <CallCountsView r={r} />
          </CardSection>

          {/* 3. Time */}
          <CardSection icon={HistoryIcon} title="৩. সংযোগায়নের সময়">
            <p className="mb-2 text-[11px] text-slate-500">নিচের সময়সীমা রিপোর্টে দেওয়া কাজের সময়। কলের সময় হলো system-এ রেকর্ড করা কলগুলোর duration-এর যোগফল।</p>
            <InfoRow label="কলের সময় (Performance-এর হিসাব)" value={formatSeconds(r.call_seconds)} />
            {connectionTimes.map((row, index) => (
              <InfoRow key={index} label={`সময় ${index + 1}`} value={
                <span>{row.start && row.end ? `${to12h(row.start)} – ${to12h(row.end)}` : "—"}{row.note ? <span className="block pt-1 text-[11px] font-normal text-slate-500"><strong className="font-bold text-slate-600">মন্তব্য:</strong> {row.note}</span> : null}</span>
              } />
            ))}
            <InfoRow label="সংযোগায়নের মোট সময়সীমা" value={formatDuration(getTotalDuration(...connectionTimes.map((row) => [row.start, row.end])))} />
            <InfoRow label="সংযোগায়নের আগে মেডিটেশন" value={r.meditation_before} />
            <InfoRow label="সংযোগায়ন শেষে প্রার্থনা" value={r.prayer_after} />
          </CardSection>
        </div>

        {/* 4. C&A */}
        <CardSection icon={ClipboardIcon} title="৪. C & A সারাংশ">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <div>
              <p className="mb-1 border-b border-slate-100 pb-1 text-[10px] font-extrabold text-slate-700">আজকের সংযোগায়নের ইতিবাচক দিক</p>
              <ul className="space-y-0.5">{(r.positives || "").split("\n").filter(Boolean).map((l, i) => <li key={i} className="flex gap-1 text-xs text-slate-500"><span>•</span>{l}</li>)}</ul>
            </div>
            <div>
              <p className="mb-1 border-b border-slate-100 pb-1 text-[10px] font-extrabold text-slate-700">যেসব চ্যালেঞ্জ হয়েছে</p>
              <ul className="space-y-0.5">{(r.challenges || "").split("\n").filter(Boolean).map((l, i) => <li key={i} className="flex gap-1 text-xs text-slate-500"><span>•</span>{l}</li>)}</ul>
            </div>
            <div>
              <p className="mb-1 border-b border-slate-100 pb-1 text-[10px] font-extrabold text-slate-700">আপনার পরামর্শ</p>
              <ul className="space-y-0.5">{(r.suggestions || "").split("\n").filter(Boolean).map((l, i) => <li key={i} className="flex gap-1 text-xs text-slate-500"><span>•</span>{l}</li>)}</ul>
            </div>
          </div>
        </CardSection>

        {Array.isArray(r.extra_data?.call_summaries) && r.extra_data.call_summaries.length > 0 && (
          <CardSection icon={PhoneIcon} title="কলের AI সারাংশ">
            <ReportCallSummaries items={r.extra_data.call_summaries} />
          </CardSection>
        )}

        {/* 5. extra fields (calls, registrations, admin / own fields) */}
        <CardSection icon={InfoIcon} title="৫. অতিরিক্ত তথ্য">
          <ExtraFieldsView extra={r.extra_data} />
        </CardSection>

        <div className="text-right text-[10px] text-slate-400">
          {r.created_at ? `জমা দেওয়ার সময়: ${formatDateTime(r.created_at)}` : "খসড়া — এখনো জমা দেওয়া হয়নি"}
        </div>
      </div>
    </div>
  );
}

/* ══════════════════════════════════════════
   SUBMIT FORM
══════════════════════════════════════════ */
function SubmitForm({ currentUser, onSuccess, onCancel, onLoggedOut, editReport = null }) {
  const memberships = currentUser?.memberships || [];
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [previewPayload, setPreviewPayload] = useState(null);
  // editing a submitted report (own; manual or 12:00am auto): the form starts with its answers, date / group stay
  const [editingId, setEditingId] = useState(editReport?.id || null);
  const editingRef = useRef(Boolean(editReport));
  useAdminPageTitle(previewPayload ? "রিপোর্ট যাচাই করুন" : editingId ? "রিপোর্ট সম্পাদনা" : "নতুন রিপোর্ট জমা দিন");
  const [existingReportId, setExistingReportId] = useState(null);
  const [existingKind, setExistingKind] = useState(null); // manual | auto | absent
  const [serverDraftAt, setServerDraftAt] = useState("");
  const [prefillLoading, setPrefillLoading] = useState(true);
  const [callSeconds, setCallSeconds] = useState(0);
  const [date, setDate] = useState(() => localDate());
  const [groupId, setGroupId] = useState(() => memberships.length === 1 ? memberships[0].group_id : "");
  // personal data comes from the profile at once — the server prefill waits for the group when a person is in 2+ groups
  const [designation, setDesignation] = useState(() => currentUser?.designation || "");
  const [mobile, setMobile] = useState(() => currentUser?.phone || "");
  const [center, setCenter] = useState(() => currentUser?.center || "");
  const [purpose, setPurpose] = useState("");
  const [specificProgram, setSpecificProgram] = useState("");
  const [contactTarget, setContactTarget] = useState("");
  const [stageSummary, setStageSummary] = useState([]);
  const [stageConversions, setStageConversions] = useState([]);
  const [time1Start, setTime1Start] = useState("");
  const [time1End, setTime1End] = useState("");
  const [time2Start, setTime2Start] = useState("");
  const [time2End, setTime2End] = useState("");
  const [time3Start, setTime3Start] = useState("");
  const [time3End, setTime3End] = useState("");
  const [timeNotes, setTimeNotes] = useState(["", "", ""]);
  const [thirdTimeOpen, setThirdTimeOpen] = useState(false); // 2 time rows by default; the 3rd and more come with "+"
  const [counts, setCounts] = useState(EMPTY_COUNTS); // দৈনিক কল হিসাব
  const [additionalTimes, setAdditionalTimes] = useState([]);
  const [meditationBefore, setMeditationBefore] = useState("হ্যাঁ");
  const [prayerAfter, setPrayerAfter] = useState("হ্যাঁ");
  const [positives, setPositives] = useState("");
  const [challenges, setChallenges] = useState("");
  const [suggestions, setSuggestions] = useState("");
  const reportFields = useReportFields();
  const [extra, setExtra] = useState({});
  const [customRows, setCustomRows] = useState([]);
  const [autoFilled, setAutoFilled] = useState(false);
  const [previous, setPrevious] = useState(null);
  const [callSummaries, setCallSummaries] = useState([]);
  const draftKey = `qf_report_draft_v1:${currentUser?.id || ""}`;
  const [draftRestored, setDraftRestored] = useState(false);
  // boxes the system filled (⚡): the per-type call table and the call sittings; a box the person changes leaves it
  const [countsAuto, setCountsAuto] = useState({});
  const [timesAuto, setTimesAuto] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);
  const [autoDraftOpen, setAutoDraftOpen] = useState(false);
  const marksRef = useRef({ counts: {}, times: false });
  marksRef.current = { counts: countsAuto, times: timesAuto };
  const countsRef = useRef(counts);
  countsRef.current = counts;
  const timesRef = useRef(null);
  timesRef.current = { time1Start, time1End, time2Start, time2End, time3Start, time3End, additionalTimes };
  const userTimes = (fn) => (value) => { setTimesAuto(false); fn(value); };
  function setCountByUser(key, value) {
    setCounts((c) => ({ ...c, [key]: value }));
    setCountsAuto((m) => { const next = { ...m }; delete next[key]; return next; });
  }
  function applySystemTimes(rows) {
    const slot = (i) => rows[i] || { start: "", end: "", note: "" };
    setTime1Start(slot(0).start); setTime1End(slot(0).end);
    setTime2Start(slot(1).start); setTime2End(slot(1).end);
    setTime3Start(slot(2).start); setTime3End(slot(2).end);
    setTimeNotes([slot(0).note || "", slot(1).note || "", slot(2).note || ""]);
    setAdditionalTimes(rows.slice(3).map((row) => ({ start: row.start, end: row.end, note: row.note || "" })));
    setTimesAuto(rows.length > 0);
  }

  // fill the form with a submitted report's answers (edit mode)
  function fillFrom(r) {
    editingRef.current = true;
    setEditingId(r.id);
    setExistingReportId(null); setExistingKind(null); setDraftRestored(false);
    if (r.report_date) setDate(String(r.report_date).slice(0, 10));
    setGroupId(r.group_id || "");
    setDesignation(r.designation || ""); setMobile(r.mobile || ""); setCenter(r.center || ""); setPurpose(r.purpose || "");
    setSpecificProgram(r.specific_program || ""); setContactTarget(r.contact_target || "");
    setCounts(Object.fromEntries(Object.keys(EMPTY_COUNTS).map((k) => [k, r[k] ? String(r[k]) : ""])));
    const ex = r.extra_data || {};
    const saved = Array.isArray(ex.connection_times) ? ex.connection_times : [];
    const first = saved.length ? saved.slice(0, 3) : [
      { start: r.time1_start, end: r.time1_end, note: "" }, { start: r.time2_start, end: r.time2_end, note: "" },
      { start: r.time3_start, end: r.time3_end, note: "" }];
    const slot = (i) => first[i] || { start: "", end: "", note: "" };
    setTime1Start(slot(0).start || ""); setTime1End(slot(0).end || "");
    setTime2Start(slot(1).start || ""); setTime2End(slot(1).end || "");
    setTime3Start(slot(2).start || ""); setTime3End(slot(2).end || "");
    setTimeNotes([slot(0).note || "", slot(1).note || "", slot(2).note || ""]);
    setAdditionalTimes(saved.slice(3).map((row) => ({ start: row.start || "", end: row.end || "", note: row.note || "" })));
    setMeditationBefore(r.meditation_before || "হ্যাঁ"); setPrayerAfter(r.prayer_after || "হ্যাঁ");
    setPositives(r.positives || ""); setChallenges(r.challenges || ""); setSuggestions(r.suggestions || "");
    setExtra({ ...Object.fromEntries(Object.entries(ex).filter(([k]) => !["_custom", "connection_times", "call_summaries"].includes(k))), __auto: {} });
    setCustomRows((ex._custom || []).map((row, i) => ({ id: `ed-${i}`, label: row.label || "", value: row.value || "" })));
    setAutoFilled(false);
    setCountsAuto({}); setTimesAuto(false);
  }
  useEffect(() => {
    if (editReport) fillFrom(editReport);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  // the profile came in (or changed) after the form opened: fill the personal boxes still empty (an edit keeps the report's own)
  useEffect(() => {
    if (editingRef.current) return;
    setDesignation((v) => v || currentUser?.designation || "");
    setMobile((v) => v || currentUser?.phone || "");
    setCenter((v) => v || currentUser?.center || "");
  }, [currentUser?.designation, currentUser?.phone, currentUser?.center]);

  async function editExisting() {
    if (!existingReportId || existingReportId === true) return;
    try {
      const { data } = await getReport(existingReportId);
      fillFrom(data);
    } catch {
      setError("রিপোর্টটি খোলা যায়নি — আবার চেষ্টা করুন।");
    }
  }

  // an unsent report survives a reload / closed tab (per user)
  useEffect(() => {
    if (editingRef.current) return;
    try {
      const draft = JSON.parse(localStorage.getItem(draftKey) || "null");
      if (draft) {
        setCenter(draft.center || currentUser?.center || ""); setPurpose(draft.purpose || ""); setSpecificProgram(draft.specificProgram || "");
        setContactTarget(draft.contactTarget || ""); setPositives(draft.positives || ""); setChallenges(draft.challenges || "");
        if (draft.counts) setCounts({ ...EMPTY_COUNTS, ...draft.counts });
        setSuggestions(draft.suggestions || ""); setExtra(draft.extra || {}); setCustomRows(draft.customRows || []);
        setTime1Start(draft.time1Start || ""); setTime1End(draft.time1End || ""); setTime2Start(draft.time2Start || "");
        setTime2End(draft.time2End || ""); setTime3Start(draft.time3Start || ""); setTime3End(draft.time3End || "");
        setTimeNotes(draft.timeNotes || ["", "", ""]); setAdditionalTimes(draft.additionalTimes || []);
        setCountsAuto(draft.countsAuto || {}); setTimesAuto(Boolean(draft.timesAuto));
        setDraftRestored(true);
      }
    } catch { /* storage blocked */ }
  }, [draftKey]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const draft = { center, purpose, specificProgram, contactTarget, positives, challenges, suggestions, extra, customRows,
      time1Start, time1End, time2Start, time2End, time3Start, time3End, timeNotes, additionalTimes, counts, countsAuto, timesAuto };
    const hasValue = [purpose, specificProgram, contactTarget, positives, challenges, suggestions].some((v) => String(v || "").trim())
      || customRows.some((r) => r.label || r.value);
    if (editingRef.current) return; // an edit is not a new report's draft
    try {
      if (hasValue) localStorage.setItem(draftKey, JSON.stringify(draft));
    } catch { /* storage full / blocked */ }
  }, [draftKey, center, purpose, specificProgram, contactTarget, positives, challenges, suggestions, extra, customRows,
    time1Start, time1End, time2Start, time2End, time3Start, time3End, timeNotes, additionalTimes, counts, countsAuto, timesAuto]);

  useEffect(() => {
    let cancelled = false;
    setExistingReportId(null);
    setExistingKind(null);
    if (!date || (memberships.length > 1 && !groupId)) { setPrefillLoading(false); return; }
    setPrefillLoading(true);
    getReportPrefill(date, groupId || undefined).then((response) => {
      if (cancelled) return;
      const prefill = response.data;
      if (!editingRef.current) {
        setExistingReportId(prefill.existing_report_id || null);
        setExistingKind(prefill.existing_kind || null);
      }
      setCallSeconds(prefill.call_seconds || 0);
      setDesignation((v) => prefill.designation || v);
      setMobile((v) => prefill.phone || v);
      setCenter((current) => current || prefill.center || "");
      setStageSummary(prefill.stage_summary || []);
      setStageConversions(prefill.stage_conversions || []);
      setPrevious(prefill.previous || null);
      setCallSummaries(Array.isArray(prefill.call_summaries) ? prefill.call_summaries : []);
      // the day's numbers from the system — only into boxes still empty (an edit keeps the report's own numbers)
      const activity = editingRef.current ? {} : (prefill.activity || {});
      if (!editingRef.current) setExtra((current) => {
        const next = { ...current };
        const auto = { ...(next.__auto || {}) };
        Object.entries(activity).forEach(([key, value]) => {
          if (key === "stage_counts") return;
          if (next[key] === undefined || next[key] === "" || next.__auto?.[key]) next[key] = String(value ?? "");
          auto[key] = true;
        });
        const stageCounts = { ...(next.stage_counts || {}) };
        const stageAuto = typeof auto.stage_counts === "object" && auto.stage_counts ? { ...auto.stage_counts } : {};
        Object.entries(activity.stage_counts || {}).forEach(([stage, value]) => {
          if (stageCounts[stage] === undefined || stageAuto[stage]) {
            stageCounts[stage] = String(value ?? 0);
            stageAuto[stage] = true;
          }
        });
        next.stage_counts = stageCounts;
        auto.stage_counts = stageAuto;
        next.__auto = auto;
        return next;
      });
      if (!editingRef.current) {
        setAutoFilled(Object.keys(activity).length > 0);
        // "দৈনিক কল হিসাব": into boxes still empty or still the system's (a number the person typed stays)
        const systemCounts = prefill.call_counts || {};
        const marks = marksRef.current;
        const current = countsRef.current;
        const take = Object.keys(systemCounts).filter((k) => k in EMPTY_COUNTS
          && (current[k] === "" || current[k] === undefined || marks.counts[k]));
        if (take.length) {
          setCounts((c) => ({ ...c, ...Object.fromEntries(take.map((k) => [k, String(systemCounts[k] ?? 0)])) }));
          setCountsAuto((m) => ({ ...m, ...Object.fromEntries(take.map((k) => [k, true])) }));
        }
        // "সংযোগায়নের সময়": the day's calls as sittings, unless the person wrote their own times
        const t = timesRef.current;
        const noTimes = ![t.time1Start, t.time1End, t.time2Start, t.time2End, t.time3Start, t.time3End].some(Boolean)
          && !t.additionalTimes.length;
        if (marks.times || noTimes) applySystemTimes(prefill.connection_times || []);
      }
    }).catch((err) => {
      if (!cancelled) setError("রিপোর্টের তথ্য যাচাই করা যায়নি। আবার চেষ্টা করুন।");
      if (err.response?.status === 401) onLoggedOut?.();
    }).finally(() => { if (!cancelled) setPrefillLoading(false); });
    return () => { cancelled = true; };
  }, [date, groupId, memberships.length, refreshKey]); // eslint-disable-line react-hooks/exhaustive-deps

  function fillFromPrevious() {
    if (!previous) return;
    setCenter((v) => v || previous.center || "");
    setPurpose((v) => v || previous.purpose || "");
    setSpecificProgram((v) => v || previous.specific_program || "");
    setContactTarget((v) => v || previous.contact_target || "");
    if (!customRows.length && previous.custom_labels?.length) {
      setCustomRows(previous.custom_labels.map((label, i) => ({ id: `prev-${i}`, label, value: "" })));
    }
  }

  function setExtraByUser(updater) {
    // a box the user typed in is no longer overwritten by the system numbers
    setExtra((current) => {
      const next = typeof updater === "function" ? updater(current) : updater;
      const changed = Object.keys(next).filter((k) => k !== "__auto" && next[k] !== current[k]);
      if (!changed.length) return next;
      const auto = { ...(next.__auto || {}) };
      changed.forEach((k) => { delete auto[k]; });
      return { ...next, __auto: auto };
    });
  }

  function setStageCountByUser(stage, value) {
    setExtra((current) => {
      const stageCounts = { ...(current.stage_counts || {}), [stage]: value };
      const stageAuto = typeof current.__auto?.stage_counts === "object" && current.__auto.stage_counts
        ? { ...current.__auto.stage_counts } : {};
      delete stageAuto[stage];
      return { ...current, stage_counts: stageCounts, __auto: { ...(current.__auto || {}), stage_counts: stageAuto } };
    });
  }

  function buildPayload() {
    return {
        ...(groupId ? { group_id: groupId } : {}),
        report_date: date ? `${date}T00:00:00` : null,
        designation, mobile, center, purpose,
        specific_program: specificProgram, contact_target: contactTarget,
        ...Object.fromEntries(Object.entries(counts).map(([k, v]) => [k, Math.max(0, parseInt(v, 10) || 0)])),
        time1_start: time1Start, time1_end: time1End,
        time2_start: time2Start, time2_end: time2End,
        time3_start: time3Start, time3_end: time3End,
        meditation_before: meditationBefore, prayer_after: prayerAfter,
        positives, challenges, suggestions,
        extra_data: {
          ...Object.fromEntries(Object.entries(extra).filter(([k, v]) => k !== "__auto" && String(v ?? "").trim() !== "")),
          _custom: customRows.filter((r) => r.label.trim() && r.value.trim()).map((r) => ({ label: r.label.trim(), value: r.value.trim() })),
          connection_times: [
            { start: time1Start, end: time1End, note: timeNotes[0] || "" },
            { start: time2Start, end: time2End, note: timeNotes[1] || "" },
            { start: time3Start, end: time3End, note: timeNotes[2] || "" },
            ...additionalTimes,
          ].filter((row) => row.start || row.end || row.note),
        },
    };
  }

  function handleSubmit(e) {
    e.preventDefault(); setError("");
    if (existingReportId || prefillLoading) return;
    const pairs = [[time1Start, time1End], [time2Start, time2End], [time3Start, time3End], ...additionalTimes.map((row) => [row.start, row.end])];
    if (pairs.some(([start, end]) => Boolean(start) !== Boolean(end))) {
      setError("প্রতিটি সময়ের শুরু ও শেষ দুটোই পূরণ করুন।"); return;
    }
    setPreviewPayload(buildPayload());
  }

  // the form is also kept on the server (per day) — if the report is not submitted, it goes in at 12:00am with
  // the system's numbers (a number changed here stays as written)
  const serverDraftReady = useRef(false);
  const buildRef = useRef(buildPayload);
  buildRef.current = buildPayload;
  useEffect(() => {
    serverDraftReady.current = false;
    if (!date || editingRef.current) return undefined;
    let cancelled = false;
    getReportDraft(date).then(({ data }) => {
      if (cancelled) return;
      const d = data?.data;
      const hasLocal = (() => { try { return Boolean(localStorage.getItem(draftKey)); } catch { return false; } })();
      if (d && !hasLocal) {
        setCenter((v) => v || d.center || ""); setPurpose(d.purpose || ""); setSpecificProgram(d.specific_program || "");
        setContactTarget(d.contact_target || ""); setPositives(d.positives || ""); setChallenges(d.challenges || "");
        setSuggestions(d.suggestions || "");
        const ex = d.extra_data || {};
        const countMarks = ex.__auto?.counts;
        const typedCounts = Object.keys(EMPTY_COUNTS).filter((k) => (countMarks
          ? d[k] !== undefined && d[k] !== null && d[k] !== "" && !countMarks[k] : Number(d[k]) > 0));
        if (typedCounts.length) {
          setCounts((c) => ({ ...c, ...Object.fromEntries(typedCounts.map((k) => [k, String(d[k])])) }));
          setCountsAuto((m) => { const next = { ...m }; typedCounts.forEach((k) => { delete next[k]; }); return next; });
        }
        const draftHasTimes = [1, 2, 3].some((i) => d[`time${i}_start`] || d[`time${i}_end`]);
        if (draftHasTimes && !ex.__auto?.times) {
          setTime1Start(d.time1_start || ""); setTime1End(d.time1_end || ""); setTime2Start(d.time2_start || "");
          setTime2End(d.time2_end || ""); setTime3Start(d.time3_start || ""); setTime3End(d.time3_end || "");
          setTimesAuto(false);
        }
        setExtra((cur) => {
          const next = { ...cur };
          const auto = ex.__auto || {};
          Object.entries(ex).forEach(([k, v]) => {
            if (["_custom", "connection_times"].includes(k)) return;
            if (k === "__auto") return;
            if (k === "stage_counts" && v && typeof v === "object") {
              const stageCounts = { ...(next.stage_counts || {}) };
              const stageAuto = typeof next.__auto?.stage_counts === "object" && next.__auto.stage_counts
                ? { ...next.__auto.stage_counts } : {};
              const draftStageAuto = typeof auto.stage_counts === "object" && auto.stage_counts ? auto.stage_counts : {};
              Object.entries(v).forEach(([stage, count]) => {
                if (draftStageAuto[stage]) stageAuto[stage] = true;
                else {
                  stageCounts[stage] = count;
                  delete stageAuto[stage];
                }
              });
              next.stage_counts = stageCounts;
              next.__auto = { ...(next.__auto || {}), stage_counts: stageAuto };
              return;
            }
            if (!(ex.__auto || {})[k]) next[k] = v; // a value the person typed — the system numbers stay for the rest
          });
          return next;
        });
        if (Array.isArray(ex._custom)) setCustomRows(ex._custom.map((r, i) => ({ id: `srv-${i}`, label: r.label || "", value: r.value || "" })));
        setDraftRestored(true);
      }
      if (data?.updated_at) setServerDraftAt(data.updated_at);
    }).catch(() => {}).finally(() => { if (!cancelled) serverDraftReady.current = true; });
    return () => { cancelled = true; };
  }, [date, draftKey]);

  useEffect(() => {
    if (!date || prefillLoading || existingReportId || editingId || !serverDraftReady.current) return undefined;
    const timer = setTimeout(() => {
      const payload = buildRef.current();
      const countMarks = { ...countsAuto };
      Object.keys(EMPTY_COUNTS).forEach((k) => { if (counts[k] === "" || counts[k] === undefined) countMarks[k] = true; });
      payload.extra_data = { ...payload.extra_data, __auto: { ...(extra.__auto || {}), counts: countMarks, times: timesAuto } };
      saveReportDraft(date, groupId, payload).then(({ data }) => {
        if (data?.saved) setServerDraftAt(new Date().toISOString());
      }).catch(() => { /* offline: the browser copy is still there */ });
    }, 1500);
    return () => clearTimeout(timer);
  }, [date, groupId, prefillLoading, existingReportId, editingId, center, purpose, specificProgram, contactTarget, positives, challenges, suggestions,
    extra, customRows, time1Start, time1End, time2Start, time2End, time3Start, time3End, timeNotes, additionalTimes, counts,
    meditationBefore, prayerAfter, countsAuto, timesAuto]);

  async function confirmSubmit() {
    if (submitting || !previewPayload || existingReportId) return;
    setError(""); setSubmitting(true);
    try {
      const res = editingId ? await updateReport(editingId, previewPayload) : await createReport(previewPayload);
      if (!editingId) { try { localStorage.removeItem(draftKey); } catch { /* storage blocked */ } }
      onSuccess(res.data);
    } catch (err) {
      const status = err.response?.status;
      const detail = err.response?.data?.detail;
      setError(typeof detail === "string" ? detail : "রিপোর্ট জমা দেওয়া যায়নি।");
      if (status === 409) { setExistingReportId(true); setPreviewPayload(null); }
      if (status === 401 && typeof onLoggedOut === "function") onLoggedOut();
    }
    finally { setSubmitting(false); }
  }

  const showThirdTime = thirdTimeOpen || Boolean(time3Start || time3End || timeNotes[2]) || additionalTimes.length > 0;

  if (previewPayload) return (
    <div className="mx-auto max-w-4xl px-1 py-3 sm:px-3">
      <p className="mb-4 text-xs text-slate-600">{editingId
        ? "এটি সম্পাদিত রিপোর্টের preview। নিশ্চিত করলে রিপোর্টটি হালনাগাদ হবে, গ্রুপের রিপোর্ট দেখেন যাঁরা জানবেন; পরে আবার সম্পাদনা করা যাবে।"
        : "এটি জমা দেওয়ার আগের preview। ভুল থাকলে সম্পাদনা করুন। জমার পরও রিপোর্ট খুলে সম্পাদনা করা যাবে।"}</p>
      <ReportCard r={{ ...previewPayload, executive_name: currentUser?.name, group_name: memberships.find((m) => m.group_id === groupId)?.group_name, stage_summary: stageSummary, stage_conversions: stageConversions, call_seconds: callSeconds }} />
      {error && <div role="alert" className="mt-4 rounded-xl bg-rose-50 p-3 text-xs text-rose-600">{error}</div>}
      <div className="mt-4 flex justify-end gap-3">
        <button type="button" disabled={submitting} onClick={() => { setPreviewPayload(null); setError(""); }} className="rounded-lg border border-[#2554C7] px-4 py-2 text-sm font-bold text-[#2554C7] disabled:opacity-50">সম্পাদনা করুন</button>
        <button type="button" disabled={submitting} onClick={confirmSubmit} className="rounded-lg bg-[#2554C7] px-4 py-2 text-sm font-bold text-white disabled:opacity-50">{submitting ? (editingId ? "সংরক্ষণ হচ্ছে…" : "জমা হচ্ছে…") : (editingId ? "নিশ্চিত করে সংরক্ষণ করুন" : "নিশ্চিত করে জমা দিন")}</button>
      </div>
    </div>
  );

  return (
    <div className="mx-auto max-w-6xl px-1 py-1 sm:px-3 sm:py-2">
      <div className="mb-3">
        <button onClick={onCancel} className="back-button mb-2">
          ফিরে যান
        </button>
        <div className="flex flex-wrap items-end justify-between gap-2 pl-1">
          <div>
            <p className="mt-0.5 text-xs text-slate-500">আপনার দৈনন্দিন কাজের সারসংক্ষেপ।{draftRestored && <span className="ml-1 font-semibold text-emerald-700">আগের অসমাপ্ত খসড়া ফিরিয়ে আনা হয়েছে।</span>}</p>
          </div>
          {previous && (
            <button type="button" onClick={fillFromPrevious} className="rounded-full border border-indigo-200 bg-indigo-50 px-3 py-1.5 text-[11px] font-bold text-indigo-700 hover:bg-indigo-100">
              <i className="ti ti-copy mr-1" aria-hidden="true" />আগের রিপোর্ট থেকে পূরণ
            </button>
          )}
        </div>
      </div>
      {autoDraftOpen && <AutoDraftDialog date={date} onClose={() => setAutoDraftOpen(false)} onOpenForm={() => setAutoDraftOpen(false)} />}
      <form onSubmit={handleSubmit} className="qf-report-form space-y-3">
        {!existingReportId && !editingId && <p data-testid="report-autosave" className="px-1 text-[11px] text-slate-500">
          <i className="ti ti-cloud-check mr-1" aria-hidden="true" />লেখা নিজে থেকে সংরক্ষণ হচ্ছে{serverDraftAt ? ` (শেষ: ${formatTime(serverDraftAt, "")})` : ""}। আজ জমা না দিলে কিন্তু কাজ করে থাকলে রাত ১২টায় এই খসড়া ও সিস্টেমের হিসাব দিয়ে রিপোর্ট নিজে জমা হবে; কোনো কাজ না থাকলে সেদিন অনুপস্থিত গণ্য হবে।
        </p>}
        <div className="grid grid-cols-1 gap-3 lg:grid-cols-[16.5rem_minmax(0,1fr)] lg:items-start">
        {/* personal data (name / designation / mobile from the profile, center typed here) — a side card on a wide screen */}
        <Part icon="ti-user-circle" title="ব্যক্তিগত তথ্য" testId="report-part-personal" className="lg:sticky lg:top-2">
          <div className="grid grid-cols-1 gap-x-3 gap-y-2.5 sm:grid-cols-2 lg:grid-cols-1">
            <Field label="নাম"><input readOnly value={currentUser?.name || ""} className="input w-full bg-slate-50 text-slate-500" /></Field>
            <Field label="পদবী"><input readOnly value={designation} className="input w-full bg-slate-100 text-slate-600" /></Field>
            <Field label="মোবাইল"><input required readOnly value={mobile} className="input w-full bg-slate-100 text-slate-600" /></Field>
            <Field label="সেন্টার/শাখা/সেল"><GrowingText value={center} onChange={setCenter} placeholder="সেন্টার লিখুন" /></Field>
          </div>
        </Part>

        {/* the day's report: everything else */}
        <Part icon="ti-report-analytics" title="দৈনিক রিপোর্ট" testId="report-part-daily">
          <SubSection icon="ti-calendar-event" title="রিপোর্টের তারিখ ও কাজ" first>
            <div className="grid grid-cols-1 gap-x-3 gap-y-2.5 sm:grid-cols-2 lg:grid-cols-4">
              <Field label="তারিখ"><DateInput required disabled={Boolean(editingId)} max={localDate()} value={date} onChange={(e) => { setDate(e.target.value); setError(""); }} className="input w-full" /></Field>
              {memberships.length > 1 && <Field label="গ্রুপ"><select required disabled={Boolean(editingId)} value={groupId} onChange={(e) => setGroupId(e.target.value)} className="input w-full"><option value="">গ্রুপ বাছাই করুন</option>{memberships.map((membership) => <option key={membership.group_id} value={membership.group_id}>{membership.group_name}</option>)}</select></Field>}
              <Field label="প্রোগ্রাম/উদ্দেশ্য" className="sm:col-span-2 lg:col-span-3"><GrowingText value={purpose} onChange={setPurpose} placeholder="উদ্দেশ্য লিখুন" /></Field>
              <Field label="সুনির্দিষ্ট প্রোগ্রাম" className="sm:col-span-2"><GrowingText value={specificProgram} onChange={setSpecificProgram} placeholder="সুনির্দিষ্ট প্রোগ্রাম" /></Field>
              <Field label="যাদের সাথে যোগাযোগ করা হচ্ছে" className="sm:col-span-2">
                <GrowingText value={contactTarget} onChange={setContactTarget} />
              </Field>
            </div>
          </SubSection>
          {existingReportId && <div role="status" className="mt-3 rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
          {existingKind === "absent" ? "এই তারিখে কোনো কাজ বা রিপোর্ট না থাকায় আপনি অনুপস্থিত হিসেবে গণ্য হয়েছেন — রিপোর্ট জমা দেওয়া যাবে না।"
            : existingKind === "auto" ? "এই তারিখের রিপোর্ট রাত ১২টায় আপনার কাজের হিসাব ও খসড়া থেকে স্বয়ংক্রিয়ভাবে জমা হয়েছে। নতুন করে জমা দেওয়া যাবে না — বদলাতে সম্পাদনা করুন।"
            : "এই তারিখে আপনার রিপোর্ট ইতিমধ্যে জমা হয়েছে। নতুন করে জমা দেওয়া যাবে না — বদলাতে সম্পাদনা করুন।"}
          {existingKind !== "absent" && existingReportId !== true && (
            <button type="button" onClick={editExisting} className="ml-2 rounded-full bg-amber-600 px-3 py-1 text-[11px] font-bold text-white hover:bg-amber-500">
              <i className="ti ti-edit mr-1" aria-hidden="true" />এই রিপোর্ট সম্পাদনা করুন
            </button>
          )}
        </div>}
          {editingId && <div role="status" className="mt-3 rounded-xl border border-indigo-200 bg-indigo-50 p-3 text-xs text-indigo-800">
          জমা দেওয়া রিপোর্ট সম্পাদনা করছেন — তারিখ ও গ্রুপ বদলানো যাবে না; বাকি সব ঘর বদলানো যায়।
        </div>}
        <SubSection icon="ti-arrows-exchange" title="যোগাযোগের সারাংশ">
          <StageSummary stages={stageSummary} conversions={stageConversions} />
        </SubSection>
        <SubSection icon="ti-phone-calling" title="কাজের হিসাব ও অতিরিক্ত তথ্য">
          <h4 className="mb-2 text-xs font-bold text-slate-700">দৈনিক কল হিসাব
            {Object.keys(countsAuto).length > 0 && <span className="ml-2 rounded bg-emerald-50 px-1.5 py-0.5 text-[10.5px] font-semibold text-emerald-700"><i className="ti ti-bolt" aria-hidden="true" /> সিস্টেম থেকে — অতিথির স্টেজ অনুযায়ী ধরন</span>}
          </h4>
          {/* how many calls were received / not received, per guest type — one small table */}
          <div className="overflow-hidden rounded-xl border border-slate-200">
            <table className="qf-call-table w-full table-fixed text-left">
              <thead className="bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-3 py-1.5 font-bold">অতিথির ধরন</th>
                  <th className="px-2 py-1.5 font-bold text-emerald-700">কল রিসিভ করেছেন</th>
                  <th className="px-2 py-1.5 font-bold text-rose-600">রিসিভ করেননি</th>
                </tr>
              </thead>
              <tbody>
                {GUEST_TYPES.map(([k, label]) => (
                  <tr key={k} className="border-t border-slate-100">
                    <td className="px-3 py-1 font-semibold text-slate-700">{label}</td>
                    {["received", "notreceived"].map((prefix) => (
                      <td key={prefix} className="px-2 py-1">
                        <input type="number" min="0" placeholder="0" value={counts[`${prefix}_${k}`]}
                          aria-label={`${label} ${prefix === "received" ? "রিসিভ" : "রিসিভ হয়নি"}`}
                          title={countsAuto[`${prefix}_${k}`] ? "সিস্টেম গুনে বসিয়েছে — দরকার হলে বদলান" : undefined}
                          onChange={(e) => setCountByUser(`${prefix}_${k}`, e.target.value)}
                          className={`input w-full ${countsAuto[`${prefix}_${k}`] ? "qf-auto-box" : ""}`} />
                      </td>
                    ))}
                  </tr>
                ))}
                <tr className="border-t border-slate-200 bg-slate-50 font-black">
                  <td className="px-3 py-1.5">মোট</td>
                  {["received", "notreceived"].map((prefix) => (
                    <td key={prefix} className={`px-3 py-1.5 ${prefix === "received" ? "text-emerald-700" : "text-rose-600"}`}>
                      {GUEST_TYPES.reduce((sum, [k]) => sum + (parseInt(counts[`${prefix}_${k}`], 10) || 0), 0)}
                    </td>
                  ))}
                </tr>
              </tbody>
            </table>
          </div>
          <div className="mt-3 border-t border-slate-100 pt-3">
            <StageCountsForm counts={extra.stage_counts} auto={extra.__auto?.stage_counts} onChange={setStageCountByUser} />
            <ExtraFieldsForm fields={reportFields} extra={extra} setExtra={setExtraByUser}
              customRows={customRows} setCustomRows={setCustomRows} autoFilled={autoFilled} />
          </div>
        </SubSection>
        <SubSection icon="ti-clock-hour-4" title="সংযোগায়নের সময়">
          <div>
            {timesAuto && <p className="mb-2 rounded-lg bg-emerald-50 px-2.5 py-1.5 text-[11.5px] text-emerald-800">
              <i className="ti ti-bolt mr-1" aria-hidden="true" />আজকের কলের সময় থেকে বসানো (৩০ মিনিটের বেশি বিরতি = নতুন সময়) — দেখে নিশ্চিত করুন, দরকার হলে বদলান।
            </p>}
            <div className="space-y-2">
              <TimeRow label="সময় ১" start={time1Start} end={time1End} note={timeNotes[0]} onStart={userTimes(setTime1Start)} onEnd={userTimes(setTime1End)} onNote={userTimes((note) => setTimeNotes((rows) => [note, rows[1] || "", rows[2] || ""]))} />
              <TimeRow label="সময় ২" start={time2Start} end={time2End} note={timeNotes[1]} onStart={userTimes(setTime2Start)} onEnd={userTimes(setTime2End)} onNote={userTimes((note) => setTimeNotes((rows) => [rows[0] || "", note, rows[2] || ""]))} />
              {showThirdTime && <TimeRow label="সময় ৩" start={time3Start} end={time3End} note={timeNotes[2]} onStart={userTimes(setTime3Start)} onEnd={userTimes(setTime3End)} onNote={userTimes((note) => setTimeNotes((rows) => [rows[0] || "", rows[1] || "", note]))}
                onRemove={additionalTimes.length ? undefined : userTimes(() => { setTime3Start(""); setTime3End(""); setTimeNotes((rows) => [rows[0] || "", rows[1] || "", ""]); setThirdTimeOpen(false); })} />}
              {additionalTimes.map((row, index) => (
                <TimeRow key={index} label={`সময় ${String(index + 4).replace(/\d/g, (d) => "০১২৩৪৫৬৭৮৯"[d])}`} start={row.start || ""} end={row.end || ""} note={row.note || ""}
                  onStart={userTimes((start) => setAdditionalTimes((rows) => rows.map((item, i) => i === index ? { ...item, start } : item)))}
                  onEnd={userTimes((end) => setAdditionalTimes((rows) => rows.map((item, i) => i === index ? { ...item, end } : item)))}
                  onNote={userTimes((note) => setAdditionalTimes((rows) => rows.map((item, i) => i === index ? { ...item, note } : item)))}
                  onRemove={userTimes(() => setAdditionalTimes((rows) => rows.filter((_, i) => i !== index)))} />
              ))}
              <button type="button" onClick={() => { setTimesAuto(false); if (!showThirdTime) setThirdTimeOpen(true); else setAdditionalTimes((rows) => [...rows, { start: "", end: "", note: "" }]); }} className="rounded-lg border border-dashed border-indigo-300 px-3 py-1.5 text-xs font-bold text-indigo-700 hover:bg-indigo-50">
                + আরও সময় যোগ করুন
              </button>
              <div className="grid grid-cols-1 items-end gap-3 sm:grid-cols-3">
                <div className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2">
                  <div className="text-[11px] font-semibold text-slate-600">সংযোগায়নের মোট সময়সীমা</div>
                  <div className="text-lg font-black text-slate-900">
                    {formatDuration(getTotalDuration([time1Start, time1End], [time2Start, time2End], [time3Start, time3End], ...additionalTimes.map((row) => [row.start, row.end])))}
                  </div>
                </div>
                <Field label="সংযোগায়নের আগে মেডিটেশন">
                  <select value={meditationBefore} onChange={(e) => setMeditationBefore(e.target.value)} className="input w-full"><option>হ্যাঁ</option><option>না</option></select>
                </Field>
                <Field label="সংযোগায়ন শেষে প্রার্থনা">
                  <select value={prayerAfter} onChange={(e) => setPrayerAfter(e.target.value)} className="input w-full"><option>হ্যাঁ</option><option>না</option></select>
                </Field>
              </div>
            </div>
          </div>
        </SubSection>
        {callSummaries.length > 0 && (
          <SubSection icon="ti-sparkles" title="কলের AI সারাংশ">
            <ReportCallSummaries items={callSummaries} preview />
          </SubSection>
        )}
        <SubSection icon="ti-message-2" title="C & A সারাংশ">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <Field label="আজকের ইতিবাচক দিক"><GrowingText minRows={2} value={positives} onChange={setPositives} placeholder="ইতিবাচক দিকগুলো লিখুন..." /></Field>
            <Field label="যেসব চ্যালেঞ্জ হয়েছে"><GrowingText minRows={2} value={challenges} onChange={setChallenges} placeholder="চ্যালেঞ্জগুলো লিখুন..." /></Field>
            <Field label="আপনার পরামর্শ"><GrowingText minRows={2} value={suggestions} onChange={setSuggestions} placeholder="পরামর্শ লিখুন..." /></Field>
          </div>
        </SubSection>
        </Part>
        </div>
        {error && <div className="rounded-xl bg-rose-50 px-4 py-3 text-xs text-rose-600">{error}</div>}
        <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
          {!existingReportId && !editingId && <>
            <button type="button" onClick={() => setRefreshKey((k) => k + 1)} disabled={prefillLoading}
              className="rounded-full border border-emerald-300 bg-white px-4 py-2 text-sm font-semibold text-emerald-800 hover:bg-emerald-50 disabled:opacity-50">
              <i className="ti ti-refresh mr-1" aria-hidden="true" />হিসাব আবার আনুন
            </button>
            <button type="button" onClick={() => setAutoDraftOpen(true)}
              className="rounded-full border border-emerald-600 bg-emerald-600 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-500">
              <i className="ti ti-eye mr-1" aria-hidden="true" />স্বয়ংক্রিয় খসড়া দেখুন
            </button>
            <span className="flex-1" aria-hidden="true" />
          </>}
          <button type="button" onClick={onCancel} className="rounded-full border border-slate-200 px-5 py-2 text-sm font-semibold text-slate-600">বাতিল</button>
          <button type="submit" disabled={submitting || prefillLoading || Boolean(existingReportId)} className="rounded-full bg-[#2554C7] px-6 py-2 text-sm font-bold text-white disabled:opacity-60">
            {prefillLoading ? "যাচাই হচ্ছে…" : editingId ? "সম্পাদনা যাচাই করুন" : "রিপোর্ট যাচাই করুন"}
          </button>
        </div>
      </form>
      <style>{`
        .input { border: 1px solid #E2E8F0; border-radius: 10px; padding: 8px 11px; font-size: 12.5px; outline: none; background: #F8FAFC; transition: border-color .15s, box-shadow .15s, background .15s; }
        .input:focus { border-color: #A5B4FC; box-shadow: 0 0 0 3px #EEF2FF; background: #fff; }
        .qf-report-form { font-size: 13.5px; color: #344054; line-height: 1.45; }
        .qf-report-form .qf-report-field { min-width: 0; gap: 4px; }
        .qf-report-form .qf-report-field > label { display: block; line-height: 1.35; overflow-wrap: anywhere; }
        .qf-report-form .qf-report-extra label { min-width: 0; gap: 4px; }
        .qf-report-form .qf-report-extra label > span { display: block; line-height: 1.35; overflow-wrap: anywhere; }
        .qf-report-form h3 { font-size: 15px; font-weight: 800; color: #101828; }
        .qf-report-form h4,
        .qf-report-form label,
        .qf-report-form label > span:not(.relative) { font-size: 12.5px; font-weight: 700; color: #344054; }
        .qf-report-form p { font-size: 12.5px; font-weight: 600; }
        .qf-report-form h2 { font-size: 15px; font-weight: 900; color: #101828; }
        .qf-report-form input,
        .qf-report-form textarea,
        .qf-report-form select { box-sizing: border-box; width: 100%; min-width: 0; min-height: 36px; padding: 6px 10px; font-size: 13.5px; font-weight: 500; color: #344054; line-height: 1.4; }
        .qf-report-form textarea { min-height: 64px; }
        .qf-report-form textarea.qf-grow { min-height: 36px; line-height: 1.45; }
        .qf-report-form input.qf-date-native { color: transparent; }
        .qf-report-form .qf-call-table { font-size: 12.5px; }
        .qf-report-form .qf-call-table input { min-height: 32px; padding: 4px 8px; }
        .qf-report-form .qf-auto-box { background: #ECFDF3; border-color: #A6F4C5; }
        .qf-report-form input::placeholder,
        .qf-report-form textarea::placeholder { font-weight: 300; color: #98A2B3; }
        .qf-report-form button { font-size: 13px; font-weight: 700; }
        .qf-report-form .qf-report-stage-summary span { font-size: 12.5px; font-weight: 700; }
      `}</style>
    </div>
  );
}

/* ── Small Helpers ── */

// The report form's two parts (ব্যক্তিগত তথ্য / দৈনিক রিপোর্ট): a numbered header band, then the body
function Part({ icon, title, testId, className = "", children }) {
  return (
    <section data-testid={testId} aria-labelledby={`${testId}-title`}
      className={`min-w-0 rounded-2xl border border-slate-200 bg-white ${className}`}>
      <h2 id={`${testId}-title`} className="flex items-center gap-2 border-b border-slate-100 px-4 py-3 text-[15px] font-black text-[#101828]">
        <span aria-hidden="true" className="flex h-7 w-7 items-center justify-center rounded-lg bg-[#EEF4FF] text-[#2554C7]">
          <i className={`ti ${icon} text-[16px]`} />
        </span>
        {title}
      </h2>
      <div className="p-4">{children}</div>
    </section>
  );
}
// a block inside a part: a small icon title, separated by a line (no card inside a card)
function SubSection({ icon, title, first = false, children }) {
  return (
    <div className={first ? "" : "mt-5 border-t border-slate-100 pt-4"}>
      <h3 className="mb-3 flex items-center gap-1.5 text-[13.5px] font-bold text-slate-800">
        <i className={`ti ${icon} text-[15px] text-[#2554C7]`} aria-hidden="true" />{title}
      </h3>
      {children}
    </div>
  );
}
function Section({ title, children }) {
  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-3.5 shadow-sm sm:p-4">
      <h3 className="mb-2.5 border-b border-slate-100 pb-1.5 text-sm font-bold text-slate-700">{title}</h3>
      {children}
    </div>
  );
}
function StageSummary({ stages = [], conversions = [] }) {
  return (
    <div className="qf-report-stage-summary space-y-4">
      <div>
        <p className="mb-2 text-[10px] font-bold uppercase tracking-wide text-slate-500">সম্পন্ন করণীয়ের স্টেজ</p>
        {stages.length ? (
          <div className="grid grid-cols-2 gap-2">
            {stages.map((item) => <ContactRow key={item.stage} label={item.stage} value={item.count} />)}
          </div>
        ) : <p className="text-xs text-slate-400">এই তারিখে কোনো সম্পন্ন স্টেজ নেই।</p>}
      </div>
      <div>
        <p className="mb-2 text-[10px] font-bold uppercase tracking-wide text-slate-500">স্টেজ রূপান্তর</p>
        {conversions.length ? (
          <div className="space-y-1.5">
            {conversions.map((item) => (
              <div key={`${item.from_stage}-${item.to_stage}`} className="flex items-center justify-between rounded-lg bg-[#EEF4FF] px-3 py-2 text-xs">
                <span className="font-semibold text-slate-700">{item.from_stage} → {item.to_stage}</span>
                <span className="font-black text-[#2554C7]">{item.count}</span>
              </div>
            ))}
          </div>
        ) : <p className="text-xs text-slate-400">এই তারিখে কোনো স্টেজ রূপান্তর নেই।</p>}
      </div>
    </div>
  );
}
function Field({ label, children, className = "" }) {
  return (
    <div className={`qf-report-field flex min-w-0 flex-col gap-1.5 ${className}`}>
      <label className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">{label}</label>
      {children}
    </div>
  );
}
function TimeRow({ label, start, end, note, onStart, onEnd, onNote, onRemove }) {
  return (
    <div className="grid grid-cols-1 items-center gap-2 rounded-lg border border-slate-100 bg-slate-50/60 px-2.5 py-2 md:grid-cols-[3.5rem_minmax(0,1.4fr)_minmax(160px,1fr)]">
      <span className="text-[12.5px] font-bold text-slate-700">{label}</span>
      <div className="flex min-w-0 items-center gap-1.5">
        <TimeBox value={start} onChange={onStart} label="শুরু" example="10:00 AM" />
        <span className="shrink-0 text-xs text-slate-400">–</span>
        <TimeBox value={end} onChange={onEnd} label="শেষ" example="11:30 AM" />
        {onRemove && <button type="button" onClick={onRemove} className="shrink-0 rounded p-1 text-rose-600 hover:bg-rose-50" aria-label="সময় মুছুন">×</button>}
      </div>
      <GrowingText value={note || ""} onChange={(v) => onNote?.(v)} placeholder="মন্তব্য লিখুন" aria-label={`${label} মন্তব্য`} />
    </div>
  );
}
/** The browser's own time box (as before) with the picked time written
 *  beside it in 12-hour form (3:50 PM). The value stays "HH:MM". */
function TimeBox({ value, onChange, label, example = "10:00 AM" }) {
  return (
    <label className="flex min-w-0 flex-1 items-center gap-1" aria-label={label}>
      {/* empty: a light example time like a watermark instead of "--:-- --" */}
      <span className="relative block w-full min-w-0">
        <input type="time" value={value || ""} placeholder={`যেমন: ${example}`} aria-label={`${label} সময়`} onChange={(e) => onChange(e.target.value)}
          onClick={(e) => { try { e.currentTarget.showPicker?.(); } catch { /* not allowed here */ } }}
          className={`peer input w-full min-w-0 font-normal ${value ? "" : "qf-time-empty"}`} />
        {!value && <span aria-hidden="true" className="pointer-events-none absolute inset-y-0 left-3 right-8 flex items-center overflow-hidden peer-focus:hidden"><span className="truncate text-[11px] font-extralight text-slate-400">যেমন: {example}</span></span>}
      </span>
      {value && <span className="qf-time-value shrink-0 whitespace-nowrap text-[11px] font-semibold text-[#2554C7]">{formatClock(value)}</span>}
    </label>
  );
}

/** "HH:MM" (24 h) → "h:MM AM/PM" for showing a saved time. */
function to12h(value) {
  const [h, m] = String(value || "").split(":").map(Number);
  if (Number.isNaN(h) || Number.isNaN(m)) return value || "";
  return `${(h % 12) || 12}:${String(m).padStart(2, "0")} ${h >= 12 ? "PM" : "AM"}`;
}
function parseTimeToMinutes(value) {
  if (!value) return 0;
  const [hours, minutes] = String(value).split(":").map(Number);
  if (Number.isNaN(hours) || Number.isNaN(minutes)) return 0;
  return hours * 60 + minutes;
}
function getTotalDuration(...pairs) {
  return pairs.reduce((total, [start, end]) => {
    if (!start || !end) return total;
    let duration = parseTimeToMinutes(end) - parseTimeToMinutes(start);
    if (duration < 0) duration += 24 * 60; // e.g. 11:30 PM – 12:30 AM runs past midnight
    return total + duration;
  }, 0);
}
function formatDuration(minutes) {
  if (!minutes) return "—";
  const hrs = Math.floor(minutes / 60);
  const mins = minutes % 60;
  return `${hrs > 0 ? `${hrs}ঘ ` : ""}${mins}মি`.trim();
}
function CardSection({ icon: Icon, title, children }) {
  return (
    <div className="rounded-xl border border-slate-200 p-4">
      <h4 className="mb-3 flex items-center gap-1.5 border-b border-slate-100 pb-2 text-xs font-extrabold text-slate-800">
        <span className="flex h-6 w-6 items-center justify-center rounded-lg bg-[#EEF4FF] text-[#2554C7]"><Icon className="h-3.5 w-3.5" /></span>
        {title}
      </h4>
      {children}
    </div>
  );
}
function InfoRow({ label, value }) {
  return (
    <div className="flex gap-2 py-0.5">
      <span className="w-28 flex-shrink-0 text-[10px] font-bold text-slate-600">{label}</span>
      <span className="text-[11px] font-bold text-slate-700">{value || "—"}</span>
    </div>
  );
}
function ContactRow({ label, value }) {
  return (
    <div className="flex justify-between py-0.5">
      <span className="text-[10px] font-bold text-slate-600">{label} :</span>
      <span className="text-[11px] font-bold text-slate-700">{value ?? 0}</span>
    </div>
  );
}
