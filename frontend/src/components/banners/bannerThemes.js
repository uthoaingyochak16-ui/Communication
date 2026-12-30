// Banner looks: 12 background templates, topics, icons and 12 ready-made banners.
// Keys must match the backend (routers/banners.py BACKGROUNDS / KINDS).

const dots = "radial-gradient(rgba(255,255,255,.10) 1px, transparent 1.4px) 0 0 / 14px 14px";
const rings = "radial-gradient(circle at 88% 18%, rgba(255,255,255,.20) 0 16%, transparent 16.5%), radial-gradient(circle at 96% 92%, rgba(255,255,255,.12) 0 22%, transparent 22.5%)";
const waves = "radial-gradient(120% 80% at 100% 100%, rgba(255,255,255,.16) 0 30%, transparent 30.5%), radial-gradient(90% 70% at 110% 110%, rgba(255,255,255,.10) 0 45%, transparent 45.5%)";
const soft = "radial-gradient(circle at 90% 10%, rgba(255,255,255,.7) 0 18%, transparent 18.5%)";

export const BACKGROUNDS = [
  { key: "ocean", label: "সাগর নীল", css: `${rings}, linear-gradient(135deg, #1E3A8A 0%, #2554C7 55%, #3B82F6 100%)`, text: "light" },
  { key: "royal", label: "রাজকীয় বেগুনি", css: `${waves}, linear-gradient(135deg, #312E81 0%, #6D28D9 60%, #A855F7 100%)`, text: "light" },
  { key: "sunset", label: "সূর্যাস্ত", css: `${rings}, linear-gradient(135deg, #9A3412 0%, #EA580C 55%, #FBBF24 100%)`, text: "light" },
  { key: "forest", label: "সবুজ বন", css: `${waves}, linear-gradient(135deg, #064E3B 0%, #059669 60%, #34D399 100%)`, text: "light" },
  { key: "rose", label: "গোলাপি", css: `${rings}, linear-gradient(135deg, #881337 0%, #E11D48 60%, #FB7185 100%)`, text: "light" },
  { key: "night", label: "রাতের আকাশ", css: `${dots}, linear-gradient(135deg, #0F172A 0%, #1E293B 55%, #334155 100%)`, text: "light" },
  { key: "aurora", label: "অরোরা", css: `${waves}, linear-gradient(120deg, #0EA5E9 0%, #6366F1 50%, #D946EF 100%)`, text: "light" },
  { key: "teal", label: "ফিরোজা ঢেউ", css: `${waves}, linear-gradient(135deg, #115E59 0%, #0D9488 60%, #2DD4BF 100%)`, text: "light" },
  { key: "gold", label: "সোনালি", css: `${rings}, linear-gradient(135deg, #78350F 0%, #B45309 50%, #F59E0B 100%)`, text: "light" },
  { key: "sky", label: "হালকা আকাশ", css: `${soft}, linear-gradient(135deg, #EFF6FF 0%, #DBEAFE 100%)`, text: "dark" },
  { key: "mint", label: "হালকা সবুজ", css: `${soft}, linear-gradient(135deg, #ECFDF5 0%, #D1FAE5 100%)`, text: "dark" },
  { key: "cream", label: "ক্রিম", css: `${soft}, linear-gradient(135deg, #FFFBEB 0%, #FEF3C7 100%)`, text: "dark" },
];
export const backgroundOf = (key) => BACKGROUNDS.find((b) => b.key === key) || BACKGROUNDS[0];

export const KINDS = [
  { key: "event", label: "প্রোগ্রাম", icon: "ti-calendar-event" },
  { key: "notice", label: "নোটিশ", icon: "ti-speakerphone" },
  { key: "meeting", label: "মিটিং", icon: "ti-users-group" },
  { key: "achievement", label: "অভিনন্দন", icon: "ti-trophy" },
  { key: "reminder", label: "রিমাইন্ডার / লক্ষ্য", icon: "ti-target-arrow" },
  { key: "course", label: "নতুন কোর্স", icon: "ti-school" },
  { key: "greeting", label: "শুভেচ্ছা", icon: "ti-confetti" },
  { key: "tip", label: "টিপস", icon: "ti-bulb" },
  { key: "custom", label: "অন্যান্য", icon: "ti-sparkles" },
];
export const kindLabel = (key) => KINDS.find((k) => k.key === key)?.label || "অন্যান্য";

export const ICONS = [
  "ti-speakerphone", "ti-calendar-event", "ti-hourglass", "ti-users-group", "ti-trophy", "ti-target-arrow",
  "ti-phone-calling", "ti-school", "ti-confetti", "ti-beach", "ti-bulb", "ti-world",
  "ti-sparkles", "ti-heart", "ti-star", "ti-bell",
];

export const AUDIENCES = [
  { key: "all", label: "সবাই" },
  { key: "communicators", label: "শুধু বাণীবাহক" },
  { key: "admins", label: "শুধু এডমিন" },
];

export const LINK_PICKS = [
  { label: "করণীয়", to: "/admin/tasks" },
  { label: "ফলোআপ", to: "/admin/tasks?tab=followups" },
  { label: "প্রোগ্রাম", to: "/admin/events" },
  { label: "আমার পারফরম্যান্স", to: "/admin/my-performance" },
  { label: "রিপোর্ট", to: "/admin/reports" },
];

// Ready-made banners — pick one, change a few words, publish.
// {program} {date} {place} {count} fill themselves from the chosen program.
export const READY_MADE = [
  { key: "program-open", name: "রেজিস্ট্রেশন চলছে", kind: "event", title: "রেজিস্ট্রেশন চলছে: {program}", subtitle: "{date} · {place}", cta_label: "বিস্তারিত", background: "ocean", icon: "ti-calendar-event" },
  { key: "program-count", name: "প্রোগ্রাম কাউন্টডাউন", kind: "event", title: "আর মাত্র কয়েক দিন — {program}", subtitle: "{count} জন ইতিমধ্যে রেজিস্ট্রেশন করেছেন", cta_label: "দেখুন", background: "sunset", icon: "ti-hourglass" },
  { key: "notice", name: "গুরুত্বপূর্ণ নোটিশ", kind: "notice", title: "গুরুত্বপূর্ণ নোটিশ", subtitle: "আজ বিকেল ৪টায় সব বাণীবাহকের মিটিং", cta_label: "নোটিশ দেখুন", cta_link: "/admin/chat", background: "night", icon: "ti-speakerphone" },
  { key: "meeting", name: "সাপ্তাহিক মিটিং", kind: "meeting", title: "সাপ্তাহিক মিটিং", subtitle: "শুক্রবার সকাল ১০টা · প্রধান কার্যালয়", cta_label: "", background: "royal", icon: "ti-users-group" },
  { key: "star", name: "সেরা বাণীবাহক", kind: "achievement", title: "অভিনন্দন! এই সপ্তাহের সেরা বাণীবাহক", subtitle: "নাম লিখুন — চমৎকার কাজের জন্য ধন্যবাদ", cta_label: "", background: "gold", icon: "ti-trophy" },
  { key: "target", name: "মাসের লক্ষ্য", kind: "reminder", title: "এই মাসের লক্ষ্য", subtitle: "প্রতিদিন ২৫টি কল · ৫০টি ফলোআপ", cta_label: "করণীয় দেখুন", cta_link: "/admin/tasks", background: "forest", icon: "ti-target-arrow" },
  { key: "followup", name: "ফলোআপ রিমাইন্ডার", kind: "reminder", title: "ফলোআপ ভুলবেন না", subtitle: "আজকের সব ফলোআপ সময়মতো সম্পন্ন করুন", cta_label: "ফলোআপ দেখুন", cta_link: "/admin/tasks?tab=followups", background: "teal", icon: "ti-phone-calling" },
  { key: "course", name: "নতুন কোর্স", kind: "course", title: "নতুন কোর্স শুরু হচ্ছে", subtitle: "কোয়ান্টাম মেথড কোর্স · আসন সীমিত", cta_label: "বিস্তারিত", cta_link: "/admin/events", background: "aurora", icon: "ti-school" },
  { key: "eid", name: "উৎসবের শুভেচ্ছা", kind: "greeting", title: "ঈদ মোবারক", subtitle: "সবাইকে ঈদের আন্তরিক শুভেচ্ছা", cta_label: "", background: "rose", icon: "ti-confetti", align: "center" },
  { key: "holiday", name: "ছুটির নোটিশ", kind: "notice", title: "ছুটির নোটিশ", subtitle: "আগামী রবিবার অফিস বন্ধ থাকবে", cta_label: "", background: "sky", icon: "ti-beach", text_theme: "dark" },
  { key: "tip", name: "আজকের টিপস", kind: "tip", title: "আজকের টিপস", subtitle: "কলের শুরুতে নাম ধরে সম্বোধন করুন — সাড়া বাড়ে", cta_label: "", background: "mint", icon: "ti-bulb", text_theme: "dark" },
  { key: "website", name: "ওয়েবসাইট", kind: "custom", title: "আমাদের ওয়েবসাইট ঘুরে দেখুন", subtitle: "quantummethod.org.bd", cta_label: "ভিজিট করুন", cta_link: "https://quantummethod.org.bd/bn", background: "cream", icon: "ti-world", text_theme: "dark" },
];

export const EMPTY_BANNER = {
  kind: "custom", title: "", subtitle: "", cta_label: "", cta_link: "", project_id: null,
  background: "ocean", image_url: "", overlay: 45, text_theme: "light", align: "left",
  icon: "ti-speakerphone", audience: "all", starts_at: null, ends_at: null, is_active: true, style: {},
};

export const ACCENTS = ["#2554C7", "#7C3AED", "#DB2777", "#DC2626", "#EA580C", "#F59E0B", "#16A34A", "#0D9488", "#0284C7", "#101828"];
export const TEXT_COLORS = ["#FFFFFF", "#0F172A", "#FDE68A", "#FBCFE8", "#BFDBFE", "#BBF7D0"];
