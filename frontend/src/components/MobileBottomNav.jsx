import { useEffect, useRef, useState } from "react";
import { NavLink, useLocation } from "react-router-dom";
import usePermissions from "../hooks/usePermissions.js";
import useChatUnread from "../hooks/useChatUnread.js";
import useSocialUnread from "../hooks/useSocialUnread.js";
import useNavBadges from "../hooks/useNavBadges.js";
import AppIcon from "./AppIcon.jsx";
import useIsMobile from "../hooks/useIsMobile.js";

/** Phone bottom navigation (md:hidden): Home · Tasks/Groups · Social Inbox · Chat · AI (opens the AI panel).
 *  A white bar across the whole width; the tab you are on rises into a round button that sits in a notch of the bar.
 *  Home is the first tab — and the start page — for every role. */
const BAR_H = 66; // bar height
const BAR_H_SHORT = 52; // phone held sideways (screen under 500px tall): lower bar, icons only
const BAR_R = 0; // square outer corners
const FIRST_CX = 60; // centre of the first / last tab from the bar's edge
const ACCENT = "#4523E9";

// the bar's outline; `cx` = centre of the notch (none: a plain bar)
function barPath(w, cx, h = BAR_H) {
  const end = `H${w - BAR_R}Q${w} 0 ${w} ${BAR_R}V${h - BAR_R}Q${w} ${h} ${w - BAR_R} ${h}H${BAR_R}Q0 ${h} 0 ${h - BAR_R}V${BAR_R}Q0 0 ${BAR_R} 0Z`;
  if (cx == null) return `M${BAR_R} 0${end}`;
  return `M${BAR_R} 0H${cx - 41.3}Q${cx - 30.8} 0 ${cx - 27.25} 9.92A29 29 0 0 0 ${cx + 27.25} 9.92Q${cx + 30.8} 0 ${cx + 41.3} 0${end}`;
}

/** hidden: slid away (scrolled down / keyboard open) · onReveal: focus came in · onReselect: the current tab tapped again */
export default function MobileBottomNav({ currentUser, hidden = false, onReveal, onReselect }) {
  const { can } = usePermissions(currentUser);
  const location = useLocation();
  const chatUnread = useChatUnread(can("chat.use"));
  const socialUnread = useSocialUnread(can("social.view"));
  const nav = useNavBadges(true);
  const barRef = useRef(null);
  const short = useIsMobile("(max-height: 500px)");
  const barH = short ? BAR_H_SHORT : BAR_H;
  const [width, setWidth] = useState(() => Math.max(0, typeof window !== "undefined" ? window.innerWidth : 360));
  useEffect(() => {
    const el = barRef.current;
    if (!el) return undefined;
    const measure = () => { if (el.clientWidth) setWidth(Math.max(0, el.clientWidth)); };
    measure();
    if (typeof ResizeObserver === "undefined") {
      window.addEventListener("resize", measure);
      return () => window.removeEventListener("resize", measure);
    }
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const left = [
    { to: "/admin", label: "হোম", app: "home", exact: true },
    can("tasks.view")
      ? { to: "/admin/tasks", label: "করণীয়", app: "task", badge: nav.tasks }
      : { to: "/admin/groups", label: "গ্রুপ", app: "group", badge: nav.groups },
  ];
  const social = can("social.view")
    ? { to: "/admin/social", label: "ইনবক্স", app: "social-inbox", badge: socialUnread }
    : null;
  const right = [
    ...(can("chat.use") ? [{ to: "/admin/chat", label: "চ্যাট", app: "chat", badge: chatUnread }] : []),
    ...(can("followups.view") && !can("chat.use") ? [{ to: "/admin/followups", label: "ফলোআপ", app: "followup", badge: nav.followups }] : []),
  ];
  // AI (user, 19 Dec 2026: the AI chat agent's icon in the bottom bar): a button that opens the AI panel full screen
  const ai = can("ai_widget.use") ? [{ key: "ai", label: "AI", ai: true }] : [];
  const items = [...left, ...(social ? [social] : []), ...right, ...ai];

  function active(item) {
    if (item.ai) return false;
    if (item.match) return item.match(location);
    if (item.exact) return location.pathname === "/admin" || location.pathname === "/admin/" || location.pathname === "/admin/home";
    return location.pathname === item.to || location.pathname.startsWith(`${item.to}/`);
  }

  // wider screens: the tabs spread evenly over the whole bar (each tab in the middle of its own equal part)
  const edgeInset = Math.min(Math.max(FIRST_CX, items.length ? width / items.length / 2 : FIRST_CX), width / 2);
  const step = items.length > 1 ? Math.max(0, (width - edgeInset * 2) / (items.length - 1)) : 0;
  const centre = (i) => edgeInset + i * step;
  const tabW = Math.min(76, Math.max(56, step || 76));
  const activeIndex = items.findIndex(active);

  return (
    <>
      <div
        aria-hidden="true"
        data-mbars={hidden ? "hidden" : "shown"}
        className="qf-mbot-strip pointer-events-none fixed inset-x-0 bottom-0 z-30 bg-white md:hidden"
        style={{ height: "calc(10px + env(safe-area-inset-bottom))" }}
      />
      <div
        data-mbars={hidden ? "hidden" : "shown"}
        onFocus={onReveal}
        className={`qf-mbot fixed inset-x-0 bottom-0 z-40 md:hidden ${short ? "h-[76px]" : "h-[90px]"}`}
      >
        <nav aria-label="নিচের নেভিগেশন"
          className="font-kalpurush absolute inset-x-0"
          style={{ bottom: "env(safe-area-inset-bottom)" }}>
          {/* edge to edge (user, 19 Dec 2026: "bar te full fillup koro, side space gulo fillup kore daw") */}
          <div ref={barRef} className="pointer-events-auto relative w-full" style={{ height: barH }}>
            <svg width={width} height={barH} viewBox={`0 0 ${width} ${barH}`} aria-hidden="true"
              className="absolute left-0 top-0" style={{ filter: "drop-shadow(0 4px 14px rgba(30,50,110,.16))", overflow: "visible" }}>
              <path d={barPath(width, activeIndex >= 0 && width >= 84 ? centre(activeIndex) : null, barH)} fill="#FFFFFF" />
            </svg>
            <ul className="m-0 list-none p-0">
              {items.map((item, i) => {
                const on = i === activeIndex;
                const badge = item.badge > 0 && (
                  <span className={`absolute flex h-4 min-w-[16px] items-center justify-center rounded-full bg-[#E02D3C] px-1 text-[9px] font-bold leading-none text-white ring-2 ring-white ${on ? "-right-1 -top-0.5" : "-right-2 -top-1.5"}`}
                    style={{ fontFamily: "'DM Sans', 'Noto Sans Bengali', sans-serif" }}>
                    {item.badge > 99 ? "99+" : item.badge}
                  </span>
                );
                if (item.ai) {
                  return (
                    <li key="ai" className="absolute top-0" style={{ left: centre(i) - tabW / 2, width: tabW, height: barH }}>
                      <button type="button" aria-label="Quantum AI খুলুন" data-ai-launcher-mobile=""
                        onClick={() => window.dispatchEvent(new CustomEvent("qf:open-ai-widget"))}
                        className={`relative flex h-full w-full flex-col items-center gap-1 active:opacity-70 ${short ? "pt-[15px]" : "pt-[18px]"}`}
                        style={{ color: "#000000" }}>
                        <span className="relative flex h-[22px] w-[22px] items-center justify-center">
                          <i className="ti ti-quantum-ai text-[22px]" style={{ color: ACCENT }} aria-hidden="true" />
                        </span>
                        <span className={short ? "sr-only" : "whitespace-nowrap text-[12px] leading-[1.2]"} style={{ fontWeight: 800 }}>AI</span>
                      </button>
                    </li>
                  );
                }
                return (
                  <li key={item.label} className="absolute top-0" style={{ left: centre(i) - tabW / 2, width: tabW, height: barH }}>
                    <NavLink to={item.to} aria-current={on ? "page" : undefined}
                      onClick={(event) => {
                        if (!on) return;
                        onReselect?.();
                        if (`${location.pathname}${location.search}` === item.to) event.preventDefault();
                      }}
                      className={`relative flex h-full flex-col items-center gap-1 active:opacity-70 ${short ? "pt-[15px]" : "pt-[18px]"}`}
                      style={{ color: on ? "#111827" : "#000000" }}>
                      {on && (
                        <span key={location.pathname} className="mbn-pop absolute left-1/2 flex h-[46px] w-[46px] items-center justify-center rounded-full bg-white"
                          style={{ top: -17, marginLeft: -23, boxShadow: "0 4px 12px rgba(69,35,233,.28)" }}>
                          <AppIcon name={item.app} size={25} color={ACCENT} />
                          {badge}
                        </span>
                      )}
                      <span className="relative flex h-[22px] w-[22px] items-center justify-center" style={on ? { visibility: "hidden" } : undefined}>
                        <AppIcon name={item.app} size={22} />
                        {!on && badge}
                      </span>
                      <span className={short ? "sr-only" : "whitespace-nowrap text-[12px] leading-[1.2]"} style={{ fontWeight: on ? 900 : 800 }}>{item.label}</span>
                    </NavLink>
                  </li>
                );
              })}
            </ul>
          </div>
        </nav>
      </div>
      <style>{`
@keyframes mbn-pop { from { transform: translateY(10px) scale(.7); opacity: 0 } to { transform: none; opacity: 1 } }
.mbn-pop { animation: mbn-pop .26s cubic-bezier(.2,.8,.2,1) both }
@media (prefers-reduced-motion: reduce) { .mbn-pop { animation: none } }
`}</style>
    </>
  );
}
