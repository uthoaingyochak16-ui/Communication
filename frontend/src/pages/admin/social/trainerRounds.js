import { sendAiTrainerRound } from "../../../api/social.js";

// `shouldStop()`: checked between rounds (the AI chat's stop button) — a running round still finishes
// `keyId` + `model`: a choice of the model menu (only what this person may use — the server checks again)
// `attachments`: files read to text by /trainer/attach ({name, kind, text}) — sent with round 1 only
// `chatId`: the saved AI-chat conversation — a long chat's summary of its older part goes to the model
export async function runTrainerRounds({ model, keyId = "", chatId = "", turns, current, onRound, shouldStop, attachments = [] }) {
  let next = { turns, current, round: 1 };
  let says = [];
  let steps = [];
  let saved = [];
  let activeModel = model;

  for (let guard = 0; guard < 16 && next && !shouldStop?.(); guard += 1) { // the server stops at 14 rounds
    const { data } = await sendAiTrainerRound({ model, key_id: keyId || "", ...(chatId ? { chat_id: chatId } : {}), ...next,
      ...(next.round === 1 && attachments.length ? { attachments } : {}) });
    if (data.say && !says.includes(data.say)) says = [...says, data.say];
    steps = [...steps, ...(data.steps || [])];
    saved = [...saved, ...(data.saved || [])];
    activeModel = data.model || activeModel;
    next = data.done ? null : data.next;
    onRound?.({
      text: says.join("\n\n"),
      steps,
      saved,
      model: activeModel,
      round: next?.round || 1,
      changedAt: Date.now(),
    });
  }

  return { text: says.join("\n\n") || "কাজ শেষ।", steps, saved, model: activeModel };
}
