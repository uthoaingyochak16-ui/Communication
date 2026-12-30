import { useEffect, useState } from "react";
import { getAiTaskModels, saveAiTaskModels } from "../../../api/social.js";
import { Btn, errorText } from "../ui.jsx";
import { Section } from "../social/AiBits.jsx";

const TIER = { fast: "দ্রুত, কম খরচ", balanced: "প্রতিদিনের সব কাজ", deep: "জটিল কাজ, বেশি খরচ", other: "চ্যাটের জন্য নয়" };

/** "কোন কাজে কোন মডেল" (user, 20 Dec 2026): each kind of work gets a switched-on key + one of its models; empty = the main AI.
 *  The main AI and the other keys stay its backups. A model picked in the AI chat's menu still wins there. */
export default function TaskModelsCard({ canEdit }) {
  const [data, setData] = useState(null);
  const [picks, setPicks] = useState({});
  const [state, setState] = useState({ busy: false, msg: "", error: "" });

  function take(d) {
    setData(d);
    setPicks(Object.fromEntries(d.tasks.filter((t) => t.choice).map((t) => [t.key, `${t.choice.key_id}::${t.choice.model}`])));
  }
  useEffect(() => {
    getAiTaskModels().then(({ data: d }) => take(d)).catch((err) => setState({ busy: false, msg: "", error: errorText(err) }));
  }, []);

  async function save() {
    setState({ busy: true, msg: "", error: "" });
    const choices = Object.fromEntries(Object.entries(picks).filter(([, v]) => v).map(([task, v]) => {
      const [key_id, ...rest] = v.split("::");
      return [task, { key_id, model: rest.join("::") }];
    }));
    try {
      const { data: d } = await saveAiTaskModels(choices);
      take(d);
      setState({ busy: false, msg: "সেভ হয়েছে — পরের AI কল থেকেই এই মডেল চলবে।", error: "" });
    } catch (err) {
      setState({ busy: false, msg: "", error: errorText(err) });
    }
  }

  if (!data) {
    return (
      <Section title="কোন কাজে কোন মডেল" icon="ti-route">
        <div className="px-4 py-3 text-xs text-[#667085]">{state.error || "লোড হচ্ছে…"}</div>
      </Section>
    );
  }
  const mainName = data.main ? `প্রধান AI (${data.main.name ? `${data.main.name} · ` : ""}${data.main.model})` : "প্রধান AI (চালু কী নেই)";
  return (
    <Section title="কোন কাজে কোন মডেল" icon="ti-route"
      hint="প্রতিটি কাজের জন্য আলাদা মডেল বাছুন — খালি রাখলে প্রধান AI চলে। বাছাই করা মডেল না চললে প্রধান AI ও বাকি কী ব্যাকআপ হিসেবে চলে।"
      actions={canEdit && <Btn className="h-8" onClick={save} disabled={state.busy}>{state.busy ? "সেভ হচ্ছে…" : "সেভ করুন"}</Btn>}>
      <div className="divide-y divide-[#F2F4F7]">
        {data.tasks.map((t) => (
          <div key={t.key} className="flex flex-wrap items-center gap-x-3 gap-y-1.5 px-4 py-2.5">
            <div className="min-w-[12rem] flex-1">
              <div className="text-[13px] font-semibold text-[#101828]">{t.label}</div>
              <div className="text-[11.5px] text-[#667085]">{t.covers}</div>
              {t.stale && <div className="text-[11.5px] font-semibold text-[#B42318]">আগে বাছাই করা কী এখন বন্ধ — প্রধান AI চলছে।</div>}
            </div>
            <select aria-label={`${t.label} — মডেল`} disabled={!canEdit} value={picks[t.key] || ""}
              onChange={(e) => setPicks((p) => ({ ...p, [t.key]: e.target.value }))}
              className="h-9 w-full rounded-lg border border-[#D0D5DD] bg-white px-2 text-[13px] text-[#344054] sm:w-72">
              <option value="">{mainName}</option>
              {data.keys.map((k) => (
                <optgroup key={k.id} label={k.name || k.provider}>
                  {k.models.map((m) => <option key={m.id} value={`${k.id}::${m.id}`}>{m.name}{TIER[m.hint?.tier] ? ` — ${TIER[m.hint.tier]}` : ""}</option>)}
                </optgroup>
              ))}
            </select>
          </div>
        ))}
      </div>
      {(state.msg || state.error) && (
        <div role="status" className={`mx-4 mb-3 rounded-lg px-3 py-2 text-xs font-semibold ${state.error ? "bg-[#FEF3F2] text-[#B42318]" : "bg-[#ECFDF3] text-[#067647]"}`}>
          {state.error || state.msg}
        </div>
      )}
      <p className="border-t border-[#F2F4F7] px-4 py-2 text-[11.5px] text-[#667085]">
        AI চ্যাটের মেনু থেকে কেউ নিজে মডেল বাছলে সেখানে সেটিই চলে; ব্যক্তিগত / গ্রুপের নিজের কী-ও বদলায় না। Hermes-এর মডেল Hermes এজেন্টের পাতায়, ভয়েস শোনা শুধু শুনতে পারা কী দিয়ে হয়।
      </p>
    </Section>
  );
}
