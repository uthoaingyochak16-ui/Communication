import { useEffect, useState } from "react";
import { getProgressHint } from "../api/insights.js";

// Follow-up form: the chosen সমস্যা (Problem) → which পরামর্শ guests with it joined most (backend/app/guest_progress.hint,
// counts of the last year in the person's group, no names). A click picks that suggestion. Hidden when there is none.
export default function SuggestionHint({ problem, onPick }) {
  const [hint, setHint] = useState(null);
  useEffect(() => {
    if (!problem) { setHint(null); return undefined; }
    let alive = true;
    const t = setTimeout(() => {
      getProgressHint(problem).then(({ data }) => { if (alive) setHint(data); }).catch(() => { if (alive) setHint(null); });
    }, 250);
    return () => { alive = false; clearTimeout(t); };
  }, [problem]);
  if (!hint?.items?.length) return null;
  return (
    <div className="mt-1 rounded-lg bg-indigo-50/70 px-2 py-1 text-[11px] leading-snug text-indigo-800">
      💡 এই সমস্যার অতিথিরা বেশি যোগ দিয়েছেন:{" "}
      {hint.items.map((r, i) => (
        <span key={r.suggestion}>
          {i > 0 && ", "}
          <button type="button" className="font-bold underline decoration-dotted" onClick={() => onPick?.(r.suggestion)}
            title="পরামর্শে বসাতে চাপুন">{r.suggestion}</button>{" "}({r.rate}%, {r.joined}/{r.suggested})
        </span>
      ))}
    </div>
  );
}
