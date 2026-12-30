import { useEffect, useState } from "react";
import { getAiAccessBoard, getAiBuiltin, saveAiAccessBoard, saveAiBuiltin, syncAiBuiltin } from "../../../api/social.js";
import { Badge, Btn, ErrorLine, errorText } from "../ui.jsx";
import { Section } from "./AiBits.jsx";
import { timeLabel } from "./socialData.js";

const bn = (n) => String(n ?? 0).replace(/\d/g, (d) => "০১২৩৪৫৬৭৮৯"[d]);

// ── অ্যাক্সেস কন্ট্রোল বোর্ড: AI কোন ডেটা পড়বে, কোন কাজ করবে ──────────────────────────────

function BoardSwitch({ item, disabled, busy, onChange }) {
  return (
    <label className={`flex items-start gap-3 rounded-lg border px-3 py-2.5 transition ${item.on ? "border-[#B2DDFF] bg-[#F5FAFF]" : "border-[#E4E7EC] bg-white"} ${disabled ? "opacity-70" : "cursor-pointer hover:border-[#84ADFF]"}`}>
      <input type="checkbox" className="mt-0.5 h-4 w-4 shrink-0 accent-[#2554C7]" checked={Boolean(item.on)} disabled={disabled || busy}
        onChange={(e) => onChange(item.key, e.target.checked)} />
      <span className="min-w-0">
        <span className="flex flex-wrap items-center gap-1.5 text-sm font-semibold text-[#101828]">
          {item.label}
          <Badge tone={item.on ? "teal" : "gray"}>{item.on ? "অনুমতি আছে" : "বন্ধ"}</Badge>
        </span>
        {item.hint && <span className="mt-0.5 block text-xs leading-5 text-[#667085]">{item.hint}</span>}
      </span>
    </label>
  );
}

export function AccessBoard({ canEdit }) {
  const [board, setBoard] = useState(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    getAiAccessBoard().then(({ data }) => setBoard(data)).catch((err) => setError(errorText(err)));
  }, []);

  async function change(key, on) {
    setBusy(key);
    setError("");
    try {
      const { data } = await saveAiAccessBoard({ [key]: on });
      setBoard(data);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy("");
    }
  }

  if (!board) return error ? <ErrorLine>{error}</ErrorLine> : <p className="py-8 text-center text-sm text-[#667085]">লোড হচ্ছে…</p>;
  return (
    <div className="space-y-3">
      {!canEdit && <p className="text-xs text-[#667085]">শুধু দেখা যাবে — বদলাতে "AI এজেন্টের অ্যাক্সেস কন্ট্রোল বোর্ড" অনুমতি লাগবে।</p>}
      <ErrorLine>{error}</ErrorLine>
      {board.groups.map((group) => (
        <Section key={group.key} title={group.title} hint={group.hint}>
          <div className="grid gap-2 md:grid-cols-2">
            {group.items.map((item) => <BoardSwitch key={item.key} item={item} disabled={!canEdit} busy={busy === item.key} onChange={change} />)}
          </div>
        </Section>
      ))}
      <Section title="AI কখনোই যা পাবে না">
        <ul className="grid gap-x-4 gap-y-1.5 md:grid-cols-2">
          {board.never.map((line) => (
            <li key={line} className="flex items-start gap-2 text-sm text-[#344054]">
              <i className="ti ti-lock mt-0.5 text-[#B42318]" aria-hidden="true" />{line}
            </li>
          ))}
        </ul>
      </Section>
    </div>
  );
}

// ── বিল্ট-ইন ডেটা: যোগাযোগ তালিকা, বই, ওয়েবসাইটের লিংক ────────────────────────────────

export function BuiltinData({ canEdit }) {
  const [state, setState] = useState(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [note, setNote] = useState("");

  useEffect(() => {
    getAiBuiltin().then(({ data }) => setState(data)).catch((err) => setError(errorText(err)));
  }, []);

  async function sync() {
    setBusy("sync");
    setError("");
    setNote("");
    try {
      const { data } = await syncAiBuiltin();
      setState(data);
      const failed = Object.entries(data.result || {}).filter(([, v]) => !v.ok).map(([k]) => k);
      const added = Object.values(data.result || {}).reduce((n, v) => n + (v.added || 0) + (v.updated || 0), 0);
      setNote(failed.length ? `কিছু উৎস থেকে আনা যায়নি: ${failed.join(", ")}` : `আপডেট শেষ — ${bn(added)}টি সারি নতুন / বদলেছে।`);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy("");
    }
  }
  async function setAuto(on) {
    setBusy("auto");
    try {
      const { data } = await saveAiBuiltin({ auto_update: on });
      setState(data);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy("");
    }
  }

  if (!state) return error ? <ErrorLine>{error}</ErrorLine> : <p className="py-8 text-center text-sm text-[#667085]">লোড হচ্ছে…</p>;
  return (
    <div className="space-y-3">
      <Section title="ওয়েবসাইটের তথ্য: যোগাযোগ, বই, লিংক ও সব লেখা"
        hint="quantummethod.org.bd থেকে প্রতিদিন নিজে আপডেট হয় (সব লেখার তালিকা সপ্তাহে একবার পুরো মিলিয়ে দেখা হয়); আপনার বদলানো / মোছা সারি আপডেটে বদলায় না।"
        actions={(
          <>
            <label className="flex h-8 items-center gap-2 text-xs font-semibold text-[#344054]">
              <input type="checkbox" className="h-4 w-4 accent-[#2554C7]" checked={state.auto_update} disabled={!canEdit || busy === "auto"}
                onChange={(e) => setAuto(e.target.checked)} /> প্রতিদিন নিজে আপডেট
            </label>
            {canEdit && <Btn variant="outline" className="h-8" onClick={sync} disabled={busy === "sync"}><i className="ti ti-refresh" aria-hidden="true" /> {busy === "sync" ? "আপডেট হচ্ছে…" : "এখনই আপডেট"}</Btn>}
          </>
        )}>
        <p className="text-xs text-[#667085]">শেষ আপডেট: {state.last_sync ? timeLabel(state.last_sync) : "এখনো হয়নি"} · প্রশ্নোত্তর নলেজে {bn(state.qa_total)}টি এন্ট্রি</p>
        {note && <p className="text-xs font-semibold text-[#0B6E63]">{note}</p>}
        <ErrorLine>{error}</ErrorLine>
        <ul className="grid gap-2 md:grid-cols-2 xl:grid-cols-4">
          {state.sheets.map((sheet) => (
            <li key={sheet.name} className="flex flex-col rounded-lg border border-[#E4E7EC] bg-white px-4 py-3">
              <div className="flex items-center justify-between gap-2">
                <p className="truncate text-sm font-bold text-[#101828]">{sheet.title}</p>
                <Badge tone={sheet.enabled ? "teal" : "amber"}>{sheet.enabled ? "AI ব্যবহার করছে" : "বন্ধ"}</Badge>
              </div>
              <p className="mt-1 text-2xl font-bold tabular-nums text-[#101828]">{bn(sheet.rows)}<span className="ml-1 text-xs font-semibold text-[#667085]">টি সারি</span></p>
              <p className="mt-0.5 text-[11px] text-[#667085]">
                বদলানো {bn(sheet.edited)} · হাতে যোগ {bn(sheet.added_by_hand)} · মোছা {bn(sheet.deleted)}
              </p>
              <div className="mt-2 flex items-center justify-between gap-2 border-t border-[#F2F4F7] pt-2 text-xs">
                <a className="font-semibold text-[#2554C7] hover:underline" href="/admin/agent-actions?tab=social&s=sheets">শিটে সম্পাদনা</a>
                <a className="inline-flex items-center gap-1 text-[#667085] hover:underline" href={sheet.source} target="_blank" rel="noreferrer">উৎস<i className="ti ti-external-link" aria-hidden="true" /></a>
              </div>
            </li>
          ))}
        </ul>
      </Section>
    </div>
  );
}
