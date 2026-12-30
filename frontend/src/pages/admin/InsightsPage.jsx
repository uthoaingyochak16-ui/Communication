import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import useUrlState from "../../hooks/useUrlState.js";
import usePermissions from "../../hooks/usePermissions.js";
import InsightsProgress from "./InsightsProgress.jsx";
import {
  deleteInsightView, dismissDuplicate, downloadSegment, getCohorts, getDistricts, getDuplicates, getFeedback,
  getForecast, getFunnel, getInsightPrograms, getInsightSettings, getInsightViews, getInsightsOverview, getLeadScores,
  getSla, getSources, getTeam, getTeamMembers, getTopics, makeFeedbackLinks, runSegment, saveInsightSettings, saveInsightView,
  segmentFollowups,
} from "../../api/insights.js";

// বিশ্লেষণ (/admin/insights) — backend/app/insights.py. Every number is the person's own scope:
// Super Admin all; group admin own group + global; others only their own leads / guests.
const TABS = [
  ["overview", "সারসংক্ষেপ"], ["progress", "অগ্রগতি"], ["funnel", "ফানেল"], ["sources", "উৎস"], ["leads", "লিড স্কোর"], ["team", "টিম"],
  ["forecast", "পূর্বাভাস"], ["districts", "এলাকা"], ["topics", "প্রশ্ন ও মনোভাব"], ["cohorts", "ফিরে আসা"],
  ["duplicates", "ডুপ্লিকেট"], ["segment", "সেগমেন্ট"], ["feedback", "মতামত (NPS)"], ["settings", "সেটিংস"],
];
const SCOPE_TEXT = { all: "পুরো ফাউন্ডেশন", group: "আপনার গ্রুপ + সাধারণ", own: "শুধু আপনার নিজের লিড / অতিথি" };
const WEEKDAYS = ["সোমবার", "মঙ্গলবার", "বুধবার", "বৃহস্পতিবার", "শুক্রবার", "শনিবার", "রবিবার"];
const errText = (e, fallback) => e?.response?.data?.detail || fallback;
const pct = (v) => (v == null ? "—" : `${v}%`);
const day = (d) => d.toISOString().slice(0, 10);

function daysAgo(n) {
  const d = new Date();
  d.setDate(d.getDate() - n);
  return day(d);
}

function useLoad(fn, deps) {
  const [state, setState] = useState({ data: null, error: "", loading: true });
  const reload = useCallback(() => {
    setState((s) => ({ ...s, loading: true, error: "" }));
    fn().then(({ data }) => setState({ data, error: "", loading: false }))
      .catch((e) => setState({ data: null, error: errText(e, "লোড করা যায়নি"), loading: false }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  useEffect(() => { reload(); }, [reload]);
  return { ...state, reload };
}

function Box({ title, children, right }) {
  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-3 sm:p-4">
      {(title || right) && (
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-bold text-slate-800">{title}</h3>
          {right}
        </div>
      )}
      {children}
    </section>
  );
}

function Stat({ label, value, suffix = "", alert }) {
  return (
    <div className={`rounded-xl border px-3 py-2.5 ${alert ? "border-rose-200 bg-rose-50" : "border-slate-200 bg-white"}`}>
      <div className="text-[11px] font-semibold text-slate-500">{label}</div>
      <div className={`text-lg font-bold ${alert ? "text-rose-700" : "text-slate-800"}`}>{value == null ? "—" : value}{value == null ? "" : suffix}</div>
    </div>
  );
}

function Table({ columns, rows, empty = "কিছু নেই" }) {
  if (!rows?.length) return <p className="py-3 text-center text-xs text-slate-400">{empty}</p>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[480px] text-left text-xs">
        <thead>
          <tr className="border-b border-slate-200 text-slate-500">
            {columns.map(([key, label]) => <th key={key} className="whitespace-nowrap px-2 py-1.5 font-semibold">{label}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={row.id || row.key || i} className="border-b border-slate-100 last:border-b-0">
              {columns.map(([key, , render]) => (
                <td key={key} className="px-2 py-1.5 align-top text-slate-700">{render ? render(row) : (row[key] ?? "—")}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function State({ s, children }) {
  if (s.loading && !s.data) return <p className="py-6 text-center text-sm text-slate-400">লোড হচ্ছে…</p>;
  if (s.error) return <p className="rounded-lg bg-rose-50 px-3 py-2 text-sm font-semibold text-rose-700">{s.error}</p>;
  return s.data ? children(s.data) : null;
}

function PeriodBar({ range, setRange }) {
  const presets = [[7, "৭ দিন"], [30, "৩০ দিন"], [90, "৯০ দিন"]];
  return (
    <div className="flex flex-wrap items-center gap-1.5 text-xs">
      {presets.map(([n, label]) => {
        const active = range.start === daysAgo(n - 1) && range.end === daysAgo(0);
        return (
          <button key={n} type="button" onClick={() => setRange({ start: daysAgo(n - 1), end: daysAgo(0) })}
            className={`rounded-lg border px-2.5 py-1.5 font-semibold ${active ? "border-indigo-600 bg-indigo-600 text-white" : "border-slate-200 bg-white text-slate-600"}`}>
            {label}
          </button>
        );
      })}
      <input type="date" aria-label="শুরু" value={range.start} max={range.end}
        onChange={(e) => e.target.value && setRange({ ...range, start: e.target.value })}
        className="rounded-lg border border-slate-200 bg-white px-2 py-1" />
      <span className="text-slate-400">—</span>
      <input type="date" aria-label="শেষ" value={range.end} min={range.start}
        onChange={(e) => e.target.value && setRange({ ...range, end: e.target.value })}
        className="rounded-lg border border-slate-200 bg-white px-2 py-1" />
    </div>
  );
}

/* ── সারসংক্ষেপ ── */
function Overview({ range }) {
  const s = useLoad(() => getInsightsOverview(range), [range.start, range.end]);
  const [picking, setPicking] = useState(false);
  const [chosen, setChosen] = useState(null);
  const [msg, setMsg] = useState("");
  return (
    <State s={s}>
      {(d) => {
        const cards = chosen || d.dashboard?.config?.cards || d.all_cards;
        const save = async () => {
          setMsg("");
          try {
            await saveInsightView({ is_dashboard: true, config: { cards } });
            setPicking(false);
            setMsg("সেভ হয়েছে");
            s.reload();
          } catch (e) {
            setMsg(errText(e, "সেভ হয়নি"));
          }
        };
        return (
          <div className="flex flex-col gap-3">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
              <span>হিসাবের পরিধি: <b>{SCOPE_TEXT[d.scope]}</b></span>
              <button type="button" onClick={() => { setPicking((v) => !v); setChosen(cards); }}
                className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 font-semibold text-slate-600">
                {picking ? "বন্ধ" : "কার্ড বাছুন"}
              </button>
            </div>
            {picking && (
              <Box title="কোন কার্ড দেখাবেন (শুধু আপনার জন্য)">
                <div className="flex flex-wrap gap-2 text-xs">
                  {d.all_cards.map((key) => (
                    <label key={key} className="flex items-center gap-1.5 rounded-lg border border-slate-200 px-2 py-1">
                      <input type="checkbox" checked={(chosen || []).includes(key)}
                        onChange={(e) => setChosen((c) => (e.target.checked ? [...(c || []), key] : (c || []).filter((x) => x !== key)))} />
                      {d.cards[key]?.label}
                    </label>
                  ))}
                </div>
                <button type="button" onClick={save} className="mt-2 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-bold text-white">সেভ</button>
              </Box>
            )}
            {msg && <p className="text-xs font-semibold text-emerald-700">{msg}</p>}
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5">
              {cards.filter((k) => d.cards[k]).map((k) => <Stat key={k} {...d.cards[k]} />)}
            </div>
            <Box title={`গত ৭ দিন (${d.insight.from} — ${d.insight.to})`}>
              <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">
                {d.insight.lines.map((line) => <li key={line}>{line}</li>)}
              </ul>
              <p className="mt-2 text-[11px] text-slate-400">এই সারাংশ প্রতি সপ্তাহে বেলে (নোটিফিকেশন) আসে — সুপার এডমিন ও গ্রুপ এডমিনের কাছে।</p>
            </Box>
            <Waiting />
          </div>
        );
      }}
    </State>
  );
}

function Waiting() {
  const s = useLoad(() => getSla(), []);
  return (
    <State s={s}>
      {(d) => (
        <div className="grid gap-3 lg:grid-cols-2">
          <Box title={`উত্তরের অপেক্ষায় (${d.sla_minutes} মিনিটের বেশি)`}>
            <Table rows={d.waiting} empty="কেউ অপেক্ষায় নেই ✓" columns={[
              ["name", "অতিথি", (r) => <Link className="font-semibold text-indigo-700" to={`/admin/social?tab=inbox&c=${r.contact_id}`}>{r.name}</Link>],
              ["minutes", "কত মিনিট", (r) => <span className="font-bold text-rose-700">{r.minutes}</span>],
              ["assignee", "দায়িত্বে"], ["channel", "চ্যানেল"],
            ]} />
          </Box>
          <Box title="তারিখ পেরিয়ে যাওয়া ফলোআপ">
            <Table rows={d.overdue_followups} empty="পেরিয়ে যাওয়া ফলোআপ নেই ✓" columns={[["name", "কার"], ["count", "কয়টি"]]} />
          </Box>
        </div>
      )}
    </State>
  );
}

/* ── ফানেল ── */
function Funnel({ range, programs }) {
  const [projectId, setProjectId] = useState("");
  const s = useLoad(() => getFunnel({ ...range, project_id: projectId || undefined }), [range.start, range.end, projectId]);
  return (
    <div className="flex flex-col gap-3">
      <select value={projectId} onChange={(e) => setProjectId(e.target.value)} aria-label="প্রোগ্রাম"
        className="w-full max-w-xs rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-xs">
        <option value="">সব লিড</option>
        {programs.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
      </select>
      <State s={s}>
        {(d) => (
          <>
            <Box title="লিড থেকে উপস্থিতি পর্যন্ত">
              <div className="flex flex-col gap-1.5">
                {d.steps.map((st) => (
                  <div key={st.key} className="grid grid-cols-[9rem_1fr_auto] items-center gap-2 text-xs sm:grid-cols-[13rem_1fr_auto]">
                    <span className="font-semibold text-slate-700">{st.label}</span>
                    <div className="h-5 overflow-hidden rounded bg-slate-100">
                      <div className="h-full rounded bg-indigo-500" style={{ width: `${Math.max(st.of_leads || 0, st.count ? 2 : 0)}%` }} />
                    </div>
                    <span className="whitespace-nowrap font-bold text-slate-800">
                      {st.count} <span className="font-normal text-slate-400">{st.of_previous != null ? `(${st.of_previous}% আগের ধাপের)` : ""}</span>
                    </span>
                  </div>
                ))}
              </div>
              {d.leak && (
                <p className="mt-3 rounded-lg bg-amber-50 px-3 py-2 text-xs font-semibold text-amber-800">
                  সবচেয়ে বেশি হারাচ্ছে: “{d.leak.after}” থেকে “{d.leak.step}” — {d.leak.lost} জন। এখানে কাজ করলে ফল সবচেয়ে বেশি বাড়বে।
                </p>
              )}
              <p className="mt-2 text-[11px] text-slate-400">
                লিডের আগে: নতুন কথোপকথন {d.before_leads.inbox_conversations}, সোশ্যাল লিড {d.before_leads.social_leads}।
                এই সময়ে প্রোগ্রামে মোট রেজিস্ট্রেশন {d.programs.registrations}, পেমেন্ট {d.programs.paid}, উপস্থিত {d.programs.attended}।
                প্রতিটি ধাপে = এই ধাপে বা তার পরের ধাপে পৌঁছেছেন (নিজে রেজিস্ট্রেশন করলে আগের ধাপেও গোনা হয়);
                “রেজিস্ট্রেশন করেছেন” = লিড আসার পরে যেকোনো প্রোগ্রামে; পেমেন্ট ও উপস্থিতি রেজিস্ট্রেশন করা লিডের মধ্যে।
              </p>
            </Box>
            <Box title="কার লিডে কী হলো">
              <Table rows={d.people} columns={[
                ["name", "নাম"], ["leads", "লিড"], ["contacted", "যোগাযোগ"], ["received", "কল রিসিভ"],
                ["interested", "আগ্রহী"], ["converted", "রেজিস্ট্রেশন"], ["conversion", "রূপান্তর", (r) => pct(r.conversion)],
                ["dropped", "ড্রপ"],
              ]} />
            </Box>
          </>
        )}
      </State>
    </div>
  );
}

/* ── উৎস ── */
function Sources({ range }) {
  const s = useLoad(() => getSources(range), [range.start, range.end]);
  return (
    <State s={s}>
      {(d) => (
        <div className="grid gap-3 lg:grid-cols-2">
          <Box title="লিড কোথা থেকে এসেছে">
            <Table rows={d.lead_sources} columns={[["source", "উৎস"], ["leads", "লিড"], ["converted", "রেজিস্ট্রেশন"],
              ["conversion", "রূপান্তর", (r) => pct(r.conversion)], ["paid", "পেমেন্ট"]]} />
          </Box>
          <Box title="সোশ্যাল Page / নম্বর অনুযায়ী লিড">
            <Table rows={d.pages} columns={[["page", "Page"], ["leads", "লিড"], ["by_ai", "AI নিয়েছে"],
              ["sent_to_tasks", "করণীয়তে গেছে"], ["converted", "রেজিস্ট্রেশন"], ["conversion", "রূপান্তর", (r) => pct(r.conversion)]]} />
          </Box>
          <Box title="রেজিস্ট্রেশন কীভাবে এসেছে">
            <Table rows={d.registration_sources} columns={[["source", "পথ"], ["registrations", "রেজিস্ট্রেশন"], ["paid", "পেমেন্ট"], ["attended", "উপস্থিত"]]} />
          </Box>
          <Box title="প্রোগ্রাম অনুযায়ী">
            <Table rows={d.programs} columns={[["program", "প্রোগ্রাম"], ["registrations", "রেজিস্ট্রেশন"], ["paid", "পেমেন্ট"],
              ["attended", "উপস্থিত"], ["attend_rate", "উপস্থিতির হার", (r) => pct(r.attend_rate)]]} />
          </Box>
        </div>
      )}
    </State>
  );
}

/* ── লিড স্কোর ── */
const LEVELS = { hot: ["হট", "bg-rose-100 text-rose-700"], warm: ["মাঝারি", "bg-amber-100 text-amber-700"], cold: ["ঠান্ডা", "bg-slate-100 text-slate-600"] };

function Leads({ members }) {
  const [who, setWho] = useState("");
  const [level, setLevel] = useState("");
  const s = useLoad(() => getLeadScores({ limit: 300, assigned_to: who || undefined }), [who]);
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-2 text-xs">
        {members.length > 1 && (
          <select value={who} onChange={(e) => setWho(e.target.value)} aria-label="কার লিড" className="rounded-lg border border-slate-200 bg-white px-2 py-1.5">
            <option value="">সবার</option>
            {members.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
          </select>
        )}
        {["", "hot", "warm", "cold"].map((k) => (
          <button key={k || "all"} type="button" onClick={() => setLevel(k)}
            className={`rounded-lg border px-2.5 py-1.5 font-semibold ${level === k ? "border-indigo-600 bg-indigo-600 text-white" : "border-slate-200 bg-white text-slate-600"}`}>
            {k ? `${LEVELS[k][0]} (${s.data?.levels?.[k] ?? 0})` : `সব (${s.data?.total ?? 0})`}
          </button>
        ))}
      </div>
      <State s={s}>
        {(d) => (
          <Box title="খোলা লিড — বেশি সম্ভাবনার লিড আগে">
            <Table rows={d.results.filter((r) => !level || r.level === level)} empty="খোলা কোনো লিড নেই" columns={[
              ["score", "স্কোর", (r) => <span className={`rounded-full px-2 py-0.5 font-bold ${LEVELS[r.level][1]}`} title={r.reasons.join("\n")}>{r.score}</span>],
              ["name", "অতিথি", (r) => <Link className="font-semibold text-indigo-700" to={`/admin/customers/${r.customer_id}`}>{r.name}</Link>],
              ["stage", "স্টেজ"], ["assignee", "দায়িত্বে"],
              ["next_action", "পরের করণীয়", (r) => <span className="text-slate-700">{r.next_action}</span>],
              ["reasons", "কেন", (r) => <span className="text-[11px] text-slate-500">{r.reasons.join(" · ") || "—"}</span>],
            ]} />
            <p className="mt-2 text-[11px] text-slate-400">
              স্কোর নিয়ম দিয়ে হিসাব (AI মডেল নয়): স্টেজ, আগের রেজিস্ট্রেশন / উপস্থিতি, গত ১৪ দিনের ইনবক্স মেসেজ, কল রিসিভ, নতুন লিড, Most Important;
              না-ধরা কল ৩+ হলে কমে; ড্রপ = ০। ৬০+ হট, ৩৫–৫৯ মাঝারি।
            </p>
          </Box>
        )}
      </State>
    </div>
  );
}

/* ── টিম ── */
function Team({ range }) {
  const s = useLoad(() => getTeam(range), [range.start, range.end]);
  return (
    <State s={s}>
      {(d) => (
        <Box title="কাজের মান">
          <Table rows={d.people} columns={[
            ["name", "নাম"], ["leads", "নতুন লিড"], ["converted", "রেজিস্ট্রেশন"], ["conversion", "রূপান্তর", (r) => pct(r.conversion)],
            ["calls", "কল"], ["received_rate", "রিসিভের হার", (r) => pct(r.received_rate)],
            ["avg_call_minutes", "গড় কল (মিনিট)"],
            ["overdue", "পেরোনো ফলোআপ", (r) => <span className={r.overdue ? "font-bold text-rose-700" : ""}>{r.overdue}</span>],
            ["inbox_replies", "ইনবক্স উত্তর"], ["median_reply_minutes", "উত্তর দিতে (মিনিট, মাঝামাঝি)"], ["dropped", "ড্রপ"],
          ]} />
          <p className="mt-2 text-[11px] text-slate-400">উত্তরের সময়: অতিথির মেসেজ থেকে এই মানুষের উত্তর পর্যন্ত; AI-এর উত্তর কারো নামে ধরা হয় না।</p>
        </Box>
      )}
    </State>
  );
}

/* ── পূর্বাভাস ── */
const STATUS = {
  behind: ["লক্ষ্যের পেছনে", "bg-rose-100 text-rose-700"], on_track: ["ঠিক পথে", "bg-emerald-100 text-emerald-700"],
  full: ["পূর্ণ", "bg-indigo-100 text-indigo-700"], no_target: ["সীমা নেই", "bg-slate-100 text-slate-600"],
};

function Forecast() {
  const s = useLoad(() => getForecast(), []);
  return (
    <State s={s}>
      {(d) => (
        <div className="grid gap-3 lg:grid-cols-2">
          {!d.programs.length && <p className="text-sm text-slate-400">সামনে কোনো প্রকাশিত প্রোগ্রাম নেই।</p>}
          {d.programs.map((p) => (
            <Box key={p.project_id} title={p.program}
              right={<span className={`rounded-full px-2 py-0.5 text-[11px] font-bold ${STATUS[p.status][1]}`}>{STATUS[p.status][0]}</span>}>
              <div className="grid grid-cols-3 gap-2 text-xs">
                <Stat label="এখন পর্যন্ত" value={p.registrations} />
                <Stat label={`আনুমানিক (${p.days_left} দিন পর)`} value={p.expected} />
                <Stat label="সীমা" value={p.target} />
              </div>
              <p className="mt-2 text-xs text-slate-600">
                গত ৭ দিনে {p.last7}টি (আগের ৭ দিনে {p.prev7}টি), দিনে গড়ে {p.per_day}টি।
                {p.need_per_day ? ` সীমায় পৌঁছাতে দিনে ${p.need_per_day}টি দরকার।` : ""}
              </p>
              <div className="mt-2 h-40">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={p.series}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="date" tick={{ fontSize: 10 }} tickFormatter={(v) => v.slice(5)} />
                    <YAxis tick={{ fontSize: 10 }} width={32} allowDecimals={false} />
                    <Tooltip />
                    <Line type="monotone" dataKey="total" name="মোট" stroke="#4f46e5" dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </Box>
          ))}
        </div>
      )}
    </State>
  );
}

/* ── এলাকা ── */
function Districts({ range }) {
  const s = useLoad(() => getDistricts(range), [range.start, range.end]);
  return (
    <State s={s}>
      {(d) => {
        const max = Math.max(1, ...d.rows.map((r) => r.guests));
        return (
          <Box title="জেলা অনুযায়ী অতিথি (সব সময়ের) ও রেজিস্ট্রেশন (বাছা সময়ের)">
            <div className="flex flex-col gap-1">
              {d.rows.map((r) => (
                <div key={r.district} className="grid grid-cols-[7rem_1fr_auto] items-center gap-2 text-xs">
                  <span className="font-semibold text-slate-700">{r.district}</span>
                  <div className="h-4 overflow-hidden rounded bg-slate-100">
                    <div className="h-full rounded bg-emerald-500" style={{ width: `${(100 * r.guests) / max}%` }} />
                  </div>
                  <span className="whitespace-nowrap text-slate-600">{r.guests} জন · {pct(r.share)} · রেজি. {r.registrations}</span>
                </div>
              ))}
            </div>
            {!d.rows.length && <p className="text-xs text-slate-400">জেলা বোঝা যায় এমন ঠিকানা নেই।</p>}
            <p className="mt-2 text-[11px] text-slate-400">ঠিকানা থেকে জেলা বোঝা যায়নি: {d.unknown_guests} জন অতিথি, {d.unknown_registrations}টি রেজিস্ট্রেশন।</p>
          </Box>
        );
      }}
    </State>
  );
}

/* ── প্রশ্ন ও মনোভাব ── */
function Topics({ range }) {
  const s = useLoad(() => getTopics(range), [range.start, range.end]);
  return (
    <State s={s}>
      {(d) => (
        <div className="grid gap-3 lg:grid-cols-2">
          <Box title={`অতিথিরা কী নিয়ে লিখছেন (${d.messages}টি মেসেজ)`}>
            <Table rows={d.topics} empty="মেসেজ নেই" columns={[["topic", "বিষয়"], ["count", "মেসেজ"], ["share", "অংশ", (r) => pct(r.share)]]} />
          </Box>
          <Box title="মনোভাব">
            <div className="grid grid-cols-3 gap-2">
              <Stat label="সন্তুষ্ট" value={d.mood_pct.positive} suffix="%" />
              <Stat label="সাধারণ" value={d.mood_pct.neutral} suffix="%" />
              <Stat label="অসন্তুষ্ট" value={d.mood_pct.negative} suffix="%" alert={d.mood.negative > 0} />
            </div>
            {d.weekly.length > 0 && (
              <div className="mt-2 h-40">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={d.weekly}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="week" tick={{ fontSize: 10 }} tickFormatter={(v) => v.slice(5)} />
                    <YAxis tick={{ fontSize: 10 }} width={32} allowDecimals={false} />
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    <Bar dataKey="positive" name="সন্তুষ্ট" stackId="m" fill="#10b981" />
                    <Bar dataKey="neutral" name="সাধারণ" stackId="m" fill="#94a3b8" />
                    <Bar dataKey="negative" name="অসন্তুষ্ট" stackId="m" fill="#e11d48" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
            <p className="mt-2 text-[11px] text-slate-400">শব্দ দেখে হিসাব (বাংলা, Banglish, English) — AI মডেল নয়, তাই মোটামুটি ধারণা।</p>
          </Box>
          <Box title="অসন্তুষ্ট মেসেজ (সাম্প্রতিক)">
            <Table rows={d.negative_examples} empty="নেই ✓" columns={[
              ["text", "মেসেজ", (r) => <Link className="text-indigo-700" to={`/admin/social?tab=inbox&c=${r.contact_id}`}>{r.text}</Link>],
              ["at", "কখন", (r) => (r.at || "").slice(0, 16).replace("T", " ")],
            ]} />
          </Box>
          <Box title="AI যা উত্তর দিতে পারেনি — বেশি জিজ্ঞেস করা">
            <Table rows={d.top_unanswered} empty="নেই ✓" columns={[["question", "প্রশ্ন"], ["count", "কতবার"]]} />
            <p className="mt-2 text-[11px] text-slate-400">উত্তর শেখাতে: AI এজেন্ট → উত্তর-না-জানা প্রশ্ন।</p>
          </Box>
        </div>
      )}
    </State>
  );
}

/* ── ফিরে আসা (cohort) ── */
function Cohorts() {
  const [months, setMonths] = useState(6);
  const s = useLoad(() => getCohorts(months), [months]);
  return (
    <div className="flex flex-col gap-3">
      <select value={months} onChange={(e) => setMonths(Number(e.target.value))} aria-label="কত মাস"
        className="w-40 rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-xs">
        {[3, 6, 9, 12].map((n) => <option key={n} value={n}>গত {n} মাস</option>)}
      </select>
      <State s={s}>
        {(d) => (
          <Box title={`নতুন অতিথি ${d.total_new} জন — পরে আবার এসেছেন ${d.total_returned} জন (${pct(d.returned_pct)})`}>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[480px] text-xs">
                <thead>
                  <tr className="text-slate-500">
                    <th className="px-2 py-1 text-left">প্রথম এসেছেন</th><th className="px-2 py-1">জন</th><th className="px-2 py-1">ফিরেছেন</th>
                    {d.months.slice(1).map((_, i) => <th key={i} className="px-2 py-1">+{i + 1} মাস</th>)}
                  </tr>
                </thead>
                <tbody>
                  {d.cohorts.map((c) => (
                    <tr key={c.month} className="border-t border-slate-100">
                      <td className="px-2 py-1 font-semibold">{c.month}</td>
                      <td className="px-2 py-1 text-center">{c.new_guests}</td>
                      <td className="px-2 py-1 text-center">{pct(c.returned_pct)}</td>
                      {d.months.slice(1).map((_, i) => {
                        const cell = c.by_month[i];
                        const alpha = cell?.pct ? Math.min(0.85, 0.12 + cell.pct / 100) : 0;
                        return (
                          <td key={i} className="px-2 py-1 text-center" style={{ background: alpha ? `rgba(79,70,229,${alpha})` : undefined, color: alpha > 0.5 ? "#fff" : undefined }}>
                            {cell ? `${cell.count} (${pct(cell.pct)})` : ""}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="mt-2 text-[11px] text-slate-400">একজন অতিথি যে মাসে প্রথম রেজিস্ট্রেশন করেছেন সেই সারিতে; পরের মাসগুলোতে আবার রেজিস্ট্রেশন করলে ঘরে গোনা হয়।</p>
          </Box>
        )}
      </State>
    </div>
  );
}

/* ── ডুপ্লিকেট ── */
function Duplicates() {
  const s = useLoad(() => getDuplicates(), []);
  const [msg, setMsg] = useState("");
  const dismiss = async (ids) => {
    setMsg("");
    try {
      await dismissDuplicate(ids);
      s.reload();
    } catch (e) {
      setMsg(errText(e, "হয়নি"));
    }
  };
  return (
    <State s={s}>
      {(d) => (
        <Box title={`একই মানুষ মনে হচ্ছে — ${d.total}টি দল`}>
          {msg && <p className="mb-2 text-xs font-semibold text-rose-700">{msg}</p>}
          {!d.groups.length && <p className="text-sm text-slate-400">কোনো ডুপ্লিকেট পাওয়া যায়নি ✓</p>}
          <div className="flex flex-col gap-2">
            {d.groups.map((g) => (
              <div key={g.key} className="rounded-xl border border-slate-200 p-2 text-xs">
                <div className="mb-1 flex items-center justify-between gap-2">
                  <span className="rounded-full bg-amber-100 px-2 py-0.5 font-bold text-amber-800">{g.reason}</span>
                  {d.can_dismiss && (
                    <button type="button" onClick={() => dismiss(g.ids)} className="rounded-lg border border-slate-200 px-2 py-1 font-semibold text-slate-600">
                      এরা আলাদা মানুষ
                    </button>
                  )}
                </div>
                <ul className="flex flex-col gap-0.5">
                  {g.guests.map((x) => (
                    <li key={x.id}>
                      <Link to={`/admin/customers/${x.id}`} className="font-semibold text-indigo-700">{x.name || "নামহীন"}</Link>
                      <span className="text-slate-500"> · {x.mobile || "—"} · {x.email || ""} · {x.location || ""} · {(x.created_at || "").slice(0, 10)}</span>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
          <p className="mt-2 text-[11px] text-slate-400">মার্জ করতে প্রোফাইল খুলুন (আগের মতোই — সফটওয়্যার নিজে থেকে কিছু মার্জ বা মোছে না)।</p>
        </Box>
      )}
    </State>
  );
}

/* ── সেগমেন্ট ── */
const EMPTY_FILTERS = { district: "", stage: "", attended_project: "", registered_project: "", not_registered_project: "", inactive_days: 0, min_registrations: 0, has_mobile: false };

function Segment({ programs, members, can }) {
  const [f, setF] = useState(EMPTY_FILTERS);
  const [res, setRes] = useState(null);
  const [msg, setMsg] = useState("");
  const [views, setViews] = useState([]);
  const [viewName, setViewName] = useState("");
  const [fu, setFu] = useState({ assigned_to: "", scheduled_at: "", note: "" });
  const loadViews = useCallback(() => getInsightViews().then(({ data }) => setViews(data.results.filter((v) => !v.is_dashboard))).catch(() => {}), []);
  useEffect(() => { loadViews(); }, [loadViews]);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.type === "number" ? Number(e.target.value) : e.target.value });
  const run = async (filters = f) => {
    setMsg("");
    try {
      const { data } = await runSegment(filters);
      setRes(data);
    } catch (e) {
      setMsg(errText(e, "খোঁজা যায়নি"));
    }
  };
  const csv = async () => {
    try {
      const { data } = await downloadSegment(f);
      const url = URL.createObjectURL(data);
      const a = document.createElement("a");
      a.href = url;
      a.download = "segment.csv";
      a.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      setMsg(errText(e, "ডাউনলোড হয়নি"));
    }
  };
  const followups = async () => {
    if (!fu.assigned_to || !fu.scheduled_at) { setMsg("কার কাছে ও কবে — দুটোই দিন"); return; }
    if (!confirm(`${res?.total || 0} জনের জন্য ফলোআপ তৈরি হবে। অতিথিদের কাছে কিছু পাঠানো হবে না। চালিয়ে যাবেন?`)) return;
    try {
      const { data } = await segmentFollowups({ filters: f, ...fu });
      setMsg(`${data.created}টি ফলোআপ তৈরি হয়েছে`);
    } catch (e) {
      setMsg(errText(e, "হয়নি"));
    }
  };
  const saveView = async () => {
    try {
      await saveInsightView({ name: viewName, config: { filters: f } });
      setViewName("");
      loadViews();
    } catch (e) {
      setMsg(errText(e, "সেভ হয়নি"));
    }
  };
  const input = "w-full rounded-lg border border-slate-200 bg-white px-2 py-1.5";
  const progSelect = (k, label) => (
    <label className="flex flex-col gap-1">{label}
      <select value={f[k]} onChange={set(k)} className={input}>
        <option value="">—</option>
        {programs.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
      </select>
    </label>
  );
  return (
    <div className="flex flex-col gap-3">
      <Box title="অতিথি বাছাই">
        <div className="grid grid-cols-1 gap-2 text-xs sm:grid-cols-2 lg:grid-cols-4">
          <label className="flex flex-col gap-1">এলাকা / জেলা (ঠিকানায় আছে)<input value={f.district} onChange={set("district")} className={input} maxLength={60} /></label>
          <label className="flex flex-col gap-1">স্টেজ<input value={f.stage} onChange={set("stage")} className={input} maxLength={80} /></label>
          <label className="flex flex-col gap-1">কত দিন কোনো কার্যক্রম নেই<input type="number" min={0} value={f.inactive_days} onChange={set("inactive_days")} className={input} /></label>
          <label className="flex flex-col gap-1">কমপক্ষে কয়টি রেজিস্ট্রেশন<input type="number" min={0} value={f.min_registrations} onChange={set("min_registrations")} className={input} /></label>
          {progSelect("attended_project", "এই প্রোগ্রামে উপস্থিত ছিলেন")}
          {progSelect("registered_project", "এই প্রোগ্রামে রেজিস্ট্রেশন করেছেন")}
          {progSelect("not_registered_project", "এই প্রোগ্রামে রেজিস্ট্রেশন করেননি")}
          <label className="flex items-center gap-2 pt-5"><input type="checkbox" checked={f.has_mobile} onChange={set("has_mobile")} />মোবাইল নম্বর আছে</label>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-2 text-xs">
          <button type="button" onClick={() => run()} className="rounded-lg bg-indigo-600 px-3 py-1.5 font-bold text-white">খুঁজুন</button>
          <button type="button" onClick={() => { setF(EMPTY_FILTERS); setRes(null); }} className="rounded-lg border border-slate-200 px-3 py-1.5 font-semibold text-slate-600">মুছুন</button>
          <input value={viewName} onChange={(e) => setViewName(e.target.value)} placeholder="ফিল্টারের নাম" maxLength={80} className="rounded-lg border border-slate-200 px-2 py-1.5" />
          <button type="button" disabled={!viewName.trim()} onClick={saveView} className="rounded-lg border border-slate-200 px-3 py-1.5 font-semibold text-slate-600 disabled:opacity-50">ফিল্টার সেভ</button>
        </div>
        {views.length > 0 && (
          <div className="mt-2 flex flex-wrap gap-1.5 text-xs">
            {views.map((v) => (
              <span key={v.id} className="flex items-center gap-1 rounded-full border border-slate-200 bg-slate-50 pl-2">
                <button type="button" onClick={() => { const next = { ...EMPTY_FILTERS, ...(v.config.filters || {}) }; setF(next); run(next); }} className="font-semibold text-indigo-700">{v.name}</button>
                <button type="button" aria-label={`${v.name} মুছুন`} onClick={() => deleteInsightView(v.id).then(loadViews)} className="px-1.5 text-slate-400 hover:text-rose-600">×</button>
              </span>
            ))}
          </div>
        )}
        {msg && <p className="mt-2 text-xs font-semibold text-indigo-700">{msg}</p>}
      </Box>
      {res && (
        <Box title={`${res.total} জন অতিথি${res.total > res.results.length ? ` (প্রথম ${res.results.length} জন দেখানো হলো)` : ""}`}
          right={can("guests.export") && res.total > 0 && (
            <button type="button" onClick={csv} className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-semibold text-slate-600">CSV ডাউনলোড</button>
          )}>
          <Table rows={res.results} columns={[
            ["name", "নাম", (r) => <Link className="font-semibold text-indigo-700" to={`/admin/customers/${r.id}`}>{r.name || "নামহীন"}</Link>],
            ["mobile", "মোবাইল"], ["location", "এলাকা"], ["stage", "স্টেজ"], ["registrations", "রেজিস্ট্রেশন"],
          ]} />
          {can("guests.manage") && res.total > 0 && (
            <div className="mt-3 rounded-xl border border-slate-200 p-2 text-xs">
              <div className="mb-1 font-bold text-slate-700">এদের সবার জন্য ফলোআপ তৈরি করুন (সর্বোচ্চ ৫০০ জন)</div>
              <div className="flex flex-wrap items-end gap-2">
                <select value={fu.assigned_to} onChange={(e) => setFu({ ...fu, assigned_to: e.target.value })} aria-label="কার কাছে" className="rounded-lg border border-slate-200 px-2 py-1.5">
                  <option value="">কার কাছে…</option>
                  {members.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
                </select>
                <input type="datetime-local" aria-label="কবে" value={fu.scheduled_at} onChange={(e) => setFu({ ...fu, scheduled_at: e.target.value })} className="rounded-lg border border-slate-200 px-2 py-1.5" />
                <input value={fu.note} onChange={(e) => setFu({ ...fu, note: e.target.value })} placeholder="নোট" maxLength={500} className="min-w-[10rem] flex-1 rounded-lg border border-slate-200 px-2 py-1.5" />
                <button type="button" onClick={followups} className="rounded-lg bg-emerald-600 px-3 py-1.5 font-bold text-white">ফলোআপ তৈরি</button>
              </div>
              <p className="mt-1 text-[11px] text-slate-400">অতিথিদের কাছে কোনো মেসেজ যায় না — শুধু বাণীবাহকের ফলোআপ তালিকায় যোগ হয়।</p>
            </div>
          )}
        </Box>
      )}
    </div>
  );
}

/* ── মতামত (NPS) ── */
function Feedback({ programs }) {
  const s = useLoad(() => getFeedback(), []);
  const [pid, setPid] = useState("");
  const [attendedOnly, setAttendedOnly] = useState(true);
  const [links, setLinks] = useState(null);
  const [msg, setMsg] = useState("");
  const make = async () => {
    setMsg("");
    try {
      const { data } = await makeFeedbackLinks(pid, attendedOnly);
      setLinks(data);
      s.reload();
    } catch (e) {
      setMsg(errText(e, "লিংক তৈরি হয়নি"));
    }
  };
  const full = (t) => `${window.location.origin}/feedback/${t}`;
  const copyAll = async () => {
    const text = links.links.map((l) => `${l.name}\t${l.mobile}\t${full(l.token)}`).join("\n");
    try { await navigator.clipboard.writeText(text); setMsg("সব লিংক কপি হয়েছে"); } catch { setMsg("কপি করা যায়নি"); }
  };
  return (
    <div className="flex flex-col gap-3">
      <State s={s}>
        {(d) => (
          <>
            {d.can_make_links && (
              <Box title="প্রোগ্রামের মতামতের লিংক">
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <select value={pid} onChange={(e) => setPid(e.target.value)} aria-label="প্রোগ্রাম" className="rounded-lg border border-slate-200 bg-white px-2 py-1.5">
                    <option value="">প্রোগ্রাম বাছুন…</option>
                    {programs.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                  </select>
                  <label className="flex items-center gap-1.5"><input type="checkbox" checked={attendedOnly} onChange={(e) => setAttendedOnly(e.target.checked)} />শুধু উপস্থিতদের</label>
                  <button type="button" disabled={!pid} onClick={make} className="rounded-lg bg-indigo-600 px-3 py-1.5 font-bold text-white disabled:opacity-50">লিংক তৈরি</button>
                </div>
                <p className="mt-1 text-[11px] text-slate-400">প্রতিজনের আলাদা লিংক, একবারই উত্তর দেওয়া যায়। সফটওয়্যার নিজে কাউকে পাঠায় না — কপি করে আপনি পাঠান।</p>
                {msg && <p className="mt-1 text-xs font-semibold text-indigo-700">{msg}</p>}
                {links && (
                  <div className="mt-2">
                    <div className="mb-1 flex items-center justify-between text-xs">
                      <span>{links.program}: {links.links.length}টি লিংক (নতুন {links.created}টি)</span>
                      {links.links.length > 0 && <button type="button" onClick={copyAll} className="rounded-lg border border-slate-200 px-2 py-1 font-semibold">সব কপি</button>}
                    </div>
                    <Table rows={links.links.map((l) => ({ ...l, id: l.token }))} columns={[
                      ["name", "নাম"], ["mobile", "মোবাইল"],
                      ["token", "লিংক", (r) => <span className="break-all text-[11px] text-slate-500">{full(r.token)}</span>],
                      ["answered", "উত্তর", (r) => (r.answered ? "✓" : "—")],
                    ]} />
                  </div>
                )}
              </Box>
            )}
            <Box title="ফলাফল">
              <Table rows={d.programs.map((p) => ({ ...p, id: p.project_id }))} empty="এখনো কোনো মতামতের লিংক নেই" columns={[
                ["program", "প্রোগ্রাম"], ["links", "লিংক"], ["answers", "উত্তর"], ["answer_rate", "হার", (r) => pct(r.answer_rate)],
                ["average", "গড় (০–১০)"], ["nps", "NPS", (r) => <b className={r.nps == null ? "" : r.nps >= 30 ? "text-emerald-700" : r.nps < 0 ? "text-rose-700" : ""}>{r.nps ?? "—"}</b>],
                ["promoters", "৯–১০"], ["passives", "৭–৮"], ["detractors", "০–৬"],
              ]} />
              <p className="mt-2 text-[11px] text-slate-400">NPS = (৯–১০ দেওয়া %) − (০–৬ দেওয়া %)। −১০০ থেকে +১০০।</p>
              {d.programs.some((p) => p.comments.length) && (
                <div className="mt-3 flex flex-col gap-1 text-xs">
                  {d.programs.flatMap((p) => p.comments.map((c, i) => (
                    <div key={`${p.project_id}-${i}`} className="rounded-lg bg-slate-50 px-2 py-1">
                      <b>{c.score}</b> · {p.program}: {c.comment}
                    </div>
                  )))}
                </div>
              )}
            </Box>
          </>
        )}
      </State>
    </div>
  );
}

/* ── সেটিংস ── */
function Settings() {
  const s = useLoad(() => getInsightSettings(), []);
  const [form, setForm] = useState(null);
  const [msg, setMsg] = useState("");
  useEffect(() => { if (s.data) setForm(s.data); }, [s.data]);
  if (!form) return <State s={s}>{() => null}</State>;
  const save = async () => {
    setMsg("");
    try {
      const { data } = await saveInsightSettings({
        sla_minutes: Number(form.sla_minutes), sla_alerts: form.sla_alerts, weekly_insight: form.weekly_insight,
        weekly_day: Number(form.weekly_day), weekly_hour: Number(form.weekly_hour),
      });
      setForm({ ...form, ...data });
      setMsg("সেভ হয়েছে");
    } catch (e) {
      setMsg(errText(e, "সেভ হয়নি"));
    }
  };
  const dis = !form.can_change;
  const input = "rounded-lg border border-slate-200 bg-white px-2 py-1.5";
  return (
    <Box title="বিশ্লেষণের সেটিংস (সবার জন্য)">
      <div className="flex flex-col gap-3 text-xs">
        <label className="flex flex-wrap items-center gap-2">কত মিনিট উত্তর না পেলে “অপেক্ষায়” ধরা হবে
          <input type="number" min={5} max={1440} disabled={dis} value={form.sla_minutes} onChange={(e) => setForm({ ...form, sla_minutes: e.target.value })} className={`${input} w-24`} />
        </label>
        <label className="flex items-center gap-2"><input type="checkbox" disabled={dis} checked={form.sla_alerts} onChange={(e) => setForm({ ...form, sla_alerts: e.target.checked })} />
          অপেক্ষার অ্যালার্ট — দায়িত্বে থাকা মানুষকে বেল নোটিফিকেশন; দ্বিগুণ সময় পেরোলে তাঁর গ্রুপ এডমিনকেও
        </label>
        <label className="flex items-center gap-2"><input type="checkbox" disabled={dis} checked={form.weekly_insight} onChange={(e) => setForm({ ...form, weekly_insight: e.target.checked })} />
          সাপ্তাহিক সারাংশ — সুপার এডমিন ও গ্রুপ এডমিনের বেলে
        </label>
        <div className="flex flex-wrap items-center gap-2">
          <select disabled={dis} value={form.weekly_day} onChange={(e) => setForm({ ...form, weekly_day: e.target.value })} aria-label="দিন" className={input}>
            {WEEKDAYS.map((w, i) => <option key={w} value={i}>{w}</option>)}
          </select>
          <select disabled={dis} value={form.weekly_hour} onChange={(e) => setForm({ ...form, weekly_hour: e.target.value })} aria-label="সময়" className={input}>
            {Array.from({ length: 24 }, (_, h) => <option key={h} value={h}>{String(h).padStart(2, "0")}:00</option>)}
          </select>
        </div>
        {form.can_change
          ? <button type="button" onClick={save} className="w-fit rounded-lg bg-indigo-600 px-3 py-1.5 font-bold text-white">সেভ</button>
          : <p className="text-slate-400">শুধু সুপার এডমিন বদলাতে পারেন।</p>}
        {msg && <p className="font-semibold text-indigo-700">{msg}</p>}
      </div>
    </Box>
  );
}

export default function InsightsPage({ currentUser }) {
  const { can } = usePermissions(currentUser);
  const [tab, setTab] = useUrlState("tab", "overview", TABS.map(([k]) => k));
  const [range, setRange] = useState({ start: daysAgo(29), end: daysAgo(0) });
  const [programs, setPrograms] = useState([]);
  const [members, setMembers] = useState([]);
  useEffect(() => {
    getInsightPrograms().then(({ data }) => setPrograms(data.results)).catch(() => {});
    getTeamMembers().then(({ data }) => setMembers(data.results)).catch(() => {});
  }, []);
  const usesPeriod = useMemo(() => ["overview", "progress", "funnel", "sources", "team", "districts", "topics"].includes(tab), [tab]);
  return (
    <div className="flex flex-col gap-3">
      <nav className="flex gap-1 overflow-x-auto rounded-xl border border-slate-200 bg-white p-1" aria-label="বিশ্লেষণের অংশ">
        {TABS.map(([key, label]) => (
          <button key={key} type="button" onClick={() => setTab(key)} aria-current={tab === key ? "page" : undefined}
            className={`whitespace-nowrap rounded-lg px-3 py-1.5 text-xs font-bold ${tab === key ? "bg-indigo-600 text-white" : "text-slate-600 hover:bg-slate-100"}`}>
            {label}
          </button>
        ))}
      </nav>
      {usesPeriod && tab !== "overview" && <PeriodBar range={range} setRange={setRange} />}
      {tab === "overview" && <Overview range={{ start: daysAgo(6), end: daysAgo(0) }} />}
      {tab === "progress" && <InsightsProgress range={range} members={members} />}
      {tab === "funnel" && <Funnel range={range} programs={programs} />}
      {tab === "sources" && <Sources range={range} />}
      {tab === "leads" && <Leads members={members} />}
      {tab === "team" && <Team range={range} />}
      {tab === "forecast" && <Forecast />}
      {tab === "districts" && <Districts range={range} />}
      {tab === "topics" && <Topics range={range} />}
      {tab === "cohorts" && <Cohorts />}
      {tab === "duplicates" && <Duplicates />}
      {tab === "segment" && <Segment programs={programs} members={members} can={can} />}
      {tab === "feedback" && <Feedback programs={programs} />}
      {tab === "settings" && <Settings />}
    </div>
  );
}
