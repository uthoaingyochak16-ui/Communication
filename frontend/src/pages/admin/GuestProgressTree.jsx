import { useEffect, useState } from "react";
import { getCustomerProgress } from "../../api/guest.js";
import { useRealtimeRefresh } from "../../realtime/RealtimeContext.jsx";
import { bnNum, callTotals, callView, latestFirst, leadView, progressText, progressTotals, stepView } from "./guestProgressTree.js";

// status colours: dot on the line + the pill next to the step's name
const TONE = {
  done: { dot: "bg-emerald-500 ring-emerald-100", pill: "bg-emerald-50 text-emerald-700 ring-emerald-200" },
  open: { dot: "bg-amber-400 ring-amber-100", pill: "bg-amber-50 text-amber-800 ring-amber-200" },
  late: { dot: "bg-rose-500 ring-rose-100", pill: "bg-rose-50 text-rose-700 ring-rose-200" },
  next: { dot: "bg-sky-400 ring-sky-100", pill: "bg-sky-50 text-sky-700 ring-sky-200" },
  drop: { dot: "bg-slate-500 ring-slate-200", pill: "bg-slate-100 text-slate-700 ring-slate-300" },
  prog: { dot: "bg-violet-500 ring-violet-100", pill: "bg-violet-50 text-violet-700 ring-violet-200" },
};
const KIND_ICON = { EVENT: "📝", MANUAL: "✍️", SOCIAL: "💬", PARTNER: "🔗", TASK: "📋" };

function Step({ step, last }) {
  const s = stepView(step);
  const tone = TONE[s.tone] || TONE.open;
  return (
    <li className="relative pb-3 pl-6 last:pb-0" data-testid="progress-step">
      {/* the tree line: down from the lead, a tick to each step (stops at the last one) */}
      <span className={`absolute left-[7px] top-0 w-0.5 bg-slate-200 ${last ? "h-3" : "h-full"}`} aria-hidden="true" />
      <span className={`absolute left-[3px] top-[7px] h-2.5 w-2.5 rounded-full ring-4 ${tone.dot}`} aria-hidden="true" />
      <div className="flex flex-col gap-0.5 sm:flex-row sm:gap-3">
        <div className="flex-shrink-0 text-xs tabular-nums text-slate-500 sm:w-24 sm:pt-0.5">
          <span className="font-bold text-slate-700">{s.day}</span>{s.time && <span className="ml-1 sm:ml-0 sm:block">{s.time}</span>}
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
            <span className={`text-[13px] font-bold ${step.type === "PROGRAM" ? "text-violet-800" : "text-slate-900"}`}>{step.type === "PROGRAM" ? "🎓 " : ""}{s.title}</span>
            <span className={`rounded-full px-2 py-px text-[11px] font-bold ring-1 ring-inset ${tone.pill}`}>{s.statusLabel}</span>
            {s.meta && <span className="text-xs text-slate-500">{s.meta}</span>}
          </div>
          {s.details.length > 0 && (
            <dl className="mt-1 space-y-0.5 rounded-lg bg-slate-50 px-2.5 py-1.5 text-[12.5px] leading-5">
              {s.details.map(([label, value]) => (
                <div key={label} className="flex gap-2">
                  <dt className="w-24 flex-shrink-0 font-semibold text-slate-500">{label}</dt>
                  <dd className="min-w-0 text-slate-800">{value}</dd>
                </div>
              ))}
            </dl>
          )}
        </div>
      </div>
    </li>
  );
}

function Branch({ head, steps, open, onToggle, onOpenLead, late }) {
  return (
    <section className="bg-white" data-testid="progress-lead">
      {/* one card for all leads (user, 19 Dec 2026: "lead wise card na kore sob same card er modha rakho"):
          a lead = a header row inside it; an overdue step marks the header with a red bar on the left */}
      {/* the WHOLE row folds / unfolds the lead (user, 19 Dec 2026: "sudu button e click korle on off hocha, onno
          kothaw click korle hocha na"); only "সব লিডে দেখুন" does something else */}
      <div role="button" tabIndex={0} onClick={onToggle} aria-expanded={open}
        aria-label={open ? `${head.source} — ধাপগুলো লুকান` : `${head.source} — ধাপগুলো দেখান`}
        onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onToggle(); } }}
        className={`flex cursor-pointer select-none items-start gap-2 border-l-4 bg-slate-50/70 px-3 py-2.5 hover:bg-slate-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-indigo-400 ${late ? "border-rose-400" : "border-transparent"}`}>
        <span className="mt-0.5 flex h-6 w-6 flex-shrink-0 items-center justify-center rounded-md text-slate-500" aria-hidden="true">
          <span className={`text-xs transition-transform ${open ? "rotate-90" : ""}`}>▶</span>
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
            {head.number && <span className="rounded-md bg-indigo-600 px-1.5 py-px text-[11px] font-bold text-white">{head.number}</span>}
            <span className="text-[11px] font-bold text-indigo-700">{head.icon} {head.kind}</span>
          </div>
          <p className="text-sm font-extrabold text-slate-900">{head.source}</p>
          {head.meta && <p className="text-xs text-slate-500">{head.meta}</p>}
        </div>
        <div className="flex flex-shrink-0 flex-col items-end gap-1">
          <span className={`text-right text-[11px] font-bold ${late ? "text-rose-700" : "text-slate-500"}`}>{head.counts}</span>
          {onOpenLead && (
            <button type="button" onClick={(e) => { e.stopPropagation(); onOpenLead(); }} onKeyDown={(e) => e.stopPropagation()}
              className="rounded-md border border-indigo-200 bg-white px-2 py-0.5 text-[11px] font-bold text-indigo-700 hover:bg-indigo-50">
              সব লিডে দেখুন →
            </button>
          )}
        </div>
      </div>
      {open && (
        <ul className="px-4 py-3">
          {steps.length === 0
            ? <li className="text-xs italic text-slate-400">এখনো যোগাযোগ হয়নি</li>
            : steps.map((step, i) => <Step key={`${step.task_id ?? "f"}-${i}`} step={step} last={i === steps.length - 1} />)}
        </ul>
      )}
    </section>
  );
}

/** Every call with the guest: when, who, incoming / outgoing, received or not, talk time (newest first). */
function Calls({ calls, open, onToggle }) {
  return (
    <section className="bg-white" data-testid="progress-calls">
      <button type="button" onClick={onToggle} aria-expanded={open}
        className="flex w-full items-start gap-2 border-l-4 border-transparent bg-slate-50/70 px-3 py-2.5 text-left hover:bg-slate-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-indigo-400">
        <span className="mt-0.5 flex h-6 w-6 flex-shrink-0 items-center justify-center text-slate-500" aria-hidden="true">
          <span className={`text-xs transition-transform ${open ? "rotate-90" : ""}`}>▶</span>
        </span>
        <span className="min-w-0 flex-1">
          <span className="block text-sm font-extrabold text-slate-900">📞 কলের বিবরণ</span>
          <span className="block text-xs text-slate-600">{callTotals(calls)}</span>
        </span>
      </button>
      {open && (
        <ul className="max-h-80 divide-y divide-slate-100 overflow-auto px-4 py-1">
          {calls.map((call) => {
            const v = callView(call);
            return (
              <li key={call.id} className="flex flex-col gap-0.5 py-2 sm:flex-row sm:gap-3" data-testid="progress-call">
                <div className="flex-shrink-0 text-xs tabular-nums text-slate-500 sm:w-40">
                  <span className="font-bold text-slate-700">{v.day}</span><span className="ml-1 sm:ml-0 sm:block">{v.time}</span>
                </div>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                    <span className="text-[13px] font-bold text-slate-900">{call.direction === "in" ? "↙" : "↗"} {v.direction}</span>
                    <span className={`rounded-full px-2 py-px text-[11px] font-bold ring-1 ring-inset ${TONE[v.tone].pill}`}>{v.status}</span>
                    {v.talk && <span className="text-xs font-bold tabular-nums text-slate-700">কথা {v.talk}</span>}
                    <span className="text-xs text-slate-500">{v.meta}</span>
                  </div>
                  {v.details.map(([label, value]) => (
                    <p key={label} className="text-[12.5px] leading-5 text-slate-800"><b className="font-semibold text-slate-500">{label}:</b> {value}</p>
                  ))}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

/** Guest profile → অগ্রগতি: every lead, and under it every contact / follow-up, as a tree (oldest lead first). */
export default function GuestProgressTree({ customerId, guestName, refreshKey }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [closed, setClosed] = useState({});
  const [copied, setCopied] = useState(false);
  const [callTick, setCallTick] = useState(0);
  useRealtimeRefresh(["call_records"], () => setCallTick((n) => n + 1));
  useEffect(() => {
    let alive = true;
    setError("");
    getCustomerProgress(customerId)
      .then(({ data: d }) => { if (alive) setData(d); })
      .catch((err) => { if (alive) setError(err?.response?.data?.detail || "অগ্রগতি আনা যায়নি"); });
    return () => { alive = false; };
  }, [customerId, refreshKey, callTick]);

  if (error) return <p className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</p>;
  if (!data) return <p className="px-3 py-6 text-center text-sm text-slate-500">লোড হচ্ছে…</p>;
  const totals = progressTotals(data);
  const calls = data.calls || [];
  const keys = [...(calls.length ? ["calls"] : []), ...data.leads.map((l) => l.id), ...(data.other.length ? ["other"] : [])];
  const allClosed = keys.length > 0 && keys.every((k) => closed[k]);
  async function copy() {
    try {
      await navigator.clipboard.writeText(progressText(data, guestName));
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch { /* clipboard blocked */ }
  }
  const openLead = (leadId) => window.dispatchEvent(new CustomEvent("qf:open-lead", { detail: leadId }));
  const toggle = (k) => setClosed((c) => ({ ...c, [k]: !c[k] }));
  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white" data-testid="guest-progress-tree">
      <div className="flex flex-shrink-0 flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-3 py-2">
        <p className="text-xs text-slate-600">
          <b className="text-slate-900">{bnNum(totals.leads)} টি লিড</b>
          {" · "}<span className="text-emerald-700">{bnNum(totals.done)} সম্পন্ন</span>
          {totals.late > 0 && <>{" · "}<span className="font-bold text-rose-700">{bnNum(totals.late)} সময় পেরিয়েছে</span></>}
          {" · "}<span className="text-amber-800">{bnNum(totals.open)} বাকি</span>
          {" · "}<span className="text-sky-700">{bnNum(totals.scheduled)} সামনে</span>
          {" · "}<span className="text-violet-700">{bnNum(totals.applied)} প্রোগ্রামে আবেদন, {bnNum(totals.attended)} উপস্থিত</span>
          <span className="ml-2 text-slate-400">— নতুন লিড ও নতুন ধাপ ওপরে</span>
        </p>
        <div className="flex gap-1.5">
          {keys.length > 0 && (
            <button type="button" onClick={() => setClosed(allClosed ? {} : Object.fromEntries(keys.map((k) => [k, true])))}
              className="rounded-lg border border-slate-200 bg-white px-3 py-1 text-xs font-bold text-slate-700 hover:bg-slate-50">
              {allClosed ? "সব খুলুন" : "সব গুটিয়ে রাখুন"}
            </button>
          )}
          <button type="button" onClick={copy}
            className="rounded-lg border border-slate-200 bg-white px-3 py-1 text-xs font-bold text-slate-700 hover:bg-slate-50">
            {copied ? "কপি হয়েছে ✓" : "টেক্সট কপি"}
          </button>
        </div>
      </div>
      <div className="min-h-0 flex-1 divide-y divide-slate-200 overflow-auto" aria-label="লিড ও ফলোআপের অগ্রগতি">
        {calls.length > 0 && <Calls calls={calls} open={!closed.calls} onToggle={() => toggle("calls")} />}
        {data.leads.length + data.other.length === 0 && (
          <p className="px-3 py-6 text-center text-sm text-slate-500">এখনো কোনো লিড বা ফলোআপ নেই</p>
        )}
        {latestFirst(data).leads.map(({ lead, index: i, steps }) => {
          const v = leadView(lead, i);
          return (
            <Branch key={lead.id} head={{ ...v, icon: KIND_ICON[lead.kind] || "📋" }} steps={steps} late={v.late}
              open={!closed[lead.id]} onToggle={() => toggle(lead.id)}
              onOpenLead={lead.kind === "TASK" ? null : () => openLead(lead.id)} />
          );
        })}
        {data.other.length > 0 && (
          <Branch head={{ number: "", icon: "📎", kind: "অন্যান্য", source: "কোনো লিডের সাথে যুক্ত নয়", meta: "", counts: `${bnNum(data.other.length)} ধাপ` }}
            steps={[...data.other].reverse()} open={!closed.other} onToggle={() => toggle("other")} />
        )}
      </div>
    </div>
  );
}
