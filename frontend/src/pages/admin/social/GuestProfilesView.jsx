import { useCallback, useEffect, useRef, useState } from "react";
import { getSocialGuest, listSocialGuests, mergeSocialGuests, setSocialGuestGlobal, setSocialGuestLabels, updateSocialGuest } from "../../../api/social.js";
import ContactInput from "../../../components/ContactInput.jsx";
import { profileImageSrc } from "../../../components/ProfileAvatar.jsx";
import useDraft from "../../../hooks/useDraft.js";
import { formatDate, formatDateTime } from "../../../utils/format.js";
import { Btn, Empty, ErrorLine, INPUT, errorText } from "../ui.jsx";
import { IconBtn, MiniSelect, SearchBox } from "./compactControls.jsx";
import ConfirmCard from "../../../components/ConfirmCard.jsx";
import { DraftNotice, ExtraFields, FieldGrid, PopCard, SectionTitle } from "./leadParts.jsx";
import { SourceBadge } from "./SocialBadges.jsx";
import GuestAiNotes from "./GuestAiNotes.jsx";
import { ContactLabelPicker, LabelChip } from "./ContactLabels.jsx";
import { useSocialLabels } from "./labelData.js";
import { CHANNELS, EDGE, PROFILE_FIELDS, channelMeta, openMetaChat, timeLabel } from "./socialData.js";

const CHANNEL_OPTIONS = [{ value: "", label: "সব প্ল্যাটফর্ম" }, ...CHANNELS.map((c) => ({ value: c.key, label: c.label }))];

function Initial({ name, pic, size = "h-8 w-8" }) {
  return pic ? (
    <img src={profileImageSrc(pic)} alt="" className={`${size} flex-shrink-0 rounded-full object-cover`} />
  ) : (
    <span className={`${size} flex flex-shrink-0 items-center justify-center rounded-full bg-[#E4E7EC] text-xs font-black text-[#475467]`}>
      {(name || "?").replace(/^@/, "").charAt(0).toUpperCase()}
    </span>
  );
}

function PlatformIcons({ platforms }) {
  return (
    <span className="inline-flex items-center gap-1">
      {platforms.map((p) => {
        const meta = channelMeta(p.channel);
        return (
          <span key={p.contact_id} title={`${meta.label}${p.channel_name ? ` · ${p.channel_name}` : ""}${p.profile_name ? ` · ${p.profile_name}` : ""}`}
            className={`inline-flex h-5 w-5 items-center justify-center rounded-full text-white ${meta.color}`}>
            <i className={`ti ${meta.icon} text-[11px]`} aria-hidden="true" />
          </span>
        );
      })}
    </span>
  );
}

/** অতিথি প্রোফাইল: one profile per person, whichever platforms they write from (identified by mobile number and
 *  e-mail). Profiles that share a number / e-mail are flagged and can be merged. */
export default function GuestProfilesView({ onOpenChat, can }) {
  const [rows, setRows] = useState([]);
  const [q, setQ] = useState("");
  const [channel, setChannel] = useState("");
  const [labelId, setLabelId] = useState(""); // only the profiles with this label (on any of their conversations)
  const { labels } = useSocialLabels();
  const seq = useRef(0); // an older answer that arrives late never replaces a newer one
  const [onlyDupes, setOnlyDupes] = useState(false);
  const [openId, setOpenId] = useState(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const mine = ++seq.current;
      const { data } = await listSocialGuests({ q: q || undefined, channel: channel || undefined, duplicates: onlyDupes || undefined,
        label_id: labelId || undefined });
      if (mine !== seq.current) return;
      setRows(data);
      setError("");
    } catch (err) {
      setError(errorText(err));
    }
  }, [q, channel, onlyDupes, labelId]);

  useEffect(() => {
    const timer = setTimeout(load, 250);
    return () => clearTimeout(timer);
  }, [load]);
  useEffect(() => {
    window.addEventListener("qf:social", load);
    window.addEventListener("qf:social-labels", load); // a label renamed / deleted / put on a chat
    return () => { window.removeEventListener("qf:social", load); window.removeEventListener("qf:social-labels", load); };
  }, [load]);

  const dupeCount = rows.filter((r) => r.duplicates?.length).length;

  return (
    <div className="flex h-full min-h-0 flex-col gap-2">
      <div className="flex flex-wrap items-center gap-1.5">
        <SearchBox value={q} onChange={setQ} placeholder="নাম / নম্বর / ইমেইল…" className="min-w-0 flex-1 sm:w-56 sm:flex-none" />
        <MiniSelect label="প্ল্যাটফর্ম" icon="ti-messages" value={channel} onChange={setChannel} options={CHANNEL_OPTIONS} />
        {labels.length > 0 && (
          <MiniSelect label="লেবেল" icon="ti-tag" value={labelId} onChange={setLabelId}
            options={[{ value: "", label: "সব লেবেল" }, ...labels.map((l) => ({ value: String(l.id), label: `${l.name} (${l.used})` }))]} />
        )}
        <button type="button" onClick={() => setOnlyDupes((v) => !v)}
          className={`inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-xs font-bold transition ${onlyDupes ? "border-[#F79009] bg-[#FFFAEB] text-[#B54708]" : "border-[#D0D5DD] bg-white text-[#344054] hover:bg-[#F9FAFB]"}`}>
          <i className="ti ti-copy text-sm" aria-hidden="true" /> শুধু ডুপ্লিকেট
        </button>
        <span className="inline-flex h-8 items-center rounded-lg bg-[#F2F4F7] px-2 text-xs font-bold text-[#475467] sm:ml-auto sm:px-2.5">{rows.length}টি</span>
      </div>
      {dupeCount > 0 && !onlyDupes && (
        <p className="rounded-lg bg-[#FFFAEB] px-3 py-1.5 text-xs text-[#B54708]">
          <i className="ti ti-copy mr-1" aria-hidden="true" />{dupeCount}টি প্রোফাইলের নম্বর / ইমেইল অন্য প্রোফাইলের সঙ্গে মিলে গেছে — খুলে "মার্জ" করুন।
        </p>
      )}
      <ErrorLine>{error}</ErrorLine>

      {rows.length === 0 ? (
        <Empty flat>{q || channel || onlyDupes || labelId ? "এই ফিল্টারে কোনো প্রোফাইল নেই।" : "এখনো কোনো অতিথি প্রোফাইল নেই।"}</Empty>
      ) : (
        <ul className={`min-h-0 flex-1 divide-y divide-[#F2F4F7] overflow-y-auto border-t border-[#E4E7EC] ${EDGE}`}>
          {rows.map((g) => (
            <li key={g.id}>
              <button type="button" onClick={() => setOpenId(g.id)} className="flex w-full items-center gap-2.5 px-3 py-2 text-left transition hover:bg-[#F9FAFB]">
                <Initial name={g.name} pic={g.profile_pic} />
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-1.5">
                    <span className="truncate text-sm font-bold text-[#101828]">{g.name || "নাম নেই"}</span>
                    {g.duplicates?.length > 0 && <span className="flex-shrink-0 rounded-full bg-[#FFFAEB] px-1.5 text-[10px] font-bold text-[#B54708]">ডুপ্লিকেট</span>}
                  </div>
                  <div className="truncate text-[11px] text-[#667085]">
                    <span className="font-mono">{g.phone || "নম্বর নেই"}</span>{g.email ? ` · ${g.email}` : ""}
                  </div>
                  {g.labels?.length > 0 && (
                    <div className="mt-0.5 flex flex-wrap gap-1">{g.labels.map((l) => <LabelChip key={l.id} label={l} small />)}</div>
                  )}
                </div>
                <PlatformIcons platforms={g.platforms} />
                <div className="hidden w-28 flex-shrink-0 text-right text-[11px] text-[#667085] sm:block">
                  <div>{g.messages} মেসেজ · {g.leads} লিড</div>
                  <div className="text-[10px] text-[#98A2B3]">{timeLabel(g.last_message_at)}</div>
                </div>
                <i className="ti ti-chevron-right text-sm text-[#98A2B3]" aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      )}

      {openId && (
        <GuestDetail id={openId} names={Object.fromEntries(rows.map((r) => [r.id, r]))}
          onClose={() => setOpenId(null)} onChanged={load} onOpenChat={onOpenChat} onSwitch={setOpenId}
          labels={labels} canManage={Boolean(can?.("social.manage"))} />
      )}
    </div>
  );
}

const fromGuest = (g) => ({ name: g.name, phone: g.phone, email: g.email, details: g.details, profile: g.profile, extra: g.extra });

function GuestDetail({ id, names, onClose, onChanged, onOpenChat, onSwitch, labels = [], canManage = false }) {
  const [guest, setGuest] = useState(null);
  const [form, setForm, saved] = useDraft(`social-guest:${id}`, null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [tab, setTab] = useState("messages");
  const [mobileTab, setMobileTab] = useState("info"); // phone: তথ্য | চ্যাট | লিড, one at a time
  const [platform, setPlatform] = useState(null); // contact id of the platform whose messages are shown; "" = all

  const load = useCallback(async () => {
    try {
      const { data } = await getSocialGuest(id);
      setGuest(data);
      setForm((current) => current || fromGuest(data));
    } catch (err) {
      setError(errorText(err));
    }
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, [load]);
  // a message edited / deleted / sent in the inbox shows here at once (the same realtime signal the inbox uses)
  useEffect(() => {
    let timer = null;
    const onChange = () => { clearTimeout(timer); timer = setTimeout(load, 400); };
    window.addEventListener("qf:social", onChange);
    window.addEventListener("focus", onChange);
    return () => { clearTimeout(timer); window.removeEventListener("qf:social", onChange); window.removeEventListener("focus", onChange); };
  }, [load]);

  async function save() {
    setBusy(true);
    setError("");
    try {
      const { data } = await updateSocialGuest(id, form);
      saved.clear();
      setGuest(data);
      setForm(fromGuest(data));
      setNotice("প্রোফাইল সংরক্ষিত হয়েছে।");
      onChanged();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  const [merging, setMerging] = useState(null); // the profile the "merge?" card is about (it goes away)
  async function merge(sourceId) {
    setMerging(null);
    setBusy(true);
    setError("");
    try {
      const { data } = await mergeSocialGuests(id, sourceId);
      setGuest(data);
      saved.clear();
      setForm(fromGuest(data));
      setNotice("প্রোফাইল দুটি এক হয়েছে।");
      onChanged();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  // another group's admin: the profile read only — no edit, no chats / leads / AI notes (user's rule)
  const viewOnly = guest?.access === "view";
  async function toggleGlobal() {
    const next = !guest.is_global;
    if (!window.confirm(next ? "এই অতিথিকে সব গ্রুপের জন্য (Global) করবেন? সব গ্রুপের স্টাফ দেখতে ও কাজ করতে পারবেন।"
      : "Global বন্ধ করবেন? তখন শুধু যাকে দেওয়া আছে তিনি ও তাঁর গ্রুপের এডমিন কাজ করতে পারবেন।")) return;
    setBusy(true);
    setError("");
    try {
      await setSocialGuestGlobal(id, next);
      setGuest((g) => ({ ...g, is_global: next }));
      onChanged();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  const footer = (
    <>
      {notice && <span className="mr-auto text-xs font-semibold text-[#0B6E63]"><i className="ti ti-circle-check mr-1" aria-hidden="true" />{notice}</span>}
      {guest?.can_set_global && (
        <Btn variant="outline" onClick={toggleGlobal} disabled={busy} className={notice ? "" : "mr-auto"}>
          <i className="ti ti-world" aria-hidden="true" /> {guest.is_global ? "Global বন্ধ করুন" : "Global করুন"}
        </Btn>
      )}
      <Btn variant="outline" onClick={onClose} disabled={busy}>বন্ধ করুন</Btn>
      {!viewOnly && <Btn onClick={save} disabled={busy || !form}><i className="ti ti-device-floppy" aria-hidden="true" /> প্রোফাইল সংরক্ষণ</Btn>}
    </>
  );

  return (
    <PopCard title={guest?.name || "অতিথি প্রোফাইল"} subtitle={guest ? [guest.phone, guest.email].filter(Boolean).join(" · ") : ""}
      icon="ti-id-badge-2" onClose={onClose} busy={busy || !!merging} footer={footer} width="max-w-5xl">
      {merging && (
        <ConfirmCard title="দুই প্রোফাইল এক করবেন?" subtitle={names[merging]?.name || `#${merging}`} icon="ti-arrows-join" confirmLabel="হ্যাঁ, এক করুন"
          onClose={() => setMerging(null)} onConfirm={() => merge(merging)}>
          <p><b>{names[merging]?.name || `#${merging}`}</b>-এর সব কথোপকথন, মেসেজ ও লিড এই প্রোফাইলে চলে আসবে, খালি তথ্য পূরণ হবে।</p>
          <p className="font-semibold text-[#B42318]">ওই প্রোফাইলটি আর থাকবে না।</p>
        </ConfirmCard>
      )}
      {!guest || !form ? <p className="text-sm text-[#667085]">{error || "লোড হচ্ছে…"}</p> : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)] lg:gap-5">
          {/* phone: the profile and the chat history on separate tabs */}
          <div className="sticky -top-4 z-10 -mx-1 flex rounded-lg bg-[#F2F4F7] p-0.5 lg:hidden">
            {[["info", "ti-id", "তথ্য"], ["messages", "ti-messages", `চ্যাট (${guest.timeline.length})`], ["leads", "ti-list-details", `লিড (${guest.lead_list.length})`]].map(([key, icon, label]) => (
              <button key={key} type="button"
                onClick={() => { setMobileTab(key); if (key !== "info") setTab(key); }}
                className={`flex flex-1 items-center justify-center gap-1 rounded-md py-1.5 text-xs font-bold ${mobileTab === key ? "bg-white text-[#2554C7] shadow-sm" : "text-[#667085]"}`}>
                <i className={`ti ${icon}`} aria-hidden="true" />{label}
              </button>
            ))}
          </div>
          {/* left: the profile (read only for another group's admin: the whole form is disabled) */}
          <fieldset disabled={viewOnly} className={`min-w-0 space-y-4 ${mobileTab === "info" ? "" : "hidden"} lg:block`}>
            <div className="flex flex-wrap gap-1.5">
              {guest.is_global && <span className="rounded-full bg-sky-100 px-2 py-0.5 text-[11px] font-bold text-sky-800" title="সব গ্রুপের স্টাফ এই অতিথির সাথে কাজ করতে পারেন">সব গ্রুপ (Global)</span>}
              {viewOnly && <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-bold text-amber-800" title="অন্য গ্রুপের অতিথি — সম্পাদনা, চ্যাট ও লিড শুধু যাকে দেওয়া আছে তিনি ও তাঁর গ্রুপের এডমিন দেখেন">শুধু দেখার জন্য</span>}
            </div>
            {/* labels: the same as in the inbox chat — set here, they go on every conversation of this guest */}
            <div className="flex flex-wrap items-center gap-1.5" aria-label="লেবেল">
              {(guest.labels || []).map((l) => <LabelChip key={l.id} label={l} />)}
              {!viewOnly && (
                <ContactLabelPicker contact={guest} labels={labels} canManage={canManage} title="এই অতিথির সব কথোপকথনে লেবেল দিন"
                  saveLabels={async (ids) => {
                    const { data } = await setSocialGuestLabels(guest.id, ids);
                    setGuest((g) => ({ ...g, labels: data.labels }));
                  }}
                  onChanged={onChanged} />
              )}
              {viewOnly && !(guest.labels || []).length && <span className="text-[11px] text-[#98A2B3]">কোনো লেবেল নেই</span>}
            </div>
            <DraftNotice show={saved.restored} onDiscard={() => { saved.clear(); setForm(fromGuest(guest)); }} />
            {guest.duplicates?.length > 0 && (
              <div className="space-y-1.5 rounded-xl border border-[#FEDF89] bg-[#FFFAEB] p-3 text-xs text-[#B54708]">
                <p className="font-bold"><i className="ti ti-copy mr-1" aria-hidden="true" />একই নম্বর / ইমেইলের আরও প্রোফাইল</p>
                {guest.duplicates.map((dupId) => (
                  <div key={dupId} className="flex items-center justify-between gap-2 rounded-lg bg-white px-2.5 py-1.5">
                    <button type="button" onClick={() => onSwitch(dupId)} className="min-w-0 truncate text-left font-semibold text-[#344054] hover:underline">
                      {names[dupId]?.name || `প্রোফাইল #${dupId}`}{names[dupId]?.platforms ? ` · ${names[dupId].platforms.map((p) => channelMeta(p.channel).label).join(", ")}` : ""}
                    </button>
                    <Btn variant="teal" onClick={() => setMerging(dupId)} disabled={busy} className="!px-2.5 !py-1"><i className="ti ti-git-merge" aria-hidden="true" /> এখানে মার্জ</Btn>
                  </div>
                ))}
              </div>
            )}

            <section>
              <SectionTitle icon="ti-user">মূল তথ্য</SectionTitle>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <label className="block text-xs font-bold text-[#344054]">নাম
                  <input className={`${INPUT} mt-1`} maxLength={120} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
                </label>
                <label className="block text-xs font-bold text-[#344054]">মোবাইল নম্বর
                  <ContactInput kind="phone" className={`${INPUT} mt-1`} value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} placeholder="01XXXXXXXXX" />
                </label>
                <label className="block text-xs font-bold text-[#344054] sm:col-span-2">বিস্তারিত / সমস্যা
                  <textarea className={`${INPUT} mt-1 min-h-[4rem]`} maxLength={4000} value={form.details} onChange={(e) => setForm({ ...form, details: e.target.value })} />
                </label>
              </div>
            </section>
            <section>
              <SectionTitle icon="ti-id">ব্যক্তিগত তথ্য</SectionTitle>
              <FieldGrid fields={PROFILE_FIELDS} values={{ ...form.profile, email: form.email }}
                onChange={(k, v) => setForm(k === "email" ? { ...form, email: v } : { ...form, profile: { ...form.profile, [k]: v } })} />
            </section>
            {!viewOnly && <GuestAiNotes guestId={guest.id} ai={guest.ai} onChange={(_ai, data) => setGuest(data)} />}
            <section>
              <SectionTitle icon="ti-forms">অন্যান্য তথ্য</SectionTitle>
              <ExtraFields items={form.extra} onChange={(extra) => setForm({ ...form, extra })} />
            </section>
            <p className="text-[10px] text-[#98A2B3]">প্রোফাইল তৈরি: {formatDateTime(guest.created_at)}{guest.updated_at ? ` · সর্বশেষ পরিবর্তন: ${formatDateTime(guest.updated_at)}` : ""}</p>
            <ErrorLine>{error}</ErrorLine>
          </fieldset>

          {/* right: platforms, all messages, leads */}
          <div className={`min-w-0 space-y-3 ${mobileTab === "info" ? "hidden" : ""} lg:block`}>
            <section>
              <SectionTitle icon="ti-link">প্ল্যাটফর্ম ({guest.platforms.length})</SectionTitle>
              <ul className="space-y-1.5">
                {guest.platforms.map((p) => {
                  const meta = channelMeta(p.channel);
                  return (
                    <li key={p.contact_id} className="flex items-center gap-2 rounded-lg border border-[#E4E7EC] px-2.5 py-1.5 text-xs">
                      <span className={`inline-flex h-6 w-6 flex-shrink-0 items-center justify-center rounded-full text-white ${meta.color}`}><i className={`ti ${meta.icon} text-xs`} aria-hidden="true" /></span>
                      <div className="min-w-0 flex-1">
                        <div className="truncate font-semibold text-[#344054]">{meta.label}{p.channel_name ? ` · ${p.channel_name}` : ""}</div>
                        <div className="truncate text-[10px] text-[#98A2B3]">{p.profile_name || ""}{p.last_message_at ? ` · ${timeLabel(p.last_message_at)}` : ""}</div>
                      </div>
                      {p.profile_url && (
                        <a href={p.profile_url} target="_blank" rel="noreferrer" onClick={(e) => p.channel === "messenger" && openMetaChat(e, p.contact_id, p.channel)} title="প্ল্যাটফর্মে দেখুন" aria-label="প্ল্যাটফর্মে দেখুন"
                          className="inline-flex h-7 w-7 items-center justify-center rounded-md text-[15px] text-[#667085] hover:bg-[#F2F4F7] hover:text-[#101828]">
                          <i className="ti ti-external-link" aria-hidden="true" />
                        </a>
                      )}
                      {!viewOnly && <IconBtn icon="ti-message-circle" title="এই কথোপকথন খুলুন" tone="blue" onClick={() => { onClose(); onOpenChat(p.contact_id); }} />}
                    </li>
                  );
                })}
              </ul>
            </section>

            {viewOnly ? (
              <p className="rounded-xl border border-[#FEDF89] bg-[#FFFAEB] p-3 text-xs text-[#B54708]">
                অন্য গ্রুপের অতিথি — মেসেজ ও লিড শুধু যাকে দেওয়া আছে তিনি ও তাঁর গ্রুপের এডমিন দেখতে পারেন।
              </p>
            ) : (<>
            <div className="hidden rounded-lg bg-[#F2F4F7] p-0.5 lg:inline-flex">
              {[["messages", `সব মেসেজ (${guest.timeline.length})`], ["leads", `লিড (${guest.lead_list.length})`]].map(([key, label]) => (
                <button key={key} type="button" onClick={() => setTab(key)}
                  className={`rounded-md px-3 py-1 text-xs font-bold ${tab === key ? "bg-white text-[#2554C7] shadow-sm" : "text-[#667085]"}`}>{label}</button>
              ))}
            </div>

            {tab === "messages" ? (
              <div className="space-y-2">
                {/* each platform's conversation on its own (or all together) */}
                <div className="flex flex-wrap gap-1">
                  {guest.platforms.map((p) => {
                    const pm = channelMeta(p.channel);
                    const n = guest.timeline.filter((m) => m.contact_id === p.contact_id).length;
                    const on = (platform ?? guest.platforms[0]?.contact_id) === p.contact_id;
                    return (
                      <button key={p.contact_id} type="button" onClick={() => setPlatform(p.contact_id)}
                        className={`inline-flex max-w-[14rem] items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-bold transition ${on ? "bg-[#2554C7] text-white" : "bg-[#F2F4F7] text-[#475467] hover:bg-[#EEF4FF]"}`}>
                        <i className={`ti ${pm.icon}`} aria-hidden="true" />
                        <span className="truncate">{pm.label}{p.channel_name ? ` · ${p.channel_name}` : ""}</span>
                        <span className="opacity-70">{n}</span>
                      </button>
                    );
                  })}
                  {guest.platforms.length > 1 && (
                    <button type="button" onClick={() => setPlatform("")}
                      className={`rounded-full px-2.5 py-1 text-[11px] font-bold transition ${platform === "" ? "bg-[#2554C7] text-white" : "bg-[#F2F4F7] text-[#475467] hover:bg-[#EEF4FF]"}`}>
                      সব একসাথে
                    </button>
                  )}
                </div>
              <div className="max-h-[24rem] space-y-2 overflow-y-auto rounded-xl border border-[#E4E7EC] bg-[#F9FAFB] p-3">
                {guest.timeline.length === 0 && <p className="text-center text-xs text-[#98A2B3]">কোনো মেসেজ নেই</p>}
                {guest.timeline.filter((m) => {
                  const shown = platform ?? guest.platforms[0]?.contact_id;
                  return shown === "" || m.contact_id === shown;
                }).map((m) => {
                  const mine = m.direction === "out";
                  const meta = channelMeta(m.channel);
                  return (
                    <div key={m.id} className={`flex flex-col ${mine ? "items-end" : "items-start"}`}>
                      {m.source?.kind && <div className="mb-0.5"><SourceBadge source={m.source} /></div>}
                      <div className={`max-w-[85%] rounded-2xl px-3 py-1.5 text-xs ${mine ? "rounded-br-md bg-[#2554C7] text-white" : "rounded-bl-md border border-[#E4E7EC] bg-white text-[#101828]"}`}>
                        {m.attachments?.length > 0 && <div className="mb-0.5 text-[10px] opacity-80"><i className="ti ti-paperclip" aria-hidden="true" /> {m.attachments.length}টি ফাইল</div>}
                        <p className="whitespace-pre-wrap break-words">{m.body}</p>
                      </div>
                      <span className="mt-0.5 inline-flex flex-wrap items-center gap-1 px-1 text-[10px] text-[#98A2B3]">
                        <b className={mine ? (m.sent_by === "ai" ? "text-[#7A5AF8]" : "text-[#344054]") : "text-[#475467]"}>{m.sender_label}</b>
                        · {formatDateTime(m.created_at)}
                        {m.edited_at && <span title={`সম্পাদিত: ${formatDateTime(m.edited_at)}`}>· সম্পাদিত</span>}
                        {platform === "" && <><i className={`ti ${meta.icon}`} aria-hidden="true" />{meta.label}</>}
                      </span>
                    </div>
                  );
                })}
              </div>
              </div>
            ) : (
              <ul className="max-h-[26rem] divide-y divide-[#F2F4F7] overflow-y-auto rounded-xl border border-[#E4E7EC]">
                {guest.lead_list.length === 0 && <li className="p-4 text-center text-xs text-[#98A2B3]">এখনো লিড নেই</li>}
                {guest.lead_list.map((l) => (
                  <li key={l.id} className="px-3 py-2 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-bold text-[#344054]">{formatDate(l.lead_date)} · {l.data?.program || l.name}</span>
                      <span className={`rounded-full px-1.5 text-[10px] font-semibold ${l.complete ? "bg-[#E6F7F5] text-[#0B6E63]" : "bg-[#FFF6E5] text-[#B54708]"}`}>{l.complete ? "সম্পূর্ণ" : "অসম্পূর্ণ"}</span>
                    </div>
                    <div className="text-[10px] text-[#98A2B3]">এন্ট্রি: {l.created_by_name || "—"} · {channelMeta(l.channel).label}{l.task_id ? " · করণীয়তে পাঠানো" : ""}</div>
                  </li>
                ))}
              </ul>
            )}
            </>)}
          </div>
        </div>
      )}
    </PopCard>
  );
}
