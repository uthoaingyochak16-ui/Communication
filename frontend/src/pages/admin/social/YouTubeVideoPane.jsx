import { useCallback, useEffect, useState } from "react";
import { listYouTubeComments, replyYouTubeComment } from "../../../api/youtube.js";
import { formatDateTime } from "../../../utils/format.js";
import { Badge, Btn, Empty, ErrorLine, INPUT, errorText } from "../ui.jsx";

// YouTube inside ইনবক্স → পোস্ট (19 Dec 2026, user: "sob post contant ek jaigai", no second tab bar): the channel's
// videos come into the same post list as Facebook / Instagram (logo on each row, platform filter "YouTube");
// this file is the right-hand pane — one video's comments (or the newest comments over every video), reply as the
// channel. backend/app/youtube_inbox.py · social.comments
const n = (v) => Number(v || 0).toLocaleString("bn-BD");

function Thread({ t, videoTitle, channelTitle, onReplied }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  async function send() {
    setBusy(true); setErr("");
    try {
      const { data } = await replyYouTubeComment(t.id, text.trim(), t.channel_id || "");
      onReplied(t.id, data);
      setText(""); setOpen(false);
    } catch (e) { setErr(errorText(e)); } finally { setBusy(false); }
  }
  return (
    <li className={`px-4 py-3 ${t.answered ? "" : "bg-[#FFFBF5]"}`}>
      <div className="flex items-start gap-2.5">
        {t.author_pic ? <img src={t.author_pic} alt="" className="h-8 w-8 flex-shrink-0 rounded-full object-cover" referrerPolicy="no-referrer" />
          : <span className="flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-full bg-[#F2F4F7] text-xs font-bold text-[#475467]">{(t.author || "?").slice(0, 1)}</span>}
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px] text-[#667085]">
            <span className="text-xs font-bold text-[#101828]">{t.author || "একজন দর্শক"}</span>
            <span>{t.at ? formatDateTime(t.at) : ""}</span>
            {t.answered ? <Badge tone="teal">উত্তর দেওয়া</Badge> : <Badge tone="amber">উত্তর বাকি</Badge>}
            {channelTitle && <span className="inline-flex items-center gap-0.5 font-semibold text-[#B42318]"><i className="ti ti-brand-youtube" aria-hidden="true" />{channelTitle}</span>}
            {videoTitle && <span className="max-w-[16rem] truncate" title={videoTitle}><i className="ti ti-movie mr-0.5" aria-hidden="true" />{videoTitle}</span>}
          </div>
          <p className="mt-1 whitespace-pre-wrap break-words text-sm text-[#344054]">{t.text}</p>
          {t.replies?.length > 0 && (
            <ul className="mt-2 space-y-1.5 border-l-2 border-[#E4E7EC] pl-3">
              {t.replies.map((r) => (
                <li key={r.id} className="text-xs">
                  <span className={`font-bold ${r.mine ? "text-[#B42318]" : "text-[#344054]"}`}>{r.author}{r.mine ? " (চ্যানেল)" : ""}</span>
                  <span className="ml-1.5 text-[11px] text-[#98A2B3]">{r.at ? formatDateTime(r.at) : ""}</span>
                  <p className="whitespace-pre-wrap break-words text-[#475467]">{r.text}</p>
                </li>
              ))}
              {t.reply_count > t.replies.length && <li className="text-[11px] text-[#98A2B3]">আরও {n(t.reply_count - t.replies.length)}টি উত্তর YouTube-এ</li>}
            </ul>
          )}
          {t.replied_by && <div className="mt-1 text-[11px] text-[#667085]">এখান থেকে উত্তর দিয়েছেন: {t.replied_by}</div>}
          <div className="mt-1.5 flex flex-wrap items-center gap-2">
            {t.can_reply !== false && !open && (
              <Btn variant={t.answered ? "ghost" : "outline"} className="h-7 py-0" onClick={() => setOpen(true)}><i className="ti ti-message-reply" aria-hidden="true" />উত্তর দিন</Btn>
            )}
            <a href={`https://www.youtube.com/watch?v=${t.video_id}&lc=${t.comment_id || t.id}`} target="_blank" rel="noreferrer"
              className="text-[11px] font-bold text-[#2554C7] hover:underline"><i className="ti ti-external-link mr-0.5" aria-hidden="true" />YouTube-এ দেখুন</a>
          </div>
          {open && (
            <form className="mt-2 space-y-1.5" onSubmit={(e) => { e.preventDefault(); if (text.trim()) send(); }}>
              <textarea value={text} onChange={(e) => setText(e.target.value)} rows={2} autoFocus aria-label="YouTube কমেন্টের উত্তর"
                placeholder="চ্যানেলের নামে উত্তর — সবাই দেখবেন" className={`${INPUT} w-full resize-y`} />
              <div className="flex gap-2">
                <Btn type="submit" className="h-8" disabled={busy || !text.trim()}>
                  <i className={`ti ${busy ? "ti-loader-2 animate-spin" : "ti-send"}`} aria-hidden="true" />পাঠান
                </Btn>
                <Btn variant="outline" className="h-8" onClick={() => { setOpen(false); setText(""); setErr(""); }}>বাতিল</Btn>
              </div>
              <ErrorLine>{err}</ErrorLine>
            </form>
          )}
        </div>
      </div>
    </li>
  );
}

/** The open YouTube video in the post list (video = {id, title, url, thumb, views, likes, comments, published}),
 *  or video = null: the newest comments over every video of the channel (titleOf names each comment's video). */
export function YouTubeVideoPane({ video, channel, manyChannels = false, titleOf = {}, onBack }) {
  const vid = video?.id || "";
  const [threads, setThreads] = useState(null);
  const [next, setNext] = useState("");
  const [filter, setFilter] = useState("");  // "" | "open"
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async (page = "") => {
    setBusy(true); setErr("");
    if (!page) setThreads(null);
    try {
      const { data } = await listYouTubeComments(vid, page, video?.channel_id || "");
      setThreads((cur) => (page ? [...(cur || []), ...data.threads] : data.threads));
      setNext(data.next || "");
    } catch (e) { setErr(errorText(e)); setThreads((cur) => cur || []); } finally { setBusy(false); }
  }, [vid, video?.channel_id]);
  useEffect(() => { load(); }, [load]);

  const shown = (threads || []).filter((t) => filter !== "open" || !t.answered);
  const open = (threads || []).filter((t) => !t.answered).length;
  const onReplied = (id, reply) => setThreads((cur) => cur.map((t) => (t.id === id
    ? { ...t, answered: true, replies: [...t.replies, reply], reply_count: t.reply_count + 1 } : t)));

  return (
    <div className="flex h-full min-h-0 flex-col overflow-hidden bg-white">
      <div className="flex items-start gap-2.5 border-b border-[#EAECF0] p-2.5">
        <button type="button" onClick={onBack} aria-label="পোস্টের তালিকায় ফিরুন"
          className="flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-lg text-[#475467] hover:bg-[#F2F4F7] lg:hidden">
          <i className="ti ti-arrow-left text-lg" aria-hidden="true" />
        </button>
        {video?.thumb ? (
          <a href={video.url} target="_blank" rel="noreferrer" className="relative flex-shrink-0" title="YouTube-এ ভিডিও দেখুন">
            <img src={video.thumb} alt="" className="h-14 w-24 rounded-lg bg-[#F2F4F7] object-cover" />
            <span className="absolute inset-0 flex items-center justify-center"><i className="ti ti-brand-youtube-filled text-2xl text-[#FF0000] drop-shadow" aria-hidden="true" /></span>
          </a>
        ) : (
          <span className="flex h-14 w-14 flex-shrink-0 items-center justify-center rounded-lg bg-[#FEF3F2]"><i className="ti ti-brand-youtube text-2xl text-[#FF0000]" aria-hidden="true" /></span>
        )}
        <div className="min-w-0 flex-1">
          <div className="truncate text-xs font-semibold text-[#667085]">{video?.channel_title || (video ? channel?.title : "সব চ্যানেল") || "YouTube"}</div>
          <div className="line-clamp-2 text-sm font-bold text-[#101828]" title={video?.title}>{video ? video.title : "সব ভিডিওর নতুন কমেন্ট"}</div>
          {video && (
            <div className="mt-0.5 flex flex-wrap items-center gap-x-3 text-[11px] text-[#667085]">
              <span>{video.published ? formatDateTime(video.published) : ""}</span>
              <span><i className="ti ti-eye" aria-hidden="true" /> {n(video.views)}</span>
              <span><i className="ti ti-thumb-up" aria-hidden="true" /> {n(video.likes)}</span>
              <span><i className="ti ti-message" aria-hidden="true" /> {n(video.comments)}</span>
              {video.privacy && video.privacy !== "public" && <span className="text-[#B54708]">({video.privacy})</span>}
              <a href={video.url} target="_blank" rel="noreferrer" className="font-bold text-[#2554C7] hover:underline">YouTube-এ দেখুন</a>
            </div>
          )}
        </div>
        <Btn variant="ghost" className="h-8 py-0" aria-label="কমেন্ট আবার আনুন" title="কমেন্ট আবার আনুন" onClick={() => load()}>
          <i className={`ti ti-refresh ${busy ? "animate-spin" : ""}`} aria-hidden="true" />
        </Btn>
      </div>
      <div className="flex items-center gap-1 border-b border-[#F2F4F7] px-2.5 py-1.5" role="group" aria-label="কমেন্ট ফিল্টার">
        {[["", "সব কমেন্ট"], ["open", `উত্তর বাকি${threads ? ` (${n(open)})` : ""}`]].map(([k, label]) => (
          <button key={k} type="button" aria-pressed={filter === k} onClick={() => setFilter(k)}
            className={`h-7 rounded-md px-2 text-xs font-semibold ${filter === k ? "bg-[#EEF4FF] text-[#17368F]" : "text-[#475467] hover:bg-[#F9FAFB]"}`}>{label}</button>
        ))}
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto">
        {err && <div className="px-4 pt-3"><ErrorLine>{err}</ErrorLine></div>}
        {threads === null ? <p className="px-4 py-4 text-xs text-[#667085]">কমেন্ট আনা হচ্ছে…</p>
          : shown.length === 0 ? <div className="p-4"><Empty>{filter === "open" ? "উত্তর বাকি কোনো কমেন্ট নেই" : "কোনো কমেন্ট নেই"}</Empty></div>
            : (
              <ul className="divide-y divide-[#F2F4F7]">
                {shown.map((t) => <Thread key={t.id} t={t} videoTitle={vid ? "" : titleOf[t.video_id] || ""}
                  channelTitle={!vid && manyChannels ? t.channel_title : ""} onReplied={onReplied} />)}
              </ul>
            )}
        {next && (
          <div className="p-3"><Btn variant="outline" className="h-8 w-full" disabled={busy} onClick={() => load(next)}>আরও কমেন্ট</Btn></div>
        )}
      </div>
    </div>
  );
}
