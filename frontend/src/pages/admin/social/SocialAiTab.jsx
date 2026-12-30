import { useCallback, useEffect, useMemo, useState } from "react";
import { Navigate, useSearchParams } from "react-router-dom";
import AiProgramsView from "./AiProgramsView.jsx";
import { LearnPage, Unanswered } from "./AiTrain.jsx";
import { CommentAiPage } from "./CommentAiPage.jsx";
import { useAutosave } from "../../../hooks/useAutosave.js";
import useUrlState from "../../../hooks/useUrlState.js";
import { isValidHelpline } from "../../../utils/contactValidation.js";
import { getAiConfig, saveAiConfig } from "../../../api/social.js";
import { AI_NAV, SOCIAL_ALIAS as ALIAS } from "../../../omni/nav.js";
import AiPageHeader from "../../../components/AiPageHeader.jsx";
import { Badge, ErrorLine, errorText } from "../ui.jsx";
import AiFiles from "./AiFiles.jsx";
import { AccessBoard, BuiltinData } from "./AiBrainPages.jsx";
import { TeachPage } from "./AiLearnPages.jsx";
import AiInboxLearn from "./AiInboxLearn.jsx";
import AiBuiltKnowledge from "./AiBuiltKnowledge.jsx";
import AiTopicDocs from "./AiTopicDocs.jsx";
import AiTrainingData from "./AiTrainingData.jsx";
import AiVideoLibrary from "./AiVideoLibrary.jsx";
import AiGeneralSettings from "./AiGeneralSettings.jsx";
import AiLogList from "./AiLogList.jsx";
import AiReview from "./AiReview.jsx";
import AiMessagesSettings from "./AiMessagesSettings.jsx";
import AiRestrictionsEditor from "./AiRestrictionsEditor.jsx";
import KnowledgeAudit from "../knowledge/KnowledgeAudit.jsx";
import KnowledgeDashboard from "../knowledge/KnowledgeDashboard.jsx";
import KnowledgeItems from "../knowledge/KnowledgeItems.jsx";
import KnowledgeSheets from "../knowledge/KnowledgeSheets.jsx";
import KnowledgeTest from "../knowledge/KnowledgeTest.jsx";
import KnowledgeVariables from "../knowledge/KnowledgeVariables.jsx";
import SocialAutomationTab from "./SocialAutomationTab.jsx";

// The Social Inbox's built-in auto-reply: its sections are items of the AI এজেন্ট menu (omni/nav.js), chosen by ?s=.
const KEYS = AI_NAV.flatMap((g) => g.items.filter((it) => it.social).map((it) => it.social));
// these sections edit the one AI config (autosaved here); the rest load their own data
const CONFIG_SECTIONS = ["general", "messages", "restrictions"];

export default function SocialAiTab({ can }) {
  const [rawParams] = useSearchParams();
  // the old "AI-কে নির্দেশ দিন" page is now the AI chat's "AI শেখান" mode
  const legacyTrainer = rawParams.get("s") === "trainer";
  const canManage = Boolean(can?.("social.manage"));
  const [rawSection] = useUrlState("s", "general", [...KEYS, ...Object.keys(ALIAS)]);
  const section = ALIAS[rawSection] || rawSection;
  const perms = {
    view: Boolean(can?.("knowledge.view")), edit: Boolean(can?.("knowledge.edit")),
    approve: Boolean(can?.("knowledge.approve")), admin: Boolean(can?.("knowledge.admin")),
  };
  const [cfg, setCfg] = useState(null);
  const [llm, setLlm] = useState(null);
  const [defaults, setDefaults] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    getAiConfig()
      .then((res) => {
        setCfg(res.data.config);
        setLlm(res.data.llm);
        setDefaults(res.data.defaults);
      })
      .catch((err) => setError(errorText(err)));
  }, []);

  const saveDraft = useCallback(async (current) => {
    setError("");
    try {
      await saveAiConfig(current);
      return current;
    } catch (err) {
      setError(errorText(err));
      throw err;
    }
  }, []);
  // Every change is saved automatically.
  const draft = useMemo(() => cfg, [cfg]);
  const { isSaving, isSaved } = useAutosave(
    draft, saveDraft, 900,
    // a wrongly typed contact number is not saved until it is fixed (the field shows why)
    Boolean(canManage && cfg && (!String(cfg.contact_phone || "").trim() || isValidHelpline(cfg.contact_phone))),
  );

  const patch = (key, value) => setCfg((current) => ({ ...current, [key]: value }));
  const disabled = !canManage;
  const needsCfg = CONFIG_SECTIONS.includes(section);

  if (legacyTrainer) return <Navigate to="/admin/agent-actions?tab=chat&mode=trainer" replace />;
  return (
    <div className="flex h-full min-h-0 flex-col gap-3">
      {/* page title; on the settings pages the switch's state and saving sit on its right */}
      <AiPageHeader className="mb-0" actions={(CONFIG_SECTIONS.includes(section) || section === "automation") && cfg ? (
        <>
          {needsCfg && canManage && (isSaving
            ? <span className="text-xs text-[#667085]">সংরক্ষণ হচ্ছে…</span>
            : isSaved && <span className="text-xs font-semibold text-[#0B6E63]">✓ সংরক্ষিত</span>)}
          {!canManage && needsCfg && <Badge tone="amber">শুধু দেখা যাবে</Badge>}
          <Badge tone={cfg.enabled ? "teal" : "gray"}>{cfg.enabled ? "AI এজেন্ট চালু" : "AI এজেন্ট বন্ধ"}</Badge>
        </>
      ) : null} />
      <ErrorLine>{error}</ErrorLine>

      <div className={`min-h-0 flex-1 overflow-y-auto ${section === "sheets" ? "pb-1" : "pb-4"}`}>
        {needsCfg && !cfg && !error && <div className="py-10 text-center text-sm text-[#667085]">লোড হচ্ছে…</div>}
        {cfg && section === "general" && <AiGeneralSettings cfg={cfg} patch={patch} llm={llm} defaults={defaults} disabled={disabled} />}
        {cfg && section === "messages" && <AiMessagesSettings cfg={cfg} patch={patch} defaults={defaults} disabled={disabled} />}
        {cfg && section === "restrictions" && <AiRestrictionsEditor cfg={cfg} patch={patch} defaults={defaults} disabled={disabled} />}
        {section === "automation" && <SocialAutomationTab canManage={canManage} embedded />}
        {section === "files" && <AiFiles canManage={canManage} />}
        {section === "inbox" && <AiInboxLearn canManage={canManage} />}
        {section === "kb" && <KnowledgeDashboard />}
        {section === "items" && <KnowledgeItems perms={perms} />}
        {section === "sheets" && <KnowledgeSheets perms={perms} />}
        {section === "vars" && <KnowledgeVariables perms={perms} />}
        {section === "learn" && <LearnPage canManage={canManage || perms.edit} canInbox={canManage} />}
        {section === "built" && <AiBuiltKnowledge perms={perms} />}
        {section === "topics" && <AiTopicDocs perms={perms} />}
        {section === "training" && <AiTrainingData />}
        {section === "videos" && <AiVideoLibrary perms={perms} />}
        {section === "audit" && <KnowledgeAudit />}
        {section === "test" && <KnowledgeTest canManage={canManage} llm={llm} />}
        {section === "logs" && <AiLogList />}
        {section === "review" && <AiReview />}
        {section === "comments-ai" && <CommentAiPage canManage={canManage} />}
        {section === "programs" && <AiProgramsView />}
        {section === "access" && <AccessBoard canEdit={Boolean(can?.("ai.access_board"))} />}
        {["teach", "rules", "lessons", "skills", "memory"].includes(section) && (
          <TeachPage key={section} canEdit={perms.edit} initial={{ rules: "rule", skills: "skill", lessons: "lesson", memory: "lesson" }[section] || "rule"} />
        )}
        {section === "builtin" && <BuiltinData canEdit={perms.edit} />}
        {section === "unanswered" && <div><Unanswered canManage={canManage || perms.edit} /></div>}
      </div>
    </div>
  );
}
