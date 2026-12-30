import { useState } from "react";
import { profileImageSrc } from "../../../components/ProfileAvatar.jsx";
import { Badge } from "../ui.jsx";
import { CHANNELS, STATUS, channelMeta } from "./socialData.js";

export function ChannelBadge({ channel, channelName = "", className = "", nameOnly = false }) {
  const item = CHANNELS.find((c) => c.key === channel) || CHANNELS[0];
  if (nameOnly && channelName) {
    // the chat header (user, 14 Dec 2026): the platform's icon + the Page name, cut short with … — never a scroll bar
    return (
      <Badge tone={item.tone} className={`min-w-0 max-w-full whitespace-nowrap ${className}`}>
        <i className={`ti ${item.icon} mr-1 flex-none text-xs`} aria-label={item.label} />
        <span className="min-w-0 truncate" title={`${item.label}: ${channelName}`}>{channelName}</span>
      </Badge>
    );
  }
  const label = `${item.label}${channelName ? `: ${channelName}` : ""}`;
  return (
    <Badge tone={item.tone} className={`min-w-0 max-w-full whitespace-nowrap ${className}`}>
      <i className={`ti ${item.icon} mr-1 flex-none text-xs`} aria-hidden="true" />
      <span className="min-w-0 max-w-full overflow-x-auto whitespace-nowrap" title={label}>{label}</span>
    </Badge>
  );
}

/** Profile picture (a copy kept in /uploads; WhatsApp has none → first letter) with the platform's mark on it.
 *  `onOpen` makes it a button that shows the picture large. */
// onOpen: a click on the picture opens it; openTitle set = it opens something else (the guest's details card), so the
// avatar is a button even without a picture.
// a guest without a picture: a soft colour of their own on a phone

export function ContactAvatar({ contact, size = "h-9 w-9", onOpen, openTitle = "" }) {
  const meta = channelMeta(contact.channel);
  const title = contact.name || contact.profile_name || contact.phone || "";
  const [failedPic, setFailedPic] = useState("");
  // a picture that is really gone shows the initial, never a broken-picture icon (utils/uploadImageRetry.js)
  const inner = contact.profile_pic && failedPic !== contact.profile_pic ? (
    <img key={contact.profile_pic} src={profileImageSrc(contact.profile_pic)} alt="" loading="lazy" className={`${size} rounded-full object-cover`}
      onError={(event) => { if (event.currentTarget.dataset.qfFailed) setFailedPic(contact.profile_pic); }} />
  ) : (
    <span className={`${size} flex items-center justify-center rounded-full bg-[#E4E7EC] text-sm font-black text-[#475467] max-md:text-base max-md:font-semibold`}>
      {title.replace(/^@/, "").trim().charAt(0).toUpperCase() || <i className="ti ti-user text-lg" aria-hidden="true" />}
    </span>
  );
  const body = (
    <>
      {inner}
      <span className={`absolute -bottom-0.5 -right-0.5 flex h-4 w-4 max-md:h-[18px] max-md:w-[18px] items-center justify-center rounded-full border-2 border-white text-white ${meta.color}`}>
        <i className={`ti ${meta.icon} text-[9px] max-md:text-[11px]`} aria-hidden="true" />
      </span>
    </>
  );
  if (onOpen && (contact.profile_pic || openTitle)) {
    return (
      <button type="button" onClick={onOpen} title={openTitle || "প্রোফাইলের ছবি দেখুন"}
        aria-label={openTitle ? `${title || "অতিথি"} — ${openTitle}` : `${title}-এর প্রোফাইলের ছবি দেখুন`} className="relative inline-flex flex-shrink-0 rounded-full focus:outline-none focus:ring-2 focus:ring-[#84ADFF]">
        {body}
      </button>
    );
  }
  // inline-flex, not a plain inline span: Firefox splits an inline span around its block child, and the platform
  // mark then sat at the bottom-LEFT outside the picture (user's Firefox screenshot, 14 Dec 2026)
  return <span className="relative inline-flex flex-shrink-0">{body}</span>;
}

const SOURCE = {
  ad: { label: "বিজ্ঞাপন", icon: "ti-speakerphone", tone: "blue" },
  post: { label: "পোস্ট", icon: "ti-article", tone: "blue" },
  link: { label: "লিংক", icon: "ti-link", tone: "gray" },
};

/** Where the person came from (Meta referral): an ad, a post or an m.me / wa.me link. */
export function SourceBadge({ source, full = false }) {
  if (!source?.kind) return null;
  const item = SOURCE[source.kind] || { label: "অন্যান্য", icon: "ti-point", tone: "gray" };
  const detail = source.title || (source.ad_id ? `Ad ${source.ad_id}` : source.ref || "");
  return (
    <Badge tone={item.tone} className="max-w-full">
      <i className={`ti ${item.icon} mr-1 text-xs`} aria-hidden="true" />
      <span className={full ? "whitespace-normal break-words" : "truncate"} title={detail}>{item.label}{detail ? `: ${detail}` : ""}</span>
    </Badge>
  );
}

export function StatusBadge({ status }) {
  const item = STATUS[status] || STATUS.collecting;
  return <Badge tone={item.tone}>{item.label}</Badge>;
}
