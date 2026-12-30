import { useEffect, useState } from "react";
import { getNextAction } from "../api/insights.js";

// Guest profile: the suggested next step (backend/app/insights.py, rule-based, no AI model); hidden when it cannot
// be loaded. The lead score is NOT shown here (user's request) — it stays in বিশ্লেষণ → লিড স্কোর.
export default function NextActionBar({ customerId, refreshKey }) {
  const [data, setData] = useState(null);
  useEffect(() => {
    let alive = true;
    getNextAction(customerId).then(({ data: d }) => { if (alive) setData(d); }).catch(() => { if (alive) setData(null); });
    return () => { alive = false; };
  }, [customerId, refreshKey]);
  if (!data?.next_action) return null;
  return (
    <div className="flex flex-shrink-0 flex-wrap items-center gap-2 rounded-xl border border-indigo-100 bg-indigo-50/60 px-3 py-1.5 text-xs">
      <span className="font-bold text-indigo-700">পরের করণীয়:</span>
      <span className="min-w-0 flex-1 text-slate-700">{data.next_action}</span>
    </div>
  );
}
