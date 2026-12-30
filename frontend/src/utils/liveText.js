// Live words of a browser call on the call card (switch: কল → সেটিংস). Every call starts without them; the person turns them on
// with the button on the card, before that no sound leaves. Both voices go apart to
// /api/ws/call-live (backend call_live_text.py). A store of its own: words come many times a second and only the
// card shows them, not every call button on the page.
import { useSyncExternalStore } from "react";
import { API_BASE } from "../api/guest.js";

const WHO = ["staff", "guest"]; // the first byte of a sound frame
const LOST = "লাইভ লেখার সংযোগ কেটে গেছে — কল ঠিক আছে";
const calls = new Map(); // call id → { recordId, voices, held }: calls whose words can be had
const texts = new Map(); // call id → { on, lines: [{ who, text }], now: { staff, guest }, error }
const running = new Map(); // call id → { stop }
const listeners = new Set();

function update(id, change) {
  const old = texts.get(id);
  if (!old) return;
  texts.set(id, change(old));
  listeners.forEach((fn) => fn());
}

const addLine = (old, who, text) => ({ ...old, lines: [...old.lines, { who, text }], now: { ...old.now, [who]: "" } });

function socketUrl(recordId) {
  const url = new URL(API_BASE, window.location.origin);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  url.pathname = "/api/ws/call-live";
  url.search = new URLSearchParams({ token: sessionStorage.getItem("qf_admin_token") || "", record: recordId }).toString();
  return url.toString();
}

/** The call is answered: the card gets its button (off). voices = { staff, guest }: one MediaStream each. */
export function offerLiveText(id, recordId, voices) {
  [...texts.keys()].filter((key) => !calls.has(key)).forEach((key) => texts.delete(key)); // finished calls
  calls.set(id, { recordId, voices, held: false });
  texts.set(id, { on: false, lines: [], now: {}, error: "" });
  listeners.forEach((fn) => fn());
}

/** The button on the card. Off: no sound is sent and nothing is shown; on again: it goes on under what was there. */
export function toggleLiveText(id) {
  const on = !texts.get(id)?.on;
  if (!calls.has(id)) return;
  update(id, (old) => ({ ...old, on, error: "" }));
  if (on) start(id);
  else stop(id);
}

/** A failure here never touches the call. */
async function start(id) {
  const call = calls.get(id);
  const { recordId, voices } = call;
  let over = false;
  let tries = 0;
  let socket = null;
  let audio = null;
  const fail = (error) => update(id, (old) => ({ ...old, error }));

  function open() {
    socket = new WebSocket(socketUrl(recordId));
    socket.onmessage = (event) => {
      const { who, text, final, error } = JSON.parse(event.data);
      if (error) { over = true; fail(error); return; }
      tries = 0;
      update(id, (old) => (final ? addLine(old, who, text) : { ...old, now: { ...old.now, [who]: text } }));
    };
    socket.onclose = (event) => {
      // words that were not finished stay as they were heard
      update(id, (old) => WHO.reduce((next, who) => (next.now[who] ? addLine(next, who, next.now[who]) : next), old));
      if (over) return;
      tries += 1;
      if (event.code === 4403 || tries > 5) fail(LOST);
      else setTimeout(() => { if (!over) open(); }, 2000);
    };
  }

  running.set(id, {
    stop: () => {
      over = true;
      if (socket?.readyState === WebSocket.OPEN) socket.send("end"); // the server sends the last words, then closes
      else socket?.close();
      audio?.close().catch(() => {});
    },
  });
  try {
    audio = new AudioContext();
    audio.resume().catch(() => {});
    await audio.audioWorklet.addModule("/pcm-worklet.js");
    if (over) return;
    open();
    WHO.forEach((who, index) => {
      if (!voices[who]) return;
      const node = new AudioWorkletNode(audio, "pcm16k");
      node.port.onmessage = ({ data }) => {
        // a slow line: sound is skipped, never piled up
        if (over || call.held || socket.readyState !== WebSocket.OPEN || socket.bufferedAmount > 64000) return;
        const frame = new Uint8Array(1 + data.byteLength);
        frame[0] = index;
        frame.set(new Uint8Array(data), 1);
        socket.send(frame);
      };
      audio.createMediaStreamSource(voices[who]).connect(node).connect(audio.destination); // its output is silence
    });
  } catch {
    over = true;
    socket?.close();
    audio?.close().catch(() => {});
    fail("এই ব্রাউজারে লাইভ লেখা চালু করা গেল না — কল ঠিক আছে");
  }
}

/** On hold nothing is sent. */
export function holdLiveText(id, on) {
  if (calls.has(id)) calls.get(id).held = on;
}

function stop(id) {
  running.get(id)?.stop();
  running.delete(id);
}

/** The call is over. */
export function stopLiveText(id) {
  stop(id);
  calls.delete(id);
}

const subscribe = (fn) => { listeners.add(fn); return () => listeners.delete(fn); };
export const useLiveText = (id) => useSyncExternalStore(subscribe, () => texts.get(id));
