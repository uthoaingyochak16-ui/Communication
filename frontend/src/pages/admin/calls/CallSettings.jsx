import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getCallLimits, getCallRates, recalculateCallRates, saveCallLimit, saveCallRates } from "../../../api/calls.js";
import { getCallRecordingSettings, saveCallRecordingSettings } from "../../../api/guest.js";
import { Card, ErrorNote, Loading } from "./callsUi.jsx";
import { bn, btnGhost, btnPrimary, errText, inputCls, money, num, thisMonth } from "./callsFormat.js";

/** রেট ও সীমা: call rates (calls.billing), per-person monthly limits, recording switch, links to SIP setup. */
export default function CallSettings({ access }) {
  return (
    <div className="space-y-3">
      {access.can_billing ? <RatesCard /> : access.sees_team && <RatesView />}
      {(access.can_billing || access.sees_team) && <LimitsCard canEdit={access.can_billing} />}
      {access.can_recording_settings && <RecordingCard />}
      {access.can_numbers && (
        <Card title="SIP নম্বর ও ট্রাঙ্ক" icon="ti-server-2">
          <p className="mb-3 text-[12.5px] text-[#475467]">
            কাকে কোন SIP নম্বর (এক্সটেনশন), চালু / বন্ধ, আর SIP ট্রাঙ্কের সার্ভার — এসব সেটিংসের “SIP নম্বর তালিকা”-তে।
          </p>
          <Link to="/admin/settings?open=sip-numbers" className={btnGhost}><i className="ti ti-list-numbers" aria-hidden="true" />SIP নম্বর তালিকা খুলুন</Link>
        </Card>
      )}
    </div>
  );
}

const emptyRule = () => ({ name: "", prefixes: "", rate: "", pulse_seconds: 60 });

function Field({ label, hint, children }) {
  return (
    <label className="block text-[12px] font-bold text-[#344054]">
      {label}
      <div className="mt-1">{children}</div>
      {hint && <span className="mt-0.5 block text-[11px] font-normal text-[#98A2B3]">{hint}</span>}
    </label>
  );
}

function RatesCard() {
  const [rates, setRates] = useState(null);
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [month, setMonth] = useState(thisMonth());

  useEffect(() => { getCallRates().then((r) => setRates(r.data)).catch((e) => setError(errText(e))); }, []);
  const set = (patch) => { setRates((r) => ({ ...r, ...patch })); setMsg(""); };
  const setRule = (i, patch) => set({ rules: rates.rules.map((r, j) => (j === i ? { ...r, ...patch } : r)) });

  async function save(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const res = await saveCallRates(rates);
      setRates(res.data);
      setMsg("রেট সংরক্ষিত হয়েছে — এখন থেকে শেষ হওয়া প্রতিটি কলে এই রেট বসবে।");
    } catch (err) { setError(errText(err, "সংরক্ষণ করা যায়নি")); } finally { setBusy(false); }
  }

  async function recalc() {
    if (!window.confirm(`${bn(month)} মাসের সব কলের দাম এখনকার রেটে আবার হিসাব হবে। আগের হিসাব বদলে যাবে। চালিয়ে যাবেন?`)) return;
    setBusy(true);
    setError("");
    try {
      const res = await recalculateCallRates(month);
      setMsg(`${bn(res.data.month)} মাসের ${bn(res.data.updated)}টি কল আবার হিসাব হয়েছে।`);
    } catch (err) { setError(errText(err, "হিসাব করা যায়নি")); } finally { setBusy(false); }
  }

  if (!rates) return <Card title="কলের রেট" icon="ti-currency-taka">{error ? <ErrorNote text={error} /> : <Loading />}</Card>;
  const example = rates.default_rate ? money((Math.ceil(90 / (rates.pulse_seconds || 60)) * (rates.pulse_seconds || 60)) / 60 * rates.default_rate, rates.currency) : null;
  return (
    <Card title="কলের রেট ও মাসিক বিল" icon="ti-currency-taka">
      <form onSubmit={save} className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="সাধারণ রেট (প্রতি মিনিট)" hint="কোনো নিয়ম না মিললে এই রেট">
            <input type="number" min="0" step="0.0001" value={rates.default_rate} onChange={(e) => set({ default_rate: e.target.value })} className={inputCls} />
          </Field>
          <Field label="পালস (সেকেন্ড)" hint="৬০ = মিনিট হিসেবে, ১ = সেকেন্ড হিসেবে">
            <select value={rates.pulse_seconds} onChange={(e) => set({ pulse_seconds: Number(e.target.value) })} className={inputCls}>
              {[1, 6, 10, 15, 30, 60].map((p) => <option key={p} value={p}>{bn(p)} সেকেন্ড</option>)}
            </select>
          </Field>
          <Field label="ন্যূনতম বিল (সেকেন্ড)" hint="রিসিভ হওয়া কলে অন্তত এতটুকু ধরা হবে">
            <input type="number" min="0" max="3600" value={rates.min_seconds} onChange={(e) => set({ min_seconds: e.target.value })} className={inputCls} />
          </Field>
          <Field label="মুদ্রা চিহ্ন">
            <input value={rates.currency} maxLength={6} onChange={(e) => set({ currency: e.target.value })} className={inputCls} />
          </Field>
          <Field label="ভ্যাট (%)">
            <input type="number" min="0" max="100" step="0.01" value={rates.vat_percent} onChange={(e) => set({ vat_percent: e.target.value })} className={inputCls} />
          </Field>
          <Field label="মাসিক স্থায়ী চার্জ" hint="লাইন ভাড়া / ট্রাঙ্ক ফি">
            <input type="number" min="0" step="0.01" value={rates.monthly_fixed} onChange={(e) => set({ monthly_fixed: e.target.value })} className={inputCls} />
          </Field>
          <Field label="মাসিক বাজেট" hint="০ = বাজেট নেই">
            <input type="number" min="0" step="0.01" value={rates.monthly_budget} onChange={(e) => set({ monthly_budget: e.target.value })} className={inputCls} />
          </Field>
        </div>

        <div>
          <div className="mb-2 flex items-center justify-between gap-2">
            <h3 className="text-[12.5px] font-black text-[#344054]">নম্বর অনুযায়ী আলাদা রেট</h3>
            <button type="button" onClick={() => set({ rules: [...rates.rules, emptyRule()] })} className={btnGhost}>+ নিয়ম</button>
          </div>
          <p className="mb-2 text-[11.5px] text-[#667085]">নম্বরের শুরু (prefix) মিললে সেই রেট — একাধিক মিললে সবচেয়ে লম্বা prefix জেতে। যেমন: মোবাইল <span className="font-mono">01</span>, গ্রামীণফোন <span className="font-mono">017,013</span>, ঢাকা ল্যান্ডলাইন <span className="font-mono">02</span>।</p>
          {rates.rules.length === 0 ? (
            <p className="rounded-xl bg-[#F9FAFB] px-3 py-3 text-center text-[12px] text-[#98A2B3]">কোনো নিয়ম নেই — সব কলে সাধারণ রেট।</p>
          ) : (
            <div className="space-y-2">
              {rates.rules.map((rule, i) => (
                <div key={i} className="grid items-end gap-2 rounded-xl border border-[#E4E7EC] p-2 sm:grid-cols-[1fr_1.3fr_0.8fr_0.8fr_auto]">
                  <Field label="নাম"><input value={rule.name} onChange={(e) => setRule(i, { name: e.target.value })} placeholder="যেমন মোবাইল" className={inputCls} /></Field>
                  <Field label="নম্বরের শুরু (কমা দিয়ে)"><input value={rule.prefixes} onChange={(e) => setRule(i, { prefixes: e.target.value })} placeholder="017,013" className={`${inputCls} font-mono`} /></Field>
                  <Field label="রেট / মিনিট"><input type="number" min="0" step="0.0001" value={rule.rate} onChange={(e) => setRule(i, { rate: e.target.value })} className={inputCls} /></Field>
                  <Field label="পালস">
                    <select value={rule.pulse_seconds} onChange={(e) => setRule(i, { pulse_seconds: Number(e.target.value) })} className={inputCls}>
                      {[1, 6, 10, 15, 30, 60].map((p) => <option key={p} value={p}>{bn(p)} সে</option>)}
                    </select>
                  </Field>
                  <button type="button" aria-label={`নিয়ম ${i + 1} মুছুন`} onClick={() => set({ rules: rates.rules.filter((_, j) => j !== i) })}
                    className="flex h-[44px] w-full items-center justify-center gap-1.5 rounded-xl border border-[#FECDCA] text-[13px] font-bold text-[#B42318] hover:bg-[#FEF3F2] sm:h-9 sm:w-9 sm:border-0">
                    <i className="ti ti-trash" aria-hidden="true" /><span className="sm:hidden">নিয়মটি মুছুন</span>
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
        {example && <p className="text-[11.5px] text-[#667085]">উদাহরণ: সাধারণ রেটে ১ মিনিট ৩০ সেকেন্ডের কল = {example}</p>}
        <ErrorNote text={error} />
        {msg && <div role="status" className="rounded-xl bg-[#ECFDF3] px-3 py-2 text-[12.5px] text-[#027A48]">{msg}</div>}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#F2F4F7] pt-3">
          <div className="flex flex-wrap items-center gap-2">
            <input type="month" value={month} max={thisMonth()} onChange={(e) => e.target.value && setMonth(e.target.value)} className={`${inputCls} w-auto`} aria-label="যে মাস আবার হিসাব হবে" />
            <button type="button" onClick={recalc} disabled={busy} className={btnGhost}><i className="ti ti-refresh" aria-hidden="true" />এই মাস আবার হিসাব করুন</button>
          </div>
          <button type="submit" disabled={busy} className={btnPrimary}>{busy ? "সংরক্ষণ হচ্ছে…" : "রেট সংরক্ষণ"}</button>
        </div>
      </form>
    </Card>
  );
}

/** A group admin reads the rates; changing them needs calls.billing. */
function RatesView() {
  const [rates, setRates] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => { getCallRates().then((r) => setRates(r.data)).catch((e) => setError(errText(e))); }, []);
  return (
    <Card title="কলের রেট" icon="ti-currency-taka">
      <ErrorNote text={error} />
      {!rates ? (!error && <Loading />) : (
        <div className="space-y-2 text-[13px] text-[#344054]">
          <p>সাধারণ রেট: <b>{money(rates.default_rate, rates.currency)}</b> / মিনিট · পালস {bn(rates.pulse_seconds)} সেকেন্ড · ভ্যাট {bn(rates.vat_percent)}%</p>
          {rates.rules.map((r, i) => (
            <p key={i}>{r.name} <span className="font-mono text-[12px] text-[#667085]">({r.prefixes})</span>: <b>{money(r.rate, rates.currency)}</b> / মিনিট</p>
          ))}
          <p className="text-[12px] text-[#667085]">শুধু দেখা যায় — রেট বদলাতে সুপার এডমিনকে বলুন।</p>
        </div>
      )}
    </Card>
  );
}

function LimitsCard({ canEdit }) {
  const [rows, setRows] = useState(null);
  const [edit, setEdit] = useState({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const load = () => getCallLimits().then((r) => setRows(r.data.items)).catch((e) => setError(errText(e)));
  useEffect(() => { load(); }, []);

  async function save(row) {
    setBusy(row.user_id);
    setError("");
    try {
      const res = await saveCallLimit(row.user_id, Number(edit[row.user_id] ?? row.limit_minutes) || 0);
      setRows(res.data.items);
      setEdit((e) => { const n = { ...e }; delete n[row.user_id]; return n; });
    } catch (err) { setError(errText(err, "সংরক্ষণ করা যায়নি")); } finally { setBusy(""); }
  }

  return (
    <Card title="কর্মীর মাসিক কলের সীমা" icon="ti-hourglass">
      <p className="mb-3 text-[12px] text-[#667085]">সীমা (মিনিট) শেষ হলে সেই মাসে নতুন কল যাবে না; ০ = সীমা নেই। পরের মাসে নিজে থেকে আবার শুরু হয়।</p>
      <ErrorNote text={error} />
      {!rows ? <Loading /> : rows.length === 0 ? (
        <p className="text-[12px] text-[#98A2B3]">কারও SIP নম্বর নেই।</p>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-[#E4E7EC]">
          <table className="w-full min-w-[520px] text-left text-[12.5px]">
            <thead className="bg-[#F9FAFB] text-[11px] font-bold text-[#667085]">
              <tr><th scope="col" className="px-3 py-2">কর্মী</th><th scope="col" className="px-3 py-2">SIP</th><th scope="col" className="px-3 py-2">এই মাসে</th><th scope="col" className="px-3 py-2">সীমা (মিনিট)</th><th scope="col" className="px-3 py-2" /></tr>
            </thead>
            <tbody>
              {rows.map((r) => {
                const value = edit[r.user_id] ?? r.limit_minutes;
                const changed = edit[r.user_id] !== undefined && Number(edit[r.user_id]) !== r.limit_minutes;
                const over = r.limit_minutes > 0 && r.month_minutes >= r.limit_minutes;
                return (
                  <tr key={r.user_id} className="border-t border-[#F2F4F7]">
                    <td className="px-3 py-2 font-semibold text-[#101828]">{r.name}</td>
                    <td className="px-3 py-2 font-mono text-[#2554C7]">{r.sip_number || "—"}</td>
                    <td className={`px-3 py-2 tabular-nums ${over ? "font-bold text-[#B42318]" : "text-[#475467]"}`}>{num(r.month_minutes, 1)} মি{over ? " — সীমা শেষ" : ""}</td>
                    <td className="px-3 py-2">
                      <input type="number" min="0" max="100000" value={value} disabled={!canEdit} aria-label={`${r.name}-এর মাসিক সীমা`}
                        onChange={(e) => setEdit((x) => ({ ...x, [r.user_id]: e.target.value }))} className={`${inputCls} w-28`} />
                    </td>
                    <td className="px-3 py-2 text-right">
                      {canEdit && (
                        <button type="button" disabled={!changed || busy === r.user_id} onClick={() => save(r)} className={btnPrimary}>
                          {busy === r.user_id ? "…" : "সংরক্ষণ"}
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

function RecordingCard() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { getCallRecordingSettings().then((r) => setData(r.data)).catch((e) => setError(errText(e))); }, []);

  async function save(patch) {
    const next = { ...data, ...patch };
    setData(next);
    setBusy(true);
    setMsg("");
    try {
      await saveCallRecordingSettings({ enabled: next.enabled, user_ids: next.user_ids, ai_summary: next.ai_summary, live_text: next.live_text });
      setMsg("সংরক্ষিত হয়েছে");
    } catch (err) { setError(errText(err, "সংরক্ষণ করা যায়নি")); } finally { setBusy(false); }
  }
  const toggleUser = (id) => save({ user_ids: data.user_ids.includes(id) ? data.user_ids.filter((x) => x !== id) : [...data.user_ids, id] });

  return (
    <Card title="কল রেকর্ডিং" icon="ti-microphone">
      <ErrorNote text={error} />
      {!data ? (!error && <Loading />) : (
        <div className="space-y-3">
          {!data.can_edit && <p className="text-[12px] text-[#667085]">শুধু দেখা যায় — বদলাতে সুপার এডমিনকে বলুন। তালিকায় শুধু আপনার গ্রুপের কর্মী।</p>}
          <label className="flex min-h-[44px] cursor-pointer items-center gap-3 text-[13px] font-bold text-[#344054]">
            <button type="button" role="switch" aria-checked={data.enabled} disabled={busy || !data.can_edit} onClick={() => save({ enabled: !data.enabled })}
              className={`relative h-6 w-11 flex-shrink-0 rounded-full transition-colors duration-200 disabled:opacity-50 ${data.enabled ? "bg-[#0E9384]" : "bg-[#D0D5DD]"}`}>
              <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all duration-200 ${data.enabled ? "left-[22px]" : "left-0.5"}`} />
            </button>
            কল রেকর্ড করা {data.enabled ? "চালু" : "বন্ধ"}
          </label>
          {data.enabled && (
            <div>
              <p className="mb-2 text-[12px] text-[#667085]">কারও নাম না বাছলে সবার কল রেকর্ড হয়; বাছলে শুধু তাঁদের।{data.can_edit ? (data.user_ids.length ? ` এখন ${bn(data.user_ids.length)} জন বাছা।` : " এখন সবার।")
                : data.selected_only ? ` আপনার গ্রুপের ${bn(data.user_ids.length)} জন বাছা।` : " এখন সবার।"}</p>
              <div className="flex max-h-48 flex-wrap gap-1.5 overflow-y-auto">
                {data.users.map((u) => {
                  const on = data.user_ids.includes(u.id);
                  return (
                    <button key={u.id} type="button" aria-pressed={on} disabled={busy || !data.can_edit} onClick={() => toggleUser(u.id)}
                      className={`min-h-[44px] rounded-full border px-3.5 sm:min-h-[32px] text-[12px] font-semibold transition-colors duration-150 ${on ? "border-[#2554C7] bg-[#EEF4FF] text-[#1D3FA8]" : "border-[#D0D5DD] text-[#475467] hover:bg-[#F9FAFB]"}`}>
                      {on && <i className="ti ti-check mr-1" aria-hidden="true" />}{u.name}
                    </button>
                  );
                })}
              </div>
            </div>
          )}
          <p className="text-[11.5px] text-[#98A2B3]">রেকর্ডিং কর্মীর ব্রাউজারে হয় ও কল শেষে সার্ভারে যায়; শোনা যায় কল রেকর্ড → কল খুলে। অতিথিকে জানিয়ে রেকর্ড করুন।</p>
          <div className="border-t border-[#EAECF0] pt-3">
            <label className="flex min-h-[44px] cursor-pointer items-center gap-3 text-[13px] font-bold text-[#344054]">
              <button type="button" role="switch" aria-checked={!!data.ai_summary} disabled={busy || !data.can_edit} onClick={() => save({ ai_summary: !data.ai_summary })}
                className={`relative h-6 w-11 flex-shrink-0 rounded-full transition-colors duration-200 disabled:opacity-50 ${data.ai_summary ? "bg-[#0E9384]" : "bg-[#D0D5DD]"}`}>
                <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all duration-200 ${data.ai_summary ? "left-[22px]" : "left-0.5"}`} />
              </button>
              রেকর্ডিং থেকে AI সারাংশ {data.ai_summary ? "চালু" : "বন্ধ"}
            </label>
            <p className="mt-1 text-[11.5px] text-[#667085]">কল শেষে AI রেকর্ডিং শুনে ৩ লাইনের সারাংশ, অতিথি কী চান, পরের কাজ ও ফলোআপের সময় প্রস্তাব করে — কর্মী বোতাম চাপলে তবেই নোট / ফলোআপে সেভ হয়। রেকর্ডিং AI কোম্পানির সার্ভারে যায়।</p>
            {data.ai_summary && !data.ai_can_hear && (
              <p className="mt-1 text-[11.5px] font-bold text-[#B54708]">এখনকার AI কী অডিও শুনতে পারে না — Gemini বা OpenAI কী যোগ করুন (Anthropic অডিও শোনে না)।</p>
            )}
          </div>
          <div className="border-t border-[#EAECF0] pt-3">
            <label className="flex min-h-[44px] cursor-pointer items-center gap-3 text-[13px] font-bold text-[#344054]">
              <button type="button" role="switch" aria-checked={!!data.live_text} disabled={busy || !data.can_edit} onClick={() => save({ live_text: !data.live_text })}
                className={`relative h-6 w-11 flex-shrink-0 rounded-full transition-colors duration-200 disabled:opacity-50 ${data.live_text ? "bg-[#0E9384]" : "bg-[#D0D5DD]"}`}>
                <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all duration-200 ${data.live_text ? "left-[22px]" : "left-0.5"}`} />
              </button>
              কল চলার সময় লাইভ লেখা {data.live_text ? "চালু" : "বন্ধ"}
            </label>
            <p className="mt-1 text-[11.5px] text-[#667085]">চালু থাকলে ব্রাউজারের কলের কার্ডে "লাইভ লেখা" বোতাম থাকে। প্রতিটি কলে শুরুতে বন্ধ; কর্মী বোতাম চাপলে তবেই দুজনের কথা লেখা হয়, কোথাও সেভ হয় না। তখন কথা সরাসরি Google (Gemini)-এর সার্ভারে যায় — অতিথিকে জানিয়ে চালু করুন। ফ্রি Gemini কী হলে Google সেই কথা নিজের সেবা উন্নয়নে ব্যবহার করতে পারে; পেইড কী ব্যবহার করুন। বদলালে পরের কল থেকে কাজ করে।</p>
            {data.live_text && !data.live_text_key && (
              <p className="mt-1 text-[11.5px] font-bold text-[#B54708]">লাইভ লেখার জন্য Gemini কী লাগে — AI মডেল ও API কী-তে যোগ করুন (OpenAI / Anthropic কী দিয়ে হয় না)।</p>
            )}
          </div>
          {msg && <span role="status" className="text-[12px] font-bold text-[#027A48]">{msg}</span>}
        </div>
      )}
    </Card>
  );
}
