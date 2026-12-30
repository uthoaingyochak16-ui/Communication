import { useState } from "react";
import { profileImageSrc } from "../../../components/ProfileAvatar.jsx";

// What a guest (or staff) shared in a Social Inbox message, shown as Messenger / WhatsApp show it: pictures, stickers,
// videos and voice with players, files with their kind, links as preview cards. Under a picture / video / voice /
// file: what the AI saw, heard or read in it (social_media / social_vision / social_voice on the server).

const URL_RE = /(https?:\/\/[^\s<>"'`]+)/g;

// Facebook's own system line ("… See comment(https://facebook.com/story.php?…&comment_id=…)") and other very long links
// show as a short button, not a wall of address (bug 18 Dec 2026).
const COMMENT_LINK = /See comment\((https?:\/\/[^\s)]+)\)/g;
const LONG_LINK = 60;

function linkLabel(url) {
  if (/[?&]comment_id=/.test(url)) return { button: true, icon: "ti-message-circle", text: "মন্তব্য দেখুন" };
  if (url.length <= LONG_LINK) return { button: false, text: url };
  let host = "";
  try { host = new URL(url).hostname.replace(/^www\./, ""); } catch { host = ""; }
  return host && /(^|\.)(facebook|fb|instagram)\.com$/.test(host)
    ? { button: true, icon: "ti-brand-facebook", text: "Facebook-এ খুলুন" }
    : { button: false, text: `${url.slice(0, LONG_LINK - 1)}…` };
}

/** Message text with its links clickable (opened in a new tab, never passing our address on). */
export function LinkedText({ text, mine }) {
  const parts = String(text || "").replace(COMMENT_LINK, "$1").split(URL_RE);
  return (
    <p className="whitespace-pre-wrap [overflow-wrap:anywhere]">
      {parts.map((part, i) => {
        if (i % 2 === 1) {
          const url = part.replace(/[.,;:!?)\]}।]+$/, "");
          const rest = part.slice(url.length);
          const label = linkLabel(url);
          return (
            <span key={i}>
              {label.button ? (
                <a href={url} target="_blank" rel="noreferrer noopener" title={url} data-testid="short-link"
                  className={`mx-0.5 inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[12.5px] font-semibold no-underline ${mine ? "bg-white/20 text-white" : "bg-[#EEF4FF] text-[#2554C7]"} hover:opacity-90`}>
                  <i className={`ti ${label.icon} text-[13px]`} aria-hidden="true" />{label.text}
                </a>
              ) : (
                <a href={url} target="_blank" rel="noreferrer noopener" title={url} className={`underline underline-offset-2 ${mine ? "text-white" : "text-[#2554C7]"}`}>{label.text}</a>
              )}{rest}
            </span>
          );
        }
        return <span key={i}>{part}</span>;
      })}
    </p>
  );
}

/** "AI যা দেখেছে / শুনেছে / পড়েছে" under an attachment — short, opens to the whole text. */
function AiNote({ icon, label, text, mine }) {
  const [open, setOpen] = useState(false);
  if (!text) return null;
  const long = text.length > 140;
  return (
    <div className={`mt-1 rounded-lg px-2.5 py-1.5 text-[12.5px] leading-snug ${mine ? "bg-white/15 text-white" : "bg-[#F2F4F7] text-[#344054]"}`}>
      <p className="whitespace-pre-wrap">
        <i className={`ti ${icon} mr-1 text-[13px] opacity-70`} aria-hidden="true" />
        <span className="font-semibold">{label}: </span>
        {open || !long ? text : `${text.slice(0, 140)}…`}
      </p>
      {long && (
        <button type="button" onClick={() => setOpen((v) => !v)} className="mt-0.5 text-[11px] font-semibold underline underline-offset-2 opacity-80">
          {open ? "কম দেখুন" : "পুরোটা দেখুন"}
        </button>
      )}
    </div>
  );
}

const FILE_ICONS = { pdf: "ti-file-type-pdf", doc: "ti-file-type-doc", docx: "ti-file-type-doc", xls: "ti-file-spreadsheet", xlsx: "ti-file-spreadsheet", csv: "ti-file-spreadsheet", ppt: "ti-file-type-ppt", pptx: "ti-file-type-ppt", txt: "ti-file-text", zip: "ti-file-zip" };

function fileExt(a) {
  const name = a.name || a.url || "";
  const m = /\.([a-z0-9]{1,5})(?:$|\?)/i.exec(name);
  return m ? m[1].toLowerCase() : "";
}

function LinkCard({ a, mine }) {
  const img = a.image ? profileImageSrc(a.image) : "";
  let site = a.site;
  try { site = site || new URL(a.url).hostname; } catch { site = site || ""; }
  return (
    <a href={a.url} target="_blank" rel="noreferrer noopener" data-testid="link-card"
      className={`block w-[16rem] max-w-full overflow-hidden rounded-xl border ${mine ? "border-white/25 bg-white/10 text-white" : "border-[#E4E7EC] bg-[#F9FAFB] text-[#101828]"} hover:opacity-90`}>
      {/* the whole picture, as Messenger shows it (a poster was cut to a strip by h-32 + object-cover) */}
      {img && <img src={img} alt="" loading="lazy" className={`block h-auto max-h-[28rem] w-full object-contain ${mine ? "bg-white/5" : "bg-white"}`} />}
      <span className="block px-3 py-2">
        <span className="mt-0.5 line-clamp-3 block text-[13px] font-semibold leading-snug">{a.title || (a.post ? "শেয়ার করা পোস্ট" : a.url)}</span>
        {a.description && <span className={`mt-0.5 line-clamp-2 block text-[12px] leading-snug ${mine ? "text-white/80" : "text-[#475467]"}`}>{a.description}</span>}
        <span className={`mt-1 flex items-center justify-between gap-2 text-[11px] ${mine ? "text-white/70" : "text-[#667085]"}`}>
          <span className="truncate">
            <i className={`ti ${a.post ? "ti-brand-facebook" : "ti-link"} mr-1`} aria-hidden="true" />{site.replace(/^www\./, "")}
          </span>
          <span className="shrink-0 font-semibold">খুলুন <i className="ti ti-external-link" aria-hidden="true" /></span>
        </span>
      </span>
    </a>
  );
}

/** Pictures, stickers, videos, voice, files and link cards of one message. */
export default function SocialAttachments({ items, mine, onView }) {
  if (!items?.length) return null;
  return (
    <div className="flex flex-col gap-1.5 [&:not(:last-child)]:mb-1">
      {items.map((a, i) => {
        const src = a.url ? profileImageSrc(a.url) : "";
        if (a.type === "link") return <LinkCard key={i} a={a} mine={mine} />;
        if (a.type === "sticker") {
          return a.like && !src
            ? <span key={i} className="text-4xl" role="img" aria-label="লাইক">👍</span>
            : <img key={i} src={src} alt={a.like ? "লাইক" : "স্টিকার"} loading="lazy" className="max-h-28 max-w-[7rem] object-contain" />;
        }
        if (a.type === "image") {
          return (
            <div key={i} className="max-w-[16rem]">
              <button type="button" onClick={() => onView(src)} className="block overflow-hidden rounded-lg" title="বড় করে দেখুন">
                <img src={src} alt={a.name || "ছবি"} loading="lazy" className="block h-auto max-h-[28rem] max-w-[16rem] object-contain" />
              </button>
              <AiNote icon="ti-eye" label="AI ছবিতে দেখেছে" text={a.description} mine={mine} />
            </div>
          );
        }
        if (a.type === "video") {
          return (
            <div key={i} className="max-w-[18rem]">
              <video src={src} controls preload="metadata" className="max-h-72 w-full rounded-lg bg-black" />
              <AiNote icon="ti-eye" label="AI ভিডিওতে দেখেছে" text={a.description} mine={mine} />
              <AiNote icon="ti-microphone" label="ভিডিওতে বলা কথা" text={a.transcript} mine={mine} />
            </div>
          );
        }
        if (a.type === "audio") {
          // a guest's voice message: the words the AI heard (social_voice) under the player
          return (
            <div key={i} className="max-w-[16rem]">
              <audio src={src} controls preload="metadata" className="max-w-full" />
              {a.transcript && (
                <p className={`mt-1 whitespace-pre-wrap rounded-lg px-2.5 py-1.5 text-[12.5px] leading-snug ${mine ? "bg-white/15 text-white" : "bg-[#F2F4F7] text-[#344054]"}`}>
                  <i className="ti ti-microphone mr-1 text-[13px] opacity-70" aria-hidden="true" />
                  <span className="sr-only">ভয়েসে বলা কথা: </span>{a.transcript}
                </p>
              )}
            </div>
          );
        }
        const ext = fileExt(a);
        return (
          <div key={i} className="max-w-[16rem]">
            <a href={src} target="_blank" rel="noreferrer" download={a.name || true}
              className={`inline-flex max-w-full items-center gap-2 rounded-lg px-2.5 py-2 text-xs font-semibold ${mine ? "bg-white/15 text-white" : "bg-[#F2F4F7] text-[#344054]"}`}>
              <i className={`ti ${FILE_ICONS[ext] || "ti-file"} text-2xl`} aria-hidden="true" />
              <span className="min-w-0">
                <span className="block truncate">{a.name || "ফাইল"}</span>
                <span className="block text-[10px] font-normal uppercase opacity-70">{ext || "file"} · ডাউনলোড</span>
              </span>
            </a>
            <AiNote icon="ti-file-text" label="AI ফাইলে পড়েছে" text={a.text} mine={mine} />
          </div>
        );
      })}
    </div>
  );
}
