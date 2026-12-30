import { useCallback, useEffect, useState } from "react";
import { kbTopicDecide, kbTopicDelete, kbTopicEdit, kbTopicRun, kbTopicSettings, kbTopics } from "../../../api/knowledge.js";
import { Badge, Btn, ErrorLine, INPUT, errorText } from "../ui.jsx";
import { SwitchRow } from "./AiBits.jsx";
import {
  EmptyState, Field, LabeledText, Loading, Notice, NumberField, Panel, SearchBox, TeachHeader, TeachTabs, TextArea,
} from "./TeachKit.jsx";
import { FOCUS, bn } from "./teachUtil.js";
import { timeLabel } from "./socialData.js";

// AI-এর টপিক ডকুমেন্ট (AI এজেন্ট → AI-কে শেখানো): a guest asks about a topic our database does not have → the AI writes
// one detailed document on it into ITS OWN topic database (sheet ai_topics) from our data. Its role, character and limits
// are set here first. It never writes guest / personal data or the team's data (topic_docs.py on the server).

const OUTCOME = {
  published: ["teal", "প্রকাশিত"], updated: ["teal", "হালনাগাদ"], review: ["amber", "রিভিউয়ে"], no_data: ["gray", "তথ্য নেই"],
  out_of_scope: ["red", "সীমার বাইরে"], failed: ["red", "হয়নি"], approved: ["teal", "অনুমোদিত"], rejected: ["red", "বাতিল"],
};

function RoleSettings({ s, canApprove, onSave }) {
  const [form, setForm] = useState(s);
  const [busy, setBusy] = useState(false);
  useEffect(() => setForm(s), [s]);
  const off = !canApprove || busy;
  const put = (key) => (v) => setForm({ ...form, [key]: v });
  async function save() {
    setBusy(true);
    try { await onSave(form); } finally { setBusy(false); }
  }
  return (
    <div className="space-y-3">
      <Panel icon="ti-power" title="কাজ চালু / বন্ধ" flush>
        <SwitchRow label="উত্তর-না-জানা বিষয়ে AI নিজে টপিক ডকুমেন্ট লিখবে" hint="প্রতি ১৫ মিনিটে নতুন প্রশ্ন দেখে।"
          checked={Boolean(form.enabled)} disabled={off} onChange={put("enabled")} />
        <SwitchRow label="ডকুমেন্ট না থাকলে উত্তরের আগেই বানাবে" hint="অতিথি ~১০–২০ সেকেন্ড বেশি অপেক্ষা করেন।"
          checked={Boolean(form.build_before_reply)} disabled={off} onChange={put("build_before_reply")} />
        <SwitchRow label="সাধারণ ব্যাখ্যা নিজের জ্ঞান থেকে লিখতে পারবে" hint="ফি / তারিখ / ঠিকানা / নম্বর কখনো নয়।"
          checked={Boolean(form.general_knowledge)} disabled={off} onChange={put("general_knowledge")} />
      </Panel>

      <Panel icon="ti-user-cog" title="ভূমিকা ও লেখার ধরন">
        <TextArea label="ভূমিকা (role)" hint="AI কে, কী কাজ করে" rows={3} value={form.role} disabled={off} onChange={put("role")} />
        <TextArea label="চরিত্র / লেখার ধরন" hint="ভাষা, সুর" rows={2} value={form.character} disabled={off} onChange={put("character")} />
      </Panel>

      <Panel icon="ti-filter" title="বিষয়ের সীমা">
        <div className="grid gap-4 md:grid-cols-2">
          <TextArea label="যে বিষয়ে লিখতে পারবে" hint="প্রতি লাইনে একটি; খালি = কোয়ান্টাম সংক্রান্ত সব" rows={5}
            value={form.allowed_topics} disabled={off} onChange={put("allowed_topics")} />
          <TextArea label="যে বিষয়ে কখনো লিখবে না" hint="প্রতি লাইনে একটি" rows={5}
            value={form.forbidden_topics} disabled={off} onChange={put("forbidden_topics")} />
        </div>
      </Panel>

      <Panel icon="ti-adjustments" title="প্রকাশ ও আকার">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <Field label="প্রকাশ">
            <select value={form.publish} disabled={off} onChange={(e) => put("publish")(e.target.value)} className={`${INPUT} h-10`} aria-label="প্রকাশ">
              <option value="auto">নিজে প্রকাশ (যাচাইহীন কিছু থাকলে রিভিউয়ে)</option>
              <option value="review">সব ডকুমেন্ট অনুমোদনের পর</option>
            </select>
          </Field>
          <NumberField label="সর্বোচ্চ শব্দ" min={150} max={1500} value={form.max_words} disabled={off} unit="শব্দ" onChange={put("max_words")} />
          <NumberField label="একবারে সর্বোচ্চ" min={1} max={20} value={form.max_per_run} disabled={off} unit="টি" onChange={put("max_per_run")} />
        </div>
      </Panel>

      <div className="sticky bottom-0 flex items-center justify-end gap-3 rounded-xl border border-[#E4E7EC] bg-white/95 px-4 py-3 backdrop-blur">
        {canApprove ? (
          <Btn className="min-h-[40px] w-full px-5 sm:w-auto" disabled={busy} onClick={save}>
            <i className="ti ti-device-floppy text-base" aria-hidden="true" />{busy ? "সংরক্ষণ হচ্ছে…" : "ভূমিকা ও সীমা সংরক্ষণ"}
          </Btn>
        ) : <p className="text-xs text-[#667085]">ভূমিকা ও সীমা বদলাতে knowledge.approve অনুমতি লাগে।</p>}
      </div>
    </div>
  );
}

function DocFields({ form, setForm }) {
  const put = (key) => (v) => setForm({ ...form, [key]: v });
  return (
    <div className="space-y-3 rounded-lg border border-[#C7D7FE] bg-[#F5F8FF] p-3">
      <Field label="বিষয়"><input className={`${INPUT} h-10`} value={form.title || ""} onChange={(e) => put("title")(e.target.value)} aria-label="বিষয়" /></Field>
      <TextArea label="সংক্ষেপ" rows={2} value={form.summary} onChange={put("summary")} />
      <TextArea label="বিস্তারিত" rows={6} value={form.details} onChange={put("details")} />
      <TextArea label="প্রশ্ন ও উত্তর" rows={6} value={form.faq} onChange={put("faq")} />
      <Field label="অন্য শব্দ"><input className={`${INPUT} h-10`} value={form.keywords || ""} onChange={(e) => put("keywords")(e.target.value)} aria-label="অন্য শব্দ" /></Field>
    </div>
  );
}

function DocBody({ d }) {
  return (
    <div className="space-y-3 text-[13px] leading-6 text-[#101828]">
      {d.summary && <p className="font-semibold">{d.summary}</p>}
      {d.details && <p className="whitespace-pre-wrap">{d.details}</p>}
      {d.faq && (
        <div className="rounded-lg bg-[#F9FAFB] px-3 py-2.5">
          <p className="text-xs font-bold text-[#667085]">প্রশ্ন ও উত্তর</p>
          <p className="mt-1 whitespace-pre-wrap">{d.faq}</p>
        </div>
      )}
      <LabeledText rows={[["অন্য শব্দ", d.keywords], ["উৎস", d.sources && <span key="src" className="break-all text-[#475467]">{d.sources}</span>]]} />
    </div>
  );
}

function Waiting({ item, canApprove, onDone }) {
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState(item.doc);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function decide(approve) {
    setBusy(true); setError("");
    try { await kbTopicDecide(item.key, { approve, ...(editing ? form : {}) }); onDone(approve ? "প্রকাশিত — AI এখন থেকে এটি ব্যবহার করবে।" : "বাতিল হয়েছে।"); }
    catch (err) { setError(errorText(err)); setBusy(false); }
  }
  return (
    <li className="rounded-xl border border-[#FEDF89] bg-white" data-testid="topic-waiting">
      <div className="border-b border-[#FEF0C7] px-4 py-3">
        <div className="flex flex-wrap items-center gap-1.5">
          <Badge tone="amber">রিভিউ বাকি</Badge>
          {item.row_id && <Badge tone="gray">আগের ডকুমেন্টের হালনাগাদ</Badge>}
          <span className="ml-auto text-xs text-[#667085]">{timeLabel(item.at)}</span>
        </div>
        <h4 className="mt-2 text-sm font-bold leading-6 text-[#101828]">{item.doc.title}</h4>
      </div>
      <div className="space-y-3 px-4 py-4">
        <div className="rounded-lg bg-[#FFFAEB] px-3 py-2.5">
          <LabeledText rows={[
            ["কেন অপেক্ষায়", <span key="w" className="text-[#B54708]">{item.why}</span>],
            ["অতিথির প্রশ্ন", (item.questions || []).slice(0, 3).join(" · ")],
            ["AI-এর নিজের ব্যাখ্যা", item.general_parts],
          ]} />
        </div>
        {editing ? <DocFields form={form} setForm={setForm} /> : <DocBody d={item.doc} />}
        <ErrorLine>{error}</ErrorLine>
      </div>
      {canApprove && (
        <div className="flex flex-col-reverse gap-2 border-t border-[#F2F4F7] px-4 py-3 sm:flex-row sm:justify-end">
          <Btn variant="danger" className="min-h-[40px] px-4" disabled={busy} onClick={() => decide(false)}><i className="ti ti-x text-base" aria-hidden="true" />বাতিল</Btn>
          {!editing && <Btn variant="outline" className="min-h-[40px] px-4" disabled={busy} onClick={() => setEditing(true)}><i className="ti ti-pencil text-base" aria-hidden="true" />সম্পাদনা</Btn>}
          <Btn className="min-h-[40px] px-4" disabled={busy} onClick={() => decide(true)}><i className="ti ti-check text-base" aria-hidden="true" />{editing ? "সম্পাদনা করে প্রকাশ" : "প্রকাশ"}</Btn>
        </div>
      )}
    </li>
  );
}

function Published({ d, canEdit, onDone }) {
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState(d);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => setForm(d), [d]);
  async function save() {
    setBusy(true); setError("");
    try { await kbTopicEdit(d.row_id, { title: form.title, summary: form.summary, details: form.details, faq: form.faq, keywords: form.keywords }); setEditing(false); onDone("সংরক্ষণ হয়েছে — AI এই ডকুমেন্ট আর নিজে বদলাবে না।"); }
    catch (err) { setError(errorText(err)); }
    setBusy(false);
  }
  async function remove() {
    if (!window.confirm(`“${d.title}” সরাবেন? AI এই বিষয়ে আর ডকুমেন্ট লিখবে না (শিট পাতা থেকে ফিরিয়ে আনা যায়)।`)) return;
    setBusy(true);
    try { await kbTopicDelete(d.row_id); onDone("সরানো হয়েছে।"); } catch (err) { setError(errorText(err)); setBusy(false); }
  }
  return (
    <li className={`rounded-xl border bg-white motion-safe:transition-colors motion-safe:duration-150 ${open ? "border-[#B2CCFF]" : "border-[#E4E7EC] hover:border-[#D0D5DD]"}`} data-testid="topic-doc">
      <button type="button" className={`flex w-full items-start gap-3 px-4 py-3 text-left ${FOCUS} rounded-xl`} onClick={() => setOpen(!open)} aria-expanded={open}>
        <span className="mt-0.5 flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-lg bg-[#EEF4FF] text-[#2554C7]" aria-hidden="true">
          <i className="ti ti-file-text text-base" />
        </span>
        <span className="min-w-0 flex-1">
          <span className="block text-sm font-bold leading-6 text-[#101828]">{d.title}</span>
          {!open && d.summary && <span className="mt-0.5 line-clamp-2 block text-[13px] leading-5 text-[#475467]">{d.summary}</span>}
          <span className="mt-1.5 flex flex-wrap items-center gap-1.5">
            <Badge tone={d.by_person ? "blue" : "teal"}>{d.by_person ? "মানুষ সম্পাদনা করেছেন" : "AI-এর লেখা"}</Badge>
            <span className="text-xs text-[#667085]">{timeLabel(d.updated_at)}</span>
          </span>
        </span>
        <i className={`ti ${open ? "ti-chevron-up" : "ti-chevron-down"} mt-1.5 text-lg text-[#667085]`} aria-hidden="true" />
      </button>
      {open && (
        <div className="space-y-3 border-t border-[#F2F4F7] px-4 py-4 sm:pl-[3.75rem]">
          {editing ? <DocFields form={form} setForm={setForm} /> : <DocBody d={d} />}
          <ErrorLine>{error}</ErrorLine>
          {canEdit && (
            <div className="flex flex-col-reverse gap-2 pt-1 sm:flex-row sm:justify-end">
              {editing ? (
                <>
                  <Btn variant="outline" className="min-h-[40px] px-4" disabled={busy} onClick={() => setEditing(false)}>ফিরে যান</Btn>
                  <Btn className="min-h-[40px] px-4" disabled={busy} onClick={save}><i className="ti ti-device-floppy text-base" aria-hidden="true" />সংরক্ষণ</Btn>
                </>
              ) : (
                <>
                  <Btn variant="danger" className="min-h-[40px] px-4" disabled={busy} onClick={remove}><i className="ti ti-trash text-base" aria-hidden="true" />সরান</Btn>
                  <Btn variant="outline" className="min-h-[40px] px-4" disabled={busy} onClick={() => setEditing(true)}><i className="ti ti-pencil text-base" aria-hidden="true" />সম্পাদনা</Btn>
                </>
              )}
            </div>
          )}
        </div>
      )}
    </li>
  );
}

export default function AiTopicDocs({ perms }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [tab, setTab] = useState("");
  const [query, setQuery] = useState("");
  const load = useCallback(() => kbTopics().then(({ data: d }) => setData(d)).catch((err) => setError(errorText(err))), []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!data?.running) return undefined;
    const t = setTimeout(load, 4000);
    return () => clearTimeout(t);
  }, [data, load]);
  const done = (msg) => { setNote(msg); load(); };

  async function run() {
    setError(""); setNote("");
    try { await kbTopicRun(); setNote("AI লিখছে — শেষ হলে নিচে দেখাবে।"); load(); } catch (err) { setError(errorText(err)); }
  }
  async function saveSettings(form) {
    setError(""); setNote("");
    try { await kbTopicSettings(form); done("ভূমিকা ও সীমা সংরক্ষণ হয়েছে।"); } catch (err) { setError(errorText(err)); }
  }

  const last = data?.last_result || {};
  const queue = data?.queue || [];
  const docs = data?.docs || [];
  const log = data?.log || [];
  const current = tab || (queue.length ? "review" : "docs");
  const q = query.trim().toLowerCase();
  const shownDocs = docs.filter((d) => !q || [d.title, d.summary, d.keywords].some((v) => (v || "").toLowerCase().includes(q)));

  return (
    <div className="space-y-4">
      <TeachHeader
        actions={perms.edit && (
          <Btn className="min-h-[40px] px-4" onClick={run} disabled={data?.running}>
            <i className={`ti text-base ${data?.running ? "ti-loader-2 animate-spin" : "ti-pencil-bolt"}`} aria-hidden="true" />{data?.running ? "AI লিখছে…" : "এখনই লিখুন"}
          </Btn>
        )}
        stats={data && [
          { label: "শেষবার", value: data.last_run ? timeLabel(data.last_run) : "এখনো হয়নি" },
          { label: "বিষয় দেখেছে", value: bn(last.tried) },
          { label: "প্রকাশ / হালনাগাদ", value: `${bn(last.published)} / ${bn(last.updated)}`, tone: "text-[#067647]" },
          { label: "তথ্য নেই / সীমার বাইরে", value: `${bn(last.no_data)} / ${bn(last.out_of_scope)}`, tone: (last.no_data || last.out_of_scope) ? "text-[#B54708]" : undefined },
        ]}>
        {last.error && <p className="mt-3 rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs font-semibold text-[#B42318]">শেষবার সমস্যা: {last.error}</p>}
      </TeachHeader>
      <Notice>{note}</Notice>
      <ErrorLine>{error}</ErrorLine>

      <TeachTabs label="টপিক ডকুমেন্ট" value={current} onChange={setTab} tabs={[
        { key: "docs", icon: "ti-database", label: "টপিক ডেটাবেস", count: data ? docs.length : null },
        { key: "review", icon: "ti-clock", label: "রিভিউ বাকি", count: data ? queue.length : null },
        { key: "log", icon: "ti-history", label: "AI কী কী দেখেছে", count: data ? log.length : null },
        { key: "settings", icon: "ti-settings", label: "ভূমিকা ও সীমা" },
      ]} />

      {!data ? (!error && <Loading />) : current === "settings" ? (
        <RoleSettings s={data.settings} canApprove={perms.approve} onSave={saveSettings} />
      ) : current === "review" ? (
        queue.length === 0 ? <EmptyState icon="ti-mood-check" title="রিভিউয়ের জন্য কোনো ডকুমেন্ট নেই" text="যাচাইহীন কিছু থাকলে বা প্রকাশ 'অনুমোদনের পর' হলে ডকুমেন্ট এখানে অপেক্ষা করে।" /> : (
          <ul className="space-y-3">{queue.map((item) => <Waiting key={item.key} item={item} canApprove={perms.approve} onDone={done} />)}</ul>
        )
      ) : current === "log" ? (
        log.length === 0 ? <EmptyState icon="ti-history" title="এখনো কিছু দেখেনি" /> : (
          <Panel flush>
            <ul className="divide-y divide-[#F2F4F7]">
              {log.map((l, i) => {
                const [tone, label] = OUTCOME[l.outcome] || ["gray", l.outcome];
                return (
                  <li key={`${l.at}-${i}`} className="grid gap-x-3 gap-y-1 px-4 py-3 sm:grid-cols-[7rem_minmax(0,1fr)_auto] sm:items-start">
                    <span><Badge tone={tone}>{label}</Badge></span>
                    <div className="min-w-0 text-[13px] leading-5">
                      <p className="font-semibold text-[#101828]">{l.topic || "—"}</p>
                      {l.question && <p className="mt-0.5 break-words text-[#667085]">{l.question}</p>}
                      {l.why && <p className="mt-0.5 text-[#B54708]">{l.why}</p>}
                    </div>
                    <span className="text-xs text-[#667085] sm:text-right">{timeLabel(l.at)}</span>
                  </li>
                );
              })}
            </ul>
          </Panel>
        )
      ) : docs.length === 0 ? (
        <EmptyState icon="ti-file-off" title="এখনো কোনো ডকুমেন্ট নেই" text="AI উত্তর না জানা প্রশ্ন পেলে এখানে ডকুমেন্ট লিখবে। এখনই লেখাতে উপরের বোতাম চাপুন।" />
      ) : (
        <div className="space-y-3">
          <div className="flex justify-end"><SearchBox value={query} onChange={setQuery} placeholder="ডকুমেন্টে খুঁজুন…" /></div>
          {shownDocs.length === 0 ? <EmptyState icon="ti-search-off" title="কিছু পাওয়া যায়নি" text="অন্য শব্দে খুঁজুন।" /> : (
            <ul className="space-y-2.5">{shownDocs.map((d) => <Published key={d.row_id} d={d} canEdit={perms.edit} onDone={done} />)}</ul>
          )}
        </div>
      )}
    </div>
  );
}
