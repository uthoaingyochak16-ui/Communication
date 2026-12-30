import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { API_BASE } from "../api/guest.js";

// /feedback/:token — a guest's program feedback (0–10 + comment), once per personal link (backend/app/insights.py)
export default function ProgramFeedback() {
  const { token } = useParams();
  const [info, setInfo] = useState(null);
  const [error, setError] = useState("");
  const [score, setScore] = useState(null);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const url = `${API_BASE}/api/public/feedback/${encodeURIComponent(token || "")}`;

  useEffect(() => {
    fetch(url)
      .then(async (r) => {
        const body = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(body.detail || "লিংকটি সঠিক নয়");
        setInfo(body);
      })
      .catch((e) => setError(e.message || "লিংকটি খোলা যায়নি"));
  }, [url]);

  async function submit() {
    if (score == null) return;
    setBusy(true);
    setError("");
    try {
      const r = await fetch(url, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ score, comment }),
      });
      const body = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(body.detail || "জমা দেওয়া যায়নি");
      setDone(true);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-50 px-4 py-8 text-slate-800">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <h1 className="text-lg font-black text-slate-900">আপনার মতামত</h1>
        {info?.program && <p className="mt-1 text-sm text-slate-500">{info.program}</p>}
        {error && <p className="mt-3 rounded-lg bg-rose-50 px-3 py-2 text-sm font-semibold text-rose-700">{error}</p>}
        {!info && !error && <p className="mt-4 text-sm text-slate-400">লোড হচ্ছে…</p>}
        {info && (info.answered || done) && (
          <p className="mt-4 rounded-lg bg-emerald-50 px-3 py-3 text-sm font-semibold text-emerald-700">
            আপনার মতামত পেয়েছি — অনেক ধন্যবাদ।
          </p>
        )}
        {info && !info.answered && !done && (
          <>
            <p className="mt-4 text-sm font-semibold">
              এই প্রোগ্রামের কথা পরিচিত কাউকে বলার সম্ভাবনা কতটুকু? (০ = একেবারেই না, ১০ = অবশ্যই)
            </p>
            <div className="mt-3 grid grid-cols-6 gap-1.5 sm:grid-cols-11">
              {Array.from({ length: 11 }, (_, n) => (
                <button key={n} type="button" onClick={() => setScore(n)} aria-pressed={score === n}
                  className={`h-10 rounded-lg border text-sm font-bold ${score === n
                    ? "border-indigo-600 bg-indigo-600 text-white" : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"}`}>
                  {n}
                </button>
              ))}
            </div>
            <label className="mt-4 block text-sm font-semibold" htmlFor="fb-comment">কিছু বলতে চাইলে লিখুন (ঐচ্ছিক)</label>
            <textarea id="fb-comment" value={comment} onChange={(e) => setComment(e.target.value)} maxLength={2000} rows={4}
              className="mt-1 w-full rounded-lg border border-slate-200 px-3 py-2 text-sm" />
            <button type="button" disabled={score == null || busy} onClick={submit}
              className="mt-4 w-full rounded-lg bg-indigo-600 py-2.5 text-sm font-bold text-white disabled:opacity-50">
              {busy ? "জমা হচ্ছে…" : "জমা দিন"}
            </button>
          </>
        )}
      </div>
    </main>
  );
}
