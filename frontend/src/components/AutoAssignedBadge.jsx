// Shown on a lead that was handed straight to the communicator who already
// handled this guest in an earlier event (backend: lead_routing.py).
export default function AutoAssignedBadge({ task, className = "" }) {
  if (!task?.auto_assigned) return null;
  const source = task.auto_assign_source || "";
  const hint = source
    ? `পূর্ববর্তী "${source}"-এর বাণীবাহকের কাছে স্বয়ংক্রিয়ভাবে এসাইন হয়েছে`
    : "পূর্ববর্তী প্রোগ্রামের বাণীবাহকের কাছে স্বয়ংক্রিয়ভাবে এসাইন হয়েছে";
  return (
    <span
      title={hint}
      className={`inline-flex max-w-full items-center gap-1 whitespace-normal break-words rounded-md bg-violet-50 px-1.5 py-0.5 text-[10px] font-bold leading-tight text-violet-700 ring-1 ring-inset ring-violet-200 ${className}`}
    >
      স্বয়ংক্রিয় এসাইন{source ? ` · ${source} থেকে` : ""}
    </span>
  );
}
