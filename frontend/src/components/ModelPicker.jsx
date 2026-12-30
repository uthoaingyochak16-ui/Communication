import { useEffect, useMemo, useRef, useState } from "react";
import { TIER } from "./modelTiers.js";

/**
 * The model chip of a chat composer (AI চ্যাট, Hermes chat): shows the chosen model; opens a menu ABOVE the chip:
 *   - a search box (type to find any model of any provider at once),
 *   - otherwise the providers ("Gemini ›", "Claude ›" …); a click opens that provider's models, "‹" goes back.
 * Props:
 *   groups   [{ key_id, provider, label, models: [{ id, name?, note? }] }] — only what this person may use
 *   value    { key_id, model } | null
 *   onChange ({ key_id, model, label }) => void
 *   disabled boolean (shows the chip read-only, e.g. Hermes for a non-Super-Admin)
 *   placeholder text when nothing is chosen
 */
function ModelLine({ m, sub }) {
  const t = TIER[m.tier];
  return (
    <span className="min-w-0 flex-1">
      <span className="flex items-center gap-1.5">
        <span className="truncate">{m.name || m.id}</span>
        {t && <span className={`inline-flex shrink-0 items-center gap-0.5 rounded px-1 py-px text-[10px] font-semibold ${t.tone}`}><i className={`ti ${t.icon}`} aria-hidden="true" />{t.label}</span>}
      </span>
      {sub && <span className="block truncate text-xs text-[#667085]">{sub}</span>}
      {m.note && <span className="block text-[11px] leading-4 text-[#667085]">{m.note}</span>}
    </span>
  );
}

export default function ModelPicker({ groups = [], value, onChange, disabled = false, placeholder = "মডেল বাছুন", align = "right", placement = "above", compact = false }) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [group, setGroup] = useState(null); // key_id of the open provider
  const box = useRef(null);
  const search = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    const onDoc = (e) => { if (box.current && !box.current.contains(e.target)) setOpen(false); };
    const onKey = (e) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", onDoc);
    document.addEventListener("keydown", onKey);
    setTimeout(() => search.current?.focus(), 0);
    return () => { document.removeEventListener("mousedown", onDoc); document.removeEventListener("keydown", onKey); };
  }, [open]);

  const current = useMemo(() => {
    const g = groups.find((x) => x.key_id === value?.key_id);
    const m = g?.models.find((x) => x.id === value?.model);
    return g && m ? { name: m.name || m.id, provider: g.label } : null;
  }, [groups, value]);

  const found = useMemo(() => {
    const t = q.trim().toLowerCase();
    if (!t) return [];
    const out = [];
    for (const g of groups) {
      for (const m of g.models) {
        const name = m.name || m.id;
        if (name.toLowerCase().includes(t) || m.id.toLowerCase().includes(t) || g.label.toLowerCase().includes(t)) out.push({ g, m });
      }
    }
    return out.slice(0, 60);
  }, [q, groups]);

  function pick(g, m) {
    onChange?.({ key_id: g.key_id, model: m.id, label: m.name || m.id });
    setOpen(false); setQ(""); setGroup(null);
  }
  const openGroup = groups.find((g) => g.key_id === group);
  const isOn = (g, m) => value?.key_id === g.key_id && value?.model === m.id;
  const row = "flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm text-[#101828] hover:bg-[#F2F4F7] focus-visible:bg-[#F2F4F7] focus-visible:outline-none";

  return (
    <div className="relative" ref={box}>
      <button type="button" disabled={disabled} onClick={() => setOpen((o) => !o)} aria-haspopup="menu" aria-expanded={open}
        title={current ? `${current.provider} · ${current.name}` : placeholder}
        className={`inline-flex ${compact ? "h-8 max-w-[11rem] text-xs" : "h-9 max-w-[16rem] text-sm"} items-center gap-1.5 rounded-lg px-2.5 text-[#101828] hover:bg-[#F2F4F7] disabled:cursor-default disabled:hover:bg-transparent`}>
        <span className="truncate font-medium">{current ? current.name : placeholder}</span>
        {current && !compact && <span className="hidden truncate text-[#667085] sm:inline">{current.provider}</span>}
        {!disabled && <i className="ti ti-chevron-down text-[#98A2B3]" aria-hidden="true" />}
      </button>
      {open && (
        <div role="menu" className={`absolute ${placement === "below" ? "top-full mt-2" : "bottom-full mb-2"} z-50 w-[min(22rem,calc(100vw-2rem))] overflow-hidden rounded-xl border border-[#E4E7EC] bg-white shadow-xl ${align === "left" ? "left-0" : "right-0"}`}>
          <div className="flex items-center gap-2 border-b border-[#F2F4F7] px-3 py-2">
            <i className="ti ti-search text-[#98A2B3]" aria-hidden="true" />
            <input ref={search} value={q} onChange={(e) => setQ(e.target.value)} placeholder="মডেল খুঁজুন…" aria-label="মডেল খুঁজুন"
              className="h-8 min-w-0 flex-1 bg-transparent text-sm text-[#101828] outline-none placeholder:text-[#98A2B3]" />
          </div>
          <div className="max-h-80 overflow-y-auto p-1">
            {q.trim() ? (
              found.length ? found.map(({ g, m }) => (
                <button key={`${g.key_id}:${m.id}`} type="button" role="menuitem" className={row} onClick={() => pick(g, m)}>
                  <ModelLine m={m} sub={g.label} />
                  {isOn(g, m) && <i className="ti ti-check text-[#2554C7]" aria-hidden="true" />}
                </button>
              )) : <p className="px-3 py-4 text-center text-sm text-[#667085]">কোনো মডেল পাওয়া যায়নি</p>
            ) : openGroup ? (
              <>
                <button type="button" className={`${row} text-[#475467]`} onClick={() => setGroup(null)}>
                  <i className="ti ti-chevron-left" aria-hidden="true" /><span className="font-semibold">{openGroup.label}</span>
                </button>
                {openGroup.models.map((m) => (
                  <button key={m.id} type="button" role="menuitem" className={row} onClick={() => pick(openGroup, m)}>
                    <ModelLine m={m} />
                    {isOn(openGroup, m) && <i className="ti ti-check text-[#2554C7]" aria-hidden="true" />}
                  </button>
                ))}
                {!openGroup.models.length && <p className="px-3 py-4 text-center text-sm text-[#667085]">এই কী-তে ব্যবহারযোগ্য মডেল নেই</p>}
              </>
            ) : groups.length ? groups.map((g) => (
              <button key={g.key_id} type="button" className={row} onClick={() => setGroup(g.key_id)} aria-haspopup="menu">
                <span className="min-w-0 flex-1"><span className="block truncate font-medium">{g.label}</span><span className="block truncate text-xs text-[#667085]">{g.models.length}টি মডেল</span></span>
                {value?.key_id === g.key_id && <span className="h-1.5 w-1.5 rounded-full bg-[#2554C7]" aria-label="এখান থেকে বাছা" />}
                <i className="ti ti-chevron-right text-[#98A2B3]" aria-hidden="true" />
              </button>
            )) : <p className="px-3 py-4 text-center text-sm text-[#667085]">ব্যবহারের অনুমতি আছে এমন মডেল নেই</p>}
          </div>
        </div>
      )}
    </div>
  );
}
