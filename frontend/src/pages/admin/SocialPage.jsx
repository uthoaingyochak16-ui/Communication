import { useCallback, useEffect, useRef, useState } from "react";
import { Navigate, useSearchParams } from "react-router-dom";
import { getAutoMessages, getSocialCounts, setAutoMessages } from "../../api/social.js";
import { SectionTabs } from "../../components/SectionHeader.jsx";
import usePermissions from "../../hooks/usePermissions.js";
import { useHideMobileBars, useHideMobileBarsOnScroll } from "../../components/MobileBars.js";
import SocialBlockedTab from "./social/SocialBlockedTab.jsx";
import SocialCommentsTab from "./social/SocialCommentsTab.jsx";
import SocialInboxTab from "./social/SocialInboxTab.jsx";
import PhoneTabBar from "../../components/PhoneTabBar.jsx";
import SocialLeadsTab from "./social/SocialLeadsTab.jsx";
import SocialNotifyTab from "./social/SocialNotifyTab.jsx";
import SocialPostsTab from "./social/SocialPostsTab.jsx";
import SocialPageInsightsTab from "./social/SocialPageInsightsTab.jsx";
import SocialPageToolsTab from "./social/SocialPageToolsTab.jsx";
import SocialReviewsTab from "./social/SocialReviewsTab.jsx";
import { OmniApprovalQueue, useOmniApprovalCount } from "./social/OmniInboxBits.jsx";
import { Switch } from "./social/leadParts.jsx";

// Social Inbox = every conversation with guests, in one place. How the AI behaves is set in AI এজেন্ট
// (contextual links below), never copied here.
// `count`: the live number on the tab (new / unread items), from GET /api/social/counts
const TABS = [
  { key: "inbox", label: "কথোপকথন", short: "কথোপকথন", count: "inbox", hint: "না-পড়া মেসেজ",
    description: "Messenger, Instagram ও WhatsApp-এর সব কথোপকথন — উত্তর, এসাইন, লিড ও অতিথির তথ্য।" },
  // Omni AI replies waiting for approval (shown only when Omni Agent is connected)
  { key: "approvals", label: "AI উত্তর অনুমোদন", short: "অনুমোদন", count: "approvals", hint: "AI উত্তর অনুমোদনের অপেক্ষায়", omni: true,
    description: "Omni AI যে উত্তরগুলো নিজে পাঠায়নি — দেখে পাঠান, বদলে পাঠান বা বাদ দিন। জরুরিগুলো আগে।" },
  { key: "posts", label: "পোস্ট", short: "পোস্ট", count: "posts", hint: "যে পোস্টে উত্তর না দেওয়া কমেন্ট আছে", perm: "social.comments",
    description: "সংযুক্ত সব Facebook Page, Instagram ও YouTube-এর পোস্ট / ভিডিও এক জায়গায় — কমেন্ট, রিপ্লাই, লাইক, দেখার হিসাব; সাজানো ও ফিল্টার।" },
  { key: "comments", label: "পোস্ট কমেন্ট", short: "কমেন্ট", count: "comments", hint: "নতুন কমেন্ট", perm: "social.comments",
    description: "Facebook Page ও Instagram পোস্টের কমেন্ট — উত্তর, লাইক, লুকানো ও মেসেজে যোগাযোগ।" },
  { key: "leads", label: "অতিথি লিড", short: "লিড", count: "leads", hint: "আজকের লিড", perm: "social.leads",
    description: "কথোপকথন থেকে পাওয়া লিড — যাচাই করে করণীয়তে পাঠান। পাঠানো বাকিগুলো উপরে।" },
  { key: "reviews", label: "রিভিউ", short: "রিভিউ", hint: "Facebook Page-এর সুপারিশ / রিভিউ", perm: "social.comments",
    description: "Facebook Page-এর সুপারিশ ও রিভিউ — পড়ুন, Page-এর নামে উত্তর দিন।" },
  { key: "page_insights", label: "পেজ ইনসাইট", short: "ইনসাইট", hint: "ফলোয়ার, রিচ, ভিউ",
    description: "প্রতিটি Facebook Page ও Instagram-এর ফলোয়ার, রিচ, ভিউ, এনগেজমেন্ট — দিনভিত্তিক।" },
  { key: "page_tools", label: "পেজ টুলস", short: "টুলস", hint: "লেবেল, চ্যাট বাটন, কমেন্ট ফিল্টার", perm: "social.manage",
    description: "কথোপকথনের লেবেল, চ্যাট শুরুর বাটন ও মেনু, কমেন্ট কী-ওয়ার্ড ফিল্টার।" },
  { key: "notify", label: "জানানোর তালিকা", short: "জানানো", count: "notify", hint: "পরে জানার অপেক্ষায় থাকা অতিথি",
    description: "যে অতিথিরা পরে জানতে চেয়েছেন — বিষয় অনুযায়ী আলাদা তালিকা। AI বা নিজে যোগ করুন, আপডেট এলে জানান, তারপর সম্পন্ন করুন।" },
  { key: "blocked", label: "ব্লক লিস্ট", short: "ব্লক", count: "blocked", hint: "ব্লক করা অতিথি",
    description: "যে অতিথিদের ব্লক করা হয়েছে — কেন, কখন ও কে করেছে; এখান থেকে ব্লক তুলে নেওয়া যায়।" },
];

export default function SocialPage({ currentUser }) {
  const [params, setParams] = useSearchParams();
  const { can } = usePermissions(currentUser);
  const [counts, setCounts] = useState({});
  const [inboxChannel, setInboxChannel] = useState("");
  const [inboxAccountId, setInboxAccountId] = useState("");
  const { count: omniApprovals, ready: omniOn } = useOmniApprovalCount();
  const tabs = TABS.filter((t) => (!t.perm || can(t.perm)) && (!t.omni || omniOn || params.get("tab") === t.key));
  // old links (?tab=ai, ?tab=automation) open the conversations
  // YouTube lives inside পোস্ট now (user, 19 Dec 2026: "sob post content ek jaigai") — old ?tab=youtube links land there
  const requested = params.get("tab") === "youtube" ? "posts" : params.get("tab");
  const postSource = params.get("tab") === "youtube" || params.get("src") === "youtube" ? "youtube" : "meta";
  const tab = tabs.some((t) => t.key === requested) ? requested : "inbox";
  const current = TABS.find((t) => t.key === tab);
  const activeId = params.get("c") ? Number(params.get("c")) : null;
  const go = (next) => setParams(next, { replace: false });
  const isAdmin = Boolean(currentUser?.is_super_admin || currentUser?.role === "admin");
  const canAssign = can("social.assign"); // who may give a guest to a communicator (Roles → ইনবক্স)
  const canManage = can("social.manage");
  const [autoOn, setAutoOn] = useState(null);
  const [autoBusy, setAutoBusy] = useState(false);
  const chatOpen = tab === "inbox" && Boolean(activeId);
  // phone: a long list scrolled down = the app bars slide away (user, 19 Dec 2026); scrolling up brings them back
  const listBoxRef = useRef(null);
  const listScrolledAway = useHideMobileBarsOnScroll(listBoxRef, !chatOpen);
  useHideMobileBars(chatOpen || listScrolledAway); // phone: a conversation open = whole screen, the app bars go away

  useEffect(() => {
    if (tab !== "inbox") {
      setInboxChannel("");
      setInboxAccountId("");
    }
  }, [tab]);

  // the one automatic-message switch for every conversation (a quick on / off; what it says is set in AI এজেন্ট)
  const loadAuto = useCallback(() => {
    getAutoMessages().then(({ data }) => setAutoOn(data.enabled)).catch(() => {});
  }, []);
  useEffect(() => {
    loadAuto();
    window.addEventListener("qf:social", loadAuto);
    return () => window.removeEventListener("qf:social", loadAuto);
  }, [loadAuto]);
  async function toggleAuto(next) {
    if (autoBusy) return;
    if (!window.confirm(next ? "AI এজেন্ট চালু করবেন? সব কথোপকথনে AI নিজে উত্তর দেবে। গত ২৪ ঘণ্টায় যাঁরা লিখে উত্তর পাননি, তাঁদেরও একে একে উত্তর যাবে।" : "AI এজেন্ট বন্ধ করবেন? কোনো স্বয়ংক্রিয় উত্তর যাবে না।")) return;
    setAutoBusy(true);
    try {
      const { data } = await setAutoMessages(next);
      setAutoOn(data.enabled);
    } finally {
      setAutoBusy(false);
    }
  }

  // live: refreshed on every Social Inbox change (realtime) and, as a fallback, every 30 seconds
  const loadCounts = useCallback(() => {
    // a failed / empty answer (server briefly unavailable) keeps the last numbers instead of breaking the page
    getSocialCounts().then(({ data }) => { if (data && typeof data === "object") setCounts(data); }).catch(() => {});
  }, []);
  useEffect(() => {
    loadCounts();
    const timer = setInterval(loadCounts, 30000);
    window.addEventListener("qf:social", loadCounts);
    window.addEventListener("qf:social-read-local", loadCounts);
    return () => {
      clearInterval(timer);
      window.removeEventListener("qf:social", loadCounts);
      window.removeEventListener("qf:social-read-local", loadCounts);
    };
  }, [loadCounts]);

  const tabItems = tabs.map((t) => ({
    ...t,
    count: t.count === "approvals" ? omniApprovals : t.count ? counts?.[t.count] || 0 : 0,
  }));
  const openTab = (key) => go(key === "inbox" && activeId ? { tab: "inbox", c: String(activeId) } : { tab: key });
  const selectInboxChannel = (next) => {
    setInboxChannel(next);
    setInboxAccountId("");
  };


  const full = ["inbox", "posts", "comments", "leads", "reviews", "blocked"].includes(tab); // edge to edge, no card and no blank space around (user, 22 Dec 2026)

  // Page / number setup now lives in Settings
  if (params.get("tab") === "setup") return <Navigate to="/admin/settings?open=social" replace />;
  return (
    <div className={`flex h-full min-h-[420px] w-full flex-col ${full ? "max-md:gap-1.5" : "gap-1.5"} max-md:-mx-2.5 max-md:-mt-2.5 max-md:h-[calc(100%+0.625rem)] max-md:w-auto sm:max-md:-mx-3 sm:max-md:-mt-3 sm:max-md:h-[calc(100%+0.75rem)]`}>
      {/* one slim row — the tabs and their settings — so the page itself gets the room. */}
      {!chatOpen && <PhoneTabBar label="ইনবক্সের অংশ" items={tabItems} value={tab} onChange={openTab} />}
      <header title={current.description}
        className="hidden flex-shrink-0 flex-wrap items-center justify-between gap-x-4 gap-y-1.5 border-b border-[#EAECF0] px-3 pb-1.5 pt-1.5 md:flex lg:px-4">
        <div className="hidden min-w-0 flex-1 md:block">
          <SectionTabs items={tabItems} value={tab} label="ইনবক্সের অংশ" variant="pill" onChange={openTab} />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {/* the inbox-wide switch is a manager's (social.manage); everyone else just sees whether it is on */}
          {autoOn !== null && !canManage && (
            <span className={`hidden items-center gap-1 rounded-lg border px-2 py-1 text-xs font-bold md:inline-flex ${autoOn ? "border-[#0E9384] bg-[#E6F7F5] text-[#0B6E63]" : "border-[#D0D5DD] bg-white text-[#667085]"}`}
              title="AI এজেন্ট (স্বয়ংক্রিয় উত্তর) — বদলাতে সোশ্যাল সেটআপের অনুমতি লাগবে">
              <i className={`ti ${autoOn ? "ti-robot" : "ti-robot-off"}`} aria-hidden="true" />AI এজেন্ট {autoOn ? "চালু" : "বন্ধ"}
            </span>
          )}
          {autoOn !== null && canManage && (
            <span className={`hidden items-center rounded-lg border px-2 py-0.5 md:inline-flex ${autoOn ? "border-[#0E9384] bg-[#E6F7F5]" : "border-[#D0D5DD] bg-white"}`}
              title="এক সুইচ: AI এজেন্ট চালু / বন্ধ। নাম-নম্বর চাওয়ার অটো-মেসেজ AI-এরই অংশ, আলাদা সুইচ নেই।">
              <Switch checked={autoOn} onChange={toggleAuto} label="AI এজেন্ট" />
            </span>
          )}
        </div>
      </header>
      <div ref={listBoxRef} className={`min-h-0 flex-1 ${full ? "bg-white" : "md:pb-1.5"} ${tab === "inbox" || tab === "posts" ? "" : `max-md:px-2.5 md:px-3 lg:px-4 ${full ? "md:pt-2" : ""}`}`}>
        {tab === "inbox" && <SocialInboxTab can={can} isAdmin={canAssign} meId={currentUser?.id} activeId={activeId}
          channel={inboxChannel} onChannelChange={selectInboxChannel} accountId={inboxAccountId} onAccountChange={setInboxAccountId}
          autoOn={autoOn} autoBusy={autoBusy} canManageAuto={canManage} onToggleAuto={toggleAuto}
          onSelect={(id) => go(id ? { tab: "inbox", c: String(id) } : { tab: "inbox" })} />}
        {tab === "posts" && <SocialPostsTab can={can} youtube={postSource === "youtube"} />}
        {tab === "comments" && <SocialCommentsTab can={can} onOpenPost={(c) => go({ tab: "posts", post: c.post_id, focus: c.comment_id })} />}
        {tab === "reviews" && <SocialReviewsTab />}
        {tab === "page_insights" && <SocialPageInsightsTab />}
        {tab === "page_tools" && <SocialPageToolsTab can={can} />}
        {tab === "notify" && <SocialNotifyTab can={can} onOpenChat={(id) => go({ tab: "inbox", c: String(id) })} />}
        {tab === "blocked" && <SocialBlockedTab can={can} onOpenChat={(id) => go({ tab: "inbox", c: String(id) })} />}
        {tab === "approvals" &&<div className="h-full overflow-y-auto"><OmniApprovalQueue onOpenChat={(id) => go({ tab: "inbox", c: String(id) })} /></div>}
        {tab === "leads" && (
          <SocialLeadsTab can={can} isAdmin={isAdmin} duplicates={counts?.duplicates || 0}
            onOpenChat={(id) => go({ tab: "inbox", c: String(id) })} />
        )}
      </div>
    </div>
  );
}
