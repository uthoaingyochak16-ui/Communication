import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { uploadCallRecording } from "../../../api/calls.js";
import { btnGhost, btnPrimary, errText, inputCls } from "./callsFormat.js";

const pad = (n) => String(n).padStart(2, "0");
const nowLocal = () => {
  const d = new Date();
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
};

/** A call made with the mobile SIM / another app: upload the phone's recording (backend POST /api/calls/records/upload).
 *  It becomes your own call (no price, not in the SIP minute limit) and gets the AI summary when that is on. */
export default function CallUploadModal({ onClose, onDone }) {
  const [form, setForm] = useState({ phone: "", direction: "out", started_at: nowLocal(), note: "" });
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const first = useRef(null);

  useEffect(() => {
    first.current?.focus();
    const esc = (e) => { if (e.key === "Escape" && !busy) onClose(); };
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [onClose, busy]);

  async function submit(event) {
    event.preventDefault();
    if (!file) { setError("রেকর্ডিং ফাইল বাছুন"); return; }
    setBusy(true);
    setError("");
    const data = new FormData();
    data.append("file", file);
    Object.entries(form).forEach(([k, v]) => data.append(k, v));
    try {
      const res = await uploadCallRecording(data);
      onDone(res.data);
    } catch (err) {
      setError(errText(err, "আপলোড করা যায়নি"));
      setBusy(false);
    }
  }

  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  return createPortal(
    <div className="fixed inset-0 z-[60] flex items-end justify-center bg-[#101828]/40 p-0 sm:items-center sm:p-4"
      onMouseDown={(e) => e.target === e.currentTarget && !busy && onClose()}>
      <form onSubmit={submit} role="dialog" aria-modal="true" aria-labelledby="call-upload-title"
        className="max-h-[92dvh] w-full max-w-md space-y-3.5 overflow-y-auto overscroll-contain rounded-t-2xl bg-white p-4 pb-[max(1rem,env(safe-area-inset-bottom))] shadow-2xl sm:rounded-2xl">
        <div className="-mt-1 flex justify-center sm:hidden" aria-hidden="true"><span className="h-1.5 w-10 rounded-full bg-[#D0D5DD]" /></div>
        <div className="flex items-center justify-between gap-2">
          <h2 id="call-upload-title" className="text-[15px] font-black text-[#101828]">মোবাইল / অন্য অ্যাপের কলের রেকর্ডিং</h2>
          <button type="button" onClick={onClose} disabled={busy} aria-label="বন্ধ করুন"
            className="flex h-[44px] w-[44px] flex-shrink-0 items-center justify-center rounded-full text-[#475467] hover:bg-[#F2F4F7]">
            <i className="ti ti-x text-lg" aria-hidden="true" />
          </button>
        </div>
        <p className="text-[12px] leading-relaxed text-[#667085]">মোবাইলের সিম, WhatsApp বা অন্য অ্যাপে কথা বলে ফোনের কল রেকর্ডার থেকে ফাইলটি দিন। এটি আপনার কল হিসেবে কল রেকর্ডে যোগ হবে (খরচ ও SIP মিনিটের সীমায় ধরা হয় না); AI সারাংশ চালু থাকলে সারাংশও হবে। অতিথিকে জানিয়ে রেকর্ড করুন।</p>
        <label className="block text-[12px] font-bold text-[#344054]">রেকর্ডিং ফাইল
          <input ref={first} type="file" required accept="audio/*,.m4a,.amr,.3gp,.ogg,.opus,.mp3,.wav,.aac,.webm,.mp4,.flac"
            onChange={(e) => setFile(e.target.files?.[0] || null)} className={`${inputCls} mt-1 py-1.5`} />
        </label>
        <label className="block text-[12px] font-bold text-[#344054]">অতিথির ফোন নম্বর
          <input type="tel" required inputMode="tel" value={form.phone} maxLength={40} onChange={(e) => set({ phone: e.target.value })}
            placeholder="01XXXXXXXXX" className={`${inputCls} mt-1 font-mono`} />
          <span className="mt-0.5 block text-[11px] font-normal text-[#98A2B3]">এই নম্বরের অতিথি আপনার তালিকায় থাকলে নিজে থেকে যুক্ত হবে।</span>
        </label>
        <div className="grid gap-2 sm:grid-cols-2">
          <label className="block text-[12px] font-bold text-[#344054]">কলের দিক
            <select value={form.direction} onChange={(e) => set({ direction: e.target.value })} className={`${inputCls} mt-1`}>
              <option value="out">↗ আমি করেছি</option>
              <option value="in">↙ অতিথি করেছেন</option>
            </select>
          </label>
          <label className="block text-[12px] font-bold text-[#344054]">কখন
            <input type="datetime-local" value={form.started_at} max={nowLocal()} onChange={(e) => set({ started_at: e.target.value })} className={`${inputCls} mt-1`} />
          </label>
        </div>
        <label className="block text-[12px] font-bold text-[#344054]">নোট (ঐচ্ছিক)
          <textarea rows={2} maxLength={4000} value={form.note} onChange={(e) => set({ note: e.target.value })} className={`${inputCls} mt-1 py-2`} />
        </label>
        {error && <p role="alert" className="text-[12px] font-bold text-[#B42318]">{error}</p>}
        <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <button type="button" onClick={onClose} disabled={busy} className={btnGhost}>বাতিল</button>
          <button type="submit" disabled={busy} className={btnPrimary}>
            <i className="ti ti-upload" aria-hidden="true" />{busy ? "আপলোড হচ্ছে…" : "আপলোড করুন"}
          </button>
        </div>
      </form>
    </div>,
    document.body,
  );
}
