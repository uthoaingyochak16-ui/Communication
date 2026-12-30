import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  kbCreateSheet, kbDeleteSheet, kbReviewSheet, kbRestoreRow, kbRestoreSheet, kbRollbackRow, kbRowHistory, kbSaveRows,
  kbFindInSheets, kbSheet, kbSheetExport, kbSheetFromFile, kbSheetHistory, kbSheetImportCommit, kbSheetImportPreview, kbSheets, kbUpdateSheet,
  kbPrograms, kbProgramsSource, kbProgramsSync, kbProgramsWaiterDelete, kbProgramsWaitlist,
} from "../../../api/knowledge.js";
import { ACTION, Btn, CTRL, Diff, Drawer, Empty, ErrorBox, INPUT, LABEL, Loading, Pill, errText, when } from "./kbUi.jsx";

// AI এজেন্ট → নলেজ বেস → শিট: tables of structured knowledge (branches, fees, schedules …) edited like Excel /
// Google Sheets — type in the cells, paste a block copied from Excel, save once. Every change is versioned.
const TYPES = [["text", "লেখা"], ["number", "সংখ্যা"], ["money", "টাকা"], ["date", "তারিখ"], ["phone", "ফোন"], ["url", "লিংক"], ["bool", "হ্যাঁ / না"], ["choice", "তালিকা থেকে"]];
let tempId = 0;
const newKey = () => `new-${Date.now()}-${tempId++}`;

function ColumnEditor({ columns, onChange, titleOnly = false }) {
  const set = (i, patch) => onChange(columns.map((c, j) => (j === i ? { ...c, ...patch } : c)));
  const move = (i, d) => { const n = [...columns]; [n[i], n[i + d]] = [n[i + d], n[i]]; onChange(n); };
  return (
    <div className="space-y-2">
      {columns.map((c, i) => (
        <div key={c.key || `c${i}`} className="grid grid-cols-12 items-end gap-2 rounded-lg border border-[#EAECF0] p-2">
          <label className="col-span-12 sm:col-span-4"><span className={LABEL}>কলামের নাম</span><input className={INPUT} value={c.label} onChange={(e) => set(i, { label: e.target.value })} /></label>
          {!titleOnly && <label className="col-span-6 sm:col-span-3"><span className={LABEL}>ধরন</span>
            <select className={INPUT} value={c.type} onChange={(e) => set(i, { type: e.target.value })}>{TYPES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>}
          {!titleOnly && <label className="col-span-6 flex items-center gap-1.5 pb-2 text-xs sm:col-span-2"><input type="checkbox" className="accent-[#2554C7]" checked={!!c.required} onChange={(e) => set(i, { required: e.target.checked })} /> দরকারি</label>}
          {!titleOnly && <div className="col-span-12 flex justify-end gap-1 sm:col-span-3">
            <Btn tone="ghost" disabled={i === 0} onClick={() => move(i, -1)} aria-label="উপরে">↑</Btn>
            <Btn tone="ghost" disabled={i === columns.length - 1} onClick={() => move(i, 1)} aria-label="নিচে">↓</Btn>
            <Btn tone="ghost" disabled={columns.length === 1} onClick={() => onChange(columns.filter((_, j) => j !== i))} aria-label="কলাম সরান"><i className="ti ti-trash text-[#D92D20]" aria-hidden="true" /></Btn>
          </div>}
          {!titleOnly && c.type === "choice" && (
            <label className="col-span-12"><span className={LABEL}>বিকল্পগুলো (কমা দিয়ে)</span>
              <input className={INPUT} value={(c.options || []).join(", ")} onChange={(e) => set(i, { options: e.target.value.split(",").map((o) => o.trim()).filter(Boolean) })} placeholder="শাখা, সেল" /></label>
          )}
        </div>
      ))}
      {!titleOnly && <Btn tone="outline" onClick={() => onChange([...columns, { label: "", type: "text", required: false, options: [] }])}><i className="ti ti-column-insert-right" aria-hidden="true" /> কলাম যোগ</Btn>}
      <p className="text-[11px] text-[#667085]">{titleOnly ? "শুধু কলামের নাম বদলানো যাবে; কলামের তথ্যের key, ধরন ও অবস্থান অটোমেটিক থাকবে।" : "কলাম সরালে বা নাম বদলালে মান মুছে যায় না।"}</p>
    </div>
  );
}

// ready-made sheets for the data most organisations need; a click fills name, description and columns
const TEMPLATES = [
  { key: "contacts", name: "যোগাযোগ নম্বর", icon: "ti-phone", description: "ফাউন্ডেশনের সব যোগাযোগ নম্বর: হটলাইন, শাখা, বিভাগ, কখন খোলা।",
    columns: [["বিভাগ / শাখা", "text", true], ["কাজ", "text"], ["ফোন নম্বর", "phone", true], ["হোয়াটসঅ্যাপ", "phone"], ["ইমেইল", "text"], ["খোলা থাকে", "text"]] },
  { key: "branches", name: "শাখা ও সেন্টার", icon: "ti-map-pin", description: "সব শাখা / সেন্টারের ঠিকানা, যোগাযোগ ও ম্যাপ লিংক।",
    columns: [["শাখার নাম", "text", true], ["জেলা", "text", true], ["ঠিকানা", "text", true], ["ফোন", "phone"], ["ম্যাপ লিংক", "url"], ["খোলা থাকে", "text"]] },
  { key: "books", name: "বইয়ের তালিকা", icon: "ti-book", description: "প্রকাশিত বই: নাম, লেখক, দাম, কোথায় পাওয়া যায়।",
    columns: [["বইয়ের নাম", "text", true], ["লেখক", "text"], ["বিষয়", "text"], ["দাম", "money"], ["কোথায় পাওয়া যায়", "text"], ["অর্ডার লিংক", "url"]] },
  { key: "courses", name: "কোর্স ও ফি", icon: "ti-certificate", description: "প্রতিটি কোর্সের সময়কাল, ফি, কারা করতে পারেন, রেজিস্ট্রেশন লিংক।",
    columns: [["কোর্সের নাম", "text", true], ["সময়কাল", "text"], ["ফি", "money"], ["কারা করতে পারেন", "text"], ["কীভাবে ভর্তি", "text"], ["রেজিস্ট্রেশন লিংক", "url"]] },
  { key: "services", name: "সেবা ও প্রকল্প", icon: "ti-heart-handshake", description: "ফাউন্ডেশনের সেবা ও প্রকল্প: কী করে, কারা পায়, কীভাবে যুক্ত হবেন।",
    columns: [["সেবার নাম", "text", true], ["কী করা হয়", "text", true], ["কারা পায়", "text"], ["কীভাবে যুক্ত হবেন", "text"], ["যোগাযোগ", "phone"]] },
].map((t) => ({ ...t, columns: t.columns.map(([label, type, required]) => ({ label, type, required: Boolean(required), options: [] })) }));

function NewSheet({ onClose, onCreated }) {
  const [mode, setMode] = useState("blank");
  const [form, setForm] = useState({ name: "", description: "", category: "", columns: [{ label: "", type: "text", required: true, options: [] }, { label: "", type: "text", required: false, options: [] }] });
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function create() {
    setBusy(true); setError("");
    try {
      if (mode === "file") {
        if (!file) throw new Error("ফাইল বাছুন");
        const { data } = await kbSheetFromFile(file, form.name, form.description);
        onCreated(data.sheet.id, data.preview);
      } else {
        const { data } = await kbCreateSheet({ ...form, columns: form.columns.filter((c) => c.label.trim()) });
        onCreated(data.id);
      }
    } catch (err) { setError(err.response ? errText(err) : err.message); } finally { setBusy(false); }
  }
  return (
    <Drawer title="নতুন শিট" onClose={onClose} footer={<Btn onClick={create} disabled={busy || form.name.trim().length < 2}>{busy ? "তৈরি হচ্ছে…" : "তৈরি করুন"}</Btn>} wide>
      <div className="space-y-3">
        <div className="inline-flex rounded-lg bg-[#F2F4F7] p-0.5" role="tablist">
          {[["blank", "খালি শিট"], ["file", "Excel / CSV ফাইল থেকে"]].map(([k, l]) => (
            <button key={k} type="button" role="tab" aria-selected={mode === k} onClick={() => setMode(k)} className={`rounded-md px-3 py-1.5 text-xs font-bold ${mode === k ? "bg-white text-[#1D3FA8] shadow-sm" : "text-[#475467]"}`}>{l}</button>
          ))}
        </div>
        {mode === "blank" && (
          <div>
            <span className={LABEL}>তৈরি টেমপ্লেট (ঐচ্ছিক) — একটিতে ক্লিক করলে নাম ও কলাম বসে যায়</span>
            <div className="flex flex-wrap gap-1.5">
              {TEMPLATES.map((t) => (
                <button key={t.key} type="button" title={t.description}
                  onClick={() => setForm({ ...form, name: t.name, description: t.description, columns: t.columns.map((c) => ({ ...c })) })}
                  className={`inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-xs font-semibold ${form.name === t.name ? "border-[#2554C7] bg-[#EEF4FF] text-[#17368F]" : "border-[#E4E7EC] text-[#344054] hover:border-[#98A2B3]"}`}>
                  <i className={`ti ${t.icon}`} aria-hidden="true" />{t.name}
                </button>
              ))}
            </div>
          </div>
        )}
        <ErrorBox>{error}</ErrorBox>
        <label className="block"><span className={LABEL}>শিটের নাম <span className="text-[#D92D20]">*</span></span><input className={INPUT} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="যেমন: শাখার তালিকা" /></label>
        <label className="block"><span className={LABEL}>এতে কী আছে (AI এটা পড়ে ঠিক শিট বাছে)</span>
          <textarea className={`${INPUT} min-h-16`} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} placeholder="যেমন: সব জেলার শাখা ও সেলের ঠিকানা, ফোন, খোলার সময়" /></label>
        {mode === "file" ? (
          <label className="block"><span className={LABEL}>ফাইল (প্রথম সারিতে কলামের নাম)</span>
            <input type="file" accept=".csv,.tsv,.xlsx" onChange={(e) => setFile(e.target.files?.[0] || null)} className="block text-xs file:mr-2 file:rounded-lg file:border file:border-[#D0D5DD] file:bg-white file:px-3 file:py-1.5 file:text-xs file:font-bold" />
            <span className="mt-1 block text-[11px] text-[#667085]">কলামগুলো ফাইলের প্রথম সারি থেকে তৈরি হবে; সারিগুলো যোগের আগে দেখে নিতে পারবেন।</span></label>
        ) : (
          <div><span className={LABEL}>কলাম</span><ColumnEditor columns={form.columns} onChange={(columns) => setForm({ ...form, columns })} /></div>
        )}
      </div>
    </Drawer>
  );
}

function ImportPanel({ sheet, initial, onClose, onDone }) {
  const [preview, setPreview] = useState(initial || null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function pick(file) {
    setBusy(true); setError("");
    try { setPreview((await kbSheetImportPreview(sheet.id, file)).data); } catch (err) { setError(errText(err)); } finally { setBusy(false); }
  }
  async function commit() {
    setBusy(true); setError("");
    try { const { data } = await kbSheetImportCommit(preview.id); onDone(`${data.created}টি সারি যোগ হয়েছে${data.invalid.length ? `, ${data.invalid.length}টি ভুল সারি যোগ হয়নি` : ""}`); } catch (err) { setError(errText(err)); } finally { setBusy(false); }
  }
  return (
    <Drawer title={`ইমপোর্ট — ${sheet.name}`} onClose={onClose} wide footer={preview && <Btn onClick={commit} disabled={busy || !preview.summary.new}>{busy ? "যোগ হচ্ছে…" : `${preview.summary.new}টি সারি যোগ করুন`}</Btn>}>
      <div className="space-y-3">
        {!initial && <input type="file" accept=".csv,.tsv,.xlsx" onChange={(e) => e.target.files?.[0] && pick(e.target.files[0])} aria-label="ফাইল" className="block text-xs file:mr-2 file:rounded-lg file:border file:border-[#D0D5DD] file:bg-white file:px-3 file:py-1.5 file:text-xs file:font-bold" />}
        <ErrorBox>{error}</ErrorBox>
        {busy && !preview && <Loading label="ফাইল পড়া হচ্ছে…" />}
        {preview && (
          <>
            <div className="flex flex-wrap gap-2 text-xs"><Pill tone="green">নতুন: {preview.summary.new}</Pill><Pill tone="red">ভুল: {preview.summary.invalid}</Pill>
              <span className="text-[#667085]">মিলেছে: {preview.matched.join(", ") || "—"}</span></div>
            {preview.unmatched.length > 0 && <p className="text-xs text-[#B54708]">এই কলামগুলো শিটে নেই, বাদ যাবে: {preview.unmatched.join(", ")}</p>}
            <ul className="max-h-[55vh] divide-y divide-[#F2F4F7] overflow-auto rounded-lg border border-[#EAECF0] text-xs">
              {preview.items.slice(0, 300).map((i) => (
                <li key={i.row} className={`flex gap-2 px-2 py-1.5 ${i.verdict === "invalid" ? "bg-[#FEF3F2]" : ""}`}>
                  <span className="w-10 shrink-0 text-[#667085]">সারি {i.row}</span>
                  <span className="min-w-0 flex-1 truncate">{Object.values(i.data || {}).filter(Boolean).join(" · ") || "—"}</span>
                  {i.error && <span className="shrink-0 font-semibold text-[#B42318]">{i.error}</span>}
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
    </Drawer>
  );
}

function HistoryPanel({ title, load, rollback, canRollback, onClose, onChanged }) {
  const [items, setItems] = useState(null);
  const [open, setOpen] = useState(null);
  useEffect(() => { load().then(({ data }) => setItems(data)).catch(() => setItems([])); }, [load]);
  return (
    <Drawer title={title} onClose={onClose} wide>
      {!items ? <Loading /> : items.length === 0 ? <Empty icon="ti-history" title="কোনো পরিবর্তন নেই" /> : (
        <ol className="space-y-2">
          {items.map((h) => (
            <li key={h.id} className="rounded-lg border border-[#EAECF0]">
              <button type="button" onClick={() => setOpen(open === h.id ? null : h.id)} aria-expanded={open === h.id} className="flex w-full flex-wrap items-center gap-2 px-3 py-2 text-left">
                <Pill tone={ACTION[h.action]?.[1]}>{ACTION[h.action]?.[0] || h.action}</Pill>
                <span className="text-xs font-bold">{h.entity === "row" ? `সারি #${h.entity_id}` : "শিট"} · v{h.version}</span>
                <span className="text-[11px] text-[#667085]">{when(h.at)} · {h.user_name}</span>
                {h.reason && <span className="w-full text-[11px] text-[#475467]">কারণ: {h.reason}</span>}
              </button>
              {open === h.id && (
                <div className="border-t border-[#EAECF0] p-3">
                  <Diff before={h.before} after={h.after} fields={h.fields.filter((f) => !f.startsWith("_"))} />
                  {canRollback && h.entity === "row" && h.after && rollback && (
                    <Btn tone="outline" className="mt-2" onClick={async () => { await rollback(h.entity_id, h.version); onChanged(); onClose(); }}>এই ভার্সনে ফেরান</Btn>
                  )}
                </div>
              )}
            </li>
          ))}
        </ol>
      )}
    </Drawer>
  );
}

function Cell({ col, value, onChange, onKeyDown, onPaste, readOnly, invalid, wrap }) {
  const cls = `w-full min-w-[8rem] border-0 bg-transparent px-2 py-1.5 text-sm outline-none focus:bg-white focus:ring-2 focus:ring-inset focus:ring-[#84ADFF] ${invalid ? "text-[#B42318]" : "text-[#101828]"}`;
  const common = { "aria-label": col.label, onKeyDown, onPaste, disabled: readOnly, className: cls, title: value || undefined };
  if (wrap && !["choice", "bool", "date"].includes(col.type)) {
    // the whole text, on as many lines as it needs
    return <textarea {...common} rows={1} value={value} onChange={(e) => onChange(e.target.value)}
      className={`${cls} block min-w-[12rem] max-w-[32rem] resize-none whitespace-pre-wrap break-words leading-snug [field-sizing:content] disabled:bg-transparent`} />;
  }
  if (col.type === "choice") return <select {...common} value={value} onChange={(e) => onChange(e.target.value)}><option value="">—</option>{col.options.map((o) => <option key={o} value={o}>{o}</option>)}</select>;
  if (col.type === "bool") return <select {...common} value={value} onChange={(e) => onChange(e.target.value)}><option value="">—</option><option value="হ্যাঁ">হ্যাঁ</option><option value="না">না</option></select>;
  const input = <input {...common} value={value} onChange={(e) => onChange(e.target.value)} type={col.type === "date" ? "date" : "text"}
    inputMode={["number", "money", "phone"].includes(col.type) ? "decimal" : undefined} />;
  // a link cell: the box alone showed a cut-off address nobody could open (user, 14 Dec 2026) — a button opens it
  if (col.type === "url" && /^https?:\/\//i.test(String(value || "").trim())) {
    return (
      <div className="flex items-center">
        {input}
        <a href={String(value).trim()} target="_blank" rel="noopener noreferrer" title="লিংকটি নতুন ট্যাবে খুলুন"
          aria-label={`${col.label}: লিংকটি খুলুন`}
          className="mr-1 inline-flex h-7 shrink-0 items-center gap-1 rounded-md border border-[#D0D5DD] bg-white px-2 text-xs font-bold text-[#1D3FA8] hover:bg-[#EEF4FF]">
          <i className="ti ti-external-link" aria-hidden="true" />খুলুন
        </a>
      </div>
    );
  }
  return input;
}

const bn = (n) => Number(n).toLocaleString("bn-BD");

function Grid({ sheet, perms, onSaved, onOpenHistory, onSearch, initialFind = "" }) {
  const [wrap, setWrap] = useState(false); // every cell's whole text
  const [full, setFull] = useState(false); // the sheet over the whole window
  useEffect(() => {
    if (!full) return undefined;
    const esc = (e) => e.key === "Escape" && setFull(false);
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [full]);
  const cols = sheet.columns;
  const [rows, setRows] = useState([]);
  const [dirty, setDirty] = useState({});
  const [removed, setRemoved] = useState([]);
  const [selected, setSelected] = useState([]);
  const [errors, setErrors] = useState({});
  const [filter, setFilter] = useState(sheet.q || initialFind || "");
  const limited = Boolean(sheet.rows_limited);
  // a big sheet: the server searches all its rows (a moment after typing stops)
  useEffect(() => {
    if (!limited || filter.trim() === (sheet.q || "")) return undefined;
    const t = setTimeout(() => { if (!Object.keys(dirty).length) onSearch?.(filter.trim()); }, 500);
    return () => clearTimeout(t);
  }, [filter, limited]); // eslint-disable-line react-hooks/exhaustive-deps
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const table = useRef(null);
  const asRow = (r) => ({ id: r.id, key: `r${r.id}`, data: { ...r.data }, version: r.version });
  // a big sheet comes 300 rows at a time: the next rows load while scrolling down, until every row is on the page
  const [more, setMore] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  useEffect(() => {
    setRows(sheet.row_items.map(asRow));
    setDirty({}); setRemoved([]); setSelected([]); setErrors({});
    setMore(Boolean(sheet.rows_has_more));
  }, [sheet]);
  const loaded = rows.filter((r) => r.id).length + removed.length;
  async function loadMore() {
    if (!more || loadingMore) return;
    setLoadingMore(true);
    try {
      const { data } = await kbSheet(sheet.id, false, sheet.q || "", loaded);
      setRows((rs) => {
        const have = new Set(rs.map((r) => r.key));
        return [...rs, ...data.row_items.map(asRow).filter((r) => !have.has(r.key))];
      });
      setMore(Boolean(data.rows_has_more));
    } catch (err) { setMsg(errText(err)); } finally { setLoadingMore(false); }
  }
  const nearBottom = (e) => { const el = e.currentTarget; if (el.scrollHeight - el.scrollTop - el.clientHeight < 600) loadMore(); };
  const changes = Object.keys(dirty).length + removed.length;
  useEffect(() => {
    const warn = (e) => { if (changes) { e.preventDefault(); e.returnValue = ""; } };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [changes]);

  const setCell = (key, colKey, value) => {
    setRows((rs) => rs.map((r) => (r.key === key ? { ...r, data: { ...r.data, [colKey]: value } } : r)));
    setDirty((d) => ({ ...d, [key]: true }));
    setMsg("");
  };
  const addRow = () => { const key = newKey(); setRows((rs) => [...rs, { id: null, key, data: {} }]); setDirty((d) => ({ ...d, [key]: true })); setTimeout(() => table.current?.querySelector(`[data-row="${key}"] input, [data-row="${key}"] select`)?.focus(), 0); };
  const removeSelected = () => {
    setRemoved((x) => [...x, ...rows.filter((r) => selected.includes(r.key) && r.id).map((r) => r.id)]);
    setRows((rs) => rs.filter((r) => !selected.includes(r.key)));
    setDirty((d) => Object.fromEntries(Object.entries(d).filter(([k]) => !selected.includes(k))));
    setSelected([]);
  };
  const focusCell = (ri, ci) => table.current?.querySelector(`[data-cell="${ri}-${ci}"] input, [data-cell="${ri}-${ci}"] select`)?.focus();
  const keyNav = (ri, ci) => (e) => {
    if (e.key === "Enter") { e.preventDefault(); if (ri + (e.shiftKey ? -1 : 1) >= 0 && ri + 1 <= shown.length) focusCell(ri + (e.shiftKey ? -1 : 1), ci); }
  };
  // a block copied from Excel / Google Sheets (tabs between cells, new lines between rows) fills the grid from here
  const pasteAt = (ri, ci) => (e) => {
    const text = e.clipboardData.getData("text/plain");
    if (!text.includes("\t") && !text.includes("\n")) return;
    e.preventDefault();
    const lines = text.replace(/\r/g, "").replace(/\n$/, "").split("\n").map((l) => l.split("\t"));
    setRows((rs) => {
      const next = [...rs];
      const start = rs.indexOf(shown[ri]);
      const touched = [];
      lines.forEach((cells, dy) => {
        let at = start + dy;
        if (at >= next.length) next.push({ id: null, key: newKey(), data: {} });
        at = Math.min(at, next.length - 1);
        const row = { ...next[at], data: { ...next[at].data } };
        cells.forEach((v, dx) => { const col = cols[ci + dx]; if (col) row.data[col.key] = v.trim(); });
        next[at] = row;
        touched.push(row.key);
      });
      setDirty((d) => ({ ...d, ...Object.fromEntries(touched.map((k) => [k, true])) }));
      return next;
    });
    setMsg(`${lines.length}টি সারি পেস্ট হলো — সংরক্ষণ করুন`);
  };

  async function save() {
    setBusy(true); setErrors({}); setMsg("");
    const create = rows.filter((r) => !r.id && dirty[r.key] && Object.values(r.data).some((v) => String(v || "").trim())).map((r) => ({ key: r.key, data: r.data }));
    const update = rows.filter((r) => r.id && dirty[r.key]).map((r) => ({ id: r.id, data: r.data }));
    try {
      const { data } = await kbSaveRows(sheet.id, { create, update, delete: removed, reason });
      setMsg(`সংরক্ষিত — ${data.created}টি নতুন, ${data.updated}টি বদল, ${data.deleted}টি মোছা`);
      setReason("");
      onSaved(data.sheet);
    } catch (err) {
      const d = err?.response?.data?.detail;
      if (d?.errors) {
        setErrors(Object.fromEntries(d.errors.map((x) => [x.key || `r${x.id}`, x.error])));
        setMsg(d.message);
      } else setMsg(errText(err));
    } finally { setBusy(false); }
  }

  const shown = useMemo(() => {
    const q = limited ? "" : filter.trim().toLowerCase();
    return q ? rows.filter((r) => Object.values(r.data).some((v) => String(v || "").toLowerCase().includes(q)) || dirty[r.key]) : rows;
  }, [rows, filter, dirty, limited]);
  const editable = perms.edit && !sheet.deleted;

  // FIND IN SHEET (user, 14 Dec 2026): like Excel's Ctrl+F — every matching cell is marked, ↑ / ↓ (Enter /
  // Shift+Enter) go from one match to the next and bring it into view; the rows are not hidden (the box above filters)
  const [findOpen, setFindOpen] = useState(Boolean(initialFind));
  const [findText, setFindText] = useState(initialFind);
  const [findCol, setFindCol] = useState("");
  const [findAt, setFindAt] = useState(0);
  const findRef = useRef(null);
  const openFind = () => { setFindOpen(true); setTimeout(() => { findRef.current?.focus(); findRef.current?.select(); }, 0); };
  const closeFind = () => { setFindOpen(false); setFindAt(0); };
  useEffect(() => {
    const key = (e) => {
      if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === "f") { e.preventDefault(); openFind(); }
    };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, []);
  const matches = useMemo(() => {
    const q = findText.trim().toLowerCase();
    if (!findOpen || !q) return [];
    const out = [];
    shown.forEach((r, ri) => cols.forEach((c, ci) => {
      if (findCol && c.key !== findCol) return;
      if (String(r.data[c.key] ?? "").toLowerCase().includes(q)) out.push({ key: `${r.key}|${c.key}`, ri, ci });
    }));
    return out;
  }, [findOpen, findText, findCol, shown, cols]);
  const hits = useMemo(() => new Set(matches.map((m) => m.key)), [matches]);
  const at = matches.length ? Math.min(findAt, matches.length - 1) : 0;
  const current = matches[at] || null;
  useEffect(() => { setFindAt(0); }, [findText, findCol]);
  useEffect(() => {
    if (current) table.current?.querySelector(`[data-cell="${current.ri}-${current.ci}"]`)?.scrollIntoView({ block: "center", inline: "nearest" });
  }, [current?.key]); // eslint-disable-line react-hooks/exhaustive-deps
  const step = (d) => { if (matches.length) setFindAt((i) => (Math.min(i, matches.length - 1) + d + matches.length) % matches.length); };
  // a big sheet holds only the rows loaded so far: bring the rest so the search sees every row
  async function loadAll() {
    if (!more || loadingMore) return;
    setLoadingMore(true);
    try {
      let offset = loaded;
      let has = true;
      while (has) {
        const { data } = await kbSheet(sheet.id, false, sheet.q || "", offset);
        setRows((rs) => {
          const have = new Set(rs.map((r) => r.key));
          return [...rs, ...data.row_items.map(asRow).filter((r) => !have.has(r.key))];
        });
        offset += data.row_items.length;
        has = Boolean(data.rows_has_more) && data.row_items.length > 0;
      }
      setMore(false);
    } catch (err) { setMsg(errText(err)); } finally { setLoadingMore(false); }
  }

  return (
    <div className={full ? "fixed inset-0 z-[60] flex flex-col gap-2 bg-white p-3 sm:p-4" : "flex flex-col gap-2 lg:min-h-0 lg:flex-1"} role={full ? "dialog" : undefined}
      aria-label={full ? `${sheet.name} — পুরো স্ক্রিন` : undefined}>
      <div className="flex flex-wrap items-center gap-2">
        {full && <span className="text-sm font-black text-[#101828]">{sheet.name}</span>}
        <span className="relative min-w-[12rem] flex-1">
          <i className="ti ti-filter pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-[#98A2B3]" aria-hidden="true" />
          <input className={`${CTRL} w-full pl-8`} value={filter} onChange={(e) => setFilter(e.target.value)}
            placeholder="সারি ফিল্টার — শুধু মিল থাকা সারি দেখান" aria-label="সারি ফিল্টার" />
        </span>
        <Btn tone={findOpen ? "primary" : "outline"} onClick={() => (findOpen ? closeFind() : openFind())} title="শিটে খুঁজুন (Ctrl+F): মিলগুলো রঙ করে দেখায়, ↑ ↓ দিয়ে একটা থেকে আরেকটায় যান">
          <i className="ti ti-search" aria-hidden="true" /> শিটে খুঁজুন</Btn>
        <Btn tone={wrap ? "primary" : "outline"} onClick={() => setWrap((v) => !v)} title="প্রতিটি ঘরের পুরো লেখা দেখান (লম্বা লেখা কয়েক লাইনে)">
          <i className="ti ti-text-wrap" aria-hidden="true" /> {wrap ? "ছোট করে দেখুন" : "পুরো লেখা দেখুন"}</Btn>
        <Btn tone="outline" onClick={() => setFull((v) => !v)} title={full ? "বন্ধ করুন (Esc)" : "পুরো স্ক্রিনে দেখুন"}>
          <i className={`ti ${full ? "ti-minimize" : "ti-maximize"}`} aria-hidden="true" /> {full ? "বন্ধ করুন" : "পুরো স্ক্রিন"}</Btn>
        {editable && <Btn tone="outline" onClick={addRow} title="ঘরে ক্লিক করে লিখুন · Enter = নিচের ঘর · Excel / Google Sheet থেকে কপি করে যেকোনো ঘরে পেস্ট করা যায়"><i className="ti ti-row-insert-bottom" aria-hidden="true" /> সারি যোগ</Btn>}
        {editable && selected.length > 0 && <Btn tone="danger" onClick={removeSelected}>{selected.length}টি সারি মুছুন</Btn>}
      </div>
      {findOpen && (
        <div role="search" aria-label="শিটে খুঁজুন" className="flex flex-wrap items-center gap-2 rounded-xl border border-[#C7D7FE] bg-[#F5F8FF] px-2.5 py-2">
          <i className="ti ti-search text-[#2554C7]" aria-hidden="true" />
          <input ref={findRef} autoFocus className={`${CTRL} min-w-[10rem] flex-1`} value={findText} onChange={(e) => setFindText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") { e.preventDefault(); step(e.shiftKey ? -1 : 1); }
              if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeFind(); }
            }}
            placeholder="শিটে কী খুঁজবেন? (Enter = পরের মিল)" aria-label="শিটে খোঁজার লেখা" />
          <select className={CTRL} value={findCol} onChange={(e) => setFindCol(e.target.value)} aria-label="কোন কলামে খুঁজবেন">
            <option value="">সব কলাম</option>
            {cols.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
          </select>
          <span className="min-w-[5rem] text-center text-xs font-bold text-[#344054]" aria-live="polite">
            {findText.trim() ? (matches.length ? `${bn(at + 1)} / ${bn(matches.length)}` : "মিল নেই") : ""}</span>
          <Btn tone="outline" onClick={() => step(-1)} disabled={!matches.length} aria-label="আগের মিল" title="আগের মিল (Shift+Enter)"><i className="ti ti-chevron-up" aria-hidden="true" /></Btn>
          <Btn tone="outline" onClick={() => step(1)} disabled={!matches.length} aria-label="পরের মিল" title="পরের মিল (Enter)"><i className="ti ti-chevron-down" aria-hidden="true" /></Btn>
          <Btn tone="ghost" onClick={closeFind} aria-label="খোঁজা বন্ধ করুন" title="বন্ধ (Esc)"><i className="ti ti-x" aria-hidden="true" /></Btn>
          {limited && more && (
            <p className="w-full text-[11px] text-[#475467]">
              এখন আনা {bn(loaded)}টি সারিতে খুঁজছে (মোট {bn(sheet.rows_total)}টি) ·{" "}
              <button type="button" className="font-bold text-[#1D3FA8] hover:underline" onClick={loadAll} disabled={loadingMore}>
                {loadingMore ? "আনছে…" : "বাকি সারিও আনুন, সবগুলোতে খুঁজুন"}</button>
            </p>
          )}
        </div>
      )}
      {limited && (
        <p className="rounded-lg bg-[#F5F8FF] px-3 py-2 text-xs text-[#344054]" role="status">
          <i className="ti ti-info-circle mr-1 text-[#2554C7]" aria-hidden="true" />
          {sheet.q
            ? <>“{sheet.q}” — {loaded.toLocaleString("bn-BD")}টি মিল দেখাচ্ছে{more ? " (নিচে স্ক্রল করলে আরও আসে)" : ""} · মোট {Number(sheet.rows_total).toLocaleString("bn-BD")}টি সারি</>
            : <>মোট {Number(sheet.rows_total).toLocaleString("bn-BD")}টি সারি — {loaded.toLocaleString("bn-BD")}টি দেখাচ্ছে (নতুনগুলো আগে){more ? "। নিচে স্ক্রল করলে বাকিগুলো আসতে থাকে — সব সারিই দেখা যায়; ওপরের ঘরে খুঁজলে সব সারিতে খোঁজে।" : "। সব সারি দেখানো হয়েছে।"}</>}
          {Object.keys(dirty).length > 0 && <> · আগে বদলগুলো সংরক্ষণ করুন, তারপর খুঁজুন।</>}
        </p>
      )}
      <div ref={table} onScroll={limited ? nearBottom : undefined} className={`relative overflow-auto rounded-xl border border-[#E4E7EC] bg-white ${full ? "min-h-0 flex-1" : "max-h-[78dvh] lg:max-h-none lg:min-h-[16rem] lg:flex-1"}`}>
        {rows.length === 0 ? <Empty icon="ti-table" title="এখনো কোনো সারি নেই">{editable ? "‘সারি যোগ’ চাপুন বা Excel থেকে পেস্ট করুন।" : ""}</Empty> : (
          <table className="w-full border-collapse text-left">
            <thead className="sticky top-0 z-10 bg-[#F9FAFB] text-[11px] font-bold text-[#475467]">
              <tr>
                <th className="w-10 border-b border-r border-[#EAECF0] px-2 py-2"><span className="sr-only">বাছুন</span></th>
                <th className="w-12 border-b border-r border-[#EAECF0] px-2 py-2">#</th>
                {cols.map((c) => <th key={c.key} className="whitespace-nowrap border-b border-r border-[#EAECF0] px-2 py-2">{c.label}{c.required && <span className="text-[#D92D20]"> *</span>}<span className="ml-1 font-normal text-[#98A2B3]">{TYPES.find((t) => t[0] === c.type)?.[1]}</span></th>)}
              </tr>
            </thead>
            <tbody>
              {shown.map((r, ri) => (
                <tr key={r.key} data-row={r.key} className={errors[r.key] ? "bg-[#FEF3F2]" : dirty[r.key] ? "bg-[#FFFAEB]" : ""}>
                  <td className="border-b border-r border-[#EAECF0] px-2 text-center">{editable && <input type="checkbox" className="accent-[#2554C7]" checked={selected.includes(r.key)} onChange={() => setSelected((s) => (s.includes(r.key) ? s.filter((x) => x !== r.key) : [...s, r.key]))} aria-label={`সারি ${ri + 1} বাছুন`} />}</td>
                  <td className="border-b border-r border-[#EAECF0] px-2 text-[11px] text-[#667085]">
                    {r.id ? <button type="button" className="hover:text-[#1D3FA8] hover:underline" onClick={() => onOpenHistory(r.id)} title="এই সারির ইতিহাস">{ri + 1}</button> : <span title="নতুন">+</span>}
                    {errors[r.key] && <span className="sr-only">{errors[r.key]}</span>}
                  </td>
                  {cols.map((c, ci) => (
                    <td key={c.key} data-cell={`${ri}-${ci}`}
                      className={`border-b border-r border-[#EAECF0] p-0 ${wrap ? "align-top" : ""} ${current?.key === `${r.key}|${c.key}` ? "bg-[#FEC84B] ring-2 ring-inset ring-[#DC6803]" : hits.has(`${r.key}|${c.key}`) ? "bg-[#FEF0C7]" : ""}`}>
                      <Cell wrap={wrap} col={c} value={r.data[c.key] ?? ""} readOnly={!editable} invalid={!!errors[r.key]} onChange={(v) => setCell(r.key, c.key, v)} onKeyDown={keyNav(ri, ci)} onPaste={pasteAt(ri, ci)} />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {limited && more && (
          <div className="flex justify-center border-t border-[#EAECF0] p-2">
            <Btn tone="outline" onClick={loadMore} disabled={loadingMore}>
              {loadingMore ? "আনছে…" : `আরও ${Math.min(300, Math.max(0, Number(sheet.rows_total) - loaded)).toLocaleString("bn-BD")}টি সারি দেখুন`}</Btn>
          </div>
        )}
      </div>
      {Object.keys(errors).length > 0 && (
        <ul role="alert" className="space-y-0.5 rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs text-[#B42318]">
          {Object.entries(errors).map(([k, e]) => <li key={k}>সারি {shown.findIndex((r) => r.key === k) + 1 || "?"}: {e}</li>)}
        </ul>
      )}
      {editable && (
        <div className={`sticky bottom-0 flex flex-wrap items-center gap-2 rounded-xl border px-3 py-2 ${changes ? "border-[#FEDF89] bg-[#FFFAEB]" : "border-[#EAECF0] bg-white"}`}>
          <span className="text-xs font-bold text-[#344054]">{changes ? `${changes}টি সারিতে পরিবর্তন — এখনো সংরক্ষণ হয়নি` : "সব সংরক্ষিত"}</span>
          {changes > 0 && <input className={`${CTRL} w-full max-w-xs`} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="কারণ (ঐচ্ছিক)" aria-label="কারণ" />}
          <span className="flex-1" />
          {msg && <span role="status" className="text-xs font-semibold text-[#344054]">{msg}</span>}
          {changes > 0 && <Btn tone="ghost" onClick={() => onSaved(sheet)}>বাতিল</Btn>}
          <Btn onClick={save} disabled={busy || !changes}>{busy ? "সংরক্ষণ হচ্ছে…" : "সংরক্ষণ"}</Btn>
        </div>
      )}
    </div>
  );
}

const LIST_KEY = "kb_sheet_list_open"; // the sheet list folded away or not, on this computer

export default function KnowledgeSheets({ perms }) {
  const [params, setParams] = useSearchParams();
  const [list, setList] = useState(null);
  const [sheet, setSheet] = useState(null);
  const [error, setError] = useState("");
  const [listOpen, setListOpen] = useState(() => { try { return localStorage.getItem(LIST_KEY) !== "0"; } catch { return true; } });
  const [panel, setPanel] = useState(null); // new | columns | import | history | row:<id> | deleted
  const [columns, setColumns] = useState([]);
  const [msg, setMsg] = useState("");
  const [deletedRows, setDeletedRows] = useState(null);
  const [deletedSheets, setDeletedSheets] = useState(null);
  const sid = Number(params.get("sheet")) || null;
  const find = params.get("find") || ""; // opened from the list's search: that text is searched in the sheet
  const selectSheet = (id, text = "") => {
    const n = new URLSearchParams(params);
    if (id) n.set("sheet", id); else n.delete("sheet");
    if (text) n.set("find", text); else n.delete("find");
    setParams(n, { replace: true });
  };
  // SEARCH ABOVE THE LIST (user, 14 Dec 2026, 37 sheets): sheet names at once, and which sheets hold the text in rows
  const [listQ, setListQ] = useState("");
  const [found, setFound] = useState(null);
  useEffect(() => {
    const q = listQ.trim();
    if (q.length < 2) { setFound(null); return undefined; }
    const t = setTimeout(() => {
      setFound({ q, items: null });
      kbFindInSheets(q).then(({ data }) => setFound({ q, items: data.items, rows: data.rows })).catch(() => setFound(null));
    }, 450);
    return () => clearTimeout(t);
  }, [listQ]);
  const shownList = useMemo(() => {
    const q = listQ.trim().toLowerCase();
    if (!list || !q) return list;
    return list.filter((s) => `${s.name} ${s.slug} ${s.category || ""} ${s.description || ""}`.toLowerCase().includes(q));
  }, [list, listQ]);

  const loadList = useCallback(() => kbSheets().then(({ data }) => setList(data.items)).catch((err) => setError(errText(err))), []);
  // a big sheet (the website library, 25,000 rows) comes a page at a time; its search box asks the server
  const loadSheet = useCallback((q = find) => { if (sid) kbSheet(sid, false, q).then(({ data }) => setSheet(data)).catch((err) => setError(errText(err))); else setSheet(null); }, [sid, find]);
  useEffect(() => { loadList(); }, [loadList]);
  useEffect(() => { loadSheet(); }, [loadSheet]);
  useEffect(() => { if (!sid && list?.length) selectSheet(list[0].id); }, [list, sid]); // eslint-disable-line react-hooks/exhaustive-deps

  async function act(fn, done) { setMsg(""); setError(""); try { await fn(); setMsg(done); loadSheet(); loadList(); } catch (err) { setError(errText(err)); } }
  function toggleList() {
    setListOpen((v) => { try { localStorage.setItem(LIST_KEY, v ? "0" : "1"); } catch { /* private mode */ } return !v; });
  }
  async function download(format) {
    const { data, headers } = await kbSheetExport(sheet.id, format);
    const name = /filename="([^"]+)"/.exec(headers["content-disposition"] || "")?.[1] || `sheet.${format}`;
    const url = URL.createObjectURL(data);
    Object.assign(document.createElement("a"), { href: url, download: name }).click();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  }

  return (
    <div className="flex flex-col gap-4 lg:h-full lg:min-h-[30rem] lg:flex-row">
      <aside className={`shrink-0 lg:flex lg:min-h-0 lg:w-60 lg:flex-col ${listOpen ? "" : "lg:hidden"}`} aria-label="শিটের তালিকা">
        {perms.edit && <Btn className="mb-2 w-full" onClick={() => setPanel("new")}><i className="ti ti-table-plus" aria-hidden="true" /> নতুন শিট</Btn>}
        <div className="relative mb-2" role="search" aria-label="শিট খুঁজুন">
          <i className="ti ti-search pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-[#98A2B3]" aria-hidden="true" />
          <input type="search" className={`${CTRL} w-full pl-8`} value={listQ} onChange={(e) => setListQ(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Escape") setListQ(""); }}
            placeholder="শিট বা শিটের লেখা খুঁজুন" aria-label="শিটের নাম বা শিটের ভেতরের লেখা খুঁজুন" />
        </div>
        {found && (
          <div className="mb-2 rounded-lg border border-[#EAECF0] bg-[#F9FAFB] p-2" aria-live="polite">
            <p className="px-1 pb-1 text-[11px] font-bold text-[#475467]">
              {found.items === null ? "শিটের ভেতরে খুঁজছে…"
                : found.items.length ? `“${found.q}” আছে ${bn(found.items.length)}টি শিটে (${bn(found.rows)}টি সারি)`
                  : `“${found.q}” কোনো শিটের লেখায় নেই`}</p>
            {found.items?.length > 0 && (
              <ul className="max-h-60 space-y-0.5 overflow-y-auto">
                {found.items.map((x) => (
                  <li key={x.id}>
                    <button type="button" onClick={() => selectSheet(x.id, found.q)} title="শিটটি খুলে এই লেখা খুঁজুন"
                      className={`flex w-full items-center gap-2 rounded-md px-2 py-1 text-left text-xs hover:bg-white ${x.id === sid && find === found.q ? "bg-white font-bold text-[#1D3FA8]" : "text-[#344054]"}`}>
                      <span className="min-w-0 flex-1 truncate">{x.name}</span>
                      <span className="shrink-0 rounded-full bg-[#FEF0C7] px-1.5 text-[10px] font-bold text-[#93370D]">{bn(x.rows)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
        {!list ? <Loading /> : list.length === 0 ? <p className="rounded-lg border border-dashed border-[#D0D5DD] p-3 text-xs text-[#667085]">এখনো কোনো শিট নেই।</p> : shownList.length === 0 ? <p className="px-1 text-xs text-[#667085]">এই নামে কোনো শিট নেই</p> : (
          <ul className="flex gap-1 overflow-x-auto lg:min-h-0 lg:flex-1 lg:flex-col lg:overflow-y-auto">
            {shownList.map((s) => (
              <li key={s.id} className="shrink-0">
                <button type="button" onClick={() => selectSheet(s.id)} aria-current={s.id === sid ? "true" : undefined}
                  className={`w-full rounded-lg px-3 py-2 text-left ${s.id === sid ? "bg-[#EEF4FF] text-[#1D3FA8]" : "hover:bg-[#F2F4F7]"}`}>
                  <span className="flex items-center gap-1">
                    <span className="truncate text-sm font-bold">{s.name}</span>
                    {s.permanent && (
                      <span title="বিল্ট-ইন স্থায়ী শিট: সবসময় থাকবে, মোছা বা বন্ধ করা যায় না (সারি সম্পাদনা করা যায়)"
                        className="shrink-0 rounded-full bg-[#ECFDF3] px-1.5 py-0.5 text-[10px] font-bold text-[#067647]">
                        <i className="ti ti-lock mr-0.5" aria-hidden="true" />স্থায়ী
                      </span>
                    )}
                  </span>
                  <span className="block text-[11px] text-[#667085]">{s.rows}টি সারি · {s.columns.length}টি কলাম{!s.enabled && " · AI বন্ধ"}{s.flags.includes("review_overdue") && " · যাচাই বাকি"}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
        {perms.edit && (
          <div className="mt-3 shrink-0">
            <button type="button" className="text-[11px] font-semibold text-[#475467] hover:underline"
              onClick={() => (deletedSheets ? setDeletedSheets(null) : kbSheets(true).then(({ data }) => setDeletedSheets(data.items)))}>
              {deletedSheets ? "মোছা শিট লুকান" : "মোছা শিট দেখুন"}</button>
            {deletedSheets && (deletedSheets.length === 0 ? <p className="mt-1 text-[11px] text-[#98A2B3]">কোনো মোছা শিট নেই</p> : (
              <ul className="mt-1 space-y-1">{deletedSheets.map((s) => (
                <li key={s.id} className="flex items-center gap-2 text-xs"><span className="min-w-0 flex-1 truncate">{s.name}</span>
                  <Btn tone="outline" onClick={() => act(async () => { await kbRestoreSheet(s.id); setDeletedSheets((d) => d.filter((x) => x.id !== s.id)); selectSheet(s.id); }, "শিট ফিরিয়ে আনা হলো")}>ফেরান</Btn></li>
              ))}</ul>
            ))}
          </div>
        )}
      </aside>
      <section className="flex min-w-0 flex-1 flex-col gap-3 lg:min-h-0" aria-label="শিট">
        <ErrorBox>{error}</ErrorBox>
        {!sheet ? (list?.length ? <Loading /> : null) : (
          <>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-[#EAECF0] pb-3">
              <Btn tone="outline" className="hidden lg:inline-flex" onClick={toggleList} aria-expanded={listOpen}
                aria-label={listOpen ? "শিটের তালিকা লুকান" : "শিটের তালিকা দেখান"} title={listOpen ? "শিটের তালিকা লুকান — শিট পুরো চওড়ায় দেখুন" : "শিটের তালিকা দেখান"}>
                <i className={`ti ${listOpen ? "ti-layout-sidebar-left-collapse" : "ti-layout-sidebar-left-expand"}`} aria-hidden="true" />{!listOpen && " শিটের তালিকা"}</Btn>
              <div className="min-w-0 flex-1">
                <h2 className="flex flex-wrap items-center gap-2 text-sm font-bold text-[#101828]" title={sheet.description || undefined}>
                  <span className="truncate">{sheet.name}</span>
                  <Pill tone={sheet.enabled ? "green" : "gray"}>{sheet.enabled ? "AI ব্যবহার করবে" : "AI বন্ধ"}</Pill>
                  {sheet.flags.includes("review_overdue") && <Pill tone="amber">যাচাই বাকি</Pill>}
                </h2>
                <p className="mt-0.5 truncate text-[11px] text-[#667085]">
                  <span className="font-mono">{sheet.slug}</span> · v{sheet.version} · শেষ যাচাই {when(sheet.reviewed_at)} · শেষ বদল {when(sheet.updated_at)}
                </p>
              </div>
              <div className="flex flex-shrink-0 flex-wrap items-center gap-1.5">
                {perms.edit && <Btn tone="outline" onClick={() => { setColumns(sheet.columns); setPanel("columns"); }}><i className="ti ti-columns" aria-hidden="true" /> কলাম</Btn>}
                {perms.edit && <Btn tone="outline" onClick={() => setPanel("import")}><i className="ti ti-file-import" aria-hidden="true" /> ইমপোর্ট</Btn>}
                <Btn tone="outline" onClick={() => setPanel("history")}><i className="ti ti-history" aria-hidden="true" /> ইতিহাস</Btn>
                <MoreMenu items={[
                  { label: "XLSX ডাউনলোড", icon: "ti-download", onClick: () => download("xlsx") },
                  { label: "CSV ডাউনলোড", icon: "ti-download", onClick: () => download("csv") },
                  perms.edit && { label: "যাচাই করা হলো", icon: "ti-circle-check", onClick: () => act(() => kbReviewSheet(sheet.id), "যাচাই করা হলো") },
                  perms.edit && { label: "মোছা সারি", icon: "ti-trash-off", onClick: () => kbSheet(sheet.id, true).then(({ data }) => { setDeletedRows(data.row_items); setPanel("deleted"); }) },
                  perms.edit && !sheet.permanent && sheet.slug !== "programs" && { label: "শিট মুছুন", icon: "ti-trash", danger: true, onClick: () => { const r = window.prompt("কেন শিটটি মুছছেন? (পরে ফিরিয়ে আনা যাবে)"); if (r !== null) act(async () => { await kbDeleteSheet(sheet.id, r); selectSheet(null); }, "শিট মুছে ফেলা হলো"); } },
                ]} />
              </div>
            </div>
            {msg && <p role="status" className="text-xs font-semibold text-[#067647]">{msg}</p>}
            {sheet.slug === "programs" && <ProgramBanner canEdit={perms.edit} onSynced={() => { loadSheet(); loadList(); }} />}
            <Grid key={`${sheet.id}|${find}`} initialFind={find} sheet={sheet} perms={perms} onSaved={(s) => { setSheet({ ...s }); loadList(); }} onOpenHistory={(rid) => setPanel(`row:${rid}`)} onSearch={loadSheet} />
          </>
        )}
      </section>
      {panel === "new" && <NewSheet onClose={() => setPanel(null)} onCreated={(id, preview) => { loadList(); selectSheet(id); setPanel(preview ? { importPreview: preview } : null); }} />}
      {panel?.importPreview && sheet && <ImportPanel sheet={sheet} initial={panel.importPreview} onClose={() => setPanel(null)} onDone={(m) => { setPanel(null); setMsg(m); loadSheet(); loadList(); }} />}
      {panel === "import" && <ImportPanel sheet={sheet} onClose={() => setPanel(null)} onDone={(m) => { setPanel(null); setMsg(m); loadSheet(); loadList(); }} />}
      {panel === "columns" && (
        <Drawer title="কলাম ও শিটের তথ্য" onClose={() => setPanel(null)} wide footer={<Btn onClick={() => act(async () => { await kbUpdateSheet(sheet.id, { columns: columns.filter((c) => c.label.trim()), name: sheet.name, description: sheet.description, enabled: sheet.enabled }); setPanel(null); }, "কলাম সংরক্ষিত")}>সংরক্ষণ</Btn>}>
          <div className="space-y-3">
            <ErrorBox>{error}</ErrorBox>
            <label className="block"><span className={LABEL}>নাম</span><input className={INPUT} value={sheet.name} onChange={(e) => setSheet({ ...sheet, name: e.target.value })} /></label>
            <label className="block"><span className={LABEL}>এতে কী আছে (AI এটা পড়ে)</span><textarea className={`${INPUT} min-h-16`} value={sheet.description} onChange={(e) => setSheet({ ...sheet, description: e.target.value })} /></label>
            {sheet.permanent ? (
              <>
                {sheet.slug === "programs" ? (
                  <div>
                    <ColumnEditor columns={columns} onChange={setColumns} titleOnly />
                  </div>
                ) : (
                  <p className="rounded-lg bg-[#ECFDF3] px-3 py-2 text-xs text-[#067647]">
                    <i className="ti ti-lock mr-1" aria-hidden="true" />বিল্ট-ইন স্থায়ী শিট: AI সবসময় এটি ব্যবহার করে। শিট মোছা, বন্ধ করা বা কলাম বদলানো যায় না — সারির তথ্য সম্পাদনা করা যায়।
                  </p>
                )}
              </>
            ) : (
              <>
                <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="accent-[#2554C7]" checked={sheet.enabled} onChange={(e) => setSheet({ ...sheet, enabled: e.target.checked })} /> AI এই শিট ব্যবহার করবে</label>
                <ColumnEditor columns={columns} onChange={setColumns} />
              </>
            )}
          </div>
        </Drawer>
      )}
      {panel === "history" && sheet && <HistoryPanel title={`ইতিহাস — ${sheet.name}`} load={() => kbSheetHistory(sheet.id)} rollback={kbRollbackRow} canRollback={perms.approve} onClose={() => setPanel(null)} onChanged={loadSheet} />}
      {typeof panel === "string" && panel.startsWith("row:") && <HistoryPanel title={`সারি #${panel.slice(4)} — ইতিহাস`} load={() => kbRowHistory(Number(panel.slice(4)))} rollback={kbRollbackRow} canRollback={perms.approve} onClose={() => setPanel(null)} onChanged={loadSheet} />}
      {panel === "deleted" && (
        <Drawer title="মুছে ফেলা সারি" onClose={() => setPanel(null)} wide>
          {!deletedRows?.length ? <Empty icon="ti-trash-off" title="কোনো মোছা সারি নেই" /> : (
            <ul className="divide-y divide-[#F2F4F7] text-xs">
              {deletedRows.map((r) => (
                <li key={r.id} className="flex items-center gap-2 py-2"><span className="min-w-0 flex-1 truncate">{Object.values(r.data).filter(Boolean).join(" · ")}</span>
                  <Btn tone="outline" onClick={() => act(async () => { await kbRestoreRow(r.id); setDeletedRows((d) => d.filter((x) => x.id !== r.id)); }, "সারি ফিরিয়ে আনা হলো")}>ফেরান</Btn></li>
              ))}
            </ul>
          )}
        </Drawer>
      )}
    </div>
  );
}



/** A "আরও" button with a small menu of the less used actions (falsy items are skipped). */
function MoreMenu({ items }) {
  const list = items.filter(Boolean);
  if (!list.length) return null;
  return (
    <details className="relative">
      <summary className="inline-flex h-8 cursor-pointer list-none items-center gap-1 rounded-lg border border-[#D0D5DD] bg-white px-2.5 text-xs font-bold text-[#344054] hover:border-[#84ADFF] hover:bg-[#F5F8FF] [&::-webkit-details-marker]:hidden" aria-label="আরও কাজ">
        <i className="ti ti-dots" aria-hidden="true" />আরও
      </summary>
      <ul className="absolute right-0 z-20 mt-1 w-44 overflow-hidden rounded-lg border border-[#EAECF0] bg-white py-1 shadow-lg">
        {list.map((it) => (
          <li key={it.label}>
            <button type="button" onClick={(e) => { e.currentTarget.closest("details").open = false; it.onClick(); }}
              className={`flex w-full items-center gap-2 px-3 py-1.5 text-left text-xs font-semibold hover:bg-[#F9FAFB] ${it.danger ? "text-[#B42318]" : "text-[#344054]"}`}>
              <i className={`ti ${it.icon}`} aria-hidden="true" />{it.label}
            </button>
          </li>
        ))}
      </ul>
    </details>
  );
}

/** The permanent program list: where it comes from, when it last updated, update now, and who is waiting. */
function ProgramBanner({ canEdit, onSynced }) {
  const [st, setSt] = useState(null);
  const [busy, setBusy] = useState("");
  const [note, setNote] = useState("");
  const [url, setUrl] = useState("");
  const [waiters, setWaiters] = useState(null);
  const load = useCallback(() => kbPrograms().then(({ data }) => { setSt(data); setUrl(data.source); }).catch(() => {}), []);
  useEffect(() => { load(); }, [load]);
  if (!st) return null;
  async function sync() {
    setBusy("sync"); setNote("");
    try {
      const { data } = await kbProgramsSync();
      setNote(`${data.programs}টি প্রোগ্রাম আনা হলো — নতুন ${data.new}, বাদ ${data.removed}${data.waiters_told ? `, অপেক্ষায় থাকা ${data.waiters_told} জনকে জানানো হলো` : ""}`);
      load(); onSynced();
    } catch (err) { setNote(errText(err)); } finally { setBusy(""); }
  }
  async function saveUrl() {
    setBusy("url");
    try { await kbProgramsSource(url.trim()); setNote("উৎস বদলানো হলো, এখন আপডেট করুন"); load(); } catch (err) { setNote(errText(err)); } finally { setBusy(""); }
  }
  const showWaiters = () => kbProgramsWaitlist(true).then(({ data }) => setWaiters(data.items)).catch(() => setWaiters([]));
  return (
    <div className="space-y-2 rounded-xl border border-[#C7D7FE] bg-[#F5F8FF] px-3 py-2.5 text-xs text-[#17368F]">
      <div className="flex flex-wrap items-center gap-2">
        <i className="ti ti-refresh-dot text-base" aria-hidden="true" />
        <span className="min-w-0 flex-1" title="নতুন প্রোগ্রাম আসে, শেষ হওয়া প্রোগ্রাম বাদ যায়; হাতে বদলালে পরের আপডেটে আবার উৎসের মতো হয়ে যাবে।">
          <b>প্রতি ৬ ঘণ্টায় নিজে আপডেট হয়</b> · শেষ: {when(st.updated_at)}
        </span>
        <Btn tone="outline" onClick={showWaiters}><i className="ti ti-bell" aria-hidden="true" /> অপেক্ষার তালিকা ({st.waiting})</Btn>
        {canEdit && <Btn onClick={sync} disabled={!!busy}><i className={`ti ${busy === "sync" ? "ti-loader-2 animate-spin" : "ti-refresh"}`} aria-hidden="true" /> এখনই আপডেট</Btn>}
      </div>
      {canEdit && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-semibold">উৎস:</span>
          <input className={`${INPUT} h-8 min-w-[16rem] flex-1 py-1 text-xs`} value={url} onChange={(e) => setUrl(e.target.value)} aria-label="প্রোগ্রামের উৎস" />
          {url.trim() !== st.source && <Btn tone="outline" onClick={saveUrl} disabled={!!busy}>উৎস সেভ</Btn>}
        </div>
      )}
      {note && <p role="status" className="font-semibold">{note}</p>}
      {waiters && (
        <Drawer title="প্রোগ্রামের অপেক্ষার তালিকা" onClose={() => setWaiters(null)}>
          <p className="mb-3 text-xs text-[#667085]">মিলে যায় এমন প্রোগ্রাম এলে AI বা টিম জানাবে।</p>
          {waiters.length === 0 ? <Empty icon="ti-bell-off" title="কেউ অপেক্ষায় নেই" /> : (
            <ul className="divide-y divide-[#F2F4F7] text-sm">
              {waiters.map((w) => (
                <li key={w.id} className="flex items-start gap-2 py-2">
                  <div className="min-w-0 flex-1">
                    <p className="font-semibold text-[#101828]">{w.name || "অতিথি"} {w.district && <span className="font-normal text-[#667085]">· {w.district}</span>} {w.when && <span className="font-normal text-[#667085]">· {w.when}</span>}</p>
                    <p className="text-xs text-[#667085]">{w.note}</p>
                    {w.notified_at
                      ? <p className="text-xs text-[#067647]">জানানো হয়েছে ({w.sent_in_chat ? "চ্যাটে" : "টিমকে"}): {w.notified_program}</p>
                      : <p className="text-xs text-[#B54708]">অপেক্ষায় (যোগ হয়েছে {when(w.created_at)})</p>}
                  </div>
                  {canEdit && <button type="button" className="text-xs text-[#D92D20] hover:underline" onClick={async () => { await kbProgramsWaiterDelete(w.id); showWaiters(); load(); }}>সরান</button>}
                </li>
              ))}
            </ul>
          )}
        </Drawer>
      )}
    </div>
  );
}
