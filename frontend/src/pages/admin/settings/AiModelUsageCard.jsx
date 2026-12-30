import { useEffect, useMemo, useRef, useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { getAiModelUsage } from "../../../api/guest.js";

// user, 20 Dec 2026: "kon user kon model use korcha koto tuku use korecha, kokhon koto use koreche — graph akare.
// ek graph er madhome user ai usage flow with time, which model" — one time graph, split by model or by person.

const PALETTE = ["#7C3AED", "#0891B2", "#D97706", "#DB2777", "#2563EB", "#059669", "#DC2626", "#4F46E5", "#65A30D", "#9333EA"];
const bn = (n) => String(n).replace(/\d/g, (d) => "০১২৩৪৫৬৭৮৯"[d]);

function short(n) {
  if (!Number.isFinite(n)) return "০";
  if (n >= 1e6) return `${bn((n / 1e6).toFixed(1))}M`;
  if (n >= 1e3) return `${bn((n / 1e3).toFixed(1))}K`;
  return bn(n);
}

// the graph's zoom (user, 20 Dec 2026: "zoom in er madhome today, zoom out korte korte weekly, monthly, yearly"):
// in = today by the hour … out = every year
const SCALES = [
  { key: "hour", label: "আজ", unit: "ঘণ্টা অনুযায়ী" },
  { key: "day", label: "৩০ দিন", unit: "দিন অনুযায়ী" },
  { key: "month", label: "১২ মাস", unit: "মাস অনুযায়ী" },
  { key: "year", label: "সব বছর", unit: "বছর অনুযায়ী" },
];
const MONTHS = ["জানু", "ফেব্রু", "মার্চ", "এপ্রি", "মে", "জুন", "জুলা", "আগ", "সেপ্টে", "অক্টো", "নভে", "ডিসে"];

function tick(t, scale) {
  if (scale === "hour") return `${bn(t.slice(11, 13))}টা`;
  if (scale === "day") return `${bn(Number(t.slice(8, 10)))}/${bn(Number(t.slice(5, 7)))}`;
  if (scale === "month") return `${MONTHS[Number(t.slice(5, 7)) - 1]} ${bn(t.slice(2, 4))}`;
  return bn(t);
}

function when(hour) {
  if (!hour) return "—";
  return `${bn(Number(hour.slice(8, 10)))}/${bn(Number(hour.slice(5, 7)))} ${bn(hour.slice(11, 13))}টা`;
}

export default function AiModelUsageCard({ days, reloads }) {
  const [scale, setScale] = useState(days <= 1 ? "hour" : "day");
  const [person, setPerson] = useState("");
  const [model, setModel] = useState("");
  const [split, setSplit] = useState("model");
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const chartRef = useRef(null);
  const level = SCALES.findIndex((x) => x.key === scale);
  // mouse zoom inside one level (user, 20 Dec 2026: "mouse diya zoom in, zoom out"): drag across the graph = show only
  // that part; double click / wheel down = back
  const [range, setRange] = useState(null); // [first, last] point index, null = the whole level
  const [drag, setDrag] = useState(null);
  const zoom = (step) => setScale((cur) => SCALES[Math.max(0, Math.min(SCALES.length - 1, SCALES.findIndex((x) => x.key === cur) + step))].key);

  // the page's period buttons (আজ / ৭ দিন / ৩০ দিন) move the graph too
  useEffect(() => { setScale(days <= 1 ? "hour" : "day"); }, [days]);

  // mouse wheel / touchpad over the graph: up = zoom in, down = zoom out (one step at a time; the page does not scroll)
  useEffect(() => {
    const el = chartRef.current;
    if (!el) return undefined;
    let last = 0;
    const onWheel = (e) => {
      e.preventDefault();
      const now = Date.now();
      if (now - last < 450 || Math.abs(e.deltaY) < 4) return;
      last = now;
      if (e.deltaY > 0 && rangeRef.current) { setRange(null); return; } // out of a dragged part first
      zoom(e.deltaY < 0 ? -1 : 1);
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [data]);

  const rangeRef = useRef(null);
  rangeRef.current = range;
  useEffect(() => { setRange(null); setDrag(null); }, [scale, person, model, days]);

  useEffect(() => {
    let alive = true;
    getAiModelUsage({ days, scale, user_id: person, model })
      .then(({ data: d }) => { if (alive) { setData(d); setError(""); } })
      .catch((err) => { if (alive) setError(err.response?.data?.detail || "AI মডেলের ব্যবহার লোড করা যায়নি।"); });
    return () => { alive = false; };
  }, [days, scale, person, model, reloads]);

  // the graph: one bar per hour / day, stacked by model or by person (the 8 biggest, the rest = "অন্যান্য")
  const { rows, keys, names } = useMemo(() => {
    if (!data) return { rows: [], keys: [], names: {} };
    const field = split === "model" ? "by_model" : "by_user";
    const totals = {};
    data.series.forEach((p) => Object.entries(p[field]).forEach(([k, v]) => { totals[k] = (totals[k] || 0) + v; }));
    const top = Object.keys(totals).sort((a, b) => totals[b] - totals[a]);
    const shown = top.slice(0, 8);
    const rest = top.length > 8;
    const label = (k) => (split === "model" ? k : data.user_names[k] || k);
    const nm = Object.fromEntries(shown.map((k) => [k, label(k)]));
    if (rest) nm.__rest = "অন্যান্য";
    const out = data.series.map((p) => {
      const row = { t: tick(p.t, data.scale) };
      shown.forEach((k) => { row[k] = p[field][k] || 0; });
      if (rest) row.__rest = Object.entries(p[field]).filter(([k]) => !shown.includes(k)).reduce((s, [, v]) => s + v, 0);
      return row;
    });
    return { rows: out, keys: rest ? [...shown, "__rest"] : shown, names: nm };
  }, [data, split]);

  const view = range ? rows.slice(range[0], range[1] + 1) : rows;
  const pointAt = (st) => {
    const i = st?.activeTooltipIndex ?? st?.activeIndex;
    const n = Number(i);
    return Number.isFinite(n) && n >= 0 ? n + (range ? range[0] : 0) : null;
  };
  const endDrag = () => {
    if (drag && drag[1] != null && drag[0] !== drag[1]) {
      const a = Math.min(drag[0], drag[1]);
      const b = Math.max(drag[0], drag[1]);
      setRange(b - a >= 1 ? [a, b] : null);
    }
    setDrag(null);
  };

  const allPeople = data ? Object.entries(data.user_names) : [];
  const allModels = data ? data.models.map((m) => m.model) : [];

  return (
    <section className="mt-5 rounded-xl border border-[#E9D7FE] bg-white p-4 sm:p-5" aria-label="AI মডেলের ব্যবহার">
      <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="flex items-center gap-2 text-sm font-bold text-[#101828]"><i className="ti ti-chart-bar text-[#7C3AED]" aria-hidden="true" />AI মডেলের ব্যবহার — কে, কোন মডেল, কখন, কত</h2>
          <p className="mt-1 text-[11px] text-[#667085]">টোকেন = পাঠানো + উত্তর + cache থেকে পড়া। কী জিজ্ঞেস / উত্তর হলো তা রাখা হয় না, শুধু গোনা হয়।</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <select aria-label="ইউজার বাছুন" value={person} onChange={(e) => setPerson(e.target.value)}
            className="h-8 rounded-lg border border-[#D0D5DD] bg-white px-2 text-xs text-[#344054]">
            <option value="">সব ইউজার</option>
            {person && !allPeople.some(([k]) => k === person) && <option value={person}>{person}</option>}
            {allPeople.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
          <select aria-label="মডেল বাছুন" value={model} onChange={(e) => setModel(e.target.value)}
            className="h-8 rounded-lg border border-[#D0D5DD] bg-white px-2 text-xs text-[#344054]">
            <option value="">সব মডেল</option>
            {model && !allModels.includes(model) && <option value={model}>{model}</option>}
            {allModels.map((m) => <option key={m} value={m}>{m}</option>)}
          </select>
        </div>
      </div>

      {error && <div role="alert" className="mb-3 rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs text-[#B42318]">{error}</div>}
      {!data && !error && <div className="py-8 text-center text-xs text-[#667085]">লোড হচ্ছে…</div>}

      {data && (
        <>
          <div className="mb-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
            {[["AI কল", data.total.calls], ["মোট টোকেন", data.total.tokens], ["ব্যর্থ কল", data.total.failed], ["ব্যবহারকারী", data.users.length]].map(([label, n]) => (
              <div key={label} className="rounded-lg bg-[#FAF5FF] px-2.5 py-2">
                <p className="text-[10px] text-[#667085]">{label}</p>
                <p className="text-base font-black tabular-nums text-[#6B21A8]">{short(n || 0)}</p>
              </div>
            ))}
          </div>

          <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <p className="text-xs font-bold text-[#344054]">সময়ের সাথে টোকেন ({SCALES[level]?.unit})</p>
              <div className="inline-flex items-center rounded-lg border border-[#E4E7EC] bg-white" role="group" aria-label="গ্রাফ জুম">
                <button type="button" onClick={() => zoom(-1)} disabled={level <= 0} aria-label="জুম ইন (ছোট সময়)" title="জুম ইন — ছোট সময়, বেশি খুঁটিনাটি"
                  className="flex h-7 w-7 items-center justify-center text-[#344054] disabled:opacity-30"><i className="ti ti-zoom-in" aria-hidden="true" /></button>
                {SCALES.map((x, i) => (
                  <button key={x.key} type="button" onClick={() => setScale(x.key)} aria-pressed={i === level}
                    className={`h-7 px-2 text-[11px] font-bold ${i === level ? "bg-[#F4EBFF] text-[#6B21A8]" : "text-[#667085]"}`}>{x.label}</button>
                ))}
                <button type="button" onClick={() => zoom(1)} disabled={level >= SCALES.length - 1} aria-label="জুম আউট (বড় সময়)" title="জুম আউট — সপ্তাহ, মাস, বছর"
                  className="flex h-7 w-7 items-center justify-center text-[#344054] disabled:opacity-30"><i className="ti ti-zoom-out" aria-hidden="true" /></button>
              </div>
            </div>
            <div className="inline-flex rounded-lg bg-[#F2F4F7] p-0.5" role="group" aria-label="গ্রাফ ভাগ">
              {[["model", "মডেল অনুযায়ী"], ["user", "ইউজার অনুযায়ী"]].map(([k, label]) => (
                <button key={k} type="button" onClick={() => setSplit(k)} aria-pressed={split === k}
                  className={`rounded-md px-2.5 py-1 text-[11px] font-bold ${split === k ? "bg-white text-[#6B21A8] shadow-sm" : "text-[#475467]"}`}>{label}</button>
              ))}
            </div>
          </div>
          {data.total.calls === 0 ? (
            <p ref={chartRef} className="rounded-lg border border-dashed border-[#D0D5DD] py-8 text-center text-xs text-[#667085]">এই সময়ে কোনো AI কল নেই। মাউসের চাকা নিচে ঘুরিয়ে (বা − বোতাম) বড় সময় দেখুন।</p>
          ) : (
            <div ref={chartRef} className="h-64 w-full cursor-crosshair select-none [&_*:focus]:outline-none" onDoubleClick={() => (range ? setRange(null) : zoom(1))}>
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={view} margin={{ top: 6, right: 10, bottom: 0, left: -10 }}
                  onMouseDown={(st) => { const i = pointAt(st); if (i != null) setDrag([i, i]); }}
                  onMouseMove={(st) => { if (drag) { const i = pointAt(st); if (i != null) setDrag([drag[0], i]); } }}
                  onMouseUp={endDrag} onMouseLeave={() => drag && endDrag()}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#F2F4F7" />
                  <XAxis dataKey="t" tick={{ fontSize: 10, fill: "#667085" }} interval="preserveStartEnd" minTickGap={8} />
                  <YAxis tick={{ fontSize: 10, fill: "#667085" }} tickFormatter={short} width={48} />
                  <Tooltip formatter={(v, k) => [`${short(v)} টোকেন`, names[k] || k]} contentStyle={{ fontSize: 12, borderRadius: 8 }} />
                  <Legend formatter={(k) => names[k] || k} wrapperStyle={{ fontSize: 11 }} />
                  {keys.map((k, i) => (
                    <Line key={k} dataKey={k} name={k} type="monotone" stroke={k === "__rest" ? "#98A2B3" : PALETTE[i % PALETTE.length]}
                      strokeWidth={2} dot={view.length <= 31 ? { r: 2.5 } : false} activeDot={{ r: 4 }} isAnimationActive={false} />
                  ))}
                  {drag && drag[0] !== drag[1] && rows[drag[0]] && rows[drag[1]] && (
                    <ReferenceArea x1={rows[Math.min(...drag)].t} x2={rows[Math.max(...drag)].t} fill="#7C3AED" fillOpacity={0.12} strokeOpacity={0} />
                  )}
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
          <div className="mt-1 flex flex-wrap items-center justify-between gap-2 text-[10.5px] text-[#667085]">
            <span><i className="ti ti-mouse" aria-hidden="true" /> মাউস: চাকা উপরে = জুম ইন, নিচে = জুম আউট · গ্রাফের উপর টেনে একটি অংশ বাছলে সেখানে জুম · দুইবার ক্লিক = পিছনে</span>
            {range && <button type="button" onClick={() => setRange(null)} className="rounded-md border border-[#E4E7EC] px-2 py-0.5 font-bold text-[#6B21A8]">পুরোটা দেখুন ({view[0]?.t} – {view[view.length - 1]?.t})</button>}
          </div>
          {data.history_until && (
            <p className="mt-1 text-[10.5px] text-[#98A2B3]">{when(data.history_until)}-এর আগের অংশ: শুধু অতিথির AI উত্তরের টোকেন (তাদের লগ থেকে, "সিস্টেম")। এর পর থেকে সব AI কল — কে, কোন মডেল — গোনা হচ্ছে।</p>
          )}

          <div className="mt-4 grid gap-4 lg:grid-cols-[3fr_2fr]">
            <div className="min-w-0">
              <p className="mb-1 text-xs font-bold text-[#344054]">ইউজার অনুযায়ী</p>
              <div className="overflow-x-auto rounded-lg border border-[#EAECF0]">
                <table className="w-full min-w-[30rem] text-left text-[11.5px]">
                  <thead className="bg-[#F9FAFB] text-[#667085]">
                    <tr><th className="px-2 py-1.5 font-semibold">ইউজার</th><th className="px-2 py-1.5 font-semibold">কোন মডেল (টোকেন)</th><th className="px-2 py-1.5 text-right font-semibold">কল</th><th className="px-2 py-1.5 text-right font-semibold">টোকেন</th><th className="px-2 py-1.5 font-semibold">শেষ ব্যবহার</th></tr>
                  </thead>
                  <tbody>
                    {data.users.map((u) => (
                      <tr key={u.id} className="border-t border-[#F2F4F7] align-top">
                        <td className="px-2 py-1.5">
                          <button type="button" onClick={() => setPerson(person === u.id ? "" : u.id)} className="text-left font-semibold text-[#1D3FA8] hover:underline"
                            title={person === u.id ? "সবাইকে দেখুন" : "শুধু এই ইউজার"}>{u.name}</button>
                          <div className="text-[10.5px] text-[#667085]">{u.tasks.slice(0, 2).map((t) => t.label).join(" · ")}</div>
                        </td>
                        <td className="px-2 py-1.5">
                          <div className="flex flex-wrap gap-1">
                            {Object.entries(u.models).sort((a, b) => b[1] - a[1]).map(([m, n]) => (
                              <span key={m} className="rounded bg-[#F4EBFF] px-1.5 py-0.5 text-[10.5px] text-[#53389E]">{m} · {short(n)}</span>
                            ))}
                          </div>
                        </td>
                        <td className="px-2 py-1.5 text-right tabular-nums">{short(u.calls)}{u.failed ? <span className="text-[#B42318]"> ({short(u.failed)} ব্যর্থ)</span> : ""}</td>
                        <td className="px-2 py-1.5 text-right font-semibold tabular-nums">{short(u.tokens)}</td>
                        <td className="px-2 py-1.5 text-[#667085]">{when(u.last)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
            <div className="min-w-0">
              <p className="mb-1 text-xs font-bold text-[#344054]">মডেল অনুযায়ী</p>
              {data.models.map((m, i) => {
                const max = Math.max(1, ...data.models.map((x) => x.tokens));
                return (
                  <div key={m.model} className="mt-1.5">
                    <div className="flex justify-between gap-2 text-[11px]">
                      <button type="button" onClick={() => setModel(model === m.model ? "" : m.model)} className="truncate text-left text-[#344054] hover:underline" title={m.model}>{m.model}</button>
                      <span className="shrink-0 tabular-nums text-[#667085]">{short(m.tokens)} · {short(m.calls)} কল · {bn(m.people)} জন</span>
                    </div>
                    <div className="mt-0.5 h-1.5 overflow-hidden rounded-full bg-[#F2F4F7]">
                      <div className="h-full rounded-full" style={{ width: `${Math.max(2, (m.tokens / max) * 100)}%`, background: PALETTE[i % PALETTE.length] }} />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </>
      )}
    </section>
  );
}
