import { useEffect, useState } from "react";
import { getPointRules, setPointRules } from "../api/guest.js";

const POINT_LABELS = {
  comm_success: ["সফল যোগাযোগ", "অতিথির সাথে সফলভাবে যোগাযোগ হলে"],
  interested: ["Interested ফলাফল", "অতিথি Interested স্টেজ/ফলাফল দিলে"],
  wants_to_join: ["যোগ দিতে আগ্রহী", "প্রোগ্রামে যোগ দিতে আগ্রহ নিশ্চিত করলে"],
  joined: ["প্রোগ্রামে যোগদান", "অতিথি প্রোগ্রামে যোগ দিলে"],
  graduated: ["গ্র্যাজুয়েট", "অতিথি গ্র্যাজুয়েশন সম্পন্ন করলে"],
  followup_on_time: ["সময়মতো ফলোআপ", "নির্ধারিত সময়ের মধ্যে ফলোআপ সম্পন্ন করলে"],
  profile_update: ["প্রোফাইল আপডেট", "অতিথির প্রোফাইলের প্রয়োজনীয় তথ্য আপডেট করলে"],
  missed_followup: ["ফলোআপ মিস", "নির্ধারিত ফলোআপ সময়মতো না করলে"],
};

const SCORE_DOC = [
  ["সক্রিয় সময়", "15", "নির্বাচিত সময়কালের সক্রিয় সময়; ৮ ঘণ্টায় সর্বোচ্চ পয়েন্ট"],
  ["মোট চেষ্টা", "15", "যোগাযোগের চেষ্টা; ২০টি চেষ্টায় সর্বোচ্চ পয়েন্ট"],
  ["আগ্রহে রূপান্তর", "20", "মোট চেষ্টার মধ্যে Interested ফলাফলের হার"],
  ["যোগদানে রূপান্তর", "20", "Interested অতিথিদের মধ্যে যোগ দেওয়ার হার"],
  ["ফলোআপ সম্পন্ন", "20", "নির্ধারিত ফলোআপের মধ্যে সম্পন্ন করার হার"],
  ["সম্পন্ন করণীয়", "10", "১০টি সম্পন্ন করণীয়তে সর্বোচ্চ পয়েন্ট"],
];

const RATING_DOC = [
  ["90–100", "চমৎকার", "bg-emerald-50 text-emerald-700"],
  ["75–89.9", "খুব ভালো", "bg-blue-50 text-blue-700"],
  ["60–74.9", "ভালো", "bg-amber-50 text-amber-700"],
  ["40–59.9", "উন্নতি দরকার", "bg-orange-50 text-orange-700"],
  ["0–39.9", "দুর্বল", "bg-rose-50 text-rose-700"],
];

export default function PerformanceDocumentationModal({ open, onClose, canEdit = false }) {
  const [rules, setRules] = useState([]);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (!open) return;
    setSaved(false);
    getPointRules().then((response) => setRules(response.data)).catch(() => setRules([]));
  }, [open]);

  async function saveRules() {
    setSaving(true);
    setSaved(false);
    try {
      await setPointRules(rules.map((rule) => ({ key: rule.key, points: Number(rule.points) || 0 })));
      setSaved(true);
    } finally {
      setSaving(false);
    }
  }

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <div className="absolute inset-0 bg-[#101828]/45 backdrop-blur-sm" onClick={onClose} />
      <div className="relative z-10 max-h-[92vh] w-full max-w-3xl overflow-y-auto rounded-2xl bg-white shadow-xl">
        <div className="sticky top-0 z-10 flex items-start justify-between gap-3 border-b border-[#F1F2F4] bg-white px-5 py-4">
          <div>
            <div className="text-lg font-black text-[#101828]">পারফরম্যান্স নির্দেশিকা</div>
            <div className="mt-1 text-xs text-[#667085]">কোন কাজে কত পয়েন্ট এবং স্কোর অনুযায়ী পারফরম্যান্সের অবস্থান।</div>
          </div>
          <button onClick={onClose} className="rounded-full border border-[#E4E7EC] px-3 py-1.5 text-xs font-semibold text-[#667085]">বন্ধ</button>
        </div>

        <div className="space-y-6 px-5 py-5">
          <section className="rounded-2xl border-2 border-[#84ADFF] bg-[#F5F8FF] p-4 shadow-sm">
            <div className="mb-1 text-base font-black text-[#17368F]">পয়েন্ট বণ্টন</div>
            <p className="mb-3 text-xs text-[#475467]">No Response ও Duplicate Entry-তে কোনো পয়েন্ট যোগ বা বিয়োগ হবে না।</p>
            <div className="overflow-hidden rounded-xl border border-[#B2CCFF] bg-white">
              <table className="w-full text-sm">
                <thead className="bg-[#EEF4FF]">
                  <tr>
                    <th className="px-4 py-2.5 text-left text-xs font-bold text-[#17368F]">কাজ / ফলাফল</th>
                    <th className="px-4 py-2.5 text-left text-xs font-bold text-[#17368F]">কখন গণনা হবে</th>
                    <th className="w-28 px-4 py-2.5 text-center text-xs font-bold text-[#17368F]">পয়েন্ট</th>
                  </tr>
                </thead>
                <tbody>
                  {rules.map((rule) => {
                    const [label, detail] = POINT_LABELS[rule.key] || [rule.key, ""];
                    return (
                      <tr key={rule.key} className="border-t border-[#E4E7EC]">
                        <td className="px-4 py-3 font-bold text-[#101828]">{label}</td>
                        <td className="px-4 py-3 text-xs text-[#667085]">{detail}</td>
                        <td className="px-4 py-3 text-center">
                          {canEdit ? (
                            <input type="number" step="0.5" value={rule.points}
                              onChange={(event) => setRules((current) => current.map((item) => item.key === rule.key ? { ...item, points: event.target.value } : item))}
                              className="w-20 rounded-lg border border-[#B2CCFF] px-2 py-1.5 text-center font-black text-[#2554C7] outline-none focus:border-[#2554C7]" />
                          ) : (
                            <span className={`font-black ${Number(rule.points) < 0 ? "text-[#D92D20]" : "text-[#2554C7]"}`}>{rule.points}</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            {canEdit && (
              <div className="mt-3 flex items-center gap-3">
                <button onClick={saveRules} disabled={saving} className="rounded-full bg-[#2554C7] px-5 py-2 text-xs font-bold text-white disabled:opacity-50">
                  {saving ? "সংরক্ষণ হচ্ছে..." : "পয়েন্ট বণ্টন সংরক্ষণ করুন"}
                </button>
                {saved && <span className="text-xs font-bold text-[#027A48]">✓ সংরক্ষিত</span>}
              </div>
            )}
          </section>

          <section>
            <div className="mb-2 text-sm font-black text-[#101828]">স্কোর হিসাব — মোট 100</div>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {SCORE_DOC.map(([label, point, detail]) => (
                <div key={label} className="rounded-xl border border-[#E4E7EC] bg-[#FAFBFD] p-3">
                  <div className="flex justify-between gap-2 text-sm font-bold text-[#101828]"><span>{label}</span><span className="text-[#2554C7]">{point}</span></div>
                  <div className="mt-1 text-[11px] leading-5 text-[#667085]">{detail}</div>
                </div>
              ))}
            </div>
          </section>

          <section>
            <div className="mb-2 text-sm font-black text-[#101828]">পারফরম্যান্স অবস্থা</div>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-5">
              {RATING_DOC.map(([range, label, color]) => (
                <div key={label} className={`rounded-xl px-3 py-3 text-center ${color}`}>
                  <div className="text-base font-black">{range}</div>
                  <div className="mt-1 text-[11px] font-bold">{label}</div>
                </div>
              ))}
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}
