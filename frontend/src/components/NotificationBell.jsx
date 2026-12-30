// frontend/src/components/NotificationBell.jsx — new file
import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { listNotifications, getUnreadCount, markAllNotificationsRead, markNotificationRead } from "../api/guest.js";
import { enablePush, pushPermission } from "../utils/push.js";
import { kindOf, notificationContext, notificationFocus, notificationTarget } from "../utils/notificationKinds.js";
import { useRealtimeRefresh } from "../realtime/RealtimeContext.jsx";
import { refreshShared, useSharedCount } from "../utils/sharedCount.js";
import { formatDateTime, parseDhakaDate } from "../utils/format.js";

const INITIAL_VISIBLE_COUNT = 8;


/** "এইমাত্র" / "৫ মিনিট আগে" / "৩ ঘণ্টা আগে" / "গতকাল" / date */
function timeAgo(value) {
  const d = parseDhakaDate(value);
  if (!d) return "";
  const sec = Math.round((Date.now() - d.getTime()) / 1000);
  if (sec < 60) return "এইমাত্র";
  if (sec < 3600) return `${Math.floor(sec / 60)} মিনিট আগে`;
  if (sec < 86400) return `${Math.floor(sec / 3600)} ঘণ্টা আগে`;
  if (sec < 172800) return "গতকাল";
  return formatDateTime(value);
}

/** The list itself: under the bell, and in place of the pop card when several arrived together (NotificationPopup). */
export function NotificationList({ onClose }) {
  const navigate = useNavigate();
  const count = useSharedCount("notif-unread", () => getUnreadCount().then((r) => r.data.count || 0), { intervalMs: 60000 });
  const [items, setItems] = useState([]);
  const [loaded, setLoaded] = useState(false);
  const [showAll, setShowAll] = useState(false);
  const [push, setPush] = useState(pushPermission());

  const load = useCallback(() => listNotifications().then((res) => setItems(res.data)).catch(() => {}).finally(() => setLoaded(true)), []);
  useEffect(() => { load(); }, [load]);
  useRealtimeRefresh(["notifications"], load);

  async function turnOnPush() {
    try { setPush(await enablePush()); } catch { setPush(pushPermission()); }
  }
  async function readAll() {
    setItems((current) => current.map((item) => ({ ...item, is_read: true })));
    try { await markAllNotificationsRead(); } catch { /* shown as read anyway */ }
    refreshShared("notif-unread", { force: true });
  }

  async function handleNotificationClick(notification) {
    if (!notification.is_read) {
      setItems((current) =>
        current.map((item) =>
          item.id === notification.id ? { ...item, is_read: true } : item
        )
      );
      try {
        await markNotificationRead(notification.id);
      } catch {
        // Navigation should still work if the read receipt cannot be saved.
      }
      refreshShared("notif-unread", { force: true });
    }

    onClose();
    navigate(notificationTarget(notification));
  }

  const visibleItems = showAll
    ? items
    : items.slice(0, INITIAL_VISIBLE_COUNT);
  const hiddenCount = Math.max(0, items.length - INITIAL_VISIBLE_COUNT);

  return (
    <>
      <div className="flex items-center justify-between gap-2 border-b border-[#E4E7EC] px-4 py-3">
        <div className="text-sm font-black text-[#101828]">নোটিফিকেশন {count > 0 && <span className="ml-1 rounded-full bg-[#D92D20] px-1.5 py-0.5 text-[10px] font-bold text-white">{count}</span>}</div>
        {items.length > 0 && (
          <button type="button" onClick={readAll} className="text-[11px] font-bold text-[#2554C7] hover:underline">সব পড়া হয়েছে</button>
        )}
      </div>
      {/* phone / computer notifications even when the app is closed */}
      {push === "default" && (
        <button type="button" onClick={turnOnPush}
          className="flex w-full items-center gap-2 border-b border-[#E4E7EC] bg-[#FFFAEB] px-4 py-2 text-left text-[11.5px] font-semibold text-[#B54708] hover:bg-[#FEF0C7]">
          <i className="ti ti-device-mobile-message text-base" aria-hidden="true" />
          অ্যাপ বন্ধ থাকলেও মোবাইলে নোটিফিকেশন পেতে চালু করুন
        </button>
      )}
      {push === "denied" && (
        <div className="border-b border-[#E4E7EC] bg-[#F9FAFB] px-4 py-2 text-[10.5px] text-[#667085]">
          ব্রাউজারে এই সাইটের নোটিফিকেশন বন্ধ করা আছে — ব্রাউজারের সাইট সেটিংস থেকে "Allow" দিলে মোবাইলেও আসবে।
        </div>
      )}
      <div className="min-h-0 flex-1 overflow-y-auto">
        {!loaded && <div className="px-4 py-6 text-center text-xs text-[#98A2B3]">লোড হচ্ছে…</div>}
        {loaded && items.length === 0 && <div className="px-4 py-6 text-center text-xs text-[#98A2B3]">কোনো নোটিফিকেশন নেই।</div>}
        {visibleItems.map((n) => (
          <button
            type="button"
            key={n.id}
            onClick={() => handleNotificationClick(n)}
            className={`block w-full border-b border-[#F2F4F7] px-3 py-2 text-left transition-colors last:border-none ${
              n.is_read ? "bg-white hover:bg-[#F9FAFB]" : "bg-[#F5F8FF] hover:bg-[#EAF1FF]"
            }`}
          >
            <div className="flex items-start gap-2.5">
              <span className={`flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-full ${kindOf(n.type).tone}`}>
                <i className={`ti ${kindOf(n.type).icon} text-[15px]`} aria-hidden="true" />
              </span>
              <span className="min-w-0 flex-1">
                <span className={`mr-1 inline-flex rounded-full px-1.5 py-px text-[9px] font-extrabold ${kindOf(n.type).tone}`}>
                  {kindOf(n.type).source}
                </span>
                {notificationContext(n.type, n.message) && <span className="text-[10.5px] font-semibold text-[#667085]">{notificationContext(n.type, n.message)}</span>}
                <span className={`block line-clamp-2 text-[12px] leading-snug ${n.is_read ? "font-medium text-[#475467]" : "font-bold text-[#101828]"}`}>
                  {notificationFocus(n.type, n.message)}
                </span>
                <span className="mt-0.5 flex items-center gap-1.5 text-[10px] text-[#667085]" title={formatDateTime(n.created_at)}>
                  {timeAgo(n.created_at)}
                  <span className="font-semibold text-[#2554C7]">· খুলুন →</span>
                </span>
              </span>
              {!n.is_read && <span className="mt-1.5 h-2.5 w-2.5 flex-shrink-0 rounded-full bg-[#2563EB]" aria-label="নতুন" />}
            </div>
          </button>
        ))}
      </div>
      {loaded && hiddenCount > 0 && (
        <button
          type="button"
          onClick={() => setShowAll((current) => !current)}
          className="w-full border-t border-[#E4E7EC] px-4 py-2.5 text-xs font-bold text-[#2554C7] hover:bg-[#F8FAFC]"
        >
          {showAll ? "কম দেখুন" : `আরও দেখুন (${hiddenCount})`}
        </button>
      )}
    </>
  );
}

// onDark: a white bell on a coloured header (the phone home page, user 19 Dec 2026), like the ☰ button beside it
export default function NotificationBell({ placement = "sidebar", onDark = false }) {
  const [open, setOpen] = useState(false);
  // one shared request for every bell on screen; realtime pushes new ones,
  // the 60 s poll (paused while the tab is hidden) is only a safety net
  const count = useSharedCount("notif-unread", () => getUnreadCount().then((r) => r.data.count || 0), { intervalMs: 60000 });
  const ref = useRef(null);

  useRealtimeRefresh(["notifications"], () => {
    refreshShared("notif-unread", { force: true });
  });

  useEffect(() => {
    function onClickOutside(e) {
      if (ref.current && !ref.current.contains(e.target)) setOpen(false);
    }
    document.addEventListener("mousedown", onClickOutside);
    return () => document.removeEventListener("mousedown", onClickOutside);
  }, []);

  return (
    <div className="relative" ref={ref}>
      <button onClick={() => setOpen((v) => !v)} aria-expanded={open} aria-haspopup="true" aria-label="নোটিফিকেশন"
        className={placement === "topbar"
          // the phone top bar: the same round, borderless 40 px button as ← and ☰ (AdminApp.jsx TopBarButton)
          ? `relative flex h-10 w-10 items-center justify-center rounded-full transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF] ${onDark
            ? `text-white active:scale-90 active:bg-white/25 ${open ? "bg-white/30" : "bg-white/15 hover:bg-white/25"}`
            : `active:bg-[#E4E7EC] ${open ? "bg-[#EEF4FF] text-[#2554C7]" : "text-[#344054] hover:bg-[#F2F4F7]"}`}`
          : "relative flex h-8 w-8 items-center justify-center rounded-full border border-[#D0D5DD] bg-white text-[#344054] transition-colors hover:border-[#84ADFF] hover:bg-[#EEF4FF]"}>
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" className={placement === "topbar" ? "h-[22px] w-[22px]" : "h-[18px] w-[18px]"}>
          <path strokeLinecap="round" strokeLinejoin="round" d="M18 8a6 6 0 10-12 0c0 7-3 9-3 9h18s-3-2-3-9" />
          <path strokeLinecap="round" strokeLinejoin="round" d="M13.73 21a2 2 0 01-3.46 0" />
        </svg>
        {count > 0 && (
          <span className={`absolute flex h-4 min-w-[16px] items-center justify-center rounded-full bg-[#D92D20] px-1 text-[10px] font-bold text-white ${placement === "topbar" ? "right-1 top-1 ring-2 ring-white" : "-right-0.5 -top-0.5"}`}>
            {count > 9 ? "9+" : count}
          </span>
        )}
      </button>

      {open && (
          <div className="absolute z-50 flex max-h-[70vh] w-[22rem] max-w-[calc(100vw-24px)] flex-col overflow-hidden rounded-2xl border border-[#E4E7EC] bg-white shadow-2xl"
            style={placement === "topbar" ? (
              typeof window !== "undefined" && window.innerWidth < 640
                // phones: a full-width sheet under the top bar (a 288px popover ran off the left edge)
                ? { position: "fixed", top: 52, left: 12, right: 12, width: "auto", maxHeight: "70vh", overflowY: "auto" }
                : { top: "calc(100% + 10px)", right: 0 }
            ) : {
              bottom: "calc(100% + 8px)",
              right: "auto",
              left: "50%",
              transform: "translateX(-50%)",
              ...(typeof window !== "undefined" && (() => {
                const btn = ref.current?.getBoundingClientRect();
                if (!btn) return {};
                const spaceRight = window.innerWidth - btn.left;
                const spaceLeft = btn.right;
                if (spaceRight >= 352) return { left: "0", right: "auto", transform: "none" };
                if (spaceLeft >= 352) return { right: "0", left: "auto", transform: "none" };
                return { left: "50%", transform: "translateX(-50%)" };
              })()),
            }}
          >
            <NotificationList onClose={() => setOpen(false)} />
        </div>
      )}
    </div>
  );
}
