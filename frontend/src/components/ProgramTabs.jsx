import { useNavigate } from "react-router-dom";
import AppIcon from "./AppIcon.jsx";

/** প্রোগ্রাম | শিট — the two tabs at the left of the Program page's toolbar (sheets live inside the Program section).
 *  active: "programs" | "sheets"; a tab is shown only when the person may open it. */
export default function ProgramTabs({ active, showPrograms = true, showSheets = true, badges = {} }) {
  const navigate = useNavigate();
  const tabs = [
    showPrograms && { key: "programs", label: "প্রোগ্রাম", icon: "program", to: "/admin/events" },
    showSheets && { key: "sheets", label: "শিট", icon: "sheet", to: "/admin/events?tab=sheets" },
  ].filter(Boolean);
  return (
    <div role="tablist" aria-label="প্রোগ্রাম ও শিট" className="inline-flex flex-shrink-0 items-center gap-0.5 rounded-xl bg-[#EEF1F5] p-1">
      {tabs.map((t) => {
        const on = t.key === active;
        return (
          <button key={t.key} type="button" role="tab" aria-selected={on} onClick={() => !on && navigate(t.to)}
            className={`relative flex h-8 items-center gap-1.5 rounded-lg px-3.5 text-[13px] font-bold transition-[background-color,color,box-shadow] duration-150 focus:outline-none focus-visible:ring-2 focus-visible:ring-[#2554C7]/40 ${
              on ? "bg-white text-[#1D3FA8] shadow-[0_1px_2px_rgba(16,24,40,0.08),0_1px_3px_rgba(16,24,40,0.06)]" : "text-[#475467] hover:text-[#101828]"}`}>
            <AppIcon name={t.icon} size={15} className={on ? "text-[#1D3FA8]" : "text-[#667085]"} />
            {t.label}
            {badges[t.key] > 0 && (
              <span className="min-w-[18px] rounded-full bg-[#D92D20] px-1 text-center text-[10px] font-bold leading-[18px] text-white">
                {badges[t.key] > 99 ? "99+" : badges[t.key]}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}
