// Program-type sheets (প্রোগ্রাম → শিট → "প্রোগ্রামের ধরন অনুযায়ী"): one sub-tab = one sheet per program type.
// Every type of the পরামর্শ (Suggestion) list has a sheet; a type removed from the list keeps its sheet.
// The rows ARE the guests' program entries (guest profile → Programs tab) + registrations of an app program saved
// under the type — a cell edited here is edited in the profile too, and the other way round.
import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { editProgramSheetEntry, getProgramSheetRows, listProgramSheets, setProgramSheetAttendance } from "../../api/guest";
import DateInput from "../../components/DateInput.jsx";
import { useRealtimeRefresh } from "../../realtime/RealtimeContext.jsx";
import { formatDate } from "../../utils/format.js";
import { saveCsv } from "../../utils/exportList.js";

const TOPICS = ["guest_program_entries", "registrations", "projects", "app_settings"];
const taka = (n) => `৳${Number(n || 0).toLocaleString("bn-BD")}`;
const toDigits = (v) => String(v ?? "").replace(/[০-৯]/g, (c) => "০১২৩৪৫৬৭৮৯".indexOf(c)).replace(/\D/g, "");
const dayOf = (value) => String(value || "").slice(0, 10);

/** One editable cell: click → input, Enter / leaving the box saves, Esc cancels. */
function Cell({ value, display, type = "text", editable, onSave, className = "" }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const start = () => { if (!editable) return; setDraft(value ?? ""); setEditing(true); };
  const finish = (save) => {
    setEditing(false);
    if (save && String(draft ?? "") !== String(value ?? "")) onSave(draft);
  };
  if (editing) {
    const common = {
      autoFocus: true,
      className: "w-full min-w-[70px] rounded border border-[#84ADFF] bg-white px-1.5 py-0.5 text-xs outline-none",
      onKeyDown: (e) => { if (e.key === "Enter") finish(true); if (e.key === "Escape") finish(false); },
      onBlur: () => finish(true),
    };
    // a date saves the moment one is picked (the calendar popup would otherwise blur the box first)
    if (type === "date") {
      return (
        <DateInput {...common} onBlur={() => setEditing(false)} value={draft}
          onChange={(e) => {
            const next = e.target.value;
            setDraft(next);
            if (next && next !== value) { setEditing(false); onSave(next); }
          }} />
      );
    }
    return (
      <input {...common} inputMode={type === "number" ? "numeric" : undefined} value={draft}
        onChange={(e) => setDraft(type === "number" ? toDigits(e.target.value) : e.target.value)} />
    );
  }
  return (
    <button type="button" onClick={start} disabled={!editable}
      title={editable ? "ক্লিক করে সম্পাদনা করুন" : undefined}
      className={`block min-h-[22px] w-full rounded px-1 text-left ${editable ? "cursor-text hover:bg-[#EEF4FF] hover:ring-1 hover:ring-[#D1E0FF]" : "cursor-default"} ${className}`}>
      {display ?? (value === null || value === undefined || value === "" ? <span className="text-[#D0D5DD]">—</span> : value)}
    </button>
  );
}

export function ProgramTypeSheetList({ onLoggedOut, query = "" }) {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const [tabs, setTabs] = useState(null);
  const [sheet, setSheet] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(null);
  const [filter, setFilter] = useState("all"); // all | present | absent
  const active = params.get("pt") || tabs?.items?.[0]?.program_type || "";

  const loadTabs = useCallback(() => {
    listProgramSheets()
      .then((res) => setTabs(res.data))
      .catch((err) => {
        if (err.response?.status === 401) onLoggedOut?.();
        else setError(err.response?.data?.detail || "শিটের তালিকা লোড করা যায়নি।");
      });
  }, [onLoggedOut]);
  const loadSheet = useCallback(() => {
    if (!active) return;
    getProgramSheetRows(active)
      .then((res) => { setSheet(res.data); setError(""); })
      .catch((err) => {
        if (err.response?.status === 401) onLoggedOut?.();
        else setError(err.response?.data?.detail || "শিট লোড করা যায়নি।");
      });
  }, [active, onLoggedOut]);
  useEffect(() => { loadTabs(); }, [loadTabs]);
  useEffect(() => { setSheet(null); loadSheet(); }, [loadSheet]);
  useRealtimeRefresh(TOPICS, () => { loadTabs(); if (!busy) loadSheet(); });

  const pick = (type) => setParams((prev) => {
    const next = new URLSearchParams(prev);
    next.set("pt", type);
    return next;
  }, { replace: true });

  const rows = useMemo(() => {
    const term = query.trim().toLowerCase();
    return (sheet?.program_type === active ? sheet.rows : []).filter((r) => {
      if (filter === "present" && !r.attended) return false;
      if (filter === "absent" && r.attended) return false;
      return !term || `${r.name} ${r.mobile} ${r.program} ${r.reg_id} ${r.note}`.toLowerCase().includes(term);
    });
  }, [sheet, active, query, filter]);

  function replaceRow(row, data) {
    setSheet((s) => {
      const next = s.rows.map((r) => (r.kind === row.kind && r.id === row.id ? { ...r, ...data } : r));
      return { ...s, rows: next, attended: next.filter((r) => r.attended).length, fee_total: next.reduce((t, r) => t + Number(r.fee || 0), 0) };
    });
  }
  async function run(row, action) {
    setBusy(`${row.kind}-${row.id}`);
    setError("");
    try {
      replaceRow(row, (await action()).data);
      loadTabs();
    } catch (err) {
      const detail = err.response?.data?.detail;
      setError(typeof detail === "string" ? detail : "সংরক্ষণ করা যায়নি।");
    } finally {
      setBusy(null);
    }
  }
  const toggle = (row) => run(row, () => setProgramSheetAttendance({ kind: row.kind, id: row.id, attended: !row.attended }));
  const edit = (row, field, raw) => {
    let value = raw;
    if (field === "fee" || field === "session_no") value = raw === "" ? null : Number(raw);
    if (field === "program_date") { if (!raw) return setError("তারিখ দিন।"); value = `${raw}T10:00:00`; }
    return run(row, () => editProgramSheetEntry(row.id, { [field]: value }));
  };

  function download() {
    const headers = ["ক্রম", "তারিখ", "নাম", "মোবাইল", "প্রোগ্রাম", "সেশন নং", "ফি", "উপস্থিত", "নোট", "সূত্র", "যোগ করেছেন"];
    saveCsv(`${active || "program-type"}.csv`, headers, rows.map((r, i) => [
      i + 1, formatDate(r.date), r.name, r.mobile, r.program, r.session_no ?? "", r.fee ?? "",
      r.attended ? "উপস্থিত" : "অনুপস্থিত", r.note, r.source === "registration" ? `রেজিস্ট্রেশন ${r.reg_id}` : "প্রোফাইল", r.added_by,
    ]));
  }

  if (!tabs) {
    return error
      ? <div className="rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs text-[#D92D20]">{error}</div>
      : <div className="py-10 text-center text-xs text-[#98A2B3]">লোড হচ্ছে…</div>;
  }
  const canEdit = Boolean(sheet?.can_edit);
  const canMark = Boolean(sheet?.can_mark);

  return (
    <div className="flex min-w-0 flex-col gap-2">
      {/* sub-tabs: one per program type */}
      <div className="flex gap-1 overflow-x-auto border-b border-[#E4E7EC] pb-px" role="tablist" aria-label="প্রোগ্রামের ধরন">
        {tabs.items.map((t) => (
          <button key={t.program_type} type="button" role="tab" aria-selected={t.program_type === active} onClick={() => pick(t.program_type)}
            title={t.in_list ? undefined : "এই ধরনটি তালিকা থেকে বাদ দেওয়া হয়েছে; শিট রাখা আছে"}
            className={`flex flex-shrink-0 items-center gap-1.5 rounded-t-lg border border-b-0 px-3 py-1.5 text-xs font-bold ${t.program_type === active ? "border-[#2554C7] bg-[#2554C7] text-white" : "border-[#E4E7EC] bg-white text-[#344054] hover:text-[#2554C7]"} ${t.in_list ? "" : "italic opacity-80"}`}>
            {t.program_type}
            <span className={`rounded-full px-1.5 text-[10px] ${t.program_type === active ? "bg-white/20" : "bg-[#F2F4F7] text-[#475467]"}`}>{t.rows.toLocaleString("bn-BD")}</span>
            {!t.in_list && <span className="text-[9px] font-semibold not-italic">(তালিকায় নেই)</span>}
          </button>
        ))}
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs text-[#475467]">
          <b className="text-[#101828]">{active}</b>
          {sheet && <> · মোট <b>{sheet.rows.length.toLocaleString("bn-BD")}</b> · উপস্থিত <b className="text-[#027A48]">{sheet.attended.toLocaleString("bn-BD")}</b>
            {sheet.fee_total ? <> · ফি <b>{taka(sheet.fee_total)}</b></> : null}</>}
        </span>
        <div className="ml-auto flex items-center gap-1.5">
          <select value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="উপস্থিতি অনুযায়ী"
            className="h-[32px] rounded-lg border border-[#D0D5DD] bg-white px-2 text-xs">
            <option value="all">সবাই</option>
            <option value="present">উপস্থিত</option>
            <option value="absent">অনুপস্থিত</option>
          </select>
          {rows.length > 0 && (
            <button type="button" onClick={download}
              className="h-[32px] rounded-lg border border-[#D0D5DD] bg-white px-3 text-xs font-bold text-[#344054] hover:border-[#2554C7] hover:text-[#2554C7]">
              <i className="ti ti-download mr-1" aria-hidden="true" />CSV
            </button>
          )}
        </div>
      </div>
      {error && <div role="alert" className="rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs text-[#D92D20]">{error}</div>}

      <div className="qf-edge overflow-auto border-y border-[#E4E7EC] bg-white">
        <table className="w-full min-w-[900px] text-xs">
          <thead className="sticky top-0 z-10 bg-[#F5F8FF] text-[#475467]">
            <tr>
              <th className="w-10 px-2 py-2 text-left font-bold">ক্রম</th>
              <th className="w-28 px-2 py-2 text-left font-bold">তারিখ</th>
              <th className="px-2 py-2 text-left font-bold">নাম</th>
              <th className="px-2 py-2 text-left font-bold">প্রোগ্রাম</th>
              <th className="w-20 px-2 py-2 text-left font-bold">সেশন নং</th>
              <th className="w-24 px-2 py-2 text-left font-bold">ফি (৳)</th>
              <th className="w-28 px-2 py-2 text-center font-bold">উপস্থিত</th>
              <th className="px-2 py-2 text-left font-bold">নোট</th>
              <th className="px-2 py-2 text-left font-bold">সূত্র / যোগ করেছেন</th>
            </tr>
          </thead>
          <tbody>
            {!sheet && <tr><td colSpan={9} className="px-3 py-8 text-center text-[#98A2B3]">লোড হচ্ছে…</td></tr>}
            {sheet && rows.map((r, i) => {
              const id = `${r.kind}-${r.id}`;
              const own = r.kind === "entry" && canEdit && busy !== id;
              return (
                <tr key={id} className="border-t border-[#F1F2F4] align-middle">
                  <td className="px-2 py-1 font-mono text-[11px] text-[#2554C7]">{i + 1}</td>
                  <td className="px-1 py-1 whitespace-nowrap">
                    <Cell type="date" value={dayOf(r.date)} display={r.date ? formatDate(r.date) : null} editable={own}
                      onSave={(v) => edit(r, "program_date", v)} />
                  </td>
                  <td className="px-2 py-1 font-semibold">
                    <button type="button" className="text-left text-[#101828] hover:text-[#2554C7] hover:underline"
                      onClick={() => navigate(`/admin/customers/${r.customer_id}?tab=programs`)} title={r.mobile}>{r.name || "—"}</button>
                    {r.mobile && <div className="text-[10px] font-normal text-[#667085]">{r.mobile}</div>}
                  </td>
                  <td className="px-1 py-1"><Cell value={r.program} editable={own} onSave={(v) => edit(r, "program_name", v)} /></td>
                  <td className="px-1 py-1"><Cell type="number" value={r.session_no ?? ""} editable={own} onSave={(v) => edit(r, "session_no", v)} /></td>
                  <td className="px-1 py-1">
                    <Cell type="number" value={r.fee ?? ""} display={r.fee != null ? taka(r.fee) : null} editable={own}
                      onSave={(v) => edit(r, "fee", v)} />
                  </td>
                  <td className="px-2 py-1 text-center">
                    <button type="button" disabled={!canMark || busy === id} onClick={() => toggle(r)}
                      title={canMark ? "ক্লিক করলে উপস্থিত / অনুপস্থিত বদলায়" : "উপস্থিতি বদলানোর অনুমতি নেই"}
                      className={`rounded-md px-2 py-0.5 text-[11px] font-bold ${r.attended ? "bg-emerald-600 text-white" : "bg-slate-200 text-slate-700"} ${canMark ? "cursor-pointer" : "cursor-default"} disabled:opacity-70`}>
                      {r.attended ? "✓ উপস্থিত" : "○ অনুপস্থিত"}
                    </button>
                  </td>
                  <td className="max-w-[240px] px-1 py-1"><Cell value={r.note} editable={own} onSave={(v) => edit(r, "note", v)} className="truncate" /></td>
                  <td className="px-2 py-1 text-[11px] text-[#667085]">
                    {r.source === "registration"
                      ? <span className="rounded-full bg-[#ECFDF3] px-1.5 py-0.5 text-[10px] font-bold text-[#027A48]" title={r.reg_id}>রেজিস্ট্রেশন</span>
                      : <span>প্রোফাইল{r.added_by ? ` · ${r.added_by}` : ""}</span>}
                  </td>
                </tr>
              );
            })}
            {sheet && rows.length === 0 && (
              <tr><td colSpan={9} className="px-3 py-8 text-center text-[#98A2B3]">
                এই শিটে এখনো কেউ নেই। অতিথির প্রোফাইল → প্রোগ্রাম ট্যাব → <b>+ নতুন প্রোগ্রাম</b>-এ ধরন "{active}" বেছে সংরক্ষণ করলে এখানে আসবে।
              </td></tr>
            )}
          </tbody>
        </table>
        {sheet?.truncated && <p className="px-3 py-2 text-[11px] text-[#B54708]">অনেক সারি — প্রথম ৫,০০০টি দেখানো হচ্ছে।</p>}
      </div>
      {sheet && (canEdit || canMark) && (
        <p className="text-[11px] text-[#98A2B3]">
          প্রোফাইল থেকে আসা সারির ঘরে ক্লিক করে সম্পাদনা করুন — অতিথির প্রোফাইলেও বদলায়। রেজিস্ট্রেশনের সারিতে শুধু উপস্থিত বদলানো যায়।
        </p>
      )}
    </div>
  );
}
