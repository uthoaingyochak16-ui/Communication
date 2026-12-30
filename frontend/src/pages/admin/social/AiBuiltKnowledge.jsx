import { useCallback, useEffect, useState } from "react";
import { kbBuilder, kbBuilderDecide, kbBuilderRun, kbBuilderSettings } from "../../../api/knowledge.js";
import { Badge, Btn, ErrorLine, INPUT, errorText } from "../ui.jsx";
import { SwitchRow } from "./AiBits.jsx";
import {
  EmptyState, Field, Loading, Notice, NumberField, Panel, TeachHeader, TeachLayout, TeachTabs,
} from "./TeachKit.jsx";
import { bn } from "./teachUtil.js";
import { timeLabel } from "./socialData.js";

// AI-এর বানানো নলেজ (AI এজেন্ট → AI-কে শেখানো): the AI drafts knowledge entries from NEW topics (questions it could not
// answer) and REPEATED ones (asked again and again), from how staff answered and our data. Nothing is used by the
// agent before a person approves it here (knowledge_builder.py on the server).
// Layout (18 Dec 2026, user: alignment / UX): header + figures, drafts on the left, settings on the right.

const STATUS_TABS = [
  { key: "pending", label: "রিভিউ বাকি", icon: "ti-clock" },
  { key: "approved", label: "অনুমোদিত", icon: "ti-circle-check" },
  { key: "rejected", label: "বাতিল", icon: "ti-circle-x" },
];

function Settings({ s, canApprove, onSave, busy }) {
  const [form, setForm] = useState(s);
  useEffect(() => setForm(s), [s]);
  const off = !canApprove || busy;
  const num = (key, label, min, max, unit) => (
    <NumberField label={label} value={form[key]} min={min} max={max} unit={unit} disabled={off}
      onChange={(v) => setForm({ ...form, [key]: v })} />
  );
  return (
    <Panel icon="ti-settings" title="কীভাবে খুঁজবে" flush>
      <SwitchRow label="নিজে নলেজ বানাবে" hint="নতুন / বারবার আসা প্রশ্ন খুঁজে খসড়া লিখবে।"
        checked={Boolean(form.enabled)} disabled={off} onChange={(v) => setForm({ ...form, enabled: v })} />
      <div className="grid grid-cols-2 gap-3 px-4 py-4">
        {num("every_hours", "কত পরপর খুঁজবে", 1, 168, "ঘণ্টা")}
        {num("days", "কত দিনের প্রশ্ন", 1, 180, "দিন")}
        {num("min_repeats", "বারবার আসা ধরবে", 2, 50, "বার")}
        {num("max_per_run", "একবারে সর্বোচ্চ", 1, 30, "টি")}
      </div>
      <div className="border-t border-[#F2F4F7] px-4 py-3">
        {canApprove ? (
          <Btn variant="outline" className="min-h-[40px] w-full" disabled={busy} onClick={() => onSave(form)}>
            <i className="ti ti-device-floppy text-base" aria-hidden="true" />{busy ? "সংরক্ষণ হচ্ছে…" : "সংরক্ষণ"}
          </Btn>
        ) : <p className="text-xs text-[#667085]">বদলাতে knowledge.approve অনুমতি লাগে।</p>}
      </div>
    </Panel>
  );
}

function AnswerBox({ tone, label, children }) {
  const look = tone === "old" ? "border-[#FECDCA] bg-[#FEF3F2]" : "border-[#ABEFC6] bg-[#F6FEF9]";
  const head = tone === "old" ? "text-[#B42318]" : "text-[#067647]";
  return (
    <div className={`rounded-lg border px-3 py-2.5 ${look}`}>
      <p className={`text-xs font-bold ${head}`}>{label}</p>
      <div className="mt-1 text-[13px] leading-6 text-[#101828]">{children}</div>
    </div>
  );
}

function Draft({ item, canApprove, onDecide }) {
  const entry = item.entry || {};
  const proposal = entry.proposal || {};
  const shown = item.kind === "change" ? { ...entry, ...proposal } : entry;
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState({ question: shown.question || "", answer: shown.answer || "", keywords: shown.keywords || "", category: shown.category || "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const pending = item.status === "pending";
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value });

  async function decide(approve, withEdits) {
    setBusy(true);
    setError("");
    try {
      await onDecide(item.qa_id, { approve, ...(withEdits ? form : {}) });
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  return (
    <li className="rounded-xl border border-[#E4E7EC] bg-white" data-testid="ai-draft">
      <div className="flex flex-wrap items-center gap-1.5 border-b border-[#F2F4F7] px-4 py-3">
        <Badge tone={item.kind === "change" ? "amber" : "blue"}>{item.kind === "change" ? "পুরনো উত্তর বদল" : "নতুন নলেজ"}</Badge>
        {item.new_topic && <Badge tone="pink">AI উত্তর জানত না</Badge>}
        <Badge tone="gray">{bn(item.count)} বার জিজ্ঞেস</Badge>
        {(item.sources || []).map((s) => <Badge key={s} tone="teal">{s}</Badge>)}
        {item.status === "approved" && <Badge tone="teal">অনুমোদিত{item.edited ? " (সম্পাদনা করে)" : ""}</Badge>}
        {item.status === "rejected" && <Badge tone="red">বাতিল</Badge>}
        <span className="ml-auto text-xs text-[#667085]">{timeLabel(item.at)}</span>
      </div>

      <div className="space-y-3 px-4 py-4">
        {(item.samples || []).length > 0 && (
          <div>
            <p className="text-xs font-semibold text-[#667085]">অতিথিরা যেভাবে জিজ্ঞেস করেছেন</p>
            <ul className="mt-1.5 flex flex-wrap gap-1.5">
              {item.samples.slice(0, 4).map((s) => (
                <li key={s} className="max-w-full break-words rounded-lg bg-[#F2F4F7] px-2.5 py-1 text-[13px] text-[#344054]">{s}</li>
              ))}
            </ul>
          </div>
        )}

        {item.kind === "change" && item.old && (
          <AnswerBox tone="old" label="এখনকার উত্তর (অনুমোদনের আগ পর্যন্ত এটিই চলবে)">
            <p className="whitespace-pre-wrap">{item.old.answer}</p>
          </AnswerBox>
        )}

        {editing ? (
          <div className="space-y-3 rounded-lg border border-[#C7D7FE] bg-[#F5F8FF] p-3">
            <Field label="প্রশ্ন"><input className={`${INPUT} h-10`} value={form.question} onChange={set("question")} aria-label="প্রশ্ন" /></Field>
            <Field label="উত্তর"><textarea className={`${INPUT} min-h-28 leading-6`} value={form.answer} onChange={set("answer")} aria-label="উত্তর" /></Field>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="অন্য শব্দ / বানান" hint="কমা দিয়ে আলাদা"><input className={`${INPUT} h-10`} value={form.keywords} onChange={set("keywords")} aria-label="অন্য শব্দ" /></Field>
              <Field label="বিভাগ"><input className={`${INPUT} h-10`} value={form.category} onChange={set("category")} aria-label="বিভাগ" /></Field>
            </div>
          </div>
        ) : (
          <AnswerBox tone="new" label={item.kind === "change" ? "AI-এর প্রস্তাবিত নতুন উত্তর" : "AI-এর বানানো উত্তর"}>
            <p className="font-semibold">{shown.question}</p>
            <p className="mt-1 whitespace-pre-wrap">{shown.answer}</p>
            {shown.keywords && <p className="mt-1.5 text-xs text-[#667085]">অন্য শব্দ: {shown.keywords}</p>}
          </AnswerBox>
        )}

        {(item.why || item.missing || (pending && item.unverified?.length > 0)) && (
          <ul className="space-y-1 text-[13px] leading-5">
            {item.why && <li className="flex gap-2 text-[#475467]"><i className="ti ti-info-circle mt-0.5 flex-shrink-0" aria-hidden="true" /><span>{item.why}</span></li>}
            {item.missing && <li className="flex gap-2 text-[#B54708]"><i className="ti ti-help-circle mt-0.5 flex-shrink-0" aria-hidden="true" /><span>তথ্যে নেই: {item.missing}</span></li>}
            {pending && item.unverified?.length > 0 && (
              <li className="flex gap-2 font-semibold text-[#B42318]"><i className="ti ti-alert-triangle mt-0.5 flex-shrink-0" aria-hidden="true" />
                <span>যাচাইহীন (প্রমাণে পাওয়া যায়নি — মিলিয়ে নিন): {item.unverified.join(", ")}</span></li>
            )}
          </ul>
        )}
        <ErrorLine>{error}</ErrorLine>
      </div>

      {pending && (canApprove ? (
        <div className="flex flex-col-reverse gap-2 border-t border-[#F2F4F7] px-4 py-3 sm:flex-row sm:justify-end">
          {editing ? (
            <>
              <Btn variant="outline" className="min-h-[40px] px-4" disabled={busy} onClick={() => setEditing(false)}>ফিরে যান</Btn>
              <Btn className="min-h-[40px] px-4" disabled={busy || !form.answer.trim()} onClick={() => decide(true, true)}><i className="ti ti-check text-base" aria-hidden="true" />সম্পাদনা করে অনুমোদন</Btn>
            </>
          ) : (
            <>
              <Btn variant="danger" className="min-h-[40px] px-4" disabled={busy} onClick={() => decide(false, false)}><i className="ti ti-x text-base" aria-hidden="true" />বাতিল</Btn>
              <Btn variant="outline" className="min-h-[40px] px-4" disabled={busy} onClick={() => setEditing(true)}><i className="ti ti-pencil text-base" aria-hidden="true" />সম্পাদনা</Btn>
              <Btn className="min-h-[40px] px-4" disabled={busy} onClick={() => decide(true, false)}><i className="ti ti-check text-base" aria-hidden="true" />অনুমোদন</Btn>
            </>
          )}
        </div>
      ) : <p className="border-t border-[#F2F4F7] px-4 py-3 text-xs text-[#667085]">অনুমোদন / বাতিল করতে knowledge.approve অনুমতি লাগে।</p>)}
    </li>
  );
}

export default function AiBuiltKnowledge({ perms }) {
  const [status, setStatus] = useState("pending");
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => kbBuilder(status).then(({ data: d }) => setData(d)).catch((err) => setError(errorText(err))), [status]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {  // while the AI is looking, check again every few seconds
    if (!data?.running) return undefined;
    const t = setTimeout(load, 4000);
    return () => clearTimeout(t);
  }, [data, load]);

  async function run() {
    setError(""); setNote("");
    try {
      await kbBuilderRun();
      setNote("AI খুঁজছে — নতুন খসড়া এলে নিচে দেখাবে।");
      load();
    } catch (err) { setError(errorText(err)); }
  }
  async function saveSettings(form) {
    setBusy(true); setError(""); setNote("");
    try {
      await kbBuilderSettings({ enabled: form.enabled, every_hours: form.every_hours, min_repeats: form.min_repeats, max_per_run: form.max_per_run, days: form.days });
      setNote("সংরক্ষণ হয়েছে।");
      load();
    } catch (err) { setError(errorText(err)); }
    setBusy(false);
  }
  async function decide(id, body) {
    await kbBuilderDecide(id, body);
    setNote(body.approve ? "অনুমোদিত — AI এখন থেকে এটি ব্যবহার করবে।" : "বাতিল হয়েছে — AI এটি ব্যবহার করবে না।");
    load();
  }

  const s = data?.settings;
  const last = s?.last_result || {};
  return (
    <div className="space-y-4">
      <TeachHeader
        actions={perms.edit && (
          <Btn className="min-h-[40px] px-4" onClick={run} disabled={data?.running}>
            <i className={`ti text-base ${data?.running ? "ti-loader-2 animate-spin" : "ti-search"}`} aria-hidden="true" />{data?.running ? "AI খুঁজছে…" : "এখনই খুঁজুন"}
          </Btn>
        )}
        stats={s && [
          { label: "শেষবার খুঁজেছে", value: s.last_run ? timeLabel(s.last_run) : "এখনো হয়নি" },
          { label: "বিষয় পেয়েছে", value: bn(last.topics) },
          { label: "খসড়া (নতুন / বদল)", value: `${bn(last.new)} / ${bn(last.change)}` },
          { label: "তথ্য পাওয়া যায়নি", value: bn(last.no_data), tone: last.no_data ? "text-[#B54708]" : undefined },
        ]}>
        {last.error && <p className="mt-3 rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs font-semibold text-[#B42318]">শেষবার সমস্যা: {last.error}</p>}
      </TeachHeader>
      <Notice>{note}</Notice>
      <ErrorLine>{error}</ErrorLine>

      <TeachLayout
        main={(
          <>
            <TeachTabs label="খসড়ার অবস্থা" value={status} onChange={(k) => { setData((d) => d && { ...d, items: null }); setStatus(k); }}
              tabs={STATUS_TABS.map((t) => ({ ...t, count: data?.counts?.[t.key] ?? null }))} />
            {!data || !data.items ? (!error && <Loading />) : data.items.length === 0 ? (
              <EmptyState icon={status === "pending" ? "ti-mood-check" : "ti-inbox"}
                title={status === "pending" ? "রিভিউয়ের জন্য কোনো খসড়া নেই" : "এখানে কিছু নেই"}
                text={status === "pending" ? "AI নতুন খসড়া বানালে এখানে আসবে। এখনই খুঁজতে উপরের বোতাম চাপুন।" : ""} />
            ) : (
              <ul className="space-y-3">
                {data.items.map((item) => <Draft key={`${item.qa_id}-${item.at}`} item={item} canApprove={perms.approve} onDecide={decide} />)}
              </ul>
            )}
          </>
        )}
        side={s ? <Settings s={s} canApprove={perms.approve} onSave={saveSettings} busy={busy} /> : null} />
    </div>
  );
}
