import { useCallback, useEffect, useState } from "react";
import { Link, Navigate } from "react-router-dom";
import {
  getBriefSettings, getHermesModeHistory, getHermesRuns, getMyBrief, saveBriefSettings, getHermesStatus, getHermesSummary, getHermesToolCalls,
  hermesEmergency, makeHermesProposals, newHermesServiceToken, saveHermesSettings, sendHermesFeedback, setHermesMode,
} from "../../../api/hermes.js";
import { useAutosave } from "../../../hooks/useAutosave.js";
import useDraft from "../../../hooks/useDraft.js";
import ReportPart from "./HermesReportPart.jsx";
import { formatDateTime } from "../../../utils/format.js";
import HermesToolsPart from "./HermesToolsPart.jsx";
import { Badge, Btn, Card, Empty, ErrorLine, INPUT, errorText } from "../ui.jsx";
import { Section as Part } from "../social/AiBits.jsx";

/** AI এজেন্ট → Hermes এজেন্ট (Super Admin only). The new agent in ai-agent/ next to the old one:
 *  which agent answers guests (3 modes + emergency button), the connection, drafts / replies with ভালো / ভালো না,
 *  tool calls, the daily report, data analysis and a private test chat. */
const MODE_HELP = {
  legacy: "পুরনো agent উত্তর দেয়, আগের মতো। Hermes কিছু করে না।",
  draft: "পুরনো agent উত্তর দেয়; Hermes staff-এর জন্য draft লেখে (পাঠায় না)।",
  auto: "সহজ প্রশ্নে Hermes, দেরি / অভিযোগ / টাকার কথায় পুরনো agent — কখনো দুটো নয়।",
};
const STATUS_TONE = { sent: "teal", draft: "blue", ok: "teal", fallback: "amber", dropped: "gray", error: "red", refused: "amber", failed: "red" };
const SECTIONS = [["mode", "মোড"], ["tools-switch", "টুল (চালু / বন্ধ)"], ["connect", "সংযোগ"], ["runs", "Draft ও উত্তর"], ["tools", "টুল কলের লগ"], ["report", "রিপোর্ট"],
  ["brief", "সকালের সারাংশ"], ["improve", "উন্নতির প্রস্তাব"]];


export default function HermesAgentPage() {
  const [st, setSt] = useState(null);
  const [error, setError] = useState("");
  const [part, setPart] = useState("mode");
  const load = useCallback(() => getHermesStatus().then(({ data }) => setSt(data)).catch((e) => setError(errorText(e))), []);
  useEffect(() => { load(); }, [load]);
  if (!st) return <div className="py-10 text-center text-sm text-[#667085]">{error || "লোড হচ্ছে…"}</div>;
  return (
    <div className="space-y-3">
      <EmergencyBar st={st} onChange={setSt} />
      {/* bishleshon + guest test now live in the internal chat's Hermes profile */}
      <Link to="/admin/chat?with=hermes"
        className="flex items-center gap-2 rounded-lg border border-[#D1E0FF] bg-[#F5F8FF] px-3 py-2 text-xs text-[#1D3FA8] hover:border-[#84ADFF]">
        <i className="ti ti-message-chatbot text-base" aria-hidden="true" />
        <span className="min-w-0 flex-1">ডেটা বিশ্লেষণ ও অতিথি হয়ে পরীক্ষা এখন <b>চ্যাট → Hermes</b>-এ — <b>/</b> লিখে কমান্ড (/report, /test …)</span>
        <i className="ti ti-arrow-right" aria-hidden="true" />
      </Link>
      <div className="max-w-full overflow-x-auto">
        <div className="inline-flex rounded-lg bg-[#F2F4F7] p-0.5" role="tablist">
          {SECTIONS.map(([key, label]) => (
            <button key={key} type="button" role="tab" aria-selected={part === key} onClick={() => setPart(key)}
              className={`whitespace-nowrap rounded-md px-3 py-1.5 text-xs font-bold ${part === key ? "bg-white text-[#1D3FA8] shadow-sm" : "text-[#475467] hover:text-[#101828]"}`}>{label}</button>
          ))}
        </div>
      </div>
      {part === "mode" && <ModePart st={st} onChange={setSt} />}
      {part === "tools-switch" && <HermesToolsPart />}
      {part === "connect" && <ConnectPart st={st} onChange={setSt} />}
      {part === "runs" && <RunsPart />}
      {part === "tools" && <ToolsPart />}
      {part === "report" && <ReportPart st={st} onChange={setSt} />}
      {part === "brief" && <BriefPart />}
      {part === "improve" && <ImprovePart />}
    </div>
  );
}

function EmergencyBar({ st, onChange }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  async function back() {
    setBusy(true); setErr("");
    try { onChange((await hermesEmergency("জরুরি বোতাম")).data); } catch (e) { setErr(errorText(e)); } finally { setBusy(false); }
  }
  const legacy = st.mode === "legacy";
  return (
    <Card className={`flex flex-wrap items-center gap-3 px-4 py-3 ${legacy ? "" : "border-[#FDA29B]"}`}>
      <span className={`flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-lg ${legacy ? "bg-[#ECFDF3] text-[#067647]" : "bg-[#FFFAEB] text-[#B54708]"}`}>
        <i className={`ti ${legacy ? "ti-shield-check" : "ti-sparkles"} text-lg`} aria-hidden="true" />
      </span>
      <div className="min-w-0 flex-1">
        <p className="text-sm font-bold text-[#101828]">এখন উত্তর দিচ্ছে: {st.mode_label}</p>
        <p className="truncate text-xs text-[#667085]">{MODE_HELP[st.mode]}</p>
      </div>
      {!legacy && <Btn variant="danger" className="h-8" disabled={busy} onClick={back}><i className="ti ti-arrow-back-up" aria-hidden="true" />জরুরি: পুরনো agent-এ ফিরুন</Btn>}
      {err && <ErrorLine>{err}</ErrorLine>}
    </Card>
  );
}

function ModePart({ st, onChange }) {
  const [mode, setMode] = useState(st.mode);
  const [reason, setReason, reasonDraft] = useDraft("hermes:mode-reason", "");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [hist, setHist] = useState([]);
  const loadHist = () => getHermesModeHistory().then(({ data }) => setHist(data)).catch(() => {});
  useEffect(() => { loadHist(); }, []);
  const notReady = mode !== "legacy" && !st.has_api_key;
  async function save() {
    setBusy(true); setErr("");
    try { onChange((await setHermesMode(mode, reason)).data); setReason(""); reasonDraft.clear(); loadHist(); } catch (e) { setErr(errorText(e)); } finally { setBusy(false); }
  }
  return (
    <Part title="কে অতিথিকে উত্তর দেবে">
      <div className="space-y-2">
        {Object.entries(st.modes).map(([key, label]) => (
          <label key={key} className={`flex cursor-pointer gap-2.5 rounded-lg border px-3 py-2.5 ${mode === key ? "border-[#2554C7] bg-[#EEF4FF]" : "border-[#EAECF0] hover:bg-[#F9FAFB]"}`}>
            <input type="radio" name="hermes-mode" checked={mode === key} onChange={() => setMode(key)} />
            <span><span className="block text-sm font-bold text-[#101828]">{label}{key === "legacy" && " (ডিফল্ট)"}</span>
              <span className="block text-xs text-[#667085]">{MODE_HELP[key]}</span></span>
          </label>
        ))}
      </div>
      {notReady && <p className="text-xs font-semibold text-[#B54708]">আগে "সংযোগ"-এ Hermes API key দিন।</p>}
      <div className="flex items-center gap-2">
        <input className={`${INPUT} h-8 py-1`} placeholder="কারণ (ইতিহাসে থাকবে)" value={reason} onChange={(e) => setReason(e.target.value)} />
        <Btn className="h-8 flex-shrink-0" disabled={busy || mode === st.mode} onClick={save} title="অতিথিরা কার উত্তর পাবেন তা বদলায় — তাই নিজে চাপতে হয়">মোড বদলান</Btn>
      </div>
      <ErrorLine>{err}</ErrorLine>
      <h3 className="border-t border-[#F2F4F7] pt-3 text-xs font-bold text-[#344054]">ইতিহাস</h3>
      {hist.length === 0 ? <Empty>এখনো কোনো বদল হয়নি।</Empty> : (
        <ul className="divide-y divide-[#EAECF0] text-xs">
          {hist.map((h) => (
            <li key={h.id} className="flex flex-wrap gap-2 py-2">
              <span className="text-[#667085]">{formatDateTime(h.at)}</span>
              <span className="font-bold">{st.modes[h.old] || h.old} → {st.modes[h.new] || h.new}</span>
              {h.emergency && <Badge tone="red">জরুরি</Badge>}
              <span>{h.by}</span><span className="text-[#667085]">{h.reason}</span>
            </li>
          ))}
        </ul>
      )}
    </Part>
  );
}

function ConnectPart({ st, onChange }) {
  const [form, setForm, draft] = useDraft("hermes:connect", { hermes_url: st.hermes_url, timeout_seconds: st.timeout_seconds,
    key_id: st.key_id || "", daily_tokens: st.limits.daily_tokens, stop_at_limit: st.limits.stop_at_limit });
  const [apiKey, setApiKey] = useState("");
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const valid = /^https?:\/\/[A-Za-z0-9._-]+(:\d+)?\/?$/.test(String(form.hermes_url || "").trim());
  const saveForm = useCallback(async (data) => {
    setErr("");
    const { daily_tokens, stop_at_limit, ...rest } = data;
    try {
      // the model comes from the chosen key (the old free-text model name is cleared)
      const res = await saveHermesSettings({ ...rest, model: "", timeout_seconds: Number(data.timeout_seconds) || 20,
        limits: { daily_tokens: Number(daily_tokens) || 0, stop_at_limit } });
      onChange(res.data);
      draft.clear();
      return data;
    } catch (e) { setErr(errorText(e)); throw e; }
  }, [onChange, draft]);
  const { isSaving, isSaved } = useAutosave(form, saveForm, 800, valid);
  async function saveKey() {
    if (!apiKey.trim()) return;
    setBusy("key"); setErr("");
    try { onChange((await saveHermesSettings({ api_key: apiKey.trim() })).data); setApiKey(""); } catch (e) { setErr(errorText(e)); } finally { setBusy(""); }
  }
  const saved = isSaving || busy === "key" ? <span className="text-xs text-[#667085]">সংরক্ষণ হচ্ছে…</span>
    : isSaved ? <span className="text-xs font-semibold text-[#067647]">✓ সংরক্ষিত</span> : null;
  async function makeToken() {
    if (st.has_service_token && !window.confirm("নতুন টোকেন বানালে পুরনোটা আর কাজ করবে না। root .env.config-এ নতুনটা বসাতে হবে। চালিয়ে যাবেন?")) return;
    setBusy("token"); setErr("");
    try { setToken((await newHermesServiceToken()).data.token); onChange({ ...st, has_service_token: true }); } catch (e) { setErr(errorText(e)); } finally { setBusy(""); }
  }
  const usage = st.usage_today;
  return (
    <div className="space-y-3">
      <Part title="মডেল" hint="এই app-এর AI key দিয়েই চলে। বদলালেই সংরক্ষণ হয়।" actions={saved}>
        <div className="flex flex-wrap gap-2 text-xs">
          <Badge tone={st.main_key_ready ? "teal" : "red"}>{st.main_key_ready ? `এখন চলছে: ${st.main_provider} · ${st.model || st.main_model}` : "কোনো AI key চালু নেই"}</Badge>
          {st.backup_keys > 0 && <Badge tone="blue">backup key {st.backup_keys}টা</Badge>}
          {usage && <Badge tone="gray">আজ: {usage.calls} call · {usage.input_tokens + usage.output_tokens} token{usage.failed ? ` · ব্যর্থ ${usage.failed}` : ""}</Badge>}
        </div>
        <label className="block text-xs font-bold text-[#344054]">
          <span className="flex items-center justify-between gap-2">কোন মডেল দিয়ে চলবে
            <Link to="/admin/settings?open=ai-model" className="font-semibold text-[#2554C7] hover:underline">API কী যোগ / বদলান</Link>
          </span>
          <select className={`${INPUT} mt-1`} value={form.key_id} onChange={(e) => setForm({ ...form, key_id: e.target.value })}>
            <option value="">প্রধান কী (তালিকার প্রথম চালু কী)</option>
            {(st.keys || []).map((k) => (
              <option key={k.id} value={k.id} disabled={!k.enabled}>
                {[k.name || "নামহীন", k.provider, k.model].filter(Boolean).join(" · ")}{k.is_main ? " — প্রধান" : ""}{k.enabled ? "" : " (বন্ধ)"}
              </option>
            ))}
          </select>
          {!(st.keys || []).length && <span className="mt-1 block font-normal text-[#B54708]">API কী-এর তালিকা খালি — সেটিংস → AI মডেল ও API কী-তে যোগ করুন।</span>}
        </label>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="text-xs font-bold text-[#344054]">দৈনিক token সীমা <span className="font-normal text-[#667085]">(0 = নেই · আজ {st.tokens_today})</span>
            <input type="number" min="0" className={`${INPUT} mt-1`} value={form.daily_tokens} onChange={(e) => setForm({ ...form, daily_tokens: e.target.value })} />
          </label>
          <label className="flex items-center gap-2 self-end text-xs font-bold text-[#344054]">
            <input type="checkbox" checked={form.stop_at_limit} onChange={(e) => setForm({ ...form, stop_at_limit: e.target.checked })} />
            <span title="অতিথি তখন পুরনো agent থেকে উত্তর পাবেন; প্রথম রিপোর্ট-প্রাপক দিনে একবার ইমেইল পান">সীমা পেরোলে আজ আর model ডাকবে না</span>
          </label>
        </div>
      </Part>
      <Part title="Hermes-এর সাথে সংযোগ" hint="root .env.config-এ লাগে: QF_SERVICE_TOKEN ও API_SERVER_KEY।" actions={(
        <>
          <Btn variant="outline" className="h-8" disabled={busy === "token"} onClick={makeToken}><i className="ti ti-key" aria-hidden="true" />{st.has_service_token ? "নতুন টোকেন" : "সংযোগ টোকেন বানান"}</Btn>
          {saved}
        </>
      )}>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="text-xs font-bold text-[#344054]">Hermes-এর ঠিকানা
            <input className={`${INPUT} mt-1`} value={form.hermes_url} onChange={(e) => setForm({ ...form, hermes_url: e.target.value })} />
            {!valid && <span className="mt-1 block font-normal text-[#B42318]">এমন হবে: http://hermes:8642 (ঠিক না হলে সংরক্ষণ হয় না, খসড়া থাকে)</span>}
          </label>
          <label className="text-xs font-bold text-[#344054]">স্বয়ংক্রিয় মোডে অপেক্ষা (সেকেন্ড, ৫–৬০)
            <input type="number" min="5" max="60" className={`${INPUT} mt-1`} value={form.timeout_seconds} onChange={(e) => setForm({ ...form, timeout_seconds: e.target.value })} />
          </label>
          <label className="text-xs font-bold text-[#344054] sm:col-span-2">Hermes API key (API_SERVER_KEY) {st.has_api_key && <Badge tone="teal">দেওয়া আছে</Badge>}
            <input type="password" autoComplete="new-password" className={`${INPUT} mt-1`} value={apiKey}
              placeholder={st.has_api_key ? "বদলাতে চাইলে নতুনটা লিখুন (ঘর ছাড়লে / Enter চাপলে সংরক্ষণ)" : "ঘর ছাড়লে / Enter চাপলে সংরক্ষণ"}
              onChange={(e) => setApiKey(e.target.value)} onBlur={saveKey} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); saveKey(); } }} />
          </label>
        </div>
        <ErrorLine>{err}</ErrorLine>
        {token && (
          <div className="rounded-lg border border-[#FEC84B] bg-[#FFFAEB] p-3 text-xs">
            <p className="font-bold text-[#B54708]">এই টোকেন শুধু একবার দেখানো হচ্ছে। root .env.config-এ লিখুন:</p>
            <code className="mt-1 block break-all font-mono text-[#101828]">QF_SERVICE_TOKEN={token}</code>
          </div>
        )}
      </Part>
    </div>
  );
}

function RunsPart() {
  const [kind, setKind] = useState("");
  const [rows, setRows] = useState(null);
  const [sum, setSum] = useState(null);
  const load = useCallback(() => {
    getHermesRuns({ kind, limit: 100 }).then(({ data }) => setRows(data)).catch(() => setRows([]));
    getHermesSummary(7).then(({ data }) => setSum(data)).catch(() => {});
  }, [kind]);
  useEffect(() => { load(); }, [load]);
  async function rate(id, good) {
    const note = good ? "" : (window.prompt("কী ভুল ছিল? (ঐচ্ছিক — প্রশ্নটি 'উত্তর জানে না এমন প্রশ্ন'-এ যাবে, সেখানে সঠিক উত্তর শেখান)") ?? null);
    if (note === null) return;
    await sendHermesFeedback(id, good, note);
    load();
  }
  return (
    <Part title="Draft ও উত্তর" hint="'ভালো না' প্রশ্ন যায় উত্তর বাকি প্রশ্নের তালিকায়।" actions={(
        <select aria-label="ধরন" className={`${INPUT} h-8 w-auto py-0 text-xs`} value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="">সব</option><option value="draft">শুধু draft</option><option value="auto">স্বয়ংক্রিয় উত্তর</option>
          <option value="analysis">বিশ্লেষণ</option><option value="command">Telegram / Messenger কমান্ড</option><option value="eval">পরীক্ষা</option>
        </select>
      )}>
      {sum && (
        <div className="flex flex-wrap gap-1.5 text-xs">
          <Badge tone="gray">গত ৭ দিন</Badge>
          {Object.entries(sum.runs).map(([k, v]) => <Badge key={k} tone={STATUS_TONE[k] || "gray"}>{k}: {v}</Badge>)}
          <Badge tone="teal">ভালো {sum.feedback.good}</Badge><Badge tone="red">ভালো না {sum.feedback.bad}</Badge>
        </div>
      )}
      {rows === null ? <p className="text-xs text-[#667085]">লোড হচ্ছে…</p> : rows.length === 0 ? <Empty>এখনো কিছু নেই।</Empty> : (
        <ul className="divide-y divide-[#EAECF0] overflow-hidden rounded-lg border border-[#E4E7EC]">
          {rows.map((r) => (
            <li key={r.id} className="px-3 py-2.5 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone={STATUS_TONE[r.status] || "gray"}>{r.kind} · {r.status}</Badge>
                <span className="text-[#667085]">{formatDateTime(r.at)} · {r.latency_ms} ms</span>
                {r.contact_id && <a className="font-semibold text-[#2554C7] hover:underline" href={`/admin/social?c=${r.contact_id}`}>কথোপকথন</a>}
                <span className="ml-auto flex gap-1">
                  <Btn variant={r.feedback === "good" ? "teal" : "outline"} className="h-7 py-0" onClick={() => rate(r.id, true)}><i className="ti ti-thumb-up" aria-hidden="true" />ভালো</Btn>
                  <Btn variant={r.feedback === "bad" ? "danger" : "outline"} className="h-7 py-0" onClick={() => rate(r.id, false)}><i className="ti ti-thumb-down" aria-hidden="true" />ভালো না</Btn>
                </span>
              </div>
              <p className="mt-1.5 text-[#344054]"><b>প্রশ্ন:</b> {r.question}</p>
              {r.reply && <p className="mt-1 whitespace-pre-wrap text-[#101828]"><b>Hermes:</b> {r.reply}</p>}
              {r.error && <p className="mt-1 text-[#B54708]">{r.error}</p>}
              {r.feedback_note && <p className="mt-1 text-[#667085]">মন্তব্য: {r.feedback_note}</p>}
            </li>
          ))}
        </ul>
      )}
    </Part>
  );
}

function ToolsPart() {
  const [rows, setRows] = useState(null);
  const [sum, setSum] = useState(null);
  useEffect(() => {
    getHermesToolCalls().then(({ data }) => setRows(data)).catch(() => setRows([]));
    getHermesSummary(7).then(({ data }) => setSum(data)).catch(() => {});
  }, []);
  return (
    <Part title="টুল কল">
      {sum && sum.never_used.length > 0 && <p className="text-xs text-[#667085]">গত ৭ দিনে চলেনি: {sum.never_used.join(", ")}</p>}
      {rows === null ? <p className="text-xs text-[#667085]">লোড হচ্ছে…</p> : rows.length === 0 ? <Empty>এখনো কোনো tool ডাকা হয়নি।</Empty> : (
        <div className="overflow-x-auto rounded-lg border border-[#E4E7EC]">
          <table className="w-full text-left text-xs">
            <thead className="bg-[#F9FAFB] text-[#667085]"><tr><th className="px-3 py-2">সময়</th><th className="pr-2">টুল</th><th className="pr-2">কার জন্য</th><th className="pr-2">ফল</th><th className="pr-2">row</th><th className="pr-2">ms</th><th className="pr-3">আর্গুমেন্ট</th></tr></thead>
            <tbody className="divide-y divide-[#EAECF0]">
              {rows.map((r) => (
                <tr key={r.id} className="hover:bg-[#F9FAFB]">
                  <td className="whitespace-nowrap px-3 py-1.5">{formatDateTime(r.at)}</td><td className="pr-2 font-bold">{r.tool}</td><td className="pr-2">{r.actor}</td>
                  <td className="pr-2"><Badge tone={STATUS_TONE[r.status] || "gray"}>{r.status}</Badge> {r.detail}</td><td className="pr-2">{r.rows}</td><td className="pr-2">{r.ms}</td>
                  <td className="max-w-[16rem] truncate font-mono text-[11px]" title={JSON.stringify(r.args)}>{JSON.stringify(r.args)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Part>
  );
}

/** Hermes সকালের সারাংশ: once a day every staff member with work gets a short summary (bell + Hermes chat). */
function BriefPart() {
  const [cfg, setCfg] = useState(null);
  const [mine, setMine] = useState("");
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [saved, setSaved] = useState(false);
  useEffect(() => { getBriefSettings().then(({ data }) => setCfg(data)).catch((e) => setErr(errorText(e))); }, []);
  async function save(next) {
    setBusy("save"); setErr(""); setSaved(false);
    try { const { data } = await saveBriefSettings(next); setCfg(data); setSaved(true); } catch (e) { setErr(errorText(e)); } finally { setBusy(""); }
  }
  async function preview() {
    setBusy("preview"); setErr("");
    try { const { data } = await getMyBrief(); setMine(data.text); } catch (e) { setErr(errorText(e)); } finally { setBusy(""); }
  }
  if (!cfg) return <p className="text-xs text-[#667085]">{err || "লোড হচ্ছে…"}</p>;
  return (
    <Part title="সকালের সারাংশ" hint="প্রতিদিন নির্দিষ্ট সময়ের পর একবার — যার কাজ আছে তাকে বেলে ও চ্যাট → Hermes-এ। অতিথিদের কিছু যায় না।">
      <div className="space-y-3 text-xs text-[#344054]">
        <label className="flex items-center gap-2 font-semibold">
          <input type="checkbox" checked={cfg.enabled} disabled={Boolean(busy)} onChange={(e) => save({ enabled: e.target.checked })} />
          চালু (সবার জন্য)
        </label>
        <div className="flex flex-wrap items-end gap-3">
          <label className="block">সময় (বাংলাদেশ)
            <input type="time" value={cfg.time} onChange={(e) => setCfg({ ...cfg, time: e.target.value })} className={`${INPUT} mt-1 w-32`} />
          </label>
          <label className="block">কত ঘণ্টা উত্তর না পেলে "অপেক্ষায়"
            <input type="number" min={1} max={168} value={cfg.waiting_hours}
              onChange={(e) => setCfg({ ...cfg, waiting_hours: e.target.value })} className={`${INPUT} mt-1 w-24`} />
          </label>
          <Btn className="h-9" disabled={Boolean(busy)} onClick={() => save({ time: cfg.time, waiting_hours: Number(cfg.waiting_hours) })}>
            {busy === "save" ? "সেভ হচ্ছে…" : "সেভ"}
          </Btn>
          {saved && <span className="text-[#067647]">সেভ হয়েছে</span>}
        </div>
        <p className="text-[#667085]">এতে থাকে: সময় পেরোনো ও আজকের করণীয়, আজকের রিমাইন্ডার, উত্তরের অপেক্ষায় থাকা ইনবক্সের অতিথি (নিজের; এডমিনদের জন্য দায়িত্বহীনও), এডমিনদের জন্য টিমের সময় পেরোনো করণীয়। যে কেউ যেকোনো সময় চ্যাটে <b>/brief</b> লিখে দেখতে পারেন।</p>
        <Btn className="h-8" disabled={Boolean(busy)} onClick={preview}>{busy === "preview" ? "তৈরি হচ্ছে…" : "আমার আজকের সারাংশ দেখুন"}</Btn>
        {mine && <p className="whitespace-pre-wrap rounded-lg border border-[#E4E7EC] bg-white p-3 text-[#101828]">{mine}</p>}
        <ErrorLine>{err}</ErrorLine>
      </div>
    </Part>
  );
}

function ImprovePart() {
  const [rows, setRows] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const load = () => getHermesRuns({ kind: "proposal", limit: 20 }).then(({ data }) => setRows(data)).catch(() => setRows([]));
  useEffect(() => { load(); }, []);
  async function make() {
    setBusy(true); setErr("");
    try { await makeHermesProposals(); load(); } catch (e) { setErr(errorText(e)); } finally { setBusy(false); }
  }
  return (
    <Part title="উন্নতির প্রস্তাব" hint="গত ১৪ দিনের ভুল পড়ে লেখে; নিজে কিছু বদলায় না।" actions={(
        <Btn className="h-8" disabled={busy} onClick={make}><i className={`ti ${busy ? "ti-loader-2 animate-spin" : "ti-wand"}`} aria-hidden="true" />{busy ? "Hermes পড়ছে…" : "নতুন প্রস্তাব"}</Btn>
      )}>
      <ErrorLine>{err}</ErrorLine>
      {rows === null ? <p className="text-xs text-[#667085]">লোড হচ্ছে…</p> : rows.length === 0 ? <Empty>এখনো কোনো প্রস্তাব নেই।</Empty> : (
        <ul className="divide-y divide-[#EAECF0] overflow-hidden rounded-lg border border-[#E4E7EC]">
          {rows.map((r) => (
            <li key={r.id} className="px-3 py-2.5 text-xs">
              <p className="text-[#667085]">{formatDateTime(r.at)}</p>
              <p className="mt-1 whitespace-pre-wrap text-[#101828]">{r.reply || r.error}</p>
            </li>
          ))}
        </ul>
      )}
    </Part>
  );
}

/** Old address of the analysis box: it now lives in the internal chat (Hermes profile). */
export function AnalysisPart() {
  return <Navigate to="/admin/chat?with=hermes" replace />;
}
