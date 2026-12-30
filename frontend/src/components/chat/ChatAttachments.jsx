import { useCallback, useEffect, useRef, useState } from "react";
import { attachAiFile, getLinkPreview } from "../../api/aiChat.js";
import { profileImageSrc } from "../ProfileAvatar.jsx";

// Files from the person's own computer for the AI chat (widget + full page): pick (📎), drag-drop or paste.
// Each file is uploaded to /api/agent/attach, which reads it to text (picture → AI description, audio → transcript,
// document → its text); only that text goes with the question. Nothing is stored on the server.
export const ATTACH_ACCEPT = "image/*,audio/*,video/*,.pdf,.docx,.xlsx,.pptx,.odt,.csv,.txt,.md,.html,.htm,.json";
const MAX_FILES = 5;
const MAX_BYTES = 20 * 1024 * 1024; // the server's limit (app/agent/attachments.py, app/test_chat_files.py)
const DOC_EXT = new Set(["pdf", "docx", "xlsx", "pptx", "odt", "csv", "txt", "md", "html", "htm", "json"]);
const KIND_BN = { image: "ছবি", audio: "অডিও", video: "ভিডিও", document: "ফাইল" };
/** The limits, shown next to 📎 (title) and under the chips. */
const attachLimits = (max = MAX_FILES) =>
  `ছবি, অডিও / ভিডিও, PDF, Word, Excel, PowerPoint, CSV, TXT, Markdown, HTML, JSON · প্রতিটি সর্বোচ্চ ২০ MB · একবারে ${max === 1 ? "১টি" : `${max}টি`} ফাইল`;

/** What the browser can tell before sending: "image" | "audio" | "video" | "document" | "" (not supported). */
function fileKind(file) {
  const type = (file?.type || "").toLowerCase();
  const ext = (/\.([a-z0-9]{1,5})$/i.exec(file?.name || "")?.[1] || "").toLowerCase();
  if (type.startsWith("image/")) return "image";
  if (type.startsWith("video/") || ["mp4", "mov", "webm", "3gp", "mkv"].includes(ext)) return "video";
  if (type.startsWith("audio/") || ["mp3", "m4a", "ogg", "oga", "opus", "wav", "aac", "amr"].includes(ext)) return "audio";
  if (DOC_EXT.has(ext)) return "document";
  return "";
}

/** A file refused in the browser (Bangla, with the size it really has), or "" when it may go. `checkKind`: only
 * for the test chat (the other chats let the server say what it can read). */
function localError(file, checkKind = false) {
  const size = Number(file?.size);
  if (Number.isFinite(size) && size === 0) return "ফাইলটি খালি (০ বাইট)।";
  if (size > MAX_BYTES) return `ফাইলটি ${sizeText(size)} — সর্বোচ্চ ২০ MB; ছোট করে দিন।`;
  if (checkKind && !fileKind(file)) return "এই ধরনের ফাইল চলে না — ছবি, অডিও / ভিডিও, PDF, Word, Excel, CSV, TXT দিন।";
  return "";
}

function errText(err) {
  const d = err?.response?.data?.detail;
  return typeof d === "string" && d.trim() ? d : "ফাইলটি পড়া যায়নি।";
}

// A small picture of what was shared (user's request, 12 Dec 2026; sharper + text files 18 Dec 2026): pictures and
// video frames are drawn in the browser into a ~320 px JPEG (a data: address, ~15–40 KB) and a text file's first
// lines into a small page — kept with the chat (and opened big on a click); the file itself is not.
const THUMB_PX = 320;
const TEXT_THUMB_EXT = new Set(["txt", "md", "csv", "json", "html", "htm"]);

function drawThumb(source, width, height) {
  const scale = Math.min(1, THUMB_PX / Math.max(width, height || 1));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(width * scale));
  canvas.height = Math.max(1, Math.round(height * scale));
  canvas.getContext("2d").drawImage(source, 0, 0, canvas.width, canvas.height);
  return canvas.toDataURL("image/jpeg", 0.72);
}

/** The first lines of a text file drawn as a small page (a "thumbnail" for TXT / CSV / Markdown / JSON / HTML). */
async function textThumb(file) {
  const text = (await file.slice(0, 1200).text()).replace(/<[^>]+>/g, " ").replace(/\r/g, "");
  const canvas = document.createElement("canvas");
  canvas.width = 240;
  canvas.height = 300;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.fillStyle = "#344054";
  ctx.font = "15px 'Noto Sans Bengali', 'Hind Siliguri', sans-serif";
  let y = 24;
  for (const raw of text.split("\n")) {
    let line = raw.trim();
    while (line && y < canvas.height - 8) {
      let n = line.length;
      while (n > 1 && ctx.measureText(line.slice(0, n)).width > canvas.width - 20) n -= 1;
      ctx.fillText(line.slice(0, n), 10, y);
      line = line.slice(n);
      y += 20;
    }
    if (y >= canvas.height - 8) break;
  }
  return canvas.toDataURL("image/jpeg", 0.8);
}

function makeThumb(file) {
  const kind = fileKind(file);
  const type = kind === "image" ? "image/" : kind === "video" ? "video/" : "";
  if (kind === "document" && TEXT_THUMB_EXT.has(extOf(file?.name).toLowerCase()) && file.size > 0) {
    return textThumb(file).catch(() => "");
  }
  if (!type) return Promise.resolve("");
  const url = URL.createObjectURL(file);
  const done = (value) => { URL.revokeObjectURL(url); return value; };
  return new Promise((resolve) => {
    const fail = () => resolve(done(""));
    setTimeout(fail, 8000);
    try {
      if (type.startsWith("image/")) {
        const img = new Image();
        img.onload = () => { try { resolve(done(drawThumb(img, img.naturalWidth, img.naturalHeight))); } catch { fail(); } };
        img.onerror = fail;
        img.src = url;
        return;
      }
      const video = document.createElement("video");
      video.muted = true;
      video.preload = "metadata";
      video.onloadedmetadata = () => { video.currentTime = Math.min(1, (video.duration || 2) / 2); };
      video.onseeked = () => { try { resolve(done(drawThumb(video, video.videoWidth, video.videoHeight))); } catch { fail(); } };
      video.onerror = fail;
      video.src = url;
    } catch {
      fail();
    }
  });
}

/** The size as it really is (bug 18 Dec 2026: 150 bytes showed as "1 KB"). */
function sizeText(bytes) {
  const n = Number(bytes);
  if (!Number.isFinite(n) || n <= 0) return "";
  if (n < 1024) return `${n} বাইট`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(n < 10 * 1024 ? 1 : 0)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

function extOf(name) {
  const m = /\.([a-z0-9]{1,5})$/i.exec(name || "");
  return m ? m[1].toUpperCase() : "";
}

const KIND_ICON = { image: "ti-photo", audio: "ti-microphone", video: "ti-video", document: "ti-file-text" };

/** What goes to the agent: the text the server read, never the thumbnail. */
export const forAgent = (list) => (list || []).map(({ name, kind, text }) => ({ name, kind, text }));
/** What the chat keeps under the message: name, kind, size, the thumbnail. */
export const forMessage = (list) => (list || []).map(({ name, kind, size, thumb }) => ({ name, kind, size, ...(thumb ? { thumb } : {}) }));

// `upload`: the endpoint that reads a file to text (default /api/agent/attach; the trainer has its own);
// `local`: nothing is uploaded before sending — the File itself goes with the message (the AI test chat, where the
// file stands in for a guest's and is read the guest's way on the server); `max`: files at once.
export function useChatAttachments({ upload = attachAiFile, local = false, max = MAX_FILES } = {}) {
  const [items, setItems] = useState([]); // {key, name, status: reading | ok | error, kind, kind_label, text, error}
  const [notice, setNotice] = useState(""); // why a file was not taken (too many) — shown under the chips
  const counter = useRef(0);
  const itemsRef = useRef(items);
  itemsRef.current = items;

  const add = useCallback((fileList) => {
    let files = Array.from(fileList || []);
    if (!files.length) return;
    // bug 18 Dec 2026 ("file add kora jacha na"): a file over the limit was dropped without a word, and a refused
    // file blocked the 📎 — a refused file no longer counts, one-file chats swap the file, the rest is said out loud
    let keep = itemsRef.current.filter((it) => it.status !== "error");
    const dropped = itemsRef.current.filter((it) => it.status === "error");
    if (max === 1) {
      files = files.slice(0, 1);
      dropped.push(...keep);
      keep = [];
    }
    const room = Math.max(0, max - keep.length);
    setNotice(files.length > room ? `একবারে সর্বোচ্চ ${max}টি ফাইল — ${files.length - room}টি নেওয়া হয়নি।` : "");
    dropped.forEach((it) => it.full && URL.revokeObjectURL(it.full));
    const added = files.slice(0, room).map((file) => {
      counter.current += 1;
      const key = counter.current;
      const kind = fileKind(file) || (file.type || "").split("/")[0];
      // the whole picture / video, only in this browser, for "দেখুন" before sending (freed on remove / send)
      const full = kind === "image" || kind === "video" ? URL.createObjectURL(file) : "";
      const refused = localError(file, local);
      const first = local
        ? { status: refused ? "error" : "ok", error: refused, file, kind_label: KIND_BN[kind] || "" }
        : { status: refused ? "error" : "reading", error: refused };
      return { item: { key, name: file.name || "file", size: file.size, kind, full, ...first }, file };
    });
    const keepKeys = new Set(keep.map((it) => it.key));
    itemsRef.current = [...keep, ...added.map((a) => a.item)];
    setItems((all) => [...all.filter((it) => keepKeys.has(it.key)), ...added.map((a) => a.item)]);
    added.forEach(({ item, file }) => {
      makeThumb(file).then((thumb) => thumb && setItems((all) => all.map((it) => (it.key === item.key ? { ...it, thumb } : it))));
      if (local || item.status === "error") return;
      upload(file)
        .then(({ data }) => setItems((all) => all.map((it) => (it.key === item.key ? { ...it, ...data, kind: data.kind === "audio" && item.kind === "video" ? "video" : data.kind, status: "ok" } : it))))
        .catch((err) => setItems((all) => all.map((it) => (it.key === item.key ? { ...it, status: "error", error: errText(err) } : it))));
    });
  }, [upload, local, max]);
  const remove = useCallback((key) => { setNotice(""); setItems((all) => all.filter((it) => {
    if (it.key === key && it.full) URL.revokeObjectURL(it.full);
    return it.key !== key;
  })); }, []);
  const clear = useCallback(() => { setNotice(""); setItems((all) => { all.forEach((it) => it.full && URL.revokeObjectURL(it.full)); return []; }); }, []);
  const ready = items.filter((it) => it.status === "ok").map(({ name, kind, text, size, thumb, file }) => ({ name, kind, text, size, thumb, file }));
  const reading = items.some((it) => it.status === "reading");
  // paste (a screenshot / copied file) and drop on the composer
  const onPaste = useCallback((e) => { if (e.clipboardData?.files?.length) { e.preventDefault(); add(e.clipboardData.files); } }, [add]);
  const onDrop = useCallback((e) => { if (e.dataTransfer?.files?.length) { e.preventDefault(); add(e.dataTransfer.files); } }, [add]);
  const onDragOver = useCallback((e) => { if (e.dataTransfer?.types?.includes?.("Files")) e.preventDefault(); }, []);
  return { items, add, remove, clear, ready, reading, notice, onPaste, onDrop, onDragOver };
}

export function AttachButton({ onFiles, disabled, className = "", max = MAX_FILES }) {
  const ref = useRef(null);
  return (
    <>
      <input ref={ref} type="file" multiple={max > 1} accept={ATTACH_ACCEPT} className="hidden" data-chat-attach-input=""
        onChange={(e) => { onFiles(e.target.files); e.target.value = ""; }} />
      <button type="button" disabled={disabled} onClick={() => ref.current?.click()}
        aria-label="কম্পিউটার থেকে ফাইল, ছবি বা অডিও দিন" title={`ফাইল / ছবি / অডিও দিন — ${attachLimits(max)}`}
        className={`flex h-10 w-10 flex-shrink-0 items-center justify-center rounded-xl text-[#475467] hover:bg-[#F2F4F7] disabled:opacity-40 ${className}`}>
        <i className="ti ti-paperclip text-lg" aria-hidden="true" />
      </button>
    </>
  );
}

function Tile({ item, dark = false, big = false, children }) {
  const kind = item.kind === "image" || item.kind === "video" || item.kind === "audio" ? item.kind : "document";
  const ext = extOf(item.name);
  return (
    <span className={`relative flex ${big ? "h-20 w-20" : "h-14 w-14"} flex-shrink-0 items-center justify-center overflow-hidden rounded-lg border ${
      dark ? "border-white/25 bg-white/10" : "border-[#E4E7EC] bg-white"}`}>
      {item.thumb ? <img src={item.thumb} alt="" className="h-full w-full object-cover" />
        : <span className={`flex flex-col items-center text-[10px] font-bold ${dark ? "text-white/80" : "text-[#475467]"}`}>
          <i className={`ti ${KIND_ICON[kind]} text-xl`} aria-hidden="true" />{ext}
        </span>}
      {item.thumb && kind === "video" && (
        <span className="absolute inset-0 flex items-center justify-center bg-black/20 text-white"><i className="ti ti-player-play-filled" aria-hidden="true" /></span>
      )}
      {children}
    </span>
  );
}

/** The whole picture / video (before sending), or the saved thumbnail (a sent file), in a box over the page. */
function FullView({ item, onClose }) {
  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div role="dialog" aria-modal="true" aria-label={`${item.name} — পূর্ণ দেখা`} onClick={onClose}
      className="fixed inset-0 z-[1000] flex flex-col items-center justify-center gap-2 bg-black/80 p-4">
      {item.kind === "video" && item.full
        ? <video src={item.full} controls autoPlay className="max-h-[85vh] max-w-[92vw] rounded-lg" onClick={(e) => e.stopPropagation()} />
        : <img src={item.full || item.thumb} alt={item.name} className="max-h-[85vh] min-w-[16rem] max-w-[92vw] rounded-lg bg-white object-contain" />}
      <span className="text-sm text-white/90">{[item.name, sizeText(item.size)].filter(Boolean).join(" · ")}
        {!item.full ? " (ছোট ছবি — আসল ফাইল রাখা হয় না)" : ""} — বন্ধ করতে যেকোনো জায়গায় চাপুন</span>
    </div>
  );
}

export function AttachChips({ items, onRemove, note = "", max = MAX_FILES, notice = "" }) {
  const [open, setOpen] = useState(null);
  const close = useCallback(() => setOpen(null), []);
  if (!items?.length) return notice ? <p className="mb-1.5 px-1 text-[11px] text-[#B42318]" role="status">{notice}</p> : null;
  return (
    <>
    {open && <FullView item={open} onClose={close} />}
    <ul className="mb-1.5 flex flex-wrap gap-2 px-1" aria-label="সংযুক্ত ফাইল">
      {items.map((it) => (
        <li key={it.key} title={it.error || it.kind_label || it.name}
          className={`flex max-w-[15rem] items-center gap-2 rounded-xl border p-1.5 pr-2 text-[11px] ${
            it.status === "error" ? "border-[#FECDCA] bg-[#FEF3F2] text-[#B42318]" : "border-[#E4E7EC] bg-[#F9FAFB] text-[#344054]"}`}>
          {it.full || it.thumb ? (
            <button type="button" onClick={() => setOpen(it)} aria-label={`${it.name} বড় করে দেখুন`} title="পাঠানোর আগে বড় করে দেখুন"
              className="rounded-lg focus:outline-none focus:ring-2 focus:ring-[#84ADFF]">
              <Tile item={it} big>
                {it.status === "reading" && (
                  <span className="absolute inset-0 flex items-center justify-center bg-white/60"><i className="ti ti-loader-2 animate-spin text-[#2554C7]" aria-hidden="true" /></span>
                )}
              </Tile>
            </button>
          ) : <Tile item={it}>
            {it.status === "reading" && (
              <span className="absolute inset-0 flex items-center justify-center bg-white/60"><i className="ti ti-loader-2 animate-spin text-[#2554C7]" aria-hidden="true" /></span>
            )}
          </Tile>}
          <span className="min-w-0 flex-1">
            <span className="block truncate font-semibold">{it.name}</span>
            <span className={`block truncate ${it.status === "error" ? "" : "text-[#667085]"}`}>
              {it.status === "reading" ? "পড়ছি…" : it.status === "error" ? it.error : [it.kind_label, sizeText(it.size)].filter(Boolean).join(" · ")}
            </span>
          </span>
          <button type="button" onClick={() => onRemove(it.key)} aria-label={`${it.name} বাদ দিন`} className="self-start text-[#98A2B3] hover:text-[#344054]">
            <i className="ti ti-x" aria-hidden="true" />
          </button>
        </li>
      ))}
    </ul>
    {notice && <p className="mb-1 px-1 text-[11px] font-semibold text-[#B42318]" role="status">{notice}</p>}
    <p className="mb-1.5 px-1 text-[11px] text-[#667085]" data-attach-limits="">{note ? `${note} · ` : ""}{attachLimits(max)}</p>
    </>
  );
}

/** Under a user's message: which files went with it — a thumbnail (picture, video frame, a text file's first lines;
 * a click opens it big), an icon for the rest. */
export function SentFiles({ files, dark = false }) {
  const [open, setOpen] = useState(null);
  const close = useCallback(() => setOpen(null), []);
  if (!files?.length) return null;
  return (
    <div className="mt-1.5 flex flex-wrap gap-1.5" data-sent-files="">
      {open && <FullView item={open} onClose={close} />}
      {files.map((f, i) => (
        <span key={i} title={[f.name, sizeText(f.size)].filter(Boolean).join(" · ")}
          className={`flex max-w-[15rem] items-center gap-1.5 rounded-lg p-1 pr-2 text-[11px] ${dark ? "bg-white/10 text-white/90" : "bg-white/70 text-[#475467]"}`}>
          {f.thumb ? (
            <button type="button" onClick={() => setOpen(f)} aria-label={`${f.name} বড় করে দেখুন`} title="বড় করে দেখুন"
              className="rounded-lg focus:outline-none focus:ring-2 focus:ring-[#84ADFF]">
              <Tile item={f} dark={dark} big />
            </button>
          ) : <Tile item={f} dark={dark} />}
          <span className="min-w-0"><span className="block truncate">{f.name}</span>
            {f.size ? <span className="block opacity-70">{sizeText(f.size)}</span> : null}</span>
        </span>
      ))}
    </div>
  );
}

// ── links: a preview card (picture, site, title, a line) like a messenger — the server reads the page ──
const URL_RE = /https?:\/\/[^\s<>"')\]]+/gi;
const PREVIEWS = new Map(); // url → promise of the card (one request per link per page load)

function linksIn(text) {
  return [...new Set((String(text || "").match(URL_RE) || []).map((u) => u.replace(/[.,;:!?।]+$/, "")))].slice(0, 3);
}

function loadPreview(url) {
  if (!PREVIEWS.has(url)) PREVIEWS.set(url, getLinkPreview(url).then(({ data }) => data).catch(() => null));
  return PREVIEWS.get(url);
}

function LinkCard({ url, dark = false }) {
  const [card, setCard] = useState(undefined);
  useEffect(() => {
    let alive = true;
    loadPreview(url).then((data) => alive && setCard(data));
    return () => { alive = false; };
  }, [url]);
  if (card === undefined) {
    return <span className={`block h-14 w-[15rem] max-w-full animate-pulse rounded-xl ${dark ? "bg-white/15" : "bg-[#F2F4F7]"}`} aria-label="লিংকের প্রিভিউ আসছে" />;
  }
  if (!card || (!card.title && !card.image)) return null;
  return (
    <a href={url} target="_blank" rel="noreferrer noopener" data-testid="chat-link-card"
      className={`block w-[15rem] max-w-full overflow-hidden rounded-xl border text-left ${dark ? "border-white/25 bg-white/10 text-white" : "border-[#E4E7EC] bg-white text-[#101828]"} hover:opacity-90`}>
      {card.image && <img src={profileImageSrc(card.image)} alt="" loading="lazy" className={`block h-auto max-h-60 w-full object-contain ${dark ? "bg-white/5" : "bg-[#F9FAFB]"}`} />}
      <span className="block px-2.5 py-1.5">
        <span className={`block truncate text-[10.5px] uppercase tracking-wide ${dark ? "text-white/70" : "text-[#667085]"}`}>
          <i className="ti ti-link mr-1" aria-hidden="true" />{card.site}
        </span>
        {card.title && <span className="line-clamp-2 block text-[12.5px] font-semibold leading-snug">{card.title}</span>}
        {card.description && <span className={`mt-0.5 line-clamp-2 block text-[11.5px] leading-snug ${dark ? "text-white/80" : "text-[#475467]"}`}>{card.description}</span>}
      </span>
    </a>
  );
}

/** Preview cards for the links in a text (a sent message, or the composer while typing). */
export function LinkPreviews({ text, dark = false, className = "" }) {
  const urls = linksIn(text);
  if (!urls.length) return null;
  return (
    <div className={`mt-1.5 flex flex-wrap gap-1.5 whitespace-normal ${className}`}>
      {urls.map((u) => <LinkCard key={u} url={u} dark={dark} />)}
    </div>
  );
}

/** The composer's link previews: only after typing stops (a half-typed link is never fetched). */
export function ComposerLinkPreviews({ text }) {
  const [settled, setSettled] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => setSettled(text), 900);
    return () => clearTimeout(timer);
  }, [text]);
  if (!linksIn(settled).length || !linksIn(text).length) return null;
  return <LinkPreviews text={settled} className="mb-1.5 px-1" />;
}
