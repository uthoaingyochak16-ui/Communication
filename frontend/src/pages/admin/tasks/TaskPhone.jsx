import CallButton from "../../../components/CallButton.jsx";
import ProfileAvatar from "../../../components/ProfileAvatar.jsx";
import { localDate } from "../../../utils/localTime.js";
import { STAGE_COLORS, STAGE_ACCENT, DEFAULT_STAGE_COLOR } from "../../../utils/stageColors.js";

// The Tasks page on a phone (user, 30 Dec 2026): each task is a soft card — a left accent bar (urgency / kind / stage),
// the name, the one line that matters, and small colour-coded chips (জরুরি, সম্পন্ন, ফলোআপ, the stage). Tapping opens the
// guest's profile directly; the call button stays on the card. The computer keeps its table.
const FOCUS = "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF]";
const CHIP = "inline-flex items-center rounded px-1.5 py-[1px] text-[10.5px] font-semibold leading-tight ring-1 ring-inset";
const taskKind = (t) => (t.status === "completed" ? "completed" : t.followup_id || t.task_kind === "FOLLOWUP" ? "followup" : "");

// The card's left accent bar: urgency first, then kind, then the lead's stage, then assigned / waiting.
function rowAccent(task, kind) {
  if (task.is_most_important && kind !== "completed") return "bg-red-600";
  if (kind === "completed") return "bg-emerald-500";
  if (kind === "followup") return "bg-violet-500";
  if (task.customer_id && STAGE_ACCENT[task.stage]) return STAGE_ACCENT[task.stage];
  return task.assignee_name ? "bg-blue-500" : "bg-amber-400";
}
const taskName = (t) => t.customer_name || t.title || "—";
const bn = (n) => Number(n).toLocaleString("bn-BD", { useGrouping: false });

const daysAgo = (iso) => Math.round((Date.parse(localDate()) - Date.parse(iso.slice(0, 10))) / 86400000);
/** A date the way people say it: আজ, গতকাল, ৩ দিন আগে, ২৮ ডিসেম্বর. */
function dayWords(iso) {
  if (!iso) return "";
  const n = daysAgo(iso);
  if (n === 0) return "আজ";
  if (n === 1) return "গতকাল";
  if (n === -1) return "আগামীকাল";
  if (n > 1 && n < 7) return `${bn(n)} দিন আগে`;
  const sameYear = iso.slice(0, 4) === localDate().slice(0, 4);
  return new Date(`${iso.slice(0, 10)}T12:00:00`).toLocaleDateString("bn-BD", { day: "numeric", month: "long", ...(sameYear ? {} : { year: "numeric" }) });
}

function Avatar({ task, size }) {
  return <ProfileAvatar name={taskName(task)} imageUrl={task.customer_image_url} fallbackClassName="bg-[#E4E7EC] !text-[#475467]" className={`${size} !text-base !font-semibold`} />;
}

export function TaskPhoneRow({ task, summary, overdue, showAssignee, showCreator, canCall, selecting, selected, onSelect, onOpen, onError }) {
  const name = taskName(task);
  const callable = canCall && summary.mobile && !selecting;
  const date = task.status === "completed" ? task.completed_at : task.due_date || task.created_at;
  const kind = taskKind(task);
  const detail = String(summary.remarks || summary.mobile || task.project_name || "");
  const hasChips = task.is_most_important || kind || task.stage || showAssignee || (showCreator && task.creator_name);
  return (
    <div data-task-row={task.id} className="flex items-stretch overflow-hidden rounded-xl border border-[#EAECF0] bg-white shadow-[0_1px_2px_rgba(16,24,40,0.05)]">
      <span className={`w-1 shrink-0 ${rowAccent(task, kind)}`} aria-hidden="true" />
      {selecting && (
        <label className="flex w-[44px] shrink-0 items-center justify-center">
          <input type="checkbox" aria-label={`${name} বাছাই`} checked={selected} onChange={onSelect} className="h-5 w-5 rounded border-slate-300" />
        </label>
      )}
      <button type="button" onClick={onOpen} className={`flex min-w-0 flex-1 items-start gap-2.5 py-2 pl-2.5 text-left active:bg-[#F9FAFB] ${callable ? "" : "pr-2.5"} ${FOCUS} focus-visible:ring-inset`}>
        <Avatar task={task} size="h-9 w-9" />
        <span className="min-w-0 flex-1">
          <span className="flex items-baseline gap-1.5 leading-[1.3]">
            <span className="truncate text-[14.5px] font-semibold text-[#101828]">{name}</span>
            {task.is_most_important && <span className="shrink-0 text-[12px] text-[#B54708]" role="img" aria-label="গুরুত্বপূর্ণ">★</span>}
            <span className={`ml-auto shrink-0 text-[12px] ${overdue ? "font-semibold text-[#B42318]" : "text-[#667085]"}`}>
              {overdue ? `${bn(daysAgo(task.due_date))} দিন পার` : dayWords(date)}
            </span>
          </span>
          {detail && <span className="mt-0.5 line-clamp-1 text-[13px] leading-snug text-[#475467]">{detail}</span>}
          {hasChips && (
            <span className="mt-1 flex flex-wrap items-center gap-1">
              {task.is_most_important && <span className={`${CHIP} bg-red-50 text-red-700 ring-red-200`}>জরুরি</span>}
              {kind === "completed" && <span className={`${CHIP} bg-emerald-50 text-emerald-700 ring-emerald-200`}>সম্পন্ন</span>}
              {kind === "followup" && <span className={`${CHIP} bg-violet-50 text-violet-700 ring-violet-200`}>ফলোআপ</span>}
              {task.stage && <span className={`${CHIP} ${STAGE_COLORS[task.stage] || DEFAULT_STAGE_COLOR}`}>{task.stage}</span>}
              {showAssignee && <span className="text-[11.5px] text-[#667085]">{task.assignee_name || "এসাইন হয়নি"}</span>}
              {showCreator && task.creator_name && <span className="text-[11.5px] text-[#667085]">এন্ট্রি {task.creator_name}</span>}
            </span>
          )}
        </span>
      </button>
      {callable && (
        <CallButton phone={summary.mobile} name={name} taskId={task.id} customerId={task.customer_id} onError={onError} label={`${name}-কে কল করুন`}
          className={`flex w-[46px] shrink-0 items-center justify-center text-[0px] text-[#2554C7] disabled:opacity-40 [&>svg]:h-5 [&>svg]:w-5 ${FOCUS}`} />
      )}
    </div>
  );
}
