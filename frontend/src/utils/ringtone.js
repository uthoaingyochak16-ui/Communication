// The sound of an incoming call (user, 22 Dec 2026): the ringtones of Android phones (public/ringtones/NOTICE.txt) or the person's own file. Kept per browser, like
// "receive calls in this browser".
export const RINGTONES = [["classic", "টেলিফোন — ক্রিং ক্রিং"], ["digital", "ডিজিটাল ফোন"],
  ...["Atria", "Callisto", "Dione", "Ganymede", "Luna", "Oberon", "Phobos", "Sedna", "Titania", "Triton", "Umbriel",
    "Orion", "Andromeda", "Pegasus"].map((name) => [name.toLowerCase(), `Android — ${name}`])];
const DEFAULT = "oberon"; // user, 22 Dec 2026
const KEY = "qf_ringtone";
const OWN_NAME = "qf_ringtone_own";
const STORE = "qf-ringtone";
const OWN = "/qf-ringtone/own";
const read = (key) => { try { return localStorage.getItem(key) || ""; } catch { return ""; } };

export const ownRingtoneName = () => read(OWN_NAME);
export function currentRingtone() {
  const id = read(KEY);
  return RINGTONES.some(([key]) => key === id) || (id === "own" && ownRingtoneName()) ? id : DEFAULT;
}
export function setRingtone(id) {
  try { localStorage.setItem(KEY, id); } catch { /* private mode: the default tone stays */ }
}

/** Keeps the person's own file in this browser and uses it from now on. Throws a Bangla message. */
export async function saveOwnRingtone(file) {
  if (file.size > 5 * 1024 * 1024) throw new Error("রিংটোন ফাইল সর্বোচ্চ 5 MB");
  const url = URL.createObjectURL(file);
  try {
    await new Promise((resolve, reject) => {
      const a = new Audio();
      a.onloadedmetadata = resolve;
      a.onerror = reject;
      a.src = url;
    });
  } catch {
    throw new Error("ফাইলটি এই ব্রাউজারে বাজে না — mp3, m4a বা wav দিন");
  } finally {
    URL.revokeObjectURL(url);
  }
  try {
    await (await caches.open(STORE)).put(OWN, new Response(file, { headers: { "Content-Type": file.type } }));
    localStorage.setItem(OWN_NAME, file.name);
  } catch {
    throw new Error("এই ব্রাউজারে ফাইল রাখা গেল না");
  }
  setRingtone("own");
}

async function soundOf(id) {
  if (id === "own") {
    const kept = await caches.open(STORE).then((c) => c.match(OWN)).catch(() => null);
    if (kept) return kept.blob();
  }
  const res = await fetch(`/ringtones/${id === "own" ? DEFAULT : id}.mp3`);
  if (!res.ok) throw new Error("no ringtone");
  return res.blob();
}

let stop = () => {};
export const stopRing = () => stop();

/** Rings over and over until stopRing(). */
export async function startRing(id = currentRingtone()) {
  stop();
  let stopped = false;
  let audio = null;
  const play = () => audio.play().catch(() => {});
  stop = () => {
    stopped = true;
    window.removeEventListener("pointerup", play);
    window.removeEventListener("keydown", play);
    if (audio) { audio.pause(); URL.revokeObjectURL(audio.src); }
    stop = () => {};
  };
  try {
    const sound = await soundOf(id);
    if (stopped) return;
    audio = new Audio(URL.createObjectURL(sound));
    audio.loop = true;
    // a browser blocks sound until the page was clicked once: then it starts at the first click or key
    await audio.play().catch(() => {
      if (stopped) return;
      window.addEventListener("pointerup", play, { once: true });
      window.addEventListener("keydown", play, { once: true });
    });
  } catch { /* no sound: the card still shows */ }
}

/** Short tones: [starts at (s), length (s), Hz]. */
function beeps(tones) {
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    tones.forEach(([at, length, hz]) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.frequency.value = hz;
      gain.gain.value = 0.08;
      osc.connect(gain).connect(ctx.destination);
      osc.start(ctx.currentTime + at);
      osc.stop(ctx.currentTime + at + length);
    });
    setTimeout(() => ctx.close().catch(() => {}), 2000);
  } catch { /* no sound: the card still shows */ }
}

/** Someone calls while we are talking: one short, quiet beep-beep. */
export const waitingBeep = () => beeps([[0, 0.2, 440], [0.25, 0.2, 480]]);
/** The call was cut / cancelled: three falling tones. */
export const cutTone = () => beeps([[0, 0.14, 620], [0.18, 0.14, 480], [0.36, 0.3, 350]]);

/** The "tu-tu … tu-tu" the caller hears while the other phone rings. Returns its stop function. */
export function startRingback() {
  const ring = () => beeps([[0, 0.4, 425], [0.6, 0.4, 425]]);
  ring();
  const timer = setInterval(ring, 3000);
  return () => clearInterval(timer);
}

// what the caller is told in words (public/call-voice/<kind>.mp3): busy | waiting | hold | unreachable
let speaking = null;
export function stopVoice() {
  speaking?.pause();
  speaking = null;
}
export function sayVoice(kind) {
  stopVoice();
  speaking = new Audio(`/call-voice/${kind}.mp3`);
  speaking.play().catch(() => { /* no sound: the card still shows the text */ });
}
