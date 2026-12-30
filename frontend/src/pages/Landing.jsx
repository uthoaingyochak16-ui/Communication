import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import useProjectRef, { useEventShareToken, withProjectParam } from "../hooks/useProjectRef.js";
import { getPublicConfig } from "../api/guest.js";
import { getDeviceId } from "../utils/deviceId.js";
import Countdown from "../components/Countdown.jsx";
import InstructionBox from "../components/InstructionBox.jsx";
import { PageTransition, TransitionLink } from "../components/PageTransition.jsx";
import RegistrationProgress from "../components/RegistrationProgress.jsx";
import { useRealtimeRefresh } from "../realtime/RealtimeContext.jsx";
import { formatDate, formatTime, parseDhakaDate } from "../utils/format.js";

const DESKTOP_BREAKPOINT = 1024;

// stagger helper for the entrance animation (the card design itself is unchanged)
const stagger = (i) => ({ "--i": i });

function formatDateTimeBn(config) {
  if (config.display_date || config.display_time) {
    return { date: config.display_date, time: config.display_time };
  }
  if (!config.event_date) return { date: "", time: "" };
  const d = parseDhakaDate(config.event_date);
  if (!d) return { date: "", time: "" };
  return {
    date: formatDate(d),
    time: formatTime(d),
  };
}

function useIsDesktop() {
  const [isDesktop, setIsDesktop] = useState(
    typeof window !== "undefined" ? window.innerWidth >= DESKTOP_BREAKPOINT : false
  );
  useEffect(() => {
    const onResize = () => setIsDesktop(window.innerWidth >= DESKTOP_BREAKPOINT);
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);
  return isDesktop;
}

/* ---------- icons (no emoji) ---------- */
const Icon = {
  Calendar: (p) => (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" {...p}>
      <rect x="3.5" y="5" width="17" height="16" rx="3" />
      <path strokeLinecap="round" d="M8 3v4M16 3v4M3.5 10h17" />
    </svg>
  ),
  Clock: (p) => (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" {...p}>
      <circle cx="12" cy="12" r="8.5" />
      <path strokeLinecap="round" strokeLinejoin="round" d="M12 7.5V12l3 2" />
    </svg>
  ),
  Pin: (p) => (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" {...p}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M12 21s7-6.1 7-11.5A7 7 0 0 0 5 9.5C5 14.9 12 21 12 21z" />
      <circle cx="12" cy="9.5" r="2.4" />
    </svg>
  ),
  Seats: (p) => (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" {...p}>
      <circle cx="8.5" cy="8" r="2.8" />
      <circle cx="16" cy="9" r="2.2" />
      <path strokeLinecap="round" d="M3.5 19c0-3 2.4-5 5-5s5 2 5 5M14.5 19c0-2.4 1.7-4.2 3.9-4.6" />
    </svg>
  ),
  Arrow: (p) => (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" {...p}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M5 12h13M13 6l6 6-6 6" />
    </svg>
  ),
  Ticket: (p) => (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" {...p}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M3 9a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v1.2a1.6 1.6 0 0 0 0 3.1V15a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-1.7a1.6 1.6 0 0 0 0-3.1V9z" />
      <path strokeLinecap="round" d="M9 7v10" strokeDasharray="1.6 2.2" />
    </svg>
  ),
  Lock: (p) => (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" {...p}>
      <rect x="5" y="10.5" width="14" height="9.5" rx="2.2" />
      <path strokeLinecap="round" d="M8 10.5V8a4 4 0 0 1 8 0v2.5" />
    </svg>
  ),
  Building: (p) => (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" {...p}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M9 17V7a2 2 0 012-2h6.5L21 8.5V17a2 2 0 01-2 2H11a2 2 0 01-2-2z" />
      <path strokeLinecap="round" strokeLinejoin="round" d="M3 7v12a2 2 0 002 2h10" />
    </svg>
  ),
};

export default function Landing() {
  return (
    <PageTransition>
      <RegistrationProgress step={1} />
      <LandingPage />
    </PageTransition>
  );
}

function LandingPage() {
  const projectRef = useProjectRef();
  const shareToken = useEventShareToken();
  const [config, setConfig] = useState(null);
  const [error, setError] = useState("");
  const [expired, setExpired] = useState(false);
  const isDesktop = useIsDesktop();

  const loadConfig = () => {
    if (!projectRef) return;
    getPublicConfig(projectRef, getDeviceId())
      .then((res) => {
        setConfig(res.data);
        // A publish/date update can reopen registration while this page is
        // already open. Do not leave the CTA stuck in its previous expired state.
        const eventDate = parseDhakaDate(res.data.event_date);
        setExpired(Boolean(eventDate) && eventDate.getTime() <= Date.now());
      })
      .catch(() => setError("এই প্রোগ্রামের তথ্য খুঁজে পাওয়া যায়নি।"));
  };

  useEffect(loadConfig, [projectRef]); // eslint-disable-line react-hooks/exhaustive-deps
  useRealtimeRefresh(["projects", "registrations", "form_fields"], loadConfig);

  if (!projectRef) {
    return (
      <StatusScreen>
        <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-full bg-accent-soft text-accent">
          <Icon.Building className="h-7 w-7" />
        </div>
        <h1 className="font-display text-xl font-bold text-ink">কোনো প্রোগ্রাম নির্বাচন করা হয়নি</h1>
        <p className="mx-auto mt-2 max-w-sm text-sm text-muted">
          লিংকের সাথে সঠিক প্রোগ্রাম আইডি (query token) যোগ করুন, অথবা এডমিন প্যানেল থেকে একটি প্রোগ্রাম তৈরি করুন।
        </p>
        <Link to="/admin" className="mt-5 inline-block rounded-xl bg-accent px-6 py-2.5 text-sm font-bold text-white hover:bg-accent-hover">
          এডমিন প্যানেল
        </Link>
      </StatusScreen>
    );
  }

  if (error) {
    return (
      <StatusScreen>
        <h1 className="font-display text-xl font-bold text-danger">{error}</h1>
      </StatusScreen>
    );
  }

  if (!config) {
    return (
      <StatusScreen>
        <p className="text-sm text-muted">লোড হচ্ছে…</p>
      </StatusScreen>
    );
  }

  const { date, time } = formatDateTimeBn(config);
  const seatsFull = Boolean(config.max_registrations) && config.registrations_count >= config.max_registrations;
  const canRegister = config.published && !expired && !seatsFull;
  const regLink = withProjectParam("/register", projectRef, shareToken);
  const seatsRemaining = config.max_registrations
    ? Math.max(0, config.max_registrations - config.registrations_count)
    : 0;
  const seatPercent = config.max_registrations
    ? Math.min(100, Math.round((config.registrations_count / config.max_registrations) * 100))
    : 0;

  const shared = {
    config,
    date,
    time,
    seatsFull,
    canRegister,
    expired,
    regLink,
    seatsRemaining,
    seatPercent,
    onExpire: () => setExpired(true),
  };

  return isDesktop ? <DesktopCard {...shared} /> : <MobileCard {...shared} />;
}

/* ================= DESKTOP — split screen, light hero + all copy on the white side ================= */

function DesktopCard({ config, date, time, seatsFull, canRegister, expired, regLink, seatsRemaining, seatPercent, onExpire }) {
  const hasInstruction = Boolean(
    (config.home_registration_instruction || "")
      .replace(/<[^>]*>/g, "")
      .replace(/&nbsp;/gi, " ")
      .trim()
  );

  return (
    <div className="landing-scroll-hidden flex min-h-[100dvh] justify-center overflow-y-auto px-6 py-6">
      {/* compact 8:5 card — the instructions show a short preview, the full text opens in a popup */}
      <div className="pt-card my-auto grid aspect-[8/5] w-full max-w-3xl grid-cols-2 items-stretch overflow-hidden rounded-2xl border border-border bg-white shadow-sm">
        {/* hero — full-bleed photo, minimal scrim only where the badge sits */}
        <div className="relative flex h-full flex-col justify-start overflow-hidden border-r border-border bg-white">
          {config.ecard_image_url ? (
            <img
              src={config.ecard_image_url}
              alt="প্রোগ্রাম কার্ড"
              className="absolute inset-0 h-full w-full object-contain object-center"
            />
          ) : (
            <div className="flex h-full w-full items-center justify-center bg-bg2">
              <Icon.Building className="h-10 w-10 text-ink-soft/40" />
            </div>
          )}
        </div>

        {/* white panel — subtle dot-grid texture so it isn't a flat block, title/place/copy live here */}
        <div
          className={`landing-scroll-hidden flex min-h-0 flex-col justify-center overflow-y-auto [&>*]:shrink-0 ${hasInstruction ? "px-5 py-3.5" : "px-8 py-7"}`}
          style={{
            backgroundImage: "radial-gradient(circle, rgba(0,0,0,0.08) 1px, transparent 1px)",
            backgroundSize: "14px 14px",
          }}
        >
          <BrandBadge style={stagger(0)} className={`pt-item ${hasInstruction ? "mb-2" : "mb-3"}`} />
          <h1 style={stagger(1)} className={`pt-item font-display font-black tracking-tight text-ink ${hasInstruction ? "text-xl leading-[1.2]" : "text-2xl leading-[1.25]"}`}>
            {config.title_part1} <span className="text-accent">{config.title_part2}</span>
          </h1>

          <div style={stagger(2)} className={`pt-item ${hasInstruction ? "mt-2 space-y-1.5" : "mt-4 space-y-2"}`}>
            {config.place && <FieldTile icon={Icon.Pin} label="স্থান" value={config.place} large compact={hasInstruction} tight={hasInstruction} />}
            <div className="grid grid-cols-2 gap-2">
              <FieldTile icon={Icon.Calendar} label="তারিখ" value={date || "শীঘ্রই জানানো হবে"} compact={hasInstruction} tight={hasInstruction} />
              <FieldTile icon={Icon.Clock} label="সময়" value={time || "—"} compact={hasInstruction} tight={hasInstruction} />
            </div>
          </div>

          {config.event_date && (
            <div style={stagger(3)} className={`pt-item ${hasInstruction ? "mt-2" : "mt-3"}`}>
              <div className={`${hasInstruction ? "mb-1 text-[9.5px]" : "mb-1.5 text-[10px]"} font-bold uppercase tracking-wide text-ink-soft`}>
                রেজিস্ট্রেশন বন্ধ হতে বাকি
              </div>
              <div className={`rounded-xl border border-border bg-white ${hasInstruction ? "px-3 py-1" : "px-4 py-2.5"}`}>
                <Countdown eventDate={config.event_date} onExpire={onExpire} size={hasInstruction ? "md" : "lg"} />
              </div>
            </div>
          )}

          {config.max_registrations && !seatsFull && (
            <SeatBar
              style={stagger(4)}
              remaining={seatsRemaining}
              total={config.max_registrations}
              percent={seatPercent}
              className={`pt-item ${hasInstruction ? "mt-2" : "mt-3"}`}
            />
          )}

          {/* PC: like the phone — a short preview on the card, the full text in a pop card */}
          <InstructionBox
            html={config.home_registration_instruction}
            compact
            previewLines={2}
            alwaysPopup
            className="mt-2"
          />

          <div style={stagger(5)} className={`pt-item ${hasInstruction ? "mt-2" : "mt-4"}`}>
            <CTA compact={hasInstruction} canRegister={canRegister} seatsFull={seatsFull} expired={expired} regLink={regLink} />
            <LegalLinks />
          </div>
        </div>
      </div>
    </div>
  );
}

/* Quantum Foundation logo + name — sits in the text panel (above the title),
   no longer on top of the program photo, so the photo stays fully visible. */
function BrandBadge({ className = "", style }) {
  return (
    <div style={style} className={`inline-flex w-fit items-center gap-2 rounded-full border border-[#C7D7FE] bg-[#EEF4FF] py-1 pl-1 pr-3.5 ${className}`}>
      <img src="/icon-192.png" alt="" className="h-5 w-5 flex-none rounded-full object-contain" />
      <span className="text-xs font-bold leading-none tracking-wide text-[#173B7A]">Quantum Foundation</span>
    </div>
  );
}

/* ================= MOBILE — stacked version of the same idea ================= */

function MobileCard({ config, date, time, seatsFull, canRegister, expired, regLink, seatsRemaining, seatPercent, onExpire }) {
  return (
    <MobileShell>
      <div className="relative flex w-full items-center justify-center overflow-hidden border-b border-border bg-neutral-100">
        {config.ecard_image_url ? (
          <img
            src={config.ecard_image_url}
            alt="প্রোগ্রাম কার্ড"
            className="block h-auto max-h-[420px] w-full object-contain"
          />
        ) : (
          <div className="flex h-32 w-full items-center justify-center bg-bg2">
            <Icon.Building className="h-8 w-8 text-ink-soft/40" />
          </div>
        )}
      </div>

      <div className="bg-white px-6 py-4">
        <div>
          <BrandBadge style={stagger(0)} className="pt-item mb-2.5" />
          <h1 style={stagger(1)} className="pt-item font-display text-lg font-black leading-[1.3] tracking-tight text-ink">
            {config.title_part1} <span className="text-accent">{config.title_part2}</span>
          </h1>

          <div style={stagger(2)} className="pt-item mt-2.5 space-y-2">
            {config.place && <FieldTile icon={Icon.Pin} label="স্থান" value={config.place} large compact />}
            <div className="grid grid-cols-2 gap-2">
              <FieldTile icon={Icon.Calendar} label="তারিখ" value={date || "শীঘ্রই জানানো হবে"} />
              <FieldTile icon={Icon.Clock} label="সময়" value={time || "—"} />
            </div>
          </div>
        </div>

        <div>
          {config.event_date && (
            <div style={stagger(3)} className="pt-item mt-2.5">
              <div className="mb-1.5 text-[10px] font-bold uppercase tracking-wide text-ink-soft">
                রেজিস্ট্রেশন বন্ধ হতে বাকি
              </div>
              <div className="rounded-xl border border-border bg-white px-4 py-2.5">
                <Countdown eventDate={config.event_date} onExpire={onExpire} />
              </div>
            </div>
          )}

          {config.max_registrations && !seatsFull && (
            <SeatBar
              style={stagger(4)}
              remaining={seatsRemaining}
              total={config.max_registrations}
              percent={seatPercent}
              className="pt-item mt-2.5"
            />
          )}

          <InstructionBox
            html={config.home_registration_instruction}
            compact
            className="mt-2.5"
          />

          <div style={stagger(5)} className="pt-item mt-4">
            <CTA canRegister={canRegister} seatsFull={seatsFull} expired={expired} regLink={regLink} />
            <LegalLinks />
          </div>
        </div>
      </div>
    </MobileShell>
  );
}

/* ================= SHARED ================= */


// tight: a little smaller than compact — only the PC card when instructions are shown
function FieldTile({ icon: IconComp, label, value, large = false, compact = false, tight = false }) {
  if (large) {
    return (
      <div>
        <div className={`${tight ? "mb-1 text-[9.5px]" : "mb-1.5 text-[10px]"} font-bold uppercase tracking-wide text-ink-soft`}>{label}</div>
        <div className={`flex items-start gap-2.5 rounded-xl border border-border bg-bg2 ${tight ? "px-3.5 py-2" : compact ? "px-4 py-3" : "px-4 py-3.5"}`}>
          <IconComp className={`mt-0.5 flex-none text-accent ${compact ? "h-4 w-4" : "h-5 w-5"}`} />
          <span className="whitespace-normal break-words text-[13px] font-bold leading-snug text-ink">
            {value}
          </span>
        </div>
      </div>
    );
  }
  return (
    <div>
      <div className={`${tight ? "mb-1 text-[9.5px]" : "mb-1.5 text-[10px]"} font-bold uppercase tracking-wide text-ink-soft`}>{label}</div>
      <div className={`flex items-center gap-2 rounded-xl border border-border bg-bg2 ${tight ? "px-3 py-1.5" : compact ? "px-3 py-2" : "px-3.5 py-3"}`}>
        <IconComp className="h-4 w-4 flex-none text-accent" />
        <span className={`truncate font-bold text-ink ${compact ? "text-xs" : "text-sm"}`}>{value}</span>
      </div>
    </div>
  );
}

function SeatBar({ remaining, total, percent, className = "", style }) {
  return (
    <div className={className} style={style}>
      <div className="mb-1.5 flex items-center justify-between text-[11px] font-semibold text-ink-soft">
        <span className="inline-flex items-center gap-1.5">
          <Icon.Seats className="h-3.5 w-3.5 text-accent" />
          আসন বাকি
        </span>
        <span className="text-ink">
          {remaining} / {total}
        </span>
      </div>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-border">
        <div className="h-full rounded-full bg-accent transition-[width] duration-500" style={{ width: `${percent}%` }} />
      </div>
    </div>
  );
}

function CTA({ canRegister, seatsFull, expired, regLink, compact = false }) {
  if (canRegister) {
    return (
      <TransitionLink
        to={regLink}
        direction="forward"
        className={`group flex w-full items-center justify-center gap-2 rounded-xl bg-accent px-6 text-sm font-bold text-white transition-colors hover:bg-accent-hover ${compact ? "py-2.5" : "py-3.5"}`}
      >
        রেজিস্ট্রেশন করুন
        <Icon.Arrow className="h-4 w-4 transition-transform group-hover:translate-x-1" />
      </TransitionLink>
    );
  }
  return (
    <button
      disabled
      className={`flex w-full cursor-not-allowed items-center justify-center gap-2 rounded-xl border border-border bg-bg2 px-6 text-sm font-bold text-muted ${compact ? "py-2.5" : "py-3.5"}`}
    >
      {seatsFull ? (
        <>
          <Icon.Ticket className="h-4 w-4" /> আসন পূর্ণ হয়ে গেছে
        </>
      ) : expired ? (
        <>
          <Icon.Lock className="h-4 w-4" /> রেজিস্ট্রেশন বন্ধ
        </>
      ) : (
        "রেজিস্ট্রেশন এখনো খোলা হয়নি"
      )}
    </button>
  );
}

/* the public pages in public/legal; a new tab keeps the program card open */
function LegalLinks() {
  return (
    <nav aria-label="গোপনীয়তা, নিরাপত্তা ও শর্তাবলি" className="mt-1.5 flex flex-wrap items-center justify-center text-xs font-semibold text-ink-soft">
      {[["privacy", "গোপনীয়তা"], ["security", "নিরাপত্তা"], ["terms", "শর্তাবলি"]].map(([page, label], i) => (
        <span key={page}>
          {i > 0 && <span aria-hidden="true">·</span>}
          <a href={`/legal/${page}.html`} target="_blank" rel="noopener" className="inline-block px-2 py-1.5 hover:text-accent hover:underline">{label}</a>
        </span>
      ))}
    </nav>
  );
}

function StatusScreen({ children }) {
  return (
    <div className="flex min-h-[100dvh] items-center justify-center p-6">
      <div className="pt-card w-full max-w-sm rounded-2xl border border-border bg-white px-6 py-12 text-center shadow-sm">
        {children}
      </div>
    </div>
  );
}

/*
 * Fixed-width "design" card (26rem) scaled via CSS transform to fit any
 * viewport (ResizeObserver + visualViewport). Because the scale factor is
 * derived from the SAME design width/height on every device, the card's
 * on-screen aspect ratio never changes — only its overall size does. This
 * is what keeps the mobile card visually identical (same proportions) on a
 * small phone and a large tablet.
 */
function MobileShell({ children }) {
  const cardRef = useRef(null);
  const [cardSize, setCardSize] = useState({ width: 416, height: 0 });
  const [viewport, setViewport] = useState({
    width: typeof window === "undefined" ? 448 : window.innerWidth,
    height: typeof window === "undefined" ? 900 : window.innerHeight,
  });

  useLayoutEffect(() => {
    const card = cardRef.current;
    if (!card) return undefined;

    const updateCardSize = () => {
      setCardSize({ width: card.offsetWidth, height: card.offsetHeight });
    };
    const updateViewport = () => {
      setViewport({ width: window.innerWidth, height: window.visualViewport?.height || window.innerHeight });
    };

    updateCardSize();
    updateViewport();

    const observer = new ResizeObserver(updateCardSize);
    observer.observe(card);
    window.addEventListener("resize", updateViewport);
    window.visualViewport?.addEventListener("resize", updateViewport);

    return () => {
      observer.disconnect();
      window.removeEventListener("resize", updateViewport);
      window.visualViewport?.removeEventListener("resize", updateViewport);
    };
  }, []);

  // Fit the card to the screen WIDTH only. (Fitting the height too shrank all
  // the text whenever the instructions were long; now the page just scrolls.)
  const availableWidth = Math.max(0, viewport.width - 16);
  const scale = Math.min(1, availableWidth / cardSize.width);
  const fitsHeight = cardSize.height * scale <= viewport.height - 16;

  return (
    <div className={`flex min-h-[100dvh] justify-center overflow-x-hidden overflow-y-auto p-2 ${fitsHeight ? "items-center" : "items-start"}`}>
      {/* the entrance animation sits on this un-scaled wrapper so it never fights the scale() below */}
      <div className="pt-card" style={{ width: cardSize.width * scale, height: cardSize.height ? cardSize.height * scale : "auto" }}>
        <div
          ref={cardRef}
          className="w-[26rem] overflow-hidden rounded-2xl border border-border bg-white shadow-sm"
          style={{ transform: `scale(${scale})`, transformOrigin: "top left" }}
        >
          {children}
        </div>
      </div>
    </div>
  );
}