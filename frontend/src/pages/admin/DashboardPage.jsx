import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { getDashboardActivity, getDashboardOverview, getDashboardSuggestions } from "../../api/guest.js";
import { useRealtimeRefresh } from "../../realtime/RealtimeContext.jsx";
import BannerSlideshow from "../../components/banners/BannerSlideshow.jsx";
import { localDate } from "../../utils/localTime.js";
import { formatDate } from "../../utils/format.js";
import DateInput from "../../components/DateInput.jsx";

const fmt = (n) => Number(n || 0).toLocaleString("en-US");

export default function DashboardPage({ onLoggedOut, currentUser, performanceSections }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [stageReportDate, setStageReportDate] = useState(() => localDate());
  const [leadDay, setLeadDay] = useState("today");
  // the date range on top of Overview — every number below follows it (default: today)
  const [range, setRange] = useState(() => { const d = localDate(); return { from: d, to: d }; });

  const load = useCallback(() => {
    getDashboardOverview({ report_date: stageReportDate, date_from: range.from, date_to: range.to || range.from })
      .then((res) => setData(res.data))
      .catch((err) => {
        if (err.response?.status === 401) onLoggedOut();
        else setError("ওভারভিউ লোড করা যায়নি।");
      });
  }, [onLoggedOut, stageReportDate, range.from, range.to]);

  useEffect(load, [load]);
  useRealtimeRefresh(["projects", "registrations", "tasks", "users"], load);

  if (error) return <div className="mx-auto max-w-3xl px-5 py-14 text-center text-sm text-[#D92D20]">{error}</div>;
  if (!data) return <div className="mx-auto max-w-3xl px-5 py-14 text-center text-sm text-[#667085]">লোড হচ্ছে…</div>;

  const leads = leadDay === "today" ? data.today_leads : data.yesterday_leads;
  const stageTotal = (data.today_stage_summary || []).reduce((sum, item) => sum + item.count, 0);

  return <TodayOverview data={data} onLoggedOut={onLoggedOut} range={range} setRange={setRange} performanceSections={performanceSections} />;

  return (
    <div className="w-full max-w-none px-0 py-2 sm:px-2 sm:py-3">
      <div>
        {/* 0 — banners (Settings → ব্যানার), one at a time */}
        <BannerSlideshow className="mb-3" />

        {/* 1 — the numbers that matter, today first, yesterday beside it */}
        <div className="mb-4 grid grid-cols-2 gap-2 lg:grid-cols-4">
          <Kpi label="আজ নতুন রেজিস্ট্রেশন" value={data.totals.registrations_today} sub={`গতকাল ${fmt(data.totals.registrations_yesterday)}`} />
          <Kpi label="আজ নতুন লিড" value={data.today_leads?.total} sub={`গতকাল ${fmt(data.yesterday_leads?.total)}`} />
          <Kpi label="বাকি করণীয়" value={data.totals.tasks_pending} tone="text-[#B45309]" />
          <Kpi label="সম্পন্ন করণীয়" value={data.totals.tasks_completed} tone="text-[#027A48]" />
        </div>

        {/* 2 — new leads (today / yesterday) next to the day's stage summary */}
        <div className="mb-4 grid grid-cols-1 gap-4 lg:grid-cols-5">
          <Card
            className="lg:col-span-3"
            title="নতুন লিড"
            hint={`${leads?.date || "—"} · মোট ${fmt(leads?.total)}`}
            action={(
              <Segmented
                value={leadDay}
                onChange={setLeadDay}
                options={[{ value: "today", label: "আজ" }, { value: "yesterday", label: "গতকাল" }]}
              />
            )}
          >
            <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
              <Bars title="লিডের উৎস" rows={leads?.sources || []} empty="কোনো লিড নেই" />
              <Bars title="বর্তমান স্টেজ" rows={leads?.stages || []} empty="কোনো লিড নেই" />
            </div>
          </Card>

          <Card
            className="lg:col-span-2"
            title="বাণীবাহকের করণীয় স্টেজ"
            hint={`মোট সম্পন্ন যোগাযোগ ${fmt(stageTotal)}`}
            action={(
              <DateInput
                aria-label="স্টেজ রিপোর্টের তারিখ"
                value={stageReportDate}
                onChange={(event) => setStageReportDate(event.target.value)}
                className="rounded-lg border border-slate-200 bg-white px-2 py-1 text-xs outline-none focus:border-blue-500"
              />
            )}
          >
            <Bars title="স্টেজ অনুযায়ী সংখ্যা" rows={(data.today_stage_summary || []).map((item) => ({ name: item.stage, count: item.count }))} empty="এই দিনে কোনো করণীয় সম্পন্ন হয়নি" />
            {(data.today_stage_conversions || []).length > 0 && (
              <div className="mt-4 border-t border-[#F1F2F4] pt-3">
                <Bars title="স্টেজ রূপান্তর" rows={data.today_stage_conversions.map((item) => ({ name: `${item.from_stage} → ${item.to_stage}`, count: item.count }))} />
              </div>
            )}
          </Card>
        </div>

        {/* 2b — one period (now / previous day / week / month / year): programs,
            manual entries and who talked to whom */}
        <ActivitySection onLoggedOut={onLoggedOut} />

        {/* 3 — the two tables side by side, each scrolls inside its card */}
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <Card title="প্রোগ্রাম-ভিত্তিক রেজিস্ট্রেশন" hint={`${data.projects.length} টি প্রোগ্রাম`}>
            {data.projects.length === 0 ? (
              <Empty text="এখনো কোনো প্রোগ্রাম নেই।" />
            ) : (
              <Table
                head={["প্রোগ্রাম", "গতকাল", "আজ", "মোট"]}
                rows={data.projects.map((p) => [p.project_name, p.registrations_yesterday, p.registrations_today, p.registrations_total])}
              />
            )}
          </Card>
          <Card title="ইউজার-ভিত্তিক করণীয়" hint={`${data.executives.length} জন ইউজার`}>
            {data.executives.length === 0 ? (
              <Empty text="এখনো কোনো বাণীবাহক অ্যাকাউন্ট তৈরি হয়নি।" />
            ) : (
              <Table
                head={["বাণীবাহক", "গতকাল সম্পন্ন", "মোট সম্পন্ন", "বাকি"]}
                rows={data.executives.map((e) => [e.name, e.tasks_completed_yesterday, e.tasks_completed_total, e.tasks_pending])}
              />
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}

function TodayOverview({ data, onLoggedOut, range, setRange, performanceSections }) {
  const [activity, setActivity] = useState(null);
  const [error, setError] = useState("");
  const load = useCallback(() => {
    getDashboardActivity("today", range)
      .then((res) => { setActivity(res.data); setError(""); })
      .catch((err) => {
        if (err.response?.status === 401) onLoggedOut();
        else setError("লিড তালিকা লোড করা যায়নি।");
      });
  }, [onLoggedOut, range]);
  useEffect(load, [load]);
  useRealtimeRefresh(["projects", "registrations", "tasks", "users"], load);

  const today = localDate();
  const isToday = range.from === today && (range.to || range.from) === today;
  // label of the chosen range: "আজ", one day, or "01 Oct – 13 Oct"
  const when = isToday ? "আজ" : range.from === (range.to || range.from) ? shortDate(range.from) : `${shortDate(range.from)} – ${shortDate(range.to)}`;
  const leads = data.today_leads;
  const dateBox = "h-[28px] min-w-0 rounded-md border border-[#D0D5DD] bg-white px-1.5 text-[11px] text-[#344054] outline-none focus:border-[#2554C7]";
  return (
    <div className="w-full max-w-none px-0 py-2 sm:px-2 sm:py-3">
      <BannerSlideshow className="mb-3" />
      <div className="mb-4 grid grid-cols-2 gap-2 lg:grid-cols-4">
        <Kpi label={`${when} নতুন রেজিস্ট্রেশন`} value={data.totals.registrations_today} />
        <Kpi label={`${when} নতুন লিড`} value={leads?.total} />
        <Kpi label="এখন বাকি করণীয়" value={data.totals.tasks_pending} tone="text-[#B45309]" sub="আজ পর্যন্ত যা করার আছে" />
        <Kpi label={`${when} সম্পন্ন করণীয়`} value={data.totals.tasks_completed} tone="text-[#027A48]" />
      </div>
      {/* small date range, right side under the করণীয় boxes — every number here follows it */}
      <div className="-mt-2 mb-4 flex flex-wrap items-center justify-end gap-1.5">
        <span className="text-[11px] font-semibold text-[#667085]">তারিখ:</span>
        <DateInput aria-label="থেকে" value={range.from} max={range.to || undefined}
          onChange={(e) => setRange((r) => ({ ...r, from: e.target.value || today }))} className={dateBox} />
        <span className="text-xs text-[#98A2B3]">–</span>
        <DateInput aria-label="পর্যন্ত" value={range.to} min={range.from || undefined}
          onChange={(e) => setRange((r) => ({ ...r, to: e.target.value || r.from }))} className={dateBox} />
        {!isToday && (
          <button type="button" onClick={() => setRange({ from: today, to: today })}
            className="h-[28px] rounded-md border border-[#D0D5DD] bg-white px-2 text-[11px] font-semibold text-[#344054] hover:border-[#2554C7] hover:text-[#2554C7]">আজ</button>
        )}
      </div>
      <SuggestionCard range={range} when={when} onLoggedOut={onLoggedOut} />
      {performanceSections}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
      <section className="rounded-xl border border-[#E4E7EC] bg-white p-3 sm:p-4">
        <div className="mb-3">
          <h2 className="text-sm font-black text-[#101828]">লিড সোর্স</h2>
          <div className="text-[11px] text-[#667085]">
            {when} নতুন {fmt(activity?.leads_total)} · মোট লিড {fmt(activity?.leads_total_all)}
          </div>
        </div>
        {error && <div className="mb-2 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">{error}</div>}
        {!activity ? <div className="py-6 text-center text-xs text-[#98A2B3]">লোড হচ্ছে…</div> : (
          (activity.lead_sources || []).length === 0 ? <Empty text="এই সময়ে কোনো লিড এন্ট্রি নেই।" /> : (
            <Table head={["লিডের উৎস", `${when} নতুন`, "মোট লিড"]} rows={activity.lead_sources.map((source) => [source.name, source.count, source.total])} />
          )
        )}
      </section>
      <Card title="ইউজার-ভিত্তিক করণীয়" hint={`${data.executives.length} জন ইউজার`}>
        {data.executives.length === 0 ? <Empty text="এখনো কোনো বাণীবাহক অ্যাকাউন্ট তৈরি হয়নি।" /> : (
          <Table head={["ইউজার", `${when} সম্পন্ন`, "এখন বাকি"]} rows={data.executives.map((e) => [e.name, e.tasks_completed_today, e.tasks_pending])} />
        )}
      </Card>
      </div>
    </div>
  );
}

/** যোগাযোগে পরামর্শ (user, 19 Dec 2026): the পরামর্শ (Suggestion) given in the follow-ups of the chosen days — how many
 *  guests got which suggestion, which communicator gave how many, and how many guests DID it (joined that program
 *  afterwards). Same count as বিশ্লেষণ → অগ্রগতি; the full report is one click away.
 *  Responsive (user: same design, only fit any width): the boxes and the two tables wrap to the space there is;
 *  table headers never break, names wrap instead of "…". */
function SuggestionCard({ range, when, onLoggedOut }) {
  const navigate = useNavigate();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const load = useCallback(() => {
    getDashboardSuggestions(range)
      .then((res) => { setData(res.data); setError(""); })
      .catch((err) => {
        if (err.response?.status === 401) onLoggedOut();
        else setError("পরামর্শের হিসাব লোড করা যায়নি।");
      });
  }, [onLoggedOut, range]);
  useEffect(load, [load]);
  useRealtimeRefresh(["tasks", "registrations"], load);

  const t = data?.total || {};
  const done = (n, of) => `${fmt(n)}${of ? ` (${Math.round((n / of) * 100)}%)` : ""}`;
  return (
    <Card className="mb-4" title={`${when} যোগাযোগে পরামর্শ`}
      hint={data ? `${fmt(t.suggested)} জন অতিথিকে পরামর্শ · ${fmt(t.joined)} জন তা করেছেন` : "লোড হচ্ছে…"}
      action={(
        <button type="button" onClick={() => navigate("/admin/insights?tab=progress")}
          className="h-[28px] rounded-md border border-[#D0D5DD] bg-white px-2 text-[11px] font-semibold text-[#344054] hover:border-[#2554C7] hover:text-[#2554C7]">
          পুরো হিসাব <i className="ti ti-arrow-right" aria-hidden="true" />
        </button>
      )}>
      {error && <div className="mb-2 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">{error}</div>}
      {!data ? <div className="py-6 text-center text-xs text-[#98A2B3]">লোড হচ্ছে…</div> : !t.suggested ? (
        <Empty text="এই সময়ে সম্পন্ন কোনো ফলোআপে পরামর্শ দেওয়া হয়নি।" />
      ) : (
        <>
          {/* 4 in a row when there is room, 2 on a narrow card */}
          <div className="mb-4 grid gap-2 [grid-template-columns:repeat(auto-fit,minmax(min(100%,8.5rem),1fr))]">
            <Stat label="পরামর্শ পেয়েছেন" value={fmt(t.suggested)} />
            <Stat label="পরামর্শ অনুযায়ী করেছেন" value={done(t.joined, t.suggested)} tone="text-[#027A48]" />
            <Stat label="উপস্থিত ছিলেন" value={fmt(t.attended)} />
            <Stat label="এখনো করেননি" value={fmt(Math.max(0, (t.suggested || 0) - (t.joined || 0) - (t.dropped || 0)))} tone="text-[#B45309]" />
          </div>
          {/* the two tables side by side when there is room, else one under the other */}
          <div className="grid gap-5 [grid-template-columns:repeat(auto-fit,minmax(min(100%,22rem),1fr))]">
            <div className="min-w-0">
              <div className="mb-1.5 text-[10px] font-black uppercase tracking-wide text-[#98A2B3]">কোন পরামর্শ কতজনকে</div>
              <FitTable head={["পরামর্শ", "কতজনকে", "করেছেন"]}
                rows={data.by_suggestion.map((r) => [r.suggestion, fmt(r.suggested), done(r.joined, r.suggested)])} />
            </div>
            <div className="min-w-0">
              <div className="mb-1.5 text-[10px] font-black uppercase tracking-wide text-[#98A2B3]">কোন বাণীবাহক কতজনকে কী পরামর্শ</div>
              <FitTable head={["বাণীবাহক", "কতজনকে", "কী পরামর্শ", "করেছেন"]} wrapCols={[2]}
                rows={data.people.map((p) => [p.name, fmt(p.suggested),
                  p.by_suggestion.map((r) => `${r.suggestion} ${fmt(r.suggested)}`).join(", "), done(p.joined, p.suggested)])} />
            </div>
          </div>
          <p className="mt-2 text-[10.5px] text-[#98A2B3]">"করেছেন" = পরামর্শের দিন বা পরে অতিথি সেই ধরনের প্রোগ্রামে যোগ দিয়েছেন (অতিথির প্রোফাইলের প্রোগ্রাম বা রেজিস্ট্রেশন)।</p>
        </>
      )}
    </Card>
  );
}

/** The overview's table look, sized by its content: headers and numbers stay on one line, the first column (and
 *  `wrapCols`) wrap instead of being cut, so the table fits a narrow card without scrolling sideways. */
function FitTable({ head, rows, wrapCols = [] }) {
  return (
    <div className="max-h-[340px] overflow-auto">
      <table className="w-full border-collapse text-left text-xs">
        <thead className="sticky top-0 z-10 bg-white">
          <tr className="border-b border-[#E4E7EC] text-[#667085]">
            <th className="w-7 whitespace-nowrap py-2 pr-2 font-semibold">ক্রম</th>
            {head.map((h, j) => (
              <th key={h} className={`whitespace-nowrap py-2 pr-3 font-semibold ${j === 0 || wrapCols.includes(j) ? "" : "text-right"}`}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.slice(0, 30).map((row, i) => (
            <tr key={i} className="border-b border-[#F1F2F4] align-top last:border-none hover:bg-slate-50">
              <td className="whitespace-nowrap py-2 pr-2 font-mono text-[11px] font-bold text-[#98A2B3]">{i + 1}</td>
              {row.map((cell, j) => (
                <td key={j} className={`py-2 pr-3 ${j === 0 ? "min-w-[6rem] break-words font-semibold text-[#101828]"
                  : wrapCols.includes(j) ? "min-w-[7rem] break-words text-[#344054]"
                    : "whitespace-nowrap text-right tabular-nums text-[#344054]"}`}>
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Stat({ label, value, tone = "text-[#101828]" }) {
  return (
    <div className="min-w-0 rounded-lg bg-[#F9FAFB] px-3 py-2">
      <div className="text-[11px] font-semibold leading-4 text-[#667085]">{label}</div>
      <div className={`text-lg font-extrabold tabular-nums ${tone}`}>{value}</div>
    </div>
  );
}

const PERIODS = [
  { value: "today", label: "এখন (আজ)" },
  { value: "yesterday", label: "আগের দিন" },
  { value: "week", label: "সপ্তাহ" },
  { value: "month", label: "মাস" },
  { value: "year", label: "বছর" },
];

function shortDate(value) {
  if (!value) return "";
  return formatDate(value);
}

function ActivitySection({ onLoggedOut }) {
  const navigate = useNavigate();
  const [period, setPeriod] = useState("today");
  const [activity, setActivity] = useState(null);
  const [error, setError] = useState("");
  const [openUser, setOpenUser] = useState(null);

  const load = useCallback(() => {
    getDashboardActivity(period)
      .then((res) => { setActivity(res.data); setError(""); })
      .catch((err) => {
        if (err.response?.status === 401) onLoggedOut();
        else setError("কার্যক্রমের তালিকা লোড করা যায়নি।");
      });
  }, [period, onLoggedOut]);
  useEffect(load, [load]);
  useRealtimeRefresh(["registrations", "tasks"], load);

  const range = activity ? (activity.from === activity.to ? activity.from : `${activity.from} — ${activity.to}`) : "";
  return (
    <section className="mb-4 rounded-xl border border-[#E4E7EC] bg-white p-3 sm:p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <h2 className="text-sm font-black text-[#101828]">কার্যক্রম</h2>
          <div className="text-[11px] text-[#667085]">{range || "…"}</div>
        </div>
        <div className="-mx-1 max-w-full overflow-x-auto px-1">
          <Segmented value={period} onChange={(v) => { setPeriod(v); setOpenUser(null); }} options={PERIODS} />
        </div>
      </div>
      {error && <div className="mb-2 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">{error}</div>}
      {!activity ? (
        <div className="py-6 text-center text-xs text-[#98A2B3]">লোড হচ্ছে…</div>
      ) : (
        <>
          <div className="mb-3 grid grid-cols-2 gap-2 lg:grid-cols-4">
            <Kpi label="রেজিস্ট্রেশন" value={activity.registrations_total} />
            <Kpi label="হাতে এন্ট্রি" value={activity.manual_total} />
            <Kpi label="যোগাযোগ (মোট)" value={activity.contacts_total} />
            <Kpi label="যাদের সাথে যোগাযোগ" value={activity.guests_total} sub="আলাদা অতিথি" />
          </div>
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div className="min-w-0">
              <div className="mb-1.5 text-[10px] font-black uppercase tracking-wide text-[#98A2B3]">প্রোগ্রাম-ভিত্তিক রেজিস্ট্রেশন</div>
              {activity.programs.length === 0 ? <Empty text="এই সময়ে কোনো রেজিস্ট্রেশন নেই।" /> : (
                <Table
                  head={["প্রোগ্রাম", "রেজিস্ট্রেশন", "শেয়ার লিংকে"]}
                  rows={activity.programs.map((p) => [p.name, p.registrations, p.via_staff])}
                />
              )}
            </div>
            <div className="min-w-0">
              <div className="mb-1.5 text-[10px] font-black uppercase tracking-wide text-[#98A2B3]">হাতে এন্ট্রি (ম্যানুয়াল লিড) — কে কতগুলো</div>
              {activity.manual_entries.length === 0 ? <Empty text="এই সময়ে কেউ হাতে লিড এন্ট্রি দেননি।" /> : (
                <Table
                  head={["এন্ট্রি করেছেন", "লিড", "শেষ এন্ট্রি"]}
                  rows={activity.manual_entries.map((m) => [m.name, m.count, shortDate(m.last_at)])}
                  textColumns={[2]}
                />
              )}
            </div>
          </div>
          <div className="mt-4 min-w-0">
            <div className="mb-1.5 text-[10px] font-black uppercase tracking-wide text-[#98A2B3]">লিড সোর্সভিত্তিক এন্ট্রি — কোন উৎস থেকে কতটি লিড এসেছে</div>
            {(activity.lead_sources || []).length === 0 ? <Empty text="এই সময়ে কোনো লিড এন্ট্রি নেই।" /> : (
              <Table
                head={["লিডের উৎস", "লিড এন্ট্রি"]}
                rows={activity.lead_sources.map((source) => [source.name, source.count])}
              />
            )}
          </div>
          <div className="mt-4 min-w-0">
            <div className="mb-1.5 text-[10px] font-black uppercase tracking-wide text-[#98A2B3]">যোগাযোগের তালিকা — কে কতজনের সাথে যোগাযোগ করেছেন</div>
            {activity.communication.length === 0 ? <Empty text="এই সময়ে কোনো যোগাযোগ সম্পন্ন হয়নি।" /> : (
              <ul className="divide-y divide-[#F1F2F4] rounded-lg border border-[#F1F2F4]">
                {activity.communication.map((c) => (
                  <li key={c.user_id}>
                    <button
                      type="button"
                      onClick={() => setOpenUser(openUser === c.user_id ? null : c.user_id)}
                      className="flex w-full items-center justify-between gap-3 px-3 py-2 text-left text-xs hover:bg-slate-50"
                      aria-expanded={openUser === c.user_id}
                    >
                      <span className="min-w-0 truncate font-bold text-[#101828]">{c.name}</span>
                      <span className="flex flex-shrink-0 items-center gap-2 text-[11px]">
                        <span className="rounded-full bg-[#EEF4FF] px-2 py-0.5 font-bold text-[#2554C7]">{fmt(c.guests_count)} জন</span>
                        <span className="text-[#667085]">{fmt(c.contacts)} যোগাযোগ</span>
                        <i className={`ti ${openUser === c.user_id ? "ti-chevron-up" : "ti-chevron-down"} text-[#98A2B3]`} aria-hidden="true" />
                      </span>
                    </button>
                    {openUser === c.user_id && (
                      <div className="max-h-72 overflow-y-auto bg-[#F9FAFB] px-3 pb-2">
                        <table className="w-full table-fixed text-left text-[11px]">
                          <thead className="sticky top-0 bg-[#F9FAFB] text-[#667085]">
                            <tr><th className="w-[40%] py-1.5 pr-2 font-semibold">অতিথি</th><th className="py-1.5 pr-2 font-semibold">মোবাইল</th><th className="py-1.5 pr-2 font-semibold">স্টেজ</th><th className="py-1.5 text-right font-semibold">কবে</th></tr>
                          </thead>
                          <tbody>
                            {c.guests.map((g) => (
                              <tr key={g.customer_id} onClick={() => navigate(`/admin/customers/${g.customer_id}`)} className="cursor-pointer border-t border-[#EAECF0] hover:bg-white">
                                <td className="truncate py-1.5 pr-2 font-semibold text-[#101828]">{g.name || "নামহীন অতিথি"}</td>
                                <td className="truncate py-1.5 pr-2 text-[#475467]">{g.mobile || "—"}</td>
                                <td className="truncate py-1.5 pr-2 text-[#475467]">{g.stage || "—"}</td>
                                <td className="py-1.5 text-right text-[#98A2B3]">{shortDate(g.at)}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                        {c.guests_count > c.guests.length && <div className="pt-1 text-[10px] text-[#98A2B3]">প্রথম {c.guests.length} জন দেখানো হচ্ছে</div>}
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </>
      )}
    </section>
  );
}

function Kpi({ label, value, sub, tone = "text-[#101828]" }) {
  const navigate = useNavigate();
  const destination = label.includes("বাকি")
    ? "/admin/tasks?tab=pending"
    : label.includes("সম্পন্ন")
      ? "/admin/tasks?tab=completed"
      : label.includes("রেজিস্ট্রেশন")
    ? "/admin/events"
    : label.includes("লিড") || label.includes("করণীয়")
      ? "/admin/tasks"
      : "";
  const content = <>
    <div className="min-w-0">
      <div className="truncate text-[11px] font-semibold text-[#667085]">{label}</div>
      {sub && <div className="truncate text-[10.5px] text-[#98A2B3]">{sub}</div>}
    </div>
    <div className={`flex-shrink-0 text-xl font-extrabold tabular-nums tracking-[0.01em] ${tone}`}>{fmt(value)}</div>
  </>;
  if (destination) {
    return (
      <button
        type="button"
        onClick={() => navigate(destination)}
        className="flex w-full items-center justify-between gap-2 rounded-xl border border-[#E4E7EC] bg-white px-3 py-2 text-left transition duration-200 hover:scale-[1.04] hover:border-[#84ADFF] hover:shadow-lg focus:outline-none focus:ring-2 focus:ring-[#2554C7]"
        title="সম্পর্কিত পেজে যান"
      >
        {content}
      </button>
    );
  }
  return (
    <div className="flex items-center justify-between gap-2 rounded-xl border border-[#E4E7EC] bg-white px-3 py-2">
      {content}
    </div>
  );
}

function Card({ title, hint, action, className = "", children }) {
  return (
    <section className={`flex min-w-0 flex-col rounded-xl border border-[#E4E7EC] bg-white p-4 ${className}`}>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <h2 className="text-sm font-black text-[#101828]">{title}</h2>
          {hint && <div className="text-[11px] text-[#667085]">{hint}</div>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

function Segmented({ value, onChange, options }) {
  return (
    <div className="inline-flex whitespace-nowrap rounded-lg bg-slate-100 p-0.5 text-xs font-bold">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          onClick={() => onChange(o.value)}
          className={`rounded-md px-3 py-1 ${value === o.value ? "bg-white text-[#101828] shadow-sm" : "text-slate-500 hover:text-slate-700"}`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

/** name · count rows with a thin bar showing each row's share — one colour only. */
function Bars({ title, rows, empty = "কিছু নেই" }) {
  const max = Math.max(1, ...rows.map((r) => r.count || 0));
  return (
    <div className="min-w-0">
      {title && <div className="mb-1.5 text-[10px] font-black uppercase tracking-wide text-[#98A2B3]">{title}</div>}
      {rows.length ? (
        <ul className="space-y-1.5">
          {rows.map((row) => (
            <li key={row.name} className="text-xs">
              <div className="flex items-baseline justify-between gap-3">
                <span className="truncate font-semibold text-slate-700" title={row.name}>{row.name}</span>
                <span className="font-extrabold tabular-nums text-[#101828]">{fmt(row.count)}</span>
              </div>
              <div className="mt-0.5 h-1 rounded-full bg-slate-100">
                <div className="h-1 rounded-full bg-[#2554C7]/70" style={{ width: `${Math.max(3, (row.count / max) * 100)}%` }} />
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <div className="rounded-lg bg-slate-50 px-3 py-3 text-center text-[11px] text-slate-400">{empty}</div>
      )}
    </div>
  );
}

function Table({ head, rows, textColumns = [] }) {
  return (
    <div className="max-h-[340px] overflow-auto">
      <table className="w-full min-w-0 table-fixed border-collapse text-left text-xs">
        <thead className="sticky top-0 z-10 bg-white">
          <tr className="border-b border-[#E4E7EC] text-[#667085]">
            <th className="w-9 whitespace-nowrap py-2 pr-2 font-semibold">ক্রম</th>
            {head.map((h, j) => (
              <th key={h} className={`py-2 pr-3 font-semibold ${j === 0 ? "w-[40%]" : "text-right"}`}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.slice(0, 30).map((row, i) => (
            <tr key={i} className="border-b border-[#F1F2F4] last:border-none hover:bg-slate-50">
              <td className="whitespace-nowrap py-2 pr-2 font-mono text-[11px] font-bold text-[#98A2B3]">{i + 1}</td>
              {row.map((cell, j) => (
                <td key={j} className={`py-2 pr-3 ${j === 0 ? "truncate font-semibold text-[#101828]" : "text-right tabular-nums text-[#344054]"}`} title={j === 0 ? String(cell) : undefined}>
                  {j === 0 || textColumns.includes(j) ? cell : fmt(cell)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Empty({ text }) {
  return <div className="py-6 text-center text-xs text-[#98A2B3]">{text}</div>;
}
