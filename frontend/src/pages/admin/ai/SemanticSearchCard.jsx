import { useEffect, useState } from "react";
import { getSemantic, reindexSemantic, saveSemantic, testSemantic } from "../../../api/social.js";
import { Icon } from "../social/postIcons.jsx";

/**
 * AI এজেন্ট → সেটআপ গাইড → অর্থ মিলিয়ে খোঁজা.
 * Semantic search for the inbox AI: one switch, how much of the knowledge is ready, the embedding provider and
 * key, "index now", and a box to see what a question finds by meaning. Off by default.
 */

const FOCUS = "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF]";
const BOX = "h-9 w-full rounded-lg border border-[#D0D5DD] bg-white px-3 text-sm text-[#101828] outline-none placeholder:text-[#98A2B3] focus:border-[#2554C7] focus:ring-2 focus:ring-[#EEF4FF] disabled:bg-[#F9FAFB]";

function Switch({ checked, onChange, label, disabled }) {
  return (
    <button type="button" role="switch" aria-checked={checked} aria-label={label} disabled={disabled} onClick={() => onChange(!checked)}
      className={`relative inline-flex h-6 w-11 flex-shrink-0 items-center rounded-full transition disabled:opacity-40 ${FOCUS} ${checked ? "bg-[#2554C7]" : "bg-[#D0D5DD]"}`}>
      <span className={`inline-block h-5 w-5 rounded-full bg-white shadow transition ${checked ? "translate-x-[22px]" : "translate-x-0.5"}`} />
    </button>
  );
}

export default function SemanticSearchCard({ canManage }) {
  const [st, setSt] = useState(null);
  const [form, setForm] = useState(null);
  const [key, setKey] = useState("");
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [q, setQ] = useState("");
  const [found, setFound] = useState(null);

  const take = (data) => { setSt(data); setForm({ ...data.config }); };
  useEffect(() => { getSemantic().then(({ data }) => take(data)).catch(() => {}); }, []);

  if (!st || !form) return null;
  const cfg = st.config;
  const pct = st.total ? Math.round((st.indexed / st.total) * 100) : 0;
  const provider = st.providers[form.provider] || {};
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));

  async function run(name, fn) {
    setBusy(name);
    setError("");
    setNote("");
    try {
      await fn();
    } catch (err) {
      setError(err?.response?.data?.detail || "কাজটি করা যায়নি।");
    } finally {
      setBusy("");
    }
  }
  const save = (patch = {}) => run("save", async () => {
    const body = { ...form, ...patch, api_key: key ? key : undefined };
    const { data } = await saveSemantic(body);
    take(data);
    setKey("");
    setNote(data.config.enabled ? "সেভ হয়েছে। নলেজ ইনডেক্স হচ্ছে, কয়েক মিনিটের মধ্যে কাজ শুরু করবে।" : "সেভ হয়েছে।");
  });
  const reindex = () => run("index", async () => {
    const { data } = await reindexSemantic();
    take(data.status);
    setNote(data.error ? "" : `${data.embedded}টি নতুন / বদলানো তথ্য ইনডেক্স হলো${data.remaining ? `, আরও ${data.remaining}টি বাকি` : ""}।`);
    if (data.error) setError(data.error);
  });
  const test = () => run("test", async () => {
    const { data } = await testSemantic(q.trim());
    setFound(data.items || []);
  });

  return (
    <section aria-labelledby="ai-meaning" className="overflow-hidden rounded-xl border border-[#E4E7EC] bg-white">
      <div className="flex min-h-[3rem] items-center gap-3 border-b border-[#F2F4F7] px-4 py-2.5">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 id="ai-meaning" className="text-sm font-bold text-[#101828]">অর্থ মিলিয়ে খোঁজা (Embedding)</h3>
            <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${cfg.enabled ? "bg-[#ECFDF3] text-[#067647]" : "bg-[#F2F4F7] text-[#475467]"}`}>{cfg.enabled ? "চালু" : "বন্ধ"}</span>
          </div>
          <p className="mt-0.5 text-xs text-[#667085]" title="যেমন: &quot;দাম কত&quot; দিয়ে &quot;ফি&quot;, Banglish দিয়ে বাংলা। শুরুতে এই সার্ভারের নিজের মডেল (API / কী ছাড়া, ফ্রি); চাইলে OpenAI, Gemini বা Voyage।">শব্দ না মিললেও অর্থ মিললে তথ্য খুঁজে পায়।</p>
        </div>
        <Switch checked={!!form.enabled} label="অর্থ মিলিয়ে খোঁজা চালু" disabled={!canManage || !!busy}
          onChange={(v) => {
            if (!v || st.has_key || key || form.provider === "local") { set({ enabled: v }); save({ enabled: v }); return; }
            setOpen(true);
            setError("চালু করতে আগে API কী দিন (নিচের সেটিংসে), অথবা মূল AI-এর মতো একই প্রোভাইডার বেছে নিন।");
          }} />
      </div>

      {cfg.enabled && (
        <div className="px-4 py-3">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[#475467]">
            <span><b className="font-semibold tabular-nums text-[#101828]">{st.indexed}/{st.total}</b> তথ্য ইনডেক্স হয়েছে ({provider.label}, {cfg.model})</span>
            {canManage && (
              <button type="button" onClick={reindex} disabled={!!busy}
                className={`inline-flex h-8 items-center gap-1.5 rounded-lg border border-[#D0D5DD] px-3 font-semibold text-[#344054] hover:bg-[#F9FAFB] disabled:opacity-50 ${FOCUS}`}>
                <Icon name="refresh" size={14} spin={busy === "index"} />{busy === "index" ? "ইনডেক্স হচ্ছে…" : "এখনই ইনডেক্স করুন"}
              </button>
            )}
          </div>
          <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-[#F2F4F7]" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label="ইনডেক্স">
            <div className="h-full rounded-full bg-[#6938EF] transition-all" style={{ width: `${pct}%` }} />
          </div>
          {cfg.last_error && <p className="mt-2 text-xs text-[#B42318]">শেষ চেষ্টায় সমস্যা: {cfg.last_error}</p>}

          <form className="mt-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (q.trim()) test(); }}>
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="অর্থ দিয়ে খুঁজে দেখুন, যেমন: দাম কত?" aria-label="অর্থ দিয়ে খোঁজার প্রশ্ন" className={BOX} />
            <button type="submit" disabled={!q.trim() || !!busy}
              className={`inline-flex h-9 flex-shrink-0 items-center gap-1.5 rounded-lg bg-[#2554C7] px-3 text-xs font-semibold text-white hover:bg-[#1E44A8] disabled:opacity-50 ${FOCUS}`}>
              <Icon name={busy === "test" ? "loader" : "search"} size={15} spin={busy === "test"} />খুঁজুন
            </button>
          </form>
          {found && (
            found.length ? (
              <ul className="mt-2 space-y-1">
                {found.map((f, i) => (
                  <li key={i} className="flex items-start gap-2 text-xs text-[#475467]">
                    <span className="mt-px w-[4.5rem] flex-shrink-0 rounded bg-[#F4F3FF] px-1.5 py-0.5 text-center font-medium text-[#5925DC]">{f.type === "sheet" ? "শিট" : "প্রশ্নোত্তর"}</span>
                    <span className="min-w-0 flex-1">{f.title}</span>
                    <span className="tabular-nums text-[#98A2B3]">{Math.round(f.score * 100)}%</span>
                  </li>
                ))}
              </ul>
            ) : <p className="mt-2 text-xs text-[#98A2B3]">অর্থে কাছাকাছি কিছু পাওয়া যায়নি।</p>
          )}
        </div>
      )}

      {canManage && (
        <div className={cfg.enabled ? "border-t border-[#F2F4F7]" : ""}>
          <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open}
            className={`flex w-full items-center justify-between px-4 py-2.5 text-left text-xs font-semibold text-[#344054] hover:bg-[#F9FAFB] ${FOCUS}`}>
            প্রোভাইডার ও API কী
            <Icon name={open ? "down" : "right"} size={16} />
          </button>
          {open && (
            <div className="grid gap-3 px-4 pb-4 sm:grid-cols-2">
              <label className="space-y-1 text-sm">
                <span className="font-medium text-[#344054]">প্রোভাইডার</span>
                <select value={form.provider} onChange={(e) => set({ provider: e.target.value, model: "", endpoint: "" })} className={BOX}>
                  {Object.entries(st.providers).map(([k, p]) => <option key={k} value={k}>{p.label}</option>)}
                </select>
              </label>
              {form.provider === "local" ? (
                <p className="text-xs text-[#667085] sm:col-span-1 sm:self-end">
                  এই সার্ভারেই চলে (multilingual-e5-small): API কী লাগে না, কোটা নেই, খরচ নেই — নতুন তথ্য ২ মিনিটের মধ্যে নিজে ইনডেক্স হয়।
                  {st.local_ready === false && <span className="block font-medium text-[#B42318]">এই সার্ভারে মডেলটি এখনো নেই — সফটওয়্যার আপডেট করুন।</span>}
                </p>
              ) : (<>
              <label className="space-y-1 text-sm">
                <span className="font-medium text-[#344054]">মডেল</span>
                <input value={form.model} onChange={(e) => set({ model: e.target.value })} placeholder={provider.model || "মডেলের নাম"} className={BOX} />
              </label>
              {form.provider === "openai_compatible" && (
                <label className="space-y-1 text-sm sm:col-span-2">
                  <span className="font-medium text-[#344054]">API ঠিকানা</span>
                  <input value={form.endpoint} onChange={(e) => set({ endpoint: e.target.value })} placeholder="https://…/v1" className={BOX} />
                </label>
              )}
              <label className="flex items-start gap-2.5 text-sm sm:col-span-2">
                <input type="checkbox" className="mt-1 h-4 w-4 accent-[#2554C7]" checked={!!form.use_main_key} onChange={(e) => set({ use_main_key: e.target.checked })} />
                <span>
                  <span className="font-medium text-[#344054]">মূল AI-এর কী ব্যবহার করুন</span>
                  <span className="block text-xs text-[#667085]">একই প্রোভাইডার হলে। Claude-এর embedding নেই — তখন আলাদা কী দিন।</span>
                </span>
              </label>
              <label className="space-y-1 text-sm sm:col-span-2">
                <span className="font-medium text-[#344054]">আলাদা API কী {st.own_key && <span className="font-normal text-[#067647]">(সেভ করা আছে)</span>}</span>
                <input type="password" value={key} onChange={(e) => setKey(e.target.value)} autoComplete="off" disabled={!canManage}
                  placeholder={st.own_key ? "বদলাতে নতুন কী দিন" : "sk-… / AIza… / pa-…"} className={BOX} />
              </label>
              </>)}
              <label className="space-y-1 text-sm">
                <span className="font-medium text-[#344054]">ন্যূনতম মিল</span>
                <input type="number" step="0.05" min="0.05" max="0.9" value={form.min_similarity} onChange={(e) => set({ min_similarity: Number(e.target.value) })} className={BOX} />
                <span className="block text-xs text-[#667085]">সাধারণত 0.3</span>
              </label>
              <div className="flex items-end justify-end sm:col-span-1">
                <button type="button" onClick={() => save()} disabled={!!busy}
                  className={`inline-flex h-9 items-center gap-2 rounded-lg bg-[#2554C7] px-4 text-xs font-semibold text-white hover:bg-[#1E44A8] disabled:opacity-50 ${FOCUS}`}>
                  {busy === "save" ? <><Icon name="loader" size={16} spin />যাচাই হচ্ছে…</> : "সেভ করুন"}
                </button>
              </div>
            </div>
          )}
        </div>
      )}
      {(error || note) && (
        <p className={`border-t px-4 py-2 text-xs ${error ? "border-[#FECDCA] bg-[#FEF3F2] text-[#B42318]" : "border-[#ABEFC6] bg-[#F6FEF9] text-[#067647]"}`}>{error || note}</p>
      )}
    </section>
  );
}
