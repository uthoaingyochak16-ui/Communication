import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  changeHermesDestinationChats, findHermesMessengerContacts, getHermesDestinationInbox, getHermesReportPreview, getHermesReports, saveHermesSettings, sendHermesReportToday,
  sendHermesWeeklyNow, testHermesDestination,
} from "../../../api/hermes.js";
import { getTelegramBot } from "../../../api/telegram.js";
import { useAutosave } from "../../../hooks/useAutosave.js";
import useDraft from "../../../hooks/useDraft.js";
import { formatDateTime } from "../../../utils/format.js";
import { Badge, Btn, Empty, ErrorLine, INPUT, Modal, errorText } from "../ui.jsx";
import { FieldRow, Section as Part, Switch, SwitchRow } from "../social/AiBits.jsx";

/** AI এজেন্ট → Hermes এজেন্ট → রিপোর্ট.
 *  The list of places the daily report goes to (`report.destinations`): each item has its own on / off switch — only the
 *  "on" ones get it, automatically at the set time. "নতুন" opens a form; one platform may be added many times (another
 *  WhatsApp number, Page, Telegram bot, mail list). Schedule and template save themselves; unsent forms stay as drafts. */

const PLATFORMS = {
  email: { label: "ইমেইল", icon: "ti-mail", tile: "bg-[#EEF4FF] text-[#2554C7]" },
  whatsapp: { label: "WhatsApp", icon: "ti-brand-whatsapp", tile: "bg-[#ECFDF3] text-[#067647]" },
  messenger: { label: "Messenger", icon: "ti-brand-messenger", tile: "bg-[#EFF8FF] text-[#0866FF]" },
  telegram: { label: "Telegram", icon: "ti-brand-telegram", tile: "bg-[#F0F9FF] text-[#229ED9]" },
};
const STATUS_TONE = { sent: "teal", failed: "red" };
const split = (text) => String(text || "").split(/[,\s]+/).map((x) => x.trim()).filter(Boolean);
// what the server keeps of a list item (the page adds `contacts` / `has_bot` for showing only)
const plain = ({ contacts, has_bot, ...d }) => d; // eslint-disable-line no-unused-vars

function summary(d, st) {
  if (d.platform === "email") return d.to?.join(", ") || "কোনো ইমেইল নেই";
  if (d.platform === "whatsapp") {
    const from = (st.whatsapp_channels || []).find((c) => String(c.id) === String(d.channel_id))?.name || "নম্বর বাছা হয়নি";
    return `${from} → ${d.numbers?.join(", ") || "প্রাপক নেই"} · template ${d.template || "—"}`;
  }
  if (d.platform === "messenger") {
    const page = (st.messenger_pages || []).find((c) => String(c.id) === String(d.channel_id))?.name;
    return `${page ? `${page} → ` : ""}${(d.contacts || []).map((c) => c.name).join(", ") || "প্রাপক নেই"}`;
  }
  return `${d.bot === "own" ? "আলাদা bot" : "সেটিংসের bot"} → ${d.chat_ids?.join(", ") || "chat ID নেই"}`;
}

export default function ReportPart({ st, onChange }) {
  const rep = st.report;
  const [dests, setDests] = useState(st.destinations || []);
  const [editing, setEditing] = useState(null); // null | "new" | a list item
  const [inbox, setInbox] = useState(null); // the list item whose incoming messages are open
  const [rowBusy, setRowBusy] = useState("");
  const [rowMsg, setRowMsg] = useState({});
  const [listErr, setListErr] = useState("");
  useEffect(() => { setDests(st.destinations || []); }, [st.destinations]);

  // the whole list goes to the server; the reply is the checked list (ids, names of recipients, has_bot)
  const saveList = useCallback(async (next) => {
    const { data } = await saveHermesSettings({ report: { destinations: next.map(plain) } });
    onChange(data);
    setDests(data.destinations || []);
    return data;
  }, [onChange]);

  async function toggle(d, on) {
    const before = dests;
    setDests(dests.map((x) => (x.id === d.id ? { ...x, enabled: on } : x)));
    setListErr("");
    try { await saveList(dests.map((x) => (x.id === d.id ? { ...x, enabled: on } : x))); } catch (e) { setDests(before); setListErr(errorText(e)); }
  }
  async function remove(d) {
    if (!window.confirm(`"${d.name}" তালিকা থেকে মুছবেন?`)) return;
    setListErr("");
    try { await saveList(dests.filter((x) => x.id !== d.id)); } catch (e) { setListErr(errorText(e)); }
  }
  async function test(d) {
    setRowBusy(d.id); setRowMsg((m) => ({ ...m, [d.id]: null }));
    try {
      const { data } = await testHermesDestination(d.id);
      setRowMsg((m) => ({ ...m, [d.id]: { ok: true, text: `পরীক্ষা গেছে${data.to ? `: ${data.to}` : ""}` } }));
    } catch (e) { setRowMsg((m) => ({ ...m, [d.id]: { ok: false, text: errorText(e) } })); } finally { setRowBusy(""); }
  }
  const onCount = dests.filter((d) => d.enabled).length;

  return (
    <div className="space-y-3">
      <Schedule rep={rep} onChange={onChange} onCount={onCount} />

      <Part icon="ti-send" title="কোথায় যাবে"
        hint={onCount ? `${onCount}টি চালু — প্রতিদিন ${rep.time}-এ নিজে থেকে যাবে` : "যেটি চালু থাকবে শুধু সেখানেই যাবে"}
        actions={<Btn className="h-8" onClick={() => setEditing("new")}><i className="ti ti-plus" aria-hidden="true" />নতুন</Btn>} flush>
        <ErrorLine>{listErr}</ErrorLine>
        {dests.length === 0 ? (
          <div className="px-4 py-8 text-center">
            <p className="text-sm text-[#667085]">এখনো কোথাও যোগ করা হয়নি।</p>
            <Btn variant="outline" className="mt-3 h-9" onClick={() => setEditing("new")}><i className="ti ti-plus" aria-hidden="true" />প্রথম জায়গা যোগ করুন</Btn>
          </div>
        ) : (
          <ul className="divide-y divide-[#F2F4F7]">
            {dests.map((d) => {
              const look = PLATFORMS[d.platform];
              const msg = rowMsg[d.id];
              const needsBot = d.platform === "telegram" && !d.has_bot;
              return (
                <li key={d.id} className={`flex flex-wrap items-center gap-3 px-4 py-3 ${d.enabled ? "" : "bg-[#FCFCFD]"}`}>
                  <span className={`flex h-10 w-10 flex-shrink-0 items-center justify-center rounded-xl ${look.tile} ${d.enabled ? "" : "opacity-50"}`} aria-hidden="true">
                    <i className={`ti ${look.icon}`} style={{ fontSize: 20 }} />
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="flex flex-wrap items-center gap-2 text-sm font-semibold text-[#101828]">
                      {d.name}
                      <span className="text-xs font-normal text-[#98A2B3]">{look.label}</span>
                      {needsBot && <Badge tone="amber">bot নেই</Badge>}
                    </p>
                    <p className="truncate text-xs text-[#667085]" title={summary(d, st)}>{summary(d, st)}</p>
                    {msg && <p className={`mt-0.5 text-xs font-semibold ${msg.ok ? "text-[#067647]" : "text-[#B42318]"}`}>{msg.text}</p>}
                  </div>
                  <div className="flex flex-shrink-0 items-center gap-1.5">
                    <Btn variant="outline" className="h-8" disabled={rowBusy === d.id} onClick={() => test(d)}>
                      <i className={`ti ${rowBusy === d.id ? "ti-loader-2 animate-spin" : "ti-send"}`} aria-hidden="true" />পরীক্ষা
                    </Btn>
                    <Btn variant="outline" className="h-8" onClick={() => setInbox(d)} title="এখানে থেকে bot / Page-এ আসা মেসেজ">
                      <i className="ti ti-inbox" aria-hidden="true" />ইনবক্স
                    </Btn>
                    <button type="button" aria-label={`${d.name} সম্পাদনা`} onClick={() => setEditing(d)}
                      className="flex h-8 w-8 items-center justify-center rounded-lg text-[#475467] hover:bg-[#F2F4F7]"><i className="ti ti-pencil" aria-hidden="true" /></button>
                    <button type="button" aria-label={`${d.name} মুছুন`} onClick={() => remove(d)}
                      className="flex h-8 w-8 items-center justify-center rounded-lg text-[#98A2B3] hover:bg-[#FEF3F2] hover:text-[#D92D20]"><i className="ti ti-trash" aria-hidden="true" /></button>
                    <span className="ml-1"><Switch checked={d.enabled} onChange={(on) => toggle(d, on)} label={`${d.name} চালু / বন্ধ`} /></span>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </Part>

      <Commands rep={rep} onChange={onChange} />
      <Template rep={rep} st={st} onChange={onChange} />
      <SendNow rep={rep} onCount={onCount} />

      {inbox && (
        <InboxDialog d={dests.find((x) => x.id === inbox.id) || inbox} onClose={() => setInbox(null)}
          onChats={async (change) => {
            const { data } = await changeHermesDestinationChats(inbox.id, change);
            onChange(data);
            setDests(data.destinations || []);
          }} />
      )}

      {editing && (
        <DestinationForm st={st} item={editing === "new" ? null : editing} list={dests}
          onClose={() => setEditing(null)} onSave={async (next) => { await saveList(next); setEditing(null); }} />
      )}
    </div>
  );
}

/** Telegram / Messenger → Hermes: the people in the list may ask from their chat (on / off saves at once). */
function Commands({ rep, onChange }) {
  const [on, setOn] = useState(rep.commands_enabled !== false);
  const [err, setErr] = useState("");
  async function toggle(next) {
    setOn(next); setErr("");
    try { onChange((await saveHermesSettings({ report: { commands_enabled: next } })).data); } catch (e) { setOn(!next); setErr(errorText(e)); }
  }
  return (
    <Part icon="ti-message-chatbot" title="Telegram / Messenger থেকে Hermes-কে প্রশ্ন" flush
      hint="তালিকার মানুষ নিজের chat থেকে কমান্ড / প্রশ্ন দিলে Hermes উত্তর পাঠায়">
      <SwitchRow label="চালু" checked={on} onChange={toggle}
        hint="তালিকার সবাই সব ডেটা পান (Super Admin-এর মতো) — শুধু বিশ্বস্ত মানুষ তালিকায় রাখুন" />
      <div className="grid gap-3 px-4 py-3 text-xs text-[#475467] sm:grid-cols-2">
        <div>
          <p className="mb-1 font-bold text-[#344054]">কমান্ড</p>
          <ul className="space-y-1">
            <li><code className="rounded bg-[#F2F4F7] px-1.5">/report</code> আজকের রিপোর্ট (সংখ্যা)</li>
            <li><code className="rounded bg-[#F2F4F7] px-1.5">/id</code> নিজের chat ID</li>
            <li><code className="rounded bg-[#F2F4F7] px-1.5">/help</code> কমান্ডের তালিকা</li>
            <li>অন্য যেকোনো প্রশ্ন — যেমন "Orientation-এ গত ৭ দিনে কতজন?" — Hermes ডেটা দেখে উত্তর দেয়</li>
          </ul>
        </div>
        <div className="space-y-1.5">
          <p><b className="text-[#344054]">Telegram:</b> তালিকার chat ID থেকে bot-কে লিখুন; কয়েক সেকেন্ডে উত্তর আসে। তালিকার বাইরের কেউ লিখলে শুধু তাঁর chat ID জানানো হয়।</p>
          <p><b className="text-[#344054]">Messenger:</b> তালিকার প্রাপক Page-এ লিখলে উত্তর Hermes দেয় — তাঁর সাথে সাধারণ অতিথি-AI আর কথা বলে না।</p>
          <p>প্রতিটি প্রশ্ন "Draft ও উত্তর" ট্যাবে থাকে। এক ঘণ্টায় একজনের ৩০টি প্রশ্ন পর্যন্ত।</p>
        </div>
      </div>
      {err && <div className="px-4 pb-3"><ErrorLine>{err}</ErrorLine></div>}
    </Part>
  );
}

/** Time + weekly summary: saved by themselves. */
function Schedule({ rep, onChange, onCount }) {
  const [form, setForm, draft] = useDraft("hermes:report:schedule", { time: rep.time, weekly: rep.weekly });
  const [err, setErr] = useState("");
  const valid = /^([01]\d|2[0-3]):[0-5]\d$/.test(form.time || "");
  const save = useCallback(async (data) => {
    setErr("");
    try { onChange((await saveHermesSettings({ report: { time: data.time, weekly: data.weekly } })).data); draft.clear(); return data; }
    catch (e) { setErr(errorText(e)); throw e; }
  }, [onChange, draft]);
  const { isSaving, isSaved } = useAutosave(form, save, 700, valid);
  return (
    <Part icon="ti-calendar-time" title="সময়সূচি" flush
      actions={isSaving ? <span className="text-xs text-[#667085]">সংরক্ষণ হচ্ছে…</span> : isSaved && <span className="text-xs font-semibold text-[#067647]">✓ সংরক্ষিত</span>}>
      <FieldRow label="প্রতিদিন কখন" hint={onCount ? "তালিকার চালু জায়গাগুলোতে নিজে থেকে যায়" : "তালিকায় কিছু চালু না থাকলে যায় না"}>
        <input type="time" className={`${INPUT} h-9 w-36 tabular-nums`} value={form.time} onChange={(e) => setForm({ ...form, time: e.target.value })} aria-label="রিপোর্টের সময়" />
        {!valid && <p className="mt-1 text-xs text-[#B42318]">সময় লিখুন HH:MM (যেমন 21:00)</p>}
      </FieldRow>
      <SwitchRow label="সাপ্তাহিক সারাংশ" hint="প্রতি রবিবার একই সময়ে, চালু ইমেইল তালিকায়" checked={form.weekly}
        onChange={(on) => setForm({ ...form, weekly: on })} />
      {err && <div className="px-4 pb-3"><ErrorLine>{err}</ErrorLine></div>}
    </Part>
  );
}

/** The e-mail template (HTML): saved by itself a moment after typing stops; a draft stays if the save fails. */
function Template({ rep, st, onChange }) {
  const [tpl, setTpl, draft] = useDraft("hermes:report:template", rep.template);
  const [preview, setPreview] = useState("");
  const [err, setErr] = useState("");
  const save = useCallback(async (data) => {
    setErr("");
    try { onChange((await saveHermesSettings({ report: { template: data.t } })).data); draft.clear(); return data; }
    catch (e) { setErr(errorText(e)); throw e; }
  }, [onChange, draft]);
  const data = useMemo(() => ({ t: tpl }), [tpl]);
  const { isSaving, isSaved } = useAutosave(data, save, 1200, true);
  async function showPreview() {
    try { setPreview((await getHermesReportPreview()).data.html); } catch (e) { setErr(errorText(e)); }
  }
  return (
    <Part icon="ti-template" title="ইমেইলের ছাঁচ" hint="{{date}}, {{total_registrations}}, {{per_project_table}}, {{analysis}} …"
      actions={(
        <>
          {isSaving ? <span className="text-xs text-[#667085]">সংরক্ষণ হচ্ছে…</span> : isSaved && <span className="text-xs font-semibold text-[#067647]">✓ সংরক্ষিত</span>}
          <Btn variant="ghost" className="h-8" onClick={() => setTpl(st.default_template)}>ডিফল্ট ছাঁচ</Btn>
          <Btn variant="outline" className="h-8" onClick={showPreview}><i className="ti ti-eye" aria-hidden="true" />নমুনা</Btn>
        </>
      )}>
      <textarea rows={8} className={`${INPUT} font-mono text-xs`} value={tpl} onChange={(e) => setTpl(e.target.value)} aria-label="রিপোর্টের ছাঁচ" />
      <ErrorLine>{err}</ErrorLine>
      {preview && (
        <div className="overflow-hidden rounded-lg border border-[#EAECF0]">
          <div className="flex items-center justify-between bg-[#F9FAFB] px-3 py-1.5 text-xs font-semibold text-[#475467]">নমুনা
            <button type="button" aria-label="নমুনা বন্ধ" onClick={() => setPreview("")} className="flex h-7 w-7 items-center justify-center rounded hover:bg-white"><i className="ti ti-x" aria-hidden="true" /></button>
          </div>
          <iframe title="রিপোর্টের নমুনা" sandbox="" srcDoc={preview} className="h-80 w-full bg-white" />
        </div>
      )}
    </Part>
  );
}

/** Send today's report / this week's summary now, and the list of what went out. */
function SendNow({ rep, onCount }) {
  const [list, setList] = useState([]);
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState("");
  const load = () => getHermesReports().then(({ data }) => setList(data)).catch(() => {});
  useEffect(() => { load(); }, []);
  async function today() {
    if (!window.confirm("আজকের রিপোর্ট এখনই তালিকার চালু জায়গাগুলোতে যাবে (দিনে একবারই যায়)। পাঠাবেন?")) return;
    setBusy("today"); setMsg("");
    try {
      const { data } = await sendHermesReportToday();
      setMsg(data.result === "already" ? "আজকের রিপোর্ট আগেই গেছে" : data.result === "sent" ? "পাঠানো হয়েছে" : "পাঠানো যায়নি — নিচের তালিকা দেখুন");
      load();
    } catch (e) { setMsg(errorText(e)); } finally { setBusy(""); }
  }
  async function weekly() {
    setBusy("weekly"); setMsg("");
    try {
      const { data } = await sendHermesWeeklyNow();
      setMsg(data.result === "already" ? "এই সপ্তাহের সারাংশ আগেই গেছে" : data.result === "sent" ? "সাপ্তাহিক সারাংশ পাঠানো হয়েছে" : "পাঠানো যায়নি (চালু ইমেইল আছে?)");
      load();
    } catch (e) { setMsg(errorText(e)); } finally { setBusy(""); }
  }
  return (
    <Part icon="ti-history" title="পাঠানো রিপোর্ট" hint={msg || undefined}
      actions={(
        <>
          <Btn variant="outline" className="h-8" disabled={busy === "today" || !onCount} onClick={today}>আজকেরটা এখনই পাঠান</Btn>
          <Btn variant="outline" className="h-8" disabled={busy === "weekly" || !rep.recipients?.length} onClick={weekly}>সাপ্তাহিক সারাংশ</Btn>
        </>
      )}>
      {list.length === 0 ? <Empty>এখনো কোনো রিপোর্ট যায়নি।</Empty> : (
        <ul className="divide-y divide-[#F2F4F7] text-xs">
          {list.map((r) => (
            <li key={r.day} className="flex flex-wrap items-center gap-2 py-2">
              <b className="tabular-nums text-[#101828]">{r.day}</b>
              <Badge tone={STATUS_TONE[r.status] || "gray"}>{r.status === "sent" ? "গেছে" : r.status === "failed" ? "যায়নি" : r.status}</Badge>
              <span className="min-w-0 flex-1 truncate text-[#475467]" title={r.recipients.join(", ")}>{r.recipients.join(", ")}</span>
              {r.error && <span className="w-full truncate text-[#B54708]" title={r.error}>{r.error}</span>}
            </li>
          ))}
        </ul>
      )}
    </Part>
  );
}

const EMPTY = {
  email: { to: "" },
  whatsapp: { channel_id: "", numbers: "", template: "", language: "bn" },
  messenger: { channel_id: "", contacts: [] },
  telegram: { bot: "shared", chat_ids: "" },
};

/** The pop-up form: add a new place or change one. What is typed stays as a draft until saved or thrown away. */
function DestinationForm({ st, item, list, onClose, onSave }) {
  const start = item
    ? { platform: item.platform, name: item.name, enabled: item.enabled, ...EMPTY[item.platform],
      ...(item.platform === "email" ? { to: (item.to || []).join(", ") } : {}),
      ...(item.platform === "whatsapp" ? { channel_id: item.channel_id, numbers: (item.numbers || []).join(", "), template: item.template, language: item.language } : {}),
      ...(item.platform === "messenger" ? { channel_id: item.channel_id || "", contacts: item.contacts || [] } : {}),
      ...(item.platform === "telegram" ? { bot: item.bot || "shared", chat_ids: (item.chat_ids || []).join(", ") } : {}) }
    : { platform: "", name: "", enabled: true };
  const [f, setF, draft] = useDraft(`hermes:report:dest:${item?.id || "new"}`, start);
  const [token, setToken] = useState(""); // never kept as a draft
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [bot, setBot] = useState(null);
  useEffect(() => { if (f.platform === "telegram") getTelegramBot().then(({ data }) => setBot(data)).catch(() => setBot({})); }, [f.platform]);
  const set = (patch) => { setF({ ...f, ...patch }); setErr(""); };
  const choose = (p) => setF({ ...EMPTY[p], platform: p, name: f.name, enabled: f.enabled ?? true });

  function build() {
    const base = { id: item?.id, platform: f.platform, name: f.name.trim() || PLATFORMS[f.platform].label, enabled: Boolean(f.enabled) };
    if (f.platform === "email") return { ...base, to: split(f.to) };
    if (f.platform === "whatsapp") return { ...base, channel_id: f.channel_id, numbers: split(f.numbers), template: f.template.trim(), language: f.language || "bn" };
    if (f.platform === "messenger") return { ...base, channel_id: f.channel_id, contact_ids: (f.contacts || []).map((c) => c.id) };
    return { ...base, bot: f.bot, chat_ids: split(f.chat_ids), ...(f.bot === "own" && token.trim() ? { token: token.trim() } : {}) };
  }
  async function save() {
    setBusy(true); setErr("");
    const d = build();
    const next = item ? list.map((x) => (x.id === item.id ? d : plain(x))) : [...list.map(plain), d];
    try { await onSave(next); draft.clear(); } catch (e) { setErr(errorText(e)); } finally { setBusy(false); }
  }
  function discard() { draft.clear(); onClose(); }

  return (
    <Modal title={item ? `${item.name} — সম্পাদনা` : "রিপোর্ট কোথায় যাবে — নতুন"} onClose={onClose} width="max-w-xl">
      <div className="space-y-4">
        {draft.restored && <p className="rounded-lg bg-[#F5F8FF] px-3 py-2 text-xs text-[#1D3FA8]"><i className="ti ti-history mr-1" aria-hidden="true" />আগের খসড়া ফিরিয়ে আনা হয়েছে</p>}
        {!item && (
          <div>
            <p className="mb-2 text-xs font-bold text-[#344054]">প্ল্যাটফর্ম</p>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              {Object.entries(PLATFORMS).map(([key, p]) => (
                <button key={key} type="button" onClick={() => choose(key)} aria-pressed={f.platform === key}
                  className={`flex flex-col items-center gap-1.5 rounded-xl border px-2 py-3 text-xs font-semibold transition ${f.platform === key ? "border-[#2554C7] bg-[#F5F8FF] text-[#1D3FA8] ring-2 ring-[#D1E0FF]" : "border-[#E4E7EC] text-[#344054] hover:border-[#B2CCFF]"}`}>
                  <span className={`flex h-9 w-9 items-center justify-center rounded-lg ${p.tile}`}><i className={`ti ${p.icon}`} style={{ fontSize: 19 }} aria-hidden="true" /></span>
                  {p.label}
                </button>
              ))}
            </div>
          </div>
        )}

        {f.platform && (
          <>
            <label className="block text-xs font-bold text-[#344054]">নাম <span className="font-normal text-[#98A2B3]">(তালিকায় চেনার জন্য, যেমন "ম্যানেজার", "টিম গ্রুপ")</span>
              <input className={`${INPUT} mt-1`} value={f.name} maxLength={60} placeholder={PLATFORMS[f.platform].label} onChange={(e) => set({ name: e.target.value })} />
            </label>

            {f.platform === "email" && (
              <label className="block text-xs font-bold text-[#344054]">ইমেইল <span className="font-normal text-[#98A2B3]">(কমা দিয়ে, ২০টি পর্যন্ত)</span>
                <textarea rows={2} className={`${INPUT} mt-1`} value={f.to} onChange={(e) => set({ to: e.target.value })} placeholder="admin@example.org" />
              </label>
            )}

            {f.platform === "whatsapp" && (
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="text-xs font-bold text-[#344054]">কোন WhatsApp নম্বর থেকে
                  <select className={`${INPUT} mt-1`} value={f.channel_id} onChange={(e) => set({ channel_id: e.target.value })}>
                    <option value="">— বাছুন —</option>
                    {(st.whatsapp_channels || []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                  </select>
                </label>
                <label className="text-xs font-bold text-[#344054]">প্রাপকের নম্বর <span className="font-normal text-[#98A2B3]">(দেশের কোডসহ)</span>
                  <input className={`${INPUT} mt-1`} value={f.numbers} onChange={(e) => set({ numbers: e.target.value })} placeholder="8801711…, 8801812…" />
                </label>
                <label className="text-xs font-bold text-[#344054]">অনুমোদিত template
                  <input className={`${INPUT} mt-1`} value={f.template} onChange={(e) => set({ template: e.target.value })} placeholder="daily_report" />
                </label>
                <label className="text-xs font-bold text-[#344054]">ভাষা
                  <input className={`${INPUT} mt-1`} value={f.language} onChange={(e) => set({ language: e.target.value })} />
                </label>
                <p className="text-[11px] text-[#667085] sm:col-span-2">Template-এর body-তে ঠিক ৪টা ঘর: {"{{1}}"} তারিখ, {"{{2}}"} নতুন রেজিস্ট্রেশন, {"{{3}}"} পেমেন্ট বাকি, {"{{4}}"} বিশ্লেষণ।</p>
              </div>
            )}

            {f.platform === "messenger" && (
              <div className="space-y-3">
                <label className="block text-xs font-bold text-[#344054]">কোন Page থেকে
                  <select className={`${INPUT} mt-1`} value={f.channel_id} onChange={(e) => set({ channel_id: e.target.value, contacts: [] })}>
                    <option value="">— বাছুন —</option>
                    {(st.messenger_pages || []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                  </select>
                </label>
                {f.channel_id && (
                  <div>
                    <p className="mb-1 text-xs font-bold text-[#344054]">প্রাপক <span className="font-normal text-[#98A2B3]">(এই Page-এর কথোপকথন থেকে, ১০ জন পর্যন্ত)</span></p>
                    <MessengerPicker channelId={f.channel_id} value={f.contacts || []} onChange={(contacts) => set({ contacts })} />
                  </div>
                )}
                <p className="text-[11px] text-[#B54708]">প্রাপক গত ২৪ ঘণ্টায় Page-এ মেসেজ দিলে তবেই Meta পৌঁছায়।</p>
              </div>
            )}

            {f.platform === "telegram" && (
              <div className="space-y-3">
                <div>
                  <p className="mb-1.5 text-xs font-bold text-[#344054]">কোন bot দিয়ে</p>
                  <div className="grid gap-2 sm:grid-cols-2">
                    {[["shared", "সেটিংসের bot", bot?.bot?.username ? `@${bot.bot.username}` : bot && !bot.has_token ? "সংযুক্ত নেই" : ""],
                      ["own", "আলাদা bot", item?.bot === "own" && item?.has_bot ? "token দেওয়া আছে" : "নিজের token দিন"]].map(([key, label, sub]) => (
                      <button key={key} type="button" onClick={() => set({ bot: key })} aria-pressed={f.bot === key}
                        className={`rounded-xl border px-3 py-2 text-left text-xs transition ${f.bot === key ? "border-[#2554C7] bg-[#F5F8FF] ring-2 ring-[#D1E0FF]" : "border-[#E4E7EC] hover:border-[#B2CCFF]"}`}>
                        <span className="block font-bold text-[#101828]">{label}</span>
                        <span className="block text-[#667085]">{sub}</span>
                      </button>
                    ))}
                  </div>
                  {f.bot === "shared" && bot && !bot.has_token && (
                    <p className="mt-1 text-[11px] text-[#B54708]">সেটিংসে bot সংযুক্ত নেই — <Link to="/admin/settings?open=social" className="font-semibold underline">সেটিংস → সোশ্যাল প্ল্যাটফর্ম সংযোগ</Link></p>
                  )}
                </div>
                {f.bot === "own" && (
                  <label className="block text-xs font-bold text-[#344054]">Bot token <span className="font-normal text-[#98A2B3]">(BotFather থেকে; এনক্রিপ্ট করে রাখা হয়)</span>
                    <input type="password" autoComplete="new-password" className={`${INPUT} mt-1`} value={token} onChange={(e) => setToken(e.target.value)}
                      placeholder={item?.bot === "own" && item?.has_bot ? "দেওয়া আছে — বদলাতে নতুনটা লিখুন" : "123456789:AAE…"} />
                  </label>
                )}
                <label className="block text-xs font-bold text-[#344054]">প্রাপকের Chat ID <span className="font-normal text-[#98A2B3]">(কমা দিয়ে; গ্রুপ হলে -100…)</span>
                  <input className={`${INPUT} mt-1`} value={f.chat_ids} onChange={(e) => set({ chat_ids: e.target.value })} placeholder="123456789" />
                </label>
                <p className="text-[11px] leading-5 text-[#667085]">
                  bot-এর নিজের ID নয় — প্রাপক আগে bot-এ <b>/start</b> দিন (গ্রুপে bot যোগ করে একটা মেসেজ দিন), তারপর
                  {" "}<Link to="/admin/settings?open=social" className="font-semibold text-[#2554C7] hover:underline">সেটিংস → Telegram bot → Chat ID খুঁজুন</Link> থেকে ID নিন।
                </p>
              </div>
            )}

            <div className="flex items-center justify-between rounded-xl border border-[#E4E7EC] px-3 py-2.5">
              <div>
                <p className="text-sm font-semibold text-[#101828]">চালু</p>
                <p className="text-xs text-[#667085]">চালু থাকলে প্রতিদিন নিজে থেকে যাবে</p>
              </div>
              <Switch checked={Boolean(f.enabled)} onChange={(on) => set({ enabled: on })} label="চালু / বন্ধ" />
            </div>
          </>
        )}

        <ErrorLine>{err}</ErrorLine>
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#F2F4F7] pt-3">
          <button type="button" onClick={discard} className="text-xs font-semibold text-[#667085] hover:text-[#B42318]">খসড়া বাদ দিন</button>
          <div className="flex gap-2">
            <Btn variant="outline" className="h-9" onClick={onClose}>পরে করব</Btn>
            <Btn className="h-9" disabled={busy || !f.platform} onClick={save}>
              <i className={`ti ${busy ? "ti-loader-2 animate-spin" : "ti-check"}`} aria-hidden="true" />{item ? "সংরক্ষণ" : "যোগ করুন"}
            </Btn>
          </div>
        </div>
      </div>
    </Modal>
  );
}

const ago = (iso) => {
  if (!iso) return "";
  const min = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (min < 1) return "এইমাত্র";
  if (min < 60) return `${min} মিনিট আগে`;
  if (min < 48 * 60) return `${Math.round(min / 60)} ঘণ্টা আগে`;
  return `${Math.round(min / 1440)} দিন আগে`;
};
const MAIL_STATUS = { sent: ["teal", "গেছে"], pending: ["amber", "বাকি"], sending: ["amber", "যাচ্ছে"], failed: ["red", "ব্যর্থ"] };

/** What came IN from one list item: did my message reach the bot / Page? (e-mail: what happened to what was sent) */
function InboxDialog({ d, onClose, onChats }) {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [adding, setAdding] = useState("");
  const load = useCallback(() => {
    setBusy(true); setErr("");
    getHermesDestinationInbox(d.id).then(({ data: x }) => setData(x)).catch((e) => setErr(errorText(e))).finally(() => setBusy(false));
  }, [d.id]);
  useEffect(() => { load(); }, [load]);
  const look = PLATFORMS[d.platform];
  async function change(chatId, kind) {
    setAdding(chatId); setErr("");
    try { await onChats({ [kind]: chatId }); load(); } catch (e) { setErr(errorText(e)); } finally { setAdding(""); }
  }
  const add = (chatId) => change(chatId, "add");
  return (
    <Modal title={`${d.name} — ইনবক্স`} onClose={onClose} width="max-w-2xl">
      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="flex items-center gap-2 text-xs text-[#667085]">
            <span className={`flex h-7 w-7 items-center justify-center rounded-lg ${look.tile}`}><i className={`ti ${look.icon}`} aria-hidden="true" /></span>
            {d.platform === "email" ? "পাঠানো ইমেইলের অবস্থা" : "এখান থেকে bot / Page-এ আসা মেসেজ"}
          </p>
          <Btn variant="outline" className="h-8" disabled={busy} onClick={load}>
            <i className={`ti ${busy ? "ti-loader-2 animate-spin" : "ti-refresh"}`} aria-hidden="true" />আবার দেখুন
          </Btn>
        </div>
        <ErrorLine>{err}</ErrorLine>
        {!data && !err && <p className="py-6 text-center text-sm text-[#667085]">দেখা হচ্ছে…</p>}
        {data && !data.ok && <p className="rounded-lg bg-[#FFFAEB] px-3 py-2 text-sm text-[#B54708]">{data.note}</p>}

        {data?.ok && d.platform === "telegram" && (
          <>
            {data.missing?.length > 0 && (
              <div className="space-y-1.5 rounded-lg bg-[#FFFAEB] px-3 py-2 text-xs leading-5 text-[#93370D]">
                <p>তালিকার এই chat থেকে কোনো মেসেজ আসেনি — প্রাপককে bot-এ <b>/start</b> বা একটা মেসেজ দিতে বলুন, অথবা ভুল হলে সরান:</p>
                {data.missing.map((c) => (
                  <p key={c} className="flex flex-wrap items-center gap-2">
                    <code className="rounded bg-white px-1.5 text-[#344054]">{c}</code>
                    {c === data.bot_id && <span className="font-semibold text-[#B42318]">এটা bot-এর নিজের ID — এখানে কখনো যাবে না</span>}
                    <button type="button" disabled={adding === c} onClick={() => change(c, "remove")}
                      className="ml-auto rounded-lg border border-[#FDA29B] bg-white px-2.5 py-1 font-semibold text-[#B42318] hover:bg-[#FEF3F2] disabled:opacity-50">সরান</button>
                  </p>
                ))}
              </div>
            )}
            {data.items.length === 0 ? <Empty>গত ২৪ ঘণ্টায় bot-এ কোনো মেসেজ আসেনি।</Empty> : (
              <ul className="divide-y divide-[#F2F4F7] overflow-hidden rounded-xl border border-[#E4E7EC]">
                {data.items.map((it, i) => (
                  <li key={`${it.chat_id}-${i}`} className="flex flex-wrap items-start gap-3 px-3 py-2.5">
                    <i className={`ti ${it.type === "private" ? "ti-user" : "ti-users-group"} mt-0.5 text-[#667085]`} aria-hidden="true" />
                    <div className="min-w-0 flex-1">
                      <p className="flex flex-wrap items-center gap-2 text-sm">
                        <b className="text-[#101828]">{it.chat || it.from || "—"}</b>
                        <code className="rounded bg-[#F2F4F7] px-1.5 text-[11px] text-[#344054]">{it.chat_id}</code>
                        {it.known ? <Badge tone="teal">তালিকায় আছে</Badge> : <Badge tone="gray">তালিকায় নেই</Badge>}
                        <span className="text-[11px] text-[#98A2B3]">{ago(it.at)}</span>
                      </p>
                      <p className="mt-0.5 whitespace-pre-wrap break-words text-sm text-[#344054]">
                        {it.from && it.from !== it.chat ? <span className="text-[#667085]">{it.from}: </span> : null}{it.text}
                      </p>
                    </div>
                    {!it.known && (
                      <Btn variant="outline" className="h-8" disabled={adding === it.chat_id} onClick={() => add(it.chat_id)}>
                        <i className="ti ti-plus" aria-hidden="true" />এই ID যোগ করুন
                      </Btn>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </>
        )}

        {data?.ok && (d.platform === "messenger" || d.platform === "whatsapp") && (
          data.people.length === 0 ? <Empty>কোনো প্রাপক নেই।</Empty> : (
            <ul className="space-y-2">
              {data.people.map((p) => (
                <li key={p.address} className="rounded-xl border border-[#E4E7EC] px-3 py-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="text-sm font-semibold text-[#101828]">{p.name} <span className="font-normal text-[#98A2B3]">{p.address !== p.name ? p.address : ""}</span></p>
                    {d.platform === "messenger" && (p.window_open
                      ? <Badge tone="teal">২৪ ঘণ্টা খোলা · শেষ মেসেজ {ago(p.last_in)}</Badge>
                      : <Badge tone="red">{p.last_in ? `শেষ মেসেজ ${ago(p.last_in)} — রিপোর্ট পৌঁছাবে না` : "কখনো মেসেজ আসেনি — রিপোর্ট পৌঁছাবে না"}</Badge>)}
                    {d.platform === "whatsapp" && <Badge tone={p.last_in ? "teal" : "gray"}>{p.last_in ? `শেষ মেসেজ ${ago(p.last_in)}` : "এই নম্বর থেকে মেসেজ আসেনি"}</Badge>}
                  </div>
                  {p.messages.length > 0 && (
                    <ul className="mt-2 space-y-1">
                      {p.messages.map((m, i) => (
                        <li key={i} className="flex gap-2 text-sm"><span className="w-24 flex-shrink-0 text-[11px] text-[#98A2B3]">{ago(m.at)}</span>
                          <span className="min-w-0 whitespace-pre-wrap break-words text-[#344054]">{m.text}</span></li>
                      ))}
                    </ul>
                  )}
                </li>
              ))}
            </ul>
          )
        )}

        {data?.ok && d.platform === "email" && (
          data.mails.length === 0 ? <Empty>এই ঠিকানায় এখনো কোনো ইমেইল যায়নি।</Empty> : (
            <ul className="divide-y divide-[#F2F4F7] overflow-hidden rounded-xl border border-[#E4E7EC]">
              {data.mails.map((m, i) => {
                const [tone, label] = MAIL_STATUS[m.status] || ["gray", m.status];
                return (
                  <li key={i} className="px-3 py-2.5 text-sm">
                    <p className="flex flex-wrap items-center gap-2"><Badge tone={tone}>{label}</Badge><b className="text-[#101828]">{m.to}</b>
                      <span className="text-[11px] text-[#98A2B3]">{ago(m.sent_at || m.at)}</span></p>
                    <p className="mt-0.5 truncate text-xs text-[#667085]" title={m.subject}>{m.subject}</p>
                    {m.error && <p className="mt-0.5 text-xs text-[#B42318]">{m.error}</p>}
                  </li>
                );
              })}
            </ul>
          )
        )}
        {data?.ok && data.note && <p className="text-[11px] leading-5 text-[#667085]">{data.note}</p>}
      </div>
    </Modal>
  );
}

/** Report recipients on Messenger: chosen from one Page's conversations (search by name / phone). */
function MessengerPicker({ channelId, value, onChange }) {
  const [q, setQ] = useState("");
  const [found, setFound] = useState([]);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!open) return undefined;
    const t = setTimeout(() => findHermesMessengerContacts(q, channelId).then(({ data }) => setFound(data)).catch(() => setFound([])), 250);
    return () => clearTimeout(t);
  }, [q, open, channelId]);
  const chosen = new Set(value.map((c) => c.id));
  return (
    <div className="relative">
      <div className="flex min-h-[2.5rem] flex-wrap items-center gap-1.5 rounded-lg border border-[#D0D5DD] bg-white px-2 py-1 focus-within:border-[#2554C7] focus-within:ring-2 focus-within:ring-[#EEF4FF]">
        {value.map((c) => (
          <span key={c.id} className="inline-flex items-center gap-1 rounded-full bg-[#EEF4FF] px-2 py-0.5 text-xs font-semibold text-[#17368F]">
            {c.name}
            <button type="button" aria-label={`${c.name} বাদ দিন`} onClick={() => onChange(value.filter((x) => x.id !== c.id))}
              className="rounded-full text-[#667085] hover:text-[#D92D20]"><i className="ti ti-x" aria-hidden="true" /></button>
          </span>
        ))}
        <input value={q} onChange={(e) => setQ(e.target.value)} onFocus={() => setOpen(true)} onBlur={() => setTimeout(() => setOpen(false), 150)}
          placeholder={value.length ? "আরও যোগ করুন…" : "নাম / ফোন দিয়ে খুঁজুন"} aria-label="Messenger প্রাপক খুঁজুন"
          className="min-w-[8rem] flex-1 border-0 bg-transparent py-1 text-sm outline-none" />
      </div>
      {open && (
        <ul className="absolute z-20 mt-1 max-h-56 w-full overflow-y-auto rounded-lg border border-[#E4E7EC] bg-white py-1 shadow-lg">
          {found.length === 0 && <li className="px-3 py-2 text-xs text-[#667085]">কিছু পাওয়া যায়নি</li>}
          {found.map((c) => (
            <li key={c.id}>
              <button type="button" disabled={chosen.has(c.id) || value.length >= 10}
                onMouseDown={(e) => e.preventDefault()} onClick={() => { onChange([...value, { id: c.id, name: c.name }]); setQ(""); }}
                className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-sm hover:bg-[#F5F8FF] disabled:opacity-50">
                <span className="truncate">{c.name}</span>
                <span className="flex-shrink-0 text-[11px] text-[#98A2B3]">{chosen.has(c.id) ? "বাছা হয়েছে" : c.last ? formatDateTime(c.last) : ""}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
