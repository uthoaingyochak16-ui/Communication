import { memo, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { deleteChatMessage, downloadChatFile, editChatMessage, pinChatMessage, reactChatMessage } from "../../api/guest.js";
import { messageStatus } from "../../utils/chatStatus.js";
import useAutoGrow from "../../hooks/useAutoGrow.js";
import { MessageMenu, shareText } from "./MessageMenu.jsx";

export const REACTIONS = ["👍", "❤️", "😂", "😮", "😢", "🙏"];

/** WhatsApp-style status: ◷ sending · ✓ on the server · ✓✓ delivered · blue ✓✓ seen. */
export function DeliveryTicks({ message, scope }) {
  const status = messageStatus(message, scope);
  const delivered = status.symbol === "✓✓";
  if (message.sending) {
    return (
      <span title={status.label} aria-label={status.label} className="inline-flex text-[#98A2B3]">
        <svg viewBox="0 0 16 16" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
          <circle cx="8" cy="8" r="6.2" /><path d="M8 4.6V8l2.2 1.4" strokeLinecap="round" />
        </svg>
      </span>
    );
  }
  return (
    <span title={status.label} aria-label={status.label} className={`inline-flex ${status.seen ? "text-[#1D9BF0]" : "text-[#98A2B3]"}`}>
      <svg viewBox="0 0 20 12" className="h-3 w-[18px]" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        {delivered ? (
          <><path d="M1.5 6.5 5 10 12 2" /><path d="M8 9.2 8.8 10 15.8 2" /></>
        ) : (
          <path d="M4.5 6.5 8 10 15 2" />
        )}
      </svg>
    </span>
  );
}

/** Every file of a message: the list, or the single attachment of an older one. */
export function messageAttachments(m) {
  if (!m || m.deleted_at) return [];
  if (m.attachments?.length) return m.attachments;
  if (!m.attachment_url) return [];
  return [{ url: m.attachment_url, name: m.attachment_name, size: m.attachment_size, mime: m.attachment_mime,
    kind: m.kind === "image" ? "image" : "file", thumb_url: m.thumb_url, local_preview: m.local_preview }];
}

/** Download one attachment (by its place in the message) as the original file. */
export async function downloadAttachment(scope, message, index = 0) {
  const item = messageAttachments(message)[index];
  const response = await downloadChatFile(scope, message.id, index);
  const url = URL.createObjectURL(response.data);
  const link = document.createElement("a");
  link.href = url;
  link.download = (item?.name || message.attachment_name || "attachment").split(/[\\/]/).pop();
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}

function reactionSummary(message, userId) {
  return Object.entries(message.reactions || {}).reduce((all, [uid, emoji]) => {
    all[emoji] = { count: (all[emoji]?.count || 0) + 1, mine: all[emoji]?.mine || uid === userId };
    return all;
  }, {});
}

/** The reactions under a bubble (tap your own to take it back). */
export function ReactionChips({ message, scope, userId, onChange, onError, mine }) {
  const summary = Object.entries(reactionSummary(message, userId));
  if (!summary.length || message.deleted_at) return null;
  async function toggle(emoji, isMine) {
    try { onChange((await reactChatMessage(scope, message.id, isMine ? null : emoji)).data); }
    catch (err) { onError(err.response?.data?.detail || "Reaction দেওয়া যায়নি।"); }
  }
  return (
    <div className={`-mt-2 flex flex-wrap gap-1 ${mine ? "justify-end pr-2" : "justify-start pl-2"}`}>
      {summary.map(([emoji, value]) => (
        <button key={emoji} type="button" onClick={() => toggle(emoji, value.mine)}
          title={value.mine ? "আপনার reaction — চাপ দিলে সরবে" : "Reaction দিন"}
          className={`relative z-[1] flex min-h-9 min-w-9 items-center justify-center rounded-full border px-2 text-[14px] leading-5 shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF] ${value.mine ? "border-[#B2CCFF] bg-[#EEF4FF]" : "border-[#E4E7EC] bg-white"}`}>
          {emoji}{value.count > 1 && <span className="ml-0.5 text-[10px] font-bold text-[#475467]">{value.count}</span>}
        </button>
      ))}
    </div>
  );
}

/**
 * Tools for one message, WhatsApp style: the reaction bar shows on hover
 * (long-press on a phone), and one ⋮ menu holds
 * Reply · Copy · Forward · Share · Pin · Download · Edit · Delete.
 */
export const MessageActions = memo(function MessageActions({ message, scope, mine, userId, open, onOpenChange, onChange, onError, onReply, onForward }) {
  const [menu, setMenu] = useState(false);
  const [editing, setEditing] = useState(false);
  const [body, setBody] = useState(message.body || "");
  const bodyRef = useAutoGrow(body, 160);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const ref = useRef(null);

  useEffect(() => {
    if (!menu && !open) return undefined;
    const outside = (e) => { if (ref.current && !ref.current.contains(e.target)) { setMenu(false); onOpenChange?.(false); } };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [menu, open, onOpenChange]);

  if (message.sending || message.deleted_at) return null;

  async function run(action, close = true) {
    setBusy(true);
    try {
      const response = await action();
      if (response?.data) onChange(response.data);
      if (close) { setMenu(false); onOpenChange?.(false); setEditing(false); }
    } catch (error) {
      onError(error.response?.data?.detail || "কাজটি করা যায়নি। আবার চেষ্টা করুন।");
    } finally {
      setBusy(false);
    }
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(message.body || "");
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch { onError("কপি করা যায়নি।"); }
    onOpenChange?.(false);
  }

  async function share() {
    const files = messageAttachments(message).map((a) => a.name).filter(Boolean);
    const result = await shareText({ title: "বার্তা", text: [message.body, files.length ? `📎 ${files.join(", ")}` : ""].filter(Boolean).join("\n") });
    if (result === "copied") { setCopied(true); setTimeout(() => setCopied(false), 1500); }
    else if (result === "failed") onError("শেয়ার করা যায়নি।");
    onOpenChange?.(false);
  }

  const count = messageAttachments(message).length;
  const items = [
    { key: "reply", icon: "ti-arrow-back-up", label: "উত্তর দিন", onClick: () => onReply?.(message), hidden: !onReply },
    { key: "copy", icon: "ti-copy", label: "কপি", onClick: copy, hidden: !message.body },
    { key: "forward", icon: "ti-arrow-forward-up", label: "ফরোয়ার্ড", onClick: () => onForward?.(message), hidden: !onForward },
    { key: "share", icon: "ti-share", label: "শেয়ার", onClick: share, hidden: !message.body && !count },
    { key: "pin", icon: message.pinned_at ? "ti-pinned-off" : "ti-pin", label: message.pinned_at ? "পিন সরান" : "পিন করুন",
      onClick: () => run(() => pinChatMessage(scope, message.id, !message.pinned_at)) },
    { key: "download", icon: "ti-download", label: count > 1 ? `সব ডাউনলোড (${count})` : "ডাউনলোড", hidden: !count,
      onClick: () => run(async () => { for (let index = 0; index < count; index += 1) await downloadAttachment(scope, message, index); }) },
    { key: "edit", icon: "ti-pencil", label: "এডিট", hidden: !mine, onClick: () => { setBody(message.body || ""); setEditing(true); } },
    { key: "delete", icon: "ti-trash", label: "মুছে ফেলুন", danger: true, hidden: !mine,
      onClick: () => { if (window.confirm("এই বার্তাটি সবার জন্য মুছে ফেলবেন?")) run(() => deleteChatMessage(scope, message.id)); } },
  ];
  const visible = open || menu;

  return (
    <div ref={ref}
      className={`absolute -top-11 z-20 flex max-w-[calc(100vw-1.5rem)] items-center gap-1 rounded-full ${mine ? "right-0" : "left-0"} border border-[#E4E7EC] bg-white px-1.5 py-1 shadow-lg transition ${
        visible ? "opacity-100" : "pointer-events-none opacity-0 group-hover/msg:pointer-events-auto group-hover/msg:opacity-100"}`}>
      {REACTIONS.map((emoji) => (
        <button key={emoji} type="button" disabled={busy} aria-label={`রিঅ্যাকশন ${emoji}`} title={`রিঅ্যাকশন ${emoji}`}
          onClick={() => run(() => reactChatMessage(scope, message.id, message.reactions?.[userId] === emoji ? null : emoji))}
          className={`flex h-9 w-9 flex-shrink-0 touch-manipulation items-center justify-center rounded-full text-[20px] transition-colors hover:bg-[#F2F4F7] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF] ${message.reactions?.[userId] === emoji ? "bg-[#EEF4FF]" : ""}`}>
          {emoji}
        </button>
      ))}
      <span className="mx-0.5 h-5 w-px bg-[#E4E7EC]" />
      {copied
        ? <span className="flex h-9 w-9 items-center justify-center text-[#067647]" title="কপি হয়েছে"><i className="ti ti-check text-[17px]" aria-hidden="true" /></span>
        : <MessageMenu items={items} align={mine ? "right" : "left"} onOpenChange={setMenu}
          buttonClassName="flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-full text-[#475467] hover:bg-[#E4E7EC] hover:text-[#101828]" />}

      {editing && createPortal(
        <div className="fixed inset-0 z-[1100] flex items-center justify-center bg-black/40 p-4 backdrop-blur-sm" onClick={() => !busy && setEditing(false)}>
          <form role="dialog" aria-modal="true" aria-label="বার্তা সম্পাদনা" onClick={(e) => e.stopPropagation()}
            onSubmit={(e) => { e.preventDefault(); run(() => editChatMessage(scope, message.id, body)); }}
            className="w-full max-w-lg rounded-2xl bg-white p-5 text-[#101828] shadow-xl">
            <h3 className="mb-3 flex items-center gap-2 font-bold"><i className="ti ti-pencil" aria-hidden="true" />বার্তা এডিট</h3>
            <textarea ref={bodyRef} autoFocus rows={1} maxLength={4000} value={body} onChange={(e) => setBody(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); e.currentTarget.form.requestSubmit(); } }}
              className="max-h-40 min-h-10 w-full resize-none rounded-xl border border-[#D0D5DD] p-3 text-[15px] outline-none focus:border-[#2554C7]" />
            <div className="mt-3 flex justify-end gap-2">
              <button type="button" disabled={busy} onClick={() => setEditing(false)} className="rounded-lg px-4 py-2 text-sm font-semibold text-[#475467] hover:bg-[#F2F4F7]">বাতিল</button>
              <button type="submit" disabled={busy || (!body.trim() && !message.attachment_url)} className="rounded-lg bg-[#2554C7] px-4 py-2 text-sm font-bold text-white disabled:opacity-50">
                {busy ? "সংরক্ষণ হচ্ছে…" : "সংরক্ষণ"}
              </button>
            </div>
          </form>
        </div>,
        document.body,
      )}
    </div>
  );
});
