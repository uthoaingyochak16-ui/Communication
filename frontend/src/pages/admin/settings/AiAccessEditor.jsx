import { useMemo, useState } from "react";

// Settings → Partner API & MCP: what an outside AI agent with this key may do in the AI section (scope "ai_section").
// Per part (Q&A, variables, sheets, files, topic documents, teaching, reply settings): which operations, and all items
// or only the picked ones. The server cleans the rule again (ai_section_api.clean_rule); the key's maker's own
// permissions stay the ceiling.

function ItemPicker({ items, picked, onChange }) {
  const [q, setQ] = useState("");
  const shown = useMemo(() => {
    const t = q.trim().toLowerCase();
    return (t ? items.filter((i) => `${i.label} ${i.id}`.toLowerCase().includes(t)) : items).slice(0, 200);
  }, [items, q]);
  const set = new Set(picked);
  return (
    <div className="mt-1.5 rounded-lg border border-[#E4E7EC] bg-white p-2">
      <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="খুঁজুন…" aria-label="খুঁজুন"
        className="mb-1.5 h-7 w-full rounded-md border border-[#D0D5DD] px-2 text-xs outline-none focus:border-[#2554C7]" />
      {items.length === 0 ? <p className="py-2 text-center text-[11px] text-[#98A2B3]">কিছু নেই</p> : (
        <ul className="max-h-40 space-y-0.5 overflow-y-auto">
          {shown.map((i) => (
            <li key={i.id}>
              <label className="flex items-center gap-2 rounded px-1 py-0.5 text-[11px] hover:bg-[#F9FAFB]">
                <input type="checkbox" checked={set.has(i.id)}
                  onChange={() => onChange(set.has(i.id) ? picked.filter((x) => x !== i.id) : [...picked, i.id])} />
                <span className="min-w-0 flex-1 truncate text-[#344054]">{i.label || "—"}</span>
                <code className="text-[10px] text-[#98A2B3]">#{i.id}</code>
              </label>
            </li>
          ))}
        </ul>
      )}
      <p className="mt-1 text-[10px] text-[#667085]">{picked.length}টি বাছাই করা{items.length > 200 && !q ? " · বাকিগুলো খুঁজে নিন" : ""}</p>
    </div>
  );
}

export default function AiAccessEditor({ value, onChange, meta }) {
  const rule = value || {};
  if (!meta) return <p className="text-xs text-[#667085]">লোড হচ্ছে…</p>;
  const put = (key, item) => {
    const next = { ...rule };
    if (!item || !item.ops.length) delete next[key];
    else next[key] = item;
    onChange(next);
  };
  return (
    <div className="space-y-2">
      {meta.targets.map((t) => {
        const item = rule[t.key];
        const ops = item?.ops || [];
        const ids = item?.ids ?? "all";
        return (
          <div key={t.key} className={`rounded-lg border p-2.5 text-xs ${item ? "border-[#84ADFF] bg-[#F5F8FF]" : "border-[#E4E7EC]"}`}>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <span className="min-w-36 font-bold text-[#101828]" title={t.about}>{t.label}</span>
              {t.ops.map((op) => (
                <label key={op} className="inline-flex items-center gap-1 text-[#344054]">
                  <input type="checkbox" checked={ops.includes(op)}
                    onChange={() => put(t.key, { ops: ops.includes(op) ? ops.filter((o) => o !== op) : [...ops, op], ids })} />
                  {meta.op_labels[op]}
                </label>
              ))}
            </div>
            {item && t.has_ids && (
              <div className="mt-1.5">
                <div className="flex flex-wrap gap-3 text-[11px] text-[#344054]">
                  <label className="inline-flex items-center gap-1"><input type="radio" name={`ids-${t.key}`} checked={ids === "all"}
                    onChange={() => put(t.key, { ops, ids: "all" })} /> সবগুলো</label>
                  <label className="inline-flex items-center gap-1"><input type="radio" name={`ids-${t.key}`} checked={ids !== "all"}
                    onChange={() => put(t.key, { ops, ids: [] })} /> শুধু বাছাই করা{t.key === "teach" || t.key === "topic" ? " (id দিন)" : ""}</label>
                </div>
                {ids !== "all" && (t.items.length || !["teach", "topic"].includes(t.key) ? (
                  <ItemPicker items={t.items} picked={ids} onChange={(next) => put(t.key, { ops, ids: next })} />
                ) : (
                  <input className="mt-1.5 h-7 w-full rounded-md border border-[#D0D5DD] px-2 text-xs" placeholder="id, কমা দিয়ে (যেমন 12, 15)"
                    value={ids.join(", ")} onChange={(e) => put(t.key, { ops, ids: e.target.value.split(/[,\s]+/).filter(Boolean) })} />
                ))}
                {ids !== "all" && ops.includes("create") && <p className="mt-1 text-[10px] text-[#B54708]">শুধু বাছাই করা হলে নতুন যোগ করা যায় না (শিটে বাছাই করা শিটের ভেতরে সারি যোগ করা যায়)।</p>}
              </div>
            )}
          </div>
        );
      })}
      <p className="text-[10px] text-[#667085]">মুছে ফেলা সবসময় ফেরানো যায় (soft delete); প্রতিটি পরিবর্তন ইতিহাস ও অডিট লগে থাকে। key যিনি বানিয়েছেন তাঁর অনুমতির বেশি এজেন্ট কখনো পায় না। AI-এর কী / মডেল ও অ্যাক্সেস কন্ট্রোল বোর্ড কখনো খোলা যায় না।</p>
    </div>
  );
}
