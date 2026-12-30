import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { getCallAccess, listCallEmployees } from "../../../api/calls.js";
import CallBilling from "./CallBilling.jsx";
import CallDetail from "./CallDetail.jsx";
import CallEmployees from "./CallEmployees.jsx";
import CallLive from "./CallLive.jsx";
import CallOverview from "./CallOverview.jsx";
import CallRecents from "./CallRecents.jsx";
import CallRecords from "./CallRecords.jsx";
import CallSettings from "./CallSettings.jsx";
import { ErrorNote, Loading } from "./callsUi.jsx";
import { errText, presetRange } from "./callsFormat.js";

/** কল ম্যানেজমেন্ট (/admin/calls?tab=…): everything about the SIP trunk's calls in one place. */
export default function CallsPage() {
  const [params, setParams] = useSearchParams();
  const [access, setAccess] = useState(null);
  const [error, setError] = useState("");
  const [period, setPeriod] = useState(() => ({ preset: "30d", ...presetRange("30d") }));
  const [employees, setEmployees] = useState([]);
  const [userFilter, setUserFilter] = useState(params.get("user") || "");
  const [openUserId, setOpenUserId] = useState(null);
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => { getCallAccess().then((r) => setAccess(r.data)).catch((e) => setError(errText(e))); }, []);
  useEffect(() => {
    if (!access?.sees_team) return;
    listCallEmployees({ start: period.start, end: period.end }).then((r) => setEmployees(r.data.items)).catch(() => {});
  }, [access?.sees_team, period.start, period.end]);

  const tabs = access ? [
    { key: "recents", label: "কল তালিকা", icon: "ti-history" },
    { key: "overview", label: "ড্যাশবোর্ড", icon: "ti-layout-dashboard" },
    { key: "live", label: "লাইভ কল", icon: "ti-broadcast" },
    { key: "records", label: "কল রেকর্ড", icon: "ti-list-details" },
    ...(access.sees_team ? [{ key: "employees", label: "কর্মী ট্র্যাকিং", icon: "ti-users" }] : []),
    { key: "billing", label: "মাসিক বিল", icon: "ti-receipt" },
    ...(access.can_billing || access.can_recording_settings || access.can_numbers ? [{ key: "settings", label: "রেট ও সীমা", icon: "ti-adjustments" }] : []),
  ] : [];
  const tab = tabs.some((t) => t.key === params.get("tab")) ? params.get("tab") : "recents";
  const callId = Number(params.get("call")) || null;
  const activeTab = useRef(null);
  // the tab row scrolls sideways on phones: keep the open tab in view
  useEffect(() => { activeTab.current?.scrollIntoView({ block: "nearest", inline: "nearest" }); }, [tab]);

  const go = useCallback((key, extra = {}) => {
    const next = new URLSearchParams(params);
    next.set("tab", key);
    Object.entries(extra).forEach(([k, v]) => (v ? next.set(k, v) : next.delete(k)));
    setParams(next);
  }, [params, setParams]);
  const openCall = useCallback((id) => { const next = new URLSearchParams(params); next.set("call", id); setParams(next); }, [params, setParams]);
  const closeCall = useCallback(() => { const next = new URLSearchParams(params); next.delete("call"); setParams(next); }, [params, setParams]);

  if (error) return <div className="mx-auto max-w-3xl p-4"><ErrorNote text={error} /></div>;
  if (!access) return <Loading />;

  return (
    <div className="mx-auto max-w-[1400px] space-y-2.5 sm:space-y-4" data-surface="page">
      <h1 className="sr-only">কল</h1>

      <div className="-mx-3 overflow-x-auto border-b border-[#E4E7EC] px-3 [scrollbar-width:none] sm:mx-0 sm:px-0 [&::-webkit-scrollbar]:hidden">
        <nav className="flex gap-1" role="tablist" aria-label="কল ম্যানেজমেন্টের অংশ">
          {tabs.map((t) => (
            <button key={t.key} ref={tab === t.key ? activeTab : undefined} type="button" role="tab" id={`calls-tab-${t.key}`}
              aria-selected={tab === t.key} aria-controls="calls-panel" onClick={() => go(t.key)}
              className={`-mb-px flex min-h-[44px] flex-shrink-0 items-center gap-1.5 whitespace-nowrap border-b-2 px-3 text-[13.5px] font-semibold transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#2554C7]/40 sm:min-h-[40px] sm:text-[13px] ${
                tab === t.key ? "border-[#2554C7] text-[#1D3FA8]" : "border-transparent text-[#667085] hover:text-[#101828]"}`}>
              <i className={`ti ${t.icon} text-[16px]`} aria-hidden="true" />{t.label}
            </button>
          ))}
        </nav>
      </div>

      <div role="tabpanel" id="calls-panel" aria-labelledby={`calls-tab-${tab}`}>
        {tab === "recents" && <CallRecents access={access} employees={employees} onOpenCall={openCall} refreshKey={refreshKey} />}
        {tab === "overview" && (
          <CallOverview access={access} period={period} setPeriod={setPeriod}
            onOpenEmployee={(id) => { go("employees"); if (id) setOpenUserId(id); }} onOpenRecords={() => go("records")} />
        )}
        {tab === "live" && <CallLive onOpenCall={openCall} />}
        {tab === "records" && (
          <CallRecords access={access} period={period} setPeriod={setPeriod} employees={employees}
            userFilter={userFilter} setUserFilter={setUserFilter} onOpenCall={openCall} refreshKey={refreshKey} />
        )}
        {tab === "employees" && access.sees_team && (
          <CallEmployees access={access} period={period} setPeriod={setPeriod} openUserId={openUserId} setOpenUserId={setOpenUserId}
            onShowCalls={(id) => { setUserFilter(id); go("records"); }} />
        )}
        {tab === "billing" && <CallBilling access={access} onGoSettings={() => go("settings")} />}
        {tab === "settings" && <CallSettings access={access} />}
      </div>

      {callId && (
        <CallDetail id={callId} currency={access.currency} dispositions={access.dispositions} onClose={closeCall}
          onChanged={() => setRefreshKey((k) => k + 1)} onOpenCall={openCall} />
      )}
    </div>
  );
}
