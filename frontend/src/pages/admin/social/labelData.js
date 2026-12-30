import { useCallback, useEffect, useState } from "react";
import { listSocialLabels } from "../../../api/social.js";

// Conversation labels (like Meta Business Suite): team-wide names put on a conversation, then the inbox is filtered by them.
export const LABEL_TONES = {
  blue: "bg-[#EEF4FF] text-[#17368F] border-[#C7D7FE]",
  green: "bg-[#ECFDF3] text-[#067647] border-[#ABEFC6]",
  orange: "bg-[#FFF6E5] text-[#B54708] border-[#FEDF89]",
  red: "bg-[#FEF3F2] text-[#B42318] border-[#FECDCA]",
  purple: "bg-[#F4F3FF] text-[#5925DC] border-[#D9D6FE]",
  pink: "bg-[#FDF2FA] text-[#C11574] border-[#FCCEEE]",
  teal: "bg-[#E6F7F5] text-[#0B6E63] border-[#99E3DA]",
  gray: "bg-[#F2F4F7] text-[#475467] border-[#D0D5DD]",
};
export const LABEL_DOT = {
  blue: "bg-[#2554C7]", green: "bg-[#12B76A]", orange: "bg-[#F79009]", red: "bg-[#F04438]",
  purple: "bg-[#7A5AF8]", pink: "bg-[#EE46BC]", teal: "bg-[#0E9384]", gray: "bg-[#98A2B3]",
};

/** The team's label list, kept fresh on every Social Inbox change. */
export function useSocialLabels() {
  const [labels, setLabels] = useState([]);
  const load = useCallback(() => {
    listSocialLabels().then(({ data }) => setLabels(data?.labels || [])).catch(() => {});
  }, []);
  useEffect(() => {
    load();
    window.addEventListener("qf:social-labels", load);
    return () => window.removeEventListener("qf:social-labels", load);
  }, [load]);
  return { labels, reload: load };
}
