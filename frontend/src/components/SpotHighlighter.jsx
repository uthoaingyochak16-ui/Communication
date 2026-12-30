import { useCallback, useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";

/** Precision for the AI (user, 19 Dec 2026: "kon page, kon line, kon parate acha ekdom specific vabe dekhiya diba").
 *  The AI opens a page with ?qf_find=<words shown on it>&qf_near=<section heading>. This finds those words once the
 *  page has drawn them (it waits up to 12 s for data), scrolls there, marks the words and the row / paragraph, and
 *  says exactly where: page › section › row N / paragraph N, line N. Nothing on the page is changed (an overlay and the
 *  CSS highlight only). Not found → it says so honestly. The AI panel and chat widget are never searched. */

const FIND = "qf_find";
const NEAR = "qf_near";
const WAIT_MS = 12000;
const SKIP = "[data-ai-panel], [data-spot-ui], script, style, noscript, [aria-hidden='true']";
const HEADINGS = "h1, h2, h3, h4, h5, [role='heading'], legend, summary, [data-section-title]";
const ROWS = "tr, li, [role='row'], [role='listitem'], [data-row]";
const BLOCKS = "p, li, td, th, dd, dt, blockquote, pre, label, h1, h2, h3, h4, h5, h6";

const tidy = (s) => (s || "").replace(/[\u200b-\u200d\ufeff]/g, "").replace(/\s+/g, " ").trim().toLowerCase();
const bn = (n) => String(n).replace(/\d/g, (d) => "০১২৩৪৫৬৭৮৯"[d]);

function visible(el) {
  if (!el || el.closest(SKIP)) return false;
  const r = el.getBoundingClientRect();
  if (r.width === 0 && r.height === 0) return false;
  const st = getComputedStyle(el);
  return st.visibility !== "hidden" && st.display !== "none";
}

/** Every place the words are shown: a text node (with the offset, so the words themselves can be marked), else the
 *  smallest element whose text holds them (words split over tags), else a form field's value. */
function findAll(want) {
  const out = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const raw = node.nodeValue || "";
    if (raw.length < want.length || !tidy(raw).includes(want) || !visible(node.parentElement)) continue;
    out.push({ el: node.parentElement, node, start: rawIndex(raw, want) });
  }
  if (out.length) return out;
  const all = document.body.querySelectorAll("*");
  for (const el of all) {
    const text = el.textContent || "";
    if (text.length > 4000 || !tidy(text).includes(want) || !visible(el)) continue;
    if ([...el.children].some((ch) => tidy(ch.textContent).includes(want))) continue; // a child holds it all
    out.push({ el });
  }
  if (out.length) return out;
  for (const el of document.body.querySelectorAll("input, textarea, select")) {
    if (tidy(el.value).includes(want) && visible(el)) out.push({ el });
  }
  return out;
}

/** the offset of `want` (tidied) inside the raw text: walk until the tidied prefix contains it */
function rawIndex(raw, want) {
  const low = raw.toLowerCase();
  const direct = low.indexOf(want);
  if (direct >= 0) return direct;
  for (let i = 0; i < raw.length; i += 1) if (tidy(raw.slice(i)).startsWith(want)) return i;
  return 0;
}

function headingFor(el) {
  let best = null;
  for (let a = el.parentElement; a && a !== document.body; a = a.parentElement) {
    const hs = [...a.querySelectorAll(HEADINGS)].filter((h) => h !== el && !h.contains(el) && !h.closest(SKIP)
      && (h.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING));
    if (hs.length) { best = hs[hs.length - 1]; break; }
  }
  return best ? (best.textContent || "").replace(/\s+/g, " ").trim().slice(0, 80) : "";
}

function pageTitle() {
  const h = document.querySelector("main h1, header h1, [data-page-title], h1");
  return ((h && h.textContent) || document.title || "").replace(/\s+/g, " ").trim().slice(0, 60);
}

/** row N (a table / list row), else paragraph N inside its section + line N inside the paragraph */
function placeOf(hit) {
  const row = hit.el.closest(ROWS);
  if (row && !row.closest(SKIP) && row.getBoundingClientRect().height < 260) {
    const peers = [...row.parentElement.children].filter((c) => c.matches(ROWS));
    const head = row.matches("tr") && row.closest("thead");
    return { box: row, where: head ? "টেবিলের শিরোনাম" : `সারি ${bn(peers.indexOf(row) + 1)}` };
  }
  const block = hit.el.closest(BLOCKS) || hit.el;
  const peers = block.parentElement ? [...block.parentElement.children].filter((c) => c.tagName === block.tagName) : [block];
  let line = 1;
  if (hit.node) {
    try {
      const range = document.createRange();
      range.setStart(block, 0);
      range.setEnd(hit.node, hit.start);
      const tops = new Set([...range.getClientRects()].filter((r) => r.width > 0).map((r) => Math.round(r.top)));
      line = Math.max(1, tops.size);
    } catch { /* keep 1 */ }
  }
  const para = peers.length > 1 ? `অনুচ্ছেদ ${bn(peers.indexOf(block) + 1)}, ` : "";
  return { box: block, where: `${para}লাইন ${bn(line)}` };
}

export default function SpotHighlighter() {
  const location = useLocation();
  const navigate = useNavigate();
  const [spot, setSpot] = useState(null); // {want, near, state: "looking"|"found"|"missing", ...}
  const boxRef = useRef(null);
  const rangeRef = useRef(null);

  // take the spot off the URL at once (a reload must not jump again), keep everything else
  useEffect(() => {
    const params = new URLSearchParams(location.search);
    const want = params.get(FIND);
    if (!want) return;
    const near = params.get(NEAR) || "";
    params.delete(FIND);
    params.delete(NEAR);
    const rest = params.toString();
    navigate(`${location.pathname}${rest ? `?${rest}` : ""}${location.hash}`, { replace: true, state: location.state });
    setSpot({ want: want.trim(), near, state: "looking", n: 0 });
  }, [location, navigate]);

  const clear = useCallback(() => {
    setSpot(null);
    boxRef.current = null;
    try { CSS.highlights?.delete("qf-spot"); } catch { /* old browser */ }
  }, []);

  // look until it is there (the page loads its data after opening)
  useEffect(() => {
    if (!spot || spot.state !== "looking") return undefined;
    const want = tidy(spot.want);
    const near = tidy(spot.near);
    let done = false;
    const look = () => {
      if (done) return;
      const hits = findAll(want);
      if (!hits.length) return;
      const ranked = near ? [...hits].sort((a, b) => Number(tidy(headingFor(b.el)).includes(near))
        - Number(tidy(headingFor(a.el)).includes(near))) : hits;
      const hit = ranked[spot.n % ranked.length];
      const { box, where } = placeOf(hit);
      done = true;
      boxRef.current = box;
      if (hit.node && window.Highlight && CSS.highlights) {
        try {
          const r = document.createRange();
          r.setStart(hit.node, hit.start);
          r.setEnd(hit.node, Math.min(hit.node.nodeValue.length, hit.start + spot.want.length));
          rangeRef.current = r;
          CSS.highlights.set("qf-spot", new window.Highlight(r));
        } catch { /* box only */ }
      }
      window.dispatchEvent(new Event("qf:spot-shown")); // a full-window AI panel steps aside
      const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
      setTimeout(() => box.isConnected && box.scrollIntoView({ block: "center", inline: "nearest", behavior: reduce ? "auto" : "smooth" }), 60);
      setSpot((s) => s && ({ ...s, state: "found", count: ranked.length,
        page: pageTitle(), section: headingFor(hit.el), where }));
    };
    const observer = new MutationObserver(() => look());
    observer.observe(document.body, { childList: true, subtree: true, characterData: true });
    const first = setTimeout(look, 250);
    const stop = setTimeout(() => {
      if (done) return;
      done = true;
      window.dispatchEvent(new Event("qf:spot-shown"));
      setSpot((s) => s && ({ ...s, state: "missing", page: pageTitle() }));
    }, WAIT_MS);
    return () => { done = true; observer.disconnect(); clearTimeout(first); clearTimeout(stop); };
  }, [spot]);

  // the ring follows the spot while the page scrolls / resizes; it fades after a while, the note stays
  const [ring, setRing] = useState(null);
  useEffect(() => {
    if (spot?.state !== "found") { setRing(null); return undefined; }
    let frame = 0;
    const follow = () => {
      const el = boxRef.current;
      if (el && el.isConnected) {
        const r = el.getBoundingClientRect();
        setRing((old) => (old && old.t === Math.round(r.top) && old.l === Math.round(r.left) && old.w === Math.round(r.width)
          ? old : { t: Math.round(r.top), l: Math.round(r.left), w: Math.round(r.width), h: Math.round(r.height) }));
      } else setRing(null);
      frame = requestAnimationFrame(follow);
    };
    frame = requestAnimationFrame(follow);
    return () => cancelAnimationFrame(frame);
  }, [spot]);

  // a new page (not the one with the spot) clears it
  const pathRef = useRef(location.pathname);
  useEffect(() => {
    if (pathRef.current === location.pathname) return;
    pathRef.current = location.pathname;
    if (!location.search.includes(`${FIND}=`) && spot && spot.state !== "looking") clear();
  }, [location.pathname, location.search, spot, clear]);

  useEffect(() => {
    if (!spot) return undefined;
    const key = (e) => { if (e.key === "Escape") clear(); };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [spot, clear]);

  if (!spot) return null;
  const again = () => boxRef.current?.scrollIntoView({ block: "center", behavior: "smooth" });
  const next = () => { try { CSS.highlights?.delete("qf-spot"); } catch { /* */ } setSpot((s) => ({ ...s, state: "looking", n: (s.n || 0) + 1 })); };
  return (
    <>
      <style>{`
::highlight(qf-spot) { background-color: #FDE272; color: #101828; }
@keyframes qf-spot-ring { 0% { box-shadow: 0 0 0 0 rgba(37,84,199,.45) } 70% { box-shadow: 0 0 0 10px rgba(37,84,199,0) } 100% { box-shadow: 0 0 0 0 rgba(37,84,199,0) } }
@keyframes qf-spot-in { from { opacity: 0; transform: translate(-50%, 8px) } to { opacity: 1; transform: translate(-50%, 0) } }
@media (prefers-reduced-motion: reduce) { .qf-spot-ring, .qf-spot-note { animation: none !important } }
`}</style>
      {ring && (
        <div data-spot-ui="" aria-hidden="true" className="qf-spot-ring pointer-events-none fixed z-[70] rounded-lg border-2 border-[#2554C7] bg-[#2554C7]/[0.06]"
          style={{ top: ring.t - 4, left: ring.l - 4, width: ring.w + 8, height: ring.h + 8, animation: "qf-spot-ring 1.4s ease-out 3" }} />
      )}
      <div data-spot-ui="" role="status" aria-live="polite"
        className="qf-spot-note fixed bottom-20 left-1/2 z-[75] flex w-[min(34rem,calc(100vw-1.5rem))] items-start gap-2.5 rounded-xl border border-[#D0D5DD] bg-white px-3 py-2.5 text-xs text-[#344054] shadow-xl md:bottom-6"
        style={{ transform: "translateX(-50%)", animation: "qf-spot-in .22s cubic-bezier(.16,1,.3,1) both" }}>
        <i className={`ti mt-0.5 text-[16px] ${spot.state === "missing" ? "ti-search-off text-[#B45309]" : spot.state === "found" ? "ti-target-arrow text-[#2554C7]" : "ti-loader-2 animate-spin text-[#98A2B3]"}`} aria-hidden="true" />
        <div className="min-w-0 flex-1">
          {spot.state === "looking" && <p>“{spot.want}” পেজে খুঁজছি…</p>}
          {spot.state === "missing" && (
            <p>এই পেজে “<b>{spot.want}</b>” খুঁজে পাইনি{spot.page ? ` (${spot.page})` : ""}। অন্য ট্যাবে বা ভাঁজ করা অংশে থাকতে পারে।</p>
          )}
          {spot.state === "found" && (
            <>
              <p className="font-semibold text-[#101828]">“{spot.want}” এখানে</p>
              <p className="mt-0.5 break-words text-[#475467]">
                {[spot.page, spot.section, spot.where].filter(Boolean).join(" › ")}
                {spot.count > 1 && <span className="text-[#98A2B3]"> · {bn(spot.count)} জায়গায় আছে ({bn((spot.n % spot.count) + 1)} নম্বর)</span>}
              </p>
            </>
          )}
        </div>
        {spot.state === "found" && spot.count > 1 && (
          <button type="button" onClick={next} className="rounded-md px-1.5 py-1 font-semibold text-[#2554C7] hover:bg-[#EEF4FF]">পরেরটি</button>
        )}
        {spot.state === "found" && (
          <button type="button" onClick={again} aria-label="আবার জায়গাটিতে যান" title="আবার জায়গাটিতে যান"
            className="rounded-md p-1 text-[#667085] hover:bg-[#F2F4F7]"><i className="ti ti-focus-2" aria-hidden="true" /></button>
        )}
        <button type="button" onClick={clear} aria-label="বন্ধ" title="বন্ধ (Esc)" className="rounded-md p-1 text-[#667085] hover:bg-[#F2F4F7]">
          <i className="ti ti-x" aria-hidden="true" />
        </button>
      </div>
    </>
  );
}
