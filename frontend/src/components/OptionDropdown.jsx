import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

/**
 * A dropdown that looks like the form's other selects (the stage select) and opens a Google-Sheets-like list:
 * a search box on top, the chosen one bold, "নির্বাচন করুন" to clear. Who may edit the list gets a ✎ at the bottom:
 * one option per line, saved for everyone. Only list values can be picked; a value already saved that is no longer in
 * the list is still shown as it is.
 *
 *   <OptionDropdown label="সমস্যা" value={v} onChange={setV} options={list} buttonClass={input}
 *     canEdit onSaveOptions={(next) => save(next)} />
 */
export default function OptionDropdown({ label, value, onChange, options = [], placeholder = "নির্বাচন করুন", canEdit = false,
  onSaveOptions, editOptions = null, editNote = "", allowClear = true, className = "", buttonClass = "", disabled = false }) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(-1);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [pos, setPos] = useState(null);
  const boxRef = useRef(null);
  const popRef = useRef(null);
  const buttonRef = useRef(null);
  const listId = useId();

  const typed = query.trim().toLowerCase();
  const shown = typed ? options.filter((o) => o.toLowerCase().includes(typed)) : options;

  function place() {
    const r = boxRef.current?.getBoundingClientRect();
    if (!r) return;
    const below = window.innerHeight - r.bottom;
    const up = below < 300 && r.top > below; // not enough room under the box: open above it
    setPos({ left: r.left, width: Math.max(r.width, 220), ...(up ? { bottom: window.innerHeight - r.top + 4 } : { top: r.bottom + 4 }) });
  }
  function openList() {
    if (disabled) return;
    place();
    setOpen(true);
    setQuery("");
    setActive(Math.max(0, options.indexOf(value)));
  }
  function close(focusButton = false) {
    setOpen(false);
    setEditing(false);
    setError("");
    setQuery("");
    if (focusButton) buttonRef.current?.focus();
  }
  function pick(option) {
    onChange(option);
    close(true);
  }

  useLayoutEffect(() => {
    if (!open) return undefined;
    const onMove = (e) => { if (!popRef.current?.contains(e.target)) place(); };
    window.addEventListener("resize", onMove);
    window.addEventListener("scroll", onMove, true);
    return () => { window.removeEventListener("resize", onMove); window.removeEventListener("scroll", onMove, true); };
  }, [open]);
  useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => {
      if (!boxRef.current?.contains(e.target) && !popRef.current?.contains(e.target)) close();
    };
    // capture: Escape closes only this list, not the card / dialog around the form
    const onKey = (e) => { if (e.key === "Escape") { e.stopPropagation(); close(true); } };
    document.addEventListener("mousedown", onDown);
    window.addEventListener("keydown", onKey, true);
    return () => { document.removeEventListener("mousedown", onDown); window.removeEventListener("keydown", onKey, true); };
  }, [open]);

  function onButtonKey(e) {
    if (!open && ["ArrowDown", "ArrowUp", "Enter", " "].includes(e.key)) { e.preventDefault(); openList(); }
  }
  function onSearchKey(e) {
    if (e.key === "ArrowDown") { e.preventDefault(); setActive((i) => Math.min(shown.length - 1, i + 1)); }
    if (e.key === "ArrowUp") { e.preventDefault(); setActive((i) => Math.max(0, i - 1)); }
    if (e.key === "Enter") { e.preventDefault(); if (shown[active] !== undefined) pick(shown[active]); }
    if (e.key === "Tab") close();
  }

  async function saveList() {
    setSaving(true);
    setError("");
    try {
      await onSaveOptions(draft.split("\n").map((line) => line.trim()).filter(Boolean));
      setEditing(false);
    } catch (err) {
      setError(err?.response?.data?.detail || "তালিকা সংরক্ষণ করা যায়নি।");
    } finally {
      setSaving(false);
    }
  }

  const look = buttonClass || "w-full rounded-md border border-slate-300 bg-white px-2 py-1 text-[12px] outline-none focus:border-indigo-500";
  return (
    <div ref={boxRef} className={`relative ${className}`}>
      {/* closed: looks like the form's <select> (same box, value on the left, ⌄ on the right) */}
      <button
        ref={buttonRef}
        type="button"
        role="combobox"
        aria-label={label}
        aria-expanded={open}
        aria-controls={listId}
        aria-haspopup="listbox"
        disabled={disabled}
        onClick={() => (open ? close() : openList())}
        onKeyDown={onButtonKey}
        className={`${look} flex items-center justify-between gap-1 text-left disabled:cursor-not-allowed disabled:opacity-70`}
      >
        <span className="min-w-0 truncate text-slate-900">{value || placeholder}</span>
        <svg aria-hidden="true" viewBox="0 0 16 16" className="h-3.5 w-3.5 flex-shrink-0 text-slate-700">
          <path d="M4 6l4 4 4-4" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </button>

      {open && pos && createPortal(
        <div ref={popRef} style={{ position: "fixed", left: pos.left, width: pos.width, top: pos.top, bottom: pos.bottom }}
          className="z-[300] overflow-hidden rounded-md border border-slate-200 bg-white py-1 shadow-xl">
          {editing ? (
            <div className="p-2">
              <label className="block text-[11px] font-bold text-slate-700">{label}: প্রতি লাইনে একটি অপশন
                <textarea autoFocus rows={Math.min(12, Math.max(5, draft.split("\n").length + 1))} value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 p-1.5 text-[12px] font-normal outline-none focus:border-indigo-500" />
              </label>
              <p className="text-[10px] text-slate-500">সবার ফর্মে বদলাবে। আগে যা দেওয়া আছে তা থাকবে।{editNote ? ` ${editNote}` : ""}</p>
              {error && <p role="alert" className="mt-1 rounded bg-rose-50 px-1.5 py-1 text-[11px] text-rose-700">{error}</p>}
              <div className="mt-1.5 flex justify-end gap-1.5">
                <button type="button" onClick={() => { setEditing(false); setError(""); }} disabled={saving}
                  className="rounded border border-slate-300 px-2 py-0.5 text-[11px] font-bold text-slate-600">বাতিল</button>
                <button type="button" onClick={saveList} disabled={saving}
                  className="rounded bg-indigo-600 px-2 py-0.5 text-[11px] font-bold text-white disabled:opacity-50">{saving ? "রাখা হচ্ছে…" : "তালিকা রাখুন"}</button>
              </div>
            </div>
          ) : (
            <>
              {options.length > 6 && (
                <div className="px-2 pb-1">
                  <input autoFocus value={query} onChange={(e) => { setQuery(e.target.value); setActive(0); }} onKeyDown={onSearchKey}
                    aria-label={`${label} খুঁজুন`} placeholder="খুঁজুন…" aria-controls={listId}
                    className="w-full rounded border border-slate-300 px-2 py-1 text-[12px] outline-none focus:border-indigo-500" />
                </div>
              )}
              <ul id={listId} role="listbox" aria-label={label} tabIndex={-1} className="max-h-64 overflow-y-auto outline-none"
                onKeyDown={onSearchKey} ref={(el) => { if (el && options.length <= 6 && open && !editing) el.focus(); }}>
                {!typed && allowClear && (
                  <li role="option" aria-selected={!value} onMouseDown={(e) => e.preventDefault()} onClick={() => pick("")}
                    className="cursor-pointer px-3 py-1.5 text-[13px] text-slate-500 hover:bg-slate-100">{placeholder}</li>
                )}
                {shown.length === 0 && <li className="px-3 py-2 text-[12px] text-slate-400">{options.length ? "মিলছে না" : "তালিকা খালি"}</li>}
                {shown.map((option, i) => (
                  <li key={option} role="option" aria-selected={option === value}
                    onMouseDown={(e) => e.preventDefault()} onClick={() => pick(option)} onMouseEnter={() => setActive(i)}
                    className={`cursor-pointer px-3 py-1.5 text-[13px] ${i === active ? "bg-slate-100" : ""} ${option === value ? "font-bold text-slate-900" : "text-slate-700"}`}>
                    {option}
                  </li>
                ))}
              </ul>
              {canEdit && onSaveOptions && (
                <div className="mt-1 flex justify-end border-t border-slate-200 px-2 pt-1">
                  <button type="button" title="তালিকা সম্পাদনা" aria-label={`${label} তালিকা সম্পাদনা`}
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => { setDraft((editOptions || options).join("\n")); setEditing(true); }}
                    className="rounded p-1 text-slate-500 hover:bg-slate-100 hover:text-slate-800">
                    <i className="ti ti-pencil text-base" aria-hidden="true" />
                  </button>
                </div>
              )}
            </>
          )}
        </div>,
        document.body,
      )}
    </div>
  );
}
