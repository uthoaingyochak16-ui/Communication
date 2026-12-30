import { useEffect, useMemo, useState } from "react";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { getCallEmployee, listCallEmployees } from "../../../api/calls.js";
import { useRealtimeRefresh } from "../../../realtime/RealtimeContext.jsx";
import { Modal } from "../ui.jsx";
import { Card, Empty, ErrorNote, Kpi, Loading, PeriodPicker, Person, StatusBadge } from "./callsUi.jsx";
import { bn, btnGhost, dateTime, errText, inputCls, money, num, talkTime } from "./callsFormat.js";

const SORTS = {
  talk: ["কথার সময়", (a, b) => b.talk_seconds - a.talk_seconds],
  calls: ["কলের সংখ্যা", (a, b) => b.calls - a.calls],
  rate: ["রিসিভের হার", (a, b) => b.answer_rate - a.answer_rate],
  cost: ["খরচ", (a, b) => b.cost - a.cost],
  name: ["নাম", (a, b) => a.name.localeCompare(b.name)],
};

/** কর্মী ট্র্যাকিং: per person — calls, answered, talk time, answer rate, cost, active days, first / last call, on a call now. */
export default function CallEmployees({ access, period, setPeriod, openUserId, setOpenUserId, onShowCalls }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [sort, setSort] = useState("talk");
  const [find, setFind] = useState("");

  const load = () => listCallEmployees({ start: period.start, end: period.end })
    .then((res) => { setData(res.data); setError(""); })
    .catch((err) => setError(errText(err)));
  useEffect(() => { setData(null); load(); }, [period.start, period.end]); // eslint-disable-line react-hooks/exhaustive-deps
  useRealtimeRefresh(["call_records"], load);

  const rows = useMemo(() => {
    const q = find.trim().toLowerCase();
    return [...(data?.items || [])].filter((r) => !q || `${r.name} ${r.sip_number} ${r.designation}`.toLowerCase().includes(q)).sort(SORTS[sort][1]);
  }, [data, sort, find]);
  const cur = data?.currency || access.currency;
  const onCall = rows.filter((r) => r.on_call).length;
  const idle = rows.filter((r) => r.sip_number && r.calls === 0).length;

  return (
    <div className="space-y-2.5 sm:space-y-3">
      <PeriodPicker value={period} onChange={setPeriod} />
      <ErrorNote text={error} />
      {!data ? <Loading /> : (
        <>
          <div className="grid grid-cols-2 gap-2 sm:gap-2.5 md:grid-cols-4">
            <Kpi icon="ti-users" label="কর্মী" value={num(rows.length)} sub="SIP নম্বর বা কল আছে" />
            <Kpi icon="ti-phone-call" tone="teal" label="এখন কলে" value={num(onCall)} />
            <Kpi icon="ti-zzz" tone="amber" label="একটিও কল নেই" value={num(idle)} sub="এই সময়ে" />
            <Kpi icon="ti-clock-hour-4" tone="violet" label="টিমের মোট কথা" value={talkTime(rows.reduce((s, r) => s + r.talk_seconds, 0))} />
          </div>
          <Card>
            <div className="mb-3 flex flex-wrap items-center gap-2">
              <label className="relative min-w-0 flex-1 basis-full sm:basis-[240px]">
                <span className="sr-only">কর্মী খুঁজুন</span>
                <i className="ti ti-search pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[#98A2B3]" aria-hidden="true" />
                <input value={find} onChange={(e) => setFind(e.target.value)} placeholder="নাম বা SIP নম্বর…" className={`${inputCls} pl-9`} />
              </label>
              <label className="flex w-full items-center gap-1.5 text-[12.5px] font-semibold text-[#667085] sm:w-auto">সাজান
                <select value={sort} onChange={(e) => setSort(e.target.value)} className={`${inputCls} flex-1 sm:w-auto`}>
                  {Object.entries(SORTS).map(([k, [label]]) => <option key={k} value={k}>{label}</option>)}
                </select>
              </label>
            </div>
            {rows.length === 0 ? <Empty icon="ti-users" text="কোনো কর্মী নেই — আগে সেটিংস → SIP নম্বর তালিকা থেকে নম্বর দিন" /> : (
              <>
              <ul className="-mx-1 divide-y divide-[#F2F4F7] md:hidden">
                {rows.map((r) => (
                  <li key={r.user_id}>
                    <button type="button" onClick={() => setOpenUserId(r.user_id)}
                      className="w-full rounded-lg px-1 py-2.5 text-left transition-colors duration-150 active:bg-[#F2F4F7]">
                      <div className="flex items-center justify-between gap-2">
                        <Person name={r.name} image={r.image} sub={r.sip_number ? `SIP ${r.sip_number}${r.sip_enabled ? "" : " (বন্ধ)"}` : r.designation} />
                        {r.on_call ? <StatusBadge status={r.on_call.status} /> : <span className="rounded-full bg-[#F2F4F7] px-2 py-0.5 text-[11px] font-semibold text-[#667085]">ফ্রি</span>}
                      </div>
                      <div className="mt-2 grid grid-cols-3 divide-x divide-[#EAECF0] rounded-lg bg-[#F9FAFB] py-1.5 text-center">
                        <MiniStat label="কল / রিসিভ" value={`${num(r.calls)} / ${num(r.answered)}`} />
                        <MiniStat label="মোট কথা" value={talkTime(r.talk_seconds)} />
                        <MiniStat label="খরচ" value={money(r.cost, cur)} />
                      </div>
                      <div className="mt-1.5 flex items-center justify-between gap-2 text-[11.5px] text-[#667085]">
                        <RateBar value={r.answer_rate} />
                        <span className="truncate">শেষ কল {dateTime(r.last_call)}</span>
                      </div>
                      {r.limit_minutes > 0 && (
                        <div className={`mt-1 text-[11px] ${r.month_minutes >= r.limit_minutes ? "font-bold text-[#B42318]" : "text-[#98A2B3]"}`}>
                          মাসিক সীমা {num(r.month_minutes, 1)}/{bn(r.limit_minutes)} মিনিট
                        </div>
                      )}
                    </button>
                  </li>
                ))}
              </ul>
              <div className="hidden overflow-x-auto rounded-xl border border-[#E4E7EC] md:block">
                <table className="w-full min-w-[860px] border-collapse text-left text-[12.5px]">
                  <thead className="bg-[#F9FAFB] text-[11px] font-bold text-[#667085]">
                    <tr>
                      <th scope="col" className="px-3 py-2">কর্মী</th>
                      <th scope="col" className="px-3 py-2">এখন</th>
                      <th scope="col" className="px-3 py-2 text-right">কল</th>
                      <th scope="col" className="px-3 py-2 text-right">রিসিভ</th>
                      <th scope="col" className="px-3 py-2">রিসিভের হার</th>
                      <th scope="col" className="px-3 py-2 text-right">মোট কথা</th>
                      <th scope="col" className="px-3 py-2 text-right">গড়</th>
                      <th scope="col" className="px-3 py-2 text-right">অতিথি</th>
                      <th scope="col" className="px-3 py-2 text-right">সক্রিয় দিন</th>
                      <th scope="col" className="px-3 py-2">শেষ কল</th>
                      <th scope="col" className="px-3 py-2 text-right">খরচ</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r) => (
                      <tr key={r.user_id} onClick={() => setOpenUserId(r.user_id)} className="cursor-pointer border-t border-[#F2F4F7] transition-colors duration-150 hover:bg-[#F8FAFF]">
                        <td className="px-3 py-2">
                          <button type="button" onClick={(e) => { e.stopPropagation(); setOpenUserId(r.user_id); }} className="text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-[#2554C7]/30">
                            <Person name={r.name} image={r.image} sub={r.sip_number ? `SIP ${r.sip_number}${r.sip_enabled ? "" : " (বন্ধ)"}` : r.designation} />
                          </button>
                        </td>
                        <td className="px-3 py-2">{r.on_call ? <StatusBadge status={r.on_call.status} /> : <span className="text-[11.5px] text-[#98A2B3]">ফ্রি</span>}</td>
                        <td className="px-3 py-2 text-right tabular-nums">{num(r.calls)}</td>
                        <td className="px-3 py-2 text-right tabular-nums">{num(r.answered)}</td>
                        <td className="px-3 py-2"><RateBar value={r.answer_rate} /></td>
                        <td className="whitespace-nowrap px-3 py-2 text-right font-semibold tabular-nums text-[#101828]">{talkTime(r.talk_seconds)}</td>
                        <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums">{talkTime(r.avg_talk_seconds)}</td>
                        <td className="px-3 py-2 text-right tabular-nums">{num(r.guests)}</td>
                        <td className="px-3 py-2 text-right tabular-nums">{num(r.active_days)}</td>
                        <td className="whitespace-nowrap px-3 py-2 text-[#475467]">{dateTime(r.last_call)}</td>
                        <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums">
                          {money(r.cost, cur)}
                          {r.limit_minutes > 0 && (
                            <div className={`text-[10.5px] ${r.month_minutes >= r.limit_minutes ? "font-bold text-[#B42318]" : "text-[#98A2B3]"}`}>
                              সীমা {num(r.month_minutes, 1)}/{bn(r.limit_minutes)} মি
                            </div>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              </>
            )}
          </Card>
        </>
      )}
      {openUserId && (
        <EmployeeModal userId={openUserId} period={period} currency={cur} onClose={() => setOpenUserId(null)}
          onShowCalls={() => { onShowCalls(openUserId); setOpenUserId(null); }} />
      )}
    </div>
  );
}

function MiniStat({ label, value }) {
  return (
    <div className="min-w-0 px-1.5">
      <div className="truncate text-[10.5px] font-semibold text-[#667085]">{label}</div>
      <div className="truncate text-[13px] font-semibold tabular-nums text-[#101828]">{value}</div>
    </div>
  );
}

function RateBar({ value }) {
  const tone = value >= 60 ? "#12B76A" : value >= 35 ? "#FDB022" : "#F04438";
  return (
    <div className="flex items-center gap-2" aria-label={`রিসিভের হার ${value}%`}>
      <div className="h-1.5 w-16 overflow-hidden rounded-full bg-[#F2F4F7]">
        <div className="h-full rounded-full" style={{ width: `${Math.min(100, value)}%`, background: tone }} />
      </div>
      <span className="tabular-nums text-[11.5px] text-[#475467]">{num(value, 1)}%</span>
    </div>
  );
}

/** One person: KPIs, minutes per day, busiest hours, limit use. */
export function EmployeeModal({ userId, period, currency, onClose, onShowCalls }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    getCallEmployee(userId, { start: period.start, end: period.end })
      .then((res) => setData(res.data)).catch((err) => setError(errText(err)));
  }, [userId, period.start, period.end]);
  const t = data?.totals;
  const busiest = data ? data.by_hour.reduce((b, h) => (h.calls > b.calls ? h : b), { hour: 0, calls: 0 }) : null;
  return (
    <Modal title={data ? `${data.user.name} — কলের হিসাব` : "কর্মীর কলের হিসাব"} onClose={onClose} width="max-w-3xl">
      <ErrorNote text={error} />
      {!data ? (!error && <Loading />) : (
        <div className="space-y-3">
          <div className="text-[12px] text-[#667085]">
            {data.user.designation || ""}{data.sip_number ? ` · SIP ${data.sip_number}` : ""} · {bn(data.start)} থেকে {bn(data.end)}
          </div>
          <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
            <Kpi icon="ti-phone-outgoing" label="কল" value={num(t.calls)} sub={`রিসিভ ${num(t.answered)}`} />
            <Kpi icon="ti-percentage" tone="green" label="রিসিভের হার" value={`${num(t.answer_rate, 1)}%`} />
            <Kpi icon="ti-clock-hour-4" tone="teal" label="মোট কথা" value={talkTime(t.talk_seconds)} sub={`সবচেয়ে লম্বা ${talkTime(t.longest_seconds)}`} />
            <Kpi icon="ti-receipt" tone="violet" label="খরচ" value={money(t.cost, currency)} />
          </div>
          {data.limit_minutes > 0 && (
            <div>
              <div className="mb-1 flex justify-between text-[12px] text-[#475467]">
                <span>এই মাসের সীমা</span><span className="tabular-nums">{num(data.month_minutes, 1)} / {bn(data.limit_minutes)} মিনিট</span>
              </div>
              <div className="h-2 overflow-hidden rounded-full bg-[#F2F4F7]">
                <div className={`h-full rounded-full ${data.month_minutes >= data.limit_minutes ? "bg-[#F04438]" : "bg-[#2554C7]"}`}
                  style={{ width: `${Math.min(100, (data.month_minutes / data.limit_minutes) * 100)}%` }} />
              </div>
            </div>
          )}
          <div className="h-52 rounded-xl border border-[#E4E7EC] p-2" role="img" aria-label="দিনভিত্তিক কথার মিনিট">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={data.by_day} margin={{ top: 6, right: 6, left: -20, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#EAECF0" />
                <XAxis dataKey="day" tickFormatter={(d) => bn(d.slice(8, 10))} tick={{ fontSize: 11, fill: "#667085" }} tickLine={false} axisLine={false} minTickGap={10} />
                <YAxis tick={{ fontSize: 11, fill: "#667085" }} tickLine={false} axisLine={false} />
                <Tooltip labelFormatter={(d) => bn(d)} formatter={(v) => [`${bn(v)} মিনিট`, "কথা"]} contentStyle={{ borderRadius: 12, fontSize: 12 }} />
                <Area type="monotone" dataKey="minutes" stroke="#2554C7" fill="#C7D7FE" strokeWidth={2} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 text-[12px] text-[#475467]">
            <span>
              {busiest.calls ? `সবচেয়ে বেশি কল ${bn(busiest.hour)}টায় (${bn(busiest.calls)}টি)` : "এই সময়ে কোনো কল নেই"}
            </span>
            <button type="button" onClick={onShowCalls} className={`${btnGhost} w-full sm:w-auto`}><i className="ti ti-list" aria-hidden="true" />এই কর্মীর সব কল</button>
          </div>
        </div>
      )}
    </Modal>
  );
}
