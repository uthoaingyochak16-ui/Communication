import { useEffect, useState } from "react";
import { getMyAgentAccess, setMyAgentAccess } from "../api/guest.js";

const LABELS = {
  guests: "Guest Profile",
  events: "Events",
  communicators: "Communicators (নাম ও যোগাযোগ)",
  tasks: "Tasks",
  reports: "Reports",
  registrations: "Registrations",
  social: "Social Inbox (অতিথি, মেসেজ, লিড, নলেজ)",
};

/**
 * Lets a user decide which of their own data the AI agent may read.
 * The server enforces the ceiling: the agent can never see more than the user can.
 */
export default function AiAccessPanel({ onBack }) {
  const [rows, setRows] = useState(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState("");

  useEffect(() => {
    getMyAgentAccess()
      .then((res) => setRows(res.data))
      .catch(() => setError("Access তালিকা লোড করা যায়নি।"));
  }, []);

  async function toggle(row) {
    setSaving(row.resource);
    setError("");
    try {
      const res = await setMyAgentAccess({ [row.resource]: !row.enabled });
      setRows(res.data);
    } catch (err) {
      const detail = err.response?.data?.detail;
      setError(typeof detail === "string" ? detail : "সংরক্ষণ করা যায়নি।");
    } finally {
      setSaving("");
    }
  }

  return (
    <div className="flex flex-1 flex-col overflow-hidden">
      <div className="flex-1 space-y-3 overflow-y-auto bg-[#F8FAFC] p-4">
        <div>
          <h3 className="text-sm font-bold text-[#101828]">AI কী দেখতে পারবে</h3>
          <p className="mt-1 text-xs leading-5 text-[#667085]">
            আপনার নিজের যতটুকু access আছে, AI assistant-কে তার চেয়ে বেশি কখনোই দেওয়া যায় না। এখান থেকে আরও কমিয়ে দিতে পারবেন।
          </p>
        </div>
        {rows === null && !error && <div className="text-xs text-[#667085]">লোড হচ্ছে…</div>}
        {rows?.map((row) => {
          const locked = !row.allowed_by_permission || !row.org_enabled;
          return (
            <label
              key={row.resource}
              className={`flex items-center justify-between gap-3 rounded-xl border bg-white px-3.5 py-3 ${locked ? "border-[#EAECF0] opacity-60" : "cursor-pointer border-[#E4E7EC] hover:border-[#84ADFF]"}`}
            >
              <span>
                <span className="block text-sm font-semibold text-[#101828]">{LABELS[row.resource] || row.resource}</span>
                {locked && (
                  <span className="block text-[11px] text-[#98A2B3]">
                    {!row.allowed_by_permission ? "এই data-তে আপনার নিজের access নেই" : "Admin এটি বন্ধ রেখেছেন"}
                  </span>
                )}
              </span>
              <input
                type="checkbox"
                role="switch"
                className="h-5 w-5 accent-[#0E9384]"
                checked={row.enabled}
                disabled={locked || saving === row.resource}
                onChange={() => toggle(row)}
              />
            </label>
          );
        })}
        {error && <div className="rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs font-medium text-[#D92D20]">{error}</div>}
      </div>
      <div className="border-t border-[#E4E7EC] bg-white p-3">
        <button type="button" onClick={onBack} className="w-full rounded-xl border border-[#D0D5DD] px-3 py-2 text-sm font-bold text-[#344054] hover:bg-[#F9FAFB]">
          Chat-এ ফিরে যান
        </button>
      </div>
    </div>
  );
}
