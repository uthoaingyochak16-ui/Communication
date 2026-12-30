// frontend/src/pages/admin/TasksPage.jsx
import useUrlState from "../../hooks/useUrlState.js";
import useSavedSort from "../../hooks/useSavedSort.js";
import useKeptState, { readKept } from "../../hooks/useKeptState.js";
import { sortChoices } from "../../utils/sortOptions.js";
import { Fragment, useEffect, useState, useCallback } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { getTaskCounts, listTaskProgress, listTasks, listGroupMembers, getTaskHistory, createManualLead, editManualLead, updateTask, setUserLimits, bulkDeleteTasks, bulkAssignTasks, getExecutiveWorkload, checkManualLeadDuplicate, getManualEntrySummary } from "../../api/guest";
import usePagedList from "../../hooks/usePagedList.js";
import useDebounced from "../../hooks/useDebounced.js";
import LiveSearch from "../../components/LiveSearch.jsx";
import PhoneTabBar from "../../components/PhoneTabBar.jsx";
import { TaskPhoneRow } from "./tasks/TaskPhone.jsx";
import Pager, { formatTotal } from "../../components/Pager.jsx";
import LeadFormModal from "../../components/LeadFormModal.jsx";
import DraggableFab from "../../components/DraggableFab.jsx";

const TASK_PAGE = 30;
import ExecutivePicker from "../../components/CommunicatorPicker.jsx";
import LimitReachedModal from "../../components/LimitReachedModal.jsx";
import SortDropdown from "../../components/SortDropdown.jsx";
import { useRealtimeRefresh } from "../../realtime/RealtimeContext.jsx";
import { arrangeDataEntries } from "../../utils/dataArrangement.js";
import ProfileAvatar from "../../components/ProfileAvatar.jsx";
import AutoAssignedBadge from "../../components/AutoAssignedBadge.jsx";
import { EMAIL_HINT, PHONE_HINT, isValidEmail, isValidPhone } from "../../utils/contactValidation.js";
import ContactInput from "../../components/ContactInput.jsx";
import ListScrollArea from "../../components/ListScrollArea.jsx";
import PeriodRangeFilter from "../../components/PeriodRangeFilter.jsx";
import { GuestPicker, RelationPair } from "../../components/FamilyLinks.jsx";
import FilterPopover from "../../components/FilterPopover.jsx";
import useStages from "../../hooks/useStages.js";
import DateInput from "../../components/DateInput.jsx";
import usePermissions from "../../hooks/usePermissions.js";
import useOverflowTooltip from "../../components/useOverflowTooltip.jsx";
import {
  TrashIcon,
} from "../../components/Icons.jsx";
import { dhakaDateParts, formatDate, formatDateTime } from "../../utils/format.js";
import { localDate } from "../../utils/localTime.js";
import { STAGE_COLORS, DEFAULT_STAGE_COLOR } from "../../utils/stageColors.js";

const emptyForm = {
  assigned_to: "",
  group_id: "",
  data: { full_name: "", email: "", mobile: "", age: "", profession: "", location: "", remarks: "" },
};
const MANUAL_LEAD_DRAFT = "qf_manual_lead_draft_v1";

function readManualLeadDraft() {
  try { return JSON.parse(localStorage.getItem(MANUAL_LEAD_DRAFT) || "null"); } catch { return null; }
}
function clearManualLeadDraft() {
  try { localStorage.removeItem(MANUAL_LEAD_DRAFT); } catch { /* storage blocked */ }
}
const PROFESSION_OPTIONS = ["Student", "Teacher", "Doctor", "Engineer", "Lawyer", "Officer", "Police", "Banker", "Scientist", "Accountant", "Artist", "Journalist", "Businessman", "Housewife", "Retiree", "Other"];
// Bangla labels for the profession values above (the saved value stays English)
const PROFESSION_LABELS = {
  Student: "শিক্ষার্থী", Teacher: "শিক্ষক", Doctor: "ডাক্তার", Engineer: "ইঞ্জিনিয়ার", Lawyer: "আইনজীবী",
  Officer: "কর্মকর্তা", Police: "পুলিশ", Banker: "ব্যাংকার", Scientist: "বিজ্ঞানী", Accountant: "হিসাবরক্ষক",
  Artist: "শিল্পী", Journalist: "সাংবাদিক", Businessman: "ব্যবসায়ী", Housewife: "গৃহিণী", Retiree: "অবসরপ্রাপ্ত", Other: "অন্যান্য",
};
const SORT_OPTIONS = sortChoices({ name: "customer" });

const STAGE_ROW_COLORS = {
  Interested: "border-l-4 border-l-sky-600 bg-sky-200/80 hover:bg-sky-300/80",
  Dropped: "border-l-4 border-l-rose-600 bg-rose-200/80 hover:bg-rose-300/80",
  Counselling: "border-l-4 border-l-amber-600 bg-amber-200/80 hover:bg-amber-300/80",
  Associate: "border-l-4 border-l-violet-600 bg-violet-200/80 hover:bg-violet-300/80",
  "Course Acc": "border-l-4 border-l-indigo-600 bg-indigo-200/80 hover:bg-indigo-300/80",
  "Potential Batch": "border-l-4 border-l-teal-600 bg-teal-200/80 hover:bg-teal-300/80",
  QG: "border-l-4 border-l-emerald-600 bg-emerald-200/80 hover:bg-emerald-300/80",
  Quantier: "border-l-4 border-l-green-600 bg-green-200/80 hover:bg-green-300/80",
  QPM: "border-l-4 border-l-fuchsia-600 bg-fuchsia-200/80 hover:bg-fuchsia-300/80",
  Ardentiar: "border-l-4 border-l-orange-600 bg-orange-200/80 hover:bg-orange-300/80",
  Organier: "border-l-4 border-l-cyan-600 bg-cyan-200/80 hover:bg-cyan-300/80",
  Foreigner: "border-l-4 border-l-lime-600 bg-lime-200/80 hover:bg-lime-300/80",
};
// Border-left-only variant of STAGE_ROW_COLORS, used for the mobile card accent strip
// (mobile cards already carry their own background/hover treatment).

// Completed and follow-up tasks always have their own colour (the stage still
// shows in its badge), so they never blend in with the stage-coloured new leads.
const KIND_ROW = {
  completed: "border-l-4 border-l-[#079455] bg-[#DCFAE6] hover:bg-[#ABEFC6]",
  followup: "border-l-4 border-l-[#6938EF] bg-[#EBE9FE] hover:bg-[#D9D6FE]",
};
const KIND_AVATAR = { completed: "bg-[#079455]", followup: "bg-[#6938EF]" };

function taskKind(t) {
  if (t.status === "completed") return "completed";
  if (t.followup_id || t.task_kind === "FOLLOWUP") return "followup";
  return "";
}

function toDateInput(iso) { return iso ? iso.slice(0, 10) : ""; }
function todayDateInput() { return localDate(); }
function normalizeDataKey(key) {
  return String(key || "").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "");
}
function taskDataValue(task, ...aliases) {
  const data = task.registration_data || {};
  const labels = data.manual_field_labels || {};
  const entries = Object.entries(data)
    .filter(([key, value]) => key !== "manual_field_labels" && value !== "" && value != null);
  const values = new Map(
    entries.flatMap(([key, value]) => [
      [normalizeDataKey(key), value],
      ...(labels[key] ? [[normalizeDataKey(labels[key]), value]] : []),
    ]),
  );
  for (const alias of aliases) {
    const normalizedAlias = normalizeDataKey(alias);
    const value = values.get(normalizedAlias)
      ?? [...values.entries()].find(([key]) => key.includes(normalizedAlias))?.[1];
    if (value !== "" && value != null) return value;
  }
  return "";
}
function ageFromDateOfBirth(value) {
  if (!value) return "";
  const text = String(value).trim();
  const match = text.match(/^(\d{1,2})[/](\d{1,2})[/](\d{4})$/);
  const birthDate = dhakaDateParts(match ? `${match[3]}-${match[2].padStart(2, "0")}-${match[1].padStart(2, "0")}` : text);
  const today = dhakaDateParts(new Date());
  if (!birthDate || !today) return "";
  let age = today.year - birthDate.year;
  const birthdayPending = today.month < birthDate.month
    || (today.month === birthDate.month && today.day < birthDate.day);
  if (birthdayPending) age -= 1;
  return age >= 0 && age <= 130 ? age : "";
}

function taskSummary(task) {
  const suppliedAge = task.age ?? taskDataValue(task, "age", "guest_age", "বয়স", "বয়স");
  const dateOfBirth = taskDataValue(task, "date_of_birth", "dob", "birth_date", "জন্ম তারিখ");
  const remarks = task.executive_remarks
    || task.customer_problem
    || taskDataValue(task, "executive_remarks", "consultant_remarks", "remarks", "remark", "মন্তব্য", "customer_problem", "problem", "remarks_problem", "সমস্যা")
    || task.lead_note;
  return {
    mobile: taskDataValue(task, "mobile", "phone", "phone_number"),
    age: suppliedAge !== "" && suppliedAge != null ? suppliedAge : ageFromDateOfBirth(dateOfBirth),
    profession: task.profession || taskDataValue(task, "profession", "occupation", "পেশা"),
    remarks,
  };
}

export default function TasksPage({ currentUser, onLoggedOut }) {
  const { can: canDo, isSuperAdmin } = usePermissions(currentUser);
  // "admin view" of Tasks (all tasks, New Leads, assignee column) = legacy admins,
  // Super Admins and anyone with "Assign tasks" — the backend shows them every task too
  // each piece of the admin view has its own permission (Settings → Roles)
  const canAssign = canDo("tasks.assign");
  const isAdmin = canDo("tasks.view_all") || canAssign;
  const canMarkImportant = canDo("tasks.mark_important");
  const canSetLimits = canDo("users.set_limits");
  // bulk actions: legacy admins always; others by the fine-grained permissions
  const canBulkDelete = isAdmin || canDo("tasks.delete");
  const canSelect = canAssign || canBulkDelete;
  const canManualLeadEntry = canDo("tasks.manual_entry");
  const manualEntryMemberships = (currentUser?.memberships || [])
    .filter((membership) => membership.effective_permissions?.includes("tasks.manual_entry"))
    .sort((a, b) => a.group_id.localeCompare(b.group_id));
  const [manualEditing, setManualEditing] = useState(null);
  // a cut cell shows its full text on hover
  const cellTooltip = useOverflowTooltip();
  // every lead (program, manual, social, partner): the person who entered it, Super Admin or admin (server checks too)
  const canEditEntry = (task) => Boolean(task.customer_id) && (isAdmin || (task.lead_entered_by && task.lead_entered_by === currentUser.id));
  const [leadEditing, setLeadEditing] = useState(null);
  const openLeadEdit = (task) => (Object.keys(task.manual_entry_data || {}).length > 0 ? setManualEditing(task) : setLeadEditing(task));
  const [executives, setExecutives] = useState([]);
  const [workload, setWorkload] = useState([]);
  const [error, setError] = useState("");
  const [initialManualDraft] = useState(() => readManualLeadDraft());
  // open only on an explicit action (the "+ লিড এন্ট্রি"/dock button, or /admin/tasks?newlead=1) — a saved draft prefills
  // the form when opened but never auto-opens it; strip the param so a refresh does not reopen it
  const [creating, setCreating] = useState(() => new URLSearchParams(window.location.search).get("newlead") === "1");
  useEffect(() => {
    const u = new URL(window.location.href);
    if (u.searchParams.has("newlead")) { u.searchParams.delete("newlead"); window.history.replaceState(null, "", u.pathname + u.search); }
  }, []);
  const [form, setForm] = useState(() => initialManualDraft?.form || emptyForm);
  const [manualAssignees, setManualAssignees] = useState([]);
  const [manualAssigneesLoading, setManualAssigneesLoading] = useState(false);
  const [manualAssigneesError, setManualAssigneesError] = useState("");
  const [customFields, setCustomFields] = useState(() => initialManualDraft?.customFields || []);
  const [leadSubmitting, setLeadSubmitting] = useState(false);
  // optional family link of the new lead: relation = what the existing guest is to the lead, reverse = the other way
  const [family, setFamily] = useState({ member: null, relation: "", reverse: "" });
  // tab / scope: in the link; without one (back from a profile via the menu) the last used one (useKeptState)
  const defaultTab = isAdmin ? "unassigned" : currentUser?.role === "user" ? "all" : "pending";
  const [tab, setTab] = useUrlState("tab", readKept("tasks-tab", currentUser?.id, defaultTab));
  const [taskScope, setTaskScope] = useUrlState("scope", readKept("tasks-scope", currentUser?.id, "all"), ["all", "own"]);
  useEffect(() => {
    try {
      sessionStorage.setItem(`qf-filter:tasks-tab:${currentUser?.id || "me"}`, JSON.stringify(tab));
      sessionStorage.setItem(`qf-filter:tasks-scope:${currentUser?.id || "me"}`, JSON.stringify(taskScope));
    } catch { /* storage blocked */ }
  }, [tab, taskScope, currentUser?.id]);
  const [selected, setSelected] = useState(new Set());
  // সাজান: stays as the person last chose it (reload / filter reset never changes it)
  const [sortKey, setSortKey] = useSavedSort("tasks", "date:desc", SORT_OPTIONS.map((o) => o.value), currentUser?.id);
  const [searchParams] = useSearchParams();
  // search + filters stay when a profile is opened and the person comes back (useKeptState)
  const [searchQuery, setSearchQuery] = useKeptState("tasks-q", currentUser?.id, "", searchParams.get("q"));
  // a notification link (…/tasks?tab=…&q=…) opened while this page is already open
  const urlQ = searchParams.get("q");
  useEffect(() => { if (urlQ != null) setSearchQuery(urlQ); }, [urlQ]);
  useEffect(() => {
    if (isAdmin && taskScope === "own" && tab === "unassigned") setTab("all");
    if (isAdmin && taskScope === "all" && tab === "progress") setTab("pending");
  }, [isAdmin, taskScope, tab, setTab]);
  // communicator: the "all" / "unassigned" tabs do not exist (an old link with ?tab=all opens বাকি)
  const isCommunicatorView = !isAdmin && currentUser?.role !== "user";
  useEffect(() => {
    if (isCommunicatorView && (tab === "all" || tab === "unassigned")) setTab("pending");
  }, [isCommunicatorView, tab, setTab]);
  const navigate = useNavigate();
  const [entryDateRange, setEntryDateRange] = useKeptState("tasks-dates", currentUser?.id, { dateFrom: "", dateTo: "" });
  const [entryUser, setEntryUser] = useKeptState("tasks-entry-user", currentUser?.id, "");
  // "" = all, "__none__" = no stage yet; ?stage=… (the AI chat opens the page with its filter set)
  const [stageFilter, setStageFilter] = useKeptState("tasks-stage", currentUser?.id, "", searchParams.get("stage"));
  const urlStage = searchParams.get("stage");
  useEffect(() => { if (urlStage != null) setStageFilter(urlStage); }, [urlStage]);
  const { stages: stageOptions } = useStages();
  const [onlyImportant, setOnlyImportant] = useState(false);
  const [showLimits, setShowLimits] = useState(false);
  const [limitNotice, setLimitNotice] = useState("");
  const [taskDetail, setTaskDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false);
  const [bulkDeleting, setBulkDeleting] = useState(false);
  const [periodKey, setPeriodKey] = useState(0);
  const [tabCounts, setTabCounts] = useState(null);
  const [duplicateMatches, setDuplicateMatches] = useState([]); // live check while typing
  const [duplicateBlocked, setDuplicateBlocked] = useState(false); // server said "already exists" on save
  const [recentLead, setRecentLead] = useState(null); // same guest entered within 7 days: hard block, shows the old entry
  const [entrySummary, setEntrySummary] = useState(null);
  const q = useDebounced(searchQuery.trim(), 150);
  const dupMobile = useDebounced(form.data.mobile.trim(), 450);
  const dupEmail = useDebounced(form.data.email.trim(), 450);
  const manualGroupId = isSuperAdmin ? "" : (manualEntryMemberships[0]?.group_id || "");

  useEffect(() => {
    if (!creating || !canManualLeadEntry) {
      setManualAssignees([]);
      setManualAssigneesError("");
      setManualAssigneesLoading(false);
      return undefined;
    }
    if (isSuperAdmin) {
      setManualAssignees(executives.map((member) => ({
        user_id: member.id,
        name: member.name,
        role_name: member.role_name,
      })));
      setManualAssigneesError("");
      setManualAssigneesLoading(false);
      return undefined;
    }
    if (!manualGroupId) {
      setManualAssignees([]);
      setManualAssigneesError("");
      setManualAssigneesLoading(false);
      return undefined;
    }
    let active = true;
    setManualAssigneesLoading(true);
    setManualAssigneesError("");
    listGroupMembers(manualGroupId)
      .then((response) => { if (active) setManualAssignees(response.data); })
      .catch(() => { if (active) setManualAssigneesError("গ্রুপের সদস্যদের তালিকা লোড করা যায়নি।"); })
      .finally(() => { if (active) setManualAssigneesLoading(false); });
    return () => { active = false; };
  }, [creating, canManualLeadEntry, executives, isSuperAdmin, manualGroupId]);

  useEffect(() => {
    const hasValue = Boolean(
      form.group_id || form.assigned_to
      || Object.values(form.data || {}).some((value) => String(value || "").trim())
      || customFields.some((field) => String(field.label || "").trim() || String(field.value || "").trim()),
    );
    try {
      if (hasValue) localStorage.setItem(MANUAL_LEAD_DRAFT, JSON.stringify({ form, customFields }));
      else clearManualLeadDraft();
    } catch { /* storage full / blocked */ }
  }, [form, customFields]);

  // The server filters by tab/search/date and sends one complete page at a
  // time.  Loading the 30-row page once is faster overall than first loading
  // a tiny preview and immediately requesting the same page again.
  const list = usePagedList(
    (cursor, request = {}) => (tab === "progress" ? listTaskProgress({
      q, limit: request.limit || TASK_PAGE, cursor,
      date_from: entryDateRange.dateFrom || undefined,
      date_to: entryDateRange.dateTo || undefined,
    }) : listTasks({
      tab, q, sort: sortKey, limit: request.limit || TASK_PAGE, cursor,
      scope: isAdmin ? taskScope : undefined,
      date_from: entryDateRange.dateFrom || undefined,
      date_to: entryDateRange.dateTo || undefined,
      // "নিজের এন্ট্রি" (own) is always this person's entries; the "entered by" filter is for ইউজার এন্ট্রি
      created_by: isAdmin && taskScope === "own" ? undefined : entryUser || undefined,
      stage: stageFilter || undefined,
      important: onlyImportant || undefined,
    })),
    [tab, q, sortKey, taskScope, isAdmin, entryDateRange.dateFrom, entryDateRange.dateTo, entryUser, stageFilter, onlyImportant],
    {
      persistKey: `tasks-v4:${tab}:${q}:${sortKey}:${isAdmin ? taskScope : "default"}:${entryDateRange.dateFrom}:${entryDateRange.dateTo}:${entryUser}:${stageFilter}:${onlyImportant ? 1 : ""}`,
      pageSize: TASK_PAGE,
    },
  );
  const tasks = list.rows;
  const setTasks = list.updateRows;
  const refreshCounts = useCallback(() => {
    getTaskCounts(isAdmin ? { scope: taskScope } : {}).then((r) => setTabCounts(r.data)).catch(() => {});
  }, [isAdmin, taskScope]);

  // C1: duplicate check while the manual-lead form is being filled
  useEffect(() => {
    setDuplicateBlocked(false);
    setRecentLead(null);
    if (!creating || (!isValidPhone(dupMobile) && !(dupEmail && isValidEmail(dupEmail)))) {
      setDuplicateMatches([]);
      return undefined;
    }
    let cancelled = false;
    checkManualLeadDuplicate({ mobile: isValidPhone(dupMobile) ? dupMobile : "", email: dupEmail && isValidEmail(dupEmail) ? dupEmail : "" })
      .then((res) => { if (!cancelled) setDuplicateMatches(res.data.matches || []); })
      .catch(() => { if (!cancelled) setDuplicateMatches([]); });
    return () => { cancelled = true; };
  }, [creating, dupMobile, dupEmail]);

  // C2: who entered how many leads by hand (ইউজার এন্ট্রি tab)
  const isEntriesTab = tab === "data_entries";
  const refreshEntrySummary = useCallback(() => {
    if (!isAdmin) return;
    // The entered-by filter uses the complete user list, independent of list filters.
    getManualEntrySummary()
      .then((res) => setEntrySummary(res.data))
      .catch(() => setEntrySummary(null));
  }, [isAdmin]);
  useEffect(() => { refreshEntrySummary(); }, [refreshEntrySummary]);

  const loadSummaries = useCallback(() => {
    refreshCounts();
    refreshEntrySummary();
    if (!canAssign) return;
    getExecutiveWorkload()
      .then((response) => {
        setExecutives(response.data.map((item) => ({ id: item.user_id, name: item.name, role: "executive", is_admin: Boolean(item.is_admin), role_name: item.role_name || "", is_active: true, daily_task_limit: item.daily_task_limit })));
        setWorkload(response.data);
      })
      .catch((err) => { if (err.response?.status === 401) onLoggedOut(); else setError("লোড করা যায়নি।"); });
  }, [canAssign, onLoggedOut, refreshCounts, refreshEntrySummary]);
  useEffect(() => {
    if (list.hasLoaded) loadSummaries();
  }, [list.hasLoaded, loadSummaries]);
  // Realtime events and the background poll (every ~10 s) refresh the page the
  // user is on — they used to call refreshFirst(), which threw the user from
  // page 3 back to page 1 on every tick.
  const reloadCurrentPage = list.reload;
  const load = useCallback(() => {
    Promise.resolve(reloadCurrentPage()).then(loadSummaries);
  }, [reloadCurrentPage, loadSummaries]);
  useRealtimeRefresh(["tasks", "customers", "registrations", "users", "projects"], load);

  async function handleCreate(e, { allowDuplicate = false } = {}) {
    e?.preventDefault?.();
    if (!form.data.full_name.trim()) return setError('"নাম" ফিল্ডটি আবশ্যক।');
    if (!form.data.mobile.trim()) return setError('"মোবাইল নম্বর" ফিল্ডটি আবশ্যক।');
    if (!isValidPhone(form.data.mobile)) return setError(`মোবাইল নম্বর — ${PHONE_HINT}`);
    if (form.data.email.trim() && !isValidEmail(form.data.email)) return setError(`ইমেইল — ${EMAIL_HINT}`);
    setLeadSubmitting(true);
    setError("");
    try {
      const extraData = {};
      const manualFieldLabels = {};
      customFields.forEach((field, index) => {
        const label = field.label.trim();
        if (!label) return;
        const baseKey = label.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "") || `custom_field_${index + 1}`;
        let key = baseKey;
        let suffix = 2;
        while (key in extraData || key in form.data) key = `${baseKey}_${suffix++}`;
        extraData[key] = field.value;
        manualFieldLabels[key] = label;
      });
      const res = await createManualLead({
        data: { ...form.data, ...extraData, manual_field_labels: manualFieldLabels },
        assigned_to: form.assigned_to || null,
        ...(manualGroupId ? { group_id: manualGroupId } : {}),
        ...(allowDuplicate ? { allow_duplicate: true } : {}),
        ...(family.member ? { family_member_id: family.member.id, family_relation: family.relation, family_reverse_relation: family.reverse } : {}),
      });
      setTasks((tasks) => [res.data, ...tasks]);
      if (!isAdmin && currentUser.role !== "user") setTab("data_entries");
      refreshCounts();
      setForm(emptyForm);
      setFamily({ member: null, relation: "", reverse: "" });
      setCustomFields([]);
      clearManualLeadDraft();
      setCreating(false);
      setDuplicateMatches([]);
      setDuplicateBlocked(false);
      setRecentLead(null);
      refreshEntrySummary();
    } catch (requestError) {
      const detail = requestError.response?.data?.detail;
      if (requestError.response?.status === 409 && detail?.code === "recent_lead") {
        setRecentLead(detail.lead || { message: detail.message });
        setDuplicateMatches([]);
        setDuplicateBlocked(false);
      } else if (requestError.response?.status === 409 && detail?.code === "duplicate_lead") {
        setDuplicateMatches(detail.matches || []);
        setDuplicateBlocked(true);
      } else {
        setError(typeof detail === "string" ? detail : "ম্যানুয়াল লিড তৈরি করা যায়নি।");
      }
    } finally {
      setLeadSubmitting(false);
    }
  }

  async function toggleStatus(task) {
    const res = await updateTask(task.id, { status: task.status === "completed" ? "pending" : "completed" });
    setTasks((list) => list.map((t) => (t.id === task.id ? res.data : t)));
  }

  async function handleAssign(task, execId) {
    try {
      const res = await updateTask(task.id, { assigned_to: execId });
      setTasks((list) => list.map((t) => (t.id === task.id ? res.data : t)));
      const w = await getExecutiveWorkload(); setWorkload(w.data);
    } catch (requestError) {
      const detail = requestError.response?.data?.detail || (execId ? "করণীয় এসাইন করা যায়নি।" : "করণীয় আনঅ্যাসাইন করা যায়নি।");
      if (/limit|পূর্ণ হয়েছে/i.test(detail)) setLimitNotice(detail);
      else setError(detail);
    }
  }

  async function toggleMostImportant(task) {
    const nextValue = !task.is_most_important;
    // Update only the priority flag.  Replacing the list row with the PATCH
    // response used to inject the full registration payload here, which made
    // remarks appear as an unrelated side effect of clicking the star.
    setTasks((list) => list.map((item) => (
      item.id === task.id ? { ...item, is_most_important: nextValue } : item
    )));
    try {
      const res = await updateTask(task.id, { is_most_important: nextValue });
      setTasks((list) => list.map((item) => (
        item.id === task.id
          ? { ...item, is_most_important: Boolean(res.data.is_most_important) }
          : item
      )));
    } catch (requestError) {
      setTasks((list) => list.map((item) => (
        item.id === task.id ? { ...item, is_most_important: Boolean(task.is_most_important) } : item
      )));
      setError(requestError.response?.data?.detail || "গুরুত্বপূর্ণ চিহ্ন পরিবর্তন করা যায়নি।");
    }
  }

  async function handleBulkAssign(execId) {
    const ids = [...selected];
    try {
      const res = await bulkAssignTasks(ids, execId);
      const map = new Map(res.data.map((t) => [t.id, t]));
      setTasks((list) => list.map((t) => map.get(t.id) || t));
      setSelected(new Set());
      const w = await getExecutiveWorkload(); setWorkload(w.data);
    } catch (requestError) {
      const detail = requestError.response?.data?.detail || "করণীয় এসাইন করা যায়নি।";
      if (/limit|পূর্ণ হয়েছে/i.test(detail)) setLimitNotice(detail);
      else setError(detail);
    }
  }

  async function handleBulkDelete() {
    const ids = [...selected];
    if (!ids.length) return;
    setBulkDeleting(true);
    setError("");
    try {
      await bulkDeleteTasks(ids);
      const deletedIds = new Set(ids);
      setTasks((list) => list.filter((task) => !deletedIds.has(task.id)));
      refreshCounts();
      setSelected(new Set());
      setShowDeleteConfirm(false);
    } catch (requestError) {
      setError(requestError.response?.data?.detail || "নির্বাচিত করণীয় মুছে ফেলা যায়নি।");
    } finally {
      setBulkDeleting(false);
    }
  }

  // Group permissions can differ from the legacy account role string.
  function openTask(task) {
    if (task.customer_id && canDo("guests.view")) {
      navigate(`/admin/customers/${task.customer_id}?tab=history&task=${task.id}`);
      return;
    }
    openReadOnlyDetails(task);
  }

  async function openReadOnlyDetails(task) {
    setDetailLoading(true);
    setError("");
    try {
      const response = await getTaskHistory(task.id);
      setTaskDetail({ task, ...response.data });
    } catch (requestError) {
      setError(requestError.response?.data?.detail || "করণীয়ের বিস্তারিত লোড করা যায়নি।");
    } finally {
      setDetailLoading(false);
    }
  }

  function toggleSelect(id) {
    setSelected((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  }
  function changeTaskScope(scope) {
    setTaskScope(scope);
    setSelected(new Set());
    if (scope === "own" && tab === "unassigned") setTab("all");
  }
  function toggleSelectAll(ids) {
    setSelected((s) => (s.size === ids.length ? new Set() : new Set(ids)));
  }
  // ── phone (design 1): tab bar, one-tap chips, ticking only when asked; a task opens its profile / details directly ──
  const canCall = canDo("calls.make");
  const [picking, setPicking] = useState(false);
  const selecting = canSelect && (picking || tab === "unassigned");
  const today = todayDateInput();
  const yesterday = localDate(new Date(Date.now() - 86400000));
  function pickDates(dateFrom, dateTo) {
    setEntryDateRange({ dateFrom, dateTo });
    setPeriodKey((k) => k + 1);
  }
  const isToday = entryDateRange.dateFrom === today && entryDateRange.dateTo === today;
  const isLate = !entryDateRange.dateFrom && entryDateRange.dateTo === yesterday;
  const noDates = !entryDateRange.dateFrom && !entryDateRange.dateTo;
  const lateCount = tabCounts?.followups_overdue || 0;
  const phoneChips = [
    ...(tab === "followups" ? [
      { label: "আজ", on: noDates || isToday, pick: () => pickDates("", "") },
      { label: `সময় পার${lateCount ? ` ${lateCount}` : ""}`, red: lateCount > 0, on: isLate, pick: () => pickDates("", yesterday) },
    ] : [
      { label: "সব", on: noDates && !onlyImportant, pick: () => { pickDates("", ""); setOnlyImportant(false); } },
      { label: tab === "completed" ? "আজ সম্পন্ন" : "আজ এসেছে", on: isToday, pick: () => (isToday ? pickDates("", "") : pickDates(today, today)) },
    ]),
    { label: "গুরুত্বপূর্ণ", on: onlyImportant, pick: () => setOnlyImportant((v) => !v) },
  ];
  function changePhoneTab(k) {
    if (isLate) pickDates("", ""); // "সময় পার" belongs to the follow-ups only
    setTab(k);
    setSelected(new Set());
    setPicking(false);
    if (k !== "data_entries") setEntryUser("");
  }
  // rows are already filtered + sorted by the server (see usePagedList above)
  const isProgressTab = tab === "progress";
  const visible = isProgressTab ? [] : tasks;
  const listLoading = list.loading;
  const allIds = visible.map((t) => t.id);
  const allSelected = selected.size === allIds.length && allIds.length > 0;
  const showLeadSummary = tab === "unassigned";
  const isDataEntriesTab = isAdmin && tab === "data_entries";

  const activeFilterCount =
    (entryDateRange.dateFrom || entryDateRange.dateTo ? 1 : 0) +
    (entryUser && !(isAdmin && taskScope === "own") ? 1 : 0) +
    (stageFilter ? 1 : 0);

  function resetFilters() {
    setEntryUser("");
    setStageFilter("");
    setOnlyImportant(false);
    setEntryDateRange({ dateFrom: "", dateTo: "" });
    setPeriodKey((k) => k + 1); // remounts PeriodRangeFilter so its own state resets too
  }

  // compact columns (user, 19 Dec 2026: "side scroll kora lagcha ... boro cell gulor full data dekhano lagbe na"): the
  // weights share the list's width; a long text is cut with "…" (full text on mouse hover, the row opens the task).
  // The list scrolls sideways only below ~70 % of the weights' sum (a very narrow window).
  const taskCols = [
    58, ...(canSelect ? [44] : []), 160, ...(showLeadSummary ? [40, 86] : []), 130, 100, 104,
    ...(isAdmin ? [100] : []), ...(isDataEntriesTab ? [96] : []), 120, 58,
  ];
  const taskColsSum = taskCols.reduce((sum, w) => sum + w, 0);
  const taskColsMin = Math.max(640, Math.round(taskColsSum * 0.7));

  const taskColumnWidths = showLeadSummary
    ? { customer: "w-[18%]", program: "w-[10%]", stage: "w-[8%]", assignee: "w-[11%]", created: "w-[14%]", actions: "w-[10%]" }
    : isDataEntriesTab
      ? { customer: "w-[22%]", program: "w-[11%]", stage: "w-[8%]", assignee: "w-[12%]", created: "w-[23%]", actions: "w-[12%]" }
      : isAdmin
        ? { customer: "w-[28%]", program: "w-[14%]", stage: "w-[9%]", assignee: "w-[14%]", created: "w-[23%]", actions: "w-[12%]" }
        : { customer: "w-[38%]", program: "w-[18%]", stage: "w-[14%]", assignee: "", created: "w-[18%]", actions: "w-[12%]" };

  // with a search / filter on, the open tab shows how many tasks match (like Guests)
  const isFiltered = Boolean(q || entryDateRange.dateFrom || entryDateRange.dateTo || entryUser || stageFilter || onlyImportant);
  const countLabel = (k) => {
    if (isFiltered && k === tab) return list.total != null && !listLoading ? formatTotal(list) : "…";
    return tabCounts
      ? `${(tabCounts[k] ?? 0).toLocaleString("en-US")}${(tabCounts.capped || []).includes(k) ? "+" : ""}`
      : "…";
  };

  // New Leads first, All last (per requested ordering)
  const tabOptions = isAdmin
    ? [...(taskScope === "all" ? [["unassigned","নতুন লিড"]] : []),["pending","বাকি"],["followups","ফলোআপ"],["completed","সম্পন্ন"],["data_entries", taskScope === "own" ? "নিজের এন্ট্রি" : "ইউজার এন্ট্রি"],["all","সব কাজ"], ...(taskScope === "own" ? [["progress","প্রগ্রেস"]] : [])]
    : currentUser?.role === "user"
      ? [["all","ডেটা এন্ট্রি"]]
      // a communicator only works on their own tasks: no "সব কাজ" (all) tab
      : [["pending","বাকি"],["followups","ফলোআপ"],["completed","সম্পন্ন"], ...(canManualLeadEntry ? [["data_entries", "নিজের এন্ট্রি"]] : []), ["progress","প্রগ্রেস"]];

  return (
    <div className="w-full min-w-0 max-w-none overflow-x-clip px-2.5 py-3 md:px-3 md:py-2">
      {showLimits && (
        <ConsultantLimitCard
          executives={executives}
          onClose={() => setShowLimits(false)}
          onSaved={(updatedUsers) => setExecutives((items) => items.map((item) => updatedUsers.find((u) => u.id === item.id) || item))}
        />
      )}
      <LimitReachedModal message={limitNotice} onClose={() => setLimitNotice("")} />

      {creating && (!isAdmin || taskScope === "all") && (
        <div className="fixed inset-0 z-[80] flex items-center justify-center bg-slate-950/45 p-4" onMouseDown={() => setCreating(false)}>
        <form onSubmit={handleCreate} onMouseDown={(event) => event.stopPropagation()} className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl border border-slate-200 bg-white p-5 shadow-2xl">
          <div className="mb-4">
            <h2 className="text-sm font-black text-slate-900">লিড এন্ট্রি</h2>
            <p className="mt-1 text-xs text-slate-500">লিডের তথ্য লিখুন। প্রয়োজন হলে অতিরিক্ত ডেটা ফিল্ড যোগ করুন।</p>
          </div>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {[
              ["full_name", "নাম", "text", true],
              ["email", "ইমেইল", "email", false],
              ["mobile", "মোবাইল নম্বর", "tel", true],
              ["age", "বয়স", "number", false],
            ].map(([key, label, type, required]) => {
              const onChange = (event) => setForm((current) => ({
                ...current,
                data: { ...current.data, [key]: event.target.value },
              }));
              return (
              <label key={key}>
                <span className="mb-1 block text-[11px] font-bold text-slate-600">
                  {label} {required && <span className="text-rose-600">*</span>}
                </span>
                {key === "mobile" || key === "email" ? (
                  // checked when the user leaves the field (red/green + hint)
                  <ContactInput kind={key === "mobile" ? "phone" : "email"} required={required} className="input"
                    value={form.data[key]} onChange={onChange} />
                ) : (
                  type === "date"
                    ? <DateInput required={required} className="input" value={form.data[key]} onChange={onChange} />
                    : <input required={required} type={type} className="input" value={form.data[key]} onChange={onChange} />
                )}
              </label>
              );
            })}
            <label>
              <span className="mb-1 block text-[11px] font-bold text-slate-600">পেশা</span>
              <select className="input" value={form.data.profession} onChange={(event) => setForm((current) => ({ ...current, data: { ...current.data, profession: event.target.value } }))}>
                <option value="">পেশা নির্বাচন করুন</option>
                {PROFESSION_OPTIONS.map((profession) => <option key={profession} value={profession}>{PROFESSION_LABELS[profession] || profession}</option>)}
              </select>
            </label>
            <label>
              <span className="mb-1 block text-[11px] font-bold text-slate-600">এলাকা</span>
              <input className="input" value={form.data.location} onChange={(event) => setForm((current) => ({ ...current, data: { ...current.data, location: event.target.value } }))} />
            </label>
            {/* পরিবার: the lead belongs to the family of a guest already in the list */}
            <div className="rounded-lg border border-violet-100 bg-violet-50/40 p-3 md:col-span-2">
              <span className="mb-1 block text-[11px] font-bold text-slate-600">পরিবারের সদস্য (ঐচ্ছিক) — এই লিড কোন অতিথির পরিবারের?</span>
              <GuestPicker value={family.member} onChange={(member) => setFamily((f) => ({ ...f, member }))} placeholder="পরিবারের নাম / মোবাইল দিয়ে প্রোফাইল খুঁজুন…" />
              {family.member && (
                <div className="mt-2">
                  {/* both people's role: what each one is to the other */}
                  <RelationPair aName={form.data.full_name || "নতুন লিড"} bName={family.member.full_name || "নামহীন অতিথি"}
                    relation={family.relation} reverse={family.reverse}
                    onChange={(v) => setFamily((f) => ({ ...f, ...v }))} />
                  <p className="mt-1 text-[11px] text-slate-500">
                    <b>{family.member.full_name || "নামহীন অতিথি"}</b> হলেন <b>{form.data.full_name || "নতুন লিড"}</b>-এর <b>{family.relation || "পরিবারের সদস্য"}</b>,
                    আর <b>{form.data.full_name || "নতুন লিড"}</b> হলেন ওনার <b>{family.reverse || "পরিবারের সদস্য"}</b> — দুই প্রোফাইলেই পরিবারের লিংক থাকবে।
                  </p>
                </div>
              )}
            </div>
            <label className="md:col-span-2">
              <span className="mb-1 block text-[11px] font-bold text-slate-600">মন্তব্য</span>
              <textarea
                rows={3}
                className="input"
                value={form.data.remarks}
                onChange={(event) => setForm((current) => ({
                  ...current,
                  data: { ...current.data, remarks: event.target.value },
                }))}
              />
            </label>
            {canManualLeadEntry && (
              <label className="md:col-span-2">
                <span className="mb-1 block text-[11px] font-bold text-slate-600">এসাইন করুন</span>
                <select
                  className="input"
                  value={form.assigned_to}
                  disabled={manualAssigneesLoading || (!manualGroupId && !isSuperAdmin) || Boolean(manualAssigneesError)}
                  onChange={(event) => setForm((current) => ({ ...current, assigned_to: event.target.value }))}
                >
                  <option value="">আনঅ্যাসাইন (কাউকে নয়)</option>
                  {manualAssignees.map((member) => (
                    <option key={member.user_id} value={member.user_id}>{member.name}{member.role_name ? ` — ${member.role_name}` : ""}</option>
                  ))}
                </select>
                {manualAssigneesLoading && <span className="mt-1 text-[11px] text-slate-500">সদস্যদের তালিকা লোড হচ্ছে…</span>}
                {manualAssigneesError && <span role="alert" className="mt-1 text-[11px] text-rose-700">{manualAssigneesError}</span>}
                {!manualGroupId && !isSuperAdmin && !manualAssigneesError && <span className="mt-1 text-[11px] text-slate-500">আপনার গ্রুপ পাওয়া যায়নি; লিডটি আনঅ্যাসাইন থাকবে।</span>}
                {isSuperAdmin && <span className="mt-1 text-[11px] text-slate-500">সুপার এডমিনের হাতে এন্ট্রি করা লিড গ্লোবাল থাকবে।</span>}
              </label>
            )}

            {customFields.map((field, index) => (
              <div key={field.id} className="rounded-lg border border-blue-100 bg-blue-50/50 p-3 md:col-span-2">
                <div className="grid grid-cols-1 gap-2 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_36px]">
                  <input
                    className="input"
                    placeholder="ফিল্ডের নাম (যেমন পেশা)"
                    value={field.label}
                    onChange={(event) => setCustomFields((items) => items.map((item, itemIndex) =>
                      itemIndex === index ? { ...item, label: event.target.value } : item
                    ))}
                  />
                  <input
                    className="input"
                    placeholder="ফিল্ডের মান"
                    value={field.value}
                    onChange={(event) => setCustomFields((items) => items.map((item, itemIndex) =>
                      itemIndex === index ? { ...item, value: event.target.value } : item
                    ))}
                  />
                  <button
                    type="button"
                    onClick={() => setCustomFields((items) => items.filter((_, itemIndex) => itemIndex !== index))}
                    className="rounded-lg border border-rose-200 bg-white text-lg font-bold text-rose-600"
                    aria-label="ফিল্ডটি সরান"
                  >
                    ×
                  </button>
                </div>
              </div>
            ))}

            <button
              type="button"
              onClick={() => setCustomFields((items) => [...items, { id: crypto.randomUUID(), label: "", value: "" }])}
              className="w-fit rounded-lg border border-dashed border-blue-300 bg-blue-50 px-4 py-2 text-xs font-bold text-blue-700"
            >
              + নতুন ডেটা ফিল্ড যোগ করুন
            </button>

          </div>
          {duplicateMatches.length > 0 && (
            <DuplicateLeadNotice
              matches={duplicateMatches}
              blocked={duplicateBlocked}
              busy={leadSubmitting}
              onOpen={(id) => navigate(`/admin/customers/${id}`)}
              onConfirm={() => handleCreate(null, { allowDuplicate: true })}
            />
          )}
          {recentLead && (
            <RecentLeadCard
              lead={recentLead}
              onEdit={recentLead.id && !recentLead.completed
                ? () => setManualEditing({ id: recentLead.id, manual_entry_data: recentLead.data || {} })
                : null}
            />
          )}
          {error && creating && <div className="mt-3 rounded-lg bg-rose-50 px-3 py-2 text-xs font-semibold text-rose-700">{error}</div>}
          <div className="mt-4 flex gap-2">
            <button type="submit" disabled={leadSubmitting || !isValidPhone(form.data.mobile) || (Boolean(form.data.email.trim()) && !isValidEmail(form.data.email))} className="rounded-lg bg-blue-600 px-4 py-2 text-xs font-bold text-white hover:bg-blue-700 disabled:opacity-60">
              {leadSubmitting ? "সংরক্ষণ হচ্ছে..." : "ম্যানুয়াল লিড সংরক্ষণ করুন"}
            </button>
            <button type="button" onClick={() => setCreating(false)} className="rounded-lg border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-50">বাতিল</button>
          </div>
        </form>
        </div>
      )}

      {tabOptions.length > 1 && (
        <PhoneTabBar pill label="কাজের তালিকা" className="-mx-2.5 -mt-[21px] mb-2.5" value={tab} onChange={changePhoneTab}
          items={tabOptions.map(([key, label]) => ({ key, label, short: label, count: tabCounts?.[key] || 0, badge: countLabel(key) }))} />
      )}
      {/* Search bar: মোট (number only) · search · ফিল্টার (icon) · লিমিট · + লিড — no box around it;
          scrolls away with the list; ONLY the search box stays at the top (LiveSearch pin; user 18 Dec 2026) */}
      <div className="relative z-40 mb-1 md:mb-2" data-toolbar="tasks">
        <div>
        <div className="flex items-center gap-1.5 md:gap-2">
          {/* md+: these two join the row (contents): মোট far left, the search box on the right before ফিল্টার */}
          <div className="flex min-w-0 flex-1 items-center gap-2 md:contents">
            <span className="hidden h-[38px] min-w-[38px] shrink-0 md:order-1 md:flex items-center justify-center rounded-full bg-slate-100 px-2.5 text-sm font-black tabular-nums text-slate-900" title="মোট করণীয়">
              <span className="sr-only">মোট করণীয় </span>{countLabel("all")}
            </span>
            <LiveSearch
              className="min-w-0 flex-1 md:order-2 md:ml-auto md:w-72 md:flex-none lg:w-96"
              rounded="rounded-full"
              pin
              inputClassName="h-[38px] bg-white text-[13px]"
              autoGrow
              placeholder="নাম, করণীয় বা প্রোগ্রাম দিয়ে খুঁজুন..."
              value={searchQuery}
              onChange={setSearchQuery}
            />
          </div>
          {/* phone: search · ফিল্টার · সব/নিজের in ONE row; সাজান and লিমিট are inside the filter card there */}
          <div className="flex items-center gap-1.5 md:order-3 md:flex-wrap md:gap-2">
            <div className="ml-auto flex min-w-0 items-center justify-end gap-1.5 md:flex-wrap md:gap-2">
              <TaskFilterButton activeCount={activeFilterCount} onReset={resetFilters}>
                <div>
                  <div className="mb-1 text-xs font-bold text-slate-600">স্টেজ</div>
                  <select value={stageFilter} onChange={(e) => setStageFilter(e.target.value)}
                    className="h-[38px] w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-50">
                    <option value="">সব স্টেজ</option>
                    <option value="__none__">স্টেজ দেওয়া হয়নি</option>
                    {stageOptions.map((st) => <option key={st} value={st}>{st}</option>)}
                  </select>
                </div>
                <div>
                  <div className="mb-1 text-xs font-bold text-slate-600">
                    {tab === "followups" ? "ফলোআপের তারিখ" : tab === "completed" ? "সম্পন্ন হওয়ার তারিখ" : "করণীয় আসার তারিখ"}
                  </div>
                  {tab === "followups" && <p className="mb-1 text-[11px] text-slate-500">খালি থাকলে শুধু আজকের ফলোআপ; তারিখ দিলে সেই দিনগুলোর বাকি ফলোআপ।</p>}
                  <PeriodRangeFilter key={periodKey} hideClear stacked initialFrom={entryDateRange.dateFrom} initialTo={entryDateRange.dateTo}
                    onChange={({ dateFrom, dateTo }) => setEntryDateRange({ dateFrom, dateTo })} />
                </div>
                {isAdmin && tab === "data_entries" && taskScope === "all" && (
                  <div>
                    <div className="mb-1 text-xs font-bold text-slate-600">এন্ট্রি করেছেন</div>
                    <select value={entryUser} onChange={(e) => setEntryUser(e.target.value)}
                      className="h-[38px] w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-50">
                      <option value="">সব ইউজার</option>
                      {/* every person who entered leads (from the summary) — not only the ones on this page */}
                      {(entrySummary?.users?.length
                        ? entrySummary.users.filter((u) => u.user_id).map((u) => [u.user_id, `${u.name} (${u.count})`])
                        : [...new Map(tasks.filter((t) => t.created_by).map((t) => [t.created_by, t.creator_name || "অজানা ইউজার"])).entries()]
                      ).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
                    </select>
                  </div>
                )}
                <div className="flex gap-2 md:hidden">
                  <SortDropdown value={sortKey} onChange={setSortKey} options={SORT_OPTIONS} />
                  {canSetLimits && (
                    <button type="button" onClick={() => setShowLimits(true)} className="h-[38px] rounded-lg border border-slate-200 bg-white px-3 text-sm font-semibold text-slate-700">দৈনিক লিমিট</button>
                  )}
                </div>
              </TaskFilterButton>
              {isAdmin && (
                <div role="tablist" aria-label="কাজের পরিধি" className="inline-flex h-[38px] shrink-0 items-center rounded-full bg-[#F2F4F7] p-0.5 md:hidden">
                  {[["all", "সব"], ["own", "নিজের"]].map(([key, label]) => (
                    <button key={key} type="button" role="tab" aria-selected={taskScope === key} onClick={() => changeTaskScope(key)}
                      className={`h-full rounded-full px-2.5 text-xs font-bold ${taskScope === key ? "bg-white text-[#2554C7] shadow-sm" : "text-[#667085]"}`}>
                      {label}
                    </button>
                  ))}
                </div>
              )}
              <span className="hidden md:contents"><SortDropdown value={sortKey} onChange={setSortKey} options={SORT_OPTIONS} /></span>
              {canSetLimits && (
                <button onClick={() => setShowLimits(true)} title="বাণীবাহকদের দৈনিক করণীয়ের লিমিট"
                  className="hidden h-[38px] shrink-0 items-center rounded-lg border border-slate-200 bg-white px-3 text-sm font-semibold text-slate-700 hover:border-blue-300 md:flex">
                  লিমিট
                </button>
              )}
              {canManualLeadEntry && (!isAdmin || taskScope === "all") && (
                <button onClick={() => setCreating((c) => !c)}
                  className="hidden h-[38px] items-center rounded-lg bg-blue-600 px-3 text-sm font-bold text-white shadow-sm transition-colors hover:bg-blue-700 md:flex">
                  {creating ? "বাতিল" : "+ লিড এন্ট্রি"}
                </button>
              )}
            </div>
          </div>
        </div>
      </div>
      </div>

      {/* Mobile: round "+ lead" button above the list, bottom right; drag it to move it */}
      {canManualLeadEntry && (!isAdmin || taskScope === "all") && !creating && selected.size === 0 && (
        <DraggableFab storageKey="qf_tasks_lead_fab_pos" onClick={() => setCreating(true)}
          label="লিড এন্ট্রি" title="লিড এন্ট্রি (টেনে সরানো যায়)"
          className="bg-blue-600 text-white hover:bg-blue-700 md:hidden">
          <svg viewBox="0 0 24 24" className="h-7 w-7" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" aria-hidden="true">
            <path d="M12 5v14M5 12h14" />
          </svg>
        </DraggableFab>
      )}

      {/* Phone: one-tap filters; only what this list really holds */}
      {!isProgressTab && (
        <div className="-ml-1 mb-1 flex items-center gap-0.5 overflow-x-auto [scrollbar-width:none] md:hidden" role="group" aria-label="দ্রুত ফিল্টার">
          {phoneChips.map((c) => (
            <button key={c.label} type="button" aria-pressed={c.on} onClick={c.pick}
              className={`h-9 shrink-0 rounded-lg px-2.5 text-[13.5px] ${c.on ? "bg-[#EAECF0] font-bold text-[#101828]" : "font-medium text-[#667085]"} ${c.red ? "!text-[#B42318]" : ""}`}>
              {c.label}
            </button>
          ))}
          {canSelect && tab !== "unassigned" && visible.length > 0 && (
            <button type="button" onClick={() => { setPicking((v) => !v); setSelected(new Set()); }} className="ml-auto h-9 shrink-0 pl-2 text-[13.5px] font-medium text-[#2554C7]">
              {picking ? "বাছাই বন্ধ" : "বাছাই"}
            </button>
          )}
        </div>
      )}
      <div className="-mx-2.5 mb-2 overflow-x-auto px-2.5 pb-1 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden md:mx-0 md:mb-3 md:overflow-visible md:px-0 md:pb-0">
        <div className="flex w-max min-w-full gap-1.5 md:w-auto md:flex-wrap">
          <div role="tablist" aria-label="কাজের তালিকা" className="hidden shrink-0 items-center gap-0.5 rounded-full bg-slate-100 p-1 md:flex">
            {tabOptions.map(([k, l]) => (
              <button
                key={k}
                type="button"
                role="tab"
                aria-selected={tab === k}
                onClick={() => {
                  setTab(k);
                  setSelected(new Set());
                  if (k !== "data_entries") setEntryUser(""); // hidden "Entered by" filter must not silently filter other tabs
                }}
                className={`flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full px-3.5 py-2 text-xs font-bold transition-all ${
                  tab === k ? "bg-white text-indigo-600 shadow-sm" : "text-slate-500 hover:text-slate-700"
                }`}
              >
                {l}
                <span title={isFiltered && tab === k ? "ফিল্টার অনুযায়ী মোট" : undefined}
                  className={`rounded-full px-1.5 py-0.5 text-[10px] leading-none ${tab === k ? "bg-indigo-50 text-indigo-700" : "bg-white/70 text-slate-500"}`}>
                  {countLabel(k)}
                </span>
              </button>
            ))}
          </div>
          {isAdmin && (
            <div role="tablist" aria-label="কাজের পরিধি" className="ml-auto hidden shrink-0 items-center gap-0.5 rounded-full bg-slate-100 p-1 md:inline-flex">
              {[["all", "সব"], ["own", "নিজের"]].map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  role="tab"
                  aria-selected={taskScope === key}
                  onClick={() => changeTaskScope(key)}
                  className={`rounded-full px-3.5 py-2 text-xs font-bold transition-all ${
                    taskScope === key ? "bg-white text-indigo-600 shadow-sm" : "text-slate-500 hover:text-slate-700"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          )}
        </div>
      </div>

      {canSelect && selected.size > 0 && (
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-blue-200 bg-blue-50 px-3 py-2.5 max-md:fixed max-md:inset-x-2 max-md:bottom-[96px] max-md:z-40 max-md:mb-0 max-md:border-[#D0D5DD] max-md:bg-white max-md:shadow-lg md:mb-3 md:px-3.5 md:py-2.5">
          <span className="text-xs font-bold text-blue-800 max-md:text-[14px] max-md:text-[#101828]">{selected.size}টি নির্বাচিত</span>
          <div className="flex flex-wrap items-center justify-end gap-1.5 md:gap-2">
            {canAssign && <ExecutivePicker executives={executives} workload={workload} onSelect={handleBulkAssign} label="একসাথে এসাইন" buttonClassName="max-md:!rounded-lg max-md:!text-[13.5px]" />}
            {canBulkDelete && <button
              type="button"
              onClick={() => setShowDeleteConfirm(true)}
              className="inline-flex items-center gap-1.5 rounded-full bg-rose-600 px-3 py-1.5 text-[10px] font-bold text-white hover:bg-rose-700 max-md:!bg-transparent max-md:px-2 max-md:!text-[13.5px] max-md:!text-[#B42318] md:px-4 md:py-2 md:text-xs"
            >
              <TrashIcon className="h-3.5 w-3.5 max-md:hidden" /> <span className="max-md:hidden">নির্বাচিতগুলো </span>মুছুন
            </button>}
          </div>
        </div>
      )}

      {showDeleteConfirm && (
        <div className="fixed inset-0 z-[110] flex items-center justify-center bg-slate-950/50 p-4" onMouseDown={() => !bulkDeleting && setShowDeleteConfirm(false)}>
          <div className="w-full max-w-md rounded-2xl border border-rose-200 bg-white p-5 shadow-2xl" onMouseDown={(event) => event.stopPropagation()}>
            <div className="flex h-12 w-12 items-center justify-center rounded-full bg-rose-100 text-rose-700">
              <TrashIcon className="h-6 w-6" />
            </div>
            <h2 className="mt-4 text-lg font-black text-slate-900">নির্বাচিত করণীয় মুছে ফেলবেন?</h2>
            <p className="mt-2 text-sm leading-6 text-slate-600">
              আপনি <strong>{selected.size}টি করণীয়</strong> স্থায়ীভাবে মুছে ফেলতে যাচ্ছেন। এটি আর ফেরানো যাবে না।
            </p>
            <div className="mt-5 flex justify-end gap-2">
              <button
                type="button"
                disabled={bulkDeleting}
                onClick={() => setShowDeleteConfirm(false)}
                className="rounded-lg border border-slate-300 px-4 py-2 text-xs font-bold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
              >
                বাতিল
              </button>
              <button
                type="button"
                disabled={bulkDeleting}
                onClick={handleBulkDelete}
                className="rounded-lg bg-rose-600 px-4 py-2 text-xs font-bold text-white hover:bg-rose-700 disabled:opacity-50"
              >
                {bulkDeleting ? "মুছে ফেলা হচ্ছে..." : `নিশ্চিত করে মুছুন (${selected.size})`}
              </button>
            </div>
          </div>
        </div>
      )}

      {error && <div className="mb-2 rounded-lg bg-rose-50 px-2.5 py-2 text-[11px] text-rose-600 ring-1 ring-rose-200 md:mb-3 md:px-3 md:text-xs">{error}</div>}
      <Pager list={list} pageSize={TASK_PAGE} className="mb-2" />
      {list.error && <div className="mb-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">{list.error}</div>}
      {listLoading && <div className="py-10 text-center text-sm text-slate-500">লোড হচ্ছে…</div>}

      {!listLoading && isProgressTab && <ProgressList rows={tasks} offset={list.pageIndex * TASK_PAGE} onOpen={(id) => navigate(`/admin/customers/${id}`)} />}

      {!listLoading && !isProgressTab && visible.length === 0 && (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white py-16 text-center text-sm text-slate-400">
          কোনো করণীয় নেই।
        </div>
      )}

      {/* Desktop / tablet table — hidden on mobile */}
      {!listLoading && visible.length > 0 && (
        <div className="hidden min-w-0 overflow-hidden border-y border-slate-200 bg-white md:-mx-3 md:block">
          <ListScrollArea>
            <table className="task-list-table task-list-compact qf-fixed-cols border-collapse text-left" style={{ "--qf-cols-min": `${taskColsMin}px` }} {...cellTooltip.handlers}>
              <colgroup>{taskCols.map((w, i) => <col key={i} style={{ width: `${((w / taskColsSum) * 100).toFixed(2)}%` }} />)}</colgroup>
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50">
                  <th className="w-12 px-2 py-2 text-center text-[11px] font-bold uppercase tracking-wide text-slate-500">ক্রম</th>
                  {canSelect && (
                    <th className="w-10 px-4 py-2">
                      <input type="checkbox" checked={allSelected} onChange={() => toggleSelectAll(allIds)} className="h-4 w-4 rounded border-slate-300" />
                    </th>
                  )}
                  <th className={`${taskColumnWidths.customer} px-4 py-2 text-[11px] font-bold uppercase tracking-wide text-slate-500`}>অতিথি / করণীয়</th>
                  {showLeadSummary && <>
                    <th className="w-[5%] px-2 py-2 text-center text-[11px] font-bold uppercase tracking-wide text-slate-500">বয়স</th>
                    <th className="w-[11%] px-3 py-2 text-[11px] font-bold uppercase tracking-wide text-slate-500">পেশা</th>
                  </>}
                  <th className="w-[16%] px-4 py-2 text-[11px] font-bold uppercase tracking-wide text-slate-500">মন্তব্য / সমস্যা</th>
                  <th className={`${taskColumnWidths.program} px-4 py-2 text-[11px] font-bold uppercase tracking-wide text-slate-500`}>প্রোগ্রাম</th>
                  <th className={`${taskColumnWidths.stage} px-4 py-2 text-[11px] font-bold uppercase tracking-wide text-slate-500`}>স্টেজ</th>
                  {isAdmin && <th className={`${taskColumnWidths.assignee} px-4 py-2 text-[11px] font-bold uppercase tracking-wide text-slate-500`}>দায়িত্বে</th>}
                  {isDataEntriesTab && <th className="w-[12%] px-4 py-2 text-[11px] font-bold uppercase tracking-wide text-slate-500">এন্ট্রি করেছেন</th>}
                  <th className={`${taskColumnWidths.created} px-4 py-2 text-[11px] font-bold uppercase tracking-wide text-slate-500`}>তৈরি</th>
                  <th className={`${taskColumnWidths.actions} px-4 py-2 text-center text-[11px] font-bold uppercase tracking-wide text-slate-500`}>অ্যাকশন</th>
                </tr>
              </thead>
              <tbody>
                {visible.map((t, rowIndex) => {
                  const isLead = Boolean(t.customer_id);
                  const isAssigned = Boolean(t.assigned_to && String(t.assigned_to).trim());
                  const taskCategory = t.status === "completed"
                    ? "completed"
                    : isAssigned
                      ? "assigned"
                      : "unassigned";
                  const summary = taskSummary(t);
                  const stageClass = STAGE_COLORS[t.stage] || DEFAULT_STAGE_COLOR;
                  const kind = taskKind(t);
                  const rowClass = t.is_most_important && kind !== "completed"
                    ? "border-l-4 border-l-red-700 bg-red-100 hover:bg-red-200"
                    : kind
                      ? KIND_ROW[kind]
                    : isLead && STAGE_ROW_COLORS[t.stage]
                      ? STAGE_ROW_COLORS[t.stage]
                      : taskCategory === "assigned"
                        ? "border-l-4 border-l-blue-500 bg-blue-50/80 hover:bg-blue-100/80"
                        : "border-l-4 border-l-amber-500 bg-amber-50/80 hover:bg-amber-100/80";
                  const avatarClass = kind
                    ? KIND_AVATAR[kind]
                    : taskCategory === "assigned"
                      ? "bg-blue-600"
                      : "bg-amber-500";
                  return (
                    <Fragment key={t.id}>
                      <tr
                        data-task-row={t.id}
                        data-most-important={t.is_most_important ? "true" : undefined}
                        role="link"
                        tabIndex={0}
                        onMouseDown={(event) => {
                          if (event.button !== 0 || event.target.closest("button,input,select,a")) return;
                          openTask(t);
                        }}
                        onKeyDown={(event) => {
                          if (event.key === "Enter" || event.key === " ") {
                            event.preventDefault();
                            openTask(t);
                          }
                        }}
                        className={`cursor-pointer border-b border-slate-100 last:border-b-0 transition-all duration-200 hover:scale-[1.01] hover:shadow-xl hover:[&>td]:border-y hover:[&>td]:border-blue-600 hover:[&>td:first-child]:border-l hover:[&>td:first-child]:border-l-blue-600 hover:[&>td:last-child]:border-r hover:[&>td:last-child]:border-r-blue-600 ${t.is_most_important ? "task-most-important" : ""} ${rowClass}`}>
                        <td className="px-2 py-2.5 text-center font-mono text-[11px] font-bold text-blue-700">{list.pageIndex * TASK_PAGE + rowIndex + 1}</td>
                        {canSelect && (
                          <td className="qf-cell-free px-4 py-2.5 align-middle">
                            <div className="flex flex-col items-center gap-1.5">
                              <input type="checkbox" checked={selected.has(t.id)} onChange={() => toggleSelect(t.id)} className="h-4 w-4 rounded border-slate-300" />
                              {canMarkImportant && (
                                <button type="button" onClick={() => toggleMostImportant(t)}
                                  title={t.is_most_important ? "Most Important সরান" : "Most Important করুন"}
                                  aria-label={t.is_most_important ? "Most Important সরান" : "Most Important করুন"}
                                  className={`flex h-6 w-6 items-center justify-center rounded-md border text-[12px] transition ${t.is_most_important ? "border-red-700 bg-red-700 text-white hover:bg-red-800" : "border-red-300 bg-white text-red-700 hover:bg-red-50"}`}>
                                  {t.is_most_important ? <span aria-hidden="true">★</span> : <i className="ti ti-star" aria-hidden="true" />}
                                </button>
                              )}
                            </div>
                          </td>
                        )}
                        <td className="px-4 py-2.5 align-middle">
                          <div className="flex items-center gap-2">
                            <ProfileAvatar
                              name={t.customer_name || t.title}
                              imageUrl={t.customer_image_url}
                              className="h-7 w-7"
                              fallbackClassName={avatarClass}
                            />
                            <div className="min-w-0">
                              <div title={t.customer_name || t.title || ""} className={`overflow-hidden text-ellipsis whitespace-nowrap text-sm font-bold text-slate-900`}>
                                {t.customer_name || t.title || "—"}
                              </div>
                              {t.is_most_important && (
                                <span className="mt-0.5 inline-flex items-center gap-1 rounded bg-red-700 px-1.5 py-0.5 text-[9px] font-black uppercase tracking-wide text-white">
                                  <i className="ti ti-alert-triangle" aria-hidden="true" /> Most Important
                                </span>
                              )}
                              {summary.mobile && <div className="text-[10px] text-slate-500">{summary.mobile}</div>}
                              <TaskKindLabel task={t} />
                            </div>
                          </div>
                        </td>
                        {showLeadSummary && <>
                          <td className="px-2 py-2.5 text-center align-middle text-xs font-bold text-slate-600">
                            {summary.age !== "" && summary.age != null ? summary.age : "—"}
                          </td>
                          <td className="px-3 py-2.5 align-middle text-xs font-medium leading-5 text-slate-600">
                            <span className="break-words">{summary.profession || "—"}</span>
                          </td>
                        </>}
                        <td className="task-remarks-cell px-4 py-2.5 align-middle text-xs text-slate-700">
                          {/* long remarks stop after 2 lines with "…"; the whole text shows on hover */}
                          <span className="qf-clamp-2">{summary.remarks || "—"}</span>
                        </td>
                        <td className="cell-wrap px-3 py-2.5 align-middle text-xs font-medium text-slate-500">
                          <div>{t.project_name || "—"}</div>
                          <AutoAssignedBadge task={t} className="mt-1" />
                        </td>
                        <td className="px-4 py-2.5 align-middle">
                          {t.stage ? (
                            <span title={t.stage} className={`inline-block max-w-full truncate rounded-md px-2 py-1 text-[10px] font-bold leading-tight ring-1 ring-inset ${stageClass}`}>{t.stage}</span>
                          ) : <span className="text-xs text-slate-300">—</span>}
                        </td>
                        {isAdmin && (
                          <td className="cell-wrap px-3 py-2.5 align-middle text-xs font-medium text-slate-500">
                            {t.assignee_name ? (
                              <span className="flex min-w-0 items-center gap-2">
                                <ProfileAvatar name={t.assignee_name} imageUrl={t.assignee_image_url} className="h-6 w-6" fallbackClassName="bg-slate-500" />
                                <span className="min-w-0 break-words">{t.assignee_name}</span>
                              </span>
                            ) : <span className="italic text-slate-300">এসাইন হয়নি</span>}
                          </td>
                        )}
                        {isAdmin && tab === "data_entries" && (
                          <td className="px-4 py-2.5 align-middle text-xs font-semibold text-slate-600">
                            {t.creator_name || "অজানা ইউজার"}
                          </td>
                        )}
                        <td className="cell-wrap px-3 py-2.5 align-middle text-xs text-slate-400 xl:px-4">
                          {/* compact: the date + the one line that matters most; every date is in the hover text */}
                          <div title={[`তৈরি: ${formatDateTime(t.created_at)}`, t.assigned_at && `এসাইন: ${formatDateTime(t.assigned_at)}`,
                            t.completed_at && `সম্পন্ন: ${formatDateTime(t.completed_at)}`, t.due_date && `ফলোআপের তারিখ: ${formatDateTime(t.due_date)}`]
                            .filter(Boolean).join("\n")}>
                            <div>{formatDateTime(t.created_at)}</div>
                            {isOverdue(t) ? <div className="mt-0.5 inline-block rounded bg-rose-600 px-1.5 py-0.5 text-[10px] font-bold text-white">সময় পেরিয়েছে</div>
                              : t.completed_at ? <div className="mt-0.5 font-semibold text-emerald-700">সম্পন্ন: {formatDateTime(t.completed_at)}</div>
                                : t.due_date ? <div className="mt-0.5 font-semibold text-amber-700">ফলোআপ: {formatDateTime(t.due_date)}</div>
                                  : t.assigned_at ? <div className="mt-0.5 font-semibold text-blue-700">এসাইন: {formatDateTime(t.assigned_at)}</div> : null}
                            {[t.assigned_at, t.completed_at, t.due_date].filter(Boolean).length > 1 && <div className="text-[10px] text-slate-400">…</div>}
                          </div>
                        </td>
                        <td data-no-tooltip className="qf-cell-free px-4 py-2.5 align-middle">
                          <div className="flex min-w-0 flex-col items-center gap-1.5">
                            {canEditEntry(t) && (
                              <button type="button" onClick={() => openLeadEdit(t)} aria-label="লিড সম্পাদনা" title="লিড সম্পাদনা"
                                className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-[#B2CCFF] bg-[#EEF4FF] text-base text-[#2554C7] hover:bg-[#DCEBFF]">
                                <i className="ti ti-pencil" aria-hidden="true" />
                              </button>
                            )}
                            {isAdmin && (
                              <ExecutivePicker executives={executives} workload={workload}
                                onSelect={(id) => handleAssign(t, id)} allowUnassign={Boolean(t.assigned_to)}
                                label={t.assignee_name ? "পুনর্বণ্টন" : "এসাইন"} iconOnly />
                            )}
                            {!isLead && (
                              <input type="checkbox" checked={t.status==="completed"} onChange={() => toggleStatus(t)} className="mx-auto h-4 w-4 rounded border-slate-300" title="সম্পন্ন / বাকি বদলান" />
                            )}
                          </div>
                        </td>
                      </tr>
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
            {cellTooltip.tooltip}
          </ListScrollArea>
        </div>
      )}

      {/* Phone: the list, edge to edge (design 1); everything else of a task is in its opened view */}
      {!listLoading && visible.length > 0 && (
        <div className="md:hidden">
          {selecting && (
            <label className="flex min-h-[40px] items-center gap-3 px-0.5 text-[13.5px] font-medium text-[#475467]">
              <input type="checkbox" checked={allSelected} onChange={() => toggleSelectAll(allIds)} className="h-5 w-5 rounded border-slate-300" />
              সব বাছাই
            </label>
          )}
          <div className="flex flex-col gap-1.5 pt-0.5">
            {visible.map((t) => (
              <TaskPhoneRow key={`m-${t.id}`} task={t} summary={taskSummary(t)} overdue={isOverdue(t)}
                showAssignee={isAdmin && tab !== "unassigned" && taskScope !== "own"} showCreator={isDataEntriesTab} canCall={canCall}
                selecting={selecting} selected={selected.has(t.id)} onSelect={() => toggleSelect(t.id)}
                onOpen={() => openTask(t)} onError={setError} />
            ))}
          </div>
        </div>
      )}

      {!listLoading && visible.length > 0 && <Pager list={list} pageSize={TASK_PAGE} className="mt-3" />}
      {detailLoading && <div className="fixed inset-0 z-[80] flex items-center justify-center bg-slate-950/30"><div className="rounded-xl bg-white px-5 py-3 text-xs font-bold text-slate-600 shadow-xl">বিস্তারিত লোড হচ্ছে...</div></div>}
      {taskDetail && <ReadOnlyTaskDetails detail={taskDetail} onClose={() => setTaskDetail(null)} />}
      {manualEditing && <ManualLeadEditModal task={manualEditing} onClose={() => setManualEditing(null)} onSaved={(updated) => {
        setTasks((items) => items.map((item) => item.id === updated.id ? updated : item));
        setRecentLead((cur) => (cur && cur.id === updated.id
          ? { ...cur, data: Object.fromEntries(Object.entries(updated.manual_entry_data || {}).filter(([k]) => !k.startsWith("_"))), edits: (updated.manual_entry_data || {})._edits || cur.edits }
          : cur));
        setManualEditing(null);
        load();
      }} />}
      {leadEditing && <LeadFormModal taskId={leadEditing.id} onClose={() => setLeadEditing(null)} onSaved={(updated) => {
        setTasks((items) => items.map((item) => item.id === updated.id ? updated : item));
        setLeadEditing(null);
        load();
      }} />}

      <style>{`.input{width:100%;border:1px solid #E2E8F0;border-radius:8px;padding:9px 11px;font-size:13px;outline:none;background:#fff;color:#0F172A}.input:focus{border-color:#2563EB;box-shadow:0 0 0 3px #EFF6FF}`}</style>
    </div>
  );
}

function ManualLeadEditModal({ task, onClose, onSaved }) {
  const original = task.manual_entry_data || {};
  const known = Object.keys(emptyForm.data);
  const protectedKeys = new Set(["manual_field_labels", "family_member_id", "family_relation", "family_reverse_relation", "source", "lead_source", "source_platform", "imported_sheet_name"]);
  const extraKeys = Object.keys(original).filter((key) => !known.includes(key) && !protectedKeys.has(key) && !key.startsWith("_") && (original[key] == null || typeof original[key] !== "object"));
  const [values, setValues] = useState(() => Object.fromEntries(known.map((key) => [key, String(original[key] ?? "")])));
  const [extras, setExtras] = useState(() => extraKeys.map((key) => ({ key, label: original.manual_field_labels?.[key] || key, value: String(original[key] ?? "") })));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    const onKey = (event) => { if (event.key === "Escape" && !saving) onClose(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose, saving]);
  async function save(event) {
    event.preventDefault();
    if (saving) return;
    if (!isValidPhone(values.mobile) || (values.email && !isValidEmail(values.email))) { setError("সঠিক মোবাইল নম্বর ও ইমেইল দিন।"); return; }
    const data = { ...original, ...values };
    const labels = { ...(original.manual_field_labels || {}) };
    extraKeys.forEach((key) => { delete data[key]; delete labels[key]; });
    for (const row of extras) {
      if (!row.label.trim()) { setError("অতিরিক্ত ফিল্ডের নাম দিন।"); return; }
      data[row.key] = row.value;
      labels[row.key] = row.label.trim();
    }
    data.manual_field_labels = labels;
    setSaving(true); setError("");
    try { onSaved((await editManualLead(task.id, data)).data); }
    catch (err) { const detail = err.response?.data?.detail; setError(typeof detail === "string" ? detail : detail?.message || "লিডের তথ্য সংরক্ষণ করা যায়নি।"); }
    finally { setSaving(false); }
  }
  return <div className="fixed inset-0 z-[200] flex items-center justify-center bg-slate-950/45 p-3" onMouseDown={() => { if (!saving) onClose(); }}>
    <form role="dialog" aria-modal="true" aria-label="ম্যানুয়াল লিড সম্পাদনা" onSubmit={save} onMouseDown={(event) => event.stopPropagation()} className="flex max-h-[90dvh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl">
      <div className="shrink-0 border-b border-slate-200 p-4"><h2 className="text-base font-extrabold text-slate-900">ম্যানুয়াল লিড সম্পাদনা</h2><p className="mt-1 text-xs text-slate-600">সংশোধিত তথ্য profile ও বাকি কাজগুলোতে ব্যবহার হবে। Assignment এবং সম্পন্ন কাজের ইতিহাস অপরিবর্তিত থাকবে।</p></div>
      <div className="min-h-0 space-y-4 overflow-y-auto p-4">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          {[["full_name", "নাম", "text"], ["mobile", "মোবাইল নম্বর", "tel"], ["email", "ইমেইল", "email"], ["age", "বয়স", "number"], ["profession", "পেশা", "text"], ["location", "এলাকা", "text"], ["remarks", "মন্তব্য", "textarea"]].map(([key, label, type]) => <label key={key} className={`flex min-w-0 flex-col gap-1.5 ${key === "remarks" ? "sm:col-span-2" : ""}`}>
            <span className="text-sm font-bold text-slate-700">{label}</span>
            {type === "textarea" ? <textarea rows={3} className="input" value={values[key]} onChange={(e) => setValues((v) => ({ ...v, [key]: e.target.value }))} /> : <input className="input" required={key === "full_name" || key === "mobile"} type={type} min={type === "number" ? 0 : undefined} max={type === "number" ? 130 : undefined} value={values[key]} onChange={(e) => setValues((v) => ({ ...v, [key]: e.target.value }))} />}
          </label>)}
        </div>
        {extras.map((row, index) => <div key={row.key} className="grid grid-cols-1 gap-2 sm:grid-cols-[1fr_2fr_36px]">
          <input aria-label="অতিরিক্ত ফিল্ডের নাম" required className="input" value={row.label} onChange={(e) => setExtras((rows) => rows.map((r, i) => i === index ? { ...r, label: e.target.value } : r))} />
          <input aria-label={row.label || "অতিরিক্ত তথ্য"} className="input" value={row.value} onChange={(e) => setExtras((rows) => rows.map((r, i) => i === index ? { ...r, value: e.target.value } : r))} />
          <button type="button" aria-label="ফিল্ড সরান" onClick={() => setExtras((rows) => rows.filter((r) => r.key !== row.key))} className="rounded-lg border border-rose-200 text-lg font-bold text-rose-600">×</button>
        </div>)}
        <button type="button" onClick={() => setExtras((rows) => [...rows, { key: `custom_${crypto.randomUUID().replaceAll("-", "")}`, label: "", value: "" }])} className="rounded-lg border border-dashed border-blue-300 px-3 py-2 text-xs font-bold text-[#2554C7]">+ অতিরিক্ত ফিল্ড</button>
        {(original._edits || []).length > 0 && (
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-2 text-xs text-slate-600">
            <div className="font-bold text-slate-500">সম্পাদনার ইতিহাস (কে, কবে)</div>
            <ul className="ml-4 list-disc">{(original._edits || []).slice().reverse().map((e, i) => (<li key={i}>{e.name || "—"} · {fmtLeadTime(e.at)}</li>))}</ul>
          </div>
        )}
        {error && <div role="alert" className="rounded-lg bg-rose-50 p-3 text-sm text-rose-700">{error}</div>}
      </div>
      <div className="flex shrink-0 justify-end gap-2 border-t border-slate-200 p-4"><button type="button" disabled={saving} onClick={onClose} className="rounded-lg border border-slate-200 px-4 py-2 text-sm font-bold text-slate-600">বাতিল</button><button type="submit" disabled={saving} className="rounded-lg bg-[#2554C7] px-4 py-2 text-sm font-bold text-white disabled:opacity-50">{saving ? "সংরক্ষণ হচ্ছে…" : "পরিবর্তন সংরক্ষণ করুন"}</button></div>
    </form>
  </div>;
}

function ReadOnlyTaskDetails({ detail, onClose }) {
  const registrationData = Object.fromEntries(Object.entries(detail.registration_data || {}).filter(([key]) => !["manual_field_labels"].includes(key)));
  const arrangedRegistration = arrangeDataEntries(registrationData);
  return (
    <div className="fixed inset-0 z-[80] flex items-center justify-center bg-slate-950/45 p-4" onMouseDown={onClose}>
      <div className="max-h-[92vh] w-full max-w-4xl overflow-y-auto rounded-2xl bg-white p-4 shadow-2xl" onMouseDown={(event) => event.stopPropagation()}>
        <div className="mb-4 flex items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-black text-slate-900">{detail.task.customer_name || detail.task.title}</h2>
            <p className="text-xs text-slate-500">রেজিস্ট্রেশন, করণীয় সম্পন্নের তথ্য ও ফলোআপের ইতিহাস (শুধু দেখার জন্য)</p>
          </div>
          <button onClick={onClose} className="rounded-full border border-slate-200 px-3 py-1.5 text-xs font-bold text-slate-600">বন্ধ</button>
        </div>

        <div className="rounded-xl border border-emerald-100 bg-emerald-50/40 p-3">
          <h3 className="mb-3 text-xs font-black uppercase tracking-wide text-emerald-700">রেজিস্ট্রেশনের তথ্য</h3>
          <ArrangedReadOnlyValues arranged={arrangedRegistration} />
        </div>

        <div className="mt-4 space-y-3">
          <h3 className="text-xs font-black uppercase tracking-wide text-indigo-700">করণীয় সম্পন্ন ও ফলোআপের তথ্য</h3>
          {detail.history?.map((entry) => {
            const values = {
              Stage: entry.stage,
              "Remarks / Problem": entry.customer_problem,
              "Communicator Remarks": entry.executive_remarks,
              "Follow-up Date": entry.next_following_date || entry.due_date,
              "Follow-up Reason": entry.followup_reason,
              ...(entry.extra_data || {}),
            };
            const arranged = arrangeDataEntries(values);
            return (
              <div key={entry.id} className="rounded-xl border border-indigo-100 bg-indigo-50/40 p-3">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <div><span className="rounded-full bg-indigo-600 px-2 py-1 text-[10px] font-black text-white">{entry.kind}</span><span className="ml-2 text-xs font-bold text-slate-600">{entry.consultant || "এসাইন হয়নি"}</span></div>
                  <div className="text-right text-[10px] text-slate-500">{formatDateTime(entry.completed_at || entry.created_at)} · {STATUS_LABELS[entry.status] || entry.status}</div>
                </div>
                <ArrangedReadOnlyValues arranged={arranged} compact />
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

function ArrangedReadOnlyValues({ arranged, compact = false }) {
  const groups = [
    ["ব্যক্তিগত তথ্য", arranged.personal],
    ["ফলোআপের তথ্য", arranged.followup],
    ["অন্যান্য তথ্য", arranged.other],
  ];
  return (
    <div className={compact ? "space-y-2" : "space-y-3"}>
      {groups.map(([title, entries]) => entries.length > 0 && (
        <div key={title}>
          <div className="mb-1.5 text-[9px] font-black uppercase tracking-wide text-slate-400">{title}</div>
          <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2 lg:grid-cols-3">
            {entries.map(([key, value]) => <ReadOnlyValue key={key} label={key} value={value} />)}
          </div>
        </div>
      ))}
    </div>
  );
}

// Bangla labels for the English keys built in ReadOnlyTaskDetails (keys stay English — they drive arrangement / date formatting)
const FIELD_LABELS = {
  Stage: "স্টেজ",
  "Remarks / Problem": "মন্তব্য / সমস্যা",
  "Communicator Remarks": "বাণীবাহকের মন্তব্য",
  "Follow-up Date": "ফলোআপের তারিখ",
  "Follow-up Reason": "ফলোআপের কারণ",
};
const STATUS_LABELS = { pending: "বাকি", completed: "সম্পন্ন" };

function ReadOnlyValue({ label, value }) {
  const displayValue = label.toLowerCase().includes("date") && value
    ? formatDateTime(value)
    : typeof value === "object" ? JSON.stringify(value) : String(value || "—");
  return (
    <div className="rounded-lg bg-white px-2.5 py-1.5">
      <div className="text-[9px] font-bold uppercase tracking-wide text-slate-400">{(FIELD_LABELS[label] || label).replace(/_/g, " ")}</div>
      <div className="mt-1 break-words text-xs font-semibold text-slate-700">{displayValue}</div>
    </div>
  );
}

function ConsultantLimitCard({ executives, onClose, onSaved }) {
  // One shared limit for every communicator. If everyone already has the same value, show it; otherwise start blank.
  const isMixed = (key) => new Set(executives.map((user) => user[key] ?? "")).size > 1;
  const commonValue = (key) => {
    const values = new Set(executives.map((user) => user[key] ?? ""));
    return values.size === 1 ? String([...values][0]) : "";
  };
  const [taskLimit, setTaskLimit] = useState(() => commonValue("daily_task_limit"));
  const [followupLimit, setFollowupLimit] = useState(() => commonValue("daily_followup_limit"));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const mixed = isMixed("daily_task_limit") || isMixed("daily_followup_limit");

  function parseLimit(value, label) {
    if (String(value).trim() === "") return { value: null }; // blank = Limitless
    const number = Number(value);
    if (!Number.isInteger(number) || number < 1) return { error: `${label} অবশ্যই ১ বা তার বেশি পূর্ণ সংখ্যা হতে হবে।` };
    return { value: number };
  }

  async function save() {
    const task = parseLimit(taskLimit, "করণীয়ের লিমিট");
    if (task.error) return setError(task.error);
    const followup = parseLimit(followupLimit, "ফলোআপের লিমিট");
    if (followup.error) return setError(followup.error);
    if (executives.length === 0) return setError("কোনো সক্রিয় বাণীবাহক নেই।");

    setSaving(true);
    setError("");
    const payload = { daily_task_limit: task.value, daily_followup_limit: followup.value };
    const results = await Promise.allSettled(executives.map((user) => setUserLimits(user.id, payload)));
    const updated = results.filter((r) => r.status === "fulfilled").map((r) => r.value.data);
    if (updated.length) onSaved(updated);
    const failed = results.filter((r) => r.status === "rejected");
    setSaving(false);
    if (failed.length === 0) {
      onClose();
    } else {
      const detail = failed[0].reason?.response?.data?.detail;
      setError(`${failed.length} জনের লিমিট সংরক্ষণ করা যায়নি।${detail ? ` (${detail})` : ""} আবার চেষ্টা করুন।`);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/40 p-4" onMouseDown={onClose}>
      <div className="max-h-[85vh] w-full max-w-md overflow-auto rounded-2xl bg-white p-5 shadow-2xl" onMouseDown={(event) => event.stopPropagation()}>
        <div className="mb-4 flex items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-black text-slate-900">দৈনিক লিমিট</h2>
            <p className="mt-0.5 text-xs text-slate-500">একবার সেট করলেই সব বাণীবাহকের জন্য প্রযোজ্য হবে। খালি রাখলে সীমাহীন।</p>
          </div>
          <button onClick={onClose} className="shrink-0 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-bold text-slate-600">বন্ধ</button>
        </div>

        {error && <div className="mb-3 rounded-lg bg-rose-50 px-3 py-2 text-xs font-semibold text-rose-600">{error}</div>}

        <div className="mb-3 rounded-lg bg-blue-50 px-3 py-2 text-xs font-semibold text-blue-800">
          {executives.length} জন বাণীবাহকের সবার জন্য এই লিমিট বসবে।
        </div>
        {mixed && (
          <div className="mb-3 rounded-lg bg-amber-50 px-3 py-2 text-xs font-semibold text-amber-800">
            এখন বাণীবাহকদের লিমিট আলাদা আছে। সংরক্ষণ করলে সবার লিমিট একই হয়ে যাবে।
          </div>
        )}

        <div className="grid gap-3">
          <label className="text-xs font-bold text-slate-600">
            প্রতিদিন সর্বোচ্চ করণীয় এসাইন
            <input type="number" min="1" placeholder="সীমাহীন" value={taskLimit}
              onChange={(event) => { setTaskLimit(event.target.value); setError(""); }} className="input mt-1" />
          </label>
          <label className="text-xs font-bold text-slate-600">
            প্রতিদিন সর্বোচ্চ ফলোআপ
            <input type="number" min="1" placeholder="সীমাহীন" value={followupLimit}
              onChange={(event) => { setFollowupLimit(event.target.value); setError(""); }} className="input mt-1" />
          </label>
        </div>

        <div className="mt-5 flex justify-end gap-2">
          <button type="button" onClick={onClose} className="rounded-lg border border-slate-200 px-4 py-2.5 text-xs font-semibold text-slate-600 hover:bg-slate-50">বাতিল</button>
          <button type="button" onClick={save} disabled={saving}
            className="rounded-lg bg-blue-600 px-5 py-2.5 text-xs font-bold text-white hover:bg-blue-700 disabled:opacity-50">
            {saving ? "সংরক্ষণ হচ্ছে..." : "সবার জন্য সংরক্ষণ করুন"}
          </button>
        </div>
      </div>
    </div>
  );
}

// What a row is: a lead (with where it came from) or the follow-up of which lead.
function TaskKindLabel({ task }) {
  if (task.task_kind === "FOLLOWUP") {
    return (
      <div className="truncate text-[10px] font-bold text-slate-500" title={task.followup_of ? `${task.followup_of}-এর ফলোআপ` : "ফলোআপ"}>
        <span className="uppercase tracking-wide text-[#5925DC]">ফলোআপ</span>
        {task.followup_of && <span className="font-semibold normal-case"> · {task.followup_of}-এর</span>}
      </div>
    );
  }
  if (task.task_kind !== "LEAD") return null;
  const source = task.registration_id ? "প্রোগ্রাম রেজিস্ট্রেশন" : (task.registration_data?.source || (task.project_name === "Manual Lead" ? "ম্যানুয়াল এন্ট্রি" : ""));
  return (
    <div className="truncate text-[10px] font-bold text-slate-500">
      <span className="uppercase tracking-wide text-slate-400">লিড</span>
      {source && <span className="font-semibold normal-case"> · {source}</span>}
    </div>
  );
}

function isOverdue(task) {
  if (!task.due_date || task.status === "completed") return false;
  return task.due_date.slice(0, 10) < todayDateInput();
}

/** "ফিল্টার" button: every task filter in one pop card (like the guest list). */
function TaskFilterButton({ activeCount, onReset, children }) {
  return <FilterPopover iconOnly activeCount={activeCount} onReset={onReset}>{children}</FilterPopover>;
}

/** C1 — the phone / e-mail of the lead being entered already exists. */
function fmtLeadTime(x) {
  try { return x ? new Date(x).toLocaleString("bn-BD", { dateStyle: "medium", timeStyle: "short" }) : ""; }
  catch { return x || ""; }
}

// Shown when the same guest was entered within 7 days: the old entry (data + who/when + edit log), editable if not done.
function RecentLeadCard({ lead, onEdit }) {
  const data = lead.data || {};
  const labels = data.manual_field_labels || {};
  const known = [["full_name", "নাম"], ["mobile", "মোবাইল"], ["email", "ইমেইল"], ["age", "বয়স"], ["profession", "পেশা"], ["location", "এলাকা"], ["remarks", "মন্তব্য"]];
  const knownKeys = new Set([...known.map(([k]) => k), "manual_field_labels"]);
  const rows = known.map(([k, l]) => [l, data[k]]).filter(([, v]) => v != null && String(v).trim() !== "");
  const extras = Object.keys(data).filter((k) => !knownKeys.has(k) && !k.startsWith("_") && data[k] != null && typeof data[k] !== "object" && String(data[k]).trim() !== "");
  const edits = lead.edits || [];
  return (
    <div className="mt-3 rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-slate-800">
      <div className="font-bold text-amber-800">{lead.message || "এই অতিথির জন্য গত ৭ দিনে একটি লিড এন্ট্রি হয়েছে — আবার এন্ট্রি দেওয়া যাবে না।"}</div>
      {!lead.id ? (
        <div className="mt-1 text-slate-600">আগের এন্ট্রিটি অন্য গ্রুপের, তাই এখানে দেখানো যাচ্ছে না।</div>
      ) : (
        <>
          <div className="mt-2 rounded-lg border border-amber-200 bg-white p-2">
            <div className="mb-1 text-[11px] font-bold text-slate-500">আগের এন্ট্রি</div>
            <div className="space-y-0.5">
              {rows.map(([l, v]) => (
                <div key={l} className="flex justify-between gap-2"><span className="text-slate-500">{l}</span><span className="text-right font-semibold text-slate-800">{String(v)}</span></div>
              ))}
              {extras.map((k) => (
                <div key={k} className="flex justify-between gap-2"><span className="text-slate-500">{labels[k] || k}</span><span className="text-right font-semibold text-slate-800">{String(data[k])}</span></div>
              ))}
            </div>
          </div>
          <div className="mt-1.5 text-slate-600">
            এন্ট্রি দিয়েছেন: <span className="font-semibold">{lead.entered_by || "—"}</span>{lead.entered_at ? ` · ${fmtLeadTime(lead.entered_at)}` : ""}
            {lead.completed && <span className="ml-1 rounded bg-emerald-100 px-1.5 py-0.5 font-bold text-emerald-700">সম্পন্ন — সম্পাদনা করা যাবে না</span>}
          </div>
          {edits.length > 0 && (
            <div className="mt-1 text-slate-600">
              <span className="font-semibold">সম্পাদনার ইতিহাস:</span>
              <ul className="ml-4 list-disc">{edits.slice().reverse().map((e, i) => (<li key={i}>{e.name || "—"} · {fmtLeadTime(e.at)}</li>))}</ul>
            </div>
          )}
          {onEdit && (
            <button type="button" onClick={onEdit} className="mt-2 rounded-lg bg-[#2554C7] px-3 py-1.5 text-xs font-bold text-white hover:bg-[#1D45A6]">আগের এন্ট্রি সম্পাদনা করুন</button>
          )}
        </>
      )}
    </div>
  );
}

function DuplicateLeadNotice({ matches, blocked, busy, onOpen, onConfirm }) {
  return (
    <div className="mt-3 rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900">
      <div className="font-black">⚠ এই মোবাইল নম্বর / ইমেইল দিয়ে আগেই এন্ট্রি আছে</div>
      <ul className="mt-1.5 space-y-1">
        {matches.map((m, i) => (
          <li key={m.customer_id || i} className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
            {m.visible ? (
              <>
                <b>{m.full_name || "নামহীন অতিথি"}</b>
                <span className="text-amber-800">{[m.mobile, m.email].filter(Boolean).join(" · ")}</span>
                <span className="text-amber-700">· লিড {m.leads}টি{m.last_entry_at ? ` · শেষ এন্ট্রি ${formatDate(m.last_entry_at)}` : ""}{m.last_entered_by ? ` (${m.last_entered_by})` : ""}{m.open_task ? " · খোলা করণীয় আছে" : ""}</span>
                {m.customer_id && <button type="button" onClick={() => onOpen(m.customer_id)} className="font-bold text-blue-700 hover:underline">প্রোফাইল দেখুন</button>}
              </>
            ) : (
              <span>অন্য একটি গ্রুপে এই {m.matched_on?.includes("mobile") ? "নম্বর" : "ইমেইল"} দিয়ে অতিথি আছেন (বিস্তারিত দেখার অনুমতি নেই)</span>
            )}
          </li>
        ))}
      </ul>
      {blocked ? (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <span className="font-semibold">তবুও নতুন লিড হিসেবে এন্ট্রি দিতে চান? (একই অতিথির প্রোফাইলে যোগ হবে)</span>
          <button type="button" disabled={busy} onClick={onConfirm} className="rounded-lg bg-amber-600 px-3 py-1.5 font-bold text-white hover:bg-amber-700 disabled:opacity-60">
            {busy ? "সংরক্ষণ হচ্ছে…" : "তবুও এন্ট্রি দিন"}
          </button>
        </div>
      ) : (
        <div className="mt-1.5 text-amber-700">সংরক্ষণ করলে আরেকবার নিশ্চিত করতে বলা হবে।</div>
      )}
    </div>
  );
}


// প্রগ্রেস: guests who registered through a program-form link this person sent
// (the "individual" link: no new lead task). Same number goes into the daily report.
function ProgressList({ rows, offset = 0, onOpen }) {
  if (!rows.length) {
    return (
      <div className="rounded-xl border border-dashed border-slate-300 bg-white py-16 text-center text-sm text-slate-400">
        আপনার পাঠানো প্রোগ্রাম ফর্মের লিংকে এখনো কেউ রেজিস্ট্রেশন করেননি।
      </div>
    );
  }
  return (
    <div className="-mx-2.5 min-w-0 overflow-hidden border-y border-slate-200 bg-white md:-mx-3">
      <p className="border-b border-slate-100 bg-slate-50 px-3 py-2 text-[11px] text-slate-500">
        আপনি যে প্রোগ্রাম ফর্মের লিংক (নির্দিষ্ট অতিথির জন্য — নতুন লিড হয় না) পাঠিয়েছেন, সেই লিংকে যাঁরা ফর্ম জমা দিয়েছেন। প্রতিদিনের সংখ্যা দৈনিক রিপোর্টে নিজে বসে যায়।
      </p>
      <ListScrollArea>
        <table className="w-full min-w-[640px] border-collapse text-left text-xs">
          <thead>
            <tr className="border-b border-slate-200 bg-slate-50 text-[11px] font-bold text-slate-500">
              <th className="w-12 px-2 py-2 text-center">ক্রম</th>
              <th className="px-3 py-2">অতিথি</th>
              <th className="px-3 py-2">মোবাইল</th>
              <th className="px-3 py-2">প্রোগ্রাম</th>
              <th className="px-3 py-2">রেজিস্ট্রেশন আইডি</th>
              <th className="px-3 py-2">জমার সময়</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr
                key={r.id}
                onClick={() => r.customer_id && onOpen(r.customer_id)}
                className={`border-b border-slate-100 ${r.customer_id ? "cursor-pointer hover:bg-indigo-50/50" : ""} ${r.complete ? "" : "bg-rose-50"}`}
                title={r.complete ? (r.customer_id ? "অতিথির প্রোফাইল খুলুন" : undefined) : "অসম্পূর্ণ — পেমেন্ট এখনো হয়নি"}
              >
                <td className="px-2 py-2 text-center font-mono text-[11px] font-bold text-slate-400">{offset + i + 1}</td>
                <td className="max-w-[220px] truncate px-3 py-2 font-semibold text-slate-800">{r.guest_name || "—"}</td>
                <td className="whitespace-nowrap px-3 py-2 tabular-nums text-slate-600">{r.mobile || "—"}</td>
                <td className="max-w-[220px] truncate px-3 py-2 text-slate-600" title={r.project_name}>{r.project_name || "—"}</td>
                <td className="whitespace-nowrap px-3 py-2 font-mono text-[11px] text-slate-500">{r.reg_id}</td>
                <td className="whitespace-nowrap px-3 py-2 text-slate-500">
                  {formatDateTime(r.created_at)}
                  {!r.complete && <span className="ml-1.5 rounded bg-rose-100 px-1.5 py-0.5 text-[10px] font-bold text-rose-700">অসম্পূর্ণ</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </ListScrollArea>
    </div>
  );
}
