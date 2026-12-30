// Formatters and constants of the কল ম্যানেজমেন্ট section (no components here — keeps fast refresh working).
const BN = "০১২৩৪৫৬৭৮৯";
export const bn = (value) => String(value ?? "").replace(/\d/g, (d) => BN[d]);
export const num = (value, digits = 0) => bn(Number(value || 0).toLocaleString("en-US", { maximumFractionDigits: digits, minimumFractionDigits: digits }));
export const money = (value, cur = "৳") => `${cur}${num(value, 2)}`;

/** 125 → "২:০৫"; 3725 → "১:০২:০৫" */
export function clock(seconds) {
  const s = Math.max(0, Math.round(seconds || 0));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const pad = (n) => String(n).padStart(2, "0");
  return bn(h ? `${h}:${pad(m)}:${pad(s % 60)}` : `${m}:${pad(s % 60)}`);
}

/** 7260 → "২ ঘ ১ মি" — for totals */
export function talkTime(seconds) {
  const s = Math.max(0, Math.round(seconds || 0));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  if (h) return `${bn(h)} ঘ ${bn(m)} মি`;
  if (m) return `${bn(m)} মি ${bn(s % 60)} সে`;
  return `${bn(s)} সে`;
}

export function dateTime(value) {
  if (!value) return "—";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return "—";
  return bn(d.toLocaleString("en-GB", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", hour12: true }));
}

export function timeOnly(value) {
  if (!value) return "—";
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? "—" : bn(d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", hour12: true }));
}

export const dayMonth = (iso) => (iso ? bn(`${iso.slice(8, 10)}/${iso.slice(5, 7)}`) : "");
export const shortDate = (iso) => (iso ? `${dayMonth(iso)}/${bn(iso.slice(0, 4))}` : "");

const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

export function presetRange(key) {
  const today = new Date();
  const start = new Date(today);
  if (key === "today") return { start: iso(today), end: iso(today) };
  if (key === "yesterday") { start.setDate(start.getDate() - 1); return { start: iso(start), end: iso(start) }; }
  if (key === "7d") { start.setDate(start.getDate() - 6); return { start: iso(start), end: iso(today) }; }
  if (key === "month") { start.setDate(1); return { start: iso(start), end: iso(today) }; }
  if (key === "last_month") {
    const first = new Date(today.getFullYear(), today.getMonth() - 1, 1);
    const last = new Date(today.getFullYear(), today.getMonth(), 0);
    return { start: iso(first), end: iso(last) };
  }
  start.setDate(start.getDate() - 29);
  return { start: iso(start), end: iso(today) };
}

export const thisMonth = () => iso(new Date()).slice(0, 7);

export const STATUS = {
  answered: { label: "রিসিভ হয়েছে", icon: "ti-phone-check", cls: "bg-[#ECFDF3] text-[#027A48]" },
  missed: { label: "রিসিভ হয়নি", icon: "ti-phone-x", cls: "bg-[#FFFAEB] text-[#B54708]" },
  failed: { label: "ব্যর্থ", icon: "ti-phone-off", cls: "bg-[#FEF3F2] text-[#B42318]" },
  calling: { label: "রিং হচ্ছে", icon: "ti-phone-calling", cls: "bg-[#EEF4FF] text-[#2554C7]" },
  talking: { label: "কথা চলছে", icon: "ti-phone-call", cls: "bg-[#F0FDF9] text-[#107569]" },
};

export const DISPOSITION_LABELS = {
  interested: "আগ্রহী", not_interested: "আগ্রহী নন", call_back: "পরে কল করতে বলেছেন", wants_to_join: "যোগ দিতে চান",
  wrong_number: "ভুল নম্বর", busy: "ব্যস্ত", no_answer: "ধরেননি", switched_off: "ফোন বন্ধ", other: "অন্যান্য",
};

export function saveBlob(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

export const errText = (err, fallback = "লোড করা যায়নি") => err?.response?.data?.detail || fallback;

// Touch targets: 44px on phones (HIG / Material), a little tighter from sm up. Inputs use 16px text on phones (no iOS zoom).
export const btn = "inline-flex min-h-[44px] items-center justify-center gap-1.5 rounded-xl px-3.5 text-[13px] font-bold transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2554C7]/40 focus-visible:ring-offset-1 disabled:cursor-not-allowed disabled:opacity-50 sm:min-h-[38px] sm:text-[12.5px]";
export const btnPrimary = `${btn} bg-[#2554C7] text-white shadow-sm hover:bg-[#17368F] active:bg-[#17368F]`;
export const btnGhost = `${btn} border border-[#D0D5DD] bg-white text-[#344054] hover:border-[#84ADFF] hover:bg-[#EEF4FF] active:bg-[#E0EAFF]`;
export const inputCls = "min-h-[44px] w-full rounded-xl border border-[#D0D5DD] bg-white px-3 text-[16px] text-[#101828] outline-none transition-colors duration-150 focus:border-[#2554C7] focus:ring-2 focus:ring-[#2554C7]/15 sm:min-h-[38px] sm:text-[13px]";
/** Text link styled as a 44px tap target on phones (card header actions such as “সব কল →”). */
export const linkBtn = "inline-flex min-h-[44px] items-center gap-1 rounded-lg px-2 text-[12.5px] font-bold text-[#2554C7] hover:bg-[#EEF4FF] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2554C7]/40 sm:min-h-[32px]";
