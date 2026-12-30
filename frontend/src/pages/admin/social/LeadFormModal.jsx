import { useCallback, useEffect, useState } from "react";
import { checkSocialLeadPhone, createSocialLead, getLeadRequirements, getSocialLeadDraft, updateSocialLead } from "../../../api/social.js";
import ContactInput from "../../../components/ContactInput.jsx";
import useDraft from "../../../hooks/useDraft.js";
import { formatDate, formatDateTime } from "../../../utils/format.js";
import { Btn, ErrorLine, INPUT, errorText } from "../ui.jsx";
import { AutoTag, DraftNotice, ExtraFields, FieldGrid, PopCard, RequiredMark, SectionTitle, Switch } from "./leadParts.jsx";
import { SourceBadge } from "./SocialBadges.jsx";
import { channelMeta, LEAD_FIELDS, PROFILE_FIELDS } from "./socialData.js";

const message = (err, fallback) => {
  const detail = err?.response?.data?.detail;
  return typeof detail === "object" && detail?.message ? detail.message : errorText(err, fallback);
};

const toForm = (src) => ({ name: src.name || "", phone: src.phone || "", data: { ...(src.data || {}) }, extra: [...(src.extra || [])] });
const todayKey = () => new Date().toISOString().slice(0, 10);
const PERSONAL_KEYS = PROFILE_FIELDS.map((f) => f.key);
const hasPersonal = (src) => PERSONAL_KEYS.some((k) => String(src?.data?.[k] || "").trim());
const valueOf = (form, key) => String((key === "name" || key === "phone" ? form[key] : form.data[key]) || "").trim();

/** "লিড": a new lead entry for this guest, its basic data loaded from the profile. One per guest per day: when
 *  today's exists, it is shown with an Edit button instead. Pass `lead` to open an existing entry for editing.
 *  The mobile number is required (it identifies the guest; duplicates are shown as you type). What is typed is
 *  kept as a draft until it is sent. */
export default function LeadFormModal({ contact, lead: leadToEdit, onClose, onSaved }) {
  const [draft, setDraft] = useState(null);
  const [editing, setEditing] = useState(leadToEdit || null); // the entry being edited
  const draftKey = editing ? `social-lead-edit:${editing.id}` : contact?.id ? `social-lead:${contact.id}:${todayKey()}` : null;
  const [form, setForm, saved] = useDraft(draftKey, leadToEdit ? toForm(leadToEdit) : null);
  const [required, setRequired] = useState(["name", "phone", "note"]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // on: the personal data (e-mail, district, address, age, gender, profession) goes with the lead (and on to the task)
  const [showPersonal, setShowPersonal] = useState(() => hasPersonal(leadToEdit));
  const [phoneCheck, setPhoneCheck] = useState(null);
  const channel = leadToEdit?.channel || contact?.channel;
  const meta = channelMeta(channel);

  const loadDraft = useCallback(async () => {
    try {
      const { data } = await getSocialLeadDraft(contact.id);
      setDraft(data);
      setRequired(data.required || required);
      if (!data.existing) setForm((current) => current || toForm(data.draft)); // a saved draft wins
    } catch (err) {
      setError(errorText(err));
    }
  }, [contact?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!leadToEdit) loadDraft();
    else getLeadRequirements().then(({ data }) => setRequired(data.required)).catch(() => {});
  }, [leadToEdit, loadDraft]);

  // the number as it is typed: another guest profile or earlier leads with it?
  const phone = form?.phone || "";
  useEffect(() => {
    if (phone.replace(/\D/g, "").length < 11) {
      setPhoneCheck(null);
      return undefined;
    }
    const timer = setTimeout(() => {
      checkSocialLeadPhone(phone, contact?.id).then(({ data }) => setPhoneCheck(data)).catch(() => setPhoneCheck(null));
    }, 400);
    return () => clearTimeout(timer);
  }, [phone, contact?.id]);

  const startEdit = (entry) => {
    setEditing(entry);
    setForm(toForm(entry));
    setShowPersonal(hasPersonal(entry));
    setError("");
  };

  async function submit() {
    setBusy(true);
    setError("");
    try {
      const leadData = showPersonal
        ? form.data
        : Object.fromEntries(Object.entries(form.data).filter(([k]) => !PERSONAL_KEYS.includes(k)));
      const payload = { name: form.name, phone: form.phone, data: leadData, extra: form.extra.filter((x) => x.label.trim()) };
      const { data } = editing
        ? await updateSocialLead(editing.id, payload)
        : await createSocialLead({ ...payload, contact_id: contact.id });
      saved.clear();
      onSaved?.(data);
      onClose();
    } catch (err) {
      if (err?.response?.status === 409) {
        saved.clear();
        setForm(null);
        await loadDraft(); // someone entered today's lead meanwhile: show it
      }
      setError(message(err, "লিড সংরক্ষণ করা যায়নি।"));
      setBusy(false);
    }
  }

  const existing = !editing && draft?.existing;
  const auto = editing ? [] : draft?.auto || [];
  const source = editing?.source || draft?.source;
  const channelName = editing?.channel_name || draft?.channel_name;
  const title = editing ? "লিড সম্পাদনা" : existing ? "আজকের লিড" : "নতুন লিড";
  const sub = [contact?.name || contact?.profile_name || editing?.name, channelName].filter(Boolean).join(" · ");
  const missing = form ? required.filter((k) => !valueOf(form, k)) : [];
  const personalRequired = PROFILE_FIELDS.some((f) => required.includes(f.key));
  const otherGuests = (phoneCheck?.guests || []).filter((g) => !g.same);
  const earlier = (phoneCheck?.leads || []).filter((l) => !editing || l.id !== editing.id);

  const footer = existing ? (
    <>
      <Btn variant="outline" onClick={onClose}>বন্ধ করুন</Btn>
      <Btn onClick={() => startEdit(existing)}><i className="ti ti-edit" aria-hidden="true" /> লিড এডিট করুন</Btn>
    </>
  ) : form ? (
    <>
      <span className={`mr-auto inline-flex items-center gap-1 text-[11px] font-semibold ${missing.length ? "text-[#B54708]" : "text-[#0B6E63]"}`}
        title={missing.length ? `বাকি: ${missing.join(", ")}` : ""}>
        <i className={`ti ${missing.length ? "ti-circle-dashed" : "ti-circle-check"}`} aria-hidden="true" />
        {missing.length ? `অসম্পূর্ণ লিড — ${missing.length}টি ঘর বাকি` : "সম্পূর্ণ লিড"}
      </span>
      <Btn variant="outline" onClick={onClose} disabled={busy}>বাতিল</Btn>
      <Btn onClick={submit} disabled={busy || !form.phone.trim()} title={!form.phone.trim() ? "মোবাইল নম্বর দিন" : ""}>
        <i className={`ti ${busy ? "ti-loader-2 animate-spin" : editing ? "ti-device-floppy" : "ti-send"}`} aria-hidden="true" />
        {busy ? "পাঠানো হচ্ছে…" : editing ? "পরিবর্তন সংরক্ষণ" : "লিড তালিকায় পাঠান"}
      </Btn>
    </>
  ) : null;

  return (
    <PopCard title={title} subtitle={sub} icon="ti-user-star" iconClass="bg-[#0E9384]" onClose={onClose} busy={busy} footer={footer}>
      {existing ? (
        <div className="space-y-3">
          <div className="flex items-start gap-3 rounded-xl border border-[#FEDF89] bg-[#FFFAEB] p-3 text-sm text-[#B54708]">
            <i className="ti ti-alert-circle mt-0.5 text-lg" aria-hidden="true" />
            <div>
              <p className="font-bold">আজ এই অতিথির লিড এন্ট্রি হয়ে গেছে।</p>
              <p className="text-xs">একজন অতিথির (যেকোনো প্ল্যাটফর্ম মিলিয়ে) দিনে একটি লিড করা যায়। কিছু বদলাতে চাইলে লিডটি এডিট করুন।</p>
            </div>
          </div>
          <LeadSummary lead={existing} />
        </div>
      ) : !form ? (
        <p className="text-sm text-[#667085]">{error || "লোড হচ্ছে…"}</p>
      ) : (
        <div className="space-y-5">
          <DraftNotice show={saved.restored} onDiscard={() => { saved.clear(); setForm(editing ? toForm(editing) : draft ? toForm(draft.draft) : null); }} />
          {(source?.kind || draft?.previous > 0 || channelName) && (
            <div className="flex flex-wrap items-center gap-2 text-xs text-[#667085]">
              <span className="inline-flex items-center gap-1"><i className={`ti ${meta.icon}`} aria-hidden="true" />{meta.label}{channelName ? ` · ${channelName}` : ""}</span>
              {source?.kind && <SourceBadge source={source} />}
              {!editing && draft?.previous > 0 && <span className="rounded-full bg-[#F2F4F7] px-2 py-0.5 font-semibold">এই অতিথির আগের লিড: {draft.previous}টি</span>}
            </div>
          )}

          <section>
            <SectionTitle icon="ti-user" hint={editing ? "" : "প্রোফাইল থেকে যা পাওয়া গেছে তা আগেই বসানো আছে; দরকার হলে বদলান"}>অতিথি</SectionTitle>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <label className="block text-xs font-bold text-[#344054]">নাম{required.includes("name") && <RequiredMark />}<AutoTag show={auto.includes("name")} />
                <input className={`${INPUT} mt-1`} maxLength={120} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
              </label>
              <label className="block text-xs font-bold text-[#344054]">মোবাইল নম্বর<RequiredMark /><AutoTag show={auto.includes("phone")} />
                <ContactInput kind="phone" required className={`${INPUT} mt-1 ${!form.phone.trim() ? "border-[#FDA29B]" : ""}`} value={form.phone}
                  onChange={(e) => setForm({ ...form, phone: e.target.value })} placeholder="01XXXXXXXXX (বাধ্যতামূলক)" />
              </label>
            </div>
            {phoneCheck && !phoneCheck.valid && <p className="mt-1.5 text-[11px] font-semibold text-[#B42318]">নম্বরটি সঠিক মনে হচ্ছে না।</p>}
            {(otherGuests.length > 0 || earlier.length > 0) && (
              <div className="mt-2 space-y-1 rounded-lg border border-[#FEDF89] bg-[#FFFAEB] px-3 py-2 text-[11px] text-[#B54708]">
                <p className="font-bold"><i className="ti ti-copy mr-1" aria-hidden="true" />এই নম্বর আগে থেকেই আছে — ডুপ্লিকেট কি না দেখে নিন</p>
                {otherGuests.map((g) => <p key={g.id}>• আরেকটি অতিথি প্রোফাইল: <b>{g.name || "নাম নেই"}</b> (অতিথি প্রোফাইল থেকে মার্জ করা যায়)</p>)}
                {earlier.slice(0, 3).map((l) => <p key={l.id}>• {formatDate(l.lead_date)}-এর লিড: {l.name || "—"} · এন্ট্রি: {l.by || "—"}{l.same_guest ? " (এই অতিথির)" : ""}</p>)}
              </div>
            )}
          </section>

          <section>
            <SectionTitle icon="ti-clipboard-text">লিডের বিষয়</SectionTitle>
            <FieldGrid fields={LEAD_FIELDS} values={form.data} auto={auto} required={required}
              onChange={(k, v) => setForm({ ...form, data: { ...form.data, [k]: v } })} />
          </section>

          <section className="rounded-xl border border-[#E4E7EC] p-3">
            <div className="flex items-center justify-between gap-2">
              <Switch checked={showPersonal} onChange={setShowPersonal} label="ব্যক্তিগত তথ্যও লিডের সাথে যাবে" />
              {!showPersonal && personalRequired && <span className="text-[10px] font-semibold text-[#B54708]">এখানে দরকারি ঘর আছে</span>}
            </div>
            <p className="mt-1 pl-11 text-[11px] text-[#98A2B3]">
              {showPersonal ? "চালু: ইমেইল, জেলা, ঠিকানা, বয়স, লিঙ্গ, পেশা লিডে সংরক্ষণ হবে এবং করণীয়তে পাঠালে সেখানেও যাবে।"
                : "বন্ধ: ব্যক্তিগত তথ্য এই লিডে যাবে না।"}
            </p>
            {showPersonal && (
              <div className="mt-3">
                <FieldGrid fields={PROFILE_FIELDS} values={form.data} auto={auto} required={required}
                  onChange={(k, v) => setForm({ ...form, data: { ...form.data, [k]: v } })} />
              </div>
            )}
          </section>

          <section>
            <SectionTitle icon="ti-forms" hint="দরকারি অন্য যেকোনো তথ্য নিজের নাম দিয়ে যোগ করুন">অতিরিক্ত ফিল্ড</SectionTitle>
            <ExtraFields items={form.extra} onChange={(extra) => setForm({ ...form, extra })} />
          </section>

          {editing && <LeadAudit lead={editing} />}
        </div>
      )}
      {error && <div className="mt-3"><ErrorLine>{error}</ErrorLine></div>}
    </PopCard>
  );
}

const VIA = { ai: "AI এজেন্ট", auto: "স্বয়ংক্রিয় (কথোপকথন থেকে)" };

function LeadAudit({ lead }) {
  const by = lead.created_via && lead.created_via !== "human" ? VIA[lead.created_via] : lead.created_by_name;
  return (
    <div className="space-y-0.5 rounded-lg bg-[#F9FAFB] px-3 py-2 text-[11px] text-[#667085]">
      <p>
        <i className={`ti ${lead.created_via === "ai" ? "ti-sparkles" : lead.created_via === "auto" ? "ti-robot" : "ti-user-plus"} mr-1`} aria-hidden="true" />
        এন্ট্রি দিয়েছেন <b className="text-[#344054]">{by || "—"}</b> · {lead.created_at ? formatDateTime(lead.created_at) : ""}
      </p>
      {lead.updated_at && <p><i className="ti ti-edit mr-1" aria-hidden="true" />সর্বশেষ এডিট <b className="text-[#344054]">{lead.updated_by_name || "—"}</b> · {formatDateTime(lead.updated_at)}</p>}
    </div>
  );
}

function LeadSummary({ lead }) {
  const rows = [
    ["নাম", lead.name], ["মোবাইল", lead.phone], ["আগ্রহ", lead.data?.program], ["বিস্তারিত", lead.data?.details],
    ["মন্তব্য", lead.data?.note], ["জেলা", lead.data?.district],
    ...(lead.extra || []).map((x) => [x.label, x.value]),
  ].filter(([, v]) => v);
  return (
    <div className="space-y-2">
      <dl className="grid grid-cols-1 gap-x-4 gap-y-1.5 rounded-xl border border-[#E4E7EC] p-3 text-xs sm:grid-cols-2">
        {rows.map(([k, v]) => (
          <div key={k} className="min-w-0">
            <dt className="text-[10px] font-semibold text-[#98A2B3]">{k}</dt>
            <dd className="whitespace-pre-wrap break-words font-semibold text-[#344054]">{v}</dd>
          </div>
        ))}
      </dl>
      <LeadAudit lead={lead} />
      {lead.task_id && <p className="text-xs font-semibold text-[#0B6E63]"><i className="ti ti-circle-check mr-1" aria-hidden="true" />করণীয় তালিকায় পাঠানো হয়েছে</p>}
    </div>
  );
}
