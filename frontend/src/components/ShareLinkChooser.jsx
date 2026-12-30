import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { getProjectShortLink, shortLinkUrl } from "../api/guest.js";

const KINDS = [
  {
    mode: "ads",
    icon: "ti-speakerphone",
    tone: "border-[#B2CCFF] bg-[#F5F8FF] text-[#2554C7]",
    title: "অ্যাড / পোস্টের জন্য",
    text: "যে কেউ এই লিংকে ফর্ম পূরণ করলে নতুন লিড হিসেবে করণীয় তালিকায় যোগ হবে।",
  },
  {
    mode: "individual",
    icon: "ti-user-heart",
    tone: "border-[#ABEFC6] bg-[#F6FEF9] text-[#067647]",
    title: "নির্দিষ্ট অতিথির জন্য",
    text: "একজন অতিথিকে পাঠানোর জন্য। ফর্ম পূরণ করলে প্রোগ্রামটি তাঁর প্রোফাইলের প্রোগ্রাম তালিকায় যোগ হবে — করণীয় তালিকায় যাবে না।",
  },
];

/**
 * "URL Copy" for admins: which link — for an ad (every form = a new lead) or
 * for one guest (only added to the guest's programs)? The chosen short link is
 * copied; it is also shown so it can be copied by hand if the browser refuses.
 */
export default function ShareLinkChooser({ project, onClose, onCopied }) {
  const [busy, setBusy] = useState("");
  const [done, setDone] = useState(null); // { mode, url, copied }
  const [error, setError] = useState("");

  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  async function choose(mode) {
    setBusy(mode); setError("");
    try {
      const { data } = await getProjectShortLink(project.id, mode);
      const url = shortLinkUrl(data.code);
      let copied = true;
      try { await navigator.clipboard.writeText(url); } catch { copied = false; }
      setDone({ mode, url, copied });
      if (copied) onCopied?.(mode, url);
    } catch (err) {
      setError(err.response?.data?.detail || "লিংক তৈরি করা যায়নি।");
    } finally {
      setBusy("");
    }
  }

  return createPortal(
    <div className="fixed inset-0 z-[250] flex items-center justify-center bg-slate-950/40 p-4 backdrop-blur-sm" onMouseDown={onClose}>
      <div role="dialog" aria-label="কোন লিংক কপি করবেন" className="qf-pop-card w-full max-w-md rounded-2xl bg-white p-5 shadow-2xl" onMouseDown={(e) => e.stopPropagation()}>
        <div className="mb-3 flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h3 className="text-base font-black text-[#101828]">কোন লিংক কপি করবেন?</h3>
            <p className="truncate text-xs text-[#667085]">{project.name}</p>
          </div>
          <button type="button" onClick={onClose} aria-label="বন্ধ" className="rounded-full p-1 text-[#98A2B3] hover:bg-[#F2F4F7]">
            <i className="ti ti-x text-lg" aria-hidden="true" />
          </button>
        </div>

        <div className="space-y-2">
          {KINDS.map((k) => {
            const picked = done?.mode === k.mode;
            return (
              <button key={k.mode} type="button" disabled={Boolean(busy)} onClick={() => choose(k.mode)}
                className={`flex w-full items-start gap-3 rounded-xl border-2 p-3 text-left transition hover:shadow-md disabled:opacity-60 ${picked ? k.tone : "border-[#EAECF0] bg-white hover:border-[#B2CCFF]"}`}>
                <span className={`flex h-10 w-10 flex-shrink-0 items-center justify-center rounded-full border ${k.tone}`}>
                  <i className={`ti ${k.icon} text-xl`} aria-hidden="true" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="flex items-center justify-between gap-2 text-sm font-black text-[#101828]">
                    {k.title}
                    {busy === k.mode && <span className="text-[11px] font-semibold text-[#667085]">তৈরি হচ্ছে…</span>}
                    {picked && done.copied && <span className="text-[11px] font-bold text-[#067647]"><i className="ti ti-check" aria-hidden="true" /> কপি হয়েছে</span>}
                  </span>
                  <span className="mt-0.5 block text-[12px] leading-snug text-[#475467]">{k.text}</span>
                </span>
              </button>
            );
          })}
        </div>

        {done && (
          <div className="mt-3">
            <div className="flex items-center gap-2 rounded-lg border border-[#D0D5DD] bg-[#F9FAFB] p-1 pl-3">
              <input readOnly value={done.url} onFocus={(e) => e.target.select()} className="min-w-0 flex-1 bg-transparent text-[13px] text-[#344054] outline-none" aria-label="লিংক" />
              <button type="button" onClick={() => navigator.clipboard.writeText(done.url).then(() => setDone({ ...done, copied: true })).catch(() => {})}
                className="rounded-md bg-[#2554C7] px-3 py-1.5 text-xs font-bold text-white hover:bg-[#17368F]">{done.copied ? "আবার কপি" : "কপি"}</button>
            </div>
            {!done.copied && <p className="mt-1 text-[11px] text-[#B54708]">ব্রাউজার নিজে কপি করতে দেয়নি — উপরের লিংকটি সিলেক্ট করে কপি করুন।</p>}
          </div>
        )}
        {error && <p className="mt-2 rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs text-[#B42318]">{error}</p>}
      </div>
    </div>,
    document.body,
  );
}
