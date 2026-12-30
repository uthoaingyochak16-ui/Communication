import { useState } from "react";
import { Link } from "react-router-dom";
import { aiItemActive, aiItemPath, visibleAiNav } from "../omni/nav.js";

const DEFAULT_TAB = "social";

/** The AI এজেন্ট section's menu, under its item in the main sidebar (shown while its parent is expanded).
 *  Groups are an accordion, one open at a time; the group holding the current page opens by itself on every page
 *  change, and a click on an open group closes it (a dot then still marks where the current page is).
 *  Layout: a guide line under the main item's icon; each group's items hang on a second line under the group icon,
 *  so every item icon starts where its group's label starts. On a narrow (icon-only) sidebar the menu is hidden. */
export default function AiSubNav({ location, expanded, show }) {
  const groups = visibleAiNav(show);
  // hidden items count too: an old link (?s=rules) or a page's own tab (?s=lessons) still belongs to its group
  const all = visibleAiNav(show, true);
  const currentKey = all.find((g) => g.items.some((it) => aiItemActive(it, location, DEFAULT_TAB)))?.key || null;
  // a hidden page with `under` marks that menu item as current
  const currentUnder = all.flatMap((g) => g.items).find((it) => it.under && aiItemActive(it, location, DEFAULT_TAB))?.under;
  const [openKey, setOpenKey] = useState(currentKey);
  // Open the current page's group when the page changes (state adjusted during render, no effect needed).
  const locKey = location.pathname + location.search;
  const [seenLoc, setSeenLoc] = useState(locKey);
  if (seenLoc !== locKey) {
    setSeenLoc(locKey);
    if (currentKey) setOpenKey(currentKey);
  }

  return (
    <div className={`mb-1.5 mt-0.5 ${!expanded ? "md:hidden" : ""}`}>
      <ul className="ml-[21px] flex flex-col gap-px border-l border-[#EAECF0] pl-1.5">
        {groups.map((g) => {
          const open = openKey === g.key;
          const holdsCurrent = g.key === currentKey;
          const panelId = `ai-nav-${g.key}`;
          return (
            <li key={g.key}>
              <button type="button" aria-expanded={open} aria-controls={panelId}
                onClick={() => setOpenKey(open ? null : g.key)} title={g.hint}
                className={`flex h-8 w-full items-center gap-2 rounded-md px-2 text-left text-[13px] font-semibold transition-colors hover:bg-[#F2F4F7] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF] ${
                  holdsCurrent ? "text-[#1D3FA8]" : "text-[#344054] hover:text-[#101828]"}`}>
                <i className={`ti ${g.icon} w-4 shrink-0 text-center ${holdsCurrent ? "text-[#1D3FA8]" : "text-[#667085]"}`} style={{ fontSize: 16 }} aria-hidden="true" />
                <span className="min-w-0 flex-1 truncate">{g.group}</span>
                {holdsCurrent && !open && <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-[#2554C7]" aria-label="এখানে খোলা পেজ আছে" />}
                <i className={`ti ti-chevron-right shrink-0 text-[#98A2B3] transition-transform duration-200 ${open ? "rotate-90" : ""}`} style={{ fontSize: 14 }} aria-hidden="true" />
              </button>
              {/* grid-rows 0fr → 1fr: a smooth height animation without measuring */}
              <div id={panelId} className={`grid transition-[grid-template-rows] duration-200 ease-out ${open ? "grid-rows-[1fr]" : "grid-rows-[0fr]"}`}>
                <div className="min-h-0 overflow-hidden" inert={!open}>
                  <ul className="mb-1.5 ml-4 mt-px flex flex-col gap-px border-l border-[#EAECF0] pl-2">
                    {g.items.map((it, i) => {
                      const to = aiItemPath(it);
                      const on = aiItemActive(it, location, DEFAULT_TAB) || (!!it.social && it.social === currentUnder);
                      const newSection = it.section && it.section !== g.items[i - 1]?.section;
                      return (
                        <li key={to}>
                          {newSection && (
                            <div className="truncate px-2 pb-0.5 pt-2 text-[11px] font-semibold text-[#98A2B3]">{it.section}</div>
                          )}
                          <Link to={to} aria-current={on ? "page" : undefined} title={it.label}
                            className={`relative flex h-8 items-center gap-2 rounded-md px-2 text-[13px] transition-colors ${
                              on ? "bg-[#EEF4FF] font-semibold text-[#1D3FA8]" : "font-medium text-[#475467] hover:bg-[#F2F4F7] hover:text-[#101828]"}`}>
                            {on && <span className="absolute -left-[9px] bottom-1.5 top-1.5 w-0.5 rounded-full bg-[#2554C7]" aria-hidden="true" />}
                            <i className={`ti ${it.icon} w-4 shrink-0 text-center ${on ? "text-[#1D3FA8]" : "text-[#98A2B3]"}`} style={{ fontSize: 15 }} aria-hidden="true" />
                            <span className="min-w-0 truncate">{it.label}</span>
                          </Link>
                        </li>
                      );
                    })}
                  </ul>
                </div>
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
