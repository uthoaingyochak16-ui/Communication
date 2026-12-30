import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { exportCallBilling, getCallBilling } from "../../../api/calls.js";
import { useRealtimeRefresh } from "../../../realtime/RealtimeContext.jsx";
import { Card, Empty, ErrorNote, Kpi, Loading } from "./callsUi.jsx";
import { bn, btnGhost, errText, inputCls, money, num, saveBlob, talkTime, thisMonth } from "./callsFormat.js";

const MONTHS = ["জানুয়ারি", "ফেব্রুয়ারি", "মার্চ", "এপ্রিল", "মে", "জুন", "জুলাই", "আগস্ট", "সেপ্টেম্বর", "অক্টোবর", "নভেম্বর", "ডিসেম্বর"];
const monthName = (m) => `${MONTHS[Number(m.slice(5, 7)) - 1] || ""} ${bn(m.slice(0, 4))}`;

/** মাসিক বিল: usage by rate, by person, by day; fixed fee + VAT; budget and month-end projection; 6-month trend. */
export default function CallBilling({ access, onGoSettings }) {
  const [month, setMonth] = useState(thisMonth());
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = () => getCallBilling(month)
    .then((res) => { setData(res.data); setError(""); })
    .catch((err) => setError(errText(err)));
  useEffect(() => { setData(null); load(); }, [month]); // eslint-disable-line react-hooks/exhaustive-deps
  useRealtimeRefresh(["call_records"], load);

  async function download() {
    setBusy(true);
    try { saveBlob((await exportCallBilling(month)).data, `call-bill-${month}.csv`); }
    catch (err) { setError(errText(err, "ডাউনলোড করা যায়নি")); }
    finally { setBusy(false); }
  }

  const cur = data?.currency || access.currency;
  const t = data?.totals;
  const budgetUse = t && t.budget > 0 ? (t.usage / t.budget) * 100 : 0;

  return (
    <div className="space-y-2.5 sm:space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <label className="flex w-full items-center gap-2 text-[12.5px] font-bold text-[#344054] sm:w-auto">মাস
          <input type="month" value={month} max={thisMonth()} onChange={(e) => e.target.value && setMonth(e.target.value)} className={`${inputCls} flex-1 sm:w-auto`} />
        </label>
        <div className="flex w-full gap-2 sm:ml-auto sm:w-auto">
          {access.can_billing && (
            <button type="button" onClick={onGoSettings} className={`${btnGhost} flex-1 sm:flex-none`}><i className="ti ti-adjustments" aria-hidden="true" />রেট ও সীমা</button>
          )}
          <button type="button" onClick={download} disabled={busy || !data} className={`${btnGhost} flex-1 sm:flex-none`}>
            <i className="ti ti-download" aria-hidden="true" />{busy ? "তৈরি হচ্ছে…" : "বিল CSV"}
          </button>
        </div>
      </div>
      <ErrorNote text={error} />
      {!data ? <Loading /> : (
        <>
          {t.unpriced > 0 && (
            <div className="rounded-lg bg-[#FFFAEB] px-3 py-2 text-[12.5px] text-[#B54708]">
              
              {bn(t.unpriced)}টি রিসিভ হওয়া কলের দাম হিসাব হয়নি (এই অংশ চালুর আগের কল)। {access.can_billing ? "রেট ও সীমা → “এই মাস আবার হিসাব করুন” চাপুন।" : "রেট সেট করার অনুমতি যাঁর আছে তাঁকে বলুন।"}
            </div>
          )}
          <div className="grid grid-cols-2 gap-2 sm:gap-2.5 lg:grid-cols-4">
            <Kpi icon="ti-receipt" tone="violet" label={`${monthName(data.month)} — সর্বমোট`} value={money(t.grand_total, cur)}
              sub={data.whole_org ? `কল ${money(t.usage, cur)} + স্থায়ী ${money(t.fixed, cur)} + ভ্যাট ${money(t.vat, cur)}` : `ভ্যাট সহ (${num(t.vat_percent, 1)}%)`} />
            <Kpi icon="ti-phone-outgoing" label="কল / রিসিভ" value={`${num(t.calls)} / ${num(t.answered)}`} />
            <Kpi icon="ti-clock-dollar" tone="teal" label="বিল হওয়া সময়" value={talkTime(t.billable_seconds)} sub={`কথা ${talkTime(t.talk_seconds)}`} />
            <Kpi icon="ti-trending-up" tone="amber" label="মাস শেষে আনুমানিক" value={money(t.projected_usage, cur)} sub="এখনকার গতিতে (কলের খরচ)" />
          </div>

          {data.whole_org && t.budget > 0 && (
            <Card title="মাসিক বাজেট" icon="ti-wallet">
              <div className="mb-1 flex justify-between text-[12.5px] text-[#475467]">
                <span>{money(t.usage, cur)} খরচ হয়েছে</span><span>বাজেট {money(t.budget, cur)}</span>
              </div>
              <div className="h-2.5 overflow-hidden rounded-full bg-[#F2F4F7]" role="progressbar" aria-valuenow={Math.round(budgetUse)} aria-valuemin={0} aria-valuemax={100} aria-label="বাজেট ব্যবহার">
                <div className={`h-full rounded-full ${budgetUse >= 100 ? "bg-[#F04438]" : budgetUse >= 80 ? "bg-[#FDB022]" : "bg-[#12B76A]"}`} style={{ width: `${Math.min(100, budgetUse)}%` }} />
              </div>
              <p className="mt-1 text-[11.5px] text-[#667085]">
                {budgetUse >= 100 ? "বাজেট শেষ হয়ে গেছে।" : `${num(budgetUse, 1)}% ব্যবহার হয়েছে`}
                {t.projected_usage > t.budget && budgetUse < 100 ? " — এই গতিতে মাস শেষের আগেই বাজেট ছাড়িয়ে যাবে।" : ""}
              </p>
            </Card>
          )}

          <div className="grid gap-3 xl:grid-cols-2">
            <Card title="গত ৬ মাস" icon="ti-chart-histogram">
              <div className="h-52 sm:h-56" role="img" aria-label="গত ছয় মাসের কলের খরচ">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.trend} margin={{ top: 4, right: 4, left: -10, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#EAECF0" />
                    <XAxis dataKey="month" tickFormatter={(m) => (MONTHS[Number(m.slice(5, 7)) - 1] || "").slice(0, 4)} tick={{ fontSize: 11, fill: "#667085" }} tickLine={false} axisLine={false} />
                    <YAxis tick={{ fontSize: 11, fill: "#667085" }} tickLine={false} axisLine={false} />
                    <Tooltip labelFormatter={monthName} formatter={(v) => [money(v, cur), "খরচ"]} contentStyle={{ borderRadius: 12, fontSize: 12 }} />
                    <Bar dataKey="cost" fill="#7A5AF8" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Card>
            <Card title="রেট অনুযায়ী" icon="ti-tags">
              {data.by_rate.length === 0 ? <Empty icon="ti-tags" text="এই মাসে রিসিভ হওয়া কল নেই" /> : (
                <table className="w-full text-left text-[12.5px]">
                  <thead className="text-[11px] font-bold text-[#667085]">
                    <tr><th scope="col" className="py-1.5">রেট</th><th scope="col" className="py-1.5 text-right">কল</th><th scope="col" className="py-1.5 text-right">মিনিট</th><th scope="col" className="py-1.5 text-right">খরচ</th></tr>
                  </thead>
                  <tbody>
                    {data.by_rate.map((r) => (
                      <tr key={r.name} className="border-t border-[#F2F4F7]">
                        <td className="py-1.5"><span className="font-semibold text-[#101828]">{r.name}</span>{r.rate != null && <span className="text-[#98A2B3]"> · {money(r.rate, cur)}/মি</span>}</td>
                        <td className="py-1.5 text-right tabular-nums">{num(r.calls)}</td>
                        <td className="py-1.5 text-right tabular-nums">{num(r.billable_seconds / 60, 1)}</td>
                        <td className="py-1.5 text-right font-semibold tabular-nums">{money(r.cost, cur)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </Card>
          </div>

          <Card title="কর্মী অনুযায়ী বিল" icon="ti-users">
            {data.people.length === 0 ? <Empty icon="ti-users" text="এই মাসে কোনো কল নেই" /> : (
              <>
              <ul className="-mx-1 divide-y divide-[#F2F4F7] md:hidden">
                {data.people.map((p) => (
                  <li key={p.user_id || p.name} className="px-1 py-2">
                    <div className="flex items-center justify-between gap-2">
                      <span className="min-w-0 truncate text-[13.5px] font-semibold text-[#101828]">{p.name}</span>
                      <span className="flex-shrink-0 text-[14px] font-semibold tabular-nums text-[#101828]">{money(p.cost, cur)}</span>
                    </div>
                    <div className="mt-0.5 flex flex-wrap gap-x-3 text-[11.5px] tabular-nums text-[#667085]">
                      <span>কল {num(p.calls)} · রিসিভ {num(p.answered)}</span>
                      <span>কথা {talkTime(p.talk_seconds)}</span>
                      <span>বিল {num(p.billable_seconds / 60, 1)} মি</span>
                      {t.usage > 0 && <span>ভাগ {num((p.cost / t.usage) * 100, 1)}%</span>}
                    </div>
                  </li>
                ))}
              </ul>
              <dl className="mt-2 space-y-1 rounded-xl bg-[#F9FAFB] p-3 text-[12.5px] md:hidden">
                <div className="flex justify-between font-bold text-[#101828]"><dt>কলের খরচ</dt><dd className="tabular-nums">{money(t.usage, cur)}</dd></div>
                {data.whole_org && t.fixed > 0 && <div className="flex justify-between text-[#475467]"><dt>মাসিক স্থায়ী চার্জ</dt><dd className="tabular-nums">{money(t.fixed, cur)}</dd></div>}
                {t.vat > 0 && <div className="flex justify-between text-[#475467]"><dt>ভ্যাট ({num(t.vat_percent, 1)}%)</dt><dd className="tabular-nums">{money(t.vat, cur)}</dd></div>}
                <div className="flex justify-between border-t border-[#E4E7EC] pt-1.5 text-[14px] font-bold text-[#101828]"><dt>সর্বমোট</dt><dd className="tabular-nums">{money(t.grand_total, cur)}</dd></div>
              </dl>
              <div className="hidden overflow-x-auto md:block">
                <table className="w-full min-w-[560px] text-left text-[12.5px]">
                  <thead className="text-[11px] font-bold text-[#667085]">
                    <tr>
                      <th scope="col" className="py-1.5">কর্মী</th><th scope="col" className="py-1.5 text-right">কল</th><th scope="col" className="py-1.5 text-right">রিসিভ</th>
                      <th scope="col" className="py-1.5 text-right">কথা</th><th scope="col" className="py-1.5 text-right">বিল (মিনিট)</th><th scope="col" className="py-1.5 text-right">খরচ</th><th scope="col" className="py-1.5 text-right">ভাগ</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.people.map((p) => (
                      <tr key={p.user_id || p.name} className="border-t border-[#F2F4F7]">
                        <td className="py-1.5 font-semibold text-[#101828]">{p.name}</td>
                        <td className="py-1.5 text-right tabular-nums">{num(p.calls)}</td>
                        <td className="py-1.5 text-right tabular-nums">{num(p.answered)}</td>
                        <td className="py-1.5 text-right tabular-nums">{talkTime(p.talk_seconds)}</td>
                        <td className="py-1.5 text-right tabular-nums">{num(p.billable_seconds / 60, 1)}</td>
                        <td className="py-1.5 text-right font-semibold tabular-nums">{money(p.cost, cur)}</td>
                        <td className="py-1.5 text-right tabular-nums text-[#667085]">{t.usage ? `${num((p.cost / t.usage) * 100, 1)}%` : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                  <tfoot>
                    <tr className="border-t-2 border-[#E4E7EC] font-black text-[#101828]">
                      <td className="py-2">কলের খরচ</td><td colSpan={4} /><td className="py-2 text-right tabular-nums">{money(t.usage, cur)}</td><td />
                    </tr>
                    {data.whole_org && t.fixed > 0 && (<tr className="text-[#475467]"><td className="py-1">মাসিক স্থায়ী চার্জ</td><td colSpan={4} /><td className="py-1 text-right tabular-nums">{money(t.fixed, cur)}</td><td /></tr>)}
                    {t.vat > 0 && (<tr className="text-[#475467]"><td className="py-1">ভ্যাট ({num(t.vat_percent, 1)}%)</td><td colSpan={4} /><td className="py-1 text-right tabular-nums">{money(t.vat, cur)}</td><td /></tr>)}
                    <tr className="font-black text-[#5925DC]"><td className="py-1.5">সর্বমোট</td><td colSpan={4} /><td className="py-1.5 text-right tabular-nums">{money(t.grand_total, cur)}</td><td /></tr>
                  </tfoot>
                </table>
              </div>
              </>
            )}
          </Card>
          {!data.whole_org && (
            <p className="text-[11.5px] text-[#98A2B3]">এখানে শুধু আপনার দেখার অনুমতি থাকা কলের বিল; অফিসের স্থায়ী চার্জ ও বাজেট সুপার এডমিনের বিলে থাকে।</p>
          )}
        </>
      )}
    </div>
  );
}
