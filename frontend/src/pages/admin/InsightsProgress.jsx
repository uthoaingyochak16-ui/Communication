import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  getProgress, getProgressSettings, progressFollowups, saveProgressSettings, saveProgressTarget,
} from "../../api/insights.js";
import { printPdf, saveCsv } from "../../utils/exportList.js";
import InsightsGrowth from "./InsightsGrowth.jsx";

// বিশ্লেষণ → অগ্রগতি: পরামর্শ (Suggestion) → সেই প্রোগ্রামে যোগ → উপস্থিত → ফি — backend/app/guest_progress.py.
// Scope = the person's own (Super Admin all, group admin own group, communicator own).
const errText = (e, fallback) => e?.response?.data?.detail || fallback;
const pct = (v) => (v == null ? "—" : `${v}%`);
const taka = (n) => `৳${Number(n || 0).toLocaleString("en-US")}`;
const sessionsText = (s) => (s ? `${s["1"]} · ${s["2"]} · ${s["3+"]}` : "—");
const input = "rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-xs";
const btn = "rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-50";
const primary = "rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-bold text-white hover:bg-indigo-700 disabled:opacity-50";

const COLUMNS = [
  ["suggested", "পরামর্শ দেওয়া"], ["interested", "আগ্রহী"], ["joined", "যোগ দিয়েছেন"],
  ["conversion", "রূপান্তর", (r) => pct(r.conversion)], ["attended", "উপস্থিত"], ["paid", "ফি দিয়েছেন"],
  ["fee_total", "মোট ফি", (r) => taka(r.fee_total)], ["sessions", "সেশন S1·S2·S3+", (r) => <span className="whitespace-nowrap">{sessionsText(r.sessions)}</span>],
  ["waiting", "অপেক্ষায়", (r) => <span className={r.waiting ? "font-bold text-amber-700" : ""}>{r.waiting}</span>],
  ["dropped", "ড্রপ"],
];
// plain text for CSV / PDF (same order as the table)
const plain = (r) => [r.suggested, r.interested, r.joined, pct(r.conversion), r.attended, r.paid, taka(r.fee_total),
  sessionsText(r.sessions), r.waiting, r.dropped];
const PLAIN_HEAD = COLUMNS.map(([, label]) => label);

function Box({ title, children, right }) {
  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-3 sm:p-4">
      {(title || right) && (
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-bold text-slate-800">{title}</h3>
          {right}
        </div>
      )}
      {children}
    </section>
  );
}

function Stat({ label, value, suffix = "", alert }) {
  return (
    <div className={`rounded-xl border px-3 py-2.5 ${alert ? "border-amber-200 bg-amber-50" : "border-slate-200 bg-white"}`}>
      <div className="text-[11px] font-semibold text-slate-500">{label}</div>
      <div className={`text-lg font-bold ${alert ? "text-amber-700" : "text-slate-800"}`}>{value == null ? "—" : value}{value == null ? "" : suffix}</div>
    </div>
  );
}

function Table({ columns, rows, empty = "কিছু নেই" }) {
  if (!rows?.length) return <p className="py-3 text-center text-xs text-slate-400">{empty}</p>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[480px] text-left text-xs">
        <thead>
          <tr className="border-b border-slate-200 text-slate-500">
            {columns.map(([key, label]) => <th key={key} className="whitespace-nowrap px-2 py-1.5 font-semibold">{label}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={row.id || i} className="border-b border-slate-100 last:border-b-0">
              {columns.map(([key, , render]) => (
                <td key={key} className="px-2 py-1.5 align-top text-slate-700">{render ? render(row) : (row[key] ?? "—")}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function CopyNote({ text }) {
  const [done, setDone] = useState(false);
  return (
    <button type="button" className={btn}
      onClick={() => navigator.clipboard?.writeText(text).then(() => { setDone(true); setTimeout(() => setDone(false), 1500); }).catch(() => {})}>
      {done ? "কপি হয়েছে ✓" : "নোট কপি"}
    </button>
  );
}

/* লক্ষ্য: this month's joined / paid against the person's target (performance.manage sets it) */
function TargetCell({ row, canEdit, onSaved }) {
  const [edit, setEdit] = useState(false);
  const [val, setVal] = useState({ joined: row.target?.joined || 0, paid: row.target?.paid || 0 });
  const [err, setErr] = useState("");
  const t = row.target;
  const bar = (have, want) => (want ? Math.min(100, Math.round((100 * have) / want)) : 0);
  if (edit) {
    return (
      <div className="flex flex-wrap items-center gap-1">
        <input type="number" min={0} aria-label="যোগের লক্ষ্য" className={`${input} w-14`} value={val.joined}
          onChange={(e) => setVal({ ...val, joined: Number(e.target.value) || 0 })} />
        <input type="number" min={0} aria-label="ফির লক্ষ্য" className={`${input} w-14`} value={val.paid}
          onChange={(e) => setVal({ ...val, paid: Number(e.target.value) || 0 })} />
        <button type="button" className={primary} onClick={() => saveProgressTarget({ user_id: row.user_id, ...val })
          .then(() => { setEdit(false); onSaved(); }).catch((e) => setErr(errText(e, "সেভ হয়নি")))}>সেভ</button>
        <button type="button" className={btn} onClick={() => setEdit(false)}>বাতিল</button>
        {err && <span className="text-[11px] text-rose-600">{err}</span>}
      </div>
    );
  }
  return (
    <div className="flex min-w-[9rem] flex-col gap-0.5">
      {t ? (
        <>
          {[["যোগ", row.month?.joined || 0, t.joined], ["ফি", row.month?.paid || 0, t.paid]].filter(([, , want]) => want).map(([label, have, want]) => (
            <div key={label} className="flex items-center gap-1 text-[11px]">
              <span className="w-6 text-slate-500">{label}</span>
              <div className="h-2 flex-1 overflow-hidden rounded bg-slate-100">
                <div className={`h-full rounded ${have >= want ? "bg-emerald-500" : "bg-indigo-500"}`} style={{ width: `${bar(have, want)}%` }} />
              </div>
              <span className="whitespace-nowrap font-semibold">{have}/{want}</span>
            </div>
          ))}
        </>
      ) : <span className="text-slate-400">—</span>}
      {canEdit && row.user_id && (
        <button type="button" className="self-start text-[11px] font-semibold text-indigo-700" onClick={() => setEdit(true)}>✎ লক্ষ্য</button>
      )}
    </div>
  );
}

function WaitingList({ d, reload, members }) {
  const [picked, setPicked] = useState(() => new Set());
  const [when, setWhen] = useState(() => new Date(Date.now() + 86400000).toISOString().slice(0, 10));
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const rows = d.waiting.map((w) => ({ ...w, id: `${w.customer_id}|${w.who}|${w.suggestion}` }));
  const free = rows.filter((r) => !r.has_open_followup);
  const toggle = (id) => setPicked((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const canFollow = d.can?.followups;
  const create = () => {
    const chosen = rows.filter((r) => picked.has(r.id));
    if (!chosen.length) return;
    setBusy(true);
    setMsg("");
    const mine = !d.can?.assign_others;
    progressFollowups({
      items: chosen.map((r) => ({ customer_id: r.customer_id, assigned_to: mine ? null : r.who || null })),
      scheduled_at: `${when}T10:00:00`, note,
    }).then(({ data }) => {
      setMsg(`${data.created}টি ফলোআপ তৈরি হয়েছে${data.skipped ? `, ${data.skipped} জনের আগেই খোলা ফলোআপ ছিল` : ""}। অতিথিকে কিছু পাঠানো হয়নি।`);
      setPicked(new Set());
      reload();
    }).catch((e) => setMsg(errText(e, "ফলোআপ তৈরি হয়নি"))).finally(() => setBusy(false));
  };
  const who = (id) => members.find((m) => m.id === id)?.name;
  return (
    <Box title={`যোগ দেননি — ${d.wait_days} দিনের বেশি (আবার ফলোআপ দরকার)`}>
      <Table rows={rows} empty="কেউ অপেক্ষায় নেই" columns={[
        ...(canFollow ? [["pick", (
          <input key="all" type="checkbox" aria-label="সব বাছুন" checked={free.length > 0 && free.every((r) => picked.has(r.id))}
            onChange={(e) => setPicked(e.target.checked ? new Set(free.map((r) => r.id)) : new Set())} />
        ), (r) => (
          <input type="checkbox" aria-label={`${r.name} বাছুন`} disabled={r.has_open_followup} checked={picked.has(r.id)} onChange={() => toggle(r.id)} />
        )]] : []),
        ["name", "অতিথি", (r) => <Link className="font-semibold text-indigo-700" to={`/admin/customers/${r.customer_id}`}>{r.name}</Link>],
        ["suggestion", "পরামর্শ"], ["suggested_on", "পরামর্শের তারিখ"], ["days", "কত দিন"],
        ["assignee", "বাণীবাহক", (r) => r.assignee || who(r.who) || "—"],
        ["has_open_followup", "খোলা ফলোআপ", (r) => (r.has_open_followup ? <span className="text-emerald-700">আছে ✓</span> : <span className="text-amber-700">নেই</span>)],
      ]} />
      {canFollow && rows.length > 0 && (
        <div className="mt-3 flex flex-wrap items-end gap-2 rounded-xl bg-slate-50 p-2">
          <label className="flex flex-col gap-0.5 text-[11px] font-semibold text-slate-600">ফলোআপের তারিখ
            <input type="date" className={input} value={when} min={new Date().toISOString().slice(0, 10)} onChange={(e) => setWhen(e.target.value)} />
          </label>
          <label className="flex min-w-[12rem] flex-1 flex-col gap-0.5 text-[11px] font-semibold text-slate-600">নোট (ঐচ্ছিক)
            <input className={input} value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} placeholder="যেমন: Yoga-র নতুন ব্যাচের কথা বলুন" />
          </label>
          <button type="button" className={primary} disabled={busy || !picked.size} onClick={create}>
            {busy ? "তৈরি হচ্ছে…" : `বাছা ${picked.size} জনের ফলোআপ তৈরি`}
          </button>
          <p className="w-full text-[11px] text-slate-500">
            {d.can?.assign_others ? "ফলোআপ যায় যিনি পরামর্শ দিয়েছিলেন সেই বাণীবাহকের নামে।" : "ফলোআপ আপনার নিজের নামে তৈরি হয়।"}
            {" "}যাঁর আগেই খোলা ফলোআপ আছে, তাঁকে বাছা যায় না। অতিথিকে কোনো মেসেজ যায় না।
          </p>
          {msg && <p className="w-full text-xs font-semibold text-slate-700">{msg}</p>}
        </div>
      )}
    </Box>
  );
}

function SettingsBox() {
  const [s, setS] = useState(null);
  const [msg, setMsg] = useState("");
  useEffect(() => { getProgressSettings().then(({ data }) => setS(data)).catch(() => {}); }, []);
  if (!s) return null;
  const set = (k, v) => setS({ ...s, [k]: v });
  const save = () => saveProgressSettings({
    wait_days: s.wait_days, reminders: s.reminders, remind_hour: s.remind_hour, session_types: s.session_types,
    session_gap_days: s.session_gap_days, nps_reminder: s.nps_reminder,
  }).then(({ data }) => { setS({ ...s, ...data }); setMsg("সেভ হয়েছে ✓"); }).catch((e) => setMsg(errText(e, "সেভ হয়নি")));
  const num = (k, lo, hi) => (
    <input type="number" min={lo} max={hi} className={`${input} w-16`} value={s[k]} disabled={!s.can_edit}
      onChange={(e) => set(k, Math.max(lo, Math.min(hi, Number(e.target.value) || lo)))} />
  );
  return (
    <Box title="অগ্রগতির সেটিংস ও রিমাইন্ডার" right={s.can_edit ? <button type="button" className={primary} onClick={save}>সেভ</button> : null}>
      <div className="grid gap-2 text-xs text-slate-700 sm:grid-cols-2">
        <label className="flex flex-wrap items-center gap-2">“অপেক্ষায়” ধরা হবে পরামর্শের {num("wait_days", 1, 90)} দিন পরে</label>
        <label className="flex flex-wrap items-center gap-2">
          <input type="checkbox" checked={s.reminders} disabled={!s.can_edit} onChange={(e) => set("reminders", e.target.checked)} />
          প্রতিদিন বাণীবাহককে বেলে রিমাইন্ডার, {num("remind_hour", 0, 23)}টার পরে
        </label>
        <div className="flex flex-col gap-1">
          <span>সেশনে চলা প্রোগ্রামের ধরন (পরের সেশনের রিমাইন্ডার)</span>
          <div className="flex flex-wrap gap-1">
            {s.types.map((t) => {
              const on = s.session_types.some((x) => x.toLowerCase() === t.toLowerCase());
              return (
                <button key={t} type="button" disabled={!s.can_edit}
                  onClick={() => set("session_types", on ? s.session_types.filter((x) => x.toLowerCase() !== t.toLowerCase()) : [...s.session_types, t])}
                  className={`rounded-full border px-2 py-0.5 text-[11px] font-semibold ${on ? "border-indigo-600 bg-indigo-600 text-white" : "border-slate-200 bg-white text-slate-600"}`}>
                  {t}
                </button>
              );
            })}
          </div>
        </div>
        <label className="flex flex-wrap items-center gap-2">শেষ সেশনের {num("session_gap_days", 1, 90)} দিন পরে পরের সেশন বাকি ধরা হবে</label>
        <label className="flex flex-wrap items-center gap-2">
          <input type="checkbox" checked={s.nps_reminder} disabled={!s.can_edit} onChange={(e) => set("nps_reminder", e.target.checked)} />
          প্রোগ্রাম শেষে উপস্থিতদের মতামতের (NPS) লিংক তৈরির রিমাইন্ডার এডমিনকে
        </label>
      </div>
      <p className="mt-2 text-[11px] text-slate-400">
        রিমাইন্ডার শুধু স্টাফের বেলে যায় — অতিথিকে কিছু পাঠানো হয় না। যাঁর খোলা ফলোআপ আছে তাঁকে গোনা হয় না।
        {s.can_edit ? "" : " বদলাতে পারেন শুধু সুপার এডমিন।"}
      </p>
      {msg && <p className="mt-1 text-xs font-semibold text-slate-700">{msg}</p>}
    </Box>
  );
}

export default function InsightsProgress({ range, members }) {
  const [who, setWho] = useState("");
  const [open, setOpen] = useState("");
  const [state, setState] = useState({ data: null, error: "", loading: true });
  const load = useCallback(() => {
    setState((s) => ({ ...s, loading: true, error: "" }));
    getProgress({ ...range, assigned_to: who || undefined })
      .then(({ data }) => setState({ data, error: "", loading: false }))
      .catch((e) => setState({ data: null, error: errText(e, "লোড করা যায়নি"), loading: false }));
  }, [range, who]);
  useEffect(() => { load(); }, [load]);
  const d = state.data;
  const title = `অগ্রগতি ${range.start} — ${range.end}`;
  const exportRows = () => [
    ...d.by_suggestion.map((r) => ["পরামর্শ", r.suggestion, ...plain(r)]),
    ...d.people.map((p) => ["বাণীবাহক", p.name, ...plain(p)]),
  ];
  const head = ["অংশ", "নাম", ...PLAIN_HEAD];
  return (
    <div className="flex flex-col gap-3">
      <InsightsGrowth range={range} />
      <h2 className="mt-2 text-base font-bold text-slate-900">পরামর্শ থেকে প্রোগ্রামে</h2>
      <div className="flex flex-wrap items-center gap-2">
        {members.length > 1 && (
          <select value={who} onChange={(e) => setWho(e.target.value)} aria-label="কার অগ্রগতি" className={`${input} w-full max-w-xs`}>
            <option value="">সব বাণীবাহক</option>
            {members.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
          </select>
        )}
        {d?.can?.export && (
          <>
            <button type="button" className={btn} onClick={() => saveCsv(`progress-${range.start}-${range.end}.csv`, head, exportRows())}>CSV</button>
            <button type="button" className={btn} onClick={() => printPdf({ title, subtitle: d.note, headers: head, rows: exportRows(), filename: `progress-${range.start}-${range.end}` })}>PDF</button>
          </>
        )}
      </div>
      {state.loading && !d && <p className="py-6 text-center text-sm text-slate-400">লোড হচ্ছে…</p>}
      {state.error && <p className="rounded-lg bg-rose-50 px-3 py-2 text-sm font-semibold text-rose-700">{state.error}</p>}
      {d && (
        <>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
            <Stat label="পরামর্শ দেওয়া অতিথি" value={d.total.suggested} />
            <Stat label="প্রোগ্রামে যোগ দিয়েছেন" value={d.total.joined} />
            <Stat label="রূপান্তর" value={d.total.conversion} suffix="%" />
            <Stat label="উপস্থিত" value={d.total.attended} />
            <Stat label="ফি দিয়েছেন" value={d.total.paid} />
            <Stat label={`${d.wait_days}+ দিন অপেক্ষায়`} value={d.total.waiting} alert={d.total.waiting > 0} />
          </div>
          {d.untyped > 0 && (
            <p className="rounded-lg bg-amber-50 px-3 py-2 text-xs font-semibold text-amber-800">
              {d.untyped} জন অতিথির প্রোফাইলে পরামর্শের পরে প্রোগ্রাম আছে, কিন্তু “প্রোগ্রামের ধরন” দেওয়া নেই — তাই গোনা যায়নি।
              প্রোফাইল → প্রোগ্রাম ট্যাবে ধরন দিয়ে নতুন তারিখ যোগ করলে এখানে আসবে।
            </p>
          )}
          <Box title="সংক্ষিপ্ত নোট" right={<CopyNote text={[d.note, ...d.people.map((p) => p.note)].join("\n")} />}>
            <p className="text-sm text-slate-700">{d.note}</p>
          </Box>
          <Box title="পরামর্শ অনুযায়ী — কতজন সেই প্রোগ্রামে গেলেন">
            <Table rows={d.by_suggestion.map((r) => ({ ...r, id: r.suggestion }))} empty="এই সময়ে কোনো ফলোআপে পরামর্শ (Suggestion) দেওয়া হয়নি"
              columns={[["suggestion", "পরামর্শ"], ...COLUMNS]} />
          </Box>
          <Box title="বাণীবাহক অনুযায়ী" right={<span className="text-[11px] text-slate-400">লক্ষ্য = এই মাসের ({d.targets_month}) যোগ / ফি</span>}>
            <Table rows={d.people.map((p) => ({ ...p, id: p.user_id || "none" }))} columns={[
              ["name", "বাণীবাহক", (r) => (
                <button type="button" className="text-left font-semibold text-indigo-700" onClick={() => setOpen(open === r.id ? "" : r.id)}>
                  {r.name} {open === r.id ? "▲" : "▼"}
                </button>
              )],
              ...COLUMNS,
              ["target", "মাসের লক্ষ্য", (r) => <TargetCell key={`${r.id}-${r.target?.joined}-${r.target?.paid}`} row={r} canEdit={d.can?.targets} onSaved={load} />],
            ]} />
            {d.people.filter((p) => (p.user_id || "none") === open).map((p) => (
              <div key={open} className="mt-3 rounded-xl border border-indigo-100 bg-indigo-50/40 p-3">
                <div className="mb-2 flex items-start justify-between gap-2">
                  <p className="text-xs text-slate-700">{p.note}</p>
                  <CopyNote text={p.note} />
                </div>
                <Table rows={p.by_suggestion.map((r) => ({ ...r, id: r.suggestion }))} columns={[["suggestion", "পরামর্শ"], ...COLUMNS]} />
              </div>
            ))}
          </Box>
          <WaitingList d={d} reload={load} members={members} />
          {d.problems.rows.length > 0 && (
            <Box title="সমস্যা অনুযায়ী — কোন প্রোগ্রামে যোগ দিয়েছেন">
              <Table rows={d.problems.rows.map((r) => ({ ...r, id: r.problem }))} columns={[
                ["problem", "সমস্যা"], ["suggested", "পরামর্শ পেয়েছেন"], ["joined", "যোগ দিয়েছেন"],
                ...d.problems.columns.map((c) => [`p_${c}`, c, (r) => r.by[c] || "—"]),
              ]} />
            </Box>
          )}
          <SettingsBox />
          <p className="text-[11px] text-slate-400">
            হিসাব: এই সময়ে সম্পন্ন ফলোআপে দেওয়া পরামর্শ (Suggestion) — একই বাণীবাহক, অতিথি ও পরামর্শ একবারই গোনা।
            “যোগ দিয়েছেন” = পরামর্শের দিন বা পরে অতিথির প্রোফাইলে একই ধরনের প্রোগ্রাম, বা সেই ধরনে রাখা সফটওয়্যারের প্রোগ্রামে রেজিস্ট্রেশন।
            “ফি দিয়েছেন” = প্রোফাইলের প্রোগ্রামে ফি (৳) দেওয়া, বা রেজিস্ট্রেশনের পেমেন্ট সফল। ড্রপ করা অতিথি অপেক্ষায় গোনা হয় না।
            নিয়মে হিসাব — কোনো AI মডেল লাগে না।
          </p>
        </>
      )}
    </div>
  );
}
