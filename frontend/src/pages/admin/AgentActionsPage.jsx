import { useCallback, useEffect, useState } from "react";
import { Navigate, useLocation, useSearchParams } from "react-router-dom";
import client from "../../api/guest.js";
import useUrlState from "../../hooks/useUrlState.js";
import WorkflowCard from "../../components/chat/WorkflowCard.jsx";
import { useBackTo } from "../../hooks/useAppHistory.js";
import usePermissions from "../../hooks/usePermissions.js";
import AiChatPage from "./AiChatPage.jsx";
import SocialAiTab from "./social/SocialAiTab.jsx";
import HermesAgentPage from "./ai/HermesAgentPage.jsx";
import { useRealtimeRefresh } from "../../realtime/RealtimeContext.jsx";
import { formatDateTime } from "../../utils/format.js";
import AiPageHeader from "../../components/AiPageHeader.jsx";

// AI Agent tasks: the approval queue (reviewers) and every task's report.
// Tabs / open run live in the URL so Back / Forward step through them.
const TABS = [
  ["hermes", "Hermes এজেন্ট"],  // the new agent (ai-agent/): which agent answers guests, drafts, report — Super Admin only
  ["chat", "AI চ্যাট"],  // the AI chat's full view: assistant / AI শেখান / অতিথি হয়ে টেস্ট (AiChatPage)
  ["pending", "কাজের অনুমোদন"],
  ["runs", "কাজের ইতিহাস"],
  ["social", "সোশ্যাল অটো-রিপ্লাই"],  // the Social Inbox's built-in auto-reply (needs social.view); section in ?s=
];

// every AI এজেন্ট page starts with the same title row (components/AiPageHeader.jsx, name from the menu)

export default function AgentActionsPage({ currentUser }) {
  const { can, isSuperAdmin } = usePermissions(currentUser);
  const canUseAi = can("ai_widget.use");
  const canSetupAi = can("ai.setup");
  const canManageAgentPage = can("ai.access") || canSetupAi;
  const canSocial = can("social.view") || can("knowledge.view");
  const canTasks = canManageAgentPage && (canUseAi || can("workflows.run") || can("agent_actions.review"));
  const visibleTabs = TABS.filter(([key]) => (canManageAgentPage || key === "chat") && (key !== "chat" || canUseAi) && (key !== "hermes" || isSuperAdmin) && (key !== "social" || canSocial)
    && (!["pending", "runs"].includes(key) || canTasks));
  // first page: the guest-reply settings (the setup guide page was removed 11 Dec 2026), else the AI chat
  const [tab] = useUrlState("tab", canManageAgentPage && canSocial ? "social" : "chat", visibleTabs.map((t) => t[0]));
  const [runId, setRunId] = useUrlState("run", "");
  const backTo = useBackTo();
  const [params] = useSearchParams();
  const location = useLocation();
  // the AI model / API key page now lives in Settings
  if (params.get("tab") === "model") return <Navigate to={`/admin/settings?open=ai-model${location.hash}`} replace />;
  // Hermes বিশ্লেষণ moved into the internal chat's Hermes profile; the old guest-test toggle is a mode of the AI chat
  if (params.get("tab") === "hermes-analysis") return <Navigate to="/admin/chat?with=hermes" replace />;
  if (params.get("tab") === "chat" && params.get("chat") === "guest") return <Navigate to="/admin/agent-actions?tab=chat&mode=guest" replace />;
  if (runId) {
    return (
      <div className="mx-auto w-full max-w-3xl px-1 py-3 sm:px-3">
        <button type="button" onClick={() => backTo("/admin/agent-actions?tab=runs")}
          className="mb-3 inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-bold text-[#2554C7] hover:bg-[#EEF4FF]">
          <i className="ti ti-arrow-left" aria-hidden="true" />সব কাজ
        </button>
        <RunDetail runId={runId} />
      </div>
    );
  }
  return (
    <div className="flex h-full min-h-[28rem] w-full flex-col p-0">
      {tab !== "social" && tab !== "chat" && <AiPageHeader />}
      {tab === "hermes" && isSuperAdmin && <div className="min-h-0 flex-1 overflow-y-auto pb-4"><HermesAgentPage /></div>}
      {tab === "chat" && canUseAi && (
        <div className="flex min-h-0 flex-1 flex-col">
          <AiChatPage key={params.get("mode") || "assistant"} currentUser={currentUser} initialMode={params.get("mode") || "assistant"} />
        </div>
      )}
      {tab === "pending" && <PendingList onOpen={(id) => setRunId(id)} />}
      {tab === "runs" && <RunList onOpen={(id) => setRunId(id)} />}
      {tab === "social" && canSocial && <div className="min-h-0 flex-1"><SocialAiTab can={can} /></div>}
    </div>
  );
}

function PendingList({ onOpen }) {
  const [items, setItems] = useState(null);
  const [busy, setBusy] = useState(0);
  const [error, setError] = useState("");
  const load = useCallback(() => {
    client.get("/api/agent-actions", { params: { status_filter: "pending" } })
      .then((r) => setItems(r.data)).catch(() => setItems([]));
  }, []);
  // new / decided actions arrive through realtime — no polling timer
  useEffect(() => { load(); }, [load]);
  useRealtimeRefresh(["agent_actions"], load, 1500);

  async function review(a, approve) {
    setBusy(a.id);
    setError("");
    try {
      await client.post(`/api/agent-actions/${a.id}/${approve ? "approve" : "reject"}`, {});
      load();
    } catch (err) {
      setError(err.response?.data?.detail || "করা যায়নি");
    } finally {
      setBusy(0);
    }
  }

  if (items === null) return <p className="text-xs text-[#667085]">লোড হচ্ছে…</p>;
  if (!items.length) return <p className="rounded-xl border border-dashed border-[#D0D5DD] p-6 text-center text-sm text-[#667085]">কোনো অনুমোদন বাকি নেই।</p>;
  return (
    <div className="space-y-3">
      {error && <p className="rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs text-[#D92D20]">{error}</p>}
      {items.map((a) => (
        <div key={a.id} className="rounded-xl border border-[#E4E7EC] bg-white p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-sm font-bold text-[#101828]">{a.summary}</div>
            <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${a.tier >= 3 ? "bg-red-50 text-red-700" : "bg-violet-50 text-violet-700"}`}>স্তর {a.tier}</span>
          </div>
          <div className="mt-0.5 text-[11px] text-[#667085]">চেয়েছেন: {a.requested_by?.name || "—"} · {a.created_at ? formatDateTime(a.created_at) : ""}</div>
          {(a.samples || []).slice(0, 1).map((s, i) => (
            <div key={i} className="mt-2 rounded-lg bg-[#F9FAFB] p-2 text-xs">
              <div className="text-[#667085]">উদাহরণ — প্রাপক: {s.to}</div>
              <div className="font-semibold">{s.subject}</div>
              <div className="mt-0.5 line-clamp-5 whitespace-pre-wrap text-[#475467]">{s.body}</div>
            </div>
          ))}
          <div className="mt-2 flex flex-wrap gap-2">
            {a.can_review ? (
              <>
                <button disabled={busy === a.id} onClick={() => review(a, true)} className="rounded-lg bg-[#039855] px-3 py-1.5 text-xs font-bold text-white disabled:opacity-60">✓ অনুমোদন</button>
                <button disabled={busy === a.id} onClick={() => review(a, false)} className="rounded-lg border border-[#FDA29B] px-3 py-1.5 text-xs font-bold text-[#D92D20]">বাতিল করুন</button>
              </>
            ) : (
              <span className="text-[11px] text-[#6941C6]">{a.needs_other_reviewer ? "অন্য একজন পর্যালোচক অনুমোদন করবেন" : "পর্যালোচকের অপেক্ষায়"}</span>
            )}
            {a.run_id && <button onClick={() => onOpen(a.run_id)} className="text-xs font-semibold text-[#2554C7] underline">বিস্তারিত</button>}
          </div>
        </div>
      ))}
    </div>
  );
}

const STATUS_BN = {
  awaiting_input: "তথ্য বাকি", awaiting_approval: "অনুমোদন বাকি", queued: "লাইনে", running: "চলছে",
  completed: "সম্পন্ন", failed: "ব্যর্থ", cancelled: "বাতিল", rejected: "প্রত্যাখ্যাত", planning: "প্রস্তুত",
};

function RunList({ onOpen }) {
  const [items, setItems] = useState(null);
  const load = useCallback(() => {
    client.get("/api/workflows/runs", { params: { limit: 50 } }).then((r) => setItems(r.data)).catch(() => setItems([]));
  }, []);
  useEffect(() => { load(); }, [load]);
  useRealtimeRefresh(["workflow_runs"], load);
  if (items === null) return <p className="text-xs text-[#667085]">লোড হচ্ছে…</p>;
  if (!items.length) return <p className="rounded-xl border border-dashed border-[#D0D5DD] p-6 text-center text-sm text-[#667085]">এখনো কোনো কাজ চালানো হয়নি।</p>;
  return (
    <div className="overflow-hidden rounded-xl border border-[#E4E7EC] bg-white">
      {items.map((r) => (
        <button key={r.id} onClick={() => onOpen(r.id)} className="flex w-full items-center gap-3 border-b border-[#F2F4F7] px-3 py-2.5 text-left last:border-0 hover:bg-[#F9FAFB]">
          <div className="min-w-0 flex-1">
            <div className="truncate text-sm font-semibold text-[#101828]">{r.template?.name}</div>
            <div className="truncate text-[11px] text-[#667085]">
              {r.recipients?.event_name || ""} {r.recipients ? `· ${r.recipients.count} জন` : ""} · {r.requested_by_name} · {r.created_at ? formatDateTime(r.created_at) : ""}
            </div>
          </div>
          <span className="shrink-0 rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-bold text-slate-600">{STATUS_BN[r.status] || r.status}</span>
          {r.report && <span className="shrink-0 text-[11px] text-[#027A48]">✓{r.report.sent ?? 0} ✕{r.report.failed ?? 0}</span>}
        </button>
      ))}
    </div>
  );
}

function RunDetail({ runId }) {
  const [run, setRun] = useState(null);
  const [rows, setRows] = useState([]);
  const [filter, setFilter] = useState("");
  const [next, setNext] = useState(null);
  const [error, setError] = useState("");
  const loadRun = useCallback(() => {
    client.get(`/api/workflows/runs/${runId}`).then((r) => setRun(r.data)).catch((e) => setError(e.response?.data?.detail || "পাওয়া যায়নি"));
  }, [runId]);
  useEffect(() => { loadRun(); }, [loadRun]);
  // a running job's counters and recipient statuses update by themselves
  useRealtimeRefresh(["workflow_runs", "workflow_run_recipients"], () => { loadRun(); loadRows(0); });
  const loadRows = useCallback((after = 0) => {
    client.get(`/api/workflows/runs/${runId}/recipients`, { params: { status_filter: filter, after, limit: 100 } })
      .then((r) => { setRows((cur) => (after ? [...cur, ...r.data.items] : r.data.items)); setNext(r.data.next); })
      .catch(() => {});
  }, [runId, filter]);
  useEffect(() => { loadRows(0); }, [loadRows]);
  if (error) return <p className="text-sm text-[#D92D20]">{error}</p>;
  if (!run) return <p className="text-xs text-[#667085]">লোড হচ্ছে…</p>;
  return (
    <div>
      <WorkflowCard key={run.id + run.status} run={run} />
      {run.recipients && (
        <div className="mt-4">
          <div className="mb-2 flex flex-wrap gap-1.5">
            {[["", "সব"], ["sent", "পাঠানো"], ["failed", "ব্যর্থ"], ["queued", "বাকি"], ["skipped", "বাদ"]].map(([k, l]) => (
              <button key={k} onClick={() => setFilter(k)} className={`rounded-full px-3 py-1 text-[11px] font-bold ${filter === k ? "bg-[#2554C7] text-white" : "border border-[#E4E7EC] bg-white text-[#475467]"}`}>{l}</button>
            ))}
          </div>
          <div className="overflow-x-auto rounded-xl border border-[#E4E7EC] bg-white">
            <table className="w-full text-left text-xs">
              <thead className="bg-[#F9FAFB] text-[#667085]"><tr><th className="px-3 py-2">নাম</th><th className="px-3 py-2">ইমেইল</th><th className="px-3 py-2">অবস্থা</th><th className="px-3 py-2">কারণ</th></tr></thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id} className="border-t border-[#F2F4F7]">
                    <td className="px-3 py-1.5">{r.name}</td>
                    <td className="px-3 py-1.5">{r.address}</td>
                    <td className="px-3 py-1.5">{{ sent: "✓ পাঠানো", failed: "✕ ব্যর্থ", queued: "বাকি", skipped: "বাদ" }[r.status] || r.status}</td>
                    <td className="px-3 py-1.5 text-[#B42318]">{r.detail}</td>
                  </tr>
                ))}
                {!rows.length && <tr><td colSpan={4} className="px-3 py-4 text-center text-[#667085]">কিছু নেই</td></tr>}
              </tbody>
            </table>
          </div>
          {next && <button onClick={() => loadRows(next)} className="mt-2 text-xs font-bold text-[#2554C7]">আরও দেখুন ›</button>}
        </div>
      )}
    </div>
  );
}
