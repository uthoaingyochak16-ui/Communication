import { useEffect, useState } from "react";
import { getAiProvider, testAiProvider } from "../../../api/social.js";
import AiChatAccess from "../../../components/ai/AiChatAccess.jsx";
import AiKeyList from "./AiKeyList.jsx";
import SemanticSearchCard from "./SemanticSearchCard.jsx";
import TaskModelsCard from "./TaskModelsCard.jsx";
import { presetFor } from "../../../utils/aiPresets.js";
import { Btn, Card, errorText } from "../ui.jsx";
import { Section } from "../social/AiBits.jsx";

/** সেটিংস → AI মডেল ও API কী — EVERY AI key of the app in one place:
 *  1. the main AI key list (first switched-on = main, others = backups; Social auto-reply, AI tasks, and AI চ্যাট when it follows the main key),
 *  2. who may use AI চ্যাট (main key, or a separate one),
 *  3. Omni Agent's own keys (a separate app; shown here, kept by Omni). Keys are never shown again. */
export default function AiModelPage({ canManage = false }) {
  const [cfg, setCfg] = useState(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [test, setTest] = useState(null);

  const loadConfig = () => getAiProvider().then(({ data }) => setCfg(data)).catch((err) => setError(errorText(err)));

  useEffect(() => {
    loadConfig();
  }, []);

  // a link to "#chat-access" (AI চ্যাট → সেটিংস) or "#embedding" (AI এজেন্ট → অর্থ মিলিয়ে খোঁজা) lands on that part
  useEffect(() => {
    const id = { "#chat-access": "chat-access", "#embedding": "embedding" }[window.location.hash];
    if (cfg && id) document.getElementById(id)?.scrollIntoView({ block: "start" });
  }, [cfg]);

  if (!cfg) return <div className="py-10 text-center text-sm text-[#667085]">{error || "লোড হচ্ছে…"}</div>;
  const main = cfg.main || cfg;
  const canEdit = Boolean(cfg.can_manage);

  async function runTest() {
    setBusy("test");
    setTest(null);
    try { setTest((await testAiProvider()).data); } catch (err) { setTest({ ok: false, error: errorText(err) }); } finally { setBusy(""); }
  }

  return (
    <div className="space-y-3">
      <Card className="flex flex-wrap items-center gap-3 px-4 py-3">
        <span className={`flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-lg ${main.has_api_key ? "bg-[#ECFDF3] text-[#067647]" : "bg-[#FEF3F2] text-[#D92D20]"}`}>
          <i className={`ti ${main.has_api_key ? "ti-plug-connected" : "ti-plug-x"} text-lg`} aria-hidden="true" />
        </span>
        <div className="min-w-0 flex-1">
          <div className="text-sm font-bold text-[#101828]">{main.has_api_key ? "প্রধান AI সংযুক্ত" : "প্রধান AI সংযুক্ত নয়"}</div>
          <div className="truncate text-xs text-[#667085]">
            {main.has_api_key
              ? <>{main.key_name && <><b className="font-semibold text-[#344054]">{main.key_name}</b> · </>}{presetFor(main).label} · <b className="font-semibold text-[#344054]">{main.model}</b></>
              : "কোনো চালু API কী নেই"}
          </div>
        </div>
        {main.has_api_key && canEdit && (
          <Btn variant="outline" className="h-8" onClick={runTest} disabled={!!busy}>
            <i className={`ti ${busy === "test" ? "ti-loader-2 animate-spin" : "ti-plug"}`} aria-hidden="true" />{busy === "test" ? "পরীক্ষা হচ্ছে…" : "সংযোগ পরীক্ষা"}
          </Btn>
        )}
      </Card>
      {test && (
        <div role="status" className={`rounded-lg px-3 py-2 text-xs font-semibold ${test.ok ? "bg-[#ECFDF3] text-[#067647]" : "bg-[#FEF3F2] text-[#B42318]"}`}>
          {test.ok ? `কাজ করছে — ${test.model} উত্তর দিয়েছে (${test.ms} ms)।` : `কাজ করছে না: ${test.error}`}
        </div>
      )}

      <Section title="AI API কী" hint="প্রথম চালু কী প্রধান, বাকিগুলো ব্যাকআপ।">
        {canEdit ? (
          <AiKeyList onChange={() => { setTest(null); loadConfig(); }} />
        ) : (
          <p className="text-xs text-[#667085]">API কী শুধু সুপার এডমিন বসাতে বা বদলাতে পারেন।</p>
        )}
      </Section>

      {main.has_api_key && <div id="task-models"><TaskModelsCard canEdit={canEdit} /></div>}

      <div id="embedding"><SemanticSearchCard canManage={canManage} /></div>

      <div id="chat-access">
        <Section title="AI চ্যাট — কারা ব্যবহার করবেন">
          <AiChatAccess mainReady={main.has_api_key} />
        </Section>
      </div>

    </div>
  );
}
