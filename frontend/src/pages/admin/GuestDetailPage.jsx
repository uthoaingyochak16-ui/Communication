import GuestProgressTree from "./GuestProgressTree.jsx";
import SuggestionHint from "../../components/SuggestionHint.jsx";
import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import {
  deleteCustomer, getCustomerProfile, listCustomerFields, setRegistrationAttendance,
  updateCustomer, updateTask, uploadCustomerProfileImage, changeFollowupDate,
  addProgramEntry, updateProgramEntry, deleteProgramEntry, addProgramNote, deleteProgramNote, listProjects, listUsers, createCustomerFollowup,
  editFollowupForm, mergeGuestLeads, setCustomerGlobal, updateStages, listSavedProgramNames,
} from "../../api/guest.js";
import { createPortal } from "react-dom";
import LeadFormModal from "../../components/LeadFormModal.jsx";
import { ageFromDob, dedupeEntries } from "../../utils/dataArrangement.js";
import CallButton from "../../components/CallButton.jsx";
import ConfirmCard from "../../components/ConfirmCard.jsx";
import { parseCallTime, secondsToClock } from "../../utils/callStore.js";
import ContactInput from "../../components/ContactInput.jsx";
import MergeProfileModal from "../../components/MergeProfileModal.jsx";
import FamilyPanel from "../../components/FamilyLinks.jsx";
import { isValidEmail, isValidPhone, EMAIL_HINT, PHONE_HINT } from "../../utils/contactValidation.js";
import ImageCropModal from "../../components/ImageCropModal.jsx";
import ImageLightbox from "../../components/ImageLightbox.jsx";
import { profileImageSrc } from "../../components/ProfileAvatar.jsx";
import { useAdminPageTitle } from "../../components/AdminPageTitleContext.jsx";
import usePermissions from "../../hooks/usePermissions.js";
import useStages from "../../hooks/useStages.js";
import useFollowupOptions from "../../hooks/useFollowupOptions.js";
import OptionDropdown from "../../components/OptionDropdown.jsx";
import { useRealtimeRefresh } from "../../realtime/RealtimeContext.jsx";
import { EditIcon, TrashIcon } from "../../components/Icons.jsx";
import { dhakaDateKey, formatDate, formatDateTime, formatTime, parseDhakaDate } from "../../utils/format.js";
import { localDate, localDateTime } from "../../utils/localTime.js";
import DateInput from "../../components/DateInput.jsx";
import UserPicker from "../../components/UserPicker.jsx";

// Guest profile: one fixed header + three tabs, sized to the screen (only the
// inner lists scroll). The Tasks list opens a guest's task here: the follow-up
// table shows the history and the open task as an input row that completes it.

const STAGE_BADGE = {
  New: "bg-slate-100 text-slate-700 ring-slate-300",
  Interested: "bg-sky-50 text-sky-700 ring-sky-200",
  Dropped: "bg-rose-50 text-rose-700 ring-rose-200",
  Counselling: "bg-amber-50 text-amber-700 ring-amber-200",
  Associate: "bg-violet-50 text-violet-700 ring-violet-200",
  "Course Acc": "bg-indigo-50 text-indigo-700 ring-indigo-200",
  "Potential Batch": "bg-teal-50 text-teal-700 ring-teal-200",
  QG: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  Quantier: "bg-green-50 text-green-700 ring-green-200",
  QPM: "bg-fuchsia-50 text-fuchsia-700 ring-fuchsia-200",
  Ardentiar: "bg-orange-50 text-orange-700 ring-orange-200",
  Organier: "bg-cyan-50 text-cyan-700 ring-cyan-200",
  Foreigner: "bg-lime-50 text-lime-700 ring-lime-200",
};
const TABS = [
  { key: "info", label: "ব্যক্তিগত তথ্য" },
  { key: "programs", label: "প্রোগ্রাম" },
  { key: "history", label: "ফলোআপ" },
  { key: "leads", label: "সব লিড" },
  { key: "progress", label: "অগ্রগতি" },
];
const TAB_STORAGE = "qf_guest_profile_tab";
const TYPE_LABEL = { REGISTRATION: "রেজিস্ট্রেশন", INITIAL_CONTACT: "প্রথম যোগাযোগ", FOLLOWUP: "ফলোআপ" };

const FIXED_FIELDS = [
  ["full_name", "নাম"], ["mobile", "মোবাইল"], ["email", "ইমেইল"], ["age", "বয়স"],
  ["location", "এলাকা"], ["profession", "পেশা"], ["father_name", "পিতার নাম"], ["mother_name", "মাতার নাম"],
];

function StageBadge({ stage, className = "" }) {
  if (!stage) return <span className="text-xs text-slate-400">—</span>;
  return (
    <span className={`inline-flex items-center rounded-md px-2 py-0.5 text-[11px] font-bold ring-1 ring-inset ${STAGE_BADGE[stage] || "bg-slate-50 text-slate-600 ring-slate-200"} ${className}`}>
      {stage}
    </span>
  );
}

// Drafts of every input on this page live in the browser until saved /
// completed, so leaving the page and coming back keeps what was typed.
const draftStore = {
  read(key) {
    try { return JSON.parse(localStorage.getItem(key) || "null"); } catch { return null; }
  },
  write(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* storage full / blocked */ }
  },
  clear(key) {
    try { localStorage.removeItem(key); } catch { /* storage blocked */ }
  },
};

function fmtDate(value, withTime = false) {
  if (!value) return "—";
  return withTime
    ? formatDateTime(value)
    : formatDate(value);
}

function fmtDuration(seconds) {
  if (!seconds) return "";
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${m}:${String(s).padStart(2, "0")}`;
}

function NextFollowup({ plan, short = false }) {
  if (!plan.followup_active) return <span className="font-semibold text-rose-700">ফলোআপ বন্ধ (Dropped)</span>;
  if (!plan.next_followup_date) return <span className="text-slate-400">{short ? "নেই" : "পরের ফলোআপ নেই"}</span>;
  const nextFollowupDay = dhakaDateKey(plan.next_followup_date);
  const overdue = Boolean(nextFollowupDay) && nextFollowupDay < localDate();
  return (
    <span className={`font-semibold ${overdue ? "text-rose-700" : "text-emerald-700"}`}>
      {fmtDate(plan.next_followup_date)}
      {overdue && <span className="ml-1 rounded bg-rose-600 px-1 py-px text-[10px] font-bold text-white">সময় পেরিয়েছে</span>}
    </span>
  );
}

export default function CustomerDetailPage({ currentUser, onLoggedOut }) {
  const { id } = useParams();
  const navigate = useNavigate();
  const { can } = usePermissions(currentUser);
  const isAdmin = currentUser?.role === "admin" || Boolean(currentUser?.is_super_admin);
  const canEdit = currentUser?.role !== "user";
  // registrations (added automatically) — only guest editors may change them
  const canManageGuest = isAdmin || can("guests.manage");
  const canSetAttendance = canManageGuest || can("guests.attendance");
  const canDelete = isAdmin || can("guests.delete");

  const [profile, setProfile] = useState(null);
  useAdminPageTitle(profile?.guest?.full_name || null);
  const [fieldSchema, setFieldSchema] = useState([]);
  const [pageError, setPageError] = useState("");
  const [notice, setNotice] = useState("");
  const [newFollowupOpen, setNewFollowupOpen] = useState(false);
  const [callResult, setCallResult] = useState(null);
  const [focusLead, setFocusLead] = useState("");
  useEffect(() => {
    const open = (event) => { setFocusLead(event.detail); setTab("leads"); };
    window.addEventListener("qf:open-lead", open);
    return () => window.removeEventListener("qf:open-lead", open);
  });
  useEffect(() => {
    if (!notice) return undefined;
    const timer = setTimeout(() => setNotice(""), 3500);
    return () => clearTimeout(timer);
  }, [notice]);
  // ?tab=history&task=<id> (from the Tasks list) wins over the remembered tab
  const [searchParams] = useSearchParams();
  const focusTaskId = searchParams.get("task") || "";
  const [tab, setTabState] = useState(() => {
    const fromUrl = searchParams.get("tab");
    if (TABS.some((t) => t.key === fromUrl)) return fromUrl;
    try { return localStorage.getItem(TAB_STORAGE) || "info"; } catch { return "info"; }
  });
  const setTab = (next) => {
    setTabState(next);
    try { localStorage.setItem(TAB_STORAGE, next); } catch { /* storage blocked */ }
  };
  const [cropFile, setCropFile] = useState(null);
  const [viewImage, setViewImage] = useState(false);
  const photoInputRef = useRef(null);
  const editingRef = useRef(false); // a realtime refresh must not reset an open edit

  const load = useCallback(() => {
    Promise.all([getCustomerProfile(id), listCustomerFields()])
      .then(([p, f]) => {
        setProfile(p.data);
        setFieldSchema(f.data || []);
      })
      .catch((err) => {
        if (err.response?.status === 401) onLoggedOut?.();
        // never jump to another list (user's rule): say it here, the person goes back themself
        else if (err.response?.status === 404) setPageError("এই অতিথির প্রোফাইল পাওয়া যায়নি, অথবা দেখার অনুমতি আপনার নেই।");
        else setPageError("অতিথির প্রোফাইল লোড করা যায়নি।");
      });
  }, [id, onLoggedOut]);

  useEffect(() => { load(); }, [load]);
  useRealtimeRefresh(["customers", "registrations", "tasks", "call_logs", "customer_fields", "customer_followups"], () => {
    if (!editingRef.current) load();
  });

  async function uploadPhoto(file, originalFile) {
    try {
      const res = await uploadCustomerProfileImage(id, file, originalFile);
      setProfile((p) => ({ ...p, guest: { ...p.guest, ...res.data } }));
    } catch (err) {
      setPageError(err.response?.data?.detail || "ছবি আপলোড করা যায়নি।");
    } finally {
      setCropFile(null);
    }
  }

  const [confirmDelete, setConfirmDelete] = useState(false);
  async function handleDelete() {
    await deleteCustomer(id);
    navigate("/admin/customers");
  }

  if (!profile) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-3 text-sm text-slate-500">
        <span>{pageError || "লোড হচ্ছে…"}</span>
        {pageError && (
          <button type="button" onClick={() => navigate(-1)}
            className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-bold text-slate-700 hover:bg-slate-50">
            ← আগের পেজে ফিরে যান
          </button>
        )}
      </div>
    );
  }
  const { guest, plan } = profile;
  // another group's admin: the profile read only — no edit, no call, no follow-up tab (user's rule)
  const viewOnly = profile.access === "view";
  const canEditHere = canEdit && !viewOnly;
  // edit: "guests.manage", or the communicator this guest is assigned to (server decides: profile.can_edit)
  const canManageHere = (canManageGuest || !!profile.can_edit) && !viewOnly;
  const canCreateFollowup = canManageHere && (currentUser?.role !== "user" || can("tasks.assign"));
  const canDeleteHere = canDelete && !viewOnly;
  const tabs = viewOnly ? TABS.filter((t) => t.key !== "history" && t.key !== "progress") : TABS;
  const shownTab = tabs.some((t) => t.key === tab) ? tab : "info";
  async function toggleGlobal() {
    const next = !profile.is_global;
    if (!confirm(next ? "এই অতিথিকে সব গ্রুপের জন্য (Global) করবেন? সব গ্রুপ দেখতে ও কাজ করতে পারবে।"
      : "Global বন্ধ করবেন? তখন শুধু অতিথির নিজের গ্রুপ আর যাকে দেওয়া আছে তিনি কাজ করতে পারবেন।")) return;
    try {
      await setCustomerGlobal(id, next);
      setProfile((p) => ({ ...p, is_global: next }));
    } catch (err) {
      setPageError(err.response?.data?.detail || "Global বদলানো যায়নি।");
    }
  }
  const initials = (guest.full_name || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
  const imageSrc = guest.profile_image_url ? profileImageSrc(guest.profile_image_original_url || guest.profile_image_url) : "";
  const actionable = profile.open_tasks.filter((t) => t.can_complete);
  // the row a header call belongs to: the task we came for, else the most overdue one
  const callTargetId = (actionable.find((t) => String(t.id) === String(focusTaskId))
    || [...actionable].sort((a, b) => parseDhakaDate(a.due_date || a.created_at) - parseDhakaDate(b.due_date || b.created_at))[0])?.id || null;

  return (
    <div className="qf-edge qf-strips flex flex-col gap-2 text-[13px] md:h-full md:min-h-0">
      {/* ── Guest header: COMPACT (user, 14 Dec 2026: "compact design") — one ~56 px row on desktop: picture, name +
          stage / Global, one small line of facts; small actions on the right. Phone: the actions wrap to their own
          row (44 px to tap). Never a sideways scroll. ── */}
      <header data-testid="guest-header" className="flex flex-shrink-0 flex-wrap items-center gap-x-3 gap-y-2 rounded-lg border border-slate-200 bg-white px-3 py-2">
        <div className="relative flex-shrink-0">
          <button type="button" onClick={() => imageSrc && setViewImage(true)} aria-label={imageSrc ? "ছবি বড় করে দেখুন" : "ছবি"}
            className="flex h-14 w-14 items-center justify-center overflow-hidden rounded-full bg-indigo-600 text-base font-black text-white focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400">
            {imageSrc ? <img src={imageSrc} alt={guest.full_name} className="h-full w-full object-cover" /> : initials}
          </button>
          {canManageHere && (
            <>
              <input ref={photoInputRef} type="file" accept="image/*" className="hidden" onChange={(e) => {
                const file = e.target.files?.[0];
                e.target.value = "";
                if (file && file.type.startsWith("image/")) setCropFile(file);
              }} />
              <button type="button" onClick={() => photoInputRef.current?.click()} title="ছবি বদলান" aria-label="ছবি বদলান"
                className="absolute -bottom-1 -right-1 flex h-5 w-5 items-center justify-center rounded-full border-2 border-white bg-slate-700 text-white hover:bg-slate-800">
                <i className="ti ti-camera text-[10px]" aria-hidden="true" />
              </button>
            </>
          )}
        </div>

        <div className="min-w-0 flex-1 basis-[14rem]">
          <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5">
            <h1 className="min-w-0 truncate text-[15px] font-black leading-5 text-slate-900" title={guest.full_name || ""}>{guest.full_name || "নামহীন অতিথি"}</h1>
            {guest.stage && <StageBadge stage={guest.stage} />}
            {profile.is_global && (
              <span className="rounded-md bg-sky-50 px-1.5 py-0.5 text-[10.5px] font-bold text-sky-800 ring-1 ring-inset ring-sky-200" title="সব গ্রুপ এই অতিথির সাথে কাজ করতে পারে">Global</span>
            )}
            {viewOnly && (
              <span className="rounded-md bg-amber-50 px-1.5 py-0.5 text-[10.5px] font-bold text-amber-800 ring-1 ring-inset ring-amber-200" title="অন্য গ্রুপের অতিথি — সম্পাদনা ও ফলোআপ শুধু ওই গ্রুপের এডমিন ও যাকে দেওয়া আছে তিনি পারেন">শুধু দেখার জন্য</span>
            )}
          </div>
          <div className="mt-0.5 flex min-w-0 flex-wrap items-center gap-x-2.5 gap-y-0.5 text-[12px] text-slate-500">
            {guest.mobile && <a href={`tel:${guest.mobile}`} className="inline-flex items-center gap-1 hover:text-indigo-600"><i className="ti ti-phone text-[12px]" aria-hidden="true" />{guest.mobile}</a>}
            {guest.email && <a href={`mailto:${guest.email}`} className="inline-flex min-w-0 max-w-[14rem] items-center gap-1 truncate hover:text-indigo-600" title={guest.email}><i className="ti ti-mail text-[12px]" aria-hidden="true" /><span className="truncate">{guest.email}</span></a>}
            {/* who works with this guest (user, 19 Dec 2026): the communicator of the open task, else the last one */}
            {!viewOnly && (
              <span data-testid="guest-communicator" className="inline-flex min-w-0 items-center gap-1" title="এই অতিথির দায়িত্বে থাকা বাণীবাহক">
                <i className="ti ti-user-check text-[12px]" aria-hidden="true" />দায়িত্বে:{" "}
                {plan.communicator
                  ? <b className="max-w-[12rem] truncate font-bold text-[#2554C7]">{plan.communicator}</b>
                  : <span className="text-slate-400">এসাইন হয়নি</span>}
              </span>
            )}
            {!viewOnly && <span className="inline-flex items-center gap-1"><i className="ti ti-calendar-event text-[12px]" aria-hidden="true" />পরের ফলোআপ: <NextFollowup plan={plan} short /></span>}
            <span className="whitespace-nowrap"><b className="font-bold text-indigo-700">আবেদন: {profile.applied}</b> · <b className="font-bold text-emerald-700">উপস্থিত: {profile.attended}</b></span>
          </div>
        </div>

        <div className="flex w-full items-center gap-1.5 sm:ml-auto sm:w-auto">
          {guest.mobile && canEditHere && (
            <CallButton phone={guest.mobile} name={guest.full_name} customerId={guest.id} taskId={callTargetId || undefined} label="কল"
              className="inline-flex h-[44px] flex-1 items-center justify-center gap-1 rounded-lg bg-emerald-600 px-3 text-xs font-bold text-white hover:bg-emerald-700 disabled:opacity-50 sm:h-8 sm:flex-none"
              onEnded={({ answered, seconds }) => {
                setCallResult({ answered, seconds, at: Date.now() });
                if (callTargetId) {
                  setTab("history");
                  setNotice(answered ? "কলের সময় ফলোআপ সারিতে বসানো হয়েছে — বাকিটা পূরণ করে সম্পন্ন করুন" : "কল রিসিভ হয়নি — ফলোআপ সারিতে বসানো হয়েছে");
                }
              }}
              onError={(msg) => setPageError(msg)} />
          )}
          {!viewOnly && (canCreateFollowup ? (
            <button type="button" onClick={() => setNewFollowupOpen(true)}
              className="inline-flex h-[44px] flex-1 items-center justify-center gap-1 whitespace-nowrap rounded-lg bg-indigo-600 px-3 text-xs font-bold text-white hover:bg-indigo-700 sm:h-8 sm:flex-none">
              <i className="ti ti-calendar-plus text-[14px]" aria-hidden="true" /> নতুন ফলোআপ
            </button>
          ) : actionable.length ? (
            <button type="button" onClick={() => {
              setTab("history");
              setTimeout(() => document.querySelector(`[data-open-task="${actionable[0].id}"]`)?.scrollIntoView({ block: "center" }), 100);
            }} className="inline-flex h-[44px] flex-1 items-center justify-center whitespace-nowrap rounded-lg bg-indigo-600 px-3 text-xs font-bold text-white hover:bg-indigo-700 sm:h-8 sm:flex-none">
              + ফলোআপ দিন
            </button>
          ) : null)}
          {currentUser?.is_super_admin && (
            <button type="button" onClick={toggleGlobal} title={profile.is_global ? "Global বন্ধ করুন" : "Global করুন"}
              aria-label={profile.is_global ? "Global বন্ধ করুন" : "Global করুন"} aria-pressed={profile.is_global}
              className={`inline-flex h-[44px] w-[44px] flex-shrink-0 items-center justify-center rounded-lg border sm:h-8 sm:w-8 ${profile.is_global ? "border-sky-200 bg-sky-50 text-sky-700 hover:bg-sky-100" : "border-slate-200 text-slate-500 hover:bg-slate-50"}`}>
              <i className={`ti ${profile.is_global ? "ti-world-off" : "ti-world"} text-[15px]`} aria-hidden="true" />
            </button>
          )}
          {canDeleteHere && (
            <button type="button" onClick={() => setConfirmDelete(true)} title="প্রোফাইল মুছুন" aria-label="প্রোফাইল মুছুন"
              className="inline-flex h-[44px] w-[44px] flex-shrink-0 items-center justify-center rounded-lg border border-rose-200 text-rose-600 hover:bg-rose-50 sm:h-8 sm:w-8">
              <TrashIcon className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      </header>

      {confirmDelete && (
        <ConfirmCard title="অতিথির প্রোফাইল মুছবেন?" subtitle={[guest.full_name, guest.phone].filter(Boolean).join(" · ")}
          onClose={() => setConfirmDelete(false)} onConfirm={handleDelete}>
          <p><b>{guest.full_name || "এই অতিথি"}</b>-এর প্রোফাইল মুছে যাবে।{!currentUser?.is_super_admin && " অন্য গ্রুপেও থাকলে শুধু আপনার গ্রুপ থেকে সরবে।"}</p>
          <p className="font-semibold text-[#B42318]">এটি ফেরানো যাবে না।</p>
        </ConfirmCard>
      )}
      {pageError && <div className="flex-shrink-0 rounded-lg bg-rose-50 px-3 py-1.5 text-xs font-semibold text-rose-700">{pageError}</div>}
      {notice && <div className="flex-shrink-0 rounded-lg bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-700">{notice}</div>}

      {/* ── Tabs (stay on top on mobile) ── */}
      <nav className="qf-stick-top sticky top-0 z-10 flex flex-shrink-0 gap-1 rounded-lg border border-slate-200 bg-white p-1">
        {tabs.map((t) => (
          <button key={t.key} type="button" onClick={() => setTab(t.key)}
            className={`flex-1 rounded-lg px-2 py-1.5 text-xs font-bold transition-colors md:flex-none md:px-4 ${shownTab === t.key ? "bg-indigo-600 text-white" : "text-slate-600 hover:bg-slate-100"}`}>
            {t.label}
            {t.key === "history" && <span className="ml-1 opacity-70">({profile.timeline.filter((e) => e.type !== "REGISTRATION").length})</span>}
            {t.key === "history" && actionable.length > 0 && <span className="ml-1 rounded-full bg-rose-500 px-1.5 text-[10px] text-white">{actionable.length}</span>}
            {t.key === "leads" && <span className="ml-1 opacity-70">({(profile.leads || []).length})</span>}
          </button>
        ))}
      </nav>

      <section className="flex min-h-0 flex-1 flex-col">
        {shownTab === "info" && (
          <PersonalInfo guest={guest} fieldSchema={fieldSchema} canEdit={canManageHere} editingRef={editingRef}
            onSaved={(updated) => setProfile((p) => ({ ...p, guest: { ...p.guest, ...updated } }))}
            onMerged={() => load()} />
        )}
        {shownTab === "programs" && (
          <Programs profile={profile} canEdit={canEditHere && can("guests.programs_edit")} canSetAttendance={canSetAttendance && !viewOnly} customerId={id} onReload={load} />
        )}
        {shownTab === "leads" && (
          <AllLeads leads={profile.leads || []} focusId={focusLead} customerId={id}
            onChanged={(message) => { if (message) setNotice(message); load(); }} />
        )}
        {shownTab === "progress" && !viewOnly && (
          <GuestProgressTree customerId={id} guestName={guest.full_name}
            refreshKey={`${profile.timeline.length}|${profile.open_tasks.map((t) => t.id).join(",")}|${(profile.leads || []).length}`} />
        )}
        {shownTab === "history" && !viewOnly && (
          <History profile={profile} currentUser={currentUser} focusTaskId={focusTaskId}
            callResult={callResult} callTargetId={callTargetId}
            onCompleted={() => { setNotice("করণীয় সম্পন্ন হয়েছে ✓"); setCallResult(null); load(); }}
            onEdited={() => { setNotice("ফলোআপ ফর্ম সংশোধন হয়েছে ✓"); load(); }} />
        )}
        {newFollowupOpen && canCreateFollowup && !viewOnly && (
          <NewFollowupModal
            guest={profile.guest}
            currentUser={currentUser}
            canAssign={isAdmin || can("tasks.assign")}
            onClose={() => setNewFollowupOpen(false)}
            onCreated={() => { setNewFollowupOpen(false); setNotice("নতুন ফলোআপ শুরু হয়েছে ✓"); load(); }}
          />
        )}
      </section>

      {viewImage && imageSrc && <ImageLightbox src={imageSrc} alt={guest.full_name} onClose={() => setViewImage(false)} />}
      {cropFile && (
        <ImageCropModal title="অতিথির ছবি ক্রপ করুন" file={cropFile}
          onClose={(message) => { setCropFile(null); if (message) setPageError(message); }} onDone={uploadPhoto} />
      )}
    </div>
  );
}

/* ───────────────────────── Tab 1: Personal info ───────────────────────── */

// "full_name" → "Full name" (raw keys from manual / partner leads)
function prettyLabel(key) {
  const text = String(key || "");
  if (/[A-Z\s/]|[ঀ-৿]/.test(text)) return text;
  const words = text.replace(/[_-]+/g, " ").trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

const HIDDEN_EXTRA = new Set(["date_of_birth"]);

function InfoItem({ label, children, action }) {
  return (
    <div className="flex min-w-0 items-baseline gap-2 border-b border-slate-100 py-1.5 last:border-b-0">
      <dt className="w-40 flex-shrink-0 text-[13px] font-bold text-slate-900">{label}</dt>
      <dd className="min-w-0 flex-1 break-words text-[13px] text-slate-600">{children}</dd>
      {action}
    </div>
  );
}

// bare: part of a bigger card (no own border / box)
function InfoSection({ title, children, action, bare = false }) {
  return (
    <section className={bare ? "px-3 py-2" : "rounded-lg border border-slate-200 bg-white px-3 py-2"}>
      {(title || action) && (
        <div className="flex items-center justify-between gap-2 pb-1">
          <h3 className="text-[12px] font-bold uppercase tracking-wide text-slate-500">{title}</h3>
          {action}
        </div>
      )}
      <dl className="grid grid-cols-1 gap-x-8 md:grid-cols-2">{children}</dl>
    </section>
  );
}

// every number / e-mail of the guest, main one first ("mobiles" / "emails" from the API)
function allOf(guest, key) {
  const list = key === "mobile" ? guest.mobiles : guest.emails;
  return list?.length ? list : guest[key] ? [guest[key]] : [];
}

function splitList(text) {
  return String(text || "").split(/[,;\n،।]+/).map((v) => v.trim()).filter(Boolean);
}

function PersonalInfo({ guest, fieldSchema, canEdit, editingRef, onSaved, onMerged }) {
  const [mergeAsk, setMergeAsk] = useState(null); // profiles that have a typed number / e-mail
  const [showMerge, setShowMerge] = useState(false);
  const draftKey = `qf_guest_edit_${guest.id}`;
  const [editing, setEditing] = useState(() => Boolean(draftStore.read(`qf_guest_edit_${guest.id}`)));
  const [form, setForm] = useState(() => draftStore.read(`qf_guest_edit_${guest.id}`) || {});
  const [restored] = useState(() => Boolean(draftStore.read(`qf_guest_edit_${guest.id}`)));
  useEffect(() => {
    editingRef.current = editing;
    if (!editing) return undefined;
    draftStore.write(draftKey, form);
    return undefined;
  }, [form, editing, draftKey, editingRef]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const extraFields = fieldSchema.filter((f) => !FIXED_FIELDS.some(([key]) => key === f.key));
  const schemaKeys = new Set(extraFields.map((f) => f.key));
  const extras = Object.entries(guest.extra_data || {})
    .filter(([key, value]) => !schemaKeys.has(key) && !HIDDEN_EXTRA.has(key) && value !== "" && value != null && typeof value !== "object");
  const dob = (guest.extra_data || {}).date_of_birth;
  const dobAge = ageFromDob(dob);

  // "+ নতুন তথ্য" — a label / value saved on this guest only (draft kept too)
  const newDraftKey = `qf_guest_new_info_${guest.id}`;
  const [adding, setAdding] = useState(() => Boolean(draftStore.read(newDraftKey)));
  const [newInfo, setNewInfo] = useState(() => draftStore.read(newDraftKey) || { label: "", value: "" });
  useEffect(() => {
    if (!adding) return undefined;
    draftStore.write(newDraftKey, newInfo);
    return undefined;
  }, [newInfo, adding, newDraftKey]);

  function startEdit() {
    setForm({
      ...Object.fromEntries(FIXED_FIELDS.map(([key]) => [key, guest[key] ?? ""])),
      mobile: allOf(guest, "mobile").join(", "),
      email: allOf(guest, "email").join(", "),
      extra_data: { ...(guest.extra_data || {}) },
    });
    setError("");
    setEditing(true);
    editingRef.current = true;
  }
  function stopEdit() {
    draftStore.clear(draftKey);
    setEditing(false);
    editingRef.current = false;
  }

  async function save(e, merge = false) {
    e?.preventDefault?.();
    const phones = splitList(form.mobile);
    const emails = splitList(form.email);
    if (!phones.length) { setError("অন্তত একটি মোবাইল নম্বর দিন।"); return; }
    const badPhone = phones.find((p) => !isValidPhone(p));
    if (badPhone) { setError(`"${badPhone}" — ${PHONE_HINT}`); return; }
    const badEmail = emails.find((e) => !isValidEmail(e));
    if (badEmail) { setError(`"${badEmail}" — ${EMAIL_HINT}`); return; }
    setSaving(true);
    setError("");
    try {
      const res = await updateCustomer(guest.id, { ...form, age: form.age === "" || form.age == null ? null : parseInt(form.age, 10), ...(merge ? { merge: true } : {}) });
      onSaved(res.data);
      stopEdit();
      setMergeAsk(null);
      if (merge) onMerged?.(); // programs / leads / history of the other profile are here now
    } catch (err) {
      const detail = err.response?.data?.detail;
      if (err.response?.status === 409 && detail?.code === "merge_needed") {
        setMergeAsk(detail.profiles || []);
        return;
      }
      setError(Array.isArray(detail) ? detail.map((d) => d.msg).join(", ") : typeof detail === "string" ? detail : detail?.message || "সংরক্ষণ করা যায়নি।");
    } finally {
      setSaving(false);
    }
  }

  async function saveExtra(patch, done) {
    setSaving(true);
    setError("");
    try {
      const res = await updateCustomer(guest.id, { extra_data: patch });
      onSaved(res.data);
      done?.();
    } catch (err) {
      setError(err.response?.data?.detail || "সংরক্ষণ করা যায়নি।");
    } finally {
      setSaving(false);
    }
  }
  function addInfo() {
    const label = newInfo.label.trim();
    if (!label || !String(newInfo.value).trim()) return setError("তথ্যের নাম ও মান দুটোই দিন।");
    if (FIXED_FIELDS.some(([, l]) => l.toLowerCase() === label.toLowerCase()) || (guest.extra_data || {})[label] !== undefined) {
      return setError(`"${label}" নামে তথ্য আগে থেকেই আছে — সম্পাদনা করে বদলান।`);
    }
    saveExtra({ [label]: String(newInfo.value).trim() }, () => {
      draftStore.clear(newDraftKey);
      setNewInfo({ label: "", value: "" });
      setAdding(false);
    });
  }
  function removeInfo(label) {
    if (!confirm(`"${label}" তথ্যটি মুছবেন?`)) return;
    saveExtra({ [label]: null });
  }

  const inputClass = "w-full rounded-md border border-slate-300 bg-white px-2 py-1 text-[13px] outline-none focus:border-indigo-500";
  const show = (value) => (value === "" || value == null ? <span className="text-slate-300">—</span> : String(value));
  const fixedInput = (key) => (key === "mobile" || key === "email" ? (
    <div>
      {splitList(form[key]).length > 1 ? (
        <input className={inputClass} type="text" value={form[key] ?? ""} onChange={(e) => setForm((f) => ({ ...f, [key]: e.target.value }))} />
      ) : (
        <ContactInput kind={key === "mobile" ? "phone" : "email"} required={key === "mobile"} className={inputClass}
          value={form[key] ?? ""} original={guest[key] ?? ""} onChange={(e) => setForm((f) => ({ ...f, [key]: e.target.value }))} />
      )}
      <div className="mt-0.5 text-[10.5px] text-slate-400">একাধিক হলে কমা (,) দিয়ে লিখুন — প্রথমটি প্রধান</div>
    </div>
  ) : (
    <input className={inputClass} type={key === "age" ? "number" : "text"} min={key === "age" ? 0 : undefined}
      value={form[key] ?? ""} onChange={(e) => setForm((f) => ({ ...f, [key]: e.target.value }))} />
  ));

  return (
    <form onSubmit={save} data-testid="guest-info-card" className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white">
      <div className="flex flex-shrink-0 flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-3 py-1.5">
        <h2 className="text-xs font-black uppercase tracking-wide text-slate-500">ব্যক্তিগত তথ্য</h2>
        <div className="flex flex-wrap gap-2">
          {canEdit && !editing && (
            <>
              <button type="button" onClick={() => { setAdding((v) => !v); setError(""); }}
                className="rounded-lg bg-indigo-600 px-3 py-1 text-xs font-bold text-white hover:bg-indigo-700">
                {adding ? "বন্ধ" : "+ নতুন তথ্য যোগ করুন"}
              </button>
              <button type="button" onClick={startEdit} className="flex items-center gap-1 rounded-lg border border-slate-200 px-3 py-1 text-xs font-bold text-slate-700 hover:border-indigo-300 hover:text-indigo-600">
                <EditIcon className="h-3.5 w-3.5" /> সম্পাদনা
              </button>
              <button type="button" onClick={() => setShowMerge(true)} title="একই ব্যক্তির অন্য প্রোফাইল এর সাথে একসাথে করুন"
                className="flex items-center gap-1 rounded-lg border border-slate-200 px-3 py-1 text-xs font-bold text-slate-700 hover:border-indigo-300 hover:text-indigo-600">
                <i className="ti ti-arrows-join text-[13px]" aria-hidden="true" /> প্রোফাইল মার্জ
              </button>
            </>
          )}
          {editing && (
            <>
              <button type="button" onClick={stopEdit} className="rounded-lg border border-slate-200 px-3 py-1 text-xs font-bold text-slate-600">বাতিল</button>
              <button type="submit" disabled={saving} className="rounded-lg bg-indigo-600 px-3 py-1 text-xs font-bold text-white disabled:opacity-60">{saving ? "সংরক্ষণ হচ্ছে…" : "সংরক্ষণ করুন"}</button>
            </>
          )}
        </div>
      </div>
      {error && <div className="mx-3 mt-2 flex-shrink-0 rounded-md bg-rose-50 px-2.5 py-1.5 text-xs font-semibold text-rose-700">{error}</div>}
      {showMerge && <MergeProfileModal guest={guest} onClose={() => setShowMerge(false)} onMerged={() => { setShowMerge(false); onMerged?.(); }} />}
      {mergeAsk && (
        /* a typed number / e-mail belongs to another profile: same person? → merge */
        <div className="mx-3 mt-2 flex-shrink-0 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2.5 text-xs text-amber-900">
          <div className="font-black">এই নম্বর / ইমেইল অন্য প্রোফাইলে আছে</div>
          <ul className="mt-1 space-y-0.5">
            {mergeAsk.map((p) => (
              <li key={p.customer_id}>• {p.visible ? <><b>{p.full_name || "নামহীন অতিথি"}</b> ({p.mobile})</> : "অন্য গ্রুপের একজন অতিথি (মার্জ করার অনুমতি নেই)"}</li>
            ))}
          </ul>
          <div className="mt-1.5">একই ব্যক্তি হলে দুটি প্রোফাইল একসাথে করুন — অন্যটির সব নম্বর, ইমেইল, প্রোগ্রাম, লিড ও ফলোআপ এখানে আসবে; আলাদা বাণীবাহক থাকলে সর্বশেষ জন বাকি কাজ পাবেন।</div>
          <div className="mt-2 flex flex-wrap gap-2">
            <button type="button" disabled={saving || mergeAsk.some((p) => !p.visible)} onClick={() => save(null, true)}
              className="rounded-lg bg-amber-600 px-3 py-1.5 font-bold text-white hover:bg-amber-700 disabled:opacity-50">
              {saving ? "মার্জ হচ্ছে…" : "হ্যাঁ, একসাথে (মার্জ) করুন"}
            </button>
            <button type="button" onClick={() => setMergeAsk(null)} className="rounded-lg border border-amber-300 px-3 py-1.5 font-bold text-amber-800">না, বাতিল</button>
          </div>
        </div>
      )}
      {editing && restored && !error && (
        <div className="mx-3 mt-2 flex-shrink-0 rounded-md bg-amber-50 px-2.5 py-1.5 text-xs font-semibold text-amber-800">↺ আগের অসম্পূর্ণ সম্পাদনা (খসড়া) ফিরিয়ে আনা হয়েছে — সংরক্ষণ করুন বা বাতিল করুন</div>
      )}

      {adding && !editing && (
        <div className="flex flex-shrink-0 flex-wrap items-end gap-2 border-b border-slate-100 bg-slate-50 px-3 py-2">
          <label className="min-w-[160px] flex-1">
            <span className="text-[11px] font-bold text-slate-600">তথ্যের নাম</span>
            <input className={inputClass} value={newInfo.label} placeholder="যেমন রক্তের গ্রুপ, স্বামী/স্ত্রী, NID"
              onChange={(e) => setNewInfo((n) => ({ ...n, label: e.target.value }))} />
          </label>
          <label className="min-w-[200px] flex-[2]">
            <span className="text-[11px] font-bold text-slate-600">মান</span>
            <input className={inputClass} value={newInfo.value} placeholder="তথ্য লিখুন"
              onChange={(e) => setNewInfo((n) => ({ ...n, value: e.target.value }))}
              onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); addInfo(); } }} />
          </label>
          <button type="button" onClick={addInfo} disabled={saving}
            className="rounded-md bg-indigo-600 px-4 py-1.5 text-[13px] font-bold text-white disabled:opacity-50">{saving ? "…" : "সংরক্ষণ"}</button>
        </div>
      )}

      <div className="min-h-0 flex-1 overflow-y-auto">
        <InfoSection bare>
            {FIXED_FIELDS.map(([key, label]) => (
              <InfoItem key={key} label={label}>
                {editing ? fixedInput(key) : key === "mobile" || key === "email" ? show(allOf(guest, key).join(", ")) : show(guest[key])}
              </InfoItem>
            ))}
            {dob && (
              <InfoItem label="জন্ম তারিখ">
                {formatDate(String(dob).slice(0, 10)) || String(dob)}{dobAge !== "" && <span className="ml-1 text-[12px] text-slate-500">({dobAge} বছর)</span>}
              </InfoItem>
            )}
            {extraFields.map((field) => (
              <InfoItem key={field.key} label={field.label}>
                {!editing ? show((guest.extra_data || {})[field.key]) : field.type === "select" ? (
                  <select className={inputClass} value={form.extra_data?.[field.key] ?? ""}
                    onChange={(e) => setForm((f) => ({ ...f, extra_data: { ...f.extra_data, [field.key]: e.target.value } }))}>
                    <option value="">—</option>
                    {(field.options || []).map((o) => <option key={o} value={o}>{o}</option>)}
                  </select>
                ) : field.type === "tel" || field.type === "email" ? (
                  <ContactInput kind={field.type === "tel" ? "phone" : "email"} className={inputClass}
                    value={form.extra_data?.[field.key] ?? ""} original={(guest.extra_data || {})[field.key] ?? ""}
                    onChange={(e) => setForm((f) => ({ ...f, extra_data: { ...f.extra_data, [field.key]: e.target.value } }))} />
                ) : (
                  field.type === "date" ? (
                    <DateInput className={inputClass} value={form.extra_data?.[field.key] ?? ""}
                      onChange={(e) => setForm((f) => ({ ...f, extra_data: { ...f.extra_data, [field.key]: e.target.value } }))} />
                  ) : (
                    <input className={inputClass} type={field.type === "number" ? "number" : "text"}
                      value={form.extra_data?.[field.key] ?? ""}
                      onChange={(e) => setForm((f) => ({ ...f, extra_data: { ...f.extra_data, [field.key]: e.target.value } }))} />
                  )
                )}
              </InfoItem>
            ))}
          {extras.map(([key, value]) => (
            <InfoItem key={key} label={prettyLabel(key)}
              action={canEdit && !editing && (
                <button type="button" onClick={() => removeInfo(key)} aria-label={`${key} মুছুন`} className="text-slate-400 hover:text-rose-600">
                  <TrashIcon className="h-3.5 w-3.5" />
                </button>
              )}>
              {editing ? (
                <input className={inputClass} value={form.extra_data?.[key] ?? ""}
                  onChange={(e) => setForm((f) => ({ ...f, extra_data: { ...f.extra_data, [key]: e.target.value } }))} />
              ) : show(value)}
            </InfoItem>
          ))}
        </InfoSection>
        <FamilyPanel guest={guest} canEdit={canEdit && !editing} bare />
      </div>
    </form>
  );
}

/* ───────────────────────── Tab 2: Programs ───────────────────────── */

// everything entered for one program date (user, 15 Dec 2026: "jegulo ami diyachilam segulo dekhar bebostha koro")
function ProgramEntryDetails({ entry, programName, onClose }) {
  const manual = entry.source === "MANUAL";
  const items = [
    ["প্রোগ্রামের ধরন", entry.program_type || "—"],
    ["প্রোগ্রামের নাম", programName],
    ["তারিখ", fmtDate(entry.applied_at)],
    ["উপস্থিত", entry.attended ? `হ্যাঁ${entry.attend_count > 1 ? ` (${entry.attend_count} বার)` : ""}` : "না"],
    ["সেশন নং", entry.session_no != null ? String(entry.session_no) : "—"],
    ["ফি (৳)", entry.fee != null ? `৳${entry.fee}` : "—"],
    ["কীভাবে এসেছে", manual ? "হাতে যোগ করা" : `অনলাইন ফর্ম পূরণ${entry.reg_id ? ` (${entry.reg_id})` : ""}${entry.complete ? "" : " · অসম্পূর্ণ"}`],
    [manual ? "যোগ করেছেন" : "ফর্ম পূরণের সময়", manual ? (entry.added_by || "—") : (entry.added_at ? fmtDate(entry.added_at, true) : "—")],
    ...(manual ? [["যোগের সময়", entry.added_at ? fmtDate(entry.added_at, true) : "—"]] : []),
  ];
  return (
    <div data-testid="program-entry-details" className="rounded-md border border-indigo-200 bg-white p-3">
      <div className="mb-2 flex items-center gap-2">
        <b className="text-[13px] text-slate-900">বিস্তারিত — {programName}, {fmtDate(entry.applied_at)}</b>
        <button type="button" onClick={onClose} className="ml-auto rounded-md border border-slate-300 px-2 py-0.5 text-[12px] font-semibold text-slate-600 hover:border-slate-500">বন্ধ</button>
      </div>
      <dl className="grid grid-cols-1 gap-x-6 gap-y-1.5 text-[13px] sm:grid-cols-2 lg:grid-cols-3">
        {items.map(([label, value]) => (
          <div key={label} className="flex gap-2 border-b border-slate-100 pb-1">
            <dt className="w-32 flex-shrink-0 font-semibold text-slate-500">{label}</dt>
            <dd className="min-w-0 break-words text-slate-900">{value}</dd>
          </div>
        ))}
      </dl>
      <div className="mt-2 text-[13px]">
        <div className="font-semibold text-slate-500">নোট</div>
        <div className="whitespace-pre-wrap break-words text-slate-900">{(entry.note || "").trim() || "—"}</div>
      </div>
    </div>
  );
}

// a program row = its name, spaces squeezed, lower case (the server's program_key for notes)
const programKey = (name) => String(name || "").split(/\s+/).filter(Boolean).join(" ").toLowerCase();

function Programs({ profile, canEdit, canSetAttendance, customerId, onReload }) {
  const viewOnly = profile.access === "view";
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState("");
  const [adding, setAdding] = useState(null); // null | "" (new program) | program name (another date)
  const [noting, setNoting] = useState(null); // program row key whose "+ নোট" box is open
  const [details, setDetails] = useState(null); // the date (entry key) whose details are open
  const [noteText, setNoteText] = useState("");
  const checkedProgramDraft = useRef(false);

  // one row per program; every registration / attendance of it is a date on that row
  const rows = useMemo(() => {
    const groups = new Map();
    profile.programs.forEach((p) => {
      const name = (p.project_name || "—").trim();
      const key = programKey(name);
      if (!groups.has(key)) groups.set(key, { key, name, projectId: p.project_id, dates: [] });
      groups.get(key).dates.push(p);
    });
    const list = [...groups.values()];
    list.forEach((g) => {
      g.dates.sort((a, b) => parseDhakaDate(a.applied_at) - parseDhakaDate(b.applied_at));
      g.programType = [...g.dates].reverse().find((d) => d.program_type)?.program_type || "";
    });
    // the row's notes, newest first: notes added with "+ নোট" and the note typed with a date (older way)
    const added = profile.program_notes || [];
    list.forEach((g) => {
      g.notes = [
        ...added.filter((n) => n.program_key === g.key).map((n) => ({ ...n, key: `n-${n.id}`, at: n.created_at, withTime: true })),
        ...g.dates.filter((d) => (d.note || "").trim()).map((d) => ({
          key: `d-${d.key}`, text: d.note.trim(), author: d.added_by || "", at: d.applied_at, ofDate: true,
        })),
      ].sort((a, b) => parseDhakaDate(b.at) - parseDhakaDate(a.at));
    });
    return list.sort((a, b) => parseDhakaDate(b.dates.at(-1).applied_at) - parseDhakaDate(a.dates.at(-1).applied_at));
  }, [profile.programs, profile.program_notes]);
  useEffect(() => {
    if (checkedProgramDraft.current) return;
    checkedProgramDraft.current = true;
    if (draftStore.read(`qf_guest_program_draft_${customerId}_new`)) {
      setAdding("");
      return;
    }
    const rowWithDraft = rows.find((row) => draftStore.read(`qf_guest_program_draft_${customerId}_${row.projectId || row.name}`));
    if (rowWithDraft) setAdding(rowWithDraft.name);
  }, [customerId, rows]);

  async function run(key, action) {
    setBusy(key);
    setError("");
    try {
      await action();
      onReload();
    } catch (err) {
      setError(err.response?.data?.detail || "সংরক্ষণ করা যায়নি।");
    } finally {
      setBusy(null);
    }
  }
  const toggle = (entry) => run(entry.key, () => (entry.source === "MANUAL"
    ? updateProgramEntry(customerId, entry.entry_id, { attended: !entry.attended })
    : setRegistrationAttendance(customerId, entry.registration_id, { attended: !entry.attended })));
  const remove = (entry) => {
    if (!confirm(`${fmtDate(entry.applied_at)} তারিখটি মুছবেন?`)) return;
    run(entry.key, () => deleteProgramEntry(customerId, entry.entry_id));
  };

  const saveNote = (row) => {
    const text = noteText.trim();
    if (!text) return;
    run(`note-${row.key}`, async () => {
      await addProgramNote(customerId, { program_name: row.name, text });
      setNoteText("");
      setNoting(null);
    });
  };
  const removeNote = (note) => {
    if (!confirm("এই নোটটি মুছবেন?")) return;
    run(note.key, () => deleteProgramNote(customerId, note.id));
  };

  const attendedDates = profile.programs.filter((p) => p.attended).length;

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-2 rounded-lg border border-slate-200 bg-white p-3">
      <div className="flex flex-shrink-0 flex-wrap items-center gap-3 text-[13px]">
        <span><b className="text-slate-900">প্রোগ্রাম:</b> <span className="text-slate-600">{rows.length}</span></span>
        <span><b className="text-slate-900">উপস্থিত:</b> <span className="text-slate-600">{attendedDates} বার</span></span>
        <span className="flex items-center gap-3 text-[12px] text-slate-500">
          <span className="flex items-center gap-1"><span className="h-3 w-3 rounded-sm bg-emerald-600" /> উপস্থিত</span>
          <span className="flex items-center gap-1"><span className="h-3 w-3 rounded-sm bg-slate-200 ring-1 ring-inset ring-slate-300" /> ফর্ম পূরণ করেছেন, উপস্থিত হননি</span>
        </span>
        {canEdit && (
          <button type="button" onClick={() => setAdding(adding === "" ? null : "")}
            className="ml-auto rounded-lg bg-indigo-600 px-3 py-1 text-xs font-bold text-white hover:bg-indigo-700">
            {adding === "" ? "বন্ধ" : "+ নতুন প্রোগ্রাম"}
          </button>
        )}
      </div>

      {adding === "" && <AddProgramForm customerId={customerId} onSaved={() => { setAdding(null); onReload(); }} />}
      {error && <div className="flex-shrink-0 rounded-md bg-rose-50 px-2.5 py-1.5 text-xs font-semibold text-rose-700">{error}</div>}

      <div className="-mx-3 min-h-0 flex-1 overflow-auto border-slate-300 md:border-t">
        <table className="qf-stack w-full min-w-[820px] border-collapse text-left text-[13px]">
          <thead className="sticky top-0 z-10 bg-slate-100">
            <tr>
              <th className="w-56 border-b border-r border-slate-300 px-3 py-2 text-[12px] font-bold text-slate-900">প্রোগ্রাম</th>
              <th className="w-28 border-b border-r border-slate-300 px-3 py-2 text-center text-[12px] font-bold text-slate-900">উপস্থিত</th>
              <th className="border-b border-r border-slate-300 px-3 py-2 text-[12px] font-bold text-slate-900">তারিখ</th>
              <th className="w-72 border-b border-r border-slate-300 px-3 py-2 text-[12px] font-bold text-slate-900">নোট</th>
              {canEdit && <th className="w-24 border-b border-slate-300 px-3 py-2 text-center text-[12px] font-bold text-slate-900">যোগ</th>}
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 && (
              <tr><td colSpan={canEdit ? 5 : 4} className="px-3 py-8 text-center text-xs text-slate-400">কোনো প্রোগ্রাম নেই।</td></tr>
            )}
            {rows.map((row) => (
              <Fragment key={row.key}>
                <tr className="align-top">
                  <td className="border-b border-r border-slate-300 bg-slate-50 px-3 py-2 font-bold text-slate-900 md:bg-transparent">
                    {row.programType && (
                      <span className="mb-0.5 block w-fit rounded bg-indigo-50 px-1.5 py-0.5 text-[11px] font-bold text-indigo-700">{row.programType}</span>
                    )}
                    {row.name}
                  </td>
                  <td data-label="উপস্থিত" className="qf-stack-half border-b border-r border-slate-300 px-3 py-2 text-center text-slate-700">
                    {row.dates.filter((d) => d.attended).length} / {row.dates.length}
                  </td>
                  <td className="border-b border-r border-slate-300 p-0 max-md:order-last">
                    <div className="-mb-px flex flex-wrap">
                      {row.dates.map((d) => {
                        const canToggle = canSetAttendance;
                        return (
                        <div key={d.key}
                          className={`relative flex w-1/2 flex-shrink-0 items-center justify-center whitespace-nowrap border-b border-r border-slate-300 px-7 py-2 sm:w-auto sm:min-w-36 text-[12px] font-semibold ${d.attended ? "bg-emerald-600 text-white" : "bg-slate-200 text-slate-700"}`}
                          title={[d.source === "MANUAL" ? `ম্যানুয়াল${d.added_by ? ` · ${d.added_by}` : ""}` : `ফর্ম পূরণ ${d.reg_id}`, d.session_no != null && `সেশন ${d.session_no}`, d.fee != null && `ফি ৳${d.fee}`, d.note, !d.complete && "অসম্পূর্ণ"].filter(Boolean).join(" · ")}>
                          <button type="button" disabled={!canToggle || busy === d.key} onClick={() => toggle(d)}
                            className={canToggle ? "cursor-pointer" : "cursor-default"}>
                            <span className="mr-1" aria-hidden>{d.attended ? "✓" : "○"}</span>
                            {fmtDate(d.applied_at)}{d.attend_count > 1 ? ` ×${d.attend_count}` : ""}
                            {d.session_no != null && <span className="ml-1 text-[11px] font-bold opacity-80">S{d.session_no}</span>}
                            {d.fee != null && <span className="ml-1 text-[11px] font-bold opacity-80">৳{d.fee}</span>}
                          </button>
                          <button type="button" onClick={() => setDetails(details === d.key ? null : d.key)}
                            aria-label="বিস্তারিত" aria-expanded={details === d.key} title="বিস্তারিত"
                            className={`absolute left-1 flex h-5 w-5 items-center justify-center rounded-full text-[11px] font-bold ${details === d.key ? "bg-white text-indigo-700" : "opacity-70 hover:opacity-100"}`}>
                            ⓘ
                          </button>
                          {canEdit && d.source === "MANUAL" && (
                            <button type="button" onClick={() => remove(d)} aria-label="মুছুন" className="absolute right-1.5 opacity-70 hover:opacity-100">×</button>
                          )}
                        </div>
                        );
                      })}
                    </div>
                  </td>
                  <td data-label={`নোট (${row.notes.length})`} data-testid="program-notes" className="border-b border-r border-slate-300 p-1.5 text-[12px] text-slate-700">
                    {row.notes.length ? (
                      <ul className="flex max-h-60 flex-col gap-1 overflow-y-auto">
                        {row.notes.map((n) => (
                          <li key={n.key} data-testid="program-note" className="relative rounded-md border border-amber-200 bg-amber-50 px-2 py-1 pr-6 leading-snug">
                            <div className="text-[11px] font-semibold text-slate-500">
                              {n.ofDate ? `তারিখ ${fmtDate(n.at)}` : fmtDate(n.at, true)}{n.author ? ` · ${n.author}` : ""}
                            </div>
                            <div className="whitespace-pre-wrap break-words text-slate-800">{n.text}</div>
                            {n.can_delete && !viewOnly && (
                              <button type="button" onClick={() => removeNote(n)} disabled={busy === n.key} aria-label="নোট মুছুন"
                                className="absolute right-1 top-0.5 px-1 text-slate-400 hover:text-rose-600">×</button>
                            )}
                          </li>
                        ))}
                      </ul>
                    ) : <span className="block px-1.5 py-0.5 text-slate-400">—</span>}
                  </td>
                  {canEdit && (
                    <td data-label="যোগ" className="qf-stack-half border-b border-slate-300 px-2 py-2 text-center">
                      <button type="button" onClick={() => setAdding(adding === row.name ? null : row.name)}
                        className="rounded-md border border-slate-300 px-2 py-0.5 text-[12px] font-semibold text-slate-600 hover:border-slate-500 hover:text-slate-800">
                        + তারিখ
                      </button>
                      <button type="button" onClick={() => { setNoting(noting === row.key ? null : row.key); setNoteText(""); }}
                        className="mt-1 rounded-md border border-amber-300 bg-amber-50 px-2 py-0.5 text-[12px] font-semibold text-amber-800 hover:border-amber-500 md:block md:w-full max-md:ml-1">
                        + নোট
                      </button>
                    </td>
                  )}
                </tr>
                {row.dates.filter((d) => d.key === details).map((d) => (
                  <tr key={`details-${d.key}`}>
                    <td colSpan={canEdit ? 5 : 4} className="border-b border-slate-300 bg-indigo-50/40 p-2">
                      <ProgramEntryDetails entry={d} programName={row.name} onClose={() => setDetails(null)} />
                    </td>
                  </tr>
                ))}
                {noting === row.key && (
                  <tr>
                    <td colSpan={canEdit ? 5 : 4} className="border-b border-slate-300 bg-amber-50/40 p-2">
                      <div className="flex flex-col gap-1.5">
                        <label className="text-[12px] font-bold text-slate-700" htmlFor={`note-${row.key}`}>{row.name} — নতুন নোট</label>
                        <textarea id={`note-${row.key}`} rows={3} autoFocus maxLength={2000} value={noteText}
                          onChange={(e) => setNoteText(e.target.value)}
                          className="w-full resize-y rounded-md border border-slate-300 px-2 py-1.5 text-[13px] focus:border-indigo-500 focus:outline-none" />
                        <div className="flex gap-2">
                          <button type="button" onClick={() => saveNote(row)} disabled={!noteText.trim() || busy === `note-${row.key}`}
                            className="rounded-md bg-indigo-600 px-3 py-1 text-xs font-bold text-white hover:bg-indigo-700 disabled:opacity-50">
                            {busy === `note-${row.key}` ? "সংরক্ষণ হচ্ছে…" : "নোট সংরক্ষণ"}
                          </button>
                          <button type="button" onClick={() => { setNoting(null); setNoteText(""); }}
                            className="rounded-md border border-slate-300 px-3 py-1 text-xs font-semibold text-slate-600">বাতিল</button>
                        </div>
                      </div>
                    </td>
                  </tr>
                )}
                {adding === row.name && (
                  <tr>
                    <td colSpan={canEdit ? 5 : 4} className="border-b border-slate-300 p-2">
                      <AddProgramForm customerId={customerId} fixedName={row.name} projectId={row.projectId} fixedType={row.programType}
                        onSaved={() => { setAdding(null); onReload(); }} />
                    </td>
                  </tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>
      {canEdit && rows.length > 0 && (
        <p className="flex-shrink-0 text-[11px] text-slate-400">
          {canSetAttendance
            ? "তারিখে ক্লিক করলে উপস্থিত / অনুপস্থিত বদলায়। নতুন রেজিস্ট্রেশন হলে তারিখটি নিজে থেকেই সেই প্রোগ্রামের সারিতে যোগ হয়।"
            : "হাতে যোগ করা তারিখে ক্লিক করলে উপস্থিত / অনুপস্থিত বদলায়, × দিয়ে মোছা যায়। রেজিস্ট্রেশন থেকে নিজে থেকে আসা তারিখ বদলানো যায় না।"}
        </p>
      )}
    </div>
  );
}

function AddProgramForm({ customerId, onSaved, fixedName = "", projectId = null, fixedType = "" }) {
  const draftKey = `qf_guest_program_draft_${customerId}_${projectId || fixedName || "new"}`;
  const [events, setEvents] = useState([]);
  // প্রোগ্রামের ধরন = the follow-up form's পরামর্শ (Suggestion) list — the same editable list (✎ at the bottom)
  const picks = useFollowupOptions();
  const [savedNames, setSavedNames] = useState([]); // names typed under অন্যান্য (Other) before
  const [form, setForm] = useState(() => {
    const base = { program_type: fixedType, fee: "", session_no: "", ...(draftStore.read(draftKey) || { project_id: projectId || "", program_name: fixedName, program_date: toLocalInput(new Date()).slice(0, 10), attended: true, note: "" }) };
    // the program dropdown's value: "p:<program id>" | "n:<saved name>" | "other" (then the name box shows)
    const choice = base.choice ?? (base.project_id ? `p:${base.project_id}` : base.program_name && !fixedName ? "other" : "");
    return { ...base, choice };
  });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    if (fixedName) return;
    listProjects().then((r) => setEvents(r.data || [])).catch(() => setEvents([]));
    listSavedProgramNames().then((r) => setSavedNames(r.data?.names || [])).catch(() => setSavedNames([]));
  }, [fixedName]);
  const eventNames = useMemo(() => new Set(events.map((ev) => (ev.name || "").trim().toLowerCase())), [events]);
  const otherNames = useMemo(() => savedNames.filter((n) => !eventNames.has(n.toLowerCase())), [savedNames, eventNames]);
  function choose(value) {
    setError("");
    setForm((f) => ({
      ...f, choice: value,
      project_id: value.startsWith("p:") ? value.slice(2) : "",
      program_name: value.startsWith("n:") ? value.slice(2) : value === "other" ? (f.choice === "other" ? f.program_name : "") : "",
    }));
  }
  useEffect(() => { draftStore.write(draftKey, form); }, [draftKey, form]);
  const set = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setError(""); };
  const input = "w-full rounded-md border border-slate-300 bg-white px-2 py-1 text-[13px] outline-none focus:border-slate-500";

  async function save(e) {
    e.preventDefault();
    if (!form.program_type) return setError("প্রোগ্রামের ধরন বাছুন।");
    if (!fixedName && !form.choice) return setError("প্রোগ্রাম বাছুন — তালিকায় না থাকলে \"অন্যান্য (Other)\" বেছে নাম লিখুন।");
    if (!form.project_id && !form.program_name.trim()) return setError("প্রোগ্রামের নাম লিখুন।");
    if (!form.program_date) return setError("তারিখ দিন।");
    const fee = String(form.fee ?? "").trim();
    if (fee && !/^\d{1,8}$/.test(fee)) return setError("ফি শুধু সংখ্যায় (টাকা) লিখুন।");
    const sessionNo = String(form.session_no ?? "").trim();
    if (sessionNo && !/^\d{1,4}$/.test(sessionNo)) return setError("সেশন নম্বর শুধু সংখ্যায় লিখুন।");
    setSaving(true);
    try {
      await addProgramEntry(customerId, {
        project_id: form.project_id || null,
        program_name: form.program_name.trim(),
        program_type: form.program_type,
        fee: fee ? Number(fee) : null,
        session_no: sessionNo ? Number(sessionNo) : null,
        program_date: `${form.program_date}T10:00:00`,
        attended: form.attended,
        attend_count: form.attended ? 1 : 0,
        note: form.note,
      });
      draftStore.clear(draftKey);
      onSaved();
    } catch (err) {
      setError(err.response?.data?.detail || "সংরক্ষণ করা যায়নি।");
      setSaving(false);
    }
  }

  return (
    <form onSubmit={save} className="flex flex-shrink-0 flex-wrap items-end gap-2 rounded-md border border-slate-200 bg-slate-50 p-2">
      <div className="min-w-[190px]">
        <span className="text-[11px] font-bold text-slate-700">প্রোগ্রামের ধরন <span className="text-rose-600">*</span></span>
        <OptionDropdown label="প্রোগ্রামের ধরন" value={form.program_type} onChange={(v) => set("program_type", v)}
          options={picks.suggestion} placeholder="ধরন বাছুন" buttonClass={input} canEdit={picks.can_edit}
          editNote="এই তালিকাই ফলোআপ ফর্মের পরামর্শ (Suggestion) তালিকা — বদলালে দুই জায়গাতেই বদলায়।"
          onSaveOptions={(next) => picks.save("suggestion", next)} />
      </div>
      {!fixedName && (
        <>
          <label className="min-w-[200px] flex-1">
            <span className="text-[11px] font-bold text-slate-700">প্রোগ্রামের নাম <span className="text-rose-600">*</span></span>
            <select className={input} value={form.choice} onChange={(e) => choose(e.target.value)}>
              <option value="">— প্রোগ্রাম বাছুন —</option>
              {events.length > 0 && (
                <optgroup label="সফটওয়্যারের প্রোগ্রাম">
                  {events.map((ev) => <option key={ev.id} value={`p:${ev.id}`}>{ev.name}</option>)}
                </optgroup>
              )}
              {otherNames.length > 0 && (
                <optgroup label="আগে যোগ করা অন্যান্য প্রোগ্রাম">
                  {otherNames.map((n) => <option key={n} value={`n:${n}`}>{n}</option>)}
                </optgroup>
              )}
              <option value="other">অন্যান্য (Other) — নাম লিখুন</option>
            </select>
          </label>
          {form.choice === "other" && (
            <label className="min-w-[180px] flex-1">
              <span className="text-[11px] font-bold text-slate-700">অন্য প্রোগ্রামের নাম <span className="text-rose-600">*</span></span>
              <input autoFocus className={input} value={form.program_name} onChange={(e) => set("program_name", e.target.value)} placeholder="যেমন অফলাইন মেডিটেশন ব্যাচ" />
              <span className="text-[10px] text-slate-500">সংরক্ষণের পর নামটি পরের বার তালিকায় পাবেন।</span>
            </label>
          )}
        </>
      )}
      <label>
        <span className="text-[11px] font-bold text-slate-700">তারিখ</span>
        <DateInput className={input} value={form.program_date} onChange={(e) => set("program_date", e.target.value)} />
      </label>
      <label>
        <span className="text-[11px] font-bold text-slate-700">উপস্থিত?</span>
        <select className={input} value={form.attended ? "yes" : "no"} onChange={(e) => set("attended", e.target.value === "yes")}>
          <option value="yes">হ্যাঁ</option>
          <option value="no">না</option>
        </select>
      </label>
      <label className="w-24">
        <span className="text-[11px] font-bold text-slate-700">সেশন নং</span>
        <input className={input} inputMode="numeric" value={form.session_no ?? ""} onChange={(e) => set("session_no", e.target.value.replace(/[০-৯]/g, (c) => "০১২৩৪৫৬৭৮৯".indexOf(c)).replace(/\D/g, ""))} placeholder="ঐচ্ছিক" />
      </label>
      <label className="w-28">
        <span className="text-[11px] font-bold text-slate-700">ফি (৳)</span>
        <input className={input} inputMode="numeric" value={form.fee ?? ""} onChange={(e) => set("fee", e.target.value.replace(/[^\d০-৯]/g, "").replace(/[০-৯]/g, (c) => "০১২৩৪৫৬৭৮৯".indexOf(c)))} placeholder="ঐচ্ছিক" />
      </label>
      <label className="w-full">
        <span className="text-[11px] font-bold text-slate-700">নোট</span>
        <textarea rows={3} className={`${input} resize-y`} value={form.note} onChange={(e) => set("note", e.target.value)} placeholder="ঐচ্ছিক" />
      </label>
      <button disabled={saving} className="rounded-md bg-indigo-600 px-4 py-1.5 text-[13px] font-bold text-white disabled:opacity-50">{saving ? "…" : "সংরক্ষণ"}</button>
      {error && <div className="w-full text-[12px] font-semibold text-rose-700">{error}</div>}
    </form>
  );
}

/* ───────────────────────── Tab 3: Follow-up history (table) ───────────────────────── */

const TYPE_CELL = {
  REGISTRATION: "bg-indigo-600 text-white",
  INITIAL_CONTACT: "bg-cyan-100 text-cyan-900",
  FOLLOWUP: "bg-amber-100 text-amber-800",
};
// PC: the type (প্রথম যোগাযোগ / ফলোআপ / রেজিস্ট্রেশন) sits under the date (user's choice 2026-12-09); phones keep
// their own ধরন cell next to the date in the stacked card (TYPE_TD is hidden from md up)
function TypeUnderDate({ type, leadId }) {
  return (
    <div className="mt-1 hidden md:block">
      <span className={`inline-block rounded px-1.5 py-0.5 text-[11px] font-bold ${TYPE_CELL[type] || "bg-slate-100 text-slate-700"}`}>
        {TYPE_LABEL[type] || type}
      </span>
      <DetailsButton leadId={leadId} />
    </div>
  );
}
const TYPE_TD = "md:hidden";
const TH = "border-b border-r border-slate-200 bg-slate-50 px-2 py-2 text-center text-[11px] font-black uppercase tracking-wide text-slate-600";
const TD = "border-b border-r border-slate-200 px-2 py-1.5 align-middle";

function History({ profile, currentUser, focusTaskId, onCompleted, onEdited, callResult, callTargetId }) {
  const { dropStage } = useStages();
  // One list, newest first: completed entries and open tasks together. An open
  // task sits at its due date — an overdue one lands among the past entries
  // (highlighted, still fillable); a new / upcoming one is on top. Once
  // completed it simply becomes a normal row of the same list.
  const rows = useMemo(() => {
    const items = [
      ...profile.timeline.filter((entry) => entry.type !== "REGISTRATION").map((entry) => ({ key: entry.id, date: entry.date, entry })),
      ...profile.open_tasks.map((task) => ({ key: `open-${task.id}`, date: task.due_date || task.created_at, task })),
    ];
    return items.sort((a, b) => (Boolean(b.task) - Boolean(a.task)) || (parseDhakaDate(b.date) - parseDhakaDate(a.date)));
  }, [profile.timeline, profile.open_tasks]);
  const pendingPlan = profile.open_tasks.find((t) => t.pending_plan)?.pending_plan || "";
  const scrollRef = useRef(null);

  useEffect(() => {
    // arriving from the task list: jump to that task's input row
    const target = focusTaskId && scrollRef.current?.querySelector(`[data-open-task="${focusTaskId}"]`);
    (target || scrollRef.current?.querySelector("[data-open-task]"))?.scrollIntoView({ block: "center" });
  }, [focusTaskId, profile.open_tasks.length]);

  return (
    <div className="flex min-h-0 flex-1 flex-col rounded-lg border border-slate-200 bg-white p-2">
      {pendingPlan && (
        <div className="mb-2 flex-shrink-0 rounded-md border border-amber-200 bg-amber-50 px-3 py-1.5 text-[13px] text-amber-900">
          <span className="font-bold text-amber-700">বাকি পরিকল্পনা — এই কলে আলোচনা করবেন: </span>{pendingPlan}
        </div>
      )}
      {!profile.plan.followup_active && (
        <div className="mb-2 flex-shrink-0 rounded-md border border-rose-200 bg-rose-50 px-3 py-1.5 text-[13px] font-semibold text-rose-700">
          ফলোআপ বন্ধ — অতিথি Dropped। আবার রেজিস্ট্রেশন করলে নতুন চক্র শুরু হবে।
        </div>
      )}
      <div ref={scrollRef} className="-mx-2 -mb-2 min-h-0 flex-1 overflow-auto border-slate-200 first:-mt-2">
        <table className="qf-stack w-full min-w-[980px] border-separate border-spacing-0 text-[13px]">
          <colgroup>
            <col className="w-[15%]" /><col className="w-[21%]" />
            <col className="w-[29%]" /><col className="w-[14%]" /><col className="w-[21%]" />
          </colgroup>
          <thead className="sticky top-0 z-10">
            <tr>
              <th className={TH}>তারিখ / ধরন</th>
              <th className={TH}>প্রোগ্রাম / স্টেজ / কল</th>
              <th className={TH}>মন্তব্য</th>
              <th className={TH}>ফলোআপের তারিখ</th>
              <th className={TH}>ফলোআপ মন্তব্য</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 && (
              <tr><td colSpan={5} className={`${TD} py-8 text-center text-xs text-slate-400`}>এখনো কোনো ইতিহাস নেই।</td></tr>
            )}
            {rows.map((item) => (item.task ? (
              <OpenTaskRow key={item.key} task={item.task} guest={profile.guest} currentUser={currentUser}
                highlighted={String(item.task.id) === String(focusTaskId)} dropStage={dropStage} onCompleted={onCompleted}
                callResult={String(item.task.id) === String(callTargetId) ? callResult : null} />
            ) : (
              <HistoryRow key={item.key} entry={item.entry} dropStage={dropStage} guestId={profile.guest.id} onChanged={onCompleted} onEdited={onEdited} />
            )))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function NewFollowupModal({ guest, currentUser, canAssign, onClose, onCreated }) {
  const { stages, dropStage } = useStages();
  const stageChoices = useMemo(() => (stages || []).filter((stage) => stage !== dropStage), [stages, dropStage]);
  const [scheduledDate, setScheduledDate] = useState(() => localDate());
  const [stage, setStage] = useState(() => guest.stage === dropStage ? "" : guest.stage || "");
  const [note, setNote] = useState("");
  const [users, setUsers] = useState([]);
  const [assignedTo, setAssignedTo] = useState("");
  const [usersLoading, setUsersLoading] = useState(canAssign);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!stageChoices.includes(stage)) setStage(stageChoices[0] || "");
  }, [stage, stageChoices]);

  useEffect(() => {
    if (!canAssign) return undefined;
    let active = true;
    listUsers()
      .then((response) => {
        if (!active) return;
        const eligible = (response.data || []).filter((user) =>
          user.is_active !== false && (user.role === "executive" || user.role === "admin"));
        setUsers(eligible);
        const defaultUser = eligible.find((user) => user.id === currentUser.id) || eligible[0];
        setAssignedTo(defaultUser?.id || "");
        if (!eligible.length) setError("সক্রিয় বাণীবাহক বা এডমিন পাওয়া যায়নি।");
      })
      .catch((requestError) => {
        if (!active) return;
        const detail = requestError.response?.data?.detail;
        setError(typeof detail === "string" ? detail : "এসাইন করার ইউজার লোড করা যায়নি।");
      })
      .finally(() => { if (active) setUsersLoading(false); });
    return () => { active = false; };
  }, [canAssign, currentUser.id]);

  async function save(event) {
    event.preventDefault();
    if (saving) return;
    if (!scheduledDate || !stage || !note.trim()) {
      setError("তারিখ, স্টেজ ও ফলোআপের মন্তব্য দিন।");
      return;
    }
    if (canAssign && !assignedTo) {
      setError("একজন বাণীবাহক নির্বাচন করুন।");
      return;
    }
    setSaving(true);
    setError("");
    try {
      await createCustomerFollowup(guest.id, {
        scheduled_at: `${scheduledDate}T10:00:00`,
        note: note.trim(),
        result: "",
        stage,
        assigned_to: canAssign ? assignedTo : currentUser.id,
      });
      onCreated();
    } catch (requestError) {
      const detail = requestError.response?.data?.detail;
      setError(typeof detail === "string" ? detail : "নতুন ফলোআপ তৈরি করা যায়নি।");
    } finally {
      setSaving(false);
    }
  }

  const input = "w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-[13px] text-slate-900 outline-none focus:border-blue-600 focus:ring-2 focus:ring-blue-50";
  return createPortal(
    <div className="fixed inset-0 z-[200] flex items-center justify-center bg-slate-950/45 p-3" onMouseDown={() => { if (!saving) onClose(); }}>
      <form role="dialog" aria-modal="true" aria-label="নতুন ফলোআপ" onSubmit={save} onMouseDown={(event) => event.stopPropagation()}
        className="flex max-h-[90dvh] w-full max-w-xl flex-col overflow-hidden rounded-xl bg-white shadow-2xl">
        <div className="shrink-0 border-b border-slate-200 p-4">
          <h2 className="text-base font-extrabold text-slate-900">নতুন ফলোআপ</h2>
          <p className="mt-1 text-xs text-slate-600">{guest.full_name || "অতিথি"} · নতুন ফলোআপ শুরু করুন</p>
        </div>
        <div className="min-h-0 space-y-3 overflow-y-auto p-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label className="flex flex-col gap-1 text-xs font-bold text-slate-700">ফলোআপের তারিখ *
              <DateInput min={localDate()} value={scheduledDate} onChange={(event) => setScheduledDate(event.target.value)} className={input} />
            </label>
            <label className="flex flex-col gap-1 text-xs font-bold text-slate-700">স্টেজ *
              <select className={input} value={stage} onChange={(event) => setStage(event.target.value)} required>
                <option value="">স্টেজ নির্বাচন করুন</option>
                {stageChoices.map((item) => <option key={item} value={item}>{item}</option>)}
              </select>
            </label>
          </div>
          {canAssign ? (
            <label className="flex flex-col gap-1 text-xs font-bold text-slate-700">দায়িত্বে *
              <UserPicker users={users} value={assignedTo} onChange={setAssignedTo} disabled={usersLoading || users.length === 0}
                label="ফলোআপের দায়িত্বে ইউজার" placeholder={usersLoading ? "ইউজার লোড হচ্ছে…" : "বাণীবাহক নির্বাচন করুন…"} />
            </label>
          ) : (
            <div className="text-xs text-slate-600">দায়িত্বে: <span className="font-bold text-slate-800">{currentUser.name}</span></div>
          )}
          <label className="flex flex-col gap-1 text-xs font-bold text-slate-700">ফলোআপের মন্তব্য *
            <textarea rows={3} className={input} value={note} onChange={(event) => setNote(event.target.value)}
              placeholder="পরের কলে কী আলোচনা করবেন" required />
          </label>
          {error && <div role="alert" className="rounded-lg bg-rose-50 p-3 text-sm text-rose-700">{error}</div>}
        </div>
        <div className="flex shrink-0 justify-end gap-2 border-t border-slate-200 p-4">
          <button type="button" disabled={saving} onClick={onClose} className="rounded-lg border border-slate-200 px-4 py-2 text-sm font-bold text-slate-600">বাতিল</button>
          <button type="submit" disabled={saving || usersLoading || (canAssign && !users.length)}
            className="rounded-lg bg-[#2554C7] px-4 py-2 text-sm font-bold text-white disabled:opacity-50">
            {saving ? "সংরক্ষণ হচ্ছে…" : "ফলোআপ শুরু করুন"}
          </button>
        </div>
      </form>
    </div>,
    document.body,
  );
}

function callText(entry) {
  if (entry.call_received === false) return "রিসিভ হয়নি";
  if (entry.call_seconds) return `${fmtDuration(entry.call_seconds)} মিনিট`;
  return entry.call_received ? "রিসিভ হয়েছে" : "";
}

function HistoryRow({ entry, dropStage, guestId, onChanged, onEdited }) {
  if (entry.type !== "REGISTRATION") return <CompletedTaskRow entry={entry} dropStage={dropStage} guestId={guestId} onChanged={onChanged} onEdited={onEdited} />;
  return <RegistrationRow entry={entry} dropStage={dropStage} />;
}

// A read-only value in the exact spot (and size) its input had on the entry row.
function FixedValue({ children, className = "", tall = false }) {
  return (
    <div className={`w-full whitespace-pre-line break-words rounded-md border border-slate-200 bg-white px-2 py-1 text-[12px] text-slate-800 ${tall ? "min-h-[64px]" : "min-h-[28px]"} ${className}`}>
      {children === "" || children == null ? <span className="text-slate-300">—</span> : children}
    </div>
  );
}

/** A completed contact / follow-up: same cells and alignment as the input row
 *  it was entered on — only the inputs are gone and the data shows as fixed text. */
function CompletedTaskRow({ entry, dropStage, guestId, onChanged, onEdited }) {
  const [editing, setEditing] = useState(false);
  const dropped = entry.stage === dropStage;
  const late = entry.due_date && dhakaDateKey(entry.date) > dhakaDateKey(entry.due_date);
  const call = entry.call_received === false
    ? "রিসিভ হয়নি"
    : entry.call_received || entry.call_seconds
      ? `রিসিভ হয়েছে${entry.call_seconds ? ` · ${fmtDuration(entry.call_seconds)} মিনিট` : ""}`
      : "";
  const extras = Object.entries(entry.extra || {});
  return (
    <>
      <tr className={dropped ? "bg-rose-50/40" : "bg-white"}>
        <td data-label="তারিখ" className={`${TD} qf-stack-half border-l-4 ${dropped ? "border-l-rose-400" : "border-l-slate-300"} text-center`}>
          <div className="font-bold text-slate-800">{fmtDate(entry.date, true)}</div>
          {entry.due_date && <div className="text-[11px] text-slate-500">নির্ধারিত {fmtDate(entry.due_date)}</div>}
          <span className="mt-0.5 inline-block rounded bg-emerald-600 px-1.5 py-0.5 text-[10px] font-bold text-white">✓ সম্পন্ন</span>
          {late && <div className="mt-0.5 text-[10px] font-semibold text-rose-600">নির্ধারিত তারিখের পরে করা হয়েছে</div>}
          <TypeUnderDate type={entry.type} leadId={entry.lead_id} />
          {entry.can_edit_form && (
            <button type="button" onClick={() => setEditing(true)}
              className="mt-1 block w-full rounded-md border border-[#B2CCFF] bg-[#EEF4FF] px-2 py-1 text-[11px] font-bold text-[#2554C7]">
              ✎ ফর্ম সম্পাদনা
            </button>
          )}
          {editing && (
            <FollowupEditModal entry={entry} dropStage={dropStage} onClose={() => setEditing(false)}
              onSaved={() => { setEditing(false); onEdited?.(); }} />
          )}
        </td>
        <td data-label="ধরন" className={`${TD} ${TYPE_TD} qf-stack-half text-center text-[12px] font-bold ${TYPE_CELL[entry.type] || ""} guest-history-type-cell`}>
          {TYPE_LABEL[entry.type] || entry.type}
          <DetailsButton leadId={entry.lead_id} />
        </td>
        <td data-label="প্রোগ্রাম / স্টেজ / কল" className={`${TD} !p-0`}>
          <DetailLines
            program={entry.program}
            showEmpty
            stageNode={<StageBadge stage={entry.stage} />}
            callNode={<FixedValue className="mt-0.5 !w-auto inline-block">{call}</FixedValue>}
            assignNode={entry.by || "—"}
            assignDate={entry.assigned_at}
          />
        </td>
        <td data-label="মন্তব্য" className={TD}>
          <div className="mb-1 rounded-md border border-slate-200 bg-slate-100 px-2 py-1 text-[12px]">
            <div className="mb-1 border-b border-slate-300 pb-1 text-[11px] font-black uppercase tracking-wide text-slate-700">🔒 মন্তব্য / সমস্যা</div>
            <div className="whitespace-pre-line text-slate-700">{entry.submitted_note || <span className="text-slate-400">কিছু দেওয়া হয়নি</span>}</div>
          </div>
          <label className="text-[10px] font-bold uppercase tracking-wide text-slate-500">যোগাযোগের মন্তব্য</label>
          <FixedValue tall>{[entry.notes, entry.remarks].filter(Boolean).join("\n")}</FixedValue>
          {extras.length > 0 && (
            <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-2 gap-y-0.5 text-[12px]">
              {extras.map(([label, value]) => (
                <Fragment key={label}>
                  {/* the form's সমস্যা / পরামর্শ picks: bold titles (user's choice) */}
                  <dt className={label === "Problem" || label === "Suggestion" ? "font-black text-slate-800" : "font-semibold text-slate-400"}>{label}</dt>
                  <dd className="break-words text-slate-700">{String(value ?? "")}</dd>
                </Fragment>
              ))}
            </dl>
          )}
        </td>
        {dropped ? (
          <td colSpan={2} className={`${TD} bg-rose-50`}>
            <label className="text-[11px] font-bold text-rose-700">ড্রপের কারণ</label>
            <FixedValue tall>{entry.drop_reason}</FixedValue>
            <p className="mt-0.5 text-[11px] font-semibold text-rose-600">ফলোআপ বন্ধ করা হয়েছে।</p>
          </td>
        ) : (
          <>
            <td className={`${TD} qf-stack-half bg-rose-100`}>
              <label className="text-[11px] font-bold text-slate-700">পরের ফলোআপ</label>
              <FollowupDate entry={entry} guestId={guestId} onChanged={onChanged} />
            </td>
            <td data-label="ফলোআপ মন্তব্য" className={`${TD} qf-stack-half`}>
              <FixedValue tall>{entry.next_followup_remarks}</FixedValue>
            </td>
          </>
        )}
      </tr>
    </>
  );
}

/** The next follow-up date of a completed contact; while that follow-up is
 *  still pending its communicator (or an admin) can move it to another day. */
function FollowupDate({ entry, guestId, onChanged }) {
  const draftKey = `qf_guest_followup_date_draft_${guestId}_${entry.followup_task_id || entry.id}`;
  const [savedDraft] = useState(() => draftStore.read(draftKey));
  const [editing, setEditing] = useState(() => Boolean(savedDraft));
  const [value, setValue] = useState(() => savedDraft?.value || "");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const editable = entry.can_edit_followup && entry.followup_task_id;

  async function save() {
    if (!value) return setError("তারিখ দিন");
    setSaving(true);
    setError("");
    try {
      await changeFollowupDate(guestId, { task_id: entry.followup_task_id, date: `${value}T10:00:00` });
      draftStore.clear(draftKey);
      setEditing(false);
      onChanged?.();
    } catch (err) {
      setError(err.response?.data?.detail || "তারিখ বদলানো যায়নি");
    } finally {
      setSaving(false);
    }
  }

  if (editing) {
    return (
      <div>
        <DateInput min={toLocalInput(new Date()).slice(0, 10)} value={value} onChange={(e) => { setValue(e.target.value); draftStore.write(draftKey, { value: e.target.value }); }}
          className="w-full rounded-md border border-indigo-400 bg-white px-2 py-1 text-[12px] outline-none" />
        <div className="mt-1 flex gap-1">
          <button type="button" onClick={save} disabled={saving} className="rounded bg-indigo-600 px-2 py-0.5 text-[11px] font-bold text-white disabled:opacity-50">{saving ? "…" : "সংরক্ষণ"}</button>
          <button type="button" onClick={() => { setEditing(false); setError(""); }} className="rounded border border-slate-300 bg-white px-2 py-0.5 text-[11px] font-semibold text-slate-600">বাতিল</button>
        </div>
        {error && <div className="mt-0.5 text-[10px] font-semibold text-rose-600">{error}</div>}
      </div>
    );
  }
  return (
    <div className="flex flex-nowrap items-center gap-0.5">
      <FixedValue className="!w-auto flex-1 whitespace-nowrap">{entry.next_followup_date ? fmtDate(entry.next_followup_date) : ""}</FixedValue>
      {editable && (
        <button type="button" title="ফলোআপের তারিখ বদলান"
          onClick={() => { setValue(entry.next_followup_date ? toLocalInput(entry.next_followup_date).slice(0, 10) : ""); setEditing(true); }}
          aria-label="ফলোআপের তারিখ বদলান"
          className="flex-shrink-0 rounded-md p-1 text-indigo-600 hover:bg-indigo-50">
          <EditIcon className="h-4 w-4" />
        </button>
      )}
    </div>
  );
}

function DetailsButton({ leadId }) {
  if (!leadId) return null;
  return (
    <div className="mt-1.5">
      <button type="button" onClick={() => window.dispatchEvent(new CustomEvent("qf:open-lead", { detail: leadId }))}
        className="rounded-md border border-indigo-300 bg-white px-2 py-0.5 text-[11px] font-bold text-indigo-700 hover:bg-indigo-50">
        বিস্তারিত →
      </button>
    </div>
  );
}

/* ───────────────────────── Tab 4: All leads ───────────────────────── */

const LEAD_KIND = { EVENT: "প্রোগ্রাম রেজিস্ট্রেশন", MANUAL: "ম্যানুয়াল এন্ট্রি", SOCIAL: "ইনবক্স", PARTNER: "পার্টনার API", FOLLOWUP: "সরাসরি ফলোআপ" };
// name / phone / e-mail of a lead, whatever the form called them ("Full Name / পূর্ণ নাম", "mobile" …)
const CONTACT_PATTERNS = [
  (k) => /(^|[^a-z])(full[\s_]*)?name([^a-z]|$)|নাম/i.test(k) && !/father|mother|spouse|guardian|phone|mobile|mail|number|পিতা|মাতা|বাবা|ফোন|মোবাইল|নাম্বার|ইমেইল/i.test(k),
  (k) => /phone|mobile|ফোন|মোবাইল/i.test(k),
  (k) => /e-?mail|ইমেইল/i.test(k),
];

/** The leads that were merged into this one, as they were before the merge (pop card). */
function MergedLeadsCard({ lead, onClose }) {
  useEffect(() => {
    const onKey = (event) => { if (event.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);
  return createPortal(
    <div className="fixed inset-0 z-[200] flex items-center justify-center bg-slate-950/45 p-3" onMouseDown={onClose}>
      <div role="dialog" aria-modal="true" aria-label="মার্জ করা লিড" onMouseDown={(e) => e.stopPropagation()}
        className="flex max-h-[90dvh] w-full max-w-xl flex-col overflow-hidden rounded-xl bg-white shadow-2xl">
        <div className="flex shrink-0 items-start justify-between gap-3 border-b border-slate-200 p-4">
          <div>
            <h2 className="text-base font-extrabold text-slate-900">মার্জ করা লিড</h2>
            <p className="mt-0.5 text-xs text-slate-600">"{lead.source}" লিডে মার্জ হওয়ার আগে এগুলো যেমন ছিল</p>
          </div>
          <button type="button" onClick={onClose} className="rounded-full border border-slate-200 px-3 py-1 text-xs font-bold text-slate-600">বন্ধ</button>
        </div>
        <div className="min-h-0 space-y-3 overflow-y-auto p-4">
          {(lead.merges || []).map((merge) => (
            <section key={merge.lead} className="rounded-lg border border-amber-200 bg-amber-50/40 px-3 py-2">
              <h3 className="pb-1 text-[12px] font-bold text-amber-800">মার্জ হয়েছে {merge.merged_at ? fmtDate(merge.merged_at, true) : ""}</h3>
              <dl className="grid grid-cols-1 gap-x-6 sm:grid-cols-2">
                {Object.entries(merge.data || {}).map(([k, v]) => <LeadField key={k} label={prettyLabel(k)} value={String(v)} />)}
              </dl>
            </section>
          ))}
        </div>
      </div>
    </div>,
    document.body,
  );
}

function LeadField({ label, value, onView = null }) {
  return (
    <div className="flex min-w-0 items-baseline gap-2 border-b border-slate-100 py-1.5">
      <dt className="w-44 flex-shrink-0 text-[13px] font-bold text-slate-900">{label}</dt>
      <dd className="min-w-0 flex-1 whitespace-pre-line break-words text-[13px] text-slate-600">{value}</dd>
      {onView && (
        <button type="button" onClick={onView} title="যে লিড থেকে মার্জ হয়ে এসেছে তা দেখুন"
          className="flex-shrink-0 rounded-md border border-[#B2CCFF] bg-[#EEF4FF] px-2 py-0.5 text-[11px] font-bold text-[#2554C7]">
          <i className="ti ti-eye" aria-hidden="true" /> দেখুন
        </button>
      )}
    </div>
  );
}

/** A filled follow-up form, changed later — only by the person who filled it (the server checks too). */
function FollowupEditModal({ entry, dropStage, onClose, onSaved }) {
  const { stages, reload: reloadStages } = useStages();
  const picks = useFollowupOptions();
  const pickKeys = Object.values(picks.keys);
  const wasDropped = entry.stage === dropStage; // Dropped stays Dropped (going back needs a new follow-up date)
  const [form, setForm] = useState(() => ({
    stage: entry.stage || "",
    call: entry.call_received === false ? "no" : entry.call_received || entry.call_seconds ? "yes" : "",
    minutes: entry.call_seconds ? secondsToClock(entry.call_seconds) : "",
    customer_problem: entry.notes || "",
    executive_remarks: entry.remarks || "",
    followup_reason: entry.next_followup_remarks || "",
    drop_reason: entry.drop_reason || "",
    extras: Object.entries(entry.extra || {}).map(([key, value]) => ({ key, value: String(value ?? "") })),
    problem: String((entry.extra || {}).Problem || ""),
    suggestion: String((entry.extra || {}).Suggestion || ""),
  }));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  // Dropped can be chosen here too (user's rule): it then asks for the drop reason instead of the next follow-up
  const dropped = form.stage === dropStage;
  const stageChoices = wasDropped ? [dropStage] : [...(stages || []).filter((st) => st !== dropStage), ...(dropStage ? [dropStage] : [])];

  async function save(event) {
    event.preventDefault();
    if (saving) return;
    if (dropped ? !form.drop_reason.trim() : !form.followup_reason.trim()) {
      setError(dropped ? "বাদ দেওয়ার কারণ লিখুন।" : "পরবর্তী ফলোআপের মন্তব্য লিখুন।");
      return;
    }
    const payload = {
      stage: form.stage,
      customer_problem: form.customer_problem,
      executive_remarks: form.executive_remarks,
      ...(dropped ? { drop_reason: form.drop_reason } : { followup_reason: form.followup_reason }),
      followup_extra_data: withPicks(Object.fromEntries(form.extras.map((row) => [row.key, row.value])), picks.keys,
        { problem: form.problem, suggestion: form.suggestion }),
      ...(form.call ? {
        call_received: form.call === "yes",
        call_seconds: form.call === "yes" ? parseCallTime(form.minutes) : 0,
      } : {}),
    };
    setSaving(true);
    setError("");
    try {
      await editFollowupForm(entry.task_id, payload);
      onSaved();
    } catch (err) {
      const detail = err.response?.data?.detail;
      setError(typeof detail === "string" ? detail : "সংরক্ষণ করা যায়নি।");
    } finally {
      setSaving(false);
    }
  }

  const input = "w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-[13px] text-slate-900 outline-none focus:border-blue-600 focus:ring-2 focus:ring-blue-50";
  return createPortal(
    <div className="fixed inset-0 z-[200] flex items-center justify-center bg-slate-950/45 p-3" onMouseDown={() => { if (!saving) onClose(); }}>
      <form role="dialog" aria-modal="true" aria-label="ফলোআপ ফর্ম সম্পাদনা" onSubmit={save} onMouseDown={(e) => e.stopPropagation()}
        className="flex max-h-[90dvh] w-full max-w-xl flex-col overflow-hidden rounded-xl bg-white shadow-2xl">
        <div className="shrink-0 border-b border-slate-200 p-4">
          <h2 className="text-base font-extrabold text-slate-900">ফলোআপ ফর্ম সম্পাদনা</h2>
          <p className="mt-1 text-xs text-slate-600">{fmtDate(entry.date, true)} · শুধু আপনি (যিনি ফর্মটি পূরণ করেছেন) এটি বদলাতে পারেন।</p>
        </div>
        <div className="min-h-0 space-y-3 overflow-y-auto p-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <label className="flex flex-col gap-1 text-xs font-bold text-slate-700">স্টেজ
              <OptionDropdown label="স্টেজ" value={form.stage} onChange={(v) => set({ stage: v })} options={stageChoices}
                disabled={wasDropped} allowClear={false} buttonClass={input} editNote={STAGE_EDIT_NOTE}
                canEdit={picks.can_edit} editOptions={stages} onSaveOptions={(next) => saveStageList(next, reloadStages)} />
            </label>
            <label className="flex flex-col gap-1 text-xs font-bold text-slate-700">কল
              <select className={input} value={form.call} onChange={(e) => set({ call: e.target.value })}>
                <option value="">— অপরিবর্তিত —</option>
                <option value="yes">রিসিভ হয়েছে</option>
                <option value="no">রিসিভ হয়নি</option>
              </select>
            </label>
            <label className="flex flex-col gap-1 text-xs font-bold text-slate-700">কলের সময় (মিনিট:সেকেন্ড)
              <input className={input} type="text" inputMode="decimal" placeholder="মি:সে, যেমন 2:18" disabled={form.call !== "yes"} value={form.minutes}
                onChange={(e) => set({ minutes: e.target.value })} />
            </label>
          </div>
          <label className="flex flex-col gap-1 text-xs font-bold text-slate-700">মন্তব্য / সমস্যা
            <textarea rows={3} className={input} value={form.customer_problem} onChange={(e) => set({ customer_problem: e.target.value })} />
          </label>
          <label className="flex flex-col gap-1 text-xs font-bold text-slate-700">যোগাযোগের মন্তব্য
            <textarea rows={3} className={input} value={form.executive_remarks} onChange={(e) => set({ executive_remarks: e.target.value })} />
          </label>
          {dropped && !wasDropped && (
            <p className="rounded-lg bg-rose-50 p-2.5 text-xs font-semibold text-rose-700">
              Dropped করলে এটি সবচেয়ে নতুন যোগাযোগ হলে অতিথির ফলোআপ বন্ধ হবে এবং বাকি থাকা পরের ফলোআপ বাতিল হবে।
            </p>
          )}
          {dropped ? (
            <label className="flex flex-col gap-1 text-xs font-bold text-rose-700">ড্রপের কারণ *
              <textarea rows={2} className={input} value={form.drop_reason} onChange={(e) => set({ drop_reason: e.target.value })} />
            </label>
          ) : (
            <label className="flex flex-col gap-1 text-xs font-bold text-slate-700">পরবর্তী ফলোআপের মন্তব্য *
              <textarea rows={2} className={input} value={form.followup_reason} onChange={(e) => set({ followup_reason: e.target.value })} />
              <span className="font-normal text-slate-500">পরের ফলোআপের তারিখ বদলাতে ইতিহাসের "পরের ফলোআপ" ঘর ব্যবহার করুন।</span>
            </label>
          )}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="flex flex-col gap-1 text-xs font-bold text-slate-700">সমস্যা (Problem)
              <OptionDropdown label="সমস্যা" value={form.problem} onChange={(v) => set({ problem: v })} options={picks.problem}
                buttonClass={input} canEdit={picks.can_edit} onSaveOptions={(next) => picks.save("problem", next)} />
            </div>
            {!dropped && (
              <div className="flex flex-col gap-1 text-xs font-bold text-slate-700">পরামর্শ (Suggestion)
                <OptionDropdown label="পরামর্শ" value={form.suggestion} onChange={(v) => set({ suggestion: v })} options={picks.suggestion}
                  buttonClass={input} canEdit={picks.can_edit} onSaveOptions={(next) => picks.save("suggestion", next)} />
                <SuggestionHint problem={form.problem} onPick={(v) => set({ suggestion: v })} />
              </div>
            )}
          </div>
          {form.extras.map((row, index) => pickKeys.includes(row.key) ? null : (
            <label key={row.key} className="flex flex-col gap-1 text-xs font-bold text-slate-700">{row.key}
              <input className={input} value={row.value}
                onChange={(e) => set({ extras: form.extras.map((r, i) => (i === index ? { ...r, value: e.target.value } : r)) })} />
            </label>
          ))}
          {error && <div role="alert" className="rounded-lg bg-rose-50 p-3 text-sm text-rose-700">{error}</div>}
        </div>
        <div className="flex shrink-0 justify-end gap-2 border-t border-slate-200 p-4">
          <button type="button" disabled={saving} onClick={onClose} className="rounded-lg border border-slate-200 px-4 py-2 text-sm font-bold text-slate-600">বাতিল</button>
          <button type="submit" disabled={saving} className="rounded-lg bg-[#2554C7] px-4 py-2 text-sm font-bold text-white disabled:opacity-50">
            {saving ? "সংরক্ষণ হচ্ছে…" : "পরিবর্তন সংরক্ষণ করুন"}
          </button>
        </div>
      </form>
    </div>,
    document.body,
  );
}

function leadName(lead) {
  return `${lead.source}${lead.reg_id ? ` (${lead.reg_id})` : ""} · ${fmtDate(lead.date)}`;
}

/** Confirm a merge: the source lead's data goes into the target; the source leaves the list and the task list. */
function MergeConfirm({ source, target, busy, error, onCancel, onConfirm }) {
  return createPortal(
    <div className="fixed inset-0 z-[200] flex items-center justify-center bg-slate-950/45 p-3" onMouseDown={() => { if (!busy) onCancel(); }}>
      <div role="alertdialog" aria-modal="true" aria-label="লিড মার্জ" onMouseDown={(e) => e.stopPropagation()}
        className="w-full max-w-md rounded-xl bg-white p-5 shadow-2xl">
        <h2 className="text-base font-extrabold text-slate-900">লিড মার্জ করবেন?</h2>
        <div className="mt-3 space-y-2 text-[13px]">
          <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2"><span className="font-bold text-amber-800">এই লিড: </span>{leadName(source)}</div>
          <div className="text-center text-lg text-slate-400" aria-hidden="true">↓</div>
          <div className="rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2"><span className="font-bold text-emerald-800">এই লিডে যাবে: </span>{leadName(target)}</div>
        </div>
        <ul className="mt-3 list-disc space-y-1 pl-5 text-xs text-slate-600">
          <li>প্রথম লিডের সব তথ্য দ্বিতীয় লিডের ফর্মে যাবে — একই তথ্য দুবার হবে না, শুধু নতুন (ভিন্ন) তথ্য যোগ হবে।</li>
          <li>প্রথম লিডটি এই তালিকা থেকে সরে যাবে; তার বাকি করণীয় করণীয় তালিকা থেকে মুছে যাবে।</li>
          <li>আগের সম্পন্ন কাজের ইতিহাস থেকে যাবে (দ্বিতীয় লিডের অধীনে)।</li>
          {source.kind === "EVENT" && <li>প্রোগ্রাম রেজিস্ট্রেশন ও পেমেন্টের রেকর্ড "প্রোগ্রাম" ট্যাবে থেকে যাবে।</li>}
          <li>মার্জ ফেরানো যায় না।</li>
        </ul>
        {error && <div role="alert" className="mt-3 rounded-lg bg-rose-50 p-2 text-xs text-rose-700">{error}</div>}
        <div className="mt-4 flex justify-end gap-2">
          <button type="button" disabled={busy} onClick={onCancel} className="rounded-lg border border-slate-200 px-4 py-2 text-sm font-bold text-slate-600">বাতিল</button>
          <button type="button" disabled={busy} onClick={onConfirm} className="rounded-lg bg-[#2554C7] px-4 py-2 text-sm font-bold text-white disabled:opacity-50">
            {busy ? "মার্জ হচ্ছে…" : "হ্যাঁ, মার্জ করুন"}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}

function AllLeads({ leads, focusId, customerId, onChanged }) {
  const boxRef = useRef(null);
  const [dragId, setDragId] = useState("");
  const [overId, setOverId] = useState("");
  const [ask, setAsk] = useState(null); // { source, target } lead ids
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [editTaskId, setEditTaskId] = useState(null);
  const [viewMerges, setViewMerges] = useState(null); // the lead whose merged-in leads are shown
  useEffect(() => {
    if (!focusId) return;
    boxRef.current?.querySelector(`[data-lead="${focusId}"]`)?.scrollIntoView({ block: "start", behavior: "smooth" });
  }, [focusId]);

  if (!leads.length) {
    return <div className="flex flex-1 items-center justify-center rounded-lg border border-slate-200 bg-white text-xs text-slate-400">এখনো কোনো লিড নেই।</div>;
  }
  const byId = Object.fromEntries(leads.map((lead) => [lead.id, lead]));
  const editable = leads.filter((lead) => lead.can_edit);
  const canMerge = editable.length > 1;

  function askMerge(source, target) {
    if (!source || source === target || !byId[source]?.can_edit || !byId[target]?.can_edit) return;
    setError("");
    setAsk({ source, target });
  }

  async function confirmMerge() {
    setBusy(true);
    setError("");
    try {
      const { data } = await mergeGuestLeads(customerId, ask.source, ask.target);
      setAsk(null);
      onChanged?.(`লিড মার্জ হয়েছে ✓ — ${data.added}টি নতুন তথ্য যোগ হয়েছে`);
    } catch (err) {
      const detail = err.response?.data?.detail;
      setError(typeof detail === "string" ? detail : "মার্জ করা যায়নি।");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div ref={boxRef} className="min-h-0 flex-1 space-y-2 overflow-y-auto">
      {canMerge && (
        <p className="rounded-md border border-blue-100 bg-blue-50 px-3 py-1.5 text-[12px] text-blue-800">
          একই অতিথির দুটি লিড? একটি লিড মাউস দিয়ে ধরে অন্য লিডের ওপর ছেড়ে দিন — নিশ্চিত করলে দুটি এক লিড হয়ে যাবে। (মোবাইলে: লিডের "অন্য লিডে মার্জ" তালিকা)
        </p>
      )}
      {leads.map((lead) => {
        const unique = Object.entries(dedupeEntries(lead.data || {}));
        const contact = CONTACT_PATTERNS.map((test) => unique.find(([k]) => test(k))).filter(Boolean);
        const contactKeys = new Set(contact.map(([k]) => k));
        const rest = unique.filter(([k]) => !contactKeys.has(k));
        const dob = rest.find(([k]) => /birth|dob|জন্ম/i.test(k))?.[1];
        const age = ageFromDob(dob);
        const pay = lead.payment;
        return (
          <article key={lead.id} data-lead={lead.id}
            draggable={canMerge && lead.can_edit}
            onDragStart={(e) => { setDragId(lead.id); e.dataTransfer.setData("text/plain", lead.id); e.dataTransfer.effectAllowed = "move"; }}
            onDragEnd={() => { setDragId(""); setOverId(""); }}
            onDragOver={(e) => { if (dragId && dragId !== lead.id && lead.can_edit) { e.preventDefault(); e.dataTransfer.dropEffect = "move"; if (overId !== lead.id) setOverId(lead.id); } }}
            onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setOverId((id) => (id === lead.id ? "" : id)); }}
            onDrop={(e) => { e.preventDefault(); const source = e.dataTransfer.getData("text/plain") || dragId; setDragId(""); setOverId(""); askMerge(source, lead.id); }}
            className={`rounded-lg border bg-white px-3 py-2 transition ${canMerge && lead.can_edit ? "cursor-grab active:cursor-grabbing" : ""} ${
              overId === lead.id ? "border-blue-500 ring-2 ring-blue-200" : dragId === lead.id ? "border-dashed border-slate-400 opacity-60" : lead.id === focusId ? "border-slate-500" : "border-slate-200"}`}>
            <header className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 pb-1">
              <h3 className="text-[14px] font-bold text-slate-900">{lead.source}</h3>
              <span className="text-[12px] text-slate-500">{LEAD_KIND[lead.kind] || lead.kind}</span>
              {lead.reg_id && <span className="font-mono text-[12px] text-slate-500">{lead.reg_id}</span>}
              <span className="ml-auto text-[12px] text-slate-500">
                {fmtDate(lead.date, true)}{lead.entered_by ? ` · এন্ট্রি করেছেন ${lead.entered_by}` : ""}
              </span>
              {lead.can_edit && lead.task_id && (
                <button type="button" onClick={() => setEditTaskId(lead.task_id)}
                  className="rounded-md border border-[#B2CCFF] bg-[#EEF4FF] px-2 py-0.5 text-[11px] font-bold text-[#2554C7]">সম্পাদনা</button>
              )}
              {canMerge && lead.can_edit && (
                <select aria-label="অন্য লিডে মার্জ" value="" onChange={(e) => askMerge(lead.id, e.target.value)}
                  className="rounded-md border border-slate-200 bg-white px-1.5 py-0.5 text-[11px] text-slate-600">
                  <option value="">অন্য লিডে মার্জ…</option>
                  {editable.filter((other) => other.id !== lead.id).map((other) => (
                    <option key={other.id} value={other.id}>{leadName(other)}</option>
                  ))}
                </select>
              )}
            </header>
            {lead.merged_from?.length > 0 && (
              <p className="pb-1 text-[11px] text-slate-500">
                মার্জ হয়ে এসেছে: {lead.merged_from.join(" · ")}
                {lead.merges?.length > 0 && (
                  <button type="button" onClick={() => setViewMerges(lead)} className="ml-2 font-bold text-[#2554C7] hover:underline">দেখুন</button>
                )}
              </p>
            )}
            <dl className="grid grid-cols-1 gap-x-8 md:grid-cols-2">
              {[...contact, ...rest].map(([k, v]) => (
                <LeadField key={k} label={prettyLabel(k)} value={/birth|dob/i.test(k) ? String(v).slice(0, 10) : String(v)}
                  onView={/\(মার্জ/.test(k) && lead.merges?.length ? () => setViewMerges(lead) : null} />
              ))}
              {age !== "" && <LeadField label="বয়স (জন্ম তারিখ থেকে)" value={`${age} বছর`} />}
              {pay && (
                <>
                  <LeadField label="পেমেন্টের পরিমাণ" value={`${pay.amount} ${pay.currency}`} />
                  <LeadField label="পেমেন্টের অবস্থা" value={pay.status} />
                  <LeadField label="পেমেন্টের মাধ্যম" value={pay.method || "—"} />
                  <LeadField label="ট্রানজ্যাকশন আইডি" value={pay.transaction_id} />
                  <LeadField label="ব্যাংক ট্রানজ্যাকশন আইডি" value={pay.bank_transaction_id || "—"} />
                  <LeadField label="পেমেন্টের সময়" value={pay.paid_at ? fmtDate(pay.paid_at, true) : "—"} />
                </>
              )}
            </dl>
          </article>
        );
      })}
      {ask && byId[ask.source] && byId[ask.target] && (
        <MergeConfirm source={byId[ask.source]} target={byId[ask.target]} busy={busy} error={error}
          onCancel={() => { setAsk(null); setError(""); }} onConfirm={confirmMerge} />
      )}
      {viewMerges && <MergedLeadsCard lead={viewMerges} onClose={() => setViewMerges(null)} />}
      {editTaskId && (
        <LeadFormModal taskId={editTaskId} onClose={() => setEditTaskId(null)}
          onSaved={() => { setEditTaskId(null); onChanged?.("লিডের তথ্য সংরক্ষণ হয়েছে ✓"); }} />
      )}
    </div>
  );
}

function RegistrationRow({ entry, dropStage }) {
  const [open, setOpen] = useState(false);
  const isRegistration = entry.type === "REGISTRATION";
  const dropped = entry.stage === dropStage;
  const details = Object.entries(entry.details || {});
  return (
    <tr className={isRegistration ? "bg-indigo-50/40" : dropped ? "bg-rose-50/40" : "bg-white"}>
      <td data-label="তারিখ" className={`${TD} qf-stack-half text-center font-bold text-slate-800`}>
        {fmtDate(entry.date, true)}
        <TypeUnderDate type={entry.type} />
      </td>
      <td data-label="ধরন" className={`${TD} ${TYPE_TD} qf-stack-half text-center text-[12px] font-bold ${TYPE_CELL[entry.type] || ""} guest-history-type-cell`}>
        {TYPE_LABEL[entry.type] || entry.type}
      </td>
      <td data-label="প্রোগ্রাম / স্টেজ / কল" className={`${TD} !p-0`}>
        <DetailLines
          program={isRegistration ? `${entry.program}-এ রেজিস্ট্রেশন` : entry.program}
          stage={isRegistration ? "" : entry.stage}
          call={isRegistration ? "" : callText(entry)}
          assign={isRegistration ? "" : entry.by}
          assignDate={isRegistration ? null : entry.assigned_at}
          showEmpty={!isRegistration}
        />
      </td>
      <td data-label="মন্তব্য" className={`${TD} text-center text-slate-700`}>
        {[entry.notes, entry.remarks].filter(Boolean).join(" — ") || <span className="text-slate-300">—</span>}
        {Object.keys(entry.extra || {}).length > 0 && (
          <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-2 gap-y-0.5 border-t border-slate-100 pt-1 text-left text-[12px]">
            {Object.entries(entry.extra).map(([label, value]) => (
              <Fragment key={label}><dt className="font-semibold text-slate-400">{label}</dt><dd className="break-words text-slate-700">{String(value ?? "")}</dd></Fragment>
            ))}
          </dl>
        )}
        {isRegistration && details.length > 0 && (
          <div className="mt-1">
            <button type="button" onClick={() => setOpen((v) => !v)} className="text-[11px] font-bold text-indigo-600 hover:underline">
              {open ? "লুকান" : `ফর্মের সব তথ্য (${details.length})`}
            </button>
            {open && (
              <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-2 gap-y-0.5 text-left text-[12px]">
                {details.map(([label, value]) => (
                  <Fragment key={label}><dt className="text-slate-400">{label}</dt><dd className="break-words text-slate-700">{value}</dd></Fragment>
                ))}
              </dl>
            )}
          </div>
        )}
      </td>
      <td data-label="ফলোআপের তারিখ" className={`${TD} qf-stack-half text-center ${isRegistration ? "" : dropped ? "bg-rose-50" : "bg-rose-100"}`}>
        {isRegistration ? null : dropped ? (
          <span className="text-[12px] font-bold text-rose-700">Dropped · ফলোআপ বন্ধ</span>
        ) : entry.next_followup_date ? (
          <span className="text-[12px] font-bold text-slate-800">পরের ফলোআপ:<br />{fmtDate(entry.next_followup_date)}</span>
        ) : <span className="text-slate-300">—</span>}
      </td>
      <td data-label="ফলোআপ মন্তব্য" className={`${TD} qf-stack-half text-center text-[12px] text-slate-700`}>
        {dropped ? (entry.drop_reason || "—") : (entry.next_followup_remarks || (isRegistration ? "" : "—"))}
      </td>
    </tr>
  );
}

function DetailLines({ program, stage, call, assign, assignDate, showEmpty, stageNode, callNode, assignNode }) {
  const line = "border-b border-slate-100 px-2 py-1 last:border-b-0";
  return (
    <div className="text-[12px]">
      <div className={`${line} text-slate-700`}><span className="font-black">Event:</span> <span className="font-semibold">{program || "—"}</span></div>
      {(showEmpty || stage) && (
        <div className={`${line} flex flex-wrap items-center gap-1`}><span className="font-bold text-slate-500">স্টেজ:</span>{stageNode || (stage ? <StageBadge stage={stage} /> : "")}</div>
      )}
      {(showEmpty || call) && (
        <div className={line}><span className="text-slate-500">📞 </span>{callNode || <span className="font-semibold text-slate-700">{call}</span>}</div>
      )}
      {(showEmpty || assign) && (
        <div className={`${line} flex flex-wrap items-center gap-1`}>
          <span className="font-bold text-slate-500">দায়িত্বে:</span>
          <span className="inline-flex items-center gap-1 rounded-full bg-indigo-100 px-2 py-0.5 text-[11px] font-bold text-indigo-800 ring-1 ring-inset ring-indigo-200">
            👤 {assignNode || assign || "এসাইন হয়নি"}
          </span>
          {assignDate && <span className="text-[11px] text-slate-500">· {fmtDate(assignDate)}</span>}
        </div>
      )}
    </div>
  );
}

/** The follow-up form's সমস্যা / পরামর্শ picks go into the task's extra data (keys "Problem" / "Suggestion", like the
 *  team's sheet); an empty pick removes its key. */
// the stage list edited from a form's stage dropdown (✎) — the same list as Settings → অতিথির স্টেজ;
// Dropped always stays (the server adds it back)
async function saveStageList(next, reload) {
  await updateStages(next);
  await reload();
}
const STAGE_EDIT_NOTE = "“Dropped” সবসময় থাকবে; পুরোনো অতিথির স্টেজ বদলায় না।";

function withPicks(extra, keys, picks) {
  const out = { ...(extra || {}) };
  for (const [kind, value] of Object.entries(picks)) {
    if (value) out[keys[kind]] = value;
    else delete out[keys[kind]];
  }
  return out;
}

function OpenTaskRow({ task, guest, highlighted, dropStage, onCompleted, callResult }) {
  const { stages, reload: reloadStages } = useStages();
  const picks = useFollowupOptions();
  const draftKey = `qf_task_draft_${task.id}`;
  const [form, setForm] = useState(() => {
    const restored = {
      stage: task.stage || "",
      customer_problem: task.customer_problem || "",
      next_following_date: task.next_following_date ? toLocalInput(task.next_following_date) : "",
      followup_reason: task.followup_reason || "",
      drop_reason: task.drop_reason || "",
      call_received: "",
      call_minutes: "",
      problem: String(task.followup_extra_data?.Problem || ""),
      suggestion: String(task.followup_extra_data?.Suggestion || ""),
      ...(draftStore.read(`qf_task_draft_${task.id}`) || {}), // what was typed before leaving the page
    };
    // the next follow-up is a date only (older drafts carried a time too)
    return { ...restored, next_following_date: String(restored.next_following_date || "").slice(0, 10) };
  });
  const [draftSavedAt, setDraftSavedAt] = useState(() => (draftStore.read(`qf_task_draft_${task.id}`) ? "restored" : ""));
  const touched = useRef(false);
  useEffect(() => {
    if (!touched.current) return undefined;
    draftStore.write(draftKey, form);
    setDraftSavedAt(formatTime(new Date()));
    return undefined;
  }, [form, draftKey]);
  const [saving, setSaving] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const dropped = form.stage === dropStage;
  const dueDay = dhakaDateKey(task.due_date);
  const overdue = Boolean(dueDay) && dueDay < localDate();
  const set = (key, value) => { touched.current = true; setForm((f) => ({ ...f, [key]: value })); setError(""); setMessage(""); };
  const input = "w-full rounded-md border border-slate-300 bg-white px-2 py-1 text-[12px] outline-none focus:border-indigo-500";

  // a call made with the header's Call button fills this row's call fields
  useEffect(() => {
    if (!callResult) return;
    touched.current = true;
    setForm((f) => ({
      ...f,
      call_received: callResult.answered ? "yes" : "no",
      call_minutes: callResult.answered ? secondsToClock(callResult.seconds) : "",
    }));
  }, [callResult]);

  function payload() {
    return {
      stage: form.stage,
      customer_problem: form.customer_problem,
      // date only: sent as that local day (10:00), so it opens on exactly that date
      next_following_date: !dropped && form.next_following_date ? `${form.next_following_date.slice(0, 10)}T10:00:00` : null,
      followup_reason: dropped ? "" : form.followup_reason,
      drop_reason: dropped ? form.drop_reason : "",
      followup_extra_data: withPicks(task.followup_extra_data, picks.keys,
        { problem: form.problem || "", suggestion: form.suggestion || "" }),
    };
  }

  async function saveDraft() {
    setSaving("draft");
    try {
      await updateTask(task.id, { ...payload(), status: "pending" });
      setMessage("খসড়া সংরক্ষণ হয়েছে");
    } catch (err) {
      setError(err.response?.data?.detail || "খসড়া সংরক্ষণ করা যায়নি।");
    } finally {
      setSaving("");
    }
  }

  async function complete() {
    if (!form.stage) return setError("স্টেজ নির্বাচন করুন।");
    if (form.call_received === "") return setError("কল রিসিভ হয়েছে / হয়নি নির্বাচন করুন।");
    if (dropped && !form.drop_reason.trim()) return setError("ড্রপ করার কারণ লিখুন।");
    if (!dropped && (!form.next_following_date || !form.followup_reason.trim())) {
      return setError("পরের ফলোআপের তারিখ ও ফলোআপ মন্তব্য দুটোই দিন (স্টেজ = Dropped হলে লাগবে না)।");
    }
    setSaving("complete");
    try {
      const received = form.call_received === "yes";
      await updateTask(task.id, {
        ...payload(),
        status: "completed",
        call_received: received,
        call_seconds: received ? parseCallTime(form.call_minutes) : 0,
      });
      draftStore.clear(draftKey);
      onCompleted?.();
    } catch (err) {
      const detail = err.response?.data?.detail;
      setError(Array.isArray(detail) ? detail.map((d) => d.msg).join(", ") : detail || "করণীয় সম্পন্ন করা যায়নি।");
      setSaving("");
    }
  }

  const ring = highlighted ? "bg-indigo-50" : "";
  // overdue: red row + red edge, still fillable whenever the communicator gets to it
  const rowBg = overdue ? "bg-rose-50" : "bg-emerald-50/40";
  const edge = highlighted ? "border-l-4 border-l-indigo-500" : overdue ? "border-l-4 border-l-rose-600" : "border-l-4 border-l-emerald-500";
  const overdueNote = overdue && (
    <div className="mt-1 text-[10px] font-semibold leading-tight text-rose-700">সময় পার হয়েছে — এখনো পূরণ করা যাবে</div>
  );

  if (!task.can_complete) {
    return (
      <tr data-open-task={task.id} className={`${overdue ? "bg-rose-50" : "bg-slate-50"} ${ring}`}>
        <td data-label="তারিখ" className={`${TD} qf-stack-half ${edge} text-center`}>
          <div className="text-[12px] font-bold text-slate-700">{task.due_date ? `নির্ধারিত ${fmtDate(task.due_date)}` : "বাকি"}</div>
          {overdue && <span className="mt-0.5 inline-block rounded bg-rose-600 px-1.5 py-0.5 text-[10px] font-bold text-white">সময় পেরিয়েছে</span>}
          <TypeUnderDate type={task.type} leadId={task.lead_id} />
        </td>
        <td data-label="ধরন" className={`${TD} ${TYPE_TD} qf-stack-half text-center text-[12px] font-bold guest-history-type-cell`}>
          {TYPE_LABEL[task.type]}
          <DetailsButton leadId={task.lead_id} />
        </td>
        <td colSpan={4} className={`${TD} text-[12px] text-slate-500`}>
          {task.program} — খোলা করণীয়, {task.assignee_name ? `${task.assignee_name}-এর কাছে` : "এখনো কাউকে এসাইন করা হয়নি"}। শুধু দায়িত্বপ্রাপ্ত বাণীবাহক বা এডমিন এটি সম্পন্ন করতে পারবেন।
        </td>
      </tr>
    );
  }

  return (
    <>
      <tr data-open-task={task.id} className={`qf-stack-join ${rowBg} ${ring}`}>
        <td data-label="তারিখ" className={`${TD} qf-stack-half ${edge} text-center`}>
          <div className="font-bold text-slate-800">{fmtDate(new Date(), true)}</div>
          {task.due_date && <div className={`text-[11px] ${overdue ? "font-bold text-rose-700" : "text-slate-500"}`}>নির্ধারিত {fmtDate(task.due_date)}</div>}
          {overdue && <span className="mt-0.5 inline-block rounded bg-rose-600 px-1.5 py-0.5 text-[10px] font-bold text-white">সময় পেরিয়েছে</span>}
          {overdueNote}
          <TypeUnderDate type={task.type} leadId={task.lead_id} />
        </td>
        <td data-label="ধরন" className={`${TD} ${TYPE_TD} qf-stack-half text-center text-[12px] font-bold guest-history-type-cell`}>
          {TYPE_LABEL[task.type]}
          <DetailsButton leadId={task.lead_id} />
        </td>
        <td data-label="প্রোগ্রাম / স্টেজ / কল" className={`${TD} !p-0`}>
          <DetailLines
            program={task.program}
            showEmpty
            stageNode={(
              <OptionDropdown label="স্টেজ" value={form.stage} onChange={(v) => set("stage", v)} options={stages}
                placeholder="নির্বাচন করুন *" buttonClass={input} className="mt-0.5 w-full" editNote={STAGE_EDIT_NOTE}
                canEdit={picks.can_edit} onSaveOptions={(next) => saveStageList(next, reloadStages)} />
            )}
            callNode={(
              <span className="mt-0.5 flex flex-wrap items-center gap-1">
                <select value={form.call_received} onChange={(e) => set("call_received", e.target.value)} className={`${input} !w-auto`}>
                  <option value="">কল *</option>
                  <option value="yes">রিসিভ হয়েছে</option>
                  <option value="no">রিসিভ হয়নি</option>
                </select>
                <input type="text" inputMode="decimal" placeholder="মি:সে" aria-label="কলের সময় (মিনিট:সেকেন্ড)" title="কলের সময় মিনিট:সেকেন্ড (যেমন 2:18) — কল শেষে নিজে থেকে বসে" value={form.call_minutes}
                  onChange={(e) => set("call_minutes", e.target.value)} className={`${input} !w-16`} disabled={form.call_received === "no"} />
                {guest.mobile && (
                  <CallButton phone={guest.mobile} name={guest.full_name} taskId={task.id} customerId={guest.id} label="কল"
                    className="inline-flex items-center gap-1 rounded-md bg-emerald-600 px-2.5 py-1 text-[11px] font-bold text-white hover:bg-emerald-700 disabled:opacity-50"
                    onStarted={() => set("call_received", "")}
                    onEnded={({ answered, seconds }) => { touched.current = true; setForm((f) => ({
                      ...f, call_received: answered ? "yes" : "no",
                      call_minutes: answered ? secondsToClock(seconds) : "",
                    })); }}
                    onError={(msg) => setError(msg)} />
                )}
              </span>
            )}
            assignNode={task.assignee_name || "এসাইন হয়নি"}
            assignDate={task.assigned_at}
          />
        </td>
        <td data-label="মন্তব্য" className={TD}>
          <div
            className="mb-1 text-[12px] text-slate-700"
            title={task.pending_plan ? "আগের করণীয় সম্পন্ন করার সময় পরবর্তী ফলোআপের জন্য সেট করা নোট" : "প্রোগ্রাম ফর্ম / ম্যানুয়াল লিড এন্ট্রিতে দেওয়া — বদলানো যায় না"}
          >
            <span className="font-black">{task.pending_plan ? "পরবর্তী ফলোআপ নোট:" : "মন্তব্য / সমস্যা:"}</span>{" "}
            <span className={`whitespace-pre-line ${task.pending_plan ? "font-semibold" : ""}`}>
              {task.pending_plan || task.submitted_note || <span className="text-slate-400">কিছু দেওয়া হয়নি</span>}
            </span>
          </div>
          <label className="text-[10px] font-bold uppercase tracking-wide text-slate-500">যোগাযোগের মন্তব্য</label>
          <textarea rows={3} value={form.customer_problem} onChange={(e) => set("customer_problem", e.target.value)}
            placeholder="এই কলে অতিথি সম্পর্কে কী জানলেন" className={input} />
          <label className="mt-1 block text-[10px] font-bold uppercase tracking-wide text-slate-500">সমস্যা (Problem)</label>
          <OptionDropdown label="সমস্যা" value={form.problem} onChange={(v) => set("problem", v)} options={picks.problem}
            buttonClass={input} canEdit={picks.can_edit} onSaveOptions={(next) => picks.save("problem", next)} />
        </td>
        {dropped ? (
          <td colSpan={2} className={`${TD} bg-rose-50`}>
            <label className="text-[11px] font-bold text-rose-700">ড্রপের কারণ *</label>
            <textarea rows={3} value={form.drop_reason} onChange={(e) => set("drop_reason", e.target.value)} placeholder="কেন ড্রপ করছেন" className={input} />
            <p className="mt-0.5 text-[11px] font-semibold text-rose-600">ফলোআপ বন্ধ হয়ে যাবে — আর কোনো রিমাইন্ডার আসবে না।</p>
          </td>
        ) : (
          <>
            <td className={`${TD} qf-stack-half`}>
              <label className="text-[11px] font-bold text-slate-700">পরের ফলোআপ *</label>
              <DateInput min={toLocalInput(new Date()).slice(0, 10)} value={form.next_following_date} onChange={(e) => set("next_following_date", e.target.value)} className={input} />
              <p className="mt-0.5 text-[10px] leading-tight text-slate-400/60">এই তারিখে করণীয়টি নিজে থেকেই করণীয় তালিকায় আসবে</p>
              <label className="mt-1.5 block text-[11px] font-bold text-slate-700">পরামর্শ (Suggestion)</label>
              <OptionDropdown label="পরামর্শ" value={form.suggestion} onChange={(v) => set("suggestion", v)} options={picks.suggestion}
                buttonClass={input} canEdit={picks.can_edit} onSaveOptions={(next) => picks.save("suggestion", next)} />
              <SuggestionHint problem={form.problem} onPick={(v) => set("suggestion", v)} />
            </td>
            <td data-label="ফলোআপ মন্তব্য *" className={`${TD} qf-stack-half`}>
              <textarea rows={4} value={form.followup_reason} onChange={(e) => set("followup_reason", e.target.value)}
                placeholder="পরের কলে কী আলোচনা করবেন *" className={input} />
            </td>
          </>
        )}
      </tr>
      <tr className={`qf-stack-cont ${rowBg} ${ring}`}>
        <td colSpan={5} className={`${TD} ${edge} !py-1.5`}>
          <div className="flex flex-wrap items-center justify-end gap-2">
            {error && <span className="mr-auto rounded bg-rose-50 px-2 py-1 text-[12px] font-semibold text-rose-700">{error}</span>}
            {message && !error && <span className="mr-auto text-[12px] font-semibold text-emerald-700">{message}</span>}
            {!error && !message && draftSavedAt && (
              <span className="mr-auto text-[11px] text-slate-500">
                {draftSavedAt === "restored" ? "↺ আগের খসড়া ফিরিয়ে আনা হয়েছে" : `✓ খসড়া স্বয়ংক্রিয়ভাবে সংরক্ষিত ${draftSavedAt}`}
              </span>
            )}
            <button type="button" onClick={saveDraft} disabled={Boolean(saving)}
              className="rounded-md border border-slate-300 bg-white px-3 py-1 text-[12px] font-bold text-slate-600 disabled:opacity-50">
              {saving === "draft" ? "সংরক্ষণ হচ্ছে…" : "খসড়া সংরক্ষণ"}
            </button>
            <button type="button" onClick={complete} disabled={Boolean(saving)}
              className="rounded-md bg-emerald-600 px-4 py-1 text-[12px] font-bold text-white hover:bg-emerald-700 disabled:opacity-50">
              {saving === "complete" ? "সম্পন্ন হচ্ছে…" : "✓ করণীয় সম্পন্ন করুন"}
            </button>
          </div>
        </td>
      </tr>
    </>
  );
}

function toLocalInput(iso) {
  const date = parseDhakaDate(iso);
  return date ? localDateTime(date).slice(0, 16) : "";
}
