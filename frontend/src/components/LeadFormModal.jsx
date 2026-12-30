import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { getLeadForm, saveLeadForm } from "../api/guest.js";

/** Edit the lead form of any lead (program registration, manual, social, partner) — opened from the task list
 *  or a guest's All Leads. Who may save is decided by the server: the person who entered the lead, a Super Admin
 *  or the group's admin; anyone else sees the form read-only. */
export default function LeadFormModal({ taskId, onClose, onSaved }) {
  const [form, setForm] = useState(null);
  const [values, setValues] = useState({});
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    getLeadForm(taskId)
      .then(({ data }) => { setForm(data); setValues(data.data || {}); })
      .catch((err) => setError(detailText(err, "লিডের ফর্ম খোলা যায়নি।")));
  }, [taskId]);

  useEffect(() => {
    const onKey = (event) => { if (event.key === "Escape" && !saving) onClose(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose, saving]);

  async function save(event) {
    event.preventDefault();
    if (saving || !form?.can_edit) return;
    setSaving(true);
    setError("");
    try {
      const { data } = await saveLeadForm(taskId, values);
      onSaved?.(data);
    } catch (err) {
      setError(detailText(err, "লিডের তথ্য সংরক্ষণ করা যায়নি।"));
    } finally {
      setSaving(false);
    }
  }

  const readOnly = !form?.can_edit;
  return createPortal(
    <div className="fixed inset-0 z-[200] flex items-center justify-center bg-slate-950/45 p-3" onMouseDown={() => { if (!saving) onClose(); }}>
      <form role="dialog" aria-modal="true" aria-label="লিড সম্পাদনা" onSubmit={save} onMouseDown={(event) => event.stopPropagation()}
        className="flex max-h-[90dvh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl">
        <div className="shrink-0 border-b border-slate-200 p-4">
          <h2 className="text-base font-extrabold text-slate-900">লিড সম্পাদনা{form?.title ? ` — ${form.title}` : ""}</h2>
          <p className="mt-1 text-xs text-slate-600">
            {readOnly && form
              ? "শুধু দেখার জন্য — এই লিড সম্পাদনা করতে পারেন যিনি এন্ট্রি দিয়েছেন, সুপার এডমিন বা এডমিন।"
              : "লিডের ফর্মের সব তথ্য বদলানো যায়। সম্পন্ন কাজের ইতিহাস অপরিবর্তিত থাকে।"}
          </p>
        </div>
        <div className="min-h-0 space-y-4 overflow-y-auto p-4">
          {!form && !error && <p className="py-8 text-center text-sm text-slate-500">লোড হচ্ছে…</p>}
          {form && (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              {form.fields.map((field) => (
                <Field key={field.key} field={field} value={values[field.key]} disabled={readOnly}
                  onChange={(value) => setValues((v) => ({ ...v, [field.key]: value }))} />
              ))}
            </div>
          )}
          {error && <div role="alert" className="rounded-lg bg-rose-50 p-3 text-sm text-rose-700">{error}</div>}
        </div>
        <div className="flex shrink-0 justify-end gap-2 border-t border-slate-200 p-4">
          <button type="button" disabled={saving} onClick={onClose} className="rounded-lg border border-slate-200 px-4 py-2 text-sm font-bold text-slate-600">
            {readOnly ? "বন্ধ" : "বাতিল"}
          </button>
          {!readOnly && (
            <button type="submit" disabled={saving} className="rounded-lg bg-[#2554C7] px-4 py-2 text-sm font-bold text-white disabled:opacity-50">
              {saving ? "সংরক্ষণ হচ্ছে…" : "পরিবর্তন সংরক্ষণ করুন"}
            </button>
          )}
        </div>
      </form>
    </div>,
    document.body,
  );
}

const INPUT = "w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-[13px] text-slate-900 outline-none focus:border-blue-600 focus:ring-2 focus:ring-blue-50 disabled:bg-slate-50 disabled:text-slate-600";

function Field({ field, value, onChange, disabled }) {
  const text = value == null ? "" : String(value);
  const wide = field.type === "textarea" || /remark|মন্তব্য|সমস্যা|comment/i.test(`${field.key} ${field.label}`);
  const isSelect = (field.type === "select" || field.type === "dropdown") && field.options?.length;
  return (
    <label className={`flex min-w-0 flex-col gap-1.5 ${wide ? "sm:col-span-2" : ""}`}>
      <span className="text-sm font-bold text-slate-700">{field.label}{field.required && <span className="text-rose-600"> *</span>}</span>
      {field.type === "checkbox" ? (
        <input type="checkbox" className="h-4 w-4" disabled={disabled} checked={value === true || text === "true"}
          onChange={(e) => onChange(e.target.checked)} />
      ) : wide ? (
        <textarea rows={3} className={INPUT} disabled={disabled} value={text} onChange={(e) => onChange(e.target.value)} />
      ) : isSelect ? (
        <select className={INPUT} disabled={disabled} value={text} onChange={(e) => onChange(e.target.value)} required={field.required}>
          <option value="">নির্বাচন করুন</option>
          {!field.options.includes(text) && text && <option value={text}>{text}</option>}
          {field.options.map((opt) => <option key={opt} value={opt}>{opt}</option>)}
        </select>
      ) : (
        <input className={INPUT} disabled={disabled} required={field.required} value={field.type === "date" ? text.slice(0, 10) : text}
          type={field.type === "date" ? "date" : field.type === "number" ? "number" : field.type === "tel" ? "tel" : "text"}
          inputMode={field.type === "email" ? "email" : undefined} onChange={(e) => onChange(e.target.value)} />
      )}
    </label>
  );
}

function detailText(err, fallback) {
  const detail = err?.response?.data?.detail;
  return typeof detail === "string" ? detail : detail?.message || fallback;
}
