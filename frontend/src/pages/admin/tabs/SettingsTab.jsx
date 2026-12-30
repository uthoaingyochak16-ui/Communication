import { useCallback, useEffect, useState, useRef } from "react";
import {
  getPaymentGatewayStatus,
  listBuiltinEmailTemplates,
  listEmailTemplates,
  listFields,
  updateEvent,
  getEventCreateOptions,
  changeProjectGroup,
} from "../../../api/guest.js";
import { CheckCircleIcon, LoaderIcon } from "../../../components/Icons.jsx";
import { useAutosave } from "../../../hooks/useAutosave.js";
import ContactInput from "../../../components/ContactInput.jsx";
import { EMAIL_HINT, isValidEmail } from "../../../utils/contactValidation.js";
import { useRealtimeRefresh } from "../../../realtime/RealtimeContext.jsx";

const LEGACY_DEFAULT_MARKERS = [
  "{{reg_id}}",
  "{{customer_name}}",
  "{{event_title}}",
  "{{event_date}}",
  "{{event_place}}",
];

function syncLegacyDefaultFields(html) {
  const source = html || "";
  if (source.includes("{{registration_details}}")) return source;
  if (!LEGACY_DEFAULT_MARKERS.every((marker) => source.includes(marker))) return source;
  return source.replace(
    /(<table[^>]*style="[^"]*font-size:14px[^"]*"[^>]*>)[\s\S]*?(<\/table>)/i,
    "$1{{registration_details}}$2",
  );
}

export default function SettingsTab({ project, onSaved }) {
  const [templates, setTemplates] = useState([]);
  const [fields, setFields] = useState([]);
  const [form, setForm] = useState({
    enable_payment: project.enable_payment || false,
    payment_amount: project.payment_amount ?? 0,
    auto_email_on_registration: project.auto_email_on_registration || false,
    auto_email_on_payment: project.auto_email_on_payment || false,
    email_template_registration: project.email_template_registration || "",
    registration_email_subject: project.registration_email_subject || "",
    registration_email_html: syncLegacyDefaultFields(project.registration_email_html || ""),
    registration_email_cc_enabled: project.registration_email_cc_enabled || false,
    registration_email_cc_list: project.registration_email_cc_list || [],
    email_template_payment: project.email_template_payment || "",
  });
  const [builtins, setBuiltins] = useState([]);
  const [viewTemplate, setViewTemplate] = useState(null);
  const [ccDraft, setCcDraft] = useState("");
  const [ccError, setCcError] = useState("");
  const [gateway, setGateway] = useState(null);
  useEffect(() => {
    getPaymentGatewayStatus().then((r) => setGateway(r.data)).catch(() => setGateway(null));
  }, []);

  const lastEditRef = useRef(0);
  useEffect(() => {
    if (Date.now() - lastEditRef.current < 4000) return;
    setForm({
      enable_payment: project.enable_payment || false,
      payment_amount: project.payment_amount ?? 0,
      auto_email_on_registration: project.auto_email_on_registration || false,
      auto_email_on_payment: project.auto_email_on_payment || false,
      email_template_registration: project.email_template_registration || "",
      registration_email_subject: project.registration_email_subject || "",
      registration_email_html: syncLegacyDefaultFields(project.registration_email_html || ""),
      registration_email_cc_enabled: project.registration_email_cc_enabled || false,
      registration_email_cc_list: project.registration_email_cc_list || [],
      email_template_payment: project.email_template_payment || "",
    });
  }, [project]);

  useEffect(() => { // This useEffect should only run once on mount or when project.id changes
    listEmailTemplates().then((r) => setTemplates(r.data));
    listBuiltinEmailTemplates().then((r) => setBuiltins(r.data)).catch(() => {});
    listFields(project.id).then((r) => setFields(r.data));
  }, [project.id]);
  useRealtimeRefresh(["email_templates", "form_fields"], () => {
    listEmailTemplates().then((r) => setTemplates(r.data));
    listFields(project.id).then((r) => setFields(r.data));
  });

  function set(k, v) { lastEditRef.current = Date.now(); setForm((f) => ({ ...f, [k]: v })); }

  function addCcEmail() {
    const email = ccDraft.trim().toLowerCase();
    if (!isValidEmail(email)) {
      setCcError(`CC ইমেইল — ${EMAIL_HINT}`);
      return;
    }
    setCcError("");
    set("registration_email_cc_list", [...new Set([...(form.registration_email_cc_list || []), email])]);
    setCcDraft("");
  }

  function removeCcEmail(email) {
    set("registration_email_cc_list", (form.registration_email_cc_list || []).filter((item) => item !== email));
  }

  const saveSettings = useCallback(async (currentForm) => {
    // Only the Settings-tab fields (payment + email automation); the server does a
    // partial update so the Event tab's fields are never overwritten from here.
    const res = await updateEvent(project.id, {
      ...currentForm,
      enable_payment: !!currentForm.enable_payment,
      payment_amount: currentForm.payment_amount === "" || currentForm.payment_amount === null ? 0 : parseInt(currentForm.payment_amount, 10),
    });
    onSaved(res.data);
    return currentForm;
  }, [project.id, onSaved]);

  const { isSaving, isSaved, saveError, triggerSave } = useAutosave(form, saveSettings, 900);

  const demoValues = {
    registration_details: fields.length
      ? [
          ...fields.map((field) => [field.label, `Demo ${field.label}`]),
          ["রেজিস্ট্রেশনের সময়", "2026-10-26 10:00 AM"],
        ].map(([label, value], index, rows) =>
          `<tr><td style="padding:7px 0;color:#64748b;${index < rows.length - 1 ? "border-bottom:1px solid #e2e8f0" : ""}">${label}</td><td align="right" style="padding:7px 0 7px 14px;font-weight:bold;color:#334155;${index < rows.length - 1 ? "border-bottom:1px solid #e2e8f0" : ""}">${value}</td></tr>`
        ).join("")
      : '<tr><td style="padding:10px 0;color:#64748b">রেজিস্ট্রেশন আইডি</td><td align="right" style="padding:10px 0;font-weight:bold">QF-DEMO-2026</td></tr>',
    customer_name: "নমুনা অতিথি",
    mobile: "01712345678",
    email: "participant@example.com",
    event_title: `${project.title_part1 || "Health and Happiness"} ${project.title_part2 || "Seminar"}`.trim(),
    event_date: project.display_date || "26 October 2026",
    event_place: project.place || "Mohakhali Center",
    reg_id: "QF-DEMO-2026",
    slip_no: "QF-DEMO-2026",
    amount: project.payment_amount || "500",
    tran_id: "SSLCZ-DEMO-7F3K2",
    payment_method: "bKash",
    helpline: project.helpline_number || "+8801335138633",
    verify_url: "#",
    logo_url: `${window.location.origin}/icon-192.png`,
    org_name: "Quantum Foundation",
  };
  fields.forEach((field) => {
    demoValues[field.key] = `Demo ${field.label}`;
  });

  function renderDemoTemplate(html, includeAutomaticDetails = true) {
    const detailsBlock = `
      <div style="margin:24px 0;padding:18px;border:1px solid #e2e8f0;border-radius:14px;background:#fff">
        <h2 style="margin:0 0 10px;color:#0f172a;font-size:16px">রেজিস্ট্রেশনের তথ্য</h2>
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="font-size:14px">
          ${demoValues.registration_details}
        </table>
      </div>`;
    let source = syncLegacyDefaultFields(html || "");
    if (includeAutomaticDetails && !source.includes("{{registration_details}}")) {
      source = /<\/body>/i.test(source)
        ? source.replace(/<\/body>/i, `${detailsBlock}</body>`)
        : `${source}${detailsBlock}`;
    }
    return Object.entries(demoValues).reduce(
      (result, [key, value]) => result.replaceAll(`{{${key}}}`, String(value)),
      source,
    );
  }

  function openTemplateView(template) {
    setViewTemplate(template);
  }

  const builtinFor = (key) => builtins.find((b) => b.key === key);
  // ready-made template first (value ""), then any templates already in the library
  const rowsFor = (key) => [
    ...(builtinFor(key) ? [{ ...builtinFor(key), id: "", builtIn: true }] : []),
    ...templates,
  ];

  // CC copy — shared by both emails (only one of them is on at a time)
  const ccBlock = (
    <div className="rounded-xl border border-[#D0D5DD] bg-[#F9FAFB] p-4">
      <Toggle
        label="CC কপি পাঠান"
        checked={form.registration_email_cc_enabled}
        onChange={(value) => set("registration_email_cc_enabled", value)}
      />
      <p className="mt-1 text-[11px] leading-5 text-[#667085]">
        যে ইমেইলটি চালু আছে (রেজিস্ট্রেশন বা পেমেন্ট সফল), তার কপি এই ঠিকানাগুলোতেও যাবে। বন্ধ থাকলে তালিকা সংরক্ষিত থাকে, কিন্তু কপি যায় না।
      </p>
      {form.registration_email_cc_enabled && (
        <div className="mt-3">
          <div className="flex flex-col gap-2 sm:flex-row">
            <div className="flex-1">
            <ContactInput
              kind="email"
              value={ccDraft}
              onChange={(event) => {
                setCcDraft(event.target.value);
                setCcError("");
              }}
              onKeyDown={(event) => {
                if (event.key === "Enter") {
                  event.preventDefault();
                  addCcEmail();
                }
              }}
              className="input w-full"
              placeholder="cc-recipient@example.com"
            />
            </div>
            <button
              type="button"
              onClick={addCcEmail}
              className="rounded-lg bg-[#2554C7] px-4 py-2.5 text-xs font-bold text-white"
            >
              + CC যোগ করুন
            </button>
          </div>
          {ccError && <p className="mt-2 text-[11px] font-semibold text-[#D92D20]">{ccError}</p>}
          <div className="mt-3 flex flex-wrap gap-2">
            {(form.registration_email_cc_list || []).map((email) => (
              <span key={email} className="inline-flex items-center gap-2 rounded-full border border-[#B2CCFF] bg-[#EEF4FF] px-3 py-1.5 text-[11px] font-semibold text-[#1849A9]">
                {email}
                <button
                  type="button"
                  onClick={() => removeCcEmail(email)}
                  aria-label={`${email} সরান`}
                  className="text-sm font-black text-[#D92D20]"
                >
                  ×
                </button>
              </span>
            ))}
            {(form.registration_email_cc_list || []).length === 0 && (
              <span className="text-[11px] text-[#98A2B3]">এখনো কোনো CC প্রাপক যোগ করা হয়নি।</span>
            )}
          </div>
        </div>
      )}
    </div>
  );

  return (
    <div className="flex flex-col gap-5">

      <VisibilityCard project={project} onSaved={onSaved} />

      {/* Payment — the amount and the payment-success email only while payment is on */}
      <Card title="পেমেন্ট" sub="রেজিস্ট্রেশনের পরে পেমেন্ট গেটওয়েতে নিয়ে যাবে।">
        <div className="flex flex-col gap-4">
          <Toggle
            label="পেমেন্ট চালু করুন"
            checked={form.enable_payment}
            onChange={(v) => {
              set("enable_payment", v);
              if (v) {
                // a paid program confirms by the payment-success email — on by itself
                set("auto_email_on_payment", true);
                set("auto_email_on_registration", false);
              } else if (form.auto_email_on_payment) {
                // back to free: the registration-success email takes over
                set("auto_email_on_payment", false);
                set("auto_email_on_registration", true);
              }
            }}
          />
          {form.enable_payment && (
            <>
              {gateway && !gateway.configured && (
                <div className="rounded-lg border border-[#FEDF89] bg-[#FFFAEB] px-3 py-2 text-xs font-semibold text-[#B54708]">
                  SSLCommerz স্টোর আইডি / পাসওয়ার্ড সেট করা নেই — সেটিংস → পেমেন্ট গেটওয়ে (SSLCommerz) থেকে সেট করুন, নাহলে রেজিস্ট্রেশনের সময় পেমেন্ট শুরু হবে না।
                </div>
              )}
              {gateway?.configured && (
                <div className="text-[11px] font-semibold text-[#027A48]">
                  ✓ SSLCommerz সংযুক্ত ({gateway.sandbox ? "স্যান্ডবক্স / পরীক্ষামূলক মোড" : "লাইভ"})
                </div>
              )}
              <div>
                <label className="mb-1 block text-[11px] font-bold uppercase tracking-wide text-[#667085]">
                  পেমেন্টের পরিমাণ (টাকা)
                </label>
                <input
                  type="number"
                  min="0"
                  value={form.payment_amount ?? ""}
                  onChange={(e) => set("payment_amount", e.target.value)}
                  className="input"
                  placeholder="100"
                />
                {!(Number(form.payment_amount) > 0) && (
                  <div className="mt-1 text-[11px] font-semibold text-[#B42318]">পরিমাণ ০ হলে পেমেন্ট নেওয়া হবে না — পরিমাণ দিন।</div>
                )}
              </div>

              <div className="flex flex-col gap-2 rounded-lg border border-[#E4E7EC] p-4">
                <Toggle
                  label="স্বয়ংক্রিয় ইমেইল — পেমেন্ট সফল"
                  checked={form.auto_email_on_payment}
                  onChange={(v) => { set("auto_email_on_payment", v); if (v) set("auto_email_on_registration", false); }}
                />
                {form.auto_email_on_payment && (
                  <div className="mt-2 space-y-3 border-t border-[#F1F2F4] pt-3">
                    {ccBlock}
                    <TemplateList
                      rows={rowsFor("payment")}
                      value={form.email_template_payment}
                      onChange={(v) => set("email_template_payment", v)}
                      onView={openTemplateView}
                    />
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      </Card>

      {/* Registration-success email */}
      <Card title="স্বয়ংক্রিয় ইমেইল" sub="একবারে একটি ইমেইল চালু থাকে — একটি চালু করলে অন্যটি নিজে থেকে বন্ধ হয়ে যায়।">
        <div className="flex flex-col gap-2 rounded-lg border border-[#E4E7EC] p-4">
          <Toggle
            label="স্বয়ংক্রিয় ইমেইল — রেজিস্ট্রেশন সফল"
            checked={form.auto_email_on_registration}
            onChange={(v) => { set("auto_email_on_registration", v); if (v) set("auto_email_on_payment", false); }}
          />
          {form.auto_email_on_registration && (
            <div className="mt-2 space-y-3 border-t border-[#F1F2F4] pt-3">
              {ccBlock}
              <TemplateList
                rows={rowsFor("registration")}
                value={form.email_template_registration}
                onChange={(v) => set("email_template_registration", v)}
                onView={openTemplateView}
              />
            </div>
          )}
          {form.enable_payment && form.auto_email_on_registration && (
            <p className="text-[11px] text-[#667085]">পেমেন্ট সম্পন্ন হওয়ার পরে এই ইমেইল যাবে।</p>
          )}
        </div>
      </Card>

      {viewTemplate && (
        <Card title={`প্রিভিউ — ${viewTemplate.name}`} sub="নমুনা তথ্য দিয়ে ইমেইলটি অতিথির কাছে হুবহু যেমন দেখাবে।">
          <div className="mb-3 rounded-lg border border-[#E4E7EC] bg-[#F9FAFB] px-3 py-2 text-xs">
            <span className="font-bold text-[#344054]">বিষয়: </span>
            <span className="text-[#667085]">{renderDemoTemplate(viewTemplate.subject, false)}</span>
          </div>
          <iframe
            title={`${viewTemplate.name} প্রিভিউ`}
            sandbox=""
            srcDoc={renderDemoTemplate(viewTemplate.html_body)}
            className="h-[640px] w-full rounded-lg border border-[#E4E7EC] bg-white"
          />
          <button type="button" onClick={() => setViewTemplate(null)} className="mt-3 rounded-full border border-[#D0D5DD] px-4 py-2 text-xs font-bold text-[#667085]">
            বন্ধ
          </button>
        </Card>
      )}

      <div className="flex items-center gap-3 mt-5">
        <button type="button" onClick={() => triggerSave()} disabled={isSaving} className="rounded-full bg-[#2554C7] px-5 py-2.5 text-xs font-bold text-white disabled:opacity-60">সংরক্ষণ করুন</button>
        {isSaving && (
          <span className="flex items-center gap-1 text-xs font-semibold text-[#667085]">
            <LoaderIcon className="h-3.5 w-3.5 animate-spin" /> সংরক্ষণ হচ্ছে...
          </span>
        )}
        {isSaved && (
          <span className="flex items-center gap-1 text-xs font-semibold text-[#027A48]">
            <CheckCircleIcon className="h-3.5 w-3.5" /> সংরক্ষিত
          </span>
        )}
        {saveError && <span className="text-xs font-semibold text-[#D92D20]">{saveError}</span>}

      </div>

      <style>{`.input{width:100%;border:1px solid #E4E7EC;border-radius:8px;padding:9px 12px;font-size:13px;outline:none;background:#fff}.input:focus{border-color:#2554C7;box-shadow:0 0 0 3px #EEF4FF}`}</style>
    </div>
  );
}

/** Ready-made template first, then existing library templates: review (দেখুন) and pick one. */
function TemplateList({ rows, value, onChange, onView }) {
  return (
    <div className="overflow-hidden rounded-xl border border-[#E4E7EC]">
      <div className="grid grid-cols-[minmax(0,1fr)_72px_72px] bg-[#F9FAFB] px-4 py-2 text-[10px] font-bold uppercase tracking-wide text-[#667085]">
        <span>ইমেইল টেমপ্লেট</span>
        <span className="text-center">রিভিউ</span>
        <span className="text-center">বাছাই</span>
      </div>
      {rows.map((template) => {
        const id = String(template.id);
        const selected = String(value || "") === id;
        return (
          <div key={template.builtIn ? `builtin-${template.key}` : template.id}
            className="grid grid-cols-[minmax(0,1fr)_72px_72px] items-center border-t border-[#E4E7EC] px-4 py-2.5">
            <div className="min-w-0 pr-3">
              <div className="truncate text-xs font-bold text-[#101828]">{template.name}</div>
              <div className="mt-0.5 truncate text-[10px] text-[#98A2B3]">{template.subject || "বিষয় নেই"}</div>
              {template.builtIn && (
                <span className="mt-1 inline-block rounded-full bg-[#ECFDF3] px-2 py-0.5 text-[9px] font-bold text-[#027A48]">প্রস্তুত টেমপ্লেট</span>
              )}
            </div>
            <button type="button" onClick={() => onView(template)} className="justify-self-center text-[11px] font-bold text-[#2554C7] hover:underline">
              দেখুন
            </button>
            <button type="button" role="switch" aria-checked={selected} onClick={() => onChange(id)}
              className={`relative h-6 w-11 justify-self-center rounded-full transition-colors ${selected ? "bg-[#2554C7]" : "bg-[#D0D5DD]"}`}>
              <span className={`absolute left-0 top-0.5 h-5 w-5 rounded-full bg-white shadow transition-transform ${selected ? "translate-x-5" : "translate-x-0.5"}`} />
            </button>
          </div>
        );
      })}
    </div>
  );
}

function Card({ title, sub, children }) {
  return (
    <div className="rounded-xl border border-[#E4E7EC] bg-white p-5">
      <div className="mb-4 border-b border-[#F1F2F4] pb-3">
        <div className="text-sm font-bold text-[#101828]">{title}</div>
        {sub && <div className="mt-0.5 text-[11px] text-[#667085]">{sub}</div>}
      </div>
      {children}
    </div>
  );
}

function Toggle({ label, checked, onChange }) {
  return (
    <label className="flex cursor-pointer items-center justify-between gap-3">
      <span className="text-sm font-semibold text-[#344054]">{label}</span>
      <button type="button" onClick={() => onChange(!checked)}
        className={`relative h-6 w-11 rounded-full transition-colors ${checked ? "bg-[#2554C7]" : "bg-[#D0D5DD]"}`}>
        <span className={`absolute left-0 top-0.5 h-5 w-5 rounded-full bg-white shadow transition-transform ${checked ? "translate-x-5" : "translate-x-0.5"}`} />
      </button>
    </label>
  );
}


/** Who can see this event: Global (everyone) or one group's members only. */
function VisibilityCard({ project, onSaved }) {
  const [options, setOptions] = useState(null);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    getEventCreateOptions().then((r) => setOptions(r.data)).catch(() => setOptions({ can_create_global: false, groups: [] }));
  }, []);

  const current = project.group_id || "";
  const choices = [
    ...(options?.can_create_global ? [{ id: "", name: "🌐 গ্লোবাল — সবাই দেখবে" }] : []),
    ...(options?.groups || []).map((g) => ({ id: g.id, name: `👥 ${g.name} — শুধু গ্রুপের সদস্য` })),
  ];
  if (!choices.some((c) => c.id === current)) {
    choices.unshift({ id: current, name: current ? `👥 ${project.group_name || "গ্রুপ"}` : "🌐 গ্লোবাল — সবাই দেখবে" });
  }
  const canChange = choices.length > 1;

  async function change(value) {
    setSaving(true);
    setMessage("");
    try {
      const res = await changeProjectGroup(project.id, value || null);
      onSaved?.({ ...project, ...res.data });
      setMessage("✓ সংরক্ষিত");
    } catch (err) {
      setMessage(err.response?.data?.detail || "পরিবর্তন করা যায়নি");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="rounded-xl border border-[#E4E7EC] bg-white p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="text-sm font-bold text-[#101828]">প্রোগ্রাম কারা দেখবে</div>
          <div className="text-[11px] text-[#667085]">গ্লোবাল প্রোগ্রাম সবাই পায়; গ্রুপের প্রোগ্রাম, করণীয় ও শিট শুধু সেই গ্রুপের সদস্যরা পায়।</div>
        </div>
        <div className="flex items-center gap-2">
          <select
            value={current}
            disabled={!canChange || saving}
            onChange={(e) => change(e.target.value)}
            className="rounded-lg border border-[#D0D5DD] bg-white px-3 py-2 text-xs font-semibold text-[#344054] disabled:bg-[#F9FAFB]"
          >
            {choices.map((c) => <option key={c.id || "global"} value={c.id}>{c.name}</option>)}
          </select>
          {message && <span className={`text-[11px] font-semibold ${message.startsWith("✓") ? "text-[#027A48]" : "text-[#D92D20]"}`}>{message}</span>}
        </div>
      </div>
    </div>
  );
}
