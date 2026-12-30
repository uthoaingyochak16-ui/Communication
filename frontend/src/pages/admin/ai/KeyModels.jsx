import { useEffect, useMemo, useState } from "react";
import { bulkKeyModels, getModelAccessOptions, loadKeyModels, updateKeyModel } from "../../../api/social.js";
import UserPicker from "../../../components/UserPicker.jsx";
import { Btn, ErrorLine, INPUT, errorText } from "../ui.jsx";

let optionsCache = null; // roles + people, asked once per page visit

/** সেটিংস → AI মডেল ও API কী → one key's "মডেল": every model of the key with an on / off switch and
 *  "কে ব্যবহার করবে" (roles of the Roles page and / or named people; none = everyone with AI chat). Saves at once. */
export default function KeyModels({ item, onApply }) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [opts, setOpts] = useState(optionsCache);
  const [editing, setEditing] = useState(""); // model id whose people are open
  const list = useMemo(() => item.models || [], [item.models]);
  const onCount = list.filter((m) => m.enabled).length;

  useEffect(() => {
    if (!open || opts) return;
    getModelAccessOptions().then(({ data }) => { optionsCache = data; setOpts(data); }).catch(() => setOpts({ roles: [], users: [] }));
  }, [open, opts]);

  async function run(kind, fn) {
    setBusy(kind); setErr("");
    try { onApply(await fn()); } catch (e) { setErr(errorText(e)); } finally { setBusy(""); }
  }
  const shown = useMemo(() => {
    const t = q.trim().toLowerCase();
    return t ? list.filter((m) => m.id.toLowerCase().includes(t) || (m.name || "").toLowerCase().includes(t)) : list;
  }, [q, list]);
  const userName = (id) => opts?.users.find((u) => u.id === id)?.name || "—";
  const who = (m) => (!m.roles.length && !m.users.length ? "সবাই"
    : [m.roles.length && `${m.roles.length}টি রোল`, m.users.length && `${m.users.length} জন`].filter(Boolean).join(", "));

  return (
    <div className="basis-full">
      <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open}
        className="inline-flex h-8 items-center gap-1.5 rounded-lg px-2 text-xs font-semibold text-[#2554C7] hover:bg-[#EEF4FF]">
        <i className={`ti ti-chevron-${open ? "down" : "right"}`} aria-hidden="true" />
        মডেল {list.length ? `(${list.length}টি · ${onCount}টি চালু)` : "(লোড হয়নি)"}
      </button>
      {open && (
        <div className="mt-2 space-y-2 rounded-lg border border-[#E4E7EC] bg-[#FCFCFD] p-3">
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative min-w-[10rem] flex-1">
              <i className="ti ti-search pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-[#98A2B3]" aria-hidden="true" />
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="মডেল খুঁজুন…" aria-label="মডেল খুঁজুন"
                className={`${INPUT} h-9 pl-8`} />
            </div>
            <Btn className="h-9" disabled={!!busy} onClick={() => run("load", () => loadKeyModels(item.id))}>
              <i className={`ti ${busy === "load" ? "ti-loader-2 animate-spin" : "ti-refresh"}`} aria-hidden="true" />মডেল লোড করুন
            </Btn>
            {list.length > 0 && (
              <>
                <Btn variant="outline" className="h-9" disabled={!!busy} onClick={() => run("on", () => bulkKeyModels(item.id, { enabled: true }))}>সব চালু</Btn>
                <Btn variant="outline" className="h-9" disabled={!!busy} onClick={() => run("off", () => bulkKeyModels(item.id, { enabled: false }))}>সব বন্ধ</Btn>
              </>
            )}
          </div>
          <ErrorLine>{err}</ErrorLine>
          {!list.length ? (
            <p className="py-3 text-center text-xs text-[#667085]">এই কী-র মডেলের তালিকা এখনো আনা হয়নি — "মডেল লোড করুন" চাপুন।</p>
          ) : (
            <ul className="max-h-[28rem] divide-y divide-[#F2F4F7] overflow-y-auto rounded-lg border border-[#EAECF0] bg-white">
              {shown.map((m) => (
                <li key={m.id} className="px-3 py-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <Toggle on={m.enabled} disabled={!!busy} label={`${m.name} চালু / বন্ধ`}
                      onToggle={() => run(`t:${m.id}`, () => updateKeyModel(item.id, { model_id: m.id, enabled: !m.enabled }))} />
                    <div className="min-w-0 flex-1">
                      <p className={`truncate text-sm font-semibold ${m.enabled ? "text-[#101828]" : "text-[#98A2B3]"}`}>{m.name}</p>
                      {m.name !== m.id && <p className="truncate font-mono text-[11px] text-[#98A2B3]">{m.id}</p>}
                    </div>
                    {m.id === item.model && <span className="rounded-full bg-[#EEF4FF] px-2 py-0.5 text-[11px] font-semibold text-[#17368F]">ডিফল্ট</span>}
                    <button type="button" onClick={() => setEditing(editing === m.id ? "" : m.id)} aria-expanded={editing === m.id}
                      className="inline-flex h-8 items-center gap-1 rounded-lg border border-[#D0D5DD] px-2.5 text-xs font-semibold text-[#344054] hover:bg-[#F9FAFB]">
                      <i className="ti ti-users" aria-hidden="true" />{who(m)}
                    </button>
                  </div>
                  {editing === m.id && (
                    <Access m={m} opts={opts} busy={!!busy} userName={userName}
                      save={(data) => run(`a:${m.id}`, () => updateKeyModel(item.id, { model_id: m.id, ...data }))} />
                  )}
                </li>
              ))}
              {!shown.length && <li className="px-3 py-4 text-center text-xs text-[#667085]">কিছু পাওয়া যায়নি</li>}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

/** "কে ব্যবহার করবে": role chips (tap to add / remove) + named people. Nothing chosen = everyone. */
function Access({ m, opts, busy, userName, save }) {
  const [pick, setPick] = useState("");
  if (!opts) return <p className="mt-2 text-xs text-[#667085]">লোড হচ্ছে…</p>;
  const toggleRole = (k) => save({ roles: m.roles.includes(k) ? m.roles.filter((x) => x !== k) : [...m.roles, k] });
  return (
    <div className="mt-2 space-y-2 rounded-lg bg-[#F9FAFB] p-2.5">
      <p className="text-[11px] text-[#667085]">কিছু না বাছলে AI চ্যাট ব্যবহারকারী সবাই পান। সুপার এডমিন সবসময় পান।</p>
      <div>
        <p className="mb-1 text-xs font-bold text-[#344054]">রোল</p>
        <div className="flex flex-wrap gap-1.5">
          {opts.roles.map((r) => {
            const on = m.roles.includes(r.key);
            return (
              <button key={r.key} type="button" disabled={busy} onClick={() => toggleRole(r.key)} aria-pressed={on}
                className={`inline-flex h-8 items-center gap-1 rounded-full border px-3 text-xs font-semibold ${on
                  ? "border-[#2554C7] bg-[#2554C7] text-white" : "border-[#D0D5DD] bg-white text-[#344054] hover:border-[#84ADFF]"}`}>
                {on && <i className="ti ti-check" aria-hidden="true" />}{r.name}
              </button>
            );
          })}
        </div>
      </div>
      <div>
        <p className="mb-1 text-xs font-bold text-[#344054]">নির্দিষ্ট ব্যক্তি</p>
        {m.users.length > 0 && (
          <div className="mb-1.5 flex flex-wrap gap-1.5">
            {m.users.map((id) => (
              <span key={id} className="inline-flex items-center gap-1 rounded-full bg-[#EEF4FF] px-2.5 py-1 text-xs font-semibold text-[#17368F]">
                {userName(id)}
                <button type="button" aria-label={`${userName(id)} বাদ দিন`} disabled={busy}
                  onClick={() => save({ users: m.users.filter((x) => x !== id) })} className="text-[#667085] hover:text-[#D92D20]">
                  <i className="ti ti-x" aria-hidden="true" />
                </button>
              </span>
            ))}
          </div>
        )}
        <UserPicker users={opts.users.filter((u) => !m.users.includes(u.id))} value={pick} placeholder="ব্যক্তি যোগ করুন…"
          onChange={(id) => { setPick(""); if (id) save({ users: [...m.users, id] }); }} />
      </div>
      {(m.roles.length > 0 || m.users.length > 0) && (
        <button type="button" disabled={busy} onClick={() => save({ roles: [], users: [] })} className="text-xs font-semibold text-[#2554C7] hover:underline">
          সবাইকে দিন (বাছাই মুছুন)
        </button>
      )}
    </div>
  );
}

function Toggle({ on, onToggle, disabled, label }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={label} disabled={disabled} onClick={onToggle}
      className={`relative h-6 w-11 shrink-0 rounded-full transition disabled:opacity-60 ${on ? "bg-[#0E9384]" : "bg-[#D0D5DD]"}`}>
      <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all ${on ? "left-[22px]" : "left-0.5"}`} />
    </button>
  );
}
