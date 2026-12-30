import { memo, useRef, useState } from "react";
import ProfileAvatar from "../ProfileAvatar.jsx";
import { API_BASE } from "../../api/guest.js";
import { dhakaDateKey, formatDate, formatTime } from "../../utils/format.js";
import { DeliveryTicks, MessageActions, ReactionChips, downloadAttachment, messageAttachments } from "./MessageTools.jsx";
import { ForwardedLabel, QuotedMessage } from "./MessageMenu.jsx";

export function resolveUrl(url) {
  if (!url) return url;
  return url.startsWith("http") || url.startsWith("blob:") ? url : `${API_BASE}${url}`;
}

export function chatTime(value) {
  if (!value) return "";
  return dhakaDateKey(value) === dhakaDateKey(new Date()) ? formatTime(value) : `${formatDate(value)} ${formatTime(value)}`;
}

function formatBytes(size) {
  if (!size) return "";
  if (size < 1024 * 1024) return `${Math.max(1, Math.round(size / 1024))} KB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MB`;
}

function fileIcon(name = "") {
  const ext = name.split(".").pop().toLowerCase();
  if (ext === "pdf") return ["ti-file-type-pdf", "text-[#D92D20]"];
  if (["doc", "docx", "odt"].includes(ext)) return ["ti-file-type-doc", "text-[#2554C7]"];
  if (["xls", "xlsx", "csv", "ods"].includes(ext)) return ["ti-file-spreadsheet", "text-[#067647]"];
  if (["ppt", "pptx"].includes(ext)) return ["ti-file-type-ppt", "text-[#DC6803]"];
  if (["zip", "rar", "7z"].includes(ext)) return ["ti-file-zip", "text-[#7A5AF8]"];
  if (["mp3", "m4a", "wav", "ogg"].includes(ext)) return ["ti-music", "text-[#DD2590]"];
  if (["mp4", "mov", "webm"].includes(ext)) return ["ti-movie", "text-[#DD2590]"];
  if (ext === "txt") return ["ti-file-text", "text-[#475467]"];
  return ["ti-file", "text-[#475467]"];
}

function ImageAttachment({ item, sending, onOpen, onLoad }) {
  const [loaded, setLoaded] = useState(false);
  const src = resolveUrl(item.local_preview || item.thumb_url || item.url);
  return (
    <button type="button" onClick={() => !sending && onOpen?.()} aria-label="ছবি বড় করে দেখুন"
      className={`relative block overflow-hidden rounded-xl ${loaded ? "" : "h-48 w-60 bg-[#EAECF0]"}`}>
      <img src={src} alt={item.name || "ছবি"} loading="lazy" decoding="async" draggable={false}
        onLoad={() => { setLoaded(true); onLoad?.(); }}
        className={`block max-h-80 w-auto max-w-[min(280px,70vw)] object-cover transition-opacity ${loaded ? "opacity-100" : "opacity-0"}`} />
      {!loaded && <i className="ti ti-photo absolute inset-0 m-auto h-8 w-8 text-3xl text-[#98A2B3]" aria-hidden="true" />}
      {sending && (
        <span className="absolute inset-0 flex items-center justify-center bg-black/30">
          <i className="ti ti-loader-2 animate-spin text-2xl text-white" aria-hidden="true" />
        </span>
      )}
    </button>
  );
}

/** Several pictures sent together, WhatsApp style: a 2-column grid, the 4th tile shows "+N". */
function ImageGrid({ images, sending, onOpen, onLoad }) {
  const shown = images.slice(0, 4);
  const extra = images.length - shown.length;
  return (
    <div className="grid w-[min(280px,70vw)] grid-cols-2 gap-1">
      {shown.map(({ item, index }, place) => (
        <button key={item.url || index} type="button" onClick={() => !sending && onOpen?.(index)} aria-label="ছবি বড় করে দেখুন"
          className={`relative block overflow-hidden rounded-lg bg-[#EAECF0] ${shown.length === 3 && place === 0 ? "col-span-2 aspect-[2/1]" : "aspect-square"}`}>
          <img src={resolveUrl(item.local_preview || item.thumb_url || item.url)} alt={item.name || "ছবি"} loading="lazy" decoding="async"
            draggable={false} onLoad={onLoad} className="h-full w-full object-cover" />
          {extra > 0 && place === shown.length - 1 && (
            <span className="absolute inset-0 flex items-center justify-center bg-black/50 text-2xl font-bold text-white">+{extra}</span>
          )}
          {sending && (
            <span className="absolute inset-0 flex items-center justify-center bg-black/30">
              <i className="ti ti-loader-2 animate-spin text-xl text-white" aria-hidden="true" />
            </span>
          )}
        </button>
      ))}
    </div>
  );
}

function FileAttachment({ item, index, message, mine, scope, onError }) {
  const [busy, setBusy] = useState(false);
  const [icon, tone] = fileIcon(item.name);
  async function download() {
    if (message.sending || busy) return;
    setBusy(true);
    try { await downloadAttachment(scope, message, index); }
    catch { onError?.("ফাইল ডাউনলোড করা যায়নি। সংযোগ যাচাই করে আবার চেষ্টা করুন।"); }
    finally { setBusy(false); }
  }
  return (
    <button type="button" onClick={download} title="ডাউনলোড"
      className={`flex w-64 max-w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-left ${mine ? "bg-white/15 hover:bg-white/25" : "bg-[#F2F4F7] hover:bg-[#EAECF0]"}`}>
      <span className={`flex h-10 w-10 flex-shrink-0 items-center justify-center rounded-lg bg-white ${tone}`}>
        <i className={`ti ${icon} text-2xl`} aria-hidden="true" />
      </span>
      <span className="min-w-0 flex-1">
        <span className={`block truncate text-[13px] font-bold ${mine ? "text-white" : "text-[#101828]"}`}>{item.name || "ফাইল"}</span>
        <span className={`block text-[11px] ${mine ? "text-white/75" : "text-[#667085]"}`}>
          {formatBytes(item.size)}{item.name?.includes(".") ? ` · ${item.name.split(".").pop().toUpperCase()}` : ""}
        </span>
      </span>
      <span className={`flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-full ${mine ? "bg-white/20 text-white" : "bg-white text-[#475467]"}`}>
        <i className={`ti ${busy || message.sending ? "ti-loader-2 animate-spin" : "ti-download"} text-[16px]`} aria-hidden="true" />
      </span>
    </button>
  );
}

/** One chat message, WhatsApp style: bubble · reactions · time + ticks outside it. */
function MessageRow({ message: m, mine, scope, group, userId, onChange, onError, onOpenImage, onMediaLoad, onReply, onForward, onJump }) {
  const [toolsOpen, setToolsOpen] = useState(false);
  const press = useRef(null);
  // every file sent with this message shares this one bubble
  const items = messageAttachments(m).map((item, index) => ({ item, index }));
  const images = items.filter(({ item }) => item.kind === "image");
  const files = items.filter(({ item }) => item.kind !== "image");
  const isImage = images.length > 0;
  // only picture(s), nothing else: shown on their own, without the bubble's frame / border (WhatsApp style)
  const imageOnly = isImage && !files.length && !m.body && !m.deleted_at && !m.reply_to && !m.forwarded;

  // phones: long-press a bubble to react / open the menu
  const startPress = (e) => {
    if (e.pointerType === "mouse") return;
    clearTimeout(press.current);
    press.current = setTimeout(() => setToolsOpen(true), 450);
  };
  const cancelPress = () => clearTimeout(press.current);

  const bubble = mine
    ? "rounded-2xl rounded-br-md bg-[#2554C7] text-white"
    : "rounded-2xl rounded-bl-md border border-[#E4E7EC] bg-white text-[#101828]";

  return (
    <div id={`msg-${scope}-${m.id}`} className={`group/msg flex scroll-mt-16 rounded-xl transition-colors ${mine ? "justify-end" : "justify-start"}`}>
      <div className={`flex max-w-[88%] items-end gap-2 lg:max-w-[70%] ${mine ? "flex-row-reverse" : ""}`}>
        {group && !mine && <ProfileAvatar name={m.sender_name} imageUrl={m.sender_image_url} className="mb-5 h-7 w-7 flex-shrink-0" />}
        <div className={`flex min-w-0 flex-col ${mine ? "items-end" : "items-start"}`}>
          <div className="relative min-w-0 max-w-full" onPointerDown={startPress} onPointerUp={cancelPress} onPointerLeave={cancelPress} onPointerCancel={cancelPress}
            onContextMenu={(e) => { if (toolsOpen) e.preventDefault(); }}>
            <MessageActions message={m} scope={scope} mine={mine} userId={userId} open={toolsOpen} onOpenChange={setToolsOpen} onChange={onChange} onError={onError} onReply={onReply} onForward={onForward} />
            <div className={`${imageOnly ? "" : bubble} ${imageOnly ? "" : isImage ? "p-1" : "px-3.5 py-2"} text-[14px] leading-relaxed`}>
              {group && !mine && <div className={`text-[11px] font-bold text-[#2554C7] ${imageOnly ? "mb-0.5 px-1" : isImage ? "px-2 pt-1" : "mb-0.5"}`}>{m.sender_name}</div>}
              {m.forwarded && !m.deleted_at && <div className={isImage ? "px-2 pt-1" : ""}><ForwardedLabel mine={mine} /></div>}
              {m.reply_to && !m.deleted_at && <div className={isImage ? "px-1 pt-1" : ""}><QuotedMessage quote={m.reply_to} mine={mine} onOpen={onJump} /></div>}
              {images.length === 1 && <ImageAttachment item={images[0].item} sending={m.sending} onOpen={() => onOpenImage?.(m, images[0].index)} onLoad={onMediaLoad} />}
              {images.length > 1 && <ImageGrid images={images} sending={m.sending} onOpen={(index) => onOpenImage?.(m, index)} onLoad={onMediaLoad} />}
              {files.length > 0 && (
                <div className={`flex flex-col gap-1 ${isImage ? "mt-1" : ""} ${m.body ? "mb-1.5" : ""}`}>
                  {files.map(({ item, index }) => (
                    <FileAttachment key={item.url || index} item={item} index={index} message={m} mine={mine} scope={scope} onError={onError} />
                  ))}
                </div>
              )}
              {m.deleted_at
                ? <p className="flex items-center gap-1 italic opacity-70"><i className="ti ti-ban text-[13px]" aria-hidden="true" />বার্তা মুছে ফেলা হয়েছে</p>
                : m.body && <p className={`whitespace-pre-wrap [overflow-wrap:anywhere] ${isImage ? "px-2 pb-1 pt-1.5" : ""}`}>{m.body}</p>}
            </div>
          </div>
          <ReactionChips message={m} scope={scope} userId={userId} onChange={onChange} onError={onError} mine={mine} />
          <div className="mt-0.5 flex items-center gap-1 px-1 text-[10.5px] text-[#98A2B3]">
            {m.pinned_at && !m.deleted_at && <i className="ti ti-pin-filled text-[11px] text-[#B54708]" title="পিন করা" aria-label="পিন করা" />}
            {m.edited_at && !m.deleted_at && <span>সম্পাদিত ·</span>}
            <span>{chatTime(m.created_at)}</span>
            {mine && !m.deleted_at && <DeliveryTicks message={m} scope={scope} />}
          </div>
        </div>
      </div>
    </div>
  );
}

export default memo(MessageRow);
