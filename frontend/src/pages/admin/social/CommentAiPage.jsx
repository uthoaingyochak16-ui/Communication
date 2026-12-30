import { useEffect, useState } from "react";
import { listSocialAccounts } from "../../../api/social.js";
import { AiSettingsDialog } from "./PostComposer.jsx";

// AI এজেন্ট → সোশ্যাল অটো-রিপ্লাই → কমেন্ট AI ও রিপ্লাই সাজেশন: the same settings as Social Inbox → পোস্ট → AI,
// as a page of their own so everything the AI does is set up in one section.
export function CommentAiPage({ canManage }) {
  const [channels, setChannels] = useState(null);
  useEffect(() => {
    listSocialAccounts()
      .then(({ data }) => setChannels((data || []).filter((a) => a.channel !== "whatsapp")
        .map((a) => ({ id: a.id, name: a.name, platform: a.channel === "instagram" ? "instagram" : "facebook" }))))
      .catch(() => setChannels([]));
  }, []);
  if (!channels) return <p className="py-8 text-center text-sm text-[#667085]">লোড হচ্ছে…</p>;
  return <AiSettingsDialog inline channels={channels} canManage={canManage} onClose={() => {}} onSaved={() => {}} />;
}
