import { useCallback, useEffect, useState } from "react";
import { EDGE } from "./socialData.js";
import { listPageReviews, replyPageReview, syncPageReviews } from "../../../api/social.js";
import { formatDateTime } from "../../../utils/format.js";
import { Btn, Empty, ErrorLine, INPUT, errorText } from "../ui.jsx";

// Social Inbox → রিভিউ: Facebook Page recommendations / reviews and the Page's public reply (social_reviews.py).
const KINDS = [
  { key: "", label: "সব", count: "all" },
  { key: "unreplied", label: "উত্তর বাকি", count: "unreplied" },
  { key: "positive", label: "সুপারিশ করেছেন", count: "positive" },
  { key: "negative", label: "সুপারিশ করেননি", count: "negative" },
];

function ReviewCard({ r, onDone }) {
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const positive = r.recommendation === "positive";
  const negative = r.recommendation === "negative";
  async function send() {
    setBusy(true);
    setError("");
    try {
      await replyPageReview(r.id, text.trim());
      setText("");
      setOpen(false);
      onDone();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <li className={`px-2.5 py-3 md:px-3 lg:px-4 ${negative && !r.replied_at ? "bg-[#FFFBFA]" : ""}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-bold ${positive ? "bg-[#ECFDF3] text-[#067647]" : negative ? "bg-[#FEF3F2] text-[#B42318]" : "bg-[#F2F4F7] text-[#475467]"}`}>
            <i className={`ti ${positive ? "ti-thumb-up" : negative ? "ti-thumb-down" : "ti-star"}`} aria-hidden="true" />
            {positive ? "সুপারিশ করেছেন" : negative ? "সুপারিশ করেননি" : r.rating ? `${r.rating} তারা` : "রিভিউ"}
          </span>
          <span className="text-sm font-bold text-[#101828]">{r.reviewer_name || "একজন অতিথি"}</span>
        </div>
        <span className="text-[11px] text-[#667085]">{r.page} · {r.created_time ? formatDateTime(r.created_time) : ""}</span>
      </div>
      <p className="mt-2 whitespace-pre-wrap text-sm text-[#344054]">{r.text || <span className="text-[#98A2B3]">(লেখা নেই)</span>}</p>
      {r.replied_at && (
        <div className="mt-2 rounded-lg bg-[#F5F8FF] px-3 py-2 text-xs text-[#344054]">
          <div className="mb-0.5 font-bold text-[#17368F]"><i className="ti ti-corner-down-right mr-1" aria-hidden="true" />Page-এর উত্তর · {r.replied_by} · {formatDateTime(r.replied_at)}</div>
          <div className="whitespace-pre-wrap">{r.reply_text}</div>
        </div>
      )}
      <div className="mt-2 flex flex-wrap items-center gap-2">
        {r.can_reply ? (
          !open && <Btn variant={r.replied_at ? "outline" : "primary"} onClick={() => setOpen(true)}><i className="ti ti-message-reply" aria-hidden="true" />{r.replied_at ? "আবার উত্তর দিন" : "উত্তর দিন"}</Btn>
        ) : <span className="text-[11px] text-[#98A2B3]">পুরোনো স্টার রেটিং — উত্তর Facebook-এ দিতে হবে</span>}
        {r.link && <a href={r.link} target="_blank" rel="noreferrer" className="text-xs font-bold text-[#2554C7] hover:underline"><i className="ti ti-external-link mr-0.5" aria-hidden="true" />Facebook-এ দেখুন</a>}
      </div>
      {open && (
        <div className="mt-2 space-y-2">
          <textarea value={text} onChange={(e) => setText(e.target.value)} rows={3} className={INPUT} aria-label="উত্তর"
            placeholder="Page-এর নামে সবার সামনে উত্তর যাবে" />
          <div className="flex gap-2">
            <Btn disabled={busy || !text.trim()} onClick={send}><i className={`ti ${busy ? "ti-loader-2 animate-spin" : "ti-send"}`} aria-hidden="true" />পাঠান</Btn>
            <Btn variant="outline" onClick={() => setOpen(false)}>বাতিল</Btn>
          </div>
        </div>
      )}
      <div className="mt-1"><ErrorLine>{error}</ErrorLine></div>
    </li>
  );
}

export default function SocialReviewsTab() {
  const [kind, setKind] = useState("");
  const [page, setPage] = useState("");
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const load = useCallback(() => {
    listPageReviews({ kind: kind || undefined, channel_id: page || undefined })
      .then(({ data: d }) => setData(d)).catch((err) => setError(errorText(err)));
  }, [kind, page]);
  useEffect(() => {
    load();
    window.addEventListener("qf:social", load);
    return () => window.removeEventListener("qf:social", load);
  }, [load]);
  async function sync() {
    setBusy(true);
    setError("");
    setNote("");
    try {
      const { data: d } = await syncPageReviews();
      setNote(d.errors?.length ? d.errors.join(" · ") : d.new ? `${d.new}টি নতুন রিভিউ এসেছে` : "নতুন রিভিউ নেই");
      load();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="flex h-full min-h-0 flex-col gap-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1" role="group" aria-label="রিভিউর ধরন">
          {KINDS.map((k) => (
            <button key={k.key} type="button" onClick={() => setKind(k.key)} aria-pressed={kind === k.key}
              className={`rounded-full px-3 py-1 text-xs font-bold ${kind === k.key ? "bg-[#2554C7] text-white" : "bg-[#F2F4F7] text-[#344054] hover:bg-[#EEF4FF]"}`}>
              {k.label}{data?.counts ? ` (${data.counts[k.count] ?? 0})` : ""}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-2">
          {(data?.pages || []).length > 1 && (
            <select value={page} onChange={(e) => setPage(e.target.value)} aria-label="Page" className={`${INPUT} !w-48 !py-1.5`}>
              <option value="">সব Page</option>
              {data.pages.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          )}
          <Btn variant="outline" disabled={busy} onClick={sync}>
            <i className={`ti ${busy ? "ti-loader-2 animate-spin" : "ti-refresh"}`} aria-hidden="true" />এখনই আনুন
          </Btn>
        </div>
      </div>
      <p className="text-xs text-[#667085]">Facebook Page-এর সুপারিশ / রিভিউ (Instagram-এ রিভিউ নেই)। প্রতি ৩০ মিনিটে নিজে আনে। নাম Meta অনেক সময় দেয় না, তখন “একজন অতিথি” দেখায়।</p>
      {note && <div className="rounded-lg bg-[#F5F8FF] px-3 py-2 text-xs text-[#344054]">{note}</div>}
      <ErrorLine>{error}</ErrorLine>
      {!data && !error && <div className="text-sm text-[#667085]">লোড হচ্ছে…</div>}
      {data && data.reviews.length === 0 && <Empty flat>এখানে কোনো রিভিউ নেই।</Empty>}
      {data?.reviews.length > 0 && (
        <ul className={`min-h-0 flex-1 divide-y divide-[#F2F4F7] overflow-y-auto border-t border-[#E4E7EC] ${EDGE}`}>
          {data.reviews.map((r) => <ReviewCard key={r.id} r={r} onDone={load} />)}
        </ul>
      )}
    </div>
  );
}
