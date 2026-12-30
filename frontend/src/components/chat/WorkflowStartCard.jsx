import { useState } from "react";
import client from "../../api/guest.js";
import WorkflowCard from "./WorkflowCard.jsx";

export default function WorkflowStartCard({ action }) {
  const [values, setValues] = useState(action.params || {});
  const [run, setRun] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function start(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const { data } = await client.post("/api/workflows/runs", { template_key: action.template_key, params: values });
      setRun(data);
    } catch (err) {
      setError(err.response?.data?.detail || "Workflow শুরু করা যায়নি।");
    } finally {
      setBusy(false);
    }
  }

  if (run) return <WorkflowCard run={run} compact />;

  return (
    <section className="mt-2 w-full min-w-0 rounded-xl border border-[#D6E0F5] bg-[#F8FAFF] p-3 text-left" aria-label="Workflow preview">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h3 className="text-sm font-bold text-[#1D2939]">{action.name}</h3>
          <p className="mt-0.5 text-[11px] text-[#667085]">{action.description}</p>
        </div>
        <span className="shrink-0 rounded-full bg-white px-2 py-0.5 text-[10px] font-bold text-[#475467]">স্তর {action.tier}</span>
      </div>
      {action.requires_approval && <p className="mt-2 text-[10px] font-semibold text-[#6941C6]">Workflow-এর approval ধাপ প্রযোজ্য থাকবে।</p>}
      <form className="mt-2 space-y-2" onSubmit={start}>
        {(action.fields || []).map((field) => (
          <label key={field.key} className="block text-[11px] font-semibold text-[#475467]">
            {field.label}
            {field.type === "event" ? (
              <select required={!values[field.key]} value={values[field.key] || ""}
                onChange={(event) => setValues((current) => ({ ...current, [field.key]: event.target.value }))}
                className="mt-1 h-9 w-full rounded-lg border border-[#D0D5DD] bg-white px-2.5 text-sm font-normal">
                <option value="">প্রোগ্রাম বেছে নিন</option>
                {(field.options || []).map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
              </select>
            ) : (
              <input required={!values[field.key]} type={field.type === "datetime" ? "datetime-local" : "text"}
                value={values[field.key] || ""}
                onChange={(event) => setValues((current) => ({ ...current, [field.key]: event.target.value }))}
                className="mt-1 h-9 w-full rounded-lg border border-[#D0D5DD] bg-white px-2.5 text-sm font-normal" />
            )}
          </label>
        ))}
        {error && <p role="alert" className="text-xs font-semibold text-[#B42318]">{error}</p>}
        <button type="submit" disabled={busy} className="w-full rounded-lg bg-[#2554C7] px-3 py-2 text-xs font-bold text-white disabled:opacity-50">
          {busy ? "শুরু হচ্ছে…" : "এই workflow শুরু করুন"}
        </button>
      </form>
    </section>
  );
}
