import { useEffect, useState } from "react";
import { getPostAiSettings } from "../../../api/social.js";
import { Icon } from "./postIcons.jsx";

// "AI সাজেশন" above a reply box (Social Inbox conversation, কমেন্ট tab): three ready replies built from the
// conversation and our knowledge; a click puts one in the box, where it can still be changed before sending.
// Shown only while AI এজেন্ট → রিপ্লাই সাজেশন is on.

let enabledCache = null; // one settings read per page load

export default function ReplySuggestions({ fetcher, targetKey, onPick, disabled = false, compact = false }) {
  const [on, setOn] = useState(enabledCache);
  const [items, setItems] = useState(null); // null = not asked
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (enabledCache !== null) return;
    getPostAiSettings().then(({ data }) => { enabledCache = Boolean(data.settings?.suggestions); setOn(enabledCache); })
      .catch(() => { enabledCache = false; setOn(false); });
  }, []);
  useEffect(() => { setItems(null); setError(""); }, [targetKey]);

  if (!on) return null;

  async function ask() {
    setBusy(true);
    setError("");
    try {
      const { data } = await fetcher();
      setItems(data.suggestions || []);
      if (!data.suggestions?.length) setError("AI কোনো সাজেশন দেয়নি");
    } catch (err) {
      setError(err?.response?.data?.detail || "সাজেশন আনা যায়নি");
    } finally {
      setBusy(false);
    }
  }

  if (compact) {
    return (
      <>
        <button type="button" onClick={ask} disabled={busy || disabled} title={items ? "আরও সাজেশন" : "AI সাজেশন — তৈরি উত্তর"}
          aria-label={items ? "আরও সাজেশন" : "AI সাজেশন"}
          className="inline-flex h-9 w-9 flex-none items-center justify-center rounded-full text-[#5925DC] transition hover:bg-[#F4F3FF] disabled:opacity-40">
          <Icon name={busy ? "loader" : "sparkles"} size={18} spin={busy} />
        </button>
        {(items?.length > 0 || error) && (
          <div className="absolute bottom-full left-0 right-0 z-20 mb-1.5 flex flex-wrap items-center gap-1.5 rounded-xl border border-[#E4E7EC] bg-white p-2 shadow-lg">
            <span className="text-[11px] font-bold text-[#5925DC]">AI সাজেশন</span>
            {(items || []).map((s) => (
              <button key={s} type="button" onClick={() => { onPick(s); setItems(null); }} title={s} disabled={disabled}
                className="max-w-full truncate rounded-full border border-[#E4E7EC] bg-white px-2.5 py-1 text-left text-xs text-[#344054] hover:border-[#BDB4FE] hover:bg-[#F9F8FF] sm:max-w-[22rem]">
                {s}
              </button>
            ))}
            {error && <span className="text-[11px] text-[#B42318]">{error}</span>}
            <button type="button" onClick={() => { setItems(null); setError(""); }} aria-label="সাজেশন বন্ধ"
              className="ml-auto rounded p-0.5 text-[#667085] hover:bg-[#F2F4F7]"><i className="ti ti-x" aria-hidden="true" /></button>
          </div>
        )}
      </>
    );
  }

  return (
    <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
      <button type="button" onClick={ask} disabled={busy || disabled}
        className="inline-flex h-7 items-center gap-1 rounded-full border border-[#D9D6FE] bg-[#F4F3FF] px-2.5 text-xs font-semibold text-[#5925DC] hover:border-[#BDB4FE] disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#BDB4FE]">
        <Icon name={busy ? "loader" : "sparkles"} size={13} spin={busy} />{items ? "আরও সাজেশন" : "AI সাজেশন"}
      </button>
      {(items || []).map((s) => (
        <button key={s} type="button" onClick={() => onPick(s)} title={s} disabled={disabled}
          className="max-w-full truncate rounded-full border border-[#E4E7EC] bg-white px-2.5 py-1 text-left text-xs text-[#344054] hover:border-[#BDB4FE] hover:bg-[#F9F8FF] sm:max-w-[22rem]">
          {s}
        </button>
      ))}
      {error && <span className="text-[11px] text-[#B42318]">{error}</span>}
    </div>
  );
}
