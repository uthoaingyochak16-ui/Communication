import { useCallback, useEffect, useMemo, useState } from "react";
import { useAutosave } from "../../../hooks/useAutosave.js";
import { getSocialAutomation, getSocialSetup, getStaffIdentity, saveSocialAutomation, saveStaffIdentity } from "../../../api/social.js";
import { Btn, ErrorLine, INPUT, errorText } from "../ui.jsx";
import { FieldRow, Section, SwitchRow } from "./AiBits.jsx";

const MESSAGE_FIELDS = [
  ["greeting", "প্রথম শুভেচ্ছা", "hi / hello / salam লিখলে"],
  ["ask_name", "নাম না পেলে", ""],
  ["ask_phone", "নম্বর না পেলে", ""],
  ["invalid_phone", "নম্বর ভুল হলে", ""],
  ["ask_details", "বিস্তারিত না পেলে", "শুধু একবার জিজ্ঞেস করা হয়"],
  ["complete", "নাম ও নম্বর পেলে", "{name}, {phone}, {details}"],
];

const TEXTAREA = `${INPUT} min-h-[4.5rem] resize-y leading-6`;

/** One readiness chip: green dot when set, red when missing. */
function Ready({ ok, label }) {
  return (
    <span className={`inline-flex h-7 items-center gap-1.5 rounded-full border px-2.5 text-xs font-semibold ${ok ? "border-[#ABEFC6] bg-[#F6FEF9] text-[#067647]" : "border-[#FECDCA] bg-[#FEF3F2] text-[#B42318]"}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${ok ? "bg-[#17B26A]" : "bg-[#F04438]"}`} aria-hidden="true" />{label}
    </span>
  );
}

/** Who replied: a staff reply from this app shows the person on Messenger (persona) / WhatsApp (name line) too. */
function StaffIdentity({ canManage }) {
  const [cfg, setCfg] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    getStaffIdentity().then((res) => setCfg(res.data)).catch((err) => setError(errorText(err)));
  }, []);
  if (!cfg) return error ? <ErrorLine>{error}</ErrorLine> : null;
  const flip = async (key, value) => {
    const before = cfg;
    setCfg({ ...cfg, [key]: value });
    setError("");
    try {
      const res = await saveStaffIdentity({ [key]: value });
      setCfg(res.data);
    } catch (err) {
      setCfg(before);
      setError(errorText(err));
    }
  };
  return (
    <Section icon="ti-id-badge-2" title="কে রিপ্লাই দিল — Meta-তেও দেখাবে" hint="এখান থেকে পাঠানো স্টাফের রিপ্লাই" flush>
      <SwitchRow disabled={!canManage} label="Messenger: স্টাফের নাম ও ছবি (persona)"
        hint="অতিথি ও Business Suite দুই জায়গাতেই রিপ্লাইদাতার নাম দেখায়" checked={cfg.messenger_persona} onChange={(v) => flip("messenger_persona", v)} />
      <SwitchRow disabled={!canManage} label="WhatsApp: মেসেজের ওপরে স্টাফের নাম"
        hint="WhatsApp-এ persona নেই, তাই প্রথম লাইনে নাম যায়" checked={cfg.whatsapp_name} onChange={(v) => flip("whatsapp_name", v)} />
      <ErrorLine>{error}</ErrorLine>
    </Section>
  );
}

export default function SocialAutomationTab({ canManage, embedded = false }) {
  const [form, setForm] = useState(null);
  const [keywords, setKeywords] = useState("");
  const [setup, setSetup] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    getSocialAutomation()
      .then((res) => {
        setForm(res.data);
        setKeywords((res.data.greeting_keywords || []).join("\n"));
      })
      .catch((err) => setError(errorText(err)));
    if (canManage) getSocialSetup().then((res) => setSetup(res.data)).catch(() => {});
  }, [canManage]);

  const draft = useMemo(() => (form ? { form, keywords } : null), [form, keywords]);
  const saveDraft = useCallback(async (current) => {
    setError("");
    try {
      await saveSocialAutomation({
        ...current.form,
        greeting_keywords: current.keywords.split(/[\n,]/).map((k) => k.trim()).filter(Boolean),
      });
      return current;
    } catch (err) {
      setError(errorText(err));
      throw err;
    }
  }, []);
  // Every change is saved automatically.
  const { isSaving: saving, isSaved: saved, triggerSave } = useAutosave(draft, saveDraft, 900, Boolean(canManage && form));

  if (!form) return <div className="p-6 text-sm text-[#667085]">{error || "লোড হচ্ছে…"}</div>;

  const patch = (key, value) => {
    setForm((f) => ({ ...f, [key]: value }));
  };
  const patchMessage = (key, value) => patch("messages", { ...form.messages, [key]: value });

  async function save() {
    try { await triggerSave(); } catch { /* shown via error */ }
  }

  const saveActions = canManage ? (
    <>
      {saving
        ? <span className="text-xs text-[#667085]">সংরক্ষণ হচ্ছে…</span>
        : saved && <span className="inline-flex items-center gap-1 text-xs font-semibold text-[#067647]"><i className="ti ti-circle-check" aria-hidden="true" />সংরক্ষিত</span>}
      <Btn className="h-8" onClick={save} disabled={saving}><i className="ti ti-device-floppy" aria-hidden="true" />এখনই সংরক্ষণ</Btn>
    </>
  ) : <span className="text-xs text-[#667085]">শুধু দেখা যাবে</span>;

  return (
    <div className={embedded ? "mx-auto max-w-4xl space-y-3" : "mx-auto h-full min-h-0 max-w-4xl space-y-3 overflow-y-auto pb-4"}>
      {setup && (
        <Section icon="ti-brand-meta" title="Meta সংযোগ" flush
          actions={<a href="/admin/settings?open=social" className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[#D0D5DD] bg-white px-3 text-xs font-bold text-[#344054] motion-safe:transition-colors hover:border-[#84ADFF] hover:bg-[#EEF4FF]"><i className="ti ti-settings" aria-hidden="true" />সেটআপ</a>}>
          <div className="flex flex-wrap gap-1.5 px-4 pt-3">
            <Ready ok={setup.messenger_ready} label={`Messenger ${setup.messenger_ready ? "প্রস্তুত" : "টোকেন নেই"}`} />
            <Ready ok={setup.whatsapp_ready} label={`WhatsApp ${setup.whatsapp_ready ? "প্রস্তুত" : "টোকেন নেই"}`} />
            <Ready ok={setup.verify_token_set} label={`ভেরিফাই টোকেন ${setup.verify_token_set ? "সেট" : "নেই"}`} />
            <Ready ok={setup.app_secret_set} label={`অ্যাপ সিক্রেট ${setup.app_secret_set ? "সেট" : "নেই"}`} />
          </div>
          <div className="flex min-w-0 items-center gap-2 px-4 pb-3 pt-2.5 text-xs text-[#475467]" title="Meta App-এ Callback URL হিসেবে দিন">
            <span className="flex-shrink-0 font-semibold text-[#344054]">Webhook URL</span>
            <code className="min-w-0 flex-1 truncate rounded-md bg-[#F2F4F7] px-2 py-1 font-mono text-[11px]" title={setup.webhook_url}>{setup.webhook_url}</code>
            {navigator.clipboard && (
              <button type="button" onClick={() => navigator.clipboard.writeText(setup.webhook_url || "")} aria-label="Webhook URL কপি"
                className="flex h-7 w-7 flex-shrink-0 items-center justify-center rounded-md text-[#667085] motion-safe:transition-colors hover:bg-[#F2F4F7] hover:text-[#2554C7]">
                <i className="ti ti-copy" aria-hidden="true" />
              </button>
            )}
          </div>
        </Section>
      )}

      <Section icon="ti-user-search" title="তথ্য নেওয়ার নিয়ম" hint="প্রোফাইলে থাকা তথ্য আর চাওয়া হয় না।" flush actions={saveActions}>
        <SwitchRow disabled={!canManage} label="নাম / নম্বর / বিস্তারিত নিজে শনাক্ত" hint="লিড তালিকায় রাখে" checked={form.auto_extract} onChange={(v) => patch("auto_extract", v)} />
        <SwitchRow disabled={!canManage} label="AI দিয়ে শনাক্ত" hint="AI না থাকলে সাধারণ নিয়মে" checked={form.use_ai_extraction} onChange={(v) => patch("use_ai_extraction", v)} />
        <SwitchRow disabled={!canManage} label="বিস্তারিত জিজ্ঞেস করা" hint="না থাকলে একবার" checked={form.ask_details} onChange={(v) => patch("ask_details", v)} />
        <FieldRow label="একই তথ্য সর্বোচ্চ কতবার চাইবে" htmlFor="auto-max-asks">
          <input id="auto-max-asks" type="number" min={1} max={10} disabled={!canManage} className={`${INPUT} w-24 tabular-nums`} value={form.max_asks}
            onChange={(e) => patch("max_asks", Number(e.target.value) || 1)} />
        </FieldRow>
      </Section>

      <StaffIdentity canManage={canManage} />

      <Section icon="ti-message-2" title="স্বয়ংক্রিয় উত্তরের মেসেজ" flush>
        <FieldRow label="শুভেচ্ছা শব্দ" hint="প্রতি লাইনে একটি" htmlFor="auto-keywords">
          <textarea id="auto-keywords" disabled={!canManage} className={TEXTAREA} value={keywords} onChange={(e) => setKeywords(e.target.value)} />
        </FieldRow>
        {MESSAGE_FIELDS.map(([key, label, hint]) => (
          <FieldRow key={key} label={label} hint={hint} htmlFor={`auto-msg-${key}`}>
            <textarea id={`auto-msg-${key}`} disabled={!canManage} className={TEXTAREA} value={form.messages[key] || ""}
              onChange={(e) => patchMessage(key, e.target.value)} maxLength={1000} />
          </FieldRow>
        ))}
      </Section>

      <ErrorLine>{error}</ErrorLine>
    </div>
  );
}
