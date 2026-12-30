import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { getBannerDisplay, getTaskCounts, listActiveBanners } from "../api/guest.js";
import usePermissions from "../hooks/usePermissions.js";
import useChatUnread from "../hooks/useChatUnread.js";
import useSocialUnread from "../hooks/useSocialUnread.js";
import { useRealtimeRefresh } from "../realtime/RealtimeContext.jsx";
import ProfileAvatar from "./ProfileAvatar.jsx";
import AppIcon, { hasAppIcon } from "./AppIcon.jsx";
import { mobileSections } from "./mobileNav.js";
import NotificationBell from "./NotificationBell.jsx";
import BannerCard from "./banners/BannerCard.jsx";
import { dhakaDateParts, formatDate } from "../utils/format.js";
import { roleLabel as roleLabelOf } from "../utils/roleLabel.js";

/** Phone Home: greeting header · live work counts · colourful section grid · swipeable banners. */
const fmt = (n) => Number(n || 0).toLocaleString("bn-BD");

function greeting(hour) {
  if (hour >= 5 && hour < 12) return { text: "শুভ সকাল", icon: "ti-sunrise" };
  if (hour >= 12 && hour < 16) return { text: "শুভ দুপুর", icon: "ti-sun" };
  if (hour >= 16 && hour < 18) return { text: "শুভ বিকেল", icon: "ti-sun" };
  if (hour >= 18 && hour < 20) return { text: "শুভ সন্ধ্যা", icon: "ti-moon" };
  return { text: "শুভ রাত্রি", icon: "ti-moon" };
}

export default function MobileHome({ currentUser, onOpenMenu }) {
  const { can, isSuperAdmin } = usePermissions(currentUser);
  const isAdmin = currentUser?.role === "admin" || Boolean(currentUser?.is_super_admin) || can("tasks.assign");
  const chatUnread = useChatUnread(can("chat.use"));
  const socialUnread = useSocialUnread(can("social.view"));
  const [counts, setCounts] = useState(null);
  const [serverBanners, setServerBanners] = useState([]);
  const [moreOpen, setMoreOpen] = useState(false);

  const sections = useMemo(() => mobileSections({ can, isSuperAdmin, isAdmin }), [can, isSuperAdmin, isAdmin]);
  const badges = { chat: chatUnread, social: socialUnread };
  // 12 at a glance (3 rows); the rest behind "আরও"
  const visible = sections.length > 12 ? sections.slice(0, 11) : sections;
  const hasMore = sections.length > 12;

  // one aggregate call — never download the task list just to count it
  const loadCounts = useMemo(() => () => {
    if (!can("tasks.view")) return;
    getTaskCounts().then((r) => setCounts(r.data)).catch(() => {});
  }, [can]);
  useEffect(loadCounts, [loadCounts]);
  useRealtimeRefresh(["tasks"], loadCounts);

  // Settings → ব্যানার + automatic ones (the program running now, today's follow-ups …)
  const loadBanners = useMemo(() => () => {
    listActiveBanners().then((r) => setServerBanners(Array.isArray(r.data) ? r.data : [])).catch(() => {});
  }, []);
  useEffect(loadBanners, [loadBanners]);
  useRealtimeRefresh(["banners", "projects"], loadBanners);

  const banners = useMemo(() => {
    const list = [...serverBanners];
    if (!currentUser?.memberships?.length && !currentUser?.is_super_admin) {
      list.unshift({ id: "join", title: "একটি গ্রুপে যোগ দিন", subtitle: "গ্রুপে যোগ দিলে আপনার কাজের সব সেকশন খুলে যাবে", cta_label: "গ্রুপ দেখুন", cta_link: "/admin/groups", background: "teal", icon: "ti-users-group" });
    }
    return list.slice(0, 8);
  }, [serverBanners, currentUser]);

  const roleLabel = roleLabelOf(currentUser, { withGroups: true }) || "নতুন সদস্য";
  const hello = greeting(dhakaDateParts(new Date()).hour);
  const today = formatDate(new Date());

  const stats = [
    ...(can("tasks.view") ? [
      { key: "pending", label: "বাকি", value: counts?.pending, app: "pending", to: "/admin/tasks?tab=pending", tone: ["#FFF0E8", "#D2531A"] },
      { key: "followups", label: "ফলোআপ", value: counts?.followups, app: "followup", to: "/admin/tasks?tab=followups", tone: ["#E6F7EE", "#16915A"] },
      { key: "completed", label: "সম্পন্ন", value: counts?.completed, app: "complete", to: "/admin/tasks?tab=completed", tone: ["#EAF2FF", "#2456C8"], capped: (counts?.capped || []).includes("completed") },
    ] : []),
    ...(can("chat.use") ? [{ key: "msg", label: "মেসেজ", value: chatUnread + socialUnread, app: "chat", to: "/admin/chat", tone: ["#FDEBF1", "#D6336C"], ready: true }] : []),
  ];

  return (
    <div data-surface="page" className="mh-page font-kalpurush -mx-2.5 flex min-h-[calc(100dvh-4.5rem)] flex-col pb-4"
      style={{ marginTop: "calc(0px - var(--qf-pt, 10px))" }}>
      <style>{MH_CSS}</style>

      {/* header */}
      <section className="relative overflow-hidden rounded-b-[30px] bg-gradient-to-br from-[#1E3A8A] via-[#2554C7] to-[#3B82F6] px-4 pb-12 pt-4 text-white"
        style={{ paddingTop: "calc(1rem + env(safe-area-inset-top))" }}>
        <div className="pointer-events-none absolute -right-12 -top-16 h-48 w-48 rounded-full bg-white/10" />
        <div className="pointer-events-none absolute -bottom-16 -left-10 h-40 w-40 rounded-full bg-white/[.06]" />
        <div className="pointer-events-none absolute right-16 top-20 h-16 w-16 rounded-full bg-white/[.07]" />
        <div className="relative flex items-start gap-3">
          <Link to={`/admin/users/${currentUser?.id}`} className="mh-up flex-shrink-0 rounded-full ring-2 ring-white/70 ring-offset-2 ring-offset-[#2554C7] active:scale-95">
            <ProfileAvatar name={currentUser?.name} imageUrl={currentUser?.profile_image_url} className="h-[58px] w-[58px]" fallbackClassName="bg-white/20 !text-lg" />
          </Link>
          <div className="mh-up min-w-0 flex-1" style={{ animationDelay: ".05s" }}>
            <div className="flex items-center gap-1 text-[14px] font-semibold text-white/80">
              <i className={`ti ${hello.icon}`} aria-hidden="true" /> {hello.text}
            </div>
            <div className="truncate text-[22px] font-extrabold leading-tight">{currentUser?.name}</div>
            <div className="mt-1 flex flex-wrap items-center gap-1.5">
              <span className="max-w-full truncate rounded-full bg-white/15 px-2 py-0.5 text-[13px] font-semibold text-white/90">{roleLabel}</span>
              <span className="text-[13px] text-white/70">{today}</span>
            </div>
          </div>
          <div className="flex flex-shrink-0 items-center gap-1.5">
            <NotificationBell placement="topbar" onDark />
            <button type="button" onClick={onOpenMenu} aria-label="মেনু"
              className="flex h-10 w-10 items-center justify-center rounded-full bg-white/15 text-white transition active:scale-90 active:bg-white/25">
              <i className="ti ti-menu-2" style={{ fontSize: 22 }} aria-hidden="true" />
            </button>
          </div>
        </div>
      </section>

      {/* live counts — tap one to open it */}
      {stats.length > 0 && (
        <section className="mh-up relative z-10 mx-3 -mt-9 grid gap-1 rounded-3xl bg-white p-2 shadow-[0_10px_28px_rgba(16,24,40,.10)]"
          style={{ gridTemplateColumns: `repeat(${stats.length}, minmax(0, 1fr))`, animationDelay: ".1s" }}>
          {stats.map((st) => (
            <Link key={st.key} to={st.to} className="flex flex-col items-center rounded-2xl px-1 py-1 text-center transition active:scale-95 active:bg-[#F2F4F7]">
              <span className="flex h-[34px] w-[34px] items-center justify-center rounded-full" style={{ background: st.tone[0], color: st.tone[1] }}>
                <AppIcon name={st.app} variant="color" size={20} />
              </span>
              {st.ready || counts ? (
                <span className="mt-1 text-[20px] font-black leading-none text-[#101828]">{fmt(st.value)}{st.capped ? "+" : ""}</span>
              ) : (
                <span className="mh-shimmer mt-1.5 h-4 w-8 rounded" />
              )}
              <span className="mt-1 text-[13px] font-semibold text-[#667085]">{st.label}</span>
            </Link>
          ))}
        </section>
      )}

      {/* sections */}
      <section className={`mh-up mx-3 ${stats.length ? "mt-3" : "-mt-9 relative z-10"} rounded-3xl bg-white px-2 pb-4 pt-4 shadow-[0_4px_18px_rgba(16,24,40,.06)]`} style={{ animationDelay: ".15s" }}>
        <div className="mb-3 flex items-center justify-between px-2">
          <span className="text-[18px] font-black text-[#101828]">সেকশন</span>
          {hasMore && (
            <button type="button" onClick={() => setMoreOpen(true)} className="flex items-center gap-0.5 text-[15px] font-extrabold text-[#2554C7] active:opacity-70">
              সব দেখুন <i className="ti ti-chevron-right" aria-hidden="true" />
            </button>
          )}
        </div>
        <div className="grid grid-cols-4 gap-y-4">
          {visible.map((item, i) => (
            <ServiceTile key={item.to} item={item} badge={badges[item.key]} delay={0.18 + i * 0.03} />
          ))}
          {hasMore && (
            <button type="button" onClick={() => setMoreOpen(true)} className="mh-up group flex flex-col items-center gap-1.5 px-1 text-center" style={{ animationDelay: `${0.18 + visible.length * 0.03}s` }}>
              <span className="flex h-[60px] w-[60px] items-center justify-center rounded-[20px] bg-[#F2F4F7] text-[#475467] transition group-active:scale-90">
                <i className="ti ti-grid-dots" style={{ fontSize: 24 }} aria-hidden="true" />
              </span>
              <span className="text-[11px] font-semibold leading-[1.2] text-[#344054]">আরও</span>
            </button>
          )}
        </div>
      </section>

      {/* banners — swipe, or they move on by themselves */}
      {banners.length > 0 && <BannerRows banners={banners} />}

      {moreOpen && (
        <div className="fixed inset-0 z-50 flex items-end bg-black/40 md:hidden" onClick={() => setMoreOpen(false)}>
          <div className="mh-sheet font-kalpurush max-h-[78vh] w-full overflow-y-auto rounded-t-3xl bg-white px-3 pb-[max(1rem,env(safe-area-inset-bottom))] pt-2" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="সব সেকশন">
            <div className="mx-auto mb-3 h-1.5 w-10 rounded-full bg-[#D0D5DD]" />
            <div className="mb-3 flex items-center justify-between px-1">
              <span className="text-sm font-extrabold text-[#101828]">সব সেকশন</span>
              <button type="button" onClick={() => setMoreOpen(false)} className="rounded-full bg-[#F2F4F7] px-3 py-1 text-[11px] font-bold text-[#344054] active:scale-95">
                বন্ধ <i className="ti ti-chevron-down" aria-hidden="true" />
              </button>
            </div>
            <div className="grid grid-cols-4 gap-y-4 pb-2">
              {sections.map((item) => (
                <ServiceTile key={item.to} item={item} badge={badges[item.key]} onClick={() => setMoreOpen(false)} />
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function ServiceTile({ item, badge, onClick, delay }) {
  const [bg, fg] = item.tone || ["#EEF4FF", "#2554C7"];
  return (
    <Link to={item.to} onClick={onClick} className={`group flex flex-col items-center gap-1.5 px-1 text-center ${delay != null ? "mh-up" : ""}`}
      style={delay != null ? { animationDelay: `${delay}s` } : undefined}>
      <span className="relative flex h-[60px] w-[60px] items-center justify-center rounded-[20px] border border-white/90 shadow-[0_2px_6px_rgba(16,24,40,.12)] transition duration-150 group-active:scale-90" style={{ background: bg, color: fg }}>
        {hasAppIcon(item.app) || !item.ti ? <AppIcon name={item.app} variant="color" size={30} /> : <i className={`ti ${item.ti}`} style={{ fontSize: 28 }} aria-hidden="true" />}
        {badge > 0 && (
          <span className="absolute -right-1.5 -top-1.5 flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-[#E11D48] px-1 text-[9.5px] font-bold text-white ring-2 ring-white">
            {badge > 99 ? "99+" : badge}
          </span>
        )}
      </span>
      <span className="line-clamp-2 text-[14px] font-semibold leading-[1.2] text-[#344054]">{item.label}</span>
    </Link>
  );
}

/** One banner row — or two when the screen has room for another row below it
 *  (measured from the real screen height; re-checked on resize / rotation). */
function BannerRows({ banners }) {
  const firstRef = useRef(null);
  const [twoRows, setTwoRows] = useState(false);
  const [interval, setIntervalSec] = useState(5);
  useEffect(() => { getBannerDisplay().then((r) => setIntervalSec(r.data.interval || 5)).catch(() => {}); }, []);
  useEffect(() => {
    const measure = () => {
      const el = firstRef.current;
      if (!el || banners.length < 2) return setTwoRows(false);
      const bottomNav = 76; // fixed phone navigation
      const room = window.innerHeight - bottomNav - el.getBoundingClientRect().bottom - window.scrollY * 0;
      setTwoRows(room >= 190); // header + one banner (136px) + dots + gaps
    };
    const t = setTimeout(measure, 450); // after the entrance animation settles
    window.addEventListener("resize", measure);
    window.addEventListener("orientationchange", measure);
    return () => { clearTimeout(t); window.removeEventListener("resize", measure); window.removeEventListener("orientationchange", measure); };
  }, [banners.length]);
  if (!twoRows) return <div ref={firstRef}><BannerCarousel banners={banners} interval={interval} /></div>;
  const rowA = banners.filter((_, i) => i % 2 === 0);
  const rowB = banners.filter((_, i) => i % 2 === 1);
  return (
    <>
      <div ref={firstRef}><BannerCarousel banners={rowA} interval={interval} /></div>
      <BannerCarousel banners={rowB} interval={interval} offset={interval / 2} title="আরও" />
    </>
  );
}

function BannerCarousel({ banners, interval = 5, offset = 0, title = "আপনার জন্য" }) {
  const ref = useRef(null);
  const [index, setIndex] = useState(0);
  const paused = useRef(false);

  // follow the swipe position
  const onScroll = () => {
    const el = ref.current;
    if (!el) return;
    const card = el.firstElementChild;
    const w = card ? card.getBoundingClientRect().width + 12 : el.clientWidth;
    setIndex(Math.min(banners.length - 1, Math.round(el.scrollLeft / w)));
  };
  const goTo = (i) => {
    const el = ref.current;
    const card = el?.children[i];
    if (card) el.scrollTo({ left: card.offsetLeft - el.offsetLeft, behavior: "smooth" });
  };
  // move on (set in Settings → ব্যানার) unless the person is touching it;
  // a second row starts half a beat later so the two never flip together
  const first = useRef(true);
  useEffect(() => {
    if (banners.length < 2) return undefined;
    const wait = (first.current ? interval + offset : interval) * 1000;
    first.current = false;
    const t = setTimeout(() => {
      if (!paused.current) goTo((index + 1) % banners.length);
    }, wait);
    return () => clearTimeout(t);
  }, [index, banners.length, interval, offset]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <section className="mh-up mt-3" style={{ animationDelay: ".3s" }}>
      <div className="mb-2 flex items-center justify-between px-4">
        <span className="text-[13px] font-extrabold text-[#101828]">{title}</span>
        <span className="text-[10.5px] font-semibold text-[#98A2B3]">{`${(index + 1).toLocaleString("bn-BD")} / ${banners.length.toLocaleString("bn-BD")}`}</span>
      </div>
      <div ref={ref} onScroll={onScroll}
        onTouchStart={() => { paused.current = true; }} onTouchEnd={() => { setTimeout(() => { paused.current = false; }, 4000); }}
        className="mh-noscroll flex snap-x snap-mandatory gap-3 overflow-x-auto scroll-smooth px-3 pb-1">
        {banners.map((b) => <Banner key={b.id} banner={b} />)}
      </div>
      {banners.length > 1 && (
        <div className="mt-2 flex justify-center gap-1.5">
          {banners.map((b, i) => (
            <button key={b.id} type="button" aria-label={`ব্যানার ${i + 1}`} onClick={() => goTo(i)}
              className={`h-1.5 rounded-full transition-all ${i === index ? "w-5 bg-[#2554C7]" : "w-1.5 bg-[#C7D2E3]"}`} />
          ))}
        </div>
      )}
    </section>
  );
}

function Banner({ banner }) {
  return <BannerCard banner={banner} size="phone" className="w-[86%] flex-shrink-0 snap-center shadow-[0_10px_24px_rgba(16,24,40,.16)]" />;
}

const MH_CSS = `
@keyframes mh-up { from { opacity: 0; transform: translateY(10px) } to { opacity: 1; transform: none } }
@keyframes mh-sheet { from { transform: translateY(100%) } to { transform: none } }
@keyframes mh-shimmer { 0% { background-position: -80px 0 } 100% { background-position: 80px 0 } }
.mh-up { animation: mh-up .42s cubic-bezier(.2,.8,.2,1) both }
.mh-sheet { animation: mh-sheet .28s cubic-bezier(.2,.8,.2,1) both }
.mh-shimmer { background: linear-gradient(90deg, #EEF1F6 0%, #F8FAFC 50%, #EEF1F6 100%); background-size: 160px 100%; animation: mh-shimmer 1.1s linear infinite }
.mh-noscroll { scrollbar-width: none } .mh-noscroll::-webkit-scrollbar { display: none }
.mh-page :is(span, button, a, p) { font-weight: 650 }
.mh-page .font-bold { font-weight: 750 }
.mh-page .font-extrabold { font-weight: 850 }
.mh-page .font-black { font-weight: 900 }
@media (prefers-reduced-motion: reduce) { .mh-up, .mh-sheet, .mh-shimmer { animation: none !important } }
`;
