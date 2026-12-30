import { useEffect, useMemo, useRef, useState } from "react";
import ProfileAvatar from "./ProfileAvatar.jsx";

/**
 * Searchable user chooser that shows each person's photo (a native <select> cannot).
 * The list opens inline (no floating layer), so it works inside scrolling modals and on phones.
 *
 *   <UserPicker users={people} value={id} onChange={setId} placeholder="User নির্বাচন…" />
 */
export default function UserPicker({ users, value, onChange, placeholder = "ইউজার নির্বাচন করুন…", disabled = false, label = "ইউজার" }) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const rootRef = useRef(null);
  const selected = users.find((u) => u.id === value) || null;

  useEffect(() => {
    if (!open) return undefined;
    const close = (event) => {
      if (rootRef.current && !rootRef.current.contains(event.target)) setOpen(false);
    };
    const esc = (event) => event.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return users;
    return users.filter((u) => [u.name, u.username, u.designation].some((v) => (v || "").toLowerCase().includes(q)));
  }, [users, query]);

  return (
    <div ref={rootRef} className="w-full min-w-0">
      <button
        type="button"
        disabled={disabled}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={label}
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center gap-2.5 rounded-lg border border-[#D0D5DD] bg-white px-3 py-2 text-left text-sm outline-none transition hover:border-[#84ADFF] focus:border-[#2554C7] focus:ring-2 focus:ring-[#EEF4FF] disabled:bg-[#F9FAFB]"
      >
        {selected ? (
          <>
            <ProfileAvatar name={selected.name} imageUrl={selected.profile_image_url} className="h-7 w-7" fallbackClassName="bg-[#2554C7]" />
            <span className="min-w-0 flex-1">
              <span className="block truncate font-semibold text-[#101828]">{selected.name}</span>
              <span className="block truncate text-[11px] text-[#667085]">{selected.designation || `@${selected.username}`}</span>
            </span>
          </>
        ) : (
          <span className="flex-1 truncate text-[#98A2B3]">{placeholder}</span>
        )}
        <svg viewBox="0 0 20 20" className={`h-4 w-4 flex-shrink-0 text-[#667085] transition ${open ? "rotate-180" : ""}`} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
          <path d="m5 8 5 5 5-5" />
        </svg>
      </button>

      {open && (
        <div className="mt-1.5 overflow-hidden rounded-xl border border-[#E4E7EC] bg-white shadow-sm">
          <div className="border-b border-[#F2F4F7] p-2">
            <input
              autoFocus
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="নাম বা ইউজারনেম দিয়ে খুঁজুন…"
              className="w-full rounded-lg border border-[#E4E7EC] px-3 py-1.5 text-sm outline-none focus:border-[#2554C7]"
            />
          </div>
          <ul role="listbox" className="max-h-60 overflow-y-auto py-1">
            {filtered.length === 0 && <li className="px-3 py-4 text-center text-xs text-[#98A2B3]">কাউকে পাওয়া যায়নি।</li>}
            {filtered.map((u) => (
              <li key={u.id} role="option" aria-selected={u.id === value}>
                <button
                  type="button"
                  onClick={() => {
                    onChange(u.id);
                    setOpen(false);
                    setQuery("");
                  }}
                  className={`flex w-full items-center gap-2.5 px-3 py-2 text-left hover:bg-[#F5F8FF] ${u.id === value ? "bg-[#EEF4FF]" : ""}`}
                >
                  <ProfileAvatar name={u.name} imageUrl={u.profile_image_url} className="h-9 w-9" fallbackClassName="bg-[#2554C7]" />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-semibold text-[#101828]">{u.name}</span>
                    <span className="block truncate text-[11px] text-[#667085]">
                      @{u.username}
                      {u.designation ? ` · ${u.designation}` : ""}
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
