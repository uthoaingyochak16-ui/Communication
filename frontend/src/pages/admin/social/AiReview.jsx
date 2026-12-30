import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getAiReviewQueue, getAiScorecard, saveAiReview } from "../../../api/social.js";
import { Badge, Btn, Empty, ErrorLine, errorText } from "../ui.jsx";
import KbTabs from "./KbTabs.jsx";
import { LearnModal } from "./AiLearnPages.jsx";
import { timeLabel } from "./socialData.js";

// উত্তর যাচাই ও স্কোরকার্ড (backend ai_review.py): a person reads real AI replies, marks pass / fail with the
// FIRST thing that went wrong, and the scorecard counts the failures so the most common one is fixed first.

const OUTCOME_TONE = { confirmed: "teal", assumed: "gray", open: "amber", staff: "red" };
const MODE_LABEL = {
  fallback: "উত্তর জানে না", handoff: "স্টাফের হাতে", error: "ত্রুটি", links: "শুধু লিংক দিয়েছে",
  rag: "প্রশ্নোত্তর থেকে", general: "AI নিজে", directory: "তালিকা থেকে", schedule: "প্রোগ্রাম থেকে",
  lesson: "শেখানো উত্তর", smalltalk: "রেডি উত্তর", workflow: "ওয়ার্কফ্লো", care: "যত্নের উত্তর",
};
const WHO = { guest: "অতিথি", ai: "AI", staff: "স্টাফ" };

function Select({ value, onChange, options, label }) {
  return (
    <label className="flex items-center gap-1.5 text-xs font-semibold text-[#475467]">
      {label}
      <select value={value} onChange={(e) => onChange(e.target.value)}
        className="h-8 rounded-lg border border-[#D0D5DD] bg-white px-2 text-xs text-[#101828]">
        {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
    </label>
  );
}

function ReviewCard({ item, categories, outcomes, onSaved, onTeach }) {
  const [verdict, setVerdict] = useState(item.verdict);
  const [category, setCategory] = useState(item.category);
  const [note, setNote] = useState(item.note);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const save = async (nextVerdict, nextCategory = category) => {
    setBusy(true);
    setError("");
    try {
      await saveAiReview(item.id, { verdict: nextVerdict, category: nextVerdict === "bad" ? nextCategory : "", note });
      setVerdict(nextVerdict === "none" ? "" : nextVerdict);
      setOpen(false);
      onSaved?.(item.id, nextVerdict);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <li className={`space-y-2 rounded-xl border bg-white p-4 text-xs ${verdict === "good" ? "border-[#A6F4C5]" : verdict === "bad" ? "border-[#FDA29B]" : "border-[#E4E7EC]"}`}>
      <div className="flex flex-wrap items-center gap-1.5">
        {item.flagged && <Badge tone="amber">সন্দেহজনক</Badge>}
        <Badge tone="blue">{MODE_LABEL[item.mode] || item.mode || "—"}</Badge>
        {item.outcome && <Badge tone={OUTCOME_TONE[item.outcome]}>পরে: {outcomes[item.outcome] || item.outcome}</Badge>}
        {verdict === "good" && <Badge tone="teal">✓ ঠিক</Badge>}
        {verdict === "bad" && <Badge tone="red">✗ ভুল: {categories[category] || category}</Badge>}
        <span className="ml-auto text-[#98A2B3]">{timeLabel(item.created_at)}{item.latency_ms ? ` · ${(item.latency_ms / 1000).toFixed(1)} সে.` : ""}</span>
        <Link to={`/admin/social?tab=inbox&c=${item.contact_id}`} className="font-semibold text-[#2554C7] hover:underline">কথোপকথন</Link>
      </div>

      {item.context?.length > 0 && (
        <div className="space-y-0.5 rounded-lg bg-[#F9FAFB] px-3 py-2 text-[#667085]">
          <div className="text-[10px] font-bold uppercase tracking-wide text-[#98A2B3]">আগের কথা</div>
          {item.context.map((m, i) => (
            <p key={i} className="line-clamp-2"><b className="text-[#475467]">{WHO[m.who] || m.who}:</b> {m.text}</p>
          ))}
        </div>
      )}
      <p className="whitespace-pre-wrap text-[13px] text-[#344054]"><b>অতিথি:</b> {item.guest_text || "—"}</p>
      <p className="whitespace-pre-wrap rounded-lg bg-[#EEF4FF] px-3 py-2 text-[13px] text-[#101828]"><b>AI:</b> {item.reply || "(উত্তর দেয়নি)"}</p>
      {item.sources?.length > 0 && (
        <p className="text-[#667085]"><b>যেখান থেকে:</b> {item.sources.map((s) => `${s.type}: ${s.title}`).join(" · ")}</p>
      )}
      {item.error && <p className="text-[#B42318]">ত্রুটি: {item.error}</p>}

      <div className="flex flex-wrap items-center justify-end gap-1.5">
        <Btn variant={verdict === "good" ? "teal" : "outline"} className="h-8" disabled={busy}
          onClick={() => save(verdict === "good" ? "none" : "good")}>
          <i className="ti ti-check" aria-hidden="true" /> ঠিক আছে
        </Btn>
        <Btn variant={verdict === "bad" || open ? "danger" : "outline"} className="h-8" disabled={busy} onClick={() => setOpen((v) => !v)}>
          <i className="ti ti-x" aria-hidden="true" /> ভুল আছে
        </Btn>
        {verdict === "bad" && (
          <>
            <Btn variant="ghost" className="h-8" onClick={() => onTeach(item)}><i className="ti ti-bulb" aria-hidden="true" /> সঠিক উত্তর শেখান</Btn>
            <Btn variant="ghost" className="h-8" disabled={busy} onClick={() => save("none")}>মুছুন</Btn>
          </>
        )}
      </div>

      {open && (
        <div className="space-y-2 rounded-lg border border-[#FDA29B] bg-[#FFFBFA] p-3">
          <p className="font-semibold text-[#344054]">প্রথম যে ভুলটা হয়েছে, সেটা বাছুন (একটাই):</p>
          <div className="flex flex-wrap gap-1.5">
            {Object.entries(categories).map(([key, label]) => (
              <button key={key} type="button" onClick={() => setCategory(key)}
                className={`rounded-full border px-2.5 py-1 text-[11px] font-semibold ${category === key ? "border-[#D92D20] bg-[#FEE4E2] text-[#B42318]" : "border-[#D0D5DD] bg-white text-[#344054] hover:bg-[#F9FAFB]"}`}>
                {label}
              </button>
            ))}
          </div>
          <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={2} maxLength={2000}
            placeholder="নোট (ঐচ্ছিক): কী হওয়া উচিত ছিল? যেমন: সঠিক ফি ৩,৫০০ টাকা, প্রশ্নোত্তরে আছে"
            className="w-full rounded-lg border border-[#D0D5DD] px-2 py-1.5 text-xs" />
          <div className="flex justify-end gap-1.5">
            <Btn variant="ghost" className="h-8" onClick={() => setOpen(false)}>বাতিল</Btn>
            <Btn variant="danger" className="h-8" disabled={busy || !category} onClick={() => save("bad")}>ভুল হিসেবে রাখুন</Btn>
          </div>
        </div>
      )}
      <ErrorLine>{error}</ErrorLine>
    </li>
  );
}

function ReviewQueue() {
  const [pick, setPick] = useState("flagged");
  const [status, setStatus] = useState("todo");
  const [days, setDays] = useState("14");
  const [tests, setTests] = useState(false);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [teach, setTeach] = useState(null);

  const load = useCallback(async () => {
    setError("");
    try {
      const res = await getAiReviewQueue({ pick, status, days, tests, limit: 20 });
      setData(res.data);
    } catch (err) {
      setError(errorText(err));
    }
  }, [pick, status, days, tests]);

  useEffect(() => { load(); }, [load]);

  const done = data?.items.filter((i) => i.verdict).length || 0;

  return (
    <div className="space-y-3">
      <div className="rounded-xl border border-[#B2CCFF] bg-[#F5F8FF] px-4 py-3 text-xs leading-5 text-[#344054]">
        <b>কীভাবে:</b> প্রতি সপ্তাহে অন্তত ৩০টি আসল উত্তর পড়ুন। ঠিক হলে "ঠিক আছে", না হলে "ভুল আছে" চেপে <b>প্রথম যে ভুলটা হয়েছে</b> সেটা বাছুন।
        স্কোরকার্ডে কোন ভুল সবচেয়ে বেশি হয় তা দেখা যাবে, সেটাই আগে ঠিক করা হবে। এখানে চাপলে অতিথিকে কিছু পাঠানো হয় না।
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <Select label="কোনগুলো" value={pick} onChange={setPick}
          options={[["flagged", "সন্দেহজনক আগে"], ["random", "এলোমেলো নমুনা"], ["newest", "সর্বশেষ"]]} />
        <Select label="অবস্থা" value={status} onChange={setStatus}
          options={[["todo", "যাচাই বাকি"], ["done", "যাচাই করা"], ["all", "সব"]]} />
        <Select label="সময়" value={days} onChange={setDays}
          options={[["7", "৭ দিন"], ["14", "১৪ দিন"], ["30", "৩০ দিন"], ["90", "৯০ দিন"]]} />
        <label className="flex items-center gap-1.5 text-xs font-semibold text-[#475467]">
          <input type="checkbox" checked={tests} onChange={(e) => setTests(e.target.checked)} /> টেস্ট চ্যাটও
        </label>
        <span className="ml-auto text-xs text-[#667085]">{data ? `এই তালিকায় ${data.left}টি · এই পাতায় যাচাই ${done}/${data.items.length}` : ""}</span>
        <Btn variant="outline" className="h-8" onClick={load}><i className="ti ti-refresh" aria-hidden="true" /> আরও আনুন</Btn>
      </div>
      <ErrorLine>{error}</ErrorLine>
      {data === null && !error && <div className="p-4 text-sm text-[#667085]">লোড হচ্ছে…</div>}
      {data && data.items.length === 0 && <Empty>এই সময়ে যাচাই করার মতো কোনো উত্তর নেই।</Empty>}
      {data?.items.length > 0 && (
        <ul className="space-y-3">
          {data.items.map((item) => (
            <ReviewCard key={item.id} item={item} categories={data.categories} outcomes={data.outcomes} onTeach={setTeach} />
          ))}
        </ul>
      )}
      {teach && (
        <LearnModal kind="lesson" entry={{ situation: teach.guest_text, wrong_reply: teach.reply, source_log_id: teach.id }}
          onClose={() => setTeach(null)} onSaved={() => setTeach(null)} />
      )}
    </div>
  );
}

const pct = (v) => (v === null || v === undefined ? "—" : `${v}%`);

function Tile({ label, value, hint, tone = "text-[#101828]" }) {
  return (
    <div className="rounded-xl border border-[#E4E7EC] bg-white p-3">
      <div className="text-[11px] font-semibold text-[#667085]">{label}</div>
      <div className={`mt-1 text-xl font-bold tabular-nums ${tone}`}>{value}</div>
      {hint && <div className="mt-0.5 text-[11px] text-[#98A2B3]">{hint}</div>}
    </div>
  );
}

function Bar({ label, count, value, color }) {
  return (
    <div className="space-y-0.5">
      <div className="flex justify-between text-xs"><span className="text-[#344054]">{label}</span><span className="tabular-nums text-[#667085]">{count} · {pct(value)}</span></div>
      <div className="h-2 rounded-full bg-[#F2F4F7]"><div className="h-2 rounded-full" style={{ width: `${Math.min(100, value || 0)}%`, background: color }} /></div>
    </div>
  );
}

function Scorecard() {
  const [days, setDays] = useState("30");
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    setData(null);
    getAiScorecard({ days }).then((res) => setData(res.data)).catch((err) => setError(errorText(err)));
  }, [days]);

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-3">
        <Select label="সময়" value={days} onChange={setDays}
          options={[["7", "৭ দিন"], ["30", "৩০ দিন"], ["90", "৯০ দিন"]]} />
        <span className="text-xs text-[#98A2B3]">টেস্ট চ্যাট বাদ · শুধু যে কথোপকথন আপনি দেখতে পারেন</span>
      </div>
      <ErrorLine>{error}</ErrorLine>
      {!data && !error && <div className="p-4 text-sm text-[#667085]">লোড হচ্ছে…</div>}
      {data && (
        <>
          {!data.enough && (
            <div className="rounded-lg bg-[#FFF6E5] px-3 py-2 text-xs text-[#B54708]">
              এখনো {data.reviewed}টি উত্তর যাচাই হয়েছে। অন্তত ৩০টি না হলে "ঠিক উত্তরের হার" ভরসা করার মতো নয় — "যাচাই করুন" ট্যাবে আরও দেখুন।
            </div>
          )}
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Tile label="AI-এর উত্তর" value={data.replies.toLocaleString("en-US")} hint={data.capped ? "সর্বশেষ ৫,০০০টি গোনা হয়েছে" : `${data.days} দিনে`} />
            <Tile label="ঠিক উত্তরের হার (যাচাই করা থেকে)" value={pct(data.pass_pct)} hint={`${data.pass}/${data.reviewed}টি ঠিক`}
              tone={data.pass_pct >= 90 ? "text-[#0B6E63]" : data.pass_pct >= 70 ? "text-[#B54708]" : "text-[#B42318]"} />
            <Tile label="স্টাফের হাতে / উত্তর জানে না" value={pct(data.handoff_pct)} hint={`${data.handoff}টি`} />
            <Tile label="উত্তরের সময় (মাঝামাঝি)" value={data.latency_median_ms ? `${(data.latency_median_ms / 1000).toFixed(1)} সে.` : "—"} />
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            <section className="space-y-2 rounded-xl border border-[#E4E7EC] bg-white p-4">
              <h3 className="text-sm font-bold text-[#101828]">সবচেয়ে বেশি যে ভুল হয়</h3>
              <p className="text-[11px] text-[#98A2B3]">যাচাই করা উত্তর থেকে — ওপরেরটা আগে ঠিক করতে হবে</p>
              {data.failures.length === 0
                ? <p className="text-xs text-[#667085]">এখনো কোনো ভুল চিহ্নিত হয়নি।</p>
                : data.failures.map((f) => <Bar key={f.key} label={f.label} count={f.count} value={f.pct} color="#F04438" />)}
            </section>
            <section className="space-y-2 rounded-xl border border-[#E4E7EC] bg-white p-4">
              <h3 className="text-sm font-bold text-[#101828]">উত্তরের পর কী হয়েছে (২৪ ঘণ্টায়)</h3>
              <p className="text-[11px] text-[#98A2B3]">সব উত্তর থেকে, নিজে থেকে গোনা</p>
              {Object.entries(data.outcomes).map(([key, o]) => (
                <Bar key={key} label={o.label} count={o.count} value={o.pct}
                  color={{ confirmed: "#12B76A", assumed: "#98A2B3", open: "#F79009", staff: "#F04438" }[key]} />
              ))}
              {data.handoff_why.length > 0 && (
                <p className="pt-1 text-[11px] text-[#667085]">
                  স্টাফের হাতে যাওয়ার কারণ: {data.handoff_why.map((w) => `${MODE_LABEL[w.mode] || w.mode} ${w.count}`).join(" · ")}
                </p>
              )}
            </section>
          </div>

          <section className="overflow-x-auto rounded-xl border border-[#E4E7EC] bg-white">
            <table className="w-full text-xs">
              <thead className="bg-[#F9FAFB] text-[#475467]">
                <tr>{["সপ্তাহ শুরু", "উত্তর", "স্টাফের হাতে", "পরে স্টাফ লিখেছে", "যাচাই", "ঠিক উত্তরের হার"].map((h) => <th key={h} className="px-3 py-2 text-left font-semibold">{h}</th>)}</tr>
              </thead>
              <tbody className="divide-y divide-[#F2F4F7] tabular-nums">
                {data.weeks.length === 0 && <tr><td colSpan={6} className="px-3 py-4 text-center text-[#667085]">কোনো উত্তর নেই</td></tr>}
                {data.weeks.slice().reverse().map((w) => (
                  <tr key={w.week}>
                    <td className="px-3 py-2">{w.week}</td><td className="px-3 py-2">{w.replies}</td><td className="px-3 py-2">{w.handoff}</td>
                    <td className="px-3 py-2">{w.staff}</td><td className="px-3 py-2">{w.reviewed}</td><td className="px-3 py-2 font-semibold">{pct(w.pass_pct)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </>
      )}
    </div>
  );
}

/** AI এজেন্ট → অতিথিকে উত্তর → উত্তর যাচাই ও স্কোরকার্ড */
export default function AiReview() {
  return (
    <KbTabs tabs={[
      { key: "review", label: "যাচাই করুন", render: () => <ReviewQueue /> },
      { key: "score", label: "স্কোরকার্ড", render: () => <Scorecard /> },
    ]} />
  );
}
