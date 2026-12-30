// The call being talked on (one) + the calls kept waiting. The call panel (GlobalCallPanel, mounted once in AdminApp) reads this store,
// so the panel stays on top of every page even when the follow-up form / page that started the call is closed.
import { useSyncExternalStore } from "react";

// { id, state, direction ("out" | "in"), name, phone, provider, customerId, taskId, since, result, filled,
//   muted, heldAt, controls: { hangup, mute, dtmf, hold, answer, reject } } — state "incoming" = a guest is calling, not answered yet
let call = null;
let waiting = []; // put on hold by this person, or a second incoming call that still rings
let moving = false; // a hold / resume is on its way to the PBX
const listeners = new Set();
// call result for a task whose form was closed during the call: the follow-up row picks it up when it opens again
const pending = new Map();

const emit = () => listeners.forEach((fn) => fn());

export function getCall() {
  return call;
}

export function setCall(next) {
  call = typeof next === "function" ? next(call) : next;
  emit();
}

export function getWaiting() {
  return waiting;
}

export const findCall = (id) => (call?.id === id ? call : waiting.find((c) => c.id === id) || null);

/** Change one call, wherever it is now (talking or waiting). */
export function patchCall(id, patch) {
  if (call?.id === id) call = { ...call, ...patch };
  else waiting = waiting.map((c) => (c.id === id ? { ...c, ...patch } : c));
  emit();
}

/** A new incoming call: on the card when it is free, else in the waiting list. */
export function addIncoming(next) {
  if (isLive()) waiting = [...waiting, next];
  else call = next;
  emit();
}

/** A call is over: it stays on the card; one that was waiting leaves the list (shown only when the card is free). */
export function endCall(id, patch) {
  const ended = { ...findCall(id), ...patch, state: "ended" };
  waiting = waiting.filter((c) => c.id !== id);
  if (call?.id === id || !isLive()) call = ended;
  emit();
}

async function toWaiting() {
  const { id, state, controls } = call;
  if (state === "connected") await controls.hold(true);
  if (call?.id !== id || !isLive()) return; // ended meanwhile
  waiting = [...waiting, { ...call, heldAt: Date.now() }];
  call = null;
  emit();
}

async function move(fn) {
  if (moving) return;
  moving = true;
  try { await fn(); } catch (err) { if (call) patchCall(call.id, { error: err.message }); } finally { moving = false; }
}

/** Keep the current call waiting. */
export const holdCall = () => move(async () => { if (call?.state === "connected") await toWaiting(); });

/** Talk on a waiting call (or answer it); the call on now waits instead. */
export const takeWaiting = (id) => move(async () => {
  if (isLive()) {
    if (!["connected", "incoming"].includes(call.state)) return; // our own call is still ringing
    await toWaiting();
  }
  const next = waiting.find((c) => c.id === id);
  if (!next) return;
  waiting = waiting.filter((c) => c.id !== id);
  call = { ...next, heldAt: null, error: "" };
  emit();
  if (next.state === "incoming") await next.controls.answer();
  else await next.controls.hold(false);
});

export function isLive(c = call) {
  return Boolean(c && ["incoming", "connecting", "ringing", "connected"].includes(c.state));
}

const subscribe = (fn) => { listeners.add(fn); return () => listeners.delete(fn); };
export function useCall() {
  return useSyncExternalStore(subscribe, getCall, getCall);
}
export function useWaiting() {
  return useSyncExternalStore(subscribe, getWaiting, getWaiting);
}

export function savePending(taskId, result) {
  if (taskId) pending.set(String(taskId), result);
}

/** An incoming call ended: an open follow-up form of that task fills itself now, a closed one when it opens. */
export function emitCallResult(taskId, result) {
  if (!taskId) return;
  savePending(taskId, result);
  try { window.dispatchEvent(new CustomEvent("qf-call-result", { detail: { taskId: String(taskId) } })); } catch { /* old browser */ }
}

// receiving calls in this browser: on by default, a switch in Settings → আমার SIP নম্বর
const INCOMING_KEY = "qf_incoming_calls";
export function incomingEnabled() {
  try { return localStorage.getItem(INCOMING_KEY) !== "off"; } catch { return true; }
}
export function setIncomingEnabled(on) {
  try { localStorage.setItem(INCOMING_KEY, on ? "on" : "off"); } catch { /* ignore */ }
  try { window.dispatchEvent(new Event("qf-incoming-change")); } catch { /* ignore */ }
}

export function takePending(taskId) {
  if (!taskId) return null;
  const key = String(taskId);
  const res = pending.get(key) || null;
  pending.delete(key);
  return res;
}

/** Call seconds → the follow-up form's call time box, exact "মি:সে" (138 → "2:18"). */
export function secondsToClock(seconds) {
  const s = Math.max(0, Math.round(Number(seconds) || 0));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

const BN = { "০": "0", "১": "1", "২": "2", "৩": "3", "৪": "4", "৫": "5", "৬": "6", "৭": "7", "৮": "8", "৯": "9" };

/** The call time box → seconds. "2:18" = 138; a plain number is minutes ("2" = 120, "1.5" = 90); Bangla digits OK. */
export function parseCallTime(value) {
  const text = String(value ?? "").replace(/[০-৯]/g, (d) => BN[d]).replace(/\s+/g, "");
  if (!text) return 0;
  const clock = text.match(/^(\d+):(\d{1,2})$/);
  if (clock) return Number(clock[1]) * 60 + Number(clock[2]);
  const minutes = parseFloat(text);
  return Number.isFinite(minutes) && minutes > 0 ? Math.round(minutes * 60) : 0;
}

// a page reload would drop a running call: ask first
if (typeof window !== "undefined") {
  window.addEventListener("beforeunload", (e) => {
    if (isLive() || waiting.length) {
      e.preventDefault();
      e.returnValue = "";
    }
  });
}
