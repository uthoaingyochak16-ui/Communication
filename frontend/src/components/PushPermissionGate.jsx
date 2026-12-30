import { useCallback, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { enablePush, pushPermission, pushSupported } from "../utils/push.js";

/** Opened from the home-screen shortcut (installed app), not a browser tab. */
export function isInstalledApp() {
  if (typeof window === "undefined") return false;
  return Boolean(window.matchMedia?.("(display-mode: standalone)").matches
    || window.matchMedia?.("(display-mode: fullscreen)").matches
    || window.navigator.standalone);
}

const isIos = () => /iphone|ipad|ipod/i.test(navigator.userAgent);

/**
 * In the installed app notifications are required: until they are allowed,
 * this card stays in front (no close button). Denied earlier → how to allow
 * them in the phone's settings, re-checked whenever the app comes back.
 */
export default function PushPermissionGate() {
  const [state, setState] = useState(() => pushPermission());
  const [busy, setBusy] = useState(false);
  const recheck = useCallback(() => setState(pushPermission()), []);

  useEffect(() => {
    const onVisible = () => { if (document.visibilityState === "visible") recheck(); };
    document.addEventListener("visibilitychange", onVisible);
    window.addEventListener("focus", recheck);
    return () => { document.removeEventListener("visibilitychange", onVisible); window.removeEventListener("focus", recheck); };
  }, [recheck]);

  if (!isInstalledApp() || !pushSupported() || state === "granted") return null;

  async function allow() {
    setBusy(true);
    try { setState(await enablePush()); } catch { recheck(); } finally { setBusy(false); }
  }

  return createPortal(
    <div className="fixed inset-0 z-[400] flex items-center justify-center bg-slate-950/55 p-4 backdrop-blur-md">
      <div role="alertdialog" aria-modal="true" aria-label="নোটিফিকেশন চালু করুন" className="w-full max-w-sm overflow-hidden rounded-2xl bg-white text-center shadow-2xl">
        <div className="px-6 pb-4 pt-6">
          <span className="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-[#EEF4FF] text-[#2554C7]">
            <i className="ti ti-bell-ringing text-3xl" aria-hidden="true" />
          </span>
          <h2 className="mt-3 text-lg font-black text-[#101828]">নোটিফিকেশন চালু করুন</h2>
          <p className="mt-1.5 text-[13px] leading-relaxed text-[#475467]">
            নতুন করণীয়, ফলোআপ, রিপোর্টের মতামত — সব খবর সাথে সাথে পেতে এই অ্যাপে নোটিফিকেশন চালু রাখা বাধ্যতামূলক।
          </p>
          {state === "denied" && (
            <div className="mt-3 rounded-xl bg-[#FFFAEB] px-3 py-2.5 text-left text-[12px] leading-relaxed text-[#B54708]">
              <b>নোটিফিকেশন বন্ধ করা আছে।</b> চালু করতে:
              {isIos()
                ? <> iPhone-এর <b>Settings → Notifications</b> → এই অ্যাপ → <b>Allow Notifications</b> চালু করুন, তারপর অ্যাপে ফিরে আসুন।</>
                : <> ফোনের <b>Settings → Apps</b> → এই অ্যাপ (বা Chrome) → <b>Notifications</b> → <b>Allow</b> করুন, তারপর অ্যাপে ফিরে আসুন।</>}
            </div>
          )}
        </div>
        <div className="border-t border-[#EAECF0] px-6 py-4">
          {state === "denied" ? (
            <button type="button" onClick={recheck}
              className="w-full rounded-xl bg-[#2554C7] px-4 py-3 text-sm font-bold text-white hover:bg-[#17368F]">চালু করেছি — আবার দেখুন</button>
          ) : (
            <button type="button" onClick={allow} disabled={busy}
              className="w-full rounded-xl bg-[#2554C7] px-4 py-3 text-sm font-bold text-white hover:bg-[#17368F] disabled:opacity-60">
              {busy ? "চালু হচ্ছে…" : "নোটিফিকেশন চালু করুন"}
            </button>
          )}
        </div>
      </div>
    </div>,
    document.body,
  );
}
