import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getMySip, getSipSession, setMyForward } from "../../../api/guest.js";
import { incomingEnabled, setIncomingEnabled } from "../../../utils/callStore.js";
import { RINGTONES, currentRingtone, ownRingtoneName, saveOwnRingtone, setRingtone, startRing, stopRing } from "../../../utils/ringtone.js";

/**
 * Settings → আমার SIP নম্বর: the number (extension) an admin / Super Admin set for this user — read only.
 * Users do not set their own number any more (Settings → SIP নম্বর তালিকা).
 */
export default function MySipSection({ onBack, canSetTrunk = false }) {
  const [data, setData] = useState(null);
  const [message, setMessage] = useState(null); // { ok, text }
  const [testing, setTesting] = useState(false);
  const [incomingOn, setIncomingOn] = useState(incomingEnabled);

  function toggleIncoming(on) {
    setIncomingOn(on);
    setIncomingEnabled(on);
    // the call card can also pop up as a system notice while this tab is in the background
    if (on && typeof Notification !== "undefined" && Notification.permission === "default") {
      Notification.requestPermission().catch(() => {});
    }
  }

  useEffect(() => {
    getMySip().then((res) => setData(res.data)).catch((err) => setMessage({ ok: false, text: err.response?.data?.detail || "লোড করা যায়নি" }));
  }, []);

  // register with the trunk once — proves server, number and password are right
  async function test() {
    setTesting(true);
    setMessage(null);
    try {
      const sp = await import("../../../utils/softphone.js");
      await sp.checkMicrophone();
      const { data: session } = await getSipSession(data.trunk.id);
      await sp.ensureRegistered(session);
      setMessage({ ok: true, text: `✓ সংযোগ ঠিক আছে — ${session.username}@${session.domain} রেজিস্টার হয়েছে। এখন অতিথির প্রোফাইল থেকে কল করতে পারবেন।` });
    } catch (err) {
      setMessage({ ok: false, text: err.response?.data?.detail || err.message || "সংযোগ হয়নি" });
    } finally {
      setTesting(false);
    }
  }

  const account = data?.account;
  return (
    <main className="mx-auto max-w-xl px-3 py-3">
      <button onClick={onBack} className="back-button mb-4">সেটিংসে ফিরে যান</button>
      <section className="rounded-xl border border-[#E4E7EC] bg-white p-5">
        <h2 className="text-sm font-bold text-[#101828]">আমার SIP নম্বর</h2>
        <p className="mt-1 text-[12px] text-[#667085]">
          প্রতিষ্ঠানের SIP ট্রাঙ্কে আপনার নম্বর (এক্সটেনশন) — এডমিন / সুপার এডমিন সেট করে দেন। এই নম্বর দিয়েই অতিথিকে কল করবেন।
        </p>
        {!data && !message && <div className="py-6 text-center text-xs text-[#98A2B3]">লোড হচ্ছে…</div>}

        {data && !data.trunk && (canSetTrunk ? (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg bg-[#EEF4FF] px-3 py-2 text-[12px] text-[#1D3FA8]">
            <span>SIP ট্রাঙ্ক এখনো সেট করা হয়নি। আপনিই সেট করতে পারেন (SIP নম্বর তালিকা → SIP ট্রাঙ্ক)।</span>
            <Link to="/admin/settings?open=sip-numbers" className="rounded-md bg-[#2554C7] px-2.5 py-1 font-bold text-white hover:bg-[#17368F]">SIP নম্বর তালিকা →</Link>
          </div>
        ) : (
          <div className="mt-3 rounded-lg bg-[#FFFAEB] px-3 py-2 text-[12px] text-[#B54708]">SIP ট্রাঙ্ক এখনো সেট করা হয়নি। সুপার এডমিন সেট করলে এডমিন আপনার নম্বর দিয়ে দেবেন।</div>
        ))}

        {data?.trunk && !account && (
          <div className="mt-3 rounded-lg bg-[#FFFAEB] px-3 py-2 text-[12px] text-[#B54708]">
            আপনাকে এখনো SIP নম্বর দেওয়া হয়নি — এডমিন / সুপার এডমিনকে বলুন।
            {canSetTrunk && <> <Link to="/admin/settings?open=sip-numbers" className="font-bold underline">SIP নম্বর তালিকা</Link></>}
          </div>
        )}

        {data?.trunk && account && (
          <div className="mt-4 space-y-2">
            <dl className="divide-y divide-[#F2F4F7] rounded-lg border border-[#E4E7EC] text-[13px]">
              <Row label="ট্রাঙ্ক">{data.trunk.name} <span className="font-mono text-[#667085]">({data.trunk.domain})</span></Row>
              <Row label="SIP নম্বর"><span className="font-mono font-bold text-[#2554C7]">{account.username}</span></Row>
              <Row label="কলারের নাম">{account.display_name || "—"}</Row>
              <Row label="অবস্থা">
                {account.enabled
                  ? <span className="font-semibold text-[#027A48]">চালু</span>
                  : <span className="font-semibold text-[#D92D20]">বন্ধ — এখন কল করা যাবে না (এডমিন চালু করবেন)</span>}
              </Row>
            </dl>
            {account.enabled && (
              <label className="flex cursor-pointer items-start gap-2 rounded-lg border border-[#E4E7EC] px-3 py-2 text-[12px] text-[#344054]">
                <input type="checkbox" className="mt-0.5" checked={incomingOn} onChange={(e) => toggleIncoming(e.target.checked)} />
                <span>
                  <span className="font-bold">এই ব্রাউজারে ইনকামিং কল গ্রহণ</span>
                  <span className="block text-[#667085]">চালু থাকলে সফটওয়্যার খোলা থাকা অবস্থায় কেউ আপনার SIP নম্বরে কল করলে রিং বাজবে ও কলের কার্ড আসবে (ধরুন / কেটে দিন)। শুধু এই ব্রাউজারের জন্য।</span>
                </span>
              </label>
            )}
            {account.enabled && incomingOn && <RingtoneRow />}
            {account.enabled && data.forward && <ForwardRow saved={data.forward} onSaved={setData} />}
            {account.enabled && (
              <div className="flex justify-end">
                <button type="button" onClick={test} disabled={testing}
                  className="rounded-lg border border-[#2554C7] px-4 py-2 text-xs font-bold text-[#2554C7] hover:bg-[#EEF4FF] disabled:opacity-50">
                  {testing ? "পরীক্ষা হচ্ছে…" : "সংযোগ পরীক্ষা"}
                </button>
              </div>
            )}
          </div>
        )}
        {message && <div className={`mt-3 rounded-lg px-3 py-2 text-[12px] ${message.ok ? "bg-[#ECFDF3] text-[#027A48]" : "bg-[#FEF3F2] text-[#D92D20]"}`}>{message.text}</div>}
      </section>
    </main>
  );
}

const small = "inline-flex min-h-[40px] cursor-pointer items-center rounded-lg border border-[#D0D5DD] bg-white px-3 text-[12px] font-bold text-[#344054] hover:bg-[#F9FAFB] focus-within:ring-2 focus-within:ring-[#2554C7]/40";

/** কল ফরওয়ার্ড: calls to this person's extension go on to another number. Kept in the PBX, so it works with the browser closed. */
function ForwardRow({ saved, onSaved }) {
  const [when, setWhen] = useState(saved.when);
  const [to, setTo] = useState(saved.to);
  const [state, setState] = useState({}); // { busy, ok, error }
  const save = async (e) => {
    e.preventDefault();
    setState({ busy: true });
    try {
      const { data } = await setMyForward({ when, to });
      onSaved(data);
      setTo(data.forward.to);
      setState({ ok: when === "off" ? "কল ফরওয়ার্ড বন্ধ হয়েছে" : `সংরক্ষিত — ~১৫ সেকেন্ড পর থেকে ${data.forward.to} নম্বরে যাবে` });
    } catch (err) { setState({ error: err.response?.data?.detail || "সংরক্ষণ করা যায়নি" }); }
  };
  return (
    <form onSubmit={save} className="rounded-lg border border-[#E4E7EC] px-3 py-2 text-[12px] text-[#344054]">
      <label htmlFor="forward-when" className="font-bold">কল ফরওয়ার্ড</label>
      <div className="mt-1 flex flex-wrap items-center gap-2">
        <select id="forward-when" value={when} onChange={(e) => { setWhen(e.target.value); setState({}); }}
          className="min-h-[40px] w-full min-w-0 rounded-lg border border-[#D0D5DD] bg-white px-3 text-[13px] outline-none focus:border-[#2554C7] sm:w-auto sm:flex-1">
          <option value="off">বন্ধ</option>
          <option value="noanswer">ব্যস্ত বা না ধরলে</option>
          <option value="always">সব কল, সবসময়</option>
        </select>
        {when !== "off" && (
          <input required type="tel" aria-label="যে নম্বরে যাবে" placeholder="01XXXXXXXXX বা 1002" value={to} onChange={(e) => { setTo(e.target.value); setState({}); }}
            className="min-h-[40px] w-full min-w-0 rounded-lg border border-[#D0D5DD] bg-white px-3 text-[13px] outline-none focus:border-[#2554C7] sm:w-44" />
        )}
        <button type="submit" className={small} disabled={state.busy}>{state.busy ? "অপেক্ষা করুন…" : "সংরক্ষণ করুন"}</button>
      </div>
      {state.error && <p role="alert" className="mt-1 text-[#D92D20]">{state.error}</p>}
      {state.ok && <p role="status" className="mt-1 text-[#027A48]">{state.ok}</p>}
      <p className="mt-1 text-[#667085]">আপনার এক্সটেনশনে আসা কল এই নম্বরে যায়, সফটওয়্যার বন্ধ থাকলেও। মোবাইলে গেলে অফিসের কল খরচ লাগে, আর মোবাইলে কলকারীর নয়, অফিসের নম্বর দেখায়; আসল নম্বর কল তালিকায় থাকে।</p>
    </form>
  );
}

/** Which sound an incoming call makes in this browser: choosing one plays it. */
function RingtoneRow() {
  const [tone, setTone] = useState(currentRingtone);
  const [own, setOwn] = useState(ownRingtoneName);
  const [playing, setPlaying] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => (playing ? stopRing : undefined), [playing]);

  const listen = (id) => { startRing(id); setPlaying(true); };
  const choose = (id) => { setRingtone(id); setTone(id); listen(id); };
  const stop = () => { stopRing(); setPlaying(false); };
  const upload = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setError("");
    try {
      await saveOwnRingtone(file);
      setOwn(file.name);
      setTone("own");
      listen("own");
    } catch (err) { setError(err.message); }
  };

  return (
    <div className="rounded-lg border border-[#E4E7EC] px-3 py-2 text-[12px] text-[#344054]">
      <label htmlFor="ringtone" className="font-bold">কলের রিংটোন</label>
      <div className="mt-1 flex flex-wrap items-center gap-2">
        <select id="ringtone" value={tone} onChange={(e) => choose(e.target.value)}
          className="min-h-[40px] w-full min-w-0 rounded-lg sm:w-auto sm:flex-1 border border-[#D0D5DD] bg-white px-3 text-[13px] outline-none focus:border-[#2554C7]">
          {RINGTONES.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
          {own && <option value="own">নিজের: {own}</option>}
        </select>
        <button type="button" className={small} onClick={() => (playing ? stop() : listen(tone))}>
          <i className={`ti ${playing ? "ti-player-stop" : "ti-player-play"} mr-1`} aria-hidden="true" />{playing ? "থামান" : "শুনুন"}
        </button>
        <label className={small}>নিজের রিংটোন দিন<input type="file" accept="audio/*,.m4a" className="sr-only" onChange={upload} /></label>
      </div>
      {error && <p role="alert" className="mt-1 text-[#D92D20]">{error}</p>}
      <p className="mt-1 text-[#667085]">কল এলে এটি বাজতে থাকে, ধরলে বা কেটে দিলে থামে। শুধু এই ব্রাউজারের জন্য। নিজের ফাইল mp3 / m4a / wav, সর্বোচ্চ 5 MB।</p>
    </div>
  );
}

function Row({ label, children }) {
  return (
    <div className="flex gap-3 px-3 py-2">
      <dt className="w-28 flex-shrink-0 font-semibold text-[#344054]">{label}</dt>
      <dd className="min-w-0 flex-1 text-[#475467]">{children}</dd>
    </div>
  );
}
