import { useNavigate } from "react-router-dom";

/** Buttons under an AI answer that open the right page / setting. */
export default function ChatActions({ actions, compact = false, onNavigate }) {
  const navigate = useNavigate();
  if (!actions?.length) return null;
  return (
    <div className={`flex flex-wrap gap-1.5 whitespace-normal ${compact ? "mt-2" : "mt-3"}`}>
      {actions.map((a) => (
        <button
          key={a.to}
          type="button"
          title={a.desc || a.to}
          onClick={() => { navigate(a.to); onNavigate?.(a); }}
          className={`inline-flex items-center gap-1 rounded-full border border-[#B2CCFF] bg-[#EEF4FF] font-bold text-[#2554C7] hover:bg-[#E0EAFF] ${compact ? "px-2.5 py-1 text-[11px]" : "px-3 py-1.5 text-xs"}`}
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" className="h-3 w-3">
            <path d="M7 17L17 7M9 7h8v8" />
          </svg>
          {a.label}
        </button>
      ))}
    </div>
  );
}
