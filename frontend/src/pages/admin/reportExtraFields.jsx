// Daily report: the extra fields on top of the fixed form.
//  - built-in fields (calls, registrations, tomorrow's plan …) — the "auto" ones
//    are pre-filled from the system for the chosen date
//  - fields an admin added to the form (Reports → "ফর্মের ঘর")
//  - rows the communicator adds to one report ("+ নতুন ঘর যোগ করুন")
// Everything is saved in the report's extra_data.
import { useEffect, useState } from "react";
import { getReportFields, saveReportFields } from "../../api/guest.js";
import DateInput from "../../components/DateInput.jsx";
import GrowingText from "../../components/GrowingText.jsx";

let cachedFields = null;
let inflight = null;
const listeners = new Set();

function loadFields(force = false) {
  if (inflight && !force) return inflight;
  inflight = getReportFields()
    .then((res) => {
      cachedFields = res.data;
      listeners.forEach((fn) => fn(cachedFields));
      return cachedFields;
    })
    .catch(() => cachedFields || { builtin: [], custom: [], can_manage: false })
    .finally(() => { inflight = null; });
  return inflight;
}

export function useReportFields() {
  const [fields, setFields] = useState(cachedFields || { builtin: [], custom: [], can_manage: false });
  useEffect(() => {
    listeners.add(setFields);
    if (!cachedFields) loadFields();
    return () => listeners.delete(setFields);
  }, []);
  return { ...fields, reload: () => loadFields(true) };
}

const inputCls = "input w-full";

function FieldInput({ field, value, onChange }) {
  const common = { value: value ?? "", onChange: (e) => onChange(e.target.value), className: inputCls };
  if (field.type === "textarea") return <GrowingText minRows={2} value={value ?? ""} onChange={onChange} />;
  if (field.type === "number") return <input type="number" min="0" inputMode="numeric" placeholder="0" {...common} />;
  if (field.type === "date") return <DateInput {...common} />;
  if (field.type === "time") return <input type="time" {...common} />;
  if (field.type === "yesno") {
    return (
      <select {...common}>
        <option value="">—</option>
        <option value="হ্যাঁ">হ্যাঁ</option>
        <option value="না">না</option>
      </select>
    );
  }
  if (field.type === "select") {
    return (
      <select {...common}>
        <option value="">বাছাই করুন</option>
        {(field.options || []).map((o) => <option key={o} value={o}>{o}</option>)}
      </select>
    );
  }
  return <GrowingText value={value ?? ""} onChange={onChange} />;
}

/** The extra part of the submit form. `extra` = { key: value }, `customRows` = [{ id, label, value }]. */
export function ExtraFieldsForm({ fields, extra, setExtra, customRows, setCustomRows, autoFilled }) {
  const set = (key, value) => setExtra((current) => ({ ...current, [key]: value }));
  const numbers = fields.builtin.filter((f) => f.type === "number");
  const texts = fields.builtin.filter((f) => f.type !== "number");
  return (
    <div className="qf-report-extra space-y-4">
      <div>
        <p className="mb-2 text-[10px] font-bold uppercase tracking-wide text-slate-500">
          কাজের হিসাব {autoFilled && <span className="ml-1 rounded bg-emerald-50 px-1.5 py-0.5 normal-case text-emerald-700">সিস্টেম থেকে পূরণ — দরকার হলে বদলান</span>}
        </p>
        <div className="grid grid-cols-2 items-start gap-x-3 gap-y-2.5 sm:grid-cols-3 lg:grid-cols-4">
          {numbers.map((f) => (
            <label key={f.key} className="flex flex-col gap-1">
              <span className="text-[11px] font-semibold text-slate-600">{f.label}{f.auto && <i className="ti ti-bolt ml-1 text-emerald-500" title="সিস্টেম থেকে পূরণ হয়" aria-hidden="true" />}</span>
              <FieldInput field={f} value={extra[f.key]} onChange={(v) => set(f.key, v)} />
            </label>
          ))}
        </div>
      </div>
      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
        {texts.map((f) => (
          <label key={f.key} className="flex flex-col gap-1">
            <span className="text-[11px] font-semibold text-slate-600">{f.label}</span>
            <FieldInput field={f} value={extra[f.key]} onChange={(v) => set(f.key, v)} />
          </label>
        ))}
      </div>
      {fields.custom.length > 0 && (
        <div>
          <p className="mb-2 text-[10px] font-bold uppercase tracking-wide text-slate-500">প্রতিষ্ঠানের যোগ করা ঘর</p>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {fields.custom.map((f) => (
              <label key={f.key} className={`flex flex-col gap-1 ${f.type === "textarea" ? "sm:col-span-2 lg:col-span-3" : ""}`}>
                <span className="text-[11px] font-semibold text-slate-600">{f.label}{f.required && <span className="text-rose-600"> *</span>}</span>
                <FieldInput field={f} value={extra[f.key]} onChange={(v) => set(f.key, v)} />
              </label>
            ))}
          </div>
        </div>
      )}
      <div>
        <p className="mb-2 text-[10px] font-bold uppercase tracking-wide text-slate-500">নিজের যোগ করা ঘর</p>
        <div className="space-y-2">
          {customRows.map((row, index) => (
            <div key={row.id} className="grid grid-cols-1 gap-2 sm:grid-cols-[minmax(0,1fr)_minmax(0,2fr)_36px]">
              <GrowingText value={row.label} placeholder="ঘরের নাম (যেমন নতুন সদস্য)"
                onChange={(v) => setCustomRows((rows) => rows.map((r, i) => (i === index ? { ...r, label: v } : r)))} />
              <GrowingText value={row.value} placeholder="মান / বিবরণ"
                onChange={(v) => setCustomRows((rows) => rows.map((r, i) => (i === index ? { ...r, value: v } : r)))} />
              <button type="button" aria-label="ঘরটি সরান" onClick={() => setCustomRows((rows) => rows.filter((_, i) => i !== index))}
                className="rounded-lg border border-rose-200 bg-white text-lg font-bold text-rose-600 hover:bg-rose-50">×</button>
            </div>
          ))}
          <button type="button" onClick={() => setCustomRows((rows) => [...rows, { id: `${Date.now()}-${rows.length}`, label: "", value: "" }])}
            className="rounded-lg border border-dashed border-indigo-300 bg-indigo-50 px-4 py-2 text-xs font-bold text-indigo-700 hover:bg-indigo-100">
            + নতুন ঘর যোগ করুন
          </button>
        </div>
      </div>
    </div>
  );
}

export function StageCountsForm({ counts = {}, auto = {}, onChange }) {
  const stages = Object.entries(counts);
  if (!stages.length) return null;
  return (
    <div className="mb-4 rounded-xl border border-indigo-100 bg-indigo-50/50 p-3">
      <p className="mb-2 text-[11px] font-bold text-slate-700">
        দৈনিক স্টেজভিত্তিক সম্পন্ন কাজ
        <span className="ml-1 font-medium text-emerald-700">সিস্টেম থেকে পূরণ — দরকার হলে বদলান</span>
      </p>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4">
        {stages.map(([stage, count]) => (
          <label key={stage} className="flex flex-col gap-1">
            <span className="text-[11px] font-semibold text-slate-600">
              {stage}{auto[stage] && <i className="ti ti-bolt ml-1 text-emerald-500" title="সিস্টেম থেকে পূরণ হয়" aria-hidden="true" />}
            </span>
            <input type="number" min="0" inputMode="numeric" placeholder="0" value={count ?? "0"}
              onChange={(event) => onChange(stage, event.target.value)} className={inputCls} />
          </label>
        ))}
      </div>
    </div>
  );
}

/** Read-only view of a submitted report's extra answers. */
export function ExtraFieldsView({ extra }) {
  const fields = useReportFields();
  const data = extra || {};
  const known = [...fields.builtin, ...fields.custom];
  const knownKeys = new Set(known.map((f) => f.key));
  const stageCounts = data.stage_counts && typeof data.stage_counts === "object" ? data.stage_counts : {};
  const rows = [
    ...known.filter((f) => data[f.key] !== undefined && data[f.key] !== "").map((f) => [f.label, data[f.key]]),
    ...Object.entries(stageCounts).map(([stage, count]) => [`সম্পন্ন স্টেজ — ${stage}`, count]),
    // answers to a field an admin later removed stay visible
    // (lists / objects like connection_times have their own section — never "[object Object]")
    ...Object.entries(data).filter(([k, v]) => k !== "_custom" && k !== "connection_times" && k !== "stage_counts" && !knownKeys.has(k)
      && v !== "" && v !== null && typeof v !== "object").map(([k, v]) => [k.replace(/^f_/, "").replace(/_/g, " "), v]),
    ...(data._custom || []).map((r) => [r.label, r.value]),
  ];
  if (!rows.length) return <p className="text-xs text-slate-400">অতিরিক্ত কোনো তথ্য দেওয়া হয়নি।</p>;
  return (
    <div className="grid grid-cols-1 gap-x-6 sm:grid-cols-2">
      {rows.map(([label, value], i) => (
        <div key={`${label}-${i}`} className="flex gap-2 border-b border-slate-50 py-1">
          <span className="w-40 flex-shrink-0 text-[10px] font-bold text-slate-600">{label}</span>
          <span className="whitespace-pre-line break-words text-[11px] font-bold text-slate-700">{String(value)}</span>
        </div>
      ))}
    </div>
  );
}

const TYPE_LABELS = { text: "লেখা", number: "সংখ্যা", textarea: "বড় লেখা", select: "বাছাই", yesno: "হ্যাঁ / না", date: "তারিখ", time: "সময়" };

/** Admins add / remove / reorder the report form's own fields. */
// inline: a panel in the page (under the top box) instead of a pop-up
export function ReportFieldsManager({ onClose, inline = false }) {
  const fields = useReportFields();
  const [rows, setRows] = useState(() => fields.custom.map((f) => ({ ...f, optionsText: (f.options || []).join(", ") })));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    setRows(fields.custom.map((f) => ({ ...f, optionsText: (f.options || []).join(", ") })));
  }, [fields.custom]);

  const update = (index, patch) => { setSaved(false); setRows((current) => current.map((r, i) => (i === index ? { ...r, ...patch } : r))); };
  const move = (index, delta) => setRows((current) => {
    const next = [...current];
    const target = index + delta;
    if (target < 0 || target >= next.length) return current;
    [next[index], next[target]] = [next[target], next[index]];
    return next;
  });

  async function save() {
    setSaving(true);
    setError("");
    try {
      await saveReportFields(rows.map((r) => ({
        key: r.key || "",
        label: r.label,
        type: r.type,
        required: Boolean(r.required),
        options: r.type === "select" ? String(r.optionsText || "").split(",").map((o) => o.trim()).filter(Boolean) : [],
      })));
      await fields.reload();
      setSaved(true);
    } catch (err) {
      setError(err.response?.data?.detail || "সংরক্ষণ করা যায়নি।");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className={inline ? "" : "fixed inset-0 z-[80] flex items-center justify-center bg-slate-950/45 p-4"} onMouseDown={inline ? undefined : onClose}>
      <div className={inline ? "w-full rounded-xl border border-indigo-200 bg-white p-4 shadow-sm" : "max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl bg-white p-5 shadow-2xl"} onMouseDown={(e) => e.stopPropagation()}>
        <div className="mb-3 flex items-start justify-between gap-3">
          <div>
            <h3 className="text-base font-black text-slate-900">রিপোর্ট ফর্মের ঘর</h3>
            <p className="text-[11px] text-slate-500">এখানে যোগ করা ঘর সব বাণীবাহকের রিপোর্ট ফর্মে দেখাবে। পুরনো রিপোর্টের উত্তর মুছবে না।</p>
          </div>
          <button type="button" onClick={onClose} className="rounded-full border px-3 py-1 text-xs font-bold">বন্ধ</button>
        </div>
        <div className="space-y-2">
          {rows.length === 0 && <div className="rounded-lg bg-slate-50 py-6 text-center text-xs text-slate-400">এখনো কোনো ঘর যোগ করা হয়নি।</div>}
          {rows.map((row, index) => (
            <div key={row.key || `new-${index}`} className="rounded-xl border border-slate-200 p-3">
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-[minmax(0,1fr)_140px]">
                <input value={row.label} onChange={(e) => update(index, { label: e.target.value })} placeholder="ঘরের নাম" className={inputCls} />
                <select value={row.type} onChange={(e) => update(index, { type: e.target.value })} className={inputCls}>
                  {Object.entries(TYPE_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                </select>
              </div>
              {row.type === "select" && (
                <input value={row.optionsText || ""} onChange={(e) => update(index, { optionsText: e.target.value })}
                  placeholder="অপশনগুলো কমা দিয়ে লিখুন (যেমন ভালো, মোটামুটি, খারাপ)" className={`${inputCls} mt-2`} />
              )}
              <div className="mt-2 flex items-center justify-between gap-2 text-[11px]">
                <label className="flex items-center gap-1.5 font-semibold text-slate-600">
                  <input type="checkbox" checked={Boolean(row.required)} onChange={(e) => update(index, { required: e.target.checked })} /> আবশ্যক
                </label>
                <div className="flex items-center gap-1">
                  <button type="button" onClick={() => move(index, -1)} disabled={index === 0} className="rounded border px-2 py-0.5 disabled:opacity-30" aria-label="উপরে">↑</button>
                  <button type="button" onClick={() => move(index, 1)} disabled={index === rows.length - 1} className="rounded border px-2 py-0.5 disabled:opacity-30" aria-label="নিচে">↓</button>
                  <button type="button" onClick={() => { setSaved(false); setRows((current) => current.filter((_, i) => i !== index)); }} className="rounded border border-rose-200 px-2 py-0.5 font-bold text-rose-600">মুছুন</button>
                </div>
              </div>
            </div>
          ))}
          <button type="button" onClick={() => { setSaved(false); setRows((current) => [...current, { key: "", label: "", type: "text", required: false, optionsText: "" }]); }}
            className="w-full rounded-xl border border-dashed border-indigo-300 bg-indigo-50 py-2 text-xs font-bold text-indigo-700 hover:bg-indigo-100">
            + নতুন ঘর
          </button>
        </div>
        {error && <div className="mt-3 rounded-lg bg-rose-50 px-3 py-2 text-xs font-semibold text-rose-700">{error}</div>}
        <div className="mt-4 flex items-center justify-end gap-2">
          {saved && <span className="text-xs font-semibold text-emerald-700">সংরক্ষণ হয়েছে</span>}
          <button type="button" onClick={save} disabled={saving} className="rounded-full bg-indigo-600 px-5 py-2 text-xs font-bold text-white hover:bg-indigo-500 disabled:opacity-50">
            {saving ? "সংরক্ষণ হচ্ছে…" : "সংরক্ষণ করুন"}
          </button>
        </div>
        <style>{`.input { border: 1px solid #E2E8F0; border-radius: 10px; padding: 8px 11px; font-size: 12.5px; outline: none; background: #F8FAFC; } .input:focus { border-color: #A5B4FC; box-shadow: 0 0 0 3px #EEF2FF; background: #fff; }`}</style>
      </div>
    </div>
  );
}
