import { useEffect, useState } from "react";

// A date picked with three lists — দিন · মাস · বছর — instead of the browser's own calendar. The browser calendar looks
// different in every browser (Messenger / Facebook's in-app browser opens an Android calendar years away) and a birth
// date needs many taps back; three lists look the same everywhere and a year is one pick. The value is "YYYY-MM-DD"
// (like <input type="date">), or "" until all three are chosen.

const MONTHS = ["জানুয়ারি", "ফেব্রুয়ারি", "মার্চ", "এপ্রিল", "মে", "জুন", "জুলাই", "আগস্ট", "সেপ্টেম্বর", "অক্টোবর", "নভেম্বর", "ডিসেম্বর"];
const bn = (n) => String(n).replace(/\d/g, (d) => "০১২৩৪৫৬৭৮৯"[d]);
const pad = (n) => String(n).padStart(2, "0");

function split(value) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value || "");
  return m ? { y: m[1], m: String(Number(m[2])), d: String(Number(m[3])) } : { y: "", m: "", d: "" };
}

export default function DateSelect({ value, onChange, required = false, birth = false, className = "", invalid = false, id }) {
  const [parts, setParts] = useState(() => split(value));
  // a value set from outside (a saved draft, a reset) shows; a half-picked date stays while the person picks
  useEffect(() => {
    if (value) setParts(split(value));
    else setParts((p) => (p.y && p.m && p.d ? { y: "", m: "", d: "" } : p));
  }, [value]);

  const thisYear = new Date().getFullYear();
  const top = birth ? thisYear : thisYear + 2;
  const years = Array.from({ length: top - (thisYear - 100) + 1 }, (_, i) => top - i);
  const days = parts.y && parts.m ? new Date(Number(parts.y), Number(parts.m), 0).getDate() : 31;

  function set(key, v) {
    const next = { ...parts, [key]: v };
    if (next.d && next.y && next.m && Number(next.d) > new Date(Number(next.y), Number(next.m), 0).getDate()) next.d = "";
    setParts(next);
    onChange(next.y && next.m && next.d ? `${next.y}-${pad(next.m)}-${pad(next.d)}` : "");
  }

  const box = `${className} min-w-0 px-2`;
  const partial = (parts.y || parts.m || parts.d) && !(parts.y && parts.m && parts.d);
  return (
    <div>
      <div className="grid grid-cols-[1fr_1.6fr_1.3fr] gap-2" role="group" aria-invalid={invalid || undefined}>
        <select id={id} aria-label="দিন" className={box} value={parts.d} required={required} onChange={(e) => set("d", e.target.value)}>
          <option value="">দিন</option>
          {Array.from({ length: days }, (_, i) => i + 1).map((d) => <option key={d} value={String(d)}>{bn(d)}</option>)}
        </select>
        <select aria-label="মাস" className={box} value={parts.m} required={required} onChange={(e) => set("m", e.target.value)}>
          <option value="">মাস</option>
          {MONTHS.map((name, i) => <option key={name} value={String(i + 1)}>{name}</option>)}
        </select>
        <select aria-label="বছর" className={box} value={parts.y} required={required} onChange={(e) => set("y", e.target.value)}>
          <option value="">বছর</option>
          {years.map((y) => <option key={y} value={String(y)}>{bn(y)}</option>)}
        </select>
      </div>
      {partial && <span className="mt-1 block text-[11px] text-amber-600">দিন, মাস ও বছর — তিনটিই বেছে নিন</span>}
    </div>
  );
}
