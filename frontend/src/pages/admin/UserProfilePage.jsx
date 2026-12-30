import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useAdminPageTitle } from "../../components/AdminPageTitleContext.jsx";
import { useAutosave } from "../../hooks/useAutosave.js";
import ContactInput from "../../components/ContactInput.jsx";
import ImageCropModal from "../../components/ImageCropModal.jsx";
import ImageLightbox from "../../components/ImageLightbox.jsx";
import { profileImageSrc } from "../../components/ProfileAvatar.jsx";
import { getDirectoryUser, listUserFields, startConversation, updateDirectoryUser, uploadOwnProfileImage } from "../../api/guest.js";
import { CalendarIcon, EditIcon, MailIcon, MessageBubbleIcon, PhoneIcon, UserIcon, UserPlusIcon } from "../../components/Icons.jsx";
import { useRealtimeRefresh } from "../../realtime/RealtimeContext.jsx";
import { isValidEmail, isValidPhone } from "../../utils/contactValidation.js";
import usePermissions from "../../hooks/usePermissions.js";
import { Btn, Card, ErrorLine, INPUT, errorText } from "./ui.jsx";
import { AddToGroupModal, GroupPills, OnlineAvatar, ProfileMenu, useGroupAdminData } from "./profileParts.jsx";
import { formatDateTime } from "../../utils/format.js";
import AccountLog from "./AccountLog.jsx";

const GENDER_LABEL = { Male: "পুরুষ", Female: "নারী", Other: "অন্যান্য" };

function Row({ label, value }) {
  return (
    <div className="grid grid-cols-[110px_1fr] gap-3 py-2 text-sm sm:grid-cols-[140px_1fr]">
      <dt className="text-[#667085]">{label}</dt>
      <dd className="min-w-0 break-words font-medium text-[#0F2A43]">{value || <span className="text-[#98A2B3]">—</span>}</dd>
    </div>
  );
}

export default function UserProfilePage({ currentUser }) {
  const { userId } = useParams();
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const { can } = usePermissions(currentUser);
  const admin = useGroupAdminData(currentUser);
  const [user, setUser] = useState(null);
  useAdminPageTitle(user?.name || null);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState(params.get("edit") === "1");
  const [form, setForm] = useState(null);
  const [addOpen, setAddOpen] = useState(false);
  const [fields, setFields] = useState([]);
  const [avatarBusy, setAvatarBusy] = useState(false);
  const [cropFile, setCropFile] = useState(null);
  const [viewImage, setViewImage] = useState(false);
  const avatarInputRef = useRef(null);

  useEffect(() => {
    listUserFields().then((res) => setFields(res.data)).catch(() => {});
  }, []);

  const load = useCallback(async () => {
    try {
      setUser((await getDirectoryUser(userId)).data);
      setError("");
    } catch (err) {
      setError(errorText(err, "প্রোফাইল লোড করা যায়নি।"));
    }
  }, [userId]);

  useEffect(() => {
    load();
  }, [load]);
  useRealtimeRefresh(["users", "group_members", "groups"], load);

  const startEdit = useCallback(() => {
    if (!user) return;
    setForm({
      name: user.name || "",
      username: user.username || "",
      email: user.email || "",
      phone: user.phone || "",
      designation: user.designation || "",
      center: user.center || "",
      age: user.age ?? "",
      gender: user.gender || "",
      address: user.address || "",
      extra_data: { ...(user.extra_data || {}) },
    });
    setEditing(true);
  }, [user]);

  // opened from the card's menu with ?edit=1
  useEffect(() => {
    if (user && params.get("edit") === "1" && !form && user.can_edit) startEdit();
  }, [user, params, form, startEdit]);

  const formValid = Boolean(
    form &&
    form.name?.trim() &&
    // username: checked only when changed (old ones may be in another format)
    (form.username === (user?.username || "") || /^[\p{L}\p{M}\p{N}._-]{3,30}$/u.test(String(form.username || "").replace(/^@/, ""))) &&
    // an unchanged saved value is accepted as it is (older data in another format)
    (isValidEmail(form.email) || (form.email.trim() && form.email.trim() === (user?.email || ""))) &&
    (isValidPhone(form.phone) || (form.phone.trim() && form.phone.trim() === (user?.phone || ""))) &&
    fields.every((f) => !f.required || String(form.extra_data?.[f.key] ?? "").trim()),
  );

  const saveProfile = useCallback(async (current) => {
    const res = await updateDirectoryUser(userId, { ...current, age: current.age === "" ? null : Number(current.age) });
    setUser(res.data);
    setError("");
    if (userId === currentUser.id) window.dispatchEvent(new Event("qf:refresh-current-user"));
    return current;
  }, [userId, currentUser.id]);

  // Autosave while editing (only when the form is valid).
  const { isSaving: saving, isSaved: autoSaved, saveError: autoError, triggerSave } = useAutosave(
    form, saveProfile, 900, Boolean(editing && form && formValid),
  );

  async function save(event) {
    event.preventDefault();
    setError("");
    try {
      if (formValid) await triggerSave();
      else { setError("প্রয়োজনীয় সব ঘর সঠিকভাবে পূরণ করুন (মোবাইল ও ইমেইল সঠিক কিনা দেখুন)।"); return; }
      setEditing(false);
      setForm(null);
      setParams({}, { replace: true });
    } catch (err) {
      setError(errorText(err));
    }
  }

  function cancel() {
    setEditing(false);
    setForm(null);
    setParams({}, { replace: true });
  }

  async function openChat() {
    try {
      const res = await startConversation(userId);
      navigate(`/admin/chat?c=${res.data.id}`);
    } catch (err) {
      setError(errorText(err));
    }
  }

  async function handleAvatarChange(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    if (file.size > 15 * 1024 * 1024) {
      setError("প্রোফাইল ছবি সর্বোচ্চ 15 MB হতে পারবে।");
      return;
    }
    setCropFile(file);
  }

  async function saveCroppedAvatar(file, originalFile) {
    setAvatarBusy(true);
    setError("");
    try {
      await uploadOwnProfileImage(file, originalFile);
      // the upload returns the account (no groups / permissions) — reload the
      // full profile instead of replacing it, and refresh the signed-in user.
      await load();
      window.dispatchEvent(new Event("qf:refresh-current-user"));
      setCropFile(null);
    } catch (err) {
      setError(errorText(err, "প্রোফাইল ছবি আপডেট করা যায়নি।"));
    } finally {
      setAvatarBusy(false);
    }
  }

  const isMe = userId === currentUser.id;
  if (!user) {
    return (
      <div className="mx-auto max-w-xl px-3 py-6">
        {error ? <ErrorLine>{error}</ErrorLine> : <div className="py-12 text-center text-sm text-[#667085]">লোড হচ্ছে…</div>}
      </div>
    );
  }

  const field = (key) => ({ value: form?.[key] ?? "", onChange: (e) => setForm((f) => ({ ...f, [key]: e.target.value })) });

  return (
    <div className="mx-auto w-full max-w-xl px-1 py-3 sm:px-3">
      <Card className="rounded-3xl p-4 shadow-sm sm:p-6">
        <div className="mb-3 flex justify-end">
          <ProfileMenu user={user} currentUser={currentUser} admin={admin} onEdit={user.can_edit ? startEdit : undefined} onChanged={load} />
        </div>

        <div className="flex flex-col items-center gap-4 text-center sm:flex-row sm:text-left">
          <div className="relative flex-shrink-0">
            <button
              type="button"
              className="block rounded-full focus:outline-none focus-visible:ring-2 focus-visible:ring-[#2554C7]"
              onClick={() => user.profile_image_url && setViewImage(true)}
              aria-label="ছবি বড় করে দেখুন"
              title={user.profile_image_url ? "ছবি বড় করে দেখুন" : undefined}
              style={{ cursor: user.profile_image_url ? "zoom-in" : "default" }}
            >
              <OnlineAvatar user={user} size="h-28 w-28 sm:h-32 sm:w-32 lg:h-36 lg:w-36" dot="h-5 w-5 sm:h-6 sm:w-6" />
            </button>
            {isMe && (
              <>
                <button
                  type="button"
                  onClick={() => avatarInputRef.current?.click()}
                  disabled={avatarBusy}
                  aria-label="প্রোফাইল ছবি পরিবর্তন করুন"
                  className="absolute bottom-0 right-0 flex h-8 w-8 items-center justify-center rounded-full border-2 border-white bg-[#2554C7] text-white shadow-sm hover:bg-[#1D45A6] disabled:opacity-60"
                >
                  <i className={`ti ${avatarBusy ? "ti-loader-2 animate-spin" : "ti-camera"} text-base`} aria-hidden="true" />
                </button>
                <input
                  ref={avatarInputRef}
                  type="file"
                  accept="image/jpeg,image/png,image/webp,image/gif"
                  className="hidden"
                  onChange={handleAvatarChange}
                />
              </>
            )}
          </div>
          <div className="w-full min-w-0 sm:w-auto sm:flex-1">
            {user.designation && <p className="text-sm text-[#667085]">{user.designation}</p>}
            <GroupPills user={user} className="mt-2 justify-center sm:justify-start" />
          </div>
        </div>

        {(user.email || user.phone) && (
          // email above, mobile below (one under the other)
          <div className="mt-5 grid grid-cols-1 gap-3 rounded-2xl border border-[#D3F1EC] bg-[#F1FBF9] p-3">
            {user.email && (
              <div className="flex min-w-0 items-center gap-3">
                <span className="flex h-11 w-11 flex-shrink-0 items-center justify-center rounded-full bg-white text-[#0B6E63] ring-1 ring-[#D3F1EC]"><MailIcon className="h-5 w-5" /></span>
                <div className="min-w-0"><div className="text-[11px] text-[#667085]">ইমেইল</div><div className="truncate text-sm font-semibold text-[#0F2A43]">{user.email}</div></div>
              </div>
            )}
            {user.phone && (
              <div className="flex min-w-0 items-center gap-3">
                <span className="flex h-11 w-11 flex-shrink-0 items-center justify-center rounded-full bg-white text-[#0B6E63] ring-1 ring-[#D3F1EC]"><PhoneIcon className="h-5 w-5" /></span>
                <div className="min-w-0"><div className="text-[11px] text-[#667085]">মোবাইল</div><div className="truncate text-sm font-semibold text-[#0F2A43]">{user.phone}</div></div>
              </div>
            )}
          </div>
        )}

        <section className="mt-6" aria-label="ব্যক্তিগত তথ্য">
          <div className="mb-1 flex items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-base font-black text-[#0F2A43]">
              <UserIcon className="h-5 w-5 text-[#0E9384]" /> ব্যক্তিগত তথ্য
            </h2>
            {user.can_edit && !editing && (
              <Btn variant="outline" onClick={startEdit}><EditIcon className="h-3.5 w-3.5" /> সম্পাদনা</Btn>
            )}
          </div>

          {editing && form ? (
            <form onSubmit={save} className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
              <label className="flex flex-col gap-1 text-xs font-bold text-[#344054]">পুরো নাম
                <input required className={INPUT} {...field("name")} />
              </label>
              <label className="flex flex-col gap-1 text-xs font-bold text-[#344054]">ইউজারনেম
                <span className="flex items-center rounded-lg border border-[#D0D5DD] bg-white focus-within:border-[#2554C7]">
                  <span className="pl-3 text-sm text-[#98A2B3]">@</span>
                  <input className="min-w-0 flex-1 rounded-lg bg-transparent px-1 py-2 text-sm outline-none" autoComplete="username"
                    value={form.username ?? ""} onChange={(e) => setForm((f) => ({ ...f, username: e.target.value.replace(/\s+/g, "").toLowerCase() }))} />
                </span>
                <span className="text-[10.5px] font-normal text-[#98A2B3]">লগইনেও এটি ব্যবহার করা যায় — ৩–৩০ অক্ষর: অক্ষর, সংখ্যা, . _ - (ফাঁকা জায়গা নয়)</span>
              </label>
              <label className="flex flex-col gap-1 text-xs font-bold text-[#344054]">ইমেইল
                <ContactInput kind="email" required className={INPUT} {...field("email")} original={user.email || ""} />
              </label>
              <label className="flex flex-col gap-1 text-xs font-bold text-[#344054]">মোবাইল
                <ContactInput kind="phone" required className={INPUT} {...field("phone")} original={user.phone || ""} />
              </label>
              <label className="flex flex-col gap-1 text-xs font-bold text-[#344054]">বয়স
                <input type="number" min="1" max="129" className={INPUT} {...field("age")} />
              </label>
              <label className="flex flex-col gap-1 text-xs font-bold text-[#344054]">লিঙ্গ
                <select className={INPUT} {...field("gender")}>
                  <option value="">—</option>
                  <option value="Male">পুরুষ</option>
                  <option value="Female">নারী</option>
                  <option value="Other">অন্যান্য</option>
                </select>
              </label>
              <label className="flex flex-col gap-1 text-xs font-bold text-[#344054] sm:col-span-2">ঠিকানা
                <input className={INPUT} {...field("address")} />
              </label>
              <label className="flex flex-col gap-1 text-xs font-bold text-[#344054]">পদবি
                <input className={INPUT} {...field("designation")} />
              </label>
              <label className="flex flex-col gap-1 text-xs font-bold text-[#344054]">সেন্টার
                <input className={INPUT} {...field("center")} />
              </label>
              {fields.map((f) => (
                <label key={f.key} className="flex flex-col gap-1 text-xs font-bold text-[#344054]">
                  {f.label}{f.required && <span className="text-[#D92D20]"> *</span>}
                  {f.type === "textarea" ? (
                    <textarea
                      rows={2}
                      required={f.required}
                      className={INPUT}
                      value={form.extra_data?.[f.key] ?? ""}
                      onChange={(e) => setForm((cur) => ({ ...cur, extra_data: { ...cur.extra_data, [f.key]: e.target.value } }))}
                    />
                  ) : f.type === "select" ? (
                    <select
                      required={f.required}
                      className={INPUT}
                      value={form.extra_data?.[f.key] ?? ""}
                      onChange={(e) => setForm((cur) => ({ ...cur, extra_data: { ...cur.extra_data, [f.key]: e.target.value } }))}
                    >
                      <option value="">—</option>
                      {(f.options || []).map((o) => <option key={o} value={o}>{o}</option>)}
                    </select>
                  ) : (
                    <input
                      type={f.type === "date" ? "date" : "text"}
                      required={f.required}
                      className={INPUT}
                      value={form.extra_data?.[f.key] ?? ""}
                      onChange={(e) => setForm((cur) => ({ ...cur, extra_data: { ...cur.extra_data, [f.key]: e.target.value } }))}
                    />
                  )}
                </label>
              ))}
              <div className="sm:col-span-2"><ErrorLine>{error || autoError || ""}</ErrorLine></div>
              <div className="flex justify-end gap-2 sm:col-span-2">
                <span className="mr-auto self-center text-[11px] font-semibold text-[#667085]">
                  {saving ? "সংরক্ষণ হচ্ছে…" : autoSaved ? "✓ স্বয়ংক্রিয়ভাবে সংরক্ষিত" : formValid ? "পরিবর্তন স্বয়ংক্রিয়ভাবে সংরক্ষণ হবে" : "প্রয়োজনীয় ঘর পূরণ করুন"}
                </span>
                <Btn variant="outline" onClick={cancel}>বন্ধ করুন</Btn>
                <button type="submit" disabled={saving} className="rounded-lg bg-[#0E9384] px-4 py-2 text-xs font-bold text-white hover:bg-[#107569] disabled:opacity-50">
                  সম্পন্ন
                </button>
              </div>
            </form>
          ) : (
            <dl className="divide-y divide-[#F2F4F7]">
              <Row label="পুরো নাম" value={user.name} />
              <Row label="ইউজারনেম" value={user.username ? `@${user.username}` : ""} />
              {user.can_see_private ? (
                <>
                  <Row label="বয়স" value={user.age} />
                  <Row label="লিঙ্গ" value={GENDER_LABEL[user.gender] || user.gender} />
                  <Row label="ঠিকানা" value={user.address} />
                </>
              ) : (
                <div className="py-2 text-xs text-[#98A2B3]">বয়স, লিঙ্গ ও ঠিকানা শুধু নিজে, গ্রুপ এডমিন বা সুপার এডমিন দেখতে পারেন।</div>
              )}
              <Row label="পদবি" value={user.designation} />
              <Row label="সেন্টার" value={user.center} />
              {fields.map((f) => (
                <Row key={f.key} label={f.label} value={user.extra_data?.[f.key]} />
              ))}
            </dl>
          )}
          {!editing && <ErrorLine>{error}</ErrorLine>}
        </section>

        <div className="mt-5 flex items-center gap-3 rounded-2xl border border-[#D3F1EC] bg-[#F1FBF9] p-3">
          <span className="flex h-11 w-11 flex-shrink-0 items-center justify-center rounded-full bg-white text-[#0B6E63] ring-1 ring-[#D3F1EC]"><CalendarIcon className="h-5 w-5" /></span>
          <div>
            <div className="text-[11px] text-[#667085]">যোগদান</div>
            <div className="text-sm font-semibold text-[#0F2A43]">
              {user.joined_at ? formatDateTime(user.joined_at) : "—"}
            </div>
          </div>
        </div>

        {currentUser.is_super_admin && <AccountLog userId={user.id} />}

        {!isMe && (
          <div className="mt-5 flex flex-col gap-2 border-t border-[#EAECF0] pt-5 sm:flex-row sm:justify-center">
            {can("chat.use") && (
              <button type="button" onClick={openChat} className="flex flex-1 items-center justify-center gap-2 rounded-xl border border-[#D0D5DD] bg-white px-4 py-3 text-sm font-bold text-[#344054] hover:bg-[#F9FAFB] sm:min-w-[160px] sm:flex-none">
                <MessageBubbleIcon className="h-4 w-4" /> চ্যাট
              </button>
            )}
            {(admin.managed || []).some((g) => !(user.groups || []).some((ug) => ug.group_id === g.id)) && !user.is_super_admin && (
              <button type="button" onClick={() => setAddOpen(true)} className="flex flex-1 items-center justify-center gap-2 rounded-xl bg-[#0E9384] px-4 py-3 text-sm font-bold text-white hover:bg-[#107569] sm:min-w-[200px] sm:flex-none">
                <UserPlusIcon className="h-4 w-4" /> গ্রুপে যোগ করুন
              </button>
            )}
          </div>
        )}
      </Card>

      {addOpen && (
        <AddToGroupModal
          user={user}
          managed={admin.managed}
          roles={admin.assignable}
          onClose={() => setAddOpen(false)}
          onDone={() => {
            setAddOpen(false);
            admin.reload();
            load();
          }}
        />
      )}
      {viewImage && <ImageLightbox src={profileImageSrc(user.profile_image_original_url || user.profile_image_url)} alt={user.name} onClose={() => setViewImage(false)} />}
      {cropFile && <ImageCropModal title="প্রোফাইল ছবি ক্রপ করুন" file={cropFile} onClose={(message) => { setCropFile(null); if (message) setError(message); }} onDone={saveCroppedAvatar} />}
    </div>
  );
}
