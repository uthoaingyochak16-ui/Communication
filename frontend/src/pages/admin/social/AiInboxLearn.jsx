import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { addAiQaWording, createAiQa, listInboxQuestions } from "../../../api/social.js";
import { Badge, Btn, ErrorLine, INPUT, errorText } from "../ui.jsx";
import { EmptyState, Loading, SearchBox } from "./TeachKit.jsx";
import { FOCUS, bn } from "./teachUtil.js";

// AI-কে শেখানো → উত্তর বাকি প্রশ্ন → "ইনবক্সে স্টাফ যেগুলোর উত্তর দিয়েছেন": the questions guests really asked in the
// Social Inbox. For each one:
//  * the AI already has a fitting entry → teach it this wording too (one click),
//  * it has none → write the answer (the reply a staff member gave is filled in) and add it as a new entry.

function Row({ item, category, canManage }) {
  const [answer, setAnswer] = useState(item.answer || "");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  const [open, setOpen] = useState(false);
  const m = item.match;

  async function act(kind) {
    setBusy(kind);
    setError("");
    try {
      if (kind === "wording") {
        await addAiQaWording(m.id, item.question);
        setDone("এই প্রশ্নের ধরন আগের উত্তরের সাথে যুক্ত হয়েছে");
      } else {
        await createAiQa({ question: item.question, answer: answer.trim(), category, keywords: "" });
        setDone("নতুন প্রশ্নোত্তর হিসেবে যোগ হয়েছে");
      }
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy("");
    }
  }

  return (
    <li className="rounded-xl border border-[#E4E7EC] bg-white p-4" data-testid="inbox-question">
      <div className="flex items-start gap-3">
        <span className="mt-0.5 flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-full bg-[#EEF4FF] text-[#2554C7]" aria-hidden="true">
          <i className="ti ti-message-question text-base" />
        </span>
        <div className="min-w-0 flex-1">
          <p className="break-words text-sm font-semibold leading-6 text-[#101828]">“{item.question}”</p>
          <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
            {item.known ? <Badge tone="teal">AI জানে</Badge> : <Badge tone="amber">AI জানে না</Badge>}
            {item.count > 1 && <Badge tone="blue">{bn(item.count)} বার</Badge>}
          </div>
        </div>
        <Link to={`/admin/social?tab=inbox&c=${item.contact_id}`} title="কথোপকথন খুলুন" aria-label="কথোপকথন খুলুন"
          className={`inline-flex h-11 flex-shrink-0 items-center gap-1.5 rounded-lg px-2.5 text-xs font-semibold text-[#2554C7] hover:bg-[#EEF4FF] sm:h-9 ${FOCUS}`}>
          <i className="ti ti-external-link text-base" aria-hidden="true" /><span className="hidden sm:inline">কথোপকথন</span>
        </Link>
      </div>

      {m && (
        <div className="mt-3 rounded-lg bg-[#F9FAFB] px-3 py-2.5 sm:ml-11">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="min-w-0 text-xs text-[#667085]">
              নলেজে সবচেয়ে কাছের <span className="font-semibold tabular-nums text-[#344054]">({bn(Math.round(m.score * 100))}% মিল)</span>
            </p>
            <button type="button" className={`min-h-[32px] rounded-md px-2 text-xs font-semibold text-[#2554C7] hover:bg-[#EEF4FF] ${FOCUS}`}
              onClick={() => setOpen((v) => !v)} aria-expanded={open}>
              {open ? "উত্তর লুকান" : "উত্তর দেখুন"}
            </button>
          </div>
          <p className="mt-0.5 break-words text-[13px] font-medium text-[#344054]">{m.question.slice(0, 160)}</p>
          {open && <p className="mt-2 whitespace-pre-wrap border-t border-[#EAECF0] pt-2 text-[13px] leading-6 text-[#475467]">{m.answer}</p>}
        </div>
      )}

      {done ? (
        <p role="status" className="mt-3 flex items-center gap-1.5 text-[13px] font-semibold text-[#067647] sm:ml-11"><i className="ti ti-circle-check" aria-hidden="true" />{done}</p>
      ) : canManage && (
        <div className="mt-3 space-y-2 border-t border-[#F2F4F7] pt-3 sm:ml-11">
          <label className="block text-[13px] font-semibold text-[#344054]">সঠিক উত্তর
            {item.answer && <span className="mt-0.5 block text-xs font-normal text-[#667085]">স্টাফ তখন যা লিখেছিলেন তা বসানো আছে — দরকার হলে ঠিক করে নিন।</span>}
            <textarea className={`${INPUT} mt-1.5 min-h-20 leading-6`} value={answer} onChange={(e) => setAnswer(e.target.value)}
              placeholder={item.answer ? "" : "সঠিক উত্তর লিখুন"} />
          </label>
          <div className="flex flex-col gap-2 sm:flex-row sm:justify-end">
            {m && (
              <Btn variant="outline" className="min-h-[40px] px-4" disabled={!!busy} onClick={() => act("wording")}
                title="নতুন উত্তর লাগবে না — আগের উত্তরটিই এই ধরনের প্রশ্নে দেবে">
                <i className="ti ti-link text-base" aria-hidden="true" />{busy === "wording" ? "যোগ হচ্ছে…" : "আগের উত্তরটাই ঠিক"}
              </Btn>
            )}
            <Btn className="min-h-[40px] px-4" disabled={!!busy || answer.trim().length < 2} onClick={() => act("new")}>
              <i className="ti ti-plus text-base" aria-hidden="true" />{busy === "new" ? "যোগ হচ্ছে…" : "নতুন প্রশ্নোত্তর যোগ"}
            </Btn>
          </div>
          <ErrorLine>{error}</ErrorLine>
        </div>
      )}
    </li>
  );
}

export default function AiInboxLearn({ canManage, onTotal }) {
  const [data, setData] = useState(null);
  const [onlyNew, setOnlyNew] = useState(true);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const latest = useRef(0); // only the newest request may fill the list (a slow older answer must not win)
  const load = useCallback(() => {
    const id = latest.current + 1;
    latest.current = id;
    setData(null);
    setError("");
    listInboxQuestions({ only_new: onlyNew || undefined, limit: 300 })
      .then(({ data: d }) => { if (latest.current === id) setData(d); })
      .catch((err) => { if (latest.current === id) setError(errorText(err)); });
  }, [onlyNew]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { if (data) onTotal?.(data.total); }, [data, onTotal]);
  const q = query.trim().toLowerCase();
  const shown = (data?.items || []).filter((x) => !q || x.question.toLowerCase().includes(q));

  return (
    <div className="space-y-3">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg bg-[#F2F4F7] p-0.5" role="group" aria-label="কোন প্রশ্ন দেখাবে">
            {[[true, "AI যেগুলো জানে না"], [false, "সব প্রশ্ন"]].map(([v, label]) => (
              <button key={label} type="button" aria-pressed={onlyNew === v} onClick={() => setOnlyNew(v)}
                className={`min-h-[36px] rounded-md px-3 text-xs font-bold ${FOCUS} ${onlyNew === v ? "bg-white text-[#1D3FA8] shadow-sm" : "text-[#475467] hover:text-[#101828]"}`}>{label}</button>
            ))}
          </div>
          <Btn variant="outline" className="min-h-[36px]" onClick={load} title="আবার খুঁজুন"><i className="ti ti-refresh text-base" aria-hidden="true" />রিফ্রেশ</Btn>
        </div>
        <SearchBox value={query} onChange={setQuery} placeholder="প্রশ্নে খুঁজুন…" />
      </div>
      <ErrorLine>{error}</ErrorLine>
      {!data ? (!error && <Loading text="ইনবক্সের প্রশ্ন খোঁজা হচ্ছে…" />) : data.items.length === 0 ? (
        <EmptyState icon="ti-mood-check" title={onlyNew ? "অতিথিদের সব প্রশ্নের উত্তর নলেজে আছে" : "ইনবক্সে কোনো প্রশ্ন পাওয়া যায়নি"} />
      ) : shown.length === 0 ? (
        <EmptyState icon="ti-search-off" title="কিছু পাওয়া যায়নি" text="অন্য শব্দে খুঁজুন।" />
      ) : (
        <ul className="space-y-2.5" aria-label="অতিথিদের প্রশ্ন">
          {shown.map((it) => <Row key={it.question} item={it} category={data.category} canManage={canManage} />)}
        </ul>
      )}
    </div>
  );
}
