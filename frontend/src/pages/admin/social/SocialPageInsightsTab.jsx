import { useCallback, useEffect, useState } from "react";
import { getPageInsights, refreshPageInsights } from "../../../api/social.js";
import DateInput from "../../../components/DateInput.jsx";
import { dhakaDateKey, formatDate, formatDateTime } from "../../../utils/format.js";
import { Btn, Card, ErrorLine, errorText } from "../ui.jsx";
import { channelMeta } from "./socialData.js";

// Social Inbox → পেজ ইনসাইট: Page-level numbers of each Facebook Page / Instagram account (social_page_insights.py).
// A number Meta did not give is shown as "—", never guessed.
const METRICS = [
  { key: "reach", label: "রিচ", hint: "কতজন আলাদা মানুষ দেখেছেন (দিনের যোগফল)" },
  { key: "views", label: "ভিউ", hint: "মোট কতবার দেখা হয়েছে" },
  { key: "engagement", label: "এনগেজমেন্ট", hint: "রিঅ্যাকশন, কমেন্ট, শেয়ার, ক্লিক" },
  { key: "new_follows", label: "নতুন ফলোয়ার", hint: "এই সময়ে যাঁরা ফলো করেছেন" },
  { key: "unfollows", label: "আনফলো", hint: "এই সময়ে যাঁরা আনফলো করেছেন" },
];
const DAYS = [7, 28, 90];
const OLDEST_DAYS = 730; // Meta keeps the numbers about two years
const MAX_SPAN = 366;
const shiftDay = (iso, n) => {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
};
const spanDays = (a, b) => Math.round((new Date(`${b}T00:00:00Z`) - new Date(`${a}T00:00:00Z`)) / 86400000) + 1;
const bn = (n) => (n === null || n === undefined ? "—" : Number(n).toLocaleString("bn-BD"));
const DEMO_LABEL = { age: "বয়স", gender: "লিঙ্গ", city: "শহর" };
const GENDER = { F: "নারী", M: "পুরুষ", U: "অজানা" };

function Change({ now, before }) {
  if (now === null || now === undefined || !before) return null;
  const pct = Math.round(((now - before) / before) * 100);
  if (!Number.isFinite(pct)) return null;
  const up = pct >= 0;
  return (
    <span className={`text-[11px] font-bold ${up ? "text-[#067647]" : "text-[#B42318]"}`} title="আগের একই সময়ের তুলনায়">
      <i className={`ti ${up ? "ti-arrow-up-right" : "ti-arrow-down-right"}`} aria-hidden="true" />{bn(Math.abs(pct))}%
    </span>
  );
}

function Bars({ series, metric }) {
  const points = series.filter((p) => p[metric] !== null && p[metric] !== undefined);
  if (points.length < 2) return <div className="py-6 text-center text-xs text-[#98A2B3]">দিনভিত্তিক হিসাব এখনো যথেষ্ট নেই</div>;
  const max = Math.max(...points.map((p) => p[metric]), 1);
  const w = 100 / points.length;
  return (
    <div>
      <svg viewBox="0 0 100 40" preserveAspectRatio="none" className="h-28 w-full" role="img"
        aria-label={`${METRICS.find((m) => m.key === metric)?.label} — দিনভিত্তিক`}>
        {points.map((p, i) => {
          const h = (p[metric] / max) * 38;
          return (
            <rect key={p.day} x={i * w + w * 0.15} y={40 - h} width={w * 0.7} height={Math.max(h, 0.4)} rx="0.4" className="fill-[#2554C7]">
              <title>{`${p.day}: ${bn(p[metric])}`}</title>
            </rect>
          );
        })}
      </svg>
      <div className="mt-1 flex justify-between text-[10px] text-[#98A2B3]"><span>{points[0].day}</span><span>সর্বোচ্চ {bn(max)}</span><span>{points[points.length - 1].day}</span></div>
    </div>
  );
}

const INBOX = [
  { key: "people", label: "মেসেজ দিয়েছেন", unit: "জন", icon: "ti-message-circle", hint: "যতজন আলাদা মানুষ মেসেজ দিয়েছেন", sub: (t) => `মোট ${bn(t.messages)}টি মেসেজ` },
  { key: "new_people", label: "নতুন মানুষ", unit: "জন", icon: "ti-user-plus", hint: "এই সময়েই প্রথমবার মেসেজ দিয়েছেন", sub: () => "প্রথমবার মেসেজ দিয়েছেন" },
  { key: "posts", label: "পোস্টে কমেন্ট এসেছে", unit: "টি", icon: "ti-article", hint: "যতগুলো আলাদা পোস্টে কমেন্ট এসেছে", sub: (t) => `মোট ${bn(t.comments)}টি কমেন্ট` },
];

/** The chosen days, from our own inbox (all channels) — not Meta's numbers. */
function InboxNumbers({ t }) {
  return (
    <>
      <dl className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-3">
        {INBOX.map((m) => (
          <div key={m.key} title={m.hint} className="rounded-lg border border-[#EAECF0] p-2.5">
            <dt className="text-xs font-semibold text-[#667085]"><i className={`ti ${m.icon} mr-1`} aria-hidden="true" />{m.label}</dt>
            <dd className="text-2xl font-black text-[#101828]">{bn(t.totals[m.key])} <span className="text-sm font-bold">{m.unit}</span></dd>
            <dd className="text-xs text-[#667085]">{m.sub(t.totals)}</dd>
          </div>
        ))}
      </dl>
      {t.accounts.length > 1 && (
        <ul className="mt-2 divide-y divide-[#F2F4F7]">
          {t.accounts.map((a) => {
            const meta = a.channel === "youtube" ? { label: "YouTube", icon: "ti-brand-youtube" } : channelMeta(a.channel);
            return (
              <li key={`${a.channel}-${a.name}`} className="flex flex-wrap items-center justify-between gap-x-3 py-1.5 text-xs">
                <span className="font-bold text-[#344054]"><i className={`ti ${meta.icon} mr-1`} aria-hidden="true" />{a.name || meta.label}</span>
                <span className="text-[#667085]">{bn(a.people)} জন মেসেজ · {bn(a.new_people)} জন নতুন · {bn(a.posts)}টি পোস্টে {bn(a.comments)}টি কমেন্ট</span>
              </li>
            );
          })}
        </ul>
      )}
    </>
  );
}

function AccountCard({ a }) {
  const [metric, setMetric] = useState("reach");
  const demo = Object.entries(a.demographics || {});
  return (
    <Card className="p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-sm font-black text-[#101828]">
          <i className={`ti ${a.platform === "instagram" ? "ti-brand-instagram" : "ti-brand-facebook"}`} aria-hidden="true" />
          {a.platform === "instagram" ? "Instagram" : "Facebook"} · {a.name}
          {!a.active && <span className="text-[11px] font-semibold text-[#98A2B3]">(নিষ্ক্রিয়)</span>}
        </div>
        <span className="text-[11px] text-[#667085]">{a.updated_at ? `আপডেট: ${formatDateTime(a.updated_at)}` : "এখনো আনা হয়নি"}</span>
      </div>
      <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
        <div className="rounded-lg border border-[#EAECF0] p-2.5">
          <div className="text-[11px] font-semibold text-[#667085]">ফলোয়ার</div>
          <div className="text-lg font-black text-[#101828]">{bn(a.followers)}</div>
          {a.followers_change !== null && a.followers_change !== undefined && (
            <div className={`text-[11px] font-bold ${a.followers_change >= 0 ? "text-[#067647]" : "text-[#B42318]"}`} title="এই সময়ের শুরুর তুলনায় (এখানে রাখা দৈনিক হিসাব থেকে)">
              {a.followers_change >= 0 ? "+" : "−"}{bn(Math.abs(a.followers_change))}
            </div>
          )}
        </div>
        {METRICS.map((m) => (
          <button key={m.key} type="button" onClick={() => setMetric(m.key)} title={m.hint} aria-pressed={metric === m.key}
            className={`rounded-lg border p-2.5 text-left transition ${metric === m.key ? "border-[#2554C7] bg-[#EEF4FF]" : "border-[#EAECF0] hover:bg-[#F9FAFB]"}`}>
            <div className="text-[11px] font-semibold text-[#667085]">{m.label}</div>
            <div className="text-lg font-black text-[#101828]">{bn(a.totals?.[m.key])}</div>
            <Change now={a.totals?.[m.key]} before={a.previous?.[m.key]} />
          </button>
        ))}
      </div>
      <div className="mt-3"><Bars series={a.series || []} metric={metric} /></div>
      {demo.length > 0 && (
        <div className="mt-3 grid gap-3 sm:grid-cols-3">
          {demo.map(([kind, rows]) => {
            const total = rows.reduce((s, r) => s + r.value, 0) || 1;
            return (
              <div key={kind}>
                <div className="mb-1 text-xs font-bold text-[#344054]">ফলোয়ার: {DEMO_LABEL[kind] || kind}</div>
                {rows.slice(0, 6).map((r) => (
                  <div key={r.key} className="mb-1">
                    <div className="flex justify-between text-[11px] text-[#475467]"><span className="truncate">{kind === "gender" ? GENDER[r.key] || r.key : r.key}</span><span>{bn(Math.round((r.value / total) * 100))}%</span></div>
                    <div className="h-1.5 rounded-full bg-[#F2F4F7]"><div className="h-1.5 rounded-full bg-[#2554C7]" style={{ width: `${(r.value / total) * 100}%` }} /></div>
                  </div>
                ))}
              </div>
            );
          })}
        </div>
      )}
      {a.platform === "facebook" && (
        <p className="mt-2 text-[11px] text-[#98A2B3]">Facebook ফলোয়ারের বয়স / লিঙ্গ / শহর Meta এখন আর দেয় না; Instagram-এর দেয়।</p>
      )}
    </Card>
  );
}

export default function SocialPageInsightsTab() {
  const today = dhakaDateKey(new Date());
  const [days, setDays] = useState(1); // a preset (1 = today); null = the calendar's own dates
  const [from, setFrom] = useState(today);
  const [to, setTo] = useState(today);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [notes, setNotes] = useState([]);
  const rangeError = days ? "" : !from || !to ? "শুরু ও শেষের তারিখ দিন"
    : from > to ? "শুরুর তারিখ শেষের তারিখের পরে হতে পারে না"
      : spanDays(from, to) > MAX_SPAN ? `একবারে সর্বোচ্চ ${bn(MAX_SPAN)} দিন দেখা যায়` : "";
  // Meta's own numbers of today come late: with "আজ" its part below keeps the last 28 days
  const params = days ? { days: days === 1 ? 28 : days } : { start: from, end: to };
  const key = JSON.stringify(params);
  const load = useCallback(() => {
    if (rangeError) return;
    getPageInsights(JSON.parse(key)).then(({ data: d }) => { setData(d); setError(""); }).catch((err) => setError(errorText(err)));
  }, [key, rangeError]);
  useEffect(() => { load(); }, [load]);
  function pickPreset(d) {
    setDays(d);
    setFrom(shiftDay(today, -(d - 1)));
    setTo(today);
  }
  // the stored days of the period: fewer than the period has -> the numbers are short; "এখনই আপডেট" fetches them
  const periodDays = data?.start && data?.end ? spanDays(data.start, data.end) : 0;
  const missing = data?.accounts?.some((a) => a.active && (a.series || []).filter((p) => p.reach !== null || p.views !== null).length < periodDays - 2);
  const inbox = days === 1 ? data?.today : data?.inbox;
  async function refresh() {
    if (rangeError) return;
    setBusy(true);
    setError("");
    try {
      const { data: d } = await refreshPageInsights(params);
      setNotes(d.errors || []);
      load();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="h-full space-y-3 overflow-y-auto pb-6">
      <Card className="p-3 sm:p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="সময়">
            <button type="button" onClick={() => pickPreset(1)} aria-pressed={days === 1}
              className={`rounded-full px-3 py-1 text-xs font-bold ${days === 1 ? "bg-[#2554C7] text-white" : "bg-[#F2F4F7] text-[#344054] hover:bg-[#EEF4FF]"}`}>
              আজ
            </button>
            {DAYS.map((d) => (
              <button key={d} type="button" onClick={() => pickPreset(d)} aria-pressed={days === d}
                className={`rounded-full px-3 py-1 text-xs font-bold ${days === d ? "bg-[#2554C7] text-white" : "bg-[#F2F4F7] text-[#344054] hover:bg-[#EEF4FF]"}`}>
                শেষ {bn(d)} দিন
              </button>
            ))}
            <span className={`inline-flex flex-wrap items-center gap-1 rounded-full px-2 py-0.5 ${days ? "bg-[#F2F4F7]" : "bg-[#EEF4FF] ring-1 ring-[#2554C7]"}`}>
              <i className="ti ti-calendar text-sm text-[#475467]" aria-hidden="true" />
              <DateInput aria-label="শুরুর তারিখ" value={from} min={shiftDay(today, -OLDEST_DAYS)} max={to || today}
                onChange={(e) => { setFrom(e.target.value); setDays(null); }}
                className="h-7 w-[7.5rem] rounded-md border border-[#D0D5DD] bg-white px-2 text-xs" />
              <span className="text-xs text-[#667085]">থেকে</span>
              <DateInput aria-label="শেষের তারিখ" value={to} min={from || shiftDay(today, -OLDEST_DAYS)} max={today}
                onChange={(e) => { setTo(e.target.value); setDays(null); }}
                className="h-7 w-[7.5rem] rounded-md border border-[#D0D5DD] bg-white px-2 text-xs" />
            </span>
          </div>
          <Btn variant="outline" disabled={busy} onClick={refresh}>
            <i className={`ti ${busy ? "ti-loader-2 animate-spin" : "ti-refresh"}`} aria-hidden="true" />এখনই আপডেট
          </Btn>
        </div>
        {inbox && (
          <>
            <h2 className="mt-3 text-sm font-black text-[#101828]">
              {days === 1 ? "আজ" : `${bn(spanDays(inbox.start, inbox.end))} দিন`}
              <span className="ml-1.5 text-[11px] font-semibold text-[#667085]">
                {days === 1 ? `${formatDate(inbox.end)} · রাত ১২টা থেকে এখন পর্যন্ত` : `${formatDate(inbox.start)} – ${formatDate(inbox.end)}`}
              </span>
            </h2>
            <InboxNumbers t={inbox} />
          </>
        )}
      </Card>
      <p className="text-xs text-[#667085]">
        {data?.start && <b className="text-[#344054]">Meta-র হিসাব: {formatDate(data.start)} – {formatDate(data.end)} ({bn(periodDays)} দিন) · </b>}
        প্রতি ৬ ঘণ্টায় শেষ ২৮ দিনের হিসাব Meta থেকে নিজে আনে; পুরোনো তারিখ বাছলে "এখনই আপডেট" চাপুন (সর্বোচ্চ ২ বছর আগের)।
        শতাংশ = আগের একই দৈর্ঘ্যের সময়ের তুলনায়। ফলোয়ারের ওঠানামা এখানে রাখা দৈনিক হিসাব থেকে — তাই ফিচার চালুর দিন থেকে শুরু।
      </p>
      <ErrorLine>{rangeError || error}</ErrorLine>
      {missing && !busy && !rangeError && (
        <div className="rounded-lg bg-[#EEF4FF] px-3 py-2 text-xs text-[#2554C7]">
          <i className="ti ti-info-circle mr-1" aria-hidden="true" />এই সময়ের সব দিনের হিসাব এখনো আনা হয়নি — "এখনই আপডেট" চাপলে Meta থেকে এই তারিখগুলোর হিসাব আসবে।
        </div>
      )}
      {notes.length > 0 && (
        <div className="rounded-lg bg-[#FFF6E5] px-3 py-2 text-xs text-[#B54708]">
          {notes.map((n) => <div key={n}><i className="ti ti-alert-triangle mr-1" aria-hidden="true" />{n}</div>)}
        </div>
      )}
      {!data && !error && <div className="text-sm text-[#667085]">লোড হচ্ছে…</div>}
      {data && data.accounts.length === 0 && <Card className="p-6 text-center text-sm text-[#667085]">কোনো Facebook Page বা Instagram অ্যাকাউন্ট সংযুক্ত নেই।</Card>}
      {data?.accounts.map((a) => <AccountCard key={a.channel_id} a={a} />)}
    </div>
  );
}
