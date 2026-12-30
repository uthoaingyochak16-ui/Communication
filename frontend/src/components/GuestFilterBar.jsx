import { useEffect, useMemo, useRef, useState } from "react";
import { getCustomerFilterFields } from "../api/guest.js";
import DateInput from "./DateInput.jsx";

const STORE_KEY = "qf_guest_filters_v2";

function readStore() {
  try { return JSON.parse(localStorage.getItem(STORE_KEY) || "null") || { keys: [], values: {} }; } catch { return { keys: [], values: {} }; }
}

/**
 * State of the guest list's "ফিল্টার" (ticked fields + their values).
 * Fields come from the server (বয়স, জন্ম তারিখ, স্টেজ, বাণীবাহক, পেশা,
 * এলাকা, বিবাহের তারিখ) with the stage / communicator lists ready-made.
 */
export function useGuestFilters(initial = {}) {
  const [fields, setFields] = useState([]);
  const [state, setState] = useState(() => {
    const saved = readStore();
    const keys = [...new Set([...(saved.keys || []), ...Object.keys(initial).filter((k) => initial[k])])];
    return { keys, values: { ...(saved.values || {}), ...initial } };
  });

  useEffect(() => {
    getCustomerFilterFields().then((res) => {
      const list = res.data || [];
      setFields(list);
      // a field that is no longer offered drops out of the saved selection
      const known = new Set(list.map((f) => f.key));
      setState((s) => ({ ...s, keys: s.keys.filter((k) => known.has(k)) }));
    }).catch(() => {});
  }, []);

  // A link from the AI widget can change only the query string while this page
  // component stays mounted. Apply that incoming filter set immediately rather
  // than keeping the filters from the previous visit.
  const initialSignature = JSON.stringify(initial || {});
  useEffect(() => {
    const incoming = initial && typeof initial === "object" ? initial : {};
    const values = Object.fromEntries(Object.entries(incoming).filter(([, value]) => String(value ?? "").trim()));
    if (!Object.keys(values).length) return;
    setState((current) => {
      const next = { keys: Object.keys(values), values };
      return JSON.stringify(current) === JSON.stringify(next) ? current : next;
    });
  }, [initialSignature]);

  useEffect(() => {
    try { localStorage.setItem(STORE_KEY, JSON.stringify(state)); } catch { /* storage blocked */ }
  }, [state]);

  const active = useMemo(
    () => Object.fromEntries(state.keys.map((k) => [k, String(state.values[k] ?? "").trim()]).filter(([, v]) => v)),
    [state],
  );

  return {
    fields,
    keys: state.keys,
    values: state.values,
    active,
    toggle: (key) => setState((s) => (s.keys.includes(key)
      ? { keys: s.keys.filter((k) => k !== key), values: Object.fromEntries(Object.entries(s.values).filter(([k]) => k !== key)) }
      : { ...s, keys: [...s.keys, key] })),
    setValue: (key, value) => setState((s) => ({ ...s, values: { ...s.values, [key]: value } })),
    clear: () => setState({ keys: [], values: {} }),
  };
}

/** The "ফিল্টার" button: a pop card with the field list (tick) and a box for
 *  each ticked field. A click anywhere outside the card closes it. */
export function FilterButton({ filters }) {
  const [open, setOpen] = useState(false);
  const [alignLeft, setAlignLeft] = useState(false);
  const boxRef = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const close = (e) => {
      if (boxRef.current?.contains(e.target)) return;
      if (e.target.closest?.("[data-autosuggest-list]")) return; // a type-ahead suggestion inside the card
      setOpen(false);
    };
    const onKey = (e) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", onKey); };
  }, [open]);
  const count = filters.keys.length;
  return (
    <div className="shrink-0 sm:relative" ref={boxRef}>
      <button type="button" onClick={() => {
          const rect = boxRef.current?.getBoundingClientRect();
          if (rect) setAlignLeft(rect.left + rect.width / 2 < window.innerWidth / 2);
          setOpen((v) => !v);
        }} aria-expanded={open} aria-haspopup="dialog" aria-label="ফিল্টার" title="ফিল্টার"
        className={`relative flex h-[38px] w-[38px] items-center justify-center rounded-lg border text-sm font-semibold transition ${count || open ? "border-blue-500 bg-blue-50 text-blue-700" : "border-slate-200 bg-white text-slate-700 hover:border-blue-300"}`}>
        {/* icon only (user, 18 Dec 2026); the count sits on the corner */}
        <i className="ti ti-adjustments-horizontal text-lg" aria-hidden="true" />
        {count > 0 && <span className="absolute -right-1.5 -top-1.5 rounded-full bg-blue-600 px-1.5 text-[10px] font-bold leading-4 text-white">{count}</span>}
      </button>
      {open && (
        <div role="dialog" aria-label="ফিল্টার"
          className={`absolute left-0 right-0 top-full z-50 mt-1 flex max-h-[75vh] flex-col overflow-hidden rounded-xl border border-slate-200 bg-white shadow-2xl sm:mt-2 sm:w-[380px] ${alignLeft ? "sm:left-0 sm:right-auto" : "sm:left-auto sm:right-0"}`}>
          <div className="flex items-center justify-between border-b border-slate-100 px-4 py-2.5">
            <span className="text-sm font-black text-slate-900">ফিল্টার</span>
            {count > 0 && (
              <button type="button" onClick={filters.clear} className="text-xs font-semibold text-rose-600 hover:underline">সব মুছুন</button>
            )}
          </div>
          <div className="overflow-y-auto px-4 py-3">
            {/* which fields — ticked ones get a box below */}
            <div className="flex flex-wrap gap-1.5">
              {filters.fields.map((f) => {
                const on = filters.keys.includes(f.key);
                return (
                  <label key={f.key}
                    className={`flex cursor-pointer select-none items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-semibold transition ${on ? "border-blue-500 bg-blue-50 text-blue-700" : "border-slate-200 bg-white text-slate-600 hover:border-blue-300"}`}>
                    <input type="checkbox" checked={on} onChange={() => filters.toggle(f.key)} className="h-3.5 w-3.5 accent-blue-600" />
                    {f.label}
                  </label>
                );
              })}
              {!filters.fields.length && <span className="py-2 text-xs text-slate-400">লোড হচ্ছে…</span>}
            </div>
            {count > 0 ? (
              <div className="mt-3 space-y-3 border-t border-slate-100 pt-3">
                <FilterBoxes filters={filters} />
              </div>
            ) : (
              <p className="mt-3 text-[11px] text-slate-400">উপরের যে ঘর দিয়ে খুঁজবেন সেটিতে টিক দিন।</p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

const boxInput = "h-[38px] w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none transition placeholder:text-slate-400 focus:border-blue-500 focus:ring-2 focus:ring-blue-50";

function AgeInput({ value, onChange }) {
  // stored as "20-30", "20+" or "0-30"
  const [from, to] = useMemo(() => {
    const v = String(value || "");
    if (v.endsWith("+")) return [v.slice(0, -1), ""];
    const m = v.match(/^(\d*)-(\d*)$/);
    return m ? [m[1] === "0" && m[2] ? "" : m[1], m[2]] : [v, ""];
  }, [value]);
  const emit = (f, t) => onChange(f && t ? `${f}-${t}` : f ? `${f}+` : t ? `0-${t}` : "");
  return (
    <div className="flex items-center gap-1.5">
      <input type="number" min="0" max="130" inputMode="numeric" value={from} placeholder="থেকে" onChange={(e) => emit(e.target.value, to)} className={boxInput} />
      <span className="text-slate-400">–</span>
      <input type="number" min="0" max="130" inputMode="numeric" value={to} placeholder="পর্যন্ত" onChange={(e) => emit(from, e.target.value)} className={boxInput} />
    </div>
  );
}

function DateRangeInput({ field, value, onChange }) {
  const [from = "", to = ""] = String(value || "").split("..");
  const annual = /^\d{2}-\d{2}$/.test(from) && /^\d{2}-\d{2}$/.test(to);
  const displayedFrom = annual && from ? `2024-${from}` : from;
  const displayedTo = annual && to ? `2024-${to}` : to;
  const update = (nextFrom, nextTo, annualMode = annual) => {
    const valueForServer = (date) => annualMode && date ? date.slice(5, 10) : date;
    onChange(`${valueForServer(nextFrom)}..${valueForServer(nextTo)}`);
  };
  return (
    <div className="space-y-2">
      <div className="flex gap-2">
        <label className="min-w-0 flex-1 text-[11px] text-slate-500">From<DateInput aria-label={`${field.label} from`} value={displayedFrom} max={displayedTo || undefined} onChange={(e) => update(e.target.value, displayedTo)} className={boxInput} /></label>
        <label className="min-w-0 flex-1 text-[11px] text-slate-500">To<DateInput aria-label={`${field.label} to`} value={displayedTo} min={displayedFrom || undefined} onChange={(e) => update(displayedFrom, e.target.value)} className={boxInput} /></label>
      </div>
      <label className="flex cursor-pointer items-center gap-2 text-[11px] font-medium text-slate-600">
        <input type="checkbox" checked={annual} onChange={(e) => update(displayedFrom, displayedTo, e.target.checked)} className="h-3.5 w-3.5 accent-blue-600" />
        Match every year (ignore year)
      </label>
      {annual && <p className="text-[10px] leading-4 text-slate-400">Example: 4 March to 8 October finds birthdays or anniversaries in every year.</p>}
    </div>
  );
}

/** One clear box per ticked field (inside the filter card). */
export function FilterBoxes({ filters }) {
  if (!filters.keys.length) return null;
  const byKey = Object.fromEntries(filters.fields.map((f) => [f.key, f]));
  return (
    <div className="space-y-3">
      {filters.keys.map((key) => {
        const field = byKey[key];
        if (!field) return null;
        const value = filters.values[key] ?? "";
        const set = (v) => filters.setValue(key, v);
        return (
          <div key={key} className="min-w-0">
            <div className="mb-1 flex items-center justify-between gap-2">
              <span className="text-xs font-bold text-slate-600">{field.label}</span>
              <button type="button" onClick={() => filters.toggle(key)} aria-label={`${field.label} ফিল্টার সরান`}
                className="rounded-full p-0.5 text-slate-400 hover:bg-slate-100 hover:text-rose-600">
                <i className="ti ti-x text-xs" aria-hidden="true" />
              </button>
            </div>
            {field.type === "number" ? (
              <AgeInput value={value} onChange={set} />
            ) : field.type === "date" ? (
              <DateRangeInput field={field} value={value} onChange={set} />
            ) : false && field.type === "date" ? (
              <div className="flex gap-2">
                <label className="min-w-0 flex-1 text-[11px] text-slate-500">থেকে<DateInput aria-label={`${field.label} থেকে`} value={String(value).split("..")[0]} max={String(value).includes("..") ? String(value).split("..")[1] || undefined : undefined} onChange={(e) => set(`${e.target.value}..${String(value).includes("..") ? String(value).split("..")[1] : value}`)} className={boxInput} /></label>
                <label className="min-w-0 flex-1 text-[11px] text-slate-500">পর্যন্ত<DateInput aria-label={`${field.label} পর্যন্ত`} value={String(value).includes("..") ? String(value).split("..")[1] : value} min={String(value).split("..")[0] || undefined} onChange={(e) => set(`${String(value).split("..")[0]}..${e.target.value}`)} className={boxInput} /></label>
              </div>
            ) : field.type === "select" ? (
              <select value={value} onChange={(e) => set(e.target.value)} className={boxInput}>
                <option value="">সব</option>
                {(field.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
              </select>
            ) : (
              <input value={value} onChange={(e) => set(e.target.value)} placeholder={`${field.label} লিখুন…`} className={boxInput}
                data-suggest={key === "profession" ? "profession" : key === "location" ? "location" : undefined} />
            )}
          </div>
        );
      })}
    </div>
  );
}
