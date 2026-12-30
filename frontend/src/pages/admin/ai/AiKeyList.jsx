import { useEffect, useState } from "react";
import { addAiKey, deleteAiKey, editAiKey, getAiKeys, moveAiKey, switchAiKey, testAiKey } from "../../../api/social.js";
import ModelPicker from "../../../components/ai/ModelPicker.jsx";
import KeyModels from "./KeyModels.jsx";
import { KEY_URLS, SERVICE_PRESETS, presetFor } from "../../../utils/aiPresets.js";
import { Badge, Btn, Empty, ErrorLine, INPUT, Modal, errorText } from "../ui.jsx";

/** সেটিংস → AI মডেল ও API কী → the main AI key list.
 *  Each key: a name (project / API name or number), provider, model, on-off switch, edit, delete.
 *  The first switched-on key is the main AI; the other switched-on keys are backups (used when it fails).
 *  The key itself never comes back from the server — only its last 4 characters. */
export default function AiKeyList({ onChange }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState(null); // null = closed, {} = new, item = edit
  const [busy, setBusy] = useState("");
  const [tests, setTests] = useState({});

  const apply = (res) => { setData(res.data); onChange?.(); };

  useEffect(() => {
    getAiKeys().then((res) => setData(res.data)).catch((err) => setError(errorText(err)));
  }, []);

  async function act(id, what, fn) {
    setBusy(`${what}:${id}`);
    setError("");
    try { apply(await fn()); } catch (err) { setError(errorText(err)); } finally { setBusy(""); }
  }

  async function runTest(id) {
    setBusy(`test:${id}`);
    setTests((t) => ({ ...t, [id]: null }));
    try {
      const { data: result } = await testAiKey(id);
      setTests((t) => ({ ...t, [id]: result }));
    } catch (err) {
      setTests((t) => ({ ...t, [id]: { ok: false, error: errorText(err) } }));
    } finally { setBusy(""); }
  }

  function remove(item) {
    if (!window.confirm(`"${item.name}" API কী মুছে ফেলবেন? এটি আর ফিরিয়ে আনা যাবে না।`)) return;
    act(item.id, "delete", () => deleteAiKey(item.id));
  }

  if (!data) return <div className="py-6 text-center text-xs text-[#667085]">{error || "লোড হচ্ছে…"}</div>;
  const keys = data.keys || [];

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs text-[#667085]" title="প্রধানটি কাজ না করলে (কোটা শেষ, সার্ভার বন্ধ) পরের চালু কী দিয়ে উত্তর যায়">{keys.length}টি কী</span>
        <Btn className="h-8" onClick={() => setEditing({})}><i className="ti ti-plus" aria-hidden="true" />নতুন API কী</Btn>
      </div>
      <ErrorLine>{error}</ErrorLine>

      {keys.length === 0 ? (
        <Empty>কোনো API কী নেই।</Empty>
      ) : (
        <ul className="divide-y divide-[#EAECF0] overflow-hidden rounded-lg border border-[#E4E7EC]">
          {keys.map((item, index) => {
            const test = tests[item.id];
            // narrow screen: switch + name / info on one line, the buttons on the next line under the name (user 19 Dec 2026)
            return (
              <li key={item.id} className="flex flex-wrap items-start gap-x-3 gap-y-2 px-3 py-2.5 sm:items-center">
                <Switch on={item.enabled} disabled={!!busy} label={`${item.name} চালু / বন্ধ`}
                  onToggle={() => act(item.id, "switch", () => switchAiKey(item.id, !item.enabled))} />
                <div className="min-w-0 flex-1 basis-[13rem]">
                  <div className="flex min-w-0 flex-wrap items-center gap-1.5">
                    <span className="min-w-0 max-w-full truncate text-sm font-bold text-[#101828]" title={item.name}>{item.name}</span>
                    {item.is_main ? <Badge tone="teal">প্রধান</Badge> : item.enabled ? <Badge tone="blue">ব্যাকআপ</Badge> : <Badge>বন্ধ</Badge>}
                  </div>
                  <div className="break-words text-xs leading-5 text-[#667085]">
                    {presetFor(item).label} · <span className="font-semibold text-[#344054]">{item.model || "—"}</span>
                    {item.key_hint && <> · কী {item.key_hint}</>}
                  </div>
                  {test && (
                    <div className={`mt-1 flex items-center gap-1 text-[11px] font-semibold ${test.ok ? "text-[#067647]" : "text-[#B42318]"}`}>
                      <i className={`ti ${test.ok ? "ti-circle-check" : "ti-alert-circle"}`} aria-hidden="true" />
                      {test.ok ? `কাজ করছে (${test.ms} ms)` : `কাজ করছে না: ${test.error}`}
                    </div>
                  )}
                </div>
                <div className="flex w-full flex-wrap items-center gap-1 pl-[56px] sm:w-auto sm:pl-0">
                  <IconBtn icon="arrow-up" label="উপরে (প্রধানের দিকে)" disabled={!!busy || index === 0}
                    onClick={() => act(item.id, "move", () => moveAiKey(item.id, "up"))} />
                  <IconBtn icon="arrow-down" label="নিচে" disabled={!!busy || index === keys.length - 1}
                    onClick={() => act(item.id, "move", () => moveAiKey(item.id, "down"))} />
                  <Btn variant="outline" className="h-8 py-0" disabled={!!busy} onClick={() => runTest(item.id)}>
                    <i className={`ti ${busy === `test:${item.id}` ? "ti-loader-2 animate-spin" : "ti-plug"}`} aria-hidden="true" />পরীক্ষা
                  </Btn>
                  <IconBtn icon="pencil" label="সম্পাদনা" disabled={!!busy} onClick={() => setEditing(item)} />
                  <IconBtn icon="trash" label="মুছুন" danger disabled={!!busy} onClick={() => remove(item)} />
                </div>
                <KeyModels item={item} onApply={apply} />
              </li>
            );
          })}
        </ul>
      )}

      {editing && (
        <KeyForm item={editing.id ? editing : null} onClose={() => setEditing(null)}
          onSaved={(res, savedId) => { apply(res); setEditing(null); if (savedId) runTest(savedId); }} />
      )}
    </div>
  );
}

function Switch({ on, onToggle, disabled, label }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={label} title={on ? "চালু — বন্ধ করতে চাপুন" : "বন্ধ — চালু করতে চাপুন"}
      disabled={disabled} onClick={onToggle}
      className={`relative h-6 w-11 shrink-0 rounded-full transition disabled:opacity-60 ${on ? "bg-[#0E9384]" : "bg-[#D0D5DD]"}`}>
      <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all ${on ? "left-[22px]" : "left-0.5"}`} />
    </button>
  );
}

function IconBtn({ icon, label, danger = false, ...props }) {
  return (
    <button type="button" aria-label={label} title={label} {...props}
      className={`inline-flex h-8 w-8 items-center justify-center rounded-lg border disabled:cursor-not-allowed disabled:opacity-40 ${danger
        ? "border-[#FDA29B] text-[#D92D20] hover:bg-[#FEF3F2]" : "border-[#D0D5DD] text-[#475467] hover:border-[#84ADFF] hover:bg-[#EEF4FF]"}`}>
      <i className={`ti ti-${icon}`} aria-hidden="true" />
    </button>
  );
}

const PRESETS = SERVICE_PRESETS.filter((p) => p.id !== "ollama");

/** The pop-up card: add a new key, or edit every field of one (an empty key box keeps the saved key). */
function KeyForm({ item, onClose, onSaved }) {
  const start = item ? presetFor(item) : PRESETS[0];
  const [form, setForm] = useState({
    name: item?.name || "",
    service: start.id,
    provider: item?.provider || start.provider,
    endpoint: item?.endpoint || start.endpoint,
    model: item?.model || "",
    api_key: "",
    enabled: item ? item.enabled : true,
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  // the saved key may list models only while provider + address are the ones it was saved for
  const savedKeyFits = Boolean(item?.has_api_key) && form.provider === item.provider && form.endpoint === item.endpoint;
  const keyUrl = KEY_URLS[form.service];

  function pickService(id) {
    const p = PRESETS.find((x) => x.id === id);
    set({ service: p.id, provider: p.provider, endpoint: p.endpoint, model: "" });
  }

  async function submit(e) {
    e.preventDefault();
    if (!form.name.trim()) { setError("নাম / প্রজেক্ট নম্বর দিন।"); return; }
    if (!form.model.trim()) { setError("একটি মডেল বাছুন (আগে তালিকা আনুন) বা নাম লিখুন।"); return; }
    if (!item && !form.api_key.trim() && form.provider !== "openai_compatible") { setError("API কী দিন।"); return; }
    setBusy(true);
    setError("");
    const body = {
      name: form.name.trim(), provider: form.provider, endpoint: form.endpoint.trim(),
      model: form.model.trim(), api_key: form.api_key.trim(), enabled: form.enabled,
    };
    try {
      const res = item ? await editAiKey(item.id, body) : await addAiKey(body);
      const savedId = item ? item.id : res.data.keys?.[res.data.keys.length - 1]?.id;
      onSaved(res, savedId);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title={item ? "API কী সম্পাদনা" : "নতুন API কী"} onClose={onClose}>
      <form onSubmit={submit} className="space-y-3">
        <label className="block">
          <span className="mb-1 block text-xs font-bold text-[#344054]">প্রজেক্ট / API নাম বা নম্বর *</span>
          <input className={INPUT} value={form.name} onChange={(e) => set({ name: e.target.value })} maxLength={100}
            placeholder="যেমন: প্রজেক্ট ১ — Claude, অথবা API-02" required autoFocus />
        </label>
        <label className="block">
          <span className="mb-1 block text-xs font-bold text-[#344054]">AI প্রোভাইডার</span>
          <select className={INPUT} value={form.service} onChange={(e) => pickService(e.target.value)}>
            {PRESETS.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
          </select>
        </label>
        <label className="block">
          <span className="mb-1 block text-xs font-bold text-[#344054]">
            API কী {item?.has_api_key && <Badge tone="teal">সংরক্ষিত আছে {item.key_hint}</Badge>}
          </span>
          <input className={INPUT} type="password" autoComplete="off" value={form.api_key} onChange={(e) => set({ api_key: e.target.value })}
            placeholder={item?.has_api_key ? "বদলাতে নতুন কী দিন — খালি রাখলে আগেরটাই" : "এখানে API কী পেস্ট করুন"} />
        </label>
        {form.service === "custom" && (
          <label className="block">
            <span className="mb-1 block text-xs font-bold text-[#344054]">API ঠিকানা (OpenAI-compatible, https://)</span>
            <input className={INPUT} value={form.endpoint} onChange={(e) => set({ endpoint: e.target.value })} placeholder="https://…/v1" required />
          </label>
        )}
        <div>
          <span className="mb-1 block text-xs font-bold text-[#344054]">মডেল — কী-তে যত মডেল আছে, প্রোভাইডার থেকে তালিকা</span>
          <ModelPicker provider={form.provider} endpoint={form.endpoint} apiKey={form.api_key} source="main" keyId={item?.id}
            canLoad={savedKeyFits} value={form.model} onChange={(m) => set({ model: m })} />
        </div>
        <label className="flex items-center gap-2 text-sm text-[#344054]">
          <input type="checkbox" className="h-4 w-4" checked={form.enabled} onChange={(e) => set({ enabled: e.target.checked })} />
          চালু রাখুন
        </label>
        <p className="text-[11px] text-[#667085]">
          কী শুধু সার্ভারে থাকে, আর কখনো কাউকে দেখানো হয় না।
          {keyUrl && <> কী পাবেন: <a href={keyUrl} target="_blank" rel="noreferrer" className="font-semibold text-[#2554C7] hover:underline">{new URL(keyUrl).hostname}</a></>}
        </p>
        <ErrorLine>{error}</ErrorLine>
        <div className="flex flex-wrap justify-end gap-2">
          <Btn variant="outline" onClick={onClose}>বাতিল</Btn>
          <Btn type="submit" disabled={busy}>{busy ? "সংরক্ষণ হচ্ছে…" : "সংরক্ষণ ও পরীক্ষা"}</Btn>
        </div>
      </form>
    </Modal>
  );
}
