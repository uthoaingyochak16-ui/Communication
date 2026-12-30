import { useState, useEffect, useCallback, useMemo, useRef, Suspense } from "react";
import lazyPage, { preloadWhenIdle } from "../../utils/lazyPage.js";
import { Routes, Route, Navigate, Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import AdminLogin from "./AdminLogin.jsx";
const ProjectList = lazyPage(() => import("./ProjectList.jsx"));
import AiSubNav from "../../components/AiSubNav.jsx";
const ProjectEditor = lazyPage(() => import("./ProjectEditor.jsx"));
const UsersPage = lazyPage(() => import("./UsersPage.jsx"));
const UserProfilePage = lazyPage(() => import("./UserProfilePage.jsx"));
const DashboardPage = lazyPage(() => import("./DashboardPage.jsx"));
const TasksPage = lazyPage(() => import("./TasksPage.jsx"));
const CustomersPage = lazyPage(() => import("./GuestsPage.jsx"));
const CustomerDetailPage = lazyPage(() => import("./GuestDetailPage.jsx"));
const SettingsPage = lazyPage(() => import("./SettingsPage.jsx"));
const SheetsPage = lazyPage(() => import("./SheetsPage.jsx"));
const ReportsPage = lazyPage(() => import("./ReportsPage.jsx"));
const ActivityPage = lazyPage(() => import("./ActivityPage.jsx"));
import { GlobalCallPanel, IncomingCallListener } from "../../components/CallButton.jsx";
const AgentActionsPage = lazyPage(() => import("./AgentActionsPage.jsx"));
const ChatPage = lazyPage(() => import("./ChatPage.jsx"));
import { MobilePageTitle } from "../../components/Breadcrumb.jsx";
import { AdminPageTitleProvider } from "../../components/AdminPageTitleContext.jsx";
import InstallAppButton from "../../components/InstallAppButton.jsx";
import NotificationBell from "../../components/NotificationBell.jsx";
import ProfileAvatar from "../../components/ProfileAvatar.jsx";
import useSessionTracking from "../../hooks/useSessionTracking.js";
const PerformancePage = lazyPage(() => import("./PerformancePage.jsx"));
const ExecutivePerformanceDetail = lazyPage(() => import("./CommunicatorPerformanceDetail.jsx"));
const MyPerformancePage = lazyPage(() => import("./MyPerformancePage.jsx"));
const FollowupsPage = lazyPage(() => import("./FollowupsPage.jsx"));
const GroupsPage = lazyPage(() => import("./GroupsPage.jsx"));
const GroupDetailPage = lazyPage(() => import("./GroupDetailPage.jsx"));
const RolesPage = lazyPage(() => import("./RolesPage.jsx"));
const SocialPage = lazyPage(() => import("./SocialPage.jsx"));
const CallsPage = lazyPage(() => import("./calls/CallsPage.jsx")); // কল ম্যানেজমেন্ট (SIP ট্রাঙ্ক)
import usePermissions from "../../hooks/usePermissions.js";
import useChatUnread from "../../hooks/useChatUnread.js";
import useSocialUnread from "../../hooks/useSocialUnread.js";
import useFeedbackUnread from "../../hooks/useFeedbackUnread.js";
import useNavBadges, { markSectionSeen } from "../../hooks/useNavBadges.js";
import { useRealtimeRefresh } from "../../realtime/RealtimeContext.jsx";
import ErrorBoundary from "../../components/ErrorBoundary.jsx";
import MobileHome from "../../components/MobileHome.jsx";
import MobileBottomNav from "../../components/MobileBottomNav.jsx";
import AppIcon, { hasAppIcon } from "../../components/AppIcon.jsx";
import GlobalAutosuggest from "../../components/GlobalAutosuggest.jsx";
import NotificationPopup from "../../components/NotificationPopup.jsx";
import PushPermissionGate from "../../components/PushPermissionGate.jsx";
import useIsMobile from "../../hooks/useIsMobile.js";
import useHideOnScroll from "../../hooks/useHideOnScroll.js";
import useKeyboardOpen from "../../hooks/useKeyboardOpen.js";
import { MobileBarsContext, barIsBusy } from "../../components/MobileBars.js";
import { getMe, logout, markNotificationsSeen } from "../../api/guest.js";
import { disablePush, syncPush } from "../../utils/push.js";
import { refreshShared } from "../../utils/sharedCount.js";
import useAppHistory from "../../hooks/useAppHistory.js";
import { roleLabel as roleLabelOf } from "../../utils/roleLabel.js";
import MobileTabSelect from "../../components/MobileTabSelect.jsx";
import { ThemeSegment } from "../../components/ThemeToggle.jsx";
import { aiItemActive, aiItemPath, visibleAiNav } from "../../omni/nav.js";
import AiSidePanel from "../../components/AiSidePanel.jsx";
import FloatingDock from "../../components/FloatingDock.jsx";
import SpotHighlighter from "../../components/SpotHighlighter.jsx";


function PageLoading() {
  return (
    <div className="flex min-h-[40vh] items-center justify-center" aria-busy="true">
      <div className="h-7 w-7 animate-spin rounded-full border-2 border-[#C7D7FE] border-t-[#2554C7]" />
    </div>
  );
}

// The phone top bar's buttons (← back, ☰ menu; the bell matches them): one round, borderless 40 px look
// (user, 18 Dec 2026: "top er button set thik hoi nai").
function TopBarButton({ label, icon, onClick, active = false, expanded }) {
  return (
    <button type="button" onClick={onClick} aria-label={label} title={label} aria-expanded={expanded}
      className={`flex h-10 w-10 flex-shrink-0 items-center justify-center rounded-full transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF] active:bg-[#E4E7EC] ${
        active ? "bg-[#EEF4FF] text-[#2554C7]" : "text-[#344054] hover:bg-[#F2F4F7]"}`}>
      <i className={`ti ${icon} text-[22px]`} aria-hidden="true" />
    </button>
  );
}

function MobileAiNav({ location, navigate, show, className = "" }) {
  // only the real menu items (hidden old addresses like "rules" open the page they live "under", so that one is current)
  const groups = visibleAiNav(show);
  const hiddenOpen = visibleAiNav(show, true).flatMap((g) => g.items).find((it) => it.hidden && aiItemActive(it, location, "social"));
  const entries = groups.flatMap((group) => group.items.map((item) => ({
    key: aiItemPath(item),
    label: item.label,
    group: group.group,
    icon: item.icon || group.icon,
    active: aiItemActive(item, location, "social") || Boolean(hiddenOpen?.under && item.social === hiddenOpen.under),
  })));
  if (!entries.length) return null;
  const current = entries.find((entry) => entry.active) || entries[0];
  return (
    <MobileTabSelect
      variant="title"
      title="AI এজেন্ট"
      className={className}
      items={entries}
      value={current.key}
      onChange={navigate}
      label="AI এজেন্টের সব অংশ"
    />
  );
}

// Phone bars hide on scroll — but not on these pages: their own panes scroll (the main area does not),
// so the bars stay on screen. A page can also ask for it itself: useKeepMobileBars() (components/MobileBars.js).
const MOBILE_BARS_STAY = [
  (loc) => loc.pathname.startsWith("/admin/chat"),
  (loc) => loc.pathname.startsWith("/admin/social"),
  (loc) => loc.pathname === "/admin/agent-actions" && new URLSearchParams(loc.search).get("s") === "trainer",
];

function readStoredUser() {
  try {
    return JSON.parse(sessionStorage.getItem("qf_current_user") || "null");
  } catch {
    return null;
  }
}

export default function AdminApp() {
  const [currentUser, setCurrentUser] = useState(readStoredUser());
  const [mobileOpen, setMobileOpen] = useState(false);
  // Keep the navigation open for first-time visits; a user can still collapse
  // it and that explicit choice is remembered.
  const [sidebarExpanded, setSidebarExpanded] = useState(() => localStorage.getItem("qf_sidebar_expanded") !== "false");
  const location = useLocation();
  const navigate = useNavigate();
  const { canGoBack, goBack } = useAppHistory();
  const authed = Boolean(sessionStorage.getItem("qf_admin_token")) && currentUser;
  const isMobile = useIsMobile();
  const isHomePath = location.pathname === "/admin" || location.pathname === "/admin/" || location.pathname === "/admin/home";
  const isMobileHome = isMobile && isHomePath && Boolean(authed);
  const searchParams = new URLSearchParams(location.search);
  const isAiTrainerPage = location.pathname === "/admin/agent-actions"
    && searchParams.get("tab") === "social" && searchParams.get("s") === "trainer";
  // user, 18 Dec 2026: the full-page AI chat fills the work area edge to edge — no border, no blank band around it
  const isAiRoute = location.pathname.startsWith("/admin/agent-actions") || location.pathname.startsWith("/admin/ai");
  const isAiChatPage = location.pathname === "/admin/agent-actions" && searchParams.get("tab") === "chat";
  const mainContentClass = isAiTrainerPage || isAiChatPage
    ? "overflow-hidden p-0 pb-20 md:pb-0"
    : location.pathname === "/admin/chat"
      ? "overflow-y-auto p-0 pb-20 md:pb-0"
      : location.pathname === "/admin/social" // SocialPage pads itself: the inbox and the posts fill the window (user, 22 Dec 2026)
        ? "overflow-y-auto p-2.5 pb-20 sm:p-3 sm:pb-20 [--qf-pt:10px] sm:[--qf-pt:12px] md:p-0 md:[--qf-pt:0px]"
      : location.pathname === "/admin/tasks" // the lists touch both edges, TasksPage pads the rest (user, 22 Dec 2026)
        ? `overflow-y-auto px-0 pt-2.5 pb-20 sm:pt-3 [--qf-pt:10px] sm:[--qf-pt:12px] md:pb-3 ${sidebarExpanded ? "lg:py-4 lg:[--qf-pt:16px]" : ""}`
      // one guest's profile starts at the very top (user, 22 Dec 2026)
      : `${location.pathname.startsWith("/admin/customers/") ? "![--qf-pt:0px] md:!pt-0 " : ""}${location.pathname === "/admin/activity" ? "overflow-y-auto lg:overflow-hidden" : "overflow-y-auto"} p-2.5 pb-20 sm:p-3 sm:pb-20 [--qf-pt:10px] [--qf-px:0.625rem] sm:[--qf-pt:12px] sm:[--qf-px:0.75rem] md:pb-3 ${sidebarExpanded ? "lg:px-5 lg:py-4 lg:[--qf-pt:16px] lg:[--qf-px:1.25rem]" : "md:p-3 lg:px-4 lg:[--qf-px:1rem]"}`;

  // phone: the top bar and the bottom bar slide away while the work area is scrolled down (hooks/useHideOnScroll.js)
  const mainRef = useRef(null);
  const headerRef = useRef(null);
  const [barPins, setBarPins] = useState(0);
  const [barFocus, setBarFocus] = useState(0); // a page took the whole screen (useHideMobileBars: a chat window open)
  const barsCtx = useMemo(() => ({ pin: setBarPins, focus: setBarFocus }), []);
  const barsOff = isMobile && Boolean(authed) && barFocus > 0;
  const keyboardOpen = useKeyboardOpen(isMobile && Boolean(authed));
  const keyboardRef = useRef(keyboardOpen);
  keyboardRef.current = keyboardOpen;
  const mobileOpenRef = useRef(mobileOpen);
  mobileOpenRef.current = mobileOpen;
  const barsMayHide = isMobile && Boolean(authed) && barPins === 0 && !MOBILE_BARS_STAY.some((test) => test(location));
  const [barsHidden, revealBars] = useHideOnScroll(mainRef, {
    enabled: barsMayHide,
    topZone: 48,
    isBlocked: () => mobileOpenRef.current || barIsBusy(headerRef.current),
    isFrozen: () => keyboardRef.current,
  });
  const pageTab = searchParams.get("tab") || "";
  // a new page or tab: the bars come back
  useEffect(() => { revealBars(); }, [location.pathname, pageTab, revealBars]);
  // the current bottom tab tapped again: back to the top, bars back
  const scrollWorkToTop = useCallback(() => {
    revealBars();
    const el = mainRef.current;
    if (!el) return;
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    el.scrollTo({ top: 0, behavior: reduce ? "auto" : "smooth" });
  }, [revealBars]);
  const barsState = barsHidden || barsOff ? "hidden" : "shown";

  useEffect(() => {
    const themeColor = document.querySelector('meta[name="theme-color"]');
    if (themeColor) themeColor.setAttribute("content", isMobileHome ? "#2554C7" : "#ffffff");
  }, [isMobileHome]);

  const { can, canAnywhere, isSuperAdmin } = usePermissions(currentUser);
  const canSeeCustomers = can("guests.view");
  const aiOmni = can("social.view");
  const aiShow = {
    access: can("ai.access") || can("ai.setup"),
    own: can("ai_widget.use") || can("workflows.run") || can("agent_actions.review"),
    omni: aiOmni,
    manage: isSuperAdmin || can("social.manage"),
    aiSetup: isSuperAdmin || can("ai.setup"),
    superAdmin: isSuperAdmin,
    analysis: isSuperAdmin || can("ai_analysis.use"),
    chat: can("ai_widget.use"),
    social: can("social.view"),
    kb: can("knowledge.view"),
  };
  const endPerformanceSession = useSessionTracking(
    Boolean(authed && currentUser?.role === "executive"),
  );

  // opening a page directly (not through the bell) marks the notifications
  // that point to this very page as seen
  const pageUrl = `${location.pathname}${location.search}`;
  useEffect(() => {
    if (!authed) return undefined;
    markSectionSeen(location.pathname);
    const timer = window.setTimeout(() => {
      markNotificationsSeen(pageUrl).then((res) => {
        if (res.data?.marked) refreshShared("notif-unread", { force: true });
      }).catch(() => {});
    }, 700);
    return () => window.clearTimeout(timer);
  }, [authed, pageUrl]);

  // this device keeps getting the logged-in person's push notifications
  useEffect(() => { if (authed) syncPush(); }, [authed, currentUser?.id]);

  // a tapped push notification while the app is open: go to its place
  useEffect(() => {
    if (!("serviceWorker" in navigator)) return undefined;
    const onMessage = (event) => {
      if (event.data?.type === "qf-open" && event.data.url) window.location.assign(event.data.url);
    };
    navigator.serviceWorker.addEventListener("message", onMessage);
    return () => navigator.serviceWorker.removeEventListener("message", onMessage);
  }, []);

  const refreshCurrentUser = useCallback(async () => {
    if (!sessionStorage.getItem("qf_admin_token")) return;
    try {
      const response = await getMe();
      sessionStorage.setItem("qf_current_user", JSON.stringify(response.data));
      setCurrentUser(response.data);
    } catch (error) {
      if (error.response?.status === 401) {
        sessionStorage.removeItem("qf_current_user");
        setCurrentUser(null);
      }
    }
  }, []);

  useEffect(() => {
    setMobileOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    const syncCurrentUser = () => setCurrentUser(readStoredUser());
    window.addEventListener("qf:current-user-updated", syncCurrentUser);
    window.addEventListener("qf:auth-changed", syncCurrentUser);
    return () => {
      window.removeEventListener("qf:current-user-updated", syncCurrentUser);
      window.removeEventListener("qf:auth-changed", syncCurrentUser);
    };
  }, []);

  // after the shell is on screen, fetch the most used pages in the background
  useEffect(() => {
    if (!authed) return;
    preloadWhenIdle([TasksPage, ProjectList, CustomersPage, ChatPage, SettingsPage, ProjectEditor, CustomerDetailPage, SheetsPage]);
  }, [authed]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    refreshCurrentUser();
    let lastFocus = Date.now();
    const handleFocus = () => {
      // switching tabs back and forth must not fire a request every time
      if (Date.now() - lastFocus < 60000) return;
      lastFocus = Date.now();
      refreshCurrentUser();
    };
    window.addEventListener("focus", handleFocus);
    window.addEventListener("qf:refresh-current-user", refreshCurrentUser);
    return () => {
      window.removeEventListener("focus", handleFocus);
      window.removeEventListener("qf:refresh-current-user", refreshCurrentUser);
    };
  }, [refreshCurrentUser]);

  // Role / membership / grant changes must re-evaluate what this user may see.
  useRealtimeRefresh(
    ["users", "group_members", "groups", "roles", "role_permissions", "data_access_grants"],
    refreshCurrentUser,
  );

  // One function for the whole session: pages load their data in effects that list
  // onLoggedOut as a dependency, so a new function on every render (realtime events,
  // the 15 s refresh) made them reload again and again — wiping text being typed.
  const endSessionRef = useRef(endPerformanceSession);
  endSessionRef.current = endPerformanceSession;
  const handleLoggedOut = useCallback(async () => {
    endSessionRef.current();
    await disablePush(); // this device stops getting this person's notifications
    try {
      await logout();
    } catch {
      // A missing/expired token already means the local session must end.
    } finally {
      sessionStorage.removeItem("qf_admin_token");
      sessionStorage.removeItem("qf_current_user");
      sessionStorage.removeItem("qf_perf_session_id");
      window.dispatchEvent(new Event("qf:auth-changed"));
      setCurrentUser(null);
    }
  }, []);

  if (!authed) {
    return <AdminLogin onSuccess={(user) => setCurrentUser(user)} />;
  }

  const isAdmin = currentUser.role === "admin" || Boolean(currentUser.is_super_admin) || can("tasks.assign");
  // an Overview holder (e.g. a group admin with "Overview dashboard") gets the dashboard like an admin
  const seesDashboard = can("dashboard.view");
  const isDataUser = currentUser.role === "user";
  const canAccessEvents = can("events.view") || can("events.create");
  const canSeeGroups = can("groups.view") || can("user_list.view");
  const overviewPerformanceSections = (
    <>
      {can("performance.view") && <PerformancePage onLoggedOut={handleLoggedOut} embedded />}
      {/* with the team view the viewer is a row in it like every member — no separate "আমার পারফরম্যান্স" block */}
      {!can("performance.view") && can("performance.own") && <MyPerformancePage onLoggedOut={handleLoggedOut} embedded />}
    </>
  );

  return (
    <AdminPageTitleProvider>
    <MobileBarsContext.Provider value={barsCtx}>
    <div className={`qf-shell flex h-screen overflow-hidden bg-[#F8FAFC] flex-col md:flex-row ${isMobileHome ? "qf-no-mhead" : ""} ${barsOff ? "qf-bars-off" : ""} ${sidebarExpanded ? "sidebar-expanded" : "sidebar-collapsed"}`}>
      {/* Mobile Top Header — hidden on the phone Home screen (its own header has bell + menu).
          Phone: fixed over the work area, slides up on scroll (qf-mtop in index.css). */}
      <header
        ref={headerRef}
        data-mbars={barsState}
        onFocus={revealBars}
        className={`${isMobileHome ? "hidden" : "flex"} qf-mtop ${mobileOpen ? "qf-mtop-under" : ""} h-12 flex-shrink-0 items-center justify-between gap-1 border-b border-[#E9EDF2] bg-white px-1.5 md:hidden`}>
        <TopBarButton label="পেছনে যান" icon="ti-arrow-left" onClick={() => (canGoBack ? goBack() : navigate("/admin"))} />
        {isAiRoute ? (
          // AI section: the title itself switches the part (tap → every part, from the bottom) — no extra row below
          <h1 className="min-w-0 flex-1"><MobileAiNav location={location} navigate={navigate} show={aiShow} /></h1>
        ) : (
          <h1 className="min-w-0 flex-1 truncate px-1.5 text-[15px] font-bold leading-6 text-[#101828]">
            <MobilePageTitle />
          </h1>
        )}
        <div className="flex items-center gap-0.5">
          <NotificationBell placement="topbar" />
          <TopBarButton label={mobileOpen ? "মেনু বন্ধ করুন" : "মেনু খুলুন"} icon={mobileOpen ? "ti-x" : "ti-menu-2"}
            active={mobileOpen} onClick={() => setMobileOpen(!mobileOpen)} expanded={mobileOpen} />
        </div>
      </header>

      {/* Backdrop for Mobile */}
      {mobileOpen && (
        <div
          onClick={() => setMobileOpen(false)}
          className="fixed inset-0 z-40 bg-black/40 backdrop-blur-sm md:hidden"
        />
      )}

      

      <Sidebar
        currentUser={currentUser}
        onLoggedOut={handleLoggedOut}
        mobileOpen={mobileOpen}
        setMobileOpen={setMobileOpen}
        sidebarExpanded={sidebarExpanded}
        setSidebarExpanded={setSidebarExpanded}
        aiShow={aiShow}
      />

      {/* the running call stays on top of every page / pop-up (started from a follow-up or the guest profile) */}
      <GlobalCallPanel />
      {/* guests calling this person's SIP number ring here (Settings → আমার SIP নম্বর: on / off per browser) */}
      <IncomingCallListener />
      {/* type-ahead suggestions for every text box (related data + earlier entries) */}
      <GlobalAutosuggest />
      {/* a new notification pops up in front of any page; installed app: notifications are required */}
      <NotificationPopup currentUser={currentUser} />
      <PushPermissionGate />

      <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">
        <main ref={mainRef} data-mbars={barsState} className={`qf-main qf-main-m relative min-h-0 min-w-0 flex-1 transition-[padding] duration-200 ${mainContentClass}`}>
            <ErrorBoundary resetKey={location.pathname}>
              <Suspense fallback={<PageLoading />}>
              <Routes>
          
          <Route
            path="/"
            element={
              // On a phone EVERY role starts on the Home grid (it is the first
              // tab of the bottom bar too). On a PC communicators get My
              // performance (banners on top), admins the Overview.
              isMobile ? (
                <MobileHome currentUser={currentUser} onOpenMenu={() => setMobileOpen(true)} />
              ) : !isAdmin && !seesDashboard && can("tasks.view") ? (
                can("performance.own")
                  ? <MyPerformancePage onLoggedOut={handleLoggedOut} />
                  : <Navigate to="/admin/tasks" replace />
              ) : isAdmin || seesDashboard ? (
                <DashboardPage onLoggedOut={handleLoggedOut} currentUser={currentUser} performanceSections={overviewPerformanceSections} />
              ) : isDataUser && can("tasks.view") ? (
                <Navigate to="/admin/tasks" replace />
              ) : canAccessEvents ? (
                <ProjectList onLoggedOut={handleLoggedOut} currentUser={currentUser} />
              ) : can("tasks.view") ? (
                <Navigate to="/admin/tasks" replace />
              ) : can("chat.use") ? (
                <Navigate to="/admin/chat" replace />
              ) : (can("ai.access") || can("ai.setup")) && can("ai_widget.use") ? (
                <Navigate to="/admin/agent-actions?tab=chat" replace />
              ) : canSeeGroups ? (
                <Navigate to="/admin/groups" replace />
              ) : (
                <Navigate to="/admin/settings" replace />
              )
            }
          />
          {/* the phone Home grid — on a PC-sized screen it is the normal front page */}
          <Route path="/home" element={isMobile
            ? <MobileHome currentUser={currentUser} onOpenMenu={() => setMobileOpen(true)} />
            : <Navigate to="/admin" replace />} />
          {can("dashboard.view") && <Route path="/overview" element={<DashboardPage onLoggedOut={handleLoggedOut} currentUser={currentUser} performanceSections={overviewPerformanceSections} />} />}
          {(canAccessEvents || canAnywhere("sheets.view")) && <Route path="/events" element={<ProjectList onLoggedOut={handleLoggedOut} currentUser={currentUser} />} />}
          {canAccessEvents && <Route path="/projects/:id" element={<ProjectEditor onLoggedOut={handleLoggedOut} currentUser={currentUser} />} />}
          {can("tasks.view") && <Route path="/tasks" element={<TasksPage onLoggedOut={handleLoggedOut} currentUser={currentUser} />} />}
          {can("followups.view") && <Route path="/followups" element={<FollowupsPage currentUser={currentUser} />} />}
          {can("reports.view") && <Route path="/reports" element={<ReportsPage currentUser={currentUser} onLoggedOut={handleLoggedOut} />} />}
          {can("reports.view") && <Route path="/activity" element={<ActivityPage />} />}
          {/* বিশ্লেষণ lives in Settings now; old links / bell notifications land there */}
          <Route path="/insights" element={<Navigate to={`/admin/settings?open=insights${location.search ? `&${location.search.slice(1)}` : ""}`} replace />} />
          {canAnywhere("sheets.view") && <Route path="/sheets" element={<Navigate to="/admin/events?tab=sheets" replace />} />}
          {canAnywhere("sheets.view") && <Route path="/sheets/imported/:importedSheetId" element={<SheetsPage onLoggedOut={handleLoggedOut} />} />}
          {canAnywhere("sheets.view") && <Route path="/sheets/:projectId" element={<SheetsPage onLoggedOut={handleLoggedOut} />} />}
          {canSeeGroups && <Route path="/groups" element={<GroupsPage currentUser={currentUser} />} />}
          {canSeeGroups && <Route path="/groups/:groupId" element={<GroupDetailPage currentUser={currentUser} />} />}
          {can("social.view") && <Route path="/social" element={<SocialPage currentUser={currentUser} />} />}
          {(can("calls.make") || can("calls.recordings") || can("calls.billing")) && <Route path="/calls" element={<CallsPage />} />}
          <Route path="/ai-chat" element={<AiChatRedirect canAi={(can("ai.access") || can("ai.setup")) && can("ai_widget.use")} />} />
          {can("chat.use") && <Route path="/chat" element={<ChatPage currentUser={currentUser} />} />}
          {/* নোটিশ বোর্ড was removed (team news goes through chat); old links land in chat */}
          <Route path="/notices" element={<Navigate to="/admin/chat" replace />} />
          {(can("ai.access") || can("ai.setup") || can("ai_widget.use")) && (
            <Route path="/agent-actions" element={<AgentActionsPage currentUser={currentUser} />} />
          )}
          {/* the Omni Agent pages were removed (11 Dec 2026): old /admin/ai/… links open AI এজেন্ট */}
          <Route path="/ai/*" element={<Navigate to="/admin/agent-actions" replace />} />
          {/* Old standalone links keep working, redirected into their new home. */}
          <Route path="/directory" element={<Navigate to="/admin/users" replace />} />
          {isSuperAdmin && <Route path="/roles" element={<RolesPage />} />}
          {isSuperAdmin && <Route path="/access" element={<Navigate to="/admin/settings?open=temp-access" replace />} />}
          {canSeeCustomers && (
            <>
              <Route path="/customers" element={<CustomersPage onLoggedOut={handleLoggedOut} currentUser={currentUser} />} />
              <Route path="/customers/:id" element={<CustomerDetailPage onLoggedOut={handleLoggedOut} currentUser={currentUser} />} />
              {/* missed-call bells saved before 23 Dec 2026 carry this address */}
              <Route path="/guests/:id" element={<Navigate to={location.pathname.replace("/guests/", "/customers/")} replace />} />
            </>
          )}
          {can("user_list.view") && (
            <Route path="/users" element={<UsersPage onLoggedOut={handleLoggedOut} currentUser={currentUser} />} />
          )}
          {/* Everyone can open their own profile; other profiles need the Users Profile section. */}
          <Route path="/users/:userId" element={<UserProfilePage currentUser={currentUser} />} />
          {isSuperAdmin && <Route path="/super-admins" element={<Navigate to="/admin/settings?open=super-admins" replace />} />}
          {can("settings.view") && <Route path="/settings" element={<SettingsPage currentUser={currentUser} onLoggedOut={handleLoggedOut} />} />}
          <Route path="/performance" element={isMobile && can("performance.view")
            ? <PerformancePage onLoggedOut={handleLoggedOut} overview />
            : <Navigate to="/admin" replace />} />
          {can("performance.view") && <Route path="/performance/:userId" element={<ExecutivePerformanceDetail onLoggedOut={handleLoggedOut} />} />}
          <Route path="/my-performance" element={isMobile && can("performance.own")
            ? <MyPerformancePage onLoggedOut={handleLoggedOut} />
            : <Navigate to="/admin" replace />} />
          <Route path="*" element={<Navigate to="/admin" replace />} />
              </Routes>
              </Suspense>
            </ErrorBoundary>
          </main>
        {isMobile && (
          <MobileBottomNav
            currentUser={currentUser}
            hidden={barsHidden || barsOff || keyboardOpen}
            onReveal={revealBars}
            onReselect={scrollWorkToTop}
          />
        )}
      </div>
      {/* the AI side panel (user, 19 Dec 2026): docked at the right, the page shrinks beside it */}
      {authed && can("ai_widget.use") && <AiSidePanel currentUser={currentUser} canCall={can("calls.make")} canLead={can("tasks.manual_entry")} />}
      {authed && !isMobile && !can("ai_widget.use") && <FloatingDock canCall={can("calls.make")} />}
      {authed && <SpotHighlighter />}
    </div>
    </MobileBarsContext.Provider>
    </AdminPageTitleProvider>
  );
}

/** Old links /admin/ai-chat?tab=chat&c=… (chat notifications) open that chat;
 *  without a conversation it is the AI chat, as before. */
function AiChatRedirect({ canAi }) {
  const { search } = useLocation();
  const params = new URLSearchParams(search);
  const c = params.get("c");
  const g = params.get("g");
  if (c || g) return <Navigate to={`/admin/chat?${c ? `c=${encodeURIComponent(c)}` : `g=${encodeURIComponent(g)}`}`} replace />;
  return <Navigate to={canAi ? "/admin/agent-actions?tab=chat" : "/admin/chat"} replace />;
}

// Roles only exist inside groups, so the label is the group role (or nothing at all).
function roleLabel(user) {
  return roleLabelOf(user).toLowerCase();
}

function ProfileRow({ icon, label, value }) {
  return (
    <div className="flex items-start gap-2.5">
      <i className={`ti ${icon} mt-0.5 text-[#667085]`} aria-hidden="true" />
      <div className="min-w-0">
        <div className="text-[10px] font-semibold uppercase tracking-wide text-[#98A2B3]">{label}</div>
        <div className="break-words font-semibold text-[#344054]">{value}</div>
      </div>
    </div>
  );
}

const SIDEBAR_DEFAULT = 320;
const SIDEBAR_MIN = 220;
const SIDEBAR_MAX = 480;
const SIDEBAR_FOLD = 150; // dragged narrower than this: folds to icons

// ← → beside the logo (user, 14 Dec 2026: in place of the app name; the top bar that had them is gone)
function HistoryButtons({ vertical = false }) {
  const { canGoBack, canGoForward, goBack, goForward } = useAppHistory();
  const cls = "flex h-8 w-8 items-center justify-center rounded-md text-[#2554C7] transition-colors hover:bg-[#EEF4FF] hover:text-[#173B7A] disabled:cursor-not-allowed disabled:text-[#D0D5DD] disabled:hover:bg-transparent";
  return (
    <div className={`flex ${vertical ? "flex-col" : ""} items-center gap-0.5`}>
      <button type="button" onClick={goBack} disabled={!canGoBack} className={cls} aria-label="আগের পেজে যান" title="আগের পেজে যান">
        <i className="ti ti-arrow-left text-lg" aria-hidden="true" />
      </button>
      <button type="button" onClick={goForward} disabled={!canGoForward} className={cls} aria-label="পরের পেজে যান" title="পরের পেজে যান">
        <i className="ti ti-arrow-right text-lg" aria-hidden="true" />
      </button>
    </div>
  );
}

function Sidebar({ currentUser, onLoggedOut, mobileOpen, setMobileOpen, sidebarExpanded, setSidebarExpanded, aiShow }) {
  const sidebarLocation = useLocation();
  const [profileOpen, setProfileOpen] = useState(false);
  const profileRef = useRef(null);
  const [aiMenuOpen, setAiMenuOpen] = useState(() =>
    sidebarLocation.pathname.startsWith("/admin/agent-actions") || sidebarLocation.pathname.startsWith("/admin/ai")
  );

  useEffect(() => {
    function closeProfile(event) {
      if (profileRef.current && !profileRef.current.contains(event.target)) setProfileOpen(false);
    }
    document.addEventListener("mousedown", closeProfile);
    return () => document.removeEventListener("mousedown", closeProfile);
  }, []);
  const { can, canAnywhere, isSuperAdmin } = usePermissions(currentUser);
  const chatUnread = useChatUnread(can("chat.use"));
  const socialUnread = useSocialUnread(can("social.view"));
  const feedbackUnread = useFeedbackUnread(can("settings.view"));
  const nav = useNavBadges(true); // new since last opened, per section
  const isAdmin = currentUser.role === "admin" || Boolean(currentUser.is_super_admin) || can("tasks.assign");
  // an Overview holder (e.g. a group admin with "Overview dashboard") gets the dashboard like an admin
  const seesDashboard = can("dashboard.view");
  const canAccessEvents = can("events.view") || can("events.create");

  // a communicator's front page (on a PC) is My performance
  const communicatorHome = !isAdmin && !seesDashboard && can("tasks.view") && can("performance.own") && !can("performance.view");
  // AI এজেন্ট: this app's AI pages + the Omni Agent pages, as a sub-menu in this sidebar
  const navItems = [
    ...(communicatorHome ? [{ to: "/admin", label: "ওভারভিউ", icon: "overview", exact: true }] : []),
    ...(!isAdmin && can("tasks.view") ? [{ to: "/admin/tasks", label: "করণীয়", icon: "task", badge: nav.tasks }] : []),
    ...(!isAdmin && can("followups.view") ? [{ to: "/admin/followups", label: "ফলোআপ", icon: "followup", badge: nav.followups }] : []),
    ...(can("dashboard.view") ? [{ to: "/admin", label: "ওভারভিউ", icon: "overview", exact: true }] : []),
    ...(canAccessEvents || canAnywhere("sheets.view") ? [{ to: "/admin/events", label: "প্রোগ্রাম", icon: "program", badge: (nav.events || 0) + (nav.sheets || 0) }] : []),
    ...(can("guests.view") ? [{ to: "/admin/customers", label: "অতিথি", pcSuffix: "প্রোফাইল", icon: "guest-profile", badge: nav.customers }] : []),
    ...(isAdmin && can("tasks.view") ? [{ to: "/admin/tasks", label: "করণীয়", icon: "task", badge: nav.tasks }] : []),
    ...(isAdmin && can("followups.view") ? [{ to: "/admin/followups", label: "ফলোআপ", icon: "followup", badge: nav.followups }] : []),
    ...(can("reports.view") ? [{ to: "/admin/reports", label: "রিপোর্ট", icon: "report", badge: nav.reports }] : []),
    ...(can("groups.view") || can("user_list.view") ? [{ to: "/admin/groups", label: "গ্রুপ", icon: "group", badge: nav.groups }] : []),
    ...(can("social.view") ? [{ to: "/admin/social", label: "ইনবক্স", icon: "social-inbox", badge: socialUnread }] : []),
    ...(can("chat.use") ? [{ to: "/admin/chat", label: "চ্যাট", icon: "chat", badge: chatUnread }] : []),
    ...(can("calls.make") || can("calls.recordings") || can("calls.billing") ? [{ to: "/admin/calls", label: "কল", icon: "calls", ti: "ti-phone-call" }] : []),
    ...(can("user_list.view") ? [{ to: "/admin/users", label: "ইউজার", pcSuffix: "প্রোফাইল", icon: "user-profile" }] : []),
    ...(aiShow.access ? [{ to: "/admin/agent-actions", label: "AI এজেন্ট", icon: "ai-agent", ai: true }] : []),
    ...(isSuperAdmin ? [{ to: "/admin/roles", label: "অনুমতি", icon: "permission" }] : []),
    ...(can("settings.view") ? [{ to: "/admin/settings", label: "সেটিংস", icon: "settings", badge: feedbackUnread }] : []),
  ];

  function isSectionActive(item) {
    const path = sidebarLocation.pathname;
    if (item.exact) return path === item.to;
    if (item.ai) return path.startsWith("/admin/agent-actions") || path.startsWith("/admin/ai");
    if (item.to === "/admin/events") return path === item.to || path.startsWith("/admin/projects/") || path.startsWith("/admin/sheets");
    return path === item.to || path.startsWith(`${item.to}/`);
  }

  // PC: drag the sidebar's right edge to make it wider / narrower (remembered); double-click = normal width;
  // dragging it almost shut folds it to icons only
  const [width, setWidth] = useState(() => {
    const saved = Number(localStorage.getItem("qf_sidebar_width"));
    return saved >= SIDEBAR_MIN && saved <= SIDEBAR_MAX ? saved : SIDEBAR_DEFAULT;
  });
  const [dragging, setDragging] = useState(false);

  function saveWidth(value) {
    setWidth(value);
    try { localStorage.setItem("qf_sidebar_width", String(value)); } catch { /* storage blocked */ }
  }

  function startResize(event) {
    if (event.button !== 0) return;
    event.preventDefault();
    const left = event.currentTarget.parentElement.getBoundingClientRect().left;
    let last = width;
    setDragging(true);
    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";
    const move = (e) => {
      last = Math.round(e.clientX - left);
      setWidth(Math.min(SIDEBAR_MAX, Math.max(SIDEBAR_MIN, last)));
    };
    const stop = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", stop);
      document.body.style.cursor = "";
      document.body.style.userSelect = "";
      setDragging(false);
      if (last < SIDEBAR_FOLD) {
        saveWidth(SIDEBAR_DEFAULT);
        setSidebarExpanded(false);
        localStorage.setItem("qf_sidebar_expanded", "false");
      } else {
        saveWidth(Math.min(SIDEBAR_MAX, Math.max(SIDEBAR_MIN, last)));
      }
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", stop);
  }

  function resizeByKey(event) {
    const step = event.shiftKey ? 40 : 16;
    if (event.key === "ArrowLeft") saveWidth(Math.max(SIDEBAR_MIN, width - step));
    else if (event.key === "ArrowRight") saveWidth(Math.min(SIDEBAR_MAX, width + step));
    else return;
    event.preventDefault();
  }

  function toggleSidebar() {
    setSidebarExpanded((expanded) => {
      const next = !expanded;
      localStorage.setItem("qf_sidebar_expanded", String(next));
      return next;
    });
  }

  return (
    <aside
      style={{ "--qf-sb-w": `${width}px` }}
      className={`qf-sidebar fixed inset-y-0 left-0 z-50 flex w-80 flex-col border-r border-[#E9EDF2] bg-white ${dragging ? "" : "transition-[width,flex-basis,transform] duration-200 ease-in-out"} md:relative md:h-screen md:flex-none md:translate-x-0 ${sidebarExpanded ? "md:w-[var(--qf-sb-w)] md:basis-[var(--qf-sb-w)]" : "md:w-16 md:basis-16"} ${
        mobileOpen ? "translate-x-0" : "-translate-x-full md:translate-x-0"
      }`}
    >
      {sidebarExpanded && (
        <div
          role="separator"
          aria-orientation="vertical"
          aria-label="সাইডবারের প্রস্থ — টেনে বাড়ান / কমান"
          aria-valuemin={SIDEBAR_MIN}
          aria-valuemax={SIDEBAR_MAX}
          aria-valuenow={width}
          tabIndex={0}
          title="টেনে চওড়া / সরু করুন · দুই ক্লিকে আগের মাপে"
          onPointerDown={startResize}
          onDoubleClick={() => saveWidth(SIDEBAR_DEFAULT)}
          onKeyDown={resizeByKey}
          className={`group absolute inset-y-0 -right-1.5 z-10 hidden w-3 cursor-col-resize md:block focus:outline-none`}
        >
          <span className={`absolute inset-y-0 left-1/2 w-0.5 -translate-x-1/2 transition-colors ${dragging ? "bg-[#2554C7]" : "bg-transparent group-hover:bg-[#84ADFF] group-focus-visible:bg-[#2554C7]"}`} />
        </div>
      )}
      {/* Logo */}
      <div className={`flex flex-shrink-0 flex-col px-4 pt-2 ${!sidebarExpanded ? "md:px-2" : ""}`}>
        <div className="flex h-12 items-center justify-between gap-2.5 md:h-11">
        <div className={`flex min-w-0 flex-1 items-center gap-2 ${!sidebarExpanded ? "md:justify-center" : ""}`}>
          <Link to="/admin" className="flex-shrink-0" title="Communication — ওভারভিউ">
            <img src="/icon-192.png" alt="Communication" className="h-10 w-10 flex-shrink-0 rounded-full object-contain" />
          </Link>
          {/* user, 15 Dec 2026: the sidebar open / close button beside the logo, ← → on the right (places swapped) */}
          <button
            type="button"
            onClick={toggleSidebar}
            title={sidebarExpanded ? "সাইডবার বন্ধ করুন" : "সাইডবার খুলুন"}
            aria-label={sidebarExpanded ? "সাইডবার বন্ধ করুন" : "সাইডবার খুলুন"}
            className={`hidden h-8 flex-shrink-0 items-center rounded-lg text-xs font-semibold text-[#667085] transition-colors hover:bg-[#F9FAFB] hover:text-[#2554C7] ${sidebarExpanded ? "md:flex md:w-8 md:justify-center" : "md:hidden"}`}
          >
            <i className={`ti ${sidebarExpanded ? "ti-layout-sidebar-left-collapse" : "ti-layout-sidebar-left-expand"}`} style={{ fontSize: 18 }} aria-hidden="true" />
            <span className="sr-only">{sidebarExpanded ? "সাইডবার বন্ধ করুন" : "সাইডবার খুলুন"}</span>
          </button>
        </div>
        <span className={`hidden flex-shrink-0 ${sidebarExpanded ? "md:flex" : ""}`}><HistoryButtons /></span>
        <button
          onClick={() => setMobileOpen(false)}
          className="rounded-lg p-1 text-xs text-[#667085] hover:bg-[#F9FAFB] md:hidden"
        >
          ✕
        </button>
      </div>
      <button
        type="button"
        onClick={toggleSidebar}
        title="সাইডবার খুলুন"
        aria-label="সাইডবার খুলুন"
        className={`hidden h-8 items-center rounded-lg text-xs font-semibold text-[#667085] transition-colors hover:bg-[#F9FAFB] hover:text-[#2554C7] ${sidebarExpanded ? "md:hidden" : "md:flex md:justify-center"}`}
      >
        <i className="ti ti-layout-sidebar-left-expand" style={{ fontSize: 18 }} aria-hidden="true" />
      </button>
      {!sidebarExpanded && <div className="hidden justify-center md:flex"><HistoryButtons vertical /></div>}
      </div>

      {/* Nav */}
      <nav className={`qf-sidebar-scroll flex-1 overflow-y-auto py-3 ${sidebarExpanded ? "px-3" : "px-3 md:px-2"}`}>
        {!isAdmin && (
          <div className={`mb-1 px-2 text-[10px] font-bold uppercase tracking-wider text-[#98A2B3] ${!sidebarExpanded ? "md:hidden" : ""}`}>
            কাজ
          </div>
        )}
        <ul className="flex flex-col gap-0.5">
          {navItems.map((item) => {
            const sectionActive = isSectionActive(item);
            const rowActive = sectionActive || (item.ai && aiMenuOpen);
            return (
            <li key={item.to}>
              {item.ai ? (
                <button
                  type="button"
                  aria-label={aiMenuOpen ? "AI এজেন্টের অংশ লুকান" : "AI এজেন্টের অংশ দেখান"}
                  aria-expanded={aiMenuOpen}
                  aria-controls="admin-ai-subnav"
                  title={!sidebarExpanded ? item.label : undefined}
                  onClick={() => setAiMenuOpen((open) => !open)}
                  className={`relative flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-left text-[14.5px] font-black tracking-[0.005em] transition-colors ${!sidebarExpanded ? "md:justify-center md:px-2" : ""} ${
                    rowActive
                      ? "bg-[#EEF4FF] text-[#1D3FA8]"
                      : "text-black hover:bg-[#F2F4F7] hover:text-black"
                  }`}
                >
                  {rowActive && (
                    <span className="absolute bottom-1.5 left-0 top-1.5 w-1 rounded-r-full bg-[#2554C7]" aria-hidden="true" />
                  )}
                  <AppIcon name={item.icon} size={19} />
                  <span className={!sidebarExpanded ? "md:hidden" : ""}>{item.label}</span>
                  <i className={`ti ti-chevron-right ml-auto shrink-0 text-[#98A2B3] transition-transform duration-200 ${aiMenuOpen ? "rotate-90" : ""} ${!sidebarExpanded ? "md:hidden" : ""}`} aria-hidden="true" />
                </button>
              ) : (
                <NavLink
                  to={item.to}
                  end={item.exact}
                  title={!sidebarExpanded ? item.label : undefined}
                  className={({ isActive }) =>
                    `relative flex items-center gap-2.5 rounded-lg px-3 py-2 text-[14.5px] font-black tracking-[0.005em] transition-colors ${!sidebarExpanded ? "md:justify-center md:px-2" : ""} ${
                      isActive || sectionActive
                        ? "bg-[#EEF4FF] text-[#1D3FA8]"
                        : "text-black hover:bg-[#F2F4F7] hover:text-black"
                    }`
                  }
                >
                  {({ isActive }) => (
                    <>
                      {(isActive || sectionActive) && (
                        <span className="absolute bottom-1.5 left-0 top-1.5 w-1 rounded-r-full bg-[#2554C7]" aria-hidden="true" />
                      )}
                      {hasAppIcon(item.icon) || !item.ti
                        ? <AppIcon name={item.icon} size={19} />
                        : <i className={`ti ${item.ti} w-[19px] text-center text-[19px] leading-none`} aria-hidden="true" />}
                      {/* PC: "অতিথি প্রোফাইল" / "ইউজার প্রোফাইল" (user, 20 Dec 2026); the phone keeps the short name */}
                      <span className={!sidebarExpanded ? "md:hidden" : ""}>
                        {item.label}{item.pcSuffix && <span className="hidden md:inline"> {item.pcSuffix}</span>}
                      </span>
                      {item.badge > 0 && (
                        <>
                          <span className={`ml-auto min-w-[20px] rounded-full bg-[#D92D20] px-1.5 py-0.5 text-center text-[10.5px] font-bold leading-none text-white ${!sidebarExpanded ? "md:hidden" : ""}`}>
                            {item.badge > 99 ? "99+" : item.badge}
                          </span>
                          {!sidebarExpanded && (
                            <span className="absolute right-0.5 top-0.5 hidden min-w-[16px] rounded-full bg-[#D92D20] px-1 text-center text-[9.5px] font-bold leading-4 text-white ring-2 ring-white md:block">
                              {item.badge > 99 ? "99+" : item.badge}
                            </span>
                          )}
                        </>
                      )}
                    </>
                  )}
                </NavLink>
              )}
              {item.ai && (
                <div id="admin-ai-subnav" hidden={!aiMenuOpen}>
                  <AiSubNav location={sidebarLocation} expanded={sidebarExpanded} show={aiShow} />
                </div>
              )}
            </li>
          )})}
        </ul>
      </nav>

      {/* Footer */}
      <div className={`mt-auto flex-shrink-0 border-t border-[#E9EDF2] p-3 ${!sidebarExpanded ? "md:px-2" : ""}`}>
        <InstallAppButton compact={!sidebarExpanded} />
        {/* user, 14 Dec 2026: one box — picture + username + the bell; with the sidebar closed the picture sits over the bell */}
        <div ref={profileRef} className={`relative mt-2 hidden rounded-lg border border-[#E4E7EC] bg-[#F9FAFB] md:flex ${sidebarExpanded ? "flex-row items-center gap-1 pr-2" : "flex-col items-center gap-2 px-1 py-2"}`}>
          {/* The whole box (picture + name) opens the profile card — not only the picture */}
          <button
            type="button"
            onClick={() => setProfileOpen((open) => !open)}
            title={currentUser.name ? `${currentUser.name} (@${currentUser.username || ""})` : undefined}
            className={`flex min-w-0 cursor-pointer items-center gap-2.5 text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF] ${sidebarExpanded ? "flex-1 rounded-lg px-3 py-2.5 hover:bg-[#F2F4F7]" : "justify-center rounded-full"}`}
            aria-label="প্রোফাইলের বিস্তারিত খুলুন"
            aria-haspopup="dialog"
            aria-expanded={profileOpen}
            data-testid="sidebar-profile-box"
          >
            <ProfileAvatar name={currentUser.name} imageUrl={currentUser.profile_image_url} className="h-8 w-8 flex-shrink-0" fallbackClassName="bg-[#2554C7]" />
            <span className={`min-w-0 flex-1 ${!sidebarExpanded ? "hidden" : ""}`}>
              <span className="block truncate text-xs font-bold text-[#101828]">{currentUser.username || currentUser.name}</span>
              {roleLabel(currentUser) && <span className="block text-[10px] uppercase tracking-wide text-[#98A2B3]">{roleLabel(currentUser)}</span>}
            </span>
          </button>
          <div className="flex-shrink-0"><NotificationBell placement="sidebar" /></div>
          {profileOpen && (
            <div className="absolute bottom-[calc(100%+8px)] left-0 z-[60] w-72 overflow-hidden rounded-xl border border-[#E4E7EC] bg-white text-[#344054] shadow-xl">
              <div className="flex flex-col items-center border-b border-[#E4E7EC] bg-[#F5F8FF] px-5 py-4 text-center">
                <ProfileAvatar name={currentUser.name} imageUrl={currentUser.profile_image_url} className="h-16 w-16 ring-4 ring-white shadow-md" fallbackClassName="bg-[#2554C7] !text-xl" />
                <div className="mt-3 flex w-full flex-col items-center gap-2">
                  <div className="max-w-full truncate text-sm font-extrabold text-[#101828]">{currentUser.name || "প্রোফাইল"}</div>
                  <div className="flex items-center gap-2">
                    {roleLabel(currentUser) && <span className="rounded-full bg-[#E0EAFF] px-2.5 py-1 text-[10px] font-bold uppercase tracking-wide text-[#2554C7]">{roleLabel(currentUser)}</span>}
                    <button
                      type="button"
                      onClick={() => {
                        setProfileOpen(false);
                        onLoggedOut?.();
                      }}
                      className="rounded-full border border-[#D92D20] bg-[#D92D20] px-3 py-1 text-[10px] font-semibold text-white transition hover:border-[#B42318] hover:bg-[#B42318]"
                    >
                      <i className="ti ti-logout" style={{ fontSize: 12 }} aria-hidden="true" />
                      <span className="ml-1">লগআউট</span>
                    </button>
                  </div>
                </div>
              </div>
              <div className="space-y-2.5 px-4 py-3 text-xs">
                {currentUser.email && <ProfileRow icon="ti-mail" label="ইমেইল" value={currentUser.email} />}
                {currentUser.phone && <ProfileRow icon="ti-phone" label="মোবাইল" value={currentUser.phone} />}
                {currentUser.designation && <ProfileRow icon="ti-briefcase" label="পদবি" value={currentUser.designation} />}
              </div>
              <ThemeSegment className="border-t border-[#E4E7EC] px-4 py-2.5" />
              <Link
                to="/admin/settings"
                onClick={() => setProfileOpen(false)}
                className="flex items-center justify-center gap-1.5 border-t border-[#E4E7EC] px-4 py-2.5 text-xs font-bold text-[#2554C7] hover:bg-[#F5F8FF]"
              >
                <i className="ti ti-settings" aria-hidden="true" /> প্রোফাইল সেটিংস
              </Link>
            </div>
          )}
        </div>
        <div className="mt-2 flex flex-col gap-2 rounded-lg border border-[#E4E7EC] bg-[#F9FAFB] px-3 py-3 md:hidden">
          <div className="flex items-center gap-2.5">
            <ProfileAvatar name={currentUser.name} imageUrl={currentUser.profile_image_url} className="h-9 w-9" fallbackClassName="bg-[#2554C7]" />
            <div className="min-w-0">
              <div className="truncate text-xs font-bold text-[#101828]">{currentUser.name}</div>
              {roleLabel(currentUser) && <div className="text-[10px] uppercase tracking-wide text-[#98A2B3]">{roleLabel(currentUser)}</div>}
            </div>
          </div>
          <ThemeSegment />
          <button
            type="button"
            onClick={onLoggedOut}
            className="w-full rounded-lg border border-[#D92D20] bg-[#D92D20] px-3 py-2 text-xs font-bold text-white transition-colors hover:border-[#B42318] hover:bg-[#B42318]"
          >
            লগআউট
          </button>
        </div>
      </div>
    </aside>
  );
}
