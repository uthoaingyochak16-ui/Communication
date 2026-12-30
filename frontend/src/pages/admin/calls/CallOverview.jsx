import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { getCallSummary } from "../../../api/calls.js";
import { useRealtimeRefresh } from "../../../realtime/RealtimeContext.jsx";
import { Card, Empty, ErrorNote, Kpi, Loading, PeriodPicker } from "./callsUi.jsx";
import { DISPOSITION_LABELS, bn, errText, linkBtn, money, num, talkTime } from "./callsFormat.js";

const shortDay = (d) => bn(d.slice(8, 10)) + "/" + bn(d.slice(5, 7));

/** ড্যাশবোর্ড: KPIs, calls per day (answered / missed / failed), busiest hours, top callers, call results. */
export default function CallOverview({ access, period, setPeriod, onOpenEmployee, onOpenRecords }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  const load = () => getCallSummary({ start: period.start, end: period.end })
    .then((res) => { setData(res.data); setError(""); })
    .catch((err) => setError(errText(err)));
  useEffect(() => { setData(null); load(); }, [period.start, period.end]); // eslint-disable-line react-hooks/exhaustive-deps
  useRealtimeRefresh(["call_records"], load);

  const cur = data?.currency || access.currency;
  const t = data?.totals;
  const peak = data ? data.by_hour.reduce((best, h) => (h.calls > best.calls ? h : best), { hour: 0, calls: 0 }) : null;

  return (
    <div className="space-y-2.5 sm:space-y-3">
      <PeriodPicker value={period} onChange={setPeriod} />
      <ErrorNote text={error} />
      {!data ? <Loading /> : (
        <>
          <div className="grid grid-cols-2 gap-2 sm:gap-2.5 md:grid-cols-3 2xl:grid-cols-6">
            <Kpi icon="ti-phone-outgoing" label="মোট কল" value={num(t.calls)} sub={`${num(t.guests)} জন অতিথি`} />
            <Kpi icon="ti-phone-check" tone="green" label="রিসিভ হয়েছে" value={num(t.answered)} sub={`রিসিভের হার ${num(t.answer_rate, 1)}%`} />
            <Kpi icon="ti-phone-x" tone="amber" label="রিসিভ হয়নি / ব্যর্থ" value={num(t.missed + t.failed)} sub={`ব্যর্থ ${num(t.failed)}`} />
            <Kpi icon="ti-clock-hour-4" tone="teal" label="মোট কথা" value={talkTime(t.talk_seconds)} sub={`গড় ${talkTime(t.avg_talk_seconds)}`} />
            <Kpi icon="ti-receipt" tone="violet" label="খরচ" value={money(t.cost, cur)} sub={`রেকর্ডিং ${num(t.recordings)}টি`} />
            <Kpi icon="ti-broadcast" tone={t.live ? "red" : "gray"} label="এখন চলছে" value={num(t.live)} sub={peak?.calls ? `ব্যস্ততম সময় ${bn(peak.hour)}টা` : "—"} />
          </div>

          <div className="grid gap-2.5 sm:gap-3 xl:grid-cols-3">
            <Card title="দিনভিত্তিক কল" icon="ti-chart-bar" className="xl:col-span-2">
              {t.calls === 0 ? <Empty icon="ti-chart-bar" text="এই সময়ে কোনো কল নেই" /> : (
                <div className="h-48 sm:h-64" role="img" aria-label={`দিনভিত্তিক কল: মোট ${t.calls}, রিসিভ ${t.answered}`}>
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={data.by_day} margin={{ top: 4, right: 4, left: -18, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#EAECF0" />
                      <XAxis dataKey="day" tickFormatter={shortDay} tick={{ fontSize: 11, fill: "#667085" }} tickLine={false} axisLine={false} minTickGap={12} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "#667085" }} tickLine={false} axisLine={false} />
                      <Tooltip labelFormatter={shortDay} formatter={(v, n) => [bn(v), n]} contentStyle={{ borderRadius: 12, fontSize: 12 }} />
                      <Legend wrapperStyle={{ fontSize: 12 }} />
                      <Bar dataKey="answered" name="রিসিভ" stackId="a" fill="#12B76A" />
                      <Bar dataKey="missed" name="রিসিভ হয়নি" stackId="a" fill="#FDB022" />
                      <Bar dataKey="failed" name="ব্যর্থ" stackId="a" fill="#F04438" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </Card>

            <Card title="ঘণ্টাভিত্তিক ব্যস্ততা" icon="ti-clock">
              {t.calls === 0 ? <Empty icon="ti-clock" text="তথ্য নেই" /> : (
                <div className="h-48 sm:h-64" role="img" aria-label={`সবচেয়ে বেশি কল ${peak.hour}টায়`}>
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={data.by_hour.filter((h) => h.hour >= 7 && h.hour <= 23)} margin={{ top: 4, right: 4, left: -24, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#EAECF0" />
                      <XAxis dataKey="hour" tickFormatter={(h) => bn(h)} tick={{ fontSize: 11, fill: "#667085" }} tickLine={false} axisLine={false} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "#667085" }} tickLine={false} axisLine={false} />
                      <Tooltip labelFormatter={(h) => `${bn(h)}টা`} formatter={(v, n) => [bn(v), n]} contentStyle={{ borderRadius: 12, fontSize: 12 }} />
                      <Bar dataKey="calls" name="কল" fill="#84ADFF" radius={[4, 4, 0, 0]} />
                      <Bar dataKey="answered" name="রিসিভ" fill="#2554C7" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </Card>
          </div>

          <div className="grid gap-2.5 sm:gap-3 lg:grid-cols-2">
            {access.sees_team && (
              <Card title="সবচেয়ে বেশি কথা বলেছেন" icon="ti-trophy"
                action={<button type="button" onClick={() => onOpenEmployee(null)} className={linkBtn}>কর্মী ট্র্যাকিং<i className="ti ti-chevron-right" aria-hidden="true" /></button>}>
                {data.top_people.length === 0 ? <Empty icon="ti-users" text="কেউ কল করেননি" /> : (
                  <ol className="space-y-1.5">
                    {data.top_people.map((p, i) => {
                      const max = data.top_people[0].talk_seconds || 1;
                      return (
                        <li key={p.user_id || i}>
                          <button type="button" onClick={() => p.user_id && onOpenEmployee(p.user_id)}
                            className="min-h-[44px] w-full rounded-xl px-2 py-2 text-left transition-colors duration-150 hover:bg-[#F9FAFB] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2554C7]/40">
                            <div className="flex items-center justify-between gap-2 text-[12.5px]">
                              <span className="min-w-0 truncate font-bold text-[#101828]"><span className="mr-1.5 text-[#98A2B3]">{bn(i + 1)}.</span>{p.name}</span>
                              <span className="whitespace-nowrap tabular-nums text-[#475467]">{talkTime(p.talk_seconds)} · {bn(p.calls)} কল</span>
                            </div>
                            <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-[#F2F4F7]">
                              <div className="h-full rounded-full bg-[#2554C7]" style={{ width: `${Math.max(4, (p.talk_seconds / max) * 100)}%` }} />
                            </div>
                          </button>
                        </li>
                      );
                    })}
                  </ol>
                )}
              </Card>
            )}
            <Card title="কলের ফলাফল" icon="ti-tags"
              action={<button type="button" onClick={onOpenRecords} className={linkBtn}>সব কল<i className="ti ti-chevron-right" aria-hidden="true" /></button>}>
              {data.dispositions.length === 0 ? (
                <Empty icon="ti-tags" text="এখনো কোনো কলে ফলাফল লেখা হয়নি — কল রেকর্ড থেকে কল খুলে ফলাফল বাছুন" />
              ) : (
                <ul className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                  {data.dispositions.map((d) => (
                    <li key={d.key} className="rounded-lg bg-[#F9FAFB] px-3 py-2">
                      <div className="text-[11.5px] text-[#667085]">{DISPOSITION_LABELS[d.key] || d.key}</div>
                      <div className="text-[17px] font-bold tabular-nums text-[#101828]">{bn(d.count)}</div>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </div>
          {access.my_limit_minutes > 0 && (
            <div className="rounded-lg bg-[#F2F4F7] px-3 py-2 text-[12.5px] text-[#344054]">
              এই মাসে আপনার কলের সীমা {bn(access.my_limit_minutes)} মিনিট — ব্যবহার হয়েছে {num(access.my_minutes_used, 1)} মিনিট।
            </div>
          )}
        </>
      )}
    </div>
  );
}
