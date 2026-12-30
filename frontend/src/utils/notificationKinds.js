// What each kind of notification is: icon, colour and where it comes from.

export const KIND = {
  task_assigned: { icon: "ti-checklist", tone: "bg-[#EEF4FF] text-[#2554C7]", source: "করণীয়" },
  reminder: { icon: "ti-alarm", tone: "bg-[#FFFAEB] text-[#B54708]", source: "রিমাইন্ডার" },
  report_submitted: { icon: "ti-report", tone: "bg-[#F4F3FF] text-[#5925DC]", source: "দৈনিক রিপোর্ট" },
  report_feedback: { icon: "ti-message-check", tone: "bg-[#ECFDF3] text-[#027A48]", source: "রিপোর্টের মতামত" },
  join_request: { icon: "ti-user-plus", tone: "bg-[#FDF2FA] text-[#C11574]", source: "গ্রুপে যোগদানের অনুরোধ" },
  join_rejected: { icon: "ti-user-x", tone: "bg-[#FEF3F2] text-[#B42318]", source: "গ্রুপ" },
  new_account: { icon: "ti-user-plus", tone: "bg-[#FDF2FA] text-[#C11574]", source: "নতুন অ্যাকাউন্ট" },
  access_granted: { icon: "ti-key", tone: "bg-[#FFFAEB] text-[#B54708]", source: "অ্যাকসেস" },
  role_changed: { icon: "ti-shield", tone: "bg-[#F4F3FF] text-[#5925DC]", source: "রোল" },
  super_admin: { icon: "ti-shield-star", tone: "bg-[#F4F3FF] text-[#5925DC]", source: "সুপার এডমিন" },
  agent_action: { icon: "ti-sparkles", tone: "bg-[#EEF4FF] text-[#2554C7]", source: "AI এজেন্ট" },
  broadcast_message: { icon: "ti-speakerphone", tone: "bg-[#FFFAEB] text-[#B54708]", source: "নোটিশ বোর্ড" },
  chat_message: { icon: "ti-message-circle", tone: "bg-[#EEF4FF] text-[#2554C7]", source: "চ্যাট" },
  group_message: { icon: "ti-messages", tone: "bg-[#ECFDF3] text-[#027A48]", source: "গ্রুপ চ্যাট" },
  social_message: { icon: "ti-brand-messenger", tone: "bg-[#EEF4FF] text-[#2554C7]", source: "ইনবক্স" },
  social_comment: { icon: "ti-message-2", tone: "bg-[#FDF2FA] text-[#C11574]", source: "পোস্ট কমেন্ট" },
  social_assigned: { icon: "ti-user-check", tone: "bg-[#ECFDF3] text-[#027A48]", source: "ইনবক্স" },
};
// "who: what" messages — the text after the first colon is the main content
const SPEAKER_TYPES = new Set(["chat_message", "group_message", "social_message", "social_comment"]);
const DEFAULT_KIND = { icon: "ti-bell", tone: "bg-[#F2F4F7] text-[#475467]", source: "নোটিফিকেশন" };

export const kindOf = (type) => KIND[type] || DEFAULT_KIND;

// The most actionable part is often placed in quotation marks (task title,
// guest name, group name). Give cards a compact focus line without requiring
// every notification producer to supply a separate title field.
export function notificationFocus(type, message) {
  const text = String(message || "").replace(/\s+/g, " ").trim();
  // Chat notification text is stored as "sender: message" (or "sender —
  // group: message"). The message itself is the main content, not the prefix.
  if (SPEAKER_TYPES.has(type)) {
    const divider = text.indexOf(":");
    return divider >= 0 ? text.slice(divider + 1).trim() || text : text;
  }
  const quoted = [...text.matchAll(/[“"]([^”"]+)[”"]/g)].map((match) => match[1].trim()).filter(Boolean);
  if (quoted.length) return quoted.at(-1);
  return text.length > 100 ? `${text.slice(0, 97).trim()}…` : text;
}

export function notificationContext(type, message) {
  const text = String(message || "").replace(/\s+/g, " ").trim();
  if (!SPEAKER_TYPES.has(type)) return "";
  const divider = text.indexOf(":");
  return divider >= 0 ? text.slice(0, divider).trim() : "";
}

// the app section a link points to
const SECTIONS = [
  ["/admin/tasks", "করণীয়"], ["/admin/reports", "রিপোর্ট"], ["/admin/customers", "অতিথি"],
  ["/admin/users", "ইউজার"], ["/admin/directory", "ইউজার"], ["/admin/groups", "গ্রুপ"],
  ["/admin/events", "প্রোগ্রাম"], ["/admin/projects", "প্রোগ্রাম"], ["/admin/agent-actions", "AI এজেন্ট"],
  ["/admin/chat", "চ্যাট"], ["/admin/ai-chat", "চ্যাট"], ["/admin/followups", "ফলোআপ"], ["/admin/sheets", "শিট"], ["/admin/social", "ইনবক্স"],
];

export function sectionOf(url) {
  const path = String(url || "").split("?")[0];
  const hit = SECTIONS.find(([prefix]) => path === prefix || path.startsWith(`${prefix}/`));
  return hit ? hit[1] : "";
}

// where a click on a notification goes
const FALLBACK_ROUTES = {
  task_assigned: "/admin/tasks",
  report_submitted: "/admin/reports",
  report_feedback: "/admin/reports",
  report_auto: "/admin/reports",
  report_absent: "/admin/reports",
  report_edited: "/admin/reports",
  access_granted: "/admin/events",
  reminder: "/admin/tasks",
  agent_action: "/admin/agent-actions",
  broadcast_message: "/admin/chat",
};

export const notificationTarget = (n) => n.target_url || FALLBACK_ROUTES[n.type] || "/admin";
