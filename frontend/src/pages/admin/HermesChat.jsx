import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  cancelHermesSend, confirmHermesSend, findHermesRecipients, getHermesChat, getHermesChatModel, getModelCatalog,
  previewHermesSend, saveHermesSettings, sendHermesChat,
} from "../../api/hermes.js";
import { uploadChatAttachment } from "../../api/guest.js";
import ModelPicker from "../../components/ModelPicker.jsx";
import SkillActionCard from "../../components/chat/SkillActionCard.jsx";
import ChatBackButton from "../../components/chat/ChatBackButton.jsx";
import useAutoGrow from "../../hooks/useAutoGrow.js";
import useDraft from "../../hooks/useDraft.js";
import { ErrorLine, INPUT, errorText } from "./ui.jsx";

/** সব চ্যাট → Hermes: the AI agent as a chat profile. "/" at the start opens the command list
 *  (↑/↓ choose, Enter / Tab take it, Esc closes). Questions run with the person's own data scope (backend).
 *  Super Admin can also send to Telegram / Messenger / WhatsApp / e-mail: always a preview card first, only
 *  "পাঠান" sends. Files are uploaded through internal chat and attached to the previewed delivery. */

const LOGO = "/brand/hermes-mark.png";
const PLATFORMS = {
  telegram: { label: "Telegram", icon: "ti-brand-telegram", tint: "text-[#229ED9]" },
  messenger: { label: "Messenger", icon: "ti-brand-messenger", tint: "text-[#0866FF]" },
  whatsapp: { label: "WhatsApp", icon: "ti-brand-whatsapp", tint: "text-[#25D366]" },
  email: { label: "ইমেইল", icon: "ti-mail", tint: "text-[#2554C7]" },
  team: { label: "টিম চ্যাট", icon: "ti-users-group", tint: "text-[#6941C6]" },
  notify: { label: "জানানোর তালিকা", icon: "ti-list-check", tint: "text-[#B54708]" },
};
const SEND_CMDS = { "/telegram": "telegram", "/messenger": "messenger", "/whatsapp": "whatsapp", "/email": "email", "/notify": "notify" };
// these need words after them
const NEEDS_TEXT = new Set(["/test", "/guest", "/program", "/template", "/learn", "/teach", "/forget"]);
const URL_RE = /(https?:\/\/[^\s]+)/g;
const IS_URL = /^https?:\/\//;
const MAX_IMAGE_BYTES = 15 * 1024 * 1024;
const MAX_FILE_BYTES = 30 * 1024 * 1024;
const MAX_ATTACHMENTS = 30;
const IMAGE_MIME = new Set(["image/jpeg", "image/png", "image/webp", "image/gif"]);
const FILE_ACCEPT = "image/jpeg,image/png,image/webp,image/gif,.pdf,.doc,.docx,.xls,.xlsx,.csv,.ppt,.pptx,.txt,.zip,.rar,.7z,.mp3,.m4a,.wav,.ogg,.mp4,.mov,.webm,.odt,.ods";

function AttachmentPicker({ items, onChange, disabled = false, canAdd = true }) {
  const fileRef = useRef(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");

  async function add(list) {
    const chosen = Array.from(list || []);
    const room = MAX_ATTACHMENTS - items.length;
    const errors = [];
    if (chosen.length > room) errors.push(`একবারে সর্বোচ্চ ${MAX_ATTACHMENTS}টি সংযুক্তি পাঠানো যাবে।`);
    const accepted = chosen.slice(0, Math.max(0, room)).filter((file) => {
      const isImage = IMAGE_MIME.has(file.type);
      if (file.size <= (isImage ? MAX_IMAGE_BYTES : MAX_FILE_BYTES)) return true;
      errors.push(`${file.name}: ${isImage ? "ছবি সর্বোচ্চ 15 MB" : "ফাইল সর্বোচ্চ 30 MB"} পর্যন্ত হতে পারবে।`);
      return false;
    });
    setError(errors.join(" "));
    if (!accepted.length) return;
    setUploading(true);
    for (const file of accepted) {
      try {
        const { data } = await uploadChatAttachment(file);
        onChange((current) => [...current, data]);
      } catch (e) {
        errors.push(`${file.name}: ${errorText(e, "আপলোড করা যায়নি।")}`);
        setError(errors.join(" "));
      }
    }
    setUploading(false);
    if (fileRef.current) fileRef.current.value = "";
  }

  return (
    <div className="space-y-1.5">
      {items.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {items.map((item, index) => (
            <span key={`${item.url}-${index}`} className="inline-flex max-w-full items-center gap-1 rounded-lg bg-[#F2F4F7] px-2 py-1 text-xs text-[#344054]">
              <i className={`ti ${item.kind === "image" ? "ti-photo" : "ti-paperclip"}`} aria-hidden="true" />
              <span className="max-w-[14rem] truncate">{item.name}</span>
              <button type="button" disabled={disabled || uploading} aria-label={`${item.name} বাদ দিন`}
                onClick={() => onChange((current) => current.filter((_, i) => i !== index))}>
                <i className="ti ti-x" aria-hidden="true" />
              </button>
            </span>
          ))}
        </div>
      )}
      {error && <ErrorLine>{error}</ErrorLine>}
      {canAdd && <div>
        <input ref={fileRef} type="file" multiple hidden accept={FILE_ACCEPT} onChange={(e) => add(e.target.files)} />
        <button type="button" disabled={disabled || uploading || items.length >= MAX_ATTACHMENTS}
          onClick={() => fileRef.current?.click()}
          className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[#D0D5DD] px-2.5 text-xs font-semibold text-[#475467] hover:bg-[#F9FAFB] disabled:opacity-40">
          <i className={`ti ${uploading ? "ti-loader-2 animate-spin" : "ti-paperclip"}`} aria-hidden="true" />
          {uploading ? "আপলোড হচ্ছে…" : "ছবি / ফাইল যোগ করুন"}
        </button>
      </div>}
    </div>
  );
}

export function HermesAvatar({ size = "h-10 w-10", img = "h-6 w-6" }) {
  return (
    <span className={`flex ${size} flex-shrink-0 items-center justify-center rounded-full bg-white ring-1 ring-[#E4E7EC]`} aria-hidden="true">
      <img src={LOGO} alt="" className={`${img} object-contain dark:invert`} />
    </span>
  );
}

/** The pinned row at the top of the conversation list. */
export function HermesListItem({ active, last, onOpen }) {
  return (
    <li>
      <button type="button" onClick={onOpen}
        className={`flex w-full items-center gap-3 border-b border-[#F2F4F7] px-4 py-2.5 text-left transition hover:bg-[#F9FAFB] ${active ? "bg-[#EEF4FF]" : ""}`}>
        <HermesAvatar />
        <span className="min-w-0 flex-1">
          <span className="flex items-center gap-1.5">
            <span className="block truncate text-sm font-bold text-[#101828]">Hermes</span>
            <span className="flex-shrink-0 rounded-full bg-[#F4F3FF] px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wide text-[#6941C6]">AI</span>
          </span>
          <span className="block truncate text-[11px] text-[#667085]">{last || "AI এজেন্ট · / লিখে কমান্ড"}</span>
        </span>
        <i className="ti ti-pin-filled text-[12px] text-[#98A2B3]" title="সবসময় উপরে" aria-label="পিন করা" />
      </button>
    </li>
  );
}

function time(iso) {
  if (!iso) return "";
  try { return new Date(iso).toLocaleTimeString("bn-BD", { hour: "numeric", minute: "2-digit" }); } catch { return ""; }
}

/** Text with its links as chips (Drive folders, uploaded files …). */
function Linked({ text }) {
  const parts = String(text || "").split(URL_RE);
  return parts.map((p, i) => (IS_URL.test(p) ? (
    <a key={i} href={p} target="_blank" rel="noreferrer"
      className="mx-0.5 inline-flex max-w-full items-center gap-1 rounded-md bg-black/5 px-1.5 py-0.5 align-middle text-[13px] underline-offset-2 hover:underline">
      <i className={`ti ${/drive\.google|folder/i.test(p) ? "ti-folder" : /\/uploads\//.test(p) ? "ti-paperclip" : "ti-link"}`} aria-hidden="true" />
      <span className="truncate">{p.replace(/^https?:\/\//, "").slice(0, 60)}</span>
    </a>
  ) : <span key={i}>{p}</span>));
}

/** The conversation with Hermes. */
export function HermesThread({ commands = [], onBack, onLast }) {
  const [rows, setRows] = useState(null);
  const [pending, setPending] = useState(null);
  const [err, setErr] = useState("");
  const [text, setText, draft] = useDraft("hermes:chat", "");
  const [pick, setPick] = useState(0);
  const [menuClosed, setMenuClosed] = useState(false);
  const [files, setFiles] = useState([]); // uploaded: [{ url, name }]
  const [uploading, setUploading] = useState(false);
  const [sendForm, setSendForm] = useState(null); // { platform, text }
  const [teamForm, setTeamForm] = useState(null); // { text, step } — /team: template → recipients → review
  const [model, setModel] = useState(null);
  const [catalog, setCatalog] = useState([]);
  const textRef = useAutoGrow(text);
  const bottomRef = useRef(null);
  const fileRef = useRef(null);
  const canSend = commands.some((c) => Boolean(SEND_CMDS[c.command]));
  const canTeam = commands.some((c) => c.command === "/team");

  useEffect(() => {
    getHermesChat().then(({ data }) => setRows(data.messages || [])).catch((e) => { setErr(errorText(e)); setRows([]); });
    getHermesChatModel().then(({ data }) => setModel(data)).catch(() => setModel(null));
    getModelCatalog().then(({ data }) => setCatalog(data.groups || [])).catch(() => setCatalog([]));
  }, []);
  useEffect(() => { bottomRef.current?.scrollIntoView({ block: "end" }); }, [rows, pending, sendForm, teamForm]);
  useEffect(() => { if (rows?.length) onLast?.(rows[rows.length - 1].reply); }, [rows, onLast]);

  const typedCommand = /^\/\S*$/.test(text) ? text.toLowerCase() : null;
  const matches = useMemo(() => (typedCommand === null ? [] : commands.filter((c) => c.command.startsWith(typedCommand))), [commands, typedCommand]);
  const menuOpen = matches.length > 0 && !menuClosed;
  useEffect(() => { setPick(0); setMenuClosed(false); }, [typedCommand]);

  const replaceRow = (row) => setRows((r) => (r || []).map((x) => (x.id === row.id ? row : x)));

  const send = useCallback(async (value) => {
    const links = files.map((f) => `${window.location.origin}${f.url}`).join("\n");
    const body = [(value ?? text).trim(), value === undefined ? links : ""].filter(Boolean).join("\n");
    if (!body || pending) return;
    setErr("");
    setPending(body);
    setText("");
    if (value === undefined) setFiles([]);
    try {
      const { data } = await sendHermesChat(body);
      setRows((r) => [...(r || []), data]);
      draft.clear();
    } catch (e) {
      setErr(errorText(e));
      setText(body);
    } finally {
      setPending(null);
    }
  }, [text, pending, setText, draft, files]);

  function choose(c) {
    if (c.command === "/team") {
      setText(""); setMenuClosed(true); setSendForm(null);
      setTeamForm({ text: "", attachments: files, step: 1 });
      setFiles([]);
      return;
    }
    if (SEND_CMDS[c.command]) {
      setText(""); setMenuClosed(true);
      setSendForm({ platform: SEND_CMDS[c.command], text: "", attachments: files });
      setFiles([]);
      return;
    }
    if (NEEDS_TEXT.has(c.command)) { setText(`${c.command} `); setMenuClosed(true); textRef.current?.focus(); return; }
    send(c.command);
  }

  function onKey(e) {
    if (menuOpen) {
      if (e.key === "ArrowDown") { e.preventDefault(); setPick((p) => (p + 1) % matches.length); return; }
      if (e.key === "ArrowUp") { e.preventDefault(); setPick((p) => (p - 1 + matches.length) % matches.length); return; }
      if (e.key === "Escape") { e.preventDefault(); setMenuClosed(true); return; }
      if (e.key === "Tab" || (e.key === "Enter" && !e.shiftKey)) { e.preventDefault(); choose(matches[pick]); return; }
    }
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); }
  }

  async function attach(list) {
    const chosen = Array.from(list || []);
    const room = MAX_ATTACHMENTS - files.length;
    const errors = [];
    if (chosen.length > room) errors.push(`একবারে সর্বোচ্চ ${MAX_ATTACHMENTS}টি সংযুক্তি পাঠানো যাবে।`);
    const accepted = chosen.slice(0, Math.max(0, room)).filter((file) => {
      const isImage = IMAGE_MIME.has(file.type);
      if (file.size <= (isImage ? MAX_IMAGE_BYTES : MAX_FILE_BYTES)) return true;
      errors.push(`${file.name}: ${isImage ? "ছবি সর্বোচ্চ 15 MB" : "ফাইল সর্বোচ্চ 30 MB"} পর্যন্ত হতে পারবে।`);
      return false;
    });
    setErr(errors.join(" "));
    if (!accepted.length) return;
    setUploading(true);
    try {
      for (const f of accepted) {
        try {
          const { data } = await uploadChatAttachment(f);
          setFiles((x) => [...x, data]);
        } catch (e) {
          errors.push(`${f.name}: ${errorText(e)}`);
          setErr(errors.join(" "));
        }
      }
    } finally { setUploading(false); if (fileRef.current) fileRef.current.value = ""; }
  }

  async function changeModel(v) {
    try {
      await saveHermesSettings({ key_id: v.key_id, model: v.model });
      setModel((m) => ({ ...m, key_id: v.key_id, model: v.model }));
    } catch (e) { setErr(errorText(e)); }
  }

  return (
    <>
      <div className="flex items-center gap-2 border-b border-[#E4E7EC] px-3 py-2.5">
        <ChatBackButton onClick={onBack} />
        <HermesAvatar size="h-9 w-9" img="h-5 w-5" />
        <div className="min-w-0 flex-1">
          <div className="truncate text-sm font-bold text-[#101828]">Hermes</div>
          <div className="truncate text-[11px] text-[#667085]">AI এজেন্ট · <b>/</b> লিখলে কমান্ডের তালিকা</div>
        </div>
      </div>

      <div className="qf-chat-thread min-h-0 flex-1 space-y-3 overflow-y-auto bg-[#F4F6F9] px-3 pb-4 pt-4 sm:px-4" aria-live="polite">
        {rows === null && <p className="py-10 text-center text-sm text-[#667085]">লোড হচ্ছে…</p>}
        {(rows || []).map((m) => (m.kind === "send" ? (
          <SendCard key={m.id} row={m} onChange={replaceRow} onError={setErr} />
        ) : m.kind === "brief" ? (
          <Bubble key={m.id} text={m.reply} at={m.at} />
        ) : m.kind === "skill" ? (
          <div key={m.id} className="space-y-3">
            <Bubble mine text={m.question} at={m.at} />
            <div className="flex justify-start pl-9"><SkillActionCard run={m.skill} onChange={replaceRow} /></div>
          </div>
        ) : (
          <div key={m.id} className="space-y-3">
            <Bubble mine text={m.question} at={m.at} />
            <Bubble text={m.reply} at={m.at} tone={m.status} />
            {(canSend || canTeam) && m.status === "ok" && /^\/template\b/i.test(m.question || "") && (
              <div className="flex flex-wrap gap-1.5 pl-9">
                {canTeam && (
                  <button type="button" onClick={() => { setSendForm(null); setTeamForm({ text: m.reply, step: 1 }); }}
                    className="inline-flex h-8 items-center gap-1.5 rounded-full border border-[#E4E7EC] bg-white px-3 text-xs font-semibold text-[#344054] hover:border-[#B2CCFF]">
                    <i className={`ti ${PLATFORMS.team.icon} ${PLATFORMS.team.tint}`} aria-hidden="true" />টিমে পাঠান
                  </button>
                )}
                {canSend && Object.entries(PLATFORMS).filter(([key]) => key !== "team"
                  && commands.some((command) => command.command === `/${key}`)).map(([key, p]) => (
                  <button key={key} type="button" onClick={() => setSendForm({ platform: key, text: m.reply })}
                    className="inline-flex h-8 items-center gap-1.5 rounded-full border border-[#E4E7EC] bg-white px-3 text-xs font-semibold text-[#344054] hover:border-[#B2CCFF]">
                    <i className={`ti ${p.icon} ${p.tint}`} aria-hidden="true" />{p.label}-এ পাঠান
                  </button>
                ))}
              </div>
            )}
          </div>
        )))}
        {pending && (
          <div className="space-y-3">
            <Bubble mine text={pending} />
            <div className="flex justify-start">
              <div className="flex items-center gap-2 rounded-2xl rounded-bl-md border border-[#E4E7EC] bg-white px-3.5 py-2.5 text-xs text-[#667085]">
                <span className="flex gap-1" aria-hidden="true">
                  {[0, 1, 2].map((i) => <span key={i} className="h-1.5 w-1.5 animate-bounce rounded-full bg-[#98A2B3]" style={{ animationDelay: `${i * 120}ms` }} />)}
                </span>
                Hermes লিখছে…
              </div>
            </div>
          </div>
        )}
        {sendForm && (
          <SendForm initial={sendForm} onClose={(items) => { setFiles(items); setSendForm(null); }}
            onPreview={(row) => { setRows((r) => [...(r || []), row]); setSendForm(null); }} />
        )}
        {teamForm && (
          <TeamForm initial={teamForm} onClose={(items) => { setFiles(items); setTeamForm(null); }}
            onDraft={(row) => setRows((r) => [...(r || []), row])}
            onPreview={(row) => { setRows((r) => [...(r || []), row]); setTeamForm(null); }} />
        )}
        <div ref={bottomRef} />
      </div>

      {err && <div className="px-3 pt-2"><ErrorLine>{err}</ErrorLine></div>}
      <form onSubmit={(e) => { e.preventDefault(); send(); }} className="relative px-3 pb-3 pt-2">
        {menuOpen && (
          // as wide as the input box below it, and tall enough to show most commands without scrolling
          <ul role="listbox" aria-label="Hermes কমান্ড" className="absolute bottom-full left-3 right-3 mb-1 max-h-[min(34rem,65vh)] overflow-y-auto rounded-xl border border-[#E4E7EC] bg-white py-1 shadow-lg">
            {matches.map((c, i) => (
              <li key={c.command} role="option" aria-selected={i === pick}>
                <button type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => choose(c)} onMouseEnter={() => setPick(i)}
                  className={`flex w-full items-start gap-3 px-3 py-2 text-left ${i === pick ? "bg-[#F5F8FF]" : ""}`}>
                  <code className="flex-shrink-0 rounded bg-[#EEF4FF] px-1.5 py-0.5 text-xs font-bold text-[#1D3FA8]">{c.command}</code>
                  <span className="text-xs leading-5 text-[#475467]">{c.text}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
        <div className="rounded-2xl border border-[#D0D5DD] bg-white px-2 pb-1.5 pt-2 shadow-sm focus-within:border-[#84ADFF]">
          {files.length > 0 && (
            <div className="flex flex-wrap gap-1.5 px-1 pb-1.5">
              {files.map((f, i) => (
                <span key={f.url} className="inline-flex max-w-[14rem] items-center gap-1 rounded-lg bg-[#F2F4F7] px-2 py-1 text-xs text-[#344054]">
                  <i className="ti ti-paperclip" aria-hidden="true" /><span className="truncate">{f.name}</span>
                  <button type="button" aria-label={`${f.name} বাদ দিন`} onClick={() => setFiles((x) => x.filter((_, j) => j !== i))}><i className="ti ti-x" aria-hidden="true" /></button>
                </span>
              ))}
            </div>
          )}
          <textarea ref={textRef} rows={1} maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} onKeyDown={onKey}
            placeholder="Hermes-কে বার্তা লিখুন…" aria-label="Hermes-কে বার্তা"
            className="block max-h-40 min-h-[40px] w-full resize-none bg-transparent px-2 py-1.5 text-[15px] leading-snug text-[#101828] outline-none placeholder:text-[#98A2B3]" />
          <div className="flex items-center gap-1">
            <input ref={fileRef} type="file" multiple hidden onChange={(e) => attach(e.target.files)} />
            <button type="button" onClick={() => fileRef.current?.click()} disabled={uploading || files.length >= MAX_ATTACHMENTS} aria-label="ফাইল যোগ করুন" title="Hermes, ইমেইল বা মেসেজে পাঠানোর জন্য ফাইল যোগ করুন"
              className="flex h-9 w-9 items-center justify-center rounded-lg text-[#475467] hover:bg-[#F2F4F7] disabled:opacity-50">
              <i className={`ti ${uploading ? "ti-loader-2 animate-spin" : "ti-plus"}`} style={{ fontSize: 18 }} aria-hidden="true" />
            </button>
            <span className="hidden flex-1 truncate text-center text-[11px] text-[#98A2B3] sm:block">Hermes ভুল করতে পারে — গুরুত্বপূর্ণ তথ্য যাচাই করুন।</span>
            <span className="flex-1 sm:hidden" />
            {catalog.length > 0 && model && (
              <ModelPicker groups={catalog} onChange={changeModel}
                value={{ key_id: model.key_id || catalog.find((g) => g.models.some((x) => x.id === model.model))?.key_id || "", model: model.model }}
                disabled={!model.can_change} placeholder="মডেল" />
            )}
            <button type="submit" disabled={Boolean(pending) || (!text.trim() && !files.length)} aria-label="পাঠান"
              className="flex h-9 w-9 items-center justify-center rounded-lg bg-[#2554C7] text-white transition hover:bg-[#17368F] disabled:opacity-40">
              <i className="ti ti-arrow-up" style={{ fontSize: 18 }} aria-hidden="true" />
            </button>
          </div>
        </div>
        <div className="mt-1.5 flex items-center gap-1 px-2 text-[11px] text-[#98A2B3]">
          <span>Type</span>
          <kbd className="rounded border border-[#EAECF0] bg-white px-1 font-mono text-[10px] text-[#475467]">/</kbd>
          <span>for commands</span>
        </div>
      </form>
    </>
  );
}

/** Pick recipients + text for a platform; "প্রিভিউ" makes the pending card (nothing is sent yet). */
function SendForm({ initial, onClose, onPreview }) {
  const [platform, setPlatform] = useState(initial.platform);
  const [text, setText] = useState(initial.text || "");
  const textRef = useAutoGrow(text, 180);
  const [attachments, setAttachments] = useState(initial.attachments || []);
  const [subject, setSubject] = useState("");
  const [q, setQ] = useState("");
  const [found, setFound] = useState([]);
  const [chosen, setChosen] = useState([]); // [{ to, label, account }]
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => {
    const t = setTimeout(() => findHermesRecipients(platform, q).then(({ data }) => setFound(data)).catch(() => setFound([])), 250);
    return () => clearTimeout(t);
  }, [platform, q]);
  const typed = q.trim();
  const canType = (platform === "telegram" && /^(-?\d{3,20}|@\w{5,32})$/.test(typed)) || (platform === "email" && /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(typed));
  const add = (r) => {
    if (platform === "notify") setChosen([r]);
    else if (!chosen.some((c) => c.to === r.to)) setChosen((c) => [...c, r]);
    setQ("");
  };
  async function preview() {
    setBusy(true); setErr("");
    try {
      const account = platform === "telegram" ? (chosen[0]?.account || "shared")
        : platform === "notify" ? (chosen[0]?.account || chosen[0]?.to || "") : "";
      const { data } = await previewHermesSend({ platform, account, to: chosen.map((c) => c.to), text, subject, attachments });
      onPreview(data);
    } catch (e) { setErr(errorText(e)); } finally { setBusy(false); }
  }
  const p = PLATFORMS[platform];
  return (
    <div className="rounded-2xl border border-[#C7D7FE] bg-white p-3 shadow-sm">
      <div className="mb-2 flex items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1">
          {Object.entries(PLATFORMS).map(([key, x]) => (
            <button key={key} type="button" onClick={() => { setPlatform(key); setChosen([]); }} aria-pressed={platform === key}
              className={`inline-flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-xs font-semibold ${platform === key ? "bg-[#EEF4FF] text-[#1D3FA8]" : "text-[#475467] hover:bg-[#F2F4F7]"}`}>
              <i className={`ti ${x.icon} ${x.tint}`} aria-hidden="true" />{x.label}
            </button>
          ))}
        </div>
        <button type="button" aria-label="বন্ধ" onClick={() => onClose(attachments)} className="flex h-8 w-8 items-center justify-center rounded-lg text-[#667085] hover:bg-[#F2F4F7]"><i className="ti ti-x" aria-hidden="true" /></button>
      </div>
      <div className="mb-2 flex min-h-[2.5rem] flex-wrap items-center gap-1.5 rounded-lg border border-[#D0D5DD] px-2 py-1">
        {chosen.map((c) => (
          <span key={c.to} className="inline-flex items-center gap-1 rounded-full bg-[#EEF4FF] px-2 py-0.5 text-xs font-semibold text-[#17368F]">
            {c.label}<button type="button" aria-label={`${c.label} বাদ দিন`} onClick={() => setChosen((x) => x.filter((y) => y.to !== c.to))}><i className="ti ti-x" aria-hidden="true" /></button>
          </span>
        ))}
        <input value={q} onChange={(e) => setQ(e.target.value)} aria-label="প্রাপক খুঁজুন"
          placeholder={platform === "notify" ? "বিষয় অনুযায়ী জানানোর তালিকা খুঁজুন" : platform === "telegram" ? "chat খুঁজুন বা chat ID লিখুন" : platform === "email" ? "অতিথি খুঁজুন বা ইমেইল লিখুন" : "নাম / ফোন দিয়ে কথোপকথন খুঁজুন"}
          className="min-w-[10rem] flex-1 bg-transparent py-1 text-sm outline-none" />
        {canType && <button type="button" onClick={() => add({ to: typed, label: typed, account: "" })} className="rounded-lg bg-[#2554C7] px-2 py-1 text-xs font-semibold text-white">যোগ করুন</button>}
      </div>
      {found.length > 0 && (
        <ul className="mb-2 max-h-40 overflow-y-auto rounded-lg border border-[#F2F4F7]">
          {found.filter((r) => !chosen.some((c) => c.to === r.to)).map((r) => (
            <li key={`${r.account}:${r.to}`}>
              <button type="button" onClick={() => add(r)} className="flex w-full items-center justify-between gap-2 px-3 py-1.5 text-left text-sm hover:bg-[#F5F8FF]">
                <span className="truncate">{r.label}</span>
                <span className={`flex-shrink-0 text-[11px] ${r.window_open === false ? "text-[#B42318]" : "text-[#98A2B3]"}`}>{r.note}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {platform === "email" && <input className={`${INPUT} mb-2`} value={subject} onChange={(e) => setSubject(e.target.value)} placeholder="বিষয় (subject)" />}
      <textarea ref={textRef} rows={1} value={text} onChange={(e) => setText(e.target.value)} aria-label="মেসেজ"
        placeholder={platform === "notify" ? "আপডেটের লেখা লিখুন — পাঠালে প্রত্যেককে তাদের জানতে চাওয়া বিষয়সহ যাবে" : "মেসেজ লিখুন — বা /template দিয়ে Hermes-কে লিখিয়ে নিন"} className={`${INPUT} max-h-44 min-h-10 resize-none leading-6`} />
      <div className="mt-2">
        {platform === "notify" && <p className="mb-1 text-[11px] text-[#B54708]">শুধু অপেক্ষায় থাকা অতিথিরা preview-তে দেখাবে; জানালে তাঁদের অবস্থা “জানানো হয়েছে” হবে। এই পাঠানোতে শুধু লেখা সমর্থিত।</p>}
        <AttachmentPicker items={attachments} onChange={setAttachments} disabled={busy} canAdd={platform !== "notify"} />
        {platform === "email" && attachments.length > 0 && (
          <p className="mt-1 text-[11px] text-[#667085]">ইমেইলের সব সংযুক্তি মিলিয়ে সর্বোচ্চ 18 MB।</p>
        )}
      </div>
      <ErrorLine>{err}</ErrorLine>
      <div className="mt-2 flex items-center justify-between gap-2">
        <span className="text-[11px] text-[#667085]"><i className={`ti ${p.icon} ${p.tint}`} aria-hidden="true" /> এখনো কিছু যাবে না — আগে প্রিভিউ</span>
        <button type="button" disabled={busy || !chosen.length || (!text.trim() && !attachments.length) || (platform === "notify" && attachments.length > 0)} onClick={preview}
          className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[#2554C7] px-3 text-sm font-semibold text-white disabled:opacity-40">
          <i className="ti ti-eye" aria-hidden="true" />প্রিভিউ
        </button>
      </div>
    </div>
  );
}

/** /team — one message to many staff / groups of the internal chat, sent in the person's own name.
 *  ১) টেমপ্লেট: the main message (typed, or written by Hermes from a topic) → ২) প্রাপক: people and groups →
 *  ৩) রিভিউ: "রিভিউ করুন" makes the preview card in the chat (still editable there), only "পাঠান" sends. */
const TEAM_STEPS = ["টেমপ্লেট", "প্রাপক", "রিভিউ"];

function TeamForm({ initial, onClose, onDraft, onPreview }) {
  const [step, setStep] = useState(initial.step || 1);
  const [text, setText] = useState(initial.text || "");
  const textRef = useAutoGrow(text, 180);
  const [attachments, setAttachments] = useState(initial.attachments || []);
  const [topic, setTopic] = useState("");
  const [drafting, setDrafting] = useState(false);
  const [q, setQ] = useState("");
  const [found, setFound] = useState([]);
  const [chosen, setChosen] = useState([]); // [{ to, label, kind, note }]
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => {
    if (step !== 2) return undefined;
    const t = setTimeout(() => findHermesRecipients("team", q).then(({ data }) => setFound(data || [])).catch(() => setFound([])), 250);
    return () => clearTimeout(t);
  }, [step, q]);
  const add = (r) => setChosen((c) => (c.some((x) => x.to === r.to) ? c : [...c, r]));
  const left = found.filter((r) => !chosen.some((c) => c.to === r.to));

  async function draftWithHermes() {
    if (!topic.trim()) return;
    setDrafting(true); setErr("");
    try {
      const { data } = await sendHermesChat(`/template ${topic.trim()}`);
      onDraft(data);
      if (data.status === "ok" && data.reply) setText(data.reply);
      else setErr(data.reply || "Hermes খসড়া লিখতে পারেনি — নিজে লিখুন");
    } catch (e) { setErr(errorText(e)); } finally { setDrafting(false); }
  }
  async function review() {
    setBusy(true); setErr("");
    try {
      const { data } = await previewHermesSend({
        platform: "team", account: "", to: chosen.map((c) => c.to), text, subject: "", attachments,
      });
      onPreview(data);
    } catch (e) { setErr(errorText(e)); } finally { setBusy(false); }
  }
  const people = chosen.filter((c) => c.kind !== "group").length;
  const groups = chosen.length - people;

  return (
    <div className="rounded-2xl border border-[#D9D6FE] bg-white p-3 shadow-sm">
      <div className="mb-3 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <i className={`ti ${PLATFORMS.team.icon} ${PLATFORMS.team.tint}`} style={{ fontSize: 18 }} aria-hidden="true" />
          <b className="text-sm text-[#101828]">টিমে একসাথে মেসেজ</b>
        </div>
        <button type="button" aria-label="বন্ধ" onClick={() => onClose(attachments)} className="flex h-8 w-8 items-center justify-center rounded-lg text-[#667085] hover:bg-[#F2F4F7]"><i className="ti ti-x" aria-hidden="true" /></button>
      </div>
      <ol className="mb-3 flex items-center gap-1 text-[11px] font-semibold">
        {TEAM_STEPS.map((label, i) => (
          <li key={label} className="flex items-center gap-1">
            <span className={`flex h-5 w-5 items-center justify-center rounded-full ${step > i + 1 ? "bg-[#039855] text-white" : step === i + 1 ? "bg-[#6941C6] text-white" : "bg-[#F2F4F7] text-[#667085]"}`}>
              {step > i + 1 ? <i className="ti ti-check" aria-hidden="true" /> : i + 1}
            </span>
            <span className={step === i + 1 ? "text-[#101828]" : "text-[#667085]"}>{label}</span>
            {i < TEAM_STEPS.length - 1 && <span className="mx-1 h-px w-5 bg-[#E4E7EC]" aria-hidden="true" />}
          </li>
        ))}
      </ol>

      {step === 1 && (
        <div className="space-y-2">
          <div className="flex gap-1.5">
            <input value={topic} onChange={(e) => setTopic(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); draftWithHermes(); } }}
              placeholder="Hermes-কে দিয়ে লেখাতে বিষয় লিখুন — যেমন কালকের মিটিংয়ের রিমাইন্ডার" aria-label="খসড়ার বিষয়" className={INPUT} />
            <button type="button" disabled={drafting || !topic.trim()} onClick={draftWithHermes}
              className="inline-flex h-10 flex-shrink-0 items-center gap-1.5 rounded-lg border border-[#D9D6FE] px-3 text-xs font-semibold text-[#5925DC] hover:bg-[#F4F3FF] disabled:opacity-40">
              <i className={`ti ${drafting ? "ti-loader-2 animate-spin" : "ti-sparkles"}`} aria-hidden="true" />Hermes লিখুক
            </button>
          </div>
          <textarea ref={textRef} rows={1} value={text} onChange={(e) => setText(e.target.value)} maxLength={4000} aria-label="টেমপ্লেট (মূল মেসেজ)"
            placeholder="মূল মেসেজটি লিখুন… {নাম} লিখলে প্রত্যেকের কাছে তার নিজের নাম বসবে (গ্রুপে “সবাই”)।" className={`${INPUT} max-h-44 min-h-10 resize-none leading-6`} />
          <AttachmentPicker items={attachments} onChange={setAttachments} disabled={busy || drafting} />
          <div className="flex justify-end">
            <button type="button" disabled={!text.trim() && !attachments.length} onClick={() => setStep(2)}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[#6941C6] px-3 text-sm font-semibold text-white disabled:opacity-40">
              পরের ধাপ: প্রাপক<i className="ti ti-arrow-right" aria-hidden="true" />
            </button>
          </div>
        </div>
      )}

      {step === 2 && (
        <div className="space-y-2">
          <div className="flex min-h-[2.5rem] flex-wrap items-center gap-1.5 rounded-lg border border-[#D0D5DD] px-2 py-1">
            {chosen.map((c) => (
              <span key={c.to} className="inline-flex items-center gap-1 rounded-full bg-[#F4F3FF] px-2 py-0.5 text-xs font-semibold text-[#5925DC]">
                <i className={`ti ${c.kind === "group" ? "ti-users" : "ti-user"}`} aria-hidden="true" />{c.label}
                <button type="button" aria-label={`${c.label} বাদ দিন`} onClick={() => setChosen((x) => x.filter((y) => y.to !== c.to))}><i className="ti ti-x" aria-hidden="true" /></button>
              </span>
            ))}
            <input value={q} onChange={(e) => setQ(e.target.value)} aria-label="মানুষ বা গ্রুপ খুঁজুন" placeholder="নাম বা গ্রুপ খুঁজুন"
              className="min-w-[10rem] flex-1 bg-transparent py-1 text-sm outline-none" autoFocus />
          </div>
          {left.length > 0 && (
            <div className="rounded-lg border border-[#F2F4F7]">
              <div className="flex items-center justify-between border-b border-[#F2F4F7] px-3 py-1.5 text-[11px] text-[#667085]">
                <span>{left.length} জন / গ্রুপ পাওয়া গেছে</span>
                <button type="button" onClick={() => left.forEach(add)} className="font-semibold text-[#5925DC] hover:underline">সবাইকে যোগ করুন</button>
              </div>
              <ul className="max-h-48 overflow-y-auto">
                {left.map((r) => (
                  <li key={r.to}>
                    <button type="button" onClick={() => add(r)} className="flex w-full items-center justify-between gap-2 px-3 py-1.5 text-left text-sm hover:bg-[#F9F5FF]">
                      <span className="flex min-w-0 items-center gap-2 truncate"><i className={`ti ${r.kind === "group" ? "ti-users text-[#6941C6]" : "ti-user text-[#667085]"}`} aria-hidden="true" />{r.label}</span>
                      <span className="flex-shrink-0 text-[11px] text-[#98A2B3]">{r.note}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
          <div className="flex items-center justify-between gap-2">
            <button type="button" onClick={() => setStep(1)} className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[#D0D5DD] px-3 text-sm font-semibold text-[#344054]">
              <i className="ti ti-arrow-left" aria-hidden="true" />টেমপ্লেট
            </button>
            <button type="button" disabled={!chosen.length} onClick={() => setStep(3)}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[#6941C6] px-3 text-sm font-semibold text-white disabled:opacity-40">
              পরের ধাপ: রিভিউ ({chosen.length})<i className="ti ti-arrow-right" aria-hidden="true" />
            </button>
          </div>
        </div>
      )}

      {step === 3 && (
        <div className="space-y-2">
          <p className="text-xs text-[#475467]">
            যাবে: {people ? `${people} জন` : ""}{people && groups ? " ও " : ""}{groups ? `${groups}টি গ্রুপে` : ""} — আপনার নামে, অভ্যন্তরীণ চ্যাটে।
          </p>
          <p className="whitespace-pre-wrap break-words rounded-lg bg-[#F9FAFB] px-3 py-2 text-sm text-[#101828]"><Linked text={text} /></p>
          {attachments.length > 0 && (
            <ul className="flex flex-wrap gap-1.5">
              {attachments.map((item) => (
                <li key={item.url} className="inline-flex items-center gap-1 rounded-lg bg-[#F2F4F7] px-2 py-1 text-xs text-[#344054]">
                  <i className={`ti ${item.kind === "image" ? "ti-photo" : "ti-paperclip"}`} aria-hidden="true" />{item.name}
                </li>
              ))}
            </ul>
          )}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex gap-1.5">
              <button type="button" onClick={() => setStep(1)} className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[#D0D5DD] px-3 text-sm font-semibold text-[#344054]">
                <i className="ti ti-pencil" aria-hidden="true" />এডিট
              </button>
              <button type="button" onClick={() => setStep(2)} className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[#D0D5DD] px-3 text-sm font-semibold text-[#344054]">
                <i className="ti ti-users" aria-hidden="true" />প্রাপক
              </button>
            </div>
            <button type="button" disabled={busy || !chosen.length || (!text.trim() && !attachments.length)} onClick={review}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[#2554C7] px-3 text-sm font-semibold text-white disabled:opacity-40">
              <i className={`ti ${busy ? "ti-loader-2 animate-spin" : "ti-eye"}`} aria-hidden="true" />প্রিভিউ তৈরি (এখনো যাবে না)
            </button>
          </div>
        </div>
      )}
      <ErrorLine>{err}</ErrorLine>
    </div>
  );
}

const SEND_STATUS = { pending: ["প্রিভিউ — এখনো যায়নি", "bg-[#FFFAEB] text-[#B54708]"], sent: ["গেছে", "bg-[#ECFDF3] text-[#067647]"],
  partial: ["কিছু গেছে", "bg-[#FFFAEB] text-[#B54708]"], failed: ["যায়নি", "bg-[#FEF3F2] text-[#B42318]"], cancelled: ["বাতিল", "bg-[#F2F4F7] text-[#475467]"] };

/** A send in the chat: while pending an editable preview with পাঠান / বাতিল; afterwards each recipient's result. */
function SendCard({ row, onChange, onError }) {
  const meta = row.send || {};
  const p = PLATFORMS[meta.platform] || PLATFORMS.email;
  const [text, setText] = useState(row.reply || "");
  const textRef = useAutoGrow(text, 180);
  const [editing, setEditing] = useState(false); // review first; "এডিট" opens the text again
  const [busy, setBusy] = useState("");
  const pendingRow = row.status === "pending";
  const list = pendingRow ? meta.recipients || [] : (meta.result?.length ? meta.result : meta.recipients || []);
  const okCount = (meta.recipients || []).filter((r) => r.ok).length;
  const [label, cls] = SEND_STATUS[row.status] || [row.status, "bg-[#F2F4F7] text-[#475467]"];
  async function act(kind) {
    setBusy(kind); onError("");
    try {
      const { data } = kind === "send" ? await confirmHermesSend(row.id, text) : await cancelHermesSend(row.id);
      onChange(data);
    } catch (e) { onError(errorText(e)); } finally { setBusy(""); }
  }
  return (
    <div className="flex justify-end">
      <div className="w-full max-w-[34rem] rounded-2xl border border-[#E4E7EC] bg-white p-3 shadow-sm">
        <div className="mb-2 flex flex-wrap items-center gap-2">
          <i className={`ti ${p.icon} ${p.tint}`} style={{ fontSize: 18 }} aria-hidden="true" />
          <b className="text-sm text-[#101828]">{p.label}</b>
          {meta.account_name && <span className="text-xs text-[#667085]">· {meta.account_name}</span>}
          <span className={`ml-auto rounded-full px-2 py-0.5 text-[11px] font-semibold ${cls}`}>{label}</span>
        </div>
        <ul className="mb-2 space-y-1">
          {list.map((r) => (
            <li key={r.to} className="flex items-start gap-2 text-xs">
              <i className={`ti ${r.ok ? "ti-circle-check text-[#067647]" : "ti-alert-circle text-[#B42318]"} mt-0.5`} aria-hidden="true" />
              <span className="font-semibold text-[#344054]">{r.label}</span>
              {r.note && <span className={r.ok ? "text-[#667085]" : "text-[#B42318]"}>{r.note}</span>}
            </li>
          ))}
        </ul>
        {meta.subject && <p className="mb-1 text-xs text-[#667085]">বিষয়: {meta.subject}</p>}
        {(meta.attachments || []).length > 0 && (
          <ul className="mb-2 flex flex-wrap gap-1.5">
            {meta.attachments.map((item) => (
              <li key={item.url} className="inline-flex max-w-full items-center gap-1 rounded-lg bg-[#F2F4F7] px-2 py-1 text-xs text-[#344054]">
                <i className={`ti ${item.kind === "image" ? "ti-photo" : "ti-paperclip"}`} aria-hidden="true" />
                <span className="max-w-[14rem] truncate">{item.name}</span>
              </li>
            ))}
          </ul>
        )}
        {pendingRow && editing ? (
          <textarea ref={textRef} rows={1} value={text} onChange={(e) => setText(e.target.value)} aria-label="পাঠানোর লেখা" className={`${INPUT} max-h-44 min-h-10 resize-none leading-6`} autoFocus />
        ) : pendingRow ? (
          <p className="whitespace-pre-wrap break-words rounded-lg bg-[#F9FAFB] px-3 py-2 text-sm text-[#101828]"><Linked text={text} /></p>
        ) : (
          <p className="whitespace-pre-wrap break-words rounded-lg bg-[#F9FAFB] px-3 py-2 text-sm text-[#101828]"><Linked text={row.reply} /></p>
        )}
        {pendingRow && (
          <div className="mt-2 flex items-center justify-end gap-2">
            <span className="mr-auto text-[11px] text-[#667085]">{okCount}/{(meta.recipients || []).length} {meta.platform === "team" ? "জন / গ্রুপে" : "জনের কাছে"} যাবে</span>
            <button type="button" disabled={Boolean(busy)} onClick={() => setEditing((v) => !v)}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[#D0D5DD] px-3 text-sm font-semibold text-[#344054] hover:bg-[#F9FAFB]">
              <i className={`ti ${editing ? "ti-eye" : "ti-pencil"}`} aria-hidden="true" />{editing ? "রিভিউ" : "এডিট"}
            </button>
            <button type="button" disabled={Boolean(busy)} onClick={() => act("cancel")}
              className="h-9 rounded-lg border border-[#D0D5DD] px-3 text-sm font-semibold text-[#344054] hover:bg-[#F9FAFB]">বাতিল</button>
            <button type="button" disabled={Boolean(busy) || !okCount || (!text.trim() && !(meta.attachments || []).length)} onClick={() => act("send")}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[#039855] px-3 text-sm font-semibold text-white hover:bg-[#027A48] disabled:opacity-40">
              <i className={`ti ${busy === "send" ? "ti-loader-2 animate-spin" : "ti-send"}`} aria-hidden="true" />পাঠান
            </button>
          </div>
        )}
        {row.at && <p className="mt-1 text-right text-[10px] text-[#98A2B3]">{time(row.at)}</p>}
      </div>
    </div>
  );
}

function Bubble({ mine = false, text, at, tone }) {
  const cls = mine
    ? "rounded-2xl rounded-br-md bg-[#2554C7] text-white"
    : `rounded-2xl rounded-bl-md border bg-white text-[#101828] ${tone === "error" ? "border-[#FECDCA]" : tone === "refused" ? "border-[#FEDF89]" : "border-[#E4E7EC]"}`;
  return (
    <div className={`flex ${mine ? "justify-end" : "justify-start"}`}>
      <div className={`flex max-w-[88%] items-end gap-2 lg:max-w-[70%] ${mine ? "flex-row-reverse" : ""}`}>
        {!mine && <HermesAvatar size="h-7 w-7" img="h-4 w-4" />}
        <div className={`flex min-w-0 flex-col ${mine ? "items-end" : "items-start"}`}>
          <div className={`${cls} whitespace-pre-wrap break-words px-3.5 py-2 text-[14px] leading-relaxed`}><Linked text={text} /></div>
          {at && <span className="mt-0.5 px-1 text-[10px] text-[#98A2B3]">{time(at)}</span>}
        </div>
      </div>
    </div>
  );
}
