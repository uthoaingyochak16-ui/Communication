import { Suspense, lazy, useCallback, useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import useIsMobile from "../hooks/useIsMobile.js";
import FloatingDock from "./FloatingDock.jsx";

// The AI side panel (user, 19 Dec 2026: "e image er moto ai chat widget … open, close … full expend … current kon page e
// achi … screen short … ekhan thakai sob kisu kora jabe ai train, test, question normal chat … incognito tab").
// Docked at the right edge like an editor's side panel: the page shrinks beside it (not covered). One click opens /
// closes it (or Alt+I), ⤢ fills the whole window, the left edge is dragged to resize (← → keys on it too). Inside is the
// same AI chat as the full page (AiChatPage variant "panel"): সহকারী, AI শেখান, অতিথি হয়ে টেস্ট, ইনকগনিটো — it knows the
// page you are on, and can send a picture of it. A phone: it opens over the whole screen.
const AiChatPage = lazy(() => import("../pages/admin/AiChatPage.jsx"));

const PREF = "qf_ai_panel";
const MIN_W = 340;
const MAX_W = 820;
const DEFAULT_W = 440;
function readPref() {
  try {
    const v = JSON.parse(localStorage.getItem(PREF) || "{}");
    return { open: Boolean(v.open), width: Math.min(MAX_W, Math.max(MIN_W, Number(v.width) || DEFAULT_W)) };
  } catch {
    return { open: false, width: DEFAULT_W };
  }
}

export default function AiSidePanel({ currentUser, canCall = false, canLead = false }) {
  const isMobile = useIsMobile();
  const location = useLocation();
  const navigate = useNavigate();
  const [{ open, width }, setPref] = useState(readPref);
  const [expanded, setExpanded] = useState(false);
  const [question, setQuestion] = useState("");
  const [resume, setResume] = useState(null); // the full-page chat handed its question over (fill a form)
  const [dragging, setDragging] = useState(false);
  const launcherRef = useRef(null);
  const panelRef = useRef(null);
  const onFullPage = location.pathname === "/admin/agent-actions" && new URLSearchParams(location.search).get("tab") === "chat";

  const save = useCallback((next) => {
    setPref((now) => {
      const merged = { ...now, ...next };
      try { localStorage.setItem(PREF, JSON.stringify(merged)); } catch { /* storage blocked: this page only */ }
      return merged;
    });
  }, []);
  const close = useCallback(() => {
    save({ open: false });
    setExpanded(false);
    setTimeout(() => launcherRef.current?.focus(), 0);
  }, [save]);

  // the old AI buttons ("qf:open-ai-widget", with an optional question) open the panel
  useEffect(() => {
    const show = (event) => {
      save({ open: true });
      if (event.detail?.resume) { setResume(event.detail.resume); return; }
      const q = event.detail?.question;
      if (typeof q === "string" && q.trim()) setQuestion(q.trim());
    };
    window.addEventListener("qf:open-ai-widget", show);
    return () => window.removeEventListener("qf:open-ai-widget", show);
  }, [save]);
  // the AI showed a spot on the page (SpotHighlighter): a panel covering the whole window steps aside so it is seen
  useEffect(() => {
    const step = () => {
      if (isMobile) close();
      else if (expanded) setExpanded(false);
    };
    window.addEventListener("qf:spot-shown", step);
    return () => window.removeEventListener("qf:spot-shown", step);
  }, [isMobile, expanded, close]);
  // Alt+I opens / closes; Esc leaves the full-window view
  useEffect(() => {
    const key = (e) => {
      if (e.altKey && !e.ctrlKey && !e.metaKey && (e.key === "i" || e.key === "I")) {
        e.preventDefault();
        if (open) close(); else save({ open: true });
      } else if (e.key === "Escape" && expanded) {
        setExpanded(false);
      }
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [open, expanded, close, save]);

  // resize by dragging the left edge
  const startDrag = (e) => {
    e.preventDefault();
    setDragging(true);
    const move = (ev) => save({ width: Math.min(MAX_W, Math.max(MIN_W, window.innerWidth - ev.clientX)) });
    const up = () => {
      setDragging(false);
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };
  const keyResize = (e) => {
    if (e.key === "ArrowLeft") { e.preventDefault(); save({ width: Math.min(MAX_W, width + 40) }); }
    if (e.key === "ArrowRight") { e.preventDefault(); save({ width: Math.max(MIN_W, width - 40) }); }
  };

  if (onFullPage) return null; // the full-page AI chat is already on the screen

  // a phone opens the panel from the bottom bar (MobileBottomNav: "AI"), so the dock is for PC only
  const dock = !isMobile && (
    <FloatingDock canCall={canCall} onOpenAi={open ? null : () => save({ open: true })}
      onNewLead={canLead ? () => navigate("/admin/tasks?newlead=1") : null} aiRef={launcherRef} inset={open ? width : 0} />
  );
  if (!open) return dock || null;

  const overlay = isMobile || expanded;
  return (
    <>
    {dock}
    <aside ref={panelRef} data-ai-panel="" aria-label="Quantum AI প্যানেল"
      style={overlay ? undefined : { width }}
      className={overlay
        ? "fixed inset-0 z-[65] flex flex-col bg-white"
        : "relative z-[30] hidden h-full flex-shrink-0 flex-col border-l border-[#E4E7EC] bg-white md:flex"}>
      {!overlay && (
        <div role="separator" aria-orientation="vertical" aria-label="প্যানেলের চওড়া বদলান (← →)" tabIndex={0}
          aria-valuenow={width} aria-valuemin={MIN_W} aria-valuemax={MAX_W}
          onPointerDown={startDrag} onKeyDown={keyResize}
          className={`absolute inset-y-0 -left-1 z-10 w-2 cursor-col-resize focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF] ${dragging ? "bg-[#84ADFF]/40" : "hover:bg-[#84ADFF]/30"}`} />
      )}
      <div className="flex h-11 flex-shrink-0 items-center gap-1 border-b border-[#EAECF0] px-2">
        <i className="ti ti-quantum-ai ml-1 text-[18px] text-[#2554C7]" aria-hidden="true" />
        <span className="min-w-0 flex-1 truncate text-sm font-bold text-[#101828]">Quantum AI</span>
        <PanelButton icon={expanded ? "ti-arrows-minimize" : "ti-arrows-maximize"} label={expanded ? "পাশে ফিরিয়ে নিন" : "পুরো স্ক্রিনে খুলুন"}
          onClick={() => setExpanded((v) => !v)} hideOnPhone />
        <PanelButton icon="ti-external-link" label="AI চ্যাটের পূর্ণ পাতায় যান"
          onClick={() => { close(); navigate("/admin/agent-actions?tab=chat"); }} />
        <PanelButton icon="ti-x" label="প্যানেল বন্ধ করুন (Alt+I)" onClick={close} />
      </div>
      <div className="min-h-0 flex-1">
        <Suspense fallback={<p className="p-4 text-sm text-[#667085]">লোড হচ্ছে…</p>}>
          <AiChatPage currentUser={currentUser} variant="panel" expanded={expanded} initialQuestion={question}
            onQuestionTaken={() => setQuestion("")} resume={resume} onResumeTaken={() => setResume(null)} />
        </Suspense>
      </div>
    </aside>
    </>
  );
}

function PanelButton({ icon, label, onClick, hideOnPhone = false }) {
  return (
    <button type="button" onClick={onClick} aria-label={label} title={label}
      className={`${hideOnPhone ? "hidden md:flex" : "flex"} h-9 w-9 items-center justify-center rounded-lg text-[#475467] hover:bg-[#F2F4F7] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF]`}>
      <i className={`ti ${icon} text-[18px]`} aria-hidden="true" />
    </button>
  );
}
