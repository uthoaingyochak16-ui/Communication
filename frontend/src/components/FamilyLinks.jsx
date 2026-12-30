import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { addCustomerFamily, getCustomerFamily, listCustomers, removeCustomerFamily } from "../api/guest.js";
import useDebounced from "../hooks/useDebounced.js";

/** What the linked person is to this guest. The other profile gets the
 *  matching relation (বাবা ↔ সন্তান, স্বামী ↔ স্ত্রী …) — see guest_family.py. */
export const FAMILY_RELATIONS = [
  "বাবা", "মা", "স্বামী", "স্ত্রী", "ছেলে", "মেয়ে", "ভাই", "বোন",
  "দাদা", "দাদি", "নানা", "নানি", "নাতি", "নাতনি",
  "চাচা", "চাচি", "ফুপু", "মামা", "মামি", "খালা",
  "শ্বশুর", "শাশুড়ি", "জামাই", "বউমা", "পরিবারের সদস্য",
];

// what the other person then is (same table as guest_family.py) — a suggestion, can be changed
const INVERSE = {
  "বাবা": "ছেলে/মেয়ে", "মা": "ছেলে/মেয়ে", "ছেলে": "বাবা/মা", "মেয়ে": "বাবা/মা",
  "স্বামী": "স্ত্রী", "স্ত্রী": "স্বামী", "ভাই": "ভাই/বোন", "বোন": "ভাই/বোন",
  "দাদা": "নাতি/নাতনি", "দাদি": "নাতি/নাতনি", "নানা": "নাতি/নাতনি", "নানি": "নাতি/নাতনি",
  "নাতি": "দাদা-দাদি/নানা-নানি", "নাতনি": "দাদা-দাদি/নানা-নানি",
  "চাচা": "ভাতিজা/ভাতিজি", "চাচি": "ভাতিজা/ভাতিজি", "ফুপু": "ভাতিজা/ভাতিজি",
  "মামা": "ভাগ্নে/ভাগ্নি", "মামি": "ভাগ্নে/ভাগ্নি", "খালা": "ভাগ্নে/ভাগ্নি",
  "শ্বশুর": "জামাই/বউমা", "শাশুড়ি": "জামাই/বউমা", "জামাই": "শ্বশুর/শাশুড়ি", "বউমা": "শ্বশুর/শাশুড়ি",
  "পরিবারের সদস্য": "পরিবারের সদস্য",
};
export const guessInverse = (relation) => INVERSE[relation] || (relation ? "পরিবারের সদস্য" : "");

// the choices for "the other side": every single relation + the "either" ones above
const ALL_RELATIONS = [...new Set([...FAMILY_RELATIONS.slice(0, -1), ...Object.values(INVERSE), "পরিবারের সদস্য"])];

const box = "h-[34px] w-full rounded-lg border border-slate-200 bg-white px-2.5 text-[13px] outline-none focus:border-indigo-500";

/** Search an existing guest profile (name / phone / e-mail) and pick one. */
export function GuestPicker({ value, onChange, excludeId, placeholder = "নাম বা মোবাইল দিয়ে প্রোফাইল খুঁজুন…" }) {
  const [q, setQ] = useState("");
  const term = useDebounced(q.trim(), 250);
  const [results, setResults] = useState([]);
  useEffect(() => {
    if (term.length < 2) { setResults([]); return undefined; }
    let cancelled = false;
    listCustomers({ q: term, limit: 8 })
      .then((res) => { if (!cancelled) setResults((res.data || []).filter((c) => c.id !== excludeId)); })
      .catch(() => {});
    return () => { cancelled = true; };
  }, [term, excludeId]);

  if (value) {
    return (
      <div className="flex h-[34px] items-center justify-between gap-2 rounded-lg border border-indigo-300 bg-indigo-50 px-2.5 text-[13px]">
        <span className="min-w-0 truncate"><b>{value.full_name || "নামহীন অতিথি"}</b> <span className="text-slate-500">{value.mobile}</span></span>
        <button type="button" onClick={() => { onChange(null); setQ(""); }} className="text-xs font-bold text-rose-600">বদলান</button>
      </div>
    );
  }
  return (
    <div className="relative">
      <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={placeholder} className={box} data-no-autosuggest />
      {results.length > 0 && (
        <ul className="absolute left-0 right-0 top-full z-40 mt-1 max-h-60 divide-y divide-slate-100 overflow-y-auto rounded-lg border border-slate-200 bg-white shadow-xl">
          {results.map((c) => (
            <li key={c.id}>
              <button type="button" onClick={() => { onChange(c); setResults([]); }} className="block w-full px-3 py-1.5 text-left hover:bg-indigo-50">
                <span className="block truncate text-[13px] font-bold text-slate-900">{c.full_name || "নামহীন অতিথি"}</span>
                <span className="block truncate text-[11px] text-slate-500">{c.mobile}{c.location ? ` · ${c.location}` : ""}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {term.length >= 2 && !results.length && <div className="mt-1 text-[11px] text-slate-400">কোনো প্রোফাইল পাওয়া যায়নি</div>}
    </div>
  );
}

export function RelationSelect({ value, onChange, className = "", placeholder = "সম্পর্ক বাছুন", label = "সম্পর্ক", all = false }) {
  const options = all ? ALL_RELATIONS : FAMILY_RELATIONS;
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)} className={`${box} ${className}`} aria-label={label}>
      <option value="">{placeholder}</option>
      {[...options, ...(value && !options.includes(value) ? [value] : [])].map((r) => <option key={r} value={r}>{r}</option>)}
    </select>
  );
}

/** Both sides of a family link: what B is to A, and what A is to B (suggested from the first). */
export function RelationPair({ aName, bName, relation, reverse, onChange }) {
  return (
    <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
      <label className="block min-w-0">
        <span className="mb-0.5 block truncate text-[11px] font-semibold text-slate-600"><b>{bName || "উনি"}</b> হলেন <b>{aName || "এই অতিথি"}</b>-এর</span>
        <RelationSelect value={relation} onChange={(r) => onChange({ relation: r, reverse: guessInverse(r) })} />
      </label>
      <label className="block min-w-0">
        <span className="mb-0.5 block truncate text-[11px] font-semibold text-slate-600"><b>{aName || "এই অতিথি"}</b> হলেন <b>{bName || "ওনার"}</b>-এর</span>
        <RelationSelect value={reverse} onChange={(r) => onChange({ relation, reverse: r })} all placeholder="উল্টো সম্পর্ক বাছুন" label="উল্টো সম্পর্ক" />
      </label>
    </div>
  );
}

/** "পরিবার" in the guest's personal info: linked family profiles + relation. */
// bare: inside the guest profile's one card — a divider line instead of its own box
export default function FamilyPanel({ guest, canEdit, bare = false }) {
  const [rows, setRows] = useState([]);
  const [adding, setAdding] = useState(false);
  const [picked, setPicked] = useState(null);
  const [relation, setRelation] = useState("");
  const [reverse, setReverse] = useState(""); // what this guest is to the picked one
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    getCustomerFamily(guest.id).then((res) => { if (!cancelled) setRows(res.data || []); }).catch(() => {});
    return () => { cancelled = true; };
  }, [guest.id]);

  async function run(fn) {
    setBusy(true); setError("");
    try {
      const res = await fn();
      setRows(res.data || []);
      return true;
    } catch (err) {
      setError(err.response?.data?.detail || "সংরক্ষণ করা যায়নি");
      return false;
    } finally { setBusy(false); }
  }
  async function add() {
    if (!picked || !relation) return;
    if (await run(() => addCustomerFamily(guest.id, picked.id, relation, reverse))) { setAdding(false); setPicked(null); setRelation(""); setReverse(""); }
  }

  return (
    <section className={bare ? "border-t border-slate-100 px-3 py-2" : "mt-2 rounded-xl border border-slate-200 bg-white px-3 py-2"}>
      <div className="flex items-center justify-between gap-2 pb-1">
        <h3 className="text-[12px] font-bold uppercase tracking-wide text-slate-500">পরিবার</h3>
        {canEdit && (
          <button type="button" onClick={() => { setAdding((v) => !v); setError(""); }}
            className="rounded-lg border border-slate-200 px-2.5 py-1 text-[11px] font-bold text-slate-700 hover:border-indigo-300 hover:text-indigo-600">
            {adding ? "বন্ধ" : "+ পরিবারের প্রোফাইল লিংক"}
          </button>
        )}
      </div>
      {adding && (
        <div className="mb-2 space-y-2 rounded-lg bg-slate-50 p-2">
          <GuestPicker value={picked} onChange={setPicked} excludeId={guest.id} />
          {picked && (
            <RelationPair aName={guest.full_name} bName={picked.full_name} relation={relation} reverse={reverse}
              onChange={(v) => { setRelation(v.relation); setReverse(v.reverse); }} />
          )}
          <div className="flex items-center justify-between gap-2">
            <p className="min-w-0 text-[11px] text-slate-500">
              {picked && relation
                ? <><b>{picked.full_name}</b> হলেন <b>{guest.full_name || "এই অতিথি"}</b>-এর <b>{relation}</b>{reverse ? <>, আর <b>{guest.full_name || "এই অতিথি"}</b> হলেন ওনার <b>{reverse}</b></> : null} — দুই প্রোফাইলেই লিংক থাকবে।</>
                : "প্রোফাইল খুঁজে বাছুন, তারপর দুজনের সম্পর্ক দিন।"}
            </p>
            <button type="button" disabled={busy || !picked || !relation} onClick={add}
              className="h-[34px] shrink-0 rounded-lg bg-indigo-600 px-4 text-xs font-bold text-white disabled:opacity-50">{busy ? "…" : "লিংক করুন"}</button>
          </div>
        </div>
      )}
      {error && <div className="mb-1.5 rounded-md bg-rose-50 px-2.5 py-1.5 text-xs font-semibold text-rose-700">{error}</div>}
      {rows.length ? (
        <ul className="divide-y divide-slate-100">
          {rows.map((row) => (
            <li key={row.related_id} className="flex items-center gap-2 py-1.5">
              <span className="w-28 flex-shrink-0 rounded-full bg-violet-50 px-2 py-0.5 text-center text-[11px] font-bold text-violet-700">{row.relation}</span>
              <span className="min-w-0 flex-1 truncate text-[13px]">
                {row.visible
                  ? <Link to={`/admin/customers/${row.related_id}`} className="font-bold text-indigo-700 hover:underline">{row.full_name || "নামহীন অতিথি"}</Link>
                  : <span className="text-slate-400">{row.full_name}</span>}
                {row.mobile && <span className="ml-1.5 text-[12px] text-slate-500">{row.mobile}</span>}
              </span>
              {canEdit && (
                <button type="button" disabled={busy} onClick={() => run(() => removeCustomerFamily(guest.id, row.related_id))}
                  className="text-[11px] font-semibold text-slate-400 hover:text-rose-600" title="লিংক সরান (দুই প্রোফাইল থেকেই)">সরান</button>
              )}
            </li>
          ))}
        </ul>
      ) : (
        <p className="py-1 text-[12px] text-slate-400">কোনো পরিবারের প্রোফাইল লিংক করা নেই।</p>
      )}
    </section>
  );
}
