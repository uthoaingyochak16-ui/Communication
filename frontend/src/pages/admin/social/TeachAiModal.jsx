import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { getAiTrainerModels } from "../../../api/social.js";
import { readModelPref, writeModelPref } from "../../../api/aiChat.js";
import useAutoGrow from "../../../hooks/useAutoGrow.js";
import ModelPicker from "../../../components/ModelPicker.jsx";
import { TIER } from "../../../components/modelTiers.js";
import { Badge, errorText } from "../ui.jsx";
import TrainerProgress from "./TrainerProgress.jsx";
import { runTrainerRounds } from "./trainerRounds.js";

// Social Inbox → a guest's chat → an AI reply → "AI-কে শেখান": the admin says what was wrong / what to learn; the
// trainer (ai_trainer.py, one round per request) saves it as a rule / lesson / skill / knowledge answer. The model menu
// is the same as the AI chat's: every model this person may use (role / person permission), each with a hint of
// which work it suits. Several instructions can follow each other (the earlier ones go along as the conversation).
const SAVED_TYPES = {
  rule: { label: "স্থায়ী নির্দেশ", tone: "blue", page: "rules" },
  lesson: { label: "নিয়ম / সঠিক উত্তর", tone: "teal", page: "lessons" },
  skill: { label: "স্কিল (প্রক্রিয়া)", tone: "pink", page: "skills" },
  memory: { label: "মনে রাখা উত্তর", tone: "gray", page: "lessons" },
  answer: { label: "নলেজে উত্তর", tone: "teal", page: "items" },
  access: { label: "অ্যাক্সেস বোর্ড", tone: "amber", page: "access" },
  deleted: { label: "মোছা হয়েছে", tone: "red", page: "lessons" },
};

// one tap starts the instruction (the admin finishes the sentence)
const STARTERS = [
  { icon: "ti-circle-x", text: "উত্তরটা ভুল। সঠিক তথ্য হলো: " },
  { icon: "ti-text-size", text: "উত্তর আরও ছোট ও সহজ করো — " },
  { icon: "ti-mood-smile", text: "ভাষা / টোন বদলাও: " },
  { icon: "ti-user-share", text: "এ ধরনের প্রশ্নে নিজে উত্তর না দিয়ে স্টাফের কাছে পাঠাও, কারণ " },
];

const MAX_SOURCE = 7000;

export default function TeachAiModal({ message, time, meId, onClose }) {
  const userId = meId; // the model choice is remembered per person (shared with the AI chat)
  const [menu, setMenu] = useState(null); // {configured, groups, default}
  const [chosen, setChosen] = useState(null); // {key_id, model}
  const [instruction, setInstruction] = useState("");
  const [runs, setRuns] = useState([]); // [{ text, progress }]
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [showAll, setShowAll] = useState(false);
  const input = useAutoGrow(instruction, 160);
  const bottom = useRef(null);

  useEffect(() => {
    let alive = true;
    getAiTrainerModels()
      .then(({ data }) => {
        if (!alive) return;
        const groups = data.groups || [];
        setMenu({ configured: data.configured !== false && groups.length > 0, groups, default: data.default });
        const pref = readModelPref(userId);
        const ok = pref && groups.some((g) => g.key_id === pref.key_id && g.models.some((m) => m.id === pref.model));
        setChosen(ok ? pref : data.default || null);
      })
      .catch((err) => { if (alive) { setMenu({ configured: false, groups: [] }); setError(errorText(err)); } });
    return () => { alive = false; };
  }, [userId]);

  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape" && !busy) onClose(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [busy, onClose]);

  useEffect(() => { bottom.current?.scrollIntoView({ block: "end" }); }, [runs]);

  const chosenModel = useMemo(() => {
    const g = menu?.groups?.find((x) => x.key_id === chosen?.key_id);
    return g?.models.find((m) => m.id === chosen?.model) || null;
  }, [menu, chosen]);

  const body = String(message.body || "");
  const long = body.length > 320;

  function addStarter(text) {
    setInstruction((cur) => (cur.trim() ? `${cur.trim()}\n${text}` : text));
    setTimeout(() => {
      const el = input.current;
      if (el) { el.focus(); el.setSelectionRange(el.value.length, el.value.length); }
    }, 0);
  }

  async function teach(e) {
    e?.preventDefault();
    const text = instruction.trim();
    if (!text || busy || !menu?.configured) return;

    const source = body.slice(0, MAX_SOURCE);
    const current = `ইনবক্সে AI-এর আগের উত্তর:\n${source}\n\nঅ্যাডমিনের শেখানোর নির্দেশ:\n${text}\n\nশুধু সাধারণ নিয়ম / স্কিল / নলেজ শেখাও; অতিথির ব্যক্তিগত তথ্য কোনো স্থায়ী শেখায় সংরক্ষণ কোরো না।`;
    // the earlier instructions of this pop-up go along, so "আরেকটু ছোট করো" follows the last one
    const turns = runs.flatMap((r) => [{ role: "user", text: r.text }, { role: "assistant", text: r.progress?.text || "" }])
      .filter((t) => t.text).slice(-12);
    const started = Date.now();
    const index = runs.length;
    const set = (patch) => setRuns((all) => all.map((r, i) => (i === index ? { ...r, progress: { ...r.progress, ...patch } } : r)));
    setBusy(true);
    setError("");
    setInstruction("");
    setRuns((all) => [...all, { text, progress: { text: "", steps: [], saved: [], model: chosen?.model || "", working: true, round: 1, startedAt: started, changedAt: started } }]);
    try {
      const result = await runTrainerRounds({
        model: chosen?.model || "", keyId: chosen?.key_id || "", turns, current, onRound: set,
      });
      set({ ...result, working: false, finishedAt: Date.now() });
    } catch (err) {
      setError(errorText(err));
      set({ working: false, finishedAt: Date.now(), failed: true });
    } finally {
      setBusy(false);
    }
  }

  const tier = TIER[chosenModel?.tier];

  return createPortal(
    <div className="fixed inset-0 z-[60] flex items-end justify-center bg-[#101828]/45 p-0 backdrop-blur-[2px] sm:items-center sm:p-4"
      onMouseDown={(e) => { if (e.target === e.currentTarget && !busy) onClose(); }}>
      <div role="dialog" aria-modal="true" aria-labelledby="teach-ai-title" data-teach-ai=""
        className="flex max-h-[92vh] w-full flex-col overflow-hidden rounded-t-3xl bg-white shadow-2xl sm:max-h-[88vh] sm:max-w-2xl sm:rounded-3xl">
        {/* header */}
        <div className="flex items-start gap-3 px-5 pb-3 pt-5">
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-gradient-to-br from-[#7A5AF8] to-[#6741D9] text-white shadow-sm">
            <i className="ti ti-school text-xl" aria-hidden="true" />
          </span>
          <div className="min-w-0 flex-1">
            <h2 id="teach-ai-title" className="text-base font-bold text-[#101828]">AI-কে শেখান</h2>
            <p className="mt-0.5 text-xs leading-5 text-[#667085]">কী ভুল হয়েছে বা পরের বার কী করবে বলুন — AI নিজে নিয়ম, স্কিল বা নলেজ হিসেবে সংরক্ষণ করবে।</p>
          </div>
          <button type="button" onClick={onClose} disabled={busy} aria-label="বন্ধ"
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-[#667085] hover:bg-[#F2F4F7] disabled:opacity-40">
            <i className="ti ti-x text-lg" aria-hidden="true" />
          </button>
        </div>

        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 pb-4">
          {/* the reply being taught about */}
          <figure className="rounded-2xl border border-[#E4E7EC] bg-[#F9FAFB]">
            <figcaption className="flex items-center gap-2 border-b border-[#EAECF0] px-4 py-2 text-xs">
              <span className="flex h-6 w-6 items-center justify-center rounded-full bg-[#F4F3FF] text-[#6741D9]"><i className="ti ti-robot text-sm" aria-hidden="true" /></span>
              <span className="font-semibold text-[#344054]">AI-এর উত্তর</span>
              <span className="text-[#98A2B3]">অটো-উত্তর{time ? ` · ${time}` : ""}</span>
            </figcaption>
            <blockquote className={`whitespace-pre-wrap break-words px-4 py-3 text-sm leading-6 text-[#344054] ${long && !showAll ? "line-clamp-4" : "max-h-60 overflow-y-auto"}`}>
              {body}
            </blockquote>
            {long && (
              <button type="button" onClick={() => setShowAll((v) => !v)} className="px-4 pb-2.5 text-xs font-semibold text-[#6741D9] hover:underline">
                {showAll ? "কম দেখান" : "পুরো উত্তর দেখুন"}
              </button>
            )}
            {body.length > MAX_SOURCE && <p className="px-4 pb-2.5 text-[11px] text-[#667085]">শেখানোর সময় উত্তরের প্রথম ৭,০০০ অক্ষর ব্যবহার হবে।</p>}
          </figure>

          {/* what was taught so far */}
          {runs.map((run, i) => (
            <div key={i} className="space-y-2">
              <div className="flex justify-end">
                <p className="max-w-[85%] whitespace-pre-wrap break-words rounded-2xl rounded-br-md bg-[#F4F3FF] px-3.5 py-2.5 text-sm leading-6 text-[#344054]">{run.text}</p>
              </div>
              <div className="rounded-2xl border border-[#E4E7EC] bg-white p-3">
                <TrainerProgress message={run.progress} />
                {run.progress.text && <p className="whitespace-pre-line break-words text-sm leading-6 text-[#344054]">{run.progress.text}</p>}
                {run.progress.saved?.length > 0 && (
                  <ul className="mt-2 space-y-1.5">
                    {run.progress.saved.map((item, index) => {
                      const type = SAVED_TYPES[item.type] || { label: item.type, tone: "gray", page: "lessons" };
                      return (
                        <li key={`${item.id || item.title}-${index}`} className="flex flex-wrap items-center gap-2 rounded-xl border border-[#EAECF0] bg-[#F9FAFB] px-3 py-2 text-xs">
                          <i className="ti ti-circle-check text-[#12B76A]" aria-hidden="true" />
                          <Badge tone={type.tone}>{type.label}</Badge>
                          <span className="min-w-0 flex-1 truncate text-[#344054]">{item.title}</span>
                          <a className="font-semibold text-[#6741D9] hover:underline" href={`/admin/agent-actions?tab=social&s=${type.page}`}>দেখুন</a>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>
            </div>
          ))}

          {!runs.length && menu?.configured && (
            <div className="flex flex-wrap gap-2" aria-label="দ্রুত শুরু">
              {STARTERS.map((s) => (
                <button key={s.text} type="button" onClick={() => addStarter(s.text)} disabled={busy}
                  className="inline-flex items-center gap-1.5 rounded-full border border-[#E4E7EC] bg-white px-3 py-1.5 text-xs font-medium text-[#475467] hover:border-[#BDB4FE] hover:bg-[#F9F8FF] hover:text-[#5925DC]">
                  <i className={`ti ${s.icon} text-[#7A5AF8]`} aria-hidden="true" />{s.text.replace(/[:—,]?\s*(কারণ\s*)?$/, "")}
                </button>
              ))}
            </div>
          )}
          <div ref={bottom} />
        </div>

        {/* composer — like the AI chat: text, then model menu · send */}
        <form onSubmit={teach} className="border-t border-[#EAECF0] bg-white px-4 pb-4 pt-3">
          {error && <p role="alert" className="mb-2 rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs font-medium text-[#D92D20]">{error}</p>}
          {menu && !menu.configured && (
            <p className="mb-2 flex items-center gap-2 rounded-lg bg-[#FFFAEB] px-3 py-2 text-xs font-medium text-[#B54708]">
              <i className="ti ti-alert-triangle" aria-hidden="true" />
              ব্যবহারের অনুমতি আছে এমন AI মডেল নেই।
              <a className="ml-auto font-semibold underline" href="/admin/settings?open=ai-model">AI মডেল ও API কী</a>
            </p>
          )}
          <div className="rounded-2xl border border-[#D0D5DD] bg-white shadow-sm transition focus-within:border-[#7A5AF8] focus-within:ring-4 focus-within:ring-[#7A5AF8]/10">
            <textarea
              ref={input}
              autoFocus
              rows={2}
              maxLength={6000}
              value={instruction}
              onChange={(e) => setInstruction(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) teach(e); }}
              disabled={busy}
              aria-label="শেখানোর নির্দেশ"
              placeholder={runs.length ? "আরও কিছু শেখাতে চাইলে লিখুন…" : "কী ভুল হয়েছে বা কী শেখাতে চান লিখুন…"}
              className="block max-h-40 min-h-[3.5rem] w-full resize-none rounded-2xl bg-transparent px-4 pt-3 text-sm leading-6 text-[#101828] outline-none placeholder:text-[#98A2B3] disabled:cursor-not-allowed"
            />
            <div className="flex items-center gap-2 px-2 pb-2">
              <ModelPicker align="left" groups={menu?.groups || []} value={chosen} disabled={!menu?.groups?.length || busy}
                placeholder={menu === null ? "মডেল লোড হচ্ছে…" : "মডেল বাছুন"}
                onChange={(v) => { const next = { key_id: v.key_id, model: v.model }; setChosen(next); if (v.key_id) writeModelPref(userId, next); }} />
              {tier && (
                <span className="hidden min-w-0 truncate text-[11px] text-[#667085] sm:inline" title={chosenModel.note}>
                  <i className={`ti ${tier.icon} mr-0.5`} aria-hidden="true" />{chosenModel.note}
                </span>
              )}
              <button type="submit" disabled={busy || !instruction.trim() || !menu?.configured}
                className="ml-auto flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[#6741D9] text-white transition hover:bg-[#5632C2] disabled:cursor-not-allowed disabled:opacity-40"
                aria-label="শেখানো পাঠান" title="শেখানো পাঠান (Enter)">
                <i className={`ti ${busy ? "ti-loader-2 animate-spin" : "ti-arrow-up"} text-base`} aria-hidden="true" />
              </button>
            </div>
          </div>
          <p className="mt-2 text-center text-[11px] text-[#98A2B3]">অতিথির নাম, ফোন বা ব্যক্তিগত তথ্য কখনো স্থায়ী শেখায় সংরক্ষণ হয় না।</p>
        </form>
      </div>
    </div>,
    document.body,
  );
}
