import { useEffect, useState } from "react";
import { getOptinSettings, saveOptinSettings } from "../../../api/social.js";
import { Btn, ErrorLine, INPUT, errorText } from "../ui.jsx";
import { PopCard, Switch } from "./leadParts.jsx";

// Social Inbox → জানানোর তালিকা: the guest's own news permission (opt-in), asked automatically after an answer
// (backend app/social_optin.py). Meta's own opt-in button API is closed, so the permission is kept by this app.
const COUNT_LABELS = [["active", "অনুমতি আছে"], ["asked", "উত্তর বাকি"], ["declined", "না বলেছেন"], ["stopped", "বন্ধ করেছেন"], ["expired", "মেয়াদ শেষ"]];
const CHANNELS = [["messenger", "Messenger"], ["instagram", "Instagram"], ["whatsapp", "WhatsApp"]];

export default function OptinCard({ onClose }) {
  const [cfg, setCfg] = useState(null);
  const [draft, setDraft] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    let active = true;
    getOptinSettings().then(({ data }) => {
      if (active) { setCfg(data); setDraft(data); }
    }).catch((e) => { if (active) setError(errorText(e)); });
    return () => { active = false; };
  }, []);
  const ro = !cfg?.can_manage;
  const change = (patch) => { if (ro) return; setSaved(false); setDraft((d) => ({ ...d, ...patch })); };

  async function save() {
    setBusy(true);
    setError("");
    try {
      const { data } = await saveOptinSettings({
        enabled: draft.enabled, months: Number(draft.months), retry_days: Number(draft.retry_days),
        channels: draft.channels, ask_text: draft.ask_text, why_text: draft.why_text,
      });
      setCfg((c) => ({ ...c, ...data }));
      setDraft((d) => ({ ...d, ...data }));
      setSaved(true);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <PopCard title="খবর জানানোর অনুমতি (opt-in)" icon="ti-bell-check" onClose={onClose} busy={busy} width="max-w-3xl"
      footer={draft && !ro && (
        <>
          {saved && <span className="mr-auto text-xs font-semibold text-[#067647]">সংরক্ষণ হয়েছে</span>}
          <Btn onClick={save} disabled={busy}>অনুমতির সেটিংস সংরক্ষণ</Btn>
        </>
      )}>
      {!draft ? (
        error ? <ErrorLine>{error}</ErrorLine> : <p className="text-sm text-[#667085]">সেটিংস লোড হচ্ছে…</p>
      ) : (
        <div className="space-y-3" data-testid="optin-card">
          <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
            <Switch checked={draft.enabled} onChange={(v) => change({ enabled: v })} label="উত্তরের পরে AI নিজে অনুমতি চাইবে" />
            <div className="flex flex-wrap gap-1.5 text-[11px]">
              {COUNT_LABELS.map(([k, label]) => (
                <span key={k} className="rounded-full border border-[#E4E7EC] bg-white px-2 py-0.5 text-[#344054]">{label}: <b>{cfg.counts?.[k] || 0}</b></span>
              ))}
            </div>
          </div>
          <p className="text-[11px] leading-5 text-[#667085]">
            অতিথির প্রশ্নের উত্তরের পরে "হ্যাঁ, জানাবেন / না / কেন?" বোতামসহ অনুমতি চায়। "কেন?" বা প্রথম "না"-তে কারণ বুঝিয়ে আরেকবার
            চায়; দ্বিতীয় "না"-তে আর চায় না (নিচের দিন পার হলে আবার)। "বন্ধ" লিখলে আর কখনো নিজে চায় না। মেয়াদ শেষ হলে চ্যাট খোলা থাকলে
            তখনই, নইলে অতিথি পরের বার মেসেজ দিলে আবার চায়। Meta-র নিজের opt-in বোতাম (Marketing Messages) বন্ধ হয়ে গেছে, তাই অনুমতি এই
            সফটওয়্যারে রাখা হয় — Meta-র ২৪ ঘণ্টার নিয়ম এতে বদলায় না।
            {ro && " বদলাতে “সোশ্যাল অটোমেশন” (social.manage) অনুমতি লাগে।"}
          </p>
          <div className="flex flex-wrap items-center gap-3 text-xs text-[#344054]">
            <label className="flex items-center gap-1.5">মেয়াদ (মাস)
              <input type="number" min={1} max={24} value={draft.months} disabled={ro} onChange={(e) => change({ months: e.target.value })} className={`${INPUT} w-20`} />
            </label>
            <label className="flex items-center gap-1.5">"না" বললে আবার চাইবে (দিন পর)
              <input type="number" min={7} max={365} value={draft.retry_days} disabled={ro} onChange={(e) => change({ retry_days: e.target.value })} className={`${INPUT} w-20`} />
            </label>
            {CHANNELS.map(([k, label]) => (
              <label key={k} className="flex items-center gap-1">
                <input type="checkbox" checked={Boolean(draft.channels?.[k])} disabled={ro}
                  onChange={(e) => change({ channels: { ...draft.channels, [k]: e.target.checked } })} /> {label}
              </label>
            ))}
          </div>
          <div className="grid gap-2 md:grid-cols-2">
            <label className="text-xs font-semibold text-[#344054]">অনুমতি চাওয়ার লেখা
              <textarea rows={3} value={draft.ask_text} disabled={ro} onChange={(e) => change({ ask_text: e.target.value })} className={`${INPUT} mt-1 w-full resize-y`} />
            </label>
            <label className="text-xs font-semibold text-[#344054]">"কেন?" / প্রথম "না"-র উত্তর (কারণ)
              <textarea rows={3} value={draft.why_text} disabled={ro} onChange={(e) => change({ why_text: e.target.value })} className={`${INPUT} mt-1 w-full resize-y`} />
            </label>
          </div>
          <ErrorLine>{error}</ErrorLine>
        </div>
      )}
    </PopCard>
  );
}
