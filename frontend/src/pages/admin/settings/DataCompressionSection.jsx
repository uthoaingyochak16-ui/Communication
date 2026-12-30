import { useCallback, useEffect, useState } from "react";
import {
  getDataCompression,
  restoreDataCompression,
  runDataCompression,
  saveDataCompression,
} from "../../../api/guest.js";
import { formatDateTime } from "../../../utils/format.js";

const bn = (n) => String(n).replace(/\d/g, (d) => "০১২৩৪৫৬৭৮৯"[d]);

function formatBytes(value) {
  if (!Number.isFinite(value) || value <= 0) return "০ B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  const index = Math.min(Math.floor(Math.log(value) / Math.log(1024)), units.length - 1);
  const amount = value / (1024 ** index);
  return `${bn(amount >= 10 || index === 0 ? amount.toFixed(0) : amount.toFixed(1))} ${units[index]}`;
}

function Switch({ checked, onChange, label, disabled }) {
  return (
    <button type="button" role="switch" aria-checked={checked} aria-label={label} disabled={disabled}
      onClick={() => onChange(!checked)}
      className={`relative h-6 w-11 flex-shrink-0 rounded-full transition-colors disabled:opacity-50 ${checked ? "bg-[#2554C7]" : "bg-[#D0D5DD]"}`}>
      <span className={`absolute left-0 top-0.5 h-5 w-5 rounded-full bg-white shadow transition-transform ${checked ? "translate-x-5" : "translate-x-0.5"}`} />
    </button>
  );
}

function NumberField({ label, value, min, max, onSave, suffix }) {
  const [draft, setDraft] = useState(String(value ?? ""));
  useEffect(() => setDraft(String(value ?? "")), [value]);
  const commit = () => {
    const n = Number(draft);
    if (Number.isFinite(n) && n !== value) onSave(n);
    else setDraft(String(value ?? ""));
  };
  return (
    <label className="flex flex-wrap items-center gap-2 text-xs text-[#344054]">
      <span>{label}</span>
      <input type="number" min={min} max={max} value={draft} onChange={(e) => setDraft(e.target.value)}
        onBlur={commit} onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
        className="w-24 rounded-lg border border-[#D0D5DD] bg-white px-2 py-1 text-sm" />
      {suffix && <span className="text-[#667085]">{suffix}</span>}
    </label>
  );
}

export default function DataCompressionSection({ onBack }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState("");

  const load = useCallback(async () => {
    try {
      const response = await getDataCompression();
      setData(response.data);
      setError("");
    } catch (err) {
      setError(err?.response?.data?.detail || "তথ্য আনা যায়নি");
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const save = async (changes) => {
    setBusy("save");
    try {
      const response = await saveDataCompression(changes);
      setData(response.data);
      setNotice("সংরক্ষিত হয়েছে");
    } catch (err) {
      setError(err?.response?.data?.detail || "সংরক্ষণ করা যায়নি");
    } finally {
      setBusy("");
    }
  };

  const runNow = async () => {
    setBusy("run");
    setNotice("");
    try {
      const response = await runDataCompression();
      setData(response.data);
      const r = response.data.result || {};
      setNotice(r.busy ? "আরেকটি কমপ্রেশন এখন চলছে — একটু পরে দেখুন"
        : `${bn(r.files || 0)}টি ফাইল ও ${bn(r.images || 0)}টি ছবি ছোট হয়েছে — ${formatBytes(r.saved_bytes || 0)} জায়গা বেঁচেছে`);
    } catch (err) {
      setError(err?.response?.data?.detail || "চালানো যায়নি");
    } finally {
      setBusy("");
    }
  };

  const restore = async () => {
    if (!window.confirm("সব কমপ্রেস করা ফাইল আগের মতো (খোলা) করা হবে এবং ফাইল কমপ্রেশন বন্ধ হবে। ছোট করা ছবি আগের মাপে ফেরে না। চালাবেন?")) return;
    setBusy("restore");
    try {
      const response = await restoreDataCompression();
      setData(response.data);
      setNotice(`${bn(response.data.result?.restored || 0)}টি ফাইল আগের মতো করা হয়েছে`);
    } catch (err) {
      setError(err?.response?.data?.detail || "ফেরানো যায়নি");
    } finally {
      setBusy("");
    }
  };

  const stored = data?.compressed_files || {};
  const saved = Math.max(0, (stored.original_bytes || 0) - (stored.bytes || 0));
  const last = data?.last_run;

  return (
    <main className="mx-auto max-w-3xl px-3 py-3">
      <button type="button" onClick={onBack} className="back-button mb-4">সেটিংসে ফিরে যান</button>
      <header className="mb-4">
        <h1 className="text-base font-bold text-[#101828]">ডেটা কমপ্রেশন</h1>
        <p className="mt-1 text-xs leading-relaxed text-[#667085]">
          চ্যাটের ইতিহাস, ফাইল ও ছবি দিনে দিনে বাড়ে। এখানে পুরোনোগুলো ছোট করে রাখা হয় — লিংক, নাম ও খোলার নিয়ম আগের মতোই থাকে।
        </p>
      </header>

      {error && <div role="alert" className="mb-3 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">{error}</div>}
      {notice && <div role="status" className="mb-3 rounded-lg border border-green-200 bg-green-50 px-3 py-2 text-xs text-green-800">{notice}</div>}

      {data && (
        <>
          <section className="mb-4 rounded-xl border border-[#E4E7EC] bg-white p-4">
            <h2 className="text-sm font-bold text-[#101828]"><i className="ti ti-message-2" /> চ্যাটের লেখা — সবসময় চালু</h2>
            <p className="mt-1 text-[11.5px] text-[#667085]">
              নতুন মেসেজ নিজে থেকেই কমপ্রেস হয়ে সংরক্ষিত হয় (একটি অক্ষরও বদলায় না); খুব ছোট মেসেজ যেমন আছে তেমন থাকে।
            </p>
            <ul className="mt-3 grid gap-2 sm:grid-cols-2">
              {(data.text || []).map((row) => (
                <li key={row.label} className="rounded-lg bg-[#F9FAFB] px-3 py-2 text-xs text-[#344054]">
                  <span className="font-bold">{row.label}</span>: {bn(row.messages)}টি মেসেজ, কমপ্রেস করা {bn(row.compressed)}টি
                </li>
              ))}
            </ul>
          </section>

          <section id="chat-compact" className="mb-4 rounded-xl border border-[#E4E7EC] bg-white p-4">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <h2 className="text-sm font-bold text-[#101828]"><i className="ti ti-message-shortcut" /> পুরোনো অতিথি-চ্যাট সারাংশ করা (অটো কমপ্যাক্ট)</h2>
                <p className="mt-1 text-[11.5px] text-[#667085]">
                  AI পুরোনো মেসেজের একটি সারাংশ লেখে; ডেটাবেসে মেসেজের জায়গায় সারাংশটি থাকে। অতিথির AI ও ইনবক্স সেটি দেখে।
                  <b className="text-[#B42318]"> পুরোনো মেসেজ ইনবক্স থেকে সরে যায়, অ্যাপ থেকে ফেরানোর বোতাম নেই</b> — মোছার আগে সার্ভারের ফাইলে কপি রাখা হয়।
                  পিন করা ও না-পড়া মেসেজ, স্টাফ চ্যাট আর গ্রুপ চ্যাট কখনো সরে না।
                </p>
              </div>
              <Switch label="পুরোনো অতিথি-চ্যাট সারাংশ করা" checked={!!data.compact?.enabled} disabled={!!busy}
                onChange={(v) => {
                  if (v && !window.confirm(`এখন ${bn(data.compact?.waiting?.chats || 0)}টি চ্যাটের ${bn(data.compact?.waiting?.messages || 0)}টি পুরোনো মেসেজ সারাংশ হয়ে ইনবক্স থেকে সরে যাবে (ফাইলে কপি থাকবে)। এতে AI-এর টোকেন খরচ হবে। চালু করবেন?`)) return;
                  save({ compact_enabled: v });
                }} />
            </div>
            <div className="mt-3 flex flex-wrap gap-4">
              <NumberField label="যত দিনের পুরোনো হলে" value={data.compact?.after_days} min={30} max={3650}
                suffix="দিন" onSave={(n) => save({ compact_after_days: n })} />
              <NumberField label="প্রতি চ্যাটে শেষ কতটি মেসেজ সবসময় থাকবে" value={data.compact?.keep_last} min={20} max={500}
                suffix="টি" onSave={(n) => save({ compact_keep_last: n })} />
            </div>
            <p className="mt-3 text-xs text-[#344054]">
              অপেক্ষায়: {bn(data.compact?.waiting?.chats || 0)}টি চ্যাটের {bn(data.compact?.waiting?.messages || 0)}টি মেসেজ। এ পর্যন্ত: {bn(data.compact?.done?.chats || 0)}টি চ্যাটের {bn(data.compact?.done?.messages || 0)}টি মেসেজ সারাংশ হয়েছে।
              {data.compact?.last_run ? ` শেষ চালানো: ${formatDateTime(data.compact.last_run.at)} — ${bn(data.compact.last_run.messages)}টি মেসেজ। ${data.compact.last_run.error || ""}` : ""}
              {data.compact?.enabled ? " চালু থাকলে প্রতি ঘণ্টায় কিছু কিছু করে চলে।" : ""}
            </p>
          </section>

          <section className="mb-4 rounded-xl border border-[#E4E7EC] bg-white p-4">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <h2 className="text-sm font-bold text-[#101828]"><i className="ti ti-file-zip" /> পুরোনো ফাইল (কোনো ক্ষতি ছাড়া)</h2>
                <p className="mt-1 text-[11.5px] text-[#667085]">
                  চ্যাট ও ইনবক্সের txt, csv, পুরোনো Word / Excel (doc, xls), wav ইত্যাদি ফাইল — একই বাইট ফেরত আসে।
                  PDF, docx, xlsx, zip, mp4, mp3, ছবি আগে থেকেই কমপ্রেস করা, তাই এগুলো বাদ।
                </p>
              </div>
              <Switch label="পুরোনো ফাইল কমপ্রেশন" checked={!!data.files_enabled} disabled={!!busy}
                onChange={(v) => save({ files_enabled: v })} />
            </div>
            <div className="mt-3">
              <NumberField label="যত দিনের পুরোনো হলে" value={data.files_after_days} min={1} max={3650}
                suffix="দিন" onSave={(n) => save({ files_after_days: n })} />
            </div>
            <p className="mt-3 text-xs text-[#344054]">
              এখন কমপ্রেস করা: {bn(stored.count || 0)}টি ফাইল — আসল {formatBytes(stored.original_bytes || 0)}, এখন {formatBytes(stored.bytes || 0)} ({formatBytes(saved)} বেঁচেছে)।
              {data.waiting_files?.count ? ` সময় হলে আরও ${bn(data.waiting_files.count)}টি ফাইল (${formatBytes(data.waiting_files.bytes)}) কমপ্রেস হবে।` : ""}
            </p>
          </section>

          <section className="mb-4 rounded-xl border border-[#E4E7EC] bg-white p-4">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <h2 className="text-sm font-bold text-[#101828]"><i className="ti ti-photo-down" /> বড় ছবি ছোট করা</h2>
                <p className="mt-1 text-[11.5px] text-[#667085]">
                  পুরোনো চ্যাট / ইনবক্সের যে ছবির দৈর্ঘ্য বা প্রস্থ সীমার বেশি, সেটি সেই মাপে নামিয়ে আবার সংরক্ষণ হয় (নাম ও লিংক একই)।
                  <b className="text-[#B42318]"> ছবির মান কিছুটা কমে, আসল বড় ছবি আর ফেরে না</b> — তাই শুরুতে বন্ধ। GIF কখনো বদলায় না।
                </p>
              </div>
              <Switch label="বড় ছবি ছোট করা" checked={!!data.images_enabled} disabled={!!busy}
                onChange={(v) => save({ images_enabled: v })} />
            </div>
            <div className="mt-3 flex flex-wrap gap-4">
              <NumberField label="যত দিনের পুরোনো হলে" value={data.images_after_days} min={1} max={3650}
                suffix="দিন" onSave={(n) => save({ images_after_days: n })} />
              <NumberField label="সবচেয়ে বড় দিক" value={data.image_max_side} min={800} max={6000}
                suffix="px" onSave={(n) => save({ image_max_side: n })} />
              <NumberField label="মান (৬০–৯৫)" value={data.image_quality} min={60} max={95}
                onSave={(n) => save({ image_quality: n })} />
            </div>
          </section>

          <section className="rounded-xl border border-[#E4E7EC] bg-white p-4">
            <p className="text-xs text-[#344054]">
              প্রতি রাত ২:৩০-এ নিজে থেকে চলে।
              {last ? ` শেষ চালানো: ${formatDateTime(last.at)} — ${bn(last.files || 0)}টি ফাইল, ${bn(last.images || 0)}টি ছবি, ${formatBytes(last.saved_bytes || 0)} বেঁচেছে।` : " এখনো চালানো হয়নি।"}
              {data.totals?.saved_bytes ? ` এ পর্যন্ত মোট ${formatBytes(data.totals.saved_bytes)} বেঁচেছে।` : ""}
            </p>
            <div className="mt-3 flex flex-wrap gap-2">
              <button type="button" onClick={runNow} disabled={!!busy}
                className="rounded-lg bg-[#2554C7] px-3 py-2 text-xs font-bold text-white disabled:opacity-50">
                {busy === "run" ? "চলছে…" : "এখনই চালান"}
              </button>
              <button type="button" onClick={restore} disabled={!!busy || !(stored.count > 0)}
                className="rounded-lg border border-[#D0D5DD] bg-white px-3 py-2 text-xs font-bold text-[#344054] disabled:opacity-50">
                {busy === "restore" ? "ফেরানো হচ্ছে…" : "সব ফাইল আগের মতো করুন"}
              </button>
            </div>
          </section>
        </>
      )}
    </main>
  );
}
