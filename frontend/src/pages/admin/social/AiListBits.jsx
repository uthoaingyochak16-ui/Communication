import { Btn } from "../ui.jsx";

// Small pieces of the numbered read-only lists (রেডি উত্তর, নিষেধাজ্ঞা): the serial badge, comma words as chips,
// an icon button (44 px on a phone), and the editor — in place on a wide screen, a bottom sheet on a phone.

const FOCUS = "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF]";

/** The row's serial number in Bangla digits. */
export function Serial({ n, muted = false }) {
  return (
    <span aria-hidden="true"
      className={`flex h-7 w-7 flex-shrink-0 items-center justify-center rounded-full text-xs font-bold tabular-nums ${muted ? "bg-[#F2F4F7] text-[#98A2B3]" : "bg-[#EEF4FF] text-[#1D3FA8]"}`}>
      {n.toLocaleString("bn-BD")}
    </span>
  );
}

/** Comma-separated words as plain text — the whole list, one readable paragraph (no boxes). */
export function Chips({ text, empty }) {
  const words = String(text || "").split(/[,،]/).map((w) => w.trim()).filter(Boolean);
  if (!words.length) return <span className="text-xs text-[#98A2B3]">{empty}</span>;
  return <p className="break-words text-[13px] leading-6 text-[#475467]">{words.join(", ")}</p>;
}

/** A square icon button with a label for screen readers: 44 px on a phone, 32 px from `sm`. */
export function IconAction({ icon, label, onClick, danger = false, disabled = false }) {
  return (
    <button type="button" onClick={onClick} disabled={disabled} aria-label={label} title={label}
      className={`flex h-11 w-11 items-center justify-center rounded-lg text-[#667085] motion-safe:transition-colors disabled:cursor-not-allowed disabled:opacity-40 sm:h-8 sm:w-8 ${FOCUS} ${danger
        ? "hover:bg-[#FEF3F2] hover:text-[#D92D20]" : "hover:bg-[#EEF4FF] hover:text-[#2554C7]"}`}>
      <i className={`ti ${icon}`} style={{ fontSize: 17 }} aria-hidden="true" />
    </button>
  );
}

/** The editor of one row: a highlighted block in the list on a wide screen; a bottom sheet (above the app's bottom
 *  bar) on a phone. Escape cancels. */
export function EditSheet({ title, children, onCancel, onSave, canSave }) {
  return (
    <>
      <div className="fixed inset-0 z-[90] bg-[#101828]/40 sm:hidden" onClick={onCancel} aria-hidden="true" />
      <div role="dialog" aria-label={title} onKeyDown={(e) => e.key === "Escape" && onCancel()}
        className="fixed inset-x-0 bottom-0 z-[91] max-h-[85vh] overflow-y-auto rounded-t-2xl bg-white px-4 pb-[max(1rem,env(safe-area-inset-bottom))] pt-2 shadow-2xl
          sm:static sm:z-auto sm:max-h-none sm:overflow-visible sm:rounded-none sm:border-l-4 sm:border-[#2554C7] sm:bg-[#F5F8FF] sm:pb-4 sm:pt-4 sm:shadow-none">
        <div className="mx-auto mb-3 h-1 w-10 rounded-full bg-[#D0D5DD] sm:hidden" aria-hidden="true" />
        <p className="mb-3 text-sm font-bold text-[#101828]">{title}</p>
        <div className="space-y-3">{children}</div>
        <div className="mt-4 flex justify-end gap-2">
          <Btn variant="outline" className="h-11 flex-1 sm:h-8 sm:flex-none" onClick={onCancel}>বাতিল</Btn>
          <Btn className="h-11 flex-1 sm:h-8 sm:flex-none" disabled={!canSave} onClick={onSave}><i className="ti ti-check" aria-hidden="true" />সংরক্ষণ</Btn>
        </div>
      </div>
    </>
  );
}
