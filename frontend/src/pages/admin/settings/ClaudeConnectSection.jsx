import { useEffect, useRef, useState } from "react";
import {
  createClaudeConnection, getClaudeActivity, getClaudeStatus, listClaudeConnections, revokeClaudeConnection,
} from "../../../api/guest.js";
import { useRealtimeRefresh } from "../../../realtime/RealtimeContext.jsx";
import { formatDateTime } from "../../../utils/format.js";

// Settings → Claude AI connect. Every account connects Claude Desktop with its
// own token; Claude then works as this account, within its own permissions.
// The page shows "✓ connected" as soon as Claude Desktop reaches the app.

const mcpUrl = () => `${window.location.origin}/api/mcp`;

function serverEntry(token) {
  const url = mcpUrl();
  const local = /^http:\/\/(localhost|127\.0\.0\.1)(:|\/)/.test(url);
  const args = ["-y", "mcp-remote", url, "--header", "Authorization:${QF_AUTH}"];
  if (url.startsWith("http://") && !local) args.push("--allow-http");
  return { command: "npx", args, env: { QF_AUTH: `Bearer ${token}` } };
}
const fullConfig = (token) => JSON.stringify({ mcpServers: { "quantum-crm": serverEntry(token) } }, null, 2);
// just the "quantum-crm": {…} part, indented as it sits inside "mcpServers"
const snippet = (token) => `"quantum-crm": ${JSON.stringify(serverEntry(token), null, 2)}`.split("\n").map((l) => `    ${l}`).join("\n");

// Claude Code: one command in a terminal
const codeCommand = (token) => `claude mcp add --transport http quantum-crm ${mcpUrl()} --header "Authorization: Bearer ${token}"`;

function fmt(value) {
  if (!value) return "—";
  return formatDateTime(value);
}

function Copy({ text, label = "কপি" }) {
  const [done, setDone] = useState(false);
  return (
    <button type="button" onClick={() => { navigator.clipboard?.writeText(text); setDone(true); setTimeout(() => setDone(false), 1500); }}
      className="rounded-md border border-[#D0D5DD] bg-white px-2.5 py-1 text-[11px] font-bold text-[#344054] hover:border-[#2554C7] hover:text-[#2554C7]">
      {done ? "✓ কপি হয়েছে" : label}
    </button>
  );
}

const Code = ({ children }) => <code className="rounded bg-[#F2F4F7] px-1.5 py-0.5 font-mono text-[12px] text-[#101828]">{children}</code>;
const Key = ({ children }) => <span className="rounded border border-[#D0D5DD] bg-white px-1.5 py-0.5 text-[12px] font-bold text-[#101828] shadow-[0_1px_0_#D0D5DD]">{children}</span>;

function Step({ n, title, done, children }) {
  return (
    <li className="flex gap-3">
      <span className={`flex h-7 w-7 flex-shrink-0 items-center justify-center rounded-full text-[13px] font-bold text-white ${done ? "bg-emerald-600" : "bg-[#2554C7]"}`}>
        {done ? "✓" : n}
      </span>
      <div className="min-w-0 flex-1 border-b border-[#F2F4F7] pb-4">
        <div className="text-[14px] font-bold text-[#101828]">{title}</div>
        <div className="mt-1.5 space-y-2 text-[13px] leading-relaxed text-[#475467]">{children}</div>
      </div>
    </li>
  );
}

const TOOL_BN = {
  whoami: "কোন অ্যাকাউন্ট দিয়ে কাজ হচ্ছে দেখা", list_tasks: "করণীয়ের তালিকা ও সংখ্যা দেখা", search_guests: "অতিথি খোঁজা",
  get_guest: "অতিথির প্রোফাইল ও ইতিহাস দেখা", list_communicators: "বাণীবাহকের তালিকা", list_stages: "স্টেজের তালিকা",
  assign_task: "করণীয় এসাইন করা", complete_task: "করণীয় সম্পন্ন + ফলোআপ দেওয়া / বাদ দেওয়া",
  change_followup_date: "ফলোআপের তারিখ বদলানো", change_stage: "অতিথির স্টেজ বদলানো",
  ask_assistant: "সহকারীর উত্তর পরীক্ষা", ask_inbox_agent: "Social Agent-এর উত্তর পরীক্ষা",
  confirm_card: "AI শেখানোর কার্ড নিশ্চিত করা", cancel_card: "AI শেখানোর কার্ড বাতিল",
};

export default function ClaudeConnectSection({ onBack }) {
  const [status, setStatus] = useState(null);
  const [connections, setConnections] = useState([]);
  const [activity, setActivity] = useState([]);
  const [name, setName] = useState("Claude Desktop");
  const [canWrite, setCanWrite] = useState(false);
  const [created, setCreated] = useState(null); // { token, ... } — shown once
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const wasConnected = useRef(null);

  const loadConnections = () => listClaudeConnections().then((r) => setConnections(r.data)).catch(() => {});
  const load = () => {
    getClaudeStatus().then((r) => setStatus(r.data)).catch(() => setStatus({ allowed: false, tools: [] }));
    loadConnections();
    getClaudeActivity().then((r) => setActivity(r.data)).catch(() => {});
  };
  useEffect(load, []);
  useRealtimeRefresh(["claude_connections", "agent_permissions"], load);

  const connected = connections.filter((c) => c.connected);
  const waiting = connections.length > 0 && connected.length === 0;
  // while waiting for Claude Desktop, look every 5 s — the ✓ appears by itself
  useEffect(() => {
    if (!waiting) return undefined;
    const timer = setInterval(loadConnections, 5000);
    return () => clearInterval(timer);
  }, [waiting]);
  useEffect(() => {
    if (wasConnected.current === false && connected.length > 0) getClaudeActivity().then((r) => setActivity(r.data)).catch(() => {});
    wasConnected.current = connected.length > 0;
  }, [connected.length]);

  async function create(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const r = await createClaudeConnection({ name: name.trim() || "Claude Desktop", can_write: canWrite });
      setCreated(r.data);
      load();
    } catch (err) {
      setError(err.response?.data?.detail || "সংযোগ তৈরি করা যায়নি");
    } finally {
      setBusy(false);
    }
  }
  async function revoke(c) {
    if (!confirm(`"${c.name}" সংযোগটি বাতিল করবেন? এই টোকেন দিয়ে Claude আর কাজ করতে পারবে না।`)) return;
    await revokeClaudeConnection(c.id).catch(() => {});
    if (created?.id === c.id) setCreated(null);
    load();
  }

  const card = "rounded-2xl border border-[#E4E7EC] bg-white p-5";
  const latest = [...connected].sort((a, b) => String(b.last_connected_at).localeCompare(String(a.last_connected_at)))[0];

  return (
    <div className="mx-auto max-w-3xl space-y-4 px-3 py-3">
      {onBack && <button onClick={onBack} className="back-button">সেটিংসে ফিরে যান</button>}

      <div className={card}>
        <h2 className="text-base font-bold text-[#101828]">Claude AI সংযোগ</h2>
        <p className="mt-1 text-[13px] leading-relaxed text-[#475467]">
          Claude Desktop-কে আপনার অ্যাকাউন্টের সাথে যুক্ত করলে Claude-কে সাধারণ কথায় বলতে পারবেন —
          “আমার আজকের ফলোআপ দেখাও”, “Rahim-এর করণীয় সম্পন্ন করো” — Claude সেটা <b>আপনার অ্যাকাউন্ট হিসেবে</b> করবে।
          আপনার অ্যাকাউন্ট যা দেখতে ও করতে পারে, Claude-ও শুধু ততটুকুই পারবে। কোনো API কী কিনতে হয় না — আপনার Claude সাবস্ক্রিপশনই যথেষ্ট।
        </p>
        {status && !status.allowed && (
          <div className="mt-3 rounded-lg bg-amber-50 px-3 py-2 text-[13px] font-semibold text-amber-800">
            আপনার অ্যাকাউন্টে “Claude AI সংযোগ” অনুমতি নেই। এডমিনকে বলুন রোল অংশ থেকে আপনার রোলে অনুমতিটি দিতে।
          </div>
        )}
      </div>

      {status?.allowed && (
        <>
          {/* connection status — the question "is it connected?" answered at a glance */}
          {connected.length > 0 ? (
            <div className="flex items-start gap-3 rounded-2xl border border-emerald-300 bg-emerald-50 p-4">
              <span className="flex h-10 w-10 flex-shrink-0 items-center justify-center rounded-full bg-emerald-600 text-xl font-bold text-white">✓</span>
              <div>
                <div className="text-[15px] font-bold text-emerald-800">Claude Desktop আপনার অ্যাকাউন্টের সাথে যুক্ত হয়েছে</div>
                <div className="mt-0.5 text-[13px] text-emerald-900">
                  শেষ সংযোগ: <b>{fmt(latest.last_connected_at)}</b> · সংযোগ “{latest.name}”{latest.client_name ? ` · ${latest.client_name}` : ""}
                </div>
                <div className="mt-1 text-[12.5px] text-emerald-900">এখন Claude Desktop-এ নতুন চ্যাট খুলে লিখুন: <b>“quantum-crm দিয়ে whoami চালাও”</b> — Claude আপনার নাম বলবে।</div>
              </div>
            </div>
          ) : waiting ? (
            <div className="flex items-start gap-3 rounded-2xl border border-amber-300 bg-amber-50 p-4">
              <span className="relative mt-1 flex h-3.5 w-3.5 flex-shrink-0">
                <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-amber-400 opacity-75" />
                <span className="relative inline-flex h-3.5 w-3.5 rounded-full bg-amber-500" />
              </span>
              <div>
                <div className="text-[15px] font-bold text-amber-800">Claude Desktop এখনো যুক্ত হয়নি — অপেক্ষা করছি…</div>
                <div className="mt-0.5 text-[13px] text-amber-900">
                  নিচের ধাপ ২–৪ শেষ করে Claude Desktop পুরোপুরি বন্ধ করে আবার খুলুন। যুক্ত হলেই এখানে নিজে থেকে সবুজ ✓ দেখাবে (পেজ রিলোড লাগবে না)।
                </div>
              </div>
            </div>
          ) : null}

          <div className={card}>
            <h3 className="mb-4 text-[15px] font-bold text-[#101828]">যুক্ত করার ধাপ</h3>
            <ol className="space-y-4">
              <Step n="১" title="এখানে একটি সংযোগ তৈরি করুন" done={connections.length > 0}>
                <form onSubmit={create} className="flex flex-wrap items-end gap-3">
                  <label className="min-w-[200px] flex-1">
                    <span className="text-[12px] font-bold text-[#344054]">নাম (কোন কম্পিউটার)</span>
                    <input value={name} onChange={(e) => setName(e.target.value)} maxLength={80}
                      className="mt-1 w-full rounded-lg border border-[#D0D5DD] px-3 py-2 text-sm outline-none focus:border-[#2554C7]" />
                  </label>
                  <button disabled={busy} className="rounded-lg bg-[#2554C7] px-4 py-2 text-sm font-bold text-white disabled:opacity-60">
                    {busy ? "…" : "সংযোগ তৈরি করুন"}
                  </button>
                  <label className="flex w-full items-center gap-2 text-[13px] text-[#344054]">
                    <input type="checkbox" checked={canWrite} onChange={(e) => setCanWrite(e.target.checked)} className="h-4 w-4" />
                    Claude পরিবর্তনও করতে পারবে (করণীয় এসাইন / সম্পন্ন, তারিখ, স্টেজ, AI-কে শেখানো) — টিক না দিলে শুধু দেখতে পারবে
                  </label>
                </form>
                {error && <p className="font-semibold text-[#D92D20]">{error}</p>}
                {created && (
                  <div className="rounded-xl border border-emerald-200 bg-emerald-50/60 p-3">
                    <b className="text-emerald-800">✓ তৈরি হয়েছে।</b> নিচের কনফিগ <b>এখনই কপি করুন</b> — নিরাপত্তার জন্য এটা শুধু একবারই দেখা যায়।
                    হারালে সংযোগটি বাতিল করে নতুন একটি বানান। এটা কাউকে দেবেন না।
                  </div>
                )}
              </Step>

              <Step n="২" title="Claude Desktop-এর কনফিগ ফাইল খুলুন">
                <p>Claude Desktop খুলুন → বাঁ দিকের নিচে আপনার <b>নাম / ছবিতে</b> ক্লিক → <Key>Settings</Key> → বাঁ দিকের তালিকায়
                  <Key>Developer</Key> → <Key>Edit Config</Key>। একটা ফোল্ডার খুলবে — সেখানে <Code>claude_desktop_config.json</Code> ফাইলটি
                  <b> Notepad</b> দিয়ে খুলুন (রাইট ক্লিক → Open with → Notepad)।</p>
                <p className="text-[12.5px]">ফাইলটি সাধারণত এখানে থাকে —
                  claude.ai থেকে ইনস্টল করলে: <Code>%APPDATA%\Claude\claude_desktop_config.json</Code> ·
                  Microsoft Store থেকে ইনস্টল করলে: <Code>%LOCALAPPDATA%\Packages\Claude_…\LocalCache\Roaming\Claude\claude_desktop_config.json</Code> ·
                  Mac: <Code>~/Library/Application Support/Claude/claude_desktop_config.json</Code></p>
                <p className="text-[12.5px]">Claude Desktop না থাকলে <a className="font-semibold text-[#2554C7] underline" href="https://claude.ai/download" target="_blank" rel="noreferrer">claude.ai/download</a> থেকে
                  ইনস্টল করুন। <a className="font-semibold text-[#2554C7] underline" href="https://nodejs.org" target="_blank" rel="noreferrer">Node.js (LTS)</a>-ও ইনস্টল থাকতে হবে।</p>
              </Step>

              <Step n="৩" title="quantum-crm অংশটি ফাইলে বসিয়ে সংরক্ষণ করুন">
                {!created && <p className="rounded-lg bg-[#F9FAFB] px-3 py-2 text-[12.5px]">ধাপ ১-এ সংযোগ তৈরি করলে এখানে আপনার নিজের কনফিগ দেখাবে।</p>}
                <p><b>যদি ফাইলে আগে থেকে <Code>"mcpServers"</Code> থাকে</b> (যেমন অন্য কোনো টুল যোগ করা আছে) —
                  শুধু নিচের <b>quantum-crm অংশ</b>টি কপি করে <Code>"mcpServers": {"{"}</Code>-এর ভেতরে বসান।
                  আগের শেষ সার্ভারের বন্ধনী <Code>{"}"}</Code>-এর পরে একটা <b>কমা ( , )</b> দিতে ভুলবেন না।</p>
                {created && (
                  <div>
                    <div className="flex items-center justify-between"><span className="text-[12px] font-bold text-[#344054]">quantum-crm অংশ</span><Copy text={snippet(created.token)} label="এই অংশ কপি করুন" /></div>
                    <pre className="mt-1 overflow-x-auto rounded-lg bg-[#101828] p-3 text-[11.5px] leading-relaxed text-emerald-100">{snippet(created.token)}</pre>
                  </div>
                )}
                <details className="rounded-lg border border-[#E4E7EC] px-3 py-2 text-[12.5px]">
                  <summary className="cursor-pointer font-semibold text-[#344054]">উদাহরণ: আগে থেকে অন্য সার্ভার থাকলে কেমন দেখাবে</summary>
                  <pre className="mt-2 overflow-x-auto rounded bg-[#F9FAFB] p-2 text-[11.5px] leading-relaxed text-[#344054]">{`{
  "mcpServers": {
    "other-tool": {
      "command": "node",
      "args": ["C:\\\\path\\\\server.js"]
    },                      ← এখানে কমা
    "quantum-crm": {
      "command": "npx",
      "args": ["-y", "mcp-remote", "${mcpUrl()}", "--header", "Authorization:\${QF_AUTH}"],
      "env": { "QF_AUTH": "Bearer qf_claude_…" }
    }
  },
  "preferences": { … আগের মতোই থাকবে … }
}`}</pre>
                </details>
                <p><b>যদি ফাইল ফাঁকা হয় বা <Code>"mcpServers"</Code> না থাকে</b> — পুরো কনফিগ পেস্ট করুন:</p>
                {created && (
                  <div>
                    <div className="flex items-center justify-between"><span className="text-[12px] font-bold text-[#344054]">পুরো কনফিগ</span><Copy text={fullConfig(created.token)} label="পুরো কনফিগ কপি করুন" /></div>
                    <pre className="mt-1 overflow-x-auto rounded-lg bg-[#101828] p-3 text-[11.5px] leading-relaxed text-emerald-100">{fullConfig(created.token)}</pre>
                  </div>
                )}
                <p>তারপর Notepad-এ <Key>Ctrl</Key> + <Key>S</Key> দিয়ে সংরক্ষণ করুন।</p>
              </Step>

              <Step n="৪" title="Claude Desktop পুরোপুরি বন্ধ করে আবার খুলুন" done={connected.length > 0}>
                <p>শুধু উইন্ডোর ✕ চাপলে Claude বন্ধ হয় না। স্ক্রিনের নিচে ডান দিকে, ঘড়ির পাশের <Key>^</Key> চিহ্নে ক্লিক করুন →
                  Claude-এর আইকনে <b>রাইট ক্লিক</b> → <Key>Quit</Key>। তারপর Claude Desktop আবার খুলুন।</p>
                <p>যুক্ত হলে এই পেজের উপরে সবুজ <b>“✓ Claude Desktop আপনার অ্যাকাউন্টের সাথে যুক্ত হয়েছে”</b> দেখাবে।</p>
              </Step>

              <Step n="৫" title="Claude Desktop-এ যাচাই করুন ও কাজ দিন" done={connected.length > 0}>
                <p><b>যাচাই ১:</b> Claude Desktop → <Key>Settings</Key> → <Key>Developer</Key> — তালিকায় <b>quantum-crm</b> পাশে
                  <b> running</b> লেখা থাকবে (failed লেখা থাকলে নিচের “সমস্যা হলে” অংশ দেখুন)।</p>
                <p><b>যাচাই ২:</b> নতুন চ্যাট খুলুন। বার্তা লেখার বক্সের নিচের বাঁ দিকে <Key>+</Key> বা <Key>☰ Search and tools</Key> বোতামে ক্লিক করুন —
                  খোলা তালিকায় <b>quantum-crm</b> থাকবে, পাশের সুইচ চালু রাখুন।</p>
                <p><b>প্রথম বার্তা:</b> লিখুন <b>“quantum-crm দিয়ে whoami চালাও”</b>। Claude অনুমতি চাইলে <Key>Allow</Key> চাপুন — Claude আপনার অ্যাকাউন্টের নাম বলবে।</p>
                <p><b>তারপর যেমন:</b> “আমার বাকি করণীয়গুলো দেখাও” · “01888888888 নম্বরের অতিথির ইতিহাস বলো” ·
                  “করণীয় 6 সম্পন্ন করো — স্টেজ Interested, কল ধরেছে ৫ মিনিট, পরের ফলোআপ 2026-10-08, মন্তব্য: ফি জানাতে হবে”।</p>
              </Step>
            </ol>

            <details className="mt-4 rounded-xl border border-[#E4E7EC] bg-[#F9FAFB] px-4 py-3 text-[13px] text-[#475467]">
              <summary className="cursor-pointer font-bold text-[#101828]">সমস্যা হলে</summary>
              <ul className="mt-2 list-disc space-y-1.5 pl-5">
                <li><b>Developer-এ quantum-crm নেই:</b> ফাইল সংরক্ষণ হয়নি অথবা ভুল ফাইল খোলা হয়েছে — <Key>Edit Config</Key> দিয়েই ফাইল খুলুন।</li>
                <li><b>Claude Desktop খুলতেই ত্রুটি বা সব সার্ভার গায়েব:</b> ফাইলে কমা বা বন্ধনীর ভুল। কমা ঠিক আছে কি না দেখুন, অথবা পুরো ফাইল
                  <a className="mx-1 font-semibold text-[#2554C7] underline" href="https://jsonlint.com" target="_blank" rel="noreferrer">jsonlint.com</a>-এ পেস্ট করে যাচাই করুন।</li>
                <li><b>quantum-crm “failed”:</b> Node.js ইনস্টল আছে কি না দেখুন (কমান্ড প্রম্পটে <Code>node --version</Code>), আর এই অ্যাপ চালু আছে কি না
                  (<Code>{mcpUrl()}</Code>)।</li>
                <li><b>“Claude connection বাতিল অথবা ভুল token”:</b> সংযোগ বাতিল হয়েছে বা টোকেন ভুল কপি হয়েছে — নতুন সংযোগ বানিয়ে কনফিগ আবার বসান।</li>
                <li><b>লগ দেখতে:</b> Claude Desktop → Settings → Developer → quantum-crm → <Key>Open Logs Folder</Key>।</li>
              </ul>
            </details>
            <p className="mt-3 text-[12px] text-[#667085]">
              claude.ai (ব্রাউজার / মোবাইল) থেকে যুক্ত করতে অ্যাপটিকে ইন্টারনেটে HTTPS ঠিকানায় চালু রাখতে হবে। কম্পিউটারে চালানো (localhost) অ্যাপ শুধু সেই কম্পিউটারের Claude Desktop থেকেই যুক্ত হয়।
            </p>
          </div>

          <div className={card} id="claude-code">
            <h3 className="text-sm font-bold text-[#101828]">Claude Code দিয়ে যুক্ত করা</h3>
            <p className="mt-1 text-[13px] leading-relaxed text-[#475467]">
              ধাপ ১-এ সংযোগ তৈরি করুন, তারপর টার্মিনালে নিচের কমান্ডটি একবার চালান। কনফিগ ফাইল বা Node.js লাগে না।
            </p>
            {created ? (
              <div className="mt-2">
                <div className="flex justify-end"><Copy text={codeCommand(created.token)} label="কমান্ড কপি করুন" /></div>
                <pre className="mt-1 overflow-x-auto rounded-lg bg-[#101828] p-3 text-[11.5px] leading-relaxed text-emerald-100">{codeCommand(created.token)}</pre>
              </div>
            ) : (
              <p className="mt-2 rounded-lg bg-[#F9FAFB] px-3 py-2 text-[12.5px] text-[#667085]">সংযোগ তৈরি করলে এখানে আপনার নিজের কমান্ড দেখা যাবে (একবারই)।</p>
            )}
          </div>

          <div className={card} id="claude-teach">
            <h3 className="text-sm font-bold text-[#101828]">Claude দিয়ে অ্যাপের AI-কে শেখানো</h3>
            {status.can_teach ? (
              <ul className="mt-2 list-disc space-y-1.5 pl-5 text-[13px] text-[#475467]">
                <li>“Social Agent কোথায় ভুল করছে দেখো, তারপর ঠিক করার নিয়ম বানাও”</li>
                <li>“সহকারীকে শেখাও: রিপোর্ট সবসময় টেবিলে দেবে”</li>
                <li>“কোর্সের ফি জিজ্ঞেস করলে Social Agent কী বলে, পরীক্ষা করো”</li>
                <li>প্রতিটি বদলের আগে Claude কার্ডের লেখা দেখাবে; আপনি হ্যাঁ বললে তবেই চালু হয়। ফেরাতে বলুন “শেষেরটি ফেরাও”।</li>
                <li>পরিবর্তন করতে ধাপ ১-এ “Claude পরিবর্তনও করতে পারবে”-তে টিক দেওয়া সংযোগ লাগে।</li>
              </ul>
            ) : (
              <p className="mt-2 text-[13px] text-[#667085]">আপনার অ্যাকাউন্টে “AI-কে শেখানো” অনুমতি নেই (রোল → AI অ্যাক্সেস)।</p>
            )}
          </div>

          {/* what Claude can do for this account */}
          <div className={card}>
            <h3 className="text-sm font-bold text-[#101828]">Claude যা করতে পারবে (আপনার অনুমতি অনুযায়ী)</h3>
            <div className="mt-2 grid grid-cols-1 gap-x-6 sm:grid-cols-2">
              {(status.tools || []).map((t) => {
                const blocked = (t.name === "assign_task" || t.name === "list_communicators") ? !status.can_assign
                  : t.name === "change_stage" ? !status.can_edit_guests
                  : /^(ask_|confirm_card|cancel_card)/.test(t.name) ? !status.can_teach : false;
                return (
                  <div key={t.name} className="flex items-baseline justify-between gap-2 border-b border-[#F2F4F7] py-1.5 text-[13px]">
                    <span className={blocked ? "text-[#98A2B3] line-through" : "text-[#101828]"}>{TOOL_BN[t.name] || t.name}</span>
                    <span className="flex-shrink-0 text-[11px] font-semibold text-[#667085]">
                      {blocked ? "আপনার অনুমতি নেই" : t.changes ? "পরিবর্তন" : "দেখা"}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>

          {/* connections */}
          <div className={card}>
            <h3 className="text-sm font-bold text-[#101828]">আপনার সংযোগ</h3>
            {connections.length === 0 ? (
              <p className="mt-2 text-[13px] text-[#98A2B3]">এখনো কোনো সংযোগ নেই — উপরের ধাপ ১ থেকে তৈরি করুন।</p>
            ) : (
              <div className="mt-2 overflow-x-auto border border-[#E4E7EC]">
                <table className="w-full text-left text-[12.5px]">
                  <thead className="bg-[#F9FAFB] text-[11px] font-bold uppercase text-[#667085]">
                    <tr><th className="px-3 py-2">নাম</th><th className="px-3 py-2">অবস্থা</th><th className="px-3 py-2">অনুমতি</th><th className="px-3 py-2">শেষ ব্যবহার</th><th /></tr>
                  </thead>
                  <tbody>
                    {connections.map((c) => (
                      <tr key={c.id} className="border-t border-[#F2F4F7]">
                        <td className="px-3 py-2 font-semibold text-[#101828]">{c.name} <span className="font-mono text-[11px] font-normal text-[#98A2B3]">…{c.token_hint}</span></td>
                        <td className="px-3 py-2">
                          {c.connected
                            ? <span className="font-bold text-emerald-700">✓ যুক্ত{c.client_name ? ` (${c.client_name})` : ""}</span>
                            : <span className="font-semibold text-amber-700">এখনো যুক্ত হয়নি</span>}
                        </td>
                        <td className="px-3 py-2 text-[#475467]">{c.can_write ? "দেখা + পরিবর্তন" : "শুধু দেখা"}</td>
                        <td className="px-3 py-2 text-[#475467]">{c.last_used_at ? fmt(c.last_used_at) : "এখনো নয়"}</td>
                        <td className="px-3 py-2 text-right">
                          <button onClick={() => revoke(c)} className="text-[12px] font-bold text-[#D92D20] hover:underline">বাতিল</button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* audit */}
          <div className={card}>
            <h3 className="text-sm font-bold text-[#101828]">Claude কী বদলেছে</h3>
            {activity.length === 0 ? (
              <p className="mt-2 text-[13px] text-[#98A2B3]">Claude এখনো কিছু বদলায়নি।</p>
            ) : (
              <div className="mt-2 overflow-x-auto border border-[#E4E7EC]">
                <table className="w-full text-left text-[12.5px]">
                  <thead className="bg-[#F9FAFB] text-[11px] font-bold uppercase text-[#667085]">
                    <tr><th className="px-3 py-2">সময়</th><th className="px-3 py-2">কাজ</th><th className="px-3 py-2">বিস্তারিত</th><th className="px-3 py-2">ফল</th></tr>
                  </thead>
                  <tbody>
                    {activity.map((a) => (
                      <tr key={a.id} className="border-t border-[#F2F4F7] align-top">
                        <td className="whitespace-nowrap px-3 py-2 text-[#475467]">{fmt(a.at)}</td>
                        <td className="px-3 py-2 font-semibold text-[#101828]">{TOOL_BN[a.tool] || a.tool}<div className="text-[11px] font-normal text-[#98A2B3]">{a.connection}</div></td>
                        <td className="px-3 py-2 text-[#475467]">{Object.entries(a.input || {}).map(([k, v]) => `${k}: ${v}`).join(" · ")}</td>
                        <td className={`px-3 py-2 font-semibold ${a.ok ? "text-emerald-700" : "text-[#D92D20]"}`} title={a.result || ""}>
                          {a.ok ? "সফল" : `ব্যর্থ — ${String(a.result || "").slice(0, 80)}`}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
