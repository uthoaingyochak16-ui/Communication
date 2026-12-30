import { useEffect, useState } from "react";
import { getGoogleSheetsConfig, saveGoogleSheetsConfig } from "../../../api/guest.js";

// Settings → Google Sheets: the service account the AI agent uses to create /
// edit sheets and read sheets shared with it. Link-shared sheets can be read
// without it.
export default function GoogleSheetsSection({ onBack }) {
  const [config, setConfig] = useState(null);
  const [jsonKey, setJsonKey] = useState("");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    getGoogleSheetsConfig().then((res) => setConfig(res.data)).catch(() => setConfig({ configured: false }));
  }, []);

  async function save(value) {
    setSaving(true);
    setError("");
    setMessage("");
    try {
      const res = await saveGoogleSheetsConfig(value);
      setConfig((current) => ({ ...current, ...res.data }));
      setJsonKey("");
      setMessage(res.data.configured ? "সংরক্ষণ হয়েছে" : "সংযোগ মুছে ফেলা হয়েছে");
    } catch (err) {
      setError(err.response?.data?.detail || "সংরক্ষণ করা যায়নি");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="mx-auto max-w-3xl px-3 py-3">
      <button onClick={onBack} className="back-button mb-4">সেটিংসে ফিরে যান</button>
      <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <p className="mt-1 text-xs leading-5 text-slate-500">
          AI এজেন্ট এই সংযোগ দিয়ে software-এর ডেটা থেকে নতুন Google Sheet বানায় (যিনি চেয়েছেন তার ইমেইলে edit access দেয়),
          sheet সম্পাদনা করে এবং service account-এর সাথে share করা sheet পড়ে। "Anyone with the link" করে শেয়ার করা sheet সংযোগ ছাড়াও পড়া যায়।
        </p>

        <div className={`mt-4 rounded-xl px-3 py-2 text-xs font-semibold ${config?.configured ? "bg-emerald-50 text-emerald-800" : "bg-amber-50 text-amber-800"}`}>
          {config == null ? "লোড হচ্ছে…" : config.configured
            ? <>সংযুক্ত — service account: <span className="font-mono">{config.service_account_email}</span></>
            : "এখনো সংযোগ সেট করা নেই"}
        </div>

        {config?.can_manage !== false && (
          <>
            <ol className="mt-4 list-decimal space-y-1 pl-5 text-xs text-slate-600">
              <li>Google Cloud Console-এ একটি project খুলে <b>Google Sheets API</b> ও <b>Google Drive API</b> চালু করুন।</li>
              <li>IAM → Service Accounts → নতুন service account → Keys → <b>Add key → JSON</b> ডাউনলোড করুন।</li>
              <li>ফাইলটির পুরো লেখা নিচে পেস্ট করে সংরক্ষণ করুন। (key এনক্রিপ্ট করে রাখা হয়)</li>
              <li>কোনো private sheet পড়াতে / সম্পাদনা করাতে চাইলে sheet-টি service account-এর ইমেইলের সাথে share করুন।</li>
            </ol>
            <textarea
              rows={6}
              value={jsonKey}
              onChange={(e) => setJsonKey(e.target.value)}
              placeholder='{"type": "service_account", "client_email": "…", "private_key": "…"}'
              className="mt-3 w-full rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 font-mono text-[11px] outline-none focus:border-indigo-400"
              data-no-autosuggest
            />
            {error && <div className="mt-2 rounded-lg bg-rose-50 px-3 py-2 text-xs font-semibold text-rose-700">{error}</div>}
            {message && <div className="mt-2 rounded-lg bg-emerald-50 px-3 py-2 text-xs font-semibold text-emerald-700">{message}</div>}
            <div className="mt-3 flex flex-wrap justify-end gap-2">
              {config?.configured && (
                <button type="button" disabled={saving} onClick={() => save("")}
                  className="rounded-full border border-rose-200 px-4 py-2 text-xs font-bold text-rose-600 hover:bg-rose-50 disabled:opacity-50">
                  সংযোগ মুছুন
                </button>
              )}
              <button type="button" disabled={saving || !jsonKey.trim()} onClick={() => save(jsonKey)}
                className="rounded-full bg-indigo-600 px-5 py-2 text-xs font-bold text-white hover:bg-indigo-500 disabled:opacity-50">
                {saving ? "সংরক্ষণ হচ্ছে…" : "সংরক্ষণ করুন"}
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
