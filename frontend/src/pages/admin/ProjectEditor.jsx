import { useBackTo } from "../../hooks/useAppHistory.js";
import { useAdminPageTitle } from "../../components/AdminPageTitleContext.jsx";
import { useEffect, useState, useCallback } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { getProject, getProjectShortLink, publicOrigin, shortLinkUrl, togglePublish } from "../../api/guest.js";
import EventTab from "./tabs/EventTab.jsx";
import FieldsTab from "./tabs/FieldsTab.jsx";
import RegistrationsTab from "./tabs/RegistrationsTab.jsx";
import SettingsTab from "./tabs/SettingsTab.jsx";
import { useRealtimeRefresh } from "../../realtime/RealtimeContext.jsx";
import usePermissions from "../../hooks/usePermissions.js";
import ShareLinkChooser from "../../components/ShareLinkChooser.jsx";

const TABS = [
  { id: "event", label: "প্রোগ্রাম" },
  { id: "fields", label: "ফর্ম ফিল্ড" },
  { id: "registrations", label: "রেজিস্ট্রেশন" },
  { id: "settings", label: "সেটিংস" },
];

export default function ProjectEditor({ onLoggedOut, currentUser }) {
  const { id } = useParams();
  const { canIn } = usePermissions(currentUser);
  // the role's permission, or one given to this person for this program only
  const can = (key) => canIn(id, key);
  const legacyAdmin = currentUser?.role === "admin" || Boolean(currentUser?.is_super_admin);
  // the same rules the API enforces: show only what this person may really do
  const canEdit = legacyAdmin || can("events.edit");
  const canPublish = legacyAdmin || can("events.publish");
  const canSeeRegistrations = legacyAdmin || can("events.registrations");
  const visibleTabs = TABS.filter((t) => t.id !== "registrations" || canSeeRegistrations);
  const navigate = useNavigate();
  const backTo = useBackTo();
  const [project, setProject] = useState(null);
  useAdminPageTitle(project?.name || null);
  // editing a registration: the permission in the program's own group (global
  // programs: anywhere) — the same rule as the API (permissions.can_edit_registrations)
  const canEditRegistrations = legacyAdmin || (currentUser?.project_permissions?.[id] || []).includes("events.registrations_edit") || (project?.group_id
    ? (currentUser?.memberships || []).some((m) => m.group_id === project.group_id && m.effective_permissions?.includes("events.registrations_edit"))
    : can("events.registrations_edit"));
  // tab in the URL (?tab=) so Back / Forward step through tabs like pages
  const [params, setParams] = useSearchParams();
  const wantedTab = params.get("tab") || (canSeeRegistrations && !canEdit ? "registrations" : "event");
  const tab = visibleTabs.some((t) => t.id === wantedTab) ? wantedTab : "event";
  const setTab = (next) => setParams(next === "event" ? {} : { tab: next });
  const [publishBusy, setPublishBusy] = useState(false);
  const [publishError, setPublishError] = useState("");
  const [urlCopied, setUrlCopied] = useState(false);

  const reload = useCallback(() => {
    getProject(id)
      .then((res) => setProject(res.data))
      .catch((err) => {
        if (err.response?.status === 401) onLoggedOut();
        else if (err.response?.status === 404) navigate("/admin");
      });
  }, [id, navigate, onLoggedOut]);

  useEffect(reload, [reload]);
  useRealtimeRefresh(["projects"], reload);

  useEffect(() => {
    window.addEventListener("qf:refresh-current-view", reload);
    return () => window.removeEventListener("qf:refresh-current-view", reload);
  }, [reload]);

  async function handleTogglePublish() {
    setPublishBusy(true);
    setPublishError("");
    try {
      const res = await togglePublish(id);
      setProject((current) => ({ ...res.data, share_token: res.data.share_token || current?.share_token || "" }));
    } catch (err) {
      setPublishError(err.response?.data?.detail || "প্রকাশ করা যায়নি।");
    } finally {
      setPublishBusy(false);
    }
  }

  const canChooseLink = can("events.lead_links");
  const [linkChooser, setLinkChooser] = useState(false);

  async function handleCopyUrl() {
    if (canChooseLink) { setLinkChooser(true); return; } // admins: for an ad or for one guest
    try {
      await navigator.clipboard.writeText(shareUrl);
      setUrlCopied(true);
    } catch {
      return;
    }
  }

  const [shortCode, setShortCode] = useState("");
  const [linkMode, setLinkMode] = useState(""); // which link is shown: ads | individual
  useEffect(() => {
    if (!project?.id) return undefined;
    let cancelled = false;
    getProjectShortLink(project.id).then((res) => { if (!cancelled) { setShortCode(res.data?.code || ""); setLinkMode(res.data?.mode || ""); } }).catch(() => {});
    return () => { cancelled = true; };
  }, [project?.id]);

  useEffect(() => {
    if (!urlCopied) return undefined;
    const timer = window.setTimeout(() => setUrlCopied(false), 3000);
    return () => window.clearTimeout(timer);
  }, [urlCopied]);

  if (!project) {
    return <div className="px-6 py-14 text-center text-sm text-[#667085]">লোড হচ্ছে…</div>;
  }
 
  const shareSuffix = project.share_token ? `&via=${encodeURIComponent(project.share_token)}` : "";
  // short link (<site>/s/Ab3xK9) for ads / posts; the long one until it is ready
  const shareUrl = shortCode ? shortLinkUrl(shortCode) : `${publicOrigin()}/?q=${encodeURIComponent(project.id)}${shareSuffix}`;

  return (
    <div className="w-full max-w-none px-1 py-3 sm:px-2"> 
      {linkChooser && (
        <ShareLinkChooser project={project} onClose={() => setLinkChooser(false)}
          onCopied={(mode, url) => { setShortCode(url.split("/s/")[1] || shortCode); setLinkMode(mode); setUrlCopied(true); }} />
      )}
      <button onClick={() => backTo("/admin/events")} className="back-button mb-4">
        সব প্রোগ্রাম
      </button>

      <div className="mb-5 flex flex-col gap-3 rounded-xl border border-[#E4E7EC] bg-white p-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="w-full min-w-0 sm:flex-1">
          <div className="mt-2 flex w-full max-w-xl min-w-0 items-center rounded-lg border border-[#D0D5DD] bg-[#F9FAFB] p-1">
            {linkMode && (
              <span className={`ml-1 shrink-0 rounded-md px-1.5 py-0.5 text-[10px] font-bold ${linkMode === "ads" ? "bg-[#EEF4FF] text-[#2554C7]" : "bg-[#ECFDF3] text-[#067647]"}`}
                title={linkMode === "ads" ? "এই লিংকে ফর্ম পূরণ = নতুন লিড" : "এই লিংকে ফর্ম পূরণ = শুধু অতিথির প্রোফাইলে প্রোগ্রাম"}>
                {linkMode === "ads" ? "অ্যাড" : "অতিথি"}
              </span>
            )}
            <a
              href={shareUrl}
              target="_blank"
              rel="noreferrer"
              title={shareUrl}
              className="min-w-0 flex-1 truncate px-2 text-[11px] text-[#667085] hover:text-[#2554C7] hover:underline"
            >
              {shareUrl}
            </a>
            <button
              type="button"
              onClick={handleCopyUrl}
              title={urlCopied ? "URL কপি হয়েছে" : "URL কপি করুন"}
              aria-label={urlCopied ? "URL কপি হয়েছে" : "URL কপি করুন"}
              className={`w-[68px] flex-none rounded-md px-2 py-1.5 text-[10px] font-bold transition-all duration-200 hover:scale-105 hover:shadow-md active:scale-95 ${
                urlCopied
                  ? "bg-[#ECFDF3] text-[#027A48]"
                  : "bg-white text-[#344054] shadow-sm ring-1 ring-inset ring-[#D0D5DD] hover:text-[#2554C7]"
              }`}
            >
              {urlCopied ? "কপি হয়েছে" : "কপি"}
            </button>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className={`rounded-full px-2.5 py-1 text-[10px] font-bold uppercase tracking-wide ${project.published ? "bg-[#ECFDF3] text-[#027A48]" : "bg-[#F1F2F4] text-[#667085]"}`}>
            {project.published ? "প্রকাশিত" : "খসড়া"}
          </span>
          {canPublish && <button
            onClick={handleTogglePublish}
            disabled={publishBusy}
            className={`rounded-full px-4 py-2 text-xs font-bold text-white transition-all duration-200 hover:scale-105 hover:shadow-md active:scale-95 disabled:cursor-wait disabled:opacity-60 disabled:hover:scale-100 disabled:active:scale-100 ${
              project.published ? "bg-[#667085] hover:opacity-90" : "bg-[#027A48] hover:opacity-90"
            }`}
          >
            {project.published ? "প্রকাশ বন্ধ করুন" : "প্রকাশ করুন"}
          </button>}
        </div>
      </div>

      {publishError && <div className="mb-4 rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs text-[#D92D20]">{publishError}</div>}

      <div className="mb-5 flex gap-1 rounded-xl bg-[#F1F2F4] p-1">
        {visibleTabs.map((t) => (
          <button
            key={t.id}
            onClick={() => setTab(t.id)}
            className={`flex-1 rounded-lg py-2 text-xs font-semibold transition ${
              tab === t.id ? "bg-white text-[#17368F] shadow-sm" : "text-[#667085] hover:text-[#344054]"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {!canEdit && tab !== "registrations" && (
        <div className="mb-3 rounded-lg border border-[#FEDF89] bg-[#FFFAEB] px-3 py-2 text-xs font-semibold text-[#B54708]">
          শুধু দেখার অনুমতি আছে — পরিবর্তন করতে “প্রোগ্রামের তথ্য ও ফর্মের ঘর সম্পাদনা” অনুমতি লাগবে।
        </div>
      )}
      {/* no edit permission → the forms are read-only instead of failing on save */}
      <fieldset disabled={!canEdit && tab !== "registrations"} className="m-0 min-w-0 border-0 p-0">
      {tab === "event" && <EventTab project={project} onSaved={(next) => setProject((current) => ({ ...next, share_token: next.share_token || current?.share_token || "" }))} />}
      {tab === "fields" && <FieldsTab projectId={project.id} />}
      {tab === "registrations" && <RegistrationsTab projectId={project.id} canEdit={canEditRegistrations} canExport={can("events.registrations_export")} />}
      {tab === "settings" && <SettingsTab project={project} onSaved={(next) => setProject((current) => ({ ...next, share_token: next.share_token || current?.share_token || "" }))} />}
      </fieldset>
    </div>
  );
}
