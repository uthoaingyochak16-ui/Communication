import { Link, useLocation } from "react-router-dom";
import { useAdminPageTitleContext } from "./AdminPageTitleContext.jsx";
import NotificationBell from "./NotificationBell.jsx";
import AgentChatButton from "./AgentChatButton.jsx";
import useAppHistory from "../hooks/useAppHistory.js";

// Map of known path segments -> display label.
// Add a new entry here whenever you add a new top-level admin route.
const SEGMENT_LABELS = {
  admin: "ওভারভিউ",
  overview: "ওভারভিউ",
  events: "প্রোগ্রাম",
  projects: "প্রোগ্রাম",
  tasks: "করণীয়",
  "agent-actions": "AI এজেন্ট",
  notices: "নোটিশ বোর্ড",
  reports: "রিপোর্ট",
  sheets: "শিট",
  customers: "অতিথি",
  users: "ইউজার",
  settings: "সেটিংস",
  todo: "আজকের করণীয়",
  performance: "বাণীবাহক পারফরম্যান্স",
  "my-performance": "আমার পারফরম্যান্স",
  followups: "ফলোআপ",
  directory: "ইউজার",
  groups: "গ্রুপ",
  chat: "চ্যাট",
  social: "ইনবক্স",
  calls: "কল",
  roles: "অনুমতি",
  access: "অস্থায়ী অ্যাক্সেস",
  "super-admins": "সুপার এডমিন",
  "ai-analysis": "AI বিশ্লেষণ",
  "ai-chat": "চ্যাট",
  // AI এজেন্ট → Omni Agent pages (/admin/ai/...)
  ai: "AI এজেন্ট",
  comments: "কমেন্ট মডারেশনের নিয়ম",
  knowledge: "Omni ডকুমেন্ট (RAG)",
  "agent-setup": "এজেন্ট আচরণ ও টেস্ট",
  models: "মডেল ও সার্চ",
  specialist: "স্পেশালিস্ট এজেন্ট (Hermes)",
  review: "সিদ্ধান্ত রিভিউ",
  insights: "ইনসাইট",
  improve: "উন্নতির প্রস্তাব",
  analytics: "অ্যানালিটিক্স",
  channels: "চ্যানেল",
  "ai-keys": "AI কী",
  system: "সিস্টেম",
  setup: "Omni সংযোগ",
};

const SETTINGS_LABELS = {
  password: "অ্যাকাউন্ট ও প্রোফাইল",
  feedback: "ফিডব্যাক ও অভিযোগ",
  "login-appearance": "লগইন পেজের ছবি",
  "my-ai-key": "আমার AI কী",
  "my-sip": "আমার SIP নম্বর",
  call: "সরাসরি কল (SIP ট্রাঙ্ক)",
  "sip-numbers": "SIP নম্বর তালিকা",
  email: "ইমেইল কনফিগারেশন",
  whatsapp: "WhatsApp কনফিগারেশন",
  payment: "পেমেন্ট গেটওয়ে (SSLCommerz)",
  ai: "AI সেটআপ",
  banners: "ব্যানার",
  claude: "External Database Access",
  "guest-stages": "অতিথির স্টেজ",
  "google-sheets": "Google Sheets সংযোগ",
  "profile-fields": "প্রোফাইলের ঘর ও বাধ্যতামূলক তথ্য",
  "partner-api": "External Database Access",
  "super-admins": "সুপার এডমিন",
  "resource-usage": "Resource ব্যবহার",
  insights: "বিশ্লেষণ",
  "temp-access": "সাময়িক ডেটা অ্যাক্সেস",
};

const SEGMENT_PATHS = {
  admin: "/admin",
  overview: "/admin",
  projects: "/admin/events",
  sheets: "/admin/events?tab=sheets", // শিট is a tab of the Program section
  directory: "/admin/users",
  access: "/admin/settings?open=temp-access",
  "super-admins": "/admin/settings?open=super-admins",
};

const PROJECT_TAB_LABELS = {
  fields: "ফর্ম ফিল্ড",
  registrations: "রেজিস্ট্রেশন",
  settings: "সেটিংস",
};

// Segments that are dynamic ids (uuid/number) and shouldn't be shown as raw text.
function isDynamicSegment(seg) {
  return /^[0-9a-fA-F-]{8,}$/.test(seg) || /^\d+$/.test(seg);
}
/**
 * Breadcrumb / page-path bar.
 * Place ONCE in the shared admin layout (e.g. AdminApp.jsx), above <Routes>,
 * so it renders on every page and updates itself on navigation.
 *
 * Optional: pass `dynamicLabel` when a page wants its :id segment to show
 * a real name instead of "Details" (e.g. CustomerDetailPage can render
 * <Breadcrumb dynamicLabel={customer?.full_name} /> — but this component
 * also works with zero props out of the box.
 */
export default function Breadcrumb({ dynamicLabel, showAiWidget = false }) {
  const location = useLocation();
  const titleContext = useAdminPageTitleContext();
  const { canGoBack, canGoForward, goBack, goForward } = useAppHistory();
  const segments = location.pathname.split("/").filter(Boolean);
  const rest = segments[0] === "admin" ? segments.slice(1) : segments;
  const lastSegment = rest[rest.length - 1];
  const titleSegment = isDynamicSegment(lastSegment) ? rest[rest.length - 2] : lastSegment;
  const titleOverride = titleContext?.pageTitle?.pathname === location.pathname
    ? titleContext.pageTitle.title
    : null;
  const routeTitle = rest.length
    ? (isDynamicSegment(lastSegment) ? dynamicLabel : null) || SEGMENT_LABELS[titleSegment] || "বিস্তারিত"
    : SEGMENT_LABELS.admin;
  const settingsTitle = location.pathname === "/admin/settings"
    ? SETTINGS_LABELS[new URLSearchParams(location.search).get("open")]
    : null;
  const projectTabTitle = location.pathname.startsWith("/admin/projects/")
    ? PROJECT_TAB_LABELS[new URLSearchParams(location.search).get("tab")]
    : null;
  const breadcrumbs = [];
  if (!rest.length) {
    breadcrumbs.push({ label: routeTitle });
  } else {
    if (SEGMENT_LABELS[rest[0]] !== SEGMENT_LABELS.admin) breadcrumbs.push({ label: "হোম", href: "/admin" });
    let path = "/admin";
    rest.forEach((seg, index) => {
      path += `/${seg}`;
      const dynamic = isDynamicSegment(seg);
      breadcrumbs.push({
        label: dynamic
          ? (index === rest.length - 1 ? titleOverride || dynamicLabel : null) || "বিস্তারিত"
          : SEGMENT_LABELS[seg] || seg,
        href: SEGMENT_PATHS[seg] || path,
      });
    });
  }
  if (settingsTitle) {
    breadcrumbs.push({ label: settingsTitle });
  } else if (projectTabTitle) {
    breadcrumbs.push({ label: projectTabTitle });
  } else if (titleOverride && !isDynamicSegment(lastSegment) && titleOverride !== routeTitle) {
    breadcrumbs.push({ label: titleOverride });
  }

  return (
    <div className="qf-topbar hidden h-11 flex-none items-center gap-2 border-b border-[#E9EDF2] bg-white px-2 text-[#101828] md:flex md:gap-2.5 md:px-3">
      <div className="flex flex-none items-center gap-1">
        <button
          type="button"
          onClick={goBack}
          disabled={!canGoBack}
          className="flex h-9 w-9 items-center justify-center rounded-md text-[#2554C7] transition-colors hover:bg-[#EEF4FF] hover:text-[#173B7A] disabled:cursor-not-allowed disabled:text-[#D0D5DD] disabled:hover:bg-transparent"
          aria-label="পেছনে যান"
          title="আগের পাতা (Alt + ←)"
        >
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.8" className="h-5 w-5" aria-hidden="true">
            <path d="M15 10H5.5M9 6.5 5.5 10 9 13.5" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </button>
        <button
          type="button"
          onClick={goForward}
          disabled={!canGoForward}
          className="flex h-9 w-9 items-center justify-center rounded-md text-[#2554C7] transition-colors hover:bg-[#EEF4FF] hover:text-[#173B7A] disabled:cursor-not-allowed disabled:text-[#D0D5DD] disabled:hover:bg-transparent"
          aria-label="সামনে যান"
          title="পরের পাতা (Alt + →)"
        >
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.8" className="h-5 w-5" aria-hidden="true">
            <path d="M5 10h9.5M11 6.5l3.5 3.5-3.5 3.5" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </button>
      </div>

      <nav aria-label="পাতার অবস্থান" className="flex min-w-0 flex-1 items-center gap-1 overflow-x-auto whitespace-nowrap px-3 text-sm">
        {breadcrumbs.map((crumb, index) => (
          <span key={`${crumb.label}-${index}`} className="flex min-w-0 flex-none items-center gap-1.5">
            {index > 0 && <span className="text-[#98A2B3]" aria-hidden="true">›</span>}
            {index === breadcrumbs.length - 1 ? (
              <span className="max-w-[32vw] truncate font-bold text-[#101828]" aria-current="page">{crumb.label}</span>
            ) : (
              <Link to={crumb.href} className="shrink-0 font-semibold text-[#667085] hover:text-[#2554C7]">{crumb.label}</Link>
            )}
          </span>
        ))}
      </nav>

      <div className="flex flex-none items-center gap-1.5">
        {showAiWidget && <AgentChatButton />}
        <NotificationBell placement="topbar" />
      </div>
    </div>
  );
}

export function MobilePageTitle() {
  const location = useLocation();
  const titleContext = useAdminPageTitleContext();
  const segments = location.pathname.split("/").filter(Boolean);
  const rest = segments[0] === "admin" ? segments.slice(1) : segments;
  const lastSegment = rest[rest.length - 1];
  const titleSegment = isDynamicSegment(lastSegment) ? rest[rest.length - 2] : lastSegment;
  const titleOverride = titleContext?.pageTitle?.pathname === location.pathname
    ? titleContext.pageTitle.title
    : null;
  const routeTitle = rest.length
    ? SEGMENT_LABELS[titleSegment] || "বিস্তারিত"
    : SEGMENT_LABELS.admin;
  const settingsTitle = location.pathname === "/admin/settings"
    ? SETTINGS_LABELS[new URLSearchParams(location.search).get("open")]
    : null;
  const projectTabTitle = location.pathname.startsWith("/admin/projects/")
    ? PROJECT_TAB_LABELS[new URLSearchParams(location.search).get("tab")]
    : null;
  const title = settingsTitle || projectTabTitle || titleOverride || routeTitle;

  return <span className="block truncate" aria-current="page">{title}</span>;
}
