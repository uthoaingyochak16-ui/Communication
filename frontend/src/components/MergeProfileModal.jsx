import { useEffect, useState } from "react";
import { listCustomers, mergeCustomer } from "../api/guest.js";
import useDebounced from "../hooks/useDebounced.js";

/**
 * "প্রোফাইল মার্জ": find the other profile of the same person and merge it
 * into this one. Everything of the other profile (numbers, e-mails, programs,
 * leads, follow-ups, calls) moves here and the other profile is removed.
 */
export default function MergeProfileModal({ guest, onClose, onMerged }) {
  const [q, setQ] = useState("");
  const term = useDebounced(q.trim(), 250);
  const [results, setResults] = useState([]);
  const [picked, setPicked] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (term.length < 2) { setResults([]); return undefined; }
    let cancelled = false;
    listCustomers({ q: term, limit: 10 })
      .then((res) => { if (!cancelled) setResults((res.data || []).filter((c) => c.id !== guest.id)); })
      .catch(() => {});
    return () => { cancelled = true; };
  }, [term, guest.id]);

  async function merge() {
    setBusy(true);
    setError("");
    try {
      await mergeCustomer(guest.id, picked.id);
      onMerged();
    } catch (err) {
      setError(err.response?.data?.detail || "মার্জ করা যায়নি।");
      setBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-[90] flex items-center justify-center bg-slate-950/45 p-4" onMouseDown={onClose}>
      <div className="w-full max-w-lg rounded-xl bg-white p-5 shadow-2xl" onMouseDown={(e) => e.stopPropagation()}>
        <div className="mb-3 flex items-start justify-between gap-2">
          <div>
            <h3 className="text-base font-black text-slate-900">প্রোফাইল মার্জ</h3>
            <p className="text-[11.5px] text-slate-500">একই ব্যক্তির অন্য প্রোফাইলটি খুঁজে বেছে নিন — সেটির সব তথ্য এই প্রোফাইলে চলে আসবে।</p>
          </div>
          <button type="button" onClick={onClose} className="rounded-full border px-3 py-1 text-xs font-bold">বন্ধ</button>
        </div>
        {!picked ? (
          <>
            <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="নাম, মোবাইল বা ইমেইল দিয়ে খুঁজুন…"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm outline-none focus:border-indigo-500" data-no-autosuggest />
            <ul className="mt-2 max-h-72 divide-y divide-slate-100 overflow-y-auto rounded-lg border border-slate-100">
              {results.map((c) => (
                <li key={c.id}>
                  <button type="button" onClick={() => setPicked(c)} className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left hover:bg-indigo-50">
                    <span className="min-w-0">
                      <span className="block truncate text-sm font-bold text-slate-900">{c.full_name || "নামহীন অতিথি"}</span>
                      <span className="block truncate text-[11px] text-slate-500">{[(c.mobiles || [c.mobile]).join(", "), (c.emails || [c.email]).filter(Boolean).join(", ")].filter(Boolean).join(" · ")}</span>
                    </span>
                    <span className="flex-none text-[11px] font-bold text-indigo-600">বেছে নিন →</span>
                  </button>
                </li>
              ))}
              {term.length >= 2 && results.length === 0 && <li className="px-3 py-4 text-center text-xs text-slate-400">কোনো প্রোফাইল পাওয়া যায়নি</li>}
            </ul>
          </>
        ) : (
          <div className="space-y-3">
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
              <b>{picked.full_name || "নামহীন অতিথি"}</b> ({(picked.mobiles || [picked.mobile]).join(", ")}) প্রোফাইলটি
              <b> {guest.full_name || "এই অতিথি"}</b>-এর সাথে একসাথে হবে।
              <ul className="mt-1.5 list-disc pl-4">
                <li>সব নম্বর, ইমেইল, প্রোগ্রাম, লিড, ফলোআপ ও কলের ইতিহাস এই প্রোফাইলে আসবে</li>
                <li>দুজন আলাদা বাণীবাহকের কাছে থাকলে সর্বশেষ যিনি পেয়েছেন, বাকি কাজ তাঁর কাছে যাবে</li>
                <li>অন্য প্রোফাইলটি মুছে যাবে — এটি ফেরানো যায় না</li>
              </ul>
            </div>
            {error && <div className="rounded-lg bg-rose-50 px-3 py-2 text-xs font-semibold text-rose-700">{error}</div>}
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setPicked(null)} className="rounded-full border border-slate-300 px-4 py-2 text-xs font-bold text-slate-600">পেছনে</button>
              <button type="button" disabled={busy} onClick={merge} className="rounded-full bg-indigo-600 px-5 py-2 text-xs font-bold text-white hover:bg-indigo-700 disabled:opacity-50">
                {busy ? "মার্জ হচ্ছে…" : "নিশ্চিত — মার্জ করুন"}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
