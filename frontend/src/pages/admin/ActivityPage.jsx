import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import useUrlState from "../../hooks/useUrlState.js";
import { useAdminPageTitle } from "../../components/AdminPageTitleContext.jsx";
import {
  getActivityDays, getActivityDigest, getActivityEvents, getActivitySettings, saveActivitySettings,
} from "../../api/activity.js";

// রিপোর্ট → দৈনিক পরিবর্তন: one day's summary + every change of that day (backend/app/activity_journal.py).
// What is shown is always the person's own scope: Super Admin all; group admin own group + global; others their own.
const SCOPE_TEXT = { all: "পুরো ফাউন্ডেশন", group: "আপনার গ্রুপ + সাধারণ", own: "শুধু আপনার নিজের পরিবর্তন" };
const NUMBER_LABELS = {
  new_guests: "নতুন অতিথি", new_conversations: "নতুন কথোপকথন", messages_in: "অতিথির মেসেজ", messages_out: "পাঠানো উত্তর",
  ai_replies: "AI-এর উত্তর", new_leads: "নতুন লিড", tasks_created: "নতুন করণীয়", tasks_completed: "সম্পন্ন করণীয়",
  followups_done: "সম্পন্ন ফলোআপ", registrations: "নতুন রেজিস্ট্রেশন", payments_success: "সফল পেমেন্ট",
  reports: "জমা পড়া রিপোর্ট", calls: "কল", ai_unanswered: "AI উত্তর দিতে পারেনি", team_messages: "টিম চ্যাট মেসেজ",
  notices: "নোটিশ", new_users: "নতুন ইউজার",
};
const ACTION_STYLE = {
  create: "bg-emerald-50 text-emerald-700", update: "bg-sky-50 text-sky-700", delete: "bg-rose-50 text-rose-700",
};
const PAGE = 100;

const errText = (e, fallback) => e?.response?.data?.detail || fallback;

function Stat({ label, value, tone = "text-slate-800" }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white px-3 py-2.5">
      <div className="text-[11px] font-semibold text-slate-500">{label}</div>
      <div className={`text-lg font-bold ${tone}`}>{value}</div>
    </div>
  );
}

function KeepSetting() {
  const [s, setS] = useState(null);
  const [value, setValue] = useState("");
  const [msg, setMsg] = useState("");
  useEffect(() => {
    getActivitySettings().then(({ data }) => { setS(data); setValue(String(data.keep_days)); }).catch(() => {});
  }, []);
  if (!s) return null;
  const save = async () => {
    setMsg("");
    try {
      const { data } = await saveActivitySettings(Number(value));
      setS({ ...s, keep_days: data.keep_days });
      setMsg("সেভ হয়েছে");
    } catch (e) {
      setMsg(errText(e, "সেভ হয়নি"));
    }
  };
  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-4 text-xs text-slate-600">
      <div className="mb-1 text-sm font-bold text-slate-700">মূল তালিকা ও আর্কাইভ</div>
      <p>
        {s.keep_days} দিনের পুরোনো পরিবর্তন আর্কাইভে সরে যায় — মোছা হয় না, এখানে আগের মতোই খোলা যায়।
        দিনের সারাংশ সবসময় থাকে। এখন আর্কাইভে: {s.archived}টি।
      </p>
      {s.can_change && (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <input type="number" min={s.min} max={s.max} value={value} onChange={(e) => setValue(e.target.value)}
            className="w-24 rounded-lg border border-slate-200 px-2 py-1.5 text-xs" aria-label="কত দিন" />
          <span>দিন</span>
          <button type="button" onClick={save}
            className="rounded-full bg-indigo-600 px-4 py-1.5 text-xs font-bold text-white hover:bg-indigo-500">সেভ</button>
          {msg && <span className="font-semibold">{msg}</span>}
        </div>
      )}
    </div>
  );
}

export default function ActivityPage() {
  useAdminPageTitle("দৈনিক পরিবর্তন");
  const [day, setDay] = useUrlState("date", "");
  const [kind, setKind] = useUrlState("kind", "");
  const [days, setDays] = useState([]);
  const [digest, setDigest] = useState(null);
  const [events, setEvents] = useState({ total: 0, results: [] });
  const [loading, setLoading] = useState(true);
  const [moreLoading, setMoreLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    getActivityDays(30).then(({ data }) => setDays(data.days || [])).catch(() => {});
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [d, e] = await Promise.all([
        getActivityDigest(day || undefined),
        getActivityEvents({ date: day || undefined, kind: kind || undefined, limit: PAGE }),
      ]);
      setDigest(d.data);
      setEvents(e.data);
    } catch (e) {
      setError(errText(e, "লোড হয়নি — আবার চেষ্টা করুন"));
    } finally {
      setLoading(false);
    }
  }, [day, kind]);

  useEffect(() => { load(); }, [load]);

  const loadMore = async () => {
    setMoreLoading(true);
    try {
      const { data } = await getActivityEvents({ date: day || undefined, kind: kind || undefined, limit: PAGE, offset: events.results.length });
      setEvents((prev) => ({ total: data.total, results: [...prev.results, ...data.results] }));
    } catch (e) {
      setError(errText(e, "আরও লোড হয়নি"));
    } finally {
      setMoreLoading(false);
    }
  };

  const shown = digest?.day || day;
  const numbers = digest?.numbers ? Object.entries(digest.numbers).filter(([, n]) => n) : [];

  return (
    <div className="mx-auto w-full max-w-6xl px-1 py-1 sm:px-3 sm:py-3 lg:flex lg:h-full lg:flex-col">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Link to="/admin/reports" className="back-button">রিপোর্টে ফিরে যান</Link>
        {digest && <span className="rounded-full bg-indigo-50 px-3 py-1 text-xs font-bold text-indigo-700">{SCOPE_TEXT[digest.scope]}</span>}
      </div>

      <div className="grid gap-3 lg:min-h-0 lg:flex-1 lg:grid-cols-[220px_minmax(0,1fr)] lg:grid-rows-[minmax(0,1fr)]">
        {/* days: a row of chips on a phone, a list on a computer */}
        <nav aria-label="দিন" className="flex gap-1.5 overflow-x-auto pb-1 lg:min-h-0 lg:flex-col lg:overflow-y-auto lg:overscroll-contain lg:pb-1 lg:pr-1">
          {days.map((d, i) => (
            <button key={d.day} type="button" onClick={() => setDay(i === 0 ? "" : d.day, { extra: { kind: "" } })}
              className={`flex shrink-0 items-center justify-between gap-3 rounded-xl border px-3 py-2 text-left text-xs font-semibold transition-colors ${
                (shown === d.day) ? "border-indigo-300 bg-indigo-50 text-indigo-700" : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"}`}>
              <span>{i === 0 ? "আজ" : i === 1 ? "গতকাল" : d.day}</span>
              <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] text-slate-500">{d.events}</span>
            </button>
          ))}
          <label className="flex shrink-0 items-center gap-2 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs text-slate-500">
            অন্য দিন
            <input type="date" value={day} onChange={(e) => setDay(e.target.value, { extra: { kind: "" } })} className="min-w-0 bg-transparent text-xs" />
          </label>
        </nav>

        <div className="min-h-0 min-w-0 space-y-3 lg:overflow-y-auto lg:overscroll-contain lg:pr-1">
          {error && <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</div>}
          {loading && !digest && <div className="py-10 text-center text-sm text-slate-400">লোড হচ্ছে…</div>}
          <KeepSetting />
          {digest && (
            <>
              <div className="rounded-2xl border border-slate-200 bg-white p-4">
                <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
                  <h2 className="text-base font-bold text-slate-800">{digest.day} — দিনের সারাংশ</h2>
                  <span className="text-[11px] font-semibold text-slate-400">{digest.live ? "আজ — এখন পর্যন্ত" : "দিন শেষের সংরক্ষিত সারাংশ"}</span>
                </div>
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                  <Stat label="মোট পরিবর্তন" value={digest.total} />
                  <Stat label="নতুন" value={digest.actions.create} tone="text-emerald-700" />
                  <Stat label="বদল" value={digest.actions.update} tone="text-sky-700" />
                  <Stat label="মোছা" value={digest.actions.delete} tone="text-rose-700" />
                </div>
                {digest.changes.length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    <button type="button" onClick={() => setKind("")}
                      className={`rounded-full px-3 py-1 text-xs font-bold ${!kind ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-600"}`}>সব</button>
                    {digest.changes.map((c) => (
                      <button key={c.kind} type="button" onClick={() => setKind(c.kind === kind ? "" : c.kind)}
                        className={`rounded-full px-3 py-1 text-xs font-bold ${kind === c.kind ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-600 hover:bg-slate-200"}`}>
                        {c.label} · {c.total}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {numbers.length > 0 && (
                <div className="rounded-2xl border border-slate-200 bg-white p-4">
                  <h3 className="mb-2 text-sm font-bold text-slate-700">দিনের সংখ্যা</h3>
                  <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4">
                    {numbers.map(([k, n]) => <Stat key={k} label={NUMBER_LABELS[k] || k} value={n} />)}
                  </div>
                </div>
              )}

              {digest.group_numbers.length > 0 && (
                <div className="rounded-2xl border border-slate-200 bg-white p-4 text-xs text-slate-600">
                  <h3 className="mb-2 text-sm font-bold text-slate-700">গ্রুপের সংখ্যা</h3>
                  {digest.group_numbers.map((g) => (
                    <div key={g.group_id} className="py-1">
                      <b className="text-slate-700">{g.name}</b>: নতুন করণীয় {g.tasks_created} · সম্পন্ন {g.tasks_completed} · রিপোর্ট {g.reports}
                    </div>
                  ))}
                </div>
              )}

              <div className="rounded-2xl border border-slate-200 bg-white">
                <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
                  <h3 className="text-sm font-bold text-slate-700">প্রতিটি পরিবর্তন</h3>
                  <span className="text-[11px] text-slate-400">{events.total}টি</span>
                </div>
                {events.results.length === 0 && <div className="px-4 py-8 text-center text-sm text-slate-400">এই দিনে কোনো পরিবর্তন নেই</div>}
                <ul className="divide-y divide-slate-100">
                  {events.results.map((e) => (
                    <li key={`${e.id}-${e.at}`} className="flex flex-wrap items-center gap-x-2 gap-y-1 px-4 py-2 text-xs text-slate-600">
                      <span className="w-14 shrink-0 font-mono text-slate-400">{e.at}</span>
                      <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${ACTION_STYLE[e.action] || "bg-slate-100"}`}>{e.action_label}</span>
                      <span className="font-semibold text-slate-700">{e.kind_label}</span>
                      {e.label ? <span className="min-w-0 truncate">“{e.label}”</span> : e.entity_id && <span className="text-slate-400">#{e.entity_id}</span>}
                      {e.fields.length > 0 && <span className="min-w-0 break-all text-slate-400">({e.fields.join(", ")})</span>}
                      <span className="ml-auto text-slate-500">{e.actor}{e.group ? ` · ${e.group}` : ""}</span>
                    </li>
                  ))}
                </ul>
                {events.results.length < events.total && (
                  <div className="p-3 text-center">
                    <button type="button" onClick={loadMore} disabled={moreLoading}
                      className="rounded-full border border-slate-200 px-4 py-1.5 text-xs font-bold text-slate-600 hover:bg-slate-50 disabled:opacity-50">
                      {moreLoading ? "লোড হচ্ছে…" : "আরও দেখুন"}
                    </button>
                  </div>
                )}
              </div>

              {(digest.releases.length > 0 || digest.people.length > 0) && (
                <div className="grid gap-3 md:grid-cols-2">
                  {digest.releases.length > 0 && (
                    <div className="rounded-2xl border border-slate-200 bg-white p-4 text-xs text-slate-600">
                      <h3 className="mb-2 text-sm font-bold text-slate-700">সফটওয়্যার আপডেট</h3>
                      {digest.releases.map((r) => (
                        <details key={r.version} className="py-1">
                          <summary className="cursor-pointer font-semibold text-slate-700">
                            {r.at} · সংস্করণ {r.version}{r.migration ? ` · database ${r.migration}` : ""}
                            {r.first ? " · প্রথম রেকর্ড" : ` · ${r.added.length + r.changed.length + r.removed.length}টি ফাইল`}
                          </summary>
                          <ul className="mt-1 space-y-0.5 break-all pl-4">
                            {r.added.map((f) => <li key={`a${f}`}>+ {f}</li>)}
                            {r.changed.map((f) => <li key={`c${f}`}>~ {f}</li>)}
                            {r.removed.map((f) => <li key={`r${f}`}>− {f}</li>)}
                          </ul>
                        </details>
                      ))}
                    </div>
                  )}
                  {digest.people.length > 0 && (
                    <div className="rounded-2xl border border-slate-200 bg-white p-4 text-xs text-slate-600">
                      <h3 className="mb-2 text-sm font-bold text-slate-700">কে কতটি পরিবর্তন করেছেন</h3>
                      {digest.people.map((p) => (
                        <div key={p.id || "system"} className="flex justify-between py-0.5">
                          <span>{p.name || "—"}</span><b>{p.n}</b>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
