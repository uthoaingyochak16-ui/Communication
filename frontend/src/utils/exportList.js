// Downloading a whole list (every page, not just the one on screen) as CSV or PDF.
//
// * CSV: UTF-8 with a BOM and CRLF line ends, so Excel opens Bangla correctly.
// * PDF: jsPDF has no Bangla font / shaping (Bangla came out as gibberish), so
//   the table is laid out as HTML and printed by the browser, which shapes
//   Bangla properly — "Save as PDF" in the print dialog gives the file.
import { csvCell } from "./csv.js";
import { parsePage } from "../hooks/usePagedList.js";

export const PDF_MAX_ROWS = 5000;

/** Walk the cursor pages of a list endpoint and return every row.
 *  fetchPage(cursor, limit) → axios response (same shape usePagedList reads). */
export async function fetchAllRows(fetchPage, { pageSize = 200, max = 200000, onProgress } = {}) {
  const out = [];
  let cursor;
  let total = null;
  for (let i = 0; i < 100000; i += 1) {
    const page = parsePage(await fetchPage(cursor, pageSize));
    if (total == null && Number.isFinite(page.total)) total = page.total;
    out.push(...page.rows);
    onProgress?.(out.length, total);
    if (!page.next || !page.rows.length || out.length >= max) break;
    cursor = page.next;
  }
  return out;
}

function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

export function saveCsv(filename, headers, rows) {
  const lines = [headers, ...rows].map((row) => row.map(csvCell).join(","));
  saveBlob(new Blob(["﻿" + lines.join("\r\n")], { type: "text/csv;charset=utf-8" }), filename);
}

const esc = (v) => String(v ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

/** Print the table as a PDF (A4 landscape) through a hidden frame. */
export function printPdf({ title, subtitle = "", headers, rows, filename = title }) {
  const body = rows.slice(0, PDF_MAX_ROWS);
  const html = `<!doctype html><html lang="bn"><head><meta charset="utf-8"><title>${esc(filename.replace(/\.pdf$/i, ""))}</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Noto+Sans+Bengali:wght@400;700&display=swap" rel="stylesheet">
<style>
@page { size: A4 landscape; margin: 10mm; }
* { box-sizing: border-box; }
body { margin: 0; font-family: "Noto Sans Bengali", "Nirmala UI", "Vrinda", "SolaimanLipi", sans-serif; color: #101828; font-size: 9px; }
h1 { margin: 0 0 2px; font-size: 15px; }
p { margin: 0 0 8px; color: #667085; font-size: 9px; }
table { width: 100%; border-collapse: collapse; }
thead { display: table-header-group; }
tr { break-inside: avoid; page-break-inside: avoid; }
th { background: #2554C7; color: #fff; font-weight: 700; text-align: left; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
th, td { border: 1px solid #D0D5DD; padding: 3px 4px; vertical-align: top; word-break: break-word; }
tbody tr:nth-child(even) td { background: #F5F8FF; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
</style></head><body>
<h1>${esc(title)}</h1><p>${esc(subtitle)}${rows.length > body.length ? ` · PDF-এ প্রথম ${body.length} টি সারি — পুরোটা CSV-তে নিন` : ""}</p>
<table><thead><tr>${headers.map((h) => `<th>${esc(h)}</th>`).join("")}</tr></thead>
<tbody>${body.map((r) => `<tr>${r.map((c) => `<td>${esc(c)}</td>`).join("")}</tr>`).join("")}</tbody></table>
</body></html>`;

  return new Promise((resolve) => {
    const frame = document.createElement("iframe");
    frame.setAttribute("aria-hidden", "true");
    frame.style.cssText = "position:fixed;right:0;bottom:0;width:0;height:0;border:0;visibility:hidden";
    document.body.appendChild(frame);
    const cleanup = () => setTimeout(() => frame.remove(), 1000);
    frame.onload = async () => {
      const win = frame.contentWindow;
      try { await Promise.race([win.document.fonts.ready, new Promise((r) => setTimeout(r, 4000))]); } catch { /* print anyway */ }
      win.addEventListener("afterprint", cleanup, { once: true });
      setTimeout(cleanup, 10 * 60 * 1000);
      win.focus();
      win.print();
      resolve();
    };
    frame.srcdoc = html;
  });
}
