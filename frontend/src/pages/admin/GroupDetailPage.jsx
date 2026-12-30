import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  cancelJoinRequest,
  getGroup,
  listMyJoinRequests,
  listRoles,
  updateGroup,
  updateGroupDetails,
  uploadGroupImage,
} from "../../api/guest.js";
import ProfileAvatar from "../../components/ProfileAvatar.jsx";
import ImageCropModal from "../../components/ImageCropModal.jsx";
import ImageLightbox from "../../components/ImageLightbox.jsx";
import { useAdminPageTitle } from "../../components/AdminPageTitleContext.jsx";
import { UsersIcon } from "../../components/Icons.jsx";
import { useAutosave } from "../../hooks/useAutosave.js";
import usePermissions from "../../hooks/usePermissions.js";
import { useRealtimeRefresh } from "../../realtime/RealtimeContext.jsx";
import { assignableRoles } from "./groupRoles.js";
import { DeleteGroupModal, JoinModal, MembersModal, accentFor, confirmDeactivate, initials } from "./GroupsPage.jsx";
import { Badge, Btn, Card, ErrorLine, INPUT, errorText } from "./ui.jsx";
import { formatDate as fmtDate } from "../../utils/format.js";

function formatDate(value) {
  if (!value) return "—";
  try {
    return fmtDate(value);
  } catch {
    return String(value);
  }
}

export default function GroupDetailPage({ currentUser }) {
  const { groupId } = useParams();
  const navigate = useNavigate();
  const { isSuperAdmin } = usePermissions(currentUser);
  const [group, setGroup] = useState(null);
  useAdminPageTitle(group?.name || null);
  const [roles, setRoles] = useState([]);
  const [myRequest, setMyRequest] = useState(null);
  const [error, setError] = useState("");
  const [cropFile, setCropFile] = useState(null);
  const [viewImage, setViewImage] = useState(false);
  const [imageBusy, setImageBusy] = useState(false);
  const [membersOpen, setMembersOpen] = useState(false);
  const [joinOpen, setJoinOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [details, setDetails] = useState(null); // { description, extra_fields }
  const [memberQuery, setMemberQuery] = useState("");
  const [nameEditing, setNameEditing] = useState(false);
  const [nameDraft, setNameDraft] = useState("");
  const [nameSaving, setNameSaving] = useState(false);
  const fileRef = useRef(null);
  const lastEditRef = useRef(0);

  const load = useCallback(async () => {
    try {
      const [g, r, mine] = await Promise.all([getGroup(groupId), listRoles(), listMyJoinRequests()]);
      setGroup(g.data);
      setRoles(r.data);
      setMyRequest(mine.data.find((x) => x.group_id === groupId && x.status === "pending") || null);
      if (Date.now() - lastEditRef.current > 4000) {
        setDetails({ description: g.data.description || "", extra_fields: (g.data.extra_fields || []).map((f) => ({ ...f })) });
      }
      setError("");
    } catch (err) {
      if (err.response?.status === 404) navigate("/admin/groups", { replace: true });
      setError(errorText(err, "গ্রুপ লোড করা যায়নি।"));
    }
  }, [groupId, navigate]);

  useEffect(() => { load(); }, [load]);
  useRealtimeRefresh(["groups", "group_members", "join_requests"], load);

  const canEdit = Boolean(group?.can_edit_details);
  const saveDetails = useCallback(async (current) => {
    const payload = {
      description: current.description,
      extra_fields: current.extra_fields.filter((f) => f.label.trim()).map((f) => ({ label: f.label.trim(), value: f.value || "" })),
    };
    const res = await updateGroupDetails(groupId, payload);
    setGroup(res.data);
    return current;
  }, [groupId]);

  const labelsValid = useMemo(() => {
    if (!details) return false;
    const labels = details.extra_fields.map((f) => f.label.trim().toLowerCase()).filter(Boolean);
    return new Set(labels).size === labels.length;
  }, [details]);

  const { isSaving, isSaved, saveError } = useAutosave(details, saveDetails, 900, Boolean(canEdit && details && labelsValid));

  function editDetails(updater) {
    lastEditRef.current = Date.now();
    setDetails((d) => updater(d));
  }

  async function uploadCropped(file, originalFile) {
    setImageBusy(true);
    try {
      await uploadGroupImage(groupId, file, originalFile);
      setCropFile(null);
      await load();
    } catch (err) {
      setError(errorText(err, "ছবি আপলোড করা যায়নি।"));
      setCropFile(null);
    } finally {
      setImageBusy(false);
    }
  }

  async function saveGroupName() {
    const name = nameDraft.trim();
    if (!name) {
      setError("গ্রুপের নাম দিন।");
      return;
    }
    setNameSaving(true);
    try {
      const response = await updateGroup(groupId, { name });
      setGroup((current) => current ? { ...current, name: response.data.name } : current);
      setNameEditing(false);
      setError("");
    } catch (err) {
      setError(errorText(err, "গ্রুপের নাম বদলানো যায়নি।"));
    } finally {
      setNameSaving(false);
    }
  }

  const roleChoices = useMemo(() => assignableRoles(roles, isSuperAdmin), [roles, isSuperAdmin]);
  const members = useMemo(() => {
    const q = memberQuery.trim().toLowerCase();
    const list = group?.members || [];
    return q ? list.filter((m) => `${m.name} ${m.username} ${m.designation} ${m.role_name}`.toLowerCase().includes(q)) : list;
  }, [group, memberQuery]);

  if (!group || !details) {
    return <div className="py-16 text-center text-sm text-[#667085]">{error || "লোড হচ্ছে…"}</div>;
  }

  const [from, to] = accentFor(group.name);
  const isMember = Boolean(group.my_role_key);
  const canJoin = !isMember && !isSuperAdmin && group.is_active;
  const canManageMembers = isSuperAdmin || group.can_manage;
  const canChangeImage = isSuperAdmin || group.can_manage;
  const adminPeople = group.admin_people || [];

  return (
    <div className="mx-auto max-w-5xl space-y-3 px-0.5 py-1 sm:px-2 sm:py-2">
      <ErrorLine>{error}</ErrorLine>

      <div className="grid grid-cols-1 items-start gap-3 lg:grid-cols-[minmax(0,1fr)_320px]">
      {/* One card: header (large photo) + details, no gap between them */}
      <Card className="p-4 sm:p-5 lg:col-start-1 lg:row-start-1">
        <div className="flex flex-col items-center gap-4 text-center sm:flex-row sm:items-center sm:text-left">
          <div className="relative w-fit flex-shrink-0">
            <button
              type="button"
              onClick={() => group.image_url && setViewImage(true)}
              className="block h-32 w-32 overflow-hidden rounded-3xl border border-[#E4E7EC] bg-white shadow-sm sm:h-40 sm:w-40"
              style={{ cursor: group.image_url ? "zoom-in" : "default" }}
              aria-label="ছবি বড় করে দেখুন"
            >
              {group.image_url ? (
                <img src={group.image_url} alt={group.name} className="h-full w-full object-cover" />
              ) : (
                <span className="flex h-full w-full items-center justify-center text-4xl font-black text-white" style={{ background: `linear-gradient(135deg, ${from}, ${to})` }}>
                  {initials(group.name)}
                </span>
              )}
            </button>
            {canChangeImage && (
              <>
                <input
                  ref={fileRef}
                  type="file"
                  accept="image/*"
                  className="hidden"
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    e.target.value = "";
                    if (!file) return;
                    if (!file.type.startsWith("image/")) return setError("শুধু ছবির ফাইল নির্বাচন করুন।");
                    setCropFile(file);
                  }}
                />
                <button
                  type="button"
                  onClick={() => fileRef.current?.click()}
                  disabled={imageBusy}
                  title="ছবি পরিবর্তন"
                  className="absolute -bottom-1.5 -right-1.5 flex h-9 w-9 items-center justify-center rounded-full border-2 border-white bg-[#2554C7] text-sm text-white shadow hover:bg-[#1D45A6] disabled:opacity-60"
                >
                  {imageBusy ? "…" : "📷"}
                </button>
              </>
            )}
          </div>
          <div className="min-w-0 flex-1">
            <div className="mt-1.5 flex flex-wrap items-center justify-center gap-1.5 sm:justify-start">
              <Badge tone={group.is_active ? "teal" : "gray"}>{group.is_active ? "সক্রিয়" : "নিষ্ক্রিয়"}</Badge>
              <Badge tone="blue">{group.member_count} সদস্য</Badge>
              {isMember && <Badge tone="amber">আপনার রোল: {group.members.find((m) => m.user_id === currentUser.id)?.role_name || group.my_role_key}</Badge>}
            </div>
            {group.description && <p className="mt-2 line-clamp-2 text-xs text-[#667085]">{group.description}</p>}
            <div className="mt-3 flex flex-wrap justify-center gap-2 sm:justify-start">
              {canJoin && (myRequest ? (
                <Btn variant="outline" onClick={async () => { await cancelJoinRequest(myRequest.id); load(); }}>অনুরোধ বাতিল</Btn>
              ) : (
                <Btn onClick={() => setJoinOpen(true)}>যোগদানের অনুরোধ</Btn>
              ))}
              {(isMember || canManageMembers) && (
                <Btn variant="outline" onClick={() => setMembersOpen(true)}>
                  <UsersIcon className="h-3.5 w-3.5" /> {canManageMembers ? "সদস্য ম্যানেজ" : "সদস্য"}
                </Btn>
              )}
              {isSuperAdmin && (
                <Btn
                  variant="outline"
                  onClick={async () => {
                    if (group.is_active && !confirmDeactivate(group)) return;
                    await updateGroup(group.id, { is_active: !group.is_active });
                    load();
                  }}
                >
                  {group.is_active ? "নিষ্ক্রিয় করুন" : "সক্রিয় করুন"}
                </Btn>
              )}
              {isSuperAdmin && <Btn variant="danger" onClick={() => setDeleteOpen(true)}>গ্রুপ মুছুন</Btn>}
            </div>
          </div>
        </div>

        {/* Details + custom fields */}
        <div className="mt-4 border-t border-[#EAECF0] pt-4">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-black text-[#101828]">গ্রুপের বিস্তারিত</h2>
            {canEdit && (
              <span className="text-[11px] font-semibold text-[#667085]">
                {saveError ? <span className="text-[#D92D20]">{saveError}</span> : isSaving ? "সংরক্ষণ হচ্ছে…" : isSaved ? "✓ স্বয়ংক্রিয়ভাবে সংরক্ষিত" : !labelsValid ? <span className="text-[#D92D20]">একই নামের ঘর দুইবার দেওয়া যাবে না</span> : "পরিবর্তন স্বয়ংক্রিয়ভাবে সংরক্ষণ হবে"}
              </span>
            )}
          </div>

          <dl className="divide-y divide-[#F2F4F7] text-sm">
            <div className="grid grid-cols-[120px_minmax(0,1fr)] items-center gap-3 py-2">
              <dt className="text-xs font-semibold text-[#667085]">নাম</dt>
              <dd className="flex min-w-0 flex-wrap items-center gap-2">
                {nameEditing ? (
                  <>
                    <input
                      autoFocus
                      className={`${INPUT} !w-auto min-w-[180px] flex-1 !py-1.5 text-sm`}
                      value={nameDraft}
                      maxLength={120}
                      onChange={(event) => setNameDraft(event.target.value)}
                      onKeyDown={(event) => {
                        if (event.key === "Enter") saveGroupName();
                        if (event.key === "Escape") setNameEditing(false);
                      }}
                      aria-label="গ্রুপের নাম"
                    />
                    <button type="button" disabled={nameSaving} onClick={saveGroupName} className="rounded-lg bg-[#2554C7] px-3 py-1.5 text-xs font-bold text-white disabled:opacity-50">
                      {nameSaving ? "সংরক্ষণ…" : "সংরক্ষণ"}
                    </button>
                    <button type="button" disabled={nameSaving} onClick={() => setNameEditing(false)} className="rounded-lg border border-[#D0D5DD] px-3 py-1.5 text-xs font-semibold text-[#344054]">
                      বাতিল
                    </button>
                  </>
                ) : (
                  <>
                    <span className="min-w-0 flex-1 break-words text-[#101828]">{group.name}</span>
                    {isSuperAdmin && (
                      <button type="button" onClick={() => { setNameDraft(group.name); setNameEditing(true); }} className="rounded-lg border border-[#D0D5DD] px-2.5 py-1 text-[11px] font-semibold text-[#344054] hover:border-[#2554C7] hover:text-[#2554C7]">
                        নাম সম্পাদনা
                      </button>
                    )}
                  </>
                )}
              </dd>
            </div>
            <div className="grid grid-cols-[120px_minmax(0,1fr)] gap-3 py-2">
              <dt className="text-xs font-semibold text-[#667085]">বিবরণ</dt>
              <dd>
                {canEdit ? (
                  <textarea
                    rows={2}
                    className={`${INPUT} !py-1.5 text-sm`}
                    value={details.description}
                    placeholder="গ্রুপ সম্পর্কে লিখুন…"
                    onChange={(e) => editDetails((d) => ({ ...d, description: e.target.value }))}
                  />
                ) : (
                  <span className="whitespace-pre-wrap text-[#101828]">{group.description || "—"}</span>
                )}
              </dd>
            </div>
            <Row label="তৈরি করেছেন" value={group.created_by_name || "—"} />
            <Row label="তৈরির তারিখ" value={formatDate(group.created_at)} />
            <Row label="সদস্য" value={`${group.member_count} জন`} />
            {(canEdit ? details.extra_fields : group.extra_fields).map((field, index) => (
              <div key={index} className="grid grid-cols-[120px_minmax(0,1fr)] items-start gap-3 py-2">
                {canEdit ? (
                  <>
                    <input
                      className={`${INPUT} !py-1.5 text-xs font-semibold`}
                      value={field.label}
                      placeholder="ঘরের নাম"
                      maxLength={60}
                      onChange={(e) => editDetails((d) => ({ ...d, extra_fields: d.extra_fields.map((f, i) => (i === index ? { ...f, label: e.target.value } : f)) }))}
                    />
                    <div className="flex items-start gap-1.5">
                      <input
                        className={`${INPUT} !py-1.5 text-sm`}
                        value={field.value}
                        placeholder="মান"
                        maxLength={2000}
                        onChange={(e) => editDetails((d) => ({ ...d, extra_fields: d.extra_fields.map((f, i) => (i === index ? { ...f, value: e.target.value } : f)) }))}
                      />
                      <button
                        type="button"
                        title="ঘর মুছুন"
                        onClick={() => editDetails((d) => ({ ...d, extra_fields: d.extra_fields.filter((_, i) => i !== index) }))}
                        className="mt-0.5 flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-lg text-[#D92D20] hover:bg-[#FEF3F2]"
                      >
                        ✕
                      </button>
                    </div>
                  </>
                ) : (
                  <>
                    <dt className="text-xs font-semibold text-[#667085]">{field.label}</dt>
                    <dd className="whitespace-pre-wrap break-words text-[#101828]">{field.value || "—"}</dd>
                  </>
                )}
              </div>
            ))}
          </dl>
          {canEdit && (
            <button
              type="button"
              onClick={() => editDetails((d) => ({ ...d, extra_fields: [...d.extra_fields, { label: "", value: "" }] }))}
              disabled={details.extra_fields.length >= 40}
              className="mt-3 rounded-lg border border-dashed border-[#84ADFF] px-3 py-1.5 text-xs font-bold text-[#2554C7] hover:bg-[#EEF4FF] disabled:opacity-50"
            >
              + নতুন তথ্যের ঘর যোগ করুন
            </button>
          )}
        </div>
      </Card>

        {/* Admins + members */}
        <div className="space-y-3 lg:col-start-2 lg:row-start-1">
          <Card className="p-4">
            <h2 className="mb-2 text-sm font-black text-[#101828]">গ্রুপ এডমিন</h2>
            {adminPeople.length === 0 ? (
              <p className="text-xs text-[#667085]">এখনো কোনো এডমিন নেই।</p>
            ) : (
              <ul className="space-y-2">
                {adminPeople.map((p) => (
                  <li key={p.id}>
                    <Link to={`/admin/users/${p.id}`} className="flex items-center gap-2.5 rounded-lg p-1 hover:bg-[#F9FAFB]">
                      <ProfileAvatar name={p.name} imageUrl={p.profile_image_url} className="h-8 w-8" fallbackClassName="bg-[#2554C7]" />
                      <span className="truncate text-sm font-bold text-[#101828]">{p.name}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card className="p-4">
            <div className="mb-2 flex items-center justify-between gap-2">
              <h2 className="text-sm font-black text-[#101828]">সদস্য ({group.member_count})</h2>
            </div>
            {!group.can_see_members ? (
              <p className="text-xs text-[#667085]">শুধু গ্রুপের সদস্যরা সদস্য তালিকা দেখতে পারেন।</p>
            ) : (
              <>
                {group.members.length > 6 && (
                  <input className={`${INPUT} mb-2 !py-1.5 text-xs`} placeholder="সদস্য খুঁজুন…" value={memberQuery} onChange={(e) => setMemberQuery(e.target.value)} />
                )}
                <ul className="max-h-[420px] space-y-1 overflow-y-auto">
                  {members.map((m) => (
                    <li key={m.user_id}>
                      <Link to={`/admin/users/${m.user_id}`} className="flex items-center gap-2.5 rounded-lg p-1 hover:bg-[#F9FAFB]">
                        <ProfileAvatar name={m.name} imageUrl={m.profile_image_url} className="h-8 w-8" fallbackClassName="bg-[#2554C7]" />
                        <span className="min-w-0 flex-1">
                          <span className="block truncate text-[13px] font-bold text-[#101828]">{m.name}</span>
                          <span className="block truncate text-[11px] text-[#667085]">{[m.role_name, m.designation].filter(Boolean).join(" · ")}</span>
                        </span>
                      </Link>
                    </li>
                  ))}
                  {members.length === 0 && <li className="text-xs text-[#667085]">কেউ নেই।</li>}
                </ul>
              </>
            )}
          </Card>
        </div>
      </div>

      {viewImage && <ImageLightbox src={group.image_original_url || group.image_url} alt={group.name} onClose={() => setViewImage(false)} />}
      {cropFile && (
        <ImageCropModal
          title="গ্রুপের ছবি ক্রপ করুন"
          file={cropFile}
          shape="rect"
          onClose={(message) => { setCropFile(null); if (message) setError(message); }}
          onDone={uploadCropped}
        />
      )}
      {membersOpen && (
        <MembersModal group={group} roles={roleChoices} isSuperAdmin={isSuperAdmin} onClose={() => setMembersOpen(false)} onChanged={load} />
      )}
      {deleteOpen && (
        <DeleteGroupModal group={group} onClose={() => setDeleteOpen(false)} onDeleted={() => navigate("/admin/groups", { replace: true })} />
      )}
      {joinOpen && (
        <JoinModal group={group} onClose={() => setJoinOpen(false)} onSent={() => { setJoinOpen(false); load(); }} />
      )}
    </div>
  );
}

function Row({ label, value }) {
  return (
    <div className="grid grid-cols-[120px_minmax(0,1fr)] gap-3 py-2">
      <dt className="text-xs font-semibold text-[#667085]">{label}</dt>
      <dd className="break-words text-[#101828]">{value}</dd>
    </div>
  );
}
