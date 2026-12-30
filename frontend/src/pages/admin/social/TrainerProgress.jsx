import { useEffect, useState } from "react";

// The trainer chat's live work panel (like a coding agent's progress): what the AI is doing now, what is finished,
// what is still ahead, and how far along the learning is. The percentage is an ESTIMATE from the phases reached
// (understand → look up → learn & save → test as a guest → report); it creeps forward while a round is running and
// is 100 only when the trainer has really finished.
const PHASES = [
  { key: "think", label: "নির্দেশ বুঝছে", icon: "ti-bulb", pct: 10 },
  { key: "search", label: "তথ্য খুঁজছে / পড়ছে", icon: "ti-search", pct: 35 },
  { key: "save", label: "শিখছে ও সেভ করছে", icon: "ti-school", pct: 65 },
  { key: "test", label: "অতিথি সেজে পরীক্ষা", icon: "ti-user-check", pct: 90 },
  { key: "report", label: "ফলাফল জানাচ্ছে", icon: "ti-message-check", pct: 100 },
];
const TOOL_PHASE = {
  search: "search", status: "search", list_taught: "search", list_unanswered: "search", review_recent: "search",
  read_link: "search", delegate: "search",
  save_rule: "save", save_lesson: "save", save_skill: "save", save_memory: "save", save_answer: "save", save_source: "save",
  update_taught: "save", delete_taught: "save", answer_unanswered: "save", set_access: "save",
  test_guest: "test",
};

function reached(steps) {
  const seen = new Set(["think"]);
  (steps || []).forEach((s) => { if (TOOL_PHASE[s.tool]) seen.add(TOOL_PHASE[s.tool]); });
  return seen;
}

function seconds(ms) {
  const s = Math.max(0, Math.round(ms / 1000));
  return s < 60 ? `${s} সেকেন্ড` : `${Math.floor(s / 60)} মিনিট ${s % 60} সেকেন্ড`;
}

export default function TrainerProgress({ message }) {
  const { working, steps = [], round = 1, startedAt, changedAt, finishedAt } = message;
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (!working) return undefined;
    const timer = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(timer);
  }, [working]);

  const seen = reached(steps);
  const lastIndex = Math.max(...PHASES.map((p, i) => (seen.has(p.key) ? i : 0)));
  const base = PHASES[lastIndex].pct;
  let pct = 100;
  if (working) {
    // while a round runs: creep toward the next phase (never reaching it) so the bar shows the work going on
    const next = PHASES[Math.min(lastIndex + 1, PHASES.length - 1)].pct;
    const since = (now - (changedAt || startedAt || now)) / 1000;
    pct = Math.min(99, Math.round(base + (next - base) * 0.85 * (1 - Math.exp(-since / 15))));
  }
  const current = working ? Math.min(lastIndex + 1, PHASES.length - 1) : -1;
  const elapsed = (working ? now : finishedAt || now) - (startedAt || now);

  return (
    <div className="mb-2 rounded-lg border border-[#E4E7EC] bg-[#F9FAFB] p-2.5">
      <div className="flex items-center gap-2">
        <span className={`relative flex h-7 w-7 items-center justify-center rounded-full ${working ? "bg-[#EEF4FF]" : "bg-[#ECFDF3]"}`}>
          {working && <span className="absolute inset-0 animate-ping rounded-full bg-[#84ADFF] opacity-40" />}
          <i className={`ti ${working ? "ti-brain text-[#2554C7] animate-pulse" : "ti-circle-check text-[#12B76A]"} relative text-base`} aria-hidden="true" />
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-xs font-semibold text-[#101828]">
            {working ? "AI শিখছে…" : message.saved?.length ? "শেখা শেষ" : "কাজ শেষ"}
            <span className="ml-1.5 font-normal text-[#667085]">· {seconds(elapsed)}{working ? ` · ধাপ ${round}` : ""}</span>
          </p>
          <div className="mt-1 flex items-center gap-2">
            <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-[#E4E7EC]" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} title="আনুমানিক">
              <div className={`h-full rounded-full transition-all duration-500 ${working ? "bg-gradient-to-r from-[#2554C7] to-[#84ADFF]" : "bg-[#12B76A]"}`}
                style={{ width: `${pct}%` }} />
            </div>
            <span className="w-9 text-right text-[11px] font-semibold tabular-nums text-[#344054]">{pct}%</span>
          </div>
        </div>
      </div>

      <ol className="mt-2 grid gap-1 text-[11px] sm:grid-cols-5">
        {PHASES.map((p, i) => {
          const done = !working ? seen.has(p.key) || p.key === "report" : i < current && seen.has(p.key);
          const now_ = i === current;
          const skipped = !now_ && !done && (!working || i < current);
          return (
            <li key={p.key} className={`flex items-center gap-1 rounded-md px-1.5 py-1 ${now_ ? "bg-[#EEF4FF] font-semibold text-[#2554C7]" : done ? "text-[#027A48]" : "text-[#98A2B3]"}`}>
              <i className={`ti ${now_ ? "ti-loader-2 animate-spin" : done ? "ti-circle-check" : skipped ? "ti-circle-dashed" : p.icon}`} aria-hidden="true" />
              <span className="truncate">{p.label}{skipped ? " (লাগেনি)" : ""}</span>
            </li>
          );
        })}
      </ol>

      {(steps.length > 0 || working) && (
        <ul className="mt-2 space-y-0.5 border-t border-[#EAECF0] pt-2 text-[11px] text-[#667085]">
          {steps.map((s, i) => (
            <li key={i} className="flex items-start gap-1.5">
              <i className={`ti ${s.ok ? "ti-check text-[#12B76A]" : "ti-alert-triangle text-[#F79009]"} mt-0.5`} aria-hidden="true" />
              <span>{s.label}{s.note && <span className="text-[#98A2B3]"> — {s.note}</span>}</span>
            </li>
          ))}
          {working && (
            <li className="flex items-start gap-1.5 font-medium text-[#2554C7]">
              <i className="ti ti-loader-2 mt-0.5 animate-spin" aria-hidden="true" />
              <span>এখন: {PHASES[current].label}…</span>
            </li>
          )}
        </ul>
      )}
    </div>
  );
}
