// Settings → PBX সার্ভার → অটো ভয়েস (user, 22 Dec 2026): the voices for a closed office, holidays and nobody answering, and whose
// call list gets the message they leave.
import { useState } from "react";
import { getPbxGreeting, removePbxGreeting, uploadPbxGreeting } from "../../../api/guest.js";

const DAYS = [[5, "শনি"], [6, "রবি"], [0, "সোম"], [1, "মঙ্গল"], [2, "বুধ"], [3, "বৃহস্পতি"], [4, "শুক্র"]]; // 0 = Monday, as in the backend
const input = "rounded-lg border border-[#D0D5DD] bg-white px-3 py-2 text-[13px] font-normal outline-none focus:border-[#2554C7]";
const btn = "inline-flex min-h-[36px] cursor-pointer items-center rounded-lg border border-[#D0D5DD] bg-white px-3 text-[12px] font-bold text-[#344054] hover:bg-[#F9FAFB] focus-within:ring-2 focus-within:ring-[#2554C7]/40 disabled:opacity-50";

/** One case: when it plays, on / off (none = always follows the first), and which voice. `same` = the label of "no voice of its own". */
function Rule({ label, hint, on, onToggle, voices, value, onPick, same }) {
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-2 py-2.5 text-[12px] text-[#344054]">
      <label className="flex min-w-0 flex-1 basis-56 items-start gap-2">
        {onToggle ? <input type="checkbox" className="mt-0.5" checked={on} onChange={(e) => onToggle(e.target.checked)} /> : <span className="w-[13px] shrink-0" />}
        <span><b>{label}</b><span className="block text-[11px] text-[#667085]">{hint}</span></span>
      </label>
      <select aria-label={`${label}: ভয়েস`} value={value} onChange={(e) => onPick(e.target.value)} className={`${input} min-h-[40px] w-full min-w-0 sm:w-60`}>
        {(same || !value) && <option value="">{same || "ভয়েস বেছে নিন"}</option>}
        {voices.map((v) => <option key={v.id} value={v.id}>{v.name || "ভয়েস"}</option>)}
      </select>
    </div>
  );
}

/** `hours` = the form's after_hours, `set(patch)` changes it; `saved` = what is live now; `onVoices(res)` after a voice was added or removed. */
export default function AfterHoursCard({ hours, set, saved, officeOpen, users, act, busy, onVoices }) {
  const [sound, setSound] = useState(null); // { id, url } of the voice being played
  const [holiday, setHoliday] = useState("");
  const upload = async (e) => {
    const files = [...e.target.files];
    e.target.value = "";
    if (!files.length) return;
    await act("greeting", async () => {
      const failed = [];
      for (const file of files) { // one after another: each adds to the same saved list
        try { onVoices(await uploadPbxGreeting(file)); } catch (err) { failed.push(err.response?.data?.detail || `${file.name}: আপলোড হয়নি`); }
      }
      if (failed.length) throw { response: { data: { detail: failed.join("; ") } } };
    }, "ভয়েস আপলোড হয়েছে");
  };
  const listen = async (id) => {
    const res = await act("listen", () => getPbxGreeting(id));
    if (res) setSound({ id, url: URL.createObjectURL(res.data) });
  };
  const remove = async (voice) => {
    if (!window.confirm(`“${voice.name}” ভয়েসটি মুছবেন?`)) return;
    await act("greeting", async () => { onVoices(await removePbxGreeting(voice.id)); }, "ভয়েস মোছা হয়েছে");
  };
  const toggleDay = (d) => set({ days: hours.days.includes(d) ? hours.days.filter((x) => x !== d) : [...hours.days, d] });

  return (
    <div className="mt-3 rounded-lg border border-[#E4E7EC] bg-[#F9FAFB] p-3">
      <div className="text-[13px] font-bold text-[#344054]">অটো ভয়েস ও বার্তা</div>
      <p className="mt-1 text-[11px] text-[#667085]">
        PBX নিজে কল ধরে আপনার ভয়েস বাজায়, তারপর কলকারী বার্তা রাখতে পারেন (সর্বোচ্চ ২ মিনিট)। বার্তা কল তালিকায় আসে; বার্তা না রাখলেও নম্বরটি মিসড কল হিসেবে থাকে।
        {saved.enabled && <b className="text-[#344054]"> এখন: অফিস {officeOpen ? "খোলা" : "বন্ধ — কল এলে ভয়েস বাজবে"}।</b>}
      </p>

      <fieldset className="mt-3">
        <legend className="text-xs font-bold text-[#344054]">১. ভয়েস ফাইল</legend>
        {hours.voices.length === 0 && <p className="mt-1 text-[12px] text-[#667085]">এখনো কোনো ভয়েস নেই</p>}
        <ul className="mt-1 space-y-1.5">
          {hours.voices.map((v) => (
            <li key={v.id} className="flex flex-wrap items-center gap-2 rounded-lg border border-[#E4E7EC] bg-white px-3 py-1.5 text-[12px] text-[#344054]">
              <span className="min-w-0 flex-1 basis-40 break-all">{v.name || "ভয়েস"}</span>
              {sound?.id === v.id ? <audio controls autoPlay src={sound.url} className="h-9 w-[240px] max-w-full" />
                : <button type="button" className={btn} disabled={Boolean(busy)} aria-label={`${v.name} শুনুন`} onClick={() => listen(v.id)}>শুনুন</button>}
              <button type="button" className={btn} disabled={Boolean(busy)} aria-label={`${v.name} মুছুন`} title="মুছুন" onClick={() => remove(v)}><i className="ti ti-trash" aria-hidden="true" /></button>
            </li>
          ))}
        </ul>
        <label className={`${btn} mt-2`}>
          {busy === "greeting" ? "অপেক্ষা করুন…" : "ভয়েস আপলোড করুন"}
          <input type="file" multiple accept="audio/*,.m4a,.amr,.3gp" className="sr-only" disabled={Boolean(busy)} onChange={upload} />
        </label>
        <p className="mt-1 text-[10.5px] text-[#667085]">একসাথে কয়েকটি ফাইল দেওয়া যায় (মোট ১০টি)। mp3 / m4a / wav, প্রতিটি সর্বোচ্চ ২ মিনিট। ভয়েসের শেষে একটি বিপ বাজে, তারপর বার্তা রেকর্ড হয়।</p>
      </fieldset>

      <fieldset className="mt-3">
        <legend className="text-xs font-bold text-[#344054]">২. কখন কোন ভয়েস বাজবে</legend>
        <div className="mt-1 divide-y divide-[#E4E7EC] rounded-lg border border-[#E4E7EC] bg-white px-3">
          <Rule label="অফিস সময়ের বাইরে" hint="নিচের দিন ও সময় ছাড়া সব সময়" on={hours.enabled} onToggle={(on) => set({ enabled: on })}
            voices={hours.voices} value={hours.greeting} onPick={(id) => set({ greeting: id })} />
          <Rule label="ছুটির তারিখে (বিশেষ দিন)" hint="নিচের ছুটির তারিখে সারাদিন; “অফিস সময়ের বাইরে” চালু থাকলে"
            voices={hours.voices} value={hours.holiday_greeting} onPick={(id) => set({ holiday_greeting: id })} same="অফিস সময়ের বাইরের ভয়েসই" />
          <Rule label="ব্যস্ত বা কেউ কল না ধরলে" hint="অফিস খোলা থাকতে ৩০ সেকেন্ডে কেউ না ধরলে, বা সবাই ব্যস্ত হলে" on={hours.no_answer} onToggle={(on) => set({ no_answer: on })}
            voices={hours.voices} value={hours.no_answer_greeting} onPick={(id) => set({ no_answer_greeting: id })} same="অফিস সময়ের বাইরের ভয়েসই" />
        </div>
      </fieldset>

      <fieldset className="mt-3">
        <legend className="text-xs font-bold text-[#344054]">৩. অফিস খোলা থাকে</legend>
        <div className="mt-1 flex flex-wrap gap-x-4 gap-y-2 text-[12px] text-[#344054]">
          {DAYS.map(([d, name]) => (
            <label key={d} className="flex items-center gap-1.5"><input type="checkbox" checked={hours.days.includes(d)} onChange={() => toggleDay(d)} />{name}</label>
          ))}
        </div>
        <div className="mt-2 flex flex-wrap items-end gap-3 text-[11px] font-bold text-[#475467]">
          <label>শুরু<input type="time" value={hours.start} onChange={(e) => set({ start: e.target.value })} className={`${input} ml-2`} /></label>
          <label>শেষ<input type="time" value={hours.end} onChange={(e) => set({ end: e.target.value })} className={`${input} ml-2`} /></label>
        </div>
      </fieldset>

      <div className="mt-3 flex flex-wrap items-end gap-2 text-xs font-bold text-[#344054]">
        <label>৪. ছুটির তারিখ (ঐচ্ছিক)<input type="date" value={holiday} onChange={(e) => setHoliday(e.target.value)} className={`${input} ml-2`} /></label>
        <button type="button" className={btn} disabled={!holiday || hours.holidays.includes(holiday)}
          onClick={() => { set({ holidays: [...hours.holidays, holiday].sort() }); setHoliday(""); }}>যোগ করুন</button>
      </div>
      {hours.holidays.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-2">
          {hours.holidays.map((d) => (
            <button key={d} type="button" className={btn} aria-label={`${d} বাদ দিন`} title="বাদ দিন" onClick={() => set({ holidays: hours.holidays.filter((x) => x !== d) })}>
              {new Date(`${d}T00:00:00`).toLocaleDateString("bn-BD", { day: "numeric", month: "long", year: "numeric" })}<i className="ti ti-x ml-1.5" aria-hidden="true" />
            </button>
          ))}
        </div>
      )}

      <label className="mt-3 block text-xs font-bold text-[#344054]">৫. বার্তা কার কল তালিকায় যাবে
        <select value={hours.owner} onChange={(e) => set({ owner: e.target.value })} className={`${input} mt-1 block w-full max-w-sm`}>
          <option value="">বেছে নিন</option>
          {users.map((u) => <option key={u.user_id} value={u.user_id}>{u.name}</option>)}
        </select>
        <span className="mt-0.5 block text-[10.5px] font-normal text-[#667085]">তিনি নোটিফিকেশন পান ও বার্তা শুনতে পারেন; তাঁর গ্রুপের এডমিন ও সুপার এডমিনও।</span>
      </label>

    </div>
  );
}
