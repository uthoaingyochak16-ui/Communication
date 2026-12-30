import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { answerAiUnanswered, listAiUnanswered, markAiUnanswered } from "../../../api/social.js";
import { Badge, Btn, ErrorLine, INPUT, errorText } from "../ui.jsx";
import useDraft from "../../../hooks/useDraft.js";
import { timeLabel } from "./socialData.js";
import { LearnModal } from "./AiLearnPages.jsx";
import AiInboxLearn from "./AiInboxLearn.jsx";
import { EmptyState, Loading, Notice, SearchBox, TeachTabs } from "./TeachKit.jsx";
import { FOCUS, bn } from "./teachUtil.js";

// AI-কে শেখানো → উত্তর বাকি প্রশ্ন (redesigned 18 Dec 2026, user: "ai answer baki page te notun kore design koro").
// A work desk instead of a list of cards + a pop-up:
//   * on top: what is waiting (open, asked again and again, a staff reply exists, new today) — each figure filters
//   * left: the questions (most asked first, or newest), with reason / search filters; ↑ ↓ move through them
//   * right: the chosen question in full — what the AI said, the staff reply (one click puts it in), and the answer
//     form right there; after "নলেজে যোগ" / "বাদ দিন" the next question opens by itself
//   * a phone: the list, then the question on its own screen with a back button
// The old test chat is the AI chat's "অতিথি হয়ে টেস্ট" mode (pages/admin/AiChatPage.jsx).
const REASON = {
  no_match: { label: "নলেজে নেই", tone: "amber" },
  no_data: { label: "AI তথ্য পায়নি", tone: "amber" },
  not_grounded: { label: "নিশ্চিত উত্তর লিখতে পারেনি", tone: "amber" },
  only_link: { label: "শুধু লিংক দিয়েছে", tone: "blue" },
  model_failed: { label: "AI মডেল কাজ করেনি", tone: "red" },
};
const reasonOf = (item) => REASON[item.reason] || { label: item.reason || "উত্তর পায়নি", tone: "gray" };
const CHANNEL = { messenger: "Messenger", whatsapp: "WhatsApp", instagram: "Instagram", telegram: "Telegram" };
const SORTS = [["count", "সবচেয়ে বেশি এসেছে"], ["new", "নতুন আগে"]];
const sameDay = (iso) => {
  if (!iso) return false;
  const d = new Date(iso);
  const now = new Date();
  return d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth() && d.getDate() === now.getDate();
};

/** The figures on top: each one is also a filter (a second click clears it). */
function Summary({ items, focus, onFocus }) {
  const figures = [
    { key: "", label: "উত্তর বাকি", value: items.length, icon: "ti-help-hexagon", tone: "text-[#B54708]", bg: "bg-[#FFFAEB]" },
    { key: "repeat", label: "বারবার এসেছে", value: items.filter((x) => x.count > 1).length, icon: "ti-repeat", tone: "text-[#C11574]", bg: "bg-[#FDF2FA]" },
    { key: "staff", label: "স্টাফের উত্তর আছে", value: items.filter((x) => x.suggestion).length, icon: "ti-message-check", tone: "text-[#0B6E63]", bg: "bg-[#E6F7F5]" },
    { key: "today", label: "আজ এসেছে", value: items.filter((x) => sameDay(x.created_at)).length, icon: "ti-clock", tone: "text-[#1D3FA8]", bg: "bg-[#EEF4FF]" },
  ];
  return (
    <div className="grid grid-cols-2 gap-2 lg:grid-cols-4" role="group" aria-label="সারাংশ — চাপলে সেগুলোই দেখাবে">
      {figures.map((f) => {
        const on = focus === f.key;
        return (
          <button key={f.label} type="button" aria-pressed={on} onClick={() => onFocus(on ? "" : f.key)} data-testid={`ua-figure-${f.key || "open"}`}
            className={`flex min-w-0 items-center gap-3 rounded-xl border px-3 py-2.5 text-left motion-safe:transition-colors motion-safe:duration-150 ${FOCUS} ${
              on ? "border-[#84ADFF] bg-[#F5F8FF]" : "border-[#E4E7EC] bg-white hover:border-[#D0D5DD]"}`}>
            <span className={`flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-lg ${f.bg} ${f.tone}`} aria-hidden="true">
              <i className={`ti ${f.icon} text-lg`} />
            </span>
            <span className="min-w-0">
              <span className="block truncate text-[11px] font-medium text-[#667085]">{f.label}</span>
              <span className={`block text-lg font-bold tabular-nums leading-6 ${f.tone}`}>{bn(f.value)}</span>
            </span>
          </button>
        );
      })}
    </div>
  );
}

/** One question in the list (left). */
function QuestionRow({ item, active, onPick }) {
  const reason = reasonOf(item);
  return (
    <li>
      <button type="button" onClick={onPick} aria-current={active ? "true" : undefined} data-testid="unanswered-item"
        className={`flex w-full items-start gap-3 border-l-[3px] px-3 py-3 text-left motion-safe:transition-colors motion-safe:duration-150 ${FOCUS} ${
          active ? "border-l-[#2554C7] bg-[#F5F8FF]" : "border-l-transparent hover:bg-[#F9FAFB]"}`}>
        <span className="min-w-0 flex-1">
          <span className={`line-clamp-2 break-words text-[13px] leading-5 ${active ? "font-semibold text-[#101828]" : "font-medium text-[#344054]"}`}>{item.text}</span>
          <span className="mt-1.5 flex flex-wrap items-center gap-1.5">
            <Badge tone={reason.tone}>{reason.label}</Badge>
            {item.suggestion && <Badge tone="teal"><i className="ti ti-message-check mr-0.5" aria-hidden="true" />স্টাফের উত্তর</Badge>}
            <span className="text-[11px] text-[#98A2B3]">{timeLabel(item.created_at)}</span>
          </span>
        </span>
        {item.count > 1 && (
          <span className="mt-0.5 flex-shrink-0 rounded-full bg-[#FDF2FA] px-2 py-0.5 text-[11px] font-bold tabular-nums text-[#C11574]" title={`${bn(item.count)} বার এসেছে`}>
            ×{bn(item.count)}
          </span>
        )}
      </button>
    </li>
  );
}

/** The chosen question in full, with the answer form (right). */
function QuestionDesk({ item, status, canManage, onBack, onDone, onSkill, onMark }) {
  const [answer, setAnswer, answerDraft] = useDraft(`social-ai-teach:${item.id}`, item.suggestion || ""); // the staff reply is put in first (as before)
  const [keywords, setKeywords] = useState("");
  const [category, setCategory] = useState("শেখানো উত্তর");
  const [more, setMore] = useState(false);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const reason = reasonOf(item);
  const open = status === "open";

  async function save() {
    setBusy("save");
    setError("");
    try {
      const { data } = await answerAiUnanswered(item.id, { answer: answer.trim(), keywords: keywords.trim(), category: category.trim() });
      answerDraft.clear();
      onDone(data.closed > 1 ? `উত্তর যোগ হয়েছে — একই ধরনের ${bn(data.closed)}টি প্রশ্ন বন্ধ হলো।` : "উত্তর নলেজে যোগ হয়েছে — AI এখন থেকে এটি ব্যবহার করবে।");
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy("");
    }
  }
  async function mark(action) {
    setBusy(action);
    setError("");
    try {
      await onMark(item, action);
    } catch (err) {
      setError(errorText(err));
      setBusy("");
    }
  }

  return (
    <article className="flex min-h-0 flex-col" aria-label="বাছাই করা প্রশ্ন" data-testid="unanswered-desk">
      <div className="flex items-center gap-2 border-b border-[#F2F4F7] px-4 py-2.5 lg:hidden">
        <button type="button" onClick={onBack} className={`inline-flex min-h-[40px] items-center gap-1.5 rounded-lg px-2 text-[13px] font-semibold text-[#2554C7] hover:bg-[#EEF4FF] ${FOCUS}`}>
          <i className="ti ti-arrow-left text-base" aria-hidden="true" />সব প্রশ্ন
        </button>
      </div>
      <div className="space-y-4 p-4 sm:p-5">
        <div>
          <p className="text-[11px] font-bold uppercase tracking-wide text-[#667085]">অতিথির প্রশ্ন</p>
          <h3 className="mt-1 break-words text-[17px] font-bold leading-7 text-[#101828]">“{item.text}”</h3>
          <div className="mt-2 flex flex-wrap items-center gap-1.5 text-xs text-[#667085]">
            <Badge tone={reason.tone}>{reason.label}</Badge>
            {item.count > 1 && <Badge tone="pink">{bn(item.count)} বার এসেছে</Badge>}
            {item.channel && <span className="rounded-full bg-[#F2F4F7] px-2 py-0.5 text-[11px] font-semibold text-[#475467]">{CHANNEL[item.channel] || item.channel}</span>}
            <span>শেষবার {timeLabel(item.created_at)}</span>
            {item.first_at && item.count > 1 && <span>· প্রথম {timeLabel(item.first_at)}</span>}
            {item.contact_id && (
              <Link to={`/admin/social?tab=inbox&c=${item.contact_id}`} className={`ml-auto inline-flex min-h-[32px] items-center gap-1 rounded-md px-2 font-semibold text-[#2554C7] hover:bg-[#EEF4FF] ${FOCUS}`}>
                <i className="ti ti-external-link" aria-hidden="true" />কথোপকথন
              </Link>
            )}
          </div>
        </div>

        {item.reply && (
          <div className="rounded-xl border border-[#EAECF0] bg-[#F9FAFB] px-3.5 py-3">
            <p className="flex items-center gap-1.5 text-xs font-bold text-[#475467]"><i className="ti ti-robot" aria-hidden="true" />AI তখন বলেছিল</p>
            <p className="mt-1 whitespace-pre-wrap break-words text-[13px] leading-6 text-[#475467]">{item.reply}</p>
          </div>
        )}
        {item.suggestion && open && (
          <div className="rounded-xl border border-[#B2E5DF] bg-[#F0FBF9] px-3.5 py-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="flex items-center gap-1.5 text-xs font-bold text-[#0B6E63]"><i className="ti ti-message-check" aria-hidden="true" />ইনবক্সে স্টাফ যা উত্তর দিয়েছিলেন</p>
              {canManage && (
                <button type="button" onClick={() => setAnswer(item.suggestion)} data-testid="use-staff-answer"
                  className={`inline-flex min-h-[32px] items-center gap-1 rounded-md px-2 text-xs font-semibold text-[#0B6E63] hover:bg-[#DDF5F1] ${FOCUS}`}>
                  <i className="ti ti-arrow-down" aria-hidden="true" />{answer.trim() === item.suggestion.trim() ? "উত্তরে বসানো আছে" : "উত্তরে বসান"}
                </button>
              )}
            </div>
            <p className="mt-1 whitespace-pre-wrap break-words text-[13px] leading-6 text-[#134E48]">{item.suggestion}</p>
          </div>
        )}

        {!open ? (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#EAECF0] px-3.5 py-3">
            <p className="text-[13px] text-[#475467]">
              {status === "answered" ? <><i className="ti ti-circle-check mr-1 text-[#12B76A]" aria-hidden="true" />উত্তর দেওয়া হয়েছে{item.answered_at ? ` — ${timeLabel(item.answered_at)}` : ""}</>
                : <><i className="ti ti-eye-off mr-1 text-[#667085]" aria-hidden="true" />বাদ দেওয়া হয়েছে</>}
            </p>
            {canManage && <Btn variant="outline" className="min-h-[40px] px-4" disabled={!!busy} onClick={() => mark("reopen")}><i className="ti ti-arrow-back-up text-base" aria-hidden="true" />আবার খুলুন</Btn>}
          </div>
        ) : canManage ? (
          <div className="space-y-3 rounded-xl border border-[#D0D5DD] p-3.5">
            <label className="block text-[13px] font-semibold text-[#344054]" htmlFor={`ua-answer-${item.id}`}>সঠিক উত্তর</label>
            <textarea id={`ua-answer-${item.id}`} className={`${INPUT} min-h-32 leading-6`} value={answer} onChange={(e) => setAnswer(e.target.value)}
              placeholder="অতিথিকে AI যা বলবে, সেটি লিখুন" data-testid="ua-answer" />
            <button type="button" onClick={() => setMore((v) => !v)} aria-expanded={more}
              className={`inline-flex min-h-[32px] items-center gap-1 rounded-md px-1 text-xs font-semibold text-[#475467] hover:text-[#101828] ${FOCUS}`}>
              <i className={`ti ${more ? "ti-chevron-up" : "ti-chevron-down"}`} aria-hidden="true" />একই প্রশ্নের অন্য রূপ ও বিভাগ (ঐচ্ছিক)
            </button>
            {more && (
              <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_12rem]">
                <label className="block text-xs font-semibold text-[#344054]">অন্য রূপ (" / " দিয়ে আলাদা)
                  <input className={`${INPUT} mt-1`} maxLength={500} value={keywords} onChange={(e) => setKeywords(e.target.value)} placeholder="যেমন: ফি কত / খরচ কেমন" />
                </label>
                <label className="block text-xs font-semibold text-[#344054]">বিভাগ
                  <input className={`${INPUT} mt-1`} maxLength={60} value={category} onChange={(e) => setCategory(e.target.value)} />
                </label>
              </div>
            )}
            <ErrorLine>{error}</ErrorLine>
            <div className="flex flex-wrap items-center gap-2 border-t border-[#F2F4F7] pt-3 [&>button]:whitespace-nowrap">
              <Btn className="min-h-[40px] px-4" onClick={save} disabled={!!busy || !answer.trim()} data-testid="ua-save">
                <i className="ti ti-school text-base" aria-hidden="true" />{busy === "save" ? "যোগ হচ্ছে…" : "নলেজে যোগ করুন"}
              </Btn>
              <Btn variant="outline" className="min-h-[40px] px-4" disabled={!!busy} onClick={() => onSkill(item)}
                title="এক কথায় উত্তর হয় না — কী জিজ্ঞেস করবে, কী করবে সেই ধাপগুলো শেখান">
                <i className="ti ti-list-numbers text-base" aria-hidden="true" />ধাপ শেখান
              </Btn>
              <Btn variant="ghost" className="min-h-[40px] px-3 text-[#475467] sm:ml-auto" disabled={!!busy} onClick={() => mark("ignore")}
                title="এটি শেখানোর দরকার নেই — তালিকা থেকে সরান (পরে 'বাদ দেওয়া'-তে পাবেন)">
                <i className="ti ti-eye-off text-base" aria-hidden="true" />{busy === "ignore" ? "সরানো হচ্ছে…" : "বাদ দিন"}
              </Btn>
            </div>
          </div>
        ) : (
          <p className="rounded-xl bg-[#F9FAFB] px-3.5 py-3 text-[13px] text-[#667085]">উত্তর শেখাতে নলেজ এডিটের অনুমতি লাগে।</p>
        )}
      </div>
    </article>
  );
}

export function Unanswered({ canManage, onCounts }) {
  const [items, setItems] = useState(null);
  const [status, setStatus] = useState("open");
  const [focus, setFocus] = useState(""); // "" | repeat | staff | today (the figures on top)
  const [reason, setReason] = useState("");
  const [sort, setSort] = useState("count");
  const [query, setQuery] = useState("");
  const [picked, setPicked] = useState(null); // id
  const [phoneDesk, setPhoneDesk] = useState(false); // a phone: the question on its own screen
  const [skillFor, setSkillFor] = useState(null);
  const [note, setNote] = useState("");
  const listRef = useRef(null);

  const load = useCallback(() => {
    listAiUnanswered(status).then((res) => setItems(res.data || [])).catch(() => setItems([]));
  }, [status]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { if (items && status === "open") onCounts?.(items.length); }, [items, status, onCounts]);

  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = (items || []).filter((x) => (!q || (x.text || "").toLowerCase().includes(q))
      && (!reason || x.reason === reason)
      && (focus !== "repeat" || x.count > 1) && (focus !== "staff" || x.suggestion) && (focus !== "today" || sameDay(x.created_at)));
    return [...list].sort((a, b) => (sort === "count" ? (b.count || 1) - (a.count || 1) : 0)
      || String(b.created_at || "").localeCompare(String(a.created_at || "")));
  }, [items, query, reason, focus, sort]);
  const reasons = useMemo(() => [...new Set((items || []).map((x) => x.reason).filter(Boolean))], [items]);
  const current = shown.find((x) => x.id === picked) || (phoneDesk ? null : shown[0]) || null;

  // after a question is done, the next one in the list opens
  function advance(text) {
    const at = shown.findIndex((x) => x.id === current?.id);
    const next = shown[at + 1] || shown[at - 1] || null;
    setNote(text);
    setItems((all) => (all || []).filter((x) => x.id !== current?.id));
    setPicked(next?.id ?? null);
    if (!next) setPhoneDesk(false);
    load();
  }
  async function mark(item, action) {
    await markAiUnanswered(item.id, action);
    advance(action === "ignore" ? "প্রশ্নটি বাদ দেওয়া হলো — 'বাদ দেওয়া'-তে পাবেন।" : "প্রশ্নটি আবার খোলা হলো।");
  }
  function onListKey(e) {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    e.preventDefault();
    const at = shown.findIndex((x) => x.id === current?.id);
    const next = shown[Math.min(shown.length - 1, Math.max(0, at + (e.key === "ArrowDown" ? 1 : -1)))];
    if (next) {
      setPicked(next.id);
      listRef.current?.querySelectorAll("button[data-testid='unanswered-item']")[shown.indexOf(next)]?.focus();
    }
  }

  return (
    <div className="space-y-3">
      {status === "open" && items?.length > 0 && <Summary items={items} focus={focus} onFocus={(f) => { setFocus(f); setPicked(null); }} />}
      <div className="flex flex-wrap items-center gap-2">
        <div className="inline-flex rounded-lg bg-[#F2F4F7] p-0.5" role="group" aria-label="অবস্থা">
          {[["open", "উত্তর বাকি"], ["answered", "উত্তর দেওয়া"], ["ignored", "বাদ দেওয়া"]].map(([key, label]) => (
            <button key={key} type="button" aria-pressed={status === key}
              onClick={() => { if (key === status) return; setItems(null); setPicked(null); setFocus(""); setPhoneDesk(false); setStatus(key); }}
              className={`min-h-[36px] whitespace-nowrap rounded-md px-3 text-xs font-bold ${FOCUS} ${status === key ? "bg-white text-[#1D3FA8] shadow-sm" : "text-[#475467] hover:text-[#101828]"}`}>{label}</button>
          ))}
        </div>
        <div className="ml-auto flex min-w-0 flex-1 flex-wrap items-center justify-end gap-2">
          {reasons.length > 1 && (
            <select value={reason} onChange={(e) => { setReason(e.target.value); setPicked(null); }} aria-label="কারণ"
              className={`h-10 w-40 flex-none rounded-lg border border-[#D0D5DD] bg-white px-2.5 text-[13px] text-[#344054] ${FOCUS}`}>
              <option value="">সব কারণ</option>
              {reasons.map((r) => <option key={r} value={r}>{(REASON[r] || { label: r }).label}</option>)}
            </select>
          )}
          <select value={sort} onChange={(e) => setSort(e.target.value)} aria-label="সাজানো"
            className={`h-10 w-44 flex-none rounded-lg border border-[#D0D5DD] bg-white px-2.5 text-[13px] text-[#344054] ${FOCUS}`}>
            {SORTS.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
          </select>
        </div>
      </div>
      <Notice>{note}</Notice>

      {items === null ? <Loading /> : items.length === 0 ? (
        <EmptyState icon={status === "open" ? "ti-mood-check" : "ti-inbox"}
          title={status === "open" ? "এখন উত্তর বাকি এমন কোনো প্রশ্ন নেই" : "এখানে কিছু নেই"}
          text={status === "open" ? "AI কোনো প্রশ্নের উত্তর না জানলে সেটি এখানে আসবে — তখন উত্তর বা ধাপ শিখিয়ে দিন।" : ""} />
      ) : (
        <div className="grid overflow-hidden rounded-2xl border border-[#E4E7EC] bg-white lg:grid-cols-[minmax(0,22rem)_minmax(0,1fr)] xl:grid-cols-[minmax(0,26rem)_minmax(0,1fr)]">
          <div className={`min-w-0 border-[#EAECF0] lg:border-r ${phoneDesk ? "hidden lg:block" : ""}`}>
            <div className="border-b border-[#F2F4F7] p-2.5 [&>div]:max-w-none">
              <SearchBox value={query} onChange={(v) => { setQuery(v); setPicked(null); }} placeholder="প্রশ্নে খুঁজুন…" />
            </div>
            <p className="border-b border-[#F2F4F7] px-3 py-2 text-[11px] font-semibold text-[#667085]">
              {bn(shown.length)}টি প্রশ্ন{items.length !== shown.length ? ` (মোট ${bn(items.length)})` : ""} <span className="hidden font-normal lg:inline">· ↑ ↓ দিয়ে বদলান</span>
            </p>
            <ul ref={listRef} onKeyDown={onListKey} aria-label="উত্তর বাকি প্রশ্ন"
              className="divide-y divide-[#F2F4F7] lg:max-h-[calc(100vh-17rem)] lg:overflow-y-auto">
              {shown.length === 0 && (
                <li className="px-4 py-8 text-center text-[13px] text-[#667085]">
                  কিছু পাওয়া যায়নি।{" "}
                  <button type="button" className={`font-semibold text-[#2554C7] hover:underline ${FOCUS}`}
                    onClick={() => { setQuery(""); setReason(""); setFocus(""); }}>ফিল্টার সরান</button>
                </li>
              )}
              {shown.map((item) => (
                <QuestionRow key={item.id} item={item} active={current?.id === item.id}
                  onPick={() => { setPicked(item.id); setPhoneDesk(true); }} />
              ))}
            </ul>
          </div>
          <div className={`min-w-0 ${phoneDesk ? "" : "hidden lg:block"} lg:max-h-[calc(100vh-15rem)] lg:overflow-y-auto`}>
            {current ? (
              <QuestionDesk key={current.id} item={current} status={status} canManage={canManage}
                onBack={() => setPhoneDesk(false)} onDone={advance} onSkill={setSkillFor} onMark={mark} />
            ) : (
              <p className="p-6 text-center text-sm text-[#667085]">বাঁ দিক থেকে একটি প্রশ্ন বেছে নিন।</p>
            )}
          </div>
        </div>
      )}
      {skillFor && (
        <LearnModal kind="skill" unansweredId={skillFor.id} entry={{ question: skillFor.text, title: "" }}
          onClose={() => setSkillFor(null)}
          onSaved={() => { setSkillFor(null); advance("প্রক্রিয়াটি স্কিল হিসেবে যোগ হয়েছে — AI এখন থেকে ধাপে ধাপে এটি মানবে।"); }} />
      )}
    </div>
  );
}

/** AI-কে শেখানো → উত্তর বাকি প্রশ্ন: one header, one tab row (AI যা জানে না | ইনবক্সে স্টাফ যা উত্তর দিয়েছেন). */
export function LearnPage({ canManage, canInbox }) {
  const [tab, setTab] = useState("unanswered");
  const [open, setOpen] = useState(null);
  const [inboxTotal, setInboxTotal] = useState(null);
  return (
    <div className="space-y-4">
      <TeachTabs label="প্রশ্নের উৎস" value={tab} onChange={setTab} tabs={[
        { key: "unanswered", icon: "ti-robot-off", label: "AI যেগুলোর উত্তর জানে না", count: open },
        { key: "inbox", icon: "ti-messages", label: "ইনবক্সে স্টাফ যেগুলোর উত্তর দিয়েছেন", count: inboxTotal },
      ]} />
      {tab === "unanswered"
        ? <Unanswered canManage={canManage} onCounts={setOpen} />
        : <AiInboxLearn canManage={canInbox} onTotal={setInboxTotal} />}
    </div>
  );
}
