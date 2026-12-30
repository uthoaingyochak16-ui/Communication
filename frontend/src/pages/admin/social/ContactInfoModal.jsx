import { useEffect, useState } from "react";
import { getSocialContactInfo, refreshSocialProfile, saveSocialContactInfo } from "../../../api/social.js";
import ContactInput from "../../../components/ContactInput.jsx";
import { profileImageSrc } from "../../../components/ProfileAvatar.jsx";
import useDraft from "../../../hooks/useDraft.js";
import { formatDateTime } from "../../../utils/format.js";
import { Btn, ErrorLine, INPUT, errorText } from "../ui.jsx";
import { AutoTag, DraftNotice, ExtraFields, FieldGrid, PopCard, SectionTitle } from "./leadParts.jsx";
import { SourceBadge } from "./SocialBadges.jsx";
import GuestAiNotes from "./GuestAiNotes.jsx";
import { channelMeta, openMetaChat, PROFILE_FIELDS } from "./socialData.js";

const fromInfo = (data) => ({ name: data.name, phone: data.phone, email: data.email, details: data.details, profile: data.profile, extra: data.extra });

/** তথ্য: everything known about the guest. What Meta and the conversation gave us is filled in automatically;
 *  staff complete the personal details and may add their own fields. New leads start from this. */
export default function ContactInfoModal({ contact, onClose, onSaved }) {
  const [info, setInfo] = useState(null);
  // unsaved changes are kept as a draft until "তথ্য সংরক্ষণ"
  const [form, setForm, saved] = useDraft(`social-info:${contact.id}`, null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  // two pages in one card: the guest's own details, and what the AI agent keeps about them (it grows with every
  // conversation — on one page it pushed the personal details far down)
  const [tab, setTab] = useState("info");
  const meta = channelMeta(contact.channel);

  async function refresh() {
    setRefreshing(true);
    setError("");
    try {
      const { data } = await refreshSocialProfile(contact.id);
      setInfo(data);
      onSaved?.(data);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setRefreshing(false);
    }
  }

  useEffect(() => {
    getSocialContactInfo(contact.id)
      .then(({ data }) => {
        setInfo(data);
        setForm((current) => current || fromInfo(data));
      })
      .catch((err) => setError(errorText(err)));
  }, [contact.id, setForm]);

  async function save() {
    setSaving(true);
    setError("");
    try {
      const { data } = await saveSocialContactInfo(contact.id, form);
      saved.clear();
      onSaved?.(data);
      onClose();
    } catch (err) {
      setError(errorText(err));
      setSaving(false);
    }
  }

  const p = info?.platform;
  const facts = p ? [
    ["প্ল্যাটফর্ম", `${p.channel_label}${p.channel_name ? ` · ${p.channel_name}` : ""}`],
    ["প্ল্যাটফর্মের নাম", p.profile_name],
    ["ইউজারনেম", p.username],
    ["WhatsApp নম্বর", p.platform_id ? `+${p.platform_id}` : ""],
    ["প্রথম মেসেজ", p.first_message_at ? formatDateTime(p.first_message_at) : ""],
    ["সর্বশেষ মেসেজ", p.last_inbound_at ? formatDateTime(p.last_inbound_at) : ""],
    ["মোট মেসেজ", p.messages ? String(p.messages) : ""],
    // what the platform's profile API shared
    ["নামের প্রথম অংশ", p.info?.first_name], ["নামের শেষ অংশ", p.info?.last_name],
    ["লিঙ্গ", { male: "পুরুষ", female: "মহিলা" }[p.info?.gender] || p.info?.gender],
    ["ভাষা / অঞ্চল", p.info?.locale], ["টাইমজোন", p.info?.timezone !== undefined && p.info?.timezone !== null ? `GMT${p.info.timezone >= 0 ? "+" : ""}${p.info.timezone}` : ""],
    ["ফলোয়ার", p.info?.follower_count !== undefined ? String(p.info.follower_count) : ""],
    ["ভেরিফায়েড", p.info?.is_verified_user ? "হ্যাঁ" : ""],
    ["আমাদের ফলো করেন", p.info?.is_user_follow_business === undefined ? "" : p.info.is_user_follow_business ? "হ্যাঁ" : "না"],
  ].filter(([, v]) => v) : [];

  return (
    <PopCard
      title="অতিথির তথ্য"
      subtitle={contact.name || contact.profile_name || contact.phone}
      icon={meta.icon}
      iconClass={meta.color}
      onClose={onClose}
      busy={saving}
      footer={(
        <>
          <Btn variant="outline" onClick={onClose} disabled={saving}>বাতিল</Btn>
          <Btn onClick={save} disabled={saving || !form || !info}>
            <i className={`ti ${saving ? "ti-loader-2 animate-spin" : "ti-device-floppy"}`} aria-hidden="true" /> {saving ? "সংরক্ষণ হচ্ছে…" : "তথ্য সংরক্ষণ"}
          </Btn>
        </>
      )}
    >
      {/* a draft kept in this browser can exist before (or without) the server's answer: wait for both */}
      {!form || !info ? (
        <div className="space-y-2 text-sm text-[#667085]">
          <p>{error || "লোড হচ্ছে…"}</p>
          {error && <Btn variant="outline" onClick={() => { setError(""); getSocialContactInfo(contact.id).then(({ data }) => { setInfo(data); setForm((cur) => cur || fromInfo(data)); }).catch((err) => setError(errorText(err))); }}>
            <i className="ti ti-refresh" aria-hidden="true" /> আবার চেষ্টা করুন
          </Btn>}
        </div>
      ) : (
        <div className="space-y-5">
          {info.guest_id && (
            <div role="tablist" aria-label="অতিথির প্রোফাইল" className="flex gap-1 rounded-xl bg-[#F2F4F7] p-1">
              {[["info", "ti-id", "অতিথির তথ্য", 0], ["ai", "ti-robot", "AI নোট", (info.ai?.memory?.length || 0) + (info.ai?.note ? 1 : 0)]].map(([key, icon, label, count]) => (
                <button key={key} type="button" role="tab" aria-selected={tab === key} id={`guest-tab-${key}`} aria-controls={`guest-panel-${key}`}
                  onClick={() => setTab(key)}
                  className={`flex flex-1 items-center justify-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-bold transition-colors ${tab === key ? "bg-white text-[#2554C7] shadow-sm" : "text-[#667085] hover:text-[#344054]"}`}>
                  <i className={`ti ${icon}`} aria-hidden="true" />{label}
                  {count > 0 && <span className={`rounded-full px-1.5 text-[10px] ${tab === key ? "bg-[#EEF4FF]" : "bg-white"}`}>{count}</span>}
                </button>
              ))}
            </div>
          )}
          {tab === "ai" && info.guest_id ? (
            <div role="tabpanel" id="guest-panel-ai" aria-labelledby="guest-tab-ai">
              <GuestAiNotes guestId={info.guest_id} ai={info.ai} onChange={(ai) => setInfo((i) => ({ ...i, ai }))} />
            </div>
          ) : (
          <div role="tabpanel" id="guest-panel-info" aria-labelledby="guest-tab-info" className="space-y-5">
          <DraftNotice show={saved.restored} onDiscard={() => { saved.clear(); setForm(fromInfo(info)); }} />
          {info.duplicates?.length > 0 && (
            <p className="rounded-lg border border-[#FEDF89] bg-[#FFFAEB] px-3 py-2 text-xs text-[#B54708]">
              <i className="ti ti-copy mr-1" aria-hidden="true" />একই নম্বর / ইমেইলের আরেকটি অতিথি প্রোফাইল আছে — <b>অতিথি লিড → অতিথি প্রোফাইল</b> থেকে মার্জ করুন।
            </p>
          )}
          <section>
            <div className="flex items-start justify-between gap-2">
              <SectionTitle icon="ti-brand-meta" hint="Meta থেকে স্বয়ংক্রিয়ভাবে এসেছে — বদলানো যায় না">প্ল্যাটফর্মের তথ্য</SectionTitle>
              <div className="flex flex-shrink-0 items-center gap-1.5">
                {p.profile_url && (
                  <a href={p.profile_url} target="_blank" rel="noreferrer" onClick={(e) => p.channel === "messenger" && openMetaChat(e, contact.id, p.channel)}
                    className="inline-flex items-center gap-1 rounded-lg border border-[#D0D5DD] px-2 py-1 text-[11px] font-bold text-[#2554C7] hover:bg-[#F5F8FF]">
                    <i className="ti ti-external-link" aria-hidden="true" />প্ল্যাটফর্মে দেখুন
                  </a>
                )}
                {p.channel !== "whatsapp" && (
                  <button type="button" onClick={refresh} disabled={refreshing} title="Meta থেকে নাম, ছবি, লিঙ্গ ইত্যাদি আবার আনুন"
                    className="inline-flex items-center gap-1 rounded-lg border border-[#D0D5DD] px-2 py-1 text-[11px] font-bold text-[#344054] hover:bg-[#F9FAFB] disabled:opacity-50">
                    <i className={`ti ti-refresh ${refreshing ? "animate-spin" : ""}`} aria-hidden="true" />Meta থেকে আবার আনুন
                  </button>
                )}
              </div>
            </div>
            <div className="flex gap-3 rounded-xl border border-[#E4E7EC] bg-[#F9FAFB] p-3">
              {p.profile_pic ? (
                <a href={profileImageSrc(p.profile_pic)} target="_blank" rel="noopener noreferrer" title="ছবি বড় করে দেখুন"
                  className="flex-shrink-0 rounded-full focus:outline-none focus:ring-2 focus:ring-[#84ADFF]">
                  <img src={profileImageSrc(p.profile_pic)} alt="প্রোফাইলের ছবি" className="h-14 w-14 rounded-full object-cover" />
                </a>
              ) : (
                <span className="flex h-14 w-14 flex-shrink-0 items-center justify-center rounded-full bg-[#E4E7EC] text-lg font-black text-[#475467]">
                  {(form.name || p.profile_name || "?").replace(/^@/, "").charAt(0).toUpperCase()}
                </span>
              )}
              <dl className="grid min-w-0 flex-1 grid-cols-1 gap-x-4 gap-y-1 text-xs sm:grid-cols-2">
                {facts.map(([k, v]) => (
                  <div key={k} className="min-w-0">
                    <dt className="text-[10px] font-semibold text-[#98A2B3]">{k}</dt>
                    <dd className="truncate font-semibold text-[#344054]" title={v}>{v}</dd>
                  </div>
                ))}
                {p.source?.kind && <div className="sm:col-span-2"><dt className="text-[10px] font-semibold text-[#98A2B3]">যেখান থেকে এসেছেন</dt><dd className="mt-0.5"><SourceBadge source={p.source} full /></dd></div>}
              </dl>
            </div>
          </section>

          {info.other_platforms?.length > 0 && (
            <section>
              <SectionTitle icon="ti-link" hint="একই অতিথি অন্য প্ল্যাটফর্ম থেকেও কথা বলেছেন — সব তথ্য এক প্রোফাইলে">অন্য প্ল্যাটফর্ম</SectionTitle>
              <div className="flex flex-wrap gap-1.5">
                {info.other_platforms.map((p2) => {
                  const m2 = channelMeta(p2.channel);
                  return (
                    <span key={p2.contact_id} className="inline-flex items-center gap-1.5 rounded-full bg-[#F2F4F7] px-2.5 py-1 text-[11px] font-semibold text-[#344054]">
                      <i className={`ti ${m2.icon}`} aria-hidden="true" />{m2.label}{p2.channel_name ? ` · ${p2.channel_name}` : ""}{p2.profile_name ? ` · ${p2.profile_name}` : ""}
                    </span>
                  );
                })}
              </div>
            </section>
          )}

          <section>
            <SectionTitle icon="ti-message-dots" hint="কথোপকথন থেকে স্বয়ংক্রিয়ভাবে নেওয়া — দরকার হলে ঠিক করুন">মূল তথ্য</SectionTitle>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <label className="block text-xs font-bold text-[#344054]">নাম<AutoTag show={Boolean(info.name)} />
                <input className={`${INPUT} mt-1`} maxLength={80} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
              </label>
              <label className="block text-xs font-bold text-[#344054]">মোবাইল নম্বর<AutoTag show={Boolean(info.phone)} />
                <ContactInput kind="phone" className={`${INPUT} mt-1`} value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} placeholder="01XXXXXXXXX" />
              </label>
              <label className="block text-xs font-bold text-[#344054] sm:col-span-2">বিস্তারিত / সমস্যা<AutoTag show={Boolean(info.details)} />
                <textarea className={`${INPUT} mt-1 min-h-[4.5rem]`} maxLength={4000} value={form.details} onChange={(e) => setForm({ ...form, details: e.target.value })} />
              </label>
            </div>
            {info.workflow_answers?.length > 0 && (
              <div className="mt-2 flex flex-wrap gap-1.5">
                {(info.workflow_answers || []).map((a) => (
                  <span key={a.key} className="rounded-full bg-[#E6F7F5] px-2 py-0.5 text-[11px] font-semibold text-[#0B6E63]">{a.label}: {a.value}</span>
                ))}
              </div>
            )}
          </section>

          <section>
            <SectionTitle icon="ti-id" hint="নিজে লিখুন বা ঠিক করুন — নতুন লিডে এগুলো আপনা থেকেই বসে যাবে">ব্যক্তিগত তথ্য</SectionTitle>
            <FieldGrid fields={PROFILE_FIELDS} values={{ ...form.profile, email: form.email }}
              auto={PROFILE_FIELDS.map((f) => f.key).filter((k) => (k === "email" ? info.email : info.profile?.[k]))}
              onChange={(k, v) => setForm(k === "email" ? { ...form, email: v } : { ...form, profile: { ...form.profile, [k]: v } })} />
          </section>

          <section>
            <SectionTitle icon="ti-forms">অন্যান্য তথ্য</SectionTitle>
            <ExtraFields items={form.extra} onChange={(extra) => setForm({ ...form, extra })} />
          </section>
          </div>
          )}
          <ErrorLine>{error}</ErrorLine>
        </div>
      )}
    </PopCard>
  );
}
