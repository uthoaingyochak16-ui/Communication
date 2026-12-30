import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { API_BASE, getLoginAppearance, login } from "../../api/guest.js";
import useIsMobile from "../../hooks/useIsMobile.js";
import MobileLogin from "./MobileLogin.jsx";

import {
  DEFAULT_PANEL_IMAGE, LEGACY_DEFAULT_PANEL_IMAGE_URLS,
  cacheAppearance, cacheImageData, readCachedAppearance,
} from "../../utils/loginAppearance.js";

/**
 * AdminLogin
 *
 * Props:
 *  - onSuccess(user): called after a successful login
 *  - panelImageSrc?: string — photo/illustration URL for the image panel.
 *    When omitted (or if it fails to load), a built-in illustration is
 *    shown instead, so the panel always looks complete either way.
 *
 * The image itself is shown clean, with no color wash over it.
 */
export default function AdminLogin({
  onSuccess,
  panelImageSrc,
}) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const isMobile = useIsMobile(); // phones get the user's own design (MobileLogin.jsx); desktop keeps the card
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  // start from what was set last time (kept in this browser) — never from the
  // defaults while the server is still answering or the network is down
  const [cached] = useState(() => readCachedAppearance());
  const [savedPanelImageSrc, setSavedPanelImageSrc] = useState(cached?.imageUrl || "");
  const [savedPanelImageData, setSavedPanelImageData] = useState(cached?.imageData || "");
  // true once we know what is set (from the cache or the server)
  const [appearanceKnown, setAppearanceKnown] = useState(Boolean(cached));

  const [imageFailed, setImageFailed] = useState(false);
  const [defaultImageFailed, setDefaultImageFailed] = useState(false);

  // Read again whenever the tab comes back into view: a login page left open
  // picks up a new image saved in Settings without a manual reload.
  useEffect(() => {
    let cancelled = false;
    const load = () => getLoginAppearance()
      .then((response) => {
        if (cancelled) return;
        const raw = response.data?.panel_image_url || "";
        const resolvedUrl = raw && !raw.startsWith("http") ? `${API_BASE}${raw}` : raw;
        const url = LEGACY_DEFAULT_PANEL_IMAGE_URLS.includes(resolvedUrl)
          ? DEFAULT_PANEL_IMAGE
          : resolvedUrl;
        setSavedPanelImageSrc(url);
        setAppearanceKnown(true);
        cacheAppearance({ imageUrl: url });
        cacheImageData(url || DEFAULT_PANEL_IMAGE).then((data) => { if (!cancelled) setSavedPanelImageData(data); });
      })
      .catch(() => {}); // offline: keep showing the copy from the last visit
    const onVisible = () => {
      if (document.visibilityState === "visible") load();
    };
    load();
    window.addEventListener("focus", load);
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      cancelled = true;
      window.removeEventListener("focus", load);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, []);

  // Defaults only when the server said nothing is set — not while loading /
  // offline. The image comes from the browser's own copy when there is one.
  const savedImageIsDefault = LEGACY_DEFAULT_PANEL_IMAGE_URLS.includes(savedPanelImageSrc);
  const effectivePanelImageSrc = panelImageSrc
    || (appearanceKnown
      ? (savedImageIsDefault ? DEFAULT_PANEL_IMAGE : savedPanelImageData || savedPanelImageSrc || DEFAULT_PANEL_IMAGE)
      : "");
  const displayedPanelImageSrc = imageFailed && effectivePanelImageSrc !== DEFAULT_PANEL_IMAGE
    ? DEFAULT_PANEL_IMAGE
    : effectivePanelImageSrc;

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const res = await login(username.trim(), password);
      sessionStorage.setItem("qf_admin_token", res.data.access_token);
      sessionStorage.setItem("qf_current_user", JSON.stringify(res.data.user));
      window.dispatchEvent(new Event("qf:auth-changed"));
      onSuccess(res.data.user);
    } catch (err) {
      const detail = err.response?.data?.detail;
      setError(typeof detail === "string" ? detail : "লগইন ব্যর্থ হয়েছে। আবার চেষ্টা করুন।");
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    setImageFailed(false);
    setDefaultImageFailed(false);
  }, [effectivePanelImageSrc]);

  const showCustomImage = Boolean(displayedPanelImageSrc) && !defaultImageFailed;
  const handleImageError = () => {
    if (displayedPanelImageSrc === DEFAULT_PANEL_IMAGE) setDefaultImageFailed(true);
    else setImageFailed(true);
  };

  if (isMobile) {
    return (
      <MobileLogin
        username={username} setUsername={setUsername} password={password} setPassword={setPassword}
        show={show} setShow={setShow} error={error} busy={busy} onSubmit={handleSubmit}
      />
    );
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#F7F9FC] px-4 py-6 sm:py-10">
      <div className="relative isolate grid w-full max-w-[420px] grid-cols-1 overflow-hidden rounded-3xl border border-[#DCE5F3] bg-[#EEF4FF] shadow-[0_8px_30px_-8px_rgba(16,24,40,0.14)] md:max-w-[820px] md:grid-cols-[1fr_1fr] md:rounded-2xl md:border-[#EAECF0] md:bg-white">
        {/* Mobile: use the original full-card image treatment. */}
        <div aria-hidden="true" className="pointer-events-none absolute inset-0 -z-10 overflow-hidden md:hidden">
          {showCustomImage ? <img src={displayedPanelImageSrc} alt="" referrerPolicy="no-referrer" loading="eager" fetchPriority="high" onError={handleImageError} className="h-full w-full object-cover object-top" /> : <div className="h-full w-full bg-gradient-to-br from-[#DCEAFF] to-[#2554C7]" />}
        </div>
        <div aria-hidden="true" className="h-[220px] md:hidden" />
        {/* ---------- IMAGE / TEXT PANEL ---------- */}
        <div className="relative hidden w-full flex-col justify-between overflow-hidden bg-[#2554C7] md:flex md:min-h-[480px]">
          {showCustomImage ? (
            <div className="absolute inset-4 flex items-center justify-center md:inset-0">
              <img
                src={displayedPanelImageSrc}
                alt="লগইন প্যানেল"
                referrerPolicy="no-referrer"
                loading="eager"
                fetchPriority="high"
                onError={handleImageError}
                className="h-auto max-h-full w-auto max-w-full rounded-2xl border border-[#D0D5DD] object-contain object-center md:h-full md:max-h-none md:w-full md:max-w-none md:rounded-none md:border-0 md:object-cover"
              />
            </div>
          ) : (
            <svg className="absolute inset-0 h-full w-full" viewBox="0 0 400 560" preserveAspectRatio="xMidYMid slice">
              <defs>
                <linearGradient id="panelGrad" x1="0" y1="0" x2="1" y2="1">
                  <stop offset="0%" stopColor="#2f6bdb" />
                  <stop offset="100%" stopColor="#1d4ed8" />
                </linearGradient>
              </defs>
              <rect width="400" height="560" fill="url(#panelGrad)" />
              <circle cx="360" cy="60" r="140" fill="white" opacity="0.06" />
              <circle cx="20" cy="500" r="110" fill="white" opacity="0.06" />
              <circle cx="330" cy="420" r="3" fill="white" opacity="0.5" />
              <circle cx="60" cy="140" r="3" fill="white" opacity="0.4" />
              <circle cx="200" cy="40" r="2.5" fill="white" opacity="0.4" />
            </svg>
          )}

          {/* illustration — only when there's no usable image */}
          {!showCustomImage && appearanceKnown && (
            <div className="relative z-10 flex flex-1 items-center justify-center py-4 md:py-6">
              <svg viewBox="0 0 220 190" className="w-full max-w-[160px] md:max-w-[220px]">
                <rect x="30" y="34" width="160" height="112" rx="10" fill="white" opacity="0.10" stroke="white" strokeOpacity="0.3" />
                <rect x="44" y="52" width="64" height="7" rx="3.5" fill="white" opacity="0.5" />
                <rect x="44" y="66" width="96" height="5" rx="2.5" fill="white" opacity="0.28" />
                <rect x="44" y="76" width="80" height="5" rx="2.5" fill="white" opacity="0.28" />
                <circle cx="110" cy="112" r="24" fill="white" />
                <rect x="99" y="108" width="22" height="17" rx="3.5" fill="#2554C7" />
                <path d="M103 108v-6a7 7 0 0 1 14 0v6" stroke="#2554C7" strokeWidth="3.4" fill="none" strokeLinecap="round" />
                <circle cx="110" cy="116" r="2.2" fill="white" />
              </svg>
            </div>
          )}

          {/* text — sits on its own frosted chip, sized to the text, not the whole panel */}
        </div>

        {/* ---------- LOGIN FORM PANEL ---------- */}
        <div className="relative mx-3 mb-3 flex flex-col justify-center rounded-2xl border border-white bg-white px-5 py-6 md:mx-0 md:mb-0 md:rounded-none md:border-0 md:bg-white md:px-10 md:py-10">
          <div className="absolute right-8 top-7 hidden items-center gap-2 rounded-full bg-[#F2F4F7] px-3 py-1.5 text-[#101828] md:flex">
            <img src="/icon-192.png" alt="Quantum Foundation" className="h-6 w-6 object-contain" />
            <span className="font-display text-sm font-bold">Quantum Foundation</span>
          </div>
          <h1 className="font-display text-xl font-black text-[#101828]">Login</h1>
          <p className="mt-1.5 hidden text-sm text-[#667085] md:block">
            চালিয়ে যেতে আপনার ইউজারনেম ও পাসওয়ার্ড দিন।
          </p>

          <form onSubmit={handleSubmit} className="mt-4 flex flex-col gap-4 md:mt-7">
            <label className="flex flex-col gap-1.5">
              <span className="text-[11px] font-bold uppercase tracking-wide text-[#667085]">
                  ইউজারনেম
                </span>
              <div className="relative flex items-center">
                <svg className="pointer-events-none absolute left-3.5 h-4 w-4 text-[#98A2B3]" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                  <path d="M16 18a4 4 0 0 0-8 0" />
                  <circle cx="12" cy="8" r="4" />
                </svg>
                <input
                  type="text"
                  autoComplete="username"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  autoFocus
                  placeholder="admin"
                  className="w-full rounded-lg border border-[#E4E7EC] bg-[#F9FAFB] py-2.5 pl-10 pr-3.5 text-sm text-[#101828] outline-none transition focus:border-[#2554C7] focus:bg-white focus:ring-2 focus:ring-[#EEF4FF]"
                />
              </div>
            </label>

            <label className="flex flex-col gap-1.5">
              <span className="text-[11px] font-bold uppercase tracking-wide text-[#667085]">
                পাসওয়ার্ড
              </span>
              <div className="relative flex items-center">
                <svg className="pointer-events-none absolute left-3.5 h-4 w-4 text-[#98A2B3]" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                  <rect x="4" y="10" width="16" height="10" rx="2" />
                  <path d="M8 10V7a4 4 0 0 1 8 0v3" />
                </svg>
                <input
                  type={show ? "text" : "password"}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="আপনার পাসওয়ার্ড লিখুন"
                  className="w-full rounded-lg border border-[#E4E7EC] bg-[#F9FAFB] py-2.5 pl-10 pr-10 text-sm text-[#101828] outline-none transition focus:border-[#2554C7] focus:bg-white focus:ring-2 focus:ring-[#EEF4FF]"
                />
                <button
                  type="button"
                  onClick={() => setShow((s) => !s)}
                  aria-label={show ? "পাসওয়ার্ড লুকান" : "পাসওয়ার্ড দেখুন"}
                  className="absolute right-3 flex items-center text-[#98A2B3] transition hover:text-[#2554C7]"
                >
                  {show ? (
                    <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                      <path d="M17.94 17.94A10.94 10.94 0 0 1 12 20c-7 0-11-8-11-8a21.6 21.6 0 0 1 5.06-6.06M9.9 4.24A10.94 10.94 0 0 1 12 4c7 0 11 8 11 8a21.6 21.6 0 0 1-2.16 3.19M14.12 14.12a3 3 0 1 1-4.24-4.24" />
                      <path d="M1 1l22 22" />
                    </svg>
                  ) : (
                    <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                      <path d="M1 12s4-7 11-7 11 7 11 7-4 7-11 7-11-7-11-7z" />
                      <circle cx="12" cy="12" r="3" />
                    </svg>
                  )}
                </button>
              </div>
            </label>

            <div className="-mt-2 text-right">
              <Link to="/forgot-password" className="text-xs font-bold text-[#2554C7] hover:text-[#17368F] hover:underline">
                পাসওয়ার্ড ভুলে গেছেন?
              </Link>
            </div>

            {error && (
              <div className="flex items-start gap-2 rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs font-medium text-[#D92D20]">
                <svg className="mt-0.5 h-3.5 w-3.5 flex-shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                  <circle cx="12" cy="12" r="10" />
                  <path d="M12 8v5M12 16h.01" />
                </svg>
                <span>{error}</span>
              </div>
            )}

            <button
              type="submit"
              disabled={busy}
              className="mt-2 flex w-full items-center justify-center gap-2 rounded-lg bg-[#2554C7] px-4 py-3 text-sm font-bold text-white transition hover:bg-[#17368F] disabled:opacity-60"
            >
              {busy ? (
                <>
                  <svg className="h-4 w-4 animate-spin" viewBox="0 0 24 24" fill="none">
                    <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
                    <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
                  </svg>
                  যাচাই হচ্ছে…
                </>
              ) : (
                "লগইন"
              )}
            </button>
          </form>

          <p className="mt-5 text-center text-xs text-[#667085]">
            নতুন ইউজার?{" "}
            <Link to="/signup" className="font-bold text-[#2554C7] hover:underline">
              অ্যাকাউন্ট খুলুন
            </Link>
          </p>
          {/* public pages (public/legal); a new tab keeps what is typed here */}
          <p className="mt-3 text-center text-xs text-[#667085]">
            <a href="/legal/privacy.html" target="_blank" rel="noopener" className="font-semibold hover:text-[#2554C7] hover:underline">গোপনীয়তা</a>
            <span aria-hidden="true"> · </span>
            <a href="/legal/security.html" target="_blank" rel="noopener" className="font-semibold hover:text-[#2554C7] hover:underline">নিরাপত্তা</a>
          </p>
        </div>
      </div>
    </div>
  );
}
