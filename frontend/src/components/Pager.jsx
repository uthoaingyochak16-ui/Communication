/**
 * Compact pager for part-by-part lists: "51–100 / 10,000+   ‹ আগের  পরের ›".
 * `list` is the object returned by usePagedList.
 */
export function formatTotal(list) {
  if (list.total == null) return "";
  const n = list.total.toLocaleString("en-US");
  if (list.capped) return `${n}+`;
  if (list.estimated) return `≈${n}`;
  return n;
}

export default function Pager({ list, pageSize, className = "", compact = false }) {
  // On the first page there is nothing to paginate until the server has a
  // following page. Keeping the control out of short lists also avoids a
  // misleading "1–n / n" range with disabled Previous/Next buttons.
  if (!list || (list.pageIndex === 0 && !list.hasNext)) return null;
  const size = pageSize || list.rows.length || 0;
  const from = list.rows.length ? list.pageIndex * size + 1 : 0;
  const to = list.pageIndex * size + list.rows.length;
  const total = formatTotal(list);
  const btn = "inline-flex items-center gap-1 rounded-lg border border-[#039855] bg-[#039855] px-2.5 py-1.5 text-[11px] font-bold text-white shadow-sm transition hover:border-[#027A48] hover:bg-[#027A48] disabled:cursor-not-allowed disabled:border-slate-200 disabled:bg-slate-100 disabled:text-slate-400 disabled:shadow-none";
  return (
    <div className={`flex items-center justify-between gap-2 ${className}`}>
      <div className="text-[11px] font-semibold text-slate-500">
        {from.toLocaleString("en-US")}–{to.toLocaleString("en-US")}{total && <span className="text-slate-400"> / {total}</span>}
        {list.refreshing && <span className="ml-2 text-blue-600">…</span>}
      </div>
      <div className="flex items-center gap-1.5">
        {list.pageIndex > 1 && !compact && (
          <button type="button" className={btn} onClick={list.first} title="প্রথম পাতা">«</button>
        )}
        <button type="button" className={btn} onClick={list.prev} disabled={!list.hasPrev}>‹ {compact ? "" : "আগের"}</button>
        <span className="min-w-[2ch] text-center text-[11px] font-black text-slate-700">{list.pageIndex + 1}</span>
        <button type="button" className={btn} onClick={list.next} disabled={!list.hasNext}>{compact ? "" : "পরের"} ›</button>
      </div>
    </div>
  );
}
