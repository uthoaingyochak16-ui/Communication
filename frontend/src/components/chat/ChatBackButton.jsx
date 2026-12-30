import { ArrowLeftIcon } from "../Icons.jsx";

/** The back button beside the profile picture in every chat window (internal chat, Hermes, Social Inbox):
 *  closes the conversation and goes back to the chat list — on a phone and on a PC. 44×44 px tap area (px, not rem: the app's root font is smaller than 16px). */
export default function ChatBackButton({ onClick, label = "পেছনে — চ্যাটের তালিকায়" }) {
  return (
    <button type="button" aria-label={label} title="চ্যাটের তালিকায় ফিরুন" onClick={onClick}
      className="flex h-[44px] w-[44px] flex-shrink-0 items-center justify-center rounded-full text-[#344054] hover:bg-[#F2F4F7] active:bg-[#F2F4F7]">
      <ArrowLeftIcon className="h-[20px] w-[20px]" />
    </button>
  );
}
