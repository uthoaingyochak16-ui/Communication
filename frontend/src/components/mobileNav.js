// Shared list of sections for the phone Home grid (same rules as the sidebar).
// `app` = the section's icon (components/AppIcon.jsx); `tone` = [soft background, icon colour] —
// every section gets its own colour so the grid can be scanned at a glance.
export const TONES = {
  overview: ["#EEF0FF", "#4F5BD5"],
  performance: ["#F3EEFF", "#7B3FD1"],
  task: ["#EAF2FF", "#2456C8"],
  guest: ["#E8F8F3", "#0F8A6B"],
  followup: ["#E6F7EE", "#16915A"],
  program: ["#FFF1E8", "#D2531A"],
  chat: ["#EAF3FF", "#2F7BD9"],
  social: ["#FDEBF1", "#D6336C"],
  report: ["#FFF3E2", "#C26A0A"],
  sheet: ["#E7F7EC", "#1E8A47"],
  group: ["#E4F8F8", "#0E8F9A"],
  user: ["#EEF1F6", "#3A4560"],
  ai: ["#FBEAF8", "#B0309E"],
  notice: ["#FDEBEC", "#D43D4A"],
  permission: ["#ECEEFC", "#4350B8"],
  settings: ["#EFF1F6", "#4A5468"],
};

export function mobileSections({ can, isSuperAdmin, isAdmin }) {
  const canEvents = can("events.view") || can("events.create");
  const s = (to, label, app, tone, extra = {}) => ({ to, label, app, tone: TONES[tone], ...extra });
  return [
    ...(can("dashboard.view") ? [s("/admin/overview", "ওভারভিউ", "overview", "overview")] : []),
    ...(can("tasks.view") ? [s("/admin/tasks", "করণীয়", "task", "task")] : []),
    ...(can("guests.view") ? [s("/admin/customers", "অতিথি", "guest-profile", "guest")] : []),
    ...(can("followups.view") ? [s("/admin/followups", "ফলোআপ", "followup", "followup")] : []),
    ...(canEvents || can("sheets.view") ? [s("/admin/events", "প্রোগ্রাম", "program", "program")] : []),
    ...(can("chat.use") ? [s("/admin/chat", "চ্যাট", "chat", "chat", { key: "chat" })] : []),
    ...(can("social.view") ? [s("/admin/social", "ইনবক্স", "social-inbox", "social", { key: "social" })] : []),
    ...(can("reports.view") ? [s("/admin/reports", "রিপোর্ট", "report", "report")] : []),
    ...(can("calls.make") || can("calls.recordings") || can("calls.billing") ? [{ to: "/admin/calls", label: "কল", app: "calls", ti: "ti-phone-call", tone: ["#ECFDF3", "#027A48"] }] : []),
    ...(!can("dashboard.view") && can("performance.view") ? [s("/admin/performance", "ওভারভিউ", "overview", "overview")] : []),
    ...(!can("dashboard.view") && can("performance.own") && !can("performance.view") ? [s("/admin/my-performance", "ওভারভিউ", "overview", "overview")] : []),
    ...(isAdmin && (can("groups.view") || can("user_list.view")) ? [s("/admin/groups", "গ্রুপ", "group", "group")] : []),
    ...(can("user_list.view") ? [s("/admin/users", "ইউজার", "user-profile", "user")] : []),
    ...(can("ai.access") || can("ai.setup") ? [s("/admin/agent-actions?tab=chat", "AI এজেন্ট", "ai-agent", "ai")] : []),
    ...(isSuperAdmin ? [s("/admin/roles", "অনুমতি", "permission", "permission")] : []),
    ...(can("settings.view") ? [s("/admin/settings", "সেটিংস", "settings", "settings")] : []),
  ];
}
