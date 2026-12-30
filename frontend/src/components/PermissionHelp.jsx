import { useRef, useState } from "react";
import { createPortal } from "react-dom";

/**
 * A permission's name with its documentation on hover (or tap / keyboard
 * focus): what it is, what the person can do when it is ticked, and what
 * happens without it. `permission` is a catalog item from /api/roles/permissions
 * ({ key, label, what, allows, without, project_scoped }).
 */
export default function PermissionLabel({ permission, className = "" }) {
  const ref = useRef(null);
  const [pos, setPos] = useState(null);
  const hasDoc = Boolean(permission.what || permission.allows?.length || permission.without);

  function show() {
    if (!hasDoc || !ref.current) return;
    const r = ref.current.getBoundingClientRect();
    const width = Math.min(320, window.innerWidth - 24);
    const left = Math.max(12, Math.min(r.left, window.innerWidth - width - 12));
    const below = r.bottom + 8;
    // flip above when there is no room below
    const top = below + 220 > window.innerHeight && r.top > 240 ? null : below;
    setPos({ left, width, top, bottom: top == null ? window.innerHeight - r.top + 8 : null });
  }
  const hide = () => setPos(null);

  return (
    <span
      ref={ref}
      className={`inline-flex items-start gap-1 ${className}`}
      onMouseEnter={show}
      onMouseLeave={hide}
      onFocus={show}
      onBlur={hide}
    >
      <span>{permission.label}</span>
      {hasDoc && (
        <button
          type="button"
          tabIndex={0}
          aria-label={`${permission.label} — বিস্তারিত`}
          onClick={(e) => { e.preventDefault(); e.stopPropagation(); show(); }}
          className="mt-[1px] inline-flex h-4 w-4 flex-shrink-0 items-center justify-center rounded-full text-[#98A2B3] hover:text-[#2554C7]"
        >
          <i className="ti ti-info-circle text-[13px]" aria-hidden="true" />
        </button>
      )}
      {pos && createPortal(
        <div
          role="tooltip"
          className="pointer-events-none fixed z-[400] rounded-xl border border-[#D0D5DD] bg-white p-3 text-left text-[12px] leading-snug text-[#344054] shadow-2xl"
          style={{ left: pos.left, width: pos.width, ...(pos.top != null ? { top: pos.top } : { bottom: pos.bottom }) }}
        >
          <div className="mb-1 text-[13px] font-black text-[#101828]">{permission.label}</div>
          {permission.what && <p className="mb-2 text-[#475467]">{permission.what}</p>}
          {permission.allows?.length > 0 && (
            <>
              <div className="mb-0.5 text-[11px] font-bold text-[#067647]">টিক দিলে যা করতে পারবে</div>
              <ul className="mb-2 space-y-0.5">
                {permission.allows.map((a) => (
                  <li key={a} className="flex gap-1.5"><span className="text-[#067647]">✓</span><span>{a}</span></li>
                ))}
              </ul>
            </>
          )}
          {permission.without && (
            <>
              <div className="mb-0.5 text-[11px] font-bold text-[#B42318]">টিক না দিলে</div>
              <p className="text-[#475467]">{permission.without}</p>
            </>
          )}
          {permission.project_scoped && (
            <p className="mt-2 rounded-md bg-[#F5F8FF] px-2 py-1 text-[11px] text-[#2554C7]">
              গ্রুপ → সদস্য → “প্রোগ্রাম-ভিত্তিক অনুমতি” থেকে শুধু একটি প্রোগ্রামের জন্যও দেওয়া যায়।
            </p>
          )}
          <div className="mt-2 font-mono text-[10px] text-[#98A2B3]">{permission.key}</div>
        </div>,
        document.body,
      )}
    </span>
  );
}
