// One CSV cell, safe to open in Excel / Google Sheets.
// A value typed by a guest such as =HYPERLINK(...) or @SUM(...) would otherwise
// run as a formula when the file is opened, so such cells get a leading '.
// Plain numbers and phone numbers (+8801…, -5) stay as they are.
const NUMBERISH = /^[+-]?[0-9][0-9 ().-]*$/;

export function csvCell(value) {
  let text = value == null ? "" : String(value);
  if (/^[=+\-@\t\r]/.test(text) && !NUMBERISH.test(text)) text = `'${text}`;
  return `"${text.replace(/"/g, '""')}"`;
}

export function toCsv(rows) {
  return rows.map((row) => row.map(csvCell).join(",")).join("\n");
}
