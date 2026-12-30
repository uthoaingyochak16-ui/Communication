import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";

/**
 * WhatsApp-style message tools shared by the internal Chat and the Social Inbox:
 *  - MessageMenu   the ⋮ button with Reply · Copy · Forward · Share · Pin · Edit · Delete …
 *  - QuotedMessage the answered message shown inside a reply bubble
 *  - ReplyBar      "replying to …" above the composer
 *  - PinnedBar     the pinned messages at the top of a chat
 *  - ForwardModal  pick where a message goes (search, several at once)
 *  - shareText     the phone's / browser's share sheet, or a copy when there is none
 */

export async function shareText({ title = "", text = "" }) {
  const value = String(text || "").trim();
  if (!value) return "empty";
  if (navigator.share) {
    try {
      await navigator.share({ title: title || undefined, text: value });
      return "shared";
    } catch (err) {
      if (err?.name === "AbortError") return "cancelled";
    }
  }
  try {
    await navigator.clipboard.writeText(value);
    return "copied";
  } catch {
    return "failed";
  }
}

/** The ⋮ button and its menu. `items`: [{ key, icon, label, onClick, danger, hidden, disabled }] */
export function MessageMenu({ items, align = "left", label = "আরও অপশন", className = "", buttonClassName = "", onOpenChange, size = "md" }) {
  const [open, setOpen] = useState(false);
  const [up, setUp] = useState(false);
  const ref = useRef(null);
  const shown = items.filter((item) => item && !item.hidden);

  useEffect(() => {
    if (!open) return undefined;
    const outside = (e) => { if (ref.current && !ref.current.contains(e.target)) close(); };
    const onKey = (e) => { if (e.key === "Escape") close(); };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("pointerdown", outside); document.removeEventListener("keydown", onKey); };
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  function close() {
    setOpen(false);
    onOpenChange?.(false);
  }

  if (!shown.length) return null;
  const icon = size === "sm" ? "text-[15px]" : "text-[17px]";
  return (
    <div ref={ref} className={`relative inline-flex ${className}`}>
      <button type="button" aria-label={label} title={label} aria-haspopup="menu" aria-expanded={open}
        onClick={(e) => {
          e.stopPropagation();
          setUp(window.innerHeight - e.currentTarget.getBoundingClientRect().bottom < 40 + shown.length * 38);
          setOpen((v) => !v);
          onOpenChange?.(!open);
        }}
        className={buttonClassName || `flex ${size === "sm" ? "h-6 w-6" : "h-7 w-7"} items-center justify-center rounded-full text-[#475467] hover:bg-[#E4E7EC] hover:text-[#101828]`}>
        <i className={`ti ti-dots-vertical ${icon}`} aria-hidden="true" />
      </button>
      {open && (
        <div role="menu"
          className={`absolute ${up ? "bottom-8" : "top-8"} ${align === "right" ? "right-0" : "left-0"} z-40 w-48 overflow-hidden rounded-xl border border-[#E4E7EC] bg-white py-1 shadow-xl`}>
          {shown.map((item) => (
            <button key={item.key} type="button" role="menuitem" disabled={item.disabled}
              onClick={(e) => { e.stopPropagation(); close(); item.onClick?.(); }}
              className={`flex w-full items-center gap-2.5 px-3 py-2 text-left text-[13px] font-semibold disabled:opacity-50 ${
                item.danger ? "text-[#B42318] hover:bg-[#FEF3F2]" : "text-[#344054] hover:bg-[#F2F4F7]"}`}>
              <i className={`ti ${item.icon} text-[16px] ${item.danger ? "" : "text-[#475467]"}`} aria-hidden="true" />
              <span className="min-w-0 flex-1 truncate">{item.label}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

/** The answered message, inside the reply's bubble; a click scrolls to it. */
export function QuotedMessage({ quote, mine, onOpen }) {
  if (!quote) return null;
  return (
    <button type="button" onClick={() => onOpen?.(quote.id)} title="মূল বার্তায় যান"
      className={`mb-1.5 block w-full min-w-[9rem] rounded-lg border-l-4 px-2.5 py-1.5 text-left text-[12px] leading-snug ${
        mine ? "border-white/70 bg-white/15 text-white/90 hover:bg-white/25" : "border-[#2554C7] bg-[#F2F4F7] text-[#475467] hover:bg-[#EAECF0]"}`}>
      <span className={`flex items-center gap-1 truncate text-[11px] font-bold ${mine ? "text-white" : "text-[#2554C7]"}`}>
        <i className="ti ti-arrow-back-up text-[13px]" aria-hidden="true" />
        {quote.sender_label || quote.sender_name || "বার্তা"}-এর মেসেজের উত্তর
      </span>
      <span className="line-clamp-2 [overflow-wrap:anywhere]">
        {quote.deleted ? "বার্তা মুছে ফেলা হয়েছে" : quote.body || (quote.has_files ? "📎 ফাইল" : "…")}
      </span>
    </button>
  );
}

export function ForwardedLabel({ mine }) {
  return (
    <div className={`mb-0.5 flex items-center gap-1 text-[11px] italic ${mine ? "text-white/80" : "text-[#667085]"}`}>
      <i className="ti ti-arrow-forward-up text-[13px]" aria-hidden="true" />ফরোয়ার্ড করা
    </div>
  );
}

/** "Replying to …" above the message box. */
export function ReplyBar({ quote, onCancel }) {
  if (!quote) return null;
  return (
    <div className="mb-2 flex items-start gap-2 rounded-lg border-l-4 border-[#2554C7] bg-[#F5F8FF] px-3 py-1.5">
      <i className="ti ti-arrow-back-up mt-0.5 text-[15px] text-[#2554C7]" aria-hidden="true" />
      <div className="min-w-0 flex-1 text-xs">
        <div className="font-bold text-[#2554C7]">{quote.sender_label || quote.sender_name || "বার্তা"}-কে উত্তর</div>
        <div className="truncate text-[#475467]">{quote.body || (quote.has_files ? "📎 ফাইল" : "…")}</div>
      </div>
      <button type="button" onClick={onCancel} aria-label="উত্তর বাতিল" className="rounded p-0.5 text-[#667085] hover:bg-white hover:text-[#B42318]">
        <i className="ti ti-x text-[15px]" aria-hidden="true" />
      </button>
    </div>
  );
}

/** The pinned messages at the top of a chat: the newest is shown, the arrows step through the rest. */
export function PinnedBar({ items, onOpen, onUnpin, canUnpin = true }) {
  const [index, setIndex] = useState(0);
  useEffect(() => { if (index >= items.length) setIndex(0); }, [items.length, index]);
  if (!items.length) return null;
  const current = items[Math.min(index, items.length - 1)];
  return (
    <div className="flex items-center gap-2 border-b border-[#E4E7EC] bg-[#FFFCF5] px-3 py-1.5">
      <i className="ti ti-pin-filled text-[15px] text-[#B54708]" aria-hidden="true" />
      <button type="button" onClick={() => onOpen?.(current.id)} className="min-w-0 flex-1 text-left" title="পিন করা বার্তায় যান">
        <span className="block text-[10px] font-bold text-[#B54708]">
          পিন করা বার্তা{items.length > 1 ? ` (${Math.min(index, items.length - 1) + 1}/${items.length})` : ""}
        </span>
        <span className="block truncate text-xs text-[#344054]">{current.body || (current.attachments?.length ? "📎 ফাইল" : "…")}</span>
      </button>
      {items.length > 1 && (
        <button type="button" onClick={() => setIndex((i) => (i + 1) % items.length)} aria-label="পরের পিন"
          className="rounded p-1 text-[#B54708] hover:bg-[#FEF0C7]"><i className="ti ti-chevron-down text-[15px]" aria-hidden="true" /></button>
      )}
      {canUnpin && onUnpin && (
        <button type="button" onClick={() => onUnpin(current)} aria-label="পিন সরান" title="পিন সরান"
          className="rounded p-1 text-[#98A2B3] hover:bg-[#FEF0C7] hover:text-[#B42318]"><i className="ti ti-pinned-off text-[15px]" aria-hidden="true" /></button>
      )}
    </div>
  );
}

/**
 * Pick where a message goes. `sections`: [{ key, label, items: [{ id, label, sub, image, disabled, hint }] }].
 * onSend(selected: { [sectionKey]: id[] }) → Promise
 */
export function ForwardModal({ title = "ফরোয়ার্ড", preview, sections, onSend, onClose, note: withNote = false, max = 20 }) {
  const [q, setQ] = useState("");
  const [picked, setPicked] = useState({});
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const count = Object.values(picked).reduce((n, ids) => n + ids.length, 0);
  const term = q.trim().toLowerCase();
  const filtered = useMemo(() => sections.map((s) => ({
    ...s, items: s.items.filter((it) => !term || `${it.label} ${it.sub || ""}`.toLowerCase().includes(term)),
  })), [sections, term]);

  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape" && !busy) onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [busy, onClose]);

  function toggle(section, id) {
    setPicked((cur) => {
      const list = cur[section] || [];
      if (list.includes(id)) return { ...cur, [section]: list.filter((x) => x !== id) };
      if (count >= max) return cur;
      return { ...cur, [section]: [...list, id] };
    });
  }

  async function send() {
    if (!count || busy) return;
    setBusy(true);
    setError("");
    try {
      await onSend(picked, note.trim());
      onClose();
    } catch (err) {
      setError(err?.response?.data?.detail || err?.message || "পাঠানো যায়নি");
      setBusy(false);
    }
  }

  return createPortal(
    <div className="fixed inset-0 z-[1100] flex items-end justify-center bg-black/40 p-0 backdrop-blur-sm sm:items-center sm:p-4" onClick={() => !busy && onClose()}>
      <div role="dialog" aria-modal="true" aria-label={title} onClick={(e) => e.stopPropagation()}
        className="flex max-h-[88vh] w-full max-w-md flex-col overflow-hidden rounded-t-2xl bg-white shadow-xl sm:rounded-2xl">
        <div className="flex items-center justify-between border-b border-[#EAECF0] px-4 py-3">
          <h3 className="flex items-center gap-2 text-sm font-black text-[#101828]"><i className="ti ti-arrow-forward-up" aria-hidden="true" />{title}</h3>
          <button type="button" onClick={onClose} disabled={busy} aria-label="বন্ধ" className="rounded-full p-1 text-[#98A2B3] hover:bg-[#F2F4F7]"><i className="ti ti-x text-lg" aria-hidden="true" /></button>
        </div>
        {preview && <div className="mx-4 mt-3 line-clamp-3 rounded-lg bg-[#F2F4F7] px-3 py-2 text-xs text-[#475467] [overflow-wrap:anywhere]">{preview}</div>}
        <div className="px-4 pt-3">
          <input autoFocus type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="নাম দিয়ে খুঁজুন…"
            className="h-9 w-full rounded-lg border border-[#D0D5DD] px-3 text-sm outline-none focus:border-[#2554C7]" />
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto px-2 py-2">
          {filtered.map((section) => (
            <div key={section.key} className="mb-2">
              {section.items.length > 0 && <div className="px-2 py-1 text-[10px] font-bold uppercase tracking-wide text-[#98A2B3]">{section.label}</div>}
              {section.items.map((it) => {
                const on = (picked[section.key] || []).includes(it.id);
                return (
                  <button key={`${section.key}-${it.id}`} type="button" disabled={it.disabled} onClick={() => toggle(section.key, it.id)}
                    title={it.hint || undefined}
                    className={`flex w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-left transition disabled:opacity-45 ${on ? "bg-[#EEF4FF]" : "hover:bg-[#F9FAFB]"}`}>
                    <span className={`flex h-5 w-5 flex-shrink-0 items-center justify-center rounded-full border ${on ? "border-[#2554C7] bg-[#2554C7] text-white" : "border-[#D0D5DD]"}`}>
                      {on && <i className="ti ti-check text-[12px]" aria-hidden="true" />}
                    </span>
                    {it.image
                      ? <img src={it.image} alt="" className="h-8 w-8 flex-shrink-0 rounded-full object-cover" />
                      : <span className="flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-full bg-[#EAF0FF] text-xs font-black text-[#2554C7]">{(it.label || "?").charAt(0).toUpperCase()}</span>}
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-semibold text-[#101828]">{it.label}</span>
                      {(it.sub || it.hint) && <span className="block truncate text-[11px] text-[#667085]">{it.disabled && it.hint ? it.hint : it.sub}</span>}
                    </span>
                  </button>
                );
              })}
            </div>
          ))}
          {filtered.every((s) => !s.items.length) && <p className="px-3 py-8 text-center text-sm text-[#667085]">কাউকে পাওয়া যায়নি।</p>}
        </div>
        <div className="border-t border-[#EAECF0] px-4 py-3">
          {withNote && (
            <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} placeholder="সাথে কিছু লিখুন (ঐচ্ছিক)"
              className="mb-2 h-9 w-full rounded-lg border border-[#D0D5DD] px-3 text-sm outline-none focus:border-[#2554C7]" />
          )}
          {error && <p className="mb-2 text-xs font-semibold text-[#B42318]">{error}</p>}
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs text-[#667085]">{count ? `${count}টি বাছাই করা` : "এক বা একাধিক বাছুন"}</span>
            <button type="button" onClick={send} disabled={!count || busy}
              className="inline-flex items-center gap-1.5 rounded-lg bg-[#2554C7] px-4 py-2 text-sm font-bold text-white hover:bg-[#17368F] disabled:opacity-50">
              <i className={`ti ${busy ? "ti-loader-2 animate-spin" : "ti-send"}`} aria-hidden="true" />{busy ? "পাঠানো হচ্ছে…" : "পাঠান"}
            </button>
          </div>
        </div>
      </div>
    </div>,
    document.body,
  );
}
