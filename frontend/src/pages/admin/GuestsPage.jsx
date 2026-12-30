import React, { useEffect, useMemo, useState } from "react";
import useOverflowTooltip from "../../components/useOverflowTooltip.jsx";
import { sortChoices } from "../../utils/sortOptions.js";
import useSavedSort from "../../hooks/useSavedSort.js";
import useKeptState from "../../hooks/useKeptState.js";
import { useNavigate, useSearchParams } from "react-router-dom";
import { listCustomers } from "../../api/guest.js";
import LimitReachedModal from "../../components/LimitReachedModal.jsx";
import { PhoneIcon, ClipboardIcon, ArrowRightIcon } from "../../components/Icons.jsx";
import { useRealtimeRefresh } from "../../realtime/RealtimeContext.jsx";
import ProfileAvatar from "../../components/ProfileAvatar.jsx";
import ListScrollArea from "../../components/ListScrollArea.jsx";
import usePagedList from "../../hooks/usePagedList.js";
import useDebounced from "../../hooks/useDebounced.js";
import LiveSearch from "../../components/LiveSearch.jsx";
import Pager, { formatTotal } from "../../components/Pager.jsx";
import { fetchAllRows, printPdf, saveCsv } from "../../utils/exportList.js";
import { FilterButton, useGuestFilters } from "../../components/GuestFilterBar.jsx";
import DownloadButton from "../../components/DownloadButton.jsx";
import usePermissions from "../../hooks/usePermissions.js";
import { formatDate } from "../../utils/format.js";

const PAGE_SIZE = 30;
const SERVER_SORT = { "name:asc": "name:asc", "name:desc": "name:desc", "date:desc": "created:desc", "date:asc": "created:asc", "updated:desc": "updated:desc" };

const STAGE_COLORS = {
  Interested: "bg-sky-50 text-sky-700 ring-sky-200",
  Dropped: "bg-rose-50 text-rose-700 ring-rose-200",
  Counselling: "bg-amber-50 text-amber-700 ring-amber-200",
  Associate: "bg-violet-50 text-violet-700 ring-violet-200",
  "Course Acc": "bg-indigo-50 text-indigo-700 ring-indigo-200",
  "Potential Batch": "bg-teal-50 text-teal-700 ring-teal-200",
  QG: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  Quantier: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  QPM: "bg-fuchsia-50 text-fuchsia-700 ring-fuchsia-200",
  Ardentiar: "bg-orange-50 text-orange-700 ring-orange-200",
  Organier: "bg-cyan-50 text-cyan-700 ring-cyan-200",
  Foreigner: "bg-lime-50 text-lime-700 ring-lime-200",
};
const STAGE_ROW_COLORS = {
  Interested: "bg-sky-50/70", Dropped: "bg-rose-50/70", Counselling: "bg-amber-50/70",
  Associate: "bg-violet-50/70", "Course Acc": "bg-indigo-50/70", "Potential Batch": "bg-teal-50/70",
  QG: "bg-emerald-50/70", Quantier: "bg-green-50/70", QPM: "bg-fuchsia-50/70",
  Ardentiar: "bg-orange-50/70", Organier: "bg-cyan-50/70", Foreigner: "bg-lime-50/70",
};

function formatAssignmentDate(value) {
  if (!value) return "";
  return formatDate(value);
}

// fixed column widths (px): serial, name, mobile, profession, age, stage, programs
const GUEST_COLS = [56, 260, 150, 170, 70, 180, 90];

export default function CustomersPage({ currentUser }) {
  const cellTooltip = useOverflowTooltip(); // full text of a cut cell on hover
  const { can } = usePermissions(currentUser);
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  // ?q= lets other pages (and the AI agent) open the list already searched
  // the search stays when a profile is opened and the person comes back (field filters: useGuestFilters keeps them)
  const [searchQuery, setSearchQuery] = useKeptState("guests-q", currentUser?.id, "", searchParams.get("q"));
  // per-field filters from the "ফিল্টার" button ({ field: value }); ?stage= opens with that stage
  const initialFilters = useMemo(() => {
    try {
      const supplied = JSON.parse(searchParams.get("filters") || "{}");
      if (supplied && typeof supplied === "object" && !Array.isArray(supplied)) return supplied;
    } catch { /* malformed links fall back to the normal list */ }
    return searchParams.get("stage") ? { stage: searchParams.get("stage") } : {};
  }, [searchParams]);
  const filters = useGuestFilters(initialFilters);
  const filtersJson = useDebounced(JSON.stringify(filters.active), 300);
  // the AI widget may change ?q= while this page stays open
  const urlQ = searchParams.get("q");
  useEffect(() => { if (urlQ !== null) setSearchQuery(urlQ); }, [urlQ]);
  const SORT_OPTIONS = sortChoices();
  // সাজান: stays as the person last chose it (reload / filter reset never changes it)
  const [sortKey, setSortKey] = useSavedSort("guests", "date:desc", SORT_OPTIONS.map((o) => o.value), currentUser?.id);
  const [limitNotice, setLimitNotice] = useState("");
  const q = useDebounced(searchQuery.trim(), 150);

  // one page at a time from the server (keyset cursor) — works for any number of guests
  const list = usePagedList(
    (cursor) => listCustomers({ q, filters: filtersJson === "{}" ? undefined : filtersJson, sort: SERVER_SORT[sortKey] || "created:desc", limit: PAGE_SIZE, cursor }),
    [q, filtersJson, sortKey],
    { persistKey: `guests:${q}:${filtersJson}:${sortKey}` },
  );
  useRealtimeRefresh(["customers"], list.reload);
  const sortedCustomers = list.rows;
  const loading = list.refreshing;
  // only the very first load shows the loading screen — a new search keeps the
  // search box on screen (so typing is never interrupted)
  const [firstLoadDone, setFirstLoadDone] = useState(false);
  const loadedNow = !list.loading || list.rows.length > 0 || Boolean(list.error);
  useEffect(() => { if (loadedNow) setFirstLoadDone(true); }, [loadedNow]);
  const hasLoaded = firstLoadDone || loadedNow;
  const error = list.error && !/limit|পূর্ণ হয়েছে/i.test(list.error) ? list.error : null;
  useEffect(() => {
    if (list.error && /limit|পূর্ণ হয়েছে/i.test(list.error)) setLimitNotice(list.error);
  }, [list.error]);

  // download = the whole (filtered) list, every page — not only this page
  const isFiltered = Boolean(q) || filtersJson !== "{}";
  const EXPORT_HEADERS = ["নাম", "ফোন", "ইমেইল", "এলাকা", "পেশা", "বয়স", "স্টেজ", "প্রোগ্রাম"];
  async function exportRows(onProgress) {
    const all = await fetchAllRows(
      (cursor, limit) => listCustomers({ q, filters: filtersJson === "{}" ? undefined : filtersJson, sort: SERVER_SORT[sortKey] || "created:desc", limit, cursor }),
      { pageSize: 200, onProgress },
    );
    return all.map((c) => [c.full_name || "", c.mobile || "", c.email || "", c.location || "", c.profession || "",
      c.age != null ? String(c.age) : "", c.stage || "", String(c.programs_count ?? 0)]);
  }
  const downloadCSV = async ({ onProgress }) => saveCsv("guest-profiles.csv", EXPORT_HEADERS, await exportRows(onProgress));
  // "… sheet বানাও" in the AI widget → this page with its filters + ?ai_sheet=1: the CSV starts once the list
  // really shows those filters (never a download of the previous / unfiltered list)
  const [autoSheet, setAutoSheet] = useState("");
  const aiSheet = searchParams.get("ai_sheet") === "1";
  const filtersOn = (() => {
    try {
      const active = JSON.parse(filtersJson);
      const wanted = Object.fromEntries(Object.entries(initialFilters).filter(([, v]) => String(v ?? "").trim()));
      return Object.keys(active).length === Object.keys(wanted).length
        && Object.entries(wanted).every(([k, v]) => String(active[k]) === String(v).trim());
    } catch { return false; }
  })();
  const sheetReady = aiSheet && !list.loading && filtersOn && q === (urlQ || "").trim();
  useEffect(() => {
    if (!sheetReady) return;
    setAutoSheet(String(Date.now()));
    const next = new URLSearchParams(searchParams);
    next.delete("ai_sheet");
    setSearchParams(next, { replace: true });
  }, [sheetReady]); // eslint-disable-line react-hooks/exhaustive-deps
  const downloadPDF = async ({ onProgress }) => {
    const rows = await exportRows(onProgress);
    await printPdf({ title: "অতিথি", subtitle: `${rows.length} জন · ${formatDate(new Date())}`, headers: EXPORT_HEADERS, rows, filename: "guest-profiles" });
  };

  if (!hasLoaded) return <div className="p-6 text-center text-sm text-slate-500">লোড হচ্ছে…</div>;

  return (
    <div className="w-full max-w-none space-y-3 py-2">
      <LimitReachedModal message={limitNotice} onClose={() => setLimitNotice("")} />
      {/* Search bar — scrolls away with the list; ONLY the search box stays at the top (LiveSearch pin; user 18 Dec 2026):
          মোট (number only, far left) · search, ফিল্টার (icon) · sort · download on the far right — no box around it */}
      <div className="relative z-40" data-toolbar="guests">
        <div>
        <div className="flex flex-col gap-2 md:flex-row md:items-center">
          {/* md+: these two join the row (contents): মোট far left, the search box on the right before ফিল্টার (user, 18 Dec 2026) */}
          <div className="flex min-w-0 items-center gap-2 md:contents">
            {/* how many guest profiles match — number only */}
            <span className="flex h-[38px] min-w-[38px] shrink-0 md:order-1 items-center justify-center rounded-full bg-slate-100 px-2.5 text-sm font-black tabular-nums text-slate-900" title="মোট অতিথির প্রোফাইল">
              <span className="sr-only">মোট অতিথির প্রোফাইল </span>{list.total != null ? formatTotal(list) : "…"}
            </span>
            <LiveSearch
              className="min-w-0 flex-1 md:order-2 md:ml-auto md:w-72 md:flex-none lg:w-96"
              rounded="rounded-full"
              pin
              inputClassName="h-[38px] bg-white"
              autoGrow
              placeholder="নাম, ফোন, ইমেইল বা আইডি…"
              ariaLabel="নাম, ফোন নম্বর, ইমেইল বা রেজিস্ট্রেশন আইডি দিয়ে খুঁজুন"
              value={searchQuery}
              onChange={setSearchQuery}
            />
          </div>
          {/* phones: ফিল্টার · sort · download in one row under the search box */}
          <div className="flex min-w-0 items-center gap-1.5 sm:gap-2 md:order-3">
            <div className="ml-auto flex min-w-0 items-center justify-end gap-1.5 sm:gap-2">
              <FilterButton filters={filters} />
              <label className="flex h-[38px] min-w-0 items-center gap-1 rounded-lg border border-slate-200 bg-white pl-2 text-sm text-slate-700 sm:gap-1.5 sm:pl-3" title="সাজান">
                <i className="ti ti-arrows-sort text-base text-slate-400" aria-hidden="true" />
                <select value={sortKey} onChange={(e) => setSortKey(e.target.value)} aria-label="সাজান"
                  className="h-full w-[84px] min-w-0 rounded-r-lg bg-transparent pr-1 text-sm font-semibold outline-none sm:w-auto sm:pr-2">
                  {SORT_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                </select>
              </label>
              {can("guests.export") && <DownloadButton onCsv={downloadCSV} onPdf={downloadPDF} filtered={isFiltered} total={list} autoRun={autoSheet} />}
            </div>
          </div>
        </div>
      </div>
      </div>
      {/* pages: under the top box, right side — scrolls with the list (not fixed) */}
      <div className="flex min-h-[20px] items-center justify-between gap-2">
        <span className="text-xs font-semibold text-blue-600">{loading ? "খোঁজা হচ্ছে…" : ""}</span>
        <Pager list={list} pageSize={PAGE_SIZE} className="md:gap-3" />
      </div>

      {error && <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">{error}</div>}

      {sortedCustomers.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white py-16 text-center text-sm text-slate-400">
          কোনো অতিথি পাওয়া যায়নি।
        </div>
      ) : (
        <>
          {/* Mobile card list: name, phone, profession, age, stage — whole card is the click target */}
          <div className="qf-edge space-y-2 md:hidden">
            {sortedCustomers.map((c, idx) => {
              const stageClass = STAGE_COLORS[c.stage] || "bg-slate-50 text-slate-600 ring-slate-200";
              const zebraBase = idx % 2 === 0 ? "bg-blue-100/80" : "bg-white";
              return (
                <div
                  key={c.id}
                  onClick={() => navigate(`/admin/customers/${c.id}`)}
                  className={`flex items-center gap-3 border-y border-slate-200 p-3 shadow-sm active:brightness-95 ${zebraBase}`}
                >
                  <ProfileAvatar name={c.full_name} imageUrl={c.profile_image_url} />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate text-sm font-bold text-slate-900">{c.full_name || "(নাম নেই)"}</span>
                      {c.stage && (
                        <span className={`shrink-0 rounded-md px-1.5 py-0.5 text-[9px] font-bold ring-1 ring-inset ${stageClass}`}>
                          {c.stage}
                        </span>
                      )}
                    </div>
                    <div className="mt-1 flex flex-col items-start gap-1 text-[11px] font-medium text-slate-500">
                      {(c.last_assigned_comm_name || c.last_assigned_at) && (
                        <div className="text-[10px] font-semibold text-indigo-600">
                          দায়িত্বে: {c.last_assigned_comm_name || "—"}
                          {c.last_assigned_at ? ` • ${formatAssignmentDate(c.last_assigned_at)}` : ""}
                        </div>
                      )}
                      {c.mobile && (
                        <span className="flex items-center gap-1">
                          <PhoneIcon className="h-3 w-3 text-slate-400" />{c.mobile}
                        </span>
                      )}
                      {c.profession && <span className="truncate">{c.profession}</span>}
                      {c.age != null && <span>বয়স {c.age}</span>}
                    </div>
                  </div>
                  <ArrowRightIcon className="h-4 w-4 shrink-0 text-slate-300" />
                </div>
              );
            })}
          </div>

          {/* Desktop table */}
          <div className="qf-edge hidden overflow-hidden border-y border-slate-200 bg-white md:block">
            <ListScrollArea className="single-row-list">
              <table className="qf-fixed-cols border-collapse text-left" style={{ "--qf-cols-min": `${GUEST_COLS.reduce((a, b) => a + b, 0)}px` }} {...cellTooltip.handlers}>
                <colgroup>{GUEST_COLS.map((w, i) => <col key={i} style={{ width: `${w}px` }} />)}</colgroup>
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50">
                    <th className="px-3 py-2 text-[11px] font-bold uppercase tracking-wide text-slate-500">ক্রম</th>
                    <th className="px-4 py-2 text-[11px] font-bold uppercase tracking-wide text-slate-500">নাম</th>
                    <th className="px-4 py-2 text-[11px] font-bold uppercase tracking-wide text-slate-500">মোবাইল</th>
                    <th className="px-4 py-2 text-[11px] font-bold uppercase tracking-wide text-slate-500">পেশা</th>
                    <th className="px-4 py-2 text-[11px] font-bold uppercase tracking-wide text-slate-500">বয়স</th>
                    <th className="px-4 py-2 text-[11px] font-bold uppercase tracking-wide text-slate-500">স্টেজ</th>
                    <th className="px-4 py-2 text-[11px] font-bold uppercase tracking-wide text-slate-500">প্রোগ্রাম</th>
                  </tr>
                </thead>
                <tbody>
                  {sortedCustomers.map((c, idx) => {
                    const stageClass = STAGE_COLORS[c.stage] || "bg-slate-50 text-slate-600 ring-slate-200";
                    const zebraBase = idx % 2 === 0 ? "bg-blue-100/80" : "bg-white";
                    return (
                      <tr key={c.id}
                        className={`border-b border-slate-100 last:border-b-0 transition duration-150 cursor-pointer ${zebraBase} hover:scale-[1.01] hover:bg-[#F5F8FF] hover:shadow-md hover:[&>td]:border-y-[#2554C7] hover:[&>td:first-child]:border-l-[#2554C7] hover:[&>td:last-child]:border-r-[#2554C7]`}
                        onMouseDown={(event) => {
                          if (event.button === 0) navigate(`/admin/customers/${c.id}`);
                        }}>
                        <td className="px-3 py-2.5 font-mono text-[11px] font-bold text-blue-700">{list.pageIndex * PAGE_SIZE + idx + 1}</td>
                        <td className="px-4 py-2.5 align-middle">
                          <div className="flex items-center gap-2.5">
                            <ProfileAvatar name={c.full_name} imageUrl={c.profile_image_url} />
                            <div className="min-w-0">
                              <div className="truncate text-sm font-bold text-slate-900">{c.full_name || "(নাম নেই)"}</div>
                            </div>
                          </div>
                        </td>
                        <td className="px-4 py-2.5 align-middle text-xs font-medium text-slate-600">
                          {c.mobile ? (
                            <span className="flex items-center gap-1"><PhoneIcon className="h-3 w-3 text-slate-400" /> {c.mobile}</span>
                          ) : <span className="text-slate-300">—</span>}
                        </td>
                        <td className="px-4 py-2.5 align-middle text-xs font-medium text-slate-600">
                          {c.profession ? (
                            <span className="truncate">{c.profession}</span>
                          ) : <span className="text-slate-300">—</span>}
                        </td>
                        <td className="px-4 py-2.5 align-middle text-xs font-medium text-slate-600">
                          {c.age != null ? c.age : <span className="text-slate-300">—</span>}
                        </td>
                        <td className="px-4 py-2.5 align-middle">
                          <div className="flex flex-col items-start gap-1">
                            {c.stage ? (
                              <span title={c.stage} className={`inline-block max-w-full truncate rounded-md px-2 py-1 text-[10px] font-bold ring-1 ring-inset ${stageClass}`}>{c.stage}</span>
                            ) : <span className="text-xs text-slate-300">—</span>}
                            {(c.last_assigned_comm_name || c.last_assigned_at) && (
                              <div className="text-[10px] font-semibold text-indigo-600">
                                {c.last_assigned_comm_name || "—"}
                                {c.last_assigned_at ? ` • ${formatAssignmentDate(c.last_assigned_at)}` : ""}
                              </div>
                            )}
                          </div>
                        </td>
                        <td className="px-4 py-2.5 align-middle text-xs font-medium text-slate-600">
                          <span className="flex items-center gap-1"><ClipboardIcon className="h-3 w-3 text-slate-400" /> {c.programs_count}</span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </ListScrollArea>
            {cellTooltip.tooltip}
          </div>
          <Pager list={list} pageSize={PAGE_SIZE} className="pt-1" />
        </>
      )}
    </div>
  );
}
