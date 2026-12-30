// Small shared building blocks for the group / role / chat pages.
import { createPortal } from "react-dom";
import ProfileAvatar from "../../components/ProfileAvatar.jsx";

export const INPUT =
  "w-full rounded-lg border border-[#D0D5DD] bg-white px-3 py-2 text-sm text-[#101828] outline-none transition focus:border-[#2554C7] focus:ring-2 focus:ring-[#EEF4FF] disabled:bg-[#F9FAFB]";

const BTN_BASE =
  "inline-flex items-center justify-center gap-1.5 rounded-lg px-3 py-2 text-xs font-bold transition disabled:cursor-not-allowed disabled:opacity-50";
const BTN_VARIANTS = {
  primary: "bg-[#2554C7] text-white hover:bg-[#17368F]",
  teal: "bg-[#0E9384] text-white hover:bg-[#107569]",
  outline: "border border-[#D0D5DD] bg-white text-[#344054] hover:border-[#84ADFF] hover:bg-[#EEF4FF]",
  danger: "border border-[#FDA29B] bg-[#FEF3F2] text-[#D92D20] hover:bg-[#FEE4E2]",
  ghost: "text-[#2554C7] hover:bg-[#EEF4FF]",
};

export function Btn({ variant = "primary", className = "", ...props }) {
  return <button type="button" {...props} className={`${BTN_BASE} ${BTN_VARIANTS[variant]} ${className}`} />;
}

const BADGE_TONES = {
  blue: "bg-[#EEF4FF] text-[#17368F]",
  teal: "bg-[#E6F7F5] text-[#0B6E63]",
  gray: "bg-[#F2F4F7] text-[#475467]",
  amber: "bg-[#FFF6E5] text-[#B54708]",
  red: "bg-[#FEF3F2] text-[#B42318]",
  pink: "bg-[#FDF2FA] text-[#C11574]",
};

export function Badge({ tone = "gray", children, className = "" }) {
  return (
    <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-semibold ${BADGE_TONES[tone]} ${className}`}>
      {children}
    </span>
  );
}

export function PageHeader({ subtitle, actions }) {
  return (
    <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
      <div>
        {subtitle && <p className="mt-0.5 max-w-2xl text-xs text-[#667085]">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Card({ className = "", children }) {
  return <div className={`rounded-xl border border-[#E4E7EC] bg-white ${className}`}>{children}</div>;
}

/** flat: no card, for a page that fills the window. */
export function Empty({ children, flat = false }) {
  return <div className={`${flat ? "" : "rounded-xl border border-dashed border-[#D0D5DD] bg-white"} px-4 py-10 text-center text-sm text-[#667085]`}>{children}</div>;
}

export function ErrorLine({ children }) {
  if (!children) return null;
  return <div className="rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs font-medium text-[#D92D20]">{children}</div>;
}

export function Modal({ title, onClose, children, width = "max-w-lg" }) {
  return createPortal(
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/40 p-4" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`max-h-[90vh] w-full ${width} overflow-y-auto rounded-2xl bg-white p-5 shadow-xl`} role="dialog" aria-modal="true" aria-label={title}>
        <div className="mb-4 flex items-center justify-between gap-3">
          <h2 className="text-base font-black text-[#101828]">{title}</h2>
          <button type="button" onClick={onClose} aria-label="বন্ধ" className="rounded-lg p-1 text-[#667085] hover:bg-[#F2F4F7]">
            <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M6 6l12 12M18 6 6 18" /></svg>
          </button>
        </div>
        {children}
      </div>
    </div>,
    document.body,
  );
}

export function Person({ name, imageUrl, sub, size = "h-9 w-9" }) {
  return (
    <div className="flex min-w-0 items-center gap-2.5">
      <ProfileAvatar name={name} imageUrl={imageUrl} className={size} fallbackClassName="bg-[#2554C7]" />
      <div className="min-w-0">
        <div className="truncate text-sm font-bold text-[#101828]">{name}</div>
        {sub && <div className="truncate text-[11px] text-[#667085]">{sub}</div>}
      </div>
    </div>
  );
}

export function errorText(err, fallback = "কিছু একটা সমস্যা হয়েছে। আবার চেষ্টা করুন।") {
  const detail = err?.response?.data?.detail;
  return typeof detail === "string" ? detail : fallback;
}
