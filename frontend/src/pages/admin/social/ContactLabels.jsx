import { useEffect, useState } from "react";
import { createSocialLabel, setSocialContactLabels } from "../../../api/social.js";
import { errorText } from "../ui.jsx";
import { LABEL_DOT, LABEL_TONES } from "./labelData.js";

export function LabelChip({ label, small = false }) {
  return (
    <span className={`inline-flex max-w-[140px] items-center gap-1 truncate rounded-full border font-semibold ${small ? "px-1.5 py-px text-[10px]" : "px-2 py-0.5 text-[11px]"} ${LABEL_TONES[label.color] || LABEL_TONES.blue}`}
      title={`লেবেল: ${label.name}`}>
      <i className="ti ti-tag text-[10px]" aria-hidden="true" /><span className="truncate">{label.name}</span>
    </span>
  );
}

/** "লেবেল" button beside a conversation (or a guest profile, with its own `saveLabels(ids)`): tick / untick the
 *  team's labels; managers may add a new one here. */
export function ContactLabelPicker({ contact, labels, canManage, onChanged, saveLabels, title = "এই কথোপকথনে লেবেল দিন" }) {
  const store = saveLabels || ((ids) => setSocialContactLabels(contact.id, ids));
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [newName, setNewName] = useState("");
  const chosen = new Set((contact.labels || []).map((l) => l.id));
  useEffect(() => {
    if (!open) return undefined;
    // capture: Escape closes only this box, not the profile card around it
    const onKey = (e) => { if (e.key === "Escape") { e.stopPropagation(); setOpen(false); } };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [open]);

  async function save(ids) {
    setBusy(true);
    setError("");
    try {
      await store(ids);
      window.dispatchEvent(new Event("qf:social-labels")); // the filter's use counts
      onChanged?.();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  function toggle(id) {
    const next = new Set(chosen);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    save([...next]);
  }
  async function addNew(e) {
    e.preventDefault();
    const name = newName.trim();
    if (!name) return;
    setBusy(true);
    setError("");
    try {
      const { data } = await createSocialLabel({ name });
      setNewName("");
      window.dispatchEvent(new Event("qf:social-labels"));
      await store([...chosen, data.id]);
      window.dispatchEvent(new Event("qf:social-labels"));
      onChanged?.();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <span className="relative">
      <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open} title={title}
        className="inline-flex items-center gap-1 rounded-full border border-dashed border-[#D0D5DD] px-2 py-0.5 text-[11px] font-semibold text-[#475467] hover:border-[#84ADFF] hover:bg-[#EEF4FF]">
        <i className="ti ti-tag" aria-hidden="true" />লেবেল
      </button>
      {open && (
        <>
          <button type="button" aria-label="বন্ধ করুন" className="fixed inset-0 z-30 cursor-default" onClick={() => setOpen(false)} />
          <div role="dialog" aria-label="লেবেল বাছুন" className="absolute left-0 top-full z-40 mt-1 w-64 rounded-xl border border-[#E4E7EC] bg-white p-2 shadow-xl">
            <div className="mb-1 px-1 text-[11px] font-black text-[#101828]">লেবেল</div>
            {labels.length === 0 && <div className="px-1 py-2 text-xs text-[#667085]">এখনো কোনো লেবেল নেই।{canManage ? " নিচে নতুন লিখুন।" : " ম্যানেজার পেজ টুলস থেকে বানাবেন।"}</div>}
            <ul className="max-h-56 overflow-y-auto">
              {labels.map((l) => (
                <li key={l.id}>
                  <label className="flex cursor-pointer items-center gap-2 rounded-lg px-1.5 py-1 text-xs hover:bg-[#F9FAFB]">
                    <input type="checkbox" checked={chosen.has(l.id)} disabled={busy} onChange={() => toggle(l.id)} />
                    <span className={`h-2.5 w-2.5 flex-shrink-0 rounded-full ${LABEL_DOT[l.color] || LABEL_DOT.blue}`} aria-hidden="true" />
                    <span className="truncate font-semibold text-[#344054]">{l.name}</span>
                  </label>
                </li>
              ))}
            </ul>
            {canManage && (
              <form onSubmit={addNew} className="mt-1 flex gap-1 border-t border-[#F2F4F7] pt-2">
                <input value={newName} onChange={(e) => setNewName(e.target.value)} maxLength={60} placeholder="নতুন লেবেল"
                  aria-label="নতুন লেবেলের নাম"
                  className="h-7 min-w-0 flex-1 rounded-lg border border-[#D0D5DD] px-2 text-xs outline-none focus:border-[#2554C7]" />
                <button type="submit" disabled={busy || !newName.trim()} className="rounded-lg bg-[#2554C7] px-2 text-xs font-bold text-white disabled:opacity-50">যোগ</button>
              </form>
            )}
            {error && <div className="mt-1 rounded bg-[#FEF3F2] px-2 py-1 text-[11px] text-[#B42318]">{error}</div>}
          </div>
        </>
      )}
    </span>
  );
}
