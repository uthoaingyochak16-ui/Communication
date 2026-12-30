import { useRef, useState } from "react";
import { exportSocialChats, getHistoryTargets, importContactHistory } from "../../../api/social.js";
import { Btn, INPUT } from "../ui.jsx";
import { PopCard } from "./leadParts.jsx";
import { CHANNELS, channelMeta, contactTitle } from "./socialData.js";

// the columns staff can pick (same keys as backend/app/routers/social_export.py)
const COLUMNS = [
  ["date", "তারিখ"], ["time", "সময়"], ["platform", "প্ল্যাটফর্ম"], ["page", "Page / অ্যাকাউন্ট"],
  ["guest_name", "অতিথির নাম"], ["phone", "মোবাইল"], ["email", "ইমেইল"], ["direction", "দিক (আসা / যাওয়া)"],
  ["sender", "কে লিখেছে"], ["message", "মেসেজ"], ["attachments", "ফাইলের লিংক"], ["guest_id", "প্রোফাইল ID"],
  ["platform_user_id", "প্ল্যাটফর্ম ইউজার ID"],
];
const DEFAULT_COLUMNS = ["date", "time", "platform", "page", "guest_name", "phone", "sender", "message"];
const FORMATS = [
  ["csv", "Excel (CSV)", "ti-file-spreadsheet"],
  ["txt", "চ্যাট আকারে (TXT)", "ti-file-text"],
  ["json", "JSON", "ti-braces"],
  ["zip", "ZIP — অতিথি অনুযায়ী আলাদা ফাইল", "ti-file-zip"],
];
const HISTORY_PARALLEL = 3; // guests whose earlier chats are fetched from Meta at the same time

/** The server answers a failed download with a JSON blob: show its message. */
async function blobError(err) {
  const data = err.response?.data;
  if (data instanceof Blob) {
    try {
      return JSON.parse(await data.text()).detail || "ডাউনলোড করা যায়নি";
    } catch {
      return "ডাউনলোড করা যায়নি";
    }
  }
  return err.response?.data?.detail || "ডাউনলোড করা যায়নি";
}

/** Download chats: this conversation, all of this guest's platforms, every guest of one Page, or every guest of
 *  every Page — optionally after bringing each guest's earlier chats (from before the Page was connected) from Meta. */
export default function ChatExportModal({ contact = null, accounts = [], canBulk = false, onClose }) {
  const [scope, setScope] = useState(contact ? "chat" : "page");
  const [channel, setChannel] = useState("");
  const [channelId, setChannelId] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [sentBy, setSentBy] = useState("");
  const [q, setQ] = useState("");
  const [columns, setColumns] = useState(DEFAULT_COLUMNS);
  const [format, setFormat] = useState(contact ? "csv" : "zip");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [withHistory, setWithHistory] = useState(false); // fetch the earlier chats from Meta first
  const [onlyMissing, setOnlyMissing] = useState(true); // … only for guests never fetched before
  const [progress, setProgress] = useState(null); // { done, total, failed, label }
  const stopRef = useRef(false);

  const scopes = [
    ...(contact ? [["chat", "শুধু এই কথোপকথন"]] : []),
    ...(contact?.guest_id ? [["guest", "এই অতিথির সব প্ল্যাটফর্মের চ্যাট"]] : []),
    ...(canBulk ? [["page", "একটি Page-এর সব অতিথি"], ["all", "সব Page-এর সব অতিথি (একসাথে)"]] : []),
  ];
  const bulk = scope === "all" || scope === "page";
  const pageScope = scope === "page";
  const historyPossible = bulk || ((scope === "chat" || scope === "guest") && ["messenger", "instagram"].includes(contact?.channel));
  const pageMissing = pageScope && !channelId;
  const shownAccounts = accounts.filter((a) => !channel || a.channel === channel);
  const toggleColumn = (key) => setColumns((cur) => (cur.includes(key) ? cur.filter((k) => k !== key) : [...cur, key]));

  /** Bring the earlier chats of every guest in this download from Meta, a few at a time, with progress. */
  async function fetchHistory() {
    let ids = [];
    if (bulk) {
      setProgress({ done: 0, total: 0, failed: 0, label: "কোন অতিথিদের আগের চ্যাট আনা যাবে দেখা হচ্ছে…" });
      const { data } = await getHistoryTargets({
        channel: channel || undefined, channel_id: pageScope ? channelId : channelId || undefined, only_missing: onlyMissing || undefined,
      });
      ids = data.ids || [];
    } else if (contact) {
      ids = [contact.id];
    }
    if (!ids.length) return;
    let done = 0;
    let failed = 0;
    setProgress({ done, total: ids.length, failed, label: "Meta থেকে আগের চ্যাট আনা হচ্ছে…" });
    const queue = [...ids];
    const worker = async () => {
      while (queue.length && !stopRef.current) {
        const id = queue.shift();
        try { await importContactHistory(id); } catch { failed += 1; }
        done += 1;
        setProgress({ done, total: ids.length, failed, label: "Meta থেকে আগের চ্যাট আনা হচ্ছে…" });
      }
    };
    await Promise.all(Array.from({ length: Math.min(HISTORY_PARALLEL, ids.length) }, worker));
  }

  async function download() {
    if (!columns.length) return setError("অন্তত একটি কলাম বাছুন");
    if (pageMissing) return setError("কোন Page / অ্যাকাউন্ট তা বাছুন");
    setBusy(true);
    setError("");
    stopRef.current = false;
    try {
      if (withHistory && historyPossible) await fetchHistory();
      if (stopRef.current) throw new Error("থামানো হয়েছে");
      setProgress((p) => (p ? { ...p, label: "ফাইল তৈরি হচ্ছে…" } : { done: 0, total: 0, failed: 0, label: "ফাইল তৈরি হচ্ছে…" }));
      const params = {
        contact_id: scope === "chat" ? contact.id : undefined,
        guest_id: scope === "guest" ? contact.guest_id : undefined,
        channel: (bulk || scope === "guest") && channel ? channel : undefined,
        channel_id: bulk && channelId ? channelId : undefined,
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
        sent_by: sentBy || undefined,
        q: q.trim() || undefined,
        columns: columns.join(","),
        format,
      };
      const res = await exportSocialChats(params);
      const name = /filename="([^"]+)"/.exec(res.headers?.["content-disposition"] || "")?.[1] || `social-chat.${format}`;
      const url = URL.createObjectURL(res.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = name;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
      onClose();
    } catch (err) {
      setError(err?.response ? await blobError(err) : err?.message || "ডাউনলোড করা যায়নি");
    } finally {
      setBusy(false);
      setProgress(null);
    }
  }

  const label = "mb-1 block text-[11px] font-bold text-[#344054]";
  return (
    <PopCard
      title="চ্যাট ডাউনলোড"
      subtitle={contact ? contactTitle(contact) : "যেভাবে দরকার ফিল্টার করে নামান"}
      icon="ti-download"
      width="max-w-xl"
      busy={busy}
      onClose={onClose}
      footer={(
        <>
          {error && <span className="mr-auto text-xs font-semibold text-[#B42318]">{error}</span>}
          {busy && progress?.total > 0
            ? <Btn variant="outline" onClick={() => { stopRef.current = true; }}>থামান</Btn>
            : <Btn variant="outline" onClick={onClose} disabled={busy}>বাতিল</Btn>}
          <Btn onClick={download} disabled={busy || pageMissing}>
            <i className={`ti ${busy ? "ti-loader-2 animate-spin" : "ti-download"}`} aria-hidden="true" /> {busy ? "তৈরি হচ্ছে…" : "ডাউনলোড"}
          </Btn>
        </>
      )}
    >
      <div className="space-y-4">
        {scopes.length > 1 && (
          <div>
            <span className={label}>কোন চ্যাট</span>
            <div className="flex flex-wrap gap-1.5">
              {scopes.map(([key, text]) => (
                <button key={key} type="button" onClick={() => setScope(key)}
                  className={`rounded-full px-3 py-1 text-xs font-semibold transition ${scope === key ? "bg-[#2554C7] text-white" : "bg-[#F2F4F7] text-[#475467] hover:bg-[#EEF4FF]"}`}>
                  {text}
                </button>
              ))}
            </div>
          </div>
        )}

        <div className="grid grid-cols-2 gap-3">
          {(bulk || scope === "guest") && (
            <label className={bulk ? "" : "col-span-2"}>
              <span className={label}>প্ল্যাটফর্ম</span>
              <select value={channel} onChange={(e) => { setChannel(e.target.value); setChannelId(""); }} className={INPUT}>
                <option value="">সব প্ল্যাটফর্ম</option>
                {CHANNELS.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
              </select>
            </label>
          )}
          {bulk && (
            <label>
              <span className={label}>Page / অ্যাকাউন্ট{pageScope && <span className="text-[#D92D20]"> *</span>}</span>
              <select value={channelId} onChange={(e) => setChannelId(e.target.value)} className={INPUT}>
                <option value="">{pageScope ? "— Page বাছুন —" : "সব Page"}</option>
                {shownAccounts.map((a) => <option key={a.id} value={a.id}>{channelMeta(a.channel).label} · {a.name}</option>)}
              </select>
            </label>
          )}
          <label>
            <span className={label}>যে তারিখ থেকে</span>
            <input type="date" value={dateFrom} max={dateTo || undefined} onChange={(e) => setDateFrom(e.target.value)} className={INPUT} />
          </label>
          <label>
            <span className={label}>যে তারিখ পর্যন্ত</span>
            <input type="date" value={dateTo} min={dateFrom || undefined} onChange={(e) => setDateTo(e.target.value)} className={INPUT} />
          </label>
          <label>
            <span className={label}>কার মেসেজ</span>
            <select value={sentBy} onChange={(e) => setSentBy(e.target.value)} className={INPUT}>
              <option value="">সবার</option>
              <option value="customer">শুধু অতিথির</option>
              <option value="staff">শুধু আমাদের (স্টাফ + অটো)</option>
              <option value="user">শুধু স্টাফের</option>
              <option value="ai">শুধু অটো-মেসেজ</option>
            </select>
          </label>
          <label>
            <span className={label}>যে লেখা আছে</span>
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="যেমন: ভর্তি" className={INPUT} />
          </label>
        </div>

        <div>
          <div className="mb-1 flex items-center justify-between">
            <span className={label}>কোন তথ্য থাকবে</span>
            <span className="flex gap-2 text-[11px] font-semibold">
              <button type="button" onClick={() => setColumns(COLUMNS.map(([k]) => k))} className="text-[#2554C7] hover:underline">সব</button>
              <button type="button" onClick={() => setColumns(DEFAULT_COLUMNS)} className="text-[#667085] hover:underline">ডিফল্ট</button>
            </span>
          </div>
          <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-3">
            {COLUMNS.map(([key, text]) => (
              <label key={key} className={`flex cursor-pointer items-center gap-1.5 rounded-lg border px-2 py-1.5 text-xs transition ${columns.includes(key) ? "border-[#84ADFF] bg-[#F5F8FF] font-semibold text-[#17368F]" : "border-[#E4E7EC] text-[#475467]"}`}>
                <input type="checkbox" checked={columns.includes(key)} onChange={() => toggleColumn(key)} className="accent-[#2554C7]" />
                {text}
              </label>
            ))}
          </div>
        </div>

        {historyPossible && (
          <div className="rounded-xl border border-[#E4E7EC] bg-[#F9FAFB] p-3">
            <label className="flex cursor-pointer items-start gap-2 text-xs font-semibold text-[#344054]">
              <input type="checkbox" checked={withHistory} onChange={(e) => setWithHistory(e.target.checked)} className="mt-0.5 accent-[#2554C7]" />
              <span>
                আগের ইতিহাসও নিন — Page সফটওয়্যারে যুক্ত করার আগের চ্যাট Meta থেকে এনে তারপর ডাউনলোড
                <span className="mt-0.5 block font-normal text-[#667085]">শুধু Messenger ও Instagram (WhatsApp আগের মেসেজ দেয় না)। অনেক অতিথি হলে কিছু সময় লাগবে।</span>
              </span>
            </label>
            {withHistory && bulk && (
              <label className="mt-2 flex cursor-pointer items-center gap-2 pl-6 text-[11px] text-[#475467]">
                <input type="checkbox" checked={onlyMissing} onChange={(e) => setOnlyMissing(e.target.checked)} className="accent-[#2554C7]" />
                শুধু যাঁদের আগের চ্যাট আগে কখনো আনা হয়নি (দ্রুত)
              </label>
            )}
            {progress && (
              <div className="mt-2" role="status" aria-live="polite">
                <div className="mb-1 flex justify-between text-[11px] font-semibold text-[#344054]">
                  <span>{progress.label}</span>
                  {progress.total > 0 && <span>{progress.done}/{progress.total}{progress.failed ? ` · ${progress.failed}টি পাওয়া যায়নি` : ""}</span>}
                </div>
                {progress.total > 0 && (
                  <div className="h-1.5 overflow-hidden rounded-full bg-[#EAECF0]">
                    <div className="h-full rounded-full bg-[#2554C7] transition-[width]" style={{ width: `${Math.round((progress.done / progress.total) * 100)}%` }} />
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        <div>
          <span className={label}>ফাইলের ধরন</span>
          <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-4">
            {FORMATS.map(([key, text, icon]) => (
              <button key={key} type="button" onClick={() => setFormat(key)}
                className={`flex flex-col items-center gap-0.5 rounded-lg border px-2 py-2 text-[11px] font-semibold transition ${format === key ? "border-[#2554C7] bg-[#EEF4FF] text-[#17368F]" : "border-[#E4E7EC] text-[#475467] hover:bg-[#F9FAFB]"}`}>
                <i className={`ti ${icon} text-lg`} aria-hidden="true" />{text}
              </button>
            ))}
          </div>
        </div>
      </div>
    </PopCard>
  );
}
