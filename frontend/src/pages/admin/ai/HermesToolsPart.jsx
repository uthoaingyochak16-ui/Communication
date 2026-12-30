import { useCallback, useEffect, useState } from "react";
import { getHermesTools, setHermesTool } from "../../../api/hermes.js";
import { formatDateTime } from "../../../utils/format.js";
import { Badge, Card, Empty, ErrorLine, Modal, errorText } from "../ui.jsx";
import { Section } from "../social/AiBits.jsx";

/** AI এজেন্ট → Hermes এজেন্ট → টুল: every tool Hermes has, each with an on / off switch. Only switched-on tools run.
 *  Harmful ones are off by default; switching one on first shows a red warning that must be accepted.
 *  hermes-sync (ai-agent) puts the switches into Hermes' config every 15 s — the running Hermes uses them on its next
 *  request (no restart). A Foundation tool that is off is also refused by this app itself, at once. */
const RISK = {
  harmful: { tone: "red", label: "ক্ষতিকর" },
  extra: { tone: "amber", label: "বাড়তি খরচ / key" },
  safe: { tone: "teal", label: "নিরাপদ" },
};
const GROUPS = [
  ["foundation", "Foundation-এর টুল", "আমাদের ডেটা, শুধু পড়া — কে কী দেখবে তা এই app ঠিক করে।"],
  ["hermes", "Hermes-এর নিজের টুল", "আলাদা container-এর ভেতরে চলে।"],
];

function Switch({ on, disabled, onClick, label }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={label} disabled={disabled} onClick={onClick}
      className={`relative inline-flex h-6 w-11 flex-none items-center rounded-full transition disabled:opacity-50 ${on ? "bg-[#0E9384]" : "bg-[#D0D5DD]"}`}>
      <span className={`inline-block h-5 w-5 transform rounded-full bg-white shadow transition ${on ? "translate-x-5" : "translate-x-0.5"}`} />
    </button>
  );
}

export default function HermesToolsPart() {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState("");
  const [ask, setAsk] = useState(null); // the harmful tool waiting for the red confirmation
  const [agree, setAgree] = useState(false);

  const load = useCallback(() => getHermesTools().then(({ data: d }) => setData(d)).catch((e) => setErr(errorText(e))), []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { // until hermes-sync has put the change into Hermes, look again every few seconds
    if (!data || data.in_effect) return undefined;
    const t = setTimeout(load, 5000);
    return () => clearTimeout(t);
  }, [data, load]);

  async function apply(tool, enabled, confirm = false) {
    setBusy(tool.key); setErr("");
    try { setData((await setHermesTool(tool.key, enabled, confirm)).data); }
    catch (e) { setErr(errorText(e)); }
    finally { setBusy(""); }
  }
  function toggle(tool) {
    if (!tool.enabled && tool.risk === "harmful") { setAgree(false); setAsk(tool); return; }
    apply(tool, !tool.enabled);
  }

  if (!data) return <div className="py-10 text-center text-sm text-[#667085]">{err || "লোড হচ্ছে…"}</div>;
  const harmfulOn = data.tools.filter((t) => t.risk === "harmful" && t.enabled);
  return (
    <div className="space-y-3">
      <Card className="flex flex-wrap items-center gap-3 px-4 py-3">
        <span className={`flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-lg ${data.in_effect ? "bg-[#ECFDF3] text-[#067647]" : "bg-[#FFFAEB] text-[#B54708]"}`}>
          <i className={`ti ${data.in_effect ? "ti-circle-check" : "ti-clock"} text-lg`} aria-hidden="true" />
        </span>
        <div className="min-w-0 flex-1 text-xs">
          <p className="text-sm font-bold text-[#101828]">{data.in_effect ? "Hermes-এ চালু আছে" : "Hermes-এ বসানোর অপেক্ষায়…"}</p>
          <p className="text-[#667085]" title={data.in_effect ? undefined : "hermes-sync প্রতি ১৫ সেকেন্ডে বসায়; Foundation-এর টুল বন্ধ করলে app সাথে সাথেই আটকায়।"}>{data.in_effect
            ? `শেষ মিলেছে: ${formatDateTime(data.applied.at)}`
            : "প্রতি ১৫ সেকেন্ডে বসানো হয়।"}</p>
        </div>
        {harmfulOn.length > 0 && <Badge tone="red">ক্ষতিকর চালু: {harmfulOn.map((t) => t.label).join(", ")}</Badge>}
      </Card>
      {err && <ErrorLine>{err}</ErrorLine>}
      {GROUPS.map(([group, title, hint]) => (
        <Section key={group} title={title} hint={hint}>
          <ul className="-my-1 divide-y divide-[#EAECF0]">
            {data.tools.filter((t) => t.group === group).map((t) => (
              <li key={t.key} className={`flex items-start gap-3 py-2.5 ${t.risk === "harmful" && t.enabled ? "bg-[#FEF3F2] -mx-2 px-2 rounded-lg" : ""}`}>
                <div className="min-w-0 flex-1">
                  <p className="flex flex-wrap items-center gap-1.5 text-sm font-bold text-[#101828]">
                    {t.label}
                    <Badge tone={RISK[t.risk].tone}>{RISK[t.risk].label}</Badge>
                    {t.enabled !== t.default && <span className="text-[10px] font-semibold text-[#667085]">(ডিফল্ট: {t.default ? "চালু" : "বন্ধ"})</span>}
                  </p>
                  <p className="text-xs text-[#667085]">{t.desc || t.warn} <code className="ml-1 text-[10px] text-[#98A2B3]">{t.key}</code></p>
                  {t.risk === "harmful" && t.enabled && <p className="mt-1 text-xs font-semibold text-[#B42318]"><i className="ti ti-alert-triangle mr-0.5" aria-hidden="true" />{t.warn}</p>}
                </div>
                <Switch on={t.enabled} disabled={busy === t.key} onClick={() => toggle(t)} label={`${t.label} ${t.enabled ? "বন্ধ করুন" : "চালু করুন"}`} />
              </li>
            ))}
          </ul>
        </Section>
      ))}
      <Section title="বদলের ইতিহাস">
        {data.history.length === 0 ? <Empty>এখনো কোনো বদল নেই — সব ডিফল্টে।</Empty> : (
          <ul className="divide-y divide-[#EAECF0] text-xs">
            {data.history.map((h, i) => (
              <li key={i} className="flex flex-wrap gap-2 py-1.5">
                <span className="text-[#667085]">{formatDateTime(h.at)}</span><b>{h.tool}</b>
                <Badge tone={h.enabled ? (h.harmful ? "red" : "teal") : "gray"}>{h.enabled ? "চালু" : "বন্ধ"}</Badge><span>{h.by}</span>
              </li>
            ))}
          </ul>
        )}
      </Section>
      {ask && (
        <Modal title={`${ask.label} চালু করবেন?`} onClose={() => setAsk(null)}>
          <div className="rounded-lg border-2 border-[#D92D20] bg-[#FEF3F2] p-3 text-sm text-[#7A271A]">
            <p className="flex items-center gap-1.5 font-black text-[#B42318]"><i className="ti ti-alert-octagon text-lg" aria-hidden="true" />সতর্কতা: এটা চালু করলে সমস্যা হতে পারে</p>
            <p className="mt-2">{ask.warn}</p>
            <p className="mt-2 text-xs">Hermes আলাদা container-এ থাকে (host-এর ফাইল, Docker বা database-এর পাসওয়ার্ড নেই), কিন্তু সেই container-এর ভেতরে এই tool যা পারে সবই করতে পারবে। কাজ শেষে আবার বন্ধ করুন।</p>
          </div>
          <label className="mt-3 flex items-start gap-2 text-sm font-bold text-[#101828]">
            <input type="checkbox" className="mt-0.5" checked={agree} onChange={(e) => setAgree(e.target.checked)} />আমি ঝুঁকি বুঝেছি, তবুও চালু করতে চাই
          </label>
          <div className="mt-4 flex justify-end gap-2">
            <button type="button" onClick={() => setAsk(null)} className="rounded-lg border border-[#D0D5DD] px-3 py-2 text-xs font-bold text-[#344054]">বাতিল</button>
            <button type="button" disabled={!agree || busy === ask.key} onClick={async () => { await apply(ask, true, true); setAsk(null); }}
              className="rounded-lg bg-[#D92D20] px-3 py-2 text-xs font-bold text-white hover:bg-[#B42318] disabled:opacity-50">ঝুঁকি নিয়ে চালু করুন</button>
          </div>
        </Modal>
      )}
    </div>
  );
}
