import { useState } from "react";
import { updateStages } from "../../../api/guest.js";
import useStages from "../../../hooks/useStages.js";

// Settings → Guest Stages: the one stage list used by every stage dropdown
// (Tasks follow-up form, To-do, guest profile). "Dropped" always stays — the
// follow-up cycle ends on it. A new guest has no stage until the first call. Guests keep their current stage
// even if it is removed from the list.
export default function GuestStagesSection({ onBack }) {
  const { stages, dropStage, reload } = useStages();
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const locked = (stage) => stage === dropStage;

  async function save(next) {
    setSaving(true);
    setError("");
    setMessage("");
    try {
      await updateStages(next);
      await reload();
      setMessage("সংরক্ষণ হয়েছে");
    } catch (err) {
      setError(err.response?.data?.detail || "সংরক্ষণ করা যায়নি");
    } finally {
      setSaving(false);
    }
  }

  function add(e) {
    e.preventDefault();
    const name = draft.trim();
    if (!name || stages.some((s) => s.toLowerCase() === name.toLowerCase())) return;
    // new stages go before Dropped, which stays last
    const at = stages.indexOf(dropStage);
    const next = [...stages];
    next.splice(at === -1 ? next.length : at, 0, name);
    save(next);
    setDraft("");
  }

  const move = (i, d) => {
    const j = i + d;
    if (j < 0 || j >= stages.length) return;
    const next = [...stages];
    [next[i], next[j]] = [next[j], next[i]];
    save(next);
  };

  return (
    <div className="mx-auto max-w-2xl px-3 py-3">
      <button onClick={onBack} className="back-button mb-4">সেটিংসে ফিরে যান</button>
      <div className="rounded-2xl border border-[#E4E7EC] bg-white p-5">
        <h2 className="text-sm font-bold text-[#101828]">অতিথির স্টেজ</h2>
        <p className="mb-4 text-xs text-[#667085]">
          স্টেজ বাছাইয়ের সব তালিকা এই তালিকাটি ব্যবহার করে। নতুন অতিথির প্রথম কলের আগে কোনো স্টেজ থাকে না।
          {" "}<b>{dropStage}</b> = ফলোআপ বন্ধ, এটি সরানো যায় না। কোনো স্টেজ সরালেও যাদের সেই স্টেজ আছে তাদের তথ্য বদলাবে না।
        </p>
        <div className="space-y-1.5">
          {stages.map((stage, i) => (
            <div key={stage} className="flex items-center gap-2 rounded-lg border border-[#E4E7EC] px-3 py-1.5">
              <span className="min-w-0 flex-1 truncate text-sm text-[#101828]">{stage}</span>
              {locked(stage) && <span className="rounded bg-[#F2F4F7] px-1.5 py-0.5 text-[10px] font-bold text-[#667085]">সবসময় থাকবে</span>}
              <button type="button" disabled={saving} onClick={() => move(i, -1)} className="px-1 text-xs text-[#667085]" aria-label="উপরে">↑</button>
              <button type="button" disabled={saving} onClick={() => move(i, 1)} className="px-1 text-xs text-[#667085]" aria-label="নিচে">↓</button>
              {!locked(stage) && (
                <button type="button" disabled={saving} onClick={() => confirm(`“${stage}” স্টেজটি তালিকা থেকে সরাবেন?`) && save(stages.filter((_, k) => k !== i))}
                  className="px-1 text-xs font-bold text-[#D92D20]" aria-label="মুছুন">✕</button>
              )}
            </div>
          ))}
        </div>
        <form onSubmit={add} className="mt-4 flex gap-2">
          <input value={draft} onChange={(e) => setDraft(e.target.value)} maxLength={60} placeholder="নতুন স্টেজ (যেমন Contacted)"
            className="min-w-0 flex-1 rounded-lg border border-[#D0D5DD] px-3 py-2 text-sm" />
          <button disabled={saving || !draft.trim()} className="rounded-lg bg-[#2554C7] px-4 py-2 text-sm font-bold text-white disabled:opacity-60">যোগ করুন</button>
        </form>
        {message && <p className="mt-2 text-xs font-semibold text-[#027A48]">{message}</p>}
        {error && <p className="mt-2 text-xs font-semibold text-[#D92D20]">{error}</p>}
      </div>
    </div>
  );
}
