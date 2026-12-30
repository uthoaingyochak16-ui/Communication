// AI এজেন্ট section: the side-nav groups shown under "AI এজেন্ট" in the main sidebar (pages/admin/AdminApp.jsx).
// Every group starts collapsed; only one is open at a time.
//
// Who owns what:
//  - Social Inbox (/admin/social) — every conversation with guests: messages, AI-reply approval, comments, leads,
//    Page / number connections. Nothing here manages conversations.
//  - AI এজেন্ট — how the AI behaves, what it knows, what it may do, and how well it does it.
//
// An item is one of
//   { tab }        → this app's AI pages        /admin/agent-actions?tab=…
//   { social }     → Social auto-reply settings  /admin/agent-actions?tab=social&s=…
//   { to }         → a page outside this section (e.g. Settings)
// `need`: which permission flag of the sidebar's `show` is required ("any": everyone in the section);
// `manage`: needs social setup rights; `aiSetup`: needs AI model/API setup rights.

export const AI_NAV = [
  {
    key: "assistant",
    group: "AI সহকারী",
    hint: "স্টাফের জন্য AI চ্যাট আর Hermes এজেন্ট",
    icon: "ti-message-chatbot",
    items: [
      { tab: "chat", label: "AI চ্যাট", icon: "ti-quantum-ai", need: "chat" },
      { tab: "hermes", label: "Hermes এজেন্ট", icon: "ti-sparkles", need: "superAdmin" },
      // reachable by link only (the menu keeps just the chat)
      { tab: "pending", label: "কাজের অনুমোদন", icon: "ti-clock-check", need: "own", hidden: true },
      { tab: "runs", label: "কাজের ইতিহাস", icon: "ti-list-check", need: "own", hidden: true },
    ],
  },
  {
    key: "autoreply",
    group: "অতিথিকে উত্তর",
    hint: "ইনবক্সে AI অতিথিকে কীভাবে উত্তর দেবে, কী পারবে, কী পারবে না",
    icon: "ti-robot",
    // `section`: a small label shown above the item that starts a new part of the list
    items: [
      { social: "general", label: "আচরণ ও মডেল", icon: "ti-adjustments-horizontal", need: "social", section: "উত্তর কেমন হবে" },
      { social: "messages", label: "রেডি উত্তর ও গোপনীয়তা", icon: "ti-message-2-check", need: "social" },
      { social: "restrictions", label: "নিষেধাজ্ঞা", icon: "ti-shield-lock", need: "social" },
      { social: "access", label: "অ্যাক্সেস কন্ট্রোল বোর্ড", icon: "ti-shield-check", need: "social", section: "অনুমতি ও অটোমেশন" },
      { social: "automation", label: "অটো-মেসেজ", icon: "ti-route", need: "social" },
      { social: "comments-ai", label: "কমেন্ট AI ও সাজেশন", icon: "ti-message-circle-bolt", need: "social" },
      { social: "review", label: "উত্তর যাচাই ও স্কোরকার্ড", icon: "ti-checklist", need: "social", section: "নজরদারি" },
      { social: "logs", label: "উত্তরের লগ", icon: "ti-history", need: "social" },
    ],
  },
  {
    key: "knowledge",
    group: "নলেজ বেস",
    hint: "AI যে তথ্য থেকে উত্তর দেয়: প্রশ্নোত্তর, শিট, ফাইল, প্রায়ই বদলানো মান",
    icon: "ti-books",
    items: [
      { social: "items", label: "প্রশ্নোত্তর", icon: "ti-messages", need: "kb" },
      { social: "sheets", label: "শিট", icon: "ti-table", need: "kb" },
      { social: "files", label: "ফাইল", icon: "ti-files", need: "social" },
      { social: "vars", label: "ভেরিয়েবল", icon: "ti-variable", need: "kb" },
      { social: "videos", label: "ভিডিও লাইব্রেরি", icon: "ti-brand-youtube", need: "kb" },
      { social: "builtin", label: "বিল্ট-ইন ডেটা", icon: "ti-database-star", need: "kb" },
      // reachable by links only (kept so old links work), not shown in the menu
      { social: "kb", label: "নলেজের অবস্থা", icon: "ti-gauge", need: "kb", hidden: true },
      { social: "programs", label: "প্রোগ্রাম (নিজে থেকে)", icon: "ti-calendar-event", need: "kb", hidden: true },
      { social: "audit", label: "পরিবর্তনের ইতিহাস", icon: "ti-history", need: "kb", hidden: true },
    ],
  },
  {
    key: "learning",
    group: "AI-কে শেখানো",
    hint: "AI যা জানে না তা শেখানো, স্থায়ী নির্দেশ ও স্কিল",
    icon: "ti-school",
    items: [
      { social: "teach", label: "নির্দেশ, নিয়ম ও স্কিল", icon: "ti-bulb", need: "kb" },
      { social: "learn", label: "উত্তর বাকি প্রশ্ন", icon: "ti-help-circle", need: "kb" },
      { social: "built", label: "AI-এর বানানো নলেজ", icon: "ti-wand", need: "kb" },
      { social: "topics", label: "AI-এর টপিক ডকুমেন্ট", icon: "ti-file-text", need: "kb" },
      { social: "training", label: "ট্রেন ডেটা", icon: "ti-database-export", need: "superAdmin" },
      // one page ("teach") holds these; the old addresses still open it on the right tab.
      // `under`: the menu item marked as current while one of these hidden pages is open
      { social: "rules", label: "স্থায়ী নির্দেশ", icon: "ti-pin", need: "kb", hidden: true, under: "teach" },
      { social: "lessons", label: "নিয়ম ও সঠিক উত্তর", icon: "ti-bulb", need: "kb", hidden: true, under: "teach" },
      { social: "skills", label: "স্কিল", icon: "ti-list-numbers", need: "kb", hidden: true, under: "teach" },
      { social: "memory", label: "মেমরি", icon: "ti-brain", need: "kb", hidden: true, under: "teach" },
      { social: "unanswered", label: "উত্তর জানে না এমন প্রশ্ন", icon: "ti-help-circle", need: "kb", hidden: true, under: "learn" },
      { social: "inbox", label: "ইনবক্স থেকে শেখা", icon: "ti-inbox", need: "social", hidden: true, under: "learn" },
      { social: "test", label: "AI পরীক্ষা ও উৎস", icon: "ti-flask", need: "kb", hidden: true },
    ],
  },
  {
    key: "setup",
    group: "মডেল ও কী",
    hint: "AI মডেল, API কী আর অর্থ মিলিয়ে খোঁজা (সেটিংসে)",
    icon: "ti-key",
    items: [
      { to: "/admin/settings?open=ai-model", label: "AI মডেল ও API কী", icon: "ti-cpu", need: "any", aiSetup: true },
      { to: "/admin/settings?open=ai-model#embedding", label: "অর্থ মিলিয়ে খোঁজা", icon: "ti-zoom-question", need: "any", aiSetup: true },
    ],
  },
];

/** The page the AI এজেন্ট menu opens first. */
export const AI_HOME = "/admin/agent-actions";

/** Older ?s= links: the Q&A list, data load and test chat now live in the knowledge pages. */
export const SOCIAL_ALIAS = { qa: "items", train: "test" };

/** Where an item leads. */
export function aiItemPath(it) {
  if (it.to) return it.to;
  if (it.tab) return `/admin/agent-actions?tab=${it.tab}`;
  if (it.social) return `/admin/agent-actions?tab=social&s=${it.social}`;
  return AI_HOME;
}

/** Whether the current location is this item's page. `defaultTab`: the agent-actions tab shown without ?tab=. */
export function aiItemActive(it, location, defaultTab) {
  if (it.to) return false;  // a page outside this section (Settings)
  const params = new URLSearchParams(location.search);
  if (it.tab || it.social) {
    if (location.pathname !== "/admin/agent-actions") return false;
    const tab = params.get("tab") || defaultTab;
    if (it.tab) return tab === it.tab;
    const s = params.get("s") || "general";
    return tab === "social" && (SOCIAL_ALIAS[s] || s) === it.social;
  }
  return location.pathname === aiItemPath(it);
}

function withSections(items) {
  let section = "";
  return items.map((it) => {
    if (it.section) section = it.section;
    return section ? { ...it, section } : it;
  });
}

/** The groups and items this person may see. */
export function visibleAiNav(show, includeHidden = false) {
  return AI_NAV.map((g) => ({
    ...g,
    // every item carries the `section` it falls under, so the label still shows when that section's first item is hidden
    items: withSections(g.items).filter((it) => (includeHidden || !it.hidden) && (!it.need || it.need === "any" || show[it.need]) && (!it.manage || show.manage)
      && (!it.aiSetup || show.aiSetup)),
  })).filter((g) => g.items.length);
}

/** Title and one-line description of every AI page, for the page headers. */
export function aiItemFor(location, defaultTab) {
  for (const g of AI_NAV) {
    const it = g.items.find((x) => aiItemActive(x, location, defaultTab));
    if (it) return { ...it, group: g.group, groupHint: g.hint };
  }
  return null;
}
