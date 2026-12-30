import { useEffect, useState } from "react";
import { deleteMyAiKey, getMyAiKey, saveMyAiKey, testMyAiKey } from "../../../api/social.js";
import ModelPicker from "../../../components/ai/ModelPicker.jsx";
import { KEY_URLS, SERVICE_PRESETS, presetFor } from "../../../utils/aiPresets.js";
import { Btn, errorText } from "../ui.jsx";

const INPUT = "mt-1 w-full rounded-lg border border-[#D0D5DD] bg-white px-3 py-2 text-sm text-[#101828] outline-none focus:border-[#2554C7] focus:ring-2 focus:ring-[#EEF4FF]";
const PRESETS = SERVICE_PRESETS.filter((p) => p.id !== "ollama"); // a key never goes to a local address

/** Settings → আমার AI কী (every account): run the own AI chat with an own API key, or with the Super Admin's. */
export default function MyAiKeySection({ onBack }) {
  const [data, setData] = useState(null);
  const [choice, setChoice] = useState("shared");
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState(null); // { ok, text }

  function show(d) {
    setData(d);
    setChoice(d.choice);
    setForm({ ...d.own, service: presetFor(d.own).id, api_key: "" });
  }
  useEffect(() => { getMyAiKey().then((r) => show(r.data)).catch((err) => setMessage({ ok: false, text: errorText(err) })); }, []);

  const set = (patch) => { setForm((f) => ({ ...f, ...patch })); setMessage(null); };
  const pick = (id) => {
    const p = PRESETS.find((x) => x.id === id);
    set({ service: p.id, provider: p.provider, endpoint: p.endpoint, model: "", api_key: "" });
  };

  async function run(name, work) {
    setBusy(name);
    setMessage(null);
    try { setMessage(await work()); } catch (err) { setMessage({ ok: false, text: errorText(err) }); } finally { setBusy(""); }
  }
  const test = async (before = "") => {
    const { data: t } = await testMyAiKey();
    return t.ok ? { ok: true, text: `${before}কী কাজ করছে — ${t.model} উত্তর দিয়েছে।` } : { ok: false, text: `${before}কিন্তু কী কাজ করছে না: ${t.error}` };
  };
  const save = (e) => {
    e.preventDefault();
    run("save", async () => {
      if (choice === "shared") {
        show((await saveMyAiKey({ choice })).data);
        return { ok: true, text: "সংরক্ষিত — এখন সুপার এডমিনের দেওয়া কী চলবে।" };
      }
      show((await saveMyAiKey({ choice, provider: form.provider, endpoint: form.endpoint, model: form.model, api_key: form.api_key })).data);
      return test("সংরক্ষিত। ");
    });
  };
  const remove = () => {
    if (window.confirm("আপনার সংরক্ষিত AI কী মুছবেন? ফেরানো যাবে না।")) {
      run("delete", async () => { show((await deleteMyAiKey()).data); return { ok: true, text: "আপনার কী মুছে ফেলা হয়েছে।" }; });
    }
  };

  const samePlace = form && form.provider === data.own.provider && form.endpoint === data.own.endpoint;
  const hasSaved = Boolean(data?.own.has_api_key && samePlace);
  const option = (value, title, text, warn) => (
    <label className={`flex cursor-pointer items-start gap-3 rounded-lg border p-3 ${choice === value ? "border-[#2554C7] bg-[#F5F8FF]" : "border-[#E4E7EC]"}`}>
      <input type="radio" name="ai-key-choice" className="mt-1 accent-[#2554C7]" checked={choice === value} onChange={() => { setChoice(value); setMessage(null); }} />
      <span className="min-w-0">
        <span className="block text-sm font-bold text-[#101828]">{title}
          {data.choice === value && <span className="ml-2 rounded-full bg-[#ECFDF3] px-2 py-0.5 text-[11px] font-bold text-[#067647]">এখন এটি বাছা</span>}</span>
        <span className="block text-xs text-[#667085]">{text}</span>
        {warn && <span className="mt-1 block text-xs font-semibold text-[#B54708]">{warn}</span>}
      </span>
    </label>
  );

  return (
    <main className="mx-auto max-w-xl px-3 py-3">
      <button onClick={onBack} className="back-button mb-4">সেটিংসে ফিরে যান</button>
      <section className="rounded-xl border border-[#E4E7EC] bg-white p-5">
        <h2 className="text-sm font-bold text-[#101828]">আমার AI কী</h2>
        <p className="mb-3 mt-1 text-xs text-[#667085]">আপনার AI চ্যাট কোন কী দিয়ে চলবে। শুধু আপনার অ্যাকাউন্টে কাজ করে।</p>
        {data && !data.can_use_chat && (
          <p className="mb-3 rounded-lg bg-[#FFFAEB] px-3 py-2 text-xs font-semibold text-[#B54708]">আপনার অ্যাকাউন্টে AI চ্যাটের অনুমতি নেই। কী রাখা যাবে, তবে চ্যাট করতে সুপার এডমিনকে অনুমতি দিতে বলুন।</p>
        )}
        {!data && !message && <div className="py-6 text-center text-xs text-[#98A2B3]">লোড হচ্ছে…</div>}
        {data && (
          <form onSubmit={save} className="space-y-3">
            {option("shared", "সুপার এডমিনের দেওয়া কী", data.shared.available ? `${presetFor(data.shared).label} · ${data.shared.model}` : "আলাদা কী লাগে না।",
              !data.shared.available && "আপনার জন্য এখনো চালু করা হয়নি — সুপার এডমিনকে বলুন, বা নিজের কী দিন।")}
            {option("own", "আমার নিজের কী", data.own.has_api_key ? `সংরক্ষিত: ${presetFor(data.own).label} · ${data.own.model}` : "নিজের API কী বসান — খরচ আপনার কী-তে হবে।")}

            {choice === "own" && (
              <div className="grid gap-3 rounded-lg border border-[#E4E7EC] p-3 sm:grid-cols-2">
                <label className="block text-xs font-bold text-[#344054]">কোন কোম্পানির কী
                  <select className={INPUT} value={form.service} onChange={(e) => pick(e.target.value)}>
                    {PRESETS.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
                  </select>
                </label>
                <label className="block text-xs font-bold text-[#344054]">API কী
                  <input type="password" autoComplete="off" className={INPUT} value={form.api_key} onChange={(e) => set({ api_key: e.target.value })}
                    required={!hasSaved} placeholder={hasSaved ? "সংরক্ষিত আছে — বদলাতে নতুন কী দিন" : "API কী"} />
                  {KEY_URLS[form.service] && <a className="mt-1 inline-block font-semibold text-[#2554C7] hover:underline" href={KEY_URLS[form.service]} target="_blank" rel="noreferrer">কী কোথায় পাব?</a>}
                </label>
                {form.service === "custom" && (
                  <label className="block text-xs font-bold text-[#344054] sm:col-span-2">API ঠিকানা (https://)
                    <input className={INPUT} value={form.endpoint} onChange={(e) => set({ endpoint: e.target.value })} required />
                  </label>
                )}
                <div className="sm:col-span-2">
                  <span className="mb-1 block text-xs font-bold text-[#344054]">মডেল</span>
                  <ModelPicker provider={form.provider} endpoint={form.endpoint} apiKey={form.api_key} source="personal"
                    canLoad={hasSaved || Boolean(form.api_key)} value={form.model} onChange={(m) => set({ model: m })} />
                </div>
                <p className="text-xs text-[#667085] sm:col-span-2">AI চ্যাটে যা লেখেন ও যে তথ্য দেখেন, তা উত্তর বানাতে এই কোম্পানির কাছে যায়। পরিচিত কোম্পানির কী-ই ব্যবহার করুন।</p>
              </div>
            )}

            <div className="flex flex-wrap items-center gap-2">
              <Btn type="submit" variant="primary" disabled={!!busy || (choice === "own" && !form.model)}>{busy === "save" ? "সংরক্ষণ হচ্ছে…" : "সংরক্ষণ"}</Btn>
              {data.own.has_api_key && (
                <>
                  <Btn type="button" variant="outline" disabled={!!busy} onClick={() => run("test", () => test())}>{busy === "test" ? "পরীক্ষা হচ্ছে…" : "আমার কী পরীক্ষা"}</Btn>
                  <Btn type="button" variant="outline" className="text-[#B42318]" disabled={!!busy} onClick={remove}>আমার কী মুছুন</Btn>
                </>
              )}
            </div>
          </form>
        )}
        {message && <p role="status" className={`mt-3 break-words rounded-lg px-3 py-2 text-xs font-semibold ${message.ok ? "bg-[#ECFDF3] text-[#067647]" : "bg-[#FEF3F2] text-[#B42318]"}`}>{message.text}</p>}
      </section>
    </main>
  );
}
