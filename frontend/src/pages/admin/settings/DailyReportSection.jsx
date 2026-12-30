import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import client, { getReportGuestTypes, saveReportGuestTypes } from "../../../api/guest.js";
import { ReportFieldsManager } from "../reportExtraFields.jsx";

// Settings → দৈনিক রিপোর্ট (reports.manage_fields): reminder notifications for whoever has not submitted today's
// report (backend app/report_reminders.py) + the report form's own fields.
const DAYS = [[5, "শনি"], [6, "রবি"], [0, "সোম"], [1, "মঙ্গল"], [2, "বুধ"], [3, "বৃহস্পতি"], [4, "শুক্র"]];
const INPUT = "h-10 rounded-lg border border-[#D0D5DD] bg-white px-3 text-sm text-[#101828] focus:border-[#84ADFF] focus:outline-none focus:ring-2 focus:ring-[#84ADFF]/30";

export default function DailyReportSection({ onBack }) {
  const navigate = useNavigate();
  const [cfg, setCfg] = useState(null);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    client.get("/api/reports/reminders").then((r) => setCfg(r.data)).catch((e) => setError(e.response?.data?.detail || "লোড করা যায়নি"));
  }, []);

  const change = (patch) => { setMessage(""); setCfg((c) => ({ ...c, ...patch })); };

  async function save() {
    setSaving(true);
    setError("");
    setMessage("");
    try {
      const { data } = await client.put("/api/reports/reminders", {
        enabled: cfg.enabled, times: cfg.times.filter(Boolean), admin_summary: cfg.admin_summary,
        admin_time: cfg.admin_time, off_days: cfg.off_days, auto_submit: cfg.auto_submit, mark_absent: cfg.mark_absent,
      });
      setCfg((c) => ({ ...c, ...data }));
      setMessage("সংরক্ষণ হয়েছে");
    } catch (e) {
      setError(e.response?.data?.detail || "সংরক্ষণ করা যায়নি");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="mx-auto max-w-2xl space-y-4 px-3 py-3">
      <button onClick={onBack} className="back-button">সেটিংসে ফিরে যান</button>
      <div className="rounded-2xl border border-[#E4E7EC] bg-white p-5">
        <h2 className="text-sm font-bold text-[#101828]">দৈনিক রিপোর্টের রিমাইন্ডার</h2>
        <p className="mb-4 text-xs text-[#667085]">
          রিপোর্ট পাতা যাঁরা ব্যবহার করেন (Super Admin ছাড়া), আজকের রিপোর্ট জমা না দিলে নিচের সময়ে নোটিফিকেশন পান — সাথে
          সিস্টেমের ভরে রাখা আজকের সংখ্যা; চাপলে রিপোর্ট ফর্ম খোলে। জমা দিলে আর পান না।
        </p>
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#C7D7FE] bg-[#F5F8FF] px-4 py-3">
          <div>
            <div className="text-xs font-semibold text-[#344054]">আরেক ধরনের রিমাইন্ডার ও অটোমেশন</div>
            <p className="mt-1 text-xs text-[#667085]">
              একবার/প্রতিদিন/সাপ্তাহিক reminder অথবা করণীয় ও অতিথি সংক্রান্ত event-এ bell notification, task বা team chat।
            </p>
          </div>
          <button type="button" onClick={() => navigate("/admin/settings?open=reminders")}
            className="h-9 shrink-0 rounded-lg border border-[#84ADFF] bg-white px-3 text-xs font-semibold text-[#2554C7] hover:bg-[#EFF4FF]">
            রিমাইন্ডার ও অটোমেশন খুলুন
          </button>
        </div>
        {!cfg && !error && <p className="text-xs text-[#667085]">লোড হচ্ছে…</p>}
        {cfg && (
          <div className="space-y-4">
            <p className="rounded-lg bg-[#F9FAFB] px-3 py-2 text-xs text-[#344054]">
              আজ এখনো জমা দেননি: <b>{cfg.today_missing}</b> জন (মোট {cfg.today_required} জনের মধ্যে)
            </p>
            <label className="flex items-center gap-2 text-sm font-semibold text-[#344054]">
              <input type="checkbox" checked={cfg.enabled} onChange={(e) => change({ enabled: e.target.checked })} /> রিমাইন্ডার চালু
            </label>
            <div>
              <div className="mb-1 text-xs font-semibold text-[#344054]">কখন (দিনে সর্বোচ্চ ৪ বার)</div>
              <div className="flex flex-wrap items-center gap-2">
                {cfg.times.map((t, i) => (
                  <span key={i} className="flex items-center gap-1">
                    <input type="time" aria-label={`রিমাইন্ডারের সময় ${i + 1}`} value={t} className={INPUT}
                      onChange={(e) => change({ times: cfg.times.map((x, j) => (j === i ? e.target.value : x)) })} />
                    {cfg.times.length > 1 && (
                      <button type="button" aria-label="এই সময় সরান" onClick={() => change({ times: cfg.times.filter((_, j) => j !== i) })}
                        className="h-10 w-10 rounded-lg border border-[#D0D5DD] text-[#475467] hover:bg-[#F9FAFB]">✕</button>
                    )}
                  </span>
                ))}
                {cfg.times.length < 4 && (
                  <button type="button" onClick={() => change({ times: [...cfg.times, "21:00"] })}
                    className="h-10 rounded-lg border border-dashed border-[#84ADFF] px-3 text-xs font-semibold text-[#2554C7]">+ আরেকটি সময়</button>
                )}
              </div>
            </div>
            <div>
              <div className="mb-1 text-xs font-semibold text-[#344054]">যেদিন রিমাইন্ডার যাবে না (ছুটি)</div>
              <div className="flex flex-wrap gap-2">
                {DAYS.map(([d, label]) => (
                  <label key={d} className="flex items-center gap-1 text-xs text-[#344054]">
                    <input type="checkbox" checked={cfg.off_days.includes(d)}
                      onChange={(e) => change({ off_days: e.target.checked ? [...cfg.off_days, d] : cfg.off_days.filter((x) => x !== d) })} />
                    {label}
                  </label>
                ))}
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <label className="flex items-center gap-2 text-sm font-semibold text-[#344054]">
                <input type="checkbox" checked={cfg.admin_summary} onChange={(e) => change({ admin_summary: e.target.checked })} />
                গ্রুপের রিপোর্ট দেখেন যাঁরা (reports.feedback), তাঁদের বাকিদের তালিকা পাঠান — সময়:
              </label>
              <input type="time" aria-label="এডমিনকে তালিকা পাঠানোর সময়" value={cfg.admin_time} disabled={!cfg.admin_summary} className={INPUT}
                onChange={(e) => change({ admin_time: e.target.value })} />
            </div>
            <div className="space-y-2 rounded-lg border border-[#E4E7EC] p-3">
              <div className="text-xs font-semibold text-[#344054]">রাত ১২টায় (দিন শেষে)</div>
              <label className="flex items-start gap-2 text-sm text-[#344054]">
                <input type="checkbox" className="mt-1" checked={cfg.auto_submit} onChange={(e) => change({ auto_submit: e.target.checked })} />
                <span>কাজ করেছেন কিন্তু রিপোর্ট জমা দেননি — তাঁর খসড়া ও সিস্টেমের হিসাব দিয়ে রিপোর্ট নিজে জমা হবে ("স্বয়ংক্রিয় জমা")</span>
              </label>
              <label className="flex items-start gap-2 text-sm text-[#344054]">
                <input type="checkbox" className="mt-1" checked={cfg.mark_absent} onChange={(e) => change({ mark_absent: e.target.checked })} />
                <span>কোনো কাজ বা রিপোর্টের তথ্য নেই — সেদিন "অনুপস্থিত" গণ্য হবে (উপরের ছুটির দিনে নয়)</span>
              </label>
            </div>
            <div className="flex items-center gap-3">
              <button type="button" disabled={saving} onClick={save}
                className="h-10 rounded-lg bg-[#2554C7] px-4 text-sm font-semibold text-white hover:bg-[#1D3FA8] disabled:opacity-50">
                {saving ? "সংরক্ষণ হচ্ছে…" : "রিমাইন্ডার সংরক্ষণ করুন"}
              </button>
              {message && <span className="text-xs font-semibold text-[#067647]">{message}</span>}
            </div>
          </div>
        )}
        {error && <p role="alert" className="mt-2 text-xs font-semibold text-[#B42318]">{error}</p>}
      </div>
      <GuestTypeMapCard />
      <ReportFieldsManager inline onClose={onBack} />
    </div>
  );
}

// "দৈনিক কল হিসাব" in the report form is counted by the system: each call's guest is put under a type by the
// guest's stage (backend app/report_autofill.py). A stage left alone counts as নিউ.
function GuestTypeMapCard() {
  const [data, setData] = useState(null);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    getReportGuestTypes().then((r) => setData(r.data)).catch((e) => setError(e.response?.data?.detail || "লোড করা যায়নি"));
  }, []);
  async function save() {
    setSaving(true); setError(""); setMessage("");
    try {
      const { data: body } = await saveReportGuestTypes(data.map);
      setData(body);
      setMessage("সংরক্ষণ হয়েছে");
    } catch (e) {
      setError(e.response?.data?.detail || "সংরক্ষণ করা যায়নি");
    } finally {
      setSaving(false);
    }
  }
  return (
    <div className="rounded-2xl border border-[#E4E7EC] bg-white p-5">
      <h2 className="text-sm font-bold text-[#101828]">রিপোর্টের কল হিসাব — স্টেজ থেকে অতিথির ধরন</h2>
      <p className="mb-3 text-xs text-[#667085]">
        রিপোর্ট ফর্মের "দৈনিক কল হিসাব" সিস্টেম নিজে গোনে: সেদিন সম্পন্ন করণীয়ের প্রতিটি কল — রিসিভ / রিসিভ হয়নি — অতিথির
        স্টেজ দেখে নিচের ধরনে যায়। যে স্টেজ কোনো ধরনে নেই তা নিউ।
      </p>
      {!data && !error && <p className="text-xs text-[#667085]">লোড হচ্ছে…</p>}
      {data && (
        <>
          <div className="grid gap-2 sm:grid-cols-2">
            {Object.entries(data.map).map(([stage, type]) => (
              <label key={stage} className="flex items-center justify-between gap-2 rounded-lg border border-[#EAECF0] px-3 py-2 text-xs text-[#344054]">
                <span className="min-w-0 truncate font-semibold">{stage}</span>
                <select value={type} disabled={!data.can_manage} aria-label={`${stage} — অতিথির ধরন`}
                  onChange={(e) => { setMessage(""); setData((d) => ({ ...d, map: { ...d.map, [stage]: e.target.value } })); }}
                  className="h-8 rounded-lg border border-[#D0D5DD] bg-white px-2 text-xs">
                  {Object.entries(data.types).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
                </select>
              </label>
            ))}
          </div>
          {data.can_manage && (
            <div className="mt-3 flex items-center gap-3">
              <button type="button" disabled={saving} onClick={save}
                className="h-10 rounded-lg bg-[#2554C7] px-4 text-sm font-semibold text-white hover:bg-[#1D3FA8] disabled:opacity-50">
                {saving ? "সংরক্ষণ হচ্ছে…" : "ধরন সংরক্ষণ করুন"}
              </button>
              {message && <span className="text-xs font-semibold text-[#067647]">{message}</span>}
            </div>
          )}
        </>
      )}
      {error && <p role="alert" className="mt-2 text-xs font-semibold text-[#B42318]">{error}</p>}
    </div>
  );
}
