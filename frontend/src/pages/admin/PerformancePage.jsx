// frontend/src/pages/admin/PerformancePage.jsx — new file (admin leaderboard)
import { formatSeconds } from "../../utils/duration.js";
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { getLeaderboard, getPerfColumns, setPerfColumns } from "../../api/guest.js";
import { useRealtimeRefresh } from "../../realtime/RealtimeContext.jsx";
import PerformanceDocumentationModal from "../../components/PerformanceDocumentationModal.jsx";
import PerformancePeriodFilter, { defaultAnchor, performanceRangeParams } from "../../components/PerformancePeriodFilter.jsx";
import useStages from "../../hooks/useStages.js";
import { CATEGORY_LABELS } from "../../components/PerformanceCharts.jsx";
import { formatDateTime } from "../../utils/format.js";
import { useAdminPageTitle } from "../../components/AdminPageTitleContext.jsx";

const STATUS = {
  online: { label: "সক্রিয়", color: "#16A34A" },
  idle: { label: "আইডল", color: "#F59E0B" },
  offline: { label: "অফলাইন", color: "#94A3B8" },
};

// the Heatmap (compact) design's colours (stage line) and cell shades 0 … 5+
const STAGE_COLORS = ["#3B82F6", "#16A34A", "#EF4444", "#8B5CF6", "#F59E0B", "#0EA5E9", "#EC4899", "#14B8A6",
  "#6366F1", "#F97316", "#84CC16", "#A78BFA", "#94A3B8"];
const HEAT = [
  "bg-[#F4F6F9] text-[#AEB8C6] font-normal", "bg-[#DBEAFE] text-[#1E3A8A] font-semibold", "bg-[#BFDBFE] text-[#1E3A8A] font-semibold",
  "bg-[#7CB0F7] text-[#0B1F4D] font-semibold", "bg-[#2563EB] text-white font-semibold", "bg-[#1E40AF] text-white font-semibold",
];
const CATEGORY_COLOR = {
  Excellent: "bg-[#ECFDF3] text-[#027A48]", "Very Good": "bg-[#EEF4FF] text-[#17368F]",
  Good: "bg-[#FFFBEB] text-[#B45309]", "Needs Improvement": "bg-[#FEF3F2] text-[#D92D20]", Poor: "bg-[#FEF3F2] text-[#D92D20]",
};


// column picker: each person's HIDDEN keys are saved on the server for that user only
// (GET/PUT /api/performance/columns), so a new stage shows by default
// shown by default: every column except these (the person can turn them on in "কলাম")
const DEFAULT_HIDDEN = ["active_seconds", "contact_seconds", "total_points", "performance_score"];
const FIXED_COLUMNS = [
  { key: "status", label: "অবস্থা" },
  { key: "active_seconds", label: "সক্রিয় সময়" },
  { key: "contact_seconds", label: "কলের সময়" },
  { key: "completed_tasks", label: "সম্পন্ন" },
];
const END_COLUMNS = [
  { key: "total_points", label: "পয়েন্ট" },
  { key: "performance_score", label: "স্কোর" },
];
const stageKey = (stage) => `stage:${stage}`;
// real times (seconds from the server), never rounded to hours / points
const activeSecondsOf = (r) => r.active_seconds ?? Math.round((r.active_hours || 0) * 3600);
const contactSecondsOf = (r) => r.contact_seconds ?? Math.round((r.total_contact_minutes || 0) * 60);

export default function PerformancePage({ onLoggedOut, embedded = false, overview = false }) {
  const navigate = useNavigate();
  useAdminPageTitle(overview ? "ওভারভিউ" : null);
  const [period, setPeriod] = useState("weekly");
  const [anchor, setAnchor] = useState(() => defaultAnchor("weekly"));
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [sortKey, setSortKey] = useState("performance_score");
  const [showDocumentation, setShowDocumentation] = useState(false);
  const [page, setPage] = useState(0);
  const { stages: stageList } = useStages();
  const [hiddenColumns, setHiddenColumns] = useState(DEFAULT_HIDDEN);
  const [columnsReady, setColumnsReady] = useState(false);
  const [columnSaveError, setColumnSaveError] = useState(false);
  const hidden = new Set(hiddenColumns);
  const shows = (key) => !hidden.has(key);
  const shownStages = stageList.filter((stage) => shows(stageKey(stage)));
  const updateHidden = (next) => {
    setHiddenColumns(next);
    setColumnSaveError(false);
    setPerfColumns(next).catch((err) => {
      if (err.response?.status === 401) onLoggedOut();
      else setColumnSaveError(true);
    });
  };

  useEffect(() => {
    let cancelled = false;
    getPerfColumns()
      .then((res) => { if (!cancelled) setHiddenColumns(Array.isArray(res.data?.hidden) ? res.data.hidden : []); })
      .catch(() => { /* not loaded: keep the default columns */ })
      .finally(() => { if (!cancelled) setColumnsReady(true); });
    return () => { cancelled = true; };
  }, []);
  const detailUrl = (id) => {
    const today = defaultAnchor();
    const params = new URLSearchParams({ from: anchor.from || anchor.to || today.from, to: anchor.to || anchor.from || today.to });
    return `/admin/performance/${id}?${params}`;
  };

  useEffect(() => {
    let cancelled = false;

    const loadLeaderboard = (showLoading = false) => {
      if (showLoading) setLoading(true);
      getLeaderboard(performanceRangeParams(period, anchor))
        .then((res) => {
          if (!cancelled) setRows(res.data);
        })
        .catch((err) => {
          if (!cancelled && err.response?.status === 401) onLoggedOut();
        })
        .finally(() => {
          if (!cancelled && showLoading) setLoading(false);
        });
    };

    loadLeaderboard(true);
    // later changes arrive through useRealtimeRefresh below (silent, in place)
    return () => {
      cancelled = true;
    };
  }, [period, anchor, onLoggedOut]);

  useRealtimeRefresh(
    ["tasks", "users", "call_logs", "customer_communications", "executive_targets", "admin_performance_feedback"],
    () => {
      getLeaderboard(performanceRangeParams(period, anchor))
        .then((res) => setRows(res.data));
    },
  );

  const presenceRows = rows;
  const sortValue = (r) => (sortKey === "active_seconds" ? activeSecondsOf(r) : sortKey === "contact_seconds" ? contactSecondsOf(r) : r[sortKey] || 0);
  const sorted = [...presenceRows].sort((a, b) => sortValue(b) - sortValue(a));

  const totals = {
    online: presenceRows.filter((r) => r.status === "online").length,
    idle: presenceRows.filter((r) => r.status === "idle").length,
    offline: presenceRows.filter((r) => r.status === "offline").length,
    avgScore: rows.length ? (rows.reduce((s, r) => s + r.performance_score, 0) / rows.length).toFixed(1) : 0,
  };

  const pageRows = sorted.slice(page * 30, (page + 1) * 30);
  // HEATMAP (user, 20 Dec 2026: "amar e file er moto hobe" — Heatmap (compact) design): a stage = a column with its
  // name standing up and a colour line; a cell's shade = how many (0 = "·", 5+ = darkest); right: the person's total
  // with a bar; bottom: each stage's total (the biggest one dark). Every stage ticked in কলাম is shown, with or without
  // numbers (user, 20 Dec 2026: "selected sob column show koro data thakuk na thakuk").
  const stageColor = Object.fromEntries(stageList.map((stage, i) => [stage, STAGE_COLORS[i % STAGE_COLORS.length]]));
  const usedStages = shownStages;
  const maxTotal = Math.max(1, ...rows.map((r) => r.completed_tasks || 0));
  const colTotals = usedStages.map((stage) => rows.reduce((n, r) => n + ((r.stage_counts || {})[stage] || 0), 0));
  const maxCol = Math.max(0, ...colTotals);
  const extras = [
    shows("contact_seconds") && { key: "contact_seconds", label: "কল", width: 66, value: (r) => formatSeconds(contactSecondsOf(r)) },
    shows("active_seconds") && { key: "active_seconds", label: "সক্রিয়", width: 66, value: (r) => formatSeconds(activeSecondsOf(r)) },
    shows("total_points") && { key: "total_points", label: "পয়েন্ট", width: 52, value: (r) => r.total_points || 0 },
    shows("performance_score") && { key: "performance_score", label: "স্কোর", width: 56, value: (r) => <ScoreBadge r={r} /> },
  ].filter(Boolean);
  const showTotal = shows("completed_tasks");
  // FIXED widths for everything but the stage cells: every row is its own grid, so an "auto" column (a long call time)
  // made that one row's stage cells narrower and shifted them (user, 20 Dec 2026: "ek line er modha arekta dhuke jacha").
  // Narrow screens: the table keeps a minimum width and scrolls sideways instead of squeezing.
  const STAGE_MIN = 26;
  const grid = {
    display: "grid",
    gridTemplateColumns: `16px minmax(96px, 150px) repeat(${usedStages.length}, minmax(${STAGE_MIN}px, 1fr))${showTotal ? " 52px" : ""}${extras.map((x) => ` ${x.width}px`).join("")}`,
    columnGap: 2,
  };
  const tableMin = 16 + 96 + usedStages.length * (STAGE_MIN + 2) + (showTotal ? 54 : 0) + extras.reduce((n, x) => n + x.width + 2, 0);
  const open = (id) => navigate(detailUrl(id));
  const openKey = (event, id) => {
    if (event.key === "Enter" || event.key === " ") { event.preventDefault(); open(id); }
  };

  return (
    <section className={`w-full max-w-none ${embedded ? "px-2 py-3" : "px-2 py-3"}`}>
      <div className="rounded-[14px] border border-[#DCE3EC] bg-white p-3.5" style={{ fontFamily: "'Inter','Noto Sans Bengali',system-ui,sans-serif" }}>
        <div className="mb-3 flex flex-col gap-1.5">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h2 className="m-0 text-[15px] font-bold leading-5 text-[#0F172A]">বাণীবাহক পারফরম্যান্স</h2>
            <span className="text-[11px] text-[#475569]">স্টেজ অনুযায়ী সম্পন্ন করণীয়</span>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-1.5">
            <div className="flex flex-wrap gap-1.5">
              <StatChip label="অনলাইন" value={totals.online} dot="#16A34A" hint="এখন কাজ করছেন" />
              <StatChip label="আইডল" value={totals.idle} dot="#F59E0B" hint="লগইন আছে, 10+ মিনিট কোনো কাজ নেই" />
              <StatChip label="অফলাইন" value={totals.offline} dot="#94A3B8" hint="লগআউট বা 20+ মিনিট কোনো কাজ নেই" />
              <StatChip label="গড় স্কোর" value={totals.avgScore} dot="#4F46E5" hint="সবার গড় পারফরম্যান্স স্কোর" />
            </div>
            <div className="flex max-w-full flex-wrap items-center gap-1.5">
              <button onClick={() => setShowDocumentation(true)} className="rounded-lg border border-[#DCE3EC] bg-white px-2.5 py-1 text-[11px] font-semibold text-[#334155] hover:border-[#2563EB] hover:text-[#2563EB]">নির্দেশিকা</button>
              <ColumnPicker stages={stageList} hidden={hidden} onChange={updateHidden} saveError={columnSaveError} />
              <PerformancePeriodFilter
                period={period}
                anchor={anchor}
                onChange={(nextPeriod, nextAnchor) => { setPeriod(nextPeriod); setAnchor(nextAnchor); setPage(0); }}
              />
            </div>
          </div>
        </div>

        {(loading || !columnsReady) && <div className="py-8 text-center text-sm text-[#64748B]">লোড হচ্ছে…</div>}
        {!loading && columnsReady && rows.length === 0 && <div className="py-10 text-center text-sm text-[#94A3B8]">কোনো বাণীবাহক নেই।</div>}

        {!loading && columnsReady && rows.length > 0 && (
          <div className="overflow-x-auto">
            <div role="table" aria-label="বাণীবাহক অনুযায়ী স্টেজভিত্তিক সম্পন্ন করণীয়" style={{ minWidth: tableMin }}>
              <div role="row" style={{ ...grid, alignItems: "end", marginBottom: 4 }}>
                <span />
                <span role="columnheader" className="pb-[5px] pl-1 text-[11px] font-semibold text-[#475569]">বাণীবাহক</span>
                {usedStages.map((stage) => (
                  <div key={stage} role="columnheader" title={stage} className="flex h-[90px] min-w-0 flex-col items-center justify-end gap-1 overflow-hidden">
                    <span className="max-h-[80px] overflow-hidden text-ellipsis whitespace-nowrap text-[10px] font-medium leading-none text-[#475569]" style={{ writingMode: "vertical-rl", transform: "rotate(180deg)" }}>{stage}</span>
                    <span aria-hidden="true" className="h-[3px] w-full rounded-sm" style={{ background: stageColor[stage] }} />
                  </div>
                ))}
                {showTotal && (
                  <button type="button" role="columnheader" onClick={() => setSortKey("completed_tasks")} title="মোট সম্পন্ন করণীয় — চাপলে এই হিসাবে সাজায়"
                    className={`pb-[5px] pr-2 text-right text-[11px] font-bold ${sortKey === "completed_tasks" ? "text-[#2563EB]" : "text-[#0F172A]"}`}>মোট{sortKey === "completed_tasks" ? " ↓" : ""}</button>
                )}
                {extras.map((x) => (
                  <button key={x.key} type="button" role="columnheader" onClick={() => setSortKey(x.key)} title="চাপলে এই হিসাবে সাজায়"
                    className={`overflow-hidden whitespace-nowrap pb-[5px] text-center text-[11px] font-semibold ${sortKey === x.key ? "text-[#2563EB]" : "text-[#475569]"}`}>{x.label}{sortKey === x.key ? " ↓" : ""}</button>
                ))}
              </div>

              <div className="flex flex-col gap-0.5">
                {pageRows.map((r, index) => {
                  const st = STATUS[r.status] || STATUS.offline;
                  const counts = r.stage_counts || {};
                  const away = r.status !== "online" && r.last_active ? ` · শেষ সক্রিয় ${formatDateTime(r.last_active)}` : "";
                  const rowName = embedded ? (r.username || r.name) : r.name;
                  return (
                    <div key={r.user_id} role="row" tabIndex={0} onClick={() => open(r.user_id)} onKeyDown={(e) => openKey(e, r.user_id)}
                      className="cursor-pointer rounded-md outline-none hover:bg-[#EEF2F7] focus-visible:bg-[#EEF2F7]" style={{ ...grid, alignItems: "center" }} title="বিস্তারিত দেখতে চাপুন">
                      <span className="pr-1 text-right text-[10px] tabular-nums text-[#64748B]">{page * 30 + index + 1}</span>
                      <span role="rowheader" title={`${rowName}${shows("status") ? ` — ${st.label}${away}` : ""}`} className="flex min-w-0 items-center gap-1.5 pl-1">
                        {shows("status") && <span aria-label={st.label} className="h-1.5 w-1.5 flex-none rounded-full" style={{ background: st.color }} />}
                        <span className="min-w-0 truncate text-xs font-medium text-[#0F172A]">{rowName}</span>
                      </span>
                      {usedStages.map((stage) => {
                        const v = counts[stage] || 0;
                        return (
                          <span key={stage} role="cell" title={`${rowName} · ${stage}: ${v}`}
                            className={`flex h-[26px] min-w-0 items-center justify-center overflow-hidden rounded-[5px] text-xs tabular-nums hover:outline hover:outline-2 hover:-outline-offset-2 hover:outline-[#0F172A] ${HEAT[Math.min(v, 5)]}`}>
                            {v === 0 ? "·" : v}
                          </span>
                        );
                      })}
                      {showTotal && (
                        <span role="cell" className="relative flex h-[26px] min-w-0 items-center justify-end overflow-hidden rounded-[5px] bg-[#F1F5F9] pr-2 text-xs font-bold tabular-nums text-[#0F172A]">
                          <span className="absolute inset-y-0 left-0 bg-[#CBD5E1]" style={{ width: `${Math.round(((r.completed_tasks || 0) / maxTotal) * 100)}%` }} />
                          <span className="relative">{r.completed_tasks || 0}</span>
                        </span>
                      )}
                      {extras.map((x) => (
                        <span key={x.key} role="cell" className="min-w-0 overflow-hidden text-ellipsis whitespace-nowrap text-center text-[11px] font-semibold tabular-nums text-[#334155]"
                          title={x.key === "contact_seconds" ? `${r.calls_total || 0}টি কল (রিসিভ ${r.calls_received || 0}) · ${r.total_contacted || 0}টি যোগাযোগ` : undefined}>{x.value(r)}</span>
                      ))}
                    </div>
                  );
                })}
              </div>

              {usedStages.length > 0 && (
                <div role="row" className="mt-2 border-t border-[#DCE3EC] pt-1.5" style={{ ...grid, alignItems: "center" }}>
                  <span />
                  <span role="rowheader" className="pl-1 text-xs font-bold text-[#0F172A]">মোট</span>
                  {usedStages.map((stage, i) => (
                    <span key={stage} role="cell" title={`${stage} মোট: ${colTotals[i]}`}
                      className={`flex h-6 items-center justify-center rounded-[5px] text-[11.5px] font-bold tabular-nums ${colTotals[i] > 0 && colTotals[i] === maxCol ? "bg-[#0F172A] text-white" : "text-[#334155]"}`}>{colTotals[i]}</span>
                  ))}
                  {showTotal && <span />}
                  {extras.map((x) => <span key={x.key} />)}
                </div>
              )}
            </div>
          </div>
        )}

        {!loading && rows.length > 0 && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-1 text-[11px] text-[#475569]">
              <span className="mr-0.5">কম</span>
              {[1, 2, 3, 4, 5].map((n) => (
                <span key={n} className={`flex h-[18px] w-[22px] items-center justify-center rounded-[5px] text-[10px] font-semibold ${HEAT[n]}`}>{n === 5 ? "5+" : n}</span>
              ))}
              <span className="ml-0.5">বেশি</span>
            </div>
            <span className="text-[11px] text-[#475569]">· = ০ &nbsp;|&nbsp; কালো ঘর = সবচেয়ে বেশি মোট</span>
          </div>
        )}
        {!loading && rows.length > 30 && <div className="mt-2 flex items-center justify-end gap-2"><button disabled={page === 0} onClick={() => setPage((value) => Math.max(0, value - 1))} className="rounded-lg bg-[#039855] px-3 py-1 text-xs font-bold text-white disabled:bg-slate-100 disabled:text-slate-400">‹ আগের</button><span className="text-xs font-bold text-slate-600">{page + 1} / {Math.ceil(sorted.length / 30)}</span><button disabled={(page + 1) * 30 >= sorted.length} onClick={() => setPage((value) => value + 1)} className="rounded-lg bg-[#039855] px-3 py-1 text-xs font-bold text-white disabled:bg-slate-100 disabled:text-slate-400">পরের ›</button></div>}
      </div>

      <PerformanceDocumentationModal open={showDocumentation} onClose={() => setShowDocumentation(false)} canEdit />
    </section>
  );
}

function ColumnPicker({ stages, hidden, onChange, saveError = false }) {
  const [open, setOpen] = useState(false);
  const boxRef = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const close = (event) => { if (boxRef.current && !boxRef.current.contains(event.target)) setOpen(false); };
    const onKey = (event) => { if (event.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const columns = [
    ...FIXED_COLUMNS,
    ...stages.map((stage) => ({ key: stageKey(stage), label: stage, stage: true })),
    ...END_COLUMNS,
  ];
  const shownCount = columns.filter((c) => !hidden.has(c.key)).length;
  const toggle = (key) => {
    const next = new Set(hidden);
    if (next.has(key)) next.delete(key); else next.add(key);
    onChange([...next]);
  };
  const keepOthers = (keys) => [...hidden].filter((k) => !columns.some((c) => c.key === k)).concat(keys);

  return (
    <div className="relative" ref={boxRef}>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className={`rounded-lg border px-3 py-2 text-xs font-semibold hover:border-[#2554C7] hover:text-[#2554C7] ${open ? "border-[#2554C7] bg-[#F5F8FF] text-[#2554C7]" : "border-[#D0D5DD] bg-white text-[#344054]"}`}
        title="কোন কোন কলাম দেখাবে বেছে নিন"
      >
        কলাম ({shownCount}/{columns.length})
      </button>
      {open && (
        <div className="absolute right-0 top-full z-40 mt-1 w-64 rounded-xl border border-[#E4E7EC] bg-white p-3 shadow-xl">
          <div className="mb-2 flex items-center justify-between gap-2">
            <span className="text-xs font-black text-[#101828]">কলাম বাছাই</span>
            <div className="flex gap-2 text-[11px] font-semibold">
              <button type="button" onClick={() => onChange(keepOthers([]))} className="text-[#2554C7] hover:underline">সব</button>
              <button type="button" onClick={() => onChange(keepOthers(columns.map((c) => c.key)))} className="text-[#667085] hover:underline">কোনোটি না</button>
            </div>
          </div>
          <p className="mb-2 text-[10.5px] leading-snug text-[#98A2B3]">ক্রম ও বাণীবাহকের নাম সবসময় থাকে। বাছাই শুধু আপনার জন্য সংরক্ষিত থাকে (অন্য কারও টেবিল বদলায় না, যেকোনো ব্রাউজার / ফোনে একই) — নিজে না বদলানো পর্যন্ত একই থাকবে।</p>
          {saveError && <p className="mb-2 rounded bg-[#FEF3F2] px-2 py-1 text-[10.5px] font-semibold text-[#D92D20]">বাছাই সংরক্ষণ হয়নি — আবার চেষ্টা করুন।</p>}
          <div className="max-h-72 overflow-y-auto pr-1">
            {columns.map((c) => (
              <label key={c.key} className="flex cursor-pointer items-center gap-2 rounded px-1.5 py-1 text-xs text-[#344054] hover:bg-[#F9FAFB]">
                <input type="checkbox" checked={!hidden.has(c.key)} onChange={() => toggle(c.key)} className="h-3.5 w-3.5 accent-[#2554C7]" />
                <span className={c.stage ? "text-[#17368F]" : ""}>{c.label}</span>
                {c.stage && <span className="ml-auto text-[10px] text-[#98A2B3]">স্টেজ</span>}
              </label>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function StatChip({ label, value, dot, hint }) {
  return (
    <span className="inline-flex items-center gap-[5px] rounded-full border border-[#DCE3EC] bg-[#F8FAFC] px-[9px] py-0.5 text-[11px] text-[#334155]" title={hint}>
      <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full" style={{ background: dot }} />{label} <b className="tabular-nums text-[#0F172A]">{value}</b>
    </span>
  );
}

function ScoreBadge({ r }) {
  return (
    <span className={`rounded px-1.5 py-0.5 text-[11px] font-bold ${CATEGORY_COLOR[r.performance_category] || "bg-slate-100 text-slate-600"}`} title={CATEGORY_LABELS[r.performance_category] || r.performance_category}>
      {r.performance_score}
    </span>
  );
}
