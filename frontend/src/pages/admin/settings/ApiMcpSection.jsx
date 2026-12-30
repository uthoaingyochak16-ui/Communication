import usePermissions from "../../../hooks/usePermissions.js";
import useUrlState from "../../../hooks/useUrlState.js";
import ClaudeConnectSection from "./ClaudeConnectSection.jsx";
import PartnerApiSection from "./PartnerApiSection.jsx";

/** Settings → External Database Access: Claude AI connection (every allowed account,
 *  works as that account) and controlled external API keys (Super Admin) as two tabs. */
export default function ApiMcpSection({ onBack, currentUser, initialTab }) {
  const { can } = usePermissions(currentUser);
  const tabs = [
    ...(can("claude.connect") ? [{ key: "claude", label: "Claude AI সংযোগ", icon: "ti-robot", hint: "Claude Desktop দিয়ে নিজের অ্যাকাউন্টের কাজ" }] : []),
    ...(can("api_keys.manage") ? [{ key: "partner", label: "External API কী", icon: "ti-api", hint: "অন্য সফটওয়্যার বা পার্টনারের নিয়ন্ত্রিত API / MCP অ্যাক্সেস" }] : []),
  ];
  const [tab, setTab] = useUrlState("tab", initialTab || tabs[0]?.key || "claude");
  const active = tabs.some((t) => t.key === tab) ? tab : tabs[0]?.key;

  return (
    <div className="mx-auto max-w-4xl px-3 py-3">
      <button onClick={onBack} className="back-button mb-3">সেটিংসে ফিরে যান</button>
      <div className="mb-1 flex items-center gap-2.5">
        <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#F4F3FF] text-[#5925DC]"><i className="ti ti-plug-connected" style={{ fontSize: 20 }} /></span>
        <div>
          <p className="text-xs text-[#667085]">Claude AI বা অন্য সফটওয়্যারকে সীমিত ও নিয়ন্ত্রিত API অ্যাক্সেস দিন</p>
        </div>
      </div>
      {tabs.length > 1 && (
        <div className="my-3 flex gap-1 rounded-xl bg-[#F2F4F7] p-1">
          {tabs.map((t) => (
            <button key={t.key} type="button" onClick={() => setTab(t.key)}
              className={`flex flex-1 items-center justify-center gap-1.5 rounded-lg px-3 py-2 text-[12.5px] font-bold transition ${active === t.key ? "bg-white text-[#101828] shadow-sm" : "text-[#667085] hover:text-[#344054]"}`}
              title={t.hint}>
              <i className={`ti ${t.icon}`} style={{ fontSize: 16 }} aria-hidden="true" /> {t.label}
            </button>
          ))}
        </div>
      )}
      <div className="-mx-3">
        {active === "claude" && <ClaudeConnectSection />}
        {active === "partner" && <PartnerApiSection />}
      </div>
    </div>
  );
}
