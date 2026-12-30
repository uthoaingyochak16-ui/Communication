import MarkdownView from "./MarkdownView.jsx";
import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";
import apiGuest from "../api/guest";
import ChatTable from "./chat/ChatTable.jsx";
import SheetLink from "./chat/SheetLink.jsx";
import ChatActions from "./chat/ChatActions.jsx";
import { chatHistory, joinMemos, MESSAGE_CHARS } from "./chat/chatHistory.js";
import SkillActionCard from "./chat/SkillActionCard.jsx";
import WidgetSendActionCard from "./chat/WidgetSendActionCard.jsx";
import WorkflowStartCard from "./chat/WorkflowStartCard.jsx";
import AgentActionCard, { OpenPageCard, WebSources, uniquePageBlocks } from "./chat/AgentActionCard.jsx";
import { AttachButton, AttachChips, ComposerLinkPreviews, LinkPreviews, SentFiles, forAgent, forMessage, useChatAttachments } from "./chat/ChatAttachments.jsx";
import { useRealtimeRefresh } from "../realtime/RealtimeContext.jsx";
import AiAccessPanel from "./AiAccessPanel.jsx";
import ModelPicker from "./ModelPicker.jsx";
import useAutoGrow from "../hooks/useAutoGrow.js";
import { getAiChat, readModelPref, saveAiChat, streamAiAgent, writeModelPref } from "../api/aiChat.js";

// The widget keeps its conversation on the server like the full AI chat page (user's report, 12 Dec 2026: the
// widget's chat was gone after a reload / page change). The open chat's id stays in this browser.
const chatKey = (userId) => `qf_widget_chat_${userId || "me"}`;
const newChatId = () => `w${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`;
// only what the history store keeps (no "working" flags)
const storable = (list) => list.filter((m) => ["user", "assistant", "error"].includes(m.role))
  .map(({ role, text, blocks, actions, steps, files, createdAt, model, memo }) => ({ role, text: text || "", blocks, actions, steps, files, memo,
    createdAt: createdAt || new Date().toISOString(), model }));

const ChatChart = lazy(() => import("./chat/ChatChart.jsx"));
const MAX_ROUNDS = 8;

function errorText(detail, fallback) {
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const messages = detail.map((item) => {
      if (typeof item === "string") return item;
      if (item && typeof item === "object") {
        const field = Array.isArray(item.loc) ? item.loc.filter((part) => part !== "body").join(" → ") : "";
        return field ? `${field}: ${item.msg || "invalid value"}` : (item.msg || "invalid value");
      }
      return "";
    }).filter(Boolean);
    if (messages.length) return messages.join("; ");
  }
  if (detail && typeof detail === "object") return detail.message || detail.msg || fallback;
  return fallback;
}

export default function AgentChatWidget({ currentUser }) {
  const navigate = useNavigate();
  const location = useLocation();
  const [isOpen, setIsOpen] = useState(false);
  const [showAccess, setShowAccess] = useState(false);
  const [messages, setMessages] = useState([]);
  const [chatId, setChatId] = useState(() => { try { return localStorage.getItem(chatKey(currentUser?.id)) || ""; } catch { return ""; } });
  const loadedRef = useRef(false);
  const savedRef = useRef("");
  const [input, setInput] = useState("");
  const inputRef = useAutoGrow(input, 160);
  const [searchFilterMode, setSearchFilterMode] = useState(false);
  const configQuery = useQuery({
    queryKey: ["agent-config", currentUser?.id],
    queryFn: () => apiGuest.get("/api/agent/config").then((response) => response.data),
    enabled: Boolean(currentUser?.id),
    staleTime: 0,
    retry: (failureCount, error) => error.response?.status !== 401 && failureCount < 2,
    // config changes arrive through realtime ("app_settings"); no 10-second polling
    refetchInterval: false,
    refetchOnWindowFocus: "always",
  });

  const canUseWidget = Boolean(configQuery.data?.can_use_widget);
  // the model menu: every model this person may use (role / person permission per model), with a "good for" hint;
  // the choice is shared with the full AI chat page (this browser)
  const [chosen, setChosen] = useState(() => readModelPref(currentUser?.id));
  const catalogQuery = useQuery({
    queryKey: ["agent-model-catalog", currentUser?.id],
    queryFn: () => apiGuest.get("/api/agent/model-catalog").then((response) => response.data),
    enabled: Boolean(currentUser?.id) && canUseWidget && isOpen,
    staleTime: 60000,
    retry: false,
  });
  const catalog = catalogQuery.data;
  const picked = (() => {
    if (!catalog?.choosable) return null;
    const ok = (v) => v && catalog.groups.some((g) => g.key_id === v.key_id && g.models.some((m) => m.id === v.model));
    return ok(chosen) ? chosen : catalog.default;
  })();

  useRealtimeRefresh(["users", "app_settings"], () => {
    configQuery.refetch();
  });

  useEffect(() => {
    if (!canUseWidget) {
      setIsOpen(false);
    }
  }, [canUseWidget]);

  useEffect(() => {
    const openWidget = (event) => {
      setIsOpen(true);
      const question = event.detail?.question;
      if (typeof question === "string" && question.trim()) setInput(question.trim());
    };
    window.addEventListener("qf:open-ai-widget", openWidget);
    return () => window.removeEventListener("qf:open-ai-widget", openWidget);
  }, []);

  useEffect(() => {
    if (configQuery.error?.response?.status === 401) {
      setIsOpen(false);
    }
  }, [configQuery.error]);

  const chatMutation = useMutation({
    mutationFn: ({ message, history, tool }) =>
      // Search/filter URLs can be long enough to exceed the API's page-context
      // validation limit. The route alone is sufficient context for the agent.
      apiGuest.post("/api/agent/chat", {
        message, history, current_page: location.pathname,
        ...(tool ? { tool } : {}),
        ...(picked ? { key_id: picked.key_id, model: picked.model } : {}),
      }),
    onSuccess: (res) => {
      setMessages((previous) => [
        ...previous,
        {
          role: "assistant",
          text: res.data.response || "কোনো উত্তর পাওয়া যায়নি।",
          blocks: res.data.blocks || [],
          actions: res.data.actions || [],
        },
      ]);
      // "… নিয়ে যাও" → open the page; the widget stays open
      if (res.data.auto_navigate) navigate(res.data.auto_navigate);
    },
    onError: (error) => {
      const rawMessage =
        error.response?.data?.detail ||
        "AI সহকারীর সঙ্গে সংযোগ করা যাচ্ছে না। আবার চেষ্টা করুন।";
      const message = errorText(rawMessage, "AI request could not be completed.");
      setMessages((previous) => [...previous, { role: "error", text: message }]);
    },
  });

  // The agent loop (like Claude Code): one round per request — the model looks things up with tools, sees the
  // results and decides again; actions come back as confirmation cards. The steps are shown while it works.
  // (The "চাহিদা বুঝে খুঁজুন" switch still uses the old rule-based search above.)
  const [working, setWorking] = useState(null); // {steps: [...], text} while a turn runs (text = the answer so far)
  const stopRef = useRef(false);
  const abortRef = useRef(null);
  const files = useChatAttachments();
  const runAgent = async (message, history, attachments = []) => {
    stopRef.current = false;
    const steps = [];
    const blocks = [];
    const actions = [];
    const says = [];
    const memos = [];
    let state = null;
    let last = null;
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    setWorking({ steps: [], text: "" });
    try {
      for (let round = 0; round < MAX_ROUNDS; round += 1) {
        // streamed: the answer shows word by word while the model writes it (user's request 18 Dec 2026)
        const onSay = (live) => setWorking({ steps: [...steps], text: [...says, live].filter(Boolean).join("\n") });
        const { data } = await streamAiAgent({
          message, history, current_page: location.pathname, ...(chatId ? { chat_id: chatId } : {}),
          ...(picked ? { key_id: picked.key_id, model: picked.model } : {}),
          ...(state ? { state } : { attachments }),
        }, { signal: ctrl.signal, onSay });
        last = data;
        steps.push(...(data.steps || []));
        blocks.push(...(data.blocks || []));
        actions.push(...(data.actions || []));
        if (data.memo) memos.push(data.memo);
        if (!data.done && data.say) says.push(data.say);
        // filter / search / "take me to": the page opens at once (the widget stays open over it)
        if (data.auto_navigate) navigate(data.auto_navigate);
        setWorking({ steps: [...steps], text: says.join("\n") });
        if (data.done || !data.next || stopRef.current) break;
        state = data.next;
      }
      const finalText = last?.done ? (last.say || last.response || "") : (says.join("\n") || "থামানো হয়েছে।");
      setMessages((previous) => [...previous, {
        role: "assistant", text: finalText || "কোনো উত্তর পাওয়া যায়নি।", blocks, actions, steps, memo: joinMemos(memos),
      }]);
      if (last?.done && last.auto_navigate) navigate(last.auto_navigate);
    } catch (error) {
      const rawMessage = ctrl.signal.aborted ? "থামানো হয়েছে।"
        : error.response?.data?.detail || "AI সহকারীর সঙ্গে সংযোগ করা যাচ্ছে না। আবার চেষ্টা করুন।";
      setMessages((previous) => [...previous, { role: "error", text: errorText(rawMessage, "AI request could not be completed.") }]);
    } finally {
      abortRef.current = null;
      setWorking(null);
    }
  };
  // edit a question I sent (user's request 18 Dec 2026): the chat goes back to before it, the edited text is asked again
  const [editing, setEditing] = useState(null); // {index, text}
  const askAgain = (index, text) => {
    const clean = (text || "").trim();
    setEditing(null);
    if (!clean || busy) return;
    const before = messages.slice(0, index);
    setMessages([...before, { role: "user", text: clean }]);
    runAgent(clean, chatHistory(before));
  };
  const busy = chatMutation.isPending || Boolean(working);
  // the last conversation comes back when the widget opens (once per page load)
  useEffect(() => {
    if (!isOpen || loadedRef.current || !currentUser?.id) return;
    loadedRef.current = true;
    if (!chatId) return;
    getAiChat(chatId).then(({ data }) => {
      const old = Array.isArray(data?.messages) ? data.messages : [];
      savedRef.current = JSON.stringify(old);
      setMessages((now) => (now.length ? now : old));
    }).catch(() => { setChatId(""); });
  }, [isOpen, chatId, currentUser?.id]);
  // saved after every finished turn; while the agent works, the question alone is saved at once (bug 20 Dec 2026: a
  // reload during the first answer started a new empty chat — the chat id was only made after the answer)
  useEffect(() => {
    if (!messages.length || !currentUser?.id) return;
    const lastAsked = messages.map((m) => m.role).lastIndexOf("user");
    if (busy && lastAsked < 0) return;
    const list = storable(busy ? messages.slice(0, lastAsked + 1) : messages);
    const text = JSON.stringify(list);
    if (!list.length || text === savedRef.current) return;
    let id = chatId;
    if (!id) {
      id = newChatId();
      setChatId(id);
    }
    try { localStorage.setItem(chatKey(currentUser.id), id); } catch { /* storage blocked: kept for this page only */ }
    savedRef.current = text;
    saveAiChat(id, { mode: "assistant", messages: list }).catch(() => { savedRef.current = ""; });
  }, [messages, busy, chatId, currentUser?.id]);
  const newChat = () => {
    setMessages([]);
    setChatId("");
    savedRef.current = "";
    try { localStorage.removeItem(chatKey(currentUser?.id)); } catch { /* nothing */ }
  };
  // a confirmed / cancelled card becomes part of the conversation, so the next question knows what happened
  const noteResult = (text) => {
    if (text) setMessages((previous) => [...previous, { role: "assistant", text, note: true }]);
  };

  const handleSend = (event) => {
    event.preventDefault();
    const message = input.trim();
    const attached = files.ready;
    if ((!message && !attached.length) || busy || files.reading) return;

    const history = chatHistory(messages);
    // files always go to the agent (the old filter search cannot read them)
    const tool = searchFilterMode && !attached.length ? "search_filter" : undefined;
    setMessages((previous) => [...previous, { role: "user", text: message || "সংযুক্ত ফাইল দেখো",
      ...(attached.length ? { files: forMessage(attached) } : {}), ...(tool ? { tool } : {}) }]);
    if (tool) chatMutation.mutate({ message, history, tool });
    else runAgent(message, history, forAgent(attached));
    setInput("");
    files.clear();
  };

  if (configQuery.isLoading) {
    return null;
  }

  if (!canUseWidget) {
    return null;
  }

  // opens on every page and every tab (AI এজেন্ট and ইনবক্স included)
  if (!isOpen) {
    return null;
  }

  return (
    <div data-ai-panel="" className="fixed bottom-4 right-4 z-[60] flex h-[min(34rem,calc(100vh-2rem))] w-[calc(100vw-2rem)] max-w-sm flex-col overflow-hidden rounded-2xl border border-[#E4E7EC] bg-white shadow-2xl">
      <div className="flex items-center justify-between bg-[#2554C7] px-4 py-3 text-white">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-full bg-white/15">
            <i className="ti ti-quantum-ai text-lg" aria-hidden="true" />
          </div>
          <div>
            <div className="text-sm font-bold">Quantum AI</div>
            <div className="text-[11px] text-white/75">আপনার কাজের সহকারী</div>
          </div>
        </div>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setShowAccess((current) => !current)}
            className={`flex h-8 w-8 items-center justify-center rounded-lg text-white/80 hover:bg-white/15 hover:text-white ${showAccess ? "bg-white/15 text-white" : ""}`}
            aria-label="AI ডেটা অ্যাক্সেস"
            title="AI কী দেখতে পারবে"
          >
            <i className="ti ti-shield-check text-lg" aria-hidden="true" />
          </button>
          {configQuery.data?.can_manage && (
            <button
              type="button"
              onClick={() => {
                // the one place for AI keys and models: AI এজেন্ট → শুরু করুন → AI মডেল ও API কী
                setIsOpen(false);
                navigate("/admin/settings?open=ai-model");
              }}
              className="flex h-8 w-8 items-center justify-center rounded-lg text-white/80 hover:bg-white/15 hover:text-white"
              aria-label="AI মডেল ও API কী"
              title="AI মডেল ও API কী (এক জায়গায়)"
            >
              <i className="ti ti-settings text-lg" aria-hidden="true" />
            </button>
          )}
          {messages.length > 0 && (
            <button type="button" onClick={newChat} disabled={busy}
              className="flex h-8 w-8 items-center justify-center rounded-lg text-white/80 hover:bg-white/15 hover:text-white disabled:opacity-40"
              aria-label="নতুন চ্যাট" title="নতুন চ্যাট (আগেরটি ইতিহাসে থাকে — পূর্ণ পাতায় দেখুন)">
              <i className="ti ti-message-plus text-lg" aria-hidden="true" />
            </button>
          )}
          <button
            type="button"
            onClick={() => {
              setIsOpen(false);
              navigate("/admin/agent-actions?tab=chat", { state: { messages, chatId } });
            }}
            className="flex h-8 w-8 items-center justify-center rounded-lg text-white/80 hover:bg-white/15 hover:text-white"
            aria-label="পূর্ণ পাতায় খুলুন"
            title="পূর্ণ পাতায় খুলুন"
          >
            <i className="ti ti-arrows-maximize text-lg" aria-hidden="true" />
          </button>
          <button
            type="button"
            onClick={() => setIsOpen(false)}
            className="flex h-8 w-8 items-center justify-center rounded-lg text-white/80 hover:bg-white/15 hover:text-white"
            aria-label="AI সহকারী বন্ধ করুন"
          >
            <i className="ti ti-x text-lg" aria-hidden="true" />
          </button>
        </div>
      </div>

      {showAccess ? (
        <AiAccessPanel onBack={() => setShowAccess(false)} />
      ) : (
        <>
      <div className="flex-1 space-y-3 overflow-y-auto bg-[#F8FAFC] p-4">
        {messages.length === 0 && (
          <div className="rounded-xl border border-[#E4E7EC] bg-white p-4 text-center">
            <div className="mb-2 text-2xl text-[#2554C7]">
              <i className="ti ti-message-chatbot" aria-hidden="true" />
            </div>
            <p className="text-sm font-semibold text-[#101828]">কীভাবে সাহায্য করতে পারি?</p>
            <p className="mt-1 text-xs leading-5 text-[#667085]">
              সাধারণ ভাষায় বলুন — আপনার অ্যাকাউন্টে যা দেখা যায় তা থেকে খুঁজে উত্তর দেব। যোগ, ফলোআপ, রিমাইন্ডার, মেসেজ / ইমেইল বা পেজ খোলার আগে কার্ড দেখিয়ে আপনার অনুমতি নেব; এডিট / ডিলিট এখান থেকে হয় না। কমান্ডের তালিকা: /help
            </p>
            <button type="button" onClick={() => {
              setSearchFilterMode(true);
              setInput("যাদের মাথাব্যথা বা মাইগ্রেন আছে তাদের একটি তালিকা দেখাও");
            }}
              className="mt-3 rounded-lg border border-[#B2CCFF] bg-[#F5F8FF] px-2.5 py-1.5 text-[11px] font-bold text-[#2554C7] hover:bg-[#EAF1FF]">
              ✦ search/filter উদাহরণ
            </button>
          </div>
        )}

        {messages.map((message, index) => (
          editing?.index === index ? (
            <div key={`edit-${index}`} className="flex justify-end">
              <div className="w-[85%] space-y-1.5 rounded-2xl border border-[#84ADFF] bg-white p-2">
                <textarea autoFocus rows={3} value={editing.text} aria-label="প্রশ্ন সম্পাদনা"
                  onChange={(e) => setEditing({ index, text: e.target.value })}
                  onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); askAgain(index, editing.text); } if (e.key === "Escape") setEditing(null); }}
                  className="w-full resize-none rounded-lg px-1.5 py-1 text-sm outline-none" />
                <div className="flex justify-end gap-1.5">
                  <button type="button" onClick={() => setEditing(null)} className="h-8 rounded-lg border border-[#D0D5DD] px-2.5 text-xs font-semibold text-[#344054]">বাতিল</button>
                  <button type="button" disabled={!editing.text.trim()} onClick={() => askAgain(index, editing.text)}
                    className="h-8 rounded-lg bg-[#2554C7] px-2.5 text-xs font-semibold text-white disabled:opacity-50">পাঠান</button>
                </div>
              </div>
            </div>
          ) : (
          <div
            key={`${message.role}-${index}`}
            className={`group flex items-start gap-1 ${message.role === "user" ? "justify-end" : "justify-start"}`}
          >
            {message.role === "user" && !busy && !message.tool && (
              <button type="button" aria-label="প্রশ্ন সম্পাদনা করে আবার পাঠান" title="প্রশ্ন সম্পাদনা করে আবার পাঠান"
                onClick={() => setEditing({ index, text: message.text || "" })}
                className="mt-1 flex h-7 w-7 items-center justify-center rounded-lg text-[#667085] hover:bg-[#F2F4F7] md:opacity-0 md:group-hover:opacity-100 md:focus-visible:opacity-100">
                <i className="ti ti-pencil text-[15px]" aria-hidden="true" />
              </button>
            )}
            <div
              className={`max-w-[85%] whitespace-pre-wrap rounded-2xl px-3.5 py-2.5 text-sm leading-5 ${
                message.role === "user"
                  ? "rounded-br-md bg-[#2554C7] text-white"
                  : message.role === "error"
                    ? "rounded-bl-md border border-[#FECDCA] bg-[#FEF3F2] text-[#B42318]"
                    : message.note
                      ? "rounded-bl-md border border-[#D1FADF] bg-[#F6FEF9] text-xs text-[#067647]"
                      : "rounded-bl-md border border-[#E4E7EC] bg-white text-[#344054]"
              }`}
            >
              {message.role === "assistant" && message.steps?.length > 0 && (
                <details className="mb-1.5 whitespace-normal text-[11px] text-[#667085]">
                  <summary className="cursor-pointer select-none">যা যা দেখেছি ({message.steps.length})</summary>
                  <ul className="mt-1 space-y-0.5">
                    {message.steps.map((step, i) => (
                      <li key={i}>{step.ok ? "✓" : "✗"} {step.label}{step.note ? ` — ${step.note}` : ""}</li>
                    ))}
                  </ul>
                </details>
              )}
              {message.role === "assistant" && !message.note ? <MarkdownView text={message.text} chat className="whitespace-normal text-sm leading-6 [&_h1]:text-base [&_h2]:text-sm [&_h2]:pt-0 space-y-2" /> : message.text}
              {message.role === "user" && <SentFiles files={message.files} dark />}
              {message.role === "user" && <LinkPreviews text={message.text} dark />}
              {message.role === "assistant" && (message.blocks || []).filter((b) => b.type === "table").map((b, i) => (
                <div key={i} className="mt-2 whitespace-normal">
                  <ChatTable title={b.title} columns={b.columns} rows={b.rows} compact editable={false} allowGoogleSheet={false} />
                </div>
              ))}
              {message.role === "assistant" && (message.blocks || []).filter((b) => b.type === "chart").map((b, i) => (
                <div key={`c${i}`} className="mt-2 whitespace-normal">
                  <Suspense fallback={<div className="text-xs text-[#667085]">চার্ট লোড হচ্ছে…</div>}>
                    <ChatChart title={b.title} chart_type={b.chart_type} labels={b.labels} series={b.series} />
                  </Suspense>
                </div>
              ))}
              {message.role === "assistant" && (message.blocks || []).filter((b) => b.type === "agent_action").map((b) => (
                <AgentActionCard key={`act${b.run?.id}`} run={b.run}
                  onDone={(run) => noteResult(
                    run.status === "done" ? `✓ ${run.title}: ${run.result || "সম্পন্ন"}`
                      : run.status === "cancelled" ? `✗ ${run.title}: বাতিল করা হয়েছে`
                        : run.result ? `✗ ${run.title}: ${run.result}` : "")} />
              ))}
              {message.role === "assistant" && uniquePageBlocks(message.blocks).filter((b) => b.type === "open_page").map((b, i) => (
                <OpenPageCard key={`page${i}`} to={b.to} label={b.label} why={b.why} onOpen={(to) => navigate(to)} />
              ))}
              {message.role === "assistant" && (message.blocks || []).filter((b) => b.type === "sheet_link").map((b, i) => (
                <SheetLink key={`s${i}`} url={b.url} title={b.title} />
              ))}
              {message.role === "assistant" && (message.blocks || []).filter((b) => b.type === "skill_action").map((b, i) => (
                <SkillActionCard key={`skill${i}`} run={b.run} apiBase="/api/agent/widget/skill"
                  onChange={(run) => noteResult(run?.status === "done" ? `✓ সেভ হয়েছে: ${run.preview || ""}`
                    : run?.status === "cancelled" ? "✗ বাতিল করা হয়েছে" : "")} />
              ))}
              {message.role === "assistant" && (message.blocks || []).filter((b) => b.type === "workflow_start").map((b, i) => (
                <WorkflowStartCard key={`workflow${i}`} action={b} />
              ))}
              {message.role === "assistant" && (message.blocks || []).filter((b) => b.type === "send_action").map((b, i) => (
                <WidgetSendActionCard key={`send${i}`} platform={b.platform} initialPreview={b.preview || null} />
              ))}
              {message.role === "assistant" && <WebSources blocks={message.blocks} />}
              {message.role === "assistant" && <ChatActions actions={message.actions} compact />}
            </div>
          </div>
          )
        ))}

        {busy && (
          <div className="flex justify-start">
            <div className="max-w-[85%] rounded-2xl rounded-bl-md border border-[#E4E7EC] bg-white px-3.5 py-2.5 text-sm text-[#667085]">
              {working?.text && <div className="mb-1.5 whitespace-pre-wrap text-[#344054]" data-testid="widget-live-answer">{working.text}</div>}
              <div className="flex items-center gap-2">
                <i className="ti ti-loader-2 animate-spin" aria-hidden="true" />
                {working?.text ? "লিখছে…" : working?.steps?.length ? `${working.steps[working.steps.length - 1].label}…` : "বুঝে নিচ্ছি…"}
              </div>
              {working?.steps?.length > 1 && (
                <ul className="mt-1 space-y-0.5 text-[11px]">
                  {working.steps.slice(0, -1).map((step, i) => <li key={i}>{step.ok ? "✓" : "✗"} {step.label}</li>)}
                </ul>
              )}
              {working && (
                <button type="button" onClick={() => { stopRef.current = true; abortRef.current?.abort(); }}
                  className="mt-1.5 text-[11px] font-semibold text-[#B42318] hover:underline">থামাও</button>
              )}
            </div>
          </div>
        )}
      </div>

      <form onSubmit={handleSend} className="border-t border-[#E4E7EC] bg-white p-3"
        onDrop={files.onDrop} onDragOver={files.onDragOver} onPaste={files.onPaste}>
        <AttachChips items={files.items} onRemove={files.remove} notice={files.notice} />
        <ComposerLinkPreviews text={input} />
        <div className="flex items-end gap-1.5 rounded-2xl border border-[#D0D5DD] bg-white p-1.5 shadow-sm transition focus-within:border-[#84ADFF] focus-within:ring-2 focus-within:ring-[#EEF4FF]">
          <textarea
            ref={inputRef}
            value={input}
            onChange={(event) => setInput(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                handleSend(event);
              }
            }}
            rows={1}
            maxLength={MESSAGE_CHARS}
            placeholder={searchFilterMode ? "সহজ ভাষায় বলুন—কী বা কাদের খুঁজছেন…" : "আপনার প্রশ্ন লিখুন…"}
            className="block max-h-40 min-h-10 min-w-0 flex-1 resize-none bg-transparent px-2.5 py-2 text-[16px] leading-6 text-[#101828] outline-none placeholder:text-[#98A2B3] md:text-sm"
            aria-label="AI সহকারীর জন্য মেসেজ"
          />
          <AttachButton onFiles={files.add} disabled={busy} />
          <button
            type="submit"
            disabled={(!input.trim() && !files.ready.length) || busy || files.reading}
            className="flex h-10 w-10 flex-shrink-0 items-center justify-center rounded-xl bg-[#2554C7] text-white transition hover:bg-[#1D45A6] disabled:cursor-not-allowed disabled:opacity-40"
            aria-label="মেসেজ পাঠান"
          >
            <i className="ti ti-send text-lg" aria-hidden="true" />
          </button>
        </div>
        <div className="mt-2 flex items-center justify-between gap-2">
          <button type="button" aria-pressed={searchFilterMode} onClick={() => setSearchFilterMode((value) => !value)}
            className={`inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-[11px] font-semibold transition-colors ${
              searchFilterMode ? "border-[#84ADFF] bg-[#EEF4FF] text-[#2554C7]" : "border-[#E4E7EC] bg-white text-[#475467] hover:bg-[#F9FAFB]"
            }`}>
            <i className="ti ti-filter text-sm" aria-hidden="true" />
            চাহিদা বুঝে খুঁজুন
          </button>
          <span className="text-right text-[10px] leading-4 text-[#667085]">
            {searchFilterMode ? "সহজ ভাষায় লিখুন; শর্ত চিনে ফল দেখাবে" : "Search/filter টুল চালু করতে চাপুন"}
          </span>
        </div>
        {catalog?.groups?.length > 0 && (
          <div className="mt-1.5 flex items-center gap-1 text-[11px] text-[#667085]" data-widget-model="">
            <i className="ti ti-cpu" aria-hidden="true" />
            <ModelPicker compact align="left" groups={catalog.groups} value={picked || catalog.default}
              disabled={!catalog.choosable} placeholder="মডেল বাছুন"
              onChange={(v) => { const next = { key_id: v.key_id, model: v.model }; setChosen(next); writeModelPref(currentUser?.id, next); }} />
          </div>
        )}
      </form>
        </>
      )}
    </div>
  );
}
