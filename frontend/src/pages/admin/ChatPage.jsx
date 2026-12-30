import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  forwardChatMessage,
  listPinnedChatMessages,
  pinChatMessage,
  pinChatThread,
  listChatMessages,
  listConversations,
  listDirectory,
  listGroupMessages,
  listGroupThreads,
  markConversationRead,
  markGroupRead,
  sendChatMessage,
  sendGroupMessage,
  startConversation,
  uploadChatAttachment,
  getChatUnreadCount,
} from "../../api/guest.js";
import { FileIcon, PaperclipIcon, SearchIcon, SendIcon, UsersIcon } from "../../components/Icons.jsx";
import ProfileAvatar from "../../components/ProfileAvatar.jsx";
import useAutoGrow from "../../hooks/useAutoGrow.js";
import { getHermesChatAccess } from "../../api/hermes.js";
import { HermesListItem, HermesThread } from "./HermesChat.jsx";
import { localDateTime } from "../../utils/localTime.js";
import { useRealtimeRefresh } from "../../realtime/RealtimeContext.jsx";
import { Badge, ErrorLine, INPUT, Person, errorText } from "./ui.jsx";
import { dhakaDateKey, formatDate, formatTime } from "../../utils/format.js";
import MessageRow, { chatTime, resolveUrl } from "../../components/chat/MessageRow.jsx";
import ImageViewer from "../../components/chat/ImageViewer.jsx";
import { downloadAttachment, messageAttachments } from "../../components/chat/MessageTools.jsx";
import { ForwardModal, MessageMenu, PinnedBar, ReplyBar } from "../../components/chat/MessageMenu.jsx";
import { useHideMobileBars } from "../../components/MobileBars.js";
import ChatBackButton from "../../components/chat/ChatBackButton.jsx";

const LIST_MIN = 240;
const LIST_MAX = 560;
const LIST_DEFAULT = 300;
const THREAD_MIN = 320;
const WIDTH_KEY = "qf_chat_list_width";
const MAX_IMAGE_BYTES = 15 * 1024 * 1024;
const MAX_FILE_BYTES = 30 * 1024 * 1024;
const IMAGE_MIME = new Set(["image/jpeg", "image/png", "image/webp", "image/gif"]);
const MAX_ATTACHMENTS = 30; // files in one message (one bubble) — the server allows the same

function readListWidth() {
  try {
    const value = Number(localStorage.getItem(WIDTH_KEY));
    return value >= LIST_MIN && value <= LIST_MAX ? value : LIST_DEFAULT;
  } catch {
    return LIST_DEFAULT;
  }
}

function timeLabel(value) {
  if (!value) return "";
  return dhakaDateKey(value) === dhakaDateKey(new Date()) ? formatTime(value) : formatDate(value);
}

function ThreadNotices() {
  const today = formatDate(new Date());
  return (
    <div className="space-y-3 pb-3">
      <div className="flex justify-center">
        <span className="rounded-full bg-white px-3 py-1 text-[10px] font-bold text-[#667085] shadow-sm ring-1 ring-[#E4E7EC]">{today}</span>
      </div>
      <div className="mx-auto max-w-xl rounded-lg bg-[#FFF2CC] px-4 py-2.5 text-center text-[11px] leading-5 text-[#667085] shadow-sm">
        <i className="ti ti-lock mr-1 text-[#667085]" aria-hidden="true" />
        এই চ্যাটের বার্তা শুধু এই চ্যাটের সদস্যরা দেখতে পারবেন।
      </div>
      <div className="mx-auto max-w-xl rounded-lg bg-white px-4 py-2.5 text-center text-[11px] leading-5 text-[#667085] shadow-sm ring-1 ring-[#EAECF0]">
        <i className="ti ti-clock mr-1 text-[#667085]" aria-hidden="true" />
        বার্তা, ছবি ও ফাইলের কোনো মেয়াদসীমা নেই—এগুলো স্বয়ংক্রিয়ভাবে মুছে যাবে না।
      </div>
    </div>
  );
}

function attachmentLabel(message) {
  const count = message.attachments?.length || 0;
  return count > 1 ? `📎 ${count}টি ফাইল` : "📎 সংযুক্তি";
}

function formatUploadBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  const index = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  const value = bytes / (1024 ** index);
  return `${value >= 10 || index === 0 ? value.toFixed(0) : value.toFixed(1)} ${units[index]}`;
}

function Composer({ onSend, placeholder, disabled, replyTo = null, onCancelReply }) {
  const [draft, setDraft] = useState("");
  const textRef = useAutoGrow(draft); // a long message stays readable while it is typed
  // several files can wait here and go out together, in one bubble
  const [pending, setPending] = useState([]);
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(null);
  const [uploadError, setUploadError] = useState("");
  const [sending, setSending] = useState(false);
  const sendingRef = useRef(false);
  const fileInputRef = useRef(null);

  async function addFiles(fileList) {
    const chosen = Array.from(fileList || []);
    if (!chosen.length || uploading) return;
    const room = MAX_ATTACHMENTS - pending.length;
    const errors = [];
    if (chosen.length > room) errors.push(`একবারে সর্বোচ্চ ${MAX_ATTACHMENTS}টি ফাইল পাঠানো যায়।`);
    const files = chosen.slice(0, Math.max(0, room)).filter((file) => {
      const isImage = IMAGE_MIME.has(file.type);
      if (file.size <= (isImage ? MAX_IMAGE_BYTES : MAX_FILE_BYTES)) return true;
      errors.push(`${file.name}: ${isImage ? "ছবি সর্বোচ্চ 15 MB" : "ফাইল সর্বোচ্চ 30 MB"} পর্যন্ত হতে পারবে।`);
      return false;
    });
    setUploadError(errors.join(" "));
    if (!files.length) return;
    const total = files.reduce((sum, file) => sum + file.size, 0) || 1;
    let done = 0;
    setUploading(true);
    setUploadProgress({ loaded: 0, total, percent: 0, current: 1, count: files.length });
    for (const [position, file] of files.entries()) {
      const isImage = IMAGE_MIME.has(file.type);
      try {
        const res = await uploadChatAttachment(file, (event) => {
          const loaded = done + Math.min(event.loaded || 0, file.size);
          setUploadProgress({ loaded, total, percent: Math.min(100, Math.round((loaded / total) * 100)), current: position + 1, count: files.length });
        });
        setPending((list) => [...list, { ...res.data, local_preview: isImage ? URL.createObjectURL(file) : "" }]);
      } catch (err) {
        errors.push(`${file.name}: ${errorText(err, "আপলোড করা যায়নি।")}`);
        setUploadError(errors.join(" "));
      }
      done += file.size;
    }
    setUploading(false);
    setUploadProgress(null);
  }

  function handleFile(event) {
    const files = event.target.files;
    addFiles(files).finally(() => { event.target.value = ""; });
  }

  async function submit(event) {
    event.preventDefault();
    if (sendingRef.current || uploading || disabled) return;
    const body = draft.trim();
    if (!body && !pending.length) return;
    const first = pending[0];
    const base = first
      ? { body, kind: first.kind, attachment_url: first.url, attachment_name: first.name, attachment_size: first.size, attachment_mime: first.mime,
          attachments: pending.map(({ url, name, size, mime, kind, thumb_url, local_preview }) => ({ url, name, size, mime, kind, thumb_url, local_preview })) }
      : { body, kind: "text" };
    const payload = replyTo ? { ...base, reply_to_id: replyTo.id, reply_to: replyTo } : base;
    sendingRef.current = true;
    setSending(true);
    setUploadError("");
    try {
      await onSend(payload);
      setDraft(""); setPending([]);
      onCancelReply?.();
    } catch (err) { setUploadError(errorText(err, "বার্তা পাঠানো হয়নি। আবার চেষ্টা করুন।")); }
    finally { sendingRef.current = false; setSending(false); }
  }

  return (
    <form onSubmit={submit} className="border-t border-[#E4E7EC] p-3"
      onDragOver={(e) => { if (e.dataTransfer?.types?.includes("Files")) e.preventDefault(); }}
      onDrop={(e) => { if (e.dataTransfer?.files?.length) { e.preventDefault(); addFiles(e.dataTransfer.files); } }}>
      {uploadError && <div className="mb-2"><ErrorLine>{uploadError}</ErrorLine></div>}
      <ReplyBar quote={replyTo} onCancel={onCancelReply} />
      {uploading && uploadProgress && (
        <div className="mb-2 rounded-lg border border-[#D0D5DD] bg-[#F9FAFB] px-3 py-2" role="status" aria-live="polite">
          <div className="mb-1 flex items-center justify-between gap-3 text-xs font-semibold text-[#344054]">
            <span>আপলোড হচ্ছে{uploadProgress.count > 1 ? ` (${uploadProgress.current}/${uploadProgress.count})` : ""}… {uploadProgress.percent}%</span>
            <span className="whitespace-nowrap">{formatUploadBytes(uploadProgress.loaded)} / {formatUploadBytes(uploadProgress.total)}</span>
          </div>
          <div className="h-1.5 overflow-hidden rounded-full bg-[#EAECF0]" aria-hidden="true">
            <div className="h-full rounded-full bg-[#2554C7] transition-[width] duration-150" style={{ width: `${uploadProgress.percent}%` }} />
          </div>
          <div className="mt-1 text-[11px] text-[#667085]">বাকি {formatUploadBytes(Math.max(0, uploadProgress.total - uploadProgress.loaded))}</div>
        </div>
      )}
      {pending.length > 0 && (
        <div className="mb-2 rounded-lg border border-[#E4E7EC] bg-[#F9FAFB] p-2">
          <div className="mb-1.5 flex items-center justify-between text-[11px] font-semibold text-[#667085]">
            <span>{pending.length}টি সংযুক্তি — একসাথে একটি বার্তায় যাবে</span>
            <button type="button" onClick={() => setPending([])} className="rounded px-1.5 py-0.5 hover:bg-[#F2F4F7] hover:text-[#B42318]">সব সরান</button>
          </div>
          <div className="flex max-h-40 flex-wrap gap-2 overflow-y-auto">
            {pending.map((item, index) => (
              <div key={item.url} className="relative" title={item.name}>
                {item.kind === "image" ? (
                  <img src={item.local_preview || resolveUrl(item.thumb_url || item.url)} alt={item.name} className="h-14 w-14 rounded-md object-cover" />
                ) : (
                  <div className="flex h-14 w-28 items-center gap-1.5 rounded-md border border-[#E4E7EC] bg-white px-2">
                    <FileIcon className="h-4 w-4 flex-shrink-0 text-[#2554C7]" />
                    <span className="min-w-0 truncate text-[11px] font-semibold text-[#344054]">{item.name}</span>
                  </div>
                )}
                <button type="button" onClick={() => setPending((list) => list.filter((_, i) => i !== index))} aria-label={`${item.name} সরান`}
                  className="absolute -right-1.5 -top-1.5 flex h-5 w-5 items-center justify-center rounded-full bg-[#344054] text-white shadow hover:bg-[#B42318]">
                  <i className="ti ti-x text-[11px]" aria-hidden="true" />
                </button>
              </div>
            ))}
            {pending.length < MAX_ATTACHMENTS && (
              <button type="button" onClick={() => fileInputRef.current?.click()} disabled={uploading || sending || disabled} aria-label="আরও ফাইল যুক্ত করুন"
                className="flex h-14 w-14 items-center justify-center rounded-md border border-dashed border-[#98A2B3] text-[#667085] hover:border-[#2554C7] hover:text-[#2554C7] disabled:opacity-40">
                <i className="ti ti-plus text-xl" aria-hidden="true" />
              </button>
            )}
          </div>
        </div>
      )}
      <div className="flex items-end gap-1.5 rounded-2xl border border-[#D0D5DD] bg-white p-1.5 transition focus-within:border-[#84ADFF] focus-within:ring-2 focus-within:ring-[#EEF4FF]">
        <input ref={fileInputRef} type="file" multiple className="hidden" onChange={handleFile} accept="image/jpeg,image/png,image/webp,image/gif,.pdf,.doc,.docx,.xls,.xlsx,.csv,.ppt,.pptx,.txt,.zip,.rar,.7z,.mp3,.m4a,.wav,.ogg,.mp4,.mov,.webm,.odt,.ods" />
        <button
          type="button"
          onClick={() => fileInputRef.current?.click()}
          disabled={uploading || sending || disabled}
          aria-label="ছবি বা ফাইল যুক্ত করুন (একসাথে একাধিক)"
          title="ছবি বা ফাইল যুক্ত করুন — একসাথে একাধিক বাছাই করা যায়"
          className="flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-xl text-[#667085] transition hover:bg-[#F2F4F7] disabled:opacity-40"
        >
          {uploading ? <i className="ti ti-loader-2 animate-spin text-lg" aria-hidden="true" /> : <PaperclipIcon className="h-5 w-5" />}
        </button>
        <textarea
          ref={textRef}
          rows={1}
          maxLength={4000}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) submit(e); }}
          onPaste={(e) => { if (e.clipboardData?.files?.length) { e.preventDefault(); addFiles(e.clipboardData.files); } }}
          placeholder={placeholder}
          disabled={disabled || sending}
          className="min-h-10 min-w-0 flex-1 resize-none bg-transparent px-2 py-2 text-[16px] leading-6 text-[#101828] outline-none placeholder:text-[#98A2B3] md:text-sm"
          aria-label="বার্তা"
        />
        <button
          type="submit"
          disabled={disabled || sending || uploading || (!draft.trim() && !pending.length)}
          aria-label="পাঠান"
          className="flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-xl bg-[#2554C7] text-white transition hover:bg-[#17368F] disabled:opacity-40"
        >
          {sending ? <span className="text-xs">পাঠানো হচ্ছে…</span> : <SendIcon className="h-4 w-4" />}
        </button>
      </div>
    </form>
  );
}

// keep the same object for a message that did not change, so only changed
// rows re-render (a refresh no longer redraws every picture of the thread)
function mergeMessages(old, fresh) {
  const byId = new Map(old.map((m) => [m.id, m]));
  return fresh.map((m) => {
    const prev = byId.get(m.id);
    if (!prev) return m;
    return JSON.stringify(withoutLocal(prev)) === JSON.stringify(withoutLocal(m)) ? prev : withLocal(m, prev);
  });
}

// pictures this browser just sent keep showing from memory (no reload flicker)
function withLocal(next, prev) {
  if (!prev) return next;
  const previews = new Map(messageAttachments(prev).filter((a) => a.local_preview).map((a) => [a.url, a.local_preview]));
  const out = prev.local_preview ? { ...next, local_preview: prev.local_preview } : next;
  if (!previews.size || !next.attachments?.length) return out;
  return { ...out, attachments: next.attachments.map((a) => (previews.has(a.url) ? { ...a, local_preview: previews.get(a.url) } : a)) };
}

function withoutLocal(m) {
  return { ...m, local_preview: undefined, attachments: m.attachments?.map(({ local_preview, ...a }) => a) }; // eslint-disable-line no-unused-vars
}

// only what the server takes (the local preview / thumb stay in this browser)
function apiPayload({ local_preview, thumb_url, attachments, reply_to, ...rest }) { // eslint-disable-line no-unused-vars
  return attachments ? { ...rest, attachments: attachments.map(({ local_preview: _p, thumb_url: _t, ...a }) => a) } : rest; // eslint-disable-line no-unused-vars
}

export default function ChatPage({ currentUser }) {
  const [params, setParams] = useSearchParams();
  const cParam = params.get("c");
  const gParam = params.get("g");
  const activeId = cParam ? Number(cParam) : null;
  const hasActiveDirect = Boolean(activeId);
  const hasActiveGroup = Boolean(gParam);
  // ?with=hermes: the Hermes profile (AI agent) — pinned at the top for people allowed to use it
  const hermesOpen = params.get("with") === "hermes";
  const hasAnyActive = hasActiveDirect || hasActiveGroup || hermesOpen;
  useHideMobileBars(hasAnyActive); // phone: a conversation open = whole screen, the app bars go away
  const [hermes, setHermes] = useState(null); // null = not known yet; { allowed, commands }
  const [hermesLast, setHermesLast] = useState("");
  useEffect(() => {
    getHermesChatAccess().then(({ data }) => setHermes(data)).catch(() => setHermes({ allowed: false, commands: [] }));
  }, []);
  const showHermes = Boolean(hermes?.allowed);
  const [listWidth, setListWidth] = useState(readListWidth);
  const containerRef = useRef(null);

  const [conversations, setConversations] = useState([]);
  const [messages, setMessages] = useState([]);
  const [people, setPeople] = useState([]);
  const [query, setQuery] = useState("");
  const [groupThreads, setGroupThreads] = useState([]);
  const [groupMessages, setGroupMessages] = useState([]);
  const [unread, setUnread] = useState({ direct_count: 0, group_count: 0 });
  const [error, setError] = useState("");
  const bottomRef = useRef(null);
  const threadRef = useRef(null);
  const nearBottom = useRef(true);
  const [viewer, setViewer] = useState(null); // { scope, id }
  const [replyTo, setReplyTo] = useState(null); // { scope, quote } — the message the next one answers
  const [forwarding, setForwarding] = useState(null); // { scope, message }
  const [pinned, setPinned] = useState([]); // pinned messages of the open chat
  const activeRef = useRef(activeId);
  activeRef.current = activeId;
  const activeGroupRef = useRef(gParam);
  activeGroupRef.current = gParam;

  const active = useMemo(() => conversations.find((c) => c.id === activeId) || null, [conversations, activeId]);
  const activeGroup = useMemo(() => groupThreads.find((t) => t.group_id === gParam) || null, [groupThreads, gParam]);

  const refreshUnread = useCallback(async () => {
    try { setUnread((await getChatUnreadCount()).data); } catch { /* best-effort */ }
  }, []);

  const loadConversations = useCallback(async () => {
    try { setConversations((await listConversations()).data); }
    catch (err) { setError(errorText(err, "চ্যাট লোড করা যায়নি।")); }
  }, []);

  const loadGroupThreads = useCallback(async () => {
    try { setGroupThreads((await listGroupThreads()).data); }
    catch (err) { setError(errorText(err, "গ্রুপ চ্যাট লোড করা যায়নি।")); }
  }, []);

  const markRead = useCallback(async (id, throughId) => {
    if (document.hidden || !document.hasFocus() || !throughId) return;
    try {
      await markConversationRead(id, throughId);
      window.dispatchEvent(new Event("qf:chat-read-local"));
      loadConversations();
      refreshUnread();
    } catch { /* non-fatal */ }
  }, [refreshUnread, loadConversations]);

  const markGroupReadLocal = useCallback(async (groupId, throughId) => {
    if (document.hidden || !document.hasFocus() || !throughId) return;
    try {
      await markGroupRead(groupId, throughId);
      loadGroupThreads();
      refreshUnread();
    } catch { /* non-fatal */ }
  }, [refreshUnread, loadGroupThreads]);

  useEffect(() => {
    loadConversations(); loadGroupThreads(); refreshUnread();
  }, [loadConversations, loadGroupThreads, refreshUnread]);

  const loadPeople = useCallback(async () => {
    try { setPeople((await listDirectory({ limit: 100 })).data.filter((u) => u.id !== currentUser.id)); }
    catch { /* fallback */ }
  }, [currentUser.id]);

  // people / groups change through realtime (users, group_members) — no polling timer
  useEffect(() => { loadPeople(); }, [loadPeople]);
  useRealtimeRefresh(["users", "group_members"], loadPeople);
  useRealtimeRefresh(["groups", "group_members"], loadGroupThreads);

  useEffect(() => {
    if (!activeId) { setMessages([]); return; }
    let cancelled = false;
    listChatMessages(activeId)
      .then((res) => { if (cancelled) return; setMessages((old) => mergeMessages(old, res.data)); if (!res.offline) markRead(activeId, res.data.at(-1)?.id); })
      .catch((err) => !cancelled && setError(errorText(err)));
    return () => { cancelled = true; };
  }, [activeId, markRead]);

  useEffect(() => {
    if (!gParam) { setGroupMessages([]); return; }
    let cancelled = false;
    listGroupMessages(gParam)
      .then((res) => { if (cancelled) return; setGroupMessages((old) => mergeMessages(old, res.data)); if (!res.offline) markGroupReadLocal(gParam, res.data.at(-1)?.id); })
      .catch((err) => !cancelled && setError(errorText(err)));
    return () => { cancelled = true; };
  }, [gParam, markGroupReadLocal]);

  const syncThreads = useCallback(async () => {
    loadConversations(); loadGroupThreads();
    const directId = activeRef.current;
    const groupId = activeGroupRef.current;
    try {
      if (directId) {
        const res = await listChatMessages(directId);
        if (activeRef.current === directId) {
          setMessages((old) => mergeMessages(old, res.data));
          if (!res.offline) markRead(directId, res.data.at(-1)?.id);
        }
      }
      if (groupId) {
        const res = await listGroupMessages(groupId);
        if (activeGroupRef.current === groupId) {
          setGroupMessages((old) => mergeMessages(old, res.data));
          if (!res.offline) markGroupReadLocal(groupId, res.data.at(-1)?.id);
        }
      }
    } catch { /* keep the visible thread on transient connection failures */ }
  }, [loadConversations, loadGroupThreads, markRead, markGroupReadLocal]);
  useRealtimeRefresh(["chat_messages", "group_messages"], syncThreads);
  useEffect(() => {
    const visible = () => { if (!document.hidden && document.hasFocus()) syncThreads(); };
    window.addEventListener("focus", visible);
    document.addEventListener("visibilitychange", visible);
    return () => { window.removeEventListener("focus", visible); document.removeEventListener("visibilitychange", visible); };
  }, [syncThreads]);

  useEffect(() => {
    function onChat(event) {
      const data = event.detail;
      if (data.type === "chat_message") {
        const incoming = data.message;
        if (data.conversation_id === activeRef.current) {
          setMessages((list) => (list.some((m) => m.id === incoming.id) ? list : [...list, incoming]));
          if (incoming.sender_id !== currentUser.id) markRead(data.conversation_id, incoming.id);
        }
        loadConversations(); refreshUnread();
      } else if (data.type === "chat_read" && data.conversation_id === activeRef.current && data.reader_id !== currentUser.id) {
        const now = data.read_at || localDateTime();
        setMessages((list) => list.map((m) => (m.sender_id === currentUser.id && !m.read_at && (!data.through_id || m.id <= data.through_id) ? { ...m, read_at: now, delivered_at: m.delivered_at || now } : m)));
      } else if (data.type === "chat_updated") {
        if (data.conversation_id === activeRef.current) setMessages(list => list.map(m => m.id === data.message.id ? withLocal(data.message, m) : m));
        loadConversations();
      } else if (data.type === "group_updated") {
        if (data.group_id === activeGroupRef.current) setGroupMessages(list => list.map(m => m.id === data.message.id ? withLocal(data.message, m) : m));
        loadGroupThreads();
      } else if (data.type === "group_message") {
        const incoming = data.message;
        if (data.group_id === activeGroupRef.current) {
          setGroupMessages((list) => (list.some((m) => m.id === incoming.id) ? list : [...list, incoming]));
          if (incoming.sender_id !== currentUser.id) markGroupReadLocal(data.group_id, incoming.id);
        }
        loadGroupThreads(); refreshUnread();
      }
    }
    window.addEventListener("qf:chat", onChat);
    return () => window.removeEventListener("qf:chat", onChat);
  }, [currentUser.id, loadConversations, loadGroupThreads, markRead, markGroupReadLocal, refreshUnread]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: "end" });
    nearBottom.current = true;
  }, [messages.length, groupMessages.length, activeId, gParam]);
  const onThreadScroll = useCallback((e) => {
    const el = e.currentTarget;
    nearBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 160;
  }, []);
  // a picture that finishes loading keeps the newest message in view
  const onMediaLoad = useCallback(() => {
    if (nearBottom.current) bottomRef.current?.scrollIntoView({ block: "end" });
  }, []);
  // the open chat's pinned messages (older ones too); reloaded when a pin changes
  const threadScope = hasActiveDirect ? "direct" : hasActiveGroup ? "group" : null;
  const threadId = hasActiveDirect ? activeId : gParam;
  const pinSignature = (hasActiveDirect ? messages : groupMessages).filter((m) => m.pinned_at).map((m) => `${m.id}:${m.pinned_at}`).join(",");
  useEffect(() => {
    if (!threadScope || !threadId) { setPinned([]); return undefined; }
    let cancelled = false;
    listPinnedChatMessages(threadScope, threadId).then((res) => { if (!cancelled && Array.isArray(res.data)) setPinned(res.data); }).catch(() => {});
    return () => { cancelled = true; };
  }, [threadScope, threadId, pinSignature]);
  useEffect(() => { setReplyTo(null); }, [activeId, gParam]);

  const jumpTo = useCallback((scope, id) => {
    const el = document.getElementById(`msg-${scope}-${id}`);
    if (!el) { setError("বার্তাটি অনেক পুরোনো — এখানে লোড হয়নি।"); return; }
    el.scrollIntoView({ block: "center", behavior: "smooth" });
    el.classList.add("bg-[#FEF0C7]");
    setTimeout(() => el.classList.remove("bg-[#FEF0C7]"), 1600);
  }, []);
  const quoteOf = useCallback((m, scope) => ({
    id: m.id,
    sender_name: m.sender_id === currentUser.id ? "আপনি" : (scope === "group" ? m.sender_name : active?.peer?.name) || "বার্তা",
    body: m.body || (messageAttachments(m).length ? "📎 ফাইল" : ""),
  }), [currentUser.id, active]);
  const replyDirect = useCallback((m) => setReplyTo({ scope: "direct", quote: quoteOf(m, "direct") }), [quoteOf]);
  const replyGroup = useCallback((m) => setReplyTo({ scope: "group", quote: quoteOf(m, "group") }), [quoteOf]);
  const forwardDirect = useCallback((m) => setForwarding({ scope: "direct", message: m }), []);
  const forwardGroup = useCallback((m) => setForwarding({ scope: "group", message: m }), []);
  const jumpDirect = useCallback((id) => jumpTo("direct", id), [jumpTo]);
  const jumpGroup = useCallback((id) => jumpTo("group", id), [jumpTo]);

  async function unpin(message) {
    try {
      const res = await pinChatMessage(threadScope, message.id, false);
      setPinned((list) => list.filter((m) => m.id !== message.id));
      (threadScope === "direct" ? updateDirect : updateGroup)(res.data);
    } catch (err) { setError(errorText(err)); }
  }

  async function toggleThreadPin(kind, refId, next) {
    try {
      await pinChatThread(kind, refId, next);
      if (kind === "direct") loadConversations(); else loadGroupThreads();
    } catch (err) { setError(errorText(err)); }
  }

  const updateDirect = useCallback((updated) => setMessages((list) => list.map((row) => (row.id === updated.id ? withLocal(updated, row) : row))), []);
  const updateGroup = useCallback((updated) => setGroupMessages((list) => list.map((row) => (row.id === updated.id ? withLocal(updated, row) : row))), []);
  const openDirectImage = useCallback((m, index = 0) => setViewer({ scope: "direct", id: `${m.id}:${index}` }), []);
  const openGroupImage = useCallback((m, index = 0) => setViewer({ scope: "group", id: `${m.id}:${index}` }), []);
  // every picture of the thread, also each one of a several-file message
  const viewerImages = useMemo(() => {
    if (!viewer) return [];
    const list = viewer.scope === "direct" ? messages : groupMessages;
    return list.filter((m) => !m.sending).flatMap((m) => messageAttachments(m).map((item, index) => ({ item, index }))
      .filter(({ item }) => item.kind === "image" && item.url)
      .map(({ item, index }) => ({
        id: `${m.id}:${index}`, message: m, index,
        src: resolveUrl(item.url), thumb: resolveUrl(item.thumb_url || ""),
        name: item.name, caption: m.body,
        sender: m.sender_id === currentUser.id ? "আপনি" : (m.sender_name || active?.peer?.name || ""),
        time: chatTime(m.created_at),
      })));
  }, [viewer, messages, groupMessages, currentUser.id, active]);
  const viewerIndex = viewer ? Math.max(0, viewerImages.findIndex((img) => img.id === viewer.id)) : 0;

  useEffect(() => {
    try { localStorage.setItem(WIDTH_KEY, String(listWidth)); } catch { /* non-fatal */ }
  }, [listWidth]);

  const clampWidth = useCallback((value) => {
    const available = containerRef.current?.clientWidth || Infinity;
    return Math.round(Math.max(LIST_MIN, Math.min(value, LIST_MAX, available - THREAD_MIN)));
  }, []);

  function startResize(event) {
    event.preventDefault();
    const startX = event.clientX;
    const startWidth = listWidth;
    const move = (e) => setListWidth(clampWidth(startWidth + e.clientX - startX));
    const stop = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", stop);
      window.removeEventListener("pointercancel", stop);
      document.body.style.userSelect = "";
      document.body.style.cursor = "";
    };
    document.body.style.userSelect = "none";
    document.body.style.cursor = "col-resize";
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", stop);
    window.addEventListener("pointercancel", stop);
  }

  function resizeByKey(event) {
    if (event.key === "ArrowLeft") setListWidth((w) => clampWidth(w - 20));
    else if (event.key === "ArrowRight") setListWidth((w) => clampWidth(w + 20));
    else if (event.key === "Home") setListWidth(LIST_MIN);
    else if (event.key === "End") setListWidth(clampWidth(LIST_MAX));
    else return;
    event.preventDefault();
  }

  async function sendDirect(payload) {
    if (!activeId) return;
    const id = activeId;
    const temporary = `pending-${Date.now()}`;
    setMessages(list => [...list, { ...payload, id: temporary, sender_id: currentUser.id, created_at: localDateTime(), sending: true }]);
    try {
      const res = await sendChatMessage(id, apiPayload(payload));
      if (activeRef.current === id) setMessages(list => { const rows = list.filter(m => m.id !== temporary); const sent = withLocal(res.data, payload); return rows.some(m => m.id === res.data.id) ? rows.map(m => m.id === res.data.id ? withLocal(m, payload) : m) : [...rows, sent]; });
      loadConversations();
    } catch (err) { if (activeRef.current === id) setMessages(list => list.filter(m => m.id !== temporary)); setError(errorText(err)); throw err; }
  }

  async function sendGroup(payload) {
    if (!gParam) return;
    const id = gParam;
    const temporary = `pending-${Date.now()}`;
    setGroupMessages(list => [...list, { ...payload, id: temporary, sender_id: currentUser.id, created_at: localDateTime(), sending: true }]);
    try {
      const res = await sendGroupMessage(id, apiPayload(payload));
      if (activeGroupRef.current === id) setGroupMessages(list => { const rows = list.filter(m => m.id !== temporary); const sent = withLocal(res.data, payload); return rows.some(m => m.id === res.data.id) ? rows.map(m => m.id === res.data.id ? withLocal(m, payload) : m) : [...rows, sent]; });
      loadGroupThreads();
    } catch (err) { if (activeGroupRef.current === id) setGroupMessages(list => list.filter(m => m.id !== temporary)); setError(errorText(err)); throw err; }
  }

  async function openWith(user) {
    try {
      const res = await startConversation(user.id);
      await loadConversations();
      setParams({ c: String(res.data.id) });
    } catch (err) { setError(errorText(err)); }
  }

  // Unified list: direct + groups sorted by last activity
  const unifiedEntries = useMemo(() => {
    const byUser = new Map(people.map((u) => [u.id, u]));
    const items = [];

    for (const c of conversations) {
      const user = byUser.get(c.peer.id);
      items.push({
        kind: "direct", key: `c${c.id}`,
        sortAt: c.last_message_at || c.created_at || "",
        pinned: Boolean(c.pinned),
        conv: c,
        user: { id: c.peer.id, name: c.peer.name, designation: c.peer.designation, profile_image_url: c.peer.profile_image_url, username: user?.username || "", is_online: Boolean(user?.is_online) },
        unreadCount: c.unread_count || 0,
        lastText: c.last_message ? (c.last_message.deleted_at ? "বার্তা মুছে ফেলা হয়েছে" : c.last_message.body || attachmentLabel(c.last_message)) : (c.peer.designation || `@${user?.username || ""}`),
        lastTime: c.last_message_at,
      });
    }

    for (const t of groupThreads) {
      items.push({
        kind: "group", key: `g${t.group_id}`,
        sortAt: t.last_message?.created_at || "",
        pinned: Boolean(t.pinned),
        groupThread: t,
        unreadCount: t.unread_count || 0,
        lastText: t.last_message ? `${t.last_message.sender_name}: ${t.last_message.deleted_at ? "বার্তা মুছে ফেলা হয়েছে" : t.last_message.body || attachmentLabel(t.last_message)}` : "এখনো কোনো বার্তা নেই",
        lastTime: t.last_message?.created_at || null,
      });
    }

    items.sort((a, b) => {
      if (a.pinned !== b.pinned) return a.pinned ? -1 : 1; // pinned chats stay on top
      if (!a.sortAt && !b.sortAt) return 0;
      if (!a.sortAt) return 1;
      if (!b.sortAt) return -1;
      return b.sortAt.localeCompare(a.sortAt);
    });

    const q = query.trim().toLowerCase();
    const filtered = q
      ? items.filter((item) => item.kind === "direct"
          ? [item.user.name, item.user.username, item.user.designation].some((v) => (v || "").toLowerCase().includes(q))
          : (item.groupThread.group_name || "").toLowerCase().includes(q))
      : items;

    const seenUserIds = new Set(conversations.map((c) => c.peer.id));
    const peopleEntries = people
      .filter((u) => !seenUserIds.has(u.id))
      .filter((u) => !q || [u.name, u.username, u.designation].some((v) => (v || "").toLowerCase().includes(q)))
      .map((u) => ({ kind: "direct", key: `u${u.id}`, sortAt: "", conv: null, user: u, unreadCount: 0, lastText: u.designation || `@${u.username}`, lastTime: null }));

    return [...filtered, ...peopleEntries];
  }, [conversations, groupThreads, people, query]);

  const totalUnread = unread.direct_count + unread.group_count;

  return (
    <div className="h-full min-h-[420px] w-full">
      <div
        ref={containerRef}
        style={{ "--list-w": `${listWidth}px` }}
        data-surface="page"
        className="flex h-full flex-col overflow-hidden bg-white"
      >
        <div className="flex min-h-0 flex-1 overflow-hidden">
          {/* Unified list panel */}
          <div className={`${hasAnyActive ? "hidden md:flex" : "flex"} min-h-0 w-full flex-col md:w-[var(--list-w)] md:flex-none`}>
            <div className="border-b border-[#E4E7EC] px-3 py-3">
              <div className="relative">
                <SearchIcon className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#98A2B3]" />
                <input
                  className={`${INPUT} !rounded-full !pl-9`}
                  placeholder="নাম বা গ্রুপ খুঁজুন…"
                  aria-label="চ্যাট খুঁজুন"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                />
                {totalUnread > 0 && (
                  <span className="absolute right-3 top-1/2 -translate-y-1/2">
                    <Badge tone="red">{totalUnread}</Badge>
                  </span>
                )}
              </div>
            </div>

            <ul data-testid="chat-list" className="qf-hover-scroll min-h-0 flex-1 overflow-y-auto">
              {showHermes && (!query.trim() || ["hermes", "হার্মিস", "ai", "এজেন্ট"].some((w) => w.includes(query.trim().toLowerCase()))) && (
                <HermesListItem active={hermesOpen} last={hermesLast} onOpen={() => setParams({ with: "hermes" })} />
              )}
              {unifiedEntries.length === 0 && (query || !showHermes) && (
                <li className="px-4 py-10 text-center text-sm text-[#667085]">
                  {query ? "কাউকে পাওয়া যায়নি।" : "এখনো কোনো চ্যাট নেই।"}
                </li>
              )}
              {unifiedEntries.map((item) => {
                if (item.kind === "group") {
                  const t = item.groupThread;
                  const isActive = t.group_id === gParam;
                  return (
                    <li key={item.key}>
                      <button
                        type="button"
                        onClick={() => setParams({ g: t.group_id })}
                        className={`flex w-full items-center gap-3 border-b border-[#F2F4F7] px-4 py-2.5 text-left transition hover:bg-[#F9FAFB] ${isActive ? "bg-[#EEF4FF]" : ""}`}
                      >
                        {t.image_url ? (
                          <img src={resolveUrl(t.image_url)} alt="" className="h-10 w-10 flex-shrink-0 rounded-full object-cover" />
                        ) : (
                          <span className="flex h-10 w-10 flex-shrink-0 items-center justify-center rounded-full bg-[#EAF0FF] text-[#2554C7]">
                            <UsersIcon className="h-5 w-5" />
                          </span>
                        )}
                        <span className="min-w-0 flex-1">
                          <span className="flex items-center gap-1.5">
                            <span className="block truncate text-sm font-bold text-[#101828]">{t.group_name}</span>
                            <span className="flex-shrink-0 rounded-full bg-[#EAF0FF] px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wide text-[#2554C7]">গ্রুপ</span>
                          </span>
                          <span className={`block truncate text-[11px] ${item.unreadCount ? "font-semibold text-[#344054]" : "text-[#667085]"}`}>{item.lastText}</span>
                        </span>
                        <span className="flex flex-col items-end gap-1">
                          {item.lastTime && <span className="text-[10px] text-[#98A2B3]">{timeLabel(item.lastTime)}</span>}
                          <span className="flex items-center gap-1">
                            {item.pinned && <i className="ti ti-pin-filled text-[12px] text-[#98A2B3]" title="পিন করা চ্যাট" aria-label="পিন করা" />}
                            {item.unreadCount > 0 && <Badge tone="blue">{item.unreadCount}</Badge>}
                          </span>
                        </span>
                      </button>
                    </li>
                  );
                }
                const { conv, user } = item;
                const isActive = conv && conv.id === activeId;
                return (
                  <li key={item.key}>
                    <button
                      type="button"
                      onClick={() => (conv ? setParams({ c: String(conv.id) }) : openWith(user))}
                      className={`flex w-full items-center gap-3 border-b border-[#F2F4F7] px-4 py-2.5 text-left transition hover:bg-[#F9FAFB] ${isActive ? "bg-[#EEF4FF]" : ""}`}
                    >
                      <span className="relative flex-shrink-0">
                        <ProfileAvatar name={user.name} imageUrl={user.profile_image_url} className="h-10 w-10" fallbackClassName="bg-[#2554C7]" />
                        <span className={`absolute -bottom-0.5 -right-0.5 h-3 w-3 rounded-full border-2 border-white ${user.is_online ? "bg-[#12B76A]" : "bg-[#98A2B3]"}`} title={user.is_online ? "অনলাইন" : "অফলাইন"} />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm font-bold text-[#101828]">{user.name}</span>
                        <span className={`block truncate text-[11px] ${item.unreadCount ? "font-semibold text-[#344054]" : "text-[#667085]"}`}>{item.lastText}</span>
                      </span>
                      <span className="flex flex-col items-end gap-1">
                        {item.lastTime && <span className="text-[10px] text-[#98A2B3]">{timeLabel(item.lastTime)}</span>}
                        <span className="flex items-center gap-1">
                          {item.pinned && <i className="ti ti-pin-filled text-[12px] text-[#98A2B3]" title="পিন করা চ্যাট" aria-label="পিন করা" />}
                          {item.unreadCount > 0 && <Badge tone="blue">{item.unreadCount}</Badge>}
                        </span>
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>

          {/* Resizer */}
          <div
            role="separator"
            aria-orientation="vertical"
            aria-label="চ্যাট তালিকার প্রস্থ পরিবর্তন করুন"
            aria-valuenow={listWidth}
            aria-valuemin={LIST_MIN}
            aria-valuemax={LIST_MAX}
            tabIndex={0}
            title="টেনে ছোট/বড় করুন · ডাবল-ক্লিকে রিসেট"
            onPointerDown={startResize}
            onKeyDown={resizeByKey}
            onDoubleClick={() => setListWidth(clampWidth(LIST_DEFAULT))}
            className="relative z-10 hidden w-px flex-none cursor-col-resize touch-none bg-[#E4E7EC] before:absolute before:inset-y-0 before:-inset-x-1.5 before:content-[''] focus:outline-none focus-visible:bg-[#2554C7] md:block"
          />

          {/* Thread panel */}
          <div className={`${hasAnyActive ? "flex" : "hidden md:flex"} min-h-0 min-w-0 flex-1 flex-col`}>
            {!hasAnyActive && (
              <div className="flex flex-1 items-center justify-center px-6 text-center text-sm text-[#667085]">
                বাম দিক থেকে যেকোনো চ্যাট বেছে নিন, তাহলে কথোপকথন শুরু হবে।
              </div>
            )}

            {/* Hermes (AI agent) */}
            {hermesOpen && showHermes && (
              <HermesThread commands={hermes.commands || []} onBack={() => setParams({})} onLast={setHermesLast} />
            )}
            {hermesOpen && hermes && !hermes.allowed && (
              <div className="flex flex-1 items-center justify-center px-6 text-center text-sm text-[#667085]">
                Hermes-এর সাথে চ্যাটের অনুমতি নেই (AI ডেটা বিশ্লেষণ)।
              </div>
            )}
            {hermesOpen && !hermes && <div className="flex flex-1 items-center justify-center text-sm text-[#667085]">লোড হচ্ছে…</div>}

            {/* Direct message thread */}
            {hasActiveDirect && active && (
              <>
                <div className="flex items-center gap-2 border-b border-[#E4E7EC] px-3 py-2.5">
                  <ChatBackButton onClick={() => setParams({})} />
                  <div className="min-w-0 flex-1"><Person name={active.peer.name} imageUrl={active.peer.profile_image_url} sub={active.peer.designation} /></div>
                  <MessageMenu align="right" label="চ্যাটের অপশন" items={[
                    { key: "pin", icon: active.pinned ? "ti-pinned-off" : "ti-pin", label: active.pinned ? "চ্যাট আনপিন করুন" : "চ্যাট পিন করুন (উপরে রাখুন)",
                      onClick: () => toggleThreadPin("direct", active.id, !active.pinned) },
                  ]} />
                </div>
                <PinnedBar items={pinned} onOpen={jumpDirect} onUnpin={unpin} />
                <div ref={threadRef} onScroll={onThreadScroll} className="qf-chat-thread min-h-0 flex-1 space-y-3 overflow-y-auto overflow-x-hidden bg-[#F4F6F9] px-3 pb-4 pt-10 sm:px-4">
                  <ThreadNotices />
                  {messages.map((m) => (
                    <MessageRow key={m.id} message={m} mine={m.sender_id === currentUser.id} scope="direct" userId={currentUser.id}
                      onChange={updateDirect} onError={setError} onOpenImage={openDirectImage} onMediaLoad={onMediaLoad}
                      onReply={replyDirect} onForward={forwardDirect} onJump={jumpDirect} />
                  ))}
                  <div ref={bottomRef} />
                </div>
                <Composer key={`direct-${activeId}`} onSend={sendDirect} placeholder="বার্তা লিখুন…"
                  replyTo={replyTo?.scope === "direct" ? replyTo.quote : null} onCancelReply={() => setReplyTo(null)} />
              </>
            )}

            {/* Group thread */}
            {hasActiveGroup && activeGroup && (
              <>
                <div className="flex items-center gap-2 border-b border-[#E4E7EC] px-3 py-2.5">
                  <ChatBackButton onClick={() => setParams({})} />
                  {activeGroup.image_url ? (
                    <img src={resolveUrl(activeGroup.image_url)} alt="" className="h-9 w-9 flex-shrink-0 rounded-full object-cover" />
                  ) : (
                    <span className="flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-full bg-[#EAF0FF] text-[#2554C7]">
                      <UsersIcon className="h-4 w-4" />
                    </span>
                  )}
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sm font-bold text-[#101828]">{activeGroup.group_name}</div>
                    <div className="text-[11px] text-[#667085]">গ্রুপ চ্যাট</div>
                  </div>
                  <MessageMenu align="right" label="চ্যাটের অপশন" items={[
                    { key: "pin", icon: activeGroup.pinned ? "ti-pinned-off" : "ti-pin", label: activeGroup.pinned ? "চ্যাট আনপিন করুন" : "চ্যাট পিন করুন (উপরে রাখুন)",
                      onClick: () => toggleThreadPin("group", activeGroup.group_id, !activeGroup.pinned) },
                  ]} />
                </div>
                <PinnedBar items={pinned} onOpen={jumpGroup} onUnpin={unpin} />
                <div ref={threadRef} onScroll={onThreadScroll} className="qf-chat-thread min-h-0 flex-1 space-y-3 overflow-y-auto overflow-x-hidden bg-[#F4F6F9] px-3 pb-4 pt-10 sm:px-4">
                  <ThreadNotices />
                  {groupMessages.map((m) => (
                    <MessageRow key={m.id} message={m} mine={m.sender_id === currentUser.id} scope="group" group userId={currentUser.id}
                      onChange={updateGroup} onError={setError} onOpenImage={openGroupImage} onMediaLoad={onMediaLoad}
                      onReply={replyGroup} onForward={forwardGroup} onJump={jumpGroup} />
                  ))}
                  <div ref={bottomRef} />
                </div>
                <Composer key={`group-${gParam}`} onSend={sendGroup} placeholder="গ্রুপে বার্তা লিখুন…"
                  replyTo={replyTo?.scope === "group" ? replyTo.quote : null} onCancelReply={() => setReplyTo(null)} />
              </>
            )}

            {hasActiveDirect && !active && <div className="flex flex-1 items-center justify-center text-sm text-[#667085]">লোড হচ্ছে…</div>}
            {hasActiveGroup && !activeGroup && <div className="flex flex-1 items-center justify-center text-sm text-[#667085]">লোড হচ্ছে…</div>}
          </div>
        </div>

        {error && <div className="flex-shrink-0 p-3"><ErrorLine>{error}</ErrorLine></div>}
        {forwarding && (
          <ForwardModal
            title="বার্তা ফরোয়ার্ড করুন"
            preview={forwarding.message.body || `📎 ${messageAttachments(forwarding.message).length}টি ফাইল`}
            sections={[
              { key: "conversation_ids", label: "চ্যাট", items: conversations.map((c) => ({ id: c.id, label: c.peer.name, sub: c.peer.designation, image: c.peer.profile_image_url ? resolveUrl(c.peer.profile_image_url) : "" })) },
              { key: "group_ids", label: "গ্রুপ", items: groupThreads.map((t) => ({ id: t.group_id, label: t.group_name, sub: "গ্রুপ চ্যাট", image: t.image_url ? resolveUrl(t.image_url) : "" })) },
              { key: "user_ids", label: "অন্য সহকর্মী", items: people.filter((u) => !conversations.some((c) => c.peer.id === u.id)).map((u) => ({ id: u.id, label: u.name, sub: u.designation || `@${u.username || ""}`, image: u.profile_image_url ? resolveUrl(u.profile_image_url) : "" })) },
            ]}
            onClose={() => setForwarding(null)}
            onSend={async (picked) => {
              await forwardChatMessage(forwarding.scope, forwarding.message.id, {
                conversation_ids: picked.conversation_ids || [], group_ids: picked.group_ids || [], user_ids: picked.user_ids || [],
              });
              loadConversations(); loadGroupThreads();
            }}
          />
        )}
        {viewer && viewerImages.length > 0 && (
          <ImageViewer images={viewerImages} index={viewerIndex}
            onIndex={(i) => setViewer((v) => ({ ...v, id: viewerImages[i].id }))}
            onClose={() => setViewer(null)}
            onDownload={(img) => downloadAttachment(viewer.scope, img.message, img.index).catch(() => setError("ছবি ডাউনলোড করা যায়নি।"))} />
        )}
      </div>
    </div>
  );
}
