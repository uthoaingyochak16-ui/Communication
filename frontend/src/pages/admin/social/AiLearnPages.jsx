import { useCallback, useEffect, useState } from "react";
import {
  createAiLesson, deleteAiLesson, getAiImprove, getAiLearningSettings, getAiLessonHistory, getAiLessonUsage, getAiLessonsUsage,
  listAiLessons, restoreAiLesson,
  saveAiLearningSettings, teachAiUnansweredProcess, testAiLessons, updateAiLesson,
} from "../../../api/social.js";
import { Badge, Btn, Empty, ErrorLine, INPUT, Modal, errorText } from "../ui.jsx";
import { Section, Segmented, StatTile, Switch, SwitchRow } from "./AiBits.jsx";
import {
  EmptyState, FilterChips, IconAction, LabeledText, Loading, Panel, SearchBox, TeachHeader, TeachLayout, TeachTabs,
} from "./TeachKit.jsx";
import { FOCUS } from "./teachUtil.js";
import { timeLabel } from "./socialData.js";

const bn = (n) => String(n ?? 0).replace(/\d/g, (d) => "০১২৩৪৫৬৭৮৯"[d]);
const dayOf = (iso) => (iso ? String(iso).slice(0, 10) : "");
const MONTHS = ["জানুয়ারি", "ফেব্রুয়ারি", "মার্চ", "এপ্রিল", "মে", "জুন", "জুলাই", "আগস্ট", "সেপ্টেম্বর", "অক্টোবর", "নভেম্বর", "ডিসেম্বর"];
const dayBn = (iso) => { const [y, m, d] = dayOf(iso).split("-"); return y ? `${bn(Number(d))} ${MONTHS[Number(m) - 1]} ${bn(y)}` : ""; };
/** "কার্যকর: … থেকে … পর্যন্ত" (Step 5 validity window; "" = always). */
const windowBn = (item) => (item.valid_from || item.valid_to
  ? `কার্যকর: ${item.valid_from ? `${dayBn(item.valid_from)} থেকে ` : ""}${item.valid_to ? `${dayBn(item.valid_to)} পর্যন্ত` : ""}`.trim() : "");
// 19 Dec 2026: one store for the chat AND the post comments — "দুটোই" is the default
const SCOPE = { all: "চ্যাট ও কমেন্ট দুটোই", inbox: "শুধু চ্যাট (ইনবক্স)", comment: "শুধু পোস্টের কমেন্ট", assistant: "সহকারী (স্টাফদের AI চ্যাট)" };

// What each kind is, in the words staff see.
const KIND = {
  rule: {
    title: "স্থায়ী নির্দেশ", tab: "স্থায়ী নির্দেশ", icon: "ti-pin",
    hint: "প্রতিটি কথোপকথনে AI সব সময় মানবে।",
    add: "নতুন স্থায়ী নির্দেশ", empty: "এখনো কোনো স্থায়ী নির্দেশ নেই।",
  },
  skill: {
    title: "স্কিল", tab: "স্কিল (ধাপে ধাপে কাজ)", icon: "ti-list-numbers",
    hint: "এক লাইনে উত্তর হয় না এমন কাজের ধাপ।",
    add: "নতুন স্কিল শেখান", empty: "এখনো কোনো স্কিল শেখানো হয়নি।",
  },
  lesson: {
    title: "নিয়ম ও সঠিক উত্তর", tab: "নিয়ম ও সঠিক উত্তর", icon: "ti-message-check",
    hint: "অতিথি এটা বললে → এটা বলো / করো। স্টাফের উত্তরও এখানে \"যাচাই বাকি\" হয়ে আসে।",
    add: "নতুন নিয়ম শেখান", empty: "এখনো কোনো নিয়ম শেখানো হয়নি।",
  },
  memory: {
    title: "স্টাফের উত্তর থেকে শেখা", tab: "মেমরি", icon: "ti-brain",
    hint: "যাচাই না করা মেমরি শুধু ইঙ্গিত হিসেবে কাজে লাগে।",
    add: "নিজে একটি মেমরি যোগ করুন", empty: "এখনো কোনো মেমরি জমেনি।",
  },
};
const EMPTY = { situation: "", instruction: "", reply: "", wrong_reply: "", title: "", steps: "", scope: "all", enabled: true };

/** Add / edit a skill, a lesson or a memory. `unansweredId`: teach the process for that unanswered question. */
export function LearnModal({ kind = "lesson", entry, unansweredId, onClose, onSaved }) {
  const [form, setForm] = useState({ ...EMPTY, ...entry, valid_from: dayOf(entry?.valid_from), valid_to: dayOf(entry?.valid_to) });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [similar, setSimilar] = useState(null); // a same-topic entry may exist: replace it or keep both (409)
  const set = (key, value) => setForm((f) => ({ ...f, [key]: value }));
  const isSkill = kind === "skill";
  const isRule = kind === "rule";
  const valid = isRule ? form.instruction.trim().length >= 2 : isSkill
    ? form.title.trim().length >= 2 && form.steps.trim().length >= 2
    : form.situation.trim().length >= 2 && (form.instruction.trim() || form.reply.trim());

  async function save(choice = {}) {
    setBusy(true);
    setError("");
    const body = {
      situation: isRule ? form.instruction.trim().slice(0, 120) : form.situation.trim(), instruction: form.instruction.trim(), reply: form.reply.trim(),
      title: form.title.trim(), steps: form.steps.trim(), scope: form.scope, enabled: form.enabled,
      valid_from: form.valid_from || "", valid_to: form.valid_to || "",
    };
    try {
      let data;
      if (unansweredId) ({ data } = await teachAiUnansweredProcess(unansweredId, body));
      else if (form.id) ({ data } = await updateAiLesson(form.id, body));
      else ({ data } = await createAiLesson({ ...body, kind, ...choice, wrong_reply: form.wrong_reply || "", source_log_id: form.source_log_id || null, source: form.source_log_id ? "log" : "manual" }));
      onSaved(data);
    } catch (err) {
      const detail = err?.response?.data?.detail;
      if (err?.response?.status === 409 && Array.isArray(detail?.similar)) {
        setSimilar(detail.similar); // nothing saved yet: the person decides
      } else {
        setError(typeof detail?.message === "string" ? detail.message : errorText(err));
      }
      setBusy(false);
    }
  }

  return (
    <Modal title={form.id ? "সম্পাদনা" : isSkill ? "কাজের প্রক্রিয়া (স্কিল) শেখান" : kind === "memory" ? "মেমরি যোগ করুন" : "AI-কে শেখান"} onClose={onClose} width="max-w-xl">
      <div className="space-y-4">
        {form.wrong_reply && (
          <div className="rounded-lg bg-[#FFF6E5] p-2.5 text-xs text-[#93370D]"><span className="font-bold">AI আগে যা বলেছিল:</span> {form.wrong_reply}</div>
        )}
        {unansweredId && <div className="rounded-lg bg-[#F9FAFB] p-2.5 text-sm text-[#101828]"><span className="text-xs font-bold text-[#667085]">অতিথির প্রশ্ন:</span> {entry?.question}</div>}
        {isSkill && (
          <label className="block text-[13px] font-semibold text-[#344054]">স্কিলের নাম
            <input className={`${INPUT} mt-1.5`} maxLength={200} placeholder="যেমন: কোর্সে ভর্তি হতে চাইলে" value={form.title} onChange={(e) => set("title", e.target.value)} autoFocus />
          </label>
        )}
        {!isRule && <label className="block text-[13px] font-semibold text-[#344054]">
          {isSkill ? "অতিথি কীভাবে এটা চাইতে পারে (ঐচ্ছিক — খালি রাখলে স্কিলের নামই ধরা হবে)" : kind === "memory" ? "অতিথির প্রশ্ন" : "কোন পরিস্থিতিতে — অতিথি কী লিখলে / কী চাইলে"}
          <span className="mt-0.5 block text-xs font-normal leading-5 text-[#667085]">কয়েক রকম লেখা আলাদা লাইনে বা " / " দিয়ে।</span>
          <textarea className={`${INPUT} mt-1.5 min-h-16`} maxLength={1500} value={form.situation} onChange={(e) => set("situation", e.target.value)} />
        </label>}
        {isSkill && (
          <label className="block text-[13px] font-semibold text-[#344054]">ধাপগুলো — প্রতি লাইনে একটি ধাপ
            <textarea className={`${INPUT} mt-1.5 min-h-32`} placeholder={"অতিথি কোন জেলায় থাকেন জিজ্ঞেস করো\nওই জেলার কোর্সের তারিখ, স্থান ও ফি জানাও\nরেজিস্ট্রেশন লিংক দাও"} maxLength={4000} value={form.steps} onChange={(e) => set("steps", e.target.value)} />
          </label>
        )}
        {kind !== "memory" && (
          <label className="block text-[13px] font-semibold text-[#344054]">{isRule ? "নির্দেশ (AI সব সময় এটি মানবে)" : isSkill ? "বাড়তি নিয়ম (ঐচ্ছিক)" : "AI কী করবে (নির্দেশ)"}
            <textarea className={`${INPUT} mt-1.5 min-h-14`} maxLength={2000} value={form.instruction} onChange={(e) => set("instruction", e.target.value)} />
          </label>
        )}
        {!isRule && <label className="block text-[13px] font-semibold text-[#344054]">{isSkill ? "প্রথম উত্তর (ঐচ্ছিক)" : kind === "memory" ? "উত্তর" : "সঠিক উত্তর (হুবহু এটাই পাঠাবে — ঐচ্ছিক)"}
          {!isSkill && kind !== "memory" && <span className="mt-0.5 block text-xs font-normal leading-5 text-[#667085]">খালি রাখলে AI নির্দেশ মেনে নিজে লিখবে।</span>}
          <textarea className={`${INPUT} mt-1.5 min-h-20`} maxLength={1900} value={form.reply} onChange={(e) => set("reply", e.target.value)} />
        </label>}
        <div className="grid items-end gap-3 sm:grid-cols-[minmax(0,1fr)_auto]">
          <label className="block text-[13px] font-semibold text-[#344054]">কোথায় প্রযোজ্য
            <select className={`${INPUT} mt-1.5 h-10`} value={form.scope} onChange={(e) => set("scope", e.target.value)}>
              {Object.entries(SCOPE).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select>
          </label>
          <div className="flex h-10 items-center justify-between gap-3 rounded-lg border border-[#E4E7EC] px-3 sm:justify-start">
            <span className="text-[13px] font-semibold text-[#344054]">{form.enabled ? "চালু" : "বন্ধ"}</span>
            <Switch checked={form.enabled} label="চালু" onChange={(v) => set("enabled", v)} />
          </div>
        </div>
        <fieldset className="rounded-lg border border-[#E4E7EC] p-3">
          <legend className="px-1 text-[13px] font-semibold text-[#344054]">কার্যকর থাকবে (ঐচ্ছিক)</legend>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="block text-xs font-semibold text-[#475467]">থেকে
              <input type="date" className={`${INPUT} mt-1 h-10`} value={form.valid_from} onChange={(e) => set("valid_from", e.target.value)} />
            </label>
            <label className="block text-xs font-semibold text-[#475467]">পর্যন্ত
              <input type="date" className={`${INPUT} mt-1 h-10`} value={form.valid_to} onChange={(e) => set("valid_to", e.target.value)} />
            </label>
          </div>
          <p className="mt-1.5 text-xs leading-5 text-[#667085]">খালি = সবসময়। এই সময়ের বাইরে AI এটি মানবে না; শেষ তারিখের পর পুরোনো হিসেবে থাকে, মোছে না।</p>
          {(form.valid_from || form.valid_to) && (
            <button type="button" onClick={() => setForm((f) => ({ ...f, valid_from: "", valid_to: "" }))}
              className={`mt-1 text-xs font-semibold text-[#2554C7] underline-offset-2 hover:underline ${FOCUS}`}>সময়সীমা মুছুন</button>
          )}
        </fieldset>
        <ErrorLine>{error}</ErrorLine>
        {similar && (
          <div className="rounded-xl border border-[#FEC84B] bg-[#FFFCF5] p-3" role="alert" data-teach-similar="">
            <p className="text-sm font-semibold text-[#93370D]">একই বিষয়ে আগের নির্দেশ আছে মনে হচ্ছে — নতুনটি পাশে জমালে AI দুটো মিলিয়ে ফেলতে পারে।</p>
            <ul className="mt-2 space-y-2">
              {similar.map((s) => (
                <li key={s.id} className="rounded-lg border border-[#EAECF0] bg-white p-2.5 text-sm">
                  <p className="text-[#344054]"><span className="font-semibold">#{s.id}</span> {s.title || s.text || s.situation}</p>
                  <Btn className="mt-2 min-h-[36px] px-3" disabled={busy} onClick={() => save({ replace_id: s.id })}>এটি বদলে নতুনটি রাখুন</Btn>
                </li>
              ))}
            </ul>
            <button type="button" disabled={busy} onClick={() => save({ keep_both: true })}
              className={`mt-2 text-sm font-semibold text-[#475467] underline-offset-2 hover:underline ${FOCUS}`}>
              না, এটি আলাদা বিষয় — দুটোই রাখুন
            </button>
          </div>
        )}
        <div className="flex flex-col-reverse gap-2 border-t border-[#F2F4F7] pt-3 sm:flex-row sm:justify-end">
          <Btn variant="outline" className="min-h-[40px] px-4" onClick={onClose}>বাতিল</Btn>
          <Btn className="min-h-[40px] px-4" onClick={() => save()} disabled={busy || !valid || Boolean(similar)}>{busy ? "সংরক্ষণ হচ্ছে…" : "শিখিয়ে দিন"}</Btn>
        </div>
      </div>
    </Modal>
  );
}

/** Every version of one taught entry (ai_learning history): what changed, who, when — any version can come back. */
function HistoryModal({ item, onClose, onRestored }) {
  const [rows, setRows] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    getAiLessonHistory(item.id).then(({ data }) => setRows(data)).catch((err) => { setRows([]); setError(errorText(err)); });
  }, [item.id]);
  const ACTION = { create: "তৈরি", update: "বদলানো", delete: "মোছা", restore: "ফেরানো" };
  const textOf = (v) => (v ? v.instruction || v.reply || v.steps || v.title || v.situation || "" : "");
  async function bring(row) {
    try { await restoreAiLesson(item.id, row.id); onRestored(); } catch (err) { setError(errorText(err)); }
  }
  return (
    <Modal title="আগের সংস্করণ" onClose={onClose} width="max-w-xl">
      <ErrorLine>{error}</ErrorLine>
      {rows === null ? <Loading /> : rows.length === 0 ? <p className="text-sm text-[#667085]">এখনো কোনো ইতিহাস নেই (এই পরিবর্তনের আগে বানানো)।</p> : (
        <ol className="space-y-2">
          {rows.map((r) => (
            <li key={r.id} className="rounded-lg border border-[#EAECF0] p-3 text-sm">
              <p className="text-xs text-[#667085]">সংস্করণ {bn(r.version)} · {ACTION[r.action] || r.action}{r.by ? ` · ${r.by}` : ""}{r.at ? ` · ${timeLabel(r.at)}` : ""}</p>
              {r.reason && <p className="mt-0.5 text-xs text-[#98A2B3]">{r.reason}</p>}
              {r.after && <p className="mt-1 whitespace-pre-line text-[#101828]">{textOf(r.after)}</p>}
              {r.before && r.action !== "create" && <p className="mt-1 whitespace-pre-line text-[#98A2B3] line-through">{textOf(r.before)}</p>}
              {(r.before || r.after) && (
                <Btn variant="outline" className="mt-2 min-h-[34px] px-3" onClick={() => bring(r)}>
                  {r.action === "delete" ? "মোছার আগের অবস্থায় ফেরান" : "এই সংস্করণে ফেরান"}
                </Btn>
              )}
            </li>
          ))}
        </ol>
      )}
    </Modal>
  );
}

const KIND_SHORT = { skill: "স্কিল", lesson: "নিয়ম", memory: "মেমরি", rule: "স্থায়ী নির্দেশ" };

/** "মিলিয়ে দেখুন": type like a guest, see which taught entry the AI would use. */
function TryIt() {
  const [text, setText] = useState("");
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  async function run(e) {
    e.preventDefault();
    if (!text.trim()) return;
    setBusy(true);
    try { setResult((await testAiLessons(text.trim())).data); } catch { setResult({ matches: [] }); } finally { setBusy(false); }
  }
  return (
    <Panel icon="ti-flask" title="মিলিয়ে দেখুন" hint="অতিথির মতো একটি মেসেজ লিখুন — শেখানো কোনটি কাজে লাগবে দেখাবে।">
      <form onSubmit={run} className="flex gap-2">
        <input className={`${INPUT} h-10`} aria-label="অতিথির মেসেজ" placeholder="যেমন: ami course korte chai" value={text} onChange={(e) => setText(e.target.value)} />
        <Btn type="submit" className="h-10 flex-shrink-0 px-4" disabled={busy || !text.trim()}>
          {busy ? <i className="ti ti-loader-2 animate-spin" aria-hidden="true" /> : <i className="ti ti-search" aria-hidden="true" />}দেখুন
        </Btn>
      </form>
      {result && (result.matches.length === 0 ? (
        <p className="rounded-lg bg-[#F9FAFB] px-3 py-2 text-[13px] text-[#667085]">কিছু মেলেনি — AI এই মেসেজে শেখানো কিছু ব্যবহার করবে না।</p>
      ) : (
        <ul className="space-y-2" aria-label="মিলে যাওয়া">
          {result.matches.map((m) => (
            <li key={m.id} className="rounded-lg border border-[#EAECF0] px-3 py-2">
              <p className="line-clamp-2 text-[13px] font-medium text-[#101828]">{m.title || m.situation}</p>
              <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                <Badge tone="blue">{KIND_SHORT[m.kind] || m.kind}</Badge>
                <Badge tone={m.id === result.direct_id ? "teal" : "gray"}>{m.id === result.direct_id ? "এই উত্তরই যাবে" : "নির্দেশ হিসেবে"}</Badge>
                <span className="ml-auto text-[11px] tabular-nums text-[#667085]">মিল {m.score}</span>
              </div>
            </li>
          ))}
        </ul>
      ))}
    </Panel>
  );
}

/** One taught entry as a card: what it is (badges) + its switch / buttons on one top row, then the content with its
 *  labels in one column, then how often it was used. */
/** One item's use in the last 14 days (ai_lesson_usage.py): the sentence, then the replies that still went to staff. */
function UsageModal({ item, onClose }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    getAiLessonUsage(item.id).then(({ data: d }) => setData(d)).catch((err) => { setData({}); setError(errorText(err)); });
  }, [item.id]);
  const Rows = ({ rows }) => (
    <ul className="space-y-2">
      {rows.map((r) => (
        <li key={r.log_id} className="rounded-lg border border-[#EAECF0] p-3 text-[13px] leading-5">
          <p className="text-xs text-[#667085]">{r.at}</p>
          <p className="mt-1 text-[#101828]"><b>অতিথি:</b> {r.guest_asked || "—"}</p>
          <p className="mt-0.5 text-[#344054]"><b>AI:</b> {r.ai_replied || "—"}</p>
          <a href={`/admin/social?c=${r.contact}`} className={`mt-1 inline-block text-xs font-bold text-[#2554C7] underline ${FOCUS}`}>কথোপকথন খুলুন</a>
        </li>
      ))}
    </ul>
  );
  return (
    <Modal title="ব্যবহার (গত ১৪ দিন)" onClose={onClose} width="max-w-xl">
      <ErrorLine>{error}</ErrorLine>
      {data === null ? <Loading /> : (
        <div className="space-y-3">
          {data.summary && <p className="text-sm text-[#101828]">{data.summary}</p>}
          {data.failures?.length > 0 && (<><p className="text-xs font-bold text-[#B42318]">তবুও স্টাফে গেছে</p><Rows rows={data.failures} /></>)}
          {data.samples?.length > 0 && (<><p className="text-xs font-bold text-[#067647]">যেখানে কাজে লেগেছে (নমুনা)</p><Rows rows={data.samples} /></>)}
          {data.samples === undefined && data.summary && <p className="text-xs text-[#667085]">অতিথির লেখা দেখতে ইনবক্স দেখার অনুমতি (social.view) লাগে।</p>}
        </div>
      )}
    </Modal>
  );
}

function LearnCard({ item, kind, canEdit, act, onEdit, usage }) {
  const [historyOpen, setHistoryOpen] = useState(false);
  const [usageOpen, setUsageOpen] = useState(false);
  const steps = (item.steps || "").split("\n").map((s) => s.trim()).filter(Boolean);
  const pendingMemory = item.kind === "memory" && item.status !== "active";
  const rows = kind === "rule" ? [] : [
    [item.kind === "memory" ? "অতিথির প্রশ্ন" : "অতিথি বললে", item.situation],
    [kind === "skill" ? "বাড়তি নিয়ম" : "AI করবে", item.instruction],
    ["উত্তর", item.reply],
  ];
  return (
    <li className={`rounded-xl border bg-white p-4 motion-safe:transition-colors motion-safe:duration-150 ${pendingMemory ? "border-[#FEDF89]" : "border-[#E4E7EC]"} ${item.enabled ? "" : "bg-[#FCFCFD]"}`}
      data-testid="learn-item">
      {historyOpen && <HistoryModal item={item} onClose={() => setHistoryOpen(false)} onRestored={() => { setHistoryOpen(false); act(() => Promise.resolve()); }} />}
      {usageOpen && <UsageModal item={item} onClose={() => setUsageOpen(false)} />}
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1">
          {item.title && <h4 className="text-sm font-bold leading-6 text-[#101828]">{item.title}</h4>}
          {kind === "rule" && <p className={`whitespace-pre-line break-words text-sm leading-6 ${item.enabled ? "text-[#101828]" : "text-[#667085]"}`}>{item.instruction}</p>}
          <div className={`flex flex-wrap items-center gap-1.5 ${item.title || kind === "rule" ? "mt-2" : ""}`}>
            <Badge tone="blue">{SCOPE[item.scope] || item.scope}</Badge>
            {item.kind === "memory" && <Badge tone={item.status === "active" ? "teal" : "amber"}>{item.status === "active" ? "যাচাই করা" : "যাচাই বাকি"}</Badge>}
            {item.kind === "lesson" && <Badge tone={item.reply ? "teal" : "gray"}>{item.reply ? "হুবহু উত্তর" : "শুধু নির্দেশ"}</Badge>}
            {item.source === "builtin" && <Badge tone="gray">বিল্ট-ইন</Badge>}
            {item.source === "staff_reply" && <Badge tone="pink">স্টাফের উত্তর</Badge>}
            {item.source === "unanswered" && <Badge tone="pink">উত্তর বাকি প্রশ্ন</Badge>}
            {!item.enabled && <Badge tone="amber">বন্ধ</Badge>}
          </div>
        </div>
        {canEdit && (
          <div className="flex flex-shrink-0 items-center gap-0.5">
            <span className="mr-1 flex items-center" title={item.enabled ? "চালু — বন্ধ করুন" : "বন্ধ — চালু করুন"}>
              <Switch checked={item.enabled} label={item.enabled ? "বন্ধ করুন" : "চালু করুন"}
                onChange={() => act(() => updateAiLesson(item.id, { enabled: !item.enabled }))} />
            </span>
            <IconAction icon="ti-pencil" label="সম্পাদনা" onClick={() => onEdit(item)} />
            <IconAction icon="ti-history" label="আগের সংস্করণ" onClick={() => setHistoryOpen(true)} />
            <IconAction icon="ti-trash" label="মুছুন" tone="red" onClick={() => window.confirm("এটি মুছবেন?") && act(() => deleteAiLesson(item.id))} />
          </div>
        )}
      </div>

      {(rows.some(([, v]) => v) || steps.length > 0) && (
        <div className="mt-3 space-y-2 border-t border-[#F2F4F7] pt-3">
          <LabeledText rows={rows.slice(0, 1)} />
          {steps.length > 0 && (
            <ol className="space-y-1.5 sm:pl-[8.5rem]" aria-label="ধাপগুলো">
              {steps.map((s, i) => (
                <li key={i} className="flex gap-2.5 text-[13px] leading-6 text-[#344054]">
                  <span className="mt-0.5 flex h-5 w-5 flex-shrink-0 items-center justify-center rounded-full bg-[#EEF4FF] text-[11px] font-bold tabular-nums text-[#1D3FA8]">{bn(i + 1)}</span>
                  <span className="min-w-0 break-words">{s}</span>
                </li>
              ))}
            </ol>
          )}
          <LabeledText rows={rows.slice(1)} />
        </div>
      )}

      <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-2 text-xs text-[#667085]">
        {item.window_state === "expired" && <Badge tone="red">মেয়াদ শেষ</Badge>}
        {item.window_state === "future" && <Badge tone="amber">এখনো চালু হয়নি</Badge>}
        {windowBn(item) && <span className="inline-flex items-center gap-1"><i className="ti ti-calendar-time" aria-hidden="true" />{windowBn(item)}</span>}
        <span className="inline-flex items-center gap-1"><i className="ti ti-chart-bar" aria-hidden="true" />{bn(item.hit_count)} বার কাজে লেগেছে</span>
        {usage && (usage.matched > 0 || usage.in_prompt > 0) && (
          <button type="button" onClick={() => setUsageOpen(true)} data-testid="learn-usage"
            className={`inline-flex items-center gap-1 rounded-md px-1 font-semibold underline-offset-2 hover:underline ${usage.failed ? "text-[#B42318]" : "text-[#2554C7]"} ${FOCUS}`}>
            <i className="ti ti-activity" aria-hidden="true" />
            ব্যবহার (১৪ দিন): {usage.matched > 0
              ? `মিলেছে ${bn(usage.matched)} · কাজে লেগেছে ${bn(usage.used)}${usage.failed ? ` · স্টাফে গেছে ${bn(usage.failed)}` : ""}`
              : `${bn(usage.in_prompt)}টি উত্তরে ছিল`}
          </button>
        )}
        <span className="inline-flex items-center gap-1"><i className="ti ti-clock" aria-hidden="true" />{timeLabel(item.updated_at)}</span>
        {canEdit && pendingMemory && (
          <Btn variant="teal" className="ml-auto min-h-[36px]" onClick={() => act(() => updateAiLesson(item.id, { status: "active" }))}>
            <i className="ti ti-check" aria-hidden="true" />ঠিক আছে, যাচাই করলাম
          </Btn>
        )}
      </div>
    </li>
  );
}

const matches = (item, q) => !q || [item.title, item.situation, item.instruction, item.reply, item.steps]
  .some((v) => (v || "").toLowerCase().includes(q));

/** The list of one kind: rule | lesson (+ memory) | skill. `items` come from TeachPage (one load for all tabs). */
export function LearnList({ kind, items, canEdit, reload, onEdit, error, usage }) {
  const [query, setQuery] = useState("");
  const [show, setShow] = useState("all");
  const meta = KIND[kind];
  const q = query.trim().toLowerCase();
  const count = (fn) => (items || []).filter(fn).length;
  const filters = [
    ["all", "সব", items?.length || 0],
    ["on", "চালু", count((x) => x.enabled)],
    ["off", "বন্ধ", count((x) => !x.enabled)],
    ...(kind === "lesson" ? [["pending", "যাচাই বাকি", count((x) => x.kind === "memory" && x.status !== "active")]] : []),
  ];
  const shown = (items || []).filter((x) => matches(x, q) && (show === "all"
    || (show === "on" && x.enabled) || (show === "off" && !x.enabled)
    || (show === "pending" && x.kind === "memory" && x.status !== "active")));

  return (
    <div className="space-y-3">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <FilterChips label="দেখান" items={filters} value={show} onChange={setShow} />
        <SearchBox value={query} onChange={setQuery} placeholder={`${meta.title}-এ খুঁজুন…`} />
      </div>
      <ErrorLine>{error}</ErrorLine>
      {items === null ? <Loading /> : items.length === 0 ? (
        <EmptyState icon={meta.icon} title={meta.empty} text={meta.hint}
          action={canEdit && <Btn className="min-h-[40px] px-4" onClick={() => onEdit({ ...EMPTY, kind })}><i className="ti ti-plus" aria-hidden="true" />{meta.add}</Btn>} />
      ) : shown.length === 0 ? (
        <EmptyState icon="ti-search-off" title="কিছু পাওয়া যায়নি" text="অন্য শব্দে খুঁজুন বা ফিল্টার বদলান।" />
      ) : (
        <ul className="space-y-2.5">
          {shown.map((item) => <LearnCard key={item.id} item={item} kind={kind} canEdit={canEdit} onEdit={onEdit} usage={usage?.[item.id]}
            act={async (fn) => { try { await fn(); reload(); } catch { reload(); } }} />)}
        </ul>
      )}
    </div>
  );
}

const TEACH_TABS = ["rule", "lesson", "skill"];

/** AI-কে শেখানো → নির্দেশ, নিয়ম ও স্কিল: header with what the page does + figures, one tab row, the list on the left,
 *  "মিলিয়ে দেখুন" and the learning switches on the right (below the list on a phone). */
export function TeachPage({ canEdit, initial = "rule" }) {
  const [tab, setTab] = useState(TEACH_TABS.includes(initial) ? initial : "rule");
  const [all, setAll] = useState(null);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState(null);
  const [settings, setSettings] = useState(null);

  const load = useCallback(() => {
    listAiLessons("")
      .then(({ data }) => { setAll(data); setError(""); })
      .catch((err) => { setAll([]); setError(errorText(err)); });
  }, []);
  const [usage, setUsage] = useState(null);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { getAiLearningSettings().then(({ data }) => setSettings(data)).catch(() => {}); }, []);
  useEffect(() => { getAiLessonsUsage(14).then(({ data }) => setUsage(data.usage || {})).catch(() => setUsage({})); }, []);
  const saveSetting = async (patch) => {
    try { setSettings((await saveAiLearningSettings(patch)).data); } catch (err) { setError(errorText(err)); }
  };

  const of = (kind) => (all === null ? null : all
    .filter((x) => (kind === "lesson" ? ["lesson", "memory"] : [kind]).includes(x.kind))
    .sort((a, b) => (a.status === "pending" ? -1 : 0) - (b.status === "pending" ? -1 : 0)));
  const list = all || [];
  const meta = KIND[tab];
  const pending = list.filter((x) => x.kind === "memory" && x.status !== "active").length;

  return (
    <div className="space-y-4">
      <TeachHeader
        actions={(
          <>
            <a href="/admin/agent-actions?tab=social&s=trainer" title="সাধারণ ভাষায় লিখে দিন — AI নিজে ঠিক জায়গায় সেভ করবে"
              className={`inline-flex min-h-[40px] items-center gap-1.5 rounded-lg border border-[#D0D5DD] bg-white px-3 text-xs font-bold text-[#344054] motion-safe:transition-colors hover:border-[#84ADFF] hover:bg-[#EEF4FF] ${FOCUS}`}>
              <i className="ti ti-message-chatbot text-base" aria-hidden="true" />চ্যাটে শেখান
            </a>
            {canEdit && <Btn className="min-h-[40px] px-4" onClick={() => setEditing({ ...EMPTY, kind: tab })}><i className="ti ti-plus text-base" aria-hidden="true" />{meta.add}</Btn>}
          </>
        )}
        stats={all && [
          { label: "মোট শেখানো", value: bn(list.length) },
          { label: "চালু আছে", value: bn(list.filter((x) => x.enabled).length), tone: "text-[#067647]" },
          { label: "যাচাই বাকি", value: bn(pending), tone: pending ? "text-[#B54708]" : undefined },
          { label: "মোট কাজে লেগেছে", value: `${bn(list.reduce((n, x) => n + (x.hit_count || 0), 0))} বার` },
        ]} />

      <TeachTabs label="শেখানোর ধরন" value={tab} onChange={setTab} tabs={TEACH_TABS.map((k) => ({
        key: k, icon: KIND[k].icon, label: KIND[k].tab, count: all === null ? null : of(k).length,
      }))} />

      <TeachLayout
        main={(
          <>
            <p className="text-[13px] leading-5 text-[#475467]"><i className="ti ti-info-circle mr-1 text-[#667085]" aria-hidden="true" />{meta.hint}</p>
            <LearnList key={tab} kind={tab} items={of(tab)} canEdit={canEdit} reload={load} onEdit={setEditing} error={error} usage={usage} />
          </>
        )}
        side={(
          <>
            {tab !== "rule" && <TryIt />}
            {settings && (
              <Panel icon="ti-school" title="স্টাফের উত্তর থেকে শেখা" flush>
                <SwitchRow label="স্টাফের উত্তর থেকে নিজে শিখবে" hint="ইনবক্সে স্টাফের উত্তর 'যাচাই বাকি' মেমরি হয়ে নিয়ম ট্যাবে আসে।"
                  checked={settings.learn_from_staff} disabled={!canEdit} onChange={(v) => saveSetting({ learn_from_staff: v })} />
                <SwitchRow label="যাচাই ছাড়াই নিশ্চিত ধরবে" hint="সাবধানে: ভুল উত্তরও সরাসরি কাজে লাগবে।"
                  checked={settings.auto_approve} disabled={!canEdit || !settings.learn_from_staff} onChange={(v) => saveSetting({ auto_approve: v })} />
              </Panel>
            )}
          </>
        )} />

      {editing && <LearnModal kind={editing.kind || tab} entry={editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); load(); }} />}
    </div>
  );
}

// ── উন্নতির হিসাব ─────────────────────────────────────────────────────────

const MODE_BN = {
  rag: "নলেজ থেকে", general: "AI নিজে লিখেছে", directory: "ঠিকানা / বই / লিংক", schedule: "প্রোগ্রাম", lesson: "শেখানো উত্তর",
  smalltalk: "রেডি উত্তর", workflow: "তথ্য নেওয়া", records: "নিজের রেকর্ড", action: "কাজ", care: "অভিযোগ / স্বাস্থ্য",
  restricted: "গোপন তথ্য — দেয়নি", fallback: "উত্তর জানে না", links: "শুধু লিংক", error: "ত্রুটি", handoff: "স্টাফের হাতে", cancelled: "স্টাফ থামিয়েছেন",
};
const STAT_GRID = "grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4";

/** A ranked list: text left, count right, a thin share bar under each row. */
function RankList({ rows, empty, unit = "বার" }) {
  if (!rows.length) return <p className="px-4 py-6 text-center text-xs text-[#98A2B3]">{empty}</p>;
  const top = Math.max(1, ...rows.map((r) => r.n));
  return (
    <ul className="divide-y divide-[#F2F4F7]">
      {rows.map((r) => (
        <li key={r.id} className="px-4 py-2">
          <div className="flex items-center justify-between gap-3 text-xs">
            <span className="min-w-0 truncate text-[#344054]" title={r.text}>{r.text}</span>
            <span className="flex-shrink-0 font-bold tabular-nums text-[#101828]">{bn(r.n)} {unit}</span>
          </div>
          <div className="mt-1 h-1 overflow-hidden rounded-full bg-[#F2F4F7]">
            <div className={`h-full rounded-full ${r.tone || "bg-[#84ADFF]"}`} style={{ width: `${(r.n / top) * 100}%` }} />
          </div>
        </li>
      ))}
    </ul>
  );
}

export function ImprovePage() {
  const [days, setDays] = useState(30);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    setData(null);
    getAiImprove(days).then((res) => setData(res.data)).catch((err) => setError(errorText(err)));
  }, [days]);

  const toolbar = (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <Segmented label="সময়" value={days} onChange={setDays} items={[7, 30, 90].map((d) => [d, `শেষ ${bn(d)} দিন`])} />
      <a className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[#D0D5DD] bg-white px-3 text-xs font-semibold text-[#344054] motion-safe:transition-colors hover:border-[#84ADFF] hover:bg-[#EEF4FF]" href="/admin/agent-actions?tab=social&s=learn">
        <i className="ti ti-school" aria-hidden="true" />উত্তর বাকি প্রশ্ন<i className="ti ti-arrow-right" aria-hidden="true" />
      </a>
    </div>
  );
  if (!data) {
    return (
      <div className="space-y-3">
        {toolbar}
        {error ? <ErrorLine>{error}</ErrorLine> : <p className="py-8 text-center text-sm text-[#667085]">লোড হচ্ছে…</p>}
      </div>
    );
  }
  const max = Math.max(1, ...data.by_day.map((d) => d.replies));
  const modes = Object.entries(data.modes).sort((a, b) => b[1] - a[1]);
  const modeTotal = Math.max(1, modes.reduce((n, [, v]) => n + v, 0));
  return (
    <div className="space-y-3">
      {toolbar}

      <div className={STAT_GRID}>
        <StatTile icon="ti-message-chatbot" label="মোট উত্তর" value={bn(data.replies)} />
        <StatTile icon="ti-circle-check" label="উত্তর দিতে পেরেছে" tone="teal"
          value={data.answer_rate === null ? "—" : `${bn(data.answer_rate)}%`} note={`${bn(data.answered)}টি`} />
        <StatTile icon="ti-help-circle" label="উত্তর জানত না" tone={data.unknown ? "amber" : "gray"} value={bn(data.unknown)} />
        <StatTile icon="ti-user-share" label="স্টাফকে ডেকেছে" value={bn(data.handoff)} />
        <StatTile icon="ti-refresh" label="নিজে শুধরে আবার লিখেছে" value={bn(data.rewritten)} />
        <StatTile icon="ti-alert-triangle" label="মডেলের ত্রুটি" tone={data.errors ? "red" : "gray"} value={bn(data.errors)} />
        <StatTile icon="ti-thumb-up" label="স্টাফের রায়: ঠিক" tone="teal" value={bn(data.good)} />
        <StatTile icon="ti-thumb-down" label="স্টাফের রায়: ভুল" tone={data.bad ? "red" : "gray"} value={bn(data.bad)} />
      </div>

      <div className="grid gap-3 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <Section icon="ti-chart-bar" title="দিন অনুযায়ী" actions={(
          <span className="flex items-center gap-3 text-[11px] text-[#667085]">
            <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-sm bg-[#12B76A]" />উত্তর দিয়েছে</span>
            <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-sm bg-[#FDB022]" />জানত না</span>
          </span>
        )}>
          {data.by_day.length === 0 ? <Empty>এই সময়ে AI কোনো উত্তর দেয়নি।</Empty> : (
            <div className="flex h-40 items-end gap-1 overflow-x-auto border-b border-[#EAECF0] pb-px">
              {data.by_day.map((d) => (
                <div key={d.day} className="group flex h-full min-w-[14px] flex-1 flex-col items-center justify-end"
                  title={`${d.day}: মোট ${d.replies}, উত্তর ${d.answered}, জানত না ${d.unknown}`}>
                  <div className="flex w-full flex-col justify-end overflow-hidden rounded-t motion-safe:transition-opacity group-hover:opacity-80" style={{ height: `${(d.replies / max) * 100}%` }}>
                    <div className="w-full bg-[#FDB022]" style={{ height: d.replies ? `${(d.unknown / d.replies) * 100}%` : 0 }} />
                    <div className="w-full flex-1 bg-[#12B76A]" />
                  </div>
                </div>
              ))}
            </div>
          )}
          {data.by_day.length > 0 && (
            <div className="flex justify-between text-[10px] tabular-nums text-[#98A2B3]">
              <span>{data.by_day[0].day}</span><span>{data.by_day[data.by_day.length - 1].day}</span>
            </div>
          )}
        </Section>

        <Section icon="ti-route" title="উত্তর কোথা থেকে" flush>
          <RankList empty="এখনো কিছু নেই।" unit="টি"
            rows={modes.map(([mode, n]) => ({ id: mode, text: `${MODE_BN[mode] || mode} · ${bn(Math.round((n / modeTotal) * 100))}%`, n,
              tone: ["fallback", "error"].includes(mode) ? "bg-[#FDB022]" : "bg-[#84ADFF]" }))} />
        </Section>
      </div>

      <Section icon="ti-brain" title="AI-কে যা শেখানো হয়েছে">
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5">
          <StatTile label="স্কিল (প্রক্রিয়া)" value={bn(data.skills)} />
          <StatTile label="নিয়ম / সঠিক উত্তর" value={bn(data.lessons)} />
          <StatTile label="মেমরি" value={bn(data.memory)} note={data.memory_pending ? `${bn(data.memory_pending)}টি যাচাই বাকি` : ""} />
          <StatTile label="নলেজের প্রশ্নোত্তর" value={bn(data.qa_total)} />
          <StatTile label="উত্তর বাকি প্রশ্ন" tone={data.unanswered_open ? "amber" : "gray"} value={bn(data.unanswered_open)}
            note={`${bn(data.unanswered_answered)}টির উত্তর হয়েছে`} />
        </div>
      </Section>

      <div className="grid gap-3 md:grid-cols-2">
        <Section icon="ti-star" title="সবচেয়ে বেশি কাজে লাগা" flush>
          <RankList empty="এখনো কিছু ব্যবহার হয়নি।" rows={data.most_used.map((m) => ({ id: m.id, text: m.title, n: m.hits, tone: "bg-[#12B76A]" }))} />
        </Section>
        <Section icon="ti-help-hexagon" title="বেশি আসা, উত্তর বাকি" flush>
          <RankList empty="কোনো প্রশ্ন বাকি নেই।" rows={data.top_open.map((m) => ({ id: m.id, text: m.text, n: m.count, tone: "bg-[#FDB022]" }))} />
        </Section>
      </div>
    </div>
  );
}
