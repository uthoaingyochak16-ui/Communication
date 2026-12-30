import { useCallback, useEffect, useState } from "react";
import { createSoftwareFeedback, listSoftwareFeedback, replySoftwareFeedback } from "../../../api/guest.js";
import { useRealtimeRefresh } from "../../../realtime/RealtimeContext.jsx";
import { refreshShared } from "../../../utils/sharedCount.js";
import { toCsv } from "../../../utils/csv.js";
import { formatDateTime } from "../../../utils/format.js";
import { localDate } from "../../../utils/localTime.js";


const CATEGORY_LABELS = {
  feedback: "সাধারণ ফিডব্যাক",
  complaint: "অভিযোগ",
  problem: "সমস্যা",
  suggestion: "উন্নয়নের পরামর্শ",
};


const csvDate = (value) => (value ? formatDateTime(value) : "");

// every feedback the super admin can see, as a CSV that Excel / Google Sheets open
// with the Bengali text intact (UTF-8 BOM)
function downloadFeedbackCsv(items) {
  const headers = ["ID", "Date", "User", "Email", "Type", "Subject", "Message", "Reply", "Replied by", "Replied at"];
  const rows = items.map((item) => [
    item.id,
    csvDate(item.created_at),
    item.user_name || "",
    item.user_email || "",
    CATEGORY_LABELS[item.category] || item.category || "",
    item.subject || "",
    item.message || "",
    item.reply || "",
    item.replied_by_name || "",
    csvDate(item.replied_at),
  ]);
  const blob = new Blob(["\uFEFF" + toCsv([headers, ...rows])], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `software-feedback-${localDate()}.csv`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}


export default function FeedbackSection({ currentUser, onBack }) {
  const isSuperAdmin = Boolean(currentUser?.is_super_admin);
  const [items, setItems] = useState([]);
  const [form, setForm] = useState({ category: "feedback", subject: "", message: "" });
  const [replies, setReplies] = useState({});
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const response = await listSoftwareFeedback();
      setItems(response.data);
      setError("");
      refreshShared("software-feedback-unread", { force: true });
    } catch (err) {
      setError(err.response?.data?.detail || "ফিডব্যাক লোড করা যায়নি।");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);
  useRealtimeRefresh(["software_feedbacks"], load, 500);

  async function submit(event) {
    event.preventDefault();
    if (!form.message.trim()) return;
    setBusy(true);
    try {
      await createSoftwareFeedback(form);
      setForm({ category: "feedback", subject: "", message: "" });
      await load();
    } catch (err) {
      setError(err.response?.data?.detail || "ফিডব্যাক পাঠানো যায়নি।");
    } finally {
      setBusy(false);
    }
  }

  async function sendReply(id) {
    const reply = (replies[id] || "").trim();
    if (!reply) return;
    setBusy(true);
    try {
      await replySoftwareFeedback(id, reply);
      setReplies((current) => ({ ...current, [id]: "" }));
      await load();
    } catch (err) {
      setError(err.response?.data?.detail || "উত্তর পাঠানো যায়নি।");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto max-w-4xl px-3 py-3">
      <button onClick={onBack} className="back-button">সেটিংসে ফিরে যান</button>
      <div className="mt-4 mb-5 flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="mt-1 text-xs text-[#667085]">
            {isSuperAdmin ? "সব account holder-এর feedback দেখুন এবং সরাসরি উত্তর দিন।" : "Software-এর সমস্যা, অভিযোগ বা উন্নয়নের পরামর্শ সরাসরি Super Admin-কে জানান।"}
          </p>
        </div>
        {isSuperAdmin && (
          <button type="button" disabled={loading || items.length === 0} onClick={() => downloadFeedbackCsv(items)}
            className="shrink-0 rounded-lg border border-[#D0D5DD] bg-white px-3 py-2 text-xs font-bold text-[#344054] hover:bg-[#F9FAFB] disabled:opacity-50">
            ⬇ ফিডব্যাক লিস্ট ডাউনলোড (CSV{items.length ? `, ${items.length}টি` : ""})
          </button>
        )}
      </div>

      {!isSuperAdmin && (
        <form onSubmit={submit} className="mb-5 rounded-2xl border border-[#D9E2F2] bg-white p-4 shadow-sm">
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="text-xs font-bold text-[#344054]">ধরন
              <select value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })} className="mt-1.5 w-full rounded-lg border border-[#D0D5DD] px-3 py-2.5 text-sm outline-none focus:border-[#2554C7]">
                {Object.entries(CATEGORY_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </label>
            <label className="text-xs font-bold text-[#344054]">বিষয়
              <input value={form.subject} maxLength={200} onChange={(e) => setForm({ ...form, subject: e.target.value })} placeholder="সংক্ষিপ্ত বিষয় (ঐচ্ছিক)" className="mt-1.5 w-full rounded-lg border border-[#D0D5DD] px-3 py-2.5 text-sm outline-none focus:border-[#2554C7]" />
            </label>
          </div>
          <label className="mt-3 block text-xs font-bold text-[#344054]">বিস্তারিত
            <textarea required rows={5} value={form.message} onChange={(e) => setForm({ ...form, message: e.target.value })} placeholder="কী সমস্যা হচ্ছে বা কী উন্নতি চান বিস্তারিত লিখুন…" className="mt-1.5 w-full resize-y rounded-lg border border-[#D0D5DD] px-3 py-2.5 text-sm leading-6 outline-none focus:border-[#2554C7]" />
          </label>
          <div className="mt-3 flex justify-end">
            <button disabled={busy || !form.message.trim()} className="rounded-lg bg-[#2554C7] px-4 py-2.5 text-xs font-bold text-white disabled:opacity-50">{busy ? "পাঠানো হচ্ছে…" : "Super Admin-কে পাঠান"}</button>
          </div>
        </form>
      )}

      {error && <div className="mb-3 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">{error}</div>}
      {loading ? <div className="py-10 text-center text-sm text-[#667085]">লোড হচ্ছে…</div> : items.length === 0 ? (
        <div className="rounded-xl border border-dashed border-[#D0D5DD] bg-white py-14 text-center text-sm text-[#98A2B3]">এখনও কোনো ফিডব্যাক নেই।</div>
      ) : (
        <div className="space-y-3">
          {items.map((item) => (
            <article key={item.id} className="rounded-2xl border border-[#E4E7EC] bg-white p-4 shadow-sm">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-full bg-[#EEF4FF] px-2 py-1 text-[10px] font-bold text-[#2554C7]">{CATEGORY_LABELS[item.category] || "ফিডব্যাক"}</span>
                    {item.unread && <span className="rounded-full bg-rose-100 px-2 py-1 text-[10px] font-bold text-rose-700">নতুন</span>}
                  </div>
                  <h2 className="mt-2 text-sm font-black text-[#101828]">{item.subject || "বিষয় দেওয়া হয়নি"}</h2>
                  {isSuperAdmin && <p className="mt-0.5 text-xs text-[#667085]">{item.user_name}{item.user_email ? ` · ${item.user_email}` : ""}</p>}
                </div>
                <time className="text-[11px] text-[#98A2B3]">{formatDateTime(item.created_at)}</time>
              </div>
              <p className="mt-3 whitespace-pre-wrap text-sm leading-6 text-[#344054]">{item.message}</p>

              {item.reply && (
                <div className="mt-4 rounded-xl border border-emerald-200 bg-emerald-50 p-3">
                  <div className="text-xs font-black text-emerald-800">Super Admin-এর উত্তর</div>
                  <p className="mt-1 whitespace-pre-wrap text-sm leading-6 text-emerald-950">{item.reply}</p>
                  {item.replied_at && <time className="mt-1 block text-[10px] text-emerald-700">{formatDateTime(item.replied_at)}</time>}
                </div>
              )}

              {isSuperAdmin && (
                <div className="mt-4 flex flex-col gap-2 sm:flex-row">
                  <textarea rows={2} value={replies[item.id] ?? item.reply ?? ""} onChange={(e) => setReplies((current) => ({ ...current, [item.id]: e.target.value }))} placeholder="উত্তর লিখুন…" className="min-h-16 flex-1 resize-y rounded-lg border border-[#D0D5DD] px-3 py-2 text-sm outline-none focus:border-[#2554C7]" />
                  <button type="button" disabled={busy || !(replies[item.id] ?? item.reply ?? "").trim()} onClick={() => sendReply(item.id)} className="self-end rounded-lg bg-[#2554C7] px-4 py-2.5 text-xs font-bold text-white disabled:opacity-50">{item.reply ? "উত্তর আপডেট করুন" : "উত্তর দিন"}</button>
                </div>
              )}
            </article>
          ))}
        </div>
      )}
    </main>
  );
}
