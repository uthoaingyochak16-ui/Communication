import { useEffect, useMemo, useState } from "react";
import { getAiServices, saveAiService } from "../../api/social.js";
import { SERVICE_PRESETS, presetFor } from "../../utils/aiPresets.js";
import ModelPicker from "./ModelPicker.jsx";

const INPUT = "w-full rounded-lg border border-[#D0D5DD] bg-white px-3 py-2 text-sm text-[#101828] outline-none focus:border-[#2554C7] focus:ring-2 focus:ring-[#EEF4FF]";
const EMPTY = { service: "anthropic", provider: "anthropic", endpoint: "https://api.anthropic.com", model: "", api_key: "", enabled: false, allowed_user_ids: [], use_main: true };
const SCOPE_LABEL = { personal: "শুধু আমি", group: "একটি গ্রুপ", global: "সবার জন্য" };

/** Who may use AI চ্যাট, and with which key: the main key (default — no second key) or a separate one.
 *  Access stays opt-in: only the people ticked here get it. */
export default function AiChatAccess({ mainReady }) {
  const [data, setData] = useState(null);
  const [scope, setScope] = useState("global");
  const [groupId, setGroupId] = useState("");
  const [form, setForm] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    getAiServices().then(({ data: d }) => {
      setData(d);
      setGroupId(d.groups?.[0]?.id || "");
      if (!d.can_manage_global) setScope(d.can_manage_groups ? "group" : "personal");
    }).catch((err) => setError(err?.response?.data?.detail || "লোড হয়নি"));
  }, []);

  const group = useMemo(() => data?.groups?.find((g) => g.id === groupId), [data, groupId]);
  const selected = scope === "personal" ? data?.personal : scope === "global" ? data?.global : group?.config;
  const people = scope === "global" ? data?.users || [] : scope === "group" ? group?.members || [] : [];

  useEffect(() => {
    if (!selected) return;
    const preset = presetFor(selected);
    // a service that never had a key of its own follows the main key by default
    const useMain = selected.use_main || !selected.has_api_key;
    setForm({ ...EMPTY, ...selected, service: preset.id, api_key: "", use_main: useMain, allowed_user_ids: selected.allowed_user_ids || [] });
    setError("");
    setSaved(false);
  }, [selected]);

  const set = (patch) => { setForm((f) => ({ ...f, ...patch })); setSaved(false); };
  const pick = (id) => {
    const p = SERVICE_PRESETS.find((x) => x.id === id);
    set({ service: p.id, provider: p.provider, endpoint: p.endpoint, model: "", api_key: "" });
  };
  const toggle = (uid) => set({ allowed_user_ids: form.allowed_user_ids.includes(uid) ? form.allowed_user_ids.filter((x) => x !== uid) : [...form.allowed_user_ids, uid] });

  async function save(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const { data: d } = await saveAiService({
        scope, group_id: scope === "group" ? groupId : null, provider: form.provider, endpoint: form.endpoint.trim(),
        model: (form.model || "x").trim(), api_key: form.use_main ? "" : form.api_key.trim(), enabled: form.enabled,
        allowed_user_ids: scope === "personal" ? [] : form.allowed_user_ids, use_main: form.use_main,
      });
      setData(d);
      setSaved(true);
    } catch (err) {
      const detail = err?.response?.data?.detail;
      setError(typeof detail === "string" ? detail : "সংরক্ষণ হয়নি — ঘরগুলো দেখে নিন।");
    } finally {
      setBusy(false);
    }
  }

  if (!data) return <p className="text-sm text-[#667085]">{error || "লোড হচ্ছে…"}</p>;
  const scopes = ["personal", ...(data.can_manage_groups ? ["group"] : []), ...(data.can_manage_global ? ["global"] : [])];

  return (
    <form onSubmit={save} className="space-y-3">
      <p className="text-xs text-[#475467]">
        এখন আপনার AI চ্যাট: <b className="text-[#101828]">{data.effective?.has_access ? `${data.effective.provider} / ${data.effective.model}` : "চালু নেই"}</b>
      </p>
      <div className="inline-flex flex-wrap gap-1 rounded-lg bg-[#F2F4F7] p-1" role="tablist" aria-label="কার জন্য">
        {scopes.map((k) => (
          <button key={k} type="button" role="tab" aria-selected={scope === k} onClick={() => setScope(k)}
            className={`rounded-md px-3 py-1.5 text-xs font-bold ${scope === k ? "bg-white text-[#1D3FA8] shadow-sm" : "text-[#475467]"}`}>{SCOPE_LABEL[k]}</button>
        ))}
      </div>
      {scope === "group" && (
        <select className={INPUT} value={groupId} onChange={(e) => setGroupId(e.target.value)} aria-label="গ্রুপ">
          {data.groups.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
        </select>
      )}

      <label className="flex items-center justify-between gap-3 rounded-lg border border-[#E4E7EC] p-3">
        <span><span className="block text-sm font-bold text-[#101828]">AI চ্যাট চালু</span>
          <span className="block text-xs text-[#667085]">{scope === "personal" ? "শুধু আপনার জন্য" : "নিচে যাদের বাছবেন শুধু তারাই পাবেন"}</span></span>
        <input type="checkbox" className="h-5 w-5 accent-[#2554C7]" checked={form.enabled} onChange={(e) => set({ enabled: e.target.checked })} />
      </label>

      <fieldset className="space-y-2 rounded-lg border border-[#E4E7EC] p-3">
        <legend className="px-1 text-xs font-bold text-[#344054]">কোন কী দিয়ে চলবে</legend>
        <label className="flex items-start gap-2 text-sm">
          <input type="radio" className="mt-1 accent-[#2554C7]" checked={form.use_main} onChange={() => set({ use_main: true })} />
          <span><b>প্রধান কী ব্যবহার করুন</b> <span className="text-xs text-[#667085]">(সুপারিশকৃত — উপরের কী ও মডেল; আলাদা কী লাগবে না)</span>
            {!mainReady && <span className="block text-xs font-semibold text-[#B54708]">প্রধান কী এখনো দেওয়া হয়নি — উপরে আগে দিন।</span>}</span>
        </label>
        <label className="flex items-start gap-2 text-sm">
          <input type="radio" className="mt-1 accent-[#2554C7]" checked={!form.use_main} onChange={() => set({ use_main: false })} />
          <span><b>আলাদা কী</b> <span className="text-xs text-[#667085]">(যেমন একটি গ্রুপের নিজস্ব খরচের হিসাব)</span></span>
        </label>
        {!form.use_main && (
          <div className="grid gap-3 pt-1 sm:grid-cols-2">
            <label className="block text-xs font-bold text-[#344054]">প্রোভাইডার
              <select className={`${INPUT} mt-1`} value={form.service} onChange={(e) => pick(e.target.value)}>
                {SERVICE_PRESETS.filter((p) => p.id !== "ollama").map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
              </select>
            </label>
            <label className="block text-xs font-bold text-[#344054]">API কী
              <input type="password" autoComplete="off" className={`${INPUT} mt-1`} value={form.api_key} onChange={(e) => set({ api_key: e.target.value })}
                placeholder={form.has_api_key ? "সংরক্ষিত আছে — বদলাতে নতুন কী দিন" : "API কী"} />
            </label>
            {form.service === "custom" && (
              <label className="block text-xs font-bold text-[#344054] sm:col-span-2">API ঠিকানা (https://)
                <input className={`${INPUT} mt-1`} value={form.endpoint} onChange={(e) => set({ endpoint: e.target.value })} required />
              </label>
            )}
            <div className="sm:col-span-2">
              <span className="mb-1 block text-xs font-bold text-[#344054]">মডেল</span>
              <ModelPicker provider={form.provider} endpoint={form.endpoint} apiKey={form.api_key} source={scope} groupId={scope === "group" ? groupId : null}
                canLoad={Boolean(form.has_api_key && !form.use_main)} value={form.model} onChange={(m) => set({ model: m })} />
            </div>
          </div>
        )}
      </fieldset>

      {scope !== "personal" && (
        <div>
          <div className="mb-1 flex items-center justify-between gap-2 text-xs font-bold text-[#344054]">
            <span>যারা AI চ্যাট ব্যবহার করবেন ({form.allowed_user_ids.length})</span>
            {people.length > 0 && (
              <button type="button" className="text-[#2554C7]"
                onClick={() => set({ allowed_user_ids: people.every((u) => form.allowed_user_ids.includes(u.id)) ? [] : people.map((u) => u.id) })}>
                {people.every((u) => form.allowed_user_ids.includes(u.id)) ? "সব বাদ দিন" : "সবাইকে বাছুন"}
              </button>
            )}
          </div>
          <div className="max-h-48 overflow-y-auto rounded-lg border border-[#E4E7EC] p-1">
            {people.length ? people.map((u) => (
              <label key={u.id} className="flex cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 hover:bg-[#F9FAFB]">
                <input type="checkbox" className="h-4 w-4 accent-[#2554C7]" checked={form.allowed_user_ids.includes(u.id)} onChange={() => toggle(u.id)} />
                <span className="min-w-0"><span className="block truncate text-xs font-bold text-[#344054]">{u.name}</span><span className="block truncate text-[11px] text-[#667085]">{u.email}</span></span>
              </label>
            )) : <p className="p-3 text-center text-xs text-[#98A2B3]">কোনো ইউজার নেই।</p>}
          </div>
        </div>
      )}
      {error && <p className="rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs font-semibold text-[#B42318]">{error}</p>}
      <div className="flex items-center gap-2">
        <button type="submit" disabled={busy} className="rounded-lg bg-[#2554C7] px-4 py-2 text-xs font-bold text-white hover:bg-[#1D3FA8] disabled:opacity-50">
          {busy ? "সংরক্ষণ হচ্ছে…" : "সংরক্ষণ"}
        </button>
        {saved && <span className="text-xs font-semibold text-[#067647]">✓ সংরক্ষিত</span>}
      </div>
    </form>
  );
}
