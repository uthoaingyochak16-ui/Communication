import { useState } from "react";
import { Link } from "react-router-dom";
import client from "../../api/guest.js";

// The widget agent's confirmation card (edit / add guest, teach the AI, memory): nothing changes until "হ্যাঁ, করুন".
const STATUS = {
  pending: ["অনুমতির অপেক্ষায় — এখনো কিছু বদলায়নি", "bg-[#FFFAEB] text-[#B54708]"],
  working: ["করা হচ্ছে…", "bg-[#FFFAEB] text-[#B54708]"],
  done: ["সম্পন্ন", "bg-[#ECFDF3] text-[#067647]"],
  failed: ["হয়নি", "bg-[#FEF3F2] text-[#B42318]"],
  cancelled: ["বাতিল", "bg-[#F2F4F7] text-[#475467]"],
  expired: ["সময় শেষ", "bg-[#F2F4F7] text-[#475467]"],
};

function errText(e) {
  const d = e?.response?.data?.detail;
  return typeof d === "string" ? d : "করা গেল না — আবার চেষ্টা করুন।";
}

const VERDICT_CLS = { better: "text-[#067647]", same: "text-[#475467]", changed: "text-[#B54708]", worse: "text-[#B42318]" };

/** A before / after test's rows: question · old reply · new reply · what changed · verdict (agent/try_change.py). */
function TryResults({ rows }) {
  if (!rows?.length) return null;
  return (
    <ol className="mt-2 space-y-2" aria-label="পরীক্ষার ফল">
      {rows.map((r, i) => (
        <li key={i} className="rounded-lg border border-[#EAECF0] bg-white p-2.5 text-xs leading-5">
          <p className="font-semibold text-[#101828]">প্রশ্ন: {r.question}</p>
          {r.old && <p className="mt-1 whitespace-pre-wrap text-[#475467]"><b>আগে:</b> {r.old.reply || "—"}</p>}
          {r.new && <p className="mt-0.5 whitespace-pre-wrap text-[#101828]"><b>{r.old ? "পরে:" : "উত্তর:"}</b> {r.new.reply || "—"}</p>}
          {r.verdict && (
            <p className={`mt-1 font-bold ${VERDICT_CLS[r.verdict] || ""}`}>{r.verdict_bn}{r.what_changed ? ` — ${r.what_changed}` : ""}</p>
          )}
          {!r.new && <p className="mt-1 text-[#667085]">পরিবর্তনসহ উত্তর আসছে…</p>}
        </li>
      ))}
    </ol>
  );
}

export default function AgentActionCard({ run: initial, onDone }) {
  const [run, setRun] = useState(initial);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [tryRun, setTryRun] = useState(null);
  if (!run) return null;
  const isTry = run.action === "try_change" || run.action === "teach_test"; // teach_test = /test: a score, one question per request

  async function runTest() {
    // one reply per request (the proxy cuts a request at 75 s): without, then with the change, question by question
    setBusy("try");
    setError("");
    try {
      let current = run;
      for (let i = 0; i < 60 && current.status === "pending"; i += 1) {
        const { data } = await client.post(`/api/agent/widget/try/${run.id}/next`, null, { timeout: 120000 });
        current = data;
        setRun(data);
      }
      onDone?.(current);
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy("");
    }
  }

  async function makeTest() {
    setBusy("make");
    setError("");
    try {
      const { data } = await client.post(`/api/agent/widget/action/${run.id}/try`);
      setTryRun(data);
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy("");
    }
  }
  const [label, cls] = STATUS[run.status] || [run.status, "bg-[#F2F4F7] text-[#475467]"];

  async function act(kind, choice = "") {
    setBusy(choice || kind);
    setError("");
    try {
      const { data } = await client.post(`/api/agent/widget/action/${run.id}/${kind}`, null, choice ? { params: { choice } } : undefined);
      setRun(data);
      onDone?.(data);
    } catch (e) {
      setError(errText(e));
    } finally {
      setBusy("");
    }
  }

  return (
    <div className="mt-2 w-full whitespace-normal rounded-xl border border-[#FEC84B] bg-[#FFFCF5] p-3 text-left" data-agent-action={run.action}>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <i className="ti ti-shield-check text-[#B54708]" style={{ fontSize: 16 }} aria-hidden="true" />
        <b className="text-sm text-[#101828]">{run.title || "কাজ"}</b>
        <span className={`ml-auto rounded-full px-2 py-0.5 text-[10px] font-semibold ${cls}`}>{label}</span>
      </div>
      <p className="whitespace-pre-wrap break-words rounded-lg bg-white px-3 py-2 text-xs text-[#101828]">{run.preview}</p>
      {isTry && <TryResults rows={run.results} />}
      {run.tested && run.status === "pending" && (
        <p role={run.tested.worse ? "alert" : undefined}
          className={`mt-2 rounded-lg px-2.5 py-1.5 text-xs font-semibold ${run.tested.worse ? "bg-[#FEF3F2] text-[#B42318]" : "bg-[#ECFDF3] text-[#067647]"}`}>
          <i className={`ti ${run.tested.worse ? "ti-alert-triangle" : "ti-flask"} mr-1`} aria-hidden="true" />{run.tested.summary}
        </p>
      )}
      {run.result && run.status !== "pending" && (
        <p className={`mt-2 whitespace-pre-wrap text-xs font-semibold ${run.status === "done" ? "text-[#067647]" : "text-[#B42318]"}`}>{run.result}</p>
      )}
      {run.link && run.status === "done" && (
        <Link to={run.link} className="mt-1 inline-block text-xs font-bold text-[#2554C7] underline">খুলে দেখুন</Link>
      )}
      {error && <p role="alert" className="mt-2 text-xs font-semibold text-[#B42318]">{error}</p>}
      {run.status === "pending" && isTry && (
        <div className="mt-2 flex items-center justify-end gap-2">
          <button type="button" disabled={Boolean(busy)} onClick={() => act("cancel")}
            className="h-8 rounded-lg border border-[#D0D5DD] bg-white px-3 text-xs font-semibold text-[#344054] hover:bg-[#F9FAFB]">বাতিল</button>
          <button type="button" disabled={Boolean(busy)} onClick={runTest}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[#2554C7] px-3 text-xs font-bold text-white hover:bg-[#1D3FA8] disabled:opacity-40">
            <i className={`ti ${busy === "try" ? "ti-loader-2 animate-spin" : "ti-player-play"}`} aria-hidden="true" />
            {busy === "try" ? `পরীক্ষা চলছে…${run.total ? ` ${run.results?.length || 0}/${run.total}` : ""}` : "পরীক্ষা চালান"}
          </button>
        </div>
      )}
      {run.status === "pending" && !isTry && (
        <div className="mt-2 flex flex-wrap items-center justify-end gap-2">
          {run.action === "teach_save" && !tryRun && (
            <button type="button" disabled={Boolean(busy)} onClick={makeTest}
              className="mr-auto inline-flex h-8 items-center gap-1.5 rounded-lg border border-[#84ADFF] bg-white px-3 text-xs font-semibold text-[#1D3FA8] hover:bg-[#EEF4FF] disabled:opacity-40">
              <i className={`ti ${busy === "make" ? "ti-loader-2 animate-spin" : "ti-flask"}`} aria-hidden="true" />আগে পরীক্ষা করুন
            </button>
          )}
          <button type="button" disabled={Boolean(busy)} onClick={() => act("cancel")}
            className="h-8 rounded-lg border border-[#D0D5DD] bg-white px-3 text-xs font-semibold text-[#344054] hover:bg-[#F9FAFB]">বাতিল</button>
          {run.choices?.length ? run.choices.map((choice, i) => (
            // a card with choices (a rule like an older one): the person picks — replace it, or keep both
            <button key={choice} type="button" disabled={Boolean(busy)} onClick={() => act("confirm", choice)}
              className={`inline-flex h-8 items-center gap-1.5 rounded-lg px-3 text-xs font-bold disabled:opacity-40 ${i === 0
                ? "bg-[#039855] text-white hover:bg-[#027A48]" : "border border-[#039855] bg-white text-[#027A48] hover:bg-[#ECFDF3]"}`}>
              <i className={`ti ${busy === choice ? "ti-loader-2 animate-spin" : (i === 0 ? "ti-replace" : "ti-copy")}`} aria-hidden="true" />
              {run.choice_labels?.[i] || choice}
            </button>
          )) : (
          <button type="button" disabled={Boolean(busy)} onClick={() => act("confirm")}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[#039855] px-3 text-xs font-bold text-white hover:bg-[#027A48] disabled:opacity-40">
            <i className={`ti ${busy === "confirm" ? "ti-loader-2 animate-spin" : "ti-check"}`} aria-hidden="true" />হ্যাঁ, করুন
          </button>
          )}
        </div>
      )}
      {tryRun && (
        <AgentActionCard run={tryRun} onDone={(done) => {
          // the test wrote its result onto this card: show it here too, before "হ্যাঁ, করুন"
          if (done?.status === "done") setRun((r) => ({ ...r, tested: { summary: done.result, worse: /খারাপ/.test(done.result || "") } }));
        }} />
      )}
    </div>
  );
}

/** Pages from OUTSIDE the app the agent read or found (read_web_page, web_search) — always shown, so the person knows what is not our data. */
/** "মনে রাখলাম": what the agent saved in the person's own AI memory this turn (it saves by itself). */
function MemorySaved({ blocks }) {
  const seen = new Set();
  const notes = (blocks || []).filter((b) => b?.type === "memory_saved" && b.text)
    .filter((b) => !seen.has(`${b.label}|${b.text}`) && seen.add(`${b.label}|${b.text}`));
  if (!notes.length) return null;
  return (
    <div className="mt-2 space-y-1 whitespace-normal text-left" data-testid="memory-saved">
      {notes.map((b) => (
        <p key={`${b.label}|${b.text}`} className="flex items-start gap-1.5 rounded-lg bg-[#F4F3FF] px-2.5 py-1.5 text-[11.5px] text-[#5925DC]"
          title={b.label ? "AI নিজে রেখেছে — দেখতে / বদলাতে: AI এজেন্ট → AI-কে শেখানো" : "AI নিজে মনে রেখেছে — মুছতে: পূর্ণ পাতার AI চ্যাট → মেমরি"}>
          <i className={`ti ${b.label ? "ti-database" : "ti-brain"} mt-0.5`} aria-hidden="true" />
          <span><b>{b.label || "মনে রাখলাম"}:</b> {b.text}</span>
        </p>
      ))}
    </div>
  );
}

export function WebSources({ blocks }) {
  const seen = new Set();
  const list = (blocks || []).filter((b) => b?.type === "web_source" && b.url && !seen.has(b.url) && seen.add(b.url));
  if (!list.length) return <MemorySaved blocks={blocks} />;
  return (
    <>
    <MemorySaved blocks={blocks} />
    <div className="mt-2 whitespace-normal rounded-xl border border-[#FEDF89] bg-[#FFFAEB] p-2.5 text-left">
      <p className="text-[11px] font-bold text-[#B54708]">
        <i className="ti ti-world mr-1" aria-hidden="true" />বাইরের উৎস (সফটওয়্যারের ডেটা নয়)
      </p>
      <ul className="mt-1 space-y-0.5">
        {list.map((b) => (
          <li key={b.url} className="truncate text-xs">
            <a href={b.url} target="_blank" rel="noopener noreferrer nofollow" className="text-[#2554C7] hover:underline">{b.title || b.url}</a>
          </li>
        ))}
      </ul>
      {/* Google's search suggestions: its terms ask for them beside a grounded answer. No scripts run in the frame. */}
      {(blocks || []).filter((b) => b?.type === "web_suggestions" && b.html).map((b, i) => (
        <iframe key={i} title="Google সার্চের পরামর্শ" srcDoc={`<base target="_blank">${b.html}`} loading="lazy"
          sandbox="allow-popups allow-popups-to-escape-sandbox" className="mt-2 h-14 w-full border-0" />
      ))}
    </div>
    </>
  );
}

/** One button per page (bug 19 Dec 2026: the same page came 4 times, one per round): the first block for a page
 *  path stays, later ones for the same path are dropped. Other blocks are kept as they are. */
export function uniquePageBlocks(blocks) {
  const seen = new Set();
  return (blocks || []).filter((b) => {
    if (b?.type !== "open_page") return true;
    const key = String(b.to || "").split("?")[0];
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

/** "Open this page?" — the page opens only when the person presses the button. */
export function OpenPageCard({ to, label, why, onOpen }) {
  return (
    <div className="mt-2 flex w-full items-center gap-2 whitespace-normal rounded-xl border border-[#B2CCFF] bg-[#F5F8FF] p-2.5 text-left" data-open-page={to}>
      <i className="ti ti-external-link text-[#2554C7]" aria-hidden="true" />
      <div className="min-w-0 flex-1">
        <p className="truncate text-xs font-bold text-[#101828]">{label}</p>
        {why && <p className="text-[11px] text-[#667085]">{why}</p>}
      </div>
      <button type="button" onClick={() => onOpen?.(to)}
        className="flex-shrink-0 rounded-lg bg-[#2554C7] px-2.5 py-1.5 text-[11px] font-bold text-white hover:bg-[#1D45A6]">খুলুন</button>
    </div>
  );
}
