// frontend/src/pages/admin/SheetsPage.jsx
// Compact registration sheets and standalone imported spreadsheets.
// - zoom in / out (ctrl + wheel, buttons, or the % select)
// - registration sheets are read-only (registrations are edited from Programs
//   → Registrations); imported sheets can be edited by authorized admins
// - CSV / PDF export (needs `sheets.export`)
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { sortChoices } from "../../utils/sortOptions.js";
import { createPortal } from "react-dom";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ProgramTypeSheetList } from "./ProgramTypeSheets.jsx";
import {
  commitImportedSheet, deleteImportedSheet, downloadSheetCsv, getImportedSheet, getSheet, listImportedSheets, listSheetAccess, listSheets,
  renameImportedSheet,
  previewImportedSheet, sendImportedSheetLeads, setSheetAccess, syncImportedSheet, updateSheetRow,
  updateImportedSheetCell,
  renameImportedSheetColumn,
} from "../../api/guest";
import usePagedList from "../../hooks/usePagedList.js";
import useDebounced from "../../hooks/useDebounced.js";
import LiveSearch from "../../components/LiveSearch.jsx";
import Pager, { formatTotal } from "../../components/Pager.jsx";
import { useAdminPageTitle } from "../../components/AdminPageTitleContext.jsx";
import { useRealtimeRefresh } from "../../realtime/RealtimeContext.jsx";
import { arrangeDataKeys } from "../../utils/dataArrangement.js";
import PeriodRangeFilter from "../../components/PeriodRangeFilter.jsx";
import FilterPopover, { FilterField } from "../../components/FilterPopover.jsx";
import DownloadButton from "../../components/DownloadButton.jsx";
import { fetchAllRows, printPdf, saveCsv } from "../../utils/exportList.js";
import { formatDate, formatDateTime, parseDhakaDate } from "../../utils/format.js";
import DeviceReviewPanel from "./DeviceReviewPanel.jsx";

const SHEET_PAGE = 30;
const ZOOMS = [60, 70, 80, 90, 100, 115, 130, 150];
const ZOOM_KEY = "qf_sheet_zoom";
const IMPORTED_LEAD_SEND_LIMIT = 500;

function readZoom() {
  try {
    const value = Number(localStorage.getItem(ZOOM_KEY));
    return ZOOMS.includes(value) ? value : 90;
  } catch {
    return 90;
  }
}

function labelFor(key, labels) {
  return labels[key] || key.replace(/_/g, " ");
}

function formatLastModified(value) {
  if (!value) return "—";
  return formatDateTime(value);
}

function reviewRowCellBorder(pending, left = false, right = false) {
  if (!pending) return undefined;
  return {
    borderTop: "2px solid #101828",
    borderBottom: "2px solid #101828",
    ...(left ? { borderLeft: "2px solid #101828" } : {}),
    ...(right ? { borderRight: "2px solid #101828" } : {}),
  };
}

function sortSheetRows(rows, sortKey, sortDir) {
  return [...rows].sort((a, b) => {
    let av; let bv;
    if (sortKey === "date") { av = parseDhakaDate(a.created_at)?.getTime() || 0; bv = parseDhakaDate(b.created_at)?.getTime() || 0; }
    else if (sortKey === "reg_id") { av = a.reg_id || ""; bv = b.reg_id || ""; }
    else { av = a.data?.[sortKey] ?? ""; bv = b.data?.[sortKey] ?? ""; }
    if (typeof av === "number" && typeof bv === "number") return sortDir === "asc" ? av - bv : bv - av;
    av = String(av).toLowerCase(); bv = String(bv).toLowerCase();
    if (av < bv) return sortDir === "asc" ? -1 : 1;
    if (av > bv) return sortDir === "asc" ? 1 : -1;
    return 0;
  });
}

function detectLeadColumns(columns) {
  const normalize = (value) => String(value || "").trim().toLocaleLowerCase().replace(/[\s_.\-()/]+/g, "");
  const aliases = {
    full_name: ["fullname", "name", "guestname", "clientname", "customername", "নাম", "অতিথিরনাম"],
    mobile: ["mobile", "mobilenumber", "phone", "phonenumber", "contactnumber", "cellphone", "মোবাইল", "মোবাইলনম্বর", "ফোন", "ফোননম্বর", "হোয়াটসঅ্যাপ"],
    email: ["email", "emailaddress", "ইমেইল", "ইমেইলঠিকানা"],
    remarks: ["remarks", "remark", "comment", "comments", "note", "notes", "মন্তব্য", "মতামত", "নোট"],
  };
  const keys = columns.map(normalize);
  return Object.fromEntries(Object.entries(aliases).map(([field, names]) => {
    const index = keys.findIndex((key) => names.includes(key));
    return [field, index < 0 ? "" : String(index)];
  }));
}

export default function SheetsPage({ onLoggedOut, leftSlot = null }) {
  const [projects, setProjects] = useState([]);
  const [importedSheets, setImportedSheets] = useState([]);
  const [importGroups, setImportGroups] = useState([]);
  const [canImport, setCanImport] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [syncingImportedId, setSyncingImportedId] = useState(null);
  const [deletingImportedId, setDeletingImportedId] = useState(null);
  const { projectId, importedSheetId } = useParams(); // one sheet per URL (Back works)
  const navigate = useNavigate();
  // list view: every sheet, or the program-wise sheets grouped by program type (?sv=types)
  const [searchParams, setSearchParams] = useSearchParams();
  const byType = searchParams.get("sv") === "types";
  const setByType = (on) => setSearchParams((prev) => {
    const next = new URLSearchParams(prev);
    if (on) next.set("sv", "types"); else next.delete("sv");
    return next;
  }, { replace: true });
  const [error, setError] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [projectQuery, setProjectQuery] = useState("");
  const [listRange, setListRange] = useState({ from: "", to: "" }); // program list: last-change date
  const [listRangeKey, setListRangeKey] = useState(0);
  const [listPage, setListPage] = useState(0); // program list: 30 sheets a page
  const [listSort, setListSort] = useState("modified:desc"); // program list order (filter card → সাজান)
  useEffect(() => { setListPage(0); }, [projectQuery, listRange.from, listRange.to, listSort]);
  const [sortKey, setSortKey] = useState("date");
  const [sortDir, setSortDir] = useState("desc");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [hiddenCols, setHiddenCols] = useState(new Set());
  const [colPickerOpen, setColPickerOpen] = useState(false);
  const [zoom, setZoom] = useState(readZoom);
  const [editing, setEditing] = useState(null); // { rowId, key }
  const [rowDetail, setRowDetail] = useState(null); // registration shown in the pop card
  const [saveState, setSaveState] = useState({}); // "rowId:key" -> saving | saved | error
  const [accessTarget, setAccessTarget] = useState(null);
  const gridRef = useRef(null);
  const colPickerButtonRef = useRef(null);
  useEffect(() => {
    if (!colPickerOpen) return;
    const onKey = (event) => {
      if (event.key === "Escape") { setColPickerOpen(false); colPickerButtonRef.current?.focus(); }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [colPickerOpen]);

  const loadProjects = useCallback(() => {
    listSheets()
      .then((res) => setProjects(res.data))
      .catch((err) => {
        if (err.response?.status === 401) onLoggedOut?.();
        else setError(err.response?.data?.detail || "শিটের তালিকা লোড করা যায়নি।");
      });
  }, [onLoggedOut]);

  useEffect(() => { loadProjects(); }, [loadProjects]);
  const loadImportedSheets = useCallback(() => {
    listImportedSheets()
      .then((res) => {
        setImportedSheets(res.data.items || []);
        setImportGroups(res.data.import_groups || []);
        setCanImport(Boolean(res.data.can_import));
      })
      .catch((err) => {
        if (err.response?.status === 401) onLoggedOut?.();
        else setError(err.response?.data?.detail || "ইমপোর্ট করা শিটের তালিকা লোড করা যায়নি।");
      });
  }, [onLoggedOut]);
  useEffect(() => {
    if (!projectId && !importedSheetId) loadImportedSheets();
  }, [projectId, importedSheetId, loadImportedSheets]);

  async function removeImportedSheet(item) {
    if (!window.confirm(`"${item.name}" শিটটি স্থায়ীভাবে মুছবেন? পাঠানো task lead-গুলো task list-এ থাকবে।`)) return;
    setDeletingImportedId(item.id);
    setError("");
    try {
      await deleteImportedSheet(item.id);
      loadImportedSheets();
    } catch (err) {
      setError(err.response?.data?.detail || "ইমপোর্ট করা শিট মোছা যায়নি।");
    } finally {
      setDeletingImportedId(null);
    }
  }

  // Part-by-part: render 30 rows immediately and fetch following pages on demand.
  const sq = useDebounced(searchQuery.trim(), 150);
  const list = usePagedList(
    (cursor) => getSheet(projectId, { q: sq || undefined, date_from: dateFrom || undefined, date_to: dateTo || undefined, limit: SHEET_PAGE, cursor }),
    [projectId, sq, dateFrom, dateTo],
    { enabled: Boolean(projectId), persistKey: `sheets:${projectId}:${sq}:${dateFrom}:${dateTo}` },
  );
  const sheet = useMemo(() => (projectId && list.data ? { ...list.data, rows: list.rows } : null), [projectId, list.data, list.rows]);
  const loading = list.loading;
  const setSheet = (fn) => list.updateRows((rows) => fn({ rows }).rows);
  const loadSheet = () => list.reload();
  const reloadSheet = list.reload;

  const selected = useMemo(() => {
    if (!projectId) return null;
    return projects.find((p) => p.id === projectId) || (sheet?.project?.id === projectId ? sheet.project : { id: projectId, name: "" });
  }, [projectId, projects, sheet]);
  useAdminPageTitle(selected?.name || (importedSheetId ? "ইমপোর্ট করা শিট" : null));

  useEffect(() => {
    setEditing(null);
    setSearchQuery("");
    setSortKey("date");
    setSortDir("desc");
    setHiddenCols(new Set());
  }, [projectId]);

  useRealtimeRefresh(["projects", "registrations"], () => {
    loadProjects();
    // don't yank the grid away while someone is typing in a cell
    if (selected && !editing) loadSheet();
  });
  useEffect(() => {
    const refreshDeviceReviews = (event) => {
      if (event.detail?.projectId !== projectId) return;
      reloadSheet();
      loadProjects();
    };
    window.addEventListener("qf:device-review-resolved", refreshDeviceReviews);
    return () => window.removeEventListener("qf:device-review-resolved", refreshDeviceReviews);
  }, [projectId, reloadSheet, loadProjects]);

  useEffect(() => {
    try { localStorage.setItem(ZOOM_KEY, String(zoom)); } catch { /* storage blocked */ }
  }, [zoom]);

  // ctrl / ⌘ + wheel zooms the grid (not the whole page)
  useEffect(() => {
    const el = gridRef.current;
    if (!el) return undefined;
    const onWheel = (e) => {
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      setZoom((z) => {
        const i = ZOOMS.indexOf(z);
        return e.deltaY < 0 ? ZOOMS[Math.min(ZOOMS.length - 1, i + 1)] : ZOOMS[Math.max(0, i - 1)];
      });
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [sheet]);

  const labels = useMemo(() => Object.fromEntries((sheet?.fields || []).map((f) => [f.key, f.label])), [sheet]);

  // columns: form fields in form order, then any extra keys found in the data
  const allKeys = useMemo(() => {
    if (!sheet) return [];
    const ordered = sheet.fields.map((f) => f.key);
    const extra = new Set();
    sheet.rows.forEach((r) => Object.keys(r.data || {}).forEach((k) => { if (!ordered.includes(k)) extra.add(k); }));
    return [...ordered, ...arrangeDataKeys([...extra])];
  }, [sheet]);
  const columns = allKeys.filter((k) => !hiddenCols.has(k));
  const showDate = !hiddenCols.has("__date");
  const showPayment = Boolean(sheet?.project?.enable_payment) && !hiddenCols.has("__payment");
  const reviewRightCell = showPayment ? "payment" : columns.length ? "field" : showDate ? "date" : "index";

  const processed = useMemo(() => {
    if (!sheet) return [];
    // search + date filters run on the server; here only the page is sorted
    return sortSheetRows(sheet.rows, sortKey, sortDir);
  }, [sheet, sortKey, sortDir]);

  function handleSort(key) {
    if (sortKey === key) setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    else { setSortKey(key); setSortDir("asc"); }
  }

  function toggleCol(key) {
    setHiddenCols((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key); else next.add(key);
      return next;
    });
  }

  async function saveCell(row, key, value) {
    const id = `${row.id}:${key}`;
    const before = row.data?.[key] ?? "";
    if (String(before) === String(value)) return;
    // optimistic update
    setSheet((s) => ({ ...s, rows: s.rows.map((r) => (r.id === row.id ? { ...r, data: { ...r.data, [key]: value } } : r)) }));
    setSaveState((st) => ({ ...st, [id]: "saving" }));
    try {
      const res = await updateSheetRow(sheet.project.id, row.id, { [key]: value });
      setSheet((s) => ({ ...s, rows: s.rows.map((r) => (r.id === row.id ? { ...r, data: res.data.data } : r)) }));
      setSaveState((st) => ({ ...st, [id]: "saved" }));
      setTimeout(() => setSaveState((st) => {
        if (st[id] !== "saved") return st;
        const next = { ...st };
        delete next[id];
        return next;
      }), 1500);
    } catch (err) {
      setSheet((s) => ({ ...s, rows: s.rows.map((r) => (r.id === row.id ? { ...r, data: { ...r.data, [key]: before } } : r)) }));
      setSaveState((st) => ({ ...st, [id]: "error" }));
      setError(err.response?.data?.detail || "সংরক্ষণ করা যায়নি — আগের মান ফিরিয়ে দেওয়া হয়েছে।");
    }
  }

  // download = the whole (searched / dated) sheet, every page — in the
  // grid's column choice and sort order
  const isFiltered = Boolean(sq || dateFrom || dateTo);
  function exportHeaders() {
    const headers = ["ক্রম"];
    if (showDate) headers.push("তারিখ");
    columns.forEach((f) => headers.push(labelFor(f, labels)));
    if (showPayment) headers.push("পেমেন্ট");
    return headers;
  }
  async function exportRows(onProgress) {
    const all = await fetchAllRows((cursor, limit) => getSheet(projectId, {
      q: sq || undefined, date_from: dateFrom || undefined, date_to: dateTo || undefined, limit, cursor,
    }), { pageSize: 1000, onProgress });
    return sortSheetRows(all, sortKey, sortDir).map((r, index) => {
      const row = [index + 1];
      if (showDate) row.push(formatDate(r.created_at));
      columns.forEach((f) => row.push(String(r.data?.[f] ?? "")));
      if (showPayment) row.push(r.payment_status || "");
      return row;
    });
  }

  async function downloadCSV({ onProgress }) {
    const name = `${selected?.name || "registrations"}.csv`;
    try {
      // whole filtered sheet, streamed by the server
      await downloadSheetCsv(projectId, { q: sq || undefined, date_from: dateFrom || undefined, date_to: dateTo || undefined }, name);
    } catch {
      saveCsv(name, exportHeaders(), await exportRows(onProgress));
    }
  }

  async function downloadPDF({ onProgress }) {
    const rows = await exportRows(onProgress);
    await printPdf({ title: selected?.name || "রেজিস্ট্রেশন", subtitle: `${rows.length} টি · ${formatDateTime(new Date())}`, headers: exportHeaders(), rows, filename: selected?.name || "registrations" });
  }

  const filteredProjects = [
    ...projects.map((project) => ({ ...project, is_imported: false })),
    ...importedSheets.map((item) => ({
      ...item,
      is_imported: true,
      registrations_count: item.row_count,
      last_modified_at: item.synced_at,
    })),
  ].filter((p) => {
    if (projectQuery.trim() && !p.name.toLowerCase().includes(projectQuery.trim().toLowerCase())) return false;
    // date filter: the day the sheet last changed (or the program was created)
    const day = String(p.last_modified_at || p.created_at || "").slice(0, 10);
    if (listRange.from && (!day || day < listRange.from)) return false;
    if (listRange.to && (!day || day > listRange.to)) return false;
    return true;
  });
  const LIST_PAGE = 30;
  {
    const [field, dir] = listSort.split(":");
    const key = (p) => field === "name" ? (p.name || "").toLowerCase()
      : field === "regs" ? Number(p.is_imported ? p.row_count || 0 : p.registrations_count || 0)
      : parseDhakaDate(p.last_modified_at || p.created_at)?.getTime() || 0;
    filteredProjects.sort((a, b) => {
      const x = key(a), y = key(b);
      const c = typeof x === "string" ? x.localeCompare(y, "bn", { numeric: true, sensitivity: "base" }) : x - y;
      return dir === "desc" ? -c : c;
    });
  }
  const listPages = Math.max(1, Math.ceil(filteredProjects.length / LIST_PAGE));
  const safeListPage = Math.min(listPage, listPages - 1);
  const pagedProjects = filteredProjects.slice(safeListPage * LIST_PAGE, (safeListPage + 1) * LIST_PAGE);
  const canEdit = false; // sheets are read-only (Programs → Registrations edits a registration)
  const fontPx = (12 * zoom) / 100;

  if (importedSheetId) {
    return <ImportedSheetDetail sheetId={importedSheetId} onBack={() => navigate("/admin/events?tab=sheets")} onLoggedOut={onLoggedOut} />;
  }

  // ── project list ──
  if (!selected) {
    return (
      <div className={leftSlot ? "w-full max-w-none py-3" : "w-full px-0.5 py-1 sm:px-1.5 sm:py-2"}>
        {/* inside the Program section: প্রোগ্রাম | শিট tabs on the left, the sheet tools on the right (no box) */}
        <div className={`mb-3 flex flex-wrap items-center gap-2 ${leftSlot ? "qf-sticky-bar" : ""}`}>
          {leftSlot}
          <div className="inline-flex overflow-hidden rounded-lg border border-[#D0D5DD] bg-white text-xs font-bold" role="group" aria-label="শিটের ভিউ">
            <button type="button" onClick={() => setByType(false)} aria-pressed={!byType}
              className={`px-3 py-2 ${!byType ? "bg-[#2554C7] text-white" : "text-[#344054] hover:text-[#2554C7]"}`}>সব শিট</button>
            <button type="button" onClick={() => setByType(true)} aria-pressed={byType}
              className={`border-l border-[#D0D5DD] px-3 py-2 ${byType ? "bg-[#2554C7] text-white" : "text-[#344054] hover:text-[#2554C7]"}`}>প্রোগ্রামের ধরন অনুযায়ী</button>
          </div>
          <div className="ml-auto flex w-full min-w-0 flex-wrap items-center justify-end gap-1.5 sm:w-auto">
            <LiveSearch
              className="min-w-[180px] flex-1 sm:w-64 sm:flex-none"
              inputClassName="h-[38px] text-xs"
              value={projectQuery}
              onChange={setProjectQuery}
              placeholder="শিট বা প্রোগ্রাম খুঁজুন…"
              delay={0}
            />
            {!byType && <FilterPopover activeCount={(listRange.from || listRange.to ? 1 : 0) + (listSort !== "modified:desc" ? 1 : 0)}
              onReset={() => { setListRange({ from: "", to: "" }); setListRangeKey((k) => k + 1); setListSort("modified:desc"); }}>
              <FilterField label="">
                <select value={listSort} onChange={(e) => setListSort(e.target.value)}
                  className="h-[38px] w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 outline-none focus:border-blue-500">
                  {sortChoices({ date: "modified" }).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                </select>
              </FilterField>
              <FilterField label="সর্বশেষ পরিবর্তনের তারিখ">
                <PeriodRangeFilter key={listRangeKey} hideClear stacked onChange={(range) => setListRange({ from: range.dateFrom, to: range.dateTo })} />
              </FilterField>
            </FilterPopover>}
            {canImport && !byType && (
              <button
                type="button"
                onClick={() => setImportOpen(true)}
                title="শিট ইমপোর্ট"
                aria-label="শিট ইমপোর্ট"
                className="inline-flex h-[38px] items-center justify-center gap-1 rounded-lg bg-[#2554C7] px-3 text-xs font-bold text-white hover:bg-[#17368F] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF]"
              >
                <i className="ti ti-plus sm:hidden" aria-hidden="true" />
                <span className="hidden sm:inline">+ ইমপোর্ট</span>
              </button>
            )}
          </div>
        </div>
        {error && !byType && <div className="mb-3 rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs text-[#D92D20]">{error}</div>}
        {byType ? <ProgramTypeSheetList onLoggedOut={onLoggedOut} query={projectQuery} /> : (<>
        <div className={`overflow-hidden border-y border-[#E4E7EC] bg-white ${leftSlot ? "qf-edge" : "border-x"}`}>
          <table className="w-full text-xs">
            <thead className="bg-[#F5F8FF] text-[#475467]">
              <tr>
                <th className="w-10 whitespace-nowrap px-3 py-2 text-left font-bold">ক্রম</th>
                <th className="whitespace-nowrap px-3 py-2 text-left font-bold">শিট / প্রোগ্রাম</th>
                <th className="whitespace-nowrap px-2 py-2 text-right font-bold sm:px-3"><span className="sm:hidden">রেজি./সারি</span><span className="hidden sm:inline">রেজিস্ট্রেশন / সারি</span></th>
                <th className="hidden whitespace-nowrap px-3 py-2 text-left font-bold md:table-cell">সর্বশেষ পরিবর্তন</th>
                <th className="hidden whitespace-nowrap px-3 py-2 text-center font-bold sm:table-cell">ধরন / অবস্থা</th>
                <th className="whitespace-nowrap px-2 py-2 text-right font-bold sm:px-3"><span className="sr-only sm:not-sr-only">অ্যাক্সেস</span></th>
              </tr>
            </thead>
            <tbody>
              {pagedProjects.map((p, index) => (
                <tr key={`${p.is_imported ? "imported" : "program"}-${p.id}`}
                  onClick={() => navigate(p.is_imported ? `/admin/sheets/imported/${p.id}` : `/admin/sheets/${p.id}`)}
                  className="relative cursor-pointer border-t border-[#F1F2F4] transition-all duration-150 hover:z-10 hover:scale-[1.012] hover:bg-[#D6E4FF] hover:shadow-[inset_4px_0_0_#2554C7,0_6px_16px_rgba(16,24,40,0.14)] [&:hover>td]:py-3 [&:hover_td:first-child_.truncate]:text-[#17368F]">
                  <td className="whitespace-nowrap px-3 py-2 font-mono text-[11px] font-bold text-[#2554C7]">{safeListPage * LIST_PAGE + index + 1}</td>
                  <td className="w-full max-w-0 px-3 py-2 font-semibold text-[#101828]">
                    <div className="flex min-w-0 items-center gap-2.5">
                      <span className="flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-lg bg-[#EEF4FF] text-[#2554C7] ring-1 ring-inset ring-[#D1E0FF]" aria-hidden="true">
                        <i className="ti ti-file-spreadsheet" style={{ fontSize: 18 }} />
                      </span>
                      <div className="flex min-w-0 items-center gap-2">
                        <span className="truncate">{p.name}</span>
                        {p.is_imported && <span className="shrink-0 rounded-full bg-[#ECFDF3] px-2 py-0.5 text-[10px] font-bold text-[#027A48]">ইমপোর্ট</span>}
                        {p.group_name && <span className="hidden flex-shrink-0 rounded-full bg-[#F4F3FF] px-2 py-0.5 text-[10px] font-semibold text-[#5925DC] sm:inline">{p.group_name}</span>}
                      </div>
                    </div>
                  </td>
                  <td className="whitespace-nowrap px-2 py-2 text-right font-bold text-[#2554C7] sm:px-3">
                    {Number(p.is_imported ? p.row_count || 0 : p.registrations_count || 0).toLocaleString()}
                    {!p.is_imported && Number(p.device_review_pending_count || 0) > 0 && (
                      <span className="ml-1 rounded-full bg-[#F79009] px-1.5 py-0.5 text-[9px] font-black text-white" title="ডিভাইস অনুমতির অপেক্ষায় থাকা রেজিস্ট্রেশন">
                        অনুমতি {Number(p.device_review_pending_count).toLocaleString()}
                      </span>
                    )}
                  </td>
                  <td className="hidden whitespace-nowrap px-3 py-2 text-[11px] text-[#667085] md:table-cell">{formatLastModified(p.last_modified_at)}</td>
                  <td className="hidden whitespace-nowrap px-3 py-2 text-center sm:table-cell">
                    {p.is_imported
                      ? <span className="rounded-full bg-[#F2F4F7] px-2 py-0.5 text-[10px] font-bold text-[#475467]">{p.source_type === "google" ? "Google Sheets" : "ফাইল"}</span>
                      : <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${p.published ? "bg-[#ECFDF3] text-[#027A48]" : "bg-[#F2F4F7] text-[#667085]"}`}>{p.published ? "প্রকাশিত" : "খসড়া"}</span>}
                  </td>
                  <td className="whitespace-nowrap px-2 py-2 text-right sm:px-3">
                    {p.is_imported && p.source_type === "google" && p.can_sync && (
                      <button
                        type="button"
                        disabled={syncingImportedId === p.id}
                        onClick={async (event) => {
                          event.stopPropagation();
                          setSyncingImportedId(p.id);
                          try {
                            await syncImportedSheet(p.id);
                            loadImportedSheets();
                          } catch (err) {
                            setError(err.response?.data?.detail || "Google Sheet সিঙ্ক করা যায়নি।");
                          } finally {
                            setSyncingImportedId(null);
                          }
                        }}
                        title="Google Sheet থেকে নতুন তথ্য আনুন"
                        aria-label={`${p.name} সিঙ্ক করুন`}
                        className="mr-1 inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[#D0D5DD] text-[#344054] hover:border-[#2554C7] hover:text-[#2554C7] disabled:opacity-50 sm:h-auto sm:w-auto sm:px-2 sm:py-1"
                      >
                        <i className={`ti ${syncingImportedId === p.id ? "ti-loader-2 animate-spin" : "ti-refresh"}`} aria-hidden="true" />
                      </button>
                    )}
                    {p.is_imported && p.can_delete && (
                      <button
                        type="button"
                        disabled={deletingImportedId === p.id}
                        onClick={(event) => {
                          event.stopPropagation();
                          removeImportedSheet(p);
                        }}
                        title="ইমপোর্ট করা শিট স্থায়ীভাবে মুছুন"
                        aria-label={`${p.name} শিট মুছুন`}
                        className="mr-1 inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[#FDA29B] text-[#B42318] hover:bg-[#FEF3F2] disabled:opacity-50 sm:h-auto sm:w-auto sm:px-2 sm:py-1"
                      >
                        <i className={`ti ${deletingImportedId === p.id ? "ti-loader-2 animate-spin" : "ti-trash"}`} aria-hidden="true" />
                      </button>
                    )}
                    {!p.is_imported && p.can_manage_access && (
                      <button
                        type="button"
                        onClick={(event) => { event.stopPropagation(); setAccessTarget(p); }}
                        title="অ্যাক্সেস পরিচালনা"
                        aria-label="অ্যাক্সেস পরিচালনা"
                        className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[#D0D5DD] bg-white text-[10px] font-bold text-[#344054] hover:border-[#2554C7] hover:text-[#2554C7] sm:h-auto sm:w-auto sm:px-2 sm:py-1"
                      >
                        <i className="ti ti-user-shield text-[15px] sm:hidden" aria-hidden="true" />
                        <span className="hidden sm:inline">পরিচালনা</span>
                      </button>
                    )}
                  </td>
                </tr>
              ))}
              {filteredProjects.length === 0 && (
                <tr><td colSpan={6} className="px-3 py-10 text-center text-[#98A2B3]">কোনো শিট পাওয়া যায়নি।</td></tr>
              )}
            </tbody>
          </table>
        </div>
        {filteredProjects.length > LIST_PAGE && (
          <div className="mt-3 flex flex-wrap items-center justify-end gap-2">
            <span className="mr-auto text-xs text-[#667085]">{safeListPage * LIST_PAGE + 1}–{Math.min(filteredProjects.length, (safeListPage + 1) * LIST_PAGE)} / মোট <b className="text-[#101828]">{filteredProjects.length}</b>টি শিট</span>
            <button type="button" disabled={safeListPage === 0} onClick={() => setListPage(safeListPage - 1)}
              className="rounded-lg bg-[#2554C7] px-3 py-1.5 text-xs font-bold text-white hover:bg-[#17368F] disabled:bg-[#F2F4F7] disabled:text-[#98A2B3]">‹ আগের</button>
            <span className="text-xs font-bold text-[#344054]">পেজ {safeListPage + 1} / {listPages}</span>
            <button type="button" disabled={safeListPage + 1 >= listPages} onClick={() => setListPage(safeListPage + 1)}
              className="rounded-lg bg-[#2554C7] px-3 py-1.5 text-xs font-bold text-white hover:bg-[#17368F] disabled:bg-[#F2F4F7] disabled:text-[#98A2B3]">পরের ›</button>
          </div>
        )}
        </>)}
        {accessTarget && <SheetAccessModal project={accessTarget} onClose={() => setAccessTarget(null)} />}
        {importOpen && (
          <ImportedSheetModal
            groups={importGroups}
            onClose={() => setImportOpen(false)}
            onCreated={() => { setImportOpen(false); setListPage(0); loadImportedSheets(); }}
          />
        )}
      </div>
    );
  }

  // ── one sheet ──
  return (
    <div className="flex h-full min-h-0 w-full flex-col px-0.5 py-1 sm:px-1.5 sm:py-2">
      {/* header + toolbar in one compact strip */}
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <button onClick={() => navigate("/admin/events?tab=sheets")} className="rounded-full border border-[#D0D5DD] bg-white px-2.5 py-1 text-[11px] font-bold text-[#344054] hover:border-[#2554C7] hover:text-[#2554C7]">
          <i className="ti ti-arrow-left mr-0.5" aria-hidden="true" />শিট
        </button>
        <span className="text-[11px] text-[#98A2B3]">{sheet ? `${formatTotal(list)} সারি` : ""}</span>
        <span className="rounded-full bg-[#F2F4F7] px-2 py-0.5 text-[10px] font-bold text-[#475467]"><i className="ti ti-lock mr-0.5" aria-hidden="true" />শুধু দেখার জন্য</span>
        <div className="ml-auto flex items-center gap-1.5">
          <div className="flex items-center overflow-hidden rounded-lg border border-[#E4E7EC] bg-white" title="জুম (Ctrl + মাউস হুইল)">
            <button type="button" onClick={() => setZoom((z) => ZOOMS[Math.max(0, ZOOMS.indexOf(z) - 1)])} className="px-2 py-1 text-sm font-bold text-[#344054] hover:bg-[#F2F4F7]" aria-label="ছোট করুন">−</button>
            <select value={zoom} onChange={(e) => setZoom(Number(e.target.value))} className="border-x border-[#E4E7EC] bg-white px-1 py-1 text-[11px] font-bold text-[#344054] outline-none" aria-label="জুম">
              {ZOOMS.map((z) => <option key={z} value={z}>{z}%</option>)}
            </select>
            <button type="button" onClick={() => setZoom((z) => ZOOMS[Math.min(ZOOMS.length - 1, ZOOMS.indexOf(z) + 1)])} className="px-2 py-1 text-sm font-bold text-[#344054] hover:bg-[#F2F4F7]" aria-label="বড় করুন">+</button>
          </div>
          {sheet?.can_export && sheet.rows.length > 0 && (
            <>
              <DownloadButton onCsv={downloadCSV} onPdf={downloadPDF} filtered={isFiltered} total={list} label="ডাউনলোড"
                buttonClassName="flex items-center gap-1 rounded-lg bg-[#2554C7] px-2.5 py-1 text-[11px] font-bold text-white hover:bg-[#17368F]" />
            </>
          )}
        </div>
      </div>

      {sheet && <Pager list={list} pageSize={SHEET_PAGE} className="mb-1.5" compact />}
      {sheet && sheet.rows.length > 0 && (
        <div className="mb-2 flex flex-wrap items-center gap-1.5">
          <div className="ml-auto flex w-full flex-wrap items-center justify-end gap-1.5 sm:w-auto">
          <LiveSearch
            className="min-w-[160px] flex-1 sm:w-64 sm:flex-none"
            inputClassName="!py-1 text-[11px] bg-[#FAFBFC] focus:bg-white"
            placeholder="নাম, মোবাইল, ইমেইল…"
            value={searchQuery}
            onChange={setSearchQuery}
          />
            <PeriodRangeFilter onChange={(range) => { setDateFrom(range.dateFrom); setDateTo(range.dateTo); }} />
            <div className="relative">
            <button ref={colPickerButtonRef} type="button" aria-haspopup="dialog" aria-expanded={colPickerOpen} onClick={() => setColPickerOpen((o) => !o)} className="rounded-lg border border-[#E4E7EC] px-2.5 py-1 text-[11px] font-semibold text-[#344054] hover:border-[#2554C7] hover:text-[#2554C7]">
              ⚙ কলাম ({columns.length + (showDate ? 1 : 0) + 2})
            </button>
            {colPickerOpen && (
              <>
                <div className="fixed inset-0 z-50 hidden sm:block" onClick={() => setColPickerOpen(false)} />
                <div role="dialog" aria-label="কলাম নির্বাচন" className="absolute right-0 z-[60] mt-1 hidden max-h-72 w-64 overflow-y-auto rounded-xl border border-[#E4E7EC] bg-white p-1.5 shadow-lg sm:block">
                  <ColumnOptions showDate={showDate} hiddenCols={hiddenCols} toggleCol={toggleCol} payment={sheet.project.enable_payment} allKeys={allKeys} labels={labels} />
                </div>
                {createPortal(
                  <div className="fixed inset-0 z-[250] flex items-center justify-center bg-slate-950/40 p-4 sm:hidden" onClick={() => setColPickerOpen(false)}>
                    <div role="dialog" aria-modal="true" aria-label="কলাম নির্বাচন" className="flex max-h-[calc(100dvh-2rem)] w-full max-w-sm flex-col overflow-hidden rounded-2xl border border-[#E4E7EC] bg-white shadow-2xl" onClick={(event) => event.stopPropagation()}>
                      <div className="flex shrink-0 items-center justify-between border-b border-[#E4E7EC] px-4 py-3">
                        <h3 className="text-base font-bold text-[#101828]">কলাম নির্বাচন</h3>
                        <button type="button" aria-label="বন্ধ করুন" onClick={() => setColPickerOpen(false)} className="flex h-9 w-9 items-center justify-center rounded-lg text-xl text-[#475467] hover:bg-slate-100">×</button>
                      </div>
                      <div className="min-h-0 overflow-y-auto overscroll-contain p-2">
                        <ColumnOptions showDate={showDate} hiddenCols={hiddenCols} toggleCol={toggleCol} payment={sheet.project.enable_payment} allKeys={allKeys} labels={labels} />
                      </div>
                      <div className="shrink-0 border-t border-[#E4E7EC] p-3">
                        <button type="button" onClick={() => setColPickerOpen(false)} className="w-full rounded-lg bg-[#2554C7] py-2.5 text-sm font-bold text-white">সম্পন্ন</button>
                      </div>
                    </div>
                  </div>, document.body,
                )}
              </>
            )}
          </div>
          {(searchQuery || dateFrom || dateTo) && (
            <button onClick={() => { setSearchQuery(""); setDateFrom(""); setDateTo(""); }} className="rounded-lg px-2 py-1 text-[11px] font-semibold text-[#D92D20] hover:bg-[#FEF3F2]">রিসেট</button>
          )}
          </div>
        </div>
      )}

      {error && <div className="mb-2 rounded-lg bg-[#FEF3F2] px-3 py-1.5 text-[11px] text-[#D92D20]">{error} <button className="ml-2 underline" onClick={() => setError("")}>ঠিক আছে</button></div>}
      <DeviceReviewPanel
        projectId={projectId}
        reviews={sheet?.device_reviews || []}
        canConfirm={Boolean(sheet?.can_confirm_device_reviews)}
      />
      {sheet?.rows.some((row) => row.device_group_color) && (
        <div className="mb-2 rounded-lg border border-[#D0D5DD] bg-white px-3 py-2 text-[11px] font-medium text-[#475467]">
          একই রঙ = একই ডিভাইসের রেজিস্ট্রেশন (অনুমতি বাকি থাকলেও); কালো বর্ডার = ৪র্থ জমা, অনুমতির অপেক্ষায়।
        </div>
      )}
      {loading && !sheet && <div className="py-10 text-center text-sm text-[#667085]">লোড হচ্ছে…</div>}
      {sheet && sheet.rows.length === 0 && (
        <div className="rounded-xl border border-dashed border-[#D0D5DD] bg-white py-12 text-center text-sm text-[#98A2B3]">এই প্রোগ্রামে কোনো রেজিস্ট্রেশন নেই।</div>
      )}
      {sheet && sheet.rows.length > 0 && processed.length === 0 && (
        <div className="rounded-xl border border-dashed border-[#D0D5DD] bg-white py-12 text-center text-sm text-[#98A2B3]">কোনো ফলাফল পাওয়া যায়নি — ফিল্টার পরিবর্তন করে দেখুন।</div>
      )}

      {sheet && processed.length > 0 && (
        <div ref={gridRef} className="qf-sheet min-h-0 flex-1 overflow-auto border border-[#D6DEEB] bg-white" style={{ fontSize: `${fontPx}px`, maxHeight: "calc(100vh - 170px)" }}>
          <table className="w-max min-w-full border-collapse">
            <thead className="sticky top-0 z-10">
              <tr className="bg-[#EEF3FC] text-[#344054]">
                <th className="sticky left-0 z-20 border-b border-r border-[#D6DEEB] bg-[#EEF3FC] px-[0.6em] py-[0.45em] text-left font-bold text-[#98A2B3]">#</th>
                {showDate && <SortableTh label="তারিখ" active={sortKey === "date"} dir={sortDir} onClick={() => handleSort("date")} />}
                {columns.map((f) => (
                  <SortableTh key={f} label={labelFor(f, labels)} active={sortKey === f} dir={sortDir} onClick={() => handleSort(f)} />
                ))}
                {showPayment && <th className="border-b border-r border-[#D6DEEB] px-[0.6em] py-[0.45em] text-left font-bold">পেমেন্ট</th>}
              </tr>
            </thead>
            <tbody>
              {processed.map((r, i) => (
                <tr
                  key={r.id}
                  title={r.device_review_pending ? "ডিভাইস অনুমতির অপেক্ষায় থাকা অতিরিক্ত জমা" : r.complete === false ? "অসম্পূর্ণ — পেমেন্ট হয়নি, তাই এখনো লিড হয়নি" : "পুরো তথ্য দেখতে ক্লিক করুন"}
                  style={r.device_group_color ? { backgroundColor: r.device_group_color } : undefined}
                  onClick={() => !editing && setRowDetail(r)}
                  className={`relative cursor-pointer transition-all duration-150 hover:z-10 hover:scale-[1.003] hover:border-[#2554C7] hover:bg-[#EEF4FF] hover:shadow-md ${
                    r.device_review_pending ? "bg-[#FFFAEB]" : r.complete === false ? "bg-[#FEE4E2]" : i % 2 === 0 ? "bg-white" : "bg-[#F7F9FD]"
                  }`}
                >
                  <td style={reviewRowCellBorder(r.device_review_pending, true, reviewRightCell === "index")} className="sticky left-0 z-[5] border-b border-r border-[#E6EBF3] bg-inherit px-[0.6em] py-[0.35em] font-mono text-[#98A2B3]">{list.pageIndex * SHEET_PAGE + i + 1}</td>
                  {showDate && (
                    <td style={reviewRowCellBorder(r.device_review_pending, false, reviewRightCell === "date")} className="whitespace-nowrap border-b border-r border-[#E6EBF3] px-[0.6em] py-[0.35em] text-[#667085]">{formatDate(r.created_at)}</td>
                  )}
                  {columns.map((f, columnIndex) => {
                    const cellId = `${r.id}:${f}`;
                    const isEditing = editing && editing.rowId === r.id && editing.key === f;
                    const state = saveState[cellId];
                    return (
                      <td
                        key={f}
                        style={reviewRowCellBorder(
                          r.device_review_pending,
                          false,
                          reviewRightCell === "field" && columnIndex === columns.length - 1,
                        )}
                        className={`relative border-b border-r border-[#E6EBF3] px-[0.6em] py-[0.35em] text-[#1D2939] ${canEdit ? "cursor-text hover:bg-[#EEF4FF]" : ""} ${state === "error" ? "bg-[#FEF3F2]" : ""}`}
                        onClick={() => canEdit && !isEditing && setEditing({ rowId: r.id, key: f })}
                        title={canEdit ? "সম্পাদনা করতে ক্লিক করুন" : String(r.data?.[f] ?? "")}
                      >
                        {isEditing ? (
                          <CellEditor
                            initial={String(r.data?.[f] ?? "")}
                            onDone={(value, move) => {
                              setEditing(move ? nextCell(processed, columns, r.id, f, move) : null);
                              if (value !== null) saveCell(r, f, value);
                            }}
                          />
                        ) : (
                          <span className="block max-w-[22em] truncate">{String(r.data?.[f] ?? "") || <span className="text-[#D0D5DD]">—</span>}</span>
                        )}
                        {state === "saving" && <span className="absolute right-0.5 top-0.5 h-1.5 w-1.5 animate-pulse rounded-full bg-[#F79009]" title="সংরক্ষণ হচ্ছে…" />}
                        {state === "saved" && <span className="absolute right-0.5 top-0.5 h-1.5 w-1.5 rounded-full bg-[#12B76A]" title="সংরক্ষিত" />}
                      </td>
                    );
                  })}
                  {showPayment && (
                    <td style={reviewRowCellBorder(r.device_review_pending, false, reviewRightCell === "payment")} className="whitespace-nowrap border-b border-r border-[#E6EBF3] px-[0.6em] py-[0.35em]">
                      <PaymentBadge status={r.payment_status} />
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
          {rowDetail && (
            <RegistrationPopup row={rowDetail} labels={labels} fields={[...new Set([...columns, ...Object.keys(rowDetail.data || {})])]}
              onClose={() => setRowDetail(null)} />
          )}
        </div>
      )}
      {sheet && <Pager list={list} pageSize={SHEET_PAGE} className="mt-2" compact />}
    </div>
  );
}

function SheetAccessModal({ project, onClose }) {
  const [users, setUsers] = useState([]);
  const [query, setQuery] = useState("");
  const [busyId, setBusyId] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(() => {
    listSheetAccess(project.id)
      .then((res) => setUsers(res.data))
      .catch((err) => setError(err.response?.data?.detail || "অ্যাক্সেস তালিকা লোড করা যায়নি।"));
  }, [project.id]);

  useEffect(load, [load]);

  async function update(user, changes) {
    const next = { can_view: changes.can_view ?? user.can_view, can_edit: changes.can_edit ?? user.can_edit };
    if (!next.can_view) next.can_edit = false;
    if (next.can_edit) next.can_view = true;
    setBusyId(user.user_id);
    setError("");
    try {
      await setSheetAccess(project.id, user.user_id, next);
      setUsers((rows) => rows.map((row) => row.user_id === user.user_id ? { ...row, ...next } : row));
    } catch (err) {
      setError(err.response?.data?.detail || "অ্যাক্সেস আপডেট করা যায়নি।");
    } finally {
      setBusyId("");
    }
  }

  const filtered = users.filter((user) => `${user.name} ${user.designation}`.toLowerCase().includes(query.trim().toLowerCase()));
  return (
    <div className="fixed inset-0 z-[90] flex items-center justify-center bg-black/45 p-3" onClick={onClose}>
      <div className="flex max-h-[85vh] w-full max-w-xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl" onClick={(event) => event.stopPropagation()}>
        <div className="flex items-start justify-between border-b border-[#E4E7EC] px-4 py-3">
          <div>
            <h2 className="text-sm font-black text-[#101828]">শিট অ্যাক্সেস</h2>
            <p className="mt-0.5 text-[11px] text-[#667085]">{project.name} · আলাদাভাবে দেখা/সম্পাদনার অ্যাক্সেস</p>
          </div>
          <button type="button" onClick={onClose} className="rounded-lg px-2 py-1 text-[#667085] hover:bg-[#F2F4F7]">✕</button>
        </div>
        <div className="p-3">
          <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="ইউজার খুঁজুন…" className="w-full rounded-lg border border-[#D0D5DD] px-3 py-2 text-xs outline-none focus:border-[#2554C7]" />
          {error && <div className="mt-2 rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs text-[#D92D20]">{error}</div>}
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto border-t border-[#F2F4F7]">
          {filtered.map((user) => (
            <div key={user.user_id} className="flex items-center gap-3 border-b border-[#F2F4F7] px-4 py-2.5 last:border-0">
              <div className="min-w-0 flex-1">
                <div className="truncate text-xs font-bold text-[#101828]">{user.name}</div>
                <div className="truncate text-[10px] text-[#667085]">{user.designation || "—"}</div>
              </div>
              <label className="flex items-center gap-1.5 text-[11px] font-semibold text-[#344054]">
                <input type="checkbox" checked={user.can_view} disabled={busyId === user.user_id} onChange={(event) => update(user, { can_view: event.target.checked })} /> দেখা
              </label>
            </div>
          ))}
          {filtered.length === 0 && <div className="px-4 py-10 text-center text-xs text-[#98A2B3]">কোনো ইউজার পাওয়া যায়নি।</div>}
        </div>
      </div>
    </div>
  );
}

/** Enter = save & move down, Tab = save & move right, Esc = cancel, blur = save. */
function CellEditor({ initial, onDone }) {
  const [value, setValue] = useState(initial);
  const doneRef = useRef(false);
  const finish = (v, move) => {
    if (doneRef.current) return;
    doneRef.current = true;
    onDone(v, move);
  };
  return (
    <input
      autoFocus
      value={value}
      onChange={(e) => setValue(e.target.value)}
      onFocus={(e) => e.target.select()}
      onBlur={() => finish(value)}
      onKeyDown={(e) => {
        if (e.key === "Enter") { e.preventDefault(); finish(value, "down"); }
        else if (e.key === "Tab") { e.preventDefault(); finish(value, e.shiftKey ? "left" : "right"); }
        else if (e.key === "Escape") { e.preventDefault(); finish(null); }
      }}
      maxLength={4000}
      className="w-full min-w-[8em] rounded border border-[#2554C7] bg-white px-[0.3em] py-0 outline-none ring-2 ring-[#2554C7]/20"
      style={{ fontSize: "inherit" }}
    />
  );
}

function ColumnOptions({ showDate, hiddenCols, toggleCol, payment, allKeys, labels }) {
  const option = "flex min-h-11 cursor-pointer items-start gap-3 rounded-lg px-3 py-2.5 text-sm leading-5 text-[#344054] hover:bg-[#F9FAFB] sm:min-h-0 sm:gap-2 sm:px-2 sm:py-1.5 sm:text-xs";
  const checkbox = "mt-0.5 h-4 w-4 shrink-0 accent-[#2554C7]";
  return <>
    <label className={option}><input type="checkbox" className={checkbox} checked={showDate} onChange={() => toggleCol("__date")} /><span>তারিখ</span></label>
    {payment && <label className={option}><input type="checkbox" className={checkbox} checked={!hiddenCols.has("__payment")} onChange={() => toggleCol("__payment")} /><span>পেমেন্ট</span></label>}
    <div className="my-1 border-t border-[#F1F2F4]" />
    {allKeys.map((key) => <label key={key} className={option}><input type="checkbox" className={checkbox} checked={!hiddenCols.has(key)} onChange={() => toggleCol(key)} /><span className="min-w-0 break-words capitalize">{labelFor(key, labels)}</span></label>)}
  </>;
}

function nextCell(rows, columns, rowId, key, move) {
  const ri = rows.findIndex((r) => r.id === rowId);
  const ci = columns.indexOf(key);
  if (move === "down" && ri + 1 < rows.length) return { rowId: rows[ri + 1].id, key };
  if (move === "right" && ci + 1 < columns.length) return { rowId, key: columns[ci + 1] };
  if (move === "left" && ci > 0) return { rowId, key: columns[ci - 1] };
  return null;
}

function PaymentBadge({ status }) {
  const map = {
    success: ["bg-[#ECFDF3] text-[#027A48]", "পরিশোধিত"],
    pending: ["bg-[#FFFAEB] text-[#B54708]", "বাকি"],
    failed: ["bg-[#FEF3F2] text-[#B42318]", "ব্যর্থ"],
    cancelled: ["bg-[#F2F4F7] text-[#667085]", "বাতিল"],
  };
  const [cls, label] = map[status] || ["bg-[#F2F4F7] text-[#98A2B3]", "—"];
  return <span className={`rounded-full px-[0.6em] py-[0.1em] text-[0.85em] font-bold ${cls}`}>{label}</span>;
}

function SortableTh({ label, active, dir, onClick }) {
  return (
    <th
      onClick={onClick}
      className={`cursor-pointer select-none whitespace-nowrap border-b border-r border-[#D6DEEB] px-[0.6em] py-[0.45em] text-left font-bold capitalize ${active ? "text-[#2554C7]" : "hover:text-[#2554C7]"}`}
    >
      <span className="inline-flex items-center gap-1">
        {label}
        <span className={`text-[0.75em] ${active ? "opacity-100" : "opacity-30"}`}>{active ? (dir === "asc" ? "▲" : "▼") : "⇅"}</span>
      </span>
    </th>
  );
}

/** Every answer of one registration in a pop card (sheet row click). */
function RegistrationPopup({ row, labels, fields, onClose }) {
  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  const shown = fields.filter((f) => !String(f).startsWith("_"));
  return createPortal(
    <div className="fixed inset-0 z-[200] flex items-center justify-center bg-slate-950/40 p-4 backdrop-blur-sm" onMouseDown={onClose}>
      <div role="dialog" aria-label="রেজিস্ট্রেশনের তথ্য" className="flex max-h-[85vh] w-full max-w-lg flex-col overflow-hidden rounded-2xl bg-white shadow-2xl" onMouseDown={(e) => e.stopPropagation()}>
        <div className="flex items-start justify-between gap-3 border-b border-[#EAECF0] px-5 py-3">
          <div className="min-w-0">
            <h3 className="truncate text-base font-black text-[#101828]">{String(row.data?.full_name || row.data?.name || "রেজিস্ট্রেশন")}</h3>
            <p className="text-[11px] text-[#667085]">{formatDateTime(row.created_at)}{row.reg_id ? ` · ${row.reg_id}` : ""}</p>
          </div>
          <button type="button" onClick={onClose} aria-label="বন্ধ" className="rounded-full p-1 text-[#98A2B3] hover:bg-[#F2F4F7]"><i className="ti ti-x" aria-hidden="true" /></button>
        </div>
        <dl className="overflow-y-auto px-5 py-3">
          {shown.map((f) => (
            <div key={f} className="grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)] gap-3 border-b border-[#F2F4F7] py-2 last:border-b-0">
              <dt className="text-[12px] font-bold text-[#475467]">{labelFor(f, labels)}</dt>
              <dd className="break-words text-[13px] text-[#101828]">{String(row.data?.[f] ?? "").trim() || <span className="text-[#D0D5DD]">—</span>}</dd>
            </div>
          ))}
          {row.payment_status && (
            <div className="grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)] gap-3 py-2">
              <dt className="text-[12px] font-bold text-[#475467]">পেমেন্ট</dt>
              <dd className="text-[13px] text-[#101828]">{row.payment_status}</dd>
            </div>
          )}
        </dl>
      </div>
    </div>,
    document.body,
  );
}

function ImportedSheetModal({ groups, onClose, onCreated }) {
  const [mode, setMode] = useState("file");
  const [name, setName] = useState("");
  const [groupId, setGroupId] = useState("");
  const [file, setFile] = useState(null);
  const [sourceUrl, setSourceUrl] = useState("");
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    const onKey = (event) => { if (event.key === "Escape" && !busy) onClose(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [busy, onClose]);
  useEffect(() => {
    if (groups.length && !groups.some((group) => (group.id || "") === groupId)) {
      setGroupId(groups[0].id || "");
    }
  }, [groups, groupId]);

  function changeMode(next) {
    setMode(next);
    setPreview(null);
    setError("");
  }

  async function checkImport() {
    setBusy("preview");
    setError("");
    const form = new FormData();
    form.append("name", name.trim());
    form.append("group_id", groupId);
    if (mode === "file") {
      if (!file) { setError("ফাইল বাছুন"); setBusy(""); return; }
      form.append("file", file);
    } else {
      if (!sourceUrl.trim()) { setError("Google Sheets লিংক দিন"); setBusy(""); return; }
      form.append("source_url", sourceUrl.trim());
    }
    try {
      setPreview((await previewImportedSheet(form)).data);
    } catch (err) {
      setError(err.response?.data?.detail || err.message || "ফাইল পরীক্ষা করা যায়নি।");
    } finally {
      setBusy("");
    }
  }

  async function confirmImport() {
    if (!preview) return;
    setBusy("commit");
    setError("");
    try {
      await commitImportedSheet(preview.id);
      onCreated();
    } catch (err) {
      setError(err.response?.data?.detail || err.message || "শিট ইমপোর্ট করা যায়নি।");
    } finally {
      setBusy("");
    }
  }

  return createPortal(
    <div className="fixed inset-0 z-[260] flex items-center justify-center bg-slate-950/40 p-3 backdrop-blur-sm" onMouseDown={() => { if (!busy) onClose(); }}>
      <div role="dialog" aria-modal="true" aria-label="শিট ইমপোর্ট" className="flex max-h-[92dvh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl" onMouseDown={(event) => event.stopPropagation()}>
        <div className="flex items-center justify-between border-b border-[#EAECF0] px-4 py-3 sm:px-5">
          <div>
            <h2 className="text-sm font-black text-[#101828]">শিট ইমপোর্ট</h2>
            <p className="mt-0.5 text-[11px] text-[#667085]">এটি প্রোগ্রামের registration data থেকে আলাদা থাকবে।</p>
          </div>
          <button type="button" disabled={Boolean(busy)} onClick={onClose} aria-label="বন্ধ করুন" className="flex h-9 w-9 items-center justify-center rounded-full text-lg text-[#667085] hover:bg-[#F2F4F7] disabled:opacity-50">×</button>
        </div>
        <div className="min-h-0 space-y-3 overflow-y-auto p-4 sm:p-5">
          <div className="inline-flex rounded-lg bg-[#F2F4F7] p-0.5" role="tablist" aria-label="ইমপোর্টের উৎস">
            {[["file", "ফাইল"], ["google", "Google Sheets লিংক"]].map(([key, label]) => (
              <button key={key} type="button" role="tab" aria-selected={mode === key} onClick={() => changeMode(key)}
                className={`rounded-md px-3 py-2 text-xs font-bold ${mode === key ? "bg-white text-[#1D3FA8] shadow-sm" : "text-[#475467]"}`}>
                {label}
              </button>
            ))}
          </div>
          <label className="block">
            <span className="mb-1 block text-xs font-semibold text-[#344054]">শিটের নাম</span>
            <input value={name} onChange={(event) => { setName(event.target.value); setPreview(null); }}
              maxLength={160} className="w-full rounded-lg border border-[#D0D5DD] px-3 py-2 text-sm outline-none focus:border-[#2554C7]" placeholder="যেমন: শাখার তালিকা" />
          </label>
          <label className="block">
            <span className="mb-1 block text-xs font-semibold text-[#344054]">কোন গ্রুপ দেখবে</span>
            <select value={groupId} onChange={(event) => { setGroupId(event.target.value); setPreview(null); }}
              className="w-full rounded-lg border border-[#D0D5DD] bg-white px-3 py-2 text-sm outline-none focus:border-[#2554C7]">
              {groups.map((group) => <option key={group.id || "global"} value={group.id || ""}>{group.name}</option>)}
            </select>
          </label>
          {mode === "file" ? (
            <label className="block">
              <span className="mb-1 block text-xs font-semibold text-[#344054]">CSV, TSV বা XLSX ফাইল</span>
              <input type="file" accept=".csv,.tsv,.xlsx" onChange={(event) => { const selectedFile = event.target.files?.[0] || null; setFile(selectedFile); setName((current) => current || selectedFile?.name.replace(/\.[^.]+$/, "") || ""); setPreview(null); }}
                className="block w-full text-xs file:mr-2 file:rounded-lg file:border file:border-[#D0D5DD] file:bg-white file:px-3 file:py-2 file:text-xs file:font-bold" />
            </label>
          ) : (
            <label className="block">
              <span className="mb-1 block text-xs font-semibold text-[#344054]">Public Google Sheets লিংক</span>
              <input type="url" value={sourceUrl} onChange={(event) => { setSourceUrl(event.target.value); setPreview(null); }}
                className="w-full rounded-lg border border-[#D0D5DD] px-3 py-2 text-sm outline-none focus:border-[#2554C7]" placeholder="https://docs.google.com/spreadsheets/d/…" />
              <span className="mt-1 block text-[11px] text-[#667085]">লিংকটি “Anyone with the link can view” হতে হবে।</span>
            </label>
          )}
          {error && <div role="alert" className="rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs text-[#D92D20]">{error}</div>}
          {preview && (
            <div className="overflow-hidden rounded-lg border border-[#D0D5DD]">
              <div className="flex flex-wrap items-center justify-between gap-2 bg-[#F5F8FF] px-3 py-2 text-xs">
                <b className="truncate text-[#344054]">{preview.filename}</b>
                <span className="text-[#475467]">{Number(preview.row_count).toLocaleString()}টি সারি · {preview.columns.length}টি কলাম</span>
              </div>
              <div className="max-h-56 overflow-auto">
                <table className="min-w-full border-collapse text-[11px]">
                  <thead><tr>{preview.columns.map((column, index) => <th key={`${column}-${index}`} className="whitespace-nowrap border-b border-r border-[#E4E7EC] bg-white px-2 py-1.5 text-left font-bold text-[#344054]">{column}</th>)}</tr></thead>
                  <tbody>
                    {preview.rows.map((row, rowIndex) => (
                      <tr key={rowIndex}>{preview.columns.map((column, columnIndex) => <td key={`${column}-${columnIndex}`} className="max-w-48 truncate border-b border-r border-[#F2F4F7] px-2 py-1.5 text-[#475467]">{row[columnIndex] || "—"}</td>)}</tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="px-3 py-2 text-[10px] text-[#667085]">প্রিভিউতে প্রথম ১০টি সারি দেখানো হচ্ছে।</p>
            </div>
          )}
        </div>
        <div className="flex justify-end gap-2 border-t border-[#EAECF0] px-4 py-3">
          <button type="button" disabled={Boolean(busy)} onClick={onClose} className="rounded-lg border border-[#D0D5DD] px-3 py-2 text-xs font-bold text-[#344054] disabled:opacity-50">বাতিল</button>
          {preview ? (
            <button type="button" disabled={Boolean(busy) || !name.trim()} onClick={confirmImport}
              className="rounded-lg bg-[#2554C7] px-3 py-2 text-xs font-bold text-white hover:bg-[#17368F] disabled:opacity-50">
              {busy === "commit" ? "ইমপোর্ট হচ্ছে…" : `${Number(preview.row_count).toLocaleString()}টি সারি যোগ করুন`}
            </button>
          ) : (
            <button type="button" disabled={Boolean(busy) || name.trim().length < 2} onClick={checkImport}
              className="rounded-lg bg-[#2554C7] px-3 py-2 text-xs font-bold text-white hover:bg-[#17368F] disabled:opacity-50">
              {busy === "preview" ? "পরীক্ষা হচ্ছে…" : "প্রিভিউ দেখুন"}
            </button>
          )}
        </div>
      </div>
    </div>,
    document.body,
  );
}

function ImportedCellEditor({ initialValue, onSave, onCancel, label = "সেলের তথ্য সম্পাদনা", maxLength = 4000 }) {
  const [value, setValue] = useState(initialValue);
  const finished = useRef(false);

  function finish(save) {
    if (finished.current) return;
    finished.current = true;
    if (save && value !== initialValue) onSave(value);
    else onCancel();
  }

  return (
    <input
      autoFocus
      value={value}
      maxLength={maxLength}
      onChange={(event) => setValue(event.target.value)}
      onBlur={() => finish(true)}
      onKeyDown={(event) => {
        if (event.key === "Enter") finish(true);
        if (event.key === "Escape") finish(false);
      }}
      onClick={(event) => event.stopPropagation()}
      aria-label={label}
      className="w-full min-w-32 rounded border border-[#84ADFF] bg-white px-1.5 py-1 text-xs text-[#101828] outline-none"
    />
  );
}

function ImportedSheetDetail({ sheetId, onBack, onLoggedOut }) {
  const [sheet, setSheet] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [editMode, setEditMode] = useState(false);
  const [savingEdit, setSavingEdit] = useState(false);
  const [nameDraft, setNameDraft] = useState("");
  const [editingCell, setEditingCell] = useState(null);
  const [editingColumn, setEditingColumn] = useState(null); // column index whose name is being changed
  const [page, setPage] = useState(0);
  const [selectedRows, setSelectedRows] = useState(() => new Set());
  const [sendOpen, setSendOpen] = useState(false);
  const [sendResult, setSendResult] = useState(null);
  const pageSize = 100;
  useAdminPageTitle(sheet?.name || "ইমপোর্ট করা শিট");
  const load = useCallback(() => {
    setError("");
    return getImportedSheet(sheetId)
      .then((response) => setSheet(response.data))
      .catch((err) => {
        if (err.response?.status === 401) onLoggedOut?.();
        else setError(err.response?.data?.detail || "ইমপোর্ট করা শিট লোড করা যায়নি।");
      });
  }, [sheetId, onLoggedOut]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { setNameDraft(sheet?.name || ""); }, [sheet?.name]);
  useEffect(() => {
    setSelectedRows(new Set());
    setSendResult(null);
    setEditMode(false);
    setEditingCell(null);
  }, [sheetId]);

  async function sync() {
    setBusy(true);
    setError("");
    try {
      const { data } = await syncImportedSheet(sheetId);
      setSheet((current) => ({ ...current, ...data }));
      setPage(0);
      setSelectedRows(new Set());
      setSendResult(null);
    } catch (err) {
      setError(err.response?.data?.detail || "Google Sheet সিঙ্ক করা যায়নি।");
    } finally {
      setBusy(false);
    }
  }

  async function removeSheet() {
    if (!window.confirm(`"${sheet?.name || "এই শিট"}" স্থায়ীভাবে মুছবেন? পাঠানো task lead-গুলো task list-এ থাকবে।`)) return;
    setDeleting(true);
    setError("");
    try {
      await deleteImportedSheet(sheetId);
      onBack();
    } catch (err) {
      setError(err.response?.data?.detail || "ইমপোর্ট করা শিট মোছা যায়নি।");
    } finally {
      setDeleting(false);
    }
  }

  async function saveName() {
    setSavingEdit(true);
    setError("");
    try {
      const { data } = await renameImportedSheet(sheetId, nameDraft.trim());
      setSheet(data);
    } catch (err) {
      setError(err.response?.data?.detail || "শিটের নাম সংরক্ষণ করা যায়নি।");
    } finally {
      setSavingEdit(false);
    }
  }

  async function saveCell(rowIndex, columnIndex, value) {
    setEditingCell(null);
    setSavingEdit(true);
    setError("");
    try {
      const { data } = await updateImportedSheetCell(sheetId, {
        row_index: rowIndex,
        column_index: columnIndex,
        value,
      });
      setSheet(data);
    } catch (err) {
      setError(err.response?.data?.detail || "সেলের তথ্য সংরক্ষণ করা যায়নি।");
    } finally {
      setSavingEdit(false);
    }
  }

  async function saveColumnName(columnIndex, name) {
    setEditingColumn(null);
    const clean = name.trim();
    if (!clean) return setError("কলামের নাম খালি রাখা যাবে না।");
    setSavingEdit(true);
    setError("");
    try {
      const { data } = await renameImportedSheetColumn(sheetId, columnIndex, clean);
      setSheet(data);
    } catch (err) {
      setError(err.response?.data?.detail || "কলামের নাম সংরক্ষণ করা যায়নি।");
    } finally {
      setSavingEdit(false);
    }
  }

  function toggleEditMode() {
    if (editMode) {
      setEditingColumn(null);
      setEditingCell(null);
      setEditMode(false);
      return;
    }
    setNameDraft(sheet?.name || "");
    setEditMode(true);
  }

  function toggleRow(index, checked) {
    setSelectedRows((current) => {
      const next = new Set(current);
      if (checked && next.size < IMPORTED_LEAD_SEND_LIMIT) next.add(index);
      else next.delete(index);
      return next;
    });
  }

  const rows = sheet?.rows || [];
  const pages = Math.max(1, Math.ceil(rows.length / pageSize));
  const currentPage = Math.min(page, pages - 1);
  const visibleRows = rows.slice(currentPage * pageSize, (currentPage + 1) * pageSize);
  const sentRowKeys = new Set(sheet?.sent_row_keys || []);
  const rowKeys = sheet?.row_keys || [];
  const visibleIndexes = visibleRows.map((_, index) => currentPage * pageSize + index);
  const selectableIndexes = visibleIndexes.filter((index) => !sentRowKeys.has(rowKeys[index]));
  const allVisibleSelected = selectableIndexes.length > 0 && selectableIndexes.every((index) => selectedRows.has(index));
  const selectedIndexes = [...selectedRows].filter((index) => !sentRowKeys.has(rowKeys[index]));

  return (
    <div className="flex h-full min-h-0 w-full flex-col px-1 py-2 sm:px-2">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <button type="button" onClick={onBack} className="rounded-full border border-[#D0D5DD] bg-white px-2.5 py-1.5 text-[11px] font-bold text-[#344054] hover:border-[#2554C7] hover:text-[#2554C7]">
          <i className="ti ti-arrow-left mr-1" aria-hidden="true" />শিট
        </button>
        {editMode ? (
          <div className="flex min-w-0 flex-1 items-center gap-1.5">
            <input
              value={nameDraft}
              maxLength={160}
              onChange={(event) => setNameDraft(event.target.value)}
              aria-label="শিটের নাম"
              className="min-w-0 flex-1 rounded-lg border border-[#D0D5DD] px-2 py-1.5 text-sm font-bold text-[#101828] outline-none focus:border-[#2554C7]"
            />
            <button type="button" disabled={savingEdit || nameDraft.trim().length < 2 || nameDraft.trim() === sheet?.name} onClick={saveName} className="rounded-lg bg-[#2554C7] px-2.5 py-1.5 text-[11px] font-bold text-white disabled:opacity-50">
              {savingEdit ? "সংরক্ষণ…" : "নাম সংরক্ষণ"}
            </button>
          </div>
        ) : (
          <h1 className="min-w-0 flex-1 truncate text-sm font-bold text-[#101828]">{sheet?.name || "ইমপোর্ট করা শিট"}</h1>
        )}
        <span className="text-[11px] text-[#667085]">{sheet ? `${Number(sheet.row_count).toLocaleString()} সারি` : ""}</span>
        {sheet?.can_edit && (
          <button type="button" disabled={busy || savingEdit} onClick={toggleEditMode} className={`rounded-lg border px-3 py-1.5 text-[11px] font-bold disabled:opacity-50 ${editMode ? "border-[#D0D5DD] text-[#344054]" : "border-[#84ADFF] text-[#2554C7] hover:bg-[#EFF6FF]"}`}>
            <i className={`ti ${editMode ? "ti-check" : "ti-edit"} mr-1`} aria-hidden="true" />{editMode ? "সম্পন্ন" : "সম্পাদনা"}
          </button>
        )}
        {sheet?.source_type === "google" && sheet.can_sync && (
          <button type="button" disabled={busy || savingEdit} onClick={sync} className="rounded-lg bg-[#2554C7] px-3 py-1.5 text-[11px] font-bold text-white hover:bg-[#17368F] disabled:opacity-50">
            <i className={`ti ${busy ? "ti-loader-2 animate-spin" : "ti-refresh"} mr-1`} aria-hidden="true" />{busy ? "সিঙ্ক হচ্ছে…" : "সিঙ্ক"}
          </button>
        )}
        {sheet?.can_delete && (
          <button type="button" disabled={deleting || busy} onClick={removeSheet} className="rounded-lg border border-[#FDA29B] px-3 py-1.5 text-[11px] font-bold text-[#B42318] hover:bg-[#FEF3F2] disabled:opacity-50">
            <i className={`ti ${deleting ? "ti-loader-2 animate-spin" : "ti-trash"} mr-1`} aria-hidden="true" />মুছুন
          </button>
        )}
      </div>
      {error && <div role="alert" className="mb-2 rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs text-[#D92D20]">{error}</div>}
      {sheet && (
        <>
        {editMode && sheet.source_type === "google" && (
          <div className="mb-2 rounded-lg border border-[#FEDF89] bg-[#FFFAEB] px-3 py-2 text-[11px] text-[#93370D]">
            Google Sheet-এ পরেরবার সিঙ্ক করলে এখানকার হাতে করা পরিবর্তন (কলামের নামও) source sheet-এর তথ্য দিয়ে বদলে যাবে।
          </div>
        )}
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#667085]">
            <span>{sheet.source_type === "google" ? "Google Sheets · হাতে সিঙ্ক করা হয়" : "ফাইল ইমপোর্ট"}</span>
            <span>সর্বশেষ ইমপোর্ট: {formatDateTime(sheet.synced_at)}{sheet.sent_count ? ` · ${sheet.sent_count}টি lead task-এ পাঠানো` : ""}</span>
          </div>
          {sheet.can_send && (
            <div className="mb-2 flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={!selectedIndexes.length || busy}
                onClick={() => setSendOpen(true)}
                className="rounded-lg bg-[#2554C7] px-3 py-2 text-xs font-bold text-white hover:bg-[#17368F] disabled:cursor-not-allowed disabled:opacity-50"
              >
                <i className="ti ti-send mr-1" aria-hidden="true" />বাছাই করা {selectedIndexes.length}টি lead task list-এ পাঠান
              </button>
              <span className="text-[11px] text-[#667085]">একবারে সর্বোচ্চ {IMPORTED_LEAD_SEND_LIMIT}টি; পাঠানো সারি আবার বাছা যাবে না।</span>
            </div>
          )}
          {sendResult && (
            <div role="status" className="mb-2 rounded-lg border border-[#ABEFC6] bg-[#ECFDF3] px-3 py-2 text-xs text-[#027A48]">
              {sendResult.created_count}টি lead পাঠানো হয়েছে; {sendResult.assigned_count}টি আগের communicator-এর কাছে auto-assign, {sendResult.new_leads_count}টি “নতুন লিড”-এ unassigned।
              {sendResult.skipped?.length > 0 && (
                <ul className="mt-1 list-inside list-disc text-[#B54708]">
                  {sendResult.skipped.slice(0, 5).map((item) => <li key={`${item.row_index}-${item.reason}`}>সারি {item.row_index + 1}: {item.reason}</li>)}
                  {sendResult.skipped.length > 5 && <li>আরও {sendResult.skipped.length - 5}টি সারি বাদ গেছে।</li>}
                </ul>
              )}
            </div>
          )}
          <div className="min-h-0 flex-1 overflow-auto rounded-lg border border-[#D6DEEB] bg-white">
            <table className="w-max min-w-full border-collapse text-xs">
              <thead className="sticky top-0 z-10 bg-[#F5F8FF] text-[#344054]">
                <tr>
                  {sheet.can_send && (
                    <th className="border-b border-r border-[#D6DEEB] px-2 py-2 text-center">
                      <input
                        type="checkbox"
                        aria-label="এই পৃষ্ঠার সব পাঠানো হয়নি এমন সারি বাছুন"
                        checked={allVisibleSelected}
                        disabled={!selectableIndexes.length || (!allVisibleSelected && selectedRows.size >= IMPORTED_LEAD_SEND_LIMIT)}
                        onChange={(event) => {
                          setSelectedRows((current) => {
                            const next = new Set(current);
                            for (const index of selectableIndexes) {
                              if (event.target.checked) {
                                if (next.size < IMPORTED_LEAD_SEND_LIMIT) next.add(index);
                              } else {
                                next.delete(index);
                              }
                            }
                            return next;
                          });
                        }}
                      />
                    </th>
                  )}
                  <th className="border-b border-r border-[#D6DEEB] px-2 py-2 text-left">ক্রম</th>
                  {sheet.columns.map((column, index) => (
                    <th key={`${column}-${index}`}
                      onClick={() => { if (editMode && !savingEdit) setEditingColumn(index); }}
                      title={editMode ? "কলামের নাম বদলাতে ক্লিক করুন" : undefined}
                      className={`whitespace-nowrap border-b border-r border-[#D6DEEB] px-2 py-2 text-left ${editMode ? "cursor-text hover:bg-[#EFF6FF]" : ""}`}>
                      {editingColumn === index ? (
                        <ImportedCellEditor initialValue={String(column ?? "")} label="কলামের নাম সম্পাদনা" maxLength={120}
                          onSave={(value) => saveColumnName(index, value)} onCancel={() => setEditingColumn(null)} />
                      ) : (
                        <>{column}{editMode && <i className="ti ti-pencil ml-1 text-[10px] text-[#2554C7]" aria-hidden="true" />}</>
                      )}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {visibleRows.map((row, rowIndex) => (
                  <tr key={currentPage * pageSize + rowIndex} className={`${rowIndex % 2 ? "bg-[#FAFBFC]" : "bg-white"} ${selectedRows.has(currentPage * pageSize + rowIndex) ? "ring-1 ring-inset ring-[#84ADFF]" : ""}`}>
                    {sheet.can_send && (
                      <td className="border-b border-r border-[#E6EBF3] px-2 py-1.5 text-center">
                        {sentRowKeys.has(rowKeys[currentPage * pageSize + rowIndex])
                          ? <span className="text-[10px] font-semibold text-[#027A48]" title="আগেই task-এ পাঠানো হয়েছে">পাঠানো</span>
                          : <input
                            type="checkbox"
                            aria-label={`সারি ${currentPage * pageSize + rowIndex + 1} বাছুন`}
                            checked={selectedRows.has(currentPage * pageSize + rowIndex)}
                            disabled={!selectedRows.has(currentPage * pageSize + rowIndex) && selectedRows.size >= IMPORTED_LEAD_SEND_LIMIT}
                            onChange={(event) => toggleRow(currentPage * pageSize + rowIndex, event.target.checked)}
                          />}
                      </td>
                    )}
                    <td className="border-b border-r border-[#E6EBF3] px-2 py-1.5 font-mono text-[#98A2B3]">{currentPage * pageSize + rowIndex + 1}</td>
                    {sheet.columns.map((column, columnIndex) => {
                      const absoluteRowIndex = currentPage * pageSize + rowIndex;
                      const isEditing = editingCell?.rowIndex === absoluteRowIndex && editingCell?.columnIndex === columnIndex;
                      const cellValue = row[columnIndex] == null ? "" : String(row[columnIndex]);
                      return (
                        <td
                          key={`${column}-${columnIndex}`}
                          title={cellValue}
                          onClick={() => {
                            if (editMode && !savingEdit) setEditingCell({ rowIndex: absoluteRowIndex, columnIndex });
                          }}
                          className={`max-w-72 border-b border-r border-[#E6EBF3] px-2 py-1.5 text-[#344054] ${editMode ? "cursor-text hover:bg-[#EFF6FF]" : ""}`}
                        >
                          {isEditing ? (
                            <ImportedCellEditor
                              initialValue={cellValue}
                              onSave={(value) => saveCell(absoluteRowIndex, columnIndex, value)}
                              onCancel={() => setEditingCell(null)}
                            />
                          ) : cellValue || "—"}
                        </td>
                      );
                    })}
                  </tr>
                ))}
                {rows.length === 0 && <tr><td colSpan={sheet.columns.length + 1 + (sheet.can_send ? 1 : 0)} className="px-4 py-10 text-center text-[#98A2B3]">এই শিটে কোনো সারি নেই।</td></tr>}
              </tbody>
            </table>
          </div>
          {sendOpen && (
            <SendImportedLeadsModal
              sheet={sheet}
              rowIndexes={selectedIndexes}
              onClose={() => setSendOpen(false)}
              onSent={(result) => {
                setSendResult(result);
                setSelectedRows(new Set());
                load();
              }}
            />
          )}
          {rows.length > pageSize && (
            <div className="mt-2 flex items-center justify-end gap-2 text-xs">
              <span className="mr-auto text-[#667085]">{currentPage * pageSize + 1}–{Math.min(rows.length, (currentPage + 1) * pageSize)} / {rows.length}</span>
              <button type="button" disabled={currentPage === 0} onClick={() => setPage(currentPage - 1)} className="rounded-lg border border-[#D0D5DD] px-2.5 py-1.5 disabled:opacity-40">আগের</button>
              <span className="font-semibold">পেজ {currentPage + 1}/{pages}</span>
              <button type="button" disabled={currentPage + 1 >= pages} onClick={() => setPage(currentPage + 1)} className="rounded-lg border border-[#D0D5DD] px-2.5 py-1.5 disabled:opacity-40">পরের</button>
            </div>
          )}
        </>
      )}
      {!sheet && !error && <div className="py-10 text-center text-sm text-[#667085]">লোড হচ্ছে…</div>}
    </div>
  );
}

function SendImportedLeadsModal({ sheet, rowIndexes, onClose, onSent }) {
  const [mapping, setMapping] = useState(() => detectLeadColumns(sheet.columns));
  const [groupId, setGroupId] = useState(sheet.send_groups?.[0]?.id || "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    setMapping(detectLeadColumns(sheet.columns));
    setGroupId(sheet.send_groups?.[0]?.id || "");
  }, [sheet.id, sheet.columns, sheet.send_groups]);

  async function send() {
    const fullName = mapping.full_name === "" ? null : Number(mapping.full_name);
    const mobile = mapping.mobile === "" ? null : Number(mapping.mobile);
    const email = mapping.email === "" ? null : Number(mapping.email);
    const remarks = mapping.remarks === "" || mapping.remarks == null ? null : Number(mapping.remarks);
    if (fullName === null) return setError("নামের কলাম বাছুন।");
    if (mobile === null) return setError("মোবাইল নম্বরের কলাম বাছুন।");
    const mapped = [fullName, mobile, email, remarks].filter((index) => index !== null);
    if (new Set(mapped).size !== mapped.length) return setError("নাম, মোবাইল, ইমেইল ও মন্তব্যের জন্য আলাদা কলাম বাছুন।");
    if (!sheet.group_id && !groupId) return setError("লিডগুলো কোন গ্রুপে যাবে সেটি বাছুন।");

    setBusy(true);
    setError("");
    try {
      const { data } = await sendImportedSheetLeads(sheet.id, {
        row_indexes: rowIndexes,
        mapping: { full_name: fullName, mobile, email, remarks },
        group_id: sheet.group_id || groupId,
      });
      onSent(data);
      onClose();
    } catch (err) {
      setError(err.response?.data?.detail || "লিড task list-এ পাঠানো যায়নি।");
    } finally {
      setBusy(false);
    }
  }

  function columnPicker(field, label, required = false) {
    return (
      <label className="block">
        <span className="mb-1 block text-xs font-semibold text-[#344054]">{label}{required ? " *" : ""}</span>
        <select
          value={mapping[field]}
          onChange={(event) => setMapping((current) => ({ ...current, [field]: event.target.value }))}
          className="w-full rounded-lg border border-[#D0D5DD] bg-white px-3 py-2 text-sm outline-none focus:border-[#2554C7]"
        >
          <option value="">কলাম বাছুন</option>
          {sheet.columns.map((column, index) => <option key={`${column}-${index}`} value={String(index)}>{column || `কলাম ${index + 1}`}</option>)}
        </select>
      </label>
    );
  }

  return createPortal(
    <div className="fixed inset-0 z-[260] flex items-center justify-center bg-slate-950/40 p-3 backdrop-blur-sm" onMouseDown={() => { if (!busy) onClose(); }}>
      <div role="dialog" aria-modal="true" aria-label="লিড task-এ পাঠান" className="flex max-h-[92dvh] w-full max-w-lg flex-col overflow-hidden rounded-2xl bg-white shadow-2xl" onMouseDown={(event) => event.stopPropagation()}>
        <div className="flex items-center justify-between border-b border-[#EAECF0] px-4 py-3">
          <div>
            <h2 className="text-sm font-black text-[#101828]">লিড task list-এ পাঠান</h2>
            <p className="mt-0.5 text-[11px] text-[#667085]">বাছা {rowIndexes.length}টি সারি; অন্য কলামগুলো lead-এর অতিরিক্ত তথ্য হিসেবে থাকবে।</p>
          </div>
          <button type="button" disabled={busy} onClick={onClose} aria-label="বন্ধ করুন" className="flex h-9 w-9 items-center justify-center rounded-full text-lg text-[#667085] hover:bg-[#F2F4F7] disabled:opacity-50">×</button>
        </div>
        <div className="min-h-0 space-y-3 overflow-y-auto p-4">
          {columnPicker("full_name", "নাম", true)}
          {columnPicker("mobile", "মোবাইল", true)}
          {columnPicker("email", "ইমেইল")}
          {columnPicker("remarks", "মন্তব্য")}
          {sheet.group_id
            ? <div className="rounded-lg bg-[#F2F4F7] px-3 py-2 text-xs text-[#475467]">Task-এর গ্রুপ: <b>{sheet.group_name}</b></div>
            : (
              <label className="block">
                <span className="mb-1 block text-xs font-semibold text-[#344054]">Task কোন গ্রুপে যাবে *</span>
                <select value={groupId} onChange={(event) => setGroupId(event.target.value)} className="w-full rounded-lg border border-[#D0D5DD] bg-white px-3 py-2 text-sm outline-none focus:border-[#2554C7]">
                  {sheet.send_groups.map((group) => <option key={group.id} value={group.id}>{group.name}</option>)}
                </select>
              </label>
            )}
          <p className="text-[11px] leading-relaxed text-[#667085]">নাম ও বৈধ মোবাইল নম্বর লাগবে (ইমেইল ঐচ্ছিক); মোবাইল নেই এমন সারি বাদ যাবে। আগের guest match হলে তার profile-এ lead যুক্ত হবে; আগের communicator থাকলে সেখানেই auto-assign হবে।</p>
          {error && <div role="alert" className="rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs text-[#D92D20]">{error}</div>}
        </div>
        <div className="flex justify-end gap-2 border-t border-[#EAECF0] px-4 py-3">
          <button type="button" disabled={busy} onClick={onClose} className="rounded-lg border border-[#D0D5DD] px-3 py-2 text-xs font-bold text-[#344054] disabled:opacity-50">বাতিল</button>
          <button type="button" disabled={busy} onClick={send} className="rounded-lg bg-[#2554C7] px-3 py-2 text-xs font-bold text-white hover:bg-[#17368F] disabled:opacity-50">
            {busy ? "পাঠানো হচ্ছে…" : `${rowIndexes.length}টি lead পাঠান`}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
