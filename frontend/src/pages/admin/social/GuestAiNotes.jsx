import { useEffect, useState } from "react";
import { clearSocialGuestAiMemory, saveSocialGuestAiNote } from "../../../api/social.js";
import { Btn, INPUT, errorText } from "../ui.jsx";
import { SectionTitle } from "./leadParts.jsx";
import { channelMeta } from "./socialData.js";

// What the AI agent keeps about ONE guest, shown in the guest's profile — in the chat's profile (ContactInfoModal) and
// in অতিথির প্রোফাইল (GuestProfilesView): the team's own note for the agent (read before every reply to this guest)
// and the running notes the agent writes itself. Saved on its own, apart from the profile form.
// `ai` = {note, memory: [{contact_id, channel, text}]}; `onChange(ai)` gets the new state after a save.
export default function GuestAiNotes({ guestId, ai, onChange }) {
  const [note, setNote] = useState(ai?.note || "");
  const [saved, setSaved] = useState(ai?.note || "");
  const [memory, setMemory] = useState(ai?.memory || []);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  useEffect(() => { setNote(ai?.note || ""); setSaved(ai?.note || ""); setMemory(ai?.memory || []); }, [ai?.note, ai?.memory]);

  const run = async (fn, done) => {
    setBusy(true);
    setMsg("");
    try {
      const { data } = await fn();
      const next = data.ai || { note: "", memory: [] };
      setSaved(next.note || "");
      setMemory(next.memory || []);
      onChange?.(next, data);
      setMsg(done);
    } catch (err) {
      setMsg(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  if (!guestId) return null;
  return (
    <section className="rounded-xl border border-[#D9D6FE] bg-[#FAFAFF] p-3">
      <SectionTitle icon="ti-robot">AI এজেন্টের জন্য এই অতিথির তথ্য</SectionTitle>
      <label className="block text-xs font-bold text-[#344054]">AI-কে এই অতিথি সম্পর্কে যা জানাতে চান
        <span className="block font-normal text-[#667085]">যেমন: "কোর্স করা গ্র্যাজুয়েট", "ইংরেজিতে উত্তর দিন", "ফোন নয়, মেসেজে যোগাযোগ চান"। এই অতিথিকে উত্তর দেওয়ার আগে AI প্রতিবার এটি পড়ে নেয়।</span>
        <textarea className={`${INPUT} mt-1 min-h-[3.5rem]`} maxLength={1500} value={note} onChange={(e) => setNote(e.target.value)} />
      </label>
      <div className="mt-1.5 flex flex-wrap items-center gap-2">
        <Btn variant="outline" disabled={busy || note.trim() === saved.trim()} onClick={() => run(() => saveSocialGuestAiNote(guestId, note), "AI-এর নোট সংরক্ষিত।")}>নোট সংরক্ষণ</Btn>
        {msg && <span className="text-[11px] font-semibold text-[#5925DC]">{msg}</span>}
      </div>
      <p className="mt-3 text-xs font-bold text-[#344054]">AI নিজে যা মনে রেখেছে</p>
      {memory.length === 0 ? (
        <p className="text-[11px] text-[#98A2B3]">এখনো কিছু নেই — AI মডেল চালু থাকলে প্রতিটি উত্তরের সঙ্গে সে ছোট নোট রাখে (অতিথি কে, কী চান, কী বাকি)।</p>
      ) : (
        <>
          <ul className="mt-1 space-y-1">
            {memory.map((m) => (
              <li key={m.contact_id} className="rounded-lg bg-white px-2.5 py-1.5 text-xs text-[#475467]">
                <span className="font-semibold text-[#344054]">{channelMeta(m.channel).label}:</span> <span className="whitespace-pre-line">{m.text}</span>
              </li>
            ))}
          </ul>
          <button type="button" disabled={busy} className="mt-1 text-[11px] font-semibold text-[#D92D20] hover:underline"
            onClick={() => window.confirm("AI-এর নিজের নোটগুলো মুছবেন? (পরের মেসেজ থেকে সে আবার নতুন করে লিখবে)") && run(() => clearSocialGuestAiMemory(guestId), "AI-এর নোট মোছা হয়েছে।")}>AI-এর নোট মুছুন</button>
        </>
      )}
    </section>
  );
}
