import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  commentOnSocialPost,
  editPageComment,
  getPostAiSettings,
  getPostVideo,
  getSocialPostComments,
  likeSocialPost,
  listSocialPosts,
  markSocialPostSeen,
  refreshSocialPost,
  socialPostCommentAction,
  suggestPostReplies,
  syncSocialPosts,
} from "../../../api/social.js";
import useDraft from "../../../hooks/useDraft.js";
import useAutoGrow from "../../../hooks/useAutoGrow.js";
import { formatDate, formatTime, parseDhakaDate } from "../../../utils/format.js";
import { Empty, ErrorLine, INPUT, errorText } from "../ui.jsx";
import { ToolBtn } from "./compactControls.jsx";
import MentionTextarea from "./MentionTextarea.jsx";
import { mentionsIn, tagPerson } from "./mentions.js";
import { AiSettingsDialog, NewPostDialog } from "./PostComposer.jsx";
import { BrandMark, Icon } from "./postIcons.jsx";
import { YouTubeVideoPane } from "./YouTubeVideoPane.jsx";
import { listYouTubeVideos } from "../../../api/youtube.js";

// Social Inbox → পোস্ট: every connected Facebook Page's and Instagram account's posts in one feed; the open post
// reads like it does on Facebook (media that plays, the counts in one row, comments with Like / Reply under each).
// "উত্তর বাকি" = a customer comment nobody answered yet: those posts come first, those threads open themselves.
// The AI comment agent (off by default) and reply suggestions are set in the AI dialog.
//
// Colour roles: brand blue = selected / the Page / primary action · amber = waiting for an answer ·
// teal = answered / done · violet = the AI · red = destructive · greys for everything else.

const STATES = [
  { value: "", label: "সব", key: "total" },
  { value: "new", label: "উত্তর বাকি", key: "with_new", alert: true },
  { value: "answered", label: "উত্তর দেওয়া", key: "answered" },
  { value: "quiet", label: "কমেন্ট নেই", key: "quiet" },
];
const SORTS = [
  { value: "smart", label: "উত্তর বাকি আগে" },
  { value: "activity", label: "সর্বশেষ কার্যক্রম" },
  { value: "newest", label: "নতুন পোস্ট আগে" },
  { value: "oldest", label: "পুরোনো পোস্ট আগে" },
  { value: "new_comments", label: "বেশি উত্তর বাকি" },
  { value: "comments", label: "বেশি কমেন্ট" },
  { value: "reactions", label: "বেশি রিঅ্যাকশন" },
  { value: "views", label: "বেশি দেখা" },
  { value: "shares", label: "বেশি শেয়ার" },
];
const PLATFORM_OPTIONS = [
  { value: "", label: "সব", icon: "globe" },
  { value: "facebook", label: "Facebook", brand: "facebook" },
  { value: "instagram", label: "Instagram", brand: "instagram" },
  { value: "youtube", label: "YouTube", brand: "youtube" },
];
const MEDIA_OPTIONS = [
  { value: "", label: "সব", icon: "grid" },
  { value: "photo", label: "ছবি", icon: "image" },
  { value: "video", label: "ভিডিও", icon: "video" },
  { value: "reel", label: "রিল", icon: "film" },
  { value: "album", label: "অ্যালবাম", icon: "album" },
  { value: "link", label: "লিংক", icon: "link" },
  { value: "text", label: "লেখা", icon: "text" },
];
const MEDIA_LABEL = Object.fromEntries(MEDIA_OPTIONS.map((m) => [m.value, m.label]));
const RANGES = [{ value: 0, label: "আজ" }, { value: 7, label: "৭ দিন" }, { value: 30, label: "৩০ দিন" }, { value: 90, label: "৯০ দিন" }];
const COMMENT_STATUS = {
  replied: { label: "উত্তর দেওয়া", cls: "text-[#0B6E63]" },
  done: { label: "সম্পন্ন", cls: "text-[#0B6E63]" },
  hidden: { label: "লুকানো", cls: "text-[#667085]" },
  deleted: { label: "মোছা হয়েছে", cls: "text-[#D92D20]" },
};
const PLATFORM_LABEL = { facebook: "Facebook", instagram: "Instagram", youtube: "YouTube" };
const DEFAULT_PRIVATE_TEXT = "আসসালামু আলাইকুম! আপনার কমেন্টের জন্য ধন্যবাদ। বিস্তারিত জানাতে এখানে মেসেজ করলাম।";
const PAGE = 40;
const FIELD = "h-8 rounded-lg border border-[#D0D5DD] bg-white text-xs text-[#344054] outline-none transition hover:border-[#98A2B3] focus:border-[#2554C7] focus:ring-2 focus:ring-[#EEF4FF]";
const FOCUS = "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF]";

function num(n) {
  if (n == null) return "—";
  if (n >= 1e6) return `${(n / 1e6).toFixed(n >= 1e7 ? 0 : 1)}M`;
  if (n >= 1e3) return `${(n / 1e3).toFixed(n >= 1e4 ? 0 : 1)}K`;
  return String(n);
}

/** How long ago, short: "এইমাত্র", "5 মিনিট", "3 ঘণ্টা", "2 দিন", "3 সপ্তাহ", "4 মাস", "1 বছর". */
function ago(value) {
  const d = parseDhakaDate(value);
  if (!d) return "";
  const s = Math.max(0, (Date.now() - d.getTime()) / 1000);
  if (s < 60) return "এইমাত্র";
  const m = Math.floor(s / 60);
  if (m < 60) return `${m} মিনিট`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h} ঘণ্টা`;
  const days = Math.floor(h / 24);
  if (days < 7) return `${days} দিন`;
  if (days < 35) return `${Math.floor(days / 7)} সপ্তাহ`;
  if (days < 365) return `${Math.floor(days / 30)} মাস`;
  return `${Math.floor(days / 365)} বছর`;
}

/** The date with how long ago: today -> "আজ, 10:45 AM"; yesterday -> "গতকাল, 9:10 PM"; older -> "04/11/2026 · 3 দিন আগে". */
function when(value) {
  const d = parseDhakaDate(value);
  if (!d) return "";
  const day = formatDate(value);
  if (day === formatDate(new Date())) return `আজ, ${formatTime(value)}`;
  if (day === formatDate(new Date(Date.now() - 86400000))) return `গতকাল, ${formatTime(value)}`;
  return `${day} · ${ago(value)} আগে`;
}

const fullTime = (value) => (value ? `${formatDate(value)}, ${formatTime(value)}` : "");
const isoDay = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const initial = (name) => (name || "?").replace(/^@/, "").trim().charAt(0).toUpperCase() || "?";
const isVideo = (p) => ["video", "reel"].includes(p.media_type);

function readPref(key, fallback) {
  try { return localStorage.getItem(key) ?? fallback; } catch { return fallback; }
}
function writePref(key, value) {
  try { localStorage.setItem(key, value); } catch { /* private window: only this visit */ }
}

/** An icon-only button: tooltip + accessible name. */
function IconButton({ icon, label, onClick, tone = "gray", disabled = false, pressed, size = "md", spin = false, className = "" }) {
  const tones = {
    gray: "text-[#667085] hover:bg-[#F2F4F7] hover:text-[#101828]",
    blue: "text-[#475467] hover:bg-[#EEF4FF] hover:text-[#2554C7]",
    teal: "text-[#475467] hover:bg-[#E6F7F5] hover:text-[#0E9384]",
    accent: "text-[#2554C7] hover:bg-[#EEF4FF]",
    red: "text-[#475467] hover:bg-[#FEF3F2] hover:text-[#D92D20]",
    solid: "bg-[#2554C7] text-white hover:bg-[#1E44A8]",
  };
  const sizes = { sm: ["h-7 w-7", 15], md: ["h-8 w-8", 17], lg: ["h-9 w-9", 18] };
  const [box, px] = sizes[size];
  return (
    <button type="button" title={label} aria-label={label} aria-pressed={pressed} onClick={onClick} disabled={disabled}
      className={`inline-flex flex-shrink-0 items-center justify-center rounded-lg transition disabled:cursor-not-allowed disabled:opacity-40 ${FOCUS} ${box} ${pressed ? "bg-[#EEF4FF] text-[#2554C7]" : tones[tone]} ${className}`}>
      <Icon name={spin ? "loader" : icon} size={px} spin={spin} />
    </button>
  );
}

/** A round picture; the person's initial when there is none or it does not load. */
function Avatar({ src, name, size = 38, page = false }) {
  const [broken, setBroken] = useState(false);
  useEffect(() => setBroken(false), [src]);
  if (src && !broken) {
    return <img src={src} alt="" loading="lazy" onError={() => setBroken(true)} referrerPolicy="no-referrer"
      className="h-full w-full rounded-full bg-[#EAECF0] object-cover" style={{ width: size, height: size }} />;
  }
  return (
    <span className={`flex items-center justify-center rounded-full font-semibold ${page ? "bg-[#2554C7] text-white" : "bg-[#EAECF0] text-[#475467]"}`}
      style={{ width: size, height: size, fontSize: size * 0.4 }}>{initial(name)}</span>
  );
}

/** A Facebook Page's own profile picture is public; Instagram accounts get their initial. */
const pagePicture = (platform, pageId) =>
  platform === "facebook" && pageId && !String(pageId).startsWith("demo") && /^\d+$/.test(String(pageId))
    ? `https://graph.facebook.com/${pageId}/picture?type=normal` : "";

function PageAvatar({ name, platform, pageId, size = 40 }) {
  return (
    <span className="relative flex-shrink-0" style={{ width: size, height: size }}>
      <Avatar src={pagePicture(platform, pageId)} name={name} size={size} page />
      <span className="absolute -bottom-0.5 -right-0.5"><BrandMark platform={platform} size={Math.max(12, Math.round(size * 0.42))} /></span>
    </span>
  );
}

/** A YouTube video as a row of the post list (same look as a Facebook / Instagram post, YouTube logo). */
const ytItem = (v, channel) => ({
  id: `yt:${v.id}`, yt: v, platform: "youtube", channel_name: v.channel_title || channel?.title || "YouTube", picture: v.thumb,
  media_type: "video", message: v.title, created_time: v.published, reactions: v.likes, comments: v.comments,
  views: v.views, new_comments: 0,
});
const ytTime = (p) => parseDhakaDate(p.created_time)?.getTime() || 0;
const ytActive = (p) => parseDhakaDate(p.last_comment_at || p.created_time)?.getTime() || 0;
// the merged list (Meta's own order comes from the server; with YouTube rows in it the same order is applied here)
const MIX_ORDER = {
  smart: (a, b) => (b.new_comments > 0) - (a.new_comments > 0) || ytActive(b) - ytActive(a),
  activity: (a, b) => ytActive(b) - ytActive(a),
  newest: (a, b) => ytTime(b) - ytTime(a),
  oldest: (a, b) => ytTime(a) - ytTime(b),
  new_comments: (a, b) => (b.new_comments || 0) - (a.new_comments || 0) || ytActive(b) - ytActive(a),
  comments: (a, b) => (b.comments || 0) - (a.comments || 0),
  reactions: (a, b) => (b.reactions || 0) - (a.reactions || 0),
  views: (a, b) => (b.views || 0) - (a.views || 0),
  shares: (a, b) => (b.shares || 0) - (a.shares || 0),
};

export default function SocialPostsTab({ can, youtube = false }) {
  const [params, setParams] = useSearchParams();
  const openId = params.get("p") ? Number(params.get("p")) : null;
  const openYt = params.get("yt") || ""; // a YouTube video open on the right ("all" = newest comments of every video)
  const focus = params.get("focus") || "";
  const [state, setState] = useState("");
  const [platform, setPlatform] = useState(youtube ? "youtube" : "");
  const [yt, setYt] = useState({ on: false, channel: null, videos: [], next: "", error: "", loading: false });
  const [channelId, setChannelId] = useState("");
  const [media, setMedia] = useState("");
  const [sort, setSort] = useState("smart");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [q, setQ] = useState("");
  const [data, setData] = useState({ items: [], summary: {}, channels: [], has_more: false });
  const [pages, setPages] = useState(1);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [composer, setComposer] = useState(false);
  const [aiOpen, setAiOpen] = useState(false);
  const [ai, setAi] = useState(null);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [wide, setWide] = useState(() => readPref("qf-posts-wide", "0") === "1");
  const [viewer, setViewer] = useState(null);
  const firstSync = useRef(false);

  const toggleWide = () => setWide((v) => { writePref("qf-posts-wide", v ? "0" : "1"); return !v; });
  useEffect(() => { getPostAiSettings().then(({ data: d }) => setAi(d.settings)).catch(() => {}); }, []);

  const open = useCallback((id, extra = {}) => {
    const next = new URLSearchParams(params);
    ["p", "post", "focus", "yt", "src"].forEach((k) => next.delete(k));
    if (id) next.set("p", String(id));
    Object.entries(extra).forEach(([k, v]) => v && next.set(k, v));
    setParams(next, { replace: false });
  }, [params, setParams]);

  // YouTube videos (when a channel is connected): read with the list, shown with the YouTube logo
  const loadYt = useCallback(async (page = "") => {
    setYt((cur) => ({ ...cur, loading: true }));
    try {
      const { data: r } = await listYouTubeVideos(page);
      setYt((cur) => ({ on: true, channel: r.channel, channels: r.channels || [], videos: page ? [...cur.videos, ...r.videos] : r.videos, next: r.next || "", error: "", loading: false }));
    } catch (err) {
      setYt((cur) => ({ ...cur, error: errorText(err), loading: false }));
    }
  }, []);
  useEffect(() => { loadYt(); }, [loadYt]);
  const openVideo = (v) => {
    const next = new URLSearchParams(params);
    ["p", "post", "focus", "src"].forEach((k) => next.delete(k));
    next.set("yt", v);
    setParams(next, { replace: false });
  };

  const ytChannel = channelId.startsWith("yt:") ? channelId.slice(3) : ""; // a YouTube channel picked in the filter
  const load = useCallback(async () => {
    if (platform === "youtube" || channelId.startsWith("yt:")) { setData((d) => ({ ...d, items: [], has_more: false })); setLoading(false); return; }
    try {
      const res = await listSocialPosts({
        state: state || undefined, platform: platform || undefined, channel_id: channelId || undefined,
        media_type: media || undefined, sort, q: q || undefined, date_from: dateFrom || undefined,
        date_to: dateTo || undefined, limit: PAGE * pages,
      });
      setData(res.data);
      setError("");
    } catch (err) {
      setError(errorText(err));
    } finally {
      setLoading(false);
    }
  }, [state, platform, channelId, media, sort, q, dateFrom, dateTo, pages]);

  useEffect(() => {
    const timer = setTimeout(load, 250);
    return () => clearTimeout(timer);
  }, [load]);

  // live: realtime events at once; our own copy is read again every minute too
  useEffect(() => {
    let pending;
    const onEvent = () => { clearTimeout(pending); pending = setTimeout(load, 400); };
    window.addEventListener("qf:social", onEvent);
    const timer = setInterval(() => document.visibilityState === "visible" && load(), 60000);
    return () => { clearTimeout(pending); window.removeEventListener("qf:social", onEvent); clearInterval(timer); };
  }, [load]);

  const wanted = params.get("post");
  useEffect(() => {
    if (!wanted) return;
    listSocialPosts({ post_id: wanted, limit: 1 }).then(({ data: r }) => {
      const hit = r.items?.[0];
      if (hit) open(hit.id, { focus: params.get("focus") });
      else setError("পোস্টটি এখনো এখানে আসেনি। উপরের রিফ্রেশ বাটন চাপুন।");
    }).catch((err) => setError(errorText(err)));
  }, [wanted]); // eslint-disable-line react-hooks/exhaustive-deps

  async function sync(limit = 50) {
    setSyncing(true);
    setError("");
    setNotice("");
    try {
      const { data: r } = await syncSocialPosts({ limit, channel_id: (!channelId.startsWith("yt:") && channelId) || undefined });
      setNotice(`${r.accounts}টি Page/অ্যাকাউন্ট থেকে ${r.posts}টি পোস্ট আনা হয়েছে, নতুন পোস্ট ${r.new}টি, নতুন কমেন্ট ${r.new_comments || 0}টি।`);
      if (r.errors?.length) setError(r.errors.join(" | "));
      load();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setSyncing(false);
    }
  }

  useEffect(() => {
    if (!loading && !firstSync.current && data.items.length === 0 && !state && !q && data.channels?.length) {
      firstSync.current = true;
      sync(25);
    }
  }, [loading]); // eslint-disable-line react-hooks/exhaustive-deps

  // Pages / accounts for the filter: Facebook / Instagram pages + every connected YouTube channel
  const ytCount = (id) => (yt.videos || []).filter((v) => v.channel_id === id).length;
  const channels = [...(data.channels || []),
    ...((yt.channels || []).length > 1 ? yt.channels.map((c) => ({ id: `yt:${c.id}`, name: c.title || "YouTube", posts: ytCount(c.id), platform: "youtube" })) : [])]
    .filter((c) => !platform || c.platform === platform);
  const channelName = (data.channels || []).find((c) => c.id === channelId)?.name;
  const s = data.summary || {};
  const index = data.items.findIndex((p) => p.id === openId);
  const nextNew = data.items.find((p, i) => p.new_comments > 0 && p.id !== openId && (index < 0 || i > index))
    || data.items.find((p) => p.new_comments > 0 && p.id !== openId);

  const chips = [
    platform && { key: "platform", label: PLATFORM_LABEL[platform], clear: () => { setPlatform(""); setChannelId(""); } },
    channelId && { key: "channel", label: channelName || "Page", clear: () => setChannelId("") },
    media && { key: "media", label: MEDIA_LABEL[media], clear: () => setMedia("") },
    (dateFrom || dateTo) && { key: "date", label: `${dateFrom || "শুরু"} থেকে ${dateTo || "আজ"}`, clear: () => { setDateFrom(""); setDateTo(""); } },
  ].filter(Boolean);
  const clearAll = () => { setPlatform(""); setChannelId(""); setMedia(""); setDateFrom(""); setDateTo(""); };
  // the list: Facebook / Instagram posts + YouTube videos, each with its logo; the filters apply to both
  const ytRows = useMemo(() => {
    if (!yt.videos.length || (platform && platform !== "youtube") || (channelId && !ytChannel) || (media && media !== "video")) return [];
    if (state === "new" || state === "answered") return []; // unknown for a video until its comments are opened
    const words = q.trim().toLowerCase();
    const from = dateFrom ? new Date(`${dateFrom}T00:00:00+06:00`).getTime() : 0;
    const to = dateTo ? new Date(`${dateTo}T23:59:59+06:00`).getTime() : Infinity;
    return yt.videos.filter((v) => !ytChannel || v.channel_id === ytChannel).map((v) => ytItem(v, yt.channel)).filter((p) => (!words || p.message.toLowerCase().includes(words))
      && (state !== "quiet" || !p.comments) && ytTime(p) >= from && ytTime(p) <= to);
  }, [yt, platform, channelId, ytChannel, media, state, q, dateFrom, dateTo]);
  const items = useMemo(() => {
    const meta = platform === "youtube" ? [] : data.items;
    if (!ytRows.length) return meta;
    return [...meta, ...ytRows].sort(MIX_ORDER[sort] || MIX_ORDER.newest);
  }, [data.items, ytRows, platform, sort]);
  const ytOpen = openYt === "all" ? { video: null } : openYt ? { video: yt.videos.find((v) => v.id === openYt) || { id: openYt, title: "" } } : null;
  const anyOpen = Boolean(openId || ytOpen);
  const showList = !anyOpen || !wide;

  return (
    <div className="flex h-full min-h-0 bg-white">
      {/* the feed */}
      <section aria-label="পোস্টের তালিকা"
        className={`${anyOpen ? "hidden" : "flex"} ${showList ? "lg:flex" : "lg:hidden"} min-h-0 w-full flex-col overflow-hidden border-[#E4E7EC] lg:border-r lg:w-[22rem] lg:flex-shrink-0 xl:w-[25rem]`}>
        <div className="relative space-y-2 border-b border-[#EAECF0] p-2.5">
          <div className="flex items-center gap-1.5">
            <label className="relative flex min-w-0 flex-1 items-center">
              <Icon name="search" size={15} className="pointer-events-none absolute left-2.5 text-[#98A2B3]" />
              <input type="search" value={q} onChange={(e) => { setQ(e.target.value); setPages(1); }} placeholder="পোস্টের লেখা খুঁজুন"
                aria-label="পোস্টের লেখা খুঁজুন" className={`${FIELD} w-full pl-8 pr-2 placeholder:text-[#98A2B3]`} />
            </label>
            <button type="button" onClick={() => setFiltersOpen((v) => !v)} aria-expanded={filtersOpen} aria-haspopup="dialog"
              title="ফিল্টার" aria-label={`ফিল্টার${chips.length ? `, ${chips.length}টি চালু` : ""}`}
              className={`relative inline-flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-lg border transition ${FOCUS} ${filtersOpen || chips.length ? "border-[#84ADFF] bg-[#F5F8FF] text-[#2554C7]" : "border-[#D0D5DD] text-[#475467] hover:border-[#98A2B3]"}`}>
              <Icon name="filter" size={16} />
              {chips.length > 0 && <span className="absolute -right-1.5 -top-1.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-[#2554C7] px-1 text-[10px] font-bold text-white">{chips.length}</span>}
            </button>
            <button type="button" onClick={() => setAiOpen(true)} title={ai?.enabled ? "AI এজেন্ট চালু আছে" : "কমেন্টের AI এজেন্ট (বন্ধ)"}
              aria-label={ai?.enabled ? "AI এজেন্ট চালু আছে, সেটিংস খুলুন" : "কমেন্টের AI এজেন্ট সেটিংস"}
              className={`relative inline-flex h-8 flex-shrink-0 items-center gap-1 rounded-lg border px-2 text-xs font-semibold transition ${FOCUS} ${ai?.enabled ? "border-[#BDB4FE] bg-[#F4F3FF] text-[#5925DC]" : "border-[#D0D5DD] text-[#475467] hover:border-[#98A2B3]"}`}>
              <Icon name="bot" size={16} />AI
              {ai?.enabled && <span className="h-1.5 w-1.5 rounded-full bg-[#7A5AF8]" aria-hidden="true" />}
            </button>
            <IconButton icon="refresh" spin={syncing} label="সব Page, Instagram ও YouTube-এর নতুন পোস্ট এখনই আনুন" onClick={() => { loadYt(); if (platform !== "youtube") sync(100); }} disabled={syncing}
              className="border border-[#D0D5DD]" />
            {can("social.manage") && <IconButton icon="compose" tone="solid" label="নতুন পোস্ট" onClick={() => setComposer(true)} />}
          </div>
          {filtersOpen && (
            <FilterPanel onClose={() => setFiltersOpen(false)} onClear={clearAll}
              platform={platform} setPlatform={(v) => { setPlatform(v); setChannelId(""); }}
              channels={channels} channelId={channelId} setChannelId={setChannelId} media={media} setMedia={setMedia}
              dateFrom={dateFrom} setDateFrom={setDateFrom} dateTo={dateTo} setDateTo={setDateTo} />
          )}

          <div className="flex items-center justify-between gap-2">
            <div role="tablist" aria-label="পোস্টের অবস্থা" className={`${platform === "youtube" ? "invisible" : ""} flex min-w-0 items-center gap-0.5 overflow-x-auto whitespace-nowrap [scrollbar-width:none]`}>
              {STATES.map((it) => {
                const on = state === it.value;
                const count = s[it.key] ?? 0;
                return (
                  <button key={it.value || "all"} type="button" role="tab" aria-selected={on} onClick={() => { setState(it.value); setPages(1); }}
                    className={`inline-flex h-7 items-center gap-1 rounded-md px-2 text-xs font-semibold transition ${FOCUS} ${on ? "bg-[#EEF4FF] text-[#17368F]" : "text-[#475467] hover:bg-[#F9FAFB]"}`}>
                    {it.label}
                    <span className={`min-w-[1.1rem] rounded-full px-1 text-center text-[10px] font-bold leading-4 tabular-nums ${it.alert && count ? "bg-[#F79009] text-white" : on ? "bg-white text-[#2554C7]" : "bg-[#F2F4F7] text-[#475467]"}`}>{count}</span>
                  </button>
                );
              })}
            </div>
            <label className="relative flex flex-shrink-0 items-center" title="সাজানো">
              <Icon name="sort" size={14} className="pointer-events-none absolute left-2 text-[#667085]" />
              <select value={sort} onChange={(e) => setSort(e.target.value)} aria-label="সাজানো"
                className={`${FIELD} h-7 w-[8.75rem] cursor-pointer appearance-none pl-7 pr-6 font-semibold`}>
                {SORTS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
              </select>
              <Icon name="down" size={13} className="pointer-events-none absolute right-1.5 text-[#98A2B3]" />
            </label>
          </div>

          {chips.length > 0 && (
            <div className="flex flex-wrap items-center gap-1">
              {chips.map((c) => (
                <span key={c.key} className="inline-flex h-6 items-center gap-1 rounded-full bg-[#EEF4FF] pl-2.5 pr-0.5 text-[11px] font-semibold text-[#17368F]">
                  {c.label}
                  <button type="button" onClick={c.clear} aria-label={`${c.label} ফিল্টার সরান`} className={`flex h-5 w-5 items-center justify-center rounded-full hover:bg-[#D1E0FF] ${FOCUS}`}>
                    <Icon name="x" size={12} />
                  </button>
                </span>
              ))}
              <button type="button" onClick={clearAll} className="px-1 text-[11px] font-semibold text-[#475467] hover:text-[#2554C7]">সব সরান</button>
            </div>
          )}
        </div>

        {s.new_comments > 0 && platform !== "youtube" && (
          <button type="button" onClick={() => nextNew && open(nextNew.id)}
            className={`flex items-center gap-2 border-b border-[#FEDF89] bg-[#FFFAEB] px-3 py-2 text-left text-xs text-[#93370D] hover:bg-[#FEF0C7] ${FOCUS}`}>
            <span className="flex h-6 w-6 flex-shrink-0 items-center justify-center rounded-full bg-[#F79009] text-white"><Icon name="comment" size={13} /></span>
            <span className="min-w-0 flex-1"><b className="font-bold">{s.new_comments}টি কমেন্ট</b> উত্তরের অপেক্ষায়, {s.with_new}টি পোস্টে</span>
            <Icon name="right" size={16} />
          </button>
        )}
        {notice && (
          <div className="flex items-start gap-2 border-b border-[#EAECF0] bg-[#F6FEF9] px-3 py-2 text-xs text-[#05603A]">
            <Icon name="check" size={15} className="mt-px" />
            <span className="min-w-0 flex-1">{notice}</span>
            <button type="button" onClick={() => setNotice("")} aria-label="বন্ধ"><Icon name="x" size={14} /></button>
          </div>
        )}
        {error && <div className="p-2"><ErrorLine>{error}</ErrorLine></div>}

        {loading ? (
          <p className="p-6 text-center text-xs text-[#98A2B3]">লোড হচ্ছে…</p>
        ) : items.length === 0 ? (
          <div className="p-8 text-center text-sm text-[#667085]">
            <Icon name="inbox" size={28} className="mx-auto mb-2 text-[#D0D5DD]" />
            {platform === "youtube" && yt.loading ? "YouTube-এর ভিডিও আনা হচ্ছে…"
              : state || q || chips.length ? "এই ফিল্টারে কোনো পোস্ট নেই।" : "এখনো কোনো পোস্ট আসেনি।"}
            {platform === "youtube" && yt.error
              ? <p className="mt-1 text-xs text-[#98A2B3]">{yt.error} — সংযোগ: সেটিংস → সোশ্যাল প্ল্যাটফর্ম সংযোগ → YouTube।</p>
              : <p className="mt-1 text-xs text-[#98A2B3]">রিফ্রেশ বাটন চাপুন। সেটআপে Page / Instagram / YouTube সংযুক্ত থাকতে হবে।</p>}
          </div>
        ) : (
          <ul className="min-h-0 flex-1 divide-y divide-[#F2F4F7] overflow-y-auto">
            {ytRows.length > 0 && (
              <li>
                <button type="button" onClick={() => openVideo("all")} aria-current={openYt === "all" ? "true" : undefined}
                  className={`flex w-full items-center gap-2 px-3 py-2 text-left text-xs font-semibold transition ${FOCUS} ${openYt === "all" ? "bg-[#F5F8FF] text-[#17368F]" : "text-[#344054] hover:bg-[#F9FAFB]"}`}>
                  <BrandMark platform="youtube" size={16} ring={false} />
                  <span className="min-w-0 flex-1 truncate">YouTube: সব ভিডিওর নতুন কমেন্ট</span>
                  <Icon name="right" size={14} />
                </button>
              </li>
            )}
            {items.map((p) => (p.yt
              ? <PostRow key={p.id} p={p} active={openYt === p.yt.id} onOpen={() => openVideo(p.yt.id)} />
              : <PostRow key={p.id} p={p} active={p.id === openId} onOpen={() => open(p.id)} />))}
            {yt.next && (platform === "youtube" || !data.has_more) && ytRows.length > 0 && (
              <li>
                <button type="button" onClick={() => loadYt(yt.next)} disabled={yt.loading} className={`flex h-10 w-full items-center justify-center gap-1 text-xs font-semibold text-[#2554C7] hover:bg-[#F5F8FF] ${FOCUS}`}>
                  আরও YouTube ভিডিও <Icon name="down" size={14} />
                </button>
              </li>
            )}
            {data.has_more && platform !== "youtube" && (
              <li>
                <button type="button" onClick={() => setPages((n) => n + 1)} className={`flex h-10 w-full items-center justify-center gap-1 text-xs font-semibold text-[#2554C7] hover:bg-[#F5F8FF] ${FOCUS}`}>
                  আরও পোস্ট <Icon name="down" size={14} />
                </button>
              </li>
            )}
          </ul>
        )}
        <p className="flex items-center gap-1.5 border-t border-[#F2F4F7] px-3 py-1.5 text-[11px] text-[#98A2B3]">
          <Icon name="clock" size={12} />
          {data.last_sync ? `শেষ আপডেট ${when(data.last_sync)}। প্রতি ১ মিনিটে নিজে থেকে আপডেট হয়।` : "প্রতি ১ মিনিটে নিজে থেকে আপডেট হয়।"}
        </p>
      </section>

      {/* the open post */}
      <section aria-label="পোস্ট ও কমেন্ট" className={`${anyOpen ? "flex" : "hidden lg:flex"} min-h-0 min-w-0 flex-1 flex-col`}>
        {ytOpen ? (
          <YouTubeVideoPane key={openYt} video={ytOpen.video} channel={yt.channel} manyChannels={(yt.channels || []).length > 1} onBack={() => open(null)}
            titleOf={Object.fromEntries(yt.videos.map((v) => [v.id, v.title]))} />
        ) : openId ? (
          <PostDetail key={openId} id={openId} initial={data.items.find((p) => p.id === openId)} focus={focus} can={can}
            wide={wide} onToggleWide={toggleWide} onBack={() => open(null)} onChanged={load}
            onNextPost={nextNew ? () => open(nextNew.id) : null} onView={setViewer} suggestions={!!ai?.suggestions} />
        ) : (
          <div className="flex h-full items-center justify-center p-6 text-center">
            <div className="max-w-xs text-sm text-[#667085]">
              <Icon name="comment" size={32} className="mx-auto mb-3 text-[#D0D5DD]" />
              <p className="font-semibold text-[#344054]">একটি পোস্ট বেছে নিন</p>
              <p className="mt-1 text-xs">পোস্টটি বড় করে দেখা যাবে, তার নিচে সব কমেন্ট আর রিপ্লাই থ্রেড আকারে।</p>
            </div>
          </div>
        )}
      </section>

      {viewer && <MediaViewer post={viewer} items={data.items} onClose={() => setViewer(null)} onMove={(p) => { setViewer(p); open(p.id); }} />}
      {composer && (
        <NewPostDialog channels={data.channels || []} onClose={() => setComposer(false)}
          onDone={(r) => { setComposer(false); load(); if (r?.id) open(r.id); }} />
      )}
      {aiOpen && <AiSettingsDialog channels={data.channels || []} canManage={can("social.manage")} onClose={() => setAiOpen(false)} onSaved={setAi} />}
    </div>
  );
}

function Field({ label, children }) {
  return (
    <div className="space-y-1.5">
      <div className="text-xs font-semibold text-[#344054]">{label}</div>
      {children}
    </div>
  );
}

function Choice({ options, value, onChange, label }) {
  return (
    <div role="radiogroup" aria-label={label} className="flex flex-wrap gap-1">
      {options.map((o) => {
        const on = value === o.value;
        return (
          <button key={o.value || "all"} type="button" role="radio" aria-checked={on} onClick={() => onChange(o.value)}
            className={`inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-xs font-medium transition ${FOCUS} ${on ? "border-[#2554C7] bg-[#EEF4FF] text-[#17368F]" : "border-[#E4E7EC] bg-white text-[#475467] hover:border-[#98A2B3]"}`}>
            {o.brand ? <BrandMark platform={o.brand} size={14} ring={false} /> : o.icon && <Icon name={o.icon} size={14} />}
            {o.label}
          </button>
        );
      })}
    </div>
  );
}

function FilterPanel({ onClose, onClear, platform, setPlatform, channels, channelId, setChannelId, media, setMedia, dateFrom, setDateFrom, dateTo, setDateTo }) {
  const ref = useRef(null);
  useEffect(() => {
    const away = (e) => { if (ref.current && !ref.current.contains(e.target) && !e.target.closest?.("[aria-haspopup=dialog]")) onClose(); };
    const esc = (e) => e.key === "Escape" && onClose();
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [onClose]);
  const range = (days) => {
    const from = new Date();
    from.setDate(from.getDate() - days);
    setDateFrom(isoDay(from));
    setDateTo(isoDay(new Date()));
  };
  return (
    <div ref={ref} role="dialog" aria-label="ফিল্টার"
      className="absolute left-2.5 right-2.5 top-12 z-30 space-y-3.5 rounded-xl border border-[#E4E7EC] bg-white p-3.5 shadow-[0_12px_32px_-8px_rgba(16,24,40,0.18)]">
      <Field label="প্ল্যাটফর্ম"><Choice label="প্ল্যাটফর্ম" options={PLATFORM_OPTIONS} value={platform} onChange={setPlatform} /></Field>
      {channels.length > 1 && (
        <Field label="Page / অ্যাকাউন্ট">
          <Choice label="Page / অ্যাকাউন্ট" value={channelId} onChange={setChannelId}
            options={[{ value: "", label: "সব" }, ...channels.map((c) => ({ value: c.id, label: `${c.name} (${c.posts})`, brand: c.platform }))]} />
        </Field>
      )}
      <Field label="পোস্টের ধরন"><Choice label="পোস্টের ধরন" options={MEDIA_OPTIONS} value={media} onChange={setMedia} /></Field>
      <Field label="পোস্টের তারিখ">
        <div className="flex flex-wrap gap-1">
          {RANGES.map((r) => (
            <button key={r.value} type="button" onClick={() => range(r.value)}
              className={`inline-flex h-8 items-center rounded-lg border border-[#E4E7EC] px-2.5 text-xs font-medium text-[#475467] hover:border-[#98A2B3] ${FOCUS}`}>{r.label}</button>
          ))}
        </div>
        <div className="grid grid-cols-2 gap-2">
          <label className="space-y-0.5 text-[11px] text-[#667085]"><span>থেকে</span>
            <input type="date" className={`${FIELD} w-full px-2`} value={dateFrom} max={dateTo || undefined} onChange={(e) => setDateFrom(e.target.value)} />
          </label>
          <label className="space-y-0.5 text-[11px] text-[#667085]"><span>পর্যন্ত</span>
            <input type="date" className={`${FIELD} w-full px-2`} value={dateTo} min={dateFrom || undefined} onChange={(e) => setDateTo(e.target.value)} />
          </label>
        </div>
      </Field>
      <div className="flex items-center justify-between border-t border-[#F2F4F7] pt-3">
        <button type="button" onClick={onClear} className="text-xs font-semibold text-[#475467] hover:text-[#2554C7]">সব ফিল্টার সরান</button>
        <ToolBtn variant="primary" onClick={onClose}>দেখান</ToolBtn>
      </div>
    </div>
  );
}

function PlayBadge({ size = 24 }) {
  return (
    <span className="pointer-events-none absolute left-1/2 top-1/2 flex -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full bg-black/55 text-white" style={{ width: size, height: size }}>
      <svg viewBox="0 0 24 24" width={size * 0.45} height={size * 0.45} fill="currentColor" aria-hidden="true"><path d="M7 4.5v15l12-7.5z" /></svg>
    </span>
  );
}

function PostRow({ p, active, onOpen }) {
  const stamp = p.created_time || p.last_comment_at;
  return (
    <li>
      <button type="button" onClick={onOpen} aria-current={active ? "true" : undefined}
        className={`relative flex w-full gap-3 px-3 py-2.5 text-left transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#84ADFF] ${active ? "bg-[#F5F8FF]" : "hover:bg-[#F9FAFB]"}`}>
        {active && <span className="absolute inset-y-1.5 left-0 w-[3px] rounded-r bg-[#2554C7]" aria-hidden="true" />}
        <span className="relative flex-shrink-0">
          {p.picture ? (
            <img src={p.picture} alt="" loading="lazy" className="h-14 w-14 rounded-lg bg-[#F2F4F7] object-cover" />
          ) : (
            <span className="flex h-14 w-14 items-center justify-center rounded-lg bg-[#F2F4F7] text-[#98A2B3]"><Icon name="text" size={20} /></span>
          )}
          {isVideo(p) && <PlayBadge />}
          <span className="absolute -bottom-1 -right-1"><BrandMark platform={p.platform} size={16} /></span>
        </span>
        <span className="flex min-w-0 flex-1 flex-col gap-0.5">
          <span className="flex items-baseline gap-2 text-xs">
            <span className="min-w-0 truncate font-semibold text-[#344054]">{p.channel_name || PLATFORM_LABEL[p.platform]}</span>
            <span className="ml-auto flex-shrink-0 text-[11px] text-[#98A2B3]" title={fullTime(stamp)}>{when(stamp)}</span>
          </span>
          <span className={`line-clamp-2 text-[13px] leading-[1.35rem] ${p.new_comments ? "font-semibold text-[#101828]" : "text-[#344054]"}`}>
            {p.message || <span className="font-normal text-[#98A2B3]">(লেখা নেই)</span>}
          </span>
          <span className="mt-0.5 flex items-center gap-3 text-[11px] tabular-nums text-[#667085]">
            <span className="inline-flex items-center gap-1" title={p.platform === "facebook" ? "রিঅ্যাকশন" : "লাইক"}><Icon name="like" size={13} />{num(p.reactions)}</span>
            <span className="inline-flex items-center gap-1" title="কমেন্ট"><Icon name="comment" size={13} />{num(p.comments)}</span>
            {p.platform === "facebook" && <span className="inline-flex items-center gap-1" title="শেয়ার"><Icon name="share" size={13} />{num(p.shares)}</span>}
            <span className="inline-flex items-center gap-1" title={p.views == null ? "দেখার হিসাব নেই (insights অনুমতি লাগবে)" : "কতবার দেখা হয়েছে"}><Icon name="eye" size={13} />{num(p.views)}</span>
            {p.new_comments > 0 && (
              <span className="ml-auto inline-flex h-5 items-center gap-1 rounded-full bg-[#FFFAEB] px-2 text-[11px] font-semibold text-[#B54708] ring-1 ring-inset ring-[#FEDF89]" title="উত্তর বাকি কমেন্ট">
                <span className="h-1.5 w-1.5 rounded-full bg-[#F79009]" />{p.new_comments}
              </span>
            )}
          </span>
        </span>
      </button>
    </li>
  );
}

// ── the open post ────────────────────────────────────────────────────────

function buildTree(nodes, order) {
  const byId = Object.fromEntries(nodes.map((n) => [n.id, n]));
  const children = {};
  const roots = [];
  for (const n of nodes) {
    if (n.parent && byId[n.parent]) (children[n.parent] ||= []).push(n);
    else roots.push(n);
  }
  const t = (n) => parseDhakaDate(n.created_time)?.getTime() || 0;
  const weight = (n) => (n.likes || 0) + (children[n.id]?.length || 0) * 2;
  const cmp = order === "newest" ? (a, b) => t(b) - t(a) : order === "top" ? (a, b) => weight(b) - weight(a) || t(a) - t(b) : (a, b) => t(a) - t(b);
  roots.sort(cmp);
  Object.values(children).forEach((list) => list.sort((a, b) => t(a) - t(b)));
  const hasNew = {};
  const mark = (n) => {
    let any = n.is_new;
    for (const c of children[n.id] || []) any = mark(c) || any;
    hasNew[n.id] = any;
    return any;
  };
  roots.forEach(mark);
  return { roots, children, byId, hasNew };
}

function rootOf(byId, n) {
  let cur = n;
  while (cur.parent && byId[cur.parent]) cur = byId[cur.parent];
  return cur;
}

/**
 * A video / reel that always plays:
 * 1. the video file Meta gave at the last sync, in the browser's own player;
 * 2. that link expired, or Meta gave none -> ask the server for a fresh one (GET /posts/{id}/video);
 * 3. still none (a shared / live video, or a token without access) -> Facebook's / Instagram's own player.
 * Until play is pressed only the poster shows, so a long feed does not download videos.
 */
function VideoPlayer({ post, autoPlay = false, fill = false }) {
  const [src, setSrc] = useState(post.video_url || "");
  const [embed, setEmbed] = useState("");
  const [started, setStarted] = useState(autoPlay);
  const [state, setState] = useState("idle"); // idle | loading | video | embed | none
  const asked = useRef(false);

  useEffect(() => {
    setSrc(post.video_url || "");
    setEmbed("");
    setStarted(autoPlay);
    setState("idle");
    asked.current = false;
  }, [post.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const fresh = useCallback(async () => {
    if (asked.current) {
      setState(embed ? "embed" : "none");
      return;
    }
    asked.current = true;
    setState("loading");
    try {
      const { data } = await getPostVideo(post.id);
      setEmbed(data.embed || "");
      if (data.url && data.url !== src) {
        setSrc(data.url);
        setState("video");
      } else {
        setState(data.embed ? "embed" : "none");
      }
    } catch {
      setState("none");
    }
  }, [post.id, src, embed]);

  useEffect(() => {
    if (!started) return;
    if (state === "idle") {
      if (src) setState("video");
      else fresh();
    }
  }, [started, state, src, fresh]);

  const box = fill ? "h-full w-full" : "mx-auto aspect-video max-h-[34rem] w-full";

  if (!started) {
    return (
      <button type="button" onClick={() => setStarted(true)} aria-label="ভিডিও চালান"
        className={`group relative block w-full bg-black ${FOCUS} ${fill ? "h-full" : ""}`}>
        {post.picture ? <img src={post.picture} alt="" className={`${box} object-contain`} /> : <span className={`block ${box}`} />}
        <span className="absolute left-1/2 top-1/2 flex h-16 w-16 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full bg-black/60 text-white transition group-hover:scale-105 group-hover:bg-black/75">
          <svg viewBox="0 0 24 24" width="28" height="28" fill="currentColor" aria-hidden="true"><path d="M8 5v14l11-7z" /></svg>
        </span>
      </button>
    );
  }
  if (state === "video" && src) {
    return (
      <video key={src} src={src} poster={post.picture || undefined} controls autoPlay playsInline preload="auto"
        onError={fresh} className={`${box} bg-black`} aria-label="পোস্টের ভিডিও" />
    );
  }
  if (state === "embed" && embed) {
    return (
      <div className={`${fill ? "flex h-full w-full items-center justify-center" : ""} bg-black`}>
        <iframe src={embed} title="পোস্টের ভিডিও"
          className={`border-0 ${post.platform === "instagram"
            ? (fill ? "h-full w-full max-w-[30rem]" : "mx-auto block h-[38rem] w-full max-w-[28rem]") // reels are tall
            : (fill ? "aspect-video max-h-full w-full" : "aspect-video w-full")}`}
          allow="autoplay; encrypted-media; picture-in-picture; fullscreen" allowFullScreen loading="lazy" />
      </div>
    );
  }
  return (
    <div className={`relative flex items-center justify-center bg-black text-white ${box}`}>
      {post.picture && <img src={post.picture} alt="" className="absolute inset-0 h-full w-full object-contain opacity-40" />}
      <div className="relative flex flex-col items-center gap-2 p-4 text-center text-sm">
        {state === "loading" ? (
          <><Icon name="loader" size={26} spin />ভিডিও আনা হচ্ছে…</>
        ) : (
          <>
            <span>এই ভিডিওটি এখানে চালানো যাচ্ছে না।</span>
            {post.permalink && (
              <a href={post.permalink} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 rounded-lg bg-white px-3 py-1.5 font-semibold text-[#101828]">
                <Icon name="external" size={15} />{PLATFORM_LABEL[post.platform]}-এ দেখুন
              </a>
            )}
          </>
        )}
      </div>
    </div>
  );
}

/** The post's media: a video player for videos / reels, otherwise the picture (click = full screen). */
function PostMedia({ post, onView }) {
  if (isVideo(post) || post.video_url) {
    return (
      <div className="relative bg-black">
        <VideoPlayer post={post} />
        {post.picture && (
          <button type="button" onClick={() => onView(post)} title="পুরো স্ক্রিনে দেখুন" aria-label="পুরো স্ক্রিনে দেখুন"
            className="absolute right-3 top-3 inline-flex h-8 w-8 items-center justify-center rounded-lg bg-black/55 text-white hover:bg-black/75">
            <Icon name="expand" size={15} />
          </button>
        )}
      </div>
    );
  }
  if (!post.picture) return null;
  return (
    <button type="button" onClick={() => onView(post)} aria-label="ছবি বড় করে দেখুন"
      className={`group relative block w-full cursor-zoom-in bg-[#101828] ${FOCUS}`}>
      <img src={post.picture} alt="" className="mx-auto max-h-[34rem] w-full object-contain" />
      <span className="absolute right-3 top-3 inline-flex h-8 items-center gap-1.5 rounded-lg bg-black/55 px-2.5 text-xs font-medium text-white opacity-90 transition group-hover:opacity-100">
        <Icon name="expand" size={14} />বড় করে দেখুন
      </span>
    </button>
  );
}

function PostDetail({ id, initial: first, focus, can, wide, onToggleWide, onBack, onChanged, onNextPost, onView, suggestions }) {
  const [post, setPost] = useState(first || null);
  const [nodes, setNodes] = useState([]);
  const [live, setLive] = useState(true);
  const [liveError, setLiveError] = useState("");
  const [hiddenAuthors, setHiddenAuthors] = useState(0); // comments Meta sent without who wrote them
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [order, setOrder] = useState("oldest");
  const [onlyNew, setOnlyNew] = useState(false);
  const [more, setMore] = useState(false);
  const [flash, setFlash] = useState(focus || "");
  const [newCursor, setNewCursor] = useState(-1);
  const [text, setText, draft] = useDraft(`social-post-comment:${id}`, "");
  const seen = useRef(null);
  const scroller = useRef(null);
  const composerRef = useRef(null);

  const load = useCallback(async () => {
    try {
      const { data } = await getSocialPostComments(id);
      setPost(data.post);
      setNodes(data.nodes || []);
      setLive(data.live);
      setLiveError(data.error || "");
      setHiddenAuthors(data.authors_hidden || 0);
      setError("");
      if (seen.current === null) seen.current = new Set((data.nodes || []).map((n) => n.id));
    } catch (err) {
      setError(errorText(err));
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    let pending;
    // this read goes to Meta (hourly limit): only for a comment event, not for every inbox message
    const onEvent = (e) => { if (e.detail && !("comment_id" in e.detail)) return; clearTimeout(pending); pending = setTimeout(load, 800); };
    window.addEventListener("qf:social", onEvent);
    const timer = setInterval(() => document.visibilityState === "visible" && load(), 300000);
    return () => { clearTimeout(pending); window.removeEventListener("qf:social", onEvent); clearInterval(timer); };
  }, [load]);

  const tree = useMemo(() => buildTree(nodes, order), [nodes, order]);
  // everyone who commented on this post, for @-tagging (the Page itself left out)
  const people = useMemo(() => {
    const seen = new Map();
    for (const x of nodes || []) {
      if (!x.is_page && x.author && x.author_id && !seen.has(x.author_id)) {
        seen.set(x.author_id, { id: x.author_id, name: String(x.author).replace(/^@/, ""), avatar: x.avatar || "" });
      }
    }
    return [...seen.values()];
  }, [nodes]);
  const [tagged, setTagged] = useState([]);
  const newOrder = useMemo(() => {
    const out = [];
    const walk = (n) => { if (n.is_new) out.push(n.id); (tree.children[n.id] || []).forEach(walk); };
    tree.roots.forEach(walk);
    return out;
  }, [tree]);
  const fresh = (n) => seen.current && !seen.current.has(n.id) && !n.is_page;

  const scrollTo = useCallback((cid) => {
    setFlash(cid);
    requestAnimationFrame(() => {
      scroller.current?.querySelector(`[data-cid="${CSS.escape(cid)}"]`)?.scrollIntoView({ behavior: "smooth", block: "center" });
    });
  }, []);
  useEffect(() => { if (!loading && focus) scrollTo(focus); }, [loading, focus, scrollTo]);
  useEffect(() => {
    if (!flash) return undefined;
    const t = setTimeout(() => setFlash(""), 2500);
    return () => clearTimeout(t);
  }, [flash]);

  function jumpNew() {
    if (!newOrder.length) return;
    const next = (newCursor + 1) % newOrder.length;
    setNewCursor(next);
    scrollTo(newOrder[next]);
  }

  async function run(name, fn) {
    setBusy(name);
    setError("");
    try {
      await fn();
      await load();
      onChanged();
      return true;
    } catch (err) {
      setError(errorText(err));
      return false;
    } finally {
      setBusy("");
    }
  }

  const sendComment = () => run("comment", async () => {
    await commentOnSocialPost(id, { text: text.trim(), mentions: mentionsIn(text, tagged) });
    setText("");
    setTagged([]);
    draft.clear();
  });

  if (!post) return loading ? <Empty>লোড হচ্ছে…</Empty> : <ErrorLine>{error || "পোস্ট পাওয়া যায়নি"}</ErrorLine>;

  const shownRoots = onlyNew ? tree.roots.filter((n) => tree.hasNew[n.id]) : tree.roots;
  const long = (post.message || "").length > 500;
  const column = "mx-auto w-full max-w-[44rem]";
  const stamp = post.created_time || post.last_comment_at;
  const pageName = post.channel_name || PLATFORM_LABEL[post.platform];

  return (
    <div className="flex h-full min-h-0 flex-col overflow-hidden bg-white">
      <header className="flex h-12 flex-shrink-0 items-center gap-1 border-b border-[#EAECF0] px-2">
        <IconButton icon="back" label="পোস্টের তালিকায় ফিরুন" onClick={onBack} className="lg:hidden" />
        <IconButton icon="panel" label={wide ? "পোস্টের তালিকা দেখান" : "তালিকা লুকিয়ে বড় করে পড়ুন"} pressed={wide} onClick={onToggleWide} className="hidden lg:inline-flex" />
        <span className="ml-1 min-w-0 flex-1 truncate text-sm font-semibold text-[#101828]">{pageName}-এর পোস্ট</span>
        <IconButton icon="refresh" spin={busy === "refresh"} label="পোস্ট, সংখ্যা, ভিডিও ও কমেন্ট আবার আনুন" disabled={!!busy} onClick={() => run("refresh", () => refreshSocialPost(id))} />
        {post.permalink && (
          <a href={post.permalink} target="_blank" rel="noreferrer" title={`${PLATFORM_LABEL[post.platform]}-এ খুলুন`} aria-label={`${PLATFORM_LABEL[post.platform]}-এ খুলুন`}
            className={`inline-flex h-8 w-8 items-center justify-center rounded-lg text-[#667085] hover:bg-[#F2F4F7] hover:text-[#101828] ${FOCUS}`}>
            <Icon name="external" size={17} />
          </a>
        )}
        {onNextPost && (
          <button type="button" onClick={onNextPost} title="উত্তর বাকি এমন পরের পোস্ট"
            className={`ml-1 inline-flex h-8 items-center gap-1 rounded-lg border border-[#FEDF89] bg-[#FFFAEB] px-2.5 text-xs font-semibold text-[#B54708] hover:bg-[#FEF0C7] ${FOCUS}`}>
            পরের পোস্ট <Icon name="right" size={14} />
          </button>
        )}
      </header>

      <div ref={scroller} className="min-h-0 flex-1 overflow-y-auto bg-[#F9FAFB]">
        <article className={`${column} overflow-hidden border-b border-[#EAECF0] bg-white sm:my-4 sm:rounded-xl sm:border`}>
          <div className="flex items-center gap-3 px-4 pb-3 pt-4">
            <PageAvatar name={post.channel_name} platform={post.platform} pageId={post.page_id} size={40} />
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm font-semibold text-[#101828]">{pageName}</div>
              <div className="flex flex-wrap items-center gap-x-1.5 text-xs text-[#667085]">
                <span title={fullTime(stamp)}>{when(stamp)}</span>
                {post.media_type && <><span aria-hidden="true">·</span><span>{MEDIA_LABEL[post.media_type] || post.media_type}</span></>}
              </div>
            </div>
          </div>

          {post.message ? (
            <div className="px-4 pb-3">
              <p className={`whitespace-pre-wrap break-words text-[15px] leading-6 text-[#101828] ${long && !more ? "line-clamp-[8]" : ""}`}>{post.message}</p>
              {long && (
                <button type="button" onClick={() => setMore((v) => !v)} className="mt-0.5 text-sm font-semibold text-[#2554C7] hover:underline">
                  {more ? "কম দেখান" : "আরও দেখুন"}
                </button>
              )}
            </div>
          ) : null}

          <PostMedia post={post} onView={onView} />

          {/* one row, like Facebook: like · comment · share · views on the left, reach on the right */}
          <div className="flex items-center gap-0.5 px-2 py-1.5 text-sm tabular-nums text-[#344054]">
            <StatButton icon="like" value={post.reactions} pressed={post.liked}
              label={post.platform === "instagram" ? "লাইক (Instagram-এ API দিয়ে লাইক দেওয়া যায় না)" : post.liked ? "Page লাইক দিয়েছে" : "Page হিসেবে লাইক দিন"}
              disabled={post.platform !== "facebook" || post.liked || !!busy} onClick={() => run("like", () => likeSocialPost(id))} />
            <StatButton icon="comment" value={post.comments} label="কমেন্ট লিখুন" onClick={() => composerRef.current?.focus()} />
            {post.platform === "facebook" && <StatButton icon="share" value={post.shares} label="শেয়ার (Facebook-এ খুলুন)" href={post.permalink} />}
            <StatButton icon="eye" value={post.views} label={post.views == null ? "দেখার হিসাব পেতে টোকেনে read_insights / instagram_manage_insights অনুমতি লাগবে" : "কতবার দেখা হয়েছে"} />
            <span className="ml-auto inline-flex items-center gap-1.5 pr-2 text-xs text-[#667085]" title="কতজন আলাদা মানুষ দেখেছে (reach)">
              <Icon name="users" size={15} />{num(post.reach)} জন দেখেছে
            </span>
          </div>
        </article>

        <div className={`${column} bg-white sm:mb-4 sm:rounded-xl sm:border sm:border-[#EAECF0]`}>
          <div className="sticky top-0 z-10 flex h-12 items-center gap-1.5 border-b border-[#EAECF0] bg-white/95 px-3 backdrop-blur sm:rounded-t-xl">
            <label className="relative flex items-center" title="কমেন্ট সাজানো">
              <select value={order} onChange={(e) => setOrder(e.target.value)} aria-label="কমেন্ট সাজানো"
                className={`h-8 cursor-pointer appearance-none rounded-lg bg-transparent pl-1.5 pr-6 text-sm font-semibold text-[#101828] hover:bg-[#F2F4F7] ${FOCUS}`}>
                <option value="oldest">পুরোনো আগে</option>
                <option value="newest">নতুন আগে</option>
                <option value="top">সবচেয়ে প্রাসঙ্গিক</option>
              </select>
              <Icon name="down" size={15} className="pointer-events-none absolute right-1 text-[#475467]" />
            </label>
            <span className="rounded-full bg-[#F2F4F7] px-1.5 text-[11px] font-semibold tabular-nums text-[#475467]">{nodes.length}</span>
            {newOrder.length > 0 && (
              <button type="button" onClick={jumpNew} title="উত্তর বাকি পরের কমেন্টে যান"
                className={`ml-1 inline-flex h-7 items-center gap-1 rounded-full bg-[#F79009] px-2.5 text-xs font-semibold text-white hover:bg-[#DC6803] ${FOCUS}`}>
                <Icon name="arrowDown" size={13} />
                {newCursor >= 0 ? `${newCursor + 1}/${newOrder.length}` : newOrder.length} উত্তর বাকি
              </button>
            )}
            <span className="flex-1" />
            <button type="button" onClick={() => setOnlyNew((v) => !v)} aria-pressed={onlyNew}
              className={`inline-flex h-8 items-center gap-1.5 rounded-lg px-2 text-xs font-semibold ${FOCUS} ${onlyNew ? "bg-[#EEF4FF] text-[#2554C7]" : "text-[#475467] hover:bg-[#F2F4F7]"}`}>
              <Icon name="narrow" size={15} /><span className="hidden sm:inline">শুধু উত্তর বাকি</span>
            </button>
            {can("social.manage") && post.new_comments > 0 && (
              <button type="button" disabled={!!busy} onClick={() => run("seen", () => markSocialPostSeen(id))}
                title="এই পোস্টের সব উত্তর বাকি কমেন্ট সম্পন্ন করুন (Facebook-এ কিছু বদলাবে না)"
                className={`inline-flex h-8 items-center gap-1.5 rounded-lg px-2 text-xs font-semibold text-[#0B6E63] hover:bg-[#E6F7F5] disabled:opacity-50 ${FOCUS}`}>
                <Icon name="checkAll" size={15} /><span className="hidden sm:inline">সব সম্পন্ন</span>
              </button>
            )}
          </div>

          {!live && liveError && (
            <p className="mx-3 mt-3 flex items-start gap-2 rounded-lg bg-[#FFFAEB] px-3 py-2 text-xs text-[#93370D]">
              <Icon name="cloudOff" size={15} className="mt-px" />
              <span>Meta থেকে পুরো থ্রেড আনা যায়নি ({liveError})। এখানে সংরক্ষিত কমেন্টগুলো দেখানো হচ্ছে।</span>
            </p>
          )}
          {error && <div className="px-3 pt-3"><ErrorLine>{error}</ErrorLine></div>}
          {hiddenAuthors > 0 && post.platform === "facebook" && <HiddenAuthors count={hiddenAuthors} />}

          {loading ? (
            <p className="px-3 py-8 text-center text-xs text-[#98A2B3]">কমেন্ট আনা হচ্ছে…</p>
          ) : shownRoots.length === 0 ? (
            <p className="px-3 py-8 text-center text-xs text-[#98A2B3]">{onlyNew ? "উত্তর বাকি এমন কোনো থ্রেড নেই।" : "এই পোস্টে এখনো কোনো কমেন্ট নেই।"}</p>
          ) : (
            <ul className="space-y-4 px-4 py-4">
              {shownRoots.map((n) => (
                <CommentNode key={n.id} n={n} tree={tree} depth={0} postId={id} post={post} can={can}
                  flash={flash} fresh={fresh} busy={busy} run={run} suggestions={suggestions} people={people} />
              ))}
            </ul>
          )}
        </div>
      </div>

      <div className="flex-shrink-0 border-t border-[#EAECF0] bg-white p-2.5">
        <div className={`${column} flex items-end gap-2`}>
          <PageAvatar name={post.channel_name} platform={post.platform} pageId={post.page_id} size={34} />
          <div className="flex min-w-0 flex-1 items-end rounded-2xl border border-[#D0D5DD] bg-[#F9FAFB] focus-within:border-[#2554C7] focus-within:bg-white focus-within:ring-2 focus-within:ring-[#EEF4FF]">
            <MentionTextarea ref={composerRef} rows={1} className="max-h-40 min-h-[2.5rem] w-full resize-none bg-transparent px-3.5 py-2.5 text-sm text-[#101828] outline-none placeholder:text-[#98A2B3]"
              placeholder={`${pageName} হিসেবে কমেন্ট লিখুন (@ লিখে কাউকে ট্যাগ করুন)`} value={text} onChange={setText}
              people={people} onMention={(m) => setTagged((all) => [...all, m])}
              maxLength={8000} aria-label="পোস্টে কমেন্ট" onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && text.trim()) sendComment(); }} />
            <IconButton icon="send" tone={text.trim() ? "accent" : "gray"} spin={busy === "comment"} label="কমেন্ট পাঠান (Ctrl+Enter)" onClick={sendComment}
              disabled={!text.trim() || !!busy} className="m-1" />
          </div>
        </div>
      </div>
    </div>
  );
}

/** Why a commenter shows as "Facebook ইউজার": Meta leaves out who wrote a comment unless the app may read it. */
function HiddenAuthors({ count }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="mx-3 mt-3 rounded-lg border border-[#FEDF89] bg-[#FFFAEB] text-xs text-[#93370D]">
      <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open}
        className={`flex w-full items-start gap-2 px-3 py-2 text-left ${FOCUS}`}>
        <Icon name="info" size={15} className="mt-px flex-shrink-0" />
        <span className="min-w-0 flex-1">
          <b className="font-semibold">{count}টি কমেন্টের লেখকের নাম ও ছবি Facebook দিচ্ছে না।</b> Facebook-এ এগুলো সবাই দেখতে পায়, কিন্তু Meta অন্য অ্যাপকে দেয় শুধু অনুমতি থাকলে।
        </span>
        <Icon name={open ? "down" : "right"} size={15} className="mt-px flex-shrink-0" />
      </button>
      {open && (
        <ol className="list-decimal space-y-1 border-t border-[#FEDF89] px-3 py-2 pl-7 leading-5">
          <li>Meta for Developers → আপনার App → <b>App Review → Permissions</b>-এ <b>pages_read_user_content</b> ও <b>pages_read_engagement</b>-এর <b>Advanced Access</b> নিন (Business Verification লাগবে)।</li>
          <li>App-টি <b>Live</b> মোডে রাখুন। Development মোডে শুধু App-এর admin / tester-দের নাম আসে।</li>
          <li>এই অনুমতিসহ নতুন Page Access Token নিয়ে সেটআপ → সম্পাদনায় বসান, তারপর রিফ্রেশ চাপুন।</li>
          <li>এর পর থেকে webhook-এ আসা নতুন কমেন্টে নাম আসবে, আর এখানে সংরক্ষিত নামগুলোও দেখাবে।</li>
        </ol>
      )}
    </div>
  );
}

function StatButton({ icon, value, label, onClick, disabled, pressed, href }) {
  const cls = `inline-flex h-9 items-center gap-1.5 rounded-lg px-2.5 transition ${FOCUS} ${pressed ? "text-[#2554C7]" : ""} ${onClick || href ? "hover:bg-[#F2F4F7]" : "cursor-default"} disabled:cursor-default disabled:hover:bg-transparent`;
  const body = <><Icon name={icon} size={19} fill={pressed && icon === "like" ? "currentColor" : "none"} /><span className="font-semibold">{num(value)}</span></>;
  if (href) return <a href={href} target="_blank" rel="noreferrer" title={label} aria-label={`${label}: ${num(value)}`} className={cls}>{body}</a>;
  return <button type="button" title={label} aria-label={`${label}: ${num(value)}`} onClick={onClick} disabled={disabled || !onClick} className={cls}>{body}</button>;
}



const COLLAPSED_REPLIES = 2;

function CommentNode({ n, tree, depth, postId, post, can, flash, fresh, busy, run, suggestions, people = [] }) {
  const kids = tree.children[n.id] || [];
  const [expanded, setExpanded] = useState(tree.hasNew[n.id] || kids.length <= COLLAPSED_REPLIES);
  const [replying, setReplying] = useState(false);
  const [messaging, setMessaging] = useState(false);
  const [editing, setEditing] = useState(false);
  const [editText, setEditText] = useState(n.message || "");
  const [reply, setReply, replyDraft] = useDraft(`social-post-reply:${n.id}`, "");
  const [tagged, setTagged] = useState([]);
  // the person this reply answers, ready to tag with one click
  const author = !n.is_page && n.author && n.author_id ? { id: n.author_id, name: String(n.author).replace(/^@/, "") } : null;
  const [privateText, setPrivateText] = useState("");
  const editTextRef = useAutoGrow(editText, 160);
  const privateTextRef = useAutoGrow(privateText, 120);
  const [ideas, setIdeas] = useState(null); // AI suggestions: null = not asked, [] = thinking / none
  const [ideaError, setIdeaError] = useState("");
  const replyBox = useRef(null);
  const db = n.db;
  const status = db && COMMENT_STATUS[db.status];
  const manage = can("social.manage");
  const gone = db?.status === "deleted";
  const hidden = n.hidden || db?.status === "hidden";
  const shownKids = expanded ? kids : kids.slice(0, COLLAPSED_REPLIES);
  const who = n.author || (n.is_page ? post.channel_name || "Page" : `${PLATFORM_LABEL[post.platform]} ইউজার`);
  const on = (key) => busy === `${key}:${n.id}`;
  const avatar = depth ? 30 : 38;
  const fb = post.platform === "facebook";

  useEffect(() => { if (tree.hasNew[n.id]) setExpanded(true); }, [tree.hasNew, n.id]);

  const act = (action, extra) => run(`${action}:${n.id}`, () => socialPostCommentAction(postId, n.id, action, extra));
  const sendReply = () => run(`reply:${n.id}`, async () => {
    await commentOnSocialPost(postId, { text: reply.trim(), parent_id: n.id, target_id: rootOf(tree.byId, n).id,
      mentions: mentionsIn(reply, tagged) });
    setReply("");
    setTagged([]);
    replyDraft.clear();
    setReplying(false);
    setIdeas(null);
  });
  const saveEdit = async () => {
    if (await run(`edit:${n.id}`, () => editPageComment(postId, n.id, editText.trim()))) setEditing(false);
  };
  const remove = () => {
    if (window.confirm(`এই কমেন্টটি ${PLATFORM_LABEL[post.platform]} থেকে স্থায়ীভাবে মুছে ফেলবেন?\n\n"${n.message}"`)) act("delete");
  };
  async function askAi() {
    setIdeas([]);
    setIdeaError("");
    try {
      const { data } = await suggestPostReplies(postId, n.id);
      setIdeas(data.suggestions || []);
      if (!data.suggestions?.length) setIdeaError("AI কোনো সাজেশন দেয়নি");
    } catch (err) {
      setIdeas(null);
      setIdeaError(errorText(err));
    }
  }
  const openReply = () => {
    const next = !replying;
    setReplying(next);
    if (next) {
      setTimeout(() => replyBox.current?.focus(), 0);
      if (suggestions && !n.is_page && ideas === null) askAi();
    }
  };


  return (
    <li data-cid={n.id} className="scroll-mt-14">
      <div className={`-mx-2 flex items-start gap-2.5 rounded-xl px-2 py-1 transition-colors duration-700 ${flash === n.id ? "bg-[#FEF0C7]" : ""}`}>
        {n.is_page ? <PageAvatar name={post.channel_name} platform={post.platform} pageId={post.page_id} size={avatar} /> : n.profile_url ? (
          <a href={n.profile_url} target="_blank" rel="noreferrer" title={`${who}-এর প্রোফাইল দেখুন`} aria-label={`${who}-এর প্রোফাইল দেখুন`}
            className={`flex-shrink-0 rounded-full transition hover:opacity-85 ${FOCUS}`}>
            <Avatar src={n.avatar} name={who} size={avatar} />
          </a>
        ) : (
          <span className="flex-shrink-0" aria-hidden="true"><Avatar src={n.avatar} name={who} size={avatar} /></span>
        )}
        <div className={`min-w-0 flex-1 ${n.is_new ? "border-l-2 border-[#F79009] pl-2.5" : ""}`}>
          {/* name · how long ago */}
          <div className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-[13px] leading-5">
            {n.profile_url ? (
              <a href={n.profile_url} target="_blank" rel="noreferrer" title="প্রোফাইল দেখুন" className="font-semibold text-[#101828] hover:underline">{who}</a>
            ) : <span className="font-semibold text-[#101828]">{who}</span>}
            {n.is_page && <span className="rounded bg-[#EEF4FF] px-1.5 text-[11px] font-semibold text-[#2554C7]">Page</span>}
            <span className="text-xs text-[#667085]" title={fullTime(n.created_time)}>· {ago(n.created_time)}</span>
            {n.is_new && <span className="rounded-full bg-[#FFFAEB] px-2 text-[11px] font-semibold text-[#B54708] ring-1 ring-inset ring-[#FEDF89]">উত্তর বাকি</span>}
            {fresh(n) && <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-[#2554C7]"><span className="h-1.5 w-1.5 animate-pulse rounded-full bg-[#2554C7]" />এইমাত্র এসেছে</span>}
            {status && <span className={`text-xs font-medium ${status.cls}`}>· {status.label}</span>}
            {hidden && !status && <span className="text-xs font-medium text-[#667085]">· লুকানো</span>}
          </div>

          {editing ? (
            <div className="mt-1 space-y-1.5">
              <textarea ref={editTextRef} autoFocus rows={1} className={`${INPUT} max-h-40 min-h-9 w-full resize-none py-1.5 text-sm`} value={editText} maxLength={8000}
                onChange={(e) => setEditText(e.target.value)} aria-label="রিপ্লাই এডিট" />
              <div className="flex gap-1.5">
                <ToolBtn variant="primary" onClick={saveEdit} disabled={!editText.trim() || !!busy}>{on("edit") ? "সেভ হচ্ছে…" : "সেভ করুন"}</ToolBtn>
                <ToolBtn onClick={() => setEditing(false)}>বাতিল</ToolBtn>
              </div>
            </div>
          ) : (
            <p className={`mt-0.5 whitespace-pre-wrap break-words text-sm leading-[1.45rem] ${gone ? "text-[#98A2B3] line-through" : "text-[#101828]"} ${hidden ? "opacity-60" : ""}`}>
              {n.message || <span className="text-[#98A2B3]">(লেখা নেই)</span>}
            </p>
          )}
          {n.picture && <img src={n.picture} alt="" loading="lazy" className="mt-1.5 max-h-48 rounded-lg" />}

          {/* who did what from here */}
          {(n.by?.name || (db?.replied_by && db.status === "replied") || db?.private_replied || n.messaged_by || n.ai) && (
            <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px]">
              {n.by?.name && (
                <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 font-medium ${n.by.ai ? "bg-[#F4F3FF] text-[#5925DC]" : "bg-[#EEF4FF] text-[#17368F]"}`}
                  title={when(n.by.at)}>
                  <Icon name={n.by.ai ? "sparkles" : "userCheck"} size={12} />{n.by.ai ? "AI এজেন্ট লিখেছে" : `${n.by.name} লিখেছেন`}
                </span>
              )}
              {!n.by?.name && db?.replied_by && db.status === "replied" && (
                <span className="inline-flex items-center gap-1 rounded-full bg-[#E6F7F5] px-2 py-0.5 font-medium text-[#0B6E63]"><Icon name="reply" size={12} />{db.replied_by} উত্তর দিয়েছেন</span>
              )}
              {(db?.private_replied || n.messaged_by) && (
                <span className="inline-flex items-center gap-1 rounded-full bg-[#EEF4FF] px-2 py-0.5 font-medium text-[#17368F]">
                  <Icon name="dm" size={12} />{n.messaged_by?.name ? `${n.messaged_by.name} মেসেজ পাঠিয়েছেন` : "মেসেজ পাঠানো হয়েছে"}
                </span>
              )}
              {n.ai && (
                <span className="inline-flex items-center gap-1 rounded-full bg-[#F4F3FF] px-2 py-0.5 font-medium text-[#5925DC]" title={n.ai.note}>
                  <Icon name="sparkles" size={12} />AI: {n.ai.note.split(":")[0]}
                </span>
              )}
            </div>
          )}
          {db?.error && <p className="mt-0.5 text-xs text-[#D92D20]">{db.error}</p>}

          {/* every action as an icon (name on hover), all in one row */}
          {!gone && !editing && (
            <div className="-ml-1 mt-0.5 flex flex-wrap items-center gap-0.5">
              {fb && !n.is_page && (
                <IconButton icon={on("like") ? "loader" : "like"} spin={on("like")} size="sm" tone="blue" pressed={db?.liked}
                  label={db?.liked ? "Page লাইক দিয়েছে" : "Page হিসেবে লাইক দিন"} disabled={db?.liked || !!busy} onClick={() => act("like")} />
              )}
              <IconButton icon="reply" size="sm" tone="blue" pressed={replying} label={`${who}-কে রিপ্লাই দিন`} onClick={openReply} />
              {fb && !n.is_page && !db?.private_replied && (
                <IconButton icon="dm" size="sm" tone="blue" pressed={messaging} label="Messenger-এ মেসেজ পাঠান" onClick={() => setMessaging((v) => !v)} />
              )}
              {n.editable && (
                <IconButton icon="pencil" size="sm" tone="blue" pressed={editing} label="রিপ্লাই এডিট করুন" onClick={() => { setEditText(n.message || ""); setEditing(true); }} />
              )}
              {manage && n.is_new && <IconButton icon="check" size="sm" tone="teal" label="সম্পন্ন (উত্তর লাগবে না)" disabled={!!busy} onClick={() => act("done")} />}
              {manage && (hidden
                ? <IconButton icon="eye" size="sm" label="আবার দেখান" disabled={!!busy} onClick={() => act("unhide")} />
                : <IconButton icon="eyeOff" size="sm" label="লুকান (শুধু লেখক দেখবে)" disabled={!!busy} onClick={() => act("hide")} />)}
              {manage && <IconButton icon="trash" size="sm" tone="red" label="মুছে ফেলুন" disabled={!!busy} onClick={remove} />}
              {n.likes > 0 && (
                <span className="ml-1 inline-flex items-center gap-1 text-xs tabular-nums text-[#667085]" title={`${n.likes}টি লাইক`}>
                  <span className="flex h-4 w-4 items-center justify-center rounded-full bg-[#2554C7] text-white"><Icon name="like" size={9} /></span>{n.likes}
                </span>
              )}
            </div>
          )}

          {replying && (
            <div className="mt-1.5 space-y-1.5">
              {suggestions && !n.is_page && (
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-[#5925DC]"><Icon name="sparkles" size={13} />AI সাজেশন</span>
                  {ideas?.length === 0 && !ideaError && <span className="inline-flex items-center gap-1 text-[11px] text-[#98A2B3]"><Icon name="loader" size={12} spin />ভাবছে…</span>}
                  {(ideas || []).map((s) => (
                    <button key={s} type="button" onClick={() => { setReply(s); replyBox.current?.focus(); }} title="এই উত্তরটি বসান"
                      className={`max-w-full truncate rounded-full border border-[#D9D6FE] bg-[#F4F3FF] px-2.5 py-1 text-left text-xs text-[#3E1C96] hover:border-[#BDB4FE] ${FOCUS}`}>{s}</button>
                  ))}
                  {ideas !== null && ideas.length > 0 && (
                    <button type="button" onClick={askAi} title="আরও সাজেশন" aria-label="আরও সাজেশন" className="text-[#5925DC]"><Icon name="refresh" size={13} /></button>
                  )}
                  {ideaError && <span className="text-[11px] text-[#B42318]">{ideaError}</span>}
                </div>
              )}
              {author && !reply.includes(`@${author.name}`) && (
                <button type="button" onClick={() => { setReply(tagPerson(reply, author)); setTagged((all) => [...all, author]); replyBox.current?.focus(); }}
                  className={`inline-flex items-center gap-1 rounded-full border border-[#D1E0FF] bg-[#F5F8FF] px-2.5 py-0.5 text-[11px] font-semibold text-[#17368F] hover:border-[#84ADFF] ${FOCUS}`}>
                  <i className="ti ti-at" aria-hidden="true" />{author.name}-কে ট্যাগ করুন
                </button>
              )}
              <div className="flex min-w-0 items-end rounded-2xl border border-[#D0D5DD] bg-white focus-within:border-[#2554C7] focus-within:ring-2 focus-within:ring-[#EEF4FF]">
                <MentionTextarea ref={replyBox} rows={1} className="max-h-32 min-h-[2.25rem] w-full resize-none bg-transparent px-3 py-2 text-sm outline-none placeholder:text-[#98A2B3]" value={reply}
                  placeholder={`${who}-কে রিপ্লাই লিখুন (@ লিখে ট্যাগ করুন)`} maxLength={8000} aria-label={`${who}-কে রিপ্লাই`}
                  onChange={setReply} people={people} onMention={(m) => setTagged((all) => [...all, m])}
                  onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && reply.trim()) sendReply(); }} />
                <IconButton icon="send" tone={reply.trim() ? "accent" : "gray"} spin={on("reply")} label="রিপ্লাই পাঠান (Ctrl+Enter)" onClick={sendReply}
                  disabled={!reply.trim() || !!busy} size="sm" className="m-1" />
              </div>
            </div>
          )}
          {messaging && (
            <div className="mt-1.5 space-y-1.5 rounded-xl border border-[#E4E7EC] bg-white p-2.5">
              <p className="flex items-center gap-1.5 text-xs text-[#667085]"><Icon name="info" size={13} />প্রতি কমেন্টে একবার, ৭ দিনের মধ্যে। উত্তর এলে কথোপকথন ও লিডে আসবে।</p>
              <textarea ref={privateTextRef} rows={1} className={`${INPUT} max-h-32 min-h-9 w-full resize-none py-1.5 text-sm`} value={privateText} placeholder={DEFAULT_PRIVATE_TEXT}
                maxLength={2000} aria-label="Messenger মেসেজ" onChange={(e) => setPrivateText(e.target.value)} />
              <div className="flex gap-1.5">
                <ToolBtn variant="primary" disabled={!!busy} onClick={() => { act("message", (privateText || DEFAULT_PRIVATE_TEXT).trim()); setMessaging(false); }}>মেসেজ পাঠান</ToolBtn>
                <ToolBtn onClick={() => setMessaging(false)}>বাতিল</ToolBtn>
              </div>
            </div>
          )}

          {kids.length > 0 && (
            <ul className="mt-3 space-y-3">
              {shownKids.map((c) => (
                <CommentNode key={c.id} n={c} tree={tree} depth={depth + 1} postId={postId} post={post} can={can}
                  flash={flash} fresh={fresh} busy={busy} run={run} suggestions={suggestions} people={people} />
              ))}
              {!expanded && kids.length > COLLAPSED_REPLIES && (
                <li>
                  <button type="button" onClick={() => setExpanded(true)} className="inline-flex items-center gap-1 text-xs font-semibold text-[#475467] hover:text-[#101828]">
                    <Icon name="down" size={14} />আরও {kids.length - COLLAPSED_REPLIES}টি রিপ্লাই দেখুন
                  </button>
                </li>
              )}
            </ul>
          )}
        </div>
      </div>
    </li>
  );
}

/** Full screen: the post's media (videos play) as large as the screen allows, its text and numbers beside it. */
function MediaViewer({ post, items, onClose, onMove }) {
  const list = items.filter((p) => p.picture || p.video_url || isVideo(p));
  const i = list.findIndex((p) => p.id === post.id);
  const prev = i > 0 ? list[i - 1] : null;
  const next = i >= 0 && i < list.length - 1 ? list[i + 1] : null;
  const closeRef = useRef(null);
  useEffect(() => {
    closeRef.current?.focus();
    const key = (e) => {
      if (e.key === "Escape") onClose();
      else if (e.key === "ArrowLeft" && prev) onMove(prev);
      else if (e.key === "ArrowRight" && next) onMove(next);
    };
    document.addEventListener("keydown", key);
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.removeEventListener("keydown", key); document.body.style.overflow = overflow; };
  }, [prev, next, onClose, onMove]);

  return (
    <div role="dialog" aria-modal="true" aria-label="পোস্ট বড় করে দেখা" className="fixed inset-0 z-[80] flex flex-col bg-[#0C111D] md:flex-row">
      <div className="relative flex min-h-0 flex-1 items-center justify-center p-4 md:p-10" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
        {isVideo(post) || post.video_url ? (
          <VideoPlayer post={post} autoPlay fill />
        ) : (
          <img src={post.picture} alt="" className="h-full w-full object-contain" />
        )}
        {prev && (
          <button type="button" onClick={() => onMove(prev)} aria-label="আগের পোস্ট"
            className="absolute left-3 top-1/2 flex h-11 w-11 -translate-y-1/2 items-center justify-center rounded-full bg-white/10 text-white hover:bg-white/20 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white">
            <Icon name="left" size={22} />
          </button>
        )}
        {next && (
          <button type="button" onClick={() => onMove(next)} aria-label="পরের পোস্ট"
            className="absolute right-3 top-1/2 flex h-11 w-11 -translate-y-1/2 items-center justify-center rounded-full bg-white/10 text-white hover:bg-white/20 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white">
            <Icon name="right" size={22} />
          </button>
        )}
      </div>
      <aside className="flex max-h-[40vh] flex-shrink-0 flex-col border-t border-white/10 bg-[#161B26] text-white md:max-h-none md:w-[22rem] md:border-l md:border-t-0">
        <div className="flex items-center gap-3 border-b border-white/10 p-4">
          <PageAvatar name={post.channel_name} platform={post.platform} pageId={post.page_id} size={36} />
          <div className="min-w-0 flex-1">
            <div className="truncate text-sm font-semibold">{post.channel_name || PLATFORM_LABEL[post.platform]}</div>
            <div className="text-xs text-white/60">{when(post.created_time || post.last_comment_at)}</div>
          </div>
          <button ref={closeRef} type="button" onClick={onClose} aria-label="বন্ধ করুন (Esc)" title="বন্ধ করুন (Esc)"
            className="flex h-9 w-9 items-center justify-center rounded-lg text-white/80 hover:bg-white/10 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white">
            <Icon name="x" size={20} />
          </button>
        </div>
        <p className="min-h-0 flex-1 overflow-y-auto whitespace-pre-wrap break-words p-4 text-[15px] leading-6 text-white/90">{post.message || "(লেখা নেই)"}</p>
        <div className="flex items-center gap-1 border-t border-white/10 px-2 py-2 text-sm tabular-nums">
          {[["like", post.reactions, "রিঅ্যাকশন"], ["comment", post.comments, "কমেন্ট"], ["share", post.shares, "শেয়ার"], ["eye", post.views, "বার দেখা"]].map(([icon, v, label]) => (
            <span key={label} className="inline-flex items-center gap-1.5 px-2.5 py-1.5" title={label}><Icon name={icon} size={18} className="text-white/70" /><b className="font-semibold">{num(v)}</b></span>
          ))}
        </div>
        {post.permalink && (
          <a href={post.permalink} target="_blank" rel="noreferrer"
            className="flex items-center justify-center gap-2 border-t border-white/10 py-3 text-sm font-semibold text-white/90 hover:bg-white/5">
            <Icon name="external" size={15} />{PLATFORM_LABEL[post.platform]}-এ খুলুন
          </a>
        )}
      </aside>
    </div>
  );
}
