import { useEffect, useState } from "react";
import { listUserFields, replaceUserFields } from "../../../api/guest.js";

// Settings → global profile fields. The fields appear on every user's profile
// page; the Super Admin can mark any of them as required.
const TYPES = [["text", "লেখা"], ["textarea", "বড় লেখা"], ["date", "তারিখ"], ["select", "তালিকা (অপশন)"]];
const IDENTITY_DEFAULTS = [
  { key: "nid_number", label: "জাতীয় পরিচয়পত্র (NID) নম্বর", type: "text", options: [], required: false },
  { key: "birth_certificate_number", label: "জন্মনিবন্ধন নম্বর", type: "text", options: [], required: false },
  { key: "passport_number", label: "পাসপোর্ট নম্বর", type: "text", options: [], required: false },
];

function slug(label) {
  return label.trim().toLowerCase().replace(/\s+/g, "_").replace(/[^a-z0-9_]/g, "") || `field_${Date.now().toString(36)}`;
}

export default function UserFieldsSection({ onBack }) {
  const [fields, setFields] = useState(null);
  const [label, setLabel] = useState("");
  const [type, setType] = useState("text");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    listUserFields().then((r) => setFields(r.data)).catch(() => setFields([]));
  }, []);

  async function save(next) {
    setSaving(true);
    setError("");
    setMessage("");
    try {
      const r = await replaceUserFields(next.map(({ key, label: l, type: t, options, required }) => ({ key, label: l, type: t, options: options || [], required: Boolean(required) })));
      setFields(r.data);
      setMessage("সংরক্ষণ হয়েছে");
    } catch (err) {
      setError(err.response?.data?.detail || "সংরক্ষণ করা যায়নি");
    } finally {
      setSaving(false);
    }
  }

  function add(e) {
    e.preventDefault();
    if (!label.trim()) return;
    let key = slug(label);
    while ((fields || []).some((f) => f.key === key)) key += "_2";
    save([...(fields || []), { key, label: label.trim(), type, options: [], required: false }]);
    setLabel("");
  }

  function restoreIdentityFields() {
    const present = new Set((fields || []).map((f) => f.key));
    const missing = IDENTITY_DEFAULTS.filter((f) => !present.has(f.key));
    if (missing.length) save([...(fields || []), ...missing]);
  }

  const move = (i, d) => {
    const next = [...fields];
    const j = i + d;
    if (j < 0 || j >= next.length) return;
    [next[i], next[j]] = [next[j], next[i]];
    save(next);
  };

  return (
    <div className="mx-auto max-w-2xl px-3 py-3">
      <button onClick={onBack} className="back-button mb-4">সেটিংসে ফিরে যান</button>
      <div className="rounded-2xl border border-[#E4E7EC] bg-white p-5">
        <h2 className="text-sm font-bold text-[#101828]">প্রোফাইলের ঘর ও বাধ্যতামূলক তথ্য</h2>
        <p className="mb-3 text-xs text-[#667085]">এখানে যোগ করা ঘরগুলো সব ইউজারের প্রোফাইল পাতায় দেখা যাবে; প্রত্যেকে নিজেরটা পূরণ করবেন। “আবশ্যক” চালু করলে profile save করার আগে সেই তথ্য দিতে হবে।</p>
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#DDE7F9] bg-[#F5F8FF] px-3 py-2">
          <span className="text-xs font-semibold text-[#344054]">Default পরিচয়পত্রের ঘর: NID, জন্মনিবন্ধন ও পাসপোর্ট</span>
          <button type="button" disabled={saving || fields === null || IDENTITY_DEFAULTS.every((f) => (fields || []).some((x) => x.key === f.key))} onClick={restoreIdentityFields}
            className="rounded-md border border-[#B2CCFF] bg-white px-2.5 py-1 text-[11px] font-bold text-[#2554C7] disabled:cursor-not-allowed disabled:opacity-50">Default ঘর যোগ করুন</button>
        </div>
        {fields === null ? <p className="text-xs text-[#667085]">লোড হচ্ছে…</p> : (
          <div className="space-y-2">
            {!fields.length && <p className="text-xs text-[#98A2B3]">এখনো কোনো ঘর নেই।</p>}
            {fields.map((f, i) => (
              <div key={f.key} className="flex flex-wrap items-center gap-2 rounded-lg border border-[#E4E7EC] px-3 py-2">
                <input value={f.label} onChange={(e) => setFields((cur) => cur.map((x, k) => (k === i ? { ...x, label: e.target.value } : x)))}
                  onBlur={() => save(fields)} className="min-w-0 flex-1 rounded-md border border-transparent px-1 py-1 text-sm hover:border-[#E4E7EC] focus:border-[#2554C7] focus:outline-none" />
                <select value={f.type} onChange={(e) => save(fields.map((x, k) => (k === i ? { ...x, type: e.target.value } : x)))} className="rounded-md border border-[#E4E7EC] px-2 py-1 text-xs">
                  {TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                </select>
                {f.type === "select" && (
                  <input defaultValue={(f.options || []).join(", ")} placeholder="অপশন ১, অপশন ২"
                    onBlur={(e) => save(fields.map((x, k) => (k === i ? { ...x, options: e.target.value.split(",").map((o) => o.trim()).filter(Boolean) } : x)))}
                    className="w-40 rounded-md border border-[#E4E7EC] px-2 py-1 text-xs" />
                )}
                <label className="flex items-center gap-1 text-[11px] text-[#475467]">
                  <input type="checkbox" checked={Boolean(f.required)} onChange={(e) => save(fields.map((x, k) => (k === i ? { ...x, required: e.target.checked } : x)))} /> আবশ্যক
                </label>
                <button type="button" onClick={() => move(i, -1)} className="px-1 text-xs text-[#667085]" aria-label="উপরে">↑</button>
                <button type="button" onClick={() => move(i, 1)} className="px-1 text-xs text-[#667085]" aria-label="নিচে">↓</button>
                <button type="button" onClick={() => confirm(`“${f.label}” ঘরটি মুছবেন? সবার এই তথ্য আর দেখা যাবে না।`) && save(fields.filter((_, k) => k !== i))}
                  className="px-1 text-xs font-bold text-[#D92D20]" aria-label="মুছুন">✕</button>
              </div>
            ))}
          </div>
        )}
        <form onSubmit={add} className="mt-4 flex flex-wrap gap-2">
          <input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="নতুন ঘরের নাম (যেমন রক্তের গ্রুপ)"
            className="min-w-0 flex-1 rounded-lg border border-[#D0D5DD] px-3 py-2 text-sm" />
          <select value={type} onChange={(e) => setType(e.target.value)} className="rounded-lg border border-[#D0D5DD] px-2 py-2 text-sm">
            {TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
          <button disabled={saving || !label.trim()} className="rounded-lg bg-[#2554C7] px-4 py-2 text-sm font-bold text-white disabled:opacity-60">যোগ করুন</button>
        </form>
        {message && <p className="mt-2 text-xs font-semibold text-[#027A48]">{message}</p>}
        {error && <p className="mt-2 text-xs font-semibold text-[#D92D20]">{error}</p>}
      </div>
    </div>
  );
}
