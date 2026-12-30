import { useState } from "react";
import DateInput from "./DateInput.jsx";

export default function PeriodRangeFilter({ onChange, className = "", hideClear = false, initialFrom = "", initialTo = "" }) {
  const [from, setFrom] = useState(initialFrom || "");
  const [to, setTo] = useState(initialTo || "");
  const emit = (dateFrom, dateTo) => onChange?.({ period: "daily", dateFrom, dateTo });
  const box = "min-w-0 w-full rounded-lg border border-slate-200 bg-white px-2 py-2 text-xs outline-none focus:border-blue-500";
  return <div className={`flex flex-wrap items-end gap-2 ${className}`}>
    <label className="min-w-0 flex-1 text-[11px] text-slate-600">থেকে
      <DateInput aria-label="শুরুর তারিখ" max={to || undefined} value={from} onChange={(e) => { setFrom(e.target.value); emit(e.target.value, to); }} className={box} />
    </label>
    <label className="min-w-0 flex-1 text-[11px] text-slate-600">পর্যন্ত
      <DateInput aria-label="শেষের তারিখ" min={from || undefined} value={to} onChange={(e) => { setTo(e.target.value); emit(from, e.target.value); }} className={box} />
    </label>
    {!hideClear && (from || to) && <button type="button" onClick={() => { setFrom(""); setTo(""); emit("", ""); }} className="rounded-lg border border-slate-200 px-3 py-2 text-xs text-slate-500">মুছুন</button>}
  </div>;
}
