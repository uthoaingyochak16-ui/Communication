import { useEffect, useState } from "react";
import { toCsv } from "../../utils/csv.js";
import { createGoogleSheet } from "../../api/guest.js";

/**
 * Table from the AI answer. The data comes straight from the database; the
 * viewer can still edit it locally (click a cell), add / remove rows, and
 * copy or download the edited table (CSV). Edits never change the database.
 */
export default function ChatTable({ title, columns = [], rows = [], editable = true, compact = false, allowGoogleSheet = true }) {
  const [data, setData] = useState(() => rows.map((r) => [...r]));
  const [cols, setCols] = useState(() => [...columns]);
  const [editing, setEditing] = useState(null); // [row, col] | ["head", col]
  const [edited, setEdited] = useState(false);
  const [copied, setCopied] = useState(false);
  const [sheet, setSheet] = useState({ busy: false, url: "", error: "" });

  // the (possibly edited) table → a new Google Sheet, shared with the viewer
  async function toGoogleSheet() {
    setSheet({ busy: true, url: "", error: "" });
    try {
      const res = await createGoogleSheet({ title: title || "AI table", columns: cols, rows: data });
      setSheet({ busy: false, url: res.data.url, error: "" });
    } catch (err) {
      setSheet({ busy: false, url: "", error: err.response?.data?.detail || "Google Sheet তৈরি করা যায়নি" });
    }
  }

  useEffect(() => {
    setData(rows.map((r) => [...r]));
    setCols([...columns]);
    setEdited(false);
  }, [rows, columns]);

  function setCell(ri, ci, value) {
    setData((d) => d.map((row, i) => (i === ri ? row.map((c, j) => (j === ci ? value : c)) : row)));
    setEdited(true);
  }

  function asCsv() {
    return toCsv([cols, ...data]);
  }

  function download() {
    const blob = new Blob(["﻿" + asCsv()], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${(title || "ai-table").replace(/[^\wঀ-৿ -]+/g, "").trim() || "ai-table"}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function copy() {
    const tsv = [cols, ...data].map((row) => row.map((c) => String(c ?? "")).join("\t")).join("\n");
    try {
      await navigator.clipboard.writeText(tsv);
      setCopied(true);
      setTimeout(() => setCopied(false), 1400);
    } catch { /* clipboard blocked */ }
  }

  const cellCls = compact ? "px-2 py-1" : "px-2.5 py-1.5";

  return (
    <div className="overflow-hidden rounded-xl border border-[#D6DEEB] bg-white">
      <div className="flex flex-wrap items-center gap-1.5 border-b border-[#E4E7EC] bg-[#F5F8FF] px-2.5 py-1.5">
        <span className="min-w-0 flex-1 truncate text-xs font-bold text-[#344054]">{title || "টেবিল"}{edited && <span className="ml-1.5 rounded bg-[#FFFAEB] px-1 text-[10px] font-bold text-[#B54708]">সম্পাদিত</span>}</span>
        <button type="button" onClick={copy} className="rounded-md px-1.5 py-0.5 text-[11px] font-semibold text-[#475467] hover:bg-white" title="Excel / Sheets-এ পেস্ট করার জন্য কপি করুন">{copied ? "✓" : "কপি"}</button>
        <button type="button" onClick={download} className="rounded-md px-1.5 py-0.5 text-[11px] font-semibold text-[#475467] hover:bg-white">CSV</button>
        {allowGoogleSheet && (
          <button type="button" onClick={toGoogleSheet} disabled={sheet.busy} title="এই টেবিল দিয়ে নতুন Google Sheet বানান"
            className="rounded-md px-1.5 py-0.5 text-[11px] font-semibold text-[#027A48] hover:bg-white disabled:opacity-50">
            {sheet.busy ? "…" : "Google Sheet"}
          </button>
        )}
        {editable && (
          <button
            type="button"
            onClick={() => { setData((d) => [...d, cols.map(() => "")]); setEdited(true); }}
            className="rounded-md px-1.5 py-0.5 text-[11px] font-semibold text-[#2554C7] hover:bg-white"
          >
            + সারি
          </button>
        )}
        {edited && (
          <button type="button" onClick={() => { setData(rows.map((r) => [...r])); setCols([...columns]); setEdited(false); }} className="rounded-md px-1.5 py-0.5 text-[11px] font-semibold text-[#667085] hover:bg-white">রিসেট</button>
        )}
      </div>
      {(sheet.url || sheet.error) && (
        <div className={`border-b px-2.5 py-1.5 text-[11px] ${sheet.error ? "border-[#FECDCA] bg-[#FEF3F2] text-[#B42318]" : "border-[#ABEFC6] bg-[#ECFDF3] text-[#067647]"}`}>
          {sheet.error || (<>Google Sheet তৈরি হয়েছে — <a href={sheet.url} target="_blank" rel="noreferrer" className="font-bold underline">খুলুন ↗</a></>)}
        </div>
      )}
      <div className="max-h-80 overflow-auto">
        <table className="w-full min-w-max border-collapse text-left text-xs">
          <thead className="sticky top-0 z-[1] bg-[#F9FAFB]">
            <tr>
              <th className={`${cellCls} w-8 border-b border-[#E4E7EC] text-[#98A2B3]`}>#</th>
              {cols.map((column, ci) => (
                <th
                  key={ci}
                  className={`${cellCls} whitespace-nowrap border-b border-[#E4E7EC] font-semibold text-[#667085] ${editable ? "cursor-text" : ""}`}
                  onClick={() => editable && setEditing(["head", ci])}
                >
                  {editing && editing[0] === "head" && editing[1] === ci ? (
                    <EditInput initial={String(column)} onDone={(v) => { setEditing(null); if (v !== null) { setCols((c) => c.map((x, j) => (j === ci ? v : x))); setEdited(true); } }} />
                  ) : column}
                </th>
              ))}
              {editable && <th className="w-6 border-b border-[#E4E7EC]" />}
            </tr>
          </thead>
          <tbody>
            {data.length === 0 ? (
              <tr>
                <td colSpan={Math.max(cols.length + 2, 1)} className="px-3 py-6 text-center text-[#98A2B3]">কোনো তথ্য নেই</td>
              </tr>
            ) : (
              data.map((row, ri) => (
                <tr key={ri} className="group border-b border-[#F2F4F7] last:border-0 hover:bg-[#F9FAFB]">
                  <td className={`${cellCls} text-[#98A2B3]`}>{ri + 1}</td>
                  {row.map((cell, ci) => (
                    <td
                      key={ci}
                      className={`${cellCls} whitespace-nowrap text-[#344054] ${editable ? "cursor-text hover:bg-[#EEF4FF]" : ""}`}
                      onClick={() => editable && setEditing([ri, ci])}
                    >
                      {editing && editing[0] === ri && editing[1] === ci ? (
                        <EditInput initial={cell === null || cell === undefined ? "" : String(cell)} onDone={(v) => { setEditing(null); if (v !== null) setCell(ri, ci, v); }} />
                      ) : cell === null || cell === undefined || cell === "" ? "—" : String(cell)}
                    </td>
                  ))}
                  {editable && (
                    <td className="px-1 text-right">
                      <button
                        type="button"
                        title="সারি মুছুন"
                        onClick={() => { setData((d) => d.filter((_, i) => i !== ri)); setEdited(true); }}
                        className="invisible rounded px-1 text-[#D92D20] hover:bg-[#FEF3F2] group-hover:visible"
                      >
                        ✕
                      </button>
                    </td>
                  )}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function EditInput({ initial, onDone }) {
  const [value, setValue] = useState(initial);
  return (
    <input
      autoFocus
      value={value}
      onChange={(e) => setValue(e.target.value)}
      onFocus={(e) => e.target.select()}
      onClick={(e) => e.stopPropagation()}
      onBlur={() => onDone(value)}
      onKeyDown={(e) => {
        if (e.key === "Enter") onDone(value);
        if (e.key === "Escape") onDone(null);
      }}
      className="w-full min-w-[6em] rounded border border-[#2554C7] bg-white px-1 py-0 text-xs outline-none"
    />
  );
}
