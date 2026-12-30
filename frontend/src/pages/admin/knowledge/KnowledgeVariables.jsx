import { useCallback, useEffect, useState } from "react";
import {
  kbConfirmVariable, kbCreateVariable, kbDeleteVariable, kbRestoreVariable, kbRollbackVariable, kbSyncEvents, kbUpdateVariable,
  kbVariableHistory, kbVariables,
} from "../../../api/knowledge.js";
import { ACTION, Btn, Diff, Drawer, Empty, ErrorBox, INPUT, LABEL, Loading, Pill, VAR_STATE, errText, when, CTRL } from "./kbUi.jsx";

// AI এজেন্ট → নলেজ বেস → ভেরিয়েবল: values that change daily (seats, today's offer, office open?). The AI reads them
// by key, fills {{key}} in answers, and never states one that is older than its "fresh for" limit.
const TYPES = [["text", "লেখা"], ["number", "সংখ্যা"], ["money", "টাকা"], ["date", "তারিখ"], ["bool", "হ্যাঁ / না"]];
const NEW = { key: "", label: "", value: "", value_type: "text", unit: "", fresh_value: 24, fresh_unit: "hour", description: "" };
// how long a value stays right: a number + unit (a month = 30 days); the server keeps it in minutes
const UNITS = [["minute", "মিনিট"], ["hour", "ঘণ্টা"], ["day", "দিন"], ["month", "মাস"]];
const UNIT_MINUTES = { minute: 1, hour: 60, day: 1440, month: 43200 };
const UNIT_MAX = { minute: 525600, hour: 8760, day: 365, month: 12 };

function VarDrawer({ row, perms, onClose, onChanged }) {
  const isNew = !row;
  const [form, setForm] = useState(isNew ? NEW : { ...NEW, ...row });
  const [history, setHistory] = useState(null);
  const [open, setOpen] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (row) kbVariableHistory(row.id).then(({ data }) => setHistory(data)).catch(() => setHistory([])); }, [row]);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  async function save() {
    setBusy(true); setError("");
    try {
      const payload = { ...form, fresh_value: Number(form.fresh_value) || 24 };
      if (isNew) await kbCreateVariable(payload);
      else {
        const patch = Object.fromEntries(Object.entries(payload).filter(([k, v]) => v !== row[k] && k in NEW && !k.startsWith("fresh_")));
        // the time is sent as number + unit together whenever either changed
        if (payload.fresh_value * UNIT_MINUTES[payload.fresh_unit] !== row.fresh_minutes) {
          patch.fresh_value = payload.fresh_value; patch.fresh_unit = payload.fresh_unit;
        }
        await kbUpdateVariable(row.id, patch);
      }
      onChanged(); onClose();
    } catch (err) { setError(errText(err)); } finally { setBusy(false); }
  }

  return (
    <Drawer title={isNew ? "নতুন ভেরিয়েবল" : `{{${row.key}}}`} onClose={onClose}
      footer={perms.edit && !row?.deleted_at && <Btn onClick={save} disabled={busy}>{busy ? "সংরক্ষণ হচ্ছে…" : "সংরক্ষণ"}</Btn>}>
      <div className="space-y-3">
        <ErrorBox>{error}</ErrorBox>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block"><span className={LABEL}>কী <span className="text-[#D92D20]">*</span></span>
            <input className={`${INPUT} font-mono`} value={form.key} onChange={set("key")} disabled={!isNew && !perms.admin} placeholder="seats_left" pattern="[a-z][a-z0-9_]+" />
            <span className="mt-1 block text-[11px] text-[#667085]">ছোট হাতের ইংরেজি, সংখ্যা ও _ — উত্তরে লিখুন {"{{"}{form.key || "key"}{"}}"}</span></label>
          <label className="block"><span className={LABEL}>নাম</span><input className={INPUT} value={form.label} onChange={set("label")} placeholder="খালি আসন" /></label>
          <label className="block"><span className={LABEL}>মানের ধরন</span>
            <select className={INPUT} value={form.value_type} onChange={set("value_type")}>{TYPES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
          <label className="block"><span className={LABEL}>একক</span><input className={INPUT} value={form.unit} onChange={set("unit")} placeholder="টি / টাকা" /></label>
          <label className="block sm:col-span-2"><span className={LABEL}>মান</span>
            <input className={INPUT} value={form.value} onChange={set("value")} type={form.value_type === "date" ? "date" : "text"} inputMode={["number", "money"].includes(form.value_type) ? "decimal" : undefined} /></label>
          <div className="block sm:col-span-2"><span className={LABEL}>কত সময় সঠিক থাকে</span>
            <div className="flex gap-2">
              <input className={`${INPUT} w-28`} type="number" min={1} max={UNIT_MAX[form.fresh_unit]} value={form.fresh_value}
                onChange={set("fresh_value")} aria-label="কত সময় সঠিক থাকে — সংখ্যা" disabled={!perms.edit} />
              <select className={`${INPUT} w-32`} value={form.fresh_unit} onChange={set("fresh_unit")} aria-label="সময়ের একক" disabled={!perms.edit}>
                {UNITS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </select>
            </div>
            <span className="mt-1 block text-[11px] text-[#667085]">মান হালনাগাদ হওয়ার পর এতক্ষণ AI মানটি বলবে; এর বেশি পুরনো হলে বলবে না, "নিশ্চিত করে জানাচ্ছি" বলবে। (১ মাস = ৩০ দিন)</span></div>
          <label className="block sm:col-span-2"><span className={LABEL}>বিবরণ</span><textarea className={`${INPUT} min-h-16`} value={form.description} onChange={set("description")} /></label>
        </div>
        {!isNew && (
          <section aria-label="ইতিহাস">
            <h3 className="mb-2 mt-4 text-sm font-black text-[#101828]">ইতিহাস ও ভার্সন</h3>
            {!history ? <Loading /> : (
              <ol className="space-y-2">
                {history.map((h) => (
                  <li key={h.id} className="rounded-lg border border-[#EAECF0]">
                    <button type="button" className="flex w-full flex-wrap items-center gap-2 px-3 py-2 text-left" onClick={() => setOpen(open === h.id ? null : h.id)} aria-expanded={open === h.id}>
                      <Pill tone={ACTION[h.action]?.[1]}>{ACTION[h.action]?.[0] || h.action}</Pill>
                      <span className="text-xs font-bold">ভার্সন {h.version}</span><span className="text-[11px] text-[#667085]">{when(h.at)} · {h.user_name}</span>
                    </button>
                    {open === h.id && (
                      <div className="border-t border-[#EAECF0] p-3">
                        <Diff before={h.before} after={h.after} />
                        {perms.approve && h.after && h.version !== row.version && (
                          <Btn tone="outline" className="mt-2" onClick={async () => { await kbRollbackVariable(row.id, h.version); onChanged(); onClose(); }}>এই ভার্সনে ফেরান</Btn>
                        )}
                      </div>
                    )}
                  </li>
                ))}
              </ol>
            )}
          </section>
        )}
      </div>
    </Drawer>
  );
}

export default function KnowledgeVariables({ perms }) {
  const [data, setData] = useState(null);
  const [q, setQ] = useState("");
  const [state, setState] = useState("");
  const [deleted, setDeleted] = useState(false);
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");
  const [drawer, setDrawer] = useState(undefined);
  const [edit, setEdit] = useState({});

  const load = useCallback(() => {
    setError("");
    kbVariables({ q: q || undefined, state: state || undefined, deleted }).then(({ data: d }) => setData(d)).catch((err) => setError(errText(err)));
  }, [q, state, deleted]);
  useEffect(() => { const t = setTimeout(load, 250); return () => clearTimeout(t); }, [load]);

  async function act(fn, done) {
    setMsg(""); setError("");
    try { await fn(); setMsg(done); load(); } catch (err) { setError(errText(err)); }
  }
  async function saveValue(row) {
    await act(() => kbUpdateVariable(row.id, { value: edit[row.id] }), `${row.key} সংরক্ষিত`);
    setEdit((e) => { const n = { ...e }; delete n[row.id]; return n; });
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <input className={`${CTRL} min-w-[12rem] flex-1`} value={q} onChange={(e) => setQ(e.target.value)} placeholder="কী, নাম বা মানে খুঁজুন" aria-label="খুঁজুন" />
        <select className={`${CTRL}`} value={state} onChange={(e) => setState(e.target.value)} aria-label="অবস্থা">
          <option value="">সব অবস্থা</option>{Object.entries(VAR_STATE).filter(([k]) => k !== "deleted").map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}</select>
        <label className="inline-flex items-center gap-1.5 text-xs font-semibold"><input type="checkbox" className="accent-[#2554C7]" checked={deleted} onChange={(e) => setDeleted(e.target.checked)} /> মুছে ফেলা</label>
        {perms.edit && <Btn tone="outline" title="প্রোগ্রাম থেকে খালি আসনের সংখ্যা আনুন" onClick={() => act(async () => { const { data: r } = await kbSyncEvents(); setMsg(`প্রোগ্রাম থেকে: ${r.created}টি নতুন, ${r.updated}টি হালনাগাদ`); }, "")}>
          <i className="ti ti-refresh" aria-hidden="true" /> খালি আসন আনুন</Btn>}
        {perms.edit && <Btn onClick={() => setDrawer(null)}><i className="ti ti-plus" aria-hidden="true" /> নতুন ভেরিয়েবল</Btn>}
      </div>
      {data?.missing_keys?.length > 0 && (
        <div role="alert" className="rounded-lg border border-[#FECDCA] bg-[#FEF3F2] px-3 py-2 text-xs text-[#B42318]">
          উত্তরে আছে কিন্তু ভেরিয়েবল নেই: <b className="font-mono">{data.missing_keys.join(", ")}</b> — তৈরি করুন।
        </div>
      )}
      <ErrorBox onRetry={load}>{error}</ErrorBox>
      {msg && <p role="status" className="text-xs font-semibold text-[#067647]">{msg}</p>}
      <section aria-label="ভেরিয়েবলের তালিকা" className="relative overflow-x-auto rounded-xl border border-[#E4E7EC] bg-white">
        {!data ? <Loading /> : data.items.length === 0 ? (
          <Empty icon="ti-variable" title="কোনো ভেরিয়েবল নেই">উত্তরে {"{{কী}}"} লিখে ব্যবহার করুন।</Empty>
        ) : (
          <table className="w-full min-w-[44rem] text-left text-sm">
            <thead className="bg-[#F9FAFB] text-[11px] font-bold text-[#667085]">
              <tr><th className="px-3 py-2">কী / নাম</th><th className="px-3 py-2">মান</th><th className="px-3 py-2">অবস্থা</th><th className="px-3 py-2">শেষ বদল</th><th className="px-3 py-2">ব্যবহার</th><th className="px-3 py-2"><span className="sr-only">কাজ</span></th></tr>
            </thead>
            <tbody className="divide-y divide-[#F2F4F7]">
              {data.items.map((v) => {
                const [label, tone] = VAR_STATE[v.state] || ["", "gray"];
                const editing = Object.prototype.hasOwnProperty.call(edit, v.id);
                return (
                  <tr key={v.id} className="align-top">
                    <td className="px-3 py-2"><button type="button" onClick={() => setDrawer(v)} className="text-left"><span className="block font-mono text-xs font-bold text-[#1D3FA8]">{`{{${v.key}}}`}</span><span className="text-xs text-[#475467]">{v.label}</span></button></td>
                    <td className="px-3 py-2">
                      {editing ? (
                        <span className="flex gap-1">
                          <input className={`${INPUT} py-1`} value={edit[v.id]} onChange={(e) => setEdit({ ...edit, [v.id]: e.target.value })} aria-label={`${v.key}-এর মান`}
                            onKeyDown={(e) => { if (e.key === "Enter") saveValue(v); if (e.key === "Escape") setEdit(({ [v.id]: _, ...rest }) => rest); }} autoFocus />
                          <Btn onClick={() => saveValue(v)}>সংরক্ষণ</Btn>
                        </span>
                      ) : (
                        <button type="button" disabled={!perms.edit || v.deleted} onClick={() => setEdit({ ...edit, [v.id]: v.value })} className="text-left font-semibold text-[#101828] disabled:cursor-default" title={perms.edit ? "মান বদলাতে ক্লিক করুন" : undefined}>
                          {v.value ? `${v.value}${v.unit ? ` ${v.unit}` : ""}` : <span className="text-[#98A2B3]">—</span>}
                        </button>
                      )}
                    </td>
                    <td className="px-3 py-2"><Pill tone={tone}>{label}</Pill><span className="mt-0.5 block text-[10px] text-[#98A2B3]">{v.fresh_text || `${v.fresh_hours} ঘণ্টা`} পর্যন্ত</span></td>
                    <td className="px-3 py-2 text-xs text-[#475467]">{when(v.value_updated_at)}<span className="block text-[10px] text-[#98A2B3]">{v.updated_by_name}</span></td>
                    <td className="px-3 py-2 text-xs tabular-nums text-[#475467]">{v.used_in}টি উত্তরে</td>
                    <td className="whitespace-nowrap px-3 py-2"><div className="flex items-center justify-end gap-1">
                      <Btn tone="ghost" aria-label={perms.edit && !v.deleted ? `${v.key} এডিট করুন` : `${v.key} দেখুন`} title={perms.edit && !v.deleted ? "এডিট" : "দেখুন"}
                        onClick={() => setDrawer(v)}><i className={`ti ${perms.edit && !v.deleted ? "ti-pencil" : "ti-eye"} text-[#344054]`} aria-hidden="true" /></Btn>
                      {perms.edit && !v.deleted && v.state === "stale" && <Btn tone="outline" onClick={() => act(() => kbConfirmVariable(v.id), `${v.key}: এখনো ঠিক আছে`)} title="মান না বদলে সময় হালনাগাদ">এখনো ঠিক আছে</Btn>}
                      {perms.edit && !v.deleted && <Btn tone="ghost" aria-label="মুছুন" onClick={() => { const r = window.prompt("কেন মুছছেন?"); if (r !== null) act(() => kbDeleteVariable(v.id, r), "মুছে ফেলা হলো"); }}><i className="ti ti-trash text-[#D92D20]" aria-hidden="true" /></Btn>}
                      {perms.edit && v.deleted && <Btn tone="outline" onClick={() => act(() => kbRestoreVariable(v.id), "ফিরিয়ে আনা হলো")}>ফেরান</Btn>}
                    </div></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </section>
      {drawer !== undefined && <VarDrawer row={drawer} perms={perms} onClose={() => setDrawer(undefined)} onChanged={load} />}
    </div>
  );
}
