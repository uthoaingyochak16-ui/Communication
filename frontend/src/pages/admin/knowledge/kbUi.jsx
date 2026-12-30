import { useEffect, useRef } from "react";

// Shared pieces of the knowledge pages: status badges, a side drawer, a field-by-field diff, empty / error states.

export const INPUT = "w-full rounded-lg border border-[#D0D5DD] bg-white px-3 py-2 text-sm text-[#101828] outline-none transition placeholder:text-[#98A2B3] focus:border-[#2554C7] focus:ring-2 focus:ring-[#EEF4FF] disabled:bg-[#F9FAFB]";
// a toolbar control (filter select / search): sizes to its content, one 32px row with the others
export const CTRL = "h-8 rounded-lg border border-[#D0D5DD] bg-white px-2.5 text-xs text-[#344054] outline-none transition hover:border-[#98A2B3] focus:border-[#2554C7] focus:ring-2 focus:ring-[#EEF4FF]";
export const LABEL = "mb-1 block text-xs font-bold text-[#344054]";

const TONE = {
  green: "bg-[#ECFDF3] text-[#067647] ring-[#ABEFC6]", amber: "bg-[#FFFAEB] text-[#B54708] ring-[#FEDF89]",
  red: "bg-[#FEF3F2] text-[#B42318] ring-[#FECDCA]", gray: "bg-[#F2F4F7] text-[#475467] ring-[#EAECF0]",
  blue: "bg-[#EEF4FF] text-[#1D3FA8] ring-[#C7D7FE]", purple: "bg-[#F4F3FF] text-[#5925DC] ring-[#D9D6FE]",
};

export function Pill({ tone = "gray", children, title }) {
  return <span title={title} className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-[11px] font-bold ring-1 ring-inset ${TONE[tone]}`}>{children}</span>;
}

export const CLASS_LABEL = { static: "স্থির", slow: "মাঝে মাঝে বদলায়" };
export const STATUS = { active: ["চালু", "green"], pending: ["অনুমোদন বাকি", "amber"], draft: ["খসড়া", "gray"], archived: ["আর্কাইভ", "gray"] };
export const FLAG = {
  expired: ["মেয়াদ শেষ", "red", "শেষের তারিখ পেরিয়ে গেছে — AI এটা ব্যবহার করছে না"],
  not_yet: ["এখনো শুরু হয়নি", "blue", "শুরুর তারিখ আসেনি — AI এখনো ব্যবহার করছে না"],
  review_overdue: ["যাচাই বাকি", "amber", "যাচাইয়ের তারিখ পেরিয়ে গেছে"],
  never_reviewed: ["কখনো যাচাই হয়নি", "gray", "কেউ এখনো যাচাই করেননি"],
  no_review_date: ["যাচাইয়ের তারিখ নেই", "amber", "মাঝে মাঝে বদলায় এমন তথ্যের যাচাইয়ের তারিখ দরকার"],
  pending: ["অনুমোদন বাকি", "amber", "পরিবর্তন অনুমোদনের অপেক্ষায়"],
  index_failed: ["ইনডেক্স ব্যর্থ", "red", "খোঁজার তালিকায় তোলা যায়নি — আবার চেষ্টা করুন"],
  deleted: ["মোছা", "red", "মুছে ফেলা — ফিরিয়ে আনা যায়"],
};
export const VAR_STATE = { fresh: ["সঠিক", "green"], stale: ["পুরনো", "amber"], missing: ["মান নেই", "red"], deleted: ["মোছা", "red"] };
export const ACTION = {
  create: ["তৈরি", "blue"], update: ["সম্পাদনা", "purple"], delete: ["মোছা", "red"], restore: ["ফেরত", "green"],
  rollback: ["আগের ভার্সনে", "purple"], approve: ["অনুমোদন", "green"], reject: ["বাতিল", "red"], propose: ["প্রস্তাব", "amber"],
  review: ["যাচাই", "gray"], import: ["ইমপোর্ট", "blue"],
};
export const FIELD_LABEL = {
  question: "প্রশ্ন", answer: "উত্তর", keywords: "অন্য শব্দ", category: "বিভাগ", enabled: "AI ব্যবহার করবে", data_class: "ধরন",
  status: "অবস্থা", valid_from: "শুরু", valid_to: "শেষ", review_due: "যাচাইয়ের তারিখ", owner_id: "দায়িত্বে", tags: "ট্যাগ",
  deleted: "মোছা", key: "কী", label: "নাম", value: "মান", value_type: "মানের ধরন", unit: "একক", fresh_hours: "সঠিক থাকে (ঘণ্টা)", fresh_minutes: "সঠিক থাকে (মিনিট)", fresh_value: "সঠিক থাকে", fresh_unit: "সময়ের একক", fresh_text: "সঠিক থাকে",
  description: "বিবরণ", value_updated_at: "মান বদলের সময়", source: "উৎস", source_ref: "উৎসের সূত্র", file_id: "ফাইল",
};

export const when = (iso) => (iso ? new Date(iso).toLocaleString("bn-BD", { dateStyle: "medium", timeStyle: "short" }) : "—");
export const day = (iso) => (iso ? new Date(iso).toLocaleDateString("bn-BD", { dateStyle: "medium" }) : "—");

/** Right-side panel; Escape or the backdrop closes it, focus moves into it. */
export function Drawer({ title, onClose, children, footer, wide }) {
  const ref = useRef(null);
  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    ref.current?.focus();
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-[60] flex justify-end bg-black/30" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <aside ref={ref} tabIndex={-1} role="dialog" aria-modal="true" aria-label={title}
        className={`flex h-full w-full flex-col bg-white shadow-2xl outline-none ${wide ? "sm:max-w-3xl" : "sm:max-w-xl"}`}>
        <header className="flex items-center justify-between gap-3 border-b border-[#EAECF0] px-5 py-3">
          <h2 className="min-w-0 truncate text-[15px] font-bold text-[#101828]">{title}</h2>
          <button type="button" onClick={onClose} aria-label="বন্ধ" className="rounded-lg p-1.5 text-[#667085] hover:bg-[#F2F4F7]"><i className="ti ti-x text-lg" aria-hidden="true" /></button>
        </header>
        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">{children}</div>
        {footer && <footer className="flex flex-wrap items-center gap-2 border-t border-[#EAECF0] px-5 py-3">{footer}</footer>}
      </aside>
    </div>
  );
}

const show = (v) => (v === null || v === undefined || v === "" ? "—" : Array.isArray(v) ? v.join(", ") || "—" : typeof v === "boolean" ? (v ? "হ্যাঁ" : "না") : String(v));

/** Field-by-field difference between two snapshots. */
export function Diff({ before, after, fields }) {
  const keys = fields || Object.keys({ ...(before || {}), ...(after || {}) }).filter((k) => show(before?.[k]) !== show(after?.[k]) && k !== "version");
  if (!keys.length) return <p className="text-xs text-[#667085]">কোনো লেখা বদলায়নি।</p>;
  return (
    <dl className="space-y-2">
      {keys.map((k) => (
        <div key={k} className="rounded-lg border border-[#EAECF0] p-2">
          <dt className="mb-1 text-[11px] font-bold text-[#475467]">{FIELD_LABEL[k] || k}</dt>
          <dd className="grid gap-1 text-xs sm:grid-cols-2">
            <div className="whitespace-pre-wrap break-words rounded bg-[#FEF3F2] px-2 py-1 text-[#912018]"><span className="sr-only">আগে: </span>{show(before?.[k])}</div>
            <div className="whitespace-pre-wrap break-words rounded bg-[#ECFDF3] px-2 py-1 text-[#05603A]"><span className="sr-only">পরে: </span>{show(after?.[k])}</div>
          </dd>
        </div>
      ))}
    </dl>
  );
}

export function Empty({ icon = "ti-database-off", title, children }) {
  return (
    <div className="px-4 py-12 text-center">
      <i className={`ti ${icon} text-3xl text-[#98A2B3]`} aria-hidden="true" />
      <p className="mt-2 text-sm font-bold text-[#344054]">{title}</p>
      {children && <p className="mx-auto mt-1 max-w-md text-xs text-[#667085]">{children}</p>}
    </div>
  );
}

export function ErrorBox({ children, onRetry }) {
  if (!children) return null;
  return (
    <div role="alert" className="flex flex-wrap items-center gap-2 rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs font-semibold text-[#B42318]">
      <i className="ti ti-alert-circle" aria-hidden="true" /> <span className="min-w-0 flex-1">{children}</span>
      {onRetry && <button type="button" onClick={onRetry} className="font-bold underline">আবার চেষ্টা</button>}
    </div>
  );
}

export function Loading({ label = "লোড হচ্ছে…" }) {
  return <div className="py-10 text-center text-sm text-[#667085]" role="status"><i className="ti ti-loader-2 mr-1 animate-spin" aria-hidden="true" />{label}</div>;
}

export function Btn({ tone = "primary", className = "", ...props }) {
  const base = "inline-flex h-8 items-center justify-center gap-1.5 whitespace-nowrap rounded-lg px-3 text-xs font-bold transition disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF]";
  const tones = {
    primary: "bg-[#2554C7] text-white hover:bg-[#1D3FA8]", outline: "border border-[#D0D5DD] bg-white text-[#344054] hover:border-[#84ADFF] hover:bg-[#F5F8FF]",
    ghost: "text-[#2554C7] hover:bg-[#EEF4FF]", danger: "border border-[#FDA29B] bg-white text-[#B42318] hover:bg-[#FEF3F2]",
  };
  return <button type="button" {...props} className={`${base} ${tones[tone]} ${className}`} />;
}

export function errText(err, fallback = "কাজটি করা যায়নি") {
  const d = err?.response?.data?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map((x) => x.msg).join("; ");
  return err?.message && !err.response ? "সার্ভারে পৌঁছানো যায়নি — ইন্টারনেট দেখুন" : fallback;
}
