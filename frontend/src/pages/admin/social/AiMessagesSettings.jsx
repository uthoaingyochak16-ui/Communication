import { useState } from "react";
import { Btn, INPUT } from "../ui.jsx";
import { FieldRow, Section, SwitchRow } from "./AiBits.jsx";
import { EditSheet, IconAction, Serial, Chips } from "./AiListBits.jsx";

const REACTIONS = ["❤️", "👍", "😊", "🙏"];

// Ready answers (greetings / small talk, no model call), privacy, reactions and the daily AI limit. Saved with the
// rest of the AI settings (autosave in SocialAiTab). The list is shown as plain numbered text; a row is edited in
// place (a bottom sheet on a phone) and written to the settings only on সংরক্ষণ.
export default function AiMessagesSettings({ cfg, patch, defaults, disabled }) {
  const small = cfg.small_talk || { enabled: true, items: [] };
  const items = small.items || [];
  const setSmall = (changes) => patch("small_talk", { ...small, ...changes });
  const emoji = cfg.react?.emoji || "❤️";
  // the row being edited: its index, or "new"; and its draft values
  const [editing, setEditing] = useState(null);
  const [draft, setDraft] = useState({ questions: "", answer: "" });

  const open = (index) => {
    setEditing(index);
    setDraft(index === "new" ? { questions: "", answer: "" } : { questions: items[index].questions || "", answer: items[index].answer || "" });
  };
  const close = () => setEditing(null);
  const save = () => {
    const item = { questions: draft.questions.trim(), answer: draft.answer.trim() };
    setSmall({ items: editing === "new" ? [item, ...items] : items.map((it, i) => (i === editing ? { ...it, ...item } : it)) });
    close();
  };
  const remove = (index) => {
    if (!window.confirm("এই রেডি উত্তরটি মুছবেন?")) return;
    setSmall({ items: items.filter((_, i) => i !== index) });
    if (editing === index) close();
  };
  const canSave = draft.questions.trim() && draft.answer.trim();

  const editor = (
    <EditSheet title={editing === "new" ? "নতুন রেডি উত্তর" : "রেডি উত্তর সম্পাদনা"} onCancel={close} onSave={save} canSave={canSave}>
      <label className="block text-sm font-semibold text-[#101828]">অতিথি লিখলে <span className="font-normal text-[#667085]">(কমা দিয়ে)</span>
        <textarea autoFocus className={`${INPUT} mt-1 min-h-[4.5rem] text-base sm:text-sm`} maxLength={4000} value={draft.questions}
          placeholder="সালাম, আসসালামু আলাইকুম" onChange={(e) => setDraft({ ...draft, questions: e.target.value })} />
      </label>
      <label className="block text-sm font-semibold text-[#101828]">উত্তর
        <textarea className={`${INPUT} mt-1 min-h-[6rem] text-base sm:text-sm`} maxLength={1000} value={draft.answer}
          placeholder="ওয়ালাইকুম আসসালাম" onChange={(e) => setDraft({ ...draft, answer: e.target.value })} />
      </label>
    </EditSheet>
  );

  return (
    <div className="mx-auto max-w-4xl space-y-3">
      <Section flush icon="ti-message-2-check" title="রেডি উত্তর" hint="পুরো মেসেজ হুবহু মিললে AI ছাড়াই এই উত্তর যায়।"
        actions={!disabled && (
          <>
            {defaults?.small_talk?.length > 0 && (
              <Btn variant="ghost" className="h-8" onClick={() => window.confirm("রেডি উত্তরগুলো আগের (ডিফল্ট) তালিকায় ফিরিয়ে নেবেন?") && setSmall({ items: defaults.small_talk })}>
                <i className="ti ti-restore" aria-hidden="true" />ডিফল্ট
              </Btn>
            )}
            <Btn className="h-8" disabled={editing !== null} onClick={() => open("new")}>
              <i className="ti ti-plus" aria-hidden="true" />নতুন
            </Btn>
          </>
        )}>
        <SwitchRow disabled={disabled} label="রেডি উত্তর চালু" hint={`${items.length.toLocaleString("bn-BD")}টি উত্তর`} checked={small.enabled} onChange={(v) => setSmall({ enabled: v })} />
        {editing === "new" && editor}
        {items.length === 0 && editing !== "new" ? (
          <p className="px-4 py-8 text-center text-sm text-[#98A2B3]">কোনো রেডি উত্তর নেই</p>
        ) : (
          <ol className={`divide-y divide-[#F2F4F7] ${small.enabled ? "" : "opacity-60"}`}>
            {items.map((item, index) => (editing === index ? <li key={index}>{editor}</li> : (
              <li key={index} className="flex gap-3 px-4 py-3.5 motion-safe:transition-colors hover:bg-[#FCFCFD]">
                <Serial n={index + 1} />
                <div className="min-w-0 flex-1 space-y-2">
                  <div>
                    <p className="mb-0.5 text-[11px] font-semibold uppercase tracking-wide text-[#98A2B3]">উত্তর</p>
                    <p className="whitespace-pre-wrap break-words text-[15px] font-medium leading-6 text-[#101828] sm:text-sm">
                      {item.answer || <span className="text-[#98A2B3]">—</span>}
                    </p>
                  </div>
                  <div className="rounded-lg bg-[#F9FAFB] px-3 py-2">
                    <p className="mb-0.5 text-[11px] font-semibold uppercase tracking-wide text-[#98A2B3]">অতিথি লিখলে</p>
                    <Chips text={item.questions} empty="কিছু দেওয়া নেই" />
                  </div>
                </div>
                {!disabled && (
                  <div className="flex flex-shrink-0 flex-col gap-1 sm:flex-row sm:items-start">
                    <IconAction icon="ti-pencil" label="সম্পাদনা" disabled={editing !== null} onClick={() => open(index)} />
                    <IconAction icon="ti-trash" label="মুছুন" danger onClick={() => remove(index)} />
                  </div>
                )}
              </li>
            )))}
          </ol>
        )}
      </Section>

      <Section flush icon="ti-heart-handshake" title="গোপনীয়তা ও রিঅ্যাকশন">
        <SwitchRow disabled={disabled} label="নম্বর ও ইমেইল লুকিয়ে AI-কে পাঠান" hint="লিডে নম্বর ঠিকই সংরক্ষিত হয়।"
          checked={cfg.privacy?.mask_contacts} onChange={(v) => patch("privacy", { ...cfg.privacy, mask_contacts: v })} />
        <SwitchRow disabled={disabled} label="ধন্যবাদ / প্রশংসায় রিঅ্যাক্ট দিন" hint="একটি মেসেজে একবারই; Instagram-এ শুধু ❤️।"
          checked={cfg.react?.enabled} onChange={(v) => patch("react", { ...cfg.react, enabled: v })} />
        <FieldRow label="কোন রিঅ্যাকশন">
          <div className={`flex gap-1.5 ${cfg.react?.enabled ? "" : "opacity-60"}`} role="radiogroup" aria-label="কোন রিঅ্যাকশন">
            {REACTIONS.map((e) => (
              <button key={e} type="button" role="radio" aria-checked={emoji === e} aria-label={e} disabled={disabled}
                onClick={() => patch("react", { ...cfg.react, emoji: e })}
                className={`flex h-11 w-11 items-center justify-center rounded-lg border text-lg motion-safe:transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF] sm:h-9 sm:w-9 ${emoji === e ? "border-[#2554C7] bg-[#EEF4FF]" : "border-[#E4E7EC] bg-white hover:border-[#B2CCFF]"}`}>{e}</button>
            ))}
          </div>
        </FieldRow>
      </Section>

      <Section flush icon="ti-coin" title="খরচ নিয়ন্ত্রণ">
        <FieldRow label="দিনে সর্বোচ্চ AI উত্তর" hint="০ = সীমা নেই। রেডি উত্তর গোনা হয় না।" htmlFor="ai-daily-limit">
          <input id="ai-daily-limit" type="number" min={0} max={100000} disabled={disabled} className={`${INPUT} h-11 max-w-[10rem] py-1 text-base tabular-nums sm:h-9 sm:text-sm`}
            value={cfg.daily_limit ?? 0} onChange={(e) => patch("daily_limit", Math.max(0, Number(e.target.value) || 0))}
            title="সীমা পার হলে সেদিন AI আর লেখে না: Q&A-তে ভালো মিল থাকলে সেই উত্তর, না থাকলে «উত্তর দিতে না পারলে» মেসেজ যায়।" />
        </FieldRow>
      </Section>
    </div>
  );
}
