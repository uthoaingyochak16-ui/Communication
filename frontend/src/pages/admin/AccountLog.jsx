import { useEffect, useState } from "react";
import { getUserAccountLog } from "../../api/guest.js";
import { useRealtimeRefresh } from "../../realtime/RealtimeContext.jsx";
import { formatDateTime } from "../../utils/format.js";

const ACTION = {
  created: { label: "অ্যাকাউন্ট খোলা হয়েছে", icon: "ti-user-plus", tone: "bg-[#ECFDF3] text-[#027A48]" },
  deleted: { label: "অ্যাকাউন্ট মুছে ফেলা হয়েছে", icon: "ti-user-x", tone: "bg-[#FEF3F2] text-[#B42318]" },
  restored: { label: "অ্যাকাউন্ট ফিরে এসেছে", icon: "ti-user-check", tone: "bg-[#EEF4FF] text-[#2554C7]" },
};
const MATCHED = { phone: "ফোন", email: "ইমেইল" };

function who(entry) {
  if (entry.actor_name) return entry.actor_name;
  return entry.details?.via === "signup" ? "নিজে (সাইনআপ)" : "সিস্টেম";
}

function groupsText(list) {
  return (list || []).map((g) => `${g.group}${g.role ? ` — ${g.role}` : ""}`).join(", ");
}

function Details({ entry }) {
  const d = entry.details || {};
  const lines = [];
  if (entry.action === "deleted") {
    if (d.email || d.phone) lines.push(`তখনকার তথ্য: ${[d.name, d.email, d.phone].filter(Boolean).join(" · ")}`);
    if (d.groups?.length) lines.push(`গ্রুপ ও রোল (সংরক্ষিত): ${groupsText(d.groups)}`);
    if (d.pending_tasks_unassigned) lines.push(`${d.pending_tasks_unassigned}টি বাকি করণীয় অন্যদের জন্য খালি করা হয়েছে`);
  } else if (entry.action === "restored") {
    if (d.matched_by?.length) lines.push(`মিলেছে: ${d.matched_by.map((m) => MATCHED[m] || m).join(" ও ")}`);
    if (d.deleted_at) lines.push(`মুছে ফেলা হয়েছিল: ${formatDateTime(d.deleted_at)}`);
    const prev = d.previous || {};
    if (prev.email || prev.phone) lines.push(`আগের তথ্য: ${[prev.name, prev.email, prev.phone].filter(Boolean).join(" · ")}`);
    if (d.groups_restored?.length) lines.push(`ফেরত দেওয়া রোল: ${groupsText(d.groups_restored)}`);
    if (d.groups_skipped?.length) lines.push(`ফেরত দেওয়া যায়নি: ${d.groups_skipped.map((g) => `${g.group} (${g.reason})`).join(", ")}`);
  }
  if (!lines.length) return null;
  return <ul className="mt-1 space-y-0.5 text-[11.5px] leading-5 text-[#475467]">{lines.map((l) => <li key={l}>{l}</li>)}</ul>;
}

/** Super Admin: the account's own history — who created, deleted or restored it, and when. */
export default function AccountLog({ userId }) {
  const [rows, setRows] = useState(null);
  const load = () => getUserAccountLog(userId).then((res) => setRows(res.data)).catch(() => setRows([]));
  useEffect(() => { load(); }, [userId]); // eslint-disable-line react-hooks/exhaustive-deps
  useRealtimeRefresh(["users"], load);

  return (
    <section className="mt-5 rounded-2xl border border-[#EAECF0] p-3" aria-label="অ্যাকাউন্ট লগ">
      <h2 className="mb-2 flex items-center gap-2 text-sm font-black text-[#0F2A43]">
        <i className="ti ti-history text-base text-[#0E9384]" aria-hidden="true" /> অ্যাকাউন্ট লগ
      </h2>
      {rows === null && <div className="text-xs text-[#98A2B3]">লোড হচ্ছে…</div>}
      {rows?.length === 0 && <div className="text-xs text-[#98A2B3]">এখনো কোনো লগ নেই।</div>}
      <ol className="space-y-2">
        {(rows || []).map((entry) => {
          const a = ACTION[entry.action] || { label: entry.action, icon: "ti-point", tone: "bg-[#F2F4F7] text-[#475467]" };
          return (
            <li key={entry.id} className="flex gap-2.5">
              <span className={`flex h-7 w-7 flex-shrink-0 items-center justify-center rounded-full ${a.tone}`}>
                <i className={`ti ${a.icon} text-sm`} aria-hidden="true" />
              </span>
              <div className="min-w-0 flex-1">
                <div className="text-[13px] font-bold text-[#101828]">{a.label}</div>
                <div className="text-[11px] text-[#667085]">{who(entry)} · {formatDateTime(entry.created_at)}</div>
                <Details entry={entry} />
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
