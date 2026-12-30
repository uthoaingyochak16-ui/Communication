import { useState } from "react";

/** Small tabs inside one knowledge page (two related lists on one page instead of two menu items). */
export default function KbTabs({ tabs, initial }) {
  const [tab, setTab] = useState(initial || tabs[0].key);
  const current = tabs.find((t) => t.key === tab) || tabs[0];
  return (
    <div className="space-y-3">
      <div className="inline-flex rounded-lg bg-[#F2F4F7] p-0.5" role="tablist">
        {tabs.map((t) => (
          <button key={t.key} type="button" role="tab" aria-selected={tab === t.key} onClick={() => setTab(t.key)}
            className={`rounded-md px-3 py-1.5 text-xs font-bold ${tab === t.key ? "bg-white text-[#1D3FA8] shadow-sm" : "text-[#475467]"}`}>
            {t.label}
          </button>
        ))}
      </div>
      {current.render()}
    </div>
  );
}
