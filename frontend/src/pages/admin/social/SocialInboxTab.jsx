import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  blockSocialContact,
  deleteSocialContact,
  deleteSocialMessage,
  editSocialMessage,
  forwardSocialMessage,
  importContactHistory,
  pinSocialContact,
  pinSocialMessage,
  listSocialAccounts,
  listSocialContacts,
  getSocialOldSummary,
  listSocialMessages,
  markSocialRead,
  reactSocialMessage,
  sendSocialFile,
  sendSocialReply,
  suggestForContact,
  sendSocialTyping,
  updateSocialContact,
} from "../../../api/social.js";
import ReplySuggestions from "./ReplySuggestions.jsx";
import HermesDraft from "./HermesDraft.jsx";
import { listConversations, listDirectory, listGroupThreads, sendChatMessage, sendGroupMessage, startConversation } from "../../../api/guest.js";
import { ForwardModal, ForwardedLabel, MessageMenu, PinnedBar, QuotedMessage, ReplyBar, shareText } from "../../../components/chat/MessageMenu.jsx";
import useAutoGrow from "../../../hooks/useAutoGrow.js";
import { useIsPhone } from "../../../components/MobileTabSelect.jsx";
import useDraft from "../../../hooks/useDraft.js";
import { Badge, Btn, ErrorLine, INPUT, errorText } from "../ui.jsx";
import { Switch } from "./leadParts.jsx";
import AiControlBar from "./AiControlBar.jsx";
import AiWorkPanel from "./AiWorkPanel.jsx";
import ResizeHandle, { useStoredWidth } from "../../../components/ResizeHandle.jsx";
import AssignmentBar from "./AssignmentBar.jsx";
import ChatExportModal from "./ChatExportModal.jsx";
import TeachAiModal from "./TeachAiModal.jsx";
import ContactInfoModal from "./ContactInfoModal.jsx";
import LeadFormModal from "./LeadFormModal.jsx";
import ImageLightbox from "../../../components/ImageLightbox.jsx";
import SocialAttachments, { LinkedText } from "./SocialAttachments.jsx";
import ConfirmCard from "../../../components/ConfirmCard.jsx";
import { profileImageSrc } from "../../../components/ProfileAvatar.jsx";
import ChatBackButton from "../../../components/chat/ChatBackButton.jsx";
import OptinBadge, { GuestAskButton } from "./OptinBadge.jsx";
import { ContactLabelPicker, LabelChip } from "./ContactLabels.jsx";
import { formatDateTime } from "../../../utils/format.js";
import { useSocialLabels } from "./labelData.js";
import { ChannelBadge, ContactAvatar, SourceBadge, StatusBadge } from "./SocialBadges.jsx";
import { CHANNELS, channelMeta, contactTitle, copyToClipboard, listTime, onlyLinks, openMetaChat, timeLabel } from "./socialData.js";
import {
  OMNI_FILTERS, OMNI_STATES, OmniApprovals, OmniFilterChips, OmniHeaderButtons, OmniListBadges, OmniListControls, OmniMessageMeta,
  OmniPanel, OmniWhy, byPriority, useOmniContact, useOmniInbox,
} from "./OmniInboxBits.jsx";

const REACTIONS = ["👍", "❤️", "😆", "😮", "😢", "😠"];

// Stickers / emojis staff can drop into a reply (user, 29 Dec 2026). Sent as text, so they work on every channel
// (Messenger / WhatsApp / Instagram / Telegram). Native image stickers are channel-specific — not these.
const STICKERS = [
  "😊", "😀", "😁", "😂", "🤣", "🙂", "😉", "😍", "🥰", "😘", "😎", "🤗", "🤔", "😇", "😌", "🥳",
  "👍", "👎", "👌", "🙏", "👏", "🙌", "💪", "✌️", "🤝", "👋", "🤲", "✍️", "💯", "✅", "😅", "🙃",
  "❤️", "💙", "💚", "💛", "🧡", "💜", "🤍", "🌹", "🌸", "🔥", "✨", "🎉", "🎊", "⭐", "🌟", "💐",
  "😢", "😭", "😔", "🙇", "📞", "📱", "🕌", "☕", "🤲🏼", "😴", "🤩", "😮",
];

function StickerPicker({ onPick, disabled }) {
  const [open, setOpen] = useState(false);
  return (
    <span className="relative flex-none">
      <button type="button" onClick={() => setOpen((v) => !v)} disabled={disabled} aria-expanded={open}
        title="স্টিকার / ইমোজি" aria-label="স্টিকার যোগ করুন"
        className="inline-flex h-9 w-9 items-center justify-center rounded-full text-[#475467] transition hover:bg-[#F5F8FF] hover:text-[#2554C7] disabled:opacity-40">
        <i className="ti ti-mood-smile text-lg" aria-hidden="true" />
      </button>
      {open && (
        <>
          <button type="button" aria-label="বন্ধ করুন" className="fixed inset-0 z-[90] cursor-default" onClick={() => setOpen(false)} />
          <div role="dialog" aria-label="স্টিকার"
            className="absolute bottom-full left-0 z-[100] mb-2 grid max-h-56 w-[17rem] grid-cols-8 gap-0.5 overflow-y-auto rounded-2xl border border-[#E4E7EC] bg-white p-2 shadow-2xl">
            {STICKERS.map((s) => (
              <button type="button" key={s} onClick={() => { onPick(s); setOpen(false); }}
                className="flex h-8 w-8 items-center justify-center rounded-lg text-xl leading-none hover:bg-[#F5F8FF]" aria-label={s}>
                {s}
              </button>
            ))}
          </div>
        </>
      )}
    </span>
  );
}
const isPlaceholder = (body) => /^\[[a-z, _]+\]$/i.test((body || "").trim());

/** The three bouncing dots of "someone is writing" (Messenger / WhatsApp style). */
function TypingDots({ className = "" }) {
  return (
    <span className={`inline-flex items-center gap-[3px] ${className}`} aria-hidden="true">
      {[0, 150, 300].map((delay) => (
        <span key={delay} className="h-1.5 w-1.5 animate-bounce rounded-full bg-current" style={{ animationDelay: `${delay}ms`, animationDuration: "1s" }} />
      ))}
    </span>
  );
}

// Who sent an outgoing message: "অটো" for the automatic (rule-based) replies, the staff member's username otherwise.
// The label and time are shown BELOW the bubble, never inside it.
/** WhatsApp-style state of our message: 🕓 sending · ✓ sent · ✓✓ delivered · blue ✓✓ seen · ⚠ failed. */
function deliveryState({ status, delivered, seen }) {
  if (status === "sending") return { icon: "ti-clock", tone: "text-[#667085]", label: "পাঠানো হচ্ছে…" };
  if (status === "failed") return { icon: "ti-alert-circle", tone: "text-[#D92D20]", label: "পাঠানো যায়নি" };
  if (seen) return { icon: "ti-checks", tone: "text-[#2E90FA]", label: "অতিথি দেখেছেন" };
  if (delivered) return { icon: "ti-checks", tone: "text-[#667085]", label: "অতিথির কাছে পৌঁছেছে, এখনো দেখেননি" };
  return { icon: "ti-check", tone: "text-[#667085]", label: "পাঠানো হয়েছে" };
}

function Ticks({ status, delivered, seen, seenAt, className = "" }) {
  const state = deliveryState({ status, delivered, seen });
  const title = seen && seenAt ? `${state.label} · ${timeLabel(seenAt)}` : state.label;
  return (
    <i className={`ti ${state.icon} ${state.tone} text-[17px] font-bold leading-none ${className}`} title={title} aria-label={title} role="img" />
  );
}

function senderCaption(m) {
  if (m.direction !== "out") return null;
  if (m.sent_by === "ai") return "অটো-উত্তর";
  return m.sender_label || "স্টাফ";
}

export default function SocialInboxTab({
  can, activeId, onSelect, isAdmin = false, meId = null,
  channel, onChannelChange, accountId, onAccountChange,
  autoOn, autoBusy, canManageAuto, onToggleAuto,
}) {
  // what this person may do here (Roles → ইনবক্স)
  const canReply = Boolean(can?.("social.reply"));
  const canPin = Boolean(can?.("social.pin"));
  const canLeads = Boolean(can?.("social.leads"));
  const canExportAll = Boolean(can?.("social.export_all") || can?.("social.manage"));
  const canExportChat = Boolean(can?.("social.export_chats")) || canExportAll;
  const canTeachAi = Boolean(can?.("knowledge.edit"));
  const canChat = Boolean(can?.("chat.use"));
  const [replyTo, setReplyTo] = useState(null); // the guest / staff message the next reply answers
  const [forwardMsg, setForwardMsg] = useState(null);
  const [colleagues, setColleagues] = useState(null); // { conversations, groups, people } for "সহকর্মীকে পাঠান"
  const [contacts, setContacts] = useState([]);
  const [messages, setMessages] = useState([]);
  const [q, setQ] = useState("");
  // pane widths the staff member drags (remembered on this device)
  const [listW, setListW] = useStoredWidth("qf:social-list-w", 340, 260, 560);
  const [logW, setLogW] = useStoredWidth("qf:social-log-w", 320, 260, 560);
  const [file, setFile] = useState(null);
  const [viewImage, setViewImage] = useState("");
  const [reactFor, setReactFor] = useState(null); // message id whose reaction picker is open
  const fileRef = useRef(null);
  const [error, setError] = useState("");
  const [optinTick, setOptinTick] = useState(0); // bumped after "অনুমতি চান": the badge reloads
  const [sending, setSending] = useState(false);
  const [editing, setEditing] = useState(false);
  const [blocking, setBlocking] = useState(null); // {contact, reason}: the "block?" card
  const [removing, setRemoving] = useState(null); // the conversation the "remove?" card is about
  const [leadOpen, setLeadOpen] = useState(false);
  const [editingMsg, setEditingMsg] = useState(null); // { id, text }
  const [copiedId, setCopiedId] = useState(null);
  const [fromAd, setFromAd] = useState(false);
  const [labelFilter, setLabelFilter] = useState(""); // only the conversations with this label
  const { labels } = useSocialLabels();
  const [accounts, setAccounts] = useState([]);
  const [exportFor, setExportFor] = useState(undefined); // undefined = closed, null = all chats, contact = that chat
  const [teachMessage, setTeachMessage] = useState(null);
  const [history, setHistory] = useState(null); // { busy } | { message, ok }
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [omniFilter, setOmniFilter] = useState(""); // Omni AI: approval / urgent / staff / important / mine
  const [omniState, setOmniState] = useState(""); // Omni conversation state (AI / pending / escalated / resolved / closed)
  const [omniSort, setOmniSort] = useState("recent");
  const [whySession, setWhySession] = useState(null); // "AI কেন?" — the AI's decision steps
  const [omniPanel, setOmniPanel] = useState(false);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const phone = useIsPhone();
  const [barOpen, setBarOpen] = useState(false); // phone: task / assignee / labels line, opened from ⋮
  const metaLinkRef = useRef(null);
  // the AI's working log beside the chat: CLOSED by default (user, 14 Dec 2026); "AI লগ" opens it, the choice is kept
  const [logOpen, setLogOpen] = useState(() => {
    try { return localStorage.getItem("qf:social-ai-log-v2") === "1"; } catch { return false; }
  });
  const toggleLog = () => setLogOpen((v) => { try { localStorage.setItem("qf:social-ai-log-v2", v ? "0" : "1"); } catch { /* private mode */ } return !v; });
  const [newFrom, setNewFrom] = useState({ contact: null, id: null }); // first unread message when the chat was opened
  const [typing, setTyping] = useState({}); // contact id → { name, until } of a colleague writing there
  const typingSentAt = useRef(0);
  const bottomRef = useRef(null);
  const activeRef = useRef(activeId);
  activeRef.current = activeId;

  const active = contacts.find((c) => c.id === activeId) || null;
  const aiWorking = Boolean(active && (typing[active.id]?.ai || (active.ai_busy && !typing[active.id])));
  const omni = useOmniContact(activeId, messages.length);
  const omniCanAct = omni.canAct && canReply;
  const unreadTotal = contacts.filter((c) => c.unread_count > 0).length;
  const activeFilters = [fromAd, unreadOnly, accountId, omniFilter, omniState, labelFilter].filter(Boolean).length;
  // Omni Agent's view of every conversation (badges + filters) and of the open one
  const omniMap = useOmniInbox(contacts.map((c) => c.id));
  const omniOn = Object.keys(omniMap).length > 0;
  const omniCtx = { meId };
  const omniTest = OMNI_FILTERS.find((f) => f.key === omniFilter)?.test;
  const stateTest = OMNI_STATES.find((x) => x.value === omniState)?.test;
  const omniCounts = Object.fromEntries(OMNI_FILTERS.map((f) => [f.key, contacts.filter((c) => f.test(c, omniMap[c.id], omniCtx)).length]));
  const filteredContacts = contacts.filter((c) => c.id === activeId
    || ((!unreadOnly || c.unread_count > 0) && (!omniTest || omniTest(c, omniMap[c.id], omniCtx))
      && (!stateTest || stateTest(omniMap[c.id]))));
  const shownContacts = omniSort === "priority" ? byPriority(filteredContacts, omniMap) : filteredContacts;
  // what is typed in the reply box stays per conversation until it is sent
  const [draft, setDraft, replyDraft] = useDraft(activeId ? `social-reply:${activeId}` : null, "");
  const replyRef = useAutoGrow(draft); // grows with a long reply
  const editingRef = useAutoGrow(editingMsg?.text || "");

  const contactsSeq = useRef(0); // a slower, older answer (other filter) must not overwrite a newer one
  const loadContacts = useCallback(async () => {
    const seq = ++contactsSeq.current;
    try {
      const res = await listSocialContacts({ channel: channel || undefined, channel_id: accountId || undefined, from_ad: fromAd || undefined,
        label_id: labelFilter || undefined, q: q.trim() || undefined });
      if (seq !== contactsSeq.current) return;
      setContacts(res.data);
    } catch (err) {
      setError(errorText(err));
    }
  }, [channel, accountId, fromAd, labelFilter, q]);

  // every connected Page / Instagram account / WhatsApp number, with unread counts, for the switcher
  const loadAccounts = useCallback(() => {
    listSocialAccounts().then((res) => setAccounts(res.data)).catch(() => {});
  }, []);
  useEffect(() => {
    loadAccounts();
    window.addEventListener("qf:social", loadAccounts);
    return () => window.removeEventListener("qf:social", loadAccounts);
  }, [loadAccounts]);
  const shownAccounts = accounts.filter((a) => !channel || a.channel === channel);

  // the summary that replaced this chat's old messages (Settings → ডেটা কমপ্রেশন); usually none
  const [oldChat, setOldChat] = useState(null);
  const loadOldChat = useCallback(async (id) => {
    setOldChat(null);
    if (!id) return;
    try {
      const { data } = await getSocialOldSummary(id);
      if (activeRef.current === id) setOldChat(data);
    } catch { /* the chat itself still opens */ }
  }, []);

  const loadMessages = useCallback(async (id) => {
    if (!id) {
      setMessages([]);
      return;
    }
    try {
      const res = await listSocialMessages(id);
      if (activeRef.current !== id) return;
      setMessages((current) => [...res.data, ...current.filter((m) => m.pending && m.contact === id)]);
      // "নতুন মেসেজ" line above the first message nobody had read yet (kept while this chat stays open)
      const firstUnread = res.data.find((m) => m.direction === "in" && !m.read_at);
      if (firstUnread) setNewFrom((cur) => (cur.contact === id && cur.id ? cur : { contact: id, id: firstUnread.id }));
      // read only while someone is actually looking at the chat (not in a background tab)
      if (firstUnread && document.visibilityState === "visible") {
        await markSocialRead(id);
        window.dispatchEvent(new Event("qf:social-read-local"));
      }
    } catch (err) {
      setError(errorText(err));
    }
  }, []);

  // coming back to the tab reads what arrived meanwhile
  useEffect(() => {
    const onVisible = () => document.visibilityState === "visible" && activeRef.current && loadMessages(activeRef.current);
    document.addEventListener("visibilitychange", onVisible);
    return () => document.removeEventListener("visibilitychange", onVisible);
  }, [loadMessages]);

  useEffect(() => {
    const timer = setTimeout(loadContacts, q ? 300 : 0); // wait while the search is typed
    return () => clearTimeout(timer);
  }, [loadContacts, q]);

  useEffect(() => {
    setError("");
    setReplyTo(null);
    loadMessages(activeId);
    loadOldChat(activeId);
  }, [activeId, loadMessages, loadOldChat]);

  // colleagues to forward a guest's message to (internal chat), loaded when the forward window opens
  useEffect(() => {
    if (!forwardMsg || !canChat || colleagues) return;
    Promise.all([listConversations(), listGroupThreads(), listDirectory({ limit: 100 })])
      .then(([c, g, d]) => setColleagues({ conversations: c.data || [], groups: g.data || [], people: (d.data || []).filter((u) => u.id !== meId) }))
      .catch(() => setColleagues({ conversations: [], groups: [], people: [] }));
  }, [forwardMsg, canChat, colleagues, meId]);

  useEffect(() => {
    const onUpdate = (event) => {
      loadContacts();
      const changed = event.detail?.contact_id;
      if (activeRef.current && (!changed || changed === activeRef.current)) loadMessages(activeRef.current);
    };
    window.addEventListener("qf:social", onUpdate);
    return () => window.removeEventListener("qf:social", onUpdate);
  }, [loadContacts, loadMessages]);

  useEffect(() => {
    const onTyping = (event) => {
      const t = event.detail || {};
      if (!t.contact_id || (meId && t.user_id === meId)) return;
      setTyping((cur) => {
        const next = { ...cur };
        if (t.on) next[t.contact_id] = { name: t.name || "কেউ", until: Date.now() + (t.ai ? 90000 : 7000), ai: Boolean(t.ai) };
        else delete next[t.contact_id];
        return next;
      });
    };
    window.addEventListener("qf:social-typing", onTyping);
    // a "writing" note fades by itself when no new signal comes
    const timer = setInterval(() => setTyping((cur) => {
      const live = Object.fromEntries(Object.entries(cur).filter(([, v]) => v.until > Date.now()));
      return Object.keys(live).length === Object.keys(cur).length ? cur : live;
    }), 2000);
    return () => { window.removeEventListener("qf:social-typing", onTyping); clearInterval(timer); };
  }, [meId]);

  // while staff write: colleagues see it, and the guest gets the platform's typing bubble (at most every 4 s)
  function onDraftChange(value) {
    setDraft(value);
    if (!active || !value.trim() || !active.window_open) return;
    if (Date.now() - typingSentAt.current > 4000) {
      typingSentAt.current = Date.now();
      sendSocialTyping(active.id, true).catch(() => {});
    }
  }

  function insertSticker(emoji) {
    const ta = replyRef.current;
    const start = ta?.selectionStart ?? draft.length;
    const end = ta?.selectionEnd ?? draft.length;
    const next = draft.slice(0, start) + emoji + draft.slice(end);
    if (next.length > 2000) return;  // the reply box caps at 2000
    onDraftChange(next);
    requestAnimationFrame(() => {
      if (!ta) return;
      ta.focus();
      const pos = start + emoji.length;
      ta.setSelectionRange(pos, pos);
    });
  }

  // newest at the bottom: scroll there, and again once pictures have loaded and pushed the list down
  useEffect(() => {
    const down = () => bottomRef.current?.scrollIntoView({ block: "end" });
    down();
    const timers = [300, 1200].map((ms) => setTimeout(down, ms));
    return () => timers.forEach(clearTimeout);
  }, [messages, activeId, Boolean(activeId && typing[activeId])]);

  async function send(e) {
    e?.preventDefault();
    const body = draft.trim();
    if ((!body && !file) || !active || sending) return;
    setError("");
    const contactId = active.id;
    const quote = replyTo;
    typingSentAt.current = 0;
    if (!file) {
      // the reply shows at once ("পাঠানো হচ্ছে…"); the box is free for the next one
      const temp = { id: `tmp-${Date.now()}`, pending: true, contact: contactId, direction: "out", sender: "agent", body, status: "sending",
        created_at: new Date().toISOString(), sent_by: "user", sender_label: "আপনি", attachments: [], reply_to: quote };
      setMessages((list) => [...list, temp]);
      setDraft("");
      setReplyTo(null);
      replyDraft.clear();
      try {
        sendSocialTyping(contactId, false).catch(() => {});
        const res = await sendSocialReply(contactId, body, quote?.id);
        if (activeRef.current === contactId) {
          setMessages((list) => {
            const rest = list.filter((m) => m.id !== temp.id);
            return rest.some((m) => m.id === res.data.id) ? rest : [...rest, res.data];
          });
        }
        loadContacts();
      } catch (err) {
        setMessages((list) => list.map((m) => (m.id === temp.id ? { ...m, status: "failed", error: errorText(err) } : m)));
        setError(errorText(err));
        if (activeRef.current === contactId) { setDraft(body); setReplyTo(quote); } // nothing is lost
      }
      return;
    }
    setSending(true);
    try {
      await sendSocialFile(contactId, file, body, quote?.id);
      setDraft("");
      replyDraft.clear();
      setFile(null);
      setReplyTo(null);
      sendSocialTyping(contactId, false).catch(() => {});
      await Promise.all([loadMessages(contactId), loadContacts()]);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setSending(false);
    }
  }

  function pickFile(e) {
    const chosen = e.target.files?.[0];
    e.target.value = "";
    if (!chosen) return;
    if (chosen.size > 25 * 1024 * 1024) {
      setError("ফাইল ২৫ MB-এর বেশি বড়।");
      return;
    }
    setFile(chosen);
  }

  async function react(m, emoji) {
    setReactFor(null);
    try {
      await reactSocialMessage(m.id, m.reaction === emoji ? "" : emoji);
      await loadMessages(active.id);
    } catch (err) {
      setError(errorText(err));
    }
  }

  async function blockConversation() {
    await blockSocialContact(blocking.contact.id, blocking.reason.trim());
    setBlocking(null);
    onSelect(null);
    loadContacts();
  }

  async function removeConversation() {
    await deleteSocialContact(removing.id);
    setRemoving(null);
    onSelect(null);
    loadContacts();
  }

  // the guest's chats from before the Page was connected (fetched by itself on their first message; again here)
  async function fetchHistory() {
    setHistory({ busy: true });
    try {
      const res = await importContactHistory(active.id);
      setHistory({ ok: true, message: res.data.message });
      await Promise.all([loadMessages(active.id), loadContacts()]);
    } catch (err) {
      setHistory({ ok: false, message: errorText(err) });
    }
    setTimeout(() => setHistory((h) => (h && !h.busy ? null : h)), 6000);
  }

  async function copyMessage(m) {
    if (await copyToClipboard(m.body)) {
      setCopiedId(m.id);
      setTimeout(() => setCopiedId((current) => (current === m.id ? null : current)), 1500);
    } else {
      setError("কপি করা যায়নি।");
    }
  }

  async function saveEdit() {
    const body = editingMsg.text.trim();
    if (!body) return;
    try {
      const tell = editingMsg.reached && editingMsg.notify !== false;
      const res = await editSocialMessage(editingMsg.id, body, tell);
      setEditingMsg(null);
      if (tell && res?.headers?.["x-guest-notice"] === "failed") {
        setError("এখানে বদলানো হয়েছে, কিন্তু অতিথিকে সংশোধন পাঠানো যায়নি (Meta-র ২৪ ঘণ্টার সীমা বা সংযোগ সমস্যা)।");
      }
      await Promise.all([loadMessages(active.id), loadContacts()]);
    } catch (err) {
      setError(errorText(err));
    }
  }

  async function removeMessage(m) {
    const reached = m.direction === "out" && m.status === "sent";
    if (!window.confirm(reached
      ? "মেসেজটি এখান থেকে মুছে যাবে। Meta পাঠানো মেসেজ মুছতে দেয় না, তাই অতিথির কাছে আগেরটি থেকে যাবে। মুছবেন?"
      : "মেসেজটি এই সফটওয়্যার থেকে মুছে যাবে। মুছবেন?")) return;
    const tell = reached && window.confirm("অতিথিকে জানাবেন: \"আগের মেসেজটি ভুলবশত পাঠানো হয়েছিল, অনুগ্রহ করে উপেক্ষা করুন।\"?\n\nOK = জানান · Cancel = শুধু এখান থেকে মুছুন");
    try {
      const { data } = await deleteSocialMessage(m.id, tell);
      if (tell && data?.guest_notice === "failed") {
        setError(`এখান থেকে মোছা হয়েছে, কিন্তু অতিথিকে জানানো যায়নি: ${data.guest_error || "Meta পাঠাতে দেয়নি"}`);
      }
      await Promise.all([loadMessages(active.id), loadContacts()]);
    } catch (err) {
      setError(errorText(err));
    }
  }

  const quoteOf = (m) => ({
    id: m.id, direction: m.direction, body: m.body && !isPlaceholder(m.body) ? m.body : "", has_files: Boolean(m.attachments?.length),
    sender_label: m.direction === "in" ? contactTitle(active) : senderCaption(m),
  });

  async function shareMessage(m) {
    const files = (m.attachments || []).map((a) => profileImageSrc(a.url)).filter(Boolean);
    const text = [!isPlaceholder(m.body) ? m.body : "", ...files].filter(Boolean).join("\n");
    const result = await shareText({ title: contactTitle(active), text });
    if (result === "copied") {
      setCopiedId(m.id);
      setTimeout(() => setCopiedId((current) => (current === m.id ? null : current)), 1500);
    } else if (result === "failed" || result === "empty") setError("শেয়ার করার মতো লেখা নেই।");
  }

  async function togglePinMessage(m) {
    try {
      await pinSocialMessage(m.id, !m.pinned_at);
      await loadMessages(active.id);
    } catch (err) {
      setError(errorText(err));
    }
  }

  async function togglePinContact() {
    try {
      await pinSocialContact(active.id, !active.pinned_at);
      await loadContacts();
    } catch (err) {
      setError(errorText(err));
    }
  }

  function jumpTo(id) {
    const el = document.getElementById(`social-msg-${id}`);
    if (!el) { setError("মূল মেসেজটি এখানে লোড হয়নি (অনেক পুরোনো)।"); return; }
    el.scrollIntoView({ block: "center", behavior: "smooth" });
    el.classList.add("bg-[#FEF0C7]");
    setTimeout(() => el.classList.remove("bg-[#FEF0C7]"), 1600);
  }

  /** Forward: to other guests (each on their platform) and / or to colleagues in the internal chat. */
  async function forward(m, picked, note) {
    const guests = picked.contacts || [];
    const results = [];
    if (guests.length) {
      const res = await forwardSocialMessage(m.id, guests, note);
      results.push(...(res.data.failed || []).map((f) => `${contactTitle(contacts.find((c) => c.id === f.id) || {})}: ${f.reason}`));
    }
    const from = `↪ ${contactTitle(active)} (${channelMeta(active.channel).label}) — ইনবক্স`;
    const files = (m.attachments || []).map((a) => profileImageSrc(a.url)).join("\n");
    const body = [note, from, !isPlaceholder(m.body) ? m.body : "", files, `${window.location.origin}/admin/social?tab=inbox&c=${active.id}`]
      .filter(Boolean).join("\n").slice(0, 3900);
    for (const id of picked.conversations || []) await sendChatMessage(id, { body, kind: "text" });
    for (const id of picked.groups || []) await sendGroupMessage(id, { body, kind: "text" });
    for (const id of picked.people || []) {
      const conv = await startConversation(id);
      await sendChatMessage(conv.data.id, { body, kind: "text" });
    }
    await Promise.all([loadMessages(active.id), loadContacts()]);
    if (results.length) throw new Error(`কিছু জায়গায় যায়নি — ${results.join(" · ")}`);
  }

  function messageItems(m) {
    const text = !isPlaceholder(m.body) ? m.body : "";
    return [
      { key: "reply", icon: "ti-arrow-back-up", label: "উত্তর দিন", hidden: !canReply || !active.window_open || m.pending,
        onClick: () => { setReplyTo(quoteOf(m)); replyRef.current?.focus(); } },
      { key: "copy", icon: "ti-copy", label: "কপি", hidden: !text, onClick: () => copyMessage(m) },
      { key: "teach-ai", icon: "ti-sparkles", label: "AI-কে শিখান",
        hidden: !canTeachAi || m.direction !== "out" || m.sent_by !== "ai" || m.status === "failed" || m.pending || !text.trim(),
        onClick: () => setTeachMessage(m) },
      { key: "forward", icon: "ti-arrow-forward-up", label: "ফরোয়ার্ড", hidden: m.pending || (!canReply && !canChat), onClick: () => setForwardMsg(m) },
      { key: "share", icon: "ti-share", label: "শেয়ার", hidden: !text && !m.attachments?.length, onClick: () => shareMessage(m) },
      { key: "pin", icon: m.pinned_at ? "ti-pinned-off" : "ti-pin", label: m.pinned_at ? "পিন সরান" : "পিন করুন", hidden: !canPin || m.pending,
        onClick: () => togglePinMessage(m) },
      { key: "edit", icon: "ti-pencil", label: "এডিট", hidden: !m.can_edit, onClick: () => setEditingMsg({ id: m.id, text: m.body, reached: m.direction === "out" && m.status === "sent", notify: true }) },
      { key: "delete", icon: "ti-trash", label: "মুছুন", danger: true, hidden: !m.can_delete, onClick: () => removeMessage(m) },
    ];
  }

  const pinnedMessages = messages.filter((m) => m.pinned_at && !m.pending)
    .sort((a, b) => String(b.pinned_at).localeCompare(String(a.pinned_at)));

  return (
    <div className="flex h-full min-h-0 overflow-hidden bg-white"
      style={{ "--list-w": `${listW}px`, "--log-w": `${logW}px` }}>
      {/* list */}
      <div className={`${activeId ? "hidden md:flex" : "flex"} min-h-0 w-full flex-col md:w-[min(var(--list-w),45%)] md:flex-none`}>
        <div className="relative flex flex-wrap items-center gap-1.5 border-b border-[#E4E7EC] p-2 max-md:gap-2 max-md:border-b-0 max-md:px-3 max-md:pt-2.5">
          <div className="hidden w-full flex-wrap items-center gap-1.5 md:flex">
          {[{ key: "", label: "সব" }, ...CHANNELS].map((c) => (
            <button
              key={c.key || "all"}
              type="button"
              onClick={() => onChannelChange(c.key)}
              className={`rounded-full px-2.5 py-1 text-xs font-semibold transition ${channel === c.key ? "bg-[#2554C7] text-white" : "bg-[#F2F4F7] text-[#475467] hover:bg-[#EEF4FF]"}`}
            >
              {c.label}
            </button>
          ))}
          </div>
          {/* second row: the search box, then the filter / download icons on its right */}
          <span className="flex w-full items-center gap-1 max-md:gap-2">
          <span className="relative min-w-0 flex-1">
            <i className="ti ti-search pointer-events-none absolute left-2.5 top-2 text-sm text-[#98A2B3] max-md:left-3 max-md:top-2.5 max-md:text-base" aria-hidden="true" />
            <input
              type="search"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="নাম, নম্বর, ইমেইল বা মেসেজ খুঁজুন…"
              title="খুঁজুন: নাম, নম্বর, ইমেইল, প্ল্যাটফর্ম, Page বা মেসেজের লেখা"
              aria-label="কথোপকথন খুঁজুন"
              className="h-9 w-full rounded-full border border-[#D0D5DD] bg-white pl-8 pr-2 text-xs outline-none max-md:h-10 max-md:pl-9 max-md:text-[13px] focus:border-[#2554C7] focus:ring-2 focus:ring-[#EEF4FF]"
            />
          </span>
          <button
            type="button"
            onClick={() => setFiltersOpen((v) => !v)}
            title="ফিল্টার: বিজ্ঞাপন, অপঠিত, Page / নম্বর, AI অবস্থা"
            aria-label="ফিল্টার"
            aria-expanded={filtersOpen}
            className={`relative inline-flex h-7 w-7 flex-shrink-0 items-center justify-center rounded-full transition max-md:h-10 max-md:w-10 ${filtersOpen || activeFilters ? "bg-[#2554C7] text-white" : "bg-[#F2F4F7] text-[#475467] hover:bg-[#EEF4FF]"}`}
          >
            <i className="ti ti-adjustments-horizontal text-sm max-md:text-lg" aria-hidden="true" />
            {activeFilters > 0 && <span className="absolute -right-1 -top-1 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-[#D92D20] px-1 text-[9px] font-bold text-white">{activeFilters}</span>}
          </button>
          {canExportAll && (
            <button type="button" onClick={() => setExportFor(null)} title="চ্যাট ডাউনলোড — একটি Page-এর বা সব Page-এর সব অতিথির চ্যাট, আগের ইতিহাসসহ"
              aria-label="চ্যাট ডাউনলোড"
              className="hidden h-7 w-7 items-center justify-center rounded-full bg-[#F2F4F7] text-[#475467] transition hover:bg-[#EEF4FF] md:inline-flex">
              <i className="ti ti-download text-sm" aria-hidden="true" />
            </button>
          )}
          {autoOn !== null && (
            <span className={`inline-flex flex-shrink-0 items-center md:hidden ${autoBusy ? "pointer-events-none opacity-60" : ""}`}>
              {canManageAuto
                ? <Switch checked={autoOn} onChange={onToggleAuto} label="AI" onColor="bg-[#0E9384]" />
                : <span className="text-[11px] font-bold text-[#475467]" title="AI এজেন্টের অবস্থা">AI {autoOn ? "চালু" : "বন্ধ"}</span>}
            </span>
          )}
          </span>
          {/* phone: the everyday filters one tap away; the rest behind the filter button */}
          <div role="group" aria-label="দ্রুত ফিল্টার" className="-mx-3 flex w-[calc(100%+1.5rem)] gap-0.5 overflow-x-auto px-3 pb-1 [scrollbar-width:none] md:hidden">
            {channel && (
              <button type="button" onClick={() => onChannelChange("")} aria-label={`${channelMeta(channel).label} বাছাই সরান`}
                className="inline-flex h-8 flex-shrink-0 items-center gap-1 rounded-lg px-2.5 text-[13.5px] font-medium text-[#2554C7]">
                {channelMeta(channel).label}<i className="ti ti-x" aria-hidden="true" />
              </button>
            )}
            {[["all", "সব", 0, !unreadOnly && !omniFilter], ["unread", "না-পড়া", unreadTotal, unreadOnly && !omniFilter],
              ["staff", "স্টাফ দরকার", omniCounts.staff, omniFilter === "staff"], ["mine", "আমার", 0, omniFilter === "mine"]].map(([key, label, n, on]) => (
              <button key={key} type="button" aria-pressed={on}
                onClick={() => { setUnreadOnly(key === "unread"); setOmniFilter(key === "staff" || key === "mine" ? key : ""); }}
                className={`h-8 flex-shrink-0 rounded-lg px-2.5 text-[13.5px] ${on ? "bg-[#EAECF0] font-bold text-[#101828]"
                  : key === "staff" && n ? "font-medium text-[#B42318]" : "font-medium text-[#667085]"}`}>
                {label}{n ? ` ${n}` : ""}
              </button>
            ))}
          </div>
          {filtersOpen && (
            <>
            <button type="button" aria-label="ফিল্টার বন্ধ করুন" className="fixed inset-0 z-20 cursor-default" onClick={() => setFiltersOpen(false)} />
            <div role="dialog" aria-label="ফিল্টার" className="absolute left-2 right-2 top-full z-30 mt-1 space-y-2.5 rounded-xl border border-[#E4E7EC] bg-white p-3 shadow-xl">
            <div className="flex items-center justify-between">
              <span className="text-xs font-black text-[#101828]">ফিল্টার</span>
              <span className="flex items-center gap-2">
                {activeFilters > 0 && (
                  <button type="button" className="text-[11px] font-bold text-[#2554C7] hover:underline"
                    onClick={() => { setFromAd(false); setUnreadOnly(false); onAccountChange(""); setOmniFilter(""); setOmniState(""); setLabelFilter(""); }}>সব মুছুন</button>
                )}
                <button type="button" onClick={() => setFiltersOpen(false)} aria-label="বন্ধ" className="rounded p-0.5 text-[#667085] hover:bg-[#F2F4F7]"><i className="ti ti-x" aria-hidden="true" /></button>
              </span>
            </div>
          <div className="flex items-center gap-2 md:hidden">
            <select value={channel} onChange={(e) => onChannelChange(e.target.value)} aria-label="প্ল্যাটফর্ম বাছাই"
              className="h-10 min-w-0 flex-1 rounded-lg border border-[#D0D5DD] bg-white px-2 text-[13px] font-semibold text-[#344054] outline-none focus:border-[#2554C7]">
              <option value="">সব প্ল্যাটফর্ম</option>
              {CHANNELS.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
            </select>
            {canExportAll && (
              <button type="button" onClick={() => { setFiltersOpen(false); setExportFor(null); }}
                className="inline-flex h-10 flex-shrink-0 items-center gap-1 rounded-lg border border-[#D0D5DD] px-3 text-[13px] font-semibold text-[#344054]">
                <i className="ti ti-download" aria-hidden="true" />চ্যাট ডাউনলোড
              </button>
            )}
          </div>
          <div className="flex w-full flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => setFromAd((v) => !v)}
              title="শুধু যাঁরা কোনো বিজ্ঞাপন থেকে মেসেজ করেছেন"
              className={`flex-shrink-0 rounded-full px-2.5 py-1 text-[11px] font-semibold transition ${fromAd ? "bg-[#0E9384] text-white shadow-sm" : "bg-[#E6F7F5] text-[#0B6E63] hover:bg-[#CCFBEF]"}`}
            >
              <i className="ti ti-speakerphone mr-1" aria-hidden="true" />বিজ্ঞাপন
            </button>
            <button
              type="button"
              onClick={() => setUnreadOnly((v) => !v)}
              title="শুধু যেসব চ্যাটে না-পড়া মেসেজ আছে"
              className={`flex-shrink-0 rounded-full px-2.5 py-1 text-[11px] font-semibold transition ${unreadOnly ? "bg-[#2554C7] text-white" : "bg-[#EEF4FF] text-[#2554C7] hover:bg-[#D1E0FF]"}`}
            >
              <i className="ti ti-mail mr-1" aria-hidden="true" />অপঠিত{unreadTotal ? ` (${unreadTotal})` : ""}
            </button>
            {shownAccounts.length > 1 && (
              <select
                value={accountId}
                onChange={(e) => onAccountChange(e.target.value)}
                aria-label="Page / নম্বর"
                className="h-7 w-full rounded-lg border border-[#D0D5DD] bg-white px-2 text-[11px] font-semibold text-[#344054] outline-none focus:border-[#2554C7]"
              >
                <option value="">সব Page ও নম্বর</option>
                {shownAccounts.map((a) => (
                  <option key={a.id} value={a.id}>
                    {channelMeta(a.channel).label} · {a.name}{a.unread ? ` (${a.unread})` : ""}{a.active ? "" : " · নিষ্ক্রিয়"}
                  </option>
                ))}
              </select>
            )}
            {labels.length > 0 && (
              <select value={labelFilter} onChange={(e) => setLabelFilter(e.target.value)} aria-label="লেবেল"
                className="h-7 w-full rounded-lg border border-[#D0D5DD] bg-white px-2 text-[11px] font-semibold text-[#344054] outline-none focus:border-[#2554C7]">
                <option value="">সব লেবেল</option>
                {labels.map((l) => <option key={l.id} value={l.id}>{l.name}{l.used ? ` (${l.used})` : ""}</option>)}
              </select>
            )}
          </div>
          {(omniOn || omniCounts.staff > 0) && (
            <div className="flex w-full flex-wrap items-center gap-1.5 border-t border-[#F2F4F7] pt-2">
              <OmniFilterChips value={omniFilter} onChange={setOmniFilter} counts={omniCounts} />
              {omniOn && <OmniListControls state={omniState} onState={setOmniState} sort={omniSort} onSort={setOmniSort} />}
            </div>
          )}
            </div>
            </>
          )}
        </div>
        <ul className="min-h-0 flex-1 overflow-y-auto">
          {unreadOnly && shownContacts.length === 0 && contacts.length > 0 && <li className="px-4 py-10 text-center text-sm text-[#667085]">সব মেসেজ পড়া হয়েছে ✓</li>}
          {contacts.length === 0 && q && <li className="px-4 py-10 text-center text-sm text-[#667085]">“{q}” দিয়ে কিছু পাওয়া যায়নি।</li>}
          {contacts.length === 0 && !q && (
            <li className="px-4 py-10 text-center text-sm text-[#667085]">
              এখনো কোনো কথোপকথন আসেনি। Meta webhook-এর callback URL, Verify Token, App Secret এবং Page subscription পরীক্ষা করুন।
              {can?.("social.manage") && <Link to="/admin/settings?open=social" className="mt-2 block font-bold text-[#2554C7] hover:underline">সেটিংস → সোশ্যাল প্ল্যাটফর্ম সংযোগ খুলুন</Link>}
            </li>
          )}
          {shownContacts.map((c) => {
            const unread = c.unread_count > 0;
            const writer = typing[c.id];
            return (
            <li key={c.id}>
              <button
                type="button"
                onClick={() => onSelect(c.id)}
                className={`relative flex w-full items-start gap-2.5 border-b border-[#F2F4F7] px-3 py-2 text-left transition hover:bg-[#F9FAFB] max-md:gap-3 max-md:py-2.5 ${c.id === activeId ? "bg-[#EEF4FF]" : unread ? "md:bg-[#F5F8FF]" : ""}`}
              >
                {unread && <span className="absolute left-0 top-0 h-full w-[3px] bg-[#2554C7] max-md:hidden" aria-hidden="true" />}
                <span className="mt-0.5"><ContactAvatar contact={c} size="h-9 w-9 max-md:h-[46px] max-md:w-[46px]" /></span>
                <div className="min-w-0 flex-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className={`truncate text-sm max-md:text-[15px] ${unread ? "font-black max-md:font-bold text-[#101828]" : "font-semibold text-[#344054]"}`}>{contactTitle(c)}</span>
                    <span className={`flex flex-shrink-0 items-center gap-1 text-[10px] max-md:text-[12px] ${unread ? "font-bold text-[#2554C7]" : "text-[#98A2B3] max-md:text-[#667085]"}`}>
                      {c.pinned_at && <i className="ti ti-pin-filled text-[11px] text-[#98A2B3]" title="পিন করা কথোপকথন" aria-label="পিন করা" />}
                      <span className="max-md:hidden">{timeLabel(c.last_message_at)}</span><span className="md:hidden">{listTime(c.last_message_at)}</span>
                      {unread && <span className="inline-flex max-md:hidden h-4 min-w-[16px] items-center justify-center rounded-full bg-[#2554C7] px-1 text-[10px] font-bold text-white">{c.unread_count}</span>}
                    </span>
                  </div>
                  {writer ? (
                    <div className="flex items-center gap-1.5 text-xs font-semibold text-[#2554C7]"><TypingDots />{writer.name} লিখছেন…</div>
                  ) : (
                    <div className={`flex min-w-0 items-center gap-1 text-xs max-md:text-[13.5px] max-md:leading-6 ${unread ? "font-semibold text-[#101828]" : "text-[#667085]"}`}>
                      {c.last_direction === "out" && (
                        <Ticks status={c.last_status} delivered={c.last_delivered} seen={c.last_guest_read} className="flex-shrink-0" />
                      )}
                      {c.last_direction === "out" && (
                        <i className={`ti flex-shrink-0 md:hidden ${c.last_by_ai ? "ti-robot" : "ti-corner-up-left"}`} role="img" aria-label={c.last_by_ai ? "AI-এর উত্তর" : "স্টাফের উত্তর"} />
                      )}
                      <span className="min-w-0 flex-1 truncate">{c.last_direction === "out" && <span className="max-md:hidden">আপনি: </span>}{c.last_message || "—"}</span>
                      {unread && <span className="inline-flex h-[19px] min-w-[19px] flex-shrink-0 items-center justify-center rounded-full bg-[#2554C7] px-1 text-[11px] font-bold text-white md:hidden">{c.unread_count}</span>}
                    </div>
                  )}
                  {!unread && c.last_direction === "in" && c.last_read_by && (
                    <div className="truncate text-[10px] text-[#98A2B3] max-md:hidden"><i className="ti ti-eye mr-0.5" aria-hidden="true" />পড়েছেন {c.last_read_by}</div>
                  )}
                  {/* phone: plain words, no boxes (user, 30 Dec 2026: "humanize") */}
                  <div className="mt-0.5 flex flex-wrap items-center gap-1 max-md:gap-x-2.5 max-md:[&_i]:hidden max-md:[&_span]:!border-0 max-md:[&_span]:!bg-transparent max-md:[&_span]:!px-0 max-md:[&_span]:!text-[12.5px] max-md:[&_span]:!font-medium max-md:[&_span]:!ring-0">
                    {c.status !== "collecting" ? <StatusBadge status={c.status} /> : (!c.name || !c.phone) && <span className="max-md:hidden"><Badge tone="blue">{!c.name && !c.phone ? "নাম ও নম্বর নেই" : !c.name ? "নাম নেই" : "নম্বর নেই"}</Badge></span>}
                    {c.assigned_name && <Badge tone="gray"><i className="ti ti-user-check mr-0.5" aria-hidden="true" />{c.assigned_name}</Badge>}
                    {c.needs_agent && (
                      <span title={c.handoff?.text || "স্টাফ দরকার"}>
                        <Badge tone="red"><i className={`ti ${c.handoff?.icon || "ti-user-exclamation"} mr-0.5`} aria-hidden="true" />
                          স্টাফ দরকার{c.handoff?.kind && c.handoff.kind !== "other" ? ` · ${c.handoff.title}` : ""}</Badge>
                      </span>
                    )}
                    <OmniListBadges info={omniMap[c.id]} />
                    {(c.labels || []).map((l) => <LabelChip key={l.id} label={l} small />)}
                  </div>
                </div>
              </button>
            </li>
            );
          })}
        </ul>
      </div>

      <ResizeHandle className="hidden md:block" width={listW} onWidth={setListW} initial={340} side="right" label="চ্যাট তালিকার মাপ বদলান" />

      {/* thread */}
      <div className={`${activeId ? "flex" : "hidden md:flex"} min-h-0 min-w-0 flex-1 flex-col`}>
        {!active ? (
          <div className="flex flex-1 items-center justify-center px-6 text-center text-sm text-[#667085]">একটি কথোপকথন নির্বাচন করুন।</div>
        ) : (
          <>
            {/* Keep actions beside the contact on mobile; give the centered Page label its own row. */}
            <div data-testid="chat-header" className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 border-b border-[#E4E7EC] px-2 py-1.5 max-md:flex-nowrap max-md:bg-[#FAF9F6] max-md:pl-0 md:px-3">
              <div className="flex flex-shrink-0 items-center gap-1">
                <span className="flex md:hidden"><ChatBackButton onClick={() => onSelect(null)} /></span>
                <ContactAvatar contact={active} size="h-9 w-9 sm:h-10 sm:w-10" onOpen={() => setEditing(true)}
                  openTitle="অতিথির ব্যক্তিগত ও প্ল্যাটফর্মের তথ্য দেখুন" />
              </div>
              <div className="min-w-0 flex-1 md:basis-[9rem]">
                <div className="flex min-w-0 items-center gap-1.5">
                  <span className="truncate text-sm font-black text-[#101828] max-md:text-[15px] max-md:font-bold">{contactTitle(active)}</span>
                  {active.status !== "collecting" && <span className="hidden sm:inline-flex"><StatusBadge status={active.status} /></span>}
                </div>
                <div className="flex min-w-0 items-center gap-x-1.5 overflow-hidden text-[11px] text-[#667085] sm:text-xs">
                  <span className="flex-none truncate">
                    {active.phone || "নম্বর নেই"}<span className="hidden sm:inline">{active.details ? ` · ${active.details.replace(/\s+/g, " ")}` : ""}</span>
                  </span>
                  {/* user, 13 Dec 2026: the opt-in date here instead of the "প্ল্যাটফর্মে দেখুন" link (still in the guest info) */}
                  <OptinBadge contactId={active.id} refreshKey={`${active.last_message_at}|${optinTick}`} />
                  {/* user, 14 Dec 2026 ("aro compact, chat window boro"): the Page and the labels sit in this line —
                      no rows of their own above the chat */}
                  <span className="inline-flex min-w-0 max-w-[16rem] flex-shrink"><ChannelBadge nameOnly channel={active.channel} channelName={active.channel_name} /></span>
                </div>
              </div>
              <div className="ml-auto flex flex-shrink-0 flex-wrap items-center justify-end gap-1 sm:gap-2">
                {history?.busy && <i className="ti ti-loader-2 animate-spin text-[#2554C7]" title="পুরোনো চ্যাট আনা হচ্ছে…" aria-label="পুরোনো চ্যাট আনা হচ্ছে" />}
                {active.meta_inbox_url && (
                  <a ref={metaLinkRef} href={active.meta_inbox_url} target="_blank" rel="noreferrer" onClick={(e) => openMetaChat(e, active.id, active.channel)}
                    title={active.channel === "whatsapp"
                      ? "Meta Business Suite-এর WhatsApp ইনবক্স খুলুন (আপনার নিজের Facebook অ্যাকাউন্টে; Page-এ আপনার যে অনুমতি আছে সেটুকুই দেখাবে)"
                      : "এই চ্যাটটি Meta Business Suite-এ খুলুন (আপনার নিজের Facebook অ্যাকাউন্টে; Page-এ আপনার যে অনুমতি আছে সেটুকুই দেখাবে)"}
                    aria-label="Meta Business Suite-এ খুলুন"
                    className="hidden h-8 flex-shrink-0 items-center gap-1 rounded-lg border border-[#D0D5DD] px-2.5 text-xs font-bold text-[#1877F2] hover:bg-[#F0F5FF] md:flex">
                    <i className="ti ti-brand-meta text-base" aria-hidden="true" /><span className="hidden lg:inline">Business Suite</span>
                  </a>
                )}
                {canLeads && (
                  <Btn variant="teal" className="!px-2 sm:!px-3" onClick={() => setLeadOpen(true)} title="এই অতিথির লিড এন্ট্রি দিন (দিনে একটি; থাকলে এডিট করুন)">
                    <i className="ti ti-user-star" aria-hidden="true" /><span>লিড</span>
                  </Btn>
                )}
                {/* opt-in / name + number request: for everyone with inbox access (user, 14 Dec 2026) */}
                <GuestAskButton contactId={active.id} refreshKey={`${active.last_message_at}|${optinTick}`}
                  windowOpen={Boolean(active.window_open)} onAsked={() => setOptinTick((n) => n + 1)} onError={setError} />
                <OmniHeaderButtons data={omni.data} canAct={omniCanAct} onChanged={omni.reload} onPanel={() => setOmniPanel(true)} />
                {/* everything else in one ⋮ menu, WhatsApp style */}
                <MessageMenu align="right" label="কথোপকথনের অপশন"
                  buttonClassName="flex h-8 w-8 items-center justify-center rounded-lg border border-[#D0D5DD] text-[#475467] hover:bg-[#F9FAFB]"
                  items={[
                    // phone: what has no room in the header
                    { key: "info", icon: "ti-clipboard-list", label: barOpen ? "টাস্ক ও দায়িত্ব লুকান" : "টাস্ক, দায়িত্ব ও লেবেল", hidden: !phone, onClick: () => setBarOpen(!barOpen) },
                    { key: "meta", icon: "ti-brand-meta", label: "Business Suite-এ খুলুন", hidden: !phone || !active.meta_inbox_url, onClick: () => metaLinkRef.current?.click() },
                    { key: "pin", icon: active.pinned_at ? "ti-pinned-off" : "ti-pin", label: active.pinned_at ? "কথোপকথন আনপিন" : "কথোপকথন পিন করুন",
                      hidden: !canPin, onClick: togglePinContact },
                    { key: "history", icon: "ti-history", label: "পুরোনো চ্যাট আনুন", disabled: history?.busy,
                      hidden: !(active.channel === "messenger" || active.channel === "instagram"), onClick: fetchHistory },
                    { key: "download", icon: "ti-download", label: "এই অতিথির চ্যাট ডাউনলোড", hidden: !canExportChat, onClick: () => setExportFor(active) },
                    { key: "block", icon: "ti-ban", label: "অতিথিকে ব্লক করুন", danger: true, hidden: !canReply, onClick: () => setBlocking({ contact: active, reason: "" }) },
                    { key: "delete", icon: "ti-trash", label: "কথোপকথন মুছুন", danger: true, hidden: !can?.("social.manage"), onClick: () => setRemoving(active) },
                  ]} />
              </div>
            </div>

            <AiControlBar contact={active} canAct={canReply} onChanged={loadContacts} working={aiWorking}
              logOpen={logOpen} onToggleLog={toggleLog} />
            <div className={barOpen ? "" : "max-md:hidden"}>
            <AssignmentBar contactId={active.id} isAdmin={isAdmin} onChanged={loadContacts}>
              {/* user, 14 Dec 2026: the labels sit in this third bar */}
              <span className="inline-flex min-w-0 flex-wrap items-center gap-1">
                {(active.labels || []).map((l) => <LabelChip key={l.id} label={l} small />)}
                <ContactLabelPicker contact={active} labels={labels} canManage={Boolean(can?.("social.manage"))} onChanged={loadContacts} />
              </span>
            </AssignmentBar>
            </div>
            <PinnedBar items={pinnedMessages} onOpen={jumpTo} onUnpin={canPin ? togglePinMessage : null} canUnpin={canPin} />
            {history && !history.busy && (
              <div className={`border-b px-3 py-1.5 text-xs font-semibold ${history.ok ? "border-[#ABEFC6] bg-[#ECFDF3] text-[#067647]" : "border-[#FECDCA] bg-[#FEF3F2] text-[#B42318]"}`}>
                <i className={`ti ${history.ok ? "ti-history" : "ti-alert-circle"} mr-1`} aria-hidden="true" />{history.message}
              </div>
            )}
            <div className="min-h-0 flex-1 space-y-2 overflow-y-auto overflow-x-hidden bg-[#F9FAFB] px-2.5 py-2 sm:px-4 sm:py-3">
              {oldChat && (
                <details className="rounded-lg border border-[#E4E7EC] bg-white px-3 py-2 text-xs text-[#344054]">
                  <summary className="cursor-pointer font-semibold">
                    <i className="ti ti-history mr-1" aria-hidden="true" />পুরোনো {oldChat.messages}টি মেসেজের সারাংশ ({formatDateTime(oldChat.since)} – {formatDateTime(oldChat.upto)})
                  </summary>
                  <p className="mt-2 whitespace-pre-wrap break-words leading-relaxed">{oldChat.text}</p>
                </details>
              )}
              {messages.map((m) => {
                const mine = m.direction === "out";
                const caption = senderCaption(m);
                // only picture(s), no text: no bubble frame / border around them
                const imageOnly = m.attachments?.length > 0 && m.attachments.every((a) => a.type === "image" || a.type === "sticker")
                  && (!m.body || isPlaceholder(m.body) || (m.body === "👍" && m.attachments.some((a) => a.like))) && !m.reply_to && !m.forwarded && m.status !== "failed";
                return (
                  <div key={m.id} id={`social-msg-${m.id}`} className={`group/msg flex scroll-mt-16 flex-col rounded-xl transition-colors ${mine ? "items-end" : "items-start"}`}>
                    {newFrom.contact === active.id && newFrom.id === m.id && (
                      <div className="mb-2 flex w-full items-center gap-2 text-[10px] font-bold text-[#2554C7]">
                        <span className="h-px flex-1 bg-[#84ADFF]" />নতুন মেসেজ<span className="h-px flex-1 bg-[#84ADFF]" />
                      </div>
                    )}
                    {m.source?.kind && <div className="mb-1 flex max-w-[85%] lg:max-w-[70%]"><SourceBadge source={m.source} full /></div>}
                    {editingMsg?.id === m.id ? (
                      <div className="w-full max-w-[85%] space-y-1.5 lg:max-w-[70%]">
                        <textarea
                          ref={editingRef}
                          autoFocus
                          rows={1}
                          maxLength={2000}
                          value={editingMsg.text}
                          onChange={(e) => setEditingMsg({ ...editingMsg, text: e.target.value })}
                          onKeyDown={(e) => {
                            if (e.key === "Escape") setEditingMsg(null);
                          }}
                          className={`${INPUT} max-h-40 min-h-10 resize-none leading-snug`}
                          aria-label="মেসেজ সম্পাদনা"
                        />
                        {editingMsg.reached ? (
                          <label className="flex items-start gap-1.5 text-[11px] text-[#344054]">
                            <input type="checkbox" className="mt-0.5" checked={editingMsg.notify !== false}
                              onChange={(e) => setEditingMsg({ ...editingMsg, notify: e.target.checked })} />
                            <span>
                              অতিথিকেও সংশোধন পাঠান (আগের মেসেজের উত্তরে "✏️ সংশোধন: …")। Meta পাঠানো মেসেজ বদলাতে দেয় না —
                              টিক না দিলে শুধু এখানকার কপি বদলাবে।
                            </span>
                          </label>
                        ) : (
                          <p className="text-[10px] text-[#2554C7]">শুধু এখানকার কপি বদলাবে।</p>
                        )}
                        <div className="flex justify-end gap-2">
                          <Btn variant="outline" onClick={() => setEditingMsg(null)}>বাতিল</Btn>
                          <Btn onClick={saveEdit} disabled={!editingMsg.text.trim()}>সংরক্ষণ</Btn>
                        </div>
                      </div>
                    ) : (
                      <div className={`relative max-w-[85%] text-sm max-md:text-[15px] max-md:leading-relaxed lg:max-w-[70%] ${imageOnly ? "" : `rounded-2xl px-3.5 py-2 ${mine ? "rounded-br-md bg-[#2554C7] text-white" : "rounded-bl-md border border-[#E4E7EC] bg-white text-[#101828]"}`} ${m.status === "failed" ? "opacity-60 ring-1 ring-[#D92D20]" : ""}`}>
                        {m.forwarded && <ForwardedLabel mine={mine} />}
                        {m.reply_to && <QuotedMessage quote={m.reply_to.direction === "in" ? { ...m.reply_to, sender_label: contactTitle(active) } : m.reply_to} mine={mine} onOpen={jumpTo} />}
                        <SocialAttachments items={m.attachments} mine={mine} onView={setViewImage} />
                        {!(m.attachments?.length && (isPlaceholder(m.body) || onlyLinks(m.body, m.attachments)
                          || (m.body === "👍" && m.attachments.some((a) => a.like)))) && <LinkedText text={m.body} mine={mine} />}
                        {(mine ? m.guest_reaction : m.reaction) && (
                          <span title={mine ? "অতিথির রিঅ্যাকশন" : "আপনার রিঅ্যাকশন"}
                            className={`absolute -bottom-2.5 ${mine ? "left-1" : "right-1"} rounded-full border border-[#E4E7EC] bg-white px-1 text-sm leading-5 shadow-sm`}>
                            {mine ? m.guest_reaction : m.reaction}
                          </span>
                        )}
                      </div>
                    )}
                    {/* sender + time live outside the bubble, below it */}
                    <div className="mt-0.5 flex max-w-[85%] flex-wrap items-center gap-1.5 px-1 text-[10px] text-[#98A2B3] max-md:text-[11px] max-md:text-[#667085] lg:max-w-[70%]" data-testid="message-caption">
                      {caption && (
                        <span className={`font-bold ${m.sent_by === "ai" ? "text-[#2554C7]" : "text-[#475467]"}`}>
                          {m.sent_by === "ai" && <i className="ti ti-sparkles mr-0.5" aria-hidden="true" />}{caption}
                        </span>
                      )}
                      {m.status === "failed" && <span className="font-semibold text-[#D92D20]" title={m.error}>পাঠানো যায়নি</span>}
                      <span>{timeLabel(m.created_at)}</span>
                      {m.edited_at && <span title="সম্পাদিত">(সম্পাদিত)</span>}
                      {m.pinned_at && <i className="ti ti-pin-filled text-[11px] text-[#2554C7]" title={`পিন করেছেন ${m.pinned_by_name || ""}`} aria-label="পিন করা" />}
                      {mine && <Ticks status={m.status} delivered={Boolean(m.delivered_at)} seen={Boolean(m.guest_read_at)} seenAt={m.guest_read_at} />}
                      {mine && active.channel === "messenger" && m.status === "sent" && (m.sent_by === "ai" || m.sender === "bot") && (
                        // Meta's own behaviour (bug 18 Dec 2026): an app-sent automatic reply reaches the guest but Business
                        // Suite does not always list it — this app is the full record (see docs 30-social-inbox)
                        <span className="inline-flex items-center gap-0.5 text-[#667085]" data-testid="bs-hidden-note"
                          title="অতিথি এই অটো-উত্তর পেয়েছেন। অ্যাপ থেকে পাঠানো অটো-উত্তর Meta Business Suite-এ সবসময় দেখায় না — এটা Meta-র নিজের দেখানোর নিয়ম, আমাদের পাঠানোয় ভুল নয়। পুরো কথোপকথন এখানে আছে।">
                          <i className="ti ti-info-circle text-[12px]" aria-hidden="true" />Business Suite-এ না-ও দেখাতে পারে
                        </span>
                      )}
                      {!mine && m.read_by_name && (
                        <span className="inline-flex items-center gap-0.5 text-[#667085]" title={`প্রথম পড়েছেন ${m.read_by_name || ""} · ${timeLabel(m.read_at)}`}>
                          <i className="ti ti-eye text-[12px]" aria-hidden="true" />{m.read_by_name}
                        </span>
                      )}
                      {editingMsg?.id !== m.id && (
                        <span className="ml-1 inline-flex items-center gap-0.5">
                          {copiedId === m.id && <i className="ti ti-check text-[13px] text-[#12B76A]" title="কপি হয়েছে" aria-label="কপি হয়েছে" />}
                          {m.can_react && canReply && (
                            <span className="relative">
                              <button type="button" onClick={() => setReactFor(reactFor === m.id ? null : m.id)} title="রিঅ্যাক্ট করুন (অতিথির কাছে পৌঁছাবে)" aria-label="রিঅ্যাক্ট"
                                aria-expanded={reactFor === m.id}
                                className="flex h-9 w-9 touch-manipulation items-center justify-center rounded-full text-[#667085] hover:bg-[#E4E7EC] hover:text-[#101828] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF]">
                                <i className="ti ti-mood-smile text-[17px]" aria-hidden="true" />
                              </button>
                              {reactFor === m.id && (
                                <span className="absolute bottom-10 left-0 z-20 flex gap-1 rounded-2xl border border-[#E4E7EC] bg-white p-1.5 shadow-lg">
                                  {(active.channel === "instagram" ? ["❤️"] : REACTIONS).map((emoji) => (
                                    <button key={emoji} type="button" onClick={() => react(m, emoji)} aria-label={`রিঅ্যাকশন ${emoji}`}
                                      title={`রিঅ্যাকশন ${emoji}`}
                                      className={`flex h-10 w-10 touch-manipulation items-center justify-center rounded-full text-[21px] transition-colors hover:bg-[#F2F4F7] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF] ${m.reaction === emoji ? "bg-[#EEF4FF]" : ""}`}>{emoji}</button>
                                  ))}
                                </span>
                              )}
                            </span>
                          )}
                          {/* Reply · Copy · Forward · Share · Pin · Edit · Delete — one ⋮ like WhatsApp */}
                          <MessageMenu size="sm" align={mine ? "right" : "left"} items={messageItems(m)}
                            buttonClassName="flex h-6 w-6 items-center justify-center rounded-full text-[#667085] hover:bg-[#E4E7EC] hover:text-[#101828]" />
                        </span>
                      )}
                    </div>
                    <OmniMessageMeta a={omni.data?.analysis?.[String(m.id)]} mine={mine} onWhy={setWhySession} />
                  </div>
                );
              })}
              {aiWorking ? (
                // the AI is writing this guest's reply right now
                <div className="flex items-end justify-end gap-1.5" role="status">
                  <span className="pb-1 text-[10px] font-semibold text-[#2554C7]">
                    AI উত্তর লিখছে…
                    {canReply && <button type="button" className="ml-1.5 font-bold underline" onClick={() => updateSocialContact(active.id, { ai_enabled: false }).then(() => loadContacts()).catch(() => {})}>থামান</button>}
                  </span>
                  <span className="rounded-2xl rounded-br-md bg-gradient-to-br from-[#2554C7]/10 to-[#0E9384]/10 px-3.5 py-2.5 text-[#2554C7]"><TypingDots /></span>
                </div>
              ) : typing[active.id] && (
                <div className="flex items-end justify-end gap-1.5">
                  <span className="pb-1 text-[10px] font-semibold text-[#2554C7]">{typing[active.id].name} রিপ্লাই লিখছেন…</span>
                  <span className="rounded-2xl rounded-br-md bg-[#2554C7]/10 px-3.5 py-2.5 text-[#2554C7]"><TypingDots /></span>
                </div>
              )}
              <div ref={bottomRef} />
            </div>

            <OmniApprovals data={omni.data} canAct={omniCanAct} onDone={() => { omni.reload(); loadMessages(active.id); loadContacts(); }} />
            <div className="border-t border-[#E4E7EC] bg-[#F9FAFB] px-2 py-1.5 sm:px-3">
              <ErrorLine>{error}</ErrorLine>
              {!active.window_open && (
                <p className="mb-1 truncate px-1 text-[11px] text-[#17368F]" title="Meta-র নিয়ম: অতিথির শেষ মেসেজের ২৪ ঘণ্টা পরে Page থেকে সাধারণ মেসেজ যায় না">
                  <i className="ti ti-clock-pause mr-1" aria-hidden="true" />
                  ২৪ ঘণ্টার সময়সীমা শেষ — অতিথি নতুন মেসেজ দিলে তবেই রিপ্লাই করা যাবে।
                </p>
              )}
              {file && (
                <div className="mb-2 flex items-center gap-2 rounded-lg border border-[#D0D5DD] bg-[#F9FAFB] px-2.5 py-1.5 text-xs">
                  <i className={`ti ${file.type.startsWith("image/") ? "ti-photo" : "ti-file"} text-base text-[#2554C7]`} aria-hidden="true" />
                  <span className="min-w-0 flex-1 truncate font-semibold text-[#344054]">{file.name}</span>
                  <span className="text-[#98A2B3]">{Math.max(1, Math.round(file.size / 1024))} KB · লেখাটি ক্যাপশন হিসেবে যাবে</span>
                  <button type="button" onClick={() => setFile(null)} aria-label="ফাইল বাদ দিন" className="text-[#667085] hover:text-[#D92D20]"><i className="ti ti-x" aria-hidden="true" /></button>
                </div>
              )}
              {!canReply && (
                <p className="mb-1 truncate px-1 text-[11px] text-[#475467]">
                  <i className="ti ti-lock mr-1" aria-hidden="true" />আপনি কথোপকথন দেখতে পারেন, কিন্তু রিপ্লাই পাঠানোর অনুমতি নেই।
                </p>
              )}
              <ReplyBar quote={replyTo} onCancel={() => setReplyTo(null)} />
              {replyDraft.restored && draft && <p className="mb-1 text-[10px] font-semibold text-[#2554C7]"><i className="ti ti-file-pencil mr-0.5" aria-hidden="true" />আগের অসমাপ্ত রিপ্লাই ফিরিয়ে আনা হয়েছে</p>}
              <HermesDraft contactId={active.id} refreshKey={messages.length} disabled={!active.window_open || !canReply}
                onUse={(t) => { onDraftChange(t); replyRef.current?.focus(); }} />
              {/* user, 14 Dec 2026: the box and the bar above it took too much room — WhatsApp-like now: one round box,
                  ✨ AI সাজেশন inside it (its replies open above), a round send button */}
              <form onSubmit={send} className="relative flex items-end gap-1.5">
                <div className="flex min-w-0 flex-1 items-end gap-0.5 rounded-3xl border border-[#D0D5DD] bg-white px-1 py-0.5 transition focus-within:border-[#84ADFF] focus-within:ring-2 focus-within:ring-[#EEF4FF]">
                <input ref={fileRef} type="file" className="hidden" onChange={pickFile}
                  accept="image/*,video/*,audio/*,.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.txt,.zip" />
                <button type="button" onClick={() => fileRef.current?.click()} disabled={!active.window_open || sending || !canReply}
                  title="ছবি বা ফাইল পাঠান" aria-label="ছবি বা ফাইল যোগ করুন"
                  className="inline-flex h-9 w-9 flex-none items-center justify-center rounded-full text-[#475467] transition hover:bg-[#F5F8FF] hover:text-[#2554C7] disabled:opacity-40">
                  <i className="ti ti-paperclip text-lg" aria-hidden="true" />
                </button>
                <StickerPicker onPick={insertSticker} disabled={!active.window_open || sending || !canReply} />
                <textarea
                  ref={replyRef}
                  rows={1}
                  value={draft}
                  maxLength={2000}
                  disabled={!active.window_open || !canReply}
                  onChange={(e) => onDraftChange(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Escape" && replyTo) setReplyTo(null);
                    if (e.key === "Enter" && !e.shiftKey) send(e);
                  }}
                  placeholder="রিপ্লাই লিখুন…" title="পাঠালে এই কথোপকথনের অটো-মেসেজ থেমে যাবে"
                  className="max-h-40 min-h-9 min-w-0 flex-1 resize-none bg-transparent px-1.5 py-1.5 text-[16px] leading-6 text-[#101828] outline-none placeholder:text-[#98A2B3] disabled:cursor-not-allowed md:text-sm"
                  aria-label="রিপ্লাই"
                />
                <ReplySuggestions compact targetKey={active.id} fetcher={() => suggestForContact(active.id)}
                  disabled={!active.window_open || !canReply} onPick={(t) => { onDraftChange(t); replyRef.current?.focus(); }} />
                </div>
                <button type="submit" disabled={(!draft.trim() && !file) || sending || !active.window_open || !canReply} aria-label="পাঠান" title="পাঠান (Enter)"
                  className="inline-flex h-10 w-10 flex-none items-center justify-center rounded-full bg-[#2554C7] text-white shadow-sm transition hover:bg-[#1D3FA8] disabled:bg-[#98A2B3] disabled:shadow-none">
                  <i className={`ti ${sending ? "ti-loader-2 animate-spin" : "ti-send-2"} text-lg`} aria-hidden="true" />
                </button>
              </form>
            </div>
          </>
        )}
      </div>

      {/* the AI's working log: a column on a wide screen, a drawer over the chat on smaller ones */}
      {active && logOpen && (
        <>
          <button type="button" aria-label="AI লগ বন্ধ করুন" onClick={toggleLog} className="fixed inset-0 z-30 bg-black/20 xl:hidden" />
          <ResizeHandle className="hidden xl:block" width={logW} onWidth={setLogW} initial={320} side="left" label="AI লগের মাপ বদলান" />
          <div className="fixed inset-y-0 right-0 z-40 flex w-[min(22rem,92vw)] bg-white shadow-2xl xl:static xl:z-auto xl:w-[var(--log-w)] xl:flex-none xl:shadow-none">
            <AiWorkPanel contact={active} busy={aiWorking} onClose={toggleLog} />
          </div>
        </>
      )}

      {viewImage && <ImageLightbox src={viewImage} alt="" onClose={() => setViewImage("")} />}
      {teachMessage && <TeachAiModal message={teachMessage} time={timeLabel(teachMessage.created_at)} meId={meId} onClose={() => setTeachMessage(null)} />}
      {whySession && <OmniWhy sessionId={whySession} onClose={() => setWhySession(null)} />}
      {omniPanel && omni.data && (
        <OmniPanel data={omni.data} canAct={omniCanAct} isAdmin={omni.isAdmin && can?.("social.manage")} onClose={() => setOmniPanel(false)} onChanged={omni.reload}
          onWhy={(sid) => { setOmniPanel(false); setWhySession(sid); }} />
      )}
      {exportFor !== undefined && (
        <ChatExportModal contact={exportFor} accounts={accounts} canBulk={canExportAll} onClose={() => setExportFor(undefined)} />
      )}
      {blocking && (
        <ConfirmCard title="অতিথিকে ব্লক করবেন?" subtitle={`${contactTitle(blocking.contact)} · ${channelMeta(blocking.contact.channel).label}`}
          icon="ti-ban" confirmLabel="হ্যাঁ, ব্লক করুন" onClose={() => setBlocking(null)} onConfirm={blockConversation}>
          <p>তিনি আর উত্তর পাবেন না, তাঁর মেসেজে নোটিফিকেশন বা লিড হবে না। কথোপকথনটি <b>ব্লক লিস্ট</b> ট্যাবে থাকবে, সেখান থেকে ব্লক তোলা যায়।</p>
          <label className="block text-xs font-bold text-[#344054]">কেন ব্লক করছেন
            <textarea value={blocking.reason} maxLength={500} rows={2} className={`${INPUT} mt-1 font-normal`}
              onChange={(e) => setBlocking({ ...blocking, reason: e.target.value })} placeholder="যেমন: বারবার গালি দিচ্ছেন" />
          </label>
        </ConfirmCard>
      )}
      {removing && (
        <ConfirmCard title="অতিথির কথোপকথন মুছবেন?" subtitle={`${contactTitle(removing)} · ${channelMeta(removing.channel).label}`}
          onClose={() => setRemoving(null)} onConfirm={removeConversation}>
          <p><b>{contactTitle(removing)}</b>-এর সব মেসেজ ও এই কথোপকথনের লিড এই সফটওয়্যার থেকে মুছে যাবে। এটি তাঁর একমাত্র কথোপকথন হলে ইনবক্সের <b>অতিথি প্রোফাইলও</b> মুছে যাবে।</p>
          <p>অতিথির নিজের Messenger / WhatsApp / Instagram-এর কপি মুছবে না।</p>
          <p className="font-semibold text-[#B42318]">এটি ফেরানো যাবে না।</p>
        </ConfirmCard>
      )}
      {editing && active && <ContactInfoModal contact={active} onClose={() => setEditing(false)} onSaved={loadContacts} />}
      {leadOpen && active && <LeadFormModal contact={active} onClose={() => setLeadOpen(false)} onSaved={loadContacts} />}
      {forwardMsg && active && (
        <ForwardModal
          title="মেসেজ ফরোয়ার্ড"
          note
          preview={!isPlaceholder(forwardMsg.body) ? forwardMsg.body : `📎 ${forwardMsg.attachments?.length || 0}টি ফাইল`}
          sections={[
            ...(canReply && !isPlaceholder(forwardMsg.body) ? [{
              key: "contacts", label: "অতিথি (তাঁর প্ল্যাটফর্মে যাবে)",
              items: contacts.filter((c) => c.id !== active.id).map((c) => ({
                id: c.id, label: contactTitle(c), sub: `${channelMeta(c.channel).label}${c.channel_name ? ` · ${c.channel_name}` : ""}`,
                image: c.profile_pic ? profileImageSrc(c.profile_pic) : "", disabled: !c.window_open, hint: c.window_open ? "" : "২৪ ঘণ্টা পার হয়েছে — পাঠানো যাবে না",
              })),
            }] : []),
            ...(canChat ? [
              { key: "conversations", label: "সহকর্মী (চ্যাট)", items: (colleagues?.conversations || []).map((c) => ({ id: c.id, label: c.peer.name, sub: c.peer.designation })) },
              { key: "groups", label: "গ্রুপ চ্যাট", items: (colleagues?.groups || []).map((g) => ({ id: g.group_id, label: g.group_name, sub: "গ্রুপ" })) },
              { key: "people", label: "অন্য সহকর্মী", items: (colleagues?.people || []).filter((u) => !(colleagues?.conversations || []).some((c) => c.peer.id === u.id))
                .map((u) => ({ id: u.id, label: u.name, sub: u.designation || `@${u.username || ""}` })) },
            ] : []),
          ]}
          onClose={() => setForwardMsg(null)}
          onSend={(picked, note) => forward(forwardMsg, picked, note)}
        />
      )}
    </div>
  );
}
