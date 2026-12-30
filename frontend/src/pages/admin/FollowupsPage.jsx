import { useEffect, useState } from "react";
import useOverflowTooltip from "../../components/useOverflowTooltip.jsx";
import { useNavigate, useSearchParams } from "react-router-dom";
import { changeFollowupDate, listAllFollowups } from "../../api/guest.js";
import { useRealtimeRefresh } from "../../realtime/RealtimeContext.jsx";
import { ageFromDob, arrangeDataEntries, dedupeEntries } from "../../utils/dataArrangement.js";
import ProfileAvatar from "../../components/ProfileAvatar.jsx";
import ListScrollArea from "../../components/ListScrollArea.jsx";
import PeriodRangeFilter from "../../components/PeriodRangeFilter.jsx";
import usePagedList from "../../hooks/usePagedList.js";
import useDebounced from "../../hooks/useDebounced.js";
import LiveSearch from "../../components/LiveSearch.jsx";
import Pager, { formatTotal } from "../../components/Pager.jsx";
import DownloadButton from "../../components/DownloadButton.jsx";
import { fetchAllRows, printPdf, saveCsv } from "../../utils/exportList.js";
import usePermissions from "../../hooks/usePermissions.js";
import FilterPopover, { FilterField } from "../../components/FilterPopover.jsx";
import useStages from "../../hooks/useStages.js";
import useSavedSort from "../../hooks/useSavedSort.js";
import useKeptState from "../../hooks/useKeptState.js";
import SortDropdown from "../../components/SortDropdown.jsx";
import { sortChoices } from "../../utils/sortOptions.js";
import { stageTextTone } from "../../utils/stageTone.js";
import { formatDate, formatDateTime } from "../../utils/format.js";

const PAGE_SIZE = 30;

// Bangla labels for the English field keys shown in the detail popup (keys stay English — they drive arrangement).
const FIELD_LABELS = {
  Name: "নাম",
  Phone: "মোবাইল",
  Email: "ইমেইল",
  "Date of Birth": "জন্ম তারিখ",
  Age: "বয়স",
  Profession: "পেশা",
  Location: "এলাকা",
  "Remarks / Problem": "মন্তব্য / সমস্যা",
  Stage: "স্টেজ",
  Communicator: "বাণীবাহক",
  "Follow-up Date": "ফলোআপের তারিখ",
  "Follow-up Note": "ফলোআপ নোট",
  Result: "ফলাফল",
};

const EMPTY_FILTERS = {
  q: "",
  dateFrom: "",
  dateTo: "",
  period: "",
  stage: "",
  status: "",
};

// status filter → API params: "বাকি" = every follow-up not done yet (late ones too); "সময় পেরিয়েছে" = date passed, not done
const URL_KEYS = ["q", "stage", "status", "date_from", "date_to"];
// a link from the AI widget opens the list already filtered (backend app/agent/actions.py _followup_url)
function filtersFromUrl(params) {
  return { ...EMPTY_FILTERS, q: params.get("q") || "", stage: params.get("stage") || "", status: params.get("status") || "",
    dateFrom: params.get("date_from") || "", dateTo: params.get("date_to") || "" };
}

function statusParams(status) {
  if (status === "completed") return { completed: true };
  if (status === "pending") return { completed: false };
  if (status === "overdue") return { overdue: true };
  return {};
}

function todayIso() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

// a follow-up whose date has passed and is still not done: a new date for it (the guest stays in the list as বাকি)
function NewDate({ row, onDone, block = false }) {
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState(todayIso());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  if (!row.can_reschedule || !row.task_id) return null;
  async function save() {
    if (!value) return;
    setBusy(true);
    setError("");
    try {
      await changeFollowupDate(row.customer_id, { task_id: row.task_id, date: `${value}T10:00:00` });
      setOpen(false);
      onDone?.();
    } catch (err) {
      setError(err.response?.data?.detail || "তারিখ বদলানো যায়নি");
    } finally {
      setBusy(false);
    }
  }
  const stop = (e) => e.stopPropagation();
  if (!open) {
    return (
      <button type="button" onMouseDown={stop} onClick={(e) => { stop(e); setOpen(true); }}
        className={`${block ? "" : "mt-1 "}inline-flex items-center gap-1 rounded-md border border-[#FDA29B] bg-white px-2 py-1 text-[11px] font-bold text-[#B42318] hover:bg-[#FEF3F2]`}>
        <i className="ti ti-calendar-plus" aria-hidden="true" />নতুন তারিখ দিন
      </button>
    );
  }
  return (
    <div className="mt-1 flex flex-wrap items-center gap-1" onMouseDown={stop} onClick={stop}>
      <input type="date" min={todayIso()} value={value} onChange={(e) => setValue(e.target.value)} aria-label="নতুন ফলোআপের তারিখ"
        className="h-7 rounded-md border border-[#D0D5DD] px-1.5 text-[11px] outline-none focus:border-[#2554C7]" />
      <button type="button" onClick={save} disabled={busy || !value}
        className="h-7 rounded-md bg-[#2554C7] px-2 text-[11px] font-bold text-white disabled:opacity-60">{busy ? "…" : "সেভ"}</button>
      <button type="button" onClick={() => setOpen(false)} className="h-7 px-1 text-[11px] font-semibold text-[#667085]">বাতিল</button>
      {error && <span className="w-full text-[10px] font-semibold text-rose-600">{error}</span>}
    </div>
  );
}

// fixed column widths (px): ক্রম, অতিথি, বয়স, পেশা, মন্তব্য, স্টেজ, ফলোআপের তারিখ
const FOLLOWUP_COLS = [56, 250, 80, 140, 240, 140, 150];

function selectedDateRange(filters) {
  return { from: filters.dateFrom, to: filters.dateTo };
}

// সাজান: date = ফলোআপের তারিখ, name = অতিথির নাম
const SORT_OPTIONS = sortChoices();

export default function FollowupsPage({ currentUser }) {
  const cellTooltip = useOverflowTooltip(); // full text of a cut cell on hover
  const { can } = usePermissions(currentUser);
  const canExport = can("followups.export");
  const navigate = useNavigate();
  const { stages, dropStage } = useStages();
  const [searchParams, setSearchParams] = useSearchParams();
  // filters stay when a profile is opened and the person comes back; a link's filter (?q=… / ?stage=…) wins
  const linkHasFilter = URL_KEYS.some((k) => searchParams.get(k));
  const [filters, setFilters] = useKeptState("followups", currentUser?.id, EMPTY_FILTERS,
    linkHasFilter ? filtersFromUrl(searchParams) : null);
  const [selected, setSelected] = useState(null);
  const [periodKey, setPeriodKey] = useState(0);
  const urlKey = URL_KEYS.map((k) => searchParams.get(k) || "").join("|");
  useEffect(() => {
    if (!urlKey.replace(/\|/g, "")) return;
    setFilters(filtersFromUrl(searchParams));
    setPeriodKey((k) => k + 1);
  }, [urlKey]); // eslint-disable-line react-hooks/exhaustive-deps
  const q = useDebounced(filters.q.trim(), 150);
  const range = selectedDateRange(filters);
  // stays as the person last chose it (reload / filter reset never changes it)
  const [sortKey, setSortKey] = useSavedSort("followups", "date:desc", SORT_OPTIONS.map((o) => o.value), currentUser?.id);

  // one page (50) at a time, cursor → next page; never the whole table
  const list = usePagedList(
    (cursor) => listAllFollowups({
      q: q || undefined,
      date_from: range.from || undefined,
      date_to: range.to || undefined,
      stage: filters.stage || undefined,
      ...statusParams(filters.status),
      sort: sortKey,
      limit: PAGE_SIZE,
      cursor,
    }),
    [q, range.from, range.to, filters.stage, filters.status, sortKey],
    { persistKey: `followups:${q}:${range.from}:${range.to}:${filters.stage}:${filters.status}:${sortKey}` },
  );
  const rows = list.rows;
  const loading = list.loading;
  const error = list.error;
  useRealtimeRefresh(["customer_followups"], list.reload);

  function setFilter(key, value) {
    setFilters((current) => ({ ...current, [key]: value }));
  }

  function calculateAge(dateOfBirth) {
    if (!dateOfBirth) return null;
    const age = ageFromDob(dateOfBirth);
    return age === "" ? null : age;
  }

  // the age column shows only the number ("34", not "34 বছর")
  function formatAge(row) {
    const age = row.age != null && row.age !== "" ? row.age : (row.date_of_birth ? calculateAge(row.date_of_birth) : null);
    if (age == null) return "—";
    const digits = String(age).replace(/[০-৯]/g, (d) => "০১২৩৪৫৬৭৮৯".indexOf(d)).match(/\d+/);
    return digits ? digits[0] : "—";
  }

  const headers = ["নাম", "ফোন", "পেশা", "এলাকা", "বয়স", "স্টেজ", "বাণীবাহক", "ফলোআপের তারিখ", "নোট", "ফলাফল", "মন্তব্য / সমস্যা"];
  const toExportRow = (row) => {
    const age = row.age != null ? row.age : (row.date_of_birth ? calculateAge(row.date_of_birth) : null);
    return [
      row.name, row.mobile, row.profession, row.location, age ?? "", row.stage,
      row.consultant, formatDate(row.scheduled_at),
      row.note, row.result, row.remark,
    ];
  };
  // Lead-form data (event / manual / social) with every field once; age is
  // worked out from the date of birth when there is one.
  const selectedDob = selected ? (selected.date_of_birth || dedupeEntries(selected.profile_data || {}).date_of_birth) : "";
  const selectedArrangement = selected ? arrangeDataEntries(dedupeEntries({
    Name: selected.name,
    Phone: selected.mobile,
    Email: selected.email,
    "Date of Birth": selectedDob ? (formatDate(String(selectedDob).slice(0, 10)) || String(selectedDob)) : undefined,
    Age: ageFromDob(selectedDob) !== "" ? ageFromDob(selectedDob) : selected.age,
    Profession: selected.profession,
    Location: selected.location,
    "Remarks / Problem": selected.remark || undefined,
    Stage: selected.stage,
    Communicator: selected.consultant,
    "Follow-up Date": formatDate(selected.scheduled_at),
    "Follow-up Note": selected.note,
    Result: selected.result,
    ...selected.profile_data,
  })) : null;

  // download = every follow-up matching the search / filter, all pages
  const isFiltered = Boolean(q || range.from || range.to || filters.stage || filters.status);
  async function exportRows(onProgress) {
    const all = await fetchAllRows((cursor, limit) => listAllFollowups({
      q: q || undefined,
      date_from: range.from || undefined,
      date_to: range.to || undefined,
      stage: filters.stage || undefined,
      ...statusParams(filters.status),
      sort: sortKey,
      limit,
      cursor,
    }), { pageSize: 500, onProgress });
    return all.map(toExportRow);
  }
  async function downloadCSV({ onProgress }) {
    saveCsv("followups.csv", headers, await exportRows(onProgress));
  }
  // "… ফলোআপের sheet বানাও" in the AI widget → ?ai_sheet=1: the CSV starts once the list shows the URL's filters
  const [autoSheet, setAutoSheet] = useState("");
  const wanted = filtersFromUrl(searchParams);
  const sheetReady = searchParams.get("ai_sheet") === "1" && !list.loading && q === wanted.q.trim()
    && filters.stage === wanted.stage && filters.status === wanted.status
    && filters.dateFrom === wanted.dateFrom && filters.dateTo === wanted.dateTo;
  useEffect(() => {
    if (!sheetReady) return;
    setAutoSheet(String(Date.now()));
    const next = new URLSearchParams(searchParams);
    next.delete("ai_sheet");
    setSearchParams(next, { replace: true });
  }, [sheetReady]); // eslint-disable-line react-hooks/exhaustive-deps
  async function downloadPDF({ onProgress }) {
    const body = await exportRows(onProgress);
    await printPdf({ title: "ফলোআপ তালিকা", subtitle: `${body.length} টি · ${formatDateTime(new Date())}`, headers, rows: body, filename: "followups" });
  }

  return (
    <div className="w-full max-w-none py-3">
      {/* top bar: মোট (left) · search · ফিল্টার icon (stage, status, date in a pop card) · sort · download — no box around it;
          scrolls away with the list; ONLY the search box stays at the top (LiveSearch pin; user 18 Dec 2026); a small search box on the right, before ফিল্টার */}
      <div className="relative z-40 mb-2" data-toolbar="followups">
        <div className="flex items-center gap-2">
          {/* মোট — number only, far left */}
          <span className="flex h-[38px] min-w-[38px] shrink-0 items-center justify-center rounded-full bg-slate-100 px-2.5 text-sm font-black tabular-nums text-slate-900" title="মোট ফলোআপ">
            <span className="sr-only">মোট ফলোআপ </span>{list.total != null && !loading ? formatTotal(list) : "…"}
          </span>
          <LiveSearch
            className="min-w-[110px] flex-1 md:ml-auto md:w-64 md:flex-none lg:w-72"
            rounded="rounded-full"
            pin
            autoGrow
              placeholder="খুঁজুন…"
            value={filters.q}
            onChange={(v) => setFilter("q", v)}
          />
          <FilterPopover
            iconOnly
            activeCount={[filters.stage, filters.status, filters.dateFrom || filters.dateTo].filter(Boolean).length}
            onReset={() => { setFilters((f) => ({ ...EMPTY_FILTERS, q: f.q })); setPeriodKey((k) => k + 1); }}
            footer={canExport && (
              <div className="flex items-center justify-between gap-2 sm:hidden">
                <span className="text-xs font-bold text-slate-600">ডাউনলোড</span>
                <DownloadButton onCsv={downloadCSV} onPdf={downloadPDF} filtered={isFiltered} total={list} />
              </div>
            )}
          >
            <FilterField label="স্টেজ">
              <select value={filters.stage} onChange={(e) => setFilter("stage", e.target.value)} aria-label="স্টেজ দিয়ে ফিল্টার"
                className="h-[38px] w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 outline-none focus:border-blue-500">
                <option value="">সব স্টেজ</option>
                {stages.map((stage) => <option key={stage} value={stage}>{stage}</option>)}
              </select>
            </FilterField>
            <FilterField label="অবস্থা">
              <select value={filters.status} onChange={(e) => setFilter("status", e.target.value)} aria-label="অবস্থা দিয়ে ফিল্টার"
                className="h-[38px] w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 outline-none focus:border-blue-500">
                <option value="">সব অবস্থা</option>
                <option value="pending">বাকি</option>
                <option value="overdue">সময় পেরিয়েছে (বাকি)</option>
                <option value="completed">সম্পন্ন</option>
              </select>
            </FilterField>
            <FilterField label="তারিখের সীমা">
              <PeriodRangeFilter key={periodKey} hideClear stacked initialFrom={filters.dateFrom} initialTo={filters.dateTo} onChange={({ dateFrom, dateTo }) => setFilters((current) => ({ ...current, dateFrom, dateTo, period: "" }))} />
            </FilterField>
          </FilterPopover>
          <div className="min-w-0 max-w-[92px] shrink sm:max-w-none"><SortDropdown value={sortKey} onChange={setSortKey} options={SORT_OPTIONS} /></div>
          <div className={canExport ? "hidden sm:block" : "hidden"}>
            <DownloadButton onCsv={downloadCSV} onPdf={downloadPDF} filtered={isFiltered} total={list} autoRun={canExport ? autoSheet : ""} />
          </div>
        </div>
      </div>

      {error && <div className="mb-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-semibold text-rose-700">{error}</div>}
      {/* the pager in its own row under the bar, as before (user, 18 Dec 2026) */}
      {loading ? <div className="mb-2 text-xs font-bold text-slate-500">লোড হচ্ছে…</div>
        : <div className="mb-2" data-testid="followups-pager"><Pager list={list} pageSize={PAGE_SIZE} /></div>}
      <div className="qf-edge space-y-2 md:hidden">
        {rows.map((row) => (
          <article key={row.id} data-overdue={row.overdue ? "true" : undefined}
            className={`overflow-hidden border-y ${row.overdue ? "border-[#FECDCA] bg-[#FEF3F2]" : "border-slate-200 bg-white"}`}>
            <button type="button" onClick={() => setSelected(row)}
              className="block w-full p-2.5 text-left transition hover:bg-[#F5F8FF] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#2554C7]">
              <div className="flex min-w-0 items-center gap-2">
                <ProfileAvatar name={row.name} imageUrl={row.profile_image_url} />
                <div className="min-w-0 flex-1">
                  <b className="block truncate text-xs text-slate-900">{row.name}</b>
                  <div className="truncate text-[11px] text-slate-500">{row.mobile}</div>
                </div>
              </div>
              <div className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1 pl-10 text-[11px]">
                <span className={`truncate font-semibold ${row.overdue ? "text-[#B42318]" : "text-slate-700"}`}>
                  <i className="ti ti-calendar mr-1 text-slate-400" aria-hidden="true" />ফলোআপ: {formatDate(row.scheduled_at)}
                </span>
                <span className="truncate text-slate-600"><i className="ti ti-user mr-1 text-slate-400" aria-hidden="true" />বয়স: {formatAge(row)}</span>
                <span className="truncate text-slate-600" title={row.profession || "পেশা নেই"}>
                  <i className="ti ti-briefcase mr-1 text-slate-400" aria-hidden="true" />পেশা: {row.profession || "—"}
                </span>
                <div className="flex min-w-0 items-center gap-1">
                  <i className="ti ti-layers text-slate-400" aria-hidden="true" />
                  <span className="qf-tone qf-tone-chip truncate rounded border px-1 py-px font-bold" style={stageTextTone(row.stage, stages, dropStage) || undefined}>{row.stage || "—"}</span>
                  {row.consultant && <span className="truncate text-[10px] font-semibold text-slate-500" title={row.consultant}>· {row.consultant}</span>}
                </div>
                <span className="col-span-2 truncate text-[10.5px] text-slate-600" title={row.remark || "মন্তব্য নেই"}>
                  <i className="ti ti-message-dots mr-1 text-slate-400" aria-hidden="true" />মন্তব্য: {row.remark || "—"}
                </span>
              </div>
            </button>
            {row.overdue && row.can_reschedule && row.task_id && (
              <div className="border-t border-[#FECDCA] px-3 py-2">
                <NewDate row={row} onDone={list.reload} block />
              </div>
            )}
          </article>
        ))}
      </div>
      <div className="qf-edge hidden overflow-hidden border-y border-slate-200 bg-white md:block">
        <ListScrollArea className="single-row-list">
          <table className="qf-fixed-cols text-left text-xs" style={{ "--qf-cols-min": `${FOLLOWUP_COLS.reduce((a, b) => a + b, 0)}px` }} {...cellTooltip.handlers}>
            <colgroup>{FOLLOWUP_COLS.map((w, i) => <col key={i} style={{ width: `${w}px` }} />)}</colgroup>
            <thead className="bg-slate-50 text-slate-700"><tr>
              <th className="w-12 whitespace-nowrap px-3 py-3 font-bold">ক্রম</th>
              {["অতিথি", "বয়স", "পেশা", "মন্তব্য / সমস্যা", "স্টেজ", "ফলোআপের তারিখ"].map((head) => <th key={head} className={`px-3 py-3 font-bold ${head === "অতিথি" ? "w-[30%] min-w-0" : head === "বয়স" ? "w-[10%] whitespace-nowrap" : head === "পেশা" ? "w-[12%]" : head === "মন্তব্য / সমস্যা" ? "w-[22%]" : head === "স্টেজ" ? "w-[10%]" : "w-[12%] whitespace-nowrap"}`}>{head}</th>)}
            </tr></thead>
            <tbody>{rows.map((row, index) => <tr key={row.id} data-overdue={row.overdue ? "true" : undefined} onMouseDown={(event) => { if (event.button === 0) setSelected(row); }} className={`cursor-pointer border-t ${row.overdue ? "border-[#FECDCA] bg-[#FEF3F2] [&>td:first-child]:border-l-4 [&>td:first-child]:border-l-[#F04438]" : "border-slate-100"} transition duration-150 hover:scale-[1.01] hover:bg-[#F5F8FF] hover:shadow-md hover:[&>td]:border-y-[#2554C7] hover:[&>td:first-child]:border-l-[#2554C7] hover:[&>td:last-child]:border-r-[#2554C7]`}>
              <td className="whitespace-nowrap px-3 py-3 font-mono text-[11px] font-bold text-blue-700">{list.pageIndex * PAGE_SIZE + index + 1}</td>
              <td className="px-3 py-3"><div className="flex min-w-0 items-center gap-2.5"><ProfileAvatar name={row.name} imageUrl={row.profile_image_url} /><div className="min-w-0 flex-1"><b className="block truncate">{row.name}</b><div className="truncate text-slate-400">{row.mobile}</div></div></div></td>
              <td className="px-3 py-3 whitespace-nowrap">{formatAge(row)}</td>
              <td className="px-3 py-3">{row.profession || "—"}</td>
              <td className="min-w-0 max-w-[260px] px-3 py-3 text-slate-700" title={row.remark || "মন্তব্য নেই"}>
                <div className="qf-clamp-2">{row.remark || "—"}</div>
              </td>
              <td className="px-3 py-3">
                <div title={row.stage || ""} className="qf-tone qf-tone-chip inline-block max-w-full truncate rounded-md border px-2 py-1 font-bold" style={stageTextTone(row.stage, stages, dropStage) || undefined}>{row.stage || "—"}</div>
                {row.consultant && <div className="mt-1 flex items-center gap-1.5 text-[10px] font-semibold text-slate-500"><ProfileAvatar name={row.consultant} imageUrl={row.consultant_image_url} className="h-5 w-5" fallbackClassName="bg-slate-500" /><span className="truncate">{row.consultant}</span></div>}
              </td>
              <td data-no-tooltip className={`qf-cell-free px-3 py-3 ${row.overdue ? "font-bold text-[#B42318]" : "text-slate-600"}`}>
                {formatDate(row.scheduled_at)}
                {row.overdue && <div><NewDate row={row} onDone={list.reload} /></div>}
              </td>
            </tr>)}</tbody>
          </table>
        </ListScrollArea>
        {cellTooltip.tooltip}
      </div>
      {!loading && <Pager list={list} pageSize={PAGE_SIZE} className="mt-3" />}

      {selected && <div className="fixed inset-0 z-[70] flex items-center justify-center bg-slate-950/40 p-4" onMouseDown={() => setSelected(null)}>
        <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl bg-white p-5 shadow-2xl" onMouseDown={(e) => e.stopPropagation()}>
          <div className="flex items-start justify-between gap-3"><div className="min-w-0"><h2 className="truncate text-lg font-black">{selected.name}</h2><p className="truncate text-xs text-slate-500">{selected.mobile} · {selected.email}</p></div>
            {/* the profile button sits on top, beside ✕ (user, 14 Dec 2026) */}
            <div className="flex flex-shrink-0 items-center gap-1.5"><button type="button" onClick={() => navigate(`/admin/customers/${selected.customer_id}`)} className="inline-flex items-center gap-1 whitespace-nowrap rounded-full bg-blue-600 px-3.5 py-1.5 text-xs font-bold text-white hover:bg-blue-700"><i className="ti ti-user" aria-hidden="true" /> অতিথির প্রোফাইল খুলুন</button><button type="button" onClick={() => setSelected(null)} aria-label="বন্ধ করুন" className="flex h-8 w-8 items-center justify-center rounded-full text-slate-500 hover:bg-slate-100">✕</button></div></div>
          <div className="mt-4 space-y-3">
            {[["ব্যক্তিগত তথ্য", selectedArrangement.personal], ["ফলোআপের তথ্য", selectedArrangement.followup], ["অন্যান্য তথ্য", selectedArrangement.other]].map(([title, entries]) => entries.length > 0 && (
              <div key={title}><div className="mb-1.5 text-[9px] font-black uppercase tracking-wide text-slate-400">{title}</div><div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {entries.map(([key, value]) => <div key={key} className="rounded-lg bg-slate-50 p-3"><div className="text-[10px] font-bold uppercase text-slate-400">{FIELD_LABELS[key] || key}</div><div className="mt-1 break-words text-xs font-semibold text-slate-700">{/birth|dob/i.test(key) ? (formatDate(String(value).slice(0, 10)) || String(value)) : key.toLowerCase().includes("date") && /^\d{4}-\d{2}-\d{2}T/.test(String(value)) ? formatDateTime(value) : typeof value === "object" ? JSON.stringify(value) : String(value ?? "—")}</div></div>)}
              </div></div>
            ))}
          </div>
          {selected.overdue && (
            <div data-overdue="true" className="mt-4 rounded-xl border border-[#FECDCA] bg-[#FEF3F2] p-3 text-xs text-[#B42318]">
              <b>ফলোআপের তারিখ ({formatDate(selected.scheduled_at)}) পেরিয়ে গেছে, কিন্তু এখনো সম্পন্ন হয়নি।</b>
              {selected.can_reschedule ? <div className="mt-2"><NewDate row={selected} block onDone={() => { setSelected(null); list.reload(); }} /></div>
                : <div className="mt-1 text-[#667085]">নতুন তারিখ দিতে পারেন এই ফলোআপের বাণীবাহক বা গ্রুপ অ্যাডমিন।</div>}
            </div>
          )}
        </div>
      </div>}
      <style>{`.input{width:100%;border:1px solid #D0D5DD;border-radius:8px;padding:9px 10px;font-size:12px;outline:none;background:white}.input:focus{border-color:#2554C7;box-shadow:0 0 0 3px #EEF4FF}`}</style>
    </div>
  );
}
