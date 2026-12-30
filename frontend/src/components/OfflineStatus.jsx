import { useEffect, useState } from "react";
import { confirmNetwork } from "../api/guest.js";

/**
 * "No connection" banner. It shows only when the browser reports offline or
 * the server's health check really fails (see confirmNetwork) — one slow or
 * dropped request no longer brings it up. While shown, the connection is
 * re-checked every 10 s and the banner leaves by itself when it is back.
 */
export default function OfflineStatus() {
  const [offline, setOffline] = useState(!navigator.onLine);
  useEffect(() => {
    const unavailable = () => setOffline(true);
    const available = () => setOffline(false);
    const browserOnline = () => { confirmNetwork(); };
    window.addEventListener("offline", unavailable);
    window.addEventListener("online", browserOnline);
    window.addEventListener("qf:network-unavailable", unavailable);
    window.addEventListener("qf:network-available", available);
    return () => {
      window.removeEventListener("offline", unavailable);
      window.removeEventListener("online", browserOnline);
      window.removeEventListener("qf:network-unavailable", unavailable);
      window.removeEventListener("qf:network-available", available);
    };
  }, []);
  useEffect(() => {
    if (!offline) return undefined;
    const timer = setInterval(() => { if (navigator.onLine) confirmNetwork(); }, 10000);
    return () => clearInterval(timer);
  }, [offline]);
  if (!offline) return null;
  return (
    <div role="status" className="fixed bottom-20 left-3 right-3 z-[1000] mx-auto flex max-w-xl items-start gap-3 rounded-xl border border-blue-200 bg-blue-950 px-4 py-3 text-sm font-semibold text-white shadow-xl">
      <i className="ti ti-wifi-off mt-0.5 text-lg" aria-hidden="true" />
      <div className="min-w-0 flex-1">
        সংযোগ নেই — আগে লোড হওয়া তথ্য দেখানো হচ্ছে। সংযোগ ফিরলে নিজে থেকেই ঠিক হয়ে যাবে।
        <button type="button" onClick={() => window.location.reload()} className="mt-1 block text-xs underline">আবার লোড করুন</button>
      </div>
      <button type="button" onClick={() => setOffline(false)} aria-label="বন্ধ" className="rounded-full p-1 text-white/70 hover:bg-white/10">
        <i className="ti ti-x" aria-hidden="true" />
      </button>
    </div>
  );
}
