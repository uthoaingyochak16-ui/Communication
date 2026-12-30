import { useSyncExternalStore } from "react";

// Who is speaking right now on a live call (guest / staff), for the talking animation on the call card.
// Reads the two call streams (sp voices()) with a Web Audio analyser; independent of the live-text setting.
const state = new Map(); // id -> { guest, staff }
const running = new Map(); // id -> stop()
const listeners = new Set();
const EMPTY = { guest: false, staff: false };
const notify = () => listeners.forEach((fn) => fn());
const SPEAKING = 0.045; // RMS of the waveform above which a side counts as talking

export function startVoiceMeter(id, voices) {
  stopVoiceMeter(id);
  let ctx;
  try { ctx = new AudioContext(); } catch { return; }
  ctx.resume?.().catch(() => {});
  const meters = ["guest", "staff"].map((who) => {
    const stream = voices?.[who];
    if (!stream?.getAudioTracks?.().length) return null;
    const node = ctx.createAnalyser();
    node.fftSize = 512;
    ctx.createMediaStreamSource(stream).connect(node); // analyser only, no output
    return { who, node, buf: new Uint8Array(node.frequencyBinCount) };
  }).filter(Boolean);
  if (!meters.length) { ctx.close?.().catch(() => {}); return; }
  state.set(id, { ...EMPTY });
  let raf = 0;
  const tick = () => {
    const now = { guest: false, staff: false };
    for (const m of meters) {
      m.node.getByteTimeDomainData(m.buf);
      let sum = 0;
      for (let i = 0; i < m.buf.length; i++) { const v = (m.buf[i] - 128) / 128; sum += v * v; }
      now[m.who] = Math.sqrt(sum / m.buf.length) > SPEAKING;
    }
    const prev = state.get(id);
    if (!prev || prev.guest !== now.guest || prev.staff !== now.staff) { state.set(id, now); notify(); }
    raf = requestAnimationFrame(tick);
  };
  tick();
  running.set(id, () => { cancelAnimationFrame(raf); ctx.close?.().catch(() => {}); state.delete(id); notify(); });
}

export function stopVoiceMeter(id) {
  running.get(id)?.();
  running.delete(id);
}

const subscribe = (fn) => { listeners.add(fn); return () => listeners.delete(fn); };
export const useVoiceActivity = (id) => useSyncExternalStore(subscribe, () => state.get(id) || EMPTY);
