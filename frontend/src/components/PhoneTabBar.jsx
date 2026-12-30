import { useEffect, useRef, useState } from "react";

const calm = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

// A phone page's sections in one sliding line (user, 30 Dec 2026): what does not fit stays hidden to the side. Tapping the
// last tab in sight slides it to the front, so the next ones come in; tapping the first one brings the earlier ones back.
// items: [{key, label, short, count, badge?, hint?}]; pill = the look of the PC tabs (কাজ page): white pill on a grey bar
export default function PhoneTabBar({ items, label, value, onChange, className = "", pill = false }) {
  const bar = useRef(null);
  const [more, setMore] = useState(false); // tabs hidden on the right: the edge fades, so it shows there is more
  const look = () => { const box = bar.current; if (box) setMore(box.scrollLeft + box.clientWidth < box.scrollWidth - 4); };
  function slide(button) {
    const box = bar.current;
    const seen = [...box.children].filter((b) => b.offsetLeft < box.scrollLeft + box.clientWidth - 8 && b.offsetLeft + b.offsetWidth > box.scrollLeft + 8);
    let left = null;
    if (button === seen[seen.length - 1]) left = button.offsetLeft;
    else if (button === seen[0]) left = button.offsetLeft + button.offsetWidth - box.clientWidth;
    if (left !== null) box.scrollTo({ left, behavior: calm() ? "auto" : "smooth" });
  }
  useEffect(look);
  // opened by a link, or by a button elsewhere on the page: the current tab must be in sight
  useEffect(() => {
    const box = bar.current;
    const on = box?.querySelector('[aria-current="page"]');
    if (on && (on.offsetLeft < box.scrollLeft || on.offsetLeft + on.offsetWidth > box.scrollLeft + box.clientWidth)) box.scrollTo({ left: on.offsetLeft });
  }, [value]);
  return (
    <nav ref={bar} aria-label={label} onScroll={look} style={more ? { maskImage: "linear-gradient(to right, #000 calc(100% - 48px), transparent)" } : undefined}
      className={`relative flex flex-shrink-0 overflow-x-auto overscroll-x-contain ${pill ? "gap-0.5 bg-slate-100 p-1" : "border-b border-[#E4E7EC] bg-white"} [scrollbar-width:none] [&::-webkit-scrollbar]:hidden md:hidden ${className}`}>
      {items.map((t) => {
        const on = t.key === value;
        return (
          <button key={t.key} type="button" aria-current={on ? "page" : undefined} onClick={(e) => { slide(e.currentTarget); onChange(t.key); }}
            className={`flex flex-shrink-0 items-center gap-1.5 whitespace-nowrap px-3.5 ${pill ? "h-[44px] rounded-full text-[14px] font-bold" : "h-[46px] border-b-2 text-[15px]"} focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#84ADFF] ${
              pill ? (on ? "bg-white text-indigo-600 shadow-sm" : "text-slate-600")
              : on ? "border-[#2554C7] font-bold text-[#101828]" : "border-transparent font-medium text-[#667085]"}`}>
            {t.short}
            {(pill || t.count > 0) && <span title={t.hint} className={pill ? `rounded-full px-1.5 py-1 text-[12px] leading-none ${on ? "bg-indigo-50 text-indigo-700" : "bg-white/70 text-slate-600"}` : "text-[13px] font-medium text-[#667085]"}>{t.badge || (t.count > 99 ? "99+" : t.count)}</span>}
          </button>
        );
      })}
    </nav>
  );
}
