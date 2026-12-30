import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getGrowth, saveGrowthSettings } from "../../api/insights.js";
import { formatDate } from "../../utils/format.js";

// বিশ্লেষণ → অগ্রগতি: অতিথির ধাপ ও স্কোর — how many guests on each step, step-ups in the period (per
// communicator), the cooling guests, the score settings. backend/app/guest_growth.group_report; the person's own scope.
const errText = (e, fallback) => e?.response?.data?.detail || fallback;
const input = "rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-xs";
const primary = "rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-bold text-white hover:bg-indigo-700 disabled:opacity-50";
const STEP_COLORS = ["bg-sky-500", "bg-indigo-500", "bg-violet-500", "bg-emerald-500"];

function Section({ title, right, children, testId }) {
  return (
    <section data-testid={testId} className="rounded-2xl border border-slate-200 bg-white p-3 sm:p-4">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-bold text-slate-800">{title}</h3>
        {right}
      </div>
      {children}
    </section>
  );
}

function Settings({ initial, canEdit, onSaved }) {
  const [s, setS] = useState(initial);
  const [msg, setMsg] = useState("");
  useEffect(() => setS(initial), [initial]);
  const weight = (k) => (
    <input type="number" min={0} max={100} className={`${input} w-16`} value={s.weights[k]} disabled={!canEdit} aria-label={`ওজন ${k}`}
      onChange={(e) => setS({ ...s, weights: { ...s.weights, [k]: Math.max(0, Math.min(100, Number(e.target.value) || 0)) } })} />
  );
  const num = (k, lo, hi) => (
    <input type="number" min={lo} max={hi} className={`${input} w-16`} value={s[k]} disabled={!canEdit}
      onChange={(e) => setS({ ...s, [k]: Math.max(lo, Math.min(hi, Number(e.target.value) || lo)) })} />
  );
  const save = () => saveGrowthSettings(s).then(({ data }) => { setMsg("সেভ হয়েছে ✓"); onSaved(data); })
    .catch((e) => setMsg(errText(e, "সেভ হয়নি")));
  return (
    <Section title="স্কোরের সেটিংস" right={canEdit ? <button type="button" className={primary} onClick={save}>সেভ</button> : null}>
      <div className="grid gap-2 text-xs text-slate-700 sm:grid-cols-2">
        <span className="flex flex-wrap items-center gap-2">ওজন — শেষ যোগাযোগ {weight("recency")} উপস্থিতি {weight("attendance")}</span>
        <span className="flex flex-wrap items-center gap-2">কল রিসিভ {weight("response")} ধাপ {weight("level")}</span>
        <label className="flex flex-wrap items-center gap-2">{num("cold_days", 3, 365)} দিন যোগাযোগ না থাকলে “ঠান্ডা”</label>
        <label className="flex flex-wrap items-center gap-2">৩০ দিনে স্কোর {num("drop_points", 1, 100)} কমলে “ঠান্ডা”</label>
      </div>
      {!canEdit && <p className="mt-2 text-[11px] text-slate-400">বদলাতে পারেন শুধু সুপার এডমিন।</p>}
      {msg && <p className="mt-1 text-xs font-semibold text-slate-700">{msg}</p>}
    </Section>
  );
}

export default function InsightsGrowth({ range }) {
  const [state, setState] = useState({ data: null, error: "", loading: true });
  const load = useCallback(() => {
    setState((s) => ({ ...s, loading: true, error: "" }));
    getGrowth(range).then(({ data }) => setState({ data, error: "", loading: false }))
      .catch((e) => setState({ data: null, error: errText(e, "লোড করা যায়নি"), loading: false }));
  }, [range]);
  useEffect(() => { load(); }, [load]);
  const d = state.data;
  const max = d ? Math.max(1, ...d.levels.map((l) => l.count)) : 1;

  return (
    <div className="flex flex-col gap-3" data-testid="growth-report">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-base font-bold text-slate-900">অতিথির ধাপ ও স্কোর</h2>
      </div>
      {state.error && <p className="rounded-lg bg-rose-50 px-3 py-2 text-sm font-semibold text-rose-700">{state.error}</p>}
      {state.loading && !d && <p className="py-4 text-center text-sm text-slate-400">লোড হচ্ছে…</p>}
      {d && (
        <>
          <div className="grid gap-3 lg:grid-cols-2">
            <Section title={`ধাপ অনুযায়ী অতিথি (মোট ${d.total})`} testId="growth-funnel">
              <ul className="flex flex-col gap-2">
                {d.levels.map((l, i) => (
                  <li key={l.key} className="flex items-center gap-2 text-xs">
                    <span className="w-24 flex-shrink-0 font-semibold text-slate-700">{l.label}</span>
                    <span className="h-5 flex-1 overflow-hidden rounded-md bg-slate-100">
                      <span className={`block h-full rounded-md ${STEP_COLORS[i]}`} style={{ width: `${(l.count / max) * 100}%` }} />
                    </span>
                    <span className="w-12 text-right font-bold text-slate-800">{l.count}</span>
                  </li>
                ))}
              </ul>
            </Section>
            <Section title="এই সময়ে ধাপ বদল" testId="growth-moves">
              <div className="mb-2 flex gap-3 text-xs">
                <span className="rounded-lg bg-emerald-50 px-2.5 py-1.5 font-bold text-emerald-700">▲ উঠেছেন {d.ups}</span>
                <span className="rounded-lg bg-rose-50 px-2.5 py-1.5 font-bold text-rose-700">▼ নেমেছেন {d.downs}</span>
              </div>
              {d.moves.length === 0 ? <p className="text-xs text-slate-400">এই সময়ে কেউ ধাপ বদলাননি</p> : (
                <ul className="flex flex-col gap-1 text-xs">
                  {d.moves.map((m) => (
                    <li key={`${m.from}-${m.to}`} className="flex justify-between gap-2">
                      <span className={m.up ? "text-emerald-700" : "text-rose-700"}>{m.from_label} → {m.to_label}</span>
                      <b className="text-slate-800">{m.count}</b>
                    </li>
                  ))}
                </ul>
              )}
              {d.by_person.length > 0 && (
                <table className="mt-3 w-full text-left text-xs">
                  <thead><tr className="border-b border-slate-200 text-slate-500"><th className="py-1 font-semibold">বাণীবাহক</th><th className="py-1 text-right font-semibold">উঠেছেন</th><th className="py-1 text-right font-semibold">নেমেছেন</th></tr></thead>
                  <tbody>
                    {d.by_person.map((p) => (
                      <tr key={p.user_id} className="border-b border-slate-100 last:border-b-0">
                        <td className="py-1 text-slate-700">{p.name}</td>
                        <td className="py-1 text-right font-bold text-emerald-700">{p.ups}</td>
                        <td className="py-1 text-right text-rose-700">{p.downs}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </Section>
          </div>
          <Section title={`ঠান্ডা হয়ে যাচ্ছেন (${d.cooling_total})`} testId="growth-cooling">
            {d.cooling.length === 0 ? <p className="py-2 text-center text-xs text-slate-400">কেউ নেই</p> : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[560px] text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 text-slate-500">
                      {["অতিথি", "ধাপ", "স্কোর", "৩০ দিনে", "শেষ যোগাযোগ", "পরের ফলোআপ", "কারণ"].map((h) => <th key={h} className="whitespace-nowrap px-2 py-1.5 font-semibold">{h}</th>)}
                    </tr>
                  </thead>
                  <tbody>
                    {d.cooling.map((c) => (
                      <tr key={c.id} className="border-b border-slate-100 last:border-b-0">
                        <td className="px-2 py-1.5"><Link to={`/admin/customers/${c.id}`} className="font-semibold text-indigo-700">{c.name}</Link></td>
                        <td className="px-2 py-1.5 text-slate-700">{c.level_label}</td>
                        <td className="px-2 py-1.5 font-bold text-slate-800">{c.score}</td>
                        <td className={`px-2 py-1.5 ${c.change_30d < 0 ? "text-rose-700" : "text-slate-500"}`}>{c.change_30d == null ? "—" : c.change_30d > 0 ? `+${c.change_30d}` : c.change_30d}</td>
                        <td className="px-2 py-1.5 text-slate-700">{c.last_contact_days} দিন আগে</td>
                        <td className="px-2 py-1.5 text-slate-700">{formatDate(c.next_followup_date, "—")}</td>
                        <td className="px-2 py-1.5 text-amber-700">{c.reason}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Section>
          <Settings initial={d.settings} canEdit={d.can_edit} onSaved={() => load()} />
        </>
      )}
    </div>
  );
}
