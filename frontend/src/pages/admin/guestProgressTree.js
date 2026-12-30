// Guest profile → অগ্রগতি tab (user, 19 Dec 2026: "protite new lead, followup flow tree akare show korbe. tree text";
// then "sob lead, followup asteche na" + "tree te aro clear vabe set koro").
// Data = GET /api/customers/{id}/progress (backend `guest_tree.build`): every lead the viewer may see, oldest
// first, each with ALL its steps (done, open, overdue, scheduled for a later date) + "other" (steps of no lead).
// This file turns that into what the page shows (stepView / leadView) and into a plain text tree (copy button).
import { formatDate, formatTime } from "../../utils/format.js";
import { DISPOSITION_LABELS, STATUS as CALL_STATUS, clock as callClock, talkTime } from "./calls/callsFormat.js";

export const LEAD_KIND_LABEL = {
  EVENT: "প্রোগ্রাম রেজিস্ট্রেশন", MANUAL: "ম্যানুয়াল এন্ট্রি", SOCIAL: "ইনবক্স", PARTNER: "পার্টনার API", TASK: "সরাসরি করণীয়", FOLLOWUP: "সরাসরি ফলোআপ",
};
export const STATUS = {
  done: { label: "সম্পন্ন", tone: "done" },
  open: { label: "বাকি", tone: "open" },
  late: { label: "সময় পেরিয়েছে", tone: "late" },
  scheduled: { label: "সামনে", tone: "next" },
};
const BN_DIGITS = "০১২৩৪৫৬৭৮৯";

export function bnNum(value) {
  return String(value).replace(/\d/g, (d) => BN_DIGITS[Number(d)]);
}

function clock(seconds) {
  if (!seconds) return "";
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

function clean(text) {
  return String(text || "").replace(/\s+/g, " ").trim();
}

// a program from the Programs tab, placed after the contact / follow-up it came after (backend `after`)
const PROGRAM_STATUS = {
  attended: { label: "উপস্থিত", tone: "prog" },
  not_attended: { label: "উপস্থিত হননি", tone: "drop" },
  incomplete: { label: "রেজিস্ট্রেশন অসম্পূর্ণ", tone: "late" },
};

function afterLabel(after) {
  if (!after) return "কোনো যোগাযোগের আগে";
  return after.type === "FOLLOWUP" ? `ফলোআপ ${bnNum(after.number)}-এর পরে` : "প্রথম যোগাযোগের পরে";
}

function programView(step) {
  const status = PROGRAM_STATUS[step.status] || PROGRAM_STATUS.not_attended;
  const meta = [afterLabel(step.after), step.source === "MANUAL" ? "হাতে যোগ করা" : "অনলাইন রেজিস্ট্রেশন"];
  if (step.added_by) meta.push(`যোগ করেছেন ${step.added_by}`);
  const details = [];
  if (step.program_date) details.push(["প্রোগ্রামের তারিখ", formatDate(step.program_date)]);
  if (step.program_type) details.push(["প্রোগ্রামের ধরন", step.program_type]);
  if (step.session_no) details.push(["সেশন", `S${bnNum(step.session_no)}`]);
  if (step.fee) details.push(["ফি", `৳${bnNum(step.fee)}`]);
  if (step.reg_id) details.push(["রেজি. আইডি", step.reg_id]);
  if (step.note) details.push(["নোট", clean(step.note)]);
  return {
    title: `প্রোগ্রামে আবেদন — ${step.program || "—"}`,
    status: step.status,
    statusLabel: step.status === "attended" && step.attend_count > 1 ? `${status.label} ×${bnNum(step.attend_count)}` : status.label,
    tone: status.tone,
    day: step.date ? formatDate(step.date) : "—",
    time: step.date ? formatTime(step.date) : "",
    meta: meta.join(" · "),
    details,
  };
}

/** One step → {title, status, statusLabel, tone, day, time, meta, details: [[label, value]]}. */
export function stepView(step) {
  if (step.type === "PROGRAM") return programView(step);
  const title = step.type === "FOLLOWUP" ? `ফলোআপ ${bnNum(step.number || "")}`.trim() : "প্রথম যোগাযোগ";
  const dropped = Boolean(step.drop_reason);
  const status = STATUS[step.status] || STATUS.open;
  const meta = [];
  if (step.assignee) meta.push(step.status === "done" ? `করেছেন ${step.assignee}` : `দায়িত্বে ${step.assignee}`);
  else if (step.status !== "done") meta.push("দায়িত্ব দেওয়া হয়নি");
  if (step.stage) meta.push(`স্টেজ ${step.stage}`);
  if (step.call_received === false) meta.push("কল ধরেননি");
  else if (step.call_seconds) meta.push(`কল ${clock(step.call_seconds)}`);
  const details = [];
  if (step.notes) details.push(["অতিথির কথা", clean(step.notes)]);
  if (step.remarks) details.push(["মন্তব্য", clean(step.remarks)]);
  if (step.plan) details.push(["পরিকল্পনা", clean(step.plan)]);
  if (step.drop_reason) details.push(["বাদের কারণ", clean(step.drop_reason)]);
  if (step.next_date) details.push(["পরের ফলোআপ", `${formatDate(step.next_date)}${step.next_note ? ` — ${clean(step.next_note)}` : ""}`]);
  return {
    title,
    status: step.status,
    statusLabel: dropped ? "বাদ দেওয়া" : status.label,
    tone: dropped ? "drop" : status.tone,
    day: step.date ? formatDate(step.date) : "—",
    time: step.status === "done" && step.date ? formatTime(step.date) : "",
    meta: meta.join(" · "),
    details,
  };
}

/** One lead → header text + counts. */
export function leadView(lead, index) {
  const steps = (lead.steps || []).filter((x) => x.type !== "PROGRAM");
  const progs = (lead.steps || []).filter((x) => x.type === "PROGRAM");
  const count = (s) => steps.filter((x) => x.status === s).length;
  const counts = [];
  if (progs.length) counts.push(`${bnNum(progs.length)} প্রোগ্রাম`);
  if (count("done")) counts.push(`${bnNum(count("done"))} সম্পন্ন`);
  if (count("late")) counts.push(`${bnNum(count("late"))} সময় পেরিয়েছে`);
  if (count("open")) counts.push(`${bnNum(count("open"))} বাকি`);
  if (count("scheduled")) counts.push(`${bnNum(count("scheduled"))} সামনে`);
  return {
    number: `লিড ${bnNum(index + 1)}`,
    kind: LEAD_KIND_LABEL[lead.kind] || lead.kind,
    source: lead.source || "—",
    meta: [lead.date ? formatDate(lead.date) : "", lead.reg_id ? `রেজি. ${lead.reg_id}` : "", lead.entered_by ? `এন্ট্রি ${lead.entered_by}` : "",
      lead.complete === false ? "রেজিস্ট্রেশন অসম্পূর্ণ" : ""].filter(Boolean).join(" · "),
    counts: counts.join(" · ") || "এখনো যোগাযোগ হয়নি",
    late: count("late") > 0,
  };
}

/** Totals for the summary line on top. */
export function progressTotals(data) {
  const all = [...(data?.leads || []).flatMap((l) => l.steps || []), ...(data?.other || [])];
  const n = (s) => all.filter((x) => x.status === s).length;
  const progs = all.filter((x) => x.type === "PROGRAM");
  return {
    leads: (data?.leads || []).length, done: n("done"), late: n("late"), open: n("open"), scheduled: n("scheduled"),
    applied: progs.length, attended: progs.filter((x) => x.status === "attended").length,
  };
}

/** One call (backend `calls`) → {day, time, direction, status, tone, talk, meta, details}. */
export function callView(call) {
  const status = CALL_STATUS[call.status] || CALL_STATUS.failed;
  const details = [];
  if (call.disposition) details.push(["ফলাফল", DISPOSITION_LABELS[call.disposition] || call.disposition]);
  if (call.note) details.push(["নোট", clean(call.note)]);
  return {
    day: call.date ? formatDate(call.date) : "—",
    time: call.date ? `${formatTime(call.date)}${call.ended_at ? ` – ${formatTime(call.ended_at)}` : ""}` : "",
    direction: call.direction === "in" ? "ইনকামিং" : "আউটগোয়িং",
    status: status.label,
    tone: call.status === "answered" ? "done" : call.status === "missed" ? "open" : call.status === "failed" ? "late" : "next",
    talk: call.seconds ? callClock(call.seconds) : "",
    meta: [call.user, bnNum(call.phone || "")].filter(Boolean).join(" · "),
    details,
  };
}

/** Counts over all the calls: "৫ কল · ৩ রিসিভ হয়েছে · …". */
export function callTotals(calls) {
  const n = (test) => bnNum(calls.filter(test).length);
  return [`${bnNum(calls.length)} কল`, `${n((c) => c.status === "answered")} রিসিভ হয়েছে`,
    `${n((c) => c.status === "missed" || c.status === "failed")} রিসিভ হয়নি`,
    `${n((c) => c.direction === "in")} ইনকামিং`, `${n((c) => c.direction !== "in")} আউটগোয়িং`,
    `মোট কথা ${talkTime(calls.reduce((sum, c) => sum + (c.seconds || 0), 0))}`].join(" · ");
}

/** Latest on top (user, 19 Dec 2026: "progress tree te latest te top e rakho"): the newest lead first and, inside
 *  each lead, the newest step first (scheduled ones on top). The backend sends them oldest first, so the numbers
 *  (লিড ১, ফলোআপ ১ …) and "ফলোআপ ২-এর পরে" stay the order they happened in. */
export function latestFirst(data) {
  return {
    leads: (data?.leads || []).map((lead, index) => ({ lead, index, steps: [...(lead.steps || [])].reverse() })).reverse(),
    other: [...(data?.other || [])].reverse(),
  };
}

/** The whole tree as plain text (copy button): ├─ └─ │. */
export function progressText(data, guestName = "অতিথি") {
  const out = [guestName];
  const shown = latestFirst(data);
  const branches = shown.leads.map(({ lead, index, steps }) => {
    const v = leadView(lead, index);
    return { head: `${v.number}: ${v.kind} — ${v.source}${v.meta ? ` (${v.meta})` : ""}`, steps };
  });
  if (shown.other.length) branches.push({ head: "অন্যান্য (কোনো লিডের সাথে যুক্ত নয়)", steps: shown.other });
  const calls = data?.calls || [];
  if (calls.length) {
    out.push(`কল: ${callTotals(calls)}`);
    calls.forEach((call) => {
      const v = callView(call);
      out.push(`  • ${v.day} ${v.time} · ${v.direction} [${v.status}]${v.talk ? ` · কথা ${v.talk}` : ""} — ${v.meta}${v.details.map(([label, value]) => ` · ${label}: ${value}`).join("")}`);
    });
  }
  if (!branches.length) return `${out.join("\n")}\n└─ এখনো কোনো লিড বা ফলোআপ নেই`;
  branches.forEach((b, bi) => {
    const lastB = bi === branches.length - 1;
    out.push(`${lastB ? "└─ " : "├─ "}${b.head}`);
    const pad = lastB ? "   " : "│  ";
    if (!b.steps.length) out.push(`${pad}└─ এখনো যোগাযোগ হয়নি`);
    b.steps.forEach((step, si) => {
      const s = stepView(step);
      const lastS = si === b.steps.length - 1;
      out.push(`${pad}${lastS ? "└─ " : "├─ "}${s.day}${s.time ? ` ${s.time}` : ""} · ${s.title} [${s.statusLabel}]${s.meta ? ` — ${s.meta}` : ""}`);
      const pad2 = `${pad}${lastS ? "   " : "│  "}`;
      s.details.forEach(([label, value]) => out.push(`${pad2}• ${label}: ${value}`));
    });
  });
  return out.join("\n");
}
