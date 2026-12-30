// In-browser SIP softphone (WebRTC, JsSIP). The software itself places the
// call through the SIP provider set in Settings → Direct Call Providers: the
// browser registers with the communicator's own SIP extension over the
// provider's WSS server, then calls the guest's number. Needs HTTPS (or
// localhost) and microphone permission.
import JsSIP from "jssip";

let ua = null;
let uaKey = "";
let registering = null;
const MAX_CALLS = 5; // one talking + the waiting ones
const live = new Set(); // RTCSessions that ring, talk or wait

function stopUA() {
  try { ua?.stop(); } catch { /* ignore */ }
  ua = null;
  uaKey = "";
  registering = null;
}

/** Microphone check before a call / test: a clear message instead of a silent failure. */
export async function checkMicrophone() {
  if (!window.isSecureContext) throw new Error("কল করতে সফটওয়্যারটি HTTPS-এ খুলতে হবে");
  if (!navigator.mediaDevices?.getUserMedia) throw new Error("এই ব্রাউজারে মাইক্রোফোন ব্যবহার করা যায় না");
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    stream.getTracks().forEach((track) => track.stop());
  } catch {
    throw new Error("মাইক্রোফোনের অনুমতি দেওয়া হয়নি — ব্রাউজারের ঠিকানার পাশের 🔒 থেকে Microphone চালু করুন");
  }
}

/** "/pbx/ws" = our own PBX through this app's own address (same HTTPS / Cloudflare link), else the provider's wss://. */
export function resolveWsUrl(wsUrl) {
  if (!String(wsUrl || "").startsWith("/")) return wsUrl;
  return `${window.location.protocol === "https:" ? "wss" : "ws"}://${window.location.host}${wsUrl}`;
}

/** Register (once) with this SIP account. Resolves when registered. */
export function ensureRegistered(cfg) {
  const key = `${cfg.ws_url}|${cfg.uri}|${cfg.password}`;
  if (ua && uaKey === key && ua.isRegistered()) return Promise.resolve(ua);
  if (registering && uaKey === key) return registering;
  // a new login would drop the calls that wait
  if (live.size && uaKey === key) return Promise.resolve(ua);
  if (live.size) return Promise.reject(new Error("অপেক্ষায় রাখা কল শেষ করে অন্য লাইনে কল দিন"));
  stopUA();
  uaKey = key;
  const socket = new JsSIP.WebSocketInterface(resolveWsUrl(cfg.ws_url));
  ua = new JsSIP.UA({
    sockets: [socket],
    uri: cfg.uri,
    password: cfg.password,
    display_name: cfg.display_name || undefined,
    register: true,
    session_timers: false,
    connection_recovery_min_interval: 2,
    connection_recovery_max_interval: 30,
  });
  const thisUa = ua;
  watchIncoming(thisUa);
  registering = new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(Object.assign(new Error("SIP server-এ সংযোগ হয়নি (timeout) — WSS address / internet দেখুন"), { noConnection: true })), 15000);
    thisUa.on("registered", () => { clearTimeout(timer); resolve(thisUa); });
    thisUa.on("registrationFailed", (e) => {
      clearTimeout(timer);
      reject(Object.assign(new Error(`SIP login ব্যর্থ: ${e?.cause || "unknown"} — extension / password দেখুন`), { noConnection: ["Connection Error", "Request Timeout"].includes(e?.cause) }));
    });
    thisUa.start();
  }).catch((err) => {
    if (ua === thisUa) stopUA();
    throw err;
  });
  return registering;
}

/** Shared by outgoing and incoming calls: remote audio, optional recording, the end result, the buttons of this call. */
function tracker(on) {
  const audio = Object.assign(document.createElement("audio"), { className: "qf-sip-audio", autoplay: true }); // each call its own
  document.body.appendChild(audio);
  let session = null;
  let answeredAt = null;
  let hungUp = false;
  let recorder = null;
  let chunks = [];
  let mixer = null; // recording: the other side + our microphone in one sound (a recorder takes one stream)
  let mic = null;
  // our own voice only once the call is answered; muted / on hold = silence, it is the same track
  const recordMic = () => {
    if (!mixer || mic || !answeredAt) return;
    const track = session?.connection?.getSenders().find((s) => s.track?.kind === "audio")?.track;
    if (!track) return;
    mic = mixer.createMediaStreamSource(new MediaStream([track]));
    mic.connect(mixer.out);
  };
  /** Both voices apart, for the live text on the call card. */
  const voices = () => {
    const track = session?.connection?.getSenders().find((s) => s.track?.kind === "audio")?.track;
    return { guest: audio.srcObject, staff: track ? new MediaStream([track]) : null };
  };
  const attached = new WeakSet();
  const attach = (pc) => {
    if (!pc || attached.has(pc)) return;
    attached.add(pc);
    pc.addEventListener("track", (ev) => {
      if (!ev.streams?.[0]) return;
      audio.srcObject = ev.streams[0];
      audio.play?.().catch(() => { /* started by the call / answer click; retried by autoplay */ });
      if (on.record && !recorder && typeof MediaRecorder !== "undefined") {
        try {
          mixer = new AudioContext();
          mixer.resume().catch(() => {});
          mixer.out = mixer.createMediaStreamDestination();
          mixer.createMediaStreamSource(ev.streams[0]).connect(mixer.out);
          recordMic();
          // 32 kbit/s is plenty for speech: an hour is about 15 MB
          recorder = new MediaRecorder(mixer.out.stream, { audioBitsPerSecond: 32000 });
          recorder.ondataavailable = (part) => { if (part.data.size) chunks.push(part.data); };
          recorder.onstop = () => { mixer.close().catch(() => {}); if (chunks.length) on.record(new Blob(chunks, { type: recorder.mimeType || "audio/webm" })); };
          recorder.start();
        } catch { /* recording is optional; the call must continue */ }
      }
    });
  };
  // the tab is closed or reloaded during the call: it ends now, with its minutes
  const pageClosed = () => finish("Page Closed");
  function finish(cause) {
    if (!live.delete(session)) return;
    window.removeEventListener("pagehide", pageClosed);
    // JsSIP says "Canceled" too when the line to the server broke while calling: only our own hang-up is a cancel
    if (cause === "Canceled" && session.direction === "outgoing" && !hungUp) cause = "Connection Error";
    audio.srcObject = null;
    audio.remove();
    // no recorder when recording is off (the usual case): the old optional-chaining check was true for null and
    // stop() threw — the panel stayed on "কল চলছে", the call record was never finished
    try {
      if (recorder && recorder.state !== "inactive") recorder.stop();
    } catch { /* recording is optional; the call must still end */ }
    on.ended?.({ answered: Boolean(answeredAt), seconds: answeredAt ? Math.round((Date.now() - answeredAt) / 1000) : 0, cause });
  }
  const events = {
    peerconnection: (e) => attach(e.peerconnection),
    // early = sound already comes from the other side (183 with SDP): the carrier's own tone, or our PBX's "on another call"
    progress: (e) => on.ringing?.({ early: Boolean(e?.response?.body) }),
    hold: (e) => { (e?.originator === "remote" ? on.held : on.holding)?.(true); },
    unhold: (e) => { (e?.originator === "remote" ? on.held : on.holding)?.(false); },
    confirmed: () => { if (!answeredAt) { answeredAt = Date.now(); try { recordMic(); } catch { /* recording is optional */ } on.connected?.(voices()); } },
    ended: (e) => finish(e?.cause),
    // our PBX: rang, nobody answered = Q.850 cause 19 (JsSIP reads its 480 as "Unavailable")
    failed: (e) => finish(/cause=19\b/.test(e?.message?.getHeader?.("Reason") || "") ? "No Answer" : e?.cause),
  };
  return {
    events,
    bind(sess) {
      session = sess;
      live.add(sess);
      window.addEventListener("pagehide", pageClosed);
      if (sess.connection) attach(sess.connection);
    },
    attachNow: () => attach(session?.connection),
    controls: {
      hangup() { hungUp = true; try { session.terminate(); } catch { /* already ended */ } },
      mute(muted) { if (muted) session.mute({ audio: true }); else session.unmute({ audio: true }); },
      dtmf(tone) { try { session.sendDTMF(tone); } catch { /* not in call */ } },
      /** Keep the other side waiting (they hear the PBX's hold music, not us) / talk again. */
      hold: (on) => new Promise((resolve, reject) => {
        const fail = () => reject(new Error(on ? "কলটি অপেক্ষায় রাখা গেল না — আবার চেষ্টা করুন" : "কলে ফেরা গেল না — আবার চেষ্টা করুন"));
        const timer = setTimeout(fail, 8000);
        const done = () => { clearTimeout(timer); audio.muted = on; resolve(); };
        if (session.isOnHold().local === on) done();
        else if (!(on ? session.hold({}, done) : session.unhold({}, done))) { clearTimeout(timer); fail(); }
      }),
    },
  };
}

/**
 * Call `target` (sip:0171…@domain). `on` receives: ringing(), connected(),
 * ended({ answered, seconds, cause }).
 */
// Docker Desktop (Windows) drops direct UDP audio, so when a TURN relay is configured it is the only
// path that carries media: force relay-only, else ICE picks a direct candidate that connects with no audio.
function rtcConfig(iceServers) {
  const ice = iceServers || [];
  const hasTurn = ice.some((s) => String(s?.urls || "").toLowerCase().startsWith("turn"));
  return hasTurn ? { iceServers: ice, iceTransportPolicy: "relay" } : { iceServers: ice };
}

export function placeCall(sipUa, target, iceServers, on = {}) {
  const busy = [...live].some((s) => !s.isOnHold().local && (s.direction === "outgoing" || s.isEstablished()));
  if (busy) throw new Error("আরেকটি call চলছে");
  const t = tracker(on);
  const session = sipUa.call(target, {
    mediaConstraints: { audio: true, video: false },
    pcConfig: rtcConfig(iceServers),
    rtcOfferConstraints: { offerToReceiveAudio: true, offerToReceiveVideo: false },
    eventHandlers: t.events,
  });
  t.bind(session);
  return t.controls;
}

// ── incoming calls ───────────────────────────────────────────────────────
// The registered SIP extension also receives calls. With MAX_CALLS already here (or nobody listening) the new call
// gets "486 Busy Here", so the caller hears busy instead of a call nobody can pick up.
let incomingHandler = null;

/** fn(session, { phone, name }) — called for every new incoming call (null = not receiving). */
export function onIncoming(fn) {
  incomingHandler = fn;
}

function callerOf(session) {
  const id = session.remote_identity || {};
  return { phone: String(id.uri?.user || "").trim(), name: String(id.display_name || "").replace(/^"|"$/g, "").trim() };
}

function watchIncoming(sipUa) {
  sipUa.on("newRTCSession", (e) => {
    if (e.originator !== "remote") return;
    const session = e.session;
    if (live.size >= MAX_CALLS || !incomingHandler) {
      try { session.terminate({ status_code: 486, reason_phrase: "Busy Here" }); } catch { /* already gone */ }
      return;
    }
    incomingHandler(session, callerOf(session));
  });
}

/** Start following an incoming call (ringing on our side). `on` as in placeCall. */
export function takeIncoming(session, on = {}) {
  const t = tracker(on);
  Object.entries(t.events).forEach(([name, fn]) => session.on(name, fn));
  t.bind(session);
  return {
    ...t.controls,
    answer(iceServers) {
      session.answer({ mediaConstraints: { audio: true, video: false }, pcConfig: rtcConfig(iceServers) });
      t.attachNow();
    },
    reject() {
      try { session.terminate({ status_code: 486, reason_phrase: "Busy Here" }); } catch { /* already ended */ }
    },
  };
}

/** Human text for JsSIP end causes. */
export function causeText(cause) {
  const map = {
    Busy: "ব্যস্ত আছেন — পরে আবার কল করুন",
    Rejected: "কল কেটে দিয়েছে",
    Unavailable: "সংযোগ পাওয়া যাচ্ছে না — ফোন বন্ধ বা নেটওয়ার্ক নেই",
    "SIP Failure Code": "সংযোগ পাওয়া যাচ্ছে না",
    "Internal Error": "সংযোগ পাওয়া যাচ্ছে না",
    "Address Incomplete": "নম্বরটি অসম্পূর্ণ",
    "Not Found": "সংযোগ পাওয়া যাচ্ছে না — ফোন বন্ধ বা নম্বর ভুল",
    "Request Timeout": "সংযোগ পাওয়া যাচ্ছে না — server সাড়া দেয়নি",
    "No Answer": "কেউ ধরেনি",
    Canceled: "কল বাতিল",
    "User Denied Media Access": "Microphone-এর অনুমতি দেওয়া হয়নি",
    "Connection Error": "সংযোগ পাওয়া যাচ্ছে না — ইন্টারনেট বা SIP server দেখুন",
    "Authentication Error": "SIP login ভুল",
    Terminated: "কল শেষ",
    "Page Closed": "পেজ বন্ধ হওয়ায় কল শেষ",
    "Bye": "কল শেষ",
    "Busy Here": "ধরা হয়নি (ব্যস্ত)",
  };
  return map[cause] || cause || "কল শেষ";
}
