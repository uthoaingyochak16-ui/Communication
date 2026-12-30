import { useCallback, useEffect, useState } from "react";
import { assignSocialGuest, getSocialAssignment, listSocialAssignableUsers } from "../../../api/social.js";
import { formatDateTime } from "../../../utils/format.js";
import { Btn, ErrorLine, INPUT, errorText } from "../ui.jsx";
import { PopCard } from "./leadParts.jsx";

const TASK_STATUS = { pending: "চলমান", completed: "সম্পন্ন" };

/** Under the chat header: whether this guest is already in the Task section (who has their task, its status, the
 *  guest's last stage there) and who looks after them in the inbox. Admins can assign anyone. */
export default function AssignmentBar({ contactId, isAdmin, onChanged, children }) {
  const [info, setInfo] = useState(null);
  const [picking, setPicking] = useState(false);

  const load = useCallback(() => {
    getSocialAssignment(contactId).then(({ data }) => setInfo(data)).catch(() => setInfo(null));
  }, [contactId]);
  useEffect(() => {
    load();
    window.addEventListener("qf:social", load);
    return () => window.removeEventListener("qf:social", load);
  }, [load]);

  if (!info) return null;
  const { task, inbox } = info;

  return (
    // compact: everything visible at once on a phone (wraps onto a second line, never scrolls sideways)
    <div className="flex flex-wrap items-center gap-x-2.5 gap-y-0.5 border-b border-[#E4E7EC] bg-[#FCFCFD] px-2 py-1 text-[11px] leading-5 text-[#475467] sm:gap-x-3 sm:px-3 sm:py-1.5">
      <span className="inline-flex min-w-0 flex-wrap items-center gap-x-1" title="টাস্ক সেকশনে এই অতিথির কাজ">
        <i className="ti ti-clipboard-list text-sm text-[#98A2B3]" aria-hidden="true" />
        {task?.task_id ? (
          <>
            টাস্ক:
            {task.assigned_name
              ? <b className="text-[#344054]">{task.assigned_name}</b>
              : <b className="text-[#B54708]">কেউ নেই</b>}
            <span className={`rounded-full px-1.5 text-[10px] font-semibold ${task.task_status === "completed" ? "bg-[#E6F7F5] text-[#0B6E63]" : "bg-[#EEF4FF] text-[#17368F]"}`}>{TASK_STATUS[task.task_status] || task.task_status}</span>
            <span>· স্টেজ: <b className="text-[#344054]">{task.stage || "—"}</b></span>
          </>
        ) : task ? (
          <span>টাস্ক নেই · স্টেজ: <b className="text-[#344054]">{task.stage || "—"}</b></span>
        ) : (
          <span className="text-[#98A2B3]">টাস্কে নেই</span>
        )}
      </span>
      <span className="inline-flex min-w-0 items-center gap-1" title={inbox.assigned_at ? `অ্যাসাইন করেছেন ${inbox.assigned_by} · ${formatDateTime(inbox.assigned_at)}` : "ইনবক্সে এই অতিথির দায়িত্ব"}>
        <i className="ti ti-user-check text-sm text-[#98A2B3]" aria-hidden="true" />
        দায়িত্ব:
        {inbox.assigned_name
          ? <b className="truncate text-[#344054]">{inbox.assigned_name}</b>
          : <span className="text-[#98A2B3]">কেউ নেই</span>}
      </span>
      {children}
      {isAdmin && (
        <button type="button" onClick={() => setPicking(true)}
          className="ml-auto inline-flex flex-shrink-0 items-center gap-1 rounded-md border border-[#D0D5DD] bg-white px-1.5 py-px font-bold text-[#344054] hover:border-[#84ADFF] hover:bg-[#F5F8FF]">
          <i className="ti ti-user-plus" aria-hidden="true" /> {inbox.assigned_name ? "বদলান" : "অ্যাসাইন"}
        </button>
      )}
      {picking && (
        <AssignModal contactId={contactId} current={inbox.assigned_to} onClose={() => setPicking(false)}
          onDone={(data) => { setInfo(data); setPicking(false); onChanged?.(); }} />
      )}
    </div>
  );
}

function AssignModal({ contactId, current, onClose, onDone }) {
  const [users, setUsers] = useState(null);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    listSocialAssignableUsers().then(({ data }) => setUsers(data)).catch((err) => setError(errorText(err)));
  }, []);

  async function assign(userId) {
    setBusy(true);
    setError("");
    try {
      const { data } = await assignSocialGuest(contactId, userId);
      onDone(data);
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  const term = q.trim().toLowerCase();
  const shown = (users || []).filter((u) => !term || `${u.name} ${u.username} ${u.role}`.toLowerCase().includes(term));

  return (
    <PopCard title="অতিথিকে অ্যাসাইন করুন" subtitle="এডমিন, সুপার এডমিন, কমিউনিকেটর বা যেকোনো ইউজার" icon="ti-user-plus" onClose={onClose} busy={busy} width="max-w-md"
      footer={(
        <>
          {current && <Btn variant="danger" onClick={() => assign(null)} disabled={busy} className="mr-auto"><i className="ti ti-user-x" aria-hidden="true" /> অ্যাসাইন সরান</Btn>}
          <Btn variant="outline" onClick={onClose} disabled={busy}>বন্ধ করুন</Btn>
        </>
      )}>
      <input className={INPUT} autoFocus placeholder="নাম / ইউজারনেম / রোল দিয়ে খুঁজুন…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="ব্যবহারকারী খুঁজুন" />
      <ul className="mt-2 max-h-80 divide-y divide-[#F2F4F7] overflow-y-auto rounded-lg border border-[#E4E7EC]">
        {users === null && <li className="p-3 text-xs text-[#667085]">{error || "লোড হচ্ছে…"}</li>}
        {users && shown.length === 0 && <li className="p-3 text-xs text-[#667085]">কাউকে পাওয়া যায়নি</li>}
        {shown.map((u) => (
          <li key={u.id}>
            <button type="button" disabled={busy} onClick={() => assign(u.id)}
              className={`flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-sm transition hover:bg-[#F5F8FF] ${u.id === current ? "bg-[#EEF4FF]" : ""}`}>
              <span className="min-w-0">
                <span className="block truncate font-semibold text-[#101828]">{u.name}</span>
                <span className="block truncate text-[11px] text-[#98A2B3]">@{u.username}</span>
              </span>
              <span className="flex-shrink-0 rounded-full bg-[#F2F4F7] px-2 py-0.5 text-[10px] font-bold text-[#475467]">{u.role}</span>
              {u.id === current && <i className="ti ti-check text-[#2554C7]" aria-hidden="true" />}
            </button>
          </li>
        ))}
      </ul>
      <div className="mt-2"><ErrorLine>{error}</ErrorLine></div>
    </PopCard>
  );
}
