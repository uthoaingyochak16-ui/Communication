import { useCallback, useEffect, useState } from "react";
import { createApiKey, deleteApiKey, listAiTargets, listApiKeyScopes, listApiKeys, revokeApiKey, updateApiKey } from "../../../api/guest.js";
import AiAccessEditor from "./AiAccessEditor.jsx";
import { Badge, Btn, Card, ErrorLine, INPUT, errorText } from "../ui.jsx";
import { useRealtimeRefresh } from "../../../realtime/RealtimeContext.jsx";
import { formatDateTime } from "../../../utils/format.js";

function fmt(value) {
  if (!value) return "—";
  // server times are Dhaka local (no zone) — read them as local time
  try { return formatDateTime(value); } catch { return value; }
}

function CopyButton({ text, label = "কপি" }) {
  const [done, setDone] = useState(false);
  return (
    <Btn
      variant="outline"
      onClick={async () => {
        try { await navigator.clipboard.writeText(text); setDone(true); setTimeout(() => setDone(false), 1500); } catch { /* select manually */ }
      }}
    >
      {done ? "✓ কপি হয়েছে" : label}
    </Btn>
  );
}

export default function PartnerApiSection({ onBack }) {
  const [scopes, setScopes] = useState([]);
  const [keys, setKeys] = useState([]);
  const [error, setError] = useState("");
  const [form, setForm] = useState({ name: "", partner: "", scopes: ["events:read"], expires_in_days: "" });
  const [busy, setBusy] = useState(false);
  const [newKey, setNewKey] = useState(null);
  const [aiMeta, setAiMeta] = useState(null);
  const [aiRule, setAiRule] = useState({});
  const [editAi, setEditAi] = useState(null); // {id, rule} of a key whose AI-section rule is being changed
  const needAiMeta = form.scopes.includes("ai_section") || editAi;
  useEffect(() => { if (needAiMeta && !aiMeta) listAiTargets().then(({ data }) => setAiMeta(data)).catch((err) => setError(errorText(err))); }, [needAiMeta, aiMeta]);

  const origin = typeof window !== "undefined" ? window.location.origin : "";
  const load = useCallback(async () => {
    try {
      const [s, k] = await Promise.all([listApiKeyScopes(), listApiKeys()]);
      setScopes(s.data);
      setKeys(k.data);
      setError("");
    } catch (err) {
      setError(errorText(err, "পার্টনার API-এর তথ্য লোড করা যায়নি।"));
    }
  }, []);
  useEffect(() => { load(); }, [load]);
  useRealtimeRefresh(["api_keys"], load);

  async function create(e) {
    e.preventDefault();
    if (!form.name.trim() || form.scopes.length === 0) { setError("নাম ও অন্তত একটি অ্যাক্সেস দিন।"); return; }
    setBusy(true);
    try {
      const res = await createApiKey({
        name: form.name.trim(),
        partner: form.partner.trim(),
        scopes: form.scopes,
        expires_in_days: form.expires_in_days ? Number(form.expires_in_days) : null,
        ai_access: form.scopes.includes("ai_section") ? aiRule : null,
      });
      setAiRule({});
      setNewKey(res.data);
      setForm({ name: "", partner: "", scopes: ["events:read"], expires_in_days: "" });
      await load();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  async function saveAiRule() {
    try {
      const scopesNow = keys.find((k) => k.id === editAi.id)?.scopes || [];
      await updateApiKey(editAi.id, { ai_access: editAi.rule, scopes: scopesNow.includes("ai_section") ? scopesNow : [...scopesNow, "ai_section"] });
      setEditAi(null);
      await load();
    } catch (err) {
      setError(errorText(err));
    }
  }

  async function toggleScope(key, scope) {
    if (scope === "ai_section" && !key.scopes.includes(scope)) { setEditAi({ id: key.id, rule: key.ai_access || {} }); return; }
    const next = key.scopes.includes(scope) ? key.scopes.filter((s) => s !== scope) : [...key.scopes, scope];
    if (next.length === 0) { setError("অন্তত একটি অ্যাক্সেস রাখতে হবে — বন্ধ করতে চাইলে বাতিল করুন।"); return; }
    try {
      await updateApiKey(key.id, { scopes: next }); // saved immediately
      await load();
    } catch (err) {
      setError(errorText(err));
    }
  }

  const mcpConfig = JSON.stringify({
    mcpServers: {
      "quantum-foundation": {
        type: "http",
        url: `${origin}/api/mcp`,
        headers: { Authorization: "Bearer <YOUR_API_KEY>" },
      },
    },
  }, null, 2);

  return (
    <main className="mx-auto max-w-4xl space-y-3 px-1 py-1 sm:px-3 sm:py-3">
      {onBack && <button onClick={onBack} className="back-button">সেটিংসে ফিরে যান</button>}
      <div>
        <p className="mt-1 text-xs text-[#667085]">
          টেস্টিং বা অন্য সফটওয়্যারের জন্য সীমিত database data API access দিন। প্রতিটি key-তে শুধু বাছাই করা scope থাকবে, মেয়াদ দেওয়া যাবে এবং যেকোনো সময় বন্ধ (বাতিল) করা যাবে। Raw database password কখনও দেওয়া হয় না।
        </p>
      </div>
      <ErrorLine>{error}</ErrorLine>

      {newKey && (
        <Card className="border-[#ABEFC6] bg-[#ECFDF3] p-4">
          <div className="text-sm font-black text-[#027A48]">নতুন কী তৈরি হয়েছে — এখনই কপি করে পার্টনারকে দিন</div>
          <p className="mt-1 text-xs text-[#067647]">নিরাপত্তার জন্য এই কী আর কখনো দেখানো হবে না।</p>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <code className="min-w-0 flex-1 break-all rounded-lg bg-white px-3 py-2 font-mono text-xs text-[#101828]">{newKey.key}</code>
            <CopyButton text={newKey.key} />
            <Btn variant="outline" onClick={() => setNewKey(null)}>ঠিক আছে</Btn>
          </div>
        </Card>
      )}

      <Card className="p-4">
        <h2 className="text-sm font-black text-[#101828]">নতুন API কী</h2>
        <form onSubmit={create} className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3">
          <label className="text-xs font-bold text-[#344054]">কী-এর নাম *
            <input className={`${INPUT} mt-1`} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="যেমন: ওয়েবসাইট সিঙ্ক" maxLength={80} />
          </label>
          <label className="text-xs font-bold text-[#344054]">পার্টনার
            <input className={`${INPUT} mt-1`} value={form.partner} onChange={(e) => setForm({ ...form, partner: e.target.value })} placeholder="প্রতিষ্ঠানের নাম" maxLength={120} />
          </label>
          <label className="text-xs font-bold text-[#344054]">মেয়াদ (দিন)
            <input type="number" min="1" max="3650" className={`${INPUT} mt-1`} value={form.expires_in_days} onChange={(e) => setForm({ ...form, expires_in_days: e.target.value })} placeholder="খালি = মেয়াদ নেই" />
          </label>
          <fieldset className="sm:col-span-3">
            <legend className="mb-1.5 text-xs font-bold text-[#344054]">অ্যাক্সেস (scope) *</legend>
            <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
              {scopes.map((s) => (
                <label key={s.key} className="flex items-start gap-2 rounded-lg border border-[#E4E7EC] p-2 text-xs hover:border-[#84ADFF]">
                  <input
                    type="checkbox"
                    className="mt-0.5"
                    checked={form.scopes.includes(s.key)}
                    onChange={() => setForm((f) => ({ ...f, scopes: f.scopes.includes(s.key) ? f.scopes.filter((x) => x !== s.key) : [...f.scopes, s.key] }))}
                  />
                  <span><b className="text-[#101828]">{s.label}</b> <code className="text-[10px] text-[#667085]">{s.key}</code><br /><span className="text-[#667085]">{s.description}</span></span>
                </label>
              ))}
            </div>
          </fieldset>
          {form.scopes.includes("ai_section") && (
            <fieldset className="sm:col-span-3">
              <legend className="mb-1.5 text-xs font-bold text-[#344054]">AI সেকশনে কী কী করতে পারবে *</legend>
              <AiAccessEditor value={aiRule} onChange={setAiRule} meta={aiMeta} />
            </fieldset>
          )}
          <div className="sm:col-span-3">
            <Btn type="submit" disabled={busy}>{busy ? "তৈরি হচ্ছে…" : "কী তৈরি করুন"}</Btn>
          </div>
        </form>
      </Card>

      <Card className="overflow-hidden">
        <div className="border-b border-[#F2F4F7] px-4 py-2.5 text-sm font-black text-[#101828]">API কী ({keys.length})</div>
        {keys.length === 0 ? (
          <p className="px-4 py-6 text-center text-xs text-[#98A2B3]">এখনো কোনো কী নেই।</p>
        ) : (
          <ul className="divide-y divide-[#F2F4F7]">
            {keys.map((k) => (
              <li key={k.id} className="px-4 py-3">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-bold text-[#101828]">{k.name}</span>
                  {k.partner && <span className="text-xs text-[#667085]">· {k.partner}</span>}
                  <Badge tone={k.state === "active" ? "teal" : k.state === "expired" ? "amber" : "red"}>{k.state === "active" ? "সক্রিয়" : k.state === "expired" ? "মেয়াদোত্তীর্ণ" : "বাতিল"}</Badge>
                  <code className="text-[11px] text-[#667085]">{k.prefix}…</code>
                  <div className="ml-auto flex gap-1.5">
                    {k.state === "active" && (
                      <Btn variant="outline" onClick={async () => { if (confirm(`"${k.name}" কী বন্ধ করবেন? পার্টনার আর অ্যাক্সেস পাবে না।`)) { await revokeApiKey(k.id); load(); } }}>বাতিল করুন</Btn>
                    )}
                    <Btn variant="danger" onClick={async () => { if (confirm(`"${k.name}" কী স্থায়ীভাবে মুছবেন?`)) { await deleteApiKey(k.id); load(); } }}>মুছুন</Btn>
                  </div>
                </div>
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  {scopes.map((s) => (
                    <button
                      key={s.key}
                      type="button"
                      disabled={k.state !== "active"}
                      onClick={() => toggleScope(k, s.key)}
                      title={k.scopes.includes(s.key) ? "ক্লিক করে অ্যাক্সেস সরান" : "ক্লিক করে অ্যাক্সেস দিন"}
                      className={`rounded-full border px-2 py-0.5 text-[11px] font-semibold disabled:opacity-60 ${k.scopes.includes(s.key) ? "border-[#2554C7] bg-[#EEF4FF] text-[#2554C7]" : "border-[#E4E7EC] text-[#98A2B3] line-through"}`}
                    >
                      {s.key}
                    </button>
                  ))}
                </div>
                {(k.scopes.includes("ai_section") || editAi?.id === k.id) && (
                  <div className="mt-2 rounded-lg border border-[#E4E7EC] bg-[#F9FAFB] p-2 text-[11px] text-[#344054]">
                    <div className="flex flex-wrap items-center gap-2">
                      <b className="text-[#101828]">AI সেকশনের নিয়ম</b>
                      {editAi?.id !== k.id && k.state === "active" && (
                        <button type="button" className="ml-auto font-bold text-[#2554C7]" onClick={() => setEditAi({ id: k.id, rule: k.ai_access || {} })}>
                          <i className="ti ti-pencil" aria-hidden="true" /> নিয়ম বদলান</button>
                      )}
                    </div>
                    {editAi?.id === k.id ? (
                      <div className="mt-2 space-y-2">
                        <AiAccessEditor value={editAi.rule} onChange={(rule) => setEditAi({ ...editAi, rule })} meta={aiMeta} />
                        <div className="flex gap-2">
                          <Btn onClick={saveAiRule}>নিয়ম সংরক্ষণ</Btn>
                          <Btn variant="outline" onClick={() => setEditAi(null)}>বাতিল</Btn>
                        </div>
                      </div>
                    ) : <pre className="mt-1 whitespace-pre-wrap font-sans">{k.ai_access_text || "কোনো নিয়ম নেই"}</pre>}
                  </div>
                )}
                <div className="mt-1.5 text-[11px] text-[#667085]">
                  তৈরি: {fmt(k.created_at)} · মেয়াদ: {k.expires_at ? fmt(k.expires_at) : "নেই"} · শেষ ব্যবহার: {fmt(k.last_used_at)} · মোট রিকোয়েস্ট: {k.request_count}
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card className="space-y-3 p-4 text-xs text-[#344054]">
        <h2 className="text-sm font-black text-[#101828]">External software testing ও integration</h2>
        <div className="rounded-lg border border-[#D0D5DD] bg-[#F9FAFB] p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="font-bold text-[#101828]">Connection test URL</div>
              <p className="mt-0.5 text-[#667085]">নতুন software-এ data নেওয়ার আগে এই URL দিয়ে API key কাজ করছে কি না পরীক্ষা করুন।</p>
            </div>
            <CopyButton text={`${origin}/api/partner/v1/health`} label="URL কপি" />
          </div>
          <code className="mt-2 block break-all rounded bg-white px-2 py-1.5 text-[11px] text-[#344054]">GET {origin}/api/partner/v1/health</code>
        </div>
        <div>
          <div className="font-bold">REST API</div>
          <p className="text-[#667085]">Header: <code>Authorization: Bearer &lt;API_KEY&gt;</code> (অথবা <code>X-API-Key</code>) · সর্বোচ্চ ১২০ রিকোয়েস্ট / মিনিট</p>
          <pre className="mt-1 overflow-x-auto rounded-lg bg-[#0F172A] p-3 text-[11px] leading-5 text-[#E2E8F0]">{`GET  ${origin}/api/partner/v1/health                          (valid key test)
GET  ${origin}/api/partner/v1/me                              (key details)
GET  ${origin}/api/partner/v1/events                          (events:read)
GET  ${origin}/api/partner/v1/events/{id}/registrations       (registrations:read)
GET  ${origin}/api/partner/v1/guests?q=0171                   (guests:read)
POST ${origin}/api/partner/v1/leads   {"full_name","mobile",…} (guests:write)
GET  ${origin}/api/partner/v1/tasks?status_filter=pending      (tasks:read)

curl -H "Authorization: Bearer <API_KEY>" ${origin}/api/partner/v1/events`}</pre>
        </div>
        <div>
          <div className="flex items-center justify-between gap-2">
            <span className="font-bold">MCP সার্ভার (AI অ্যাসিস্ট্যান্ট / এজেন্ট সংযোগ)</span>
            <CopyButton text={mcpConfig} label="কনফিগ কপি" />
          </div>
          <p className="text-[#667085]">URL: <code>{origin}/api/mcp</code> · Streamable HTTP · কী-এর scope অনুযায়ী টুল দেখা যাবে (list_events, list_registrations, search_guests, create_guest_lead, list_tasks)।</p>
          <pre className="mt-1 overflow-x-auto rounded-lg bg-[#0F172A] p-3 text-[11px] leading-5 text-[#E2E8F0]">{mcpConfig}</pre>
        </div>
      </Card>
    </main>
  );
}
