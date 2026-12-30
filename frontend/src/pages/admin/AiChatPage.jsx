import { createPortal } from "react-dom";
import SnipOverlay from "../../components/chat/SnipOverlay.jsx";
import MarkdownView from "../../components/MarkdownView.jsx";
import { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import ChatTable from "../../components/chat/ChatTable.jsx";
import SheetLink from "../../components/chat/SheetLink.jsx";
import ChatActions from "../../components/chat/ChatActions.jsx";
import { chatHistory, joinMemos, MESSAGE_CHARS } from "../../components/chat/chatHistory.js";
import SkillActionCard from "../../components/chat/SkillActionCard.jsx";
import WidgetSendActionCard from "../../components/chat/WidgetSendActionCard.jsx";
import WorkflowStartCard from "../../components/chat/WorkflowStartCard.jsx";
import AgentActionCard, { OpenPageCard, WebSources, uniquePageBlocks } from "../../components/chat/AgentActionCard.jsx";
import { AttachButton, AttachChips, ComposerLinkPreviews, LinkPreviews, SentFiles, forAgent, forMessage, useChatAttachments } from "../../components/chat/ChatAttachments.jsx";
import usePermissions from "../../hooks/usePermissions.js";
import useAutoGrow from "../../hooks/useAutoGrow.js";
import {
  addAiMemory, clearAiMemory, deleteAiChat, deleteAiMemory, getAiChat, listAiChats, listAiMemory,
  patchAiChat, readModelPref, saveAiChat, streamAiAgent, sendAiChat, updateAiMemory, writeModelPref,
} from "../../api/aiChat.js";
import { attachAiFile } from "../../api/aiChat.js";
import { attachTrainerFile, deleteAiLesson, getAiTestChat, getAiTrainerModels, getModelCatalog, resetAiTestChat, rewindAiTestChat, sendAiTestChat, sendAiTestChatFile } from "../../api/social.js";
import ModelPicker from "../../components/ModelPicker.jsx";
import { runTrainerRounds } from "./social/trainerRounds.js";
import TrainerProgress from "./social/TrainerProgress.jsx";
import { filledNote, fillPage, openForm, pageControls } from "../../components/chat/pageForm.js";

// the charting library (~300 KB) loads only when an answer actually has a chart
const ChatChart = lazy(() => import("../../components/chat/ChatChart.jsx"));

/* AI চ্যাট — the widget's full view (AI এজেন্ট → সহকারী → AI চ্যাট, and the widget's ⤢ button).
 * One place for every AI conversation of the app:
 *   সহকারী          the permission-scoped assistant (/api/agent/chat): docs, tables, charts, filters, navigation and confirmed actions
 *   AI শেখান         the trainer (was AI-কে নির্দেশ দিন): rules / lessons / skills / knowledge, saved for real
 *   অতিথি হয়ে টেস্ট   talk to the Social Inbox AI as a guest would (nothing is sent to anyone)
 * Layout follows the user's reference: left sidebar (new chat, search, recents with pin / rename / delete, memory),
 * a greeting + centred composer on an empty chat, the composer with a mode chip and a model chip.
 * History and memory live on the server, per user (routers/ai_chat_store.py). */

const MODES = {
  assistant: { label: "সহকারী", icon: "ti-quantum-ai", hint: "ডকুমেন্টেশন, search / filter, action preview-confirm, চার্ট ও পেজে নিয়ে যাওয়া", placeholder: "কী জানতে চান লিখুন…" },
  trainer: { label: "AI শেখান", icon: "ti-school", hint: "অতিথি-AI কী করবে সাধারণ ভাষায় লিখুন — নিয়ম / স্কিল / নলেজে সেভ হয়", placeholder: "এজেন্টকে কী শেখাতে চান লিখুন…" },
  guest: { label: "অতিথি হয়ে টেস্ট", icon: "ti-user-question", hint: "ইনবক্সের AI-কে অতিথির মতো লিখুন — কাউকে পাঠানো হয় না; ভুল উত্তরের নিচে \"এভাবে নয়\" চেপে সেখানেই শেখান", placeholder: "অতিথির মতো লিখুন…" },
  // 19 Dec 2026 (user): a chat that is not saved and leaves nothing in the AI's memory
  incognito: { label: "ইনকগনিটো", icon: "ti-spy", hint: "সহকারীর মতোই — কিন্তু চ্যাট সেভ হয় না, মেমরিতে কিছু থাকে না", placeholder: "ইনকগনিটো প্রশ্ন লিখুন…" },
};
const SUGGESTIONS = {
  // one per kind of work; with "…" = goes into the box to be finished, not sent (user, 30 Dec 2026: "user friendly")
  assistant: ["আজ কী কী কাজ বাকি, কাকে আগে উত্তর দেব?", "ইনবক্স এজেন্টকে শেখাও: অতিথি … বললে … বলবে", "নলেজে রাখো: প্রশ্ন: … উত্তর: …",
    "ইনবক্স এজেন্ট আজ কোথায় ভুল উত্তর দিয়েছে দেখো", "এই মাসে কতজন নতুন অতিথি মেসেজ দিয়েছেন?", "নতুন লিড কীভাবে যোগ করব?"],
  trainer: ["সব উত্তরের শুরুতে সালাম দেবে না, শুধু প্রথম উত্তরে দেবে।", "কেউ ভর্তি হতে চাইলে আগে জেলা জিজ্ঞেস করবে।", "উত্তর-না-জানা প্রশ্নগুলো দেখে কী তথ্য লাগবে বলো।"],
  guest: ["আসসালামু আলাইকুম", "কোর্সের ফি কত?", "পরের প্রোগ্রাম কবে?"],
  incognito: ["এই পাতায় কী কী করা যায়?", "এই পাতার তথ্যগুলো সংক্ষেপে বলো"],
};
const PANEL_SUGGESTIONS = ["এই পাতায় কী কী করা যায়?", "এই পাতায় যা দেখছি তা বুঝিয়ে বলো", "এখান থেকে কাজটা কীভাবে করব?"];
const SAVED_TYPE = {
  rule: ["স্থায়ী নির্দেশ", "rules"], lesson: ["নিয়ম / সঠিক উত্তর", "lessons"], skill: ["ওয়ার্কফ্লো (স্কিল)", "skills"], memory: ["মনে রাখা উত্তর", "lessons"],
  source: ["তথ্যের উৎস (লিংক)", "sheets"],
  answer: ["নলেজে উত্তর", "items"], access: ["অ্যাক্সেস বোর্ড", "access"], deleted: ["মোছা হয়েছে", "lessons"],
};
const GUEST_MODE = {
  rag: "Q&A থেকে উত্তর", general: "AI নিজে উত্তর দিয়েছে", smalltalk: "রেডি উত্তর", workflow: "ওয়ার্কফ্লো",
  fallback: "উত্তর দিতে পারেনি", handoff: "মানুষের হাতে", error: "ত্রুটি",
  directory: "ঠিকানা / বই / লিংকের তালিকা থেকে", schedule: "প্রোগ্রাম তালিকা থেকে", action: "কাজ (রেজিস্ট্রেশন ইত্যাদি)",
  notify: "পরে জানানোর তালিকায়", care: "যত্নের উত্তর, স্টাফকে জানানো", link: "লিংক — স্টাফকে জানানো",
};
/** A saved chat whose last question got no answer (the page was closed / reloaded meanwhile): say so, with a retry button. */
const withCut = (list) => (list.length && list[list.length - 1].role === "user"
  ? [...list, { role: "error", text: "পাতা বন্ধ বা রিলোড হওয়ায় এই প্রশ্নের উত্তর আসেনি।" }] : list);
/** The test chat's messages: a guest's file shows as its chip (the "[ছবি: name]" stand-in text is left out). */
const guestMessages = (list) => (list || []).map((m) => ({
  id: m.id, // a question of the test chat is edited from here (rewind)
  role: m.direction === "in" ? "user" : "assistant",
  text: m.files?.length && /^\[.*\]$/.test(m.body || "") ? "" : m.body,
  ...(m.files?.length ? { files: m.files } : {}),
}));
const FILE_NOTE = {
  assistant: "ফাইলের লেখা প্রশ্নের সঙ্গে AI পড়বে",
  trainer: "ফাইলের লেখা নির্দেশের সঙ্গে AI ম্যানেজার পড়বে — কিছু নিজে সেভ হয় না, AI যা শেখায় তা-ই সেভ হয়",
  guest: "অতিথি পাঠালে যেভাবে হয়: ছবি দেখা / ভয়েস শোনা / ফাইল পড়া — মডেল বা সুইচ না থাকলে অতিথি যে উত্তর পান সেটাই",
  incognito: "ফাইলের লেখা প্রশ্নের সঙ্গে AI পড়বে — কিছু সেভ হয় না",
};

/** What the person sees on the page now (the side panel sends it with every question): title, headings, a short text. */
function pageContext() {
  const main = document.querySelector("main.qf-main") || document.body;
  const heads = [...main.querySelectorAll("h1, h2, h3, [role=tab][aria-selected=true]")]
    .map((el) => (el.innerText || "").trim()).filter(Boolean).slice(0, 12);
  const text = (main.innerText || "").replace(/\s+/g, " ").trim().slice(0, 900);
  return `শিরোনাম: ${document.title} | অংশ: ${heads.join(" · ")} | লেখা: ${text}`.slice(0, 1900);
}
const pagePath = () => (window.location.pathname + window.location.search).slice(0, 300);

/** A picture of the page beside the panel (never the panel itself): {canvas, rect (its place on screen), scale}. */
async function captureShot() {
  const { default: html2canvas } = await import("html2canvas");
  const target = document.querySelector("main.qf-main") || document.body;
  const scale = Math.min(1, 1600 / Math.max(1, target.clientWidth));
  const box = target.getBoundingClientRect();
  const canvas = await html2canvas(target, {
    logging: false, useCORS: true, backgroundColor: "#ffffff",
    scale,
    width: target.clientWidth, height: target.clientHeight, x: 0, y: target.scrollTop, scrollY: -target.scrollTop,
    // the panel stays in the copy (only made invisible): removing it gave the page more room, so the copy was laid
    // out wider than the screen — columns moved, a narrow (mobile) layout showed (user, 19 Dec 2026)
    onclone: (doc) => doc.querySelectorAll("[data-ai-panel], [data-ai-launcher]").forEach((el) => { el.style.visibility = "hidden"; }),
  });
  return { canvas, scale, rect: { left: box.left, top: box.top, width: target.clientWidth, height: target.clientHeight } };
}

/** The REAL picture of this browser tab — exactly what the person sees (user, 19 Dec 2026: "ami jevabe dekhchi, ja
 *  dekhchi ter e short newa jacha na"; the page copy above can differ). The browser asks once per picture which tab to
 *  share (this tab is offered first); the stream stops right after one frame. null = not possible here (phone, older
 *  browser, the person said no, or chose another window) → the page copy is used. */
async function captureScreen() {
  const md = navigator.mediaDevices;
  if (!md?.getDisplayMedia || window.matchMedia?.("(pointer: coarse)").matches) return null;
  let stream;
  try {
    stream = await md.getDisplayMedia({
      video: { displaySurface: "browser", frameRate: 5 }, audio: false,
      preferCurrentTab: true, selfBrowserSurface: "include", surfaceSwitching: "exclude", monitorTypeSurfaces: "exclude",
    });
  } catch { return null; }
  try {
    const [track] = stream.getVideoTracks();
    if (track?.getSettings?.().displaySurface && track.getSettings().displaySurface !== "browser") return null;
    const video = document.createElement("video");
    video.muted = true;
    video.playsInline = true;
    video.srcObject = stream;
    await video.play();
    await new Promise((resolve) => setTimeout(resolve, 400)); // the browser's "sharing" dialog is gone from the frame
    if (!video.videoWidth) return null;
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext("2d").drawImage(video, 0, 0);
    return { canvas, fit: true };
  } catch { return null; } finally { stream.getTracks().forEach((tr) => tr.stop()); }
}

/** The whole page as a JPEG file (the automatic "প্রতিবার পাতার ছবি"). */
async function capturePage() {
  const { canvas } = await captureShot();
  const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.82));
  if (!blob) throw new Error("no picture");
  return new File([blob], `page-${new Date().toISOString().slice(11, 19).replace(/:/g, "")}.jpg`, { type: "image/jpeg" });
}
const OLD_LOCAL = "qf_ai_chat_sessions_v1"; // history kept in this browser before the server kept it
const newId = () => `c${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`;
const FOCUS = "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF]";

function errorText(err, fallback = "AI সহকারীর সঙ্গে সংযোগ করা যাচ্ছে না। আবার চেষ্টা করুন।") {
  const d = err?.response?.data?.detail;
  if (typeof d === "string" && d.trim()) return d;
  if (Array.isArray(d)) return d.map((x) => x?.msg || String(x || "")).filter(Boolean).join("; ") || fallback;
  return fallback;
}

/** fill_form: what the AI typed into the page's boxes — the send / submit button is the person's (never pressed by the AI). */
function FillFormNote({ block }) {
  const done = block.result?.filled || [];
  const missed = block.result?.missed || [];
  return (
    <div className="rounded-xl border border-[#DDD6FE] bg-[#F5F3FF] px-3 py-2 text-[13px] text-[#4C1D95]">
      <div className="flex items-center gap-1.5 font-semibold"><i className="ti ti-forms" aria-hidden="true" /> পাতার ঘরে লিখে দিয়েছি</div>
      {done.length > 0 && <div className="mt-1">{done.join(" · ")}</div>}
      {missed.length > 0 && <div className="mt-1 text-[#B42318]">লেখা যায়নি (ঘর বা বিকল্প মেলেনি): {missed.join(" · ")}</div>}
      {!block.result && <div className="mt-1">{block.fields.map((f) => f.box).join(" · ")}</div>}
      {block.fields.some((f) => f.draft) && <div className="mt-1 text-[#B54708]">কিছু লেখা AI নিজে সাজিয়েছে (খসড়া) — পড়ে ঠিক করে নিন।</div>}
      <div className="mt-1 text-[12px] text-[#5B21B6]">লেখাগুলো দেখে নিন — পাঠান / সাবমিট / সেভ বোতাম আপনি নিজে চাপবেন; AI চাপে না।</div>
    </div>
  );
}

function Blocks({ blocks: allBlocks }) {
  const navigate = useNavigate();
  const blocks = uniquePageBlocks(allBlocks);
  if (!blocks?.length) return null;
  return (
    <div className="mt-3 space-y-3">
      <WebSources blocks={blocks} />
      {blocks.map((block, index) =>
        block.type === "table" ? <ChatTable key={index} title={block.title} columns={block.columns} rows={block.rows} editable={false} allowGoogleSheet={false} />
          : block.type === "sheet_link" ? <SheetLink key={index} url={block.url} title={block.title} />
            : block.type === "chart" ? (
              <Suspense key={index} fallback={<div className="h-48 animate-pulse rounded-xl bg-[#F2F4F7]" />}>
                <ChatChart title={block.title} chart_type={block.chart_type} labels={block.labels} series={block.series} />
              </Suspense>
            ) : block.type === "skill_action" ? <SkillActionCard key={index} run={block.run} apiBase="/api/agent/widget/skill" />
              : block.type === "workflow_start" ? <WorkflowStartCard key={index} action={block} />
                : block.type === "send_action" ? <WidgetSendActionCard key={index} platform={block.platform} initialPreview={block.preview || null} />
                  : block.type === "agent_action" ? <AgentActionCard key={index} run={block.run} />
                    : block.type === "open_page" ? <OpenPageCard key={index} to={block.to} label={block.label} why={block.why} onOpen={(to) => navigate(to)} />
                      : block.type === "fill_form" ? <FillFormNote key={index} block={block} />
                        : null,
      )}
    </div>
  );
}

function Dots() {
  return (
    <span className="inline-flex items-center gap-1 py-2" role="status" aria-label="উত্তর লেখা হচ্ছে">
      {[0, 150, 300].map((d) => <span key={d} className="h-2 w-2 animate-bounce rounded-full bg-[#98A2B3]" style={{ animationDelay: `${d}ms` }} />)}
    </span>
  );
}

function IconBtn({ icon, label, onClick, active = false, className = "" }) {
  return (
    <button type="button" onClick={onClick} aria-label={label} title={label}
      className={`flex h-9 w-9 items-center justify-center rounded-lg transition-colors hover:bg-[#F2F4F7] ${active ? "text-[#2554C7]" : "text-[#667085]"} ${FOCUS} ${className}`}>
      <i className={`ti ${icon} text-[18px]`} aria-hidden="true" />
    </button>
  );
}

/** An icon-only tool in the message box; its name + what it does show above it on hover / keyboard focus. */
function ToolIcon({ icon, label, tip, onClick, pressed, disabled = false }) {
  // the tip is drawn on top of everything (portal, fixed place): inside the composer it was cut off / hidden
  // (user, 19 Dec 2026: "mouse hover thik moto dekha jacha na"); a clear grey hover on the button too
  const ref = useRef(null);
  const [at, setAt] = useState(null);
  const show = () => {
    const r = ref.current?.getBoundingClientRect();
    if (!r) return;
    const width = Math.min(224, window.innerWidth - 16);
    const left = Math.min(Math.max(8, r.left + r.width / 2 - width / 2), window.innerWidth - width - 8);
    setAt({ left, width, bottom: window.innerHeight - r.top + 8, arrow: r.left + r.width / 2 - left });
  };
  const hide = () => setAt(null);
  return (
    <span className="relative flex-shrink-0" onMouseEnter={show} onMouseLeave={hide} onFocus={show} onBlur={hide}>
      <button ref={ref} type="button" onClick={(e) => { hide(); onClick?.(e); }} disabled={disabled} aria-label={label} aria-pressed={pressed}
        className={`flex h-10 w-10 items-center justify-center rounded-xl transition-colors disabled:opacity-40 ${FOCUS} ${
          pressed ? "bg-[#EEF4FF] text-[#2554C7] hover:bg-[#D1E0FF]" : "text-[#475467] hover:bg-[#E4E7EC] hover:text-[#101828]"}`}>
        <i className={`ti ${icon} text-lg`} aria-hidden="true" />
      </button>
      {at && createPortal(
        <span role="tooltip" style={{ left: at.left, bottom: at.bottom, width: at.width }}
          className="pointer-events-none fixed z-[400] rounded-lg bg-[#101828] px-3 py-2 text-left text-[12px] leading-5 text-white shadow-lg">
          <span className="block font-semibold">{label}</span>
          {tip && <span className="block text-white/80">{tip}</span>}
          <span className="absolute -bottom-1 h-2 w-2 rotate-45 bg-[#101828]" style={{ left: at.arrow - 4 }} aria-hidden="true" />
        </span>,
        document.body,
      )}
    </span>
  );
}

/** A small pop-up list anchored under / above a button (mode, model, chat menu). */
function Menu({ open, onClose, children, className = "" }) {
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const close = (e) => { if (ref.current && !ref.current.contains(e.target)) onClose(); };
    const esc = (e) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div ref={ref} role="menu" className={`absolute z-40 min-w-[14rem] rounded-xl border border-[#E4E7EC] bg-white p-1.5 shadow-xl ${className}`}>
      {children}
    </div>
  );
}

function MenuItem({ icon, label, sub, checked, danger, onClick }) {
  return (
    <button type="button" role="menuitem" onClick={onClick}
      className={`flex w-full items-start gap-3 rounded-lg px-3 py-2.5 text-left text-sm hover:bg-[#F2F4F7] ${danger ? "text-[#D92D20]" : "text-[#101828]"} ${FOCUS}`}>
      {icon && <i className={`ti ${icon} mt-0.5 text-[17px]`} aria-hidden="true" />}
      <span className="min-w-0 flex-1">
        <span className="block font-medium">{label}</span>
        {sub && <span className="block text-xs text-[#667085]">{sub}</span>}
      </span>
      {checked && <i className="ti ti-check mt-0.5 text-[#2554C7]" aria-hidden="true" />}
    </button>
  );
}

// the chat open in this tab survives a reload (bug 20 Dec 2026: "chat running time e page reload dile auto new chat
// chole asa"): sessionStorage = this tab only; a new tab / "নতুন চ্যাট" still starts fresh
const OPEN_KEY = (variant) => `qf_ai_open_chat_${variant}`;
function readOpen(variant) {
  try { return JSON.parse(sessionStorage.getItem(OPEN_KEY(variant)) || "null"); } catch { return null; }
}
function writeOpen(variant, value) {
  try {
    if (value) sessionStorage.setItem(OPEN_KEY(variant), JSON.stringify(value));
    else sessionStorage.removeItem(OPEN_KEY(variant));
  } catch { /* storage blocked */ }
}

export default function AiChatPage({ currentUser, initialMode = "assistant", variant = "page", expanded = false,
  initialQuestion = "", onQuestionTaken, resume = null, onResumeTaken }) {
  const panel = variant === "panel"; // the AI side panel (components/AiSidePanel.jsx): knows the page beside it
  const navigate = useNavigate();
  const location = useLocation();
  const { can } = usePermissions(currentUser);
  const modes = useMemo(() => [
    "assistant",
    ...(can("knowledge.edit") ? ["trainer"] : []),
    ...(can("social.view") ? ["guest"] : []),
    "incognito",
  ], [can]);
  const keptRef = useRef(undefined);
  if (keptRef.current === undefined) keptRef.current = location.state?.messages ? null : readOpen(variant); // read before any effect writes
  const [mode, setModeState] = useState(() => {
    const kept = keptRef.current?.mode;
    if (!location.state?.messages && modes.includes(kept)) return kept;
    return modes.includes(initialMode) ? initialMode : "assistant";
  });
  const [chatId, setChatId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [busy, setBusy] = useState(false);
  const [input, setInput] = useState("");
  // files from this computer — each mode its own way: সহকারী and AI শেখান read them to text first (/api/agent/attach,
  // /trainer/attach); অতিথি হয়ে টেস্ট sends the file itself, one at a time, read on the server as a guest's file
  const assistantFiles = useChatAttachments();
  const trainerFiles = useChatAttachments({ upload: attachTrainerFile });
  const guestFiles = useChatAttachments({ local: true, max: 1 });
  const files = mode === "trainer" ? trainerFiles : mode === "guest" ? guestFiles : assistantFiles;
  const filesMax = mode === "guest" ? 1 : 5;
  const filesRef = useRef(null); // {id, files, left}: the last files of this chat
  const [sideOpen, setSideOpen] = useState(false); // phone drawer
  const [collapsed, setCollapsed] = useState(panel); // desktop (the side panel starts with the chat list folded)
  const [withPage, setWithPage] = useState(true); // panel: send what the page shows with the question
  const [autoShot, setAutoShot] = useState(false); // panel: a picture of the page with every question
  const [shooting, setShooting] = useState(false);
  const [shotError, setShotError] = useState("");
  const [snip, setSnip] = useState(null); // the page picture while the person marks a part (SnipOverlay)
  const [teach, setTeach] = useState({}); // guest test: {[answer index]: {open, text, working, result, error}}
  const [compare, setCompare] = useState(null); // guest test: {question, before} — the answer before the last teaching
  const [chats, setChats] = useState([]);
  const [search, setSearch] = useState("");
  const [searching, setSearching] = useState(false);
  const [memoryOpen, setMemoryOpen] = useState(false);
  const [menu, setMenu] = useState(""); // "mode" | "model" | "chat:<id>"
  const [catalog, setCatalog] = useState(null); // সহকারী: provider → models this person may use
  const [chosen, setChosen] = useState(() => readModelPref(currentUser?.id)); // {key_id, model}
  const [trainerModels, setTrainerModels] = useState(null);
  const [trainerModel, setTrainerModel] = useState(null); // {key_id, model} of the trainer menu
  const [guestInfo, setGuestInfo] = useState(null); // last guest-test answer details
  const [guestProfile, setGuestProfile] = useState({});
  const abortRef = useRef(null);
  const stopRef = useRef(false);
  const bottomRef = useRef(null);
  const taRef = useAutoGrow(input, 240);
  const messagesRef = useRef(messages);
  messagesRef.current = messages;

  const loadChats = useCallback((q = "") => listAiChats(q).then(({ data }) => setChats(data)).catch(() => setChats([])), []);

  // first visit after the server started keeping history: bring the old browser-only chats along once
  useEffect(() => {
    (async () => {
      try {
        const old = JSON.parse(localStorage.getItem(OLD_LOCAL) || "[]");
        if (Array.isArray(old) && old.length) {
          for (const s of old.slice(0, 30)) {
            // eslint-disable-next-line no-await-in-loop
            await saveAiChat(newId(), { mode: "assistant", title: s.title, messages: s.messages || [] }).catch(() => {});
          }
          localStorage.removeItem(OLD_LOCAL);
        }
      } catch { /* storage blocked / bad data: nothing to bring */ }
      loadChats();
    })();
  }, [loadChats]);

  useEffect(() => {
    getModelCatalog().then(({ data }) => setCatalog(data)).catch(() => setCatalog({ groups: [], default: null, choosable: false }));
  }, []);
  useEffect(() => {
    if ((mode === "trainer" || (mode === "guest" && can("knowledge.edit"))) && !trainerModels) {
      getAiTrainerModels().then(({ data }) => {
        setTrainerModels(data);
        const groups = data.groups || [];
        const pref = readModelPref(currentUser?.id);
        const ok = pref && groups.some((g) => g.key_id === pref.key_id && g.models.some((m) => m.id === pref.model));
        setTrainerModel((m) => m || (ok ? pref : data.default) || null);
      }).catch(() => setTrainerModels({ configured: false, models: [], groups: [] }));
    }
    if (mode === "guest") {
      getAiTestChat().then(({ data }) => {
        setMessages(guestMessages(data.messages));
        setGuestProfile(data.profile || {});
      }).catch(() => setMessages([]));
    }
  }, [mode, trainerModels, currentUser?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  // the panel was opened with a question (an old "ask AI" button): it waits in the box
  useEffect(() => {
    if (initialQuestion) { setInput(initialQuestion); onQuestionTaken?.(); taRef.current?.focus(); }
  }, [initialQuestion]); // eslint-disable-line react-hooks/exhaustive-deps

  // the full-page chat was asked to fill a form: the page with the form opens and this panel, beside it, goes on with
  // the same chat and question (the full page has no form next to it)
  useEffect(() => {
    if (!resume) return;
    onResumeTaken?.();
    keptRef.current = null;
    setModeState(resume.incognito ? "incognito" : "assistant");
    setChatId(resume.chatId || null);
    setBusy(true);
    sendAssistant(resume.question, resume.messages, false, resume.files, resume.incognito, resume.chatId).finally(() => {
      setBusy(false);
      abortRef.current = null;
    });
  }, [resume]); // eslint-disable-line react-hooks/exhaustive-deps

  // remember the open chat (and mode) for a reload of this tab
  useEffect(() => {
    if (mode === "incognito" || keptRef.current?.id) return; // still bringing the kept chat back
    writeOpen(variant, mode === "guest" ? { mode } : chatId ? { mode, id: chatId } : { mode });
  }, [variant, mode, chatId]);

  // after a reload: the chat that was open comes back (the guest test reloads its own chat from the server)
  useEffect(() => {
    const kept = keptRef.current;
    if (!kept?.id || kept.mode === "guest") { keptRef.current = null; return; }
    getAiChat(kept.id).then(({ data }) => {
      keptRef.current = null;
      setChatId(kept.id);
      setMessages(withCut(data.messages || []));
    }).catch(() => { keptRef.current = null; writeOpen(variant, { mode: kept.mode }); });
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // the small widget's ⤢ button brings its conversation along
  useEffect(() => {
    const carried = location.state?.messages;
    if (Array.isArray(carried) && carried.length) {
      const id = location.state?.chatId || newId(); // the widget's own chat: the same history entry, no copy
      setModeState("assistant");
      setChatId(id);
      setMessages(carried);
      saveAiChat(id, { mode: "assistant", messages: carried }).then(() => loadChats()).catch(() => {});
      navigate(location.pathname + location.search, { replace: true, state: null });
    }
  }, [location.key]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { bottomRef.current?.scrollIntoView({ block: "end" }); }, [messages, busy]);
  const persist = useCallback((id, all, m) => {
    if (m === "guest" || m === "incognito" || !id) return;
    saveAiChat(id, { mode: m, messages: all }).then(() => loadChats(search)).catch(() => {});
  }, [loadChats, search]);

  function setMode(next) {
    setMenu("");
    if (next === mode) return;
    setModeState(next);
    setChatId(null);
    setMessages([]);
    setGuestInfo(null);
    setTeach({});
    setCompare(null);
    taRef.current?.focus();
  }

  function newChat() {
    if (mode === "guest") {
      resetAiTestChat().catch(() => {});
      setGuestInfo(null);
      setGuestProfile({});
      setTeach({});
      setCompare(null);
    }
    setChatId(null);
    setMessages([]);
    setSideOpen(false);
    setTimeout(() => taRef.current?.focus(), 0);
  }

  async function openChat(item) {
    setSideOpen(false);
    setMenu("");
    try {
      const { data } = await getAiChat(item.id);
      setModeState(modes.includes(data.mode) ? data.mode : "assistant");
      setChatId(item.id);
      setMessages(withCut(data.messages || []));
      setGuestInfo(null);
    } catch { /* gone meanwhile */ loadChats(search); }
  }

  async function renameChat(item) {
    setMenu("");
    const title = window.prompt("চ্যাটের নাম", item.title);
    if (!title || !title.trim()) return;
    await patchAiChat(item.id, { title: title.trim() }).catch(() => {});
    loadChats(search);
  }
  async function pinChat(item) {
    setMenu("");
    await patchAiChat(item.id, { pinned: !item.pinned }).catch(() => {});
    loadChats(search);
  }
  async function removeChat(item) {
    setMenu("");
    if (!window.confirm(`"${item.title}" মুছবেন? ফেরানো যাবে না।`)) return;
    await deleteAiChat(item.id).catch(() => {});
    if (item.id === chatId) newChat();
    loadChats(search);
  }

  // ── sending ──
  async function sendAssistant(text, base, useSearchFilter = false, attached = [], incognito = false, useId = "") {
    const history = chatHistory(base);
    const id = incognito ? "" : useId || chatId || newId();
    if (!chatId && !incognito) setChatId(id);
    const user = { role: "user", text: text || "সংযুক্ত ফাইল দেখো", ...(useSearchFilter ? { tool: "search_filter" } : {}),
      ...(attached.length ? { files: forMessage(attached) } : {}), createdAt: new Date().toISOString() };
    const pending = [...base, user];
    setMessages(pending);
    persist(id, pending, incognito ? "incognito" : "assistant"); // the question is kept even when the page is left before the answer
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    if (!useSearchFilter) {
      await runAssistantAgent(text, history, pending, id, ctrl, attached, incognito);
      return;
    }
    try {
      const { data } = await sendAiChat({ message: text, history, current_page: panel ? pagePath() : window.location.pathname,
        ...(useSearchFilter ? { tool: "search_filter" } : {}),
        // a remembered model that was switched off / taken away meanwhile is simply not sent (the default answers)
        ...(pickedModel ? { key_id: pickedModel.key_id, model: pickedModel.model } : {}) }, ctrl.signal);
      const answer = { role: "assistant", text: data.response || "কোনো উত্তর পাওয়া যায়নি।", blocks: data.blocks || [],
        actions: data.actions || [], model: data.model || "", createdAt: new Date().toISOString() };
      const all = [...pending, answer];
      setMessages(all);
      persist(id, all, "assistant");
      if (data.auto_navigate) navigate(data.auto_navigate);
    } catch (err) {
      const stopped = ctrl.signal.aborted;
      const all = [...pending, { role: "error", text: stopped ? "থামানো হয়েছে।" : errorText(err) }];
      setMessages(all);
      persist(id, all, "assistant");
    }
  }

  // The same tool-using agent as the widget (like Claude Code): one round per request, the steps shown while it works.
  // Pages come back as buttons here (surface "page"), so the chat is never left behind.
  async function runAssistantAgent(text, history, pending, id, ctrl, attached = [], incognito = false) {
    const kept = incognito ? "incognito" : "assistant";
    // the side panel: where the person is and what the page shows (user, 19 Dec 2026: "kon page e achi … jante parbe")
    // + the page's boxes and buttons (20 Dec 2026): the AI explains / fills them, never presses send / submit
    let showPage = withPage;
    const look = (note = "") => (panel ? { current_page: pagePath(),
      ...(showPage ? { page_context: pageContext(), page_controls: [note, pageControls()].filter(Boolean).join("\n") } : {}) }
      : { current_page: window.location.pathname });
    let where = look();
    let onForm = false; // a form was opened / filled in this turn: the page stays on it
    // a file given one or two questions ago is still there for "এখন ফর্মটা পূরণ করো" (this tab's memory only)
    if (attached.length) filesRef.current = { id, files: attached, left: 2 };
    else if (filesRef.current?.id === id && filesRef.current.left > 0) {
      filesRef.current.left -= 1;
      attached = filesRef.current.files; // eslint-disable-line no-param-reassign
    }
    const steps = [];
    const blocks = [];
    const actions = [];
    const says = [];
    const memos = [];
    let state = null;
    let last = null;
    let goTo = ""; // a page / search / filter / sort the agent opened: applied at once, after the answer is saved
    const working = { role: "assistant", text: "", steps: [], working: true, createdAt: new Date().toISOString() };
    setMessages([...pending, working]);
    try {
      for (let round = 0; round < 8; round += 1) {
        // streamed: the answer shows word by word while the model writes it (user's request 18 Dec 2026)
        const onSay = (live) => setMessages([...pending, { ...working, steps: [...steps], text: [...says, live].filter(Boolean).join("\n") }]);
        const { data } = await streamAiAgent({ message: text, history, ...where, surface: "page", ...(id ? { chat_id: id } : {}),
          ...(incognito ? { incognito: true } : {}),
          ...(pickedModel ? { key_id: pickedModel.key_id, model: pickedModel.model } : {}),
          ...(state ? { state } : { attachments: forAgent(attached) }) }, { signal: ctrl.signal, onSay });
        last = data;
        steps.push(...(data.steps || []));
        // fill_form: typed into the page's boxes right away (only beside a page: the side panel); nothing is pressed
        const got = (data.blocks || []).map((b) => (b.type === "fill_form" && panel ? { ...b, result: fillPage(b.fields) } : b));
        blocks.push(...got.filter((b) => b.type !== "open_form"));
        const form = got.find((b) => b.type === "open_form");
        if (form && !panel) { // no form beside the full page: the side panel goes on, next to it
          window.dispatchEvent(new CustomEvent("qf:open-ai-widget", { detail: { resume: {
            question: text, messages: pending.slice(0, -1), files: attached, incognito, chatId: id } } }));
          navigate(form.to);
          return;
        }
        if (form) {
          onForm = true;
          showPage = true; // asked to fill it: the AI has to see its boxes
          where = look(await openForm(form, navigate));
        } else {
          const typed = got.filter((b) => b.type === "fill_form" && b.result).map((b) => b.result);
          if (typed.length) { onForm = true; where = look(await filledNote(typed)); }
        }
        actions.push(...(data.actions || []));
        if (data.auto_navigate) {
          goTo = data.auto_navigate;
          if (!blocks.some((b) => b.type === "open_page" && b.to === data.auto_navigate)) blocks.push({ type: "open_page", to: data.auto_navigate, label: "পেজটি খুলুন" });
        }
        if (data.memo) memos.push(data.memo);
        if (!data.done && data.say) says.push(data.say);
        setMessages([...pending, { ...working, steps: [...steps], text: says.join("\n") }]);
        if (data.done || !data.next || ctrl.signal.aborted) break;
        state = data.next;
      }
      const finalText = last?.done ? (last.say || last.response || "") : (says.join("\n") || "থামানো হয়েছে।");
      const answer = { role: "assistant", text: finalText || "কোনো উত্তর পাওয়া যায়নি।", blocks, actions, steps,
        memo: joinMemos(memos), model: last?.model || "", createdAt: new Date().toISOString() };
      const all = [...pending, answer];
      setMessages(all);
      persist(id, all, kept);
      // user, 20 Dec 2026: "search, pagination, page direction, filter, sort ... command dilai direct apply" — the
      // page opens right away (the chat is saved and comes back from the list / AI চ্যাট menu)
      if (goTo && !onForm && !ctrl.signal.aborted) navigate(goTo);
      // a panel over the whole screen (phone, ⤢) steps aside so the filled form is seen
      if (onForm && !ctrl.signal.aborted) window.dispatchEvent(new Event("qf:spot-shown"));
    } catch (err) {
      const stopped = ctrl.signal.aborted;
      const all = [...pending, { role: "error", text: stopped ? "থামানো হয়েছে।" : errorText(err) }];
      setMessages(all);
      persist(id, all, kept);
    }
  }

  // the panel's 📷: a picture of the page now, then snipping-tool style — the person marks the part they want (or the
  // whole page); only that goes with the files of this question (user, 19 Dec 2026)
  async function shootPage() {
    if (shooting || snip) return;
    setShooting(true);
    setShotError("");
    try { setSnip((await captureScreen()) || (await captureShot())); } catch { setShotError("পাতার ছবি নেওয়া গেল না — আবার চেষ্টা করুন।"); } finally { setShooting(false); }
  }
  function snipDone(file) {
    setSnip(null);
    if (file) files.add([file]);
  }
  // "প্রতিবার পাতার ছবি": taken and read right before the question goes
  async function autoPicture() {
    try {
      const file = await capturePage();
      const { data } = await (mode === "trainer" ? attachTrainerFile(file) : attachAiFile(file));
      return [{ name: file.name, kind: data.kind || "image", text: data.text || "", size: file.size }];
    } catch { return []; }
  }

  // guest test → "এভাবে নয়": the trainer turns the instruction into teaching (same topic = the old entry is UPDATED,
  // ai_learning.save_instruction) and then the same question can be asked again to see the new answer
  async function teachFromGuest(index, instruction) {
    const answer = messages[index];
    const q = [...messages.slice(0, index)].reverse().find((m) => m.role === "user");
    const clean = (instruction || "").trim();
    if (!answer || !clean) return;
    setTeach((all) => ({ ...all, [index]: { ...all[index], working: true, error: "", progress: null } }));
    const current = `অতিথি-টেস্ট চ্যাটে অতিথি লিখেছিলেন: "${q?.text || ""}"\nআমাদের AI উত্তর দিয়েছিল: "${answer.text || ""}"\n`
      + `আমার নির্দেশ — এভাবে নয়, এভাবে হওয়া উচিত: ${clean}\n`
      + "এটি স্থায়ীভাবে শেখাও। একই বিষয়ে আগের নির্দেশ / নিয়ম / উত্তর থাকলে সেটিই বদলাও (পাশে নতুন যোগ নয়), তারপর test_guest দিয়ে যাচাই করো।";
    try {
      const result = await runTrainerRounds({ model: trainerModel?.model || "", keyId: trainerModel?.key_id || "", turns: [], current,
        onRound: (progress) => setTeach((all) => ({ ...all, [index]: { ...all[index], progress } })) });
      setTeach((all) => ({ ...all, [index]: { ...all[index], working: false, result } }));
    } catch (err) {
      setTeach((all) => ({ ...all, [index]: { ...all[index], working: false, error: errorText(err, "শেখানো যায়নি — আবার চেষ্টা করুন।") } }));
    }
  }
  function askAgainAfterTeach(index) {
    const qIndex = messages.slice(0, index).map((m) => m.role).lastIndexOf("user");
    const q = messages[qIndex];
    if (!q) return;
    setCompare({ question: q.text, before: messages[index]?.text || "" });
    setTeach({});
    editQuestion(qIndex, q.text);
  }

  async function sendTrainer(rawText, base, attached = []) {
    const id = chatId || newId();
    if (!chatId) setChatId(id);
    const text = rawText || "সংযুক্ত ফাইলটি দেখো — এখান থেকে অতিথি-AI-কে কী শেখানো যায়?";
    // the trainer conversation with what each answer saved (chatHistory), not bare text (bug 18 Dec 2026)
    const history = chatHistory(base, 16);
    const started = Date.now();
    const answer = { role: "assistant", text: "", steps: [], saved: [], model: trainerModel?.model || "", working: true, round: 1, startedAt: started, changedAt: started };
    const asked = { role: "user", text, ...(attached.length ? { files: forMessage(attached) } : {}) };
    const pending = [...base, asked, answer];
    setMessages(pending);
    persist(id, [...base, asked], "trainer"); // the question is kept even when the page is reloaded before the answer
    const show = (patch) => setMessages((all) => all.map((m, i) => (i === all.length - 1 ? { ...m, ...patch } : m)));
    stopRef.current = false;
    try {
      const result = await runTrainerRounds({ model: trainerModel?.model || "", keyId: trainerModel?.key_id || "", chatId: id, turns: history, current: text,
        onRound: show, shouldStop: () => stopRef.current, attachments: forAgent(attached) });
      const done = { ...answer, ...result, working: false, finishedAt: Date.now() };
      const all = [...base, asked, done];
      setMessages(all);
      persist(id, all.map(({ working, startedAt, changedAt, finishedAt, round, ...m }) => m), "trainer"); // eslint-disable-line no-unused-vars
    } catch (err) {
      setMessages([...base, asked, { role: "error", text: errorText(err) }]);
    }
  }

  async function sendGuest(text, base, attached = []) {
    const asked = { role: "user", text, ...(attached.length ? { files: forMessage(attached) } : {}) };
    setMessages([...base, asked]);
    try {
      const { data } = attached.length ? await sendAiTestChatFile(attached[0].file, text, attached[0].thumb || "") : await sendAiTestChat(text);
      setMessages(guestMessages(data.messages));
      setGuestProfile(data.profile || {});
      setGuestInfo(data);
    } catch (err) {
      setMessages([...base, asked, { role: "error", text: errorText(err, "টেস্ট চ্যাটে পাঠানো যায়নি। আবার চেষ্টা করুন।") }]);
    }
  }

  async function send(preset, baseOverride, useSearchFilter = false) { // true only to re-ask an old "search_filter" question
    const text = (preset ?? input).trim();
    const attached = preset === undefined ? files.ready : [];
    if ((!text && !attached.length) || busy || files.reading || shooting) return;
    setInput("");
    if (attached.length) files.clear();
    setBusy(true);
    const base = baseOverride || messagesRef.current;
    try {
      const pictured = panel && autoShot && mode !== "guest" ? [...attached, ...(await autoPicture())] : attached;
      if (mode === "trainer") await sendTrainer(text, base, pictured);
      else if (mode === "guest") await sendGuest(text, base, attached);
      else await sendAssistant(text, base, useSearchFilter && !pictured.length, pictured, mode === "incognito");
    } finally {
      setBusy(false);
      abortRef.current = null;
    }
  }

  function stop() {
    stopRef.current = true;
    abortRef.current?.abort();
  }

  function retry(index) {
    // the question before this answer, asked again with the conversation up to it
    const q = [...messages.slice(0, index)].reverse().find((m) => m.role === "user");
    if (!q) return;
    const qIndex = messages.lastIndexOf(q, index);
    send(q.text, messages.slice(0, qIndex), q.tool === "search_filter");
  }
  const canTeach = mode === "guest" && can("knowledge.edit");

  // edit a question I sent (user's request 18 Dec 2026): the chat goes back to before it and the edited text is asked
  // again — the answers after it are replaced. Test chat: those messages are removed on the server first.
  async function editQuestion(index, text) {
    const q = messages[index];
    const clean = (text || "").trim();
    if (!q || q.role !== "user" || !clean || busy) return;
    if (mode === "guest") {
      if (!q.id) return;
      try {
        const { data } = await rewindAiTestChat(q.id);
        const left = guestMessages(data.messages);
        setMessages(left);
        await send(clean, left);
      } catch (err) {
        setMessages((all) => [...all, { role: "error", text: errorText(err, "প্রশ্নটি বদলানো যায়নি।") }]);
      }
      return;
    }
    send(clean, messages.slice(0, index), q.tool === "search_filter");
  }

  function feedback(index, value) {
    const all = messages.map((m, i) => (i === index ? { ...m, fb: m.fb === value ? "" : value } : m));
    setMessages(all);
    persist(chatId, all, mode);
  }

  async function undoSaved(index, item) {
    if (!window.confirm("এটি মুছে ফেলবেন?")) return;
    try {
      await deleteAiLesson(item.id);
      const all = messages.map((m, i) => (i === index ? { ...m, saved: m.saved.map((s) => (s === item ? { ...s, undone: true } : s)) } : m));
      setMessages(all);
      persist(chatId, all, mode);
    } catch { /* already gone */ }
  }

  // ── model menu (ModelPicker: provider → models, or search) ──
  const pickedModel = (() => {
    if (!catalog?.choosable) return null;
    const ok = (v) => v && catalog.groups.some((g) => g.key_id === v.key_id && g.models.some((m) => m.id === v.model));
    return ok(chosen) ? chosen : catalog.default;
  })();
  const modelMenu = (() => {
    if (mode === "guest") return null;
    if (mode === "trainer") {
      const groups = trainerModels?.groups || [];
      return { groups, value: trainerModel,
        onChange: (v) => { const next = { key_id: v.key_id, model: v.model }; setTrainerModel(next); if (v.key_id) writeModelPref(currentUser?.id, next); },
        placeholder: trainerModels?.configured === false ? "মডেল নেই" : "মডেল", disabled: !groups.length };
    }
    if (!catalog) return { groups: [], value: null, placeholder: "মডেল", disabled: true };
    return { groups: catalog.groups, value: pickedModel || catalog.default, disabled: !catalog.choosable,
      placeholder: catalog.groups.length ? "মডেল বাছুন" : "AI মডেল নেই",
      onChange: (v) => { const next = { key_id: v.key_id, model: v.model }; setChosen(next); writeModelPref(currentUser?.id, next); } };
  })();

  const name = (currentUser?.name || "").split(" ")[0] || "";
  const empty = messages.length === 0;
  const M = MODES[mode];

  const composer = (
    <div className="mx-auto w-full max-w-3xl">
      <form onSubmit={(e) => { e.preventDefault(); send(); }}
        onDrop={files.onDrop} onDragOver={files.onDragOver} onPaste={files.onPaste}>
        <AttachChips items={files.items} onRemove={files.remove} note={FILE_NOTE[mode]} max={filesMax} notice={files.notice} />
        {mode === "assistant" && <ComposerLinkPreviews text={input} />}
        {panel && shotError && <p role="alert" className="mb-1.5 px-1 text-[11px] text-[#B42318]">{shotError}</p>}
        {/* one rounded box: the text across the whole width (user, 19 Dec 2026: no empty space beside it); under it the
            tools, 📎 and send / stop on one row. The text grows with what is typed up to 240 px, then scrolls. */}
        <div className="flex flex-col rounded-2xl border border-[#D0D5DD] bg-white px-2 pb-2 pt-1 shadow-[0_1px_3px_rgba(16,24,40,0.06)] transition focus-within:border-[#84ADFF]">
          <textarea ref={taRef} value={input} onChange={(e) => setInput(e.target.value)} rows={empty ? 2 : 1} maxLength={mode === "assistant" ? MESSAGE_CHARS : 4000}
            placeholder={M.placeholder} aria-label="মেসেজ"
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && window.innerWidth >= 768) { e.preventDefault(); send(); } }}
            className="block max-h-[240px] min-h-[2.5rem] w-full resize-none bg-transparent px-2 py-2 text-[16px] leading-6 text-[#101828] outline-none [scrollbar-color:#D0D5DD_transparent] [scrollbar-width:thin] placeholder:text-[#98A2B3] md:text-[15px]" />
          <div className="flex items-center justify-end gap-1">
          {panel && mode !== "guest" && (
            <>
              <ToolIcon icon={withPage ? "ti-file-description" : "ti-file-off"} pressed={withPage} onClick={() => setWithPage((v) => !v)}
                label={withPage ? `এই পাতার তথ্য যাচ্ছে: ${document.title || window.location.pathname}` : "পাতার তথ্য যাচ্ছে না"}
                tip={withPage ? "এই পাতায় যা দেখা যাচ্ছে তা প্রশ্নের সঙ্গে AI পাবে। বন্ধ করতে চাপুন।" : "পাতার তথ্য AI পাবে না। চালু করতে চাপুন।"} />
              <ToolIcon icon={shooting ? "ti-loader-2 animate-spin" : "ti-crop"} onClick={shootPage} disabled={shooting || busy || Boolean(snip)}
                label="পাতার ছবি নিন (যতটুকু চান)" tip="পাতার ছবি তুলে দেখায় — যতটুকু চান টেনে বেছে নিন (বা পুরো পাতা), সেটুকুই প্রশ্নের সঙ্গে যায়।" />
              {snip && <SnipOverlay shot={snip} onDone={snipDone} />}
              <ToolIcon icon="ti-camera-bolt" pressed={autoShot} onClick={() => setAutoShot((v) => !v)}
                label="প্রতি প্রশ্নে ছবি" tip={autoShot ? "চালু: প্রতিটি প্রশ্ন পাঠানোর আগে পাতার ছবি নিজে থেকে যাবে। বন্ধ করতে চাপুন।" : "বন্ধ: চালু করলে প্রতিটি প্রশ্নের সঙ্গে পাতার ছবি নিজে থেকে যাবে।"} />
            </>
          )}
          <AttachButton onFiles={files.add} disabled={busy} max={filesMax} />
          {busy ? (
            <button type="button" onClick={stop} aria-label="থামান" title="থামান"
              className={`flex h-10 w-10 flex-shrink-0 items-center justify-center rounded-xl bg-[#101828] text-white ${FOCUS}`}>
              <i className="ti ti-player-stop-filled text-[16px]" aria-hidden="true" />
            </button>
          ) : (
            <button type="submit" disabled={(!input.trim() && !files.ready.length) || files.reading} aria-label="পাঠান" title="পাঠান (Enter)"
              className={`flex h-10 w-10 flex-shrink-0 items-center justify-center rounded-xl text-[#98A2B3] transition enabled:bg-[#2554C7] enabled:text-white enabled:hover:bg-[#1D45A6] ${FOCUS}`}>
              <i className={`ti ${input.trim() ? "ti-arrow-up" : "ti-corner-down-left"} text-[18px]`} aria-hidden="true" />
            </button>
          )}
          </div>
        </div>
        {/* below the box: mode (left) · the "AI can be wrong" line (centre) · model (right) */}
        <div className="mt-1.5 flex items-center gap-1 px-1">
          <div className="relative">
            <button type="button" onClick={() => setMenu(menu === "mode" ? "" : "mode")} aria-haspopup="menu" aria-expanded={menu === "mode"} aria-label={`মোড: ${M.label}`}
              className={`inline-flex h-11 items-center gap-1.5 rounded-lg px-2.5 text-sm text-[#344054] hover:bg-[#F2F4F7] sm:h-9 ${FOCUS}`}>
              <i className={`ti ${M.icon} text-[16px]`} aria-hidden="true" /><span className="hidden sm:inline">{M.label}</span>
              <i className="ti ti-chevron-down text-[13px] text-[#98A2B3]" aria-hidden="true" />
            </button>
            <Menu open={menu === "mode"} onClose={() => setMenu("")} className="bottom-full left-0 mb-2 w-72">
              {modes.map((k) => <MenuItem key={k} icon={MODES[k].icon} label={MODES[k].label} sub={MODES[k].hint} checked={mode === k} onClick={() => setMode(k)} />)}
            </Menu>
          </div>
          <p className="min-w-0 flex-1 truncate text-center text-[11px] text-[#98A2B3]" title="AI ভুল করতে পারে — গুরুত্বপূর্ণ তথ্য যাচাই করুন।">
            AI ভুল করতে পারে — গুরুত্বপূর্ণ তথ্য যাচাই করুন।
          </p>
          {modelMenu ? (
            <ModelPicker groups={modelMenu.groups} value={modelMenu.value} onChange={modelMenu.onChange}
              disabled={modelMenu.disabled} placeholder={modelMenu.placeholder} />
          ) : <span className="w-9" />}
        </div>
      </form>
    </div>
  );

  const sidebar = (
    <div className="flex h-full w-72 flex-col bg-[#F9FAFB]">
      <div className="flex items-center gap-2 px-3 pb-2 pt-3">
        <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#EEF4FF] text-[#2554C7]"><i className="ti ti-quantum-ai" aria-hidden="true" /></span>
        <span className="flex-1 text-[15px] font-bold text-[#101828]">Quantum AI</span>
        <IconBtn icon="ti-layout-sidebar-left-collapse" label="সাইডবার লুকান" onClick={() => (sideOpen ? setSideOpen(false) : setCollapsed(true))} />
      </div>
      <div className="space-y-0.5 px-2">
        <button type="button" onClick={newChat} className={`flex h-11 w-full items-center gap-3 rounded-lg px-3 text-sm font-medium text-[#101828] hover:bg-[#EAECF0] md:h-10 ${FOCUS}`}>
          <i className="ti ti-plus text-[18px]" aria-hidden="true" />নতুন চ্যাট
        </button>
        <button type="button" onClick={() => setSearching((v) => !v)} aria-expanded={searching}
          className={`flex h-11 w-full items-center gap-3 rounded-lg px-3 text-sm font-medium text-[#101828] hover:bg-[#EAECF0] md:h-10 ${FOCUS}`}>
          <i className="ti ti-search text-[18px]" aria-hidden="true" />চ্যাট খুঁজুন
        </button>
        {searching && (
          <input autoFocus value={search} onChange={(e) => { setSearch(e.target.value); loadChats(e.target.value); }} placeholder="যা জিজ্ঞেস করেছিলেন…"
            aria-label="চ্যাট খুঁজুন" className="mx-1 mb-1 h-10 w-[calc(100%-0.5rem)] rounded-lg border border-[#D0D5DD] bg-white px-3 text-[16px] outline-none focus:border-[#84ADFF] md:text-sm" />
        )}
        <button type="button" onClick={() => { setMemoryOpen(true); setSideOpen(false); }}
          className={`flex h-11 w-full items-center gap-3 rounded-lg px-3 text-sm font-medium text-[#101828] hover:bg-[#EAECF0] md:h-10 ${FOCUS}`}>
          <i className="ti ti-brain text-[18px]" aria-hidden="true" />মেমরি
        </button>
      </div>
      <p className="px-5 pb-1 pt-4 text-xs font-semibold text-[#667085]">সাম্প্রতিক</p>
      <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-3">
        {chats.length === 0 && <p className="px-3 py-2 text-xs text-[#98A2B3]">{search ? "কিছু পাওয়া যায়নি" : "এখনো কোনো চ্যাট নেই"}</p>}
        {chats.map((c) => (
          <div key={c.id} className={`group relative flex items-center rounded-lg ${c.id === chatId ? "bg-[#EAECF0]" : "hover:bg-[#F2F4F7]"}`}>
            <button type="button" onClick={() => openChat(c)} className={`flex h-10 min-w-0 flex-1 items-center gap-2 px-3 text-left text-sm text-[#344054] ${FOCUS}`}>
              {c.pinned && <i className="ti ti-pin text-[14px] text-[#98A2B3]" aria-label="পিন করা" />}
              {c.mode === "trainer" && <i className="ti ti-school text-[14px] text-[#98A2B3]" aria-label="AI শেখান" />}
              <span className="truncate">{c.title}</span>
            </button>
            <button type="button" onClick={() => setMenu(menu === `chat:${c.id}` ? "" : `chat:${c.id}`)} aria-label={`${c.title} — আরও`}
              className={`mr-1 flex h-8 w-8 items-center justify-center rounded-md text-[#667085] hover:bg-[#EAECF0] md:opacity-0 md:group-hover:opacity-100 md:focus:opacity-100 ${menu === `chat:${c.id}` ? "md:opacity-100" : ""} ${FOCUS}`}>
              <i className="ti ti-dots" aria-hidden="true" />
            </button>
            <Menu open={menu === `chat:${c.id}`} onClose={() => setMenu("")} className="right-1 top-9 w-48">
              <MenuItem icon="ti-pin" label={c.pinned ? "পিন সরান" : "পিন করুন"} onClick={() => pinChat(c)} />
              <MenuItem icon="ti-pencil" label="নাম বদলান" onClick={() => renameChat(c)} />
              <MenuItem icon="ti-trash" label="মুছুন" danger onClick={() => removeChat(c)} />
            </Menu>
          </div>
        ))}
      </div>
      {can("ai.setup") && (
        <div className="border-t border-[#EAECF0] px-2 py-2">
          <Link to="/admin/settings?open=ai-model#chat-access" className={`flex h-10 items-center gap-3 rounded-lg px-3 text-sm text-[#475467] hover:bg-[#EAECF0] ${FOCUS}`}>
            <i className="ti ti-settings text-[18px]" aria-hidden="true" />AI মডেল ও অনুমতি
          </Link>
        </div>
      )}
    </div>
  );

  return (
    <div data-surface="page" className="relative flex h-full min-h-0 w-full overflow-hidden bg-white">
      {/* desktop sidebar */}
      {!collapsed && (!panel || expanded) && <aside className="hidden border-r border-[#EAECF0] md:flex">{sidebar}</aside>}
      {/* phone drawer */}
      {sideOpen && (
        <div className={panel && !expanded ? "absolute inset-0 z-50" : "fixed inset-0 z-50 md:hidden"}>
          <button type="button" aria-label="চ্যাটের তালিকা বন্ধ করুন" className="absolute inset-0 bg-black/40" onClick={() => setSideOpen(false)} />
          <aside className="absolute inset-y-0 left-0 max-w-[85%] shadow-2xl">{sidebar}</aside>
        </div>
      )}

      <main className="flex min-w-0 flex-1 flex-col">
        {mode === "incognito" && (
          <p className="flex flex-shrink-0 items-center gap-1.5 bg-[#101828] px-3 py-1.5 text-[11px] text-white" role="note">
            <i className="ti ti-spy" aria-hidden="true" />ইনকগনিটো: এই চ্যাট সেভ হয় না, AI-এর মেমরিতে কিছু থাকে না, আগের মেমরিও এখানে ব্যবহার হয় না।
          </p>
        )}
        <div className={`flex ${panel ? "h-10" : "h-12"} flex-shrink-0 items-center gap-1 px-2`}>
          <IconBtn icon="ti-menu-2" label="চ্যাটের তালিকা" onClick={() => setSideOpen(true)} className={panel && !expanded ? "" : "md:hidden"} />
          {collapsed && (!panel || expanded) && <IconBtn icon="ti-layout-sidebar-left-expand" label="সাইডবার দেখান" onClick={() => setCollapsed(false)} className="hidden md:flex" />}
          <p className="min-w-0 flex-1 truncate px-1 text-sm font-semibold text-[#344054]">
            {empty ? "" : (chats.find((c) => c.id === chatId)?.title || (mode === "guest" ? "অতিথি হয়ে টেস্ট" : ""))}
          </p>
          {mode === "guest" && !empty && <IconBtn icon="ti-refresh" label="টেস্ট নতুন করে" onClick={newChat} />}
          <IconBtn icon="ti-edit" label="নতুন চ্যাট" onClick={newChat} />
        </div>

        {empty ? (
          <div className="flex min-h-0 flex-1 flex-col items-center justify-center gap-6 overflow-y-auto px-4 pb-8">
            <h1 className={`flex items-center gap-3 text-center font-semibold text-[#101828] ${panel ? "text-xl" : "text-2xl sm:text-3xl"}`}>
              <i className={`ti ${M.icon} text-[#2554C7]`} aria-hidden="true" />
              {mode === "assistant" ? (name ? `কী করতে পারি, ${name}?` : "কী করতে পারি?") : M.label}
            </h1>
            {mode !== "assistant" && <p className="-mt-3 max-w-md text-center text-sm text-[#667085]">{M.hint}</p>}
            {composer}
            <div className="flex max-w-3xl flex-wrap justify-center gap-2">
              {(panel && mode === "assistant" ? PANEL_SUGGESTIONS : SUGGESTIONS[mode]).map((s) => (
                <button key={s} type="button" disabled={busy}
                  onClick={() => { if (s.includes("…")) { setInput(s); taRef.current?.focus(); } else send(s); }}
                  className={`rounded-full border border-[#E4E7EC] bg-white px-3.5 py-2 text-sm text-[#344054] hover:border-[#B2CCFF] hover:bg-[#F5F8FF] ${FOCUS}`}>{s}</button>
              ))}
            </div>
          </div>
        ) : (
          <>
            <div className="min-h-0 flex-1 overflow-y-auto px-4" role="log" aria-live="polite">
              <div className="mx-auto w-full max-w-3xl py-4">
                {messages.map((m, index) => (
                  m.role === "user" ? (
                    <UserMessage key={index} m={m} canEdit={!busy && (mode !== "guest" || Boolean(m.id))}
                      onEdit={(text) => editQuestion(index, text)} />
                  ) : m.role === "error" ? (
                    <div key={index} className="my-4 rounded-xl border border-[#FECDCA] bg-[#FEF3F2] px-4 py-2.5 text-sm text-[#B42318]">
                      {m.text}
                      {mode !== "guest" && index === messages.length - 1 && (
                        <button type="button" onClick={() => retry(index)} disabled={busy}
                          className={`ml-2 inline-flex min-h-8 items-center gap-1 rounded-lg border border-[#FECDCA] bg-white px-3 font-semibold hover:bg-[#FEE4E2] ${FOCUS}`}>
                          <i className="ti ti-refresh" aria-hidden="true" />আবার চেষ্টা করুন
                        </button>
                      )}
                    </div>
                  ) : (
                    <AssistantMessage key={index} m={m} mode={mode} last={index === messages.length - 1}
                      teach={canTeach && !m.working ? (teach[index] || {}) : null}
                      onTeachOpen={(open) => setTeach((all) => ({ ...all, [index]: { ...all[index], open } }))}
                      onTeach={(text) => teachFromGuest(index, text)} onAskAgain={() => askAgainAfterTeach(index)}
                      busy={busy}
                      onRetry={() => retry(index)} onFeedback={(v) => feedback(index, v)} onUndo={(item) => undoSaved(index, item)}
                      onEdit={(text) => { const all = messages.map((x, i) => (i === index ? { ...x, text } : x)); setMessages(all); persist(chatId, all, mode); }} />
                  )
                ))}
                {busy && mode !== "trainer" && <Dots />}
                {mode === "guest" && compare && !busy && (
                  <div className="my-3 rounded-xl border border-[#D1E0FF] bg-[#F5F8FF] px-4 py-3 text-xs text-[#344054]" data-guest-compare="">
                    <p className="font-semibold text-[#1D3FA8]">শেখানোর আগে একই প্রশ্নের উত্তর ছিল:</p>
                    <p className="mt-1 whitespace-pre-wrap text-[#667085] line-through decoration-[#98A2B3]">{compare.before}</p>
                    <p className="mt-1.5">নতুন উত্তর উপরে — ঠিক না হলে আবার "এভাবে নয়" চাপুন।</p>
                  </div>
                )}
                {mode === "guest" && guestInfo && <GuestDetails info={guestInfo} profile={guestProfile} />}
                <div ref={bottomRef} />
              </div>
            </div>
            <div className="flex-shrink-0 px-3 pb-3 pt-1 sm:px-4">{composer}</div>
          </>
        )}
      </main>

      {memoryOpen && <MemoryPanel onClose={() => setMemoryOpen(false)} />}
    </div>
  );
}

/** My question, with ✎: edit it and ask again (the answers after it are replaced). */
function UserMessage({ m, canEdit, onEdit }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(m.text || "");
  const draftRef = useAutoGrow(draft, 200);
  if (editing) {
    return (
      <div className="my-4 flex justify-end" data-testid="question-edit">
        <div className="w-full max-w-[85%] space-y-2 rounded-2xl border border-[#84ADFF] bg-white p-2">
          <textarea ref={draftRef} autoFocus value={draft} onChange={(e) => setDraft(e.target.value)} rows={1} aria-label="প্রশ্ন সম্পাদনা"
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && draft.trim()) { e.preventDefault(); setEditing(false); onEdit(draft); } if (e.key === "Escape") setEditing(false); }}
            className="max-h-52 min-h-10 w-full resize-none rounded-xl px-2 py-1.5 text-[15px] outline-none" />
          {m.files?.length > 0 && <p className="px-2 text-[11px] text-[#667085]">ফাইল আবার যাবে না — দরকার হলে নতুন করে দিন।</p>}
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => { setDraft(m.text || ""); setEditing(false); }} className="h-9 rounded-lg border border-[#D0D5DD] px-3 text-sm font-semibold text-[#344054]">বাতিল</button>
            <button type="button" disabled={!draft.trim()} onClick={() => { setEditing(false); onEdit(draft); }}
              className="h-9 rounded-lg bg-[#2554C7] px-3 text-sm font-semibold text-white disabled:opacity-50">পাঠান</button>
          </div>
        </div>
      </div>
    );
  }
  return (
    <div className="group my-4 flex items-start justify-end gap-1">
      {canEdit && (
        <IconBtn icon="ti-pencil" label="প্রশ্ন সম্পাদনা করে আবার পাঠান" onClick={() => { setDraft(m.text || ""); setEditing(true); }}
          className="mt-1 md:opacity-0 md:group-hover:opacity-100 md:focus-visible:opacity-100" />
      )}
      <div className="max-w-[85%] whitespace-pre-wrap break-words rounded-2xl bg-[#F2F4F7] px-4 py-2.5 text-[15px] leading-6 text-[#101828]">{m.text}<SentFiles files={m.files} /><LinkPreviews text={m.text} /></div>
    </div>
  );
}

function AssistantMessage({ m, mode, last, onRetry, onFeedback, onUndo, onEdit, teach = null, onTeachOpen, onTeach, onAskAgain, busy = false }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(m.text);
  const draftRef = useAutoGrow(draft, 200);
  const [copied, setCopied] = useState(false);
  async function copy() {
    try { await navigator.clipboard.writeText(m.text || ""); setCopied(true); setTimeout(() => setCopied(false), 1500); } catch { /* blocked */ }
  }
  return (
    <div className="group my-5">
      {mode === "trainer" && (m.working || m.startedAt) ? <TrainerProgress message={m} /> : m.steps?.length > 0 && (
        <ul className="mb-2 space-y-0.5 text-xs text-[#667085]">
          {m.steps.map((s, i) => (
            <li key={i} className="flex items-start gap-1.5">
              <i className={`ti ${s.ok ? "ti-check text-[#12B76A]" : "ti-alert-triangle text-[#F79009]"} mt-0.5`} aria-hidden="true" />
              <span>{s.label}{s.note && <span className="text-[#98A2B3]"> — {s.note}</span>}</span>
            </li>
          ))}
        </ul>
      )}
      {editing ? (
        <div className="space-y-2">
          <textarea ref={draftRef} autoFocus value={draft} onChange={(e) => setDraft(e.target.value)} rows={1}
            className="max-h-52 min-h-10 w-full resize-none rounded-xl border border-[#84ADFF] px-3 py-2 text-[15px] outline-none" />
          <div className="flex gap-2">
            <button type="button" onClick={() => { onEdit(draft); setEditing(false); }} className="h-9 rounded-lg bg-[#2554C7] px-3 text-sm font-semibold text-white">সেভ</button>
            <button type="button" onClick={() => { setDraft(m.text); setEditing(false); }} className="h-9 rounded-lg border border-[#D0D5DD] px-3 text-sm font-semibold text-[#344054]">বাতিল</button>
          </div>
        </div>
      ) : m.text ? (
        // Markdown (headings, **bold**, lists, tables) + lines wrapped mid-sentence joined (bug 19 Dec 2026: every line cut)
        <MarkdownView text={m.text} chat className="break-words text-[15px] leading-7 text-[#101828] [&_li]:text-[#101828] [&_p]:text-[#101828]" />
      ) : !m.working && <p className="text-sm text-[#98A2B3]">…</p>}
      <Blocks blocks={m.blocks} />
      <ChatActions actions={m.actions} />
      {m.saved?.length > 0 && (
        <ul className="mt-3 space-y-1.5">
          {m.saved.map((s, i) => {
            const [label, page] = SAVED_TYPE[s.type] || [s.type, "lessons"];
            return (
              <li key={i} className={`flex flex-wrap items-center gap-2 rounded-lg border border-[#EAECF0] bg-[#F9FAFB] px-3 py-2 text-sm ${s.undone ? "line-through opacity-60" : ""}`}>
                <span className="rounded-full bg-[#EEF4FF] px-2 py-0.5 text-xs font-semibold text-[#1D3FA8]">{label}</span>
                <span className="min-w-0 flex-1 truncate text-[#344054]">{s.title}</span>
                <a className="text-xs font-semibold text-[#2554C7] hover:underline" href={`/admin/agent-actions?tab=social&s=${page}`}>দেখুন</a>
                {["rule", "lesson", "skill", "memory"].includes(s.type) && !s.undone && (
                  <button type="button" className="text-xs font-semibold text-[#D92D20] hover:underline" onClick={() => onUndo(s)}>মুছুন</button>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {!m.working && (
        <div className={`mt-1.5 flex items-center gap-0.5 ${last ? "" : "md:opacity-0 md:group-hover:opacity-100 md:focus-within:opacity-100"}`}>
          <IconBtn icon={copied ? "ti-check" : "ti-copy"} label={copied ? "কপি হয়েছে" : "কপি"} onClick={copy} />
          {mode !== "guest" && <IconBtn icon="ti-thumb-up" label="ভালো উত্তর" active={m.fb === "up"} onClick={() => onFeedback("up")} />}
          {mode !== "guest" && <IconBtn icon="ti-thumb-down" label="ভালো না" active={m.fb === "down"} onClick={() => onFeedback("down")} />}
          {mode === "assistant" && <IconBtn icon="ti-pencil" label="উত্তর সম্পাদনা (শুধু এখানে)" onClick={() => { setDraft(m.text); setEditing(true); }} />}
          {mode !== "guest" && <IconBtn icon="ti-refresh" label="আবার উত্তর" onClick={onRetry} />}
          {m.model && <span className="ml-1 text-[11px] text-[#98A2B3]">{m.model}</span>}
          {teach && !teach.open && !teach.result && (
            <button type="button" onClick={() => onTeachOpen(true)} disabled={busy}
              className={`ml-1 inline-flex h-9 items-center gap-1 rounded-lg border border-[#FEC84B] bg-[#FFFAEB] px-2.5 text-xs font-semibold text-[#B54708] hover:bg-[#FEF0C7] disabled:opacity-50 ${FOCUS}`}>
              <i className="ti ti-school text-[15px]" aria-hidden="true" />এভাবে নয় — শেখান
            </button>
          )}
        </div>
      )}
      {teach && (teach.open || teach.result) && <GuestTeachBox teach={teach} onCancel={() => onTeachOpen(false)} onTeach={onTeach} onAskAgain={onAskAgain} />}
    </div>
  );
}

/** Under a guest-test answer: "এভাবে নয়, এভাবে দাও" → the trainer saves it (an old entry on the same topic is updated,
 *  never a second one next to it) → ask the same question again to see the new answer. */
function GuestTeachBox({ teach, onCancel, onTeach, onAskAgain }) {
  const [text, setText] = useState("");
  const ref = useAutoGrow(text, 160);
  const saved = teach.result?.saved || teach.progress?.saved || [];
  return (
    <div className="mt-2 rounded-xl border border-[#FEC84B] bg-[#FFFCF5] p-3" data-guest-teach="">
      {!teach.result && (
        <form onSubmit={(e) => { e.preventDefault(); if (text.trim() && !teach.working) onTeach(text); }}>
          <label htmlFor="guest-teach-text" className="text-xs font-semibold text-[#93370D]">এই উত্তর কীভাবে হওয়া উচিত? সাধারণ ভাষায় লিখুন</label>
          <textarea id="guest-teach-text" ref={ref} autoFocus rows={2} value={text} onChange={(e) => setText(e.target.value)} disabled={teach.working}
            placeholder="যেমন: ফি বলার সঙ্গে রেজিস্ট্রেশন লিংকও দেবে, আর উত্তর ৩ লাইনের বেশি নয়"
            className="mt-1 w-full resize-none rounded-lg border border-[#D0D5DD] bg-white px-3 py-2 text-[16px] outline-none focus:border-[#84ADFF] sm:text-sm" />
          <p className="mt-1 text-[11px] text-[#667085]">একই বিষয়ে আগের নির্দেশ থাকলে সেটিই বদলাবে — পাশে নতুন জমবে না। আগের লেখা ইতিহাসে থাকে।</p>
          <div className="mt-2 flex flex-wrap gap-2">
            <button type="submit" disabled={!text.trim() || teach.working}
              className={`inline-flex h-9 items-center gap-1.5 rounded-lg bg-[#2554C7] px-3 text-sm font-semibold text-white disabled:opacity-50 ${FOCUS}`}>
              {teach.working ? <><i className="ti ti-loader-2 animate-spin" aria-hidden="true" />শেখাচ্ছে…</> : "শেখান"}
            </button>
            {!teach.working && <button type="button" onClick={onCancel} className={`h-9 rounded-lg border border-[#D0D5DD] px-3 text-sm font-semibold text-[#344054] ${FOCUS}`}>বাতিল</button>}
          </div>
        </form>
      )}
      {teach.working && teach.progress?.text && <p className="mt-2 whitespace-pre-wrap text-xs text-[#475467]" role="status">{teach.progress.text}</p>}
      {teach.error && <p className="mt-2 rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs text-[#B42318]" role="alert">{teach.error}</p>}
      {teach.result && (
        <div role="status">
          <p className="text-sm font-semibold text-[#067647]"><i className="ti ti-circle-check mr-1" aria-hidden="true" />শেখানো হয়েছে</p>
          {teach.result.text && <p className="mt-1 whitespace-pre-wrap text-xs text-[#475467]">{teach.result.text}</p>}
        </div>
      )}
      {saved.length > 0 && (
        <ul className="mt-2 space-y-1">
          {saved.map((s, i) => {
            const [label] = SAVED_TYPE[s.type] || [s.type];
            return (
              <li key={i} className="rounded-lg border border-[#EAECF0] bg-white px-2.5 py-1.5 text-xs">
                <span className="mr-1.5 rounded-full bg-[#EEF4FF] px-2 py-0.5 font-semibold text-[#1D3FA8]">{label}</span>
                <span className="text-[#344054]">{s.title}</span>
                {s.replaced && <span className="mt-0.5 block text-[#98A2B3]">আগে ছিল: <span className="line-through">{s.replaced}</span></span>}
              </li>
            );
          })}
        </ul>
      )}
      {teach.result && (
        <button type="button" onClick={onAskAgain}
          className={`mt-2 inline-flex h-9 items-center gap-1.5 rounded-lg bg-[#2554C7] px-3 text-sm font-semibold text-white ${FOCUS}`}>
          <i className="ti ti-refresh" aria-hidden="true" />একই প্রশ্ন আবার জিজ্ঞেস করুন
        </button>
      )}
    </div>
  );
}

/** Guest test: how the last answer came about (knowledge hits, mode, hand-off) and what the AI learnt. */
function GuestDetails({ info, profile }) {
  const hits = info.hits || [];
  return (
    <div className="my-3 space-y-2 rounded-xl border border-[#EAECF0] bg-[#F9FAFB] px-4 py-3 text-xs text-[#475467]">
      <p className="flex flex-wrap items-center gap-2">
        <span className="font-semibold text-[#344054]">শেষ উত্তর:</span>
        <span className="rounded-full bg-[#EEF4FF] px-2 py-0.5 font-semibold text-[#1D3FA8]">{GUEST_MODE[info.mode] || info.mode}</span>
        {info.handoff && <span className="rounded-full bg-[#FEF3F2] px-2 py-0.5 font-semibold text-[#B42318]">স্টাফের জন্য চিহ্নিত</span>}
        {info.latency_ms > 0 && <span className="tabular-nums text-[#98A2B3]">{info.latency_ms}ms</span>}
      </p>
      {info.file && (
        <p data-guest-file="">
          <i className="ti ti-paperclip mr-1" aria-hidden="true" />
          <span className="font-semibold text-[#344054]">{info.file.kind_label} ({info.file.name}):</span>{" "}
          {info.file.understood ? <>AI যা বুঝল — {info.file.understood}</>
            : <span className="text-[#B54708]">পড়া / দেখা যায়নি{info.file.why ? ` — ${info.file.why}` : ""}; অতিথি হলে উপরের উত্তর পেতেন, স্টাফকে জানানো হতো।</span>}
        </p>
      )}
      {hits.length > 0 ? (
        <ul className="space-y-0.5">
          {hits.map((h) => <li key={h.id}><i className={`ti ${h.used ? "ti-check text-[#067647]" : "ti-point text-[#98A2B3]"} mr-1`} aria-hidden="true" />#{h.id} {h.question} <span className="text-[#98A2B3]">({h.score})</span></li>)}
        </ul>
      ) : info.mode !== "smalltalk" && !(info.file && !info.file.understood) && <p className="text-[#B54708]">নলেজে মিল পাওয়া যায়নি।</p>}
      {info.error && <p className="text-[#98A2B3]">কারণ: {info.error}</p>}
      {Object.keys(profile || {}).length > 0 && (
        <p className="flex flex-wrap gap-1.5">
          <span className="font-semibold text-[#344054]">AI যা জেনেছে:</span>
          {Object.entries(profile).map(([k, v]) => <span key={k} className="rounded-full bg-white px-2 py-0.5 ring-1 ring-[#EAECF0]"><b>{k}:</b> {String(v)}</span>)}
        </p>
      )}
    </div>
  );
}

/** What the assistant remembers about this person (server, per user): add / edit / delete / clear. */
function MemoryPanel({ onClose }) {
  const [notes, setNotes] = useState(null);
  const [text, setText] = useState("");
  const [err, setErr] = useState("");
  const [editing, setEditing] = useState(null);
  const load = () => listAiMemory().then(({ data }) => setNotes(data)).catch((e) => setErr(errorText(e)));
  useEffect(() => { load(); }, []);
  useEffect(() => {
    const esc = (e) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [onClose]);
  async function add(e) {
    e.preventDefault();
    if (!text.trim()) return;
    setErr("");
    try { await addAiMemory(text.trim()); setText(""); load(); } catch (ex) { setErr(errorText(ex)); }
  }
  async function save(n) {
    try { await updateAiMemory(n.id, editing.text); setEditing(null); load(); } catch (ex) { setErr(errorText(ex)); }
  }
  async function remove(n) {
    if (!window.confirm("এই মেমরি মুছবেন?")) return;
    await deleteAiMemory(n.id).catch(() => {});
    load();
  }
  async function clearAll() {
    if (!window.confirm("সব মেমরি মুছবেন? AI আপনার সম্পর্কে যা মনে রেখেছে সব ভুলে যাবে।")) return;
    await clearAiMemory().catch(() => {});
    load();
  }
  return (
    <div className="fixed inset-0 z-[70] flex items-end justify-center bg-black/40 sm:items-center sm:p-4" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div role="dialog" aria-modal="true" aria-label="মেমরি"
        className="flex max-h-[85vh] w-full max-w-lg flex-col rounded-t-2xl bg-white shadow-xl sm:rounded-2xl" style={{ paddingBottom: "env(safe-area-inset-bottom)" }}>
        <div className="flex items-center justify-between border-b border-[#EAECF0] px-5 py-3">
          <div>
            <h2 className="text-base font-bold text-[#101828]">মেমরি</h2>
            <p className="text-xs text-[#667085]">AI আপনার সম্পর্কে যা মনে রাখে — শুধু আপনার চ্যাটে কাজে লাগে</p>
          </div>
          <IconBtn icon="ti-x" label="বন্ধ" onClick={onClose} />
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-3">
          <form onSubmit={add} className="flex gap-2">
            <input value={text} onChange={(e) => setText(e.target.value)} maxLength={500} placeholder="যেমন: আমি ছোট উত্তর পছন্দ করি" aria-label="নতুন মেমরি"
              className="h-11 min-w-0 flex-1 rounded-lg border border-[#D0D5DD] px-3 text-[16px] outline-none focus:border-[#84ADFF] sm:h-10 sm:text-sm" />
            <button type="submit" disabled={!text.trim()} className="h-11 rounded-lg bg-[#2554C7] px-4 text-sm font-semibold text-white disabled:opacity-50 sm:h-10">যোগ করুন</button>
          </form>
          <p className="mt-1.5 text-[11px] text-[#98A2B3]">চ্যাটেও লেখা যায়: "মনে রাখো …"</p>
          {err && <p className="mt-2 rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs text-[#B42318]">{err}</p>}
          {notes === null ? <p className="py-6 text-center text-sm text-[#667085]">লোড হচ্ছে…</p> : notes.length === 0 ? (
            <p className="py-8 text-center text-sm text-[#667085]">এখনো কিছু মনে রাখা হয়নি।</p>
          ) : (
            <ul className="mt-3 divide-y divide-[#F2F4F7]">
              {notes.map((n) => (
                <li key={n.id} className="py-2.5">
                  {editing?.id === n.id ? (
                    <div className="space-y-2">
                      <textarea value={editing.text} onChange={(e) => setEditing({ ...editing, text: e.target.value })} maxLength={500} rows={3}
                        className="w-full rounded-lg border border-[#84ADFF] px-3 py-2 text-[16px] outline-none sm:text-sm" />
                      <div className="flex gap-2">
                        <button type="button" onClick={() => save(n)} className="h-9 rounded-lg bg-[#2554C7] px-3 text-sm font-semibold text-white">সেভ</button>
                        <button type="button" onClick={() => setEditing(null)} className="h-9 rounded-lg border border-[#D0D5DD] px-3 text-sm font-semibold text-[#344054]">বাতিল</button>
                      </div>
                    </div>
                  ) : (
                    <div className="flex items-start gap-2">
                      <p className="min-w-0 flex-1 whitespace-pre-wrap break-words text-sm text-[#101828]">{n.text}</p>
                      <IconBtn icon="ti-pencil" label="সম্পাদনা" onClick={() => setEditing({ id: n.id, text: n.text })} />
                      <IconBtn icon="ti-trash" label="মুছুন" onClick={() => remove(n)} />
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
        {notes?.length > 0 && (
          <div className="border-t border-[#EAECF0] px-5 py-3 text-right">
            <button type="button" onClick={clearAll} className="text-sm font-semibold text-[#D92D20] hover:underline">সব মেমরি মুছুন</button>
          </div>
        )}
      </div>
    </div>
  );
}
