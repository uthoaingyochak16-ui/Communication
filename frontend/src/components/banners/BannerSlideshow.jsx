import { useCallback, useEffect, useRef, useState } from "react";
import { getBannerDisplay, listActiveBanners } from "../../api/guest.js";
import { useRealtimeRefresh } from "../../realtime/RealtimeContext.jsx";
import BannerCard from "./BannerCard.jsx";

/** PC front page: the banners one at a time — slides every 6 s, pauses on hover. */
export default function BannerSlideshow({ className = "" }) {
  const [banners, setBanners] = useState([]);
  const [index, setIndex] = useState(0);
  const [hover, setHover] = useState(false);
  const [interval, setIntervalSec] = useState(6);
  const timer = useRef(null);

  const load = useCallback(() => {
    listActiveBanners().then((r) => setBanners(Array.isArray(r.data) ? r.data : [])).catch(() => {});
  }, []);
  useEffect(load, [load]);
  useEffect(() => { getBannerDisplay().then((r) => setIntervalSec(r.data.interval || 6)).catch(() => {}); }, []);
  useRealtimeRefresh(["banners", "projects", "app_settings"], () => {
    load();
    getBannerDisplay().then((r) => setIntervalSec(r.data.interval || 6)).catch(() => {});
  });

  const count = banners.length;
  const go = useCallback((i) => setIndex(((i % count) + count) % count), [count]);
  useEffect(() => { if (index >= count) setIndex(0); }, [count, index]);
  useEffect(() => {
    if (count < 2 || hover) return undefined;
    timer.current = setTimeout(() => go(index + 1), interval * 1000);
    return () => clearTimeout(timer.current);
  }, [index, count, hover, go, interval]);

  if (!count) return null;
  return (
    <section className={`group relative ${className}`} onMouseEnter={() => setHover(true)} onMouseLeave={() => setHover(false)} aria-roledescription="carousel" aria-label="ব্যানার">
      <style>{`@keyframes bs-in { from { opacity: 0; transform: translateX(18px) } to { opacity: 1; transform: none } } .bs-in { animation: bs-in .45s cubic-bezier(.2,.8,.2,1) both } @media (prefers-reduced-motion: reduce) { .bs-in { animation: none } }`}</style>
      <div className="overflow-hidden rounded-2xl shadow-[0_8px_24px_rgba(16,24,40,.10)]">
        <BannerCard key={banners[index]?.id ?? index} banner={banners[index]} size="wide" className="bs-in" />
      </div>
      {count > 1 && (
        <>
          <button type="button" onClick={() => go(index - 1)} aria-label="আগের ব্যানার"
            className="absolute left-2 top-1/2 flex h-8 w-8 -translate-y-1/2 items-center justify-center rounded-full bg-white/80 text-[#101828] opacity-0 shadow transition hover:bg-white group-hover:opacity-100">
            <i className="ti ti-chevron-left" aria-hidden="true" />
          </button>
          <button type="button" onClick={() => go(index + 1)} aria-label="পরের ব্যানার"
            className="absolute right-2 top-1/2 flex h-8 w-8 -translate-y-1/2 items-center justify-center rounded-full bg-white/80 text-[#101828] opacity-0 shadow transition hover:bg-white group-hover:opacity-100">
            <i className="ti ti-chevron-right" aria-hidden="true" />
          </button>
          <div className="absolute bottom-2 right-4 flex items-center gap-1.5">
            {banners.map((b, i) => (
              <button key={b.id ?? i} type="button" onClick={() => go(i)} aria-label={`ব্যানার ${i + 1}`}
                className={`h-1.5 rounded-full transition-all ${i === index ? "w-5 bg-white" : "w-1.5 bg-white/50 hover:bg-white/80"}`} />
            ))}
          </div>
        </>
      )}
    </section>
  );
}
