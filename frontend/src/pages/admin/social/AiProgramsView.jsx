import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getAiLiveData } from "../../../api/social.js";

// AI এজেন্ট → নলেজ বেস → প্রোগ্রাম (নিজে থেকে): exactly what the AI is told about programs right now. Nothing to
// type here: it is read from the published programs every time the AI answers, so a new / changed / finished
// program is right the same minute.
export default function AiProgramsView() {
  const [text, setText] = useState(null);
  useEffect(() => { getAiLiveData().then(({ data }) => setText(data.text || "")).catch(() => setText("")); }, []);
  const blocks = (text || "").split(/\n\n+/);
  const events = blocks.filter((b) => b.startsWith("EVENT"));
  const header = blocks.filter((b) => !b.startsWith("EVENT") && !b.startsWith("OPEN EVENTS"));
  return (
    <div className="space-y-3">
      <p className="flex items-center gap-1.5 text-xs text-[#475467]">
        <i className="ti ti-refresh-dot text-[#2554C7]" aria-hidden="true" />
        <span><Link to="/admin" className="font-semibold text-[#2554C7] hover:underline">প্রোগ্রাম</Link> সেকশন থেকে নিজে থেকে আসে — এখানে কিছু লিখতে হয় না।</span>
      </p>
      {text === null ? <p className="py-6 text-center text-sm text-[#667085]">লোড হচ্ছে…</p> : (
        <>
          <ul className="divide-y divide-[#F2F4F7] overflow-hidden rounded-xl border border-[#E4E7EC] bg-white">
            {events.length ? events.map((b) => {
              const [title, ...lines] = b.split("\n");
              return (
                <li key={title} className="px-4 py-2.5">
                  <p className="text-sm font-semibold text-[#101828]">{title.replace(/^EVENT \[id \d+\]:\s*/, "")}</p>
                  <p className="mt-0.5 text-xs leading-5 text-[#475467]">{lines.map((l) => l.replace(/^- /, "")).join(" · ")}</p>
                </li>
              );
            }) : <li className="px-4 py-6 text-center text-sm text-[#667085]">এখন কোনো খোলা প্রোগ্রাম নেই।</li>}
          </ul>
          {header.length > 0 && <p className="whitespace-pre-wrap text-xs text-[#667085]">{header.join("\n")}</p>}
        </>
      )}
    </div>
  );
}
