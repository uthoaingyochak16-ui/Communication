import { dhakaDateParts, formatDate, formatTime, parseDhakaDate } from "../../../utils/format.js";
import { getMetaChatLink } from "../../../api/social.js";
// One entry per channel (mirrors backend/app/social_channels.py). Adding a channel = one entry here.
/** Pulls a list to the window's edges, out of SocialPage's side padding (no card around it; user, 22 Dec 2026). */
export const EDGE = "-mx-2.5 md:-mx-3 lg:-mx-4";

export const CHANNELS = [
  {
    key: "messenger", label: "Messenger", tone: "blue", icon: "ti-brand-messenger", color: "bg-[#2554C7]",
    typeLabel: "Facebook Page / Messenger", idLabel: "Facebook Page ID", canSubscribe: true,
    namePlaceholder: "যেমন Quantum Foundation Page", addLabel: "Facebook Page যোগ করুন", addVariant: "outline",
  },
  {
    key: "whatsapp", label: "WhatsApp", tone: "teal", icon: "ti-brand-whatsapp", color: "bg-[#0E9384]",
    typeLabel: "WhatsApp Cloud API নম্বর", idLabel: "WhatsApp Phone Number ID", canSubscribe: false,
    namePlaceholder: "যেমন Admissions WhatsApp", addLabel: "WhatsApp নম্বর যোগ করুন", addVariant: "teal",
  },
  {
    key: "instagram", label: "Instagram", tone: "pink", icon: "ti-brand-instagram",
    color: "bg-gradient-to-br from-[#F58529] via-[#DD2A7B] to-[#8134AF]",
    typeLabel: "Instagram (Professional অ্যাকাউন্ট)", idLabel: "Instagram Business Account ID", canSubscribe: true,
    namePlaceholder: "যেমন @quantumfoundation", addLabel: "Instagram যোগ করুন", addVariant: "outline",
  },
  // not Meta: the app's own Telegram bot (Telegram bot card, "অতিথির মেসেজ ইনবক্সে আনুন"; backend social_telegram.py)
  {
    key: "telegram", label: "Telegram", tone: "blue", icon: "ti-brand-telegram", color: "bg-[#229ED9]",
    typeLabel: "Telegram bot", idLabel: "Telegram chat ID", canSubscribe: false, notMeta: true,
    namePlaceholder: "", addLabel: "Telegram bot যোগ করুন", addVariant: "outline",
  },
];
/** The Meta channels (Facebook Page / WhatsApp / Instagram): the ones the Meta setup form adds. */
export const META_CHANNELS = CHANNELS.filter((c) => !c.notMeta);

export async function copyToClipboard(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const input = document.createElement("textarea");
    input.value = text;
    input.setAttribute("readonly", "");
    input.style.position = "fixed";
    input.style.opacity = "0";
    document.body.appendChild(input);
    input.select();
    let ok = false;
    try { ok = document.execCommand("copy"); } catch { ok = false; }
    input.remove();
    return ok;
  }
}

export const channelMeta = (key) => CHANNELS.find((c) => c.key === key) || CHANNELS[0];

export const STATUS = {
  collecting: { label: "তথ্য নেওয়া হচ্ছে", tone: "blue" },
  complete: { label: "সম্পন্ন", tone: "teal" },
  converted: { label: "অতিথি তালিকায় যোগ হয়েছে", tone: "blue" },
};

const weekdayFormatter = new Intl.DateTimeFormat("en-GB", {
  weekday: "short",
  timeZone: "Asia/Dhaka",
});

function weekStart(value) {
  const parts = dhakaDateParts(value);
  if (!parts) return "";
  const date = new Date(Date.UTC(parts.year, parts.month - 1, parts.day));
  date.setUTCDate(date.getUTCDate() - ((date.getUTCDay() + 1) % 7));
  return date.toISOString().slice(0, 10);
}

export function timeLabel(value, now = new Date()) {
  const date = parseDhakaDate(value);
  if (!date) return "";
  const time = formatTime(date);
  const week = weekStart(value);
  return week && week === weekStart(now)
    ? `${weekdayFormatter.format(date)}, ${time}`
    : `${formatDate(date)}, ${time}`;
}

export function contactTitle(c) {
  return c.name || c.profile_name || c.phone || `অতিথি ${c.id}`;
}

/** The phone list: today = the time only. */
export function listTime(value) {
  const label = timeLabel(value);
  return label && formatDate(value) === formatDate(new Date()) ? label.split(", ").pop() : label;
}

// The guest's personal details (তথ্য); a new lead starts from them (backend: routers/social_leads.py).
export const PROFILE_FIELDS = [
  { key: "email", label: "ইমেইল", type: "email", placeholder: "name@example.com" },
  { key: "district", label: "জেলা", placeholder: "যেমন ঢাকা" },
  { key: "address", label: "ঠিকানা", placeholder: "এলাকা / থানা", wide: true },
  { key: "age", label: "বয়স", placeholder: "যেমন ৩৫" },
  { key: "gender", label: "লিঙ্গ", options: ["", "পুরুষ", "মহিলা", "অন্যান্য"] },
  { key: "profession", label: "পেশা", placeholder: "যেমন শিক্ষক" },
  { key: "role", label: "পরিচয়", placeholder: "যেমন কোয়ান্টাম গ্র্যাজুয়েট" },
];
// what a lead is about (filled in by staff)
export const LEAD_FIELDS = [
  { key: "program", label: "আগ্রহের প্রোগ্রাম / কোর্স", placeholder: "যেমন কোয়ান্টাম মেথড কোর্স", wide: true },
  { key: "details", label: "বিস্তারিত / সমস্যা", textarea: true, wide: true },
  { key: "note", label: "মন্তব্য", textarea: true, wide: true, placeholder: "ফোনের সুবিধাজনক সময়, বিশেষ কিছু…" },
];

/** The links shown as cards: a message whose text is only those links needs no text bubble. */
export function onlyLinks(body, items) {
  const urls = (items || []).filter((a) => a.type === "link").map((a) => a.url);
  if (!urls.length) return false;
  const rest = String(body || "").split(/\s+/).filter(Boolean).filter((w) => !urls.includes(w.replace(/[.,;:!?)\]}।]+$/, "")));
  return rest.length === 0;
}

/** Click on a "Business Suite" link: ask Meta for this chat's own address; without one the link's address opens.
 *  The tab opens before the answer, else the browser blocks it as a pop-up. */
export function openMetaChat(event, contactId, channel) {
  if (channel !== "messenger" && channel !== "instagram") return;
  const fallback = event.currentTarget.href;
  const tab = window.open("about:blank", "_blank");
  if (!tab) return; // pop-ups blocked: the ordinary link still works
  event.preventDefault();
  tab.opener = null;
  getMetaChatLink(contactId).then(({ data }) => data.url || fallback, () => fallback).then((url) => { tab.location.replace(url); });
}
