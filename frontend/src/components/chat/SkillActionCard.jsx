import { useState } from "react";
import client from "../../api/guest.js";

// Hermes staff-skill previews (/followup /done /remind) are saved only after confirmation.
const TITLES = {
  followup: ["ti-calendar-plus", "অতিথিতে ফলোআপ"],
  done: ["ti-circle-check", "করণীয় সম্পন্ন"],
  remind: ["ti-alarm", "নিজের রিমাইন্ডার"],
};
const STATUS = {
  pending: ["প্রিভিউ — এখনো সেভ হয়নি", "bg-[#FFFAEB] text-[#B54708]"],
  working: ["সেভ হচ্ছে…", "bg-[#FFFAEB] text-[#B54708]"],
  done: ["সেভ হয়েছে", "bg-[#ECFDF3] text-[#067647]"],
  failed: ["সেভ হয়নি", "bg-[#FEF3F2] text-[#B42318]"],
  cancelled: ["বাতিল", "bg-[#F2F4F7] text-[#475467]"],
  expired: ["সময় শেষ", "bg-[#F2F4F7] text-[#475467]"],
};

function errText(e) {
  const d = e?.response?.data?.detail;
  return typeof d === "string" ? d : "সেভ করা গেল না — আবার চেষ্টা করুন।";
}

export default function SkillActionCard({ run: initial, apiBase = "/api/hermes/chat/skill", onChange }) {
  const [run, setRun] = useState(initial);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  if (!run) return null;
  const [icon, title] = TITLES[run.skill] || ["ti-bolt", "কাজ"];
  const [label, cls] = STATUS[run.status] || [run.status, "bg-[#F2F4F7] text-[#475467]"];
  const base = `${apiBase}/${run.id}`;

  async function act(kind) {
    setBusy(kind);
    setError("");
    try {
      const { data } = await client.post(`${base}/${kind}`);
      // Hermes returns a chat row ({…, skill: {run}}), the AI chat the run itself ({…, skill: "remind"})
      const next = data?.skill && typeof data.skill === "object" ? data.skill : data;
      setRun(next);
      onChange?.(data);
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy("");
    }
  }

  return (
    <div className="w-full max-w-[34rem] rounded-2xl border border-[#E4E7EC] bg-white p-3 shadow-sm" data-skill-card={run.skill}>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <i className={`ti ${icon} text-[#2554C7]`} style={{ fontSize: 18 }} aria-hidden="true" />
        <b className="text-sm text-[#101828]">{title}</b>
        <span className={`ml-auto rounded-full px-2 py-0.5 text-[11px] font-semibold ${cls}`}>{label}</span>
      </div>
      <p className="whitespace-pre-wrap break-words rounded-lg bg-[#F9FAFB] px-3 py-2 text-sm text-[#101828]">{run.preview}</p>
      {error && <p role="alert" className="mt-2 text-xs font-semibold text-[#B42318]">{error}</p>}
      {run.status === "pending" && (
        <div className="mt-2 flex items-center justify-end gap-2">
          <button type="button" disabled={Boolean(busy)} onClick={() => act("cancel")}
            className="h-9 rounded-lg border border-[#D0D5DD] px-3 text-sm font-semibold text-[#344054] hover:bg-[#F9FAFB]">বাতিল</button>
          <button type="button" disabled={Boolean(busy)} onClick={() => act("confirm")}
            className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[#039855] px-3 text-sm font-semibold text-white hover:bg-[#027A48] disabled:opacity-40">
            <i className={`ti ${busy === "confirm" ? "ti-loader-2 animate-spin" : "ti-check"}`} aria-hidden="true" />হ্যাঁ, সেভ করুন
          </button>
        </div>
      )}
    </div>
  );
}
