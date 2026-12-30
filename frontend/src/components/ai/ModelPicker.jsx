import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { listAiModels } from "../../api/social.js";

const INPUT = "w-full rounded-lg border border-[#D0D5DD] bg-white px-3 py-2 text-sm text-[#101828] outline-none focus:border-[#2554C7] focus:ring-2 focus:ring-[#EEF4FF] disabled:bg-[#F9FAFB]";

/**
 * Pick a model from what the API key can really use: the list is asked from the provider (no fixed list).
 * `apiKey`: the key typed in the form (else the saved key of `source` is used by the server).
 * `canLoad`: whether a key is available at all (typed or saved). Typing a model name by hand always works.
 */
export default function ModelPicker({ provider, endpoint, apiKey = "", source = "main", groupId = null, keyId = null, canLoad, value, onChange, disabled }) {
  const [models, setModels] = useState(null); // null = not asked yet
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [manual, setManual] = useState(false);
  const latest = useRef(0);

  const load = useCallback(async () => {
    if (!endpoint) return;
    const id = latest.current + 1;
    latest.current = id;
    setBusy(true);
    setError("");
    try {
      const { data } = await listAiModels({ provider, endpoint, api_key: apiKey.trim() || undefined, source, group_id: groupId, key_id: keyId || undefined });
      if (latest.current !== id) return;
      setModels(data.models || []);
      if (!data.models?.length) setError("এই কী দিয়ে কোনো মডেল পাওয়া যায়নি।");
    } catch (err) {
      if (latest.current !== id) return;
      setModels(null);
      setError(err?.response?.data?.detail || "মডেলের তালিকা আনা যায়নি।");
    } finally {
      if (latest.current === id) setBusy(false);
    }
  }, [provider, endpoint, apiKey, source, groupId, keyId]);

  // a saved key: the list comes at once; a new provider / address clears the old list
  useEffect(() => { setModels(null); setError(""); }, [provider, endpoint]);
  useEffect(() => { if (canLoad && !apiKey && !disabled) load(); }, [canLoad, provider, endpoint, source, groupId, keyId]); // eslint-disable-line react-hooks/exhaustive-deps

  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (models || []).filter((m) => !q || m.id.toLowerCase().includes(q) || m.label.toLowerCase().includes(q));
  }, [models, query]);
  const known = (models || []).some((m) => m.id === value);

  return (
    <div className="space-y-1.5">
      {models && !manual ? (
        <>
          {models.length > 12 && (
            <input className={INPUT} value={query} onChange={(e) => setQuery(e.target.value)} placeholder={`${models.length}টি মডেল থেকে খুঁজুন…`} aria-label="মডেল খুঁজুন" disabled={disabled} />
          )}
          <select className={INPUT} value={known ? value : ""} onChange={(e) => onChange(e.target.value)} disabled={disabled} aria-label="মডেল">
            {!known && <option value="">{value ? `${value} (তালিকায় নেই)` : "— মডেল বাছুন —"}</option>}
            {shown.map((m) => <option key={m.id} value={m.id}>{m.label === m.id ? m.id : `${m.label} — ${m.id}`}</option>)}
          </select>
        </>
      ) : (
        <input className={INPUT} value={value} onChange={(e) => onChange(e.target.value)} placeholder="মডেলের নাম (যেমন claude-…)" aria-label="মডেলের নাম" disabled={disabled} required />
      )}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px]">
        <button type="button" onClick={load} disabled={busy || disabled || (!canLoad && !apiKey.trim())}
          className="font-bold text-[#2554C7] hover:underline disabled:cursor-not-allowed disabled:text-[#98A2B3] disabled:no-underline">
          <i className={`ti ${busy ? "ti-loader-2 animate-spin" : "ti-refresh"} mr-0.5`} aria-hidden="true" />
          {busy ? "আনা হচ্ছে…" : models ? "তালিকা আবার আনুন" : "এই কী-তে যত মডেল আছে, তালিকা আনুন"}
        </button>
        {models && (
          <button type="button" onClick={() => setManual((v) => !v)} className="font-semibold text-[#475467] hover:underline">
            {manual ? "তালিকা থেকে বাছুন" : "নাম হাতে লিখুন"}
          </button>
        )}
        {models && <span className="text-[#667085]">{models.length}টি মডেল পাওয়া গেছে</span>}
        {!canLoad && !apiKey.trim() && <span className="text-[#667085]">তালিকা দেখতে আগে API কী দিন</span>}
      </div>
      {error && <p className="text-[11px] font-semibold text-[#B42318]">{error}</p>}
    </div>
  );
}
