import { useState } from "react";
import { getAiLiveData } from "../../../api/social.js";
import ContactInput from "../../../components/ContactInput.jsx";
import { Badge, Btn, ErrorLine, INPUT, errorText } from "../ui.jsx";
import { FieldRow, Section, Switch, SwitchRow } from "./AiBits.jsx";
import { CHANNELS } from "./socialData.js";


const NUM = `${INPUT} h-9 py-1 tabular-nums`;

// AI এজেন্ট → সোশ্যাল অটো-রিপ্লাই → আচরণ ও মডেল. A stack of setting cards; each row = label left, control right.
// Everything autosaves (SocialAiTab); `disabled` = read-only for people without social.manage.
export default function AiGeneralSettings({ cfg, patch, llm, disabled }) {
  const rag = cfg.rag;
  const setRag = (changes) => patch("rag", { ...rag, ...changes });
  const [live, setLive] = useState(null);
  const [liveError, setLiveError] = useState("");

  async function loadLive() {
    setLiveError("");
    try {
      setLive((await getAiLiveData()).data.text);
    } catch (err) {
      setLiveError(errorText(err));
    }
  }

  return (
    <div className="mx-auto max-w-4xl space-y-3">
      <Section flush icon="ti-robot" title="AI এজেন্ট"
        actions={(
          <span title="API কী ও মডেল: সেটিংস → AI মডেল ও API কী">
            <Badge tone={llm?.configured ? "teal" : "red"}>
              {llm?.configured ? `${llm.provider} · ${llm.model}` : "AI মডেল কনফিগার করা নেই"}
            </Badge>
          </span>
        )}>
        <SwitchRow disabled={disabled} label="সব কথোপকথনে AI চালু" hint="স্টাফ নিজে উত্তর দিলে সেই কথোপকথনে AI থামে।"
          checked={cfg.enabled} onChange={(v) => patch("enabled", v)} />
        <FieldRow label="কোন চ্যানেলে">
          <div className="flex flex-wrap gap-2">
            {CHANNELS.map((c) => {
              const on = Boolean(cfg.channels[c.key]);
              return (
                <label key={c.key}
                  className={`inline-flex h-9 items-center gap-2.5 rounded-lg border px-3 text-sm font-semibold motion-safe:transition-colors motion-safe:duration-150 ${on ? "border-[#C7D7FE] bg-[#F5F8FF] text-[#1D3FA8]" : "border-[#E4E7EC] bg-white text-[#475467]"} ${disabled ? "opacity-60" : "cursor-pointer hover:border-[#B2CCFF]"}`}>
                  {c.icon && <i className={`ti ${c.icon}`} aria-hidden="true" />}
                  {c.label}
                  <Switch checked={on} disabled={disabled} label={`${c.label}-এ AI`}
                    onChange={(v) => patch("channels", { ...cfg.channels, [c.key]: v })} />
                </label>
              );
            })}
          </div>
        </FieldRow>
      </Section>

      <Section flush icon="ti-building" title="প্রতিষ্ঠান ও যোগাযোগ">
        <FieldRow label="প্রতিষ্ঠানের নাম" htmlFor="ai-business">
          <input id="ai-business" disabled={disabled} className={`${INPUT} h-9 py-1`} maxLength={120} value={cfg.business_name}
            onChange={(e) => patch("business_name", e.target.value)} />
        </FieldRow>
        <FieldRow label="যোগাযোগের ফোন" hint="AI শুধু এই নম্বর বলে।">
          <ContactInput kind="helpline" disabled={disabled} className={`${INPUT} h-9 max-w-xs py-1`} maxLength={40} value={cfg.contact_phone}
            onChange={(e) => patch("contact_phone", e.target.value)} placeholder="01XXXXXXXXX" />
        </FieldRow>
        <FieldRow label="উত্তর না পারলে" hint="তখন অতিথি এই মেসেজ পান।" htmlFor="ai-fallback">
          <textarea id="ai-fallback" disabled={disabled} className={`${INPUT} min-h-16`} maxLength={500} value={cfg.fallback_message}
            onChange={(e) => patch("fallback_message", e.target.value)} />
        </FieldRow>
      </Section>

      <Section flush icon="ti-bolt" title="লাইভ তথ্য" hint="দাম, তারিখ, ভেন্যু, লিংক AI শুধু এখান থেকে বলে।"
        actions={<Btn variant="outline" className="h-8" onClick={loadLive} title="নোট সংরক্ষণের পর দেখুন"><i className="ti ti-eye" aria-hidden="true" />AI যা দেখছে</Btn>}>
        <FieldRow label="লাইভ নোট" hint="চালু ইভেন্ট নিজে থেকে যোগ হয়।" htmlFor="ai-live">
          <textarea id="ai-live" disabled={disabled} className={`${INPUT} min-h-28`} maxLength={6000} value={cfg.live_notes}
            onChange={(e) => patch("live_notes", e.target.value)}
            placeholder={"কোয়ান্টাম মেথড কোর্স ফি: সাধারণ ৪৫০০ টাকা, সদস্য ৩০০০ টাকা\nঢাকা ভেন্যু: ধানমন্ডি ... (পরবর্তী ব্যাচ: ...)"} />
        </FieldRow>
        {(liveError || live !== null) && (
          <div className="space-y-2 border-t border-[#F2F4F7] px-4 py-3">
            <ErrorLine>{liveError}</ErrorLine>
            {live !== null && <pre className="max-h-72 overflow-auto whitespace-pre-wrap rounded-lg bg-[#F9FAFB] p-3 text-[11px] text-[#344054]">{live}</pre>}
          </div>
        )}
      </Section>

      {/* 19 Dec 2026 (user: "instruction onek layer e set hoy"): the old prompt editor (not read by the guest agent any
          more) and "অতিরিক্ত নির্দেশনা" are gone — every instruction for the chat AND the comments lives in ONE place */}
      <Section flush icon="ti-message-2-code" title="নির্দেশনা">
        <div className="space-y-2 px-4 py-3.5 text-sm text-[#475467]">
          <p>AI-এর সব নির্দেশ এখন এক জায়গায় — চ্যাট ও পোস্টের কমেন্ট দুটোই সেখান থেকে পড়ে। একই বিষয়ে নতুন নির্দেশ দিলে আগেরটি বদলে যায় (ইতিহাস থাকে)।</p>
          <a href="/admin/agent-actions?tab=social&s=rules" className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[#B2CCFF] bg-[#F5F8FF] px-3 text-sm font-semibold text-[#2554C7] hover:bg-[#EEF4FF] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF]">
            <i className="ti ti-pin" aria-hidden="true" />স্থায়ী নির্দেশ খুলুন
          </a>
        </div>
      </Section>

      <Section flush icon="ti-adjustments-horizontal" title="উন্নত সেটিংস">
        <div className="grid grid-cols-2 divide-[#F2F4F7] md:grid-cols-4 md:divide-x">
          {[
            ["ai-topk", "Q&A সর্বোচ্চ", "১–৮", <input key="k" id="ai-topk" type="number" min={1} max={8} disabled={disabled} className={NUM} value={rag.top_k} onChange={(e) => setRag({ top_k: Number(e.target.value) || 1 })} />],
            ["ai-score", "ন্যূনতম মিল", "০.০২–০.৯৫", <input key="s" id="ai-score" type="number" step="0.01" min={0.02} max={0.95} disabled={disabled} className={NUM} value={rag.min_score} onChange={(e) => setRag({ min_score: Number(e.target.value) || 0.2 })} />],
            ["ai-history", "আগের মেসেজ মনে রাখবে", "০–৩০", <input key="h" id="ai-history" type="number" min={0} max={30} disabled={disabled} className={NUM} value={cfg.history_messages} onChange={(e) => patch("history_messages", Number(e.target.value) || 0)} />],
            ["ai-timeout", "সময়সীমা (সেকেন্ড)", "৫–৬০", <input key="t" id="ai-timeout" type="number" min={5} max={60} disabled={disabled} className={NUM} value={cfg.timeout_seconds} onChange={(e) => patch("timeout_seconds", Number(e.target.value) || 25)} />],
          ].map(([id, label, range, control]) => (
            <div key={id} className="px-4 py-3.5">
              <label htmlFor={id} className="mb-1.5 flex items-baseline justify-between gap-2 text-xs font-semibold text-[#344054]">
                {label}<span className="font-normal text-[#98A2B3]">{range}</span>
              </label>
              {control}
            </div>
          ))}
        </div>
      </Section>
    </div>
  );
}
