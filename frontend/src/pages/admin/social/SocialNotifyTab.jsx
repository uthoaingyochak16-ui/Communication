import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  addNotifyRequest, checkNotifyTopic, createNotifyTopic, getNotifySettings, listNotifyRequests, listNotifyTopics,
  listSocialContacts, notifyRequestAction, saveNotifySettings, shareNotifyTopic, updateNotifyTopic,
} from "../../../api/social.js";
import { formatDateTime } from "../../../utils/format.js";
import { Badge, Btn, Empty, ErrorLine, INPUT, errorText } from "../ui.jsx";
import { PopCard, Switch } from "./leadParts.jsx";
import { Segmented } from "./compactControls.jsx";
import OptinCard from "./OptinCard.jsx";

// Social Inbox → জানানোর তালিকা: guests who asked to be told later about something the AI could not answer then.
// One list per topic. The AI adds guests and looks for updates; staff add by hand, send the update, press সম্পন্ন.
const STATUS = {
  waiting: { label: "অপেক্ষায়", tone: "amber" },
  notified: { label: "জানানো হয়েছে", tone: "blue" },
  done: { label: "সম্পন্ন", tone: "teal" },
};
const SOURCE = { qa: "নলেজের প্রশ্নোত্তর", sheet: "নলেজ শিট", staff: "স্টাফ লিখেছেন" };

function SettingsCard({ settings, onChange, onOpenOptin, optinOpen }) {
  const [helpOpen, setHelpOpen] = useState(false);
  const ro = !settings?.can_manage;
  const set = (key) => (value) => !ro && onChange({ [key]: value });
  return (
    <>
      <div className="rounded-xl border border-[#EAECF0] bg-[#FCFCFD] p-3">
        <div className="flex items-start justify-between gap-3">
          {settings ? (
            <div className="flex flex-wrap gap-x-5 gap-y-2">
              <Switch checked={settings.ai_add} onChange={set("ai_add")} label="AI নিজে তালিকায় যোগ করবে" />
              <Switch checked={settings.auto_check} onChange={set("auto_check")} label="AI নিজে আপডেট খুঁজবে" />
              <Switch checked={settings.auto_share} onChange={set("auto_share")} label="AI নিজে অতিথিকে জানাবে" />
            </div>
          ) : <span className="text-xs text-[#667085]">সেটিংস লোড হচ্ছে…</span>}
          <div className="flex flex-shrink-0 gap-1.5">
            <button type="button" onClick={onOpenOptin} aria-label="খবর জানানোর অনুমতি সেটিংস"
              title="খবর জানানোর অনুমতি (opt-in)" aria-haspopup="dialog" aria-expanded={optinOpen}
              className="flex h-8 w-8 items-center justify-center rounded-full border border-[#D0D5DD] bg-white text-[#475467] transition hover:border-[#84ADFF] hover:bg-[#EEF4FF] hover:text-[#17368F] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF]">
              <i className="ti ti-bell-check text-base" aria-hidden="true" />
            </button>
            <button type="button" onClick={() => setHelpOpen(true)} aria-label="আপডেট ও জানানোর নিয়ম"
              title="আপডেট ও জানানোর নিয়ম" aria-haspopup="dialog" aria-expanded={helpOpen}
              className="flex h-8 w-8 items-center justify-center rounded-full border border-[#D0D5DD] bg-white text-[#475467] transition hover:border-[#84ADFF] hover:bg-[#EEF4FF] hover:text-[#17368F] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF]">
              <i className="ti ti-settings text-base" aria-hidden="true" />
            </button>
          </div>
        </div>
      </div>
      {helpOpen && (
        <PopCard title="আপডেট ও জানানোর নিয়ম" icon="ti-settings" onClose={() => setHelpOpen(false)} width="max-w-lg">
          <p className="text-sm leading-6 text-[#475467]">
            AI শুধু সবার জন্য খোলা (public) ও AI-কে অনুমতি দেওয়া নলেজ থেকে আপডেট নেয়। Meta-র নিয়মে অতিথির শেষ মেসেজের ২৪ ঘণ্টার
            মধ্যেই শুধু মেসেজ পাঠানো যায় — তার পরে ফোন বা অন্যভাবে জানিয়ে “সম্পন্ন” চাপুন।
            {ro && " সুইচ বদলাতে “সোশ্যাল অটোমেশন” (social.manage) অনুমতি লাগে।"}
          </p>
        </PopCard>
      )}
    </>
  );
}

function NewTopicCard({ onClose, onSaved }) {
  const [title, setTitle] = useState("");
  const [keywords, setKeywords] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function save() {
    setBusy(true);
    setError("");
    try {
      const { data } = await createNotifyTopic({ title, keywords });
      onSaved(data);
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }
  return (
    <PopCard title="নতুন বিষয়ের তালিকা" icon="ti-list-check" onClose={onClose} busy={busy} width="max-w-md"
      footer={<><Btn variant="outline" onClick={onClose} disabled={busy}>বাতিল</Btn>
        <Btn onClick={save} disabled={busy || title.trim().length < 2}>তালিকা তৈরি</Btn></>}>
      <div className="space-y-3">
        <label className="block text-xs font-bold text-[#344054]">বিষয়
          <input className={`${INPUT} mt-1`} value={title} onChange={(e) => setTitle(e.target.value)} placeholder="যেমন: অনলাইন কোর্সের নতুন ব্যাচ" maxLength={200} />
        </label>
        <label className="block text-xs font-bold text-[#344054]">মিলানোর শব্দ (ঐচ্ছিক)
          <input className={`${INPUT} mt-1`} value={keywords} onChange={(e) => setKeywords(e.target.value)} placeholder="যেমন: batch online course ব্যাচ" maxLength={400} />
          <span className="mt-1 block text-[11px] font-normal text-[#667085]">এই শব্দগুলো দিয়ে AI একই বিষয়ের প্রশ্ন এই তালিকায় রাখে ও আপডেট খোঁজে।</span>
        </label>
        <ErrorLine>{error}</ErrorLine>
      </div>
    </PopCard>
  );
}

function AddGuestCard({ topic, onClose, onSaved }) {
  const [q, setQ] = useState("");
  const [found, setFound] = useState([]);
  const [picked, setPicked] = useState(null);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    if (q.trim().length < 2) { setFound([]); return undefined; }
    const timer = setTimeout(() => {
      listSocialContacts({ q: q.trim(), limit: 10 }).then(({ data }) => setFound(Array.isArray(data) ? data : [])).catch(() => setFound([]));
    }, 300);
    return () => clearTimeout(timer);
  }, [q]);
  async function save() {
    setBusy(true);
    setError("");
    try {
      const { data } = await addNotifyRequest(topic.id, { contact_id: picked.id, question });
      onSaved(data.created ? "" : "এই অতিথি আগেই এই তালিকায় আছেন।");
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }
  return (
    <PopCard title="অতিথি যোগ করুন" subtitle={topic.title} icon="ti-user-plus" onClose={onClose} busy={busy} width="max-w-md"
      footer={<><Btn variant="outline" onClick={onClose} disabled={busy}>বাতিল</Btn>
        <Btn onClick={save} disabled={busy || !picked}>তালিকায় রাখুন</Btn></>}>
      <div className="space-y-3">
        {picked ? (
          <div className="flex items-center justify-between rounded-lg border border-[#D0D5DD] px-3 py-2 text-sm">
            <span className="font-bold text-[#101828]">{picked.name || picked.profile_name || "অতিথি"} <span className="font-normal text-[#667085]">· {picked.channel}</span></span>
            <button type="button" className="text-xs font-bold text-[#2554C7]" onClick={() => setPicked(null)}>বদলান</button>
          </div>
        ) : (
          <div>
            <input className={INPUT} value={q} onChange={(e) => setQ(e.target.value)} placeholder="নাম বা মোবাইল নম্বর দিয়ে খুঁজুন" autoFocus />
            <ul className="mt-1 max-h-56 overflow-y-auto">
              {found.map((c) => (
                <li key={c.id}>
                  <button type="button" onClick={() => setPicked(c)} className="w-full rounded-lg px-3 py-2 text-left text-sm hover:bg-[#F2F4F7]">
                    <span className="font-bold text-[#101828]">{c.name || c.profile_name || "অতিথি"}</span>
                    <span className="text-xs text-[#667085]"> · {c.channel}{c.phone ? ` · ${c.phone}` : ""}</span>
                  </button>
                </li>
              ))}
              {q.trim().length >= 2 && !found.length && <li className="px-3 py-2 text-xs text-[#667085]">কাউকে পাওয়া যায়নি</li>}
            </ul>
          </div>
        )}
        <label className="block text-xs font-bold text-[#344054]">অতিথি কী জানতে চেয়েছেন (ঐচ্ছিক)
          <textarea className={`${INPUT} mt-1`} rows={2} value={question} onChange={(e) => setQuestion(e.target.value)} maxLength={1000} />
        </label>
        <ErrorLine>{error}</ErrorLine>
      </div>
    </PopCard>
  );
}

function TopicDetail({ topic, canReply, onChanged, onOpenChat }) {
  const [rows, setRows] = useState(null);
  const [text, setText] = useState(topic.update_text || "");
  const [busy, setBusy] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [adding, setAdding] = useState(false);

  const load = useCallback(() => {
    listNotifyRequests(topic.id).then(({ data }) => setRows(data.items || [])).catch((err) => { setRows([]); setError(errorText(err)); });
  }, [topic.id]);
  useEffect(() => { setRows(null); setNote(""); setError(""); load(); }, [load]);
  useEffect(() => { setText(topic.update_text || ""); }, [topic.id, topic.update_text]);

  async function run(key, fn) {
    setBusy(key);
    setError("");
    setNote("");
    try {
      await fn();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy("");
    }
  }
  const waiting = (rows || []).filter((r) => r.status === "waiting");
  const shareResult = (data) => {
    const parts = [`${data.sent} জনকে পাঠানো হলো`];
    if (data.window_closed) parts.push(`${data.window_closed} জনের ২৪ ঘণ্টা পার — ফোন বা অন্যভাবে জানান`);
    if (data.failed) parts.push(`${data.failed} জনের কাছে যায়নি`);
    setNote(parts.join(" · "));
  };
  const share = (ids) => run(ids ? `share-${ids[0]}` : "share", async () => {
    const count = ids ? 1 : waiting.length;
    if (!window.confirm(`${count} জন অতিথিকে মেসেজে এই তথ্য পাঠানো হবে। পাঠাবেন?`)) return;
    const { data } = await shareNotifyTopic(topic.id, text, ids);
    shareResult(data);
    load();
    onChanged();
  });
  const act = (row, action) => run(`${action}-${row.id}`, async () => {
    if (action === "cancel" && !window.confirm("এই অতিথিকে তালিকা থেকে সরাবেন?")) return;
    await notifyRequestAction(row.id, action);
    load();
    onChanged();
  });

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-base font-black text-[#101828]">{topic.title}</h3>
          <p className="text-xs text-[#667085]">
            {topic.by_ai ? "AI তৈরি করেছে" : `${topic.created_by || "স্টাফ"} তৈরি করেছেন`} · {formatDateTime(topic.created_at)}
            {topic.checked_at && ` · শেষ খোঁজা ${formatDateTime(topic.checked_at)}`}
          </p>
          {topic.keywords && <p className="mt-1 text-[11px] text-[#98A2B3]">শব্দ: {topic.keywords}</p>}
        </div>
        {canReply && (
          <div className="flex flex-wrap gap-2">
            <Btn variant="outline" onClick={() => setAdding(true)}><i className="ti ti-user-plus" aria-hidden="true" /> অতিথি যোগ</Btn>
            {topic.status === "done"
              ? <Btn variant="outline" disabled={!!busy} onClick={() => run("reopen", async () => { await updateNotifyTopic(topic.id, { status: "open" }); onChanged(); })}>আবার খুলুন</Btn>
              : <Btn variant="outline" disabled={!!busy} onClick={() => run("close", async () => {
                if (!window.confirm("এই তালিকা বন্ধ করবেন? (পরে আবার খোলা যায়)")) return;
                await updateNotifyTopic(topic.id, { status: "done" });
                onChanged();
              })}><i className="ti ti-archive" aria-hidden="true" /> তালিকা বন্ধ</Btn>}
          </div>
        )}
      </div>

      <div className="space-y-2 rounded-xl border border-[#EAECF0] p-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-xs font-black text-[#344054]">
            অতিথিকে যা জানানো হবে
            {topic.update_source && <span className="ml-1 font-normal text-[#667085]">· উৎস: {SOURCE[topic.update_source.kind] || topic.update_source.kind}{topic.update_source.label ? ` — ${topic.update_source.label}` : ""}</span>}
          </span>
          {canReply && (
            <div className="flex flex-wrap items-center gap-3">
              <Switch checked={topic.auto_share} label="এই বিষয়ে AI নিজে জানাতে পারবে"
                onChange={(v) => run("auto", async () => { await updateNotifyTopic(topic.id, { auto_share: v }); onChanged(); })} />
              <Btn variant="ghost" disabled={!!busy} onClick={() => run("check", async () => {
                const { data } = await checkNotifyTopic(topic.id);
                setNote(data.found ? "নতুন তথ্য পাওয়া গেছে — নিচে দেখে পাঠান।" : "এখনো নতুন কোনো তথ্য পাওয়া যায়নি।");
                onChanged();
              })}><i className={`ti ${busy === "check" ? "ti-loader-2 animate-spin" : "ti-refresh"}`} aria-hidden="true" /> এখনই আপডেট খুঁজুন</Btn>
            </div>
          )}
        </div>
        <textarea className={INPUT} rows={4} value={text} onChange={(e) => setText(e.target.value)} disabled={!canReply} maxLength={1800}
          placeholder="এখনো কোনো আপডেট নেই। AI নলেজে নতুন তথ্য পেলে এখানে দেখাবে — অথবা নিজে লিখে পাঠান।" />
        {canReply && (
          <div className="flex flex-wrap justify-end gap-2">
            <Btn variant="outline" disabled={!!busy || text.trim() === (topic.update_text || "")}
              onClick={() => run("save", async () => { await updateNotifyTopic(topic.id, { update_text: text }); setNote("লেখা সংরক্ষণ হলো।"); onChanged(); })}>লেখা সংরক্ষণ</Btn>
            <Btn disabled={!!busy || text.trim().length < 2 || !waiting.length} onClick={() => share(null)}>
              <i className="ti ti-send" aria-hidden="true" /> অপেক্ষায় থাকা সবাইকে জানান ({waiting.length})
            </Btn>
          </div>
        )}
        {note && <div className="rounded-lg bg-[#EEF4FF] px-3 py-2 text-xs font-medium text-[#17368F]">{note}</div>}
        <ErrorLine>{error}</ErrorLine>
      </div>

      {rows === null ? <p className="text-xs text-[#667085]">লোড হচ্ছে…</p> : rows.length === 0 ? (
        <Empty>এই তালিকায় এখনো কেউ নেই (অথবা আপনার দেখার অনুমতি নেই)।</Empty>
      ) : (
        <ul className="divide-y divide-[#F2F4F7] rounded-xl border border-[#EAECF0] bg-white max-md:-mx-2.5 max-md:rounded-none max-md:border-x-0">
          {rows.map((r) => (
            <li key={r.id} className="flex flex-wrap items-start justify-between gap-2 px-3 py-2.5">
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-1.5">
                  <button type="button" className="text-sm font-bold text-[#2554C7] hover:underline" onClick={() => onOpenChat(r.contact_id)}>{r.name}</button>
                  <span className="text-[11px] text-[#98A2B3]">{r.channel}</span>
                  <Badge tone={STATUS[r.status]?.tone || "gray"}>{STATUS[r.status]?.label || r.status}</Badge>
                  {r.status === "waiting" && r.window_open === false && <Badge tone="red">২৪ ঘণ্টা পার</Badge>}
                </div>
                {r.question && <p className="mt-0.5 text-xs text-[#344054]">“{r.question}”</p>}
                <p className="mt-0.5 text-[11px] text-[#667085]">
                  {r.by_ai ? "AI যোগ করেছে" : `${r.added_by || "স্টাফ"} যোগ করেছেন`} · {formatDateTime(r.created_at)}
                  {r.notified_at && ` · জানানো: ${formatDateTime(r.notified_at)} (${r.sent_by || "AI"})`}
                  {r.done_at && r.status === "done" && ` · সম্পন্ন: ${formatDateTime(r.done_at)}${r.done_by ? ` (${r.done_by})` : ""}`}
                </p>
                {r.error && r.status === "waiting" && <p className="mt-0.5 text-[11px] font-medium text-[#B42318]">{r.error}</p>}
              </div>
              {canReply && (
                <div className="flex flex-wrap gap-1.5">
                  {r.status === "waiting" && r.window_open && (
                    <Btn variant="outline" disabled={!!busy || text.trim().length < 2} onClick={() => share([r.id])}>জানান</Btn>
                  )}
                  {r.status !== "done" && <Btn variant="teal" disabled={!!busy} onClick={() => act(r, "done")}><i className="ti ti-check" aria-hidden="true" /> সম্পন্ন</Btn>}
                  {r.status === "done" && <Btn variant="outline" disabled={!!busy} onClick={() => act(r, "reopen")}>আবার অপেক্ষায়</Btn>}
                  {r.status === "waiting" && <Btn variant="ghost" disabled={!!busy} onClick={() => act(r, "cancel")} title="তালিকা থেকে সরান"><i className="ti ti-x" aria-hidden="true" /></Btn>}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      {adding && <AddGuestCard topic={topic} onClose={() => setAdding(false)}
        onSaved={(msg) => { setAdding(false); setNote(msg || "অতিথি তালিকায় রাখা হলো।"); load(); onChanged(); }} />}
    </div>
  );
}

export default function SocialNotifyTab({ can, onOpenChat }) {
  const [params, setParams] = useSearchParams();
  const canReply = can("social.reply");
  const [status, setStatus] = useState("open");
  const [topics, setTopics] = useState(null);
  const [settings, setSettings] = useState(null);
  const [creating, setCreating] = useState(false);
  const [optinOpen, setOptinOpen] = useState(false);
  const [error, setError] = useState("");
  const selectedId = params.get("topic") ? Number(params.get("topic")) : null;
  const select = (id) => setParams(id ? { tab: "notify", topic: String(id) } : { tab: "notify" }, { replace: true });

  const load = useCallback(() => {
    listNotifyTopics(status).then(({ data }) => setTopics(data.items || [])).catch((err) => { setTopics([]); setError(errorText(err)); });
    window.dispatchEvent(new Event("qf:social-read-local")); // the number on the tab
  }, [status]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { getNotifySettings().then(({ data }) => setSettings(data)).catch(() => {}); }, []);

  async function changeSettings(change) {
    try {
      const { data } = await saveNotifySettings(change);
      setSettings((s) => ({ ...s, ...data }));
    } catch (err) {
      setError(errorText(err));
    }
  }
  const selected = (topics || []).find((t) => t.id === selectedId) || null;

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-6xl space-y-4 py-4">
        <SettingsCard settings={settings} onChange={changeSettings} onOpenOptin={() => setOptinOpen(true)} optinOpen={optinOpen} />
        <ErrorLine>{error}</ErrorLine>
        <div className="grid gap-4 lg:grid-cols-[320px_1fr]">
          <div className={`space-y-2 ${selected ? "hidden lg:block" : ""}`}>
            <div className="flex items-center justify-between gap-2">
              <Segmented value={status} onChange={(v) => { setStatus(v); select(null); }}
                items={[{ value: "open", label: "চলমান" }, { value: "done", label: "বন্ধ" }]} />
              {canReply && <Btn onClick={() => setCreating(true)}><i className="ti ti-plus" aria-hidden="true" /> নতুন বিষয়</Btn>}
            </div>
            {topics === null ? <p className="text-xs text-[#667085]">লোড হচ্ছে…</p> : topics.length === 0 ? (
              <Empty>{status === "open" ? "কোনো চলমান তালিকা নেই। অতিথি পরে জানতে চাইলে AI এখানে বিষয় অনুযায়ী তালিকা বানাবে।" : "কোনো বন্ধ তালিকা নেই।"}</Empty>
            ) : (
              <ul className="space-y-1.5">
                {topics.map((t) => {
                  const c = t.counts || {};
                  return (
                    <li key={t.id}>
                      <button type="button" onClick={() => select(t.id)}
                        className={`w-full rounded-xl border px-3 py-2.5 text-left transition ${t.id === selectedId ? "border-[#84ADFF] bg-[#EEF4FF]" : "border-[#EAECF0] bg-white hover:border-[#D0D5DD]"}`}>
                        <div className="flex items-start justify-between gap-2">
                          <span className="text-sm font-bold text-[#101828]">{t.title}</span>
                          {t.status === "update" && <Badge tone="teal">নতুন তথ্য</Badge>}
                        </div>
                        <div className="mt-1 flex flex-wrap gap-1.5 text-[11px] text-[#667085]">
                          <span>অপেক্ষায় {c.waiting || 0}</span><span>· জানানো {c.notified || 0}</span><span>· সম্পন্ন {c.done || 0}</span>
                          <span>· {t.by_ai ? "AI" : "স্টাফ"}</span>
                        </div>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
          <div className={selected ? "" : "hidden lg:block"}>
            {selected ? (
              <>
                <button type="button" className="mb-2 text-xs font-bold text-[#2554C7] lg:hidden" onClick={() => select(null)}>← সব তালিকা</button>
                <TopicDetail topic={selected} canReply={canReply} onChanged={load} onOpenChat={onOpenChat} />
              </>
            ) : <Empty>বাম দিক থেকে একটি বিষয় বেছে নিন।</Empty>}
          </div>
        </div>
      </div>
      {creating && <NewTopicCard onClose={() => setCreating(false)} onSaved={(t) => { setCreating(false); setStatus("open"); load(); select(t.id); }} />}
      {optinOpen && <OptinCard onClose={() => setOptinOpen(false)} />}
    </div>
  );
}
