// The communicator's own numbers on আমার পারফরম্যান্স (user, 19 Dec 2026: the "কাজের সময়" chart is gone; in its
// place the same three things the Overview shows, but only the person's own rows): যোগাযোগে পরামর্শ, লিড সোর্স,
// ইউজার-ভিত্তিক করণীয়. They follow the page's own date filter (default today). GET /api/performance/my-overview.
import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { getMyOverview } from "../../api/guest.js";
import { useRealtimeRefresh } from "../../realtime/RealtimeContext.jsx";
import { localDate } from "../../utils/localTime.js";
import { formatDate } from "../../utils/format.js";

const fmt = (n) => Number(n || 0).toLocaleString("en-US");
const pct = (n, of) => `${fmt(n)}${of ? ` (${Math.round((n / of) * 100)}%)` : ""}`;

export default function MyOverviewCards({ range: picked, onLoggedOut }) {
  const navigate = useNavigate();
  const today = localDate();
  const range = { from: picked?.from || today, to: picked?.to || picked?.from || today };
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const load = useCallback(() => {
    getMyOverview(range)
      .then((res) => { setData(res.data); setError(""); })
      .catch((err) => {
        if (err.response?.status === 401) onLoggedOut?.();
        else setError("তথ্য লোড করা যায়নি।");
      });
  }, [range.from, range.to, onLoggedOut]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(load, [load]);
  useRealtimeRefresh(["tasks", "registrations"], load);

  const isToday = range.from === today && (range.to || range.from) === today;
  const when = isToday ? "আজ" : range.from === (range.to || range.from) ? formatDate(range.from)
    : `${formatDate(range.from)} – ${formatDate(range.to)}`;
  const s = data?.suggestions?.total || {};
  const t = data?.tasks || {};

  return (
    <div className="mb-5" data-my-overview>
      {error && <div className="mb-3 rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">{error}</div>}

      {/* যোগাযোগে পরামর্শ — what I suggested, to how many, how many did it */}
      <Card className="mb-3" title={`${when} যোগাযোগে পরামর্শ`}
        hint={data ? `${fmt(s.suggested)} জন অতিথিকে পরামর্শ · ${fmt(s.joined)} জন তা করেছেন` : "লোড হচ্ছে…"}>
        {!data ? <Loading /> : !s.suggested ? <Empty text="এই সময়ে আপনার সম্পন্ন কোনো ফলোআপে পরামর্শ দেওয়া হয়নি।" /> : (
          <>
            <div className="mb-3 grid gap-2 [grid-template-columns:repeat(auto-fit,minmax(min(100%,8.5rem),1fr))]">
              <Stat label="পরামর্শ পেয়েছেন" value={fmt(s.suggested)} />
              <Stat label="পরামর্শ অনুযায়ী করেছেন" value={pct(s.joined, s.suggested)} tone="text-[#027A48]" />
              <Stat label="উপস্থিত ছিলেন" value={fmt(s.attended)} />
              <Stat label="এখনো করেননি" value={fmt(Math.max(0, (s.suggested || 0) - (s.joined || 0) - (s.dropped || 0)))} tone="text-[#B45309]" />
            </div>
            <Table head={["পরামর্শ", "কতজনকে", "করেছেন"]}
              rows={data.suggestions.by_suggestion.map((r) => [r.suggestion, fmt(r.suggested), pct(r.joined, r.suggested)])} />
          </>
        )}
      </Card>

      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        {/* লিড সোর্স — where my leads came from */}
        <Card title="লিড সোর্স" hint={data ? `${when} নতুন ${fmt(data.leads_total)} · আমার মোট লিড ${fmt(data.leads_total_all)}` : "লোড হচ্ছে…"}>
          {!data ? <Loading /> : data.lead_sources.length === 0 ? <Empty text="আপনার কোনো লিড এখনো নেই।" /> : (
            <Table head={["লিডের উৎস", `${when} নতুন`, "মোট লিড"]}
              rows={data.lead_sources.map((r) => [r.name, fmt(r.count), fmt(r.total)])} />
          )}
        </Card>
        {/* ইউজার-ভিত্তিক করণীয় — my own row */}
        <Card title="ইউজার-ভিত্তিক করণীয়" hint="শুধু আপনার নিজের করণীয়">
          {!data ? <Loading /> : (
            <Table head={["ইউজার", `${when} সম্পন্ন`, "এখন বাকি"]}
              rows={[[t.name || "আমি", fmt(t.completed), fmt(t.pending)]]}
              onRow={() => navigate("/admin/tasks")} />
          )}
        </Card>
      </div>
    </div>
  );
}

function Card({ title, hint, className = "", children }) {
  return (
    <section className={`min-w-0 rounded-xl border border-[#E4E7EC] bg-white p-3 sm:p-4 ${className}`}>
      <div className="mb-3 min-w-0">
        <h2 className="text-sm font-black text-[#101828]">{title}</h2>
        {hint && <div className="text-[11px] text-[#667085]">{hint}</div>}
      </div>
      {children}
    </section>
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

/** headers and numbers on one line, the first column wraps — fits a phone without sideways scroll */
function Table({ head, rows, onRow }) {
  return (
    <div className="max-h-[340px] overflow-auto">
      <table className="w-full border-collapse text-left text-xs">
        <thead className="sticky top-0 z-10 bg-white">
          <tr className="border-b border-[#E4E7EC] text-[#667085]">
            <th className="w-7 whitespace-nowrap py-2 pr-2 font-semibold">ক্রম</th>
            {head.map((h, j) => <th key={h} className={`whitespace-nowrap py-2 pr-3 font-semibold ${j ? "text-right" : ""}`}>{h}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.slice(0, 30).map((row, i) => (
            <tr key={i} onClick={onRow} className={`border-b border-[#F1F2F4] align-top last:border-none hover:bg-slate-50 ${onRow ? "cursor-pointer" : ""}`}>
              <td className="whitespace-nowrap py-2 pr-2 font-mono text-[11px] font-bold text-[#98A2B3]">{i + 1}</td>
              {row.map((cell, j) => (
                <td key={j} className={`py-2 pr-3 ${j ? "whitespace-nowrap text-right tabular-nums text-[#344054]" : "min-w-[6rem] break-words font-semibold text-[#101828]"}`}>{cell}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Loading() { return <div className="py-6 text-center text-xs text-[#98A2B3]">লোড হচ্ছে…</div>; }
function Empty({ text }) { return <div className="py-6 text-center text-xs text-[#98A2B3]">{text}</div>; }
