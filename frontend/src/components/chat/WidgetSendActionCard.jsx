import { useEffect, useMemo, useState } from "react";
import client from "../../api/guest.js";
import useAutoGrow from "../../hooks/useAutoGrow.js";

const PLATFORM_LABELS = {
  telegram: "Telegram",
  messenger: "Messenger",
  whatsapp: "WhatsApp",
  email: "ইমেইল",
  team: "টিম চ্যাট",
  notify: "জানানোর তালিকা",
};

function detailText(error, fallback) {
  const detail = error?.response?.data?.detail;
  return typeof detail === "string" && detail.trim() ? detail : fallback;
}

// `initialPreview`: a preview the AI agent already prepared (recipients + text) — the person still presses "পাঠান"
export default function WidgetSendActionCard({ platform: initialPlatform, initialPreview = null }) {
  const [platform] = useState(initialPlatform);
  const [query, setQuery] = useState("");
  const [recipients, setRecipients] = useState([]);
  const [selected, setSelected] = useState({});
  const [text, setText] = useState("");
  const textRef = useAutoGrow(text, 160);
  const [subject, setSubject] = useState("");
  const [preview, setPreview] = useState(initialPreview);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (preview) return undefined;
    let active = true;
    const timer = window.setTimeout(async () => {
      setBusy("recipients");
      setError("");
      try {
        const { data } = await client.get("/api/agent/widget/send/recipients", { params: { platform, q: query } });
        if (active) setRecipients(data);
      } catch (err) {
        if (active) setError(detailText(err, "প্রাপক খোঁজা যায়নি।"));
      } finally {
        if (active) setBusy("");
      }
    }, 200);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [platform, query, preview]);

  const selectedRecipients = useMemo(() => Object.values(selected), [selected]);
  const account = selectedRecipients[0]?.account || "";
  const accountConflict = selectedRecipients.some((item) => (item.account || "") !== account);

  function toggleRecipient(recipient) {
    setSelected((current) => {
      if (current[recipient.to]) {
        const next = { ...current };
        delete next[recipient.to];
        return next;
      }
      if ((platform === "notify" && Object.keys(current).length >= 1) || Object.keys(current).length >= 20) return current;
      const currentAccount = Object.values(current)[0]?.account || "";
      if (Object.keys(current).length && currentAccount !== (recipient.account || "")) return current;
      return { ...current, [recipient.to]: recipient };
    });
  }

  async function createPreview(event) {
    event.preventDefault();
    setBusy("preview");
    setError("");
    try {
      const { data } = await client.post("/api/agent/widget/send/preview", {
        platform, account, to: selectedRecipients.map((item) => item.to), text, subject,
      });
      setPreview(data);
    } catch (err) {
      setError(detailText(err, "Preview তৈরি করা যায়নি।"));
    } finally {
      setBusy("");
    }
  }

  async function decide(decision) {
    if (!preview?.id) return;
    setBusy(decision);
    setError("");
    try {
      const { data } = await client.post(`/api/agent/widget/send/${preview.id}/${decision}`);
      setPreview(data);
    } catch (err) {
      setError(detailText(err, decision === "confirm" ? "মেসেজ পাঠানো যায়নি।" : "Preview বাতিল করা যায়নি।"));
    } finally {
      setBusy("");
    }
  }

  const previewRecipients = preview?.send?.recipients || [];
  const finished = preview && preview.status !== "pending";

  return (
    <section className="mt-2 w-full min-w-0 rounded-xl border border-[#FEC84B] bg-[#FFFCF5] p-3 text-left" aria-label="মেসেজ পাঠানোর preview">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-sm font-bold text-[#344054]">{PLATFORM_LABELS[platform] || platform} মেসেজ</h3>
        <span className="rounded-full bg-[#FEF0C7] px-2 py-0.5 text-[10px] font-bold text-[#93370D]">
          {preview ? (finished ? (preview.status === "cancelled" ? "বাতিল" : "সম্পন্ন") : "Preview") : "কিছু পাঠানো হয়নি"}
        </span>
      </div>

      {!preview ? (
        <form className="mt-2 space-y-2" onSubmit={createPreview}>
          <label className="block text-[11px] font-semibold text-[#475467]">
            প্রাপক খুঁজুন
            <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="নাম / ইমেইল / বিষয়"
              className="mt-1 h-9 w-full rounded-lg border border-[#D0D5DD] bg-white px-2.5 text-sm font-normal text-[#101828]" />
          </label>
          <div className="max-h-36 space-y-1 overflow-y-auto rounded-lg border border-[#E4E7EC] bg-white p-2">
            {recipients.map((recipient) => {
              const checked = Boolean(selected[recipient.to]);
              const differentAccount = selectedRecipients.length > 0 && account !== (recipient.account || "");
              return (
                <label key={recipient.to} className={`flex items-start gap-2 rounded px-1 py-1 text-xs ${recipient.ok === false ? "opacity-50" : ""}`}>
                  <input type="checkbox" checked={checked} disabled={recipient.ok === false || (!checked && differentAccount)}
                    onChange={() => toggleRecipient(recipient)} className="mt-0.5" />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-semibold text-[#344054]">{recipient.label}</span>
                    {(recipient.note || !recipient.ok) && <span className="block text-[10px] text-[#667085]">{recipient.note || "পাঠানো যাবে না"}</span>}
                  </span>
                </label>
              );
            })}
            {!recipients.length && !busy && <p className="p-2 text-xs text-[#667085]">কোনো প্রাপক পাওয়া যায়নি।</p>}
            {busy === "recipients" && <p className="p-2 text-xs text-[#667085]">প্রাপক খোঁজা হচ্ছে…</p>}
          </div>
          <p className="text-[10px] text-[#667085]">সর্বোচ্চ ২০ জন; একই account-এর প্রাপক বাছুন।</p>
          {platform === "email" && (
            <input value={subject} onChange={(event) => setSubject(event.target.value)} placeholder="ইমেইলের subject"
              className="h-9 w-full rounded-lg border border-[#D0D5DD] bg-white px-2.5 text-sm" />
          )}
          <textarea ref={textRef} value={text} onChange={(event) => setText(event.target.value)} rows={1} maxLength={4000}
            placeholder="মেসেজ লিখুন…" className="max-h-40 min-h-10 w-full resize-none rounded-lg border border-[#D0D5DD] bg-white px-2.5 py-2 text-sm" />
          {error && <p role="alert" className="text-xs font-semibold text-[#B42318]">{error}</p>}
          <button type="submit" disabled={Boolean(busy) || !selectedRecipients.length || !text.trim() || accountConflict}
            className="w-full rounded-lg bg-[#2554C7] px-3 py-2 text-xs font-bold text-white disabled:opacity-50">
            {busy === "preview" ? "Preview তৈরি হচ্ছে…" : "প্রাপক ও মেসেজ Preview করুন"}
          </button>
        </form>
      ) : (
        <div className="mt-2 space-y-2">
          <p className="text-xs text-[#475467]">প্রাপক: {previewRecipients.map((item) => item.label).join(", ") || "—"}</p>
          {platform === "email" && <p className="text-xs font-semibold text-[#344054]">{preview.send?.subject || subject}</p>}
          <p className="whitespace-pre-wrap rounded-lg bg-white p-2 text-xs text-[#344054]">{preview.reply || text}</p>
          {previewRecipients.some((item) => !item.ok) && (
            <p className="text-xs font-semibold text-[#B42318]">কিছু প্রাপকের কাছে পাঠানো যাবে না; কারণগুলো preview-তে দেখুন।</p>
          )}
          {error && <p role="alert" className="text-xs font-semibold text-[#B42318]">{error}</p>}
          {preview.status === "pending" && (
            <div className="flex gap-2">
              <button type="button" disabled={Boolean(busy)} onClick={() => decide("cancel")}
                className="flex-1 rounded-lg border border-[#D0D5DD] px-2 py-2 text-xs font-semibold text-[#475467]">বাতিল</button>
              <button type="button" disabled={Boolean(busy) || previewRecipients.every((item) => !item.ok)}
                onClick={() => decide("confirm")} className="flex-1 rounded-lg bg-[#039855] px-2 py-2 text-xs font-bold text-white disabled:opacity-50">
                {busy === "confirm" ? "পাঠানো হচ্ছে…" : "আমি নিশ্চিত — পাঠান"}
              </button>
            </div>
          )}
          {finished && (
            <>
              <p className="whitespace-pre-wrap text-xs text-[#475467]">{preview.reply}</p>
              <button type="button" onClick={() => { setPreview(null); setSelected({}); setError(""); }}
                className="rounded-lg border border-[#D0D5DD] px-2.5 py-1.5 text-xs font-semibold text-[#475467]">নতুন মেসেজ তৈরি</button>
            </>
          )}
        </div>
      )}
    </section>
  );
}
