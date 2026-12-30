import { useCallback, useEffect, useState } from "react";
import ConfirmCard from "../../../components/ConfirmCard.jsx";
import { listBlockedContacts, listSocialMessages, unblockSocialContact } from "../../../api/social.js";
import { formatDateTime } from "../../../utils/format.js";
import { Btn, Empty, ErrorLine, errorText } from "../ui.jsx";
import { SearchBox } from "./compactControls.jsx";
import ContactInfoModal from "./ContactInfoModal.jsx";
import { ContactAvatar } from "./SocialBadges.jsx";
import { EDGE, channelMeta, contactTitle, listTime } from "./socialData.js";

// Social Inbox → ব্লক লিস্ট: who is blocked, why, when and by whom (backend: social_block.py).
function BlockedRow({ c, canUnblock, onUnblock, onProfile }) {
  const [messages, setMessages] = useState(null);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState("");
  function toggle() {
    setOpen(!open);
    if (open) return;
    setError("");
    listSocialMessages(c.id).then(({ data }) => setMessages(data.slice(-20))).catch((err) => setError(errorText(err)));
  }
  return (
    <li className="px-2.5 py-3 md:px-3 lg:px-4">
      <button type="button" onClick={() => onProfile(c)} title="প্রোফাইলের বিস্তারিত দেখুন"
        className="flex w-full items-start gap-3 rounded-lg text-left hover:bg-[#F9FAFB] focus:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF]">
        <ContactAvatar contact={c} size="h-9 w-9 max-md:h-[46px] max-md:w-[46px]" />
        <span className="block min-w-0 flex-1">
          <span className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
            <span className="min-w-0 flex-1 truncate text-sm font-bold text-[#101828] max-md:text-[15px] md:flex-none">{contactTitle(c)}</span>
            <span className="text-[12px] text-[#667085] md:hidden">{listTime(c.blocked_at)}</span>
            <span className="text-[11px] text-[#667085] max-md:hidden">{channelMeta(c.channel).label}{c.channel_name ? ` · ${c.channel_name}` : ""}{c.phone ? ` · ${c.phone}` : ""}</span>
          </span>
          <span className="mt-1 block whitespace-pre-wrap break-words text-sm text-[#344054]"><b className="max-md:hidden">কারণ: </b>{c.reason || "লেখা নেই"}</span>
          <span className="mt-0.5 block text-[11px] text-[#667085] max-md:hidden">
            ব্লক হয়েছে {formatDateTime(c.blocked_at)} · {c.by_ai ? "AI নিজে করেছে" : `করেছেন ${c.blocked_by || "স্টাফ"}`}
            {c.last_inbound_at ? ` · শেষ মেসেজ ${formatDateTime(c.last_inbound_at)}` : ""}
          </span>
        </span>
      </button>
      <div className="pl-12 max-md:pl-[58px]">
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <Btn variant="outline" onClick={toggle} aria-expanded={open} aria-label={open ? "মেসেজ লুকান" : "শেষ মেসেজগুলো দেখুন"}>
              <i className={`ti ${open ? "ti-chevron-up" : "ti-messages"}`} aria-hidden="true" /><span className="md:hidden">মেসেজ</span><span className="max-md:hidden">{open ? "মেসেজ লুকান" : "শেষ মেসেজগুলো দেখুন"}</span>
            </Btn>
            {canUnblock && <Btn variant="outline" onClick={() => onUnblock(c)}><i className="ti ti-lock-open" aria-hidden="true" />ব্লক তুলে নিন</Btn>}
            <span className="ml-auto text-[12px] text-[#667085] md:hidden">{c.by_ai ? "AI করেছে" : `${c.blocked_by || "স্টাফ"} করেছেন`}</span>
          </div>
          {open && (
            <div className="mt-2 max-h-72 space-y-1 overflow-y-auto rounded-lg bg-[#F9FAFB] px-3 py-2 text-xs text-[#344054]">
              {!messages && !error && "লোড হচ্ছে…"}
              {messages?.length === 0 && "কোনো মেসেজ নেই।"}
              {(messages || []).map((m) => (
                <p key={m.id} className="whitespace-pre-wrap break-words">
                  <b>{m.direction === "in" ? "অতিথি" : m.sender_label || "আমরা"}</b> <span className="text-[10px] text-[#667085]">{formatDateTime(m.created_at)}</span><br />
                  {m.body || "📎 ফাইল"}
                </p>
              ))}
            </div>
          )}
          <ErrorLine>{error}</ErrorLine>
      </div>
    </li>
  );
}

export default function SocialBlockedTab({ can, onOpenChat }) {
  const [rows, setRows] = useState(null);
  const [error, setError] = useState("");
  const [releasing, setReleasing] = useState(null);
  const [profile, setProfile] = useState(null); // the guest whose details card is open
  const [q, setQ] = useState("");
  const term = q.trim().toLowerCase();
  const shown = (rows || []).filter((c) => !term || [c.name, c.profile_name, c.phone, c.reason, c.channel_name,
    channelMeta(c.channel).label, c.by_ai ? "AI" : c.blocked_by].some((v) => (v || "").toLowerCase().includes(term)));
  const load = useCallback(() => {
    listBlockedContacts().then(({ data }) => { setRows(data); setError(""); }).catch((err) => setError(errorText(err)));
  }, []);
  useEffect(() => {
    load();
    window.addEventListener("qf:social", load);
    return () => window.removeEventListener("qf:social", load);
  }, [load]);
  async function release() {
    await unblockSocialContact(releasing.id);
    onOpenChat(releasing.id);
  }
  return (
    <div className="flex h-full min-h-0 flex-col gap-2">
      <SearchBox value={q} onChange={setQ} placeholder="নাম, নম্বর বা কারণ দিয়ে খুঁজুন…" className="w-full max-md:mt-2.5 max-md:[&>input]:h-10 max-md:[&>input]:rounded-full md:max-w-sm" />
      <p className="text-xs text-[#667085]">
        ব্লক করা অতিথির মেসেজ জমা থাকে, কিন্তু উত্তর, নোটিফিকেশন বা লিড হয় না। AI আগে ৩ বার বোঝায়, তারপরও গালি বা অর্থহীন মেসেজ চললে ব্লক করে।
        এটি শুধু এই সফটওয়্যারের ব্লক, Facebook / WhatsApp-এ ব্লক হয় না।
      </p>
      <ErrorLine>{error}</ErrorLine>
      {!rows && !error && <div className="text-sm text-[#667085]">লোড হচ্ছে…</div>}
      {rows?.length === 0 && <Empty flat>কেউ ব্লক নেই।</Empty>}
      {rows?.length > 0 && shown.length === 0 && <Empty flat>এই খোঁজে কাউকে পাওয়া যায়নি।</Empty>}
      {shown.length > 0 && (
        <ul className={`min-h-0 flex-1 divide-y divide-[#F2F4F7] overflow-y-auto border-t border-[#E4E7EC] ${EDGE}`}>
          {shown.map((c) => <BlockedRow key={c.id} c={c} canUnblock={can("social.reply")} onUnblock={setReleasing} onProfile={setProfile} />)}
        </ul>
      )}
      {profile && <ContactInfoModal contact={profile} onClose={() => setProfile(null)} onSaved={load} />}
      {releasing && (
        <ConfirmCard title="ব্লক তুলে নেবেন?" subtitle={contactTitle(releasing)} icon="ti-lock-open" confirmLabel="হ্যাঁ, তুলে নিন"
          onClose={() => setReleasing(null)} onConfirm={release}>
          <p>কথোপকথনটি আবার ইনবক্সে ফিরবে। নতুন মেসেজ এলে AI ও স্টাফ আগের মতো উত্তর দিতে পারবেন।</p>
        </ConfirmCard>
      )}
    </div>
  );
}
