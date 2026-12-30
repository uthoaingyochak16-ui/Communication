import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useNavigate } from "react-router-dom";
import { listNotifications, markNotificationRead } from "../api/guest.js";
import { useRealtimeRefresh } from "../realtime/RealtimeContext.jsx";
import { refreshShared } from "../utils/sharedCount.js";
import { formatDateTime, parseDhakaDate } from "../utils/format.js";
import { NotificationList } from "./NotificationBell.jsx";
import { kindOf, notificationContext, notificationFocus, notificationTarget, sectionOf } from "../utils/notificationKinds.js";

/**
 * A new notification pops up in front of whatever page is open (background
 * blurred): who sent it, where it comes from, when, and the message.
 *  - one waiting: a click on the card / "দেখুন" → marked read and opens the place it points to
 *  - several waiting: the click opens the notification list instead (user, 30 Dec 2026)
 *  - "বন্ধ"   → just closes this one; it stays unread in the bell
 */
/** Same path, and every query value of the link is on the page too. */
function samePlace(target, current) {
  if (!target) return false;
  const t = new URL(target, window.location.origin);
  const c = new URL(current, window.location.origin);
  if (t.pathname.replace(/\/$/, "") !== c.pathname.replace(/\/$/, "")) return false;
  return [...t.searchParams.entries()].every(([k, v]) => c.searchParams.get(k) === v);
}

export default function NotificationPopup({ currentUser }) {
  const navigate = useNavigate();
  const [queue, setQueue] = useState([]);
  const [listOpen, setListOpen] = useState(false);
  // newest time already known — older ones never pop up. By time, not id: a
  // chat's unread notification is refreshed (same id, new time) per message.
  const lastStamp = useRef(null);

  const check = useCallback(() => {
    listNotifications().then((res) => {
      const rows = Array.isArray(res.data) ? res.data : [];
      const stamp = (n) => parseDhakaDate(n.created_at)?.getTime() || 0;
      const newest = rows.reduce((max, n) => Math.max(max, stamp(n)), 0);
      if (lastStamp.current === null) { lastStamp.current = newest; return; } // first load: the baseline
      const fresh = rows.filter((n) => !n.is_read && stamp(n) > lastStamp.current).sort((a, b) => stamp(a) - stamp(b));
      lastStamp.current = Math.max(lastStamp.current, newest);
      const here = `${window.location.pathname}${window.location.search}`;
      const show = [];
      fresh.forEach((n) => {
        // already looking at that very place (e.g. the open chat): just mark it read
        if (samePlace(n.target_url, here)) {
          markNotificationRead(n.id).then(() => refreshShared("notif-unread", { force: true })).catch(() => {});
        } else show.push(n);
      });
      if (show.length) setQueue((q) => [...q.filter((x) => !show.some((n) => n.id === x.id)), ...show]);
    }).catch(() => {});
  }, []);

  useEffect(() => { check(); }, [check]);
  useRealtimeRefresh(["notifications"], check);

  const current = queue[0];
  const next = () => setQueue((q) => q.slice(1));
  // the list showed everything that was waiting, also what came while it was open
  const closeList = () => { setListOpen(false); setQueue([]); };

  useEffect(() => {
    if (!current) return undefined;
    const onKey = (e) => { if (e.key === "Escape") (listOpen ? closeList : next)(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [current, listOpen]);

  if (!current) return null;
  if (listOpen) {
    return createPortal(
      <div className="fixed inset-0 z-[300] flex items-center justify-center bg-slate-950/45 p-4 backdrop-blur-md" role="presentation"
        onClick={(e) => { if (e.target === e.currentTarget) closeList(); }}>
        <div role="dialog" aria-modal="true" aria-label="নোটিফিকেশনের তালিকা"
          className="qf-pop-card flex max-h-[80vh] w-full max-w-md flex-col overflow-hidden rounded-2xl bg-white shadow-2xl">
          <NotificationList onClose={closeList} />
          <button type="button" onClick={closeList}
            className="border-t border-[#EAECF0] px-4 py-3 text-sm font-bold text-[#344054] hover:bg-[#F9FAFB]">
            বন্ধ করুন
          </button>
        </div>
      </div>,
      document.body,
    );
  }
  const kind = kindOf(current.type);
  const section = sectionOf(current.target_url);
  const sender = current.actor_id && current.actor_id === currentUser?.id ? "আপনি"
    : current.actor_name || "সিস্টেম (স্বয়ংক্রিয়)";

  async function open() {
    if (queue.length > 1) { setListOpen(true); return; }
    next();
    try { await markNotificationRead(current.id); } catch { /* still go there */ }
    refreshShared("notif-unread", { force: true });
    navigate(notificationTarget(current));
  }

  return createPortal(
    <div className="fixed inset-0 z-[300] flex items-center justify-center bg-slate-950/45 p-4 backdrop-blur-md" role="presentation">
      <div role="alertdialog" aria-modal="true" aria-label="নতুন নোটিফিকেশন"
        className="qf-pop-card w-full max-w-md overflow-hidden rounded-2xl bg-white shadow-2xl">
        <div className="flex items-center justify-between gap-2 border-b border-[#EAECF0] bg-[#F5F8FF] px-5 py-3">
          <div className="flex items-center gap-2 text-sm font-black text-[#101828]">
            <span className="relative flex h-2.5 w-2.5"><span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-[#2563EB] opacity-60" /><span className="relative inline-flex h-2.5 w-2.5 rounded-full bg-[#2563EB]" /></span>
            নতুন নোটিফিকেশন
            {queue.length > 1 && <span className="rounded-full bg-[#2554C7] px-1.5 text-[10px] font-bold text-white">আরও {queue.length - 1}টি</span>}
          </div>
          <button type="button" onClick={next} aria-label="বন্ধ" className="rounded-full p-1 text-[#98A2B3] hover:bg-white hover:text-[#344054]">
            <i className="ti ti-x text-lg" aria-hidden="true" />
          </button>
        </div>

        {/* a click anywhere on the card; the keyboard has the button below */}
        <div className="cursor-pointer px-5 py-4" onClick={open}>
          <div className="flex items-start gap-3">
            <span className={`flex h-11 w-11 flex-shrink-0 items-center justify-center rounded-full ${kind.tone}`}>
              <i className={`ti ${kind.icon} text-xl`} aria-hidden="true" />
            </span>
            <div className="min-w-0 flex-1">
              <div className={`mb-1.5 inline-flex rounded-full px-2 py-0.5 text-[10px] font-extrabold ${kind.tone}`}>{kind.source}</div>
              <div className="rounded-lg border border-blue-100 bg-[#F5F8FF] px-2.5 py-2">
                {notificationContext(current.type, current.message) && <div className="mb-0.5 truncate text-[11px] font-bold text-[#667085]">{notificationContext(current.type, current.message)}</div>}
                <p className="line-clamp-3 whitespace-pre-line break-words text-[13px] font-bold leading-snug text-[#101828]">{notificationFocus(current.type, current.message)}</p>
              </div>
            </div>
          </div>

          <dl className="mt-4 grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-2 rounded-xl bg-[#F9FAFB] px-4 py-3 text-[12.5px]">
            <dt className="font-semibold text-[#667085]">কে দিয়েছেন</dt>
            <dd className="flex min-w-0 items-center gap-1.5 font-bold text-[#101828]">
              {current.actor_image_url
                ? <img src={current.actor_image_url} alt="" className="h-5 w-5 rounded-full object-cover" />
                : <i className="ti ti-user-circle text-base text-[#98A2B3]" aria-hidden="true" />}
              <span className="truncate">{sender}</span>
            </dd>
            <dt className="font-semibold text-[#667085]">কোথা থেকে</dt>
            <dd className="font-bold text-[#101828]">{kind.source}{section && section !== kind.source ? ` · ${section}` : ""}</dd>
            <dt className="font-semibold text-[#667085]">সময়</dt>
            <dd className="font-bold text-[#101828]">{formatDateTime(current.created_at)}</dd>
          </dl>
        </div>

        <div className="flex gap-2 border-t border-[#EAECF0] px-5 py-3">
          <button type="button" onClick={next}
            className="flex-1 rounded-xl border border-[#D0D5DD] bg-white px-4 py-2.5 text-sm font-bold text-[#344054] hover:bg-[#F9FAFB]">
            বন্ধ করুন
          </button>
          <button type="button" onClick={open}
            className="flex-[1.4] rounded-xl bg-[#2554C7] px-4 py-2.5 text-sm font-bold text-white hover:bg-[#17368F]">
            {queue.length > 1 ? `তালিকায় দেখুন (${queue.length}টি) →` : "দেখুন →"}
          </button>
        </div>
        <p className="pb-3 text-center text-[10.5px] text-[#98A2B3]">বন্ধ করলে এটি নোটিফিকেশনে "নতুন" হিসেবেই থাকবে</p>
      </div>
    </div>,
    document.body,
  );
}
