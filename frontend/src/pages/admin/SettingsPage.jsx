import { useBackTo } from "../../hooks/useAppHistory.js";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  API_BASE,
  changeOwnPassword,
  listSettings,
  replaceSettings,
  saveLoginImageUrl,
  sendTestEmail,
  testPaymentGateway,
  uploadLoginImage,
  uploadOwnProfileImage,
} from "../../api/guest.js";
import { useAutosave } from "../../hooks/useAutosave.js";
import {
  DEFAULT_PANEL_IMAGE,
  LEGACY_DEFAULT_PANEL_IMAGE_URLS,
} from "../../utils/loginAppearance.js";
import { reloadPage } from "../../utils/reload.js";
import { useRealtimeRefresh } from "../../realtime/RealtimeContext.jsx";
import PasswordInput from "../../components/PasswordInput.jsx";
import ContactInput from "../../components/ContactInput.jsx";
import { EMAIL_HINT, isValidEmail } from "../../utils/contactValidation.js";
import ImageCropModal from "../../components/ImageCropModal.jsx";
import { Navigate, useSearchParams } from "react-router-dom";
import usePermissions from "../../hooks/usePermissions.js";
import SuperAdminsPage from "./SuperAdminsPage.jsx";
import { ThemeChoice } from "../../components/ThemeToggle.jsx";
import AccessGrantsPage from "./AccessGrantsPage.jsx";
import CallProvidersSection from "./settings/CallProvidersSection.jsx";
import MyAiKeySection from "./settings/MyAiKeySection.jsx";
import MySipSection from "./settings/MySipSection.jsx";
import DocsSection from "./settings/DocsSection.jsx";
import SipNumbersSection from "./settings/SipNumbersSection.jsx";
import UserFieldsSection from "./settings/UserFieldsSection.jsx";
import GuestStagesSection from "./settings/GuestStagesSection.jsx";
import DailyReportSection from "./settings/DailyReportSection.jsx";
import ReminderAutomationSection from "./settings/ReminderAutomationSection.jsx";
import GoogleSheetsSection from "./settings/GoogleSheetsSection.jsx";
import BannersSection from "./settings/BannersSection.jsx";
import ApiMcpSection from "./settings/ApiMcpSection.jsx";
import FeedbackSection from "./settings/FeedbackSection.jsx";
import ResourceUsageSection from "./settings/ResourceUsageSection.jsx";
import DataCompressionSection from "./settings/DataCompressionSection.jsx";
import lazyPage from "../../utils/lazyPage.js";
import AiModelPage from "./ai/AiModelPage.jsx";
import SocialSetupSection from "./social/SocialSetupSection.jsx";
import { Section as AiSection, Toggle as AiToggle } from "./social/AiBits.jsx";


const EMAIL_FIELDS = [
  { key: "email_smtp_host", label: "SMTP Host", display: "SMTP হোস্ট", is_secret: false },
  { key: "email_smtp_port", label: "SMTP Port", display: "SMTP পোর্ট", is_secret: false },
  { key: "email_smtp_user", label: "SMTP User", display: "SMTP ইউজার (Gmail হলে পুরো Gmail ঠিকানা, যেমন name@gmail.com)", is_secret: false },
  { key: "email_smtp_password", label: "SMTP Password", display: "SMTP পাসওয়ার্ড (Gmail হলে 16 অক্ষরের App Password)", is_secret: true },
  { key: "email_from_name", label: "Sender Name", display: "প্রেরকের নাম", is_secret: false },
  { key: "email_from_address", label: "Sender Email (optional — SMTP User না হলে)", display: "প্রেরকের ইমেইল (ঐচ্ছিক — SMTP ইউজার থেকে আলাদা হলে)", is_secret: false, email: true },
];

const WHATSAPP_FIELDS = [
  { key: "whatsapp_api_key", label: "API Key", display: "API কী", is_secret: true },
  { key: "whatsapp_instance_id", label: "Instance ID", display: "ইনস্ট্যান্স আইডি", is_secret: false },
  { key: "whatsapp_webhook_url", label: "Webhook URL", display: "ওয়েবহুক URL", is_secret: false },
];

const PAYMENT_FIELDS = [
  { key: "sslcommerz_store_id", label: "SSLCommerz Store ID", display: "SSLCommerz স্টোর আইডি", is_secret: false },
  { key: "sslcommerz_store_password", label: "SSLCommerz Store Password", display: "SSLCommerz স্টোর পাসওয়ার্ড", is_secret: true },
  { key: "sslcommerz_is_sandbox", label: "Sandbox Mode (true / false)", display: "স্যান্ডবক্স মোড (true / false)", is_secret: false, defaultValue: "true" },
  { key: "payment_callback_base_url", label: "Website URL for payment return (optional, e.g. https://crm.quantummethod.org.bd — empty = auto-detect)", display: "পেমেন্ট শেষে ফেরার ওয়েবসাইট URL (ঐচ্ছিক, যেমন https://crm.quantummethod.org.bd — খালি রাখলে নিজে থেকে শনাক্ত হবে)", is_secret: false },
];

// icon = Tabler icon, tone = [soft background, icon colour]
// বিশ্লেষণ is big (charts): loaded only when its section opens
const InsightsPage = lazyPage(() => import("./InsightsPage.jsx"));

const SETTINGS_OPTIONS = [
  { id: "password", title: "অ্যাকাউন্ট ও প্রোফাইল", desc: "প্রোফাইলের তথ্য, ছবি ও পাসওয়ার্ড আপডেট করুন", icon: "ti-user-circle", tone: ["#EFF6FF", "#1D4ED8"], adminOnly: false },
  { id: "appearance", title: "চেহারা (লাইট / ডার্ক)", desc: "লাইট মোড নাকি ডার্ক মোড — শুধু এই ব্রাউজারে (শুরুতে লাইট)", icon: "ti-moon", tone: ["#F4F3FF", "#5925DC"], adminOnly: false },
  { id: "my-ai-key", title: "আমার AI কী", desc: "AI চ্যাট নিজের API কী দিয়ে চালান, অথবা সুপার এডমিনের দেওয়া কী দিয়ে — Claude, ChatGPT, Gemini…", icon: "ti-key", tone: ["#EEF4FF", "#2554C7"], adminOnly: false },
  { id: "my-sip", title: "আমার SIP নম্বর", desc: "আপনার SIP নম্বর (এক্সটেনশন) দেখুন — এডমিন সেট করে দেন; এই নম্বর দিয়ে সফটওয়্যার থেকে কল করবেন; কল ফরওয়ার্ড ও রিংটোন", icon: "ti-headset", tone: ["#ECFDF5", "#047857"], permission: "calls.make" },
  { id: "insights", title: "বিশ্লেষণ", desc: "ফানেল, লিডের উৎস, লিড স্কোর, টিমের কাজ, প্রোগ্রামের পূর্বাভাস, জেলা, অতিথির প্রশ্ন ও মনোভাব, ডুপ্লিকেট, সেগমেন্ট, মতামত (NPS)", icon: "ti-chart-histogram", tone: ["#EEF4FF", "#3538CD"], permission: "insights.view" },
  { id: "feedback", title: "ফিডব্যাক ও অভিযোগ", desc: "Software-এর সমস্যা জানান, উন্নয়নের পরামর্শ দিন এবং Super Admin-এর উত্তর দেখুন", icon: "ti-message-report", tone: ["#FFF7ED", "#C2410C"], adminOnly: false, requiresGroup: true },
  { id: "docs", title: "সফটওয়্যার ডকুমেন্টেশন", desc: "কোথায় কী আছে, কোন feature কীভাবে কাজ করে, কী করতে কী লাগবে — পুরো গাইড", icon: "ti-book-2", tone: ["#EEF4FF", "#2554C7"], adminOnly: false, requiresGroup: true },
  { id: "social", title: "সোশ্যাল প্ল্যাটফর্ম সংযোগ", desc: "Facebook Page, Instagram, WhatsApp নম্বর ও Telegram bot যুক্ত করা, Meta credentials ও webhook", icon: "ti-brand-meta", tone: ["#EFF8FF", "#175CD3"], permission: "social.setup" },
  { id: "email", title: "ইমেইল কনফিগারেশন", desc: "SMTP হোস্ট, পোর্ট, ইউজার ও পাসওয়ার্ড সেটআপ", icon: "ti-mail-cog", tone: ["#F0F9FF", "#0369A1"], adminOnly: true },
  { id: "sip-numbers", title: "SIP নম্বর তালিকা", desc: "কাকে কোন SIP নম্বর (এক্সটেনশন) দেওয়া হবে — নতুন, চালু / বন্ধ, সম্পাদনা; সুপার এডমিন: SIP ট্রাঙ্ক ও PBX সার্ভার সেটআপ", icon: "ti-list-numbers", tone: ["#F0FDF4", "#15803D"], anyPermission: ["calls.view_numbers", "calls.manage_providers"] },
  { id: "payment", title: "পেমেন্ট গেটওয়ে (SSLCommerz)", desc: "প্রোগ্রাম রেজিস্ট্রেশনের পেমেন্টের জন্য SSLCommerz স্টোর আইডি ও পাসওয়ার্ড সেটআপ", icon: "ti-credit-card", tone: ["#FFF7ED", "#C2410C"], adminOnly: true },
  { id: "ai-model", title: "AI মডেল ও API কী", desc: "Claude, ChatGPT, Gemini… API কী, প্রধান / ব্যাকআপ, AI চ্যাট কে ব্যবহার করবে, AI কোন ডেটা ব্যবহার করবে", icon: "ti-key", tone: ["#EEF4FF", "#2554C7"], anyPermission: ["ai.setup", "settings.manage"] },
  { id: "google-sheets", title: "Google Sheets সংযোগ", desc: "AI এজেন্ট দিয়ে Google Sheet পড়া, software-এর ডেটা থেকে sheet বানানো ও সম্পাদনা", icon: "ti-file-spreadsheet", tone: ["#ECFDF3", "#067647"], adminOnly: true },
  { id: "partner-api", title: "External Database Access", desc: "Claude AI সংযোগ, আর অন্য সফটওয়্যার/পার্টনারকে নিয়ন্ত্রিত ডেটা API / MCP অ্যাক্সেস", icon: "ti-plug-connected", tone: ["#F4F3FF", "#5925DC"], anyPermission: ["claude.connect", "api_keys.manage"] },
  { id: "guest-stages", title: "অতিথির স্টেজ", desc: "অতিথির স্টেজ তালিকা — যোগ, সরানো ও ক্রম বদলানো", icon: "ti-stairs-up", tone: ["#F0FDFA", "#0F766E"], stageEditor: true },
  { id: "daily-report", title: "দৈনিক রিপোর্ট", desc: "রিপোর্ট জমা না দিলে রিমাইন্ডার নোটিফিকেশন (সময়, ছুটির দিন, গ্রুপ এডমিনকে তালিকা), স্বয়ংক্রিয় জমা/অনুপস্থিত ও রিমাইন্ডার/অটোমেশন; রিপোর্ট ফর্মের ঘর", icon: "ti-report-analytics", tone: ["#EEF2FF", "#4338CA"], permission: "reports.manage_fields" },
  { id: "reminders", title: "রিমাইন্ডার ও অটোমেশন", desc: "একবার, প্রতিদিন, সাপ্তাহিক বা event condition-এ internal notification, task বা chat action", icon: "ti-alarm", tone: ["#FFF7ED", "#C2410C"], requiresGroup: true },
  { id: "profile-fields", title: "প্রোফাইলের ঘর ও বাধ্যতামূলক তথ্য", desc: "সব ইউজারের প্রোফাইলে NID, জন্মনিবন্ধন, পাসপোর্টসহ নতুন ঘর যোগ করুন এবং কোনটি বাধ্যতামূলক হবে ঠিক করুন", icon: "ti-forms", tone: ["#F1F5F9", "#334155"], superAdminOnly: true },
  { id: "banners", title: "ব্যানার", desc: "সামনের পাতার ব্যানার — তৈরি নকশা, ব্যাকগ্রাউন্ড টেমপ্লেট, ছবি ও স্বয়ংক্রিয় পরামর্শ", icon: "ti-slideshow", tone: ["#FFF1F2", "#E11D48"], permission: "banners.manage" },
  { id: "login-appearance", title: "লগইন পেজের ছবি", desc: "লগইন কার্ডের ছবি পরিবর্তন করুন", icon: "ti-photo-scan", tone: ["#FDF2F8", "#BE185D"], superAdminOnly: true },
  { id: "super-admins", title: "সুপার এডমিন", desc: "একাধিক সুপার এডমিন রাখুন বা রোল হস্তান্তর করুন", icon: "ti-crown", tone: ["#FFFBEB", "#B45309"], superAdminOnly: true },
  { id: "temp-access", title: "সাময়িক ডেটা অ্যাক্সেস", desc: "নির্দিষ্ট সময়ের জন্য মূল ডেটাবেস বা অন্য গ্রুপের ডেটা অ্যাক্সেস দিন", icon: "ti-clock-shield", tone: ["#FEF3F2", "#B42318"], superAdminOnly: true },
  { id: "data-compression", title: "ডেটা কমপ্রেশন", desc: "চ্যাটের লেখা, পুরোনো ফাইল ও বড় ছবি ছোট করে রাখা — জায়গা বাঁচে, লিংক একই থাকে", icon: "ti-file-zip", tone: ["#F0FDFA", "#0F766E"], superAdminOnly: true },
  { id: "resource-usage", title: "Resource ব্যবহার", desc: "Feature অনুযায়ী storage ও backend CPU time, AI টোকেন (token) ব্যবহার দেখুন", icon: "ti-chart-donut-3", tone: ["#ECFDF3", "#067647"], superAdminOnly: true },
];

const AI_SETTING_DEFS = [
  { key: "ai_access_customers", label: "Guest Profile Access", value: "false", is_secret: false },
  { key: "ai_access_tasks", label: "Tasks Access", value: "false", is_secret: false },
  { key: "ai_access_reports", label: "Reports Access", value: "false", is_secret: false },
  { key: "ai_access_registrations", label: "Registrations Access", value: "false", is_secret: false },
];

const AI_RESOURCE_OPTIONS = [
  { key: "ai_access_customers", title: "অতিথির প্রোফাইল", desc: "AI অতিথির প্রোফাইলের তথ্য নিয়ে পরামর্শ দিতে পারবে।" },
  { key: "ai_access_tasks", title: "করণীয়", desc: "AI করণীয়ের সারাংশ ও ফলোআপের তথ্য ব্যবহার করতে পারবে।" },
  { key: "ai_access_reports", title: "রিপোর্ট", desc: "AI রিপোর্ট-সংক্রান্ত তথ্য নিয়ে সাহায্য করতে পারবে।" },
  { key: "ai_access_registrations", title: "রেজিস্ট্রেশন", desc: "AI রেজিস্ট্রেশনের তথ্য নিয়ে উত্তর দিতে পারবে।" },
];

export default function SettingsPage({ currentUser, onLoggedOut }) {
  const [params, setParams] = useSearchParams();
  const { can } = usePermissions(currentUser);
  const isUngroupedNewUser = Boolean(
    !currentUser?.is_super_admin &&
    currentUser?.role === "new_user" &&
    !currentUser?.memberships?.length,
  );
  // system sections (email, payment, AI, Google Sheets) need "settings.manage";
  // the call providers and the stage list each have their own permission
  const isAdmin = can("settings.manage");
  const canEditStages = can("stages.manage");
  // the open sub-section lives in the URL (?open=…) so Back / Forward move between
  // the Settings list and a section exactly like between pages
  const activeSetting = params.get("open") || null;
  const setActiveSetting = (id) => setParams(id ? { open: id } : {});
  const visibleOptions = SETTINGS_OPTIONS.filter(
    (o) =>
      (!o.adminOnly || isAdmin) &&
      (!o.superAdminOnly || currentUser?.is_super_admin) &&
      (!o.permission || can(o.permission)) &&
      (!o.anyPermission || o.anyPermission.some((perm) => can(perm))) &&
      (!o.stageEditor || canEditStages) &&
      (!o.requiresGroup || !isUngroupedNewUser) &&
      (!o.hideIf || !can(o.hideIf)), // e.g. the trunk page already holds the SIP list
  );

  // search box on the Settings list (user, 15 Dec 2026): every word must be in the title, description or id
  const [query, setQuery] = useState("");
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const foundOptions = words.length
    ? visibleOptions.filter((o) => {
      const text = `${o.title} ${o.desc} ${o.id.replace(/-/g, " ")}`.toLowerCase();
      return words.every((w) => text.includes(w));
    })
    : visibleOptions;

  const backTo = useBackTo();
  const handleBack = () => backTo("/admin/settings");
  useRealtimeRefresh(["app_settings"], () => {
    reloadPage({ settingsActiveSetting: activeSetting });
  });

  switch (activeSetting) {
    case "docs":
      return isUngroupedNewUser ? <Navigate to="/admin/settings" replace /> : <DocsSection onBack={handleBack} />;
    case "insights":
      return can("insights.view") ? (
        <div className="mx-auto max-w-7xl space-y-3 px-3 py-3">
          <button onClick={handleBack} className="back-button">সেটিংসে ফিরে যান</button>
          <InsightsPage currentUser={currentUser} />
        </div>
      ) : null;
    case "feedback":
      return isUngroupedNewUser ? <Navigate to="/admin/settings" replace /> : <FeedbackSection currentUser={currentUser} onBack={handleBack} />;
    case "appearance":
      return (
        <main className="mx-auto max-w-xl px-3 py-3">
          <button onClick={handleBack} className="back-button mb-4">সেটিংসে ফিরে যান</button>
          <section className="rounded-xl border border-[#E4E7EC] bg-white p-5">
            <h2 className="text-sm font-bold text-[#101828]">চেহারা</h2>
            <p className="mb-4 mt-1 text-xs text-[#667085]">বাছলেই বদলায়। শুরুতে সবসময় লাইট। প্রোফাইলের ছবিতে চাপলে যে কার্ড খোলে তার ☀ / ☾ বোতাম দিয়েও বদলানো যায়।</p>
            <ThemeChoice />
          </section>
        </main>
      );
    case "password":
      return <MyAccountSection onBack={handleBack} currentUser={currentUser} />;
    case "login-appearance":
      return <LoginAppearanceSection onBack={handleBack} onLoggedOut={onLoggedOut} />;
    case "call":
      return can("calls.manage_providers") ? <CallProvidersSection onBack={handleBack} /> : null;
    case "my-ai-key":
      return <MyAiKeySection onBack={handleBack} />;
    case "my-sip":
      return can("calls.make") ? <MySipSection onBack={handleBack} canSetTrunk={can("calls.manage_providers")} /> : null;
    case "sip-numbers":
      return can("calls.view_numbers") || can("calls.manage_providers") ? <SipNumbersSection onBack={handleBack} canPbx={can("calls.manage_providers")} /> : null;
    case "email":
      return (
        <CredentialFieldsSection
          title="ইমেইল কনফিগারেশন"
          category="email"
          fields={EMAIL_FIELDS}
          onBack={handleBack}
          onLoggedOut={onLoggedOut}
        />
      );
    case "whatsapp":
      return (
        <CredentialFieldsSection
          title="WhatsApp কনফিগারেশন"
          category="whatsapp"
          fields={WHATSAPP_FIELDS}
          onBack={handleBack}
          onLoggedOut={onLoggedOut}
        />
      );
    case "payment":
      return (
        <CredentialFieldsSection
          title="পেমেন্ট গেটওয়ে (SSLCommerz)"
          category="payment"
          fields={PAYMENT_FIELDS}
          onBack={handleBack}
          onLoggedOut={onLoggedOut}
        />
      );
    case "ai":  // the old "AI সেটআপ" is now part of this page
    case "ai-model":  // moved here from AI এজেন্ট (old ?tab=model links come here)
      return can("ai.setup") || isAdmin ? (
        <div className="mx-auto max-w-4xl space-y-3 px-3 py-3">
          <button onClick={handleBack} className="back-button">সেটিংসে ফিরে যান</button>
          {can("ai.setup") && <AiModelPage canManage />}
          {isAdmin && <AiDataAccessCard onLoggedOut={onLoggedOut} />}
        </div>
      ) : null;
    case "social":  // moved here from Social Inbox (old ?tab=setup links come here)
      return can("social.setup") || currentUser?.is_super_admin ? <SocialSetupSection onBack={handleBack} /> : null;
    case "banners":
      return can("banners.manage") ? <BannersSection onBack={handleBack} /> : null;
    case "claude": // old link — Claude is now a tab of "পার্টনার API ও MCP"
      return can("claude.connect") ? <ApiMcpSection onBack={handleBack} currentUser={currentUser} initialTab="claude" /> : null;
    case "daily-report":
      return can("reports.manage_fields") ? <DailyReportSection onBack={handleBack} /> : null;
    case "reminders":
      return isUngroupedNewUser ? <Navigate to="/admin/settings" replace /> : <ReminderAutomationSection onBack={handleBack} />;
    case "guest-stages":
      return canEditStages ? <GuestStagesSection onBack={handleBack} /> : null;
    case "google-sheets":
      return isAdmin ? <GoogleSheetsSection onBack={handleBack} /> : null;
    case "profile-fields":
      return currentUser?.is_super_admin ? <UserFieldsSection onBack={handleBack} /> : null;
    case "partner-api":
      return can("api_keys.manage") || can("claude.connect") ? <ApiMcpSection onBack={handleBack} currentUser={currentUser} /> : null;
    case "super-admins":
      return currentUser?.is_super_admin ? (
        <div>
          <div className="mx-auto max-w-3xl px-3 pt-3"><button onClick={handleBack} className="back-button">সেটিংসে ফিরে যান</button></div>
          <SuperAdminsPage />
        </div>
      ) : null;
    case "resource-usage":
      return currentUser?.is_super_admin ? <ResourceUsageSection onBack={handleBack} /> : null;
    case "data-compression":
      return currentUser?.is_super_admin ? <DataCompressionSection onBack={handleBack} /> : null;
    case "temp-access":
      return currentUser?.is_super_admin ? (
        <div>
          <div className="mx-auto max-w-4xl px-3 pt-3"><button onClick={handleBack} className="back-button">সেটিংসে ফিরে যান</button></div>
          <AccessGrantsPage />
        </div>
      ) : null;
    default:
      return (
        <main className="mx-auto max-w-3xl px-3 py-3">
          <div className="mb-6 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <p className="mt-1 text-xs text-[#667085]">অ্যাকাউন্ট ও সিস্টেমের সেটিংস পরিচালনা করুন।</p>
            {/* same look as the group list's search box (user, 15 Dec 2026) */}
            <div className="relative w-full sm:w-72">
              <i className="ti ti-search pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-base text-[#98A2B3]" aria-hidden="true" />
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && foundOptions.length === 1) setActiveSetting(foundOptions[0].id);
                  if (e.key === "Escape") setQuery("");
                }}
                placeholder="সেটিংস খুঁজুন…"
                aria-label="সেটিংস খুঁজুন"
                className="w-full rounded-xl border border-[#E4E7EC] bg-white py-2.5 pl-10 pr-9 text-sm text-[#101828] placeholder:text-[#98A2B3] focus:border-[#2554C7] focus:outline-none focus:ring-2 focus:ring-[#2554C7]/20"
              />
              {query && (
                <button
                  type="button"
                  aria-label="খোঁজ মুছুন"
                  onClick={() => setQuery("")}
                  className="absolute right-2.5 top-1/2 flex h-6 w-6 -translate-y-1/2 items-center justify-center rounded-full text-[#98A2B3] hover:bg-[#F2F4F7] hover:text-[#475467]"
                >
                  <i className="ti ti-x text-sm" aria-hidden="true" />
                </button>
              )}
            </div>
          </div>

          <div className="flex flex-col gap-2.5">
            {foundOptions.length === 0 && (
              <div className="rounded-xl border border-dashed border-[#D0D5DD] bg-white p-6 text-center text-sm text-[#667085]">
                "{query.trim()}" — এমন কোনো সেটিংস পাওয়া যায়নি।
              </div>
            )}
            {foundOptions.map((o) => (
              <button
                key={o.id}
                onClick={() => setActiveSetting(o.id)}
                className="flex items-center gap-3 rounded-xl border border-[#E4E7EC] bg-white p-4 text-left hover:border-[#2554C7]"
              >
                <span className="qf-tone qf-tone-chip flex h-10 w-10 flex-shrink-0 items-center justify-center rounded-xl" style={{ "--tone": o.tone[1], "--tone-bg": o.tone[0] }}>
                  <i className={`ti ${o.icon}`} style={{ fontSize: 21 }} aria-hidden="true" />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="text-sm font-bold text-[#101828]">{o.title}</div>
                  <div className="text-xs text-[#667085]">{o.desc}</div>
                </div>
                <span className="text-[#98A2B3]">→</span>
              </button>
            ))}
          </div>
        </main>
      );
  }
}

const LOGIN_INPUT = "w-full rounded-lg border border-[#D0D5DD] bg-white px-3 py-2.5 text-sm text-[#101828] outline-none transition placeholder:text-[#98A2B3] focus:border-[#2554C7] focus:ring-2 focus:ring-[#EEF4FF]";

function LoginAppearanceSection({ onBack, onLoggedOut }) {
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(DEFAULT_PANEL_IMAGE);
  const [imageUrl, setImageUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);
  const onLoggedOutRef = useRef(onLoggedOut);
  onLoggedOutRef.current = onLoggedOut;

  // loaded once when the section opens; later re-renders must not reset what is being typed
  useEffect(() => {
    listSettings()
      .then((response) => {
        const value = response.data.find((item) => item.key === "login_panel_image_url")?.value || "";
        const isDefaultImage = !value || LEGACY_DEFAULT_PANEL_IMAGE_URLS.includes(value);
        setPreview(isDefaultImage ? DEFAULT_PANEL_IMAGE : value.startsWith("http") ? value : `${API_BASE}${value}`);
        setImageUrl(!isDefaultImage && value.startsWith("http") ? value : "");
      })
      .catch((error) => {
        if (error.response?.status === 401) onLoggedOutRef.current?.();
      });
  }, []);

  function handleFileChange(event) {
    const nextFile = event.target.files?.[0];
    if (!nextFile) return;
    if (nextFile.size > 8 * 1024 * 1024) {
      setMessage({ type: "error", text: "লগইন ছবি সর্বোচ্চ 8 MB হতে পারবে।" });
      return;
    }
    setFile(nextFile);
    setPreview(URL.createObjectURL(nextFile));
    setMessage(null);
  }

  async function handleUpload(event) {
    event.preventDefault();
    if (!file) {
      setMessage({ type: "error", text: "প্রথমে একটি ছবি নির্বাচন করুন।" });
      return;
    }
    setBusy(true);
    setMessage(null);
    try {
      const response = await uploadLoginImage(file);
      const value = response.data.panel_image_url;
      setPreview(value.startsWith("http") ? value : `${API_BASE}${value}`);
      setImageUrl("");
      setFile(null);
      setMessage({ type: "success", text: "✓ লগইন পেজের ছবি পরিবর্তন হয়েছে।" });
    } catch (error) {
      if (error.response?.status === 401 && onLoggedOut) {
        onLoggedOut();
        return;
      }
      setMessage({ type: "error", text: error.response?.data?.detail || "ছবি আপলোড করা যায়নি।" });
    } finally {
      setBusy(false);
    }
  }

  async function handleUrlSave() {
    const value = imageUrl.trim();
    if (!/^https:\/\//i.test(value)) {
      setMessage({ type: "error", text: "সঠিক https:// ছবির URL দিন।" });
      return;
    }
    setBusy(true);
    setMessage(null);
    try {
      const response = await saveLoginImageUrl(value);
      setPreview(response.data.panel_image_url.startsWith("http")
        ? response.data.panel_image_url
        : `${API_BASE}${response.data.panel_image_url}`);
      setImageUrl("");
      setFile(null);
      setMessage({ type: "success", text: "✓ লগইন ছবিটি ডাউনলোড করে সংরক্ষণ হয়েছে।" });
    } catch (error) {
      if (error.response?.status === 401 && onLoggedOut) {
        onLoggedOut();
        return;
      }
      setMessage({ type: "error", text: error.response?.data?.detail || "ছবির URL সংরক্ষণ করা যায়নি।" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto max-w-3xl px-3 py-3">
      <button onClick={onBack} className="back-button mb-4">সেটিংসে ফিরে যান</button>
      <section className="rounded-xl border border-[#E4E7EC] bg-white p-5">
        <h2 className="text-base font-bold text-[#101828]">লগইন পেজের ছবি</h2>
        <p className="mt-1 text-xs text-[#667085]">এই ছবি লগইন কার্ডের ছবির অংশে সব অ্যাকাউন্টের জন্য দেখাবে।</p>

        <form onSubmit={handleUpload} className="mt-5 max-w-md">
          <div className="flex aspect-[4/5] w-full items-center justify-center overflow-hidden rounded-xl border border-[#E4E7EC] bg-white sm:aspect-[16/10]">
            {preview ? (
              <img src={preview} alt="লগইন পেজের প্রিভিউ" className="h-full w-full object-contain" />
            ) : (
              <span className="text-xs text-[#98A2B3]">বর্তমান ছবির প্রিভিউ নেই</span>
            )}
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-3">
            <label className="cursor-pointer rounded-full border border-[#D0D5DD] bg-white px-4 py-2.5 text-xs font-bold text-[#344054] hover:border-[#2554C7] hover:text-[#2554C7]">
              ছবি বাছাই করুন
              <input type="file" accept="image/jpeg,image/png,image/webp" className="hidden" onChange={handleFileChange} />
            </label>
            <button type="submit" disabled={busy || !file} className="rounded-full bg-[#2554C7] px-5 py-2.5 text-xs font-bold text-white hover:bg-[#17368F] disabled:opacity-50">
              {busy ? "আপলোড হচ্ছে..." : "লগইন ছবি সংরক্ষণ করুন"}
            </button>
          </div>
          <p className="mt-2 text-[11px] text-[#667085]">JPG, PNG বা WEBP · সর্বোচ্চ 8 MB</p>

          <div className="my-5 flex items-center gap-3 text-[11px] font-bold uppercase tracking-wide text-[#98A2B3]">
            <span className="h-px flex-1 bg-[#E4E7EC]" /> অথবা URL ব্যবহার করুন <span className="h-px flex-1 bg-[#E4E7EC]" />
          </div>

          <label className="block">
            <span className="mb-1.5 block text-[11px] font-bold uppercase tracking-wide text-[#667085]">ছবির URL</span>
            <div className="flex flex-col gap-2 sm:flex-row">
              <input
                type="url"
                maxLength={2048}
                className={`${LOGIN_INPUT} flex-1`}
                placeholder="https://example.com/login-image.jpg"
                value={imageUrl}
                onChange={(event) => {
                  setImageUrl(event.target.value);
                  setMessage(null);
                }}
              />
              <button type="button" onClick={handleUrlSave} disabled={busy || !imageUrl.trim()} className="rounded-full border border-[#2554C7] bg-white px-5 py-2.5 text-xs font-bold text-[#2554C7] hover:bg-[#EEF4FF] disabled:opacity-50">
                {busy ? "সংরক্ষণ হচ্ছে..." : "URL সংরক্ষণ করুন"}
              </button>
            </div>
          </label>

          {message && (
            <div className={`mt-4 rounded-lg px-3 py-2 text-xs font-medium ${message.type === "error" ? "bg-[#FEF3F2] text-[#D92D20]" : "bg-[#ECFDF3] text-[#027A48]"}`}>
              {message.text}
            </div>
          )}
        </form>
      </section>
    </main>
  );
}

/** AI কোন ডেটা ব্যবহার করবে (settings.manage) — part of সেটিংস → AI মডেল ও API কী. Every switch saves itself. */
function AiDataAccessCard({ onLoggedOut }) {
  const [values, setValues] = useState(() =>
    Object.fromEntries(AI_SETTING_DEFS.map((item) => [item.key, item.value]))
  );
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    listSettings()
      .then((response) => {
        const nextValues = Object.fromEntries(AI_SETTING_DEFS.map((item) => [item.key, item.value]));
        response.data.forEach((item) => {
          if (item.key in nextValues) nextValues[item.key] = item.value || "false";
        });
        setValues(nextValues);
      })
      .catch((requestError) => {
        if (requestError.response?.status === 401) {
          if (onLoggedOut) onLoggedOut();
          return;
        }
        setError("AI সেটিংস লোড করা যায়নি।");
      })
      .finally(() => setLoading(false));
  }, [onLoggedOut]);

  const saveAi = useCallback(async (current) => {
    setError("");
    try {
      const payload = AI_SETTING_DEFS.map((item) => ({
        key: item.key,
        label: item.label,
        category: "ai",
        is_secret: item.is_secret,
        value: current[item.key] || item.value,
      }));
      await replaceSettings(payload);
      return current;
    } catch (requestError) {
      if (requestError.response?.status === 401) {
        if (onLoggedOut) onLoggedOut();
      }
      const detail = requestError.response?.data?.detail || "AI সেটিংস সংরক্ষণ করা যায়নি।";
      setError(detail);
      throw new Error(detail);
    }
  }, [onLoggedOut]);

  const { isSaving: saving, isSaved: saved } = useAutosave(values, saveAi, 300, !loading);

  return (
    <AiSection title="AI কোন ডেটা ব্যবহার করবে" hint="নির্দিষ্ট ইউজারের AI চ্যাট অ্যাক্সেস: ইউজারের প্রোফাইল থেকে।"
      actions={saving ? <span className="text-xs text-[#667085]">সংরক্ষণ হচ্ছে…</span> : saved && <span className="text-xs font-semibold text-[#027A48]">✓ সংরক্ষিত</span>}>
      {loading ? (
        <div className="py-4 text-center text-xs text-[#98A2B3]">লোড হচ্ছে…</div>
      ) : (
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          {AI_RESOURCE_OPTIONS.map((item) => (
            <AiToggle key={item.key} label={item.title} hint={item.desc} checked={values[item.key] === "true"}
              onChange={(checked) => setValues((current) => ({ ...current, [item.key]: checked ? "true" : "false" }))} />
          ))}
        </div>
      )}
      {error && <div className="rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs text-[#D92D20]">{error}</div>}
    </AiSection>
  );
}

function MyAccountSection({ onBack, currentUser }) {
  const [profile, setProfile] = useState({
    name: currentUser?.name || "",
    designation: currentUser?.designation || "",
    email: currentUser?.email || "",
  });
  const [imagePreview, setImagePreview] = useState(
    currentUser?.profile_image_url
      ? `${currentUser.profile_image_url.startsWith("http") ? "" : API_BASE}${currentUser.profile_image_url}`
      : ""
  );
  const [profileBusy, setProfileBusy] = useState(false);
  const [profileMessage, setProfileMessage] = useState(null);
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);

  function storeUpdatedUser() {
    // refetch /api/auth/me (keeps memberships + permissions intact)
    window.dispatchEvent(new Event("qf:refresh-current-user"));
  }

  const [cropFile, setCropFile] = useState(null);

  function handleImageChange(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    if (!file.type.startsWith("image/")) {
      setProfileMessage({ type: "error", text: "শুধু ছবির ফাইল নির্বাচন করুন।" });
      return;
    }
    if (file.size > 15 * 1024 * 1024) {
      setProfileMessage({ type: "error", text: "ছবি সর্বোচ্চ 15 MB হতে পারবে।" });
      return;
    }
    setProfileMessage(null);
    setCropFile(file); // crop first, then upload
  }

  async function uploadCropped(file, originalFile) {
    setProfileBusy(true);
    try {
      const response = await uploadOwnProfileImage(file, originalFile);
      storeUpdatedUser(response.data);
      setProfile((old) => ({ ...old, name: response.data.name, designation: response.data.designation, email: response.data.email }));
      setImagePreview(
        response.data.profile_image_url
          ? `${response.data.profile_image_url.startsWith("http") ? "" : API_BASE}${response.data.profile_image_url}`
          : ""
      );
      setProfileMessage({ type: "success", text: "✓ প্রোফাইলের ছবি আপডেট হয়েছে।" });
      setCropFile(null);
    } catch (requestError) {
      setProfileMessage({ type: "error", text: requestError.response?.data?.detail || "প্রোফাইলের ছবি আপডেট করা যায়নি।" });
      setCropFile(null);
    } finally {
      setProfileBusy(false);
    }
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setMessage(null);

    if (!currentPassword) {
      setMessage({ type: "error", text: "বর্তমান পাসওয়ার্ড লিখুন।" });
      return;
    }
    if (newPassword.length < 10 || !/[A-Za-z]/.test(newPassword) || !/\d/.test(newPassword)) {
      setMessage({ type: "error", text: "নতুন পাসওয়ার্ড কমপক্ষে ১০ অক্ষরের হতে হবে।" });
      return;
    }
    if (newPassword !== confirmPassword) {
      setMessage({ type: "error", text: "নতুন পাসওয়ার্ড ও নিশ্চিত পাসওয়ার্ড মিলছে না।" });
      return;
    }

    setBusy(true);
    try {
      await changeOwnPassword(currentPassword, newPassword);
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      setMessage({ type: "success", text: "✓ পাসওয়ার্ড পরিবর্তন হয়েছে।" });
    } catch (requestError) {
      setMessage({ type: "error", text: requestError.response?.data?.detail || "পাসওয়ার্ড পরিবর্তন করা যায়নি।" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto max-w-3xl px-3 py-3">
      <button onClick={onBack} className="back-button mb-4">
        সেটিংসে ফিরে যান
      </button>

      <section className="mb-4 rounded-3xl border border-[#E4E7EC] bg-white p-4 shadow-sm sm:p-6">
        <div className="flex flex-col items-center gap-4 text-center sm:flex-row sm:text-left">
          <div className="relative flex-shrink-0">
            <div className="flex h-20 w-20 items-center justify-center overflow-hidden rounded-full border-2 border-white bg-[#EAF0FF] text-2xl font-black text-[#2554C7] shadow-sm">
              {imagePreview ? (
                <img src={imagePreview} alt="প্রোফাইলের প্রিভিউ" className="h-full w-full object-cover" />
              ) : (
                profile.name?.charAt(0).toUpperCase() || "U"
              )}
            </div>
            <button
              type="button"
              onClick={() => document.getElementById("settings-avatar-input")?.click()}
              disabled={profileBusy}
              aria-label="প্রোফাইলের ছবি পরিবর্তন করুন"
              className="absolute bottom-0 right-0 flex h-8 w-8 items-center justify-center rounded-full border-2 border-white bg-[#2554C7] text-white shadow-sm hover:bg-[#1D45A6] disabled:opacity-60"
            >
              <i className={`ti ${profileBusy ? "ti-loader-2 animate-spin" : "ti-camera"} text-sm`} aria-hidden="true" />
            </button>
            <input
              id="settings-avatar-input"
              type="file"
              accept="image/jpeg,image/png,image/webp,image/gif"
              className="hidden"
              onChange={handleImageChange}
            />
          </div>
          <div className="w-full min-w-0 sm:w-auto sm:flex-1">
            <h1 className="break-words text-xl font-black tracking-tight text-[#0F2A43]">{profile.name || currentUser?.name}</h1>
            {(profile.designation || currentUser?.designation) && (
              <p className="text-sm text-[#667085]">{profile.designation || currentUser?.designation}</p>
            )}
            <p className="mt-1 text-xs text-[#667085]">{profile.email}</p>
          </div>
          <a
            href={`/admin/users/${currentUser?.id}`}
            className="inline-flex flex-shrink-0 items-center gap-1.5 rounded-full border border-[#D0D5DD] bg-white px-4 py-2 text-xs font-bold text-[#344054] hover:border-[#2554C7] hover:text-[#2554C7]"
          >
            সম্পূর্ণ প্রোফাইল খুলুন <i className="ti ti-arrow-right text-sm" aria-hidden="true" />
          </a>
        </div>
        <p className="mt-4 text-[11px] text-[#98A2B3]">
          নাম, মোবাইল, পদবি, ঠিকানা ও বাড়তি ঘরসহ সম্পূর্ণ প্রোফাইলের তথ্য সম্পাদনা করতে "সম্পূর্ণ প্রোফাইল খুলুন" বাটনে যান — শুধুমাত্র আপনি নিজেই এই তথ্য পরিবর্তন করতে পারবেন।
        </p>
        {profileMessage && (
          <div className={`mt-3 rounded-lg px-3 py-2 text-xs font-medium ${profileMessage.type === "error" ? "bg-[#FEF3F2] text-[#D92D20]" : "bg-[#ECFDF3] text-[#027A48]"}`}>
            {profileMessage.text}
          </div>
        )}
      </section>

      {cropFile && (
        <ImageCropModal
          title="প্রোফাইলের ছবি ক্রপ করুন"
          file={cropFile}
          onClose={(message) => {
            setCropFile(null);
            if (message) setProfileMessage({ type: "error", text: message });
          }}
          onDone={uploadCropped}
        />
      )}
      <section className="rounded-xl border border-[#E4E7EC] bg-white p-5">
        <h2 className="text-sm font-bold text-[#101828]">পাসওয়ার্ড পরিবর্তন</h2>
        <p className="mb-4 mt-1 text-[12px] text-[#667085]">নিজের অ্যাকাউন্টের পাসওয়ার্ড পরিবর্তন করুন।</p>

        <form onSubmit={handleSubmit} className="flex max-w-md flex-col gap-4">
          <Field label="বর্তমান পাসওয়ার্ড">
            <PasswordInput required value={currentPassword} onChange={(e) => setCurrentPassword(e.target.value)} />
          </Field>
          <Field label="নতুন পাসওয়ার্ড">
            <PasswordInput required value={newPassword} onChange={(e) => setNewPassword(e.target.value)} />
          </Field>
          <Field label="নতুন পাসওয়ার্ড নিশ্চিত করুন">
            <PasswordInput required value={confirmPassword} onChange={(e) => setConfirmPassword(e.target.value)} />
          </Field>

          {message && (
            <div className={`rounded-lg px-3 py-2 text-xs font-medium ${message.type === "error" ? "bg-[#FEF3F2] text-[#D92D20]" : "bg-[#ECFDF3] text-[#027A48]"}`}>
              {message.text}
            </div>
          )}

          <button type="submit" disabled={busy} className="self-start rounded-full bg-[#2554C7] px-5 py-2.5 text-xs font-bold text-white hover:bg-[#17368F] disabled:opacity-60">
            {busy ? "আপডেট হচ্ছে..." : "পাসওয়ার্ড আপডেট করুন"}
          </button>
        </form>
      </section>
    </main>
  );
}

function CredentialFieldsSection({ title, category, fields, onBack, onLoggedOut }) {
  const [values, setValues] = useState({});
  const [hasValue, setHasValue] = useState({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [testEmail, setTestEmail] = useState("");
  const [testing, setTesting] = useState(false);
  const [testMessage, setTestMessage] = useState(null);

  useEffect(() => {
    listSettings()
      .then((response) => {
        const nextValues = {};
        const nextHasValue = {};
        fields.forEach((f) => {
          nextValues[f.key] = f.defaultValue || "";
          nextHasValue[f.key] = false;
        });
        response.data.forEach((s) => {
          if (fields.some((f) => f.key === s.key)) {
            nextHasValue[s.key] = s.has_value;
            if (!s.is_secret && s.value !== undefined && s.value !== null) {
              nextValues[s.key] = s.value;
            }
          }
        });
        setValues(nextValues);
        setHasValue(nextHasValue);
      })
      .catch((requestError) => {
        if (requestError.response?.status === 401) {
          if (onLoggedOut) onLoggedOut();
          return;
        }
        setError("সেটিংস লোড করা যায়নি।");
      })
      .finally(() => setLoading(false));
  }, [category, fields, onLoggedOut]);

  function setFieldValue(key, value) {
    setValues((current) => ({ ...current, [key]: value })); // No need to setSaved(false) here, autosave hook handles it
  }

  const saveCredentials = useCallback(async (currentValues) => {
    setError(""); // Clear previous errors before saving
    try {
      const payload = fields.map((f) => ({
        key: f.key,
        label: f.label,
        category,
        is_secret: f.is_secret,
        value: currentValues[f.key] || "",
      }));
      const response = await replaceSettings(payload);
      // Update hasValue and values based on the response, especially for secrets
      const nextHasValue = {};
      const nextValues = { ...currentValues }; // Start with current values
      response.data.forEach((s) => {
        if (fields.some((f) => f.key === s.key)) {
          nextHasValue[s.key] = s.has_value;
          if (s.is_secret) {
            // For secrets, if it has a value, we don't display it, so keep currentValues[s.key]
            // If it doesn't have a value, it means it was cleared, so set to empty string
            if (!s.has_value) nextValues[s.key] = "";
          } else {
            // For non-secrets, update with the actual value from the response
            if (s.value !== undefined && s.value !== null) {
              nextValues[s.key] = s.value;
            }
          }
        }
      });
      setHasValue(nextHasValue);
      setValues(nextValues);
      return nextValues;
    } catch (requestError) {
      throw new Error(requestError.response?.data?.detail || "সেটিংস সংরক্ষণ করা যায়নি।"); // Throw error for useAutosave to catch
    }
  }, [category, fields]);

  // a wrongly typed e-mail field (e.g. the sender address) is not saved until it is fixed
  const emailFieldsValid = fields.every((f) => !f.email || !String(values[f.key] || "").trim() || isValidEmail(values[f.key]));
  const { isSaving, isSaved, saveError, triggerSave } = useAutosave(values, saveCredentials, 1000, !loading && emailFieldsValid);

  async function handleManualSave() {
    await triggerSave();
    reloadPage({ settingsActiveSetting: category });
  }

  async function handleTestEmail() {
    if (!testEmail.trim()) {
      setTestMessage({ type: "error", text: "যে ইমেইলে পরীক্ষামূলক মেইল পাঠাবেন সেটি লিখুন।" });
      return;
    }
    if (!isValidEmail(testEmail)) {
      setTestMessage({ type: "error", text: EMAIL_HINT });
      return;
    }
    if (!emailFieldsValid) {
      setTestMessage({ type: "error", text: `প্রেরকের ইমেইল — ${EMAIL_HINT}` });
      return;
    }
    setTesting(true);
    setTestMessage(null);
    try {
      await triggerSave();
      const response = await sendTestEmail(testEmail.trim());
      setTestMessage({ type: "success", text: `✓ ${response.data.message}` });
    } catch (requestError) {
      setTestMessage({
        type: "error",
        text: requestError.response?.data?.detail || requestError.message || "পরীক্ষামূলক ইমেইল পাঠানো যায়নি।",
      });
    } finally {
      setTesting(false);
    }
  }

  return (
    <main className="mx-auto max-w-3xl px-3 py-3">
      <button onClick={onBack} className="back-button mb-4">
        সেটিংসে ফিরে যান
      </button>

      <section className="rounded-xl border border-[#E4E7EC] bg-white p-5">
        <h2 className="text-sm font-bold text-[#101828]">{title}</h2>

        {loading ? (
          <div className="py-6 text-center text-xs text-[#98A2B3]">লোড হচ্ছে…</div>
        ) : (
          <div className="mt-4 flex max-w-md flex-col gap-4">
            {fields.map((f) => (
              <Field key={f.key} label={f.display || f.label}>
                {f.email ? (
                  <ContactInput
                    kind="email"
                    className="input"
                    value={values[f.key] || ""}
                    onChange={(e) => setFieldValue(f.key, e.target.value)}
                  />
                ) : (
                <input
                  type={f.is_secret ? "password" : "text"}
                  className="input"
                  placeholder={f.is_secret && hasValue[f.key] ? "•••••••• (সেট করা আছে — খালি রাখলে আগেরটি থাকবে)" : ""}
                  value={values[f.key] || ""}
                  onChange={(e) => setFieldValue(f.key, e.target.value)}
                />
                )}
              </Field>
            ))}

            {category === "payment" && <PaymentTestButton />}

            {(error || saveError) && (
              <div className="rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs text-[#D92D20]">
                {error || saveError}
              </div>
            )}

            {category === "email" && (
              <div className="rounded-xl border border-[#B2CCFF] bg-[#F5F8FF] p-4">
                <div className="text-sm font-bold text-[#1849A9]">SMTP পরীক্ষা করুন</div>
                <p className="mt-1 text-xs leading-5 text-[#475467]">
                  Gmail হলে হোস্ট <b>smtp.gmail.com</b>, পোর্ট <b>587</b> দিন এবং সাধারণ পাসওয়ার্ডের বদলে Google App Password দিন।
                </p>
                <div className="mt-3 flex flex-col gap-2 sm:flex-row">
                  <div className="flex-1">
                    <ContactInput
                      kind="email"
                      className="input w-full"
                      placeholder="পরীক্ষার প্রাপকের ইমেইল"
                      value={testEmail}
                      onChange={(event) => setTestEmail(event.target.value)}
                    />
                  </div>
                  <button
                    type="button"
                    onClick={handleTestEmail}
                    disabled={testing || isSaving}
                    className="rounded-lg bg-[#155EEF] px-4 py-2.5 text-xs font-bold text-white disabled:opacity-60"
                  >
                    {testing ? "পাঠানো হচ্ছে..." : "সংরক্ষণ করে পরীক্ষা পাঠান"}
                  </button>
                </div>
                {testMessage && (
                  <div className={`mt-3 rounded-lg px-3 py-2 text-xs font-semibold ${
                    testMessage.type === "success" ? "bg-[#ECFDF3] text-[#027A48]" : "bg-[#FEF3F2] text-[#D92D20]"
                  }`}>
                    {testMessage.text}
                  </div>
                )}
              </div>
            )}

            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={handleManualSave}
                disabled={isSaving}
                className="self-start rounded-full bg-[#027A48] px-5 py-2.5 text-xs font-bold text-white hover:bg-[#05603A] disabled:opacity-60"
              >
                {isSaving ? "সংরক্ষণ হচ্ছে..." : "সংরক্ষণ করুন"}
              </button>
              {isSaving && <span className="text-xs font-semibold text-[#2554C7]">পরিবর্তন সংরক্ষণ হচ্ছে...</span>}
              {!isSaving && isSaved && <span className="text-xs font-semibold text-[#027A48]">✓ সংরক্ষিত</span>}
            </div>
          </div>
        )}
      </section>
    </main>
  );
}

function Field({ label, children }) {
  return (
    <label className="flex flex-col gap-1.5">
      <span className="text-[11px] font-bold uppercase tracking-wide text-[#667085]">{label}</span>
      {children}
      <style>{`
        .input {
          width: 100%;
          border: 1px solid #E4E7EC;
          border-radius: 8px;
          padding: 9px 11px;
          font-size: 13px;
          outline: none;
          background: #ffffff;
        }
        .input:focus {
          border-color: #2554C7;
          box-shadow: 0 0 0 3px #EEF4FF;
        }
      `}</style>
    </label>
  );
}


/** Opens a real 10 BDT SSLCommerz session with the saved credentials. */
function PaymentTestButton() {
  const [state, setState] = useState(null);
  async function run() {
    setState({ busy: true });
    try {
      const res = await testPaymentGateway();
      setState(res.data);
    } catch (err) {
      setState({ ok: false, message: err.response?.data?.detail || "পরীক্ষা করা যায়নি।" });
    }
  }
  return (
    <div className="rounded-xl border border-[#E4E7EC] bg-[#F9FAFB] p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="text-xs text-[#475467]">সংরক্ষণের পর পরীক্ষা করে দেখুন SSLCommerz সংযোগ ঠিক আছে কিনা।</div>
        <button type="button" onClick={run} disabled={state?.busy} className="rounded-full bg-[#2554C7] px-4 py-2 text-xs font-bold text-white hover:bg-[#17368F] disabled:opacity-60">
          {state?.busy ? "পরীক্ষা হচ্ছে…" : "SSLCommerz সংযোগ পরীক্ষা করুন"}
        </button>
      </div>
      {state && !state.busy && (
        <div className={`mt-2 rounded-lg px-3 py-2 text-xs font-semibold ${state.ok ? "bg-[#ECFDF3] text-[#067647]" : "bg-[#FEF3F2] text-[#B42318]"}`}>
          {state.ok ? "✓ " : "✕ "}{state.message} {state.mode && <span className="font-normal">({state.mode} · {state.store_id})</span>}
          {state.ok && state.gateway_url && (
            <a href={state.gateway_url} target="_blank" rel="noreferrer" className="ml-2 underline">পেমেন্ট পেজ খুলে দেখুন</a>
          )}
        </div>
      )}
    </div>
  );
}
