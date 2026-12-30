import { useEffect, useState } from "react";
import { getHermesContactDraft, sendHermesContactFeedback } from "../../../api/hermes.js";

// Above the reply box of a Social Inbox conversation: the Hermes agent's draft for the guest's latest message —
// only while AI এজেন্ট → Hermes এজেন্ট is in "শুধু draft" mode (otherwise the server returns nothing and this is empty).
// "ব্যবহার করুন" puts it in the reply box (staff can still change it); ভালো / ভালো না teaches both agents.
export default function HermesDraft({ contactId, refreshKey, onUse, disabled = false }) {
  const [draft, setDraft] = useState(null);
  const [done, setDone] = useState("");

  useEffect(() => {
    let alive = true;
    const load = () => getHermesContactDraft(contactId).then(({ data }) => { if (alive) setDraft(data.draft); }).catch(() => {});
    setDone("");
    load();
    const later = setTimeout(load, 8000); // the draft is written a few seconds after the guest's message
    return () => { alive = false; clearTimeout(later); };
  }, [contactId, refreshKey]);

  if (!draft?.text) return null;

  async function rate(good) {
    const note = good ? "" : (window.prompt("কী ভুল ছিল? (ঐচ্ছিক)") ?? null);
    if (note === null) return;
    try { await sendHermesContactFeedback(contactId, draft.id, good, note); setDone(good ? "ভালো" : "ভালো না"); } catch { setDone("সংরক্ষণ হয়নি"); }
  }

  return (
    <div className="mb-1.5 rounded-lg border border-[#FEC84B] bg-[#FFFAEB] px-2.5 py-1.5 text-xs">
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="font-bold text-[#B54708]"><i className="ti ti-sparkles mr-0.5" aria-hidden="true" />Hermes draft</span>
        <span className="text-[11px] text-[#667085]">অতিথিকে যায়নি</span>
        <span className="ml-auto flex gap-1">
          <button type="button" disabled={disabled} onClick={() => onUse(draft.text)}
            className="rounded-full border border-[#FEC84B] bg-white px-2 py-0.5 font-semibold text-[#B54708] hover:bg-[#FEF0C7] disabled:opacity-50">ব্যবহার করুন</button>
          {done ? <span className="px-1 font-semibold text-[#344054]">{done}</span> : (
            <>
              <button type="button" onClick={() => rate(true)} className="rounded-full border border-[#E4E7EC] bg-white px-2 py-0.5 text-[#067647] hover:bg-[#ECFDF3]">ভালো</button>
              <button type="button" onClick={() => rate(false)} className="rounded-full border border-[#E4E7EC] bg-white px-2 py-0.5 text-[#B42318] hover:bg-[#FEF3F2]">ভালো না</button>
            </>
          )}
        </span>
      </div>
      <p className="mt-1 whitespace-pre-wrap text-[#344054]">{draft.text}</p>
    </div>
  );
}
