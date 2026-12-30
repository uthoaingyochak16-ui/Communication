import { useEffect, useRef, useState } from "react";
import { sortChoices } from "../../utils/sortOptions.js";
import { useNavigate, useSearchParams } from "react-router-dom";
import { listProjects, createProject, deleteProject, renameProject, changeProjectGroup, getEventCreateOptions, getProgramContributors, getProjectShortLink, publicOrigin, shortLinkUrl } from "../../api/guest.js";
import SortDropdown from "../../components/SortDropdown.jsx";
import ShareLinkChooser from "../../components/ShareLinkChooser.jsx";
import { sortItems } from "../../utils/sort.js";
import { EditIcon, LoaderIcon, TrashIcon } from "../../components/Icons.jsx";
import { useRealtimeRefresh } from "../../realtime/RealtimeContext.jsx";
import usePermissions from "../../hooks/usePermissions.js";
import LiveSearch from "../../components/LiveSearch.jsx";
import { formatDate as fmtDate, formatDateTime, parseDhakaDate } from "../../utils/format.js";
import PeriodRangeFilter from "../../components/PeriodRangeFilter.jsx";
import ProgramTabs from "../../components/ProgramTabs.jsx";
import useNavBadges, { markSectionSeen } from "../../hooks/useNavBadges.js";
import SheetsPage from "./SheetsPage.jsx"; // the Sheets section lives here as the "শিট" tab

const SORT_OPTIONS = sortChoices();

const SORT_GETTERS = {
  date: (p) => parseDhakaDate(p.created_at)?.getTime() || 0,
  name: (p) => (p.name || "").toLowerCase(),
  status: (p) => (p.published ? 1 : 0),
  published: (p) => parseDhakaDate(p.published_at)?.getTime() || 0,
};

function formatDate(value) {
  if (!value) return "";
  return fmtDate(value);
}

function shareUrl(project) {
  const base = `${publicOrigin()}/?q=${encodeURIComponent(project.id)}`;
  return project.share_token ? `${base}&via=${encodeURIComponent(project.share_token)}` : base;
}

export default function ProjectList({ onLoggedOut, currentUser }) {
  const navigate = useNavigate();
  const isAdmin = currentUser?.role === "admin";
  const { can, canIn, canAnywhere } = usePermissions(currentUser);
  const canCreateEvent = can("events.create");
  const canEvents = can("events.view") || can("events.create");
  const canSheets = canAnywhere("sheets.view");
  const [params] = useSearchParams();
  const tab = !canEvents || (params.get("tab") === "sheets" && canSheets) ? "sheets" : "programs";
  const nav = useNavBadges();
  const canRename = isAdmin || currentUser?.is_super_admin || can("events.edit");
  const canDelete = isAdmin || currentUser?.is_super_admin || can("events.delete");
  const [deletingId, setDeletingId] = useState(null);
  const [projects, setProjects] = useState([]);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [newName, setNewName] = useState("");
  const [error, setError] = useState("");
  const [renamingId, setRenamingId] = useState(null);
  const [renameValue, setRenameValue] = useState("");
  const [renameGroupValue, setRenameGroupValue] = useState("");
  const [sortKey, setSortKey] = useState("date:desc");
  const [createOptions, setCreateOptions] = useState({ can_create_global: false, groups: [] });
  const [newGroup, setNewGroup] = useState("");
  const [scopeFilter, setScopeFilter] = useState("all"); // all | global | <group id>
  const [statusFilter, setStatusFilter] = useState("all"); // all | running | not_running | draft
  const [dateRange, setDateRange] = useState({ dateFrom: "", dateTo: "" });
  const [dateField, setDateField] = useState("event_date");
  const [contributors, setContributors] = useState({});
  const [openContributors, setOpenContributors] = useState(null);
  const [search, setSearch] = useState("");
  const [showFilters, setShowFilters] = useState(false);
  const [eventPage, setEventPage] = useState(0);
  const [copiedId, setCopiedId] = useState(null);
  const copyTimer = useRef(null);

  useEffect(() => () => window.clearTimeout(copyTimer.current), []);

  useEffect(() => {
    if (!canCreateEvent) return;
    getEventCreateOptions()
      .then((r) => {
        setCreateOptions(r.data);
        setNewGroup(r.data.can_create_global ? "" : r.data.groups[0]?.id || "");
      })
      .catch(() => {});
  }, [canCreateEvent]);
  const canCreateAnywhere = createOptions.can_create_global || createOptions.groups.length > 0;

  // first load shows "loading"; realtime refreshes update the list in place
  function load(silent = false) {
    if (!canEvents) { setLoading(false); return; } // sheet-only access: just the শিট tab
    if (silent !== true) setLoading(true);
    getProgramContributors().then((res) => setContributors(res.data || {})).catch(() => {});
    listProjects()
      .then((res) => setProjects(res.data))
      .catch((err) => {
        if (err.response?.status === 401) onLoggedOut();
        else setError("প্রোগ্রাম লোড করা যায়নি।");
      })
      .finally(() => setLoading(false));
  }

  useEffect(load, []);
  useRealtimeRefresh(["projects", "project_permissions", "registrations"], () => load(true));

  useEffect(() => {
    const refresh = () => load(true);
    window.addEventListener("qf:refresh-current-view", refresh);
    return () => window.removeEventListener("qf:refresh-current-view", refresh);
  }, []);

  async function handleCreate(e) {
    e.preventDefault();
    if (!newName.trim()) return;
    try {
      const res = await createProject(newName.trim(), newGroup || null);
      setNewName("");
      setCreating(false);
      setProjects((p) => [res.data, ...p]);
      navigate(`/admin/projects/${res.data.id}`);
    } catch (err) {
      setError(err.response?.data?.detail || "প্রোগ্রাম তৈরি করা যায়নি।");
    }
  }

  async function handleDelete(id, name) {
    if (!confirm(`"${name}" — এই প্রোগ্রাম এবং এর সব রেজিস্ট্রেশন মুছে ফেলবেন? (রেজিস্ট্রেশনগুলো আর্কাইভে থাকবে) এই কাজ পূর্বাবস্থায় ফেরানো যাবে না।`)) return;
    setError("");
    setDeletingId(id);
    try {
      await deleteProject(id);
      setProjects((p) => p.filter((x) => x.id !== id));
    } catch (err) {
      setError(err.response?.data?.detail || "প্রোগ্রাম মুছে ফেলা যায়নি। আবার চেষ্টা করুন।");
    } finally {
      setDeletingId(null);
    }
  }

  // admins choose: a link for an ad (new leads) or for one guest (profile only)
  const canChooseLink = (project) => canIn(project.id, "events.lead_links");
  const [linkChooser, setLinkChooser] = useState(null);

  function markCopied(id) {
    setCopiedId(id);
    window.clearTimeout(copyTimer.current);
    copyTimer.current = window.setTimeout(() => setCopiedId(null), 2200);
  }

  async function handleCopyUrl(project) {
    if (canChooseLink(project)) { setLinkChooser(project); return; }
    try {
      let url = shareUrl(project);
      try { url = shortLinkUrl((await getProjectShortLink(project.id, "individual")).data.code); } catch { /* keep the long link */ }
      await navigator.clipboard.writeText(url);
      markCopied(project.id);
    } catch {
      setError("প্রোগ্রামের URL কপি করা যায়নি।");
    }
  }

  async function handleRenameConfirm(id) {
    const name = renameValue.trim();
    const current = projects.find((x) => x.id === id);
    if (!current) return setRenamingId(null);
    if (!name) {
      setError("প্রোগ্রামের নাম খালি রাখা যাবে না।");
      return;
    }
    const nextGroupId = renameGroupValue || null;
    const groupChanged = nextGroupId !== (current.group_id || null);
    const nameChanged = name !== current.name;
    if (!groupChanged && !nameChanged) return setRenamingId(null);
    setError("");
    try {
      if (groupChanged) {
        const groupRes = await changeProjectGroup(id, nextGroupId);
        setProjects((p) => p.map((x) => (x.id === id ? { ...x, ...groupRes.data } : x)));
      }
      if (nameChanged) {
        const nameRes = await renameProject(id, name);
        setProjects((p) => p.map((x) => (x.id === id ? { ...x, ...nameRes.data } : x)));
      }
      setRenamingId(null);
    } catch (err) {
      setError(err.response?.data?.detail || "প্রোগ্রামের তথ্য পরিবর্তন করা যায়নি।");
    }
  }

  function canChangeVisibility(project) {
    return project.group_id
      ? createOptions.groups.some((group) => group.id === project.group_id)
      : createOptions.can_create_global;
  }

  function visibilityField(project, className) {
    if (!canChangeVisibility(project)) return null;
    return (
      <label className={`flex min-w-0 flex-col gap-1 text-[10px] font-semibold text-[#475467] ${className}`}>
        <span>কারা দেখতে পায়</span>
        <select
          value={renameGroupValue}
          onChange={(event) => setRenameGroupValue(event.target.value)}
          className="w-full rounded-lg border border-[#D0D5DD] bg-white px-2.5 py-2 text-xs outline-none focus:border-[#2554C7]"
        >
          {createOptions.can_create_global && <option value="">🌐 সবার জন্য — সবাই দেখবে</option>}
          {createOptions.groups.map((group) => (
            <option key={group.id} value={group.id}>👥 {group.name} — শুধু গ্রুপের সদস্য</option>
          ))}
        </select>
      </label>
    );
  }


  const groupChips = [...new Map(projects.filter((p) => p.group_id).map((p) => [p.group_id, p.group_name || "গ্রুপ"])).entries()];
  const scoped = projects.filter((p) => {
    const inScope = scopeFilter === "all" ? true : scopeFilter === "global" ? !p.group_id : p.group_id === scopeFilter;
    const inStatus = statusFilter === "all" ? true
      : statusFilter === "running" ? p.is_running
        : statusFilter === "not_running" ? p.published && !p.is_running
          : !p.published;
    const needle = search.trim().toLowerCase();
    const day = String(p[dateField] || "").slice(0, 10);
    const inDateRange = (!dateRange.dateFrom || (day && day >= dateRange.dateFrom))
      && (!dateRange.dateTo || (day && day <= dateRange.dateTo));
    return inScope && inStatus && inDateRange && (!needle || [p.name, p.group_name, p.id, p.place, p.title_part1, p.title_part2].some((value) => String(value || "").toLowerCase().includes(needle)));
  });
  const sortedProjects = sortItems(scoped, sortKey, SORT_GETTERS);
  const visibleProjects = sortedProjects.slice(eventPage * 30, (eventPage + 1) * 30);
  useEffect(() => { setEventPage(0); }, [search, scopeFilter, statusFilter, sortKey, dateField, dateRange.dateFrom, dateRange.dateTo]);
  useEffect(() => { if (tab === "sheets") markSectionSeen("/admin/sheets"); }, [tab]);

  const tabs = <ProgramTabs active={tab} showPrograms={canEvents} showSheets={canSheets} badges={{ programs: nav.events, sheets: nav.sheets }} />;
  if (tab === "sheets") return <SheetsPage onLoggedOut={onLoggedOut} leftSlot={tabs} />;
  const filtersOn = scopeFilter !== "all" || statusFilter !== "all" || dateRange.dateFrom || dateRange.dateTo;

  return (
    <div className="w-full max-w-none py-3">
      {linkChooser && (
        <ShareLinkChooser project={linkChooser} onClose={() => setLinkChooser(null)} onCopied={() => markCopied(linkChooser.id)} />
      )}
      {/* one strip, no box: tabs on the left, compact tools on the right; stays on top while the list scrolls */}
      <div className="qf-sticky-bar mb-3">
        <div className="flex flex-wrap items-center gap-2">
          {tabs}
          <div className="ml-auto flex w-full min-w-0 items-center justify-end gap-1.5 sm:w-auto">
            <LiveSearch className="min-w-0 flex-1 sm:w-60 sm:flex-none" inputClassName="h-[38px] !rounded-lg text-xs" value={search} onChange={setSearch} placeholder="প্রোগ্রাম বা গ্রুপ খুঁজুন…" delay={0} />
            <button type="button" onClick={() => setShowFilters((value) => !value)} aria-expanded={showFilters} aria-label="ফিল্টার" title="ফিল্টার"
              className={`relative flex h-[38px] flex-shrink-0 items-center gap-1.5 rounded-lg border px-2.5 text-xs font-bold transition-colors duration-150 ${showFilters || filtersOn ? "border-[#2554C7] bg-[#EEF4FF] text-[#2554C7]" : "border-[#E4E7EC] bg-white text-[#344054] hover:border-[#84ADFF]"}`}>
              <i className="ti ti-filter text-base" aria-hidden="true" /><span className="hidden lg:inline">ফিল্টার</span>
              {filtersOn && <span className="absolute -right-1 -top-1 h-2.5 w-2.5 rounded-full bg-[#2554C7] ring-2 ring-white" aria-hidden="true" />}
            </button>
            <SortDropdown value={sortKey} onChange={setSortKey} options={SORT_OPTIONS} />
            {canCreateEvent && canCreateAnywhere && (
              <button type="button" onClick={() => setCreating(true)} title="নতুন প্রোগ্রাম"
                className="flex h-[38px] flex-shrink-0 items-center gap-1 rounded-lg bg-[#2554C7] px-3 text-xs font-bold text-white transition-colors duration-150 hover:bg-[#17368F]">
                <i className="ti ti-plus text-base" aria-hidden="true" /><span className="hidden sm:inline">নতুন প্রোগ্রাম</span>
              </button>
            )}
          </div>
        </div>

        {showFilters && (
        <div className="mt-2 rounded-xl border border-[#E4E7EC] bg-white p-2.5 shadow-sm">
            <div className="flex flex-wrap gap-1.5">
              {[["all", "সব অবস্থা"], ["running", "● চলমান"], ["not_running", "চলমান নয়"], ["draft", "খসড়া"]].map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => setStatusFilter(id)}
                  className={`rounded-full px-3 py-1 text-[11px] font-bold ${statusFilter === id ? "bg-[#2554C7] text-white" : "border border-[#E4E7EC] bg-white text-[#344054] hover:border-[#2554C7]"}`}
                >
                  {label}
                </button>
              ))}
            </div>
          {showFilters && <div className="mt-2 flex flex-wrap items-end gap-3 border-t border-[#F2F4F7] pt-2">
            <label className="flex flex-col gap-1 text-[11px] font-semibold text-[#475467]">তারিখের ধরন
              <select value={dateField} onChange={(e) => setDateField(e.target.value)} className="rounded-lg border border-[#D0D5DD] bg-white px-3 py-2 text-xs outline-none focus:border-[#2554C7]">
                <option value="event_date">প্রোগ্রামের তারিখ</option>
                <option value="published_at">প্রকাশের তারিখ</option>
                <option value="created_at">তৈরির তারিখ</option>
              </select>
            </label>
            <PeriodRangeFilter className="w-full sm:w-auto" onChange={setDateRange} />
          </div>}
          {showFilters && (groupChips.length > 0 || projects.some((p) => !p.group_id)) && (
            <div className="mt-2 flex flex-wrap gap-1.5 border-t border-[#F2F4F7] pt-2">
              {[["all", "সব প্রোগ্রাম"], ["global", "🌐 সবার জন্য"], ...groupChips.map(([id, name]) => [id, `👥 ${name}`])].map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => setScopeFilter(id)}
                  className={`rounded-full px-3 py-1 text-[11px] font-bold ${scopeFilter === id ? "bg-[#2554C7] text-white" : "border border-[#E4E7EC] bg-white text-[#344054] hover:border-[#2554C7]"}`}
                >
                  {label}
                </button>
              ))}
            </div>
          )}
        </div>
        )}
      </div>

      {canCreateEvent && canCreateAnywhere && creating && (
        <form onSubmit={handleCreate} className="mb-5 flex flex-wrap gap-2 rounded-xl border border-[#E4E7EC] bg-white p-3">
          <input
            autoFocus
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            placeholder="নতুন প্রোগ্রামের নাম লিখুন"
            className="w-full min-w-0 rounded-lg border border-[#E4E7EC] px-3 py-2 text-sm outline-none focus:border-[#2554C7] sm:w-auto sm:flex-1"
          />
          <select
            value={newGroup}
            onChange={(e) => setNewGroup(e.target.value)}
            className="w-full rounded-lg border border-[#E4E7EC] bg-white px-3 py-2 text-sm outline-none focus:border-[#2554C7] sm:w-56"
            title="কারা এই প্রোগ্রাম দেখতে পাবে"
          >
            {createOptions.can_create_global && <option value="">🌐 সবার জন্য — সবাই দেখবে</option>}
            {createOptions.groups.map((g) => (
              <option key={g.id} value={g.id}>👥 {g.name} — শুধু গ্রুপের সদস্য</option>
            ))}
          </select>
          <button type="submit" className="rounded-lg bg-[#2554C7] px-4 py-2 text-xs font-bold text-white hover:bg-[#17368F]">
            তৈরি করুন
          </button>
          <button type="button" onClick={() => setCreating(false)} className="rounded-lg border border-[#D0D5DD] px-4 py-2 text-xs font-semibold text-[#344054]">
            বাতিল
          </button>
        </form>
      )}

      {error && <div className="mb-4 rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs text-[#D92D20]">{error}</div>}
      {loading && <div className="py-10 text-center text-sm text-[#667085]">লোড হচ্ছে…</div>}

      {!loading && sortedProjects.length === 0 && (
        <div className="rounded-xl border border-[#E4E7EC] bg-white py-14 text-center text-sm text-[#98A2B3]">
          {projects.length > 0 ? "নির্বাচিত ফিল্টারে কোনো প্রোগ্রাম পাওয়া যায়নি।" : isAdmin ? "এখনো কোনো প্রোগ্রাম তৈরি হয়নি।" : "আপনাকে এখনো কোনো প্রোগ্রামে অ্যাক্সেস দেওয়া হয়নি — এডমিনের সাথে যোগাযোগ করুন।"}
        </div>
      )}

      {visibleProjects.length > 0 && (
        <div className="qf-edge overflow-x-auto border-y border-[#E4E7EC] bg-white">
          {/* column headers (desktop only) */}
          <div className="hidden gap-3 border-b border-[#E4E7EC] bg-[#F5F8FF] px-3 py-2 text-[11px] font-bold text-[#475467] md:grid md:grid-cols-[36px_minmax(160px,1fr)_100px_80px_105px_75px_78px_230px]">
            <span>ক্রম</span>
            <span>প্রোগ্রাম</span>
            <span>অবস্থা</span>
            <span>প্রকাশের তারিখ</span>
            <span>কারা দেখতে পায়</span>
            <span>কত জন এন্ট্রি</span>
            <span title="ইউনিক লিংক ক্লিক — একই ডিভাইস থেকে বারবার খোলা হলে একবারই হিসাব হবে">ইউনিক ক্লিক</span>
            <span className="text-right">অ্যাকশন</span>
          </div>

          {visibleProjects.map((p, index) => {
            const statusBadge = (
              <span className="inline-flex flex-wrap items-center gap-1">
                <span className={`inline-block rounded-full px-2 py-0.5 text-[10px] font-bold ${p.published ? "bg-[#ECFDF3] text-[#027A48]" : "bg-[#F1F2F4] text-[#667085]"}`}>
                  {p.published ? "প্রকাশিত" : "খসড়া"}
                </span>
                {Number(p.device_review_pending_count || 0) > 0 && (
                  <button
                    type="button"
                    onClick={(event) => {
                      event.stopPropagation();
                      navigate(`/admin/projects/${p.id}?tab=registrations`);
                    }}
                    title="ডিভাইস অনুমতির অপেক্ষায় থাকা রেজিস্ট্রেশন দেখুন"
                    className="rounded-full bg-[#F79009] px-2 py-0.5 text-[10px] font-black text-white hover:bg-[#DC6803]"
                  >
                    অনুমতি বাকি: {Number(p.device_review_pending_count).toLocaleString()}
                  </button>
                )}
                {p.published && (
                  <span
                    className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-bold ${p.is_running ? "bg-[#EFF8FF] text-[#175CD3]" : "bg-[#FEF3F2] text-[#B42318]"}`}
                    title={p.is_running ? "রেজিস্ট্রেশন চলছে" : "প্রোগ্রামের তারিখ পেরিয়ে গেছে"}
                  >
                    {p.is_running && <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-[#2E90FA]" aria-hidden="true" />}
                    {p.is_running ? "চলমান" : "চলমান নয়"}
                  </span>
                )}
              </span>
            );
            const publishedDate = (
              <span className="text-[11px] font-semibold text-[#475467]" title={p.published_at ? formatDateTime(p.published_at) : "এখনো প্রকাশ হয়নি"}>
                {p.published_at ? formatDate(p.published_at) : "—"}
              </span>
            );
            const registrationBadge = (
              <span className="inline-flex items-center gap-1 rounded-full bg-[#EEF4FF] px-2 py-0.5 text-[10px] font-bold text-[#2554C7]" title="এই প্রোগ্রামে মোট রেজিস্ট্রেশন">
                <i className="ti ti-clipboard-check" aria-hidden="true" />
                {p.registrations_count || 0}
              </span>
            );
            const linkClickBadge = (
              <span className="inline-flex items-center gap-1 rounded-full bg-[#F0FDF4] px-2 py-0.5 text-[10px] font-bold text-[#027A48]" title="কতটি আলাদা device/browser থেকে এই প্রোগ্রামের লিংক খোলা হয়েছে">
                <i className="ti ti-link" aria-hidden="true" />
                {p.unique_link_clicks || 0}
              </span>
            );
            const groupBadge = (
              <span
                className={`inline-flex max-w-full items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-bold ${p.group_id ? "bg-[#F4F3FF] text-[#5925DC]" : "bg-[#EFF8FF] text-[#175CD3]"}`}
                title={p.group_id ? "শুধু এই গ্রুপের সদস্যরা দেখতে পায়" : "সবাই দেখতে পায়"}
              >
                <i className={`ti ${p.group_id ? "ti-users-group" : "ti-world"}`} aria-hidden="true" />
                <span className="truncate">{p.group_id ? (p.group_name || "গ্রুপ") : "সবার জন্য"}</span>
              </span>
            );

            return (
              <div
                key={p.id}
                onClick={() => navigate(`/admin/projects/${p.id}`)}
                className="cursor-pointer border-b border-[#F1F2F4] px-3 py-3 transition-all duration-200 last:border-b-0 hover:-translate-y-0.5 hover:bg-[#F5F8FF] hover:shadow-md hover:ring-1 hover:ring-inset hover:ring-[#84ADFF] focus-within:ring-2 focus-within:ring-inset focus-within:ring-[#84ADFF] md:grid md:grid-cols-[36px_minmax(160px,1fr)_100px_80px_105px_75px_78px_230px] md:items-center md:gap-3 md:py-2"
              >
                {/* ===== MOBILE CARD (md এর নিচে) ===== */}
                <div className="md:hidden">
                  {/* সারি ১: ক্রম + পুরো নাম */}
                  <div className="flex items-start gap-2.5">
                    <span className="mt-0.5 flex h-6 min-w-6 flex-shrink-0 items-center justify-center rounded-full bg-[#EEF4FF] px-1.5 font-mono text-[11px] font-bold text-[#2554C7]">
                      {eventPage * 30 + index + 1}
                    </span>
                    <div className="min-w-0 flex-1">
                      {renamingId === p.id ? (
                        <div className="flex flex-col gap-2" onClick={(e) => e.stopPropagation()}>
                          <input
                            autoFocus
                            value={renameValue}
                            onChange={(e) => setRenameValue(e.target.value)}
                            onKeyDown={(e) => {
                              if (e.key === "Enter") { e.preventDefault(); handleRenameConfirm(p.id); }
                              if (e.key === "Escape") setRenamingId(null);
                            }}
                            maxLength={200}
                            className="w-full rounded-lg border border-[#E4E7EC] px-2.5 py-2 text-sm outline-none focus:border-[#2554C7]"
                          />
                          {visibilityField(p, "w-full")}
                          <div className="flex gap-2">
                            <button onClick={() => handleRenameConfirm(p.id)} className="flex-1 rounded-lg bg-[#2554C7] px-3 py-2 text-xs font-bold text-white">সংরক্ষণ</button>
                            <button onClick={() => setRenamingId(null)} className="flex-1 rounded-lg border border-[#D0D5DD] px-3 py-2 text-xs font-semibold text-[#344054]">বাতিল</button>
                          </div>
                        </div>
                      ) : (
                        <h3>
                          <button
                            type="button"
                            onClick={(event) => { event.stopPropagation(); navigate(`/admin/projects/${p.id}`); }}
                            className="whitespace-normal break-words text-left text-[14px] font-bold leading-snug text-[#101828] hover:text-[#2554C7] hover:underline"
                          >
                            {p.name}
                          </button>
                        </h3>
                      )}
                    </div>
                  </div>

                  {/* সারি ২: অবস্থা + গ্রুপ + প্রকাশের তারিখ */}
                  <div className="mt-2 flex flex-wrap items-center gap-1.5 pl-[34px]">
                    {statusBadge}
                    {groupBadge}
                    {p.published_at && <span className="text-[10px] font-semibold text-[#667085]">প্রকাশ: {formatDate(p.published_at)}</span>}
                  </div>

                  {/* সারি ৩: কাউন্টার */}
                  <div className="mt-1.5 flex flex-wrap items-center gap-1.5 pl-[34px]">
                    {registrationBadge}
                    {linkClickBadge}
                  </div>

                  {/* সারি ৪: অ্যাকশন বাটন — পুরো প্রস্থ */}
                  <div className="mt-3 flex items-center gap-1.5 pl-[34px]">
                    <button
                      type="button"
                      onClick={(event) => { event.stopPropagation(); handleCopyUrl(p); }}
                      title={copiedId === p.id ? "URL কপি হয়েছে" : "URL কপি করুন"}
                      aria-label={`${p.name} — ${copiedId === p.id ? "URL কপি হয়েছে" : "URL কপি করুন"}`}
                      className={`flex h-9 min-w-0 flex-1 items-center justify-center gap-1 rounded-lg border px-2 text-[11px] font-bold transition-all duration-200 hover:scale-105 hover:shadow-md active:scale-95 ${
                        copiedId === p.id
                          ? "event-copy-success scale-105 border-[#75E0A7] bg-[#ECFDF3] text-[#027A48]"
                          : "border-[#E4E7EC] bg-white text-[#475467] hover:border-[#84ADFF] hover:bg-[#EEF4FF] hover:text-[#2554C7]"
                      }`}
                    >
                      <i className={`ti ${copiedId === p.id ? "ti-check" : "ti-copy"} text-sm`} aria-hidden="true" />
                      <span>URL</span>
                    </button>
                    {canRename && renamingId !== p.id && (
                      <button
                        type="button"
                        onClick={(event) => { event.stopPropagation(); setError(""); setRenamingId(p.id); setRenameValue(p.name); setRenameGroupValue(p.group_id || ""); }}
                        aria-label={`${p.name} — নাম বদলান`}
                        className="flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-lg border border-[#E4E7EC] bg-white text-[#475467] active:bg-[#EEF4FF]"
                      >
                        <EditIcon className="h-4 w-4" />
                      </button>
                    )}
                    {canDelete && (
                      <button
                        type="button"
                        onClick={(event) => { event.stopPropagation(); handleDelete(p.id, p.name); }}
                        disabled={deletingId === p.id}
                        aria-label={`${p.name} — মুছুন`}
                        className="flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-lg border border-[#E4E7EC] bg-white text-[#475467] active:bg-[#FEF3F2] disabled:opacity-50"
                      >
                        {deletingId === p.id ? <LoaderIcon className="h-4 w-4 animate-spin" /> : <TrashIcon className="h-4 w-4" />}
                      </button>
                    )}
                  </div>
                </div>

                {/* ===== DESKTOP ROW (md এবং উপরে) ===== */}
                <span className="hidden font-mono text-[11px] font-bold text-[#2554C7] md:block">{eventPage * 30 + index + 1}</span>
                <div className="hidden min-w-0 md:block">
                  {renamingId === p.id ? (
                    <div className="flex flex-wrap gap-2" onClick={(e) => e.stopPropagation()}>
                      <input
                        autoFocus
                        value={renameValue}
                        onChange={(e) => setRenameValue(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") { e.preventDefault(); handleRenameConfirm(p.id); }
                          if (e.key === "Escape") setRenamingId(null);
                        }}
                        maxLength={200}
                        className="flex-1 rounded-lg border border-[#E4E7EC] px-2.5 py-1.5 text-sm outline-none focus:border-[#2554C7]"
                      />
                      {visibilityField(p, "w-48")}
                      <button onClick={() => handleRenameConfirm(p.id)} className="rounded-lg bg-[#2554C7] px-3 py-1.5 text-xs font-bold text-white">সংরক্ষণ</button>
                      <button onClick={() => setRenamingId(null)} className="rounded-lg border border-[#D0D5DD] px-3 py-1.5 text-xs font-semibold text-[#344054]">বাতিল</button>
                    </div>
                  ) : (
                    <button
                      type="button"
                      onClick={() => navigate(`/admin/projects/${p.id}`)}
                      title={p.name}
                      className="max-w-full truncate text-left text-[13.5px] font-bold text-[#101828] hover:text-[#2554C7] hover:underline"
                    >
                      {p.name}
                    </button>
                  )}
                </div>
                <div className="hidden md:block">{statusBadge}</div>
                <div className="hidden md:block">{publishedDate}</div>
                <div className="hidden min-w-0 md:block">{groupBadge}</div>
                <div className="hidden md:block">{registrationBadge}</div>
                <div className="hidden md:block">{linkClickBadge}</div>
                <div className="hidden items-center justify-end gap-1.5 md:flex">
                  <button
                    type="button"
                    onClick={(event) => { event.stopPropagation(); handleCopyUrl(p); }}
                    title={copiedId === p.id ? "URL কপি হয়েছে" : "Event URL কপি করুন"}
                    aria-label={`${p.name} — ${copiedId === p.id ? "URL কপি হয়েছে" : "URL কপি করুন"}`}
                    className={`flex h-8 w-[78px] items-center justify-center gap-1 rounded-lg border px-2 text-[10px] font-bold transition-all duration-200 hover:scale-105 hover:shadow-md active:scale-95 ${
                      copiedId === p.id
                        ? "event-copy-success scale-105 border-[#75E0A7] bg-[#ECFDF3] text-[#027A48]"
                        : "border-[#E4E7EC] bg-white text-[#475467] hover:border-[#84ADFF] hover:bg-[#EEF4FF] hover:text-[#2554C7]"
                    }`}
                  >
                    <i className={`ti ${copiedId === p.id ? "ti-check" : "ti-copy"} text-sm`} aria-hidden="true" />
                    <span>URL</span>
                  </button>
                  {canRename && renamingId !== p.id && (
                    <button
                      type="button"
                      onClick={(event) => { event.stopPropagation(); setError(""); setRenamingId(p.id); setRenameValue(p.name); setRenameGroupValue(p.group_id || ""); }}
                      title="নাম বদলান (সম্পাদনা)"
                      aria-label={`${p.name} — নাম বদলান`}
                      className="flex h-8 w-8 items-center justify-center rounded-lg border border-[#E4E7EC] bg-white text-[#475467] transition-colors hover:border-[#2554C7] hover:bg-[#EEF4FF] hover:text-[#2554C7]"
                    >
                      <EditIcon className="h-4 w-4" />
                    </button>
                  )}
                  {canDelete && (
                    <button
                      type="button"
                      onClick={(event) => { event.stopPropagation(); handleDelete(p.id, p.name); }}
                      disabled={deletingId === p.id}
                      title="মুছুন"
                      aria-label={`${p.name} — মুছুন`}
                      className="flex h-8 w-8 items-center justify-center rounded-lg border border-[#E4E7EC] bg-white text-[#475467] transition-colors hover:border-[#FDA29B] hover:bg-[#FEF3F2] hover:text-[#D92D20] disabled:opacity-50"
                    >
                      {deletingId === p.id ? <LoaderIcon className="h-4 w-4 animate-spin" /> : <TrashIcon className="h-4 w-4" />}
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
      {sortedProjects.length > 30 && (
        <div className="mt-3 flex flex-wrap items-center justify-end gap-2">
          <span className="mr-auto text-xs text-[#667085]">{eventPage * 30 + 1}–{Math.min(sortedProjects.length, (eventPage + 1) * 30)} / মোট <b className="text-[#101828]">{sortedProjects.length}</b>টি প্রোগ্রাম</span>
          <button disabled={eventPage === 0} onClick={() => setEventPage((value) => Math.max(0, value - 1))} className="rounded-lg bg-[#039855] px-3 py-1.5 text-xs font-bold text-white disabled:bg-slate-100 disabled:text-slate-400">‹ আগের</button>
          <span className="text-xs font-bold text-slate-600">পেজ {eventPage + 1} / {Math.max(1, Math.ceil(sortedProjects.length / 30))}</span>
          <button disabled={(eventPage + 1) * 30 >= sortedProjects.length} onClick={() => setEventPage((value) => value + 1)} className="rounded-lg bg-[#039855] px-3 py-1.5 text-xs font-bold text-white disabled:bg-slate-100 disabled:text-slate-400">পরের ›</button>
        </div>
      )}

    </div>
  );
}