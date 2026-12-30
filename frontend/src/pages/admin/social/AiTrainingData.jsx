import { useCallback, useEffect, useRef, useState } from "react";
import { trainingBefore, trainingCommit, trainingExport, trainingPreview, trainingStatus } from "../../../api/knowledge.js";
import { Btn, ErrorLine, Modal, errorText } from "../ui.jsx";
import { Section, StatTile } from "./AiBits.jsx";

// ট্রেন ডেটা (AI এজেন্ট → AI-কে শেখানো, Super Admin): everything the AI was taught as one file — download it here, upload
// it in the main server's app. An upload REPLACES the AI data there; guests, chats, tasks and users are never touched.

const bn = (n) => Number(n || 0).toLocaleString("bn-BD");
const when = (iso) => (iso ? new Date(iso).toLocaleString("bn-BD", { dateStyle: "medium", timeStyle: "short" }) : "");
const NAMES = [
  ["ai_lessons", "নিয়ম, স্কিল, লেসন ও মেমরি", "ti-bulb"],
  ["social_qa", "প্রশ্নোত্তর", "ti-messages"],
  ["knowledge_sheets", "শিট", "ti-table"],
  ["knowledge_sheet_rows", "শিটের সারি", "ti-list"],
  ["social_knowledge_files", "ফাইল", "ti-files"],
  ["knowledge_variables", "ভেরিয়েবল", "ti-variable"],
];

/** An error answer to a file download arrives as a blob: read its message. */
async function blobError(err) {
  try {
    return JSON.parse(await err.response.data.text()).detail || errorText(err);
  } catch {
    return errorText(err);
  }
}

export default function AiTrainingData() {
  const [info, setInfo] = useState(null);
  const [plan, setPlan] = useState(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const input = useRef(null);
  const last = info?.last || {};
  const running = last.status === "running";

  const load = useCallback(() => trainingStatus().then((r) => setInfo(r.data)).catch((err) => setError(errorText(err))), []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!running) return undefined;
    const timer = setInterval(load, 3000);
    return () => clearInterval(timer);
  }, [running, load]);

  async function save(kind, fetchFile, fallback) {
    setError("");
    setBusy(kind);
    try {
      const { data, headers } = await fetchFile();
      const name = /filename="([^"]+)"/.exec(headers["content-disposition"] || "")?.[1] || fallback;
      const url = URL.createObjectURL(data);
      Object.assign(document.createElement("a"), { href: url, download: name }).click();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
    } catch (err) {
      setError(await blobError(err));
    } finally {
      setBusy("");
    }
  }

  async function choose(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setError("");
    setBusy("preview");
    try {
      setPlan({ ...(await trainingPreview(file)).data, name: file.name });
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy("");
    }
  }

  async function confirm() {
    setBusy("commit");
    try {
      await trainingCommit(plan.token);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setPlan(null);
      setBusy("");
      load();
    }
  }

  return (
    <div className="space-y-4">
      <ErrorLine>{error}</ErrorLine>
      <div role="status" aria-live="polite">
        {running && <p className="rounded-lg bg-[#EEF4FF] px-3 py-2 text-sm text-[#17368F]">ট্রেন ডেটা বসছে, ১–২ মিনিট লাগতে পারে। এই পেজ বন্ধ করলেও কাজ চলবে।</p>}
        {last.status === "done" && <p className="rounded-lg bg-[#E6F7F5] px-3 py-2 text-sm text-[#0B6E63]">✓ শেষ আপলোড বসেছে: {when(last.at)}{last.by ? ` · ${last.by}` : ""}</p>}
        {last.status === "failed" && <p className="rounded-lg bg-[#FEF3F2] px-3 py-2 text-sm text-[#B42318]">শেষ আপলোড ({when(last.at)}) বসেনি। আগের AI ডেটা যেমন ছিল তেমনই আছে। আবার চেষ্টা করুন।</p>}
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
        {NAMES.map(([key, label, icon]) => <StatTile key={key} icon={icon} label={label} value={info ? bn(info.counts[key]) : "…"} />)}
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Section icon="ti-download" title="১. এখান থেকে নিন" hint="AI-কে শেখানো সব কিছু একটি ফাইলে">
          <p className="text-sm leading-6 text-[#475467]">ফাইলে অতিথি, চ্যাট, কাজ, ইউজার বা AI কী থাকে না।</p>
          <Btn disabled={Boolean(busy) || running} onClick={() => save("export", trainingExport, "ai-train-data.gz")}>
            <i className="ti ti-download" aria-hidden="true" /> {busy === "export" ? "তৈরি হচ্ছে…" : "ট্রেন ডেটা ডাউনলোড"}
          </Btn>
        </Section>

        <Section icon="ti-upload" title="২. Main server-এ বসান" hint="Main server-এর অ্যাপে এই পেজ খুলে ফাইলটি দিন">
          <p className="text-sm leading-6 text-[#475467]">এই অ্যাপের AI ডেটা <b>পুরোটা বদলে</b> ফাইলেরটা বসবে, মিশবে না। অতিথি, চ্যাট, কাজ ও ইউজার বদলায় না।</p>
          <input ref={input} type="file" accept=".gz" className="hidden" onChange={choose} aria-label="ট্রেন ডেটার ফাইল" />
          <div className="flex flex-wrap gap-2">
            <Btn variant="outline" disabled={Boolean(busy) || running} onClick={() => input.current?.click()}>
              <i className="ti ti-upload" aria-hidden="true" /> {busy === "preview" ? "ফাইল পড়া হচ্ছে…" : "ট্রেন ডেটা আপলোড"}
            </Btn>
            {info?.has_before && (
              <Btn variant="ghost" disabled={Boolean(busy) || running} onClick={() => save("before", trainingBefore, "ai-data-before.gz")}>
                <i className="ti ti-history" aria-hidden="true" /> আপলোডের আগের ডেটা ডাউনলোড
              </Btn>
            )}
          </div>
        </Section>
      </div>

      {plan && (
        <Modal title="এই ডেটা বসাবেন?" onClose={() => setPlan(null)}>
          <p className="text-sm text-[#475467]">{plan.name} · তৈরি {when(plan.made_at)}</p>
          <table className="mt-3 w-full text-sm">
            <thead><tr className="border-b border-[#E4E7EC] text-left text-xs text-[#667085]"><th className="py-1.5 font-semibold">ধরন</th><th className="text-right font-semibold">এখন আছে</th><th className="text-right font-semibold">বসবে</th></tr></thead>
            <tbody>
              {NAMES.map(([key, label]) => (
                <tr key={key} className="border-b border-[#F2F4F7]"><td className="py-1.5 text-[#101828]">{label}</td><td className="text-right tabular-nums">{bn(plan.counts[key].now)}</td><td className="text-right font-semibold tabular-nums">{bn(plan.counts[key].file)}</td></tr>
              ))}
            </tbody>
          </table>
          <p className="mt-3 rounded-lg bg-[#FFF6E5] px-3 py-2 text-xs leading-5 text-[#B54708]">
            এই অ্যাপে AI-কে আলাদা করে যা শেখানো হয়েছে, ফাইলে না থাকলে তা চলে যাবে। এখনকার ডেটা আগে একটি ফাইলে রাখা হবে, তাই ফেরানো যাবে।
          </p>
          <div className="mt-4 flex justify-end gap-2">
            <Btn variant="outline" onClick={() => setPlan(null)}>বাতিল</Btn>
            <Btn variant="danger" disabled={busy === "commit"} onClick={confirm}>নিশ্চিত করুন</Btn>
          </div>
        </Modal>
      )}
    </div>
  );
}
