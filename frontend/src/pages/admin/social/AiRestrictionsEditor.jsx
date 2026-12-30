import { useState } from "react";
import { Btn, INPUT } from "../ui.jsx";
import { FieldRow, Section, Switch, SwitchRow } from "./AiBits.jsx";
import { Chips, EditSheet, IconAction, Serial } from "./AiListBits.jsx";

const newId = () => `r${Math.random().toString(36).slice(2, 8)}`;

// AI এজেন্ট → সোশ্যাল অটো-রিপ্লাই → নিষেধাজ্ঞা: the rules, the emergency words and the handoff to a person.
// Autosaved with the rest of the AI settings (SocialAiTab); `disabled` = read-only. The rules are shown as plain
// numbered text; a rule is edited in place (a bottom sheet on a phone) and written only on সংরক্ষণ. The two
// switches of a rule (হ্যান্ডঅফ, চালু) stay directly clickable.
export default function AiRestrictionsEditor({ cfg, patch, defaults, disabled }) {
  const rules = cfg.restrictions;
  const setRules = (next) => patch("restrictions", next);
  const setRule = (id, changes) => setRules(rules.map((r) => (r.id === id ? { ...r, ...changes } : r)));
  const handoff = cfg.handoff;
  const setHandoff = (changes) => patch("handoff", { ...handoff, ...changes });
  const emergency = cfg.emergency;
  const setEmergency = (changes) => patch("emergency", { ...emergency, ...changes });
  const emergencyChanged = !disabled && defaults?.emergency
    && (emergency.message !== defaults.emergency.message || emergency.keywords !== defaults.emergency.keywords);
  const active = rules.filter((r) => r.enabled).length;
  // the rule being edited: its id, or "new"; and its draft values
  const [editing, setEditing] = useState(null);
  const [draft, setDraft] = useState({ text: "", keywords: "" });
  const open = (rule) => {
    setEditing(rule ? rule.id : "new");
    setDraft(rule ? { text: rule.text || "", keywords: rule.keywords || "" } : { text: "", keywords: "" });
  };
  const close = () => setEditing(null);
  const save = () => {
    const values = { text: draft.text.trim(), keywords: draft.keywords.trim() };
    if (editing === "new") setRules([{ id: newId(), ...values, enabled: true, handoff_on_guest: false }, ...rules]);
    else setRule(editing, values);
    close();
  };
  const remove = (rule) => {
    if (!window.confirm("এই নিয়মটি মুছবেন?")) return;
    setRules(rules.filter((r) => r.id !== rule.id));
    if (editing === rule.id) close();
  };

  const editor = (
    <EditSheet title={editing === "new" ? "নতুন নিয়ম" : "নিয়ম সম্পাদনা"} onCancel={close} onSave={save} canSave={Boolean(draft.text.trim())}>
      <label className="block text-sm font-semibold text-[#101828]">নিয়ম
        <textarea autoFocus className={`${INPUT} mt-1 min-h-[6rem] text-base sm:text-sm`} maxLength={500} value={draft.text}
          placeholder="যেমন: কোনো ডিসকাউন্টের প্রতিশ্রুতি দেবে না" onChange={(e) => setDraft({ ...draft, text: e.target.value })} />
      </label>
      <label className="block text-sm font-semibold text-[#101828]">ট্রিগার শব্দ <span className="font-normal text-[#667085]">(কমা দিয়ে, ঐচ্ছিক)</span>
        <input className={`${INPUT} mt-1 h-11 text-base sm:h-9 sm:text-sm`} maxLength={300} value={draft.keywords}
          placeholder="discount, ছাড়" onChange={(e) => setDraft({ ...draft, keywords: e.target.value })} />
        <span className="mt-1 block text-xs font-normal text-[#667085]">উত্তরে এই শব্দ থাকলে উত্তর আবার লেখা হয়।</span>
      </label>
    </EditSheet>
  );

  return (
    <div className="mx-auto max-w-4xl space-y-3">
      <Section flush icon="ti-shield-lock" title="নিষেধাজ্ঞা"
        hint={rules.length ? `${active.toLocaleString("bn-BD")}/${rules.length.toLocaleString("bn-BD")}টি চালু` : "AI যা বলবে না বা করবে না"}
        actions={!disabled && (
          <Btn className="h-8" disabled={editing !== null} onClick={() => open(null)}>
            <i className="ti ti-plus" aria-hidden="true" />নিয়ম যোগ করুন
          </Btn>
        )}>
        {editing === "new" && editor}
        {rules.length === 0 && editing !== "new" ? <p className="px-4 py-8 text-center text-sm text-[#98A2B3]">কোনো নিয়ম নেই</p> : (
          <ol className="divide-y divide-[#F2F4F7]">
            {rules.map((rule, index) => (editing === rule.id ? <li key={rule.id}>{editor}</li> : (
              <li key={rule.id} className={`flex gap-3 px-4 py-3.5 motion-safe:transition-colors ${rule.enabled ? "hover:bg-[#FCFCFD]" : "bg-[#F9FAFB]"}`}>
                <Serial n={index + 1} muted={!rule.enabled} />
                <div className="min-w-0 flex-1 space-y-2">
                  <p className={`whitespace-pre-wrap break-words text-[15px] leading-6 sm:text-sm ${rule.enabled ? "text-[#101828]" : "text-[#667085]"}`}>
                    {rule.text || <span className="text-[#98A2B3]">—</span>}
                  </p>
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-1.5">
                    <span className="text-[11px] font-semibold text-[#98A2B3]" title="উত্তরে এই শব্দ থাকলে উত্তর আবার লেখা হয়">ট্রিগার</span>
                    <Chips text={rule.keywords} empty="ট্রিগার নেই" />
                  </div>
                  <div className="flex flex-wrap items-center gap-x-5 gap-y-2 pt-0.5">
                    <span className="flex min-h-[44px] items-center gap-2 text-xs font-semibold text-[#344054] sm:min-h-0"
                      title="অতিথির মেসেজে শব্দটি এলেই AI উত্তর না দিয়ে নিরাপদ মেসেজ পাঠায় ও স্টাফকে জানায়">
                      <Switch disabled={disabled} label="অতিথি লিখলে হ্যান্ডঅফ" checked={rule.handoff_on_guest !== false}
                        onChange={(v) => setRule(rule.id, { handoff_on_guest: v })} />
                      হ্যান্ডঅফ
                    </span>
                    <span className="flex min-h-[44px] items-center gap-2 text-xs font-semibold text-[#344054] sm:min-h-0">
                      <Switch disabled={disabled} label="নিয়ম চালু" checked={rule.enabled} onChange={(v) => setRule(rule.id, { enabled: v })} />
                      {rule.enabled ? "চালু" : "বন্ধ"}
                    </span>
                  </div>
                </div>
                {!disabled && (
                  <div className="flex flex-shrink-0 flex-col gap-1 sm:flex-row sm:items-start">
                    <IconAction icon="ti-pencil" label="নিয়ম সম্পাদনা" disabled={editing !== null} onClick={() => open(rule)} />
                    <IconAction icon="ti-trash" label="নিয়ম মুছুন" danger onClick={() => remove(rule)} />
                  </div>
                )}
              </li>
            )))}
          </ol>
        )}
      </Section>

      <Section flush icon="ti-urgent" title="জরুরি পরিস্থিতি" hint="এই শব্দ এলে AI ছাড়াই যত্নের মেসেজ যায়, কথোপকথন স্টাফের হাতে যায়।"
        actions={emergencyChanged && (
          <Btn variant="outline" className="h-8" onClick={() => setEmergency({ message: defaults.emergency.message, keywords: defaults.emergency.keywords })}>
            <i className="ti ti-restore" aria-hidden="true" />ডিফল্টে ফিরুন
          </Btn>
        )}>
        <SwitchRow disabled={disabled} label="জরুরি শব্দ শনাক্তকরণ" checked={emergency.enabled} onChange={(v) => setEmergency({ enabled: v })} />
        <FieldRow label="শব্দ" hint="কমা দিয়ে আলাদা" htmlFor="ai-emergency-words">
          <textarea id="ai-emergency-words" disabled={disabled} className={`${INPUT} min-h-20`} maxLength={1500} value={emergency.keywords}
            onChange={(e) => setEmergency({ keywords: e.target.value })} />
        </FieldRow>
        <FieldRow label="যত্নের মেসেজ" htmlFor="ai-emergency-message">
          <textarea id="ai-emergency-message" disabled={disabled} className={`${INPUT} min-h-20`} maxLength={800} value={emergency.message}
            onChange={(e) => setEmergency({ message: e.target.value })} />
        </FieldRow>
      </Section>

      <Section flush icon="ti-user-share" title="মানুষের হাতে তুলে দেওয়া">
        <SwitchRow disabled={disabled} label="হিউম্যান হ্যান্ডঅফ" hint="নিষিদ্ধ বিষয়ে নিরাপদ মেসেজ দিয়ে স্টাফকে জানায়।"
          checked={handoff.enabled} onChange={(v) => setHandoff({ enabled: v })} />
        <SwitchRow disabled={disabled} label="হ্যান্ডঅফের পর AI বন্ধ" hint="স্টাফ উত্তর না দেওয়া পর্যন্ত AI চুপ থাকে।"
          checked={handoff.pause_ai} onChange={(v) => setHandoff({ pause_ai: v })} />
        <FieldRow label="নিরাপদ মেসেজ" htmlFor="ai-handoff-message">
          <textarea id="ai-handoff-message" disabled={disabled} className={`${INPUT} min-h-16`} maxLength={500} value={handoff.message}
            onChange={(e) => setHandoff({ message: e.target.value })} />
        </FieldRow>
      </Section>
    </div>
  );
}
