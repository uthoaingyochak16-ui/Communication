import { useCallback, useEffect, useState } from "react";
import { listCallProviders, saveCallProviders } from "../../../api/guest.js";
import { useAutosave } from "../../../hooks/useAutosave.js";

/**
 * The company's SIP trunk (server, domain, STUN/TURN, dial rule) — Super Admin only. Opened as a pop-up from
 * Settings → SIP নম্বর তালিকা ("SIP ট্রাঙ্ক"), where an admin / Super Admin also gives each user their number.
 */
function newProvider() {
  return {
    id: Math.random().toString(36).slice(2, 10),
    type: "sip",
    mode: "webrtc",
    name: "SIP Provider",
    ws_url: "wss://sip.provider.com.bd:7443/ws",
    domain: "sip.provider.com.bd",
    uri_template: "sip:{phone_local}@{domain}",
    country_code: "+880",
    ice_servers: "stun:stun.l.google.com:19302",
    turn_username: "",
    turn_password: "",
    shared_username: "",
    shared_password: "",
    accounts: {},
    enabled: true,
  };
}

function toEditable(p) {
  return { ...p, ice_servers: Array.isArray(p.ice_servers) ? p.ice_servers.join("\n") : p.ice_servers || "", accounts: p.accounts || {} };
}

function problem(p) {
  if (!String(p.name || "").trim()) return "নাম দিন";
  if (!/^wss?:\/\/\S+/i.test(p.ws_url || "") && p.ws_url !== "/pbx/ws") return "WebSocket (WSS) ঠিকানা wss://… দিন";
  if (!/^[a-z0-9.-]+(:\d+)?$/i.test(p.domain || "")) return "SIP ডোমেইন দিন (যেমন sip.provider.com.bd)";
  if (!/^sips?:/i.test(p.uri_template || "")) return "ডায়াল টেমপ্লেট sip: দিয়ে শুরু হতে হবে";
  return "";
}

const input = "w-full rounded-lg border border-[#D0D5DD] bg-white px-2 py-1.5 text-[12px] outline-none focus:border-[#2554C7]";

export default function CallProvidersSection({ onBack, embedded = false }) {
  const [state, setState] = useState(null);
  const [loadError, setLoadError] = useState("");

  useEffect(() => {
    listCallProviders()
      .then((r) => setState({
        providers: r.data.providers.filter((p) => p.mode === "webrtc").map(toEditable),
        legacy: r.data.providers.filter((p) => p.mode !== "webrtc"),
        default_provider_id: r.data.default_provider_id,
      }))
      .catch((err) => setLoadError(err.response?.data?.detail || "লোড করা যায়নি"));
  }, []);

  const problems = (state?.providers || []).map(problem);
  const valid = state && problems.every((x) => !x);

  const save = useCallback(async (current) => {
    // old tel:/API providers are removed — calls now go through SIP only
    await saveCallProviders({ providers: current.providers, default_provider_id: current.default_provider_id });
  }, []);
  const { isSaving, isSaved, saveError } = useAutosave(state, save, 900, Boolean(valid));

  function update(id, patch) {
    setState((s) => ({ ...s, providers: s.providers.map((p) => (p.id === id ? { ...p, ...patch } : p)) }));
  }
  function remove(id) {
    if (!confirm("এই SIP প্রোভাইডার মুছে ফেলবেন?")) return;
    setState((s) => {
      const providers = s.providers.filter((p) => p.id !== id);
      return { ...s, providers, default_provider_id: s.default_provider_id === id ? providers[0]?.id || "" : s.default_provider_id };
    });
  }
  function add() {
    const p = newProvider();
    setState((s) => ({ ...s, providers: [...s.providers, p], default_provider_id: s.default_provider_id || p.id }));
  }

  const Wrapper = embedded ? EmbeddedFrame : PageFrame;
  return (
    <Wrapper onBack={onBack}>
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <h2 className="text-sm font-bold text-[#101828]">সরাসরি কল — SIP ট্রাঙ্ক</h2>
            <p className="mt-1 text-[12px] text-[#667085]">প্রতিষ্ঠানের SIP ট্রাঙ্কের মূল তথ্য এখানে (শুধু সুপার এডমিন)। কোন ইউজারের কোন নম্বর (এক্সটেনশন) তা এডমিন / সুপার এডমিন "SIP নম্বর তালিকা"-য় সেট করেন — সবাই একই ট্রাঙ্কে, কিন্তু প্রত্যেকের নম্বর আলাদা।</p>
          </div>
          <span className="text-[11px] font-semibold">
            {isSaving ? <span className="text-[#667085]">সংরক্ষণ হচ্ছে…</span>
              : saveError ? <span className="text-[#D92D20]">{saveError}</span>
              : !valid && state ? <span className="text-[#B54708]">অসম্পূর্ণ — সংরক্ষণ হবে না</span>
              : isSaved ? <span className="text-[#027A48]">✓ স্বয়ংক্রিয়ভাবে সংরক্ষিত</span> : null}
          </span>
        </div>

        {loadError && <div className="mt-3 rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs text-[#D92D20]">{loadError}</div>}
        {!state && !loadError && <div className="py-6 text-center text-xs text-[#98A2B3]">লোড হচ্ছে…</div>}
        {state?.legacy?.length > 0 && (
          <div className="mt-3 rounded-lg bg-[#FFFAEB] px-3 py-2 text-[11px] text-[#B54708]">
            আগের tel:/API প্রোভাইডার ({state.legacy.map((p) => p.name).join(", ")}) আর ব্যবহার হবে না — প্রথমবার সংরক্ষণের সময় সরিয়ে দেওয়া হবে।
          </div>
        )}

        {state && (
          <div className="mt-4 space-y-3">
            {state.providers.length === 0 && (
              <div className="rounded-xl border border-dashed border-[#D0D5DD] py-6 text-center text-xs text-[#98A2B3]">কোনো SIP ট্রাঙ্ক নেই — নিচে “+ SIP ট্রাঙ্ক যোগ করুন” চাপুন।</div>
            )}
            {state.providers.map((p, index) => (
              <div key={p.id} className={`rounded-xl border p-3 ${p.enabled ? "border-[#E4E7EC]" : "border-[#E4E7EC] bg-[#F9FAFB] opacity-70"}`}>
                <div className="flex flex-wrap items-center gap-2">
                  <input className={`${input} !w-auto min-w-0 flex-1 font-semibold`} value={p.name} onChange={(e) => update(p.id, { name: e.target.value })} placeholder="প্রোভাইডারের নাম" />
                  <label className="flex items-center gap-1 text-[11px] font-semibold text-[#344054]">
                    <input type="radio" name="default-provider" checked={state.default_provider_id === p.id} onChange={() => setState((s) => ({ ...s, default_provider_id: p.id }))} /> ডিফল্ট
                  </label>
                  <label className="flex items-center gap-1 text-[11px] font-semibold text-[#344054]">
                    <input type="checkbox" checked={p.enabled !== false} onChange={(e) => update(p.id, { enabled: e.target.checked })} /> চালু
                  </label>
                  <button type="button" onClick={() => remove(p.id)} className="rounded-full px-2 py-0.5 text-[11px] font-bold text-[#D92D20] hover:bg-[#FEF3F2]">মুছুন</button>
                </div>

                <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
                  <Labeled label="WebSocket সার্ভার (WSS)">
                    <input className={`${input} font-mono`} value={p.ws_url} onChange={(e) => update(p.id, { ws_url: e.target.value })} placeholder="wss://sip.provider.com.bd:7443/ws" />
                  </Labeled>
                  <Labeled label="SIP ডোমেইন / realm">
                    <input className={`${input} font-mono`} value={p.domain} onChange={(e) => update(p.id, { domain: e.target.value })} placeholder="sip.provider.com.bd" />
                  </Labeled>
                  <Labeled label="ডায়াল টেমপ্লেট">
                    <input className={`${input} font-mono`} value={p.uri_template} onChange={(e) => update(p.id, { uri_template: e.target.value })} />
                  </Labeled>
                  <Labeled label="দেশের কোড">
                    <input className={input} value={p.country_code || ""} onChange={(e) => update(p.id, { country_code: e.target.value })} placeholder="+880" />
                  </Labeled>
                  <Labeled label="STUN / TURN সার্ভার (প্রতি লাইনে একটি)" className="sm:col-span-2">
                    <textarea rows={2} className={`${input} font-mono`} value={p.ice_servers} onChange={(e) => update(p.id, { ice_servers: e.target.value })} />
                  </Labeled>
                  <Labeled label="TURN ইউজারনেম (ঐচ্ছিক)">
                    <input className={input} value={p.turn_username || ""} onChange={(e) => update(p.id, { turn_username: e.target.value })} />
                  </Labeled>
                  <Labeled label="TURN পাসওয়ার্ড (ঐচ্ছিক)">
                    <input type="password" className={input} value={p.turn_password || ""} onChange={(e) => update(p.id, { turn_password: e.target.value })} />
                  </Labeled>
                </div>

                {problems[index] && <div className="mt-1.5 text-[11px] font-semibold text-[#B54708]">⚠ {problems[index]}</div>}
              </div>
            ))}

            {state.providers.length === 0 && (
              <button type="button" onClick={add} className="rounded-full border border-dashed border-[#2554C7] px-3 py-1.5 text-[11px] font-bold text-[#2554C7] hover:bg-[#EEF4FF]">+ SIP ট্রাঙ্ক যোগ করুন</button>
            )}


            <div className="space-y-1.5 rounded-xl bg-[#F5F8FF] p-3 text-[11px] leading-5 text-[#475467]">
              <div><b>প্রোভাইডারের কাছ থেকে যা লাগবে:</b> WebRTC/WSS SIP ঠিকানা (যেমন <code>wss://sip.provider.com.bd:7443/ws</code>), SIP ডোমেইন, আর প্রত্যেক বাণীবাহকের জন্য আলাদা এক্সটেনশন + পাসওয়ার্ড (এডমিন "SIP নম্বর তালিকা"-য় সেট করবেন)। প্রোভাইডারকে বলুন “WebRTC (SIP over WebSocket) চালু করে দিন”।</div>
              <div><b>ডায়াল টেমপ্লেট:</b> <code>{"{phone_local}"}</code> = 01…, <code>{"{phone}"}</code> = +8801…, <code>{"{phone_e164}"}</code> = 8801…, <code>{"{domain}"}</code> = SIP ডোমেইন। প্রোভাইডার prefix চাইলে যেমন <code>sip:9{"{phone_local}"}@{"{domain}"}</code>।</div>
              <div><b>শর্ত:</b> সফটওয়্যারটি HTTPS-এ চলতে হবে এবং ব্রাউজারকে মাইক্রোফোনের অনুমতি দিতে হবে। অফিসের নেটওয়ার্কে NAT থাকলে TURN সার্ভার দিন।</div>
              <div>কল শেষ হলে করণীয়ের ফর্মে কল ধরেছে কি না ও কলের সময়কাল নিজে থেকেই বসে যায় — শুধু নোট লিখে কল লগ সংরক্ষণ করুন।</div>
            </div>
          </div>
        )}
    </Wrapper>
  );
}

function PageFrame({ onBack, children }) {
  return (
    <main className="mx-auto max-w-3xl px-3 py-3">
      <button onClick={onBack} className="back-button mb-4">সেটিংসে ফিরে যান</button>
      <section className="rounded-xl border border-[#E4E7EC] bg-white p-5">{children}</section>
    </main>
  );
}

function EmbeddedFrame({ children }) {
  return <div>{children}</div>;
}

function Labeled({ label, className = "", children }) {
  return (
    <label className={`block ${className}`}>
      <span className="mb-0.5 block text-[10px] font-bold uppercase tracking-wide text-[#667085]">{label}</span>
      {children}
    </label>
  );
}
