/** A Google Sheet the AI agent created / updated — opens in a new tab. */
export default function SheetLink({ url, title }) {
  if (!url) return null;
  return (
    <a
      href={url}
      target="_blank"
      rel="noreferrer"
      className="mt-2 flex items-center gap-2 whitespace-normal rounded-xl border border-[#ABEFC6] bg-[#ECFDF3] px-3 py-2 text-xs font-bold text-[#067647] hover:bg-[#D1FADF]"
    >
      <i className="ti ti-file-spreadsheet text-base" aria-hidden="true" />
      <span className="min-w-0 flex-1 truncate">{title || "Google Sheet"}</span>
      <span>খুলুন ↗</span>
    </a>
  );
}
