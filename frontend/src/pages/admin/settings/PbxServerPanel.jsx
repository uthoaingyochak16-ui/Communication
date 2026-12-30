// Settings → SIP নম্বর তালিকা → PBX সার্ভার (user, 20 Dec 2026: "pbx maintain er jonno GUI ... app thakai sob maintain").
// Our own Asterisk PBX on its own Linux server pulls its config from here; this panel sets the carrier (IPTSP), the
// call rules, the extensions, and shows whether the PBX is connected.
import { useEffect, useState } from "react";
import {
  getPbx, givePbxExtensions, makePbxToken, newPbxPassword, previewPbxConfig, savePbx, usePbxAsTrunk,
} from "../../../api/guest.js";
import AfterHoursCard from "./AfterHoursCard.jsx";

const input = "w-full rounded-lg border border-[#D0D5DD] bg-white px-3 py-2 text-[13px] outline-none focus:border-[#2554C7]";
const btn = "rounded-lg border border-[#D0D5DD] bg-white px-3 py-1.5 text-[12px] font-bold text-[#344054] hover:bg-[#F9FAFB] disabled:opacity-50";
const primary = "rounded-lg bg-[#2554C7] px-3 py-1.5 text-[12px] font-bold text-white hover:bg-[#17368F] disabled:opacity-50";
const CARRIER_STATE = { Registered: ["রেজিস্টার্ড", "#027A48"], Rejected: ["প্রত্যাখ্যাত — ইউজারনেম / পাসওয়ার্ড দেখুন", "#D92D20"],
  Unregistered: ["রেজিস্টার্ড নয়", "#B54708"] };

function Field({ label, hint, children }) {
  return (
    <label className="block text-xs font-bold text-[#344054]">{label}
      <div className="mt-1">{children}</div>
      {hint && <span className="mt-0.5 block text-[10.5px] font-normal text-[#98A2B3]">{hint}</span>}
    </label>
  );
}

export default function PbxServerPanel() {
  const [data, setData] = useState(null);
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [token, setToken] = useState("");
  const [pick, setPick] = useState([]);
  const [preview, setPreview] = useState(null);
  const [hidden, setHidden] = useState(false); // no calls.manage_providers → the panel is not shown at all

  const take = (res) => { setData(res.data); setForm(res.data.settings); };
  useEffect(() => {
    getPbx().then(take).catch((err) => (err.response?.status === 403 ? setHidden(true) : setError(err.response?.data?.detail || "লোড করা যায়নি")));
    const timer = setInterval(() => getPbx().then((res) => setData(res.data)).catch(() => {}), 20000);
    return () => clearInterval(timer);
  }, []);

  async function act(key, fn, done = "") {
    setBusy(key);
    setError("");
    setNotice("");
    try {
      const res = await fn();
      if (res?.data?.settings) take(res);
      if (done) setNotice(done);
      return res;
    } catch (err) {
      setError(err.response?.data?.detail || "করা যায়নি");
      return null;
    } finally {
      setBusy("");
    }
  }

  if (hidden) return null;
  return (
    <section id="pbx-server" className="rounded-xl border border-[#E4E7EC] bg-white p-5">
      <h2 className="text-sm font-bold text-[#101828]">PBX সার্ভার (নিজস্ব Asterisk)</h2>
      <p className="mb-3 mt-1 text-[12px] text-[#667085]">
        ক্লিক করে কল: ব্রাউজার → এই PBX → ক্যারিয়ার (IPTSP) → অতিথির মোবাইল / ল্যান্ডলাইন। ক্যারিয়ার, কলের নিয়ম, এক্সটেনশন ও PBX-এর অবস্থা — সব এখান থেকে।
      </p>
      {data && form ? <PbxBody {...{ data, setData, form, setForm, busy, error, notice, token, setToken, pick, setPick, preview, setPreview, act }} />
        : <div className="py-4 text-center text-xs text-[#98A2B3]">{error || "লোড হচ্ছে…"}</div>}
    </section>
  );
}

function PbxBody({ data, setData, form, setForm, busy, error, notice, token, setToken, pick, setPick, preview, setPreview, act }) {
  const st = data.status || {};
  const c = form.carrier;
  const setC = (patch) => setForm((f) => ({ ...f, carrier: { ...f.carrier, ...patch } }));
  const inSync = st.hash && st.hash === data.config_hash;
  const carrier = CARRIER_STATE[st.carrier] || (st.carrier ? [st.carrier, "#475467"] : null);
  const origin = window.location.origin;
  const intl = form.international || { enabled: false, countries: [], max_minutes: 10, prefix: "00" };
  const setI = (patch) => setForm((f) => ({ ...f, international: { ...intl, ...f.international, ...patch } }));
  const countriesText = Array.isArray(intl.countries) ? intl.countries.join(", ") : intl.countries;
  const sameServer = (form.connection || "app") === "app";
  const incoming = form.incoming || { mode: "none", extensions: [] };
  const setIn = (patch) => setForm((f) => ({ ...f, incoming: { ...incoming, ...f.incoming, ...patch } }));
  const usable = data.extensions.filter((e) => !e.problem && e.enabled);
  const wsShown = sameServer ? `${origin.replace(/^http/, "ws")}/pbx/ws` : `wss://${data.settings.domain}:8089/ws`;

  return (
    <div className="space-y-4">
      {/* status */}
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <Tile label="PBX সংযোগ" value={st.connected ? "যুক্ত" : st.at ? "বিচ্ছিন্ন" : "এখনো যুক্ত হয়নি"} tone={st.connected ? "#027A48" : "#D92D20"}
          sub={st.at ? `শেষ খবর ${st.seconds_ago} সেকেন্ড আগে${st.public_ip ? ` · অডিওর IP ${st.public_ip}` : ""}`
            : sameServer ? "সফটওয়্যার চালু হলে PBX নিজে যুক্ত হয় — ধাপ ৩ দেখুন" : "নিচের ধাপ ৩ দেখুন"} />
        <Tile label="সেটিং PBX-এ পৌঁছেছে" value={inSync ? "হ্যাঁ" : "অপেক্ষায়"} tone={inSync ? "#027A48" : "#B54708"}
          sub={inSync ? "সর্বশেষ বদল চালু" : "PBX ~১৫ সেকেন্ডে নিজে নেয়"} />
        <Tile label="ক্যারিয়ার (IPTSP)" value={c.mode === "none" ? "নেই" : carrier ? carrier[0] : "—"} tone={carrier ? carrier[1] : "#475467"}
          sub={c.mode === "none" ? "বাইরের নম্বরে কল যাবে না" : c.mode === "ip" ? "IP দিয়ে সংযোগ" : c.host} />
        <Tile label="এখন কল চলছে" value={String(st.active_calls ?? 0)} tone="#2554C7"
          sub={`অনলাইন এক্সটেনশন: ${(st.online || []).length} · সর্বোচ্চ ${form.max_calls}`} />
      </div>
      {st.error && <div className="rounded-lg bg-[#FEF3F2] px-3 py-2 text-[12px] text-[#D92D20]">PBX জানিয়েছে: {st.error}</div>}
      {st.version && <div className="text-[10.5px] text-[#98A2B3]">{st.version}</div>}

      {/* 1. server + carrier */}
      <section className="rounded-lg border border-[#E4E7EC] p-4">
        <h3 className="mb-3 text-[13px] font-bold text-[#101828]">১. PBX ও ক্যারিয়ার সেটিং</h3>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="PBX কোথায় চলে" hint={sameServer
            ? "সফটওয়্যারের সাথেই চলে; ব্রাউজার এই সফটওয়্যারের লিংক দিয়েই PBX-এ যায় — আলাদা ডোমেইন / TLS সার্টিফিকেট লাগে না"
            : "অন্য Linux সার্ভারে, নিজস্ব ডোমেইন ও TLS সার্টিফিকেট দিয়ে (ধাপ ৩-এর টোকেন লাগে)"}>
            <select className={input} value={form.connection || "app"} onChange={(e) => setForm({ ...form, connection: e.target.value })}>
              <option value="app">এই সফটওয়্যারের সাথে একই সার্ভারে (প্রস্তাবিত)</option>
              <option value="domain">আলাদা সার্ভারে, নিজস্ব ডোমেইনে</option>
            </select>
          </Field>
          {!sameServer && (
            <Field label="PBX ডোমেইন *" hint="PBX সার্ভারের নাম, যেমন pbx.example.com (TLS সার্টিফিকেট এই নামে)">
              <input className={input} value={form.domain} onChange={(e) => setForm({ ...form, domain: e.target.value.trim() })} placeholder="pbx.example.com" />
            </Field>
          )}
          <Field label="সার্ভারের পাবলিক IP (অডিওর জন্য)"
            hint={`খালি = মূল সাইটের পাবলিক IP নিজে বসে${st.public_ip ? ` (এখন: ${st.public_ip})` : ""}। নিজের কম্পিউটারে / অফিসের নেটওয়ার্কে পরীক্ষায় এই কম্পিউটারের LAN IP দিন (যেমন 192.168.1.20)`}>
            <input className={input} value={form.public_ip || ""} onChange={(e) => setForm({ ...form, public_ip: e.target.value.trim() })} placeholder="খালি = মূল সাইটের IP" />
          </Field>
          <Field label="একসাথে সর্বোচ্চ বাইরের কল" hint="এর বেশি হলে নতুন কল ব্যস্ত সংকেত পায়">
            <input type="number" min={1} max={100} className={input} value={form.max_calls} onChange={(e) => setForm({ ...form, max_calls: e.target.value })} />
          </Field>
        </div>
        <label className="mt-3 flex items-center gap-2 text-[13px] text-[#344054]">
          <input type="checkbox" className="h-4 w-4" checked={form.allow_landline} onChange={(e) => setForm({ ...form, allow_landline: e.target.checked })} />
          বাংলাদেশের ল্যান্ডলাইনেও কল যাবে (মোবাইল সবসময়)
        </label>

        <div className="mt-3 rounded-lg border border-[#E4E7EC] bg-[#F9FAFB] p-3">
          <label className="flex items-center gap-2 text-[13px] font-bold text-[#344054]">
            <input type="checkbox" className="h-4 w-4" checked={Boolean(intl.enabled)} onChange={(e) => setI({ enabled: e.target.checked })} />
            বিদেশি নম্বরেও কল যাবে
          </label>
          <p className="mt-1 text-[11px] text-[#667085]">
            শুধু নিচে লেখা দেশের কোডে কল যায়; অন্য দেশ ডায়াল হয় না। বিদেশি কলে খরচ বেশি — ক্যারিয়ারে বিদেশি কল চালু আছে কি না ও রেট জেনে নিন।
            অতিথির নম্বর +দেশের কোড দিয়ে লিখুন (যেমন +919876543210 বা 00919876543210)।
          </p>
          {intl.enabled && (
            <div className="mt-2 grid gap-3 sm:grid-cols-3">
              <Field label="দেশের কোড *" hint="কমা দিয়ে, যেমন 91, 971, 966, 44, 1">
                <input className={input} value={countriesText} onChange={(e) => setI({ countries: e.target.value })} placeholder="91, 971, 966" />
              </Field>
              <Field label="একটি কল সর্বোচ্চ (মিনিট)" hint="এর পর কল নিজে কেটে যায় (খরচ সীমা)">
                <input type="number" min={1} max={120} className={input} value={intl.max_minutes} onChange={(e) => setI({ max_minutes: e.target.value })} />
              </Field>
              <Field label="দেশের কোডের আগে ক্যারিয়ারকে কী পাঠাবে">
                <select className={input} value={intl.prefix} onChange={(e) => setI({ prefix: e.target.value })}>
                  <option value="00">00 (যেমন 00919876543210)</option>
                  <option value="+">+ (যেমন +919876543210)</option>
                  <option value="">কিছু না (যেমন 919876543210)</option>
                </select>
              </Field>
            </div>
          )}
        </div>

        <div className="mt-4 grid gap-3 sm:grid-cols-2">
          <Field label="ক্যারিয়ার সংযোগের ধরন">
            <select className={input} value={c.mode} onChange={(e) => setC({ mode: e.target.value })}>
              <option value="none">এখনো নেই (শুধু ভেতরের কল)</option>
              <option value="register">ইউজারনেম + পাসওয়ার্ড (রেজিস্ট্রেশন)</option>
              <option value="ip">IP দিয়ে (ক্যারিয়ার আমাদের সার্ভারের IP অনুমতি দেয়)</option>
            </select>
          </Field>
          {c.mode !== "none" && (
            <>
              <Field label="ক্যারিয়ারের সার্ভার *" hint="host বা IP, যেমন sip.carrier.com.bd">
                <input className={input} value={c.host} onChange={(e) => setC({ host: e.target.value.trim() })} />
              </Field>
              <Field label="পোর্ট / ট্রান্সপোর্ট">
                <div className="flex gap-2">
                  <input type="number" className={input} value={c.port} onChange={(e) => setC({ port: e.target.value })} />
                  <select className={input} value={c.transport} onChange={(e) => setC({ transport: e.target.value })}>
                    <option value="udp">UDP</option><option value="tcp">TCP</option>
                  </select>
                </div>
              </Field>
              {c.mode === "register" && (
                <>
                  <Field label="ক্যারিয়ারের ইউজারনেম *">
                    <input className={input} value={c.username} autoComplete="off" onChange={(e) => setC({ username: e.target.value.trim() })} />
                  </Field>
                  <Field label="ক্যারিয়ারের পাসওয়ার্ড *" hint="এনক্রিপ্ট করে রাখা হয়; পরে দেখানো হয় না">
                    <input type="password" className={input} value={c.password} autoComplete="new-password" onChange={(e) => setC({ password: e.target.value })} />
                  </Field>
                </>
              )}
              <Field label="কলার আইডি (ঐচ্ছিক)" hint="ক্যারিয়ারের দেওয়া নম্বর; খালি = ক্যারিয়ার নিজে বসায়">
                <input className={input} value={c.caller_id} onChange={(e) => setC({ caller_id: e.target.value })} placeholder="09XXXXXXXXX" />
              </Field>
              <Field label="ক্যারিয়ারকে নম্বর পাঠানোর ধরন" hint="ক্যারিয়ার যেভাবে চায়">
                <select className={input} value={c.number_format} onChange={(e) => setC({ number_format: e.target.value })}>
                  <option value="local">01XXXXXXXXX</option><option value="intl">8801XXXXXXXXX</option><option value="plus">+8801XXXXXXXXX</option>
                </select>
              </Field>
              <Field label="নম্বরের আগে কোড (ঐচ্ছিক)" hint="ক্যারিয়ার চাইলে, যেমন 9 বা 101#; খালি = কিছু না (দেশের নম্বরে)">
                <input className={input} value={c.dial_prefix || ""} onChange={(e) => setC({ dial_prefix: e.target.value.trim() })} placeholder="" />
              </Field>
            </>
          )}
        </div>
        {c.mode !== "none" && (
          <div className="mt-3 rounded-lg border border-[#E4E7EC] bg-[#F9FAFB] p-3">
            <div className="text-[13px] font-bold text-[#344054]">ক্যারিয়ার থেকে আসা (ইনকামিং) কল</div>
            <div className="mt-2 flex flex-wrap gap-4 text-[13px] text-[#344054]">
              <label className="flex items-center gap-2"><input type="radio" checked={incoming.mode !== "ring"} onChange={() => setIn({ mode: "none" })} />ধরা হবে না (কেটে যাবে)</label>
              <label className="flex items-center gap-2"><input type="radio" checked={incoming.mode === "ring"} onChange={() => setIn({ mode: "ring" })} />নিচের এক্সটেনশনগুলোতে একসাথে বাজবে</label>
            </div>
            {incoming.mode === "ring" && (
              <div className="mt-2 flex flex-wrap gap-3">
                {usable.map((e) => (
                  <label key={e.extension} className="flex items-center gap-1.5 text-[12px] text-[#344054]">
                    <input type="checkbox" checked={(incoming.extensions || []).includes(e.extension)}
                      onChange={(ev) => setIn({ extensions: ev.target.checked
                        ? [...(incoming.extensions || []), e.extension] : (incoming.extensions || []).filter((x) => x !== e.extension) })} />
                    {e.extension} · {e.name}
                  </label>
                ))}
                {usable.length === 0 && <span className="text-[11px] text-[#98A2B3]">আগে ধাপ ২-এ এক্সটেনশন দিন</span>}
              </div>
            )}
            <p className="mt-1 text-[11px] text-[#667085]">যাঁর ব্রাউজারে সফটওয়্যার খোলা ও অনলাইন, তাঁর কাছে কল আসে; ৩০ সেকেন্ডে কেউ না ধরলে যাঁরা কল ফরওয়ার্ড দিয়েছেন তাঁদের সেই নম্বরে যায়; তাতেও না ধরলে কলকারী ব্যস্ত সংকেত পান (নিচে "ব্যস্ত বা না ধরলে" ভয়েস চালু থাকলে ভয়েস শোনেন)।</p>
          </div>
        )}
        {c.mode !== "none" && (
          <AfterHoursCard hours={form.after_hours} saved={data.settings.after_hours} officeOpen={data.office_open} act={act} busy={busy}
            set={(patch) => setForm((f) => ({ ...f, after_hours: { ...f.after_hours, ...patch } }))}
            users={[...data.extensions, ...data.without].sort((a, b) => a.name.localeCompare(b.name))}
            onVoices={(res) => {
              const saved = res.data.settings.after_hours;
              const kept = (id, other) => (saved.voices.some((v) => v.id === id) ? id : other);
              setData(res.data); // only the voices change in the form: what is typed or chosen but not saved stays
              setForm((f) => ({ ...f, after_hours: { ...f.after_hours, voices: saved.voices,
                greeting: kept(f.after_hours.greeting, saved.greeting),
                holiday_greeting: kept(f.after_hours.holiday_greeting, ""),
                no_answer_greeting: kept(f.after_hours.no_answer_greeting, "") } }));
            }} />
        )}

        <div className="mt-4 flex flex-wrap gap-2">
          <button type="button" className={primary} disabled={Boolean(busy)} onClick={() => act("save", () => savePbx(form), "সংরক্ষিত — PBX ~১৫ সেকেন্ডে নিজে নিয়ে নেবে।")}>
            {busy === "save" ? "সংরক্ষণ হচ্ছে…" : "সংরক্ষণ"}
          </button>
          {!data.trunk_is_pbx && (
            <button type="button" className={btn} disabled={Boolean(busy) || (data.settings.connection === "domain" && !data.settings.domain)}
              title={data.settings.connection === "domain" && !data.settings.domain ? "আগে ডোমেইন সংরক্ষণ করুন" : ""}
              onClick={() => act("trunk", usePbxAsTrunk, "এখন থেকে সফটওয়্যারের কল এই PBX দিয়ে যাবে।")}>
              এই PBX-কে SIP ট্রাঙ্ক বানান
            </button>
          )}
        </div>
        {data.trunk_is_pbx
          ? <p className="mt-2 text-[11px] text-[#027A48]">সফটওয়্যারের SIP ট্রাঙ্ক = এই PBX ({wsShown})।</p>
          : <p className="mt-2 text-[11px] text-[#B54708]">সফটওয়্যারের কল এখনো এই PBX দিয়ে যায় না — সংরক্ষণের পর উপরের বোতাম চাপুন।</p>}
      </section>

      {/* 2. extensions */}
      <section className="rounded-lg border border-[#E4E7EC] p-4">
        <h3 className="mb-1 text-[13px] font-bold text-[#101828]">২. এক্সটেনশন (কে এই PBX দিয়ে কল করবেন)</h3>
        <p className="mb-3 text-[11px] text-[#667085]">"SIP নম্বর তালিকা" ট্যাবের নম্বরগুলোই PBX-এর এক্সটেনশন। এখান থেকে একসাথে এক্সটেনশন ও শক্ত পাসওয়ার্ড দেওয়া যায় (1000-1099)।</p>
        <div className="mb-3 flex flex-wrap items-end gap-2">
          <select multiple aria-label="এক্সটেনশন ছাড়া ইউজার" className={`${input} h-24 max-w-sm`} value={pick}
            onChange={(e) => setPick([...e.target.selectedOptions].map((o) => o.value))}>
            {data.without.map((u) => <option key={u.user_id} value={u.user_id}>{u.name}</option>)}
          </select>
          <button type="button" className={primary} disabled={!pick.length || Boolean(busy) || !data.trunk_is_pbx}
            title={data.trunk_is_pbx ? "" : "আগে এই PBX-কে SIP ট্রাঙ্ক বানান"}
            onClick={() => act("ext", () => givePbxExtensions(pick), "এক্সটেনশন দেওয়া হলো।").then(() => setPick([]))}>
            বাছা {pick.length} জনকে এক্সটেনশন দিন
          </button>
        </div>
        <div className="overflow-x-auto rounded-lg border border-[#E4E7EC]">
          <table className="w-full text-left text-[12px]">
            <thead className="bg-[#F9FAFB] text-[10.5px] font-bold text-[#667085]">
              <tr><th className="px-3 py-2">এক্সটেনশন</th><th className="px-3 py-2">ইউজার</th><th className="px-3 py-2">অবস্থা</th><th className="px-3 py-2" /></tr>
            </thead>
            <tbody>
              {data.extensions.map((e) => (
                <tr key={e.user_id} className="border-t border-[#F2F4F7]">
                  <td className="px-3 py-2 font-mono font-bold text-[#2554C7]">{e.extension}</td>
                  <td className="px-3 py-2">{e.name}
                    {e.forward && <span className="block text-[11px] text-[#667085]">ফরওয়ার্ড: {e.forward.to} ({e.forward.when === "always" ? "সবসময়" : "না ধরলে"})</span>}
                  </td>
                  <td className="px-3 py-2">
                    {e.problem ? <span className="text-[#D92D20]">{e.problem}</span>
                      : !e.enabled ? <span className="text-[#98A2B3]">বন্ধ</span>
                        : <span className={e.online ? "text-[#027A48]" : "text-[#667085]"}>{e.online ? "● অনলাইন" : "○ অফলাইন"}</span>}
                  </td>
                  <td className="px-3 py-2 text-right">
                    <button type="button" className="rounded-md px-2 py-1 text-[11px] font-bold text-[#2554C7] hover:bg-[#EEF4FF] disabled:opacity-50" disabled={Boolean(busy)}
                      onClick={() => act(`pw:${e.user_id}`, () => newPbxPassword(e.user_id), `${e.name}: নতুন পাসওয়ার্ড দেওয়া হলো (ব্রাউজার নিজে নেয়)।`)}>
                      নতুন পাসওয়ার্ড
                    </button>
                  </td>
                </tr>
              ))}
              {data.extensions.length === 0 && <tr><td colSpan={4} className="px-3 py-4 text-center text-[#98A2B3]">এখনো কোনো এক্সটেনশন নেই</td></tr>}
            </tbody>
          </table>
        </div>
      </section>

      {/* 3. connect the PBX server */}
      <section className="rounded-lg border border-[#E4E7EC] p-4">
        <h3 className="mb-1 text-[13px] font-bold text-[#101828]">৩. PBX সার্ভার যুক্ত করা</h3>
        {sameServer ? (
          <div className="text-[11px] text-[#667085]">
            <p>কিছু লিখতে বা কপি করতে হয় না: সফটওয়্যার Docker দিয়ে চালু হলে (<code>update-app.ps1</code> বা <code>docker compose up -d</code>) PBX-ও চালু হয়, নিজে যুক্ত হয় আর ~১৫ সেকেন্ডে এখানকার সেটিং নেয়।
              {data.local_link ? " এই সার্ভারে PBX-এর সংযোগ-চাবি তৈরি আছে।" : " (এই কম্পিউটারে সফটওয়্যার Docker ছাড়া চলছে — PBX এখানে চলবে না।)"}</p>
            <p className="mt-1">সার্ভারের ফায়ারওয়ালে খোলা থাকতে হবে: অডিওর জন্য <b>UDP 10000–10199</b>, আর ক্যারিয়ারের জন্য <b>5060</b> (শুধু ক্যারিয়ারের IP-কে দিলে নিরাপদ)। ব্রাউজার PBX-এ যায় এই সফটওয়্যারের লিংক দিয়েই (HTTPS)।</p>
          </div>
        ) : (
          <>
            <p className="mb-2 text-[11px] text-[#667085]">
              আলাদা PBX সার্ভার (Linux, পাবলিক IP) নিজে HTTPS দিয়ে এই সফটওয়্যার থেকে সেটিং নেয়। টোকেন বানালে পুরোনোটা আর কাজ করে না।
              {data.token_set ? " একটি টোকেন আগে বানানো আছে।" : ""}
            </p>
            <button type="button" className={btn} disabled={Boolean(busy)}
              onClick={() => act("token", makePbxToken).then((res) => res && setToken(res.data.token))}>
              {data.token_set ? "নতুন টোকেন বানান" : "টোকেন বানান"}
            </button>
            {token && (
              <div className="mt-2">
                <p className="mb-1 text-[11px] font-bold text-[#B54708]">এখনই কপি করুন — টোকেন আর দেখানো হবে না। PBX সার্ভারের .env.config-এ বসান:</p>
                <pre className="overflow-x-auto rounded-lg bg-[#101828] p-3 text-[11px] text-[#ECFDF3]">{`PBX_DOMAIN=${data.settings.domain || "pbx.example.com"}
PBX_TLS_BIND_IP=0.0.0.0
PBX_APP_URL=${origin}
PBX_SYNC_TOKEN=${token}`}</pre>
                {!origin.startsWith("https://") && (
                  <p className="mt-1 text-[11px] font-bold text-[#D92D20]">
                    এই ঠিকানা https:// নয় — PBX এটা নেবে না। সফটওয়্যারের আসল https ঠিকানা (যে লিংকে সবাই খোলে) PBX_APP_URL-এ বসান।
                  </p>
                )}
                <p className="mt-1 text-[11px] text-[#667085]">ডোমেইনের TLS সার্টিফিকেট <code>pbx/certs/fullchain.pem</code> ও <code>privkey.pem</code>-এ দিন, তারপর PBX সার্ভারে: <code>docker compose --env-file .env.config -f docker-compose.yml -f docker-compose.prod.yml up -d --build asterisk</code></p>
              </div>
            )}
          </>
        )}
        <details className="mt-3" onToggle={(e) => e.currentTarget.open && !preview && previewPbxConfig().then((res) => setPreview(res.data)).catch(() => {})}>
          <summary className="cursor-pointer text-[11px] font-bold text-[#2554C7]">PBX যে কনফিগ পায় তা দেখুন (পাসওয়ার্ড লুকানো)</summary>
          {preview && Object.entries(preview).map(([name, text]) => (
            <div key={name} className="mt-2">
              <div className="text-[11px] font-bold text-[#344054]">{name}</div>
              <pre className="max-h-64 overflow-auto rounded-lg bg-[#F9FAFB] p-2 text-[10.5px] text-[#344054]">{text}</pre>
            </div>
          ))}
        </details>
      </section>

      {notice && <div className="rounded-lg bg-[#ECFDF3] px-3 py-2 text-[12px] text-[#027A48]">{notice}</div>}
      {error && <div className="rounded-lg bg-[#FEF3F2] px-3 py-2 text-[12px] text-[#D92D20]">{error}</div>}
    </div>
  );
}

function Tile({ label, value, sub, tone }) {
  return (
    <div className="rounded-lg border border-[#E4E7EC] bg-white p-3">
      <div className="text-[10.5px] font-bold text-[#667085]">{label}</div>
      <div className="qf-tone mt-0.5 text-[15px] font-bold" style={{ "--tone": tone }}>{value}</div>
      <div className="mt-0.5 text-[10.5px] leading-snug text-[#98A2B3]">{sub}</div>
    </div>
  );
}
