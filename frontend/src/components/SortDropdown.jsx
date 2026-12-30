// frontend/src/components/SortDropdown.jsx
export default function SortDropdown({ value, onChange, options }) {
  return (
    // min-w-0: in a tight row the dropdown narrows (its text is cut) instead of pushing the row to a new line
    <label className="flex h-[38px] min-w-0 items-center gap-1.5 rounded-lg border border-[#E4E7EC] bg-white pl-2.5 text-[#344054]" title="সাজান">
      <i className="ti ti-arrows-sort shrink-0 text-base text-[#98A2B3]" aria-hidden="true" />
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        aria-label="সাজান"
        className="h-full min-w-0 truncate rounded-r-lg bg-transparent pr-2 text-xs font-semibold outline-none"
      >
        {options.map((o) => (
          <option key={o.value} value={o.value}>{o.label}</option>
        ))}
      </select>
    </label>
  );
}
