import { THEMES, useTheme } from "../theme/theme.js";

/** The theme row of the profile menu (top-right avatar; on a phone the side menu's user card):
 *  "থিম" + two small buttons — light / dark. Saves at once. */
export function ThemeSegment({ className = "" }) {
  const [choice, , setTheme] = useTheme();
  return (
    <div className={`flex items-center justify-between gap-3 ${className}`}>
      <span className="flex items-center gap-2 text-xs font-semibold text-[#344054]">
        <i className="ti ti-palette text-[#667085]" aria-hidden="true" />থিম
      </span>
      <div role="radiogroup" aria-label="থিম" className="inline-flex rounded-lg bg-[#F2F4F7] p-0.5" data-theme-segment>
        {THEMES.map(([key, label, icon]) => (
          <button key={key} type="button" role="radio" aria-checked={choice === key} aria-label={label} title={label}
            onClick={() => setTheme(key)} data-theme-choice={key}
            className={`flex h-8 w-9 items-center justify-center rounded-md transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF] ${choice === key
              ? "bg-white text-[#1D3FA8] shadow-sm" : "text-[#667085] hover:text-[#101828]"}`}>
            <i className={`ti ${icon} text-base`} aria-hidden="true" />
          </button>
        ))}
      </div>
    </div>
  );
}

/** Light / dark — two buttons (Settings → চেহারা). Saves at once. */
export function ThemeChoice() {
  const [choice, , setTheme] = useTheme();
  return (
    <div role="radiogroup" aria-label="চেহারা" className="grid grid-cols-2 gap-2">
      {THEMES.map(([key, label, icon]) => (
        <button key={key} type="button" role="radio" aria-checked={choice === key} onClick={() => setTheme(key)}
          className={`flex flex-col items-center gap-2 rounded-xl border px-3 py-4 text-sm font-semibold transition-colors ${choice === key
            ? "border-[#2554C7] bg-[#EEF4FF] text-[#1D3FA8] ring-2 ring-[#D1E0FF]" : "border-[#E4E7EC] bg-white text-[#344054] hover:border-[#B2CCFF]"}`}>
          <i className={`ti ${icon} text-2xl`} aria-hidden="true" />{label}
        </button>
      ))}
    </div>
  );
}
