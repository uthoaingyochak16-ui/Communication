import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  kbApproveItem, kbBulk, kbCreateItem, kbDeleteItem, kbDeleteView, kbFacets, kbItem, kbItemHistory, kbItems, kbReindexItem,
  kbRestoreItem, kbReviewItem, kbRollbackItem, kbSaveView, kbUpdateItem, kbViews,
} from "../../../api/knowledge.js";
import {
  ACTION, Btn, CLASS_LABEL, Diff, Drawer, Empty, ErrorBox, FLAG, INPUT, LABEL, Loading, Pill, STATUS, day, errText, when, CTRL } from "./kbUi.jsx";

// AI এজেন্ট → নলেজ বেস → প্রশ্নোত্তর ও তথ্য: static + slow-changing knowledge, with filters, saved views,
// bulk actions, a detail drawer (edit / history / rollback) and side-by-side compare.
const PAGE = 50;
const FILTER_KEYS = ["q", "data_class", "category", "status", "flag", "sort", "tag"];
const FLAG_OPTIONS = [["", "সব"], ["review_overdue", "যাচাই বাকি"], ["never_reviewed", "কখনো যাচাই হয়নি"], ["expired", "মেয়াদ শেষ"],
  ["not_yet", "এখনো শুরু হয়নি"], ["pending", "অনুমোদন বাকি"], ["conflicts", "পরস্পরবিরোধী"], ["duplicates", "একই প্রশ্ন দুবার"],
  ["disabled", "AI ব্যবহার করছে না"], ["index_failed", "ইনডেক্স ব্যর্থ"]];

function Badges({ item }) {
  const [label, tone] = STATUS[item.status] || STATUS.active;
  return (
    <div className="flex flex-wrap gap-1">
      <Pill tone={item.data_class === "slow" ? "purple" : "gray"}>{CLASS_LABEL[item.data_class]}</Pill>
      {item.status !== "active" && <Pill tone={tone}>{label}</Pill>}
      {!item.enabled && <Pill tone="gray">AI বন্ধ</Pill>}
      {item.flags.filter((f) => f !== "never_reviewed" && f !== "pending" && f !== "deleted").map((f) => (
        <Pill key={f} tone={FLAG[f]?.[1]} title={FLAG[f]?.[2]}>{FLAG[f]?.[0] || f}</Pill>
      ))}
      {item.pending_change && <Pill tone="amber">পরিবর্তন অনুমোদন বাকি</Pill>}
      <Pill tone={item.index_status === "indexed" ? "green" : item.index_status === "failed" ? "red" : "amber"}
        title="AI-এর খোঁজার তালিকায় আছে কি না">{item.index_status === "indexed" ? "ইনডেক্সড" : item.index_status === "failed" ? "ইনডেক্স ব্যর্থ" : "ইনডেক্স বাকি"}</Pill>
    </div>
  );
}

const EMPTY_FORM = { question: "", answer: "", keywords: "", category: "", data_class: "static", enabled: true, valid_from: "", valid_to: "", review_due: "", owner_id: "", tags: "", reason: "" };

function ItemForm({ value, onChange, facets, isStatic, needsReason }) {
  const set = (k) => (e) => onChange({ ...value, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const vars = useMemo(() => [...new Set([...(value.answer || "").matchAll(/\{\{\s*([a-z0-9_]+)\s*\}\}/g)].map((m) => m[1]))], [value.answer]);
  return (
    <div className="space-y-3">
      <label className="block"><span className={LABEL}>প্রশ্ন <span className="text-[#D92D20]">*</span></span>
        <textarea className={`${INPUT} min-h-16`} value={value.question} onChange={set("question")} required minLength={2} placeholder="অতিথি যেভাবে জিজ্ঞেস করেন" /></label>
      <label className="block"><span className={LABEL}>উত্তর <span className="text-[#D92D20]">*</span></span>
        <textarea className={`${INPUT} min-h-32`} value={value.answer} onChange={set("answer")} required placeholder="যেমন: এখন {{seats_left}} আসন খালি আছে।" />
        <span className="mt-1 block text-[11px] text-[#667085]">ঘন ঘন বদলায় এমন মান লিখবেন না — {"{{কী}}"} দিয়ে ভেরিয়েবল ব্যবহার করুন।{vars.length > 0 && <> এই উত্তরে: <b>{vars.join(", ")}</b></>}</span></label>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block"><span className={LABEL}>ধরন</span>
          <select className={INPUT} value={value.data_class} onChange={set("data_class")}>
            <option value="static">স্থির — প্রায় কখনো বদলায় না</option><option value="slow">মাঝে মাঝে বদলায় — সপ্তাহ / মাসে</option>
          </select></label>
        <label className="block"><span className={LABEL}>বিভাগ</span>
          <input className={INPUT} list="kb-categories" value={value.category} onChange={set("category")} maxLength={60} />
          <datalist id="kb-categories">{facets?.categories?.map((c) => <option key={c.name} value={c.name} />)}</datalist></label>
        {value.data_class === "slow" && <>
          <label className="block"><span className={LABEL}>যে তারিখ থেকে ঠিক</span><input type="date" className={INPUT} value={value.valid_from} onChange={set("valid_from")} /></label>
          <label className="block"><span className={LABEL}>যে তারিখ পর্যন্ত ঠিক</span><input type="date" className={INPUT} value={value.valid_to} onChange={set("valid_to")} /></label>
        </>}
        <label className="block"><span className={LABEL}>আবার যাচাইয়ের তারিখ</span><input type="date" className={INPUT} value={value.review_due} onChange={set("review_due")} /></label>
        <label className="block"><span className={LABEL}>দায়িত্বে</span>
          <select className={INPUT} value={value.owner_id || ""} onChange={set("owner_id")}><option value="">—</option>{facets?.users?.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}</select></label>
        <label className="block sm:col-span-2"><span className={LABEL}>অতিথিরা আর যেভাবে জিজ্ঞেস করেন (/ দিয়ে আলাদা)</span><input className={INPUT} value={value.keywords} onChange={set("keywords")} maxLength={500} /></label>
        <label className="block sm:col-span-2"><span className={LABEL}>ট্যাগ (কমা দিয়ে)</span><input className={INPUT} value={value.tags} onChange={set("tags")} /></label>
      </div>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="h-4 w-4 accent-[#2554C7]" checked={value.enabled} onChange={set("enabled")} /> AI এটা ব্যবহার করবে</label>
      <label className="block"><span className={LABEL}>কারণ {needsReason && <span className="text-[#D92D20]">*</span>}</span>
        <input className={INPUT} value={value.reason} onChange={set("reason")} maxLength={1000} placeholder={isStatic ? "স্থির তথ্য বদলাতে কারণ লাগে" : "ঐচ্ছিক"} /></label>
    </div>
  );
}

const toForm = (it) => ({ ...EMPTY_FORM, ...it, valid_from: it.valid_from?.slice(0, 10) || "", valid_to: it.valid_to?.slice(0, 10) || "",
  review_due: it.review_due || "", owner_id: it.owner_id || "", tags: (it.tags || []).join(", "), reason: "" });
const toPayload = (f) => ({ ...f, tags: f.tags.split(",").map((t) => t.trim()).filter(Boolean), valid_from: f.valid_from || null,
  valid_to: f.valid_to || null, review_due: f.review_due || null, owner_id: f.owner_id || null });

function ItemDrawer({ id, perms, facets, onClose, onChanged }) {
  const [item, setItem] = useState(null);
  const [form, setForm] = useState(null);
  const [tab, setTab] = useState("info");
  const [history, setHistory] = useState(null);
  const [open, setOpen] = useState(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const isNew = id === "new";

  const load = useCallback(async () => {
    if (isNew) { setItem(null); setForm({ ...EMPTY_FORM }); return; }
    setItem((current) => (current && current.id === id ? current : null));
    try {
      const { data } = await kbItem(id);
      setItem(data);
      setForm(toForm(data));
    } catch (err) { setError(errText(err)); }
  }, [id, isNew]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { if (tab === "history" && !isNew) kbItemHistory(id).then(({ data }) => setHistory(data)).catch((err) => setError(errText(err))); }, [tab, id, isNew, item?.version]);

  async function run(name, fn, message) {
    setBusy(name); setError(""); setNote("");
    try { await fn(); setNote(message); await load(); onChanged(); } catch (err) { setError(errText(err)); } finally { setBusy(""); }
  }
  async function save() {
    if (!form.question.trim() || form.question.trim().length < 2 || !form.answer.trim()) { setError("প্রশ্ন ও উত্তর দুটোই লিখুন"); return; }
    setBusy("save"); setError(""); setNote("");
    try {
      if (isNew) {
        const { data } = await kbCreateItem(toPayload(form));
        setNote(data.status === "pending" ? "সংরক্ষিত — অনুমোদনের পর AI ব্যবহার করবে" : "সংরক্ষিত");
        onChanged(data.id);
      } else {
        const { data } = await kbUpdateItem(id, toPayload(form));
        setNote(data.outcome === "proposed" ? "পরিবর্তনটি অনুমোদনের জন্য পাঠানো হলো — অনুমোদনের আগে AI আগের উত্তরই দেবে"
          : data.outcome === "unchanged" ? "কিছু বদলায়নি" : `সংরক্ষিত — ভার্সন ${data.version}`);
        await load(); onChanged();
      }
    } catch (err) { setError(errText(err)); } finally { setBusy(""); }
  }

  // also while a just-created entry (new id) loads: nothing below may read a record that is not there yet
  if (!form || (!isNew && !item)) return <Drawer title="তথ্য" onClose={onClose}>{error ? <ErrorBox onRetry={load}>{error}</ErrorBox> : <Loading />}</Drawer>;
  const deleted = Boolean(item?.deleted_at);
  const pendingApproval = item && (item.status === "pending" || item.pending_change);
  const isStatic = form.data_class === "static" && item?.status === "active";

  const footer = (
    <>
      {!deleted && perms.edit && tab === "info" && <Btn onClick={save} disabled={!!busy}>{busy === "save" ? "সংরক্ষণ হচ্ছে…" : isNew ? "সংরক্ষণ" : "পরিবর্তন সংরক্ষণ"}</Btn>}
      {item && !deleted && perms.edit && <Btn tone="outline" disabled={!!busy} onClick={() => run("review", () => kbReviewItem(id), "যাচাই হিসেবে চিহ্নিত")}>যাচাই করা হলো</Btn>}
      {item && item.index_status !== "indexed" && perms.edit && <Btn tone="outline" disabled={!!busy} onClick={() => run("reindex", () => kbReindexItem(id), "আবার ইনডেক্স করা হলো")}>আবার ইনডেক্স</Btn>}
      <span className="flex-1" />
      {item && !deleted && perms.edit && <Btn tone="danger" disabled={!!busy} onClick={() => {
        const reason = window.prompt("কেন মুছছেন? (পরে ফিরিয়ে আনা যাবে)");
        if (reason !== null) run("delete", () => kbDeleteItem(id, reason), "মুছে ফেলা হলো — 'মুছে ফেলা' তালিকা থেকে ফেরানো যায়");
      }}>মুছুন</Btn>}
      {deleted && perms.edit && <Btn disabled={!!busy} onClick={() => run("restore", () => kbRestoreItem(id), "ফিরিয়ে আনা হলো")}>ফিরিয়ে আনুন</Btn>}
    </>
  );

  return (
    <Drawer title={isNew ? "নতুন তথ্য" : `#${item.id} · ভার্সন ${item.version}`} onClose={onClose} footer={footer} wide>
      {!isNew && (
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <Badges item={item} />
          <span className="text-[11px] text-[#667085]">শেষ বদল {when(item.updated_at)}{item.updated_by_name && ` · ${item.updated_by_name}`} · AI ব্যবহার করেছে {item.hit_count} বার</span>
        </div>
      )}
      {pendingApproval && (
        <div className="mb-3 rounded-lg border border-[#FEDF89] bg-[#FFFAEB] p-3 text-xs text-[#93370D]">
          <b>অনুমোদনের অপেক্ষায়।</b> {item.pending_change ? <>প্রস্তাবিত পরিবর্তন — কারণ: {item.pending_change.reason || "—"}</> : "নতুন তথ্য — অনুমোদনের পর AI ব্যবহার করবে।"}
          {item.pending_change && <div className="mt-2"><Diff before={item} after={{ ...item, ...item.pending_change.data }} fields={Object.keys(item.pending_change.data)} /></div>}
          {perms.approve && (
            <div className="mt-2 flex gap-2">
              <Btn disabled={!!busy} onClick={() => run("approve", () => kbApproveItem(id, true), "অনুমোদিত")}>অনুমোদন দিন</Btn>
              <Btn tone="danger" disabled={!!busy} onClick={() => run("reject", () => kbApproveItem(id, false), "বাতিল করা হলো")}>বাতিল</Btn>
            </div>
          )}
        </div>
      )}
      {!isNew && (
        <div className="mb-3 inline-flex rounded-lg bg-[#F2F4F7] p-0.5" role="tablist">
          {[["info", "তথ্য"], ["history", "ইতিহাস ও ভার্সন"]].map(([k, l]) => (
            <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
              className={`rounded-md px-3 py-1.5 text-xs font-bold ${tab === k ? "bg-white text-[#1D3FA8] shadow-sm" : "text-[#475467]"}`}>{l}</button>
          ))}
        </div>
      )}
      <div className="mb-3 space-y-2"><ErrorBox>{error}</ErrorBox>{note && <p role="status" className="rounded-lg bg-[#ECFDF3] px-3 py-2 text-xs font-semibold text-[#067647]">{note}</p>}</div>
      {tab === "info" ? (
        perms.edit && !deleted
          ? <ItemForm value={form} onChange={setForm} facets={facets} isStatic={isStatic} needsReason={isStatic} />
          : <div className="space-y-2 text-sm"><p className="font-bold text-[#101828]">{item.question}</p><p className="whitespace-pre-wrap text-[#344054]">{item.answer}</p></div>
      ) : !history ? <Loading /> : (
        <ol className="space-y-2">
          {history.map((h) => {
            const [label, tone] = ACTION[h.action] || [h.action, "gray"];
            return (
              <li key={h.id} className="rounded-lg border border-[#EAECF0]">
                <button type="button" onClick={() => setOpen(open === h.id ? null : h.id)} aria-expanded={open === h.id}
                  className="flex w-full flex-wrap items-center gap-2 px-3 py-2 text-left">
                  <Pill tone={tone}>{label}</Pill><span className="text-xs font-bold text-[#101828]">ভার্সন {h.version}</span>
                  <span className="text-[11px] text-[#667085]">{when(h.at)} · {h.user_name}{h.source !== "ui" && ` · ${h.source}`}</span>
                  {h.reason && <span className="w-full text-[11px] text-[#475467]">কারণ: {h.reason}</span>}
                </button>
                {open === h.id && (
                  <div className="border-t border-[#EAECF0] p-3">
                    <Diff before={h.before} after={h.after} />
                    {perms.approve && h.after && h.version !== item.version && h.action !== "propose" && (
                      <Btn tone="outline" className="mt-2" disabled={!!busy} onClick={() => {
                        if (window.confirm(`ভার্সন ${h.version}-এর লেখা আবার চালু করবেন? (নতুন ভার্সন হিসেবে, ইতিহাস মুছবে না)`)) {
                          run("rollback", () => kbRollbackItem(id, h.version), `ভার্সন ${h.version}-এ ফেরানো হলো`);
                        }
                      }}>এই ভার্সনে ফেরান</Btn>
                    )}
                  </div>
                )}
              </li>
            );
          })}
        </ol>
      )}
    </Drawer>
  );
}

function Compare({ ids, onClose }) {
  const [rows, setRows] = useState(null);
  useEffect(() => { Promise.all(ids.map((i) => kbItem(i).then((r) => r.data))).then(setRows).catch(() => setRows([])); }, [ids]);
  return (
    <Drawer title="পাশাপাশি তুলনা" onClose={onClose} wide>
      {!rows ? <Loading /> : rows.length < 2 ? <ErrorBox>লোড হয়নি</ErrorBox> : (
        <>
          <div className="mb-3 grid gap-2 text-xs sm:grid-cols-2">
            {rows.map((r) => <div key={r.id} className="rounded-lg bg-[#F9FAFB] p-2"><b>#{r.id}</b> · ভার্সন {r.version} · {CLASS_LABEL[r.data_class]} · {r.category || "—"}</div>)}
          </div>
          <Diff before={rows[0]} after={rows[1]} fields={["question", "answer", "keywords", "category", "data_class", "status", "enabled", "valid_from", "valid_to", "review_due", "tags"]} />
        </>
      )}
    </Drawer>
  );
}

export default function KnowledgeItems({ perms }) {
  const [params, setParams] = useSearchParams();
  const filters = useMemo(() => Object.fromEntries(FILTER_KEYS.map((k) => [k, params.get(k) || ""])), [params]);
  const deleted = params.get("deleted") === "1";
  const [q, setQ] = useState(filters.q);
  const [data, setData] = useState(null);
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState("");
  const [facets, setFacets] = useState(null);
  const [views, setViews] = useState([]);
  const [more, setMore] = useState(false);
  const [selected, setSelected] = useState([]);
  const [drawer, setDrawer] = useState(params.get("open") || null);
  const [compare, setCompare] = useState(null);
  const [bulkMsg, setBulkMsg] = useState("");
  const latest = useRef(0);

  const setFilter = (patch) => {
    const next = new URLSearchParams(params);
    Object.entries(patch).forEach(([k, v]) => (v ? next.set(k, v) : next.delete(k)));
    setParams(next, { replace: true });
    setOffset(0);
  };
  useEffect(() => { const t = setTimeout(() => q !== filters.q && setFilter({ q }), 350); return () => clearTimeout(t); }, [q]); // eslint-disable-line react-hooks/exhaustive-deps

  const load = useCallback(() => {
    const id = latest.current + 1;
    latest.current = id;
    setError("");
    const p = { ...Object.fromEntries(Object.entries(filters).filter(([, v]) => v)), deleted, limit: PAGE, offset };
    kbItems(p).then(({ data: d }) => latest.current === id && setData(d)).catch((err) => latest.current === id && setError(errText(err)));
  }, [filters, deleted, offset]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { kbFacets().then(({ data: d }) => setFacets(d)).catch(() => {}); kbViews("items").then(({ data: d }) => setViews(d)).catch(() => {}); }, []);

  const toggle = (rid) => setSelected((s) => (s.includes(rid) ? s.filter((x) => x !== rid) : [...s, rid]));
  async function bulk(action, value = "") {
    const reason = action === "delete" ? window.prompt("কেন মুছছেন?") : "";
    if (action === "delete" && reason === null) return;
    try {
      const { data: r } = await kbBulk({ ids: selected, action, value, reason: reason || "" });
      setBulkMsg(`${r.done}টি হয়েছে${r.failed.length ? `, ${r.failed.length}টি হয়নি: ${r.failed[0].reason}` : ""}`);
      setSelected([]);
      load();
    } catch (err) { setBulkMsg(errText(err)); }
  }
  async function saveView() {
    const name = window.prompt("এই ফিল্টারের নাম দিন");
    if (!name?.trim()) return;
    const { data: v } = await kbSaveView({ page: "items", name: name.trim(), filters: Object.fromEntries(Object.entries(filters).filter(([, x]) => x)) });
    setViews((vs) => [...vs, v]);
  }
  const anyFilter = FILTER_KEYS.some((k) => filters[k]) || deleted;

  const advanced = ["data_class", "status", "flag", "tag", "sort", "deleted"].filter((k) => filters[k]).length;
  return (
    <div className="space-y-3">
      {/* one row for everyday use: search, the category, more filters on request, add */}
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-[14rem] flex-1">
          <i className="ti ti-search pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-sm text-[#98A2B3]" aria-hidden="true" />
          <input className={`${CTRL} w-full pl-8`} value={q} onChange={(e) => setQ(e.target.value)} placeholder="প্রশ্ন বা উত্তরে খুঁজুন (বাংলা / English)" aria-label="খুঁজুন" />
        </div>
        <select className={`${CTRL} max-w-[12rem]`} value={filters.category} onChange={(e) => setFilter({ category: e.target.value })} aria-label="বিভাগ">
          <option value="">সব বিভাগ</option>{facets?.categories?.map((c) => <option key={c.name} value={c.name}>{c.name || "(বিভাগ নেই)"} ({c.count})</option>)}</select>
        <button type="button" onClick={() => setMore((v) => !v)} aria-expanded={more || advanced > 0}
          className={`${CTRL} inline-flex items-center gap-1.5 font-semibold ${advanced ? "border-[#84ADFF] bg-[#F5F8FF] text-[#17368F]" : ""}`}>
          <i className="ti ti-adjustments-horizontal" aria-hidden="true" />আরও ফিল্টার{advanced ? ` (${advanced})` : ""}
        </button>
        {perms.edit && <Btn onClick={() => setDrawer("new")}><i className="ti ti-plus" aria-hidden="true" /> নতুন তথ্য</Btn>}
      </div>
      <div className={`${more || advanced > 0 ? "flex" : "hidden"} flex-wrap items-center gap-2 rounded-lg bg-[#F9FAFB] p-2`}>
        <select className={`${CTRL}`} value={filters.data_class} onChange={(e) => setFilter({ data_class: e.target.value })} aria-label="ধরন">
          <option value="">সব ধরন</option><option value="static">স্থির</option><option value="slow">মাঝে মাঝে বদলায়</option></select>
        <select className={`${CTRL}`} value={filters.status} onChange={(e) => setFilter({ status: e.target.value })} aria-label="অবস্থা">
          <option value="">সব অবস্থা</option>{Object.entries(STATUS).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}</select>
        <select className={`${CTRL}`} value={filters.flag} onChange={(e) => setFilter({ flag: e.target.value })} aria-label="সতর্কতা">
          {FLAG_OPTIONS.map(([k, l]) => <option key={k} value={k}>{k ? l : "সব (সতর্কতা)"}</option>)}</select>
        {facets?.tags?.length > 0 && (
          <select className={`${CTRL}`} value={filters.tag} onChange={(e) => setFilter({ tag: e.target.value })} aria-label="ট্যাগ">
            <option value="">সব ট্যাগ</option>{facets.tags.map(([t, n]) => <option key={t} value={t}>{t} ({n})</option>)}</select>
        )}
        <select className={`${CTRL}`} value={filters.sort} onChange={(e) => setFilter({ sort: e.target.value })} aria-label="সাজান">
          <option value="">শেষ বদল আগে</option><option value="created">নতুন আগে</option><option value="question">প্রশ্ন (ক-য)</option>
          <option value="review">যাচাইয়ের তারিখ</option><option value="used">AI বেশি ব্যবহার করেছে</option></select>
        <label className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#344054]">
          <input type="checkbox" className="accent-[#2554C7]" checked={deleted} onChange={(e) => setFilter({ deleted: e.target.checked ? "1" : "" })} /> মুছে ফেলা</label>
        {anyFilter && <Btn tone="ghost" onClick={() => { setQ(""); setParams({ tab: params.get("tab") || "", s: params.get("s") || "" }, { replace: true }); }}>ফিল্টার মুছুন</Btn>}
        <span className="flex-1" />
        {views.length > 0 && (
          <select className={`${CTRL}`} value="" aria-label="সংরক্ষিত ফিল্টার" onChange={(e) => {
            const v = views.find((x) => String(x.id) === e.target.value);
            if (v) { setQ(v.filters.q || ""); setFilter(Object.fromEntries(FILTER_KEYS.map((k) => [k, v.filters[k] || ""]))); }
          }}>
            <option value="">সংরক্ষিত ফিল্টার…</option>{views.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}</select>
        )}
        {anyFilter && <Btn tone="outline" onClick={saveView}><i className="ti ti-bookmark" aria-hidden="true" /> ফিল্টার সংরক্ষণ</Btn>}
        {views.length > 0 && <Btn tone="ghost" title="শেষ সংরক্ষিত ফিল্টার মুছুন" onClick={async () => { const v = views[views.length - 1]; await kbDeleteView(v.id); setViews((vs) => vs.filter((x) => x.id !== v.id)); }}>
          <i className="ti ti-bookmark-off" aria-hidden="true" /></Btn>}
      </div>

      {selected.length > 0 && perms.edit && (
        <div className="flex flex-wrap items-center gap-2 rounded-lg border border-[#C7D7FE] bg-[#F5F8FF] px-3 py-2 text-xs" role="region" aria-label="একসাথে কাজ">
          <b>{selected.length}টি বাছাই</b>
          <Btn tone="outline" onClick={() => bulk("enable")}>AI চালু</Btn><Btn tone="outline" onClick={() => bulk("disable")}>AI বন্ধ</Btn>
          <Btn tone="outline" onClick={() => bulk("review")}>যাচাই করা হলো</Btn><Btn tone="outline" onClick={() => bulk("archive")}>আর্কাইভ</Btn>
          <Btn tone="outline" onClick={() => { const v = window.prompt("নতুন বিভাগ"); if (v !== null) bulk("set_category", v); }}>বিভাগ বদল</Btn>
          {selected.length === 2 && <Btn tone="outline" onClick={() => setCompare(selected)}>পাশাপাশি তুলনা</Btn>}
          <span className="flex-1" />
          <Btn tone="danger" onClick={() => bulk("delete")}>মুছুন</Btn>
          <Btn tone="ghost" onClick={() => setSelected([])}>বাদ দিন</Btn>
        </div>
      )}
      {bulkMsg && <p role="status" className="text-xs font-semibold text-[#344054]">{bulkMsg}</p>}
      <ErrorBox onRetry={load}>{error}</ErrorBox>

      <section aria-label="তথ্যের তালিকা" className="overflow-hidden rounded-xl border border-[#E4E7EC] bg-white">
        {!data ? <Loading /> : data.items.length === 0 ? (
          <Empty title={anyFilter ? "এই ফিল্টারে কিছু পাওয়া যায়নি" : "এখনো কোনো তথ্য নেই"}>{anyFilter ? "ফিল্টার বদলে দেখুন।" : "‘নতুন তথ্য’ দিয়ে শুরু করুন।"}</Empty>
        ) : (
          <ul className="divide-y divide-[#F2F4F7]">
            {data.items.map((it) => (
              <li key={it.id} className={`flex items-start gap-3 px-3 py-2.5 hover:bg-[#F9FAFB] ${selected.includes(it.id) ? "bg-[#F5F8FF]" : ""}`}>
                {perms.edit && <input type="checkbox" className="mt-1 h-4 w-4 accent-[#2554C7]" checked={selected.includes(it.id)} onChange={() => toggle(it.id)} aria-label={`#${it.id} বাছুন`} />}
                <button type="button" onClick={() => setDrawer(it.id)} className="min-w-0 flex-1 text-left">
                  <span className="line-clamp-2 text-sm font-bold text-[#101828]">{it.question}</span>
                  <span className="mt-0.5 line-clamp-1 text-xs text-[#667085]">{it.answer}</span>
                  <span className="mt-1 flex flex-wrap items-center gap-1.5">
                    <Badges item={it} />
                    <span className="text-[11px] text-[#98A2B3]">{it.category || "বিভাগ নেই"} · v{it.version} · {day(it.updated_at)}{it.review_due && ` · যাচাই ${day(it.review_due)}`}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
      {data && data.total > PAGE && (
        <nav className="flex items-center justify-between text-xs" aria-label="পাতা">
          <span className="text-[#667085]">{offset + 1}–{Math.min(offset + PAGE, data.total)} / মোট {data.total}</span>
          <span className="flex gap-2">
            <Btn tone="outline" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>← আগের</Btn>
            <Btn tone="outline" disabled={offset + PAGE >= data.total} onClick={() => setOffset(offset + PAGE)}>পরের →</Btn>
          </span>
        </nav>
      )}
      {data && data.total <= PAGE && data.total > 0 && <p className="text-xs text-[#667085]">মোট {data.total}টি</p>}
      {drawer && <ItemDrawer id={drawer} perms={perms} facets={facets} onClose={() => setDrawer(null)} onChanged={(newId) => { load(); if (newId) setDrawer(newId); }} />}
      {compare && <Compare ids={compare} onClose={() => setCompare(null)} />}
    </div>
  );
}
