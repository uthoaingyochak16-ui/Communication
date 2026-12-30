import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Link } from "react-router-dom";
import { connectedCallRecord, dialCall, getCallConfig, getSipSession, holdCallRecord, incomingCallLookup, startCallRecord, uploadCallRecordAudio } from "../api/guest.js";
import { finishCallRecord } from "../api/callEnds.js";
import PhoneKeys, { cleanNumber, phoneInputCls } from "./PhoneKeys.jsx";
import { openDialer } from "../utils/phoneCall.js";
import { addIncoming, emitCallResult, endCall, findCall, holdCall, incomingEnabled, isLive, patchCall, savePending, secondsToClock, setCall, takePending, takeWaiting, useCall, useWaiting } from "../utils/callStore.js";
import { holdLiveText, offerLiveText, stopLiveText, toggleLiveText, useLiveText } from "../utils/liveText.js";
import { startVoiceMeter, stopVoiceMeter, useVoiceActivity } from "../utils/voiceMeter.js";
import { cutTone, sayVoice, startRing, startRingback, stopRing, stopVoice, waitingBeep } from "../utils/ringtone.js";
// The SIP softphone (JsSIP, ~250 KB) is loaded only when a SIP call starts, not
// with every Tasks / Guest page.
let softphone = null;
const loadSoftphone = async () => (softphone ||= await import("../utils/softphone.js"));
const causeText = (cause) => (softphone ? softphone.causeText(cause) : cause === "Canceled" ? "কল বাতিল" : "কল শেষ");
let lastCallId = 0;

// what the person hears when a call is over: busy / no connection in words, anything else the "cut" tone
const NO_CONNECTION = ["Unavailable", "Not Found", "Address Incomplete", "SIP Failure Code", "Connection Error", "Request Timeout", "Internal Error"];
function endSound({ answered, cause } = {}) {
  if (isLive()) return; // still talking to someone else
  if (!answered && cause === "Busy") sayVoice("busy");
  else if (!answered && NO_CONNECTION.includes(cause)) sayVoice("unreachable");
  else cutTone();
}

let configCache = null;
function loadConfig() {
  if (!configCache) configCache = getCallConfig().then((r) => r.data).catch((err) => { configCache = null; throw err; });
  return configCache;
}

/**
 * Call button used on Tasks and the Guest profile. The call is made by the
 * software itself through the SIP provider (Settings → Direct Call
 * Providers): the browser registers with the communicator's SIP extension
 * and dials the guest — no phone app needed. The call panel (GlobalCallPanel,
 * one for the whole app) stays on top of every page with the running time and
 * Mute / Keypad / Hang up; when the call ends `onEnded({ answered, seconds })`
 * lets the follow-up form fill the call log. If the form was closed during the
 * call, the result waits (per task) and is filled when the form opens again.
 */
export default function CallButton({ phone, name = "", taskId, customerId, onStarted, onEnded, onError, className = "", label = "কল" }) {
  const [config, setConfig] = useState(null);
  const [providerId, setProviderId] = useState("");
  const [menuOpen, setMenuOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const call = useCall();
  const onEndedRef = useRef(onEnded);
  const mounted = useRef(false);
  onEndedRef.current = onEnded;

  useEffect(() => {
    mounted.current = true;
    // this form was closed while its call was running: fill it now
    const waiting = takePending(taskId);
    if (waiting) onEndedRef.current?.(waiting);
    // an incoming call from this guest ended while this form is open: fill it now
    const onResult = (e) => {
      if (!taskId || e.detail?.taskId !== String(taskId) || !onEndedRef.current) return;
      const res = takePending(taskId);
      if (!res) return;
      onEndedRef.current(res);
      setCall((c) => c && { ...c, filled: "now" });
    };
    window.addEventListener("qf-call-result", onResult);
    return () => { mounted.current = false; window.removeEventListener("qf-call-result", onResult); };
  }, [taskId]);

  useEffect(() => {
    let alive = true;
    loadConfig().then((cfg) => {
      if (!alive) return;
      setConfig(cfg);
      let saved = "";
      try { saved = localStorage.getItem("qf_call_provider") || ""; } catch { /* ignore */ }
      const ids = (cfg.providers || []).map((p) => p.id);
      setProviderId(ids.includes(saved) ? saved : cfg.default_provider_id || ids[0] || "");
    }).catch(() => {});
    return () => { alive = false; };
  }, []);

  const providers = config?.providers || [];
  const provider = providers.find((p) => p.id === providerId) || providers[0];
  const notConfigured = config && providers.length === 0;

  function choose(id) {
    setProviderId(id);
    setMenuOpen(false);
    try { localStorage.setItem("qf_call_provider", id); } catch { /* ignore */ }
  }

  // the call result goes to the form that started it; closed form → kept for when it opens again
  function deliver(id, res) {
    if (mounted.current && onEndedRef.current) {
      onEndedRef.current(res);
      patchCall(id, { filled: "now" });
    } else if (taskId) {
      savePending(taskId, res);
      patchCall(id, { filled: "later" });
    }
  }

  async function start() {
    if (!phone || busy || isLive()) return;
    onError?.("");
    if (notConfigured) {
      onError?.("SIP কল প্রোভাইডার সেট করা নেই — সেটিংস → Direct Call Providers-এ এডমিন যোগ করবেন।");
      return;
    }
    stopVoice();
    setBusy(true);
    let id = 0;
    let cancelled = false; // "বাতিল" pressed before the call went out
    try {
      const { data } = await dialCall({ phone, provider_id: provider?.id || "", task_id: taskId || null, customer_id: customerId || null });
      if (data.mode === "sip") {
        id = ++lastCallId;
        const cancel = () => { cancelled = true; endCall(id, { result: { answered: false, seconds: 0, cause: "Canceled" } }); endSound(); };
        setCall({ id, state: "connecting", provider: data.provider, phone: data.phone, name, controls: { hangup: cancel } });
        const { data: sess } = await getSipSession(data.provider_id);
        const sp = await loadSoftphone();
        await sp.checkMicrophone();
        const sipUa = await sp.ensureRegistered(sess);
        if (cancelled) return;
        const record = await startCallRecord({ phone: data.phone, provider: data.provider, task_id: taskId || null, customer_id: customerId || null, sip_number: sess.uri || "" });
        const controls = sp.placeCall(sipUa, data.target, sess.ice_servers, {
          // sound from the other side before the answer: a colleague = our PBX says "on another call, we wait in the list";
          // an outside number = the carrier plays its own ring tone / message
          ringing: ({ early }) => patchCall(id, { state: "ringing", ...(early && (/^10\d\d$/.test(data.phone) ? { queued: true } : { ownTone: true })) }),
          held: (heldByOther) => patchCall(id, { heldByOther }),
          holding: (on) => { holdLiveText(id, on); holdCallRecord(record.data.id, on).catch(() => {}); },
          connected: (voices) => { if (record.data.live_text) offerLiveText(id, record.data.id, voices); startVoiceMeter(id, voices); connectedCallRecord(record.data.id).catch(() => {}); patchCall(id, { state: "connected", since: Date.now() }); },
          ended: (res) => {
            stopLiveText(id);
            stopVoiceMeter(id);
            finishCallRecord(record.data.id, res);
            endCall(id, { result: res });
            endSound(res);
            deliver(id, res);
          },
          record: record.data.record ? (blob) => uploadCallRecordAudio(record.data.id, new File([blob], "recording.webm", { type: blob.type || "audio/webm" })).catch(() => {}) : null,
        });
        patchCall(id, { controls });
        if (cancelled) controls.hangup();
        onStarted?.(data.provider);
      } else if (data.mode === "uri") {
        onStarted?.(data.provider);
        openDialer(data.uri);
      } else {
        onStarted?.(data.provider);
        setCall({ state: "api", provider: data.provider, phone: data.phone, name });
      }
    } catch (err) {
      if (cancelled) return;
      const noConnection = Boolean(err.noConnection || (err.isAxiosError && !err.response));
      const text = noConnection ? "সংযোগ পাওয়া যাচ্ছে না — ইন্টারনেট দেখে আবার কল করুন" : err.response?.data?.detail || err.message || "কল শুরু করা যায়নি।";
      if (id || noConnection) {
        setCall({ id, state: "ended", phone, name, provider: provider?.name || "", result: { answered: false, seconds: 0 }, endText: text });
        endSound({ cause: noConnection ? "Connection Error" : "" });
      }
      onError?.(text);
    } finally {
      setBusy(false);
    }
  }

  const inCall = isLive(call);
  // no "calls.make" permission (Settings → Roles): no call button
  if (config && config.can_call === false) return null;

  return (
    <div className="relative inline-flex items-center gap-1">
      <span className="relative inline-flex">
          <button
            type="button"
            onClick={start}
            disabled={!phone || busy || inCall}
            title={notConfigured ? "SIP প্রোভাইডার সেট করা নেই" : provider ? provider.name : "কল"}
            className={className || `inline-flex items-center gap-1.5 bg-emerald-600 px-3 py-1.5 text-[11px] font-bold text-white hover:bg-emerald-700 disabled:opacity-50 ${providers.length > 1 ? "rounded-l-md" : "rounded-md"}`}
          >
            <PhoneGlyph />
            {busy ? "সংযোগ হচ্ছে…" : inCall ? "কল চলছে" : label}
          </button>
          {providers.length > 1 && !className && (
            <button type="button" onClick={() => setMenuOpen((v) => !v)} aria-label="কল প্রোভাইডার বাছাই" className="rounded-r-md border-l border-emerald-500 bg-emerald-600 px-1.5 text-[11px] font-bold text-white hover:bg-emerald-700">▾</button>
          )}
        </span>
      {menuOpen && (
        <div className="absolute right-0 top-full z-40 mt-1 w-56 overflow-hidden rounded-lg border border-slate-200 bg-white py-1 shadow-xl">
          {providers.map((p) => (
            <button key={p.id} type="button" onClick={() => choose(p.id)} className={`flex w-full items-center justify-between px-3 py-1.5 text-left text-[12px] hover:bg-slate-50 ${p.id === provider?.id ? "font-bold text-emerald-700" : "text-slate-700"}`}>
              <span className="truncate">{p.name}</span>
              <span className="ml-2 rounded bg-slate-100 px-1 text-[9px] font-black text-slate-500">SIP</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

// ── incoming calls ───────────────────────────────────────────────────────
function systemNotice(title, body) {
  try {
    if (!document.hidden || typeof Notification === "undefined" || Notification.permission !== "granted") return null;
    const n = new Notification(title, { body, tag: "qf-incoming-call", requireInteraction: true });
    n.onclick = () => { window.focus(); n.close(); };
    return n;
  } catch { return null; }
}

/** A guest called this person's SIP number: card with Answer / Reject, call record (direction "in"), the result
 * goes to that guest's open follow-up (same as an outgoing call), a missed call becomes a bell notification. */
function receiveCall(sp, session, caller, sess) {
  const phone = caller.phone || "অজানা নম্বর";
  const id = ++lastCallId;
  let rejectedByMe = false;
  let notice = null;
  const recordId = startCallRecord({ phone, provider: "ইনকামিং কল", sip_number: sess.uri || "", direction: "in" })
    .then((r) => r.data).catch(() => null);
  const ctrl = sp.takeIncoming(session, {
    connected: (voices) => {
      recordId.then((rec) => {
        if (!rec) return;
        connectedCallRecord(rec.id).catch(() => {});
        if (rec.live_text && findCall(id)?.state !== "ended") offerLiveText(id, rec.id, voices);
      });
      startVoiceMeter(id, voices);
      patchCall(id, { state: "connected", since: Date.now() });
    },
    held: (heldByOther) => patchCall(id, { heldByOther }),
    holding: (on) => { holdLiveText(id, on); recordId.then((rec) => rec && holdCallRecord(rec.id, on).catch(() => {})); },
    ended: (res) => {
      stopLiveText(id);
      stopVoiceMeter(id);
      notice?.close?.();
      const result = { ...res, rejected: rejectedByMe };
      // "Declined" = this person pressed কেটে দিন (no missed-call bell for that)
      recordId.then((rec) => rec && finishCallRecord(rec.id, { ...res, cause: rejectedByMe && !res.answered ? "Declined" : res.cause || "" }));
      const taskId = findCall(id)?.taskId;
      endCall(id, { result });
      if (!isLive()) cutTone();
      if (taskId && res.answered) {
        patchCall(id, { filled: "later" });
        emitCallResult(taskId, res);
      }
    },
    record: (blob) => recordId.then((rec) => rec?.record && uploadCallRecordAudio(rec.id, new File([blob], "recording.webm", { type: blob.type || "audio/webm" })).catch(() => {})),
  });
  if (isLive()) waitingBeep(); // talking to someone: one short tone; on a free card IncomingCallListener rings
  addIncoming({
    id, state: "incoming", direction: "in", phone, name: caller.name, provider: "ইনকামিং কল",
    controls: {
      ...ctrl,
      answer: async () => {
        try {
          await sp.checkMicrophone();
          patchCall(id, { state: "connecting" });
          ctrl.answer(sess.ice_servers);
        } catch (err) {
          patchCall(id, { error: err.message || "কল ধরা যায়নি" });
        }
      },
      reject: () => { rejectedByMe = true; ctrl.reject(); },
    },
  });
  notice = systemNotice("ইনকামিং কল", `${caller.name || phone} কল করছেন`);
  // who is calling: only a guest this person may see (the server checks)
  if (caller.phone) {
    incomingCallLookup(caller.phone).then(({ data }) => {
      if (!data?.customer_id) return;
      patchCall(id, { ...(data.name ? { name: data.name } : {}), customerId: data.customer_id, taskId: data.task_id || null });
    }).catch(() => {});
  }
}

/** Mounted once (AdminApp): keeps this browser registered on the person's SIP number so guests' calls ring here.
 * Off when the person has no SIP number / no "calls.make", or switched it off for this browser. */
export function IncomingCallListener() {
  const [enabled, setEnabled] = useState(incomingEnabled);
  const call = useCall();
  const ringing = call?.state === "incoming";
  const calling = call?.state === "ringing" && call.direction !== "in" && !call.ownTone;
  const queued = calling && Boolean(call.queued);
  const held = call?.state === "connected" && Boolean(call.heldByOther);

  useEffect(() => {
    if (!ringing) return undefined;
    startRing();
    return stopRing;
  }, [ringing]);

  // our own call: "tu-tu" while the other phone rings; in words when they are on another call or keep us waiting
  useEffect(() => (calling ? startRingback() : undefined), [calling]);
  useEffect(() => {
    if (!queued && !held) return undefined;
    const say = () => sayVoice(held ? "hold" : "waiting");
    say();
    const timer = setInterval(say, 20000);
    return () => { clearInterval(timer); stopVoice(); };
  }, [queued, held]);

  useEffect(() => {
    const onChange = () => setEnabled(incomingEnabled());
    window.addEventListener("qf-incoming-change", onChange);
    return () => window.removeEventListener("qf-incoming-change", onChange);
  }, []);

  useEffect(() => {
    if (!enabled) {
      softphone?.onIncoming(null);
      return undefined;
    }
    let stopped = false;
    let retry = null;
    async function connect() {
      try {
        const cfg = await loadConfig();
        if (stopped || !cfg.can_call || !(cfg.providers || []).some((p) => p.mode === "webrtc")) return;
        // no SIP number of my own on a browser-phone trunk: nothing to receive, so don't ask (it was a 403 on every page)
        const mine = cfg.my_sip_providers || [];
        if (!mine.length) return;
        const { data: sess } = await getSipSession(mine.includes(cfg.default_provider_id) ? cfg.default_provider_id : mine[0]);
        if (stopped) return;
        const sp = await loadSoftphone();
        sp.onIncoming((session, caller) => receiveCall(sp, session, caller, sess));
        await sp.ensureRegistered(sess);
      } catch (err) {
        // no SIP number (403) / no trunk (404): nothing to receive; network / server trouble: try again later
        const code = err?.response?.status;
        if (!stopped && code !== 403 && code !== 404) retry = setTimeout(connect, 120000);
      }
    }
    connect();
    return () => {
      stopped = true;
      clearTimeout(retry);
      softphone?.onIncoming(null);
    };
  }, [enabled]);

  return null;
}

const clockOf = (secs) => `${String(Math.floor(secs / 60)).padStart(2, "0")}:${String(secs % 60).padStart(2, "0")}`;

/** The calls kept waiting (name, how long, talk again / answer, hang up). Nothing when there are none. */
function WaitingCalls({ className = "" }) {
  const waiting = useWaiting();
  const call = useCall();
  const [open, setOpen] = useState(true);
  const [now, setNow] = useState(Date.now());
  const some = waiting.length > 0;
  useEffect(() => {
    if (!some) return undefined;
    setNow(Date.now());
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [some]);
  if (!some) return null;
  const blocked = ["connecting", "ringing"].includes(call?.state); // our own call has not been answered yet
  return (
    <section className={className} aria-label="অপেক্ষায় থাকা কল">
      <button type="button" aria-expanded={open} onClick={() => setOpen((v) => !v)}
        className="flex min-h-[44px] w-full items-center justify-between gap-2 rounded-lg px-1 text-left text-[14px] font-bold text-amber-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-500/50">
        <span>অপেক্ষায় থাকা কল ({waiting.length.toLocaleString("bn-BD")})</span>
        <i className={`ti ${open ? "ti-chevron-up" : "ti-chevron-down"} text-[16px]`} aria-hidden="true" />
      </button>
      {open && (
        <ul className="max-h-60 space-y-1 overflow-y-auto">
          {waiting.map((c) => {
            const ringing = c.state === "incoming";
            const who = c.name || c.phone;
            return (
              <li key={c.id} className="flex items-center gap-2 rounded-xl bg-amber-50 px-2.5 py-1.5">
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-[16px] font-bold leading-5 text-slate-900" title={who}>{who}</span>
                  {c.name && <span className="block truncate text-[15px] font-semibold leading-5 tabular-nums text-slate-800">{c.phone}</span>}
                  <span className="block truncate text-[13px] font-semibold tabular-nums text-amber-800">
                    {ringing ? "কল আসছে…" : `অপেক্ষায় ${clockOf(Math.max(0, Math.round((now - c.heldAt) / 1000)))}`}
                  </span>
                </span>
                <IconBtn label={blocked ? "আগের কলটি রিসিভ হলে বা কাটলে ধরতে পারবেন" : ringing ? `${who}: কল ধরুন` : `${who}: আবার কথা বলুন`} disabled={blocked}
                  onClick={() => takeWaiting(c.id)} className="flex-none bg-emerald-600 text-white hover:bg-emerald-700"><PhoneGlyph className="h-5 w-5" /></IconBtn>
                <IconBtn label={`${who}: কেটে দিন`} onClick={() => (ringing ? c.controls.reject() : c.controls.hangup())}
                  className="flex-none bg-rose-600 text-white hover:bg-rose-700"><HangupGlyph /></IconBtn>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

/** The one call panel of the app (mounted in AdminApp): on top of every page and every pop-up while a call runs. */
export function GlobalCallPanel() {
  const call = useCall();
  const [now, setNow] = useState(Date.now());
  const [keypad, setKeypad] = useState(false);
  const waiting = useWaiting();
  const closeTimer = useRef(null);
  const live = isLive(call);
  const liveText = useLiveText(call?.id);
  const activity = useVoiceActivity(call?.id);
  const { cardRef, pos, dragProps, resetPos } = useDraggableCard(Boolean(call) || waiting.length > 0, `${keypad}${waiting.length}${Boolean(liveText?.on)}`);

  useEffect(() => {
    if (!live) return undefined;
    setNow(Date.now());
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [live]);

  useEffect(() => {
    if (!live) setKeypad(false);
  }, [live]);

  useEffect(() => {
    if (call?.state === "ended" && call.result?.answered && !liveText?.on) { // words on the card: it waits until they are read
      closeTimer.current = setTimeout(() => setCall(null), 6000);
    }
    return () => clearTimeout(closeTimer.current);
  }, [call?.state, call?.result, liveText?.on]);

  if (!call && !waiting.length) return null;
  if (!call) {
    return createPortal(
      <div ref={cardRef} {...dragProps} style={pos ? { left: pos.x, top: pos.y } : undefined} className={`${cardCls} ${pos ? "" : "right-3 top-16 md:bottom-24 md:right-6 md:top-auto" /* a phone: off the dial pad icon */}`} role="dialog" aria-label="কল">
        <CardGrip onReset={resetPos} />
        <WaitingCalls />
        <p className="mt-1.5 text-center text-[12px] text-slate-500">এখন অন্য নম্বরে কল দিতে পারেন</p>
      </div>,
      document.body,
    );
  }
  const ctl = call.controls || {};
  const muted = Boolean(call.muted);
  // digits go to the other side at once (IVR), so a sent one cannot be taken back
  const sendKeys = (keys) => {
    if (!keys) return;
    ctl.dtmf?.(keys);
    patchCall(call.id, { typed: (call.typed || "") + keys });
  };
  const eraseKey = () => patchCall(call.id, { typed: (call.typed || "").slice(0, -1) }); // only what is shown
  // keys are read one by one (readOnly box): where the cursor stands never changes what is sent
  const onTypeKey = (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === "Backspace") eraseKey();
    else if (e.key.length === 1) sendKeys(cleanNumber(e.key).replace("+", ""));
  };
  const secs = call.since ? Math.max(0, Math.round((now - call.since) / 1000)) : 0;
  const endSecs = call.result?.seconds || 0;
  const incoming = call.direction === "in";
  const stateText = {
    incoming: "ইনকামিং কল — আপনাকে কল করছেন",
    connecting: incoming ? "সংযোগ হচ্ছে…" : "SIP-এ সংযোগ হচ্ছে…",
    ringing: call.queued ? "অন্য কলে কথা বলছেন — আপনি অপেক্ষায় আছেন" : "রিং হচ্ছে…",
    connected: call.heldByOther ? "আপনাকে অপেক্ষায় রাখা হয়েছে…" : "কথা চলছে",
    ended: call.result?.answered ? `কল শেষ · ${clockOf(endSecs)}`
      : incoming ? (call.result?.rejected ? "কল ধরেননি (কেটে দিয়েছেন)" : "মিসড কল — বেলে নোটিফিকেশন গেছে") : call.endText || causeText(call.result?.cause),
    api: "প্রোভাইডার আপনার ফোনে কল দিচ্ছে…",
  }[call.state];
  const filledText = call.state === "ended" && call.filled
    ? `${call.filled === "now" ? "ফলোআপ ফর্মে বসানো হয়েছে" : incoming ? "এই অতিথির ফলোআপ ফর্ম খুললে বসবে" : "ফর্মটি বন্ধ ছিল — আবার খুললে বসবে"}: ${call.result?.answered ? `রিসিভ হয়েছে · ${secondsToClock(endSecs)} (মি:সে)` : "রিসিভ হয়নি"}`
    : "";

  return createPortal(
    <div ref={cardRef} {...dragProps} style={pos ? { left: pos.x, top: pos.y } : undefined}
      className={`${cardCls} ${pos ? "" : cornerCls}`}
      role="dialog" aria-label="কল" aria-live="polite">
      <CardGrip onReset={resetPos} />
      <div className="flex items-center gap-2.5">
        <span className={`flex h-10 w-10 flex-none items-center justify-center rounded-full ${call.state === "connected" ? "bg-emerald-100 text-emerald-700" : live ? "animate-pulse bg-sky-100 text-sky-700" : "bg-slate-100 text-slate-500"}`}>
          {call.state === "connected" && (activity.guest || activity.staff) ? (
            <span className="flex items-end gap-[3px]" aria-label="কথা হচ্ছে">
              <i className="h-2 w-[3px] animate-bounce rounded-full bg-emerald-600" />
              <i className="h-4 w-[3px] animate-bounce rounded-full bg-emerald-600 [animation-delay:150ms]" />
              <i className="h-2.5 w-[3px] animate-bounce rounded-full bg-emerald-600 [animation-delay:300ms]" />
            </span>
          ) : (
            <PhoneGlyph className="h-4 w-4" />
          )}
        </span>
        <div className="min-w-0 flex-1">
          <div className="truncate text-[18px] font-bold leading-6 text-slate-900" title={call.name || "নামহীন অতিথি"}>{call.name || "নামহীন অতিথি"}</div>
          <div className="truncate text-[17px] font-semibold leading-6 tabular-nums text-slate-800">{call.phone}</div>
          <div className={`text-[13px] font-semibold leading-5 ${call.queued && call.state === "ringing" || call.heldByOther && live ? "text-amber-800" : call.state === "connected" ? "text-emerald-700" : call.state === "ended" && !call.result?.answered ? "text-rose-700" : "text-slate-500"}`}>{stateText}</div>
          <div className="truncate text-[12px] text-slate-500">{incoming ? "↙ ইনকামিং" : "↗ আউটগোয়িং"} · {call.provider}</div>
        </div>
        {live && (
          <div className={`font-mono text-xl font-black tabular-nums ${call.state === "connected" ? "text-emerald-700" : "text-slate-300"}`} aria-label="কলের সময়">{clockOf(secs)}</div>
        )}
      </div>
      {call.error && <div className="mt-2 rounded-md bg-rose-50 px-2 py-1 text-[11px] font-semibold text-rose-700">{call.error}</div>}
      {incoming && call.customerId && (
        <Link to={`/admin/customers/${call.customerId}`} className="mt-2 block rounded-md bg-sky-50 px-2 py-1 text-center text-[11px] font-bold text-sky-800 hover:bg-sky-100">
          অতিথির প্রোফাইল খুলুন{call.taskId ? " (ফলোআপ ফর্ম)" : ""} →
        </Link>
      )}
      {incoming && !call.customerId && call.state !== "incoming" && (
        <div className="mt-2 text-center text-[10px] text-slate-400">এই নম্বরটি আপনার অতিথি তালিকায় নেই</div>
      )}
      {filledText && <div className="mt-2 rounded-md bg-emerald-50 px-2 py-1 text-[11px] font-semibold text-emerald-800">{filledText}</div>}
      {liveText && call.state === "connected" && (
        <button type="button" aria-pressed={liveText.on} onClick={() => toggleLiveText(call.id)} title="চালু থাকলে দুজনের কথা Google (Gemini)-এ যায়"
          className={`mt-2 flex min-h-[44px] w-full items-center justify-center gap-1.5 rounded-xl border px-3 text-[13px] font-bold transition ${liveText.on ? "border-emerald-600 bg-emerald-600 text-white hover:bg-emerald-700" : "border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100"}`}>
          <i className="ti ti-message-2 text-[17px]" aria-hidden="true" /> লাইভ লেখা: {liveText.on ? "চালু" : "বন্ধ"}
        </button>
      )}
      {liveText?.on && <LiveText data={liveText} live={live} />}
      {keypad && call.state === "connected" && (
        <div className="mt-2">
          <div className="flex items-center">
            <input autoFocus readOnly type="tel" value={call.typed || ""} onKeyDown={onTypeKey}
              aria-label="কলে সংখ্যা পাঠান" placeholder="সংখ্যা লিখুন বা চাপুন" className={`${phoneInputCls} cursor-text select-text pl-11`} />
            <button type="button" disabled={!call.typed} onMouseDown={(e) => e.preventDefault()} onClick={eraseKey} aria-label="শেষ সংখ্যা মুছুন" title="লেখা থেকে মোছে; পাঠানো সংখ্যা ফেরে না"
              className="flex h-11 w-11 flex-shrink-0 items-center justify-center rounded-full text-[#475467] hover:bg-[#F2F4F7] disabled:opacity-30"><i className="ti ti-backspace text-[20px]" aria-hidden="true" /></button>
          </div>
          <PhoneKeys onKey={sendKeys} />
        </div>
      )}
      <div className="mt-2.5 flex items-center justify-center gap-3.5">
        {call.state === "incoming" ? (
          <>
            <IconBtn label="কেটে দিন (ধরবেন না)" onClick={() => ctl.reject?.()} className="bg-rose-600 text-white hover:bg-rose-700">
              <HangupGlyph />
            </IconBtn>
            <IconBtn label="কল ধরুন" onClick={() => ctl.answer?.()} className="animate-pulse bg-emerald-600 text-white hover:bg-emerald-700">
              <PhoneGlyph className="h-5 w-5" />
            </IconBtn>
          </>
        ) : live ? (
          <>
            <IconBtn label={muted ? "আনমিউট" : "মিউট"} disabled={call.state !== "connected"} onClick={() => { ctl.mute?.(!muted); patchCall(call.id, { muted: !muted }); }}
              className={muted ? "bg-amber-100 text-amber-800 hover:bg-amber-200" : "bg-slate-100 text-slate-700 hover:bg-slate-200"}>
              {muted ? <MicOffGlyph /> : <MicGlyph />}
            </IconBtn>
            <IconBtn label="কিপ্যাড" disabled={call.state !== "connected"} onClick={() => setKeypad((v) => !v)}
              className={keypad ? "bg-sky-100 text-sky-800 hover:bg-sky-200" : "bg-slate-100 text-slate-700 hover:bg-slate-200"}>
              <KeypadGlyph />
            </IconBtn>
            <IconBtn label="অপেক্ষায় রাখুন" disabled={call.state !== "connected"} onClick={holdCall} className="bg-slate-100 text-slate-700 hover:bg-slate-200">
              <i className="ti ti-player-pause text-[20px]" aria-hidden="true" />
            </IconBtn>
            <IconBtn label={call.state === "connected" ? "কেটে দিন" : "বাতিল"} onClick={() => ctl.hangup?.()} className="bg-rose-600 text-white hover:bg-rose-700">
              <HangupGlyph />
            </IconBtn>
          </>
        ) : (
          <button type="button" onClick={() => { stopVoice(); setCall(null); }} className="w-full rounded-full bg-slate-900 py-1.5 text-[11px] font-bold text-white">বন্ধ</button>
        )}
      </div>
      <WaitingCalls className="mt-2.5 border-t border-slate-100 pt-1.5" />
    </div>,
    document.body,
  );
}

const SPEAKER = {
  staff: ["কর্মী", "text-sky-800", "ml-auto rounded-br-sm border-sky-200 bg-sky-100"],
  guest: ["অতিথি", "text-emerald-800", "rounded-bl-sm border-emerald-200 bg-emerald-100"],
};

/** What both sides say, as they say it. Follows the newest line unless the person scrolled up. */
function LiveText({ data, live }) {
  const box = useRef(null);
  const follow = useRef(true);
  useEffect(() => { if (follow.current && box.current) box.current.scrollTop = box.current.scrollHeight; }, [data]);
  const lines = [...data.lines, ...Object.entries(data.now).filter(([, text]) => text).map(([who, text]) => ({ who, text, open: true }))];
  return (
    <section className="mt-2 rounded-xl border border-slate-200 bg-slate-50" aria-label="কলের লাইভ লেখা" aria-live="off">
      <div className="px-2.5 pt-1.5 text-[12px] font-bold text-slate-600">লাইভ লেখা</div>
      <div ref={box} data-no-drag tabIndex={0} onScroll={(e) => { const b = e.currentTarget; follow.current = b.scrollHeight - b.scrollTop - b.clientHeight < 40; }}
        className="h-44 cursor-text touch-pan-y select-text space-y-1 overflow-y-auto overscroll-contain px-2.5 pb-2 text-[14px] leading-5 text-slate-900">
        {lines.map((line, i) => (
          <p key={i} className={`w-fit max-w-[88%] break-words rounded-xl border px-2 py-1 ${SPEAKER[line.who][2]} ${line.open ? "opacity-70" : ""}`}><b className={SPEAKER[line.who][1]}>{SPEAKER[line.who][0]}:</b> {line.text}</p>
        ))}
        {!lines.length && !data.error && <p className="text-[13px] text-slate-500">{live ? "কথা শুরু হলে লেখা এখানে আসবে…" : "কোনো কথা লেখা হয়নি"}</p>}
        {data.error && <p role="status" className="text-[12px] font-semibold text-amber-800">{data.error}</p>}
      </div>
    </section>
  );
}

const cardCls = "fixed z-[2000] max-h-[calc(100dvh-8px)] w-[320px] max-w-[calc(100vw-16px)] cursor-grab overflow-y-auto touch-none select-none rounded-2xl border border-slate-200 bg-white p-3 pt-1.5 shadow-2xl ring-1 ring-black/5 active:cursor-grabbing";
const cornerCls = "bottom-20 right-3 md:bottom-24 md:right-6";

function CardGrip({ onReset }) {
  return (
    <div className="mb-1.5 flex justify-center" title="টেনে যেকোনো জায়গায় নিন · দুবার ক্লিক করলে আগের কোণে ফেরে" onDoubleClick={onReset}>
      <span className="h-1 w-10 rounded-full bg-slate-300" aria-hidden="true" />
    </div>
  );
}

const POS_KEY = "qf_call_card_pos";
const readPos = () => {
  try { const p = JSON.parse(localStorage.getItem(POS_KEY) || "null"); return p && Number.isFinite(p.x) && Number.isFinite(p.y) ? p : null; } catch { return null; }
};

/** Drag the call card with the mouse / a finger anywhere on screen (not from its buttons); kept inside the window,
 * remembered in this browser. Double-click the grip line → back to the corner. */
function useDraggableCard(open, size) {
  const cardRef = useRef(null);
  const drag = useRef(null);
  const [pos, setPos] = useState(readPos);

  const clamp = (x, y) => {
    const el = cardRef.current;
    const w = el?.offsetWidth || 288;
    const h = el?.offsetHeight || 160;
    return { x: Math.min(Math.max(4, x), Math.max(4, window.innerWidth - w - 4)), y: Math.min(Math.max(4, y), Math.max(4, window.innerHeight - h - 4)) };
  };

  // window got smaller / card grew (keypad): pull it back inside
  useEffect(() => {
    if (!open) return undefined;
    const fit = () => setPos((p) => (p ? clamp(p.x, p.y) : p));
    fit();
    window.addEventListener("resize", fit);
    return () => window.removeEventListener("resize", fit);
  }, [open, size]);

  const save = (p) => { try { if (p) localStorage.setItem(POS_KEY, JSON.stringify(p)); else localStorage.removeItem(POS_KEY); } catch { /* ignore */ } };

  const dragProps = {
    onPointerDown: (e) => {
      if (e.button !== 0 || e.target.closest("button, a, input, select, textarea") || e.target.closest("[data-no-drag]")) return;
      const rect = cardRef.current.getBoundingClientRect();
      drag.current = { dx: e.clientX - rect.left, dy: e.clientY - rect.top, id: e.pointerId };
      cardRef.current.setPointerCapture?.(e.pointerId);
    },
    onPointerMove: (e) => {
      if (!drag.current || drag.current.id !== e.pointerId) return;
      setPos(clamp(e.clientX - drag.current.dx, e.clientY - drag.current.dy));
    },
    onPointerUp: (e) => {
      if (!drag.current) return;
      drag.current = null;
      cardRef.current?.releasePointerCapture?.(e.pointerId);
      setPos((p) => { save(p); return p; });
    },
    onPointerCancel: () => { drag.current = null; },
  };

  const resetPos = () => { setPos(null); save(null); };
  return { cardRef, pos, dragProps, resetPos };
}

function IconBtn({ label, onClick, disabled = false, className = "", children }) {
  return (
    <button type="button" onClick={onClick} disabled={disabled} aria-label={label} title={label}
      className={`flex h-[44px] w-[44px] items-center justify-center rounded-full transition disabled:opacity-40 ${className}`}>
      {children}
    </button>
  );
}

const glyph = { viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: "2", strokeLinecap: "round", strokeLinejoin: "round", className: "h-5 w-5", "aria-hidden": true };

function MicGlyph() {
  return <svg {...glyph}><rect x="9" y="2" width="6" height="12" rx="3" /><path d="M5 10a7 7 0 0014 0M12 17v4M8 21h8" /></svg>;
}

function MicOffGlyph() {
  return <svg {...glyph}><path d="M3 3l18 18M9 9v1a3 3 0 005 2.2M15 9.3V5a3 3 0 00-5.7-1.3M5 10a7 7 0 0011.6 5.3M19 10a7 7 0 01-.6 2.8M12 17v4M8 21h8" /></svg>;
}

function KeypadGlyph() {
  return (
    <svg {...glyph} fill="currentColor" stroke="none">
      {[5, 12, 19].flatMap((y) => [5, 12, 19].map((x) => <circle key={`${x}-${y}`} cx={x} cy={y} r="1.8" />))}
    </svg>
  );
}

function HangupGlyph() {
  return <svg {...glyph} className="h-5 w-5 rotate-[135deg]"><path d="M5 4h4l2 5-2.5 1.5a11 11 0 005 5L15 13l5 2v4a2 2 0 01-2 2A16 16 0 013 6a2 2 0 012-2" /></svg>;
}

function PhoneGlyph({ className = "h-3.5 w-3.5" }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className}>
      <path d="M5 4h4l2 5-2.5 1.5a11 11 0 005 5L15 13l5 2v4a2 2 0 01-2 2A16 16 0 013 6a2 2 0 012-2" />
    </svg>
  );
}
