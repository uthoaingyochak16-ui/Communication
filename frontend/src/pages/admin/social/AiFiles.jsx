import { useCallback, useEffect, useRef, useState } from "react";
import { deleteAiFile, getAiFile, listAiFiles, replaceAiFile, updateAiFile, uploadAiFile } from "../../../api/social.js";
import { Badge, Btn, ErrorLine, INPUT, Modal, errorText } from "../ui.jsx";
import MarkdownView from "../../../components/MarkdownView.jsx";

// AI এজেন্ট → নলেজ বেস → ফাইল ও ডকুমেন্ট: add any document; read (and correct) exactly what the AI learned from it.
const ACCEPT = ".pdf,.docx,.xlsx,.pptx,.odt,.csv,.tsv,.txt,.md,.markdown,.html,.htm,.json";
const ICON = { pdf: "ti-file-type-pdf", docx: "ti-file-type-doc", odt: "ti-file-type-doc", xlsx: "ti-file-spreadsheet", csv: "ti-file-spreadsheet",
  tsv: "ti-file-spreadsheet", pptx: "ti-presentation", html: "ti-file-code", htm: "ti-file-code", json: "ti-braces" };
const ext = (name) => (name.split(".").pop() || "").toLowerCase();
const size = (b) => (b >= 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1024))} KB`);

// the file's text is kept as Markdown (# heading, **bold**, - list, 1. list, | table |): "দেখুন" shows it formatted,
// "এডিট" changes the same text — what is saved is exactly what is shown (user, 14 Dec 2026)
const TOOLS = [
  ["ti-heading", "শিরোনাম", (sel) => `\n## ${sel || "শিরোনাম"}\n`],
  ["ti-bold", "বোল্ড", (sel) => `**${sel || "লেখা"}**`],
  ["ti-list", "তালিকা", (sel) => (sel || "বিষয়").split("\n").map((l) => `- ${l}`).join("\n")],
  ["ti-list-numbers", "নম্বর দেওয়া তালিকা", (sel) => (sel || "বিষয়").split("\n").map((l, i) => `${i + 1}. ${l}`).join("\n")],
  ["ti-table", "টেবিল", () => "\n| কলাম ১ | কলাম ২ |\n| --- | --- |\n| লেখা | লেখা |\n"],
];

function MarkdownEditor({ value, onChange }) {
  const ref = useRef(null);
  function apply(make) {
    const el = ref.current;
    if (!el) return;
    const { selectionStart: a, selectionEnd: b } = el;
    const piece = make(value.slice(a, b));
    onChange(value.slice(0, a) + piece + value.slice(b));
    requestAnimationFrame(() => { el.focus(); el.setSelectionRange(a, a + piece.length); });
  }
  return (
    <div className="overflow-hidden rounded-lg border border-[#D0D5DD] focus-within:border-[#2554C7]">
      <div className="flex flex-wrap items-center gap-1 border-b border-[#EAECF0] bg-[#F9FAFB] px-2 py-1">
        {TOOLS.map(([icon, label, make]) => (
          <button key={label} type="button" title={label} aria-label={label} onClick={() => apply(make)}
            className="inline-flex h-7 w-7 items-center justify-center rounded-md text-[#475467] hover:bg-white hover:text-[#1D3FA8]">
            <i className={`ti ${icon}`} aria-hidden="true" />
          </button>
        ))}
        <span className="ml-auto text-[11px] text-[#667085]"># শিরোনাম · **বোল্ড** · - তালিকা · | টেবিল |</span>
      </div>
      <textarea ref={ref} className="block min-h-[50vh] w-full resize-y px-3 py-2 font-mono text-[13px] leading-6 text-[#101828] outline-none"
        value={value} onChange={(e) => onChange(e.target.value)} aria-label="ফাইলের লেখা (এডিট)" spellCheck={false} />
    </div>
  );
}

function FileView({ id, canManage, onClose, onChanged }) {
  const [file, setFile] = useState(null);
  const [text, setText] = useState("");
  const [title, setTitle] = useState("");
  const [tab, setTab] = useState("text");
  const [mode, setMode] = useState("view");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const load = useCallback(() => getAiFile(id).then(({ data }) => { setFile(data); setText(data.text); setTitle(data.title); })
    .catch((err) => setError(errorText(err))), [id]);
  useEffect(() => { load(); }, [load]);
  const dirty = file && (text !== file.text || title !== file.title);
  // Escape closes the viewer (keyboard users); unsaved corrections are not thrown away silently
  useEffect(() => {
    const onKey = (e) => {
      if (e.key !== "Escape") return;
      if (dirty && !window.confirm("সংরক্ষণ না করা পরিবর্তন বাদ দেবেন?")) return;
      onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [dirty, onClose]);

  async function save() {
    setBusy(true);
    setError("");
    try {
      const { data } = await updateAiFile(id, { text, title: title.trim() || file.title });
      setFile(data); setText(data.text); setTitle(data.title);
      onChanged();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  // the same file given again: read anew (the Bangla PDF repair included) and the AI's entries rebuilt
  async function replace(e) {
    const picked = e.target.files?.[0];
    e.target.value = "";
    if (!picked) return;
    if (dirty && !window.confirm("সংরক্ষণ না করা পরিবর্তন বাদ দিয়ে নতুন ফাইল থেকে পড়বেন?")) return;
    setBusy(true);
    setError("");
    try {
      const { data } = await replaceAiFile(id, picked);
      setFile(data); setText(data.text); setTitle(data.title);
      onChanged();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title={file ? file.filename : "ফাইল"} onClose={onClose} width="max-w-4xl">
      {!file ? <p className="py-8 text-center text-sm text-[#667085]">{error || "লোড হচ্ছে…"}</p> : (
        <div className="space-y-3">
          {file.note && <div className="rounded-lg bg-[#FFFAEB] px-3 py-2 text-xs font-semibold text-[#B54708]">{file.note}</div>}
          <div className="flex flex-wrap items-center gap-2 text-xs text-[#667085]">
            <Badge tone={file.kind === "qa" ? "teal" : "blue"}>{file.kind === "qa" ? "প্রশ্নোত্তর ফাইল" : "ডকুমেন্ট"}</Badge>
            <span>{file.entry_count}টি অংশ AI শিখেছে</span><span>·</span><span>{file.chars.toLocaleString("bn-BD")} অক্ষর</span>
            <span className="ml-auto inline-flex rounded-lg bg-[#F2F4F7] p-0.5" role="tablist">
              {[["text", "পুরো লেখা"], ["entries", "AI যা শিখেছে"]].map(([k, l]) => (
                <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
                  className={`rounded-md px-2.5 py-1 font-bold ${tab === k ? "bg-white text-[#1D3FA8] shadow-sm" : "text-[#475467]"}`}>{l}</button>
              ))}
            </span>
          </div>
          {tab === "text" ? (
            <>
              {canManage && (
                <div className="flex flex-wrap items-center gap-2">
                  <input className={`${INPUT} min-w-0 flex-1`} value={title} onChange={(e) => setTitle(e.target.value)} aria-label="শিরোনাম" placeholder="শিরোনাম" />
                  <span className="inline-flex rounded-lg bg-[#F2F4F7] p-0.5 text-xs" role="tablist" aria-label="দেখা না এডিট">
                    {[["view", "ti-eye", "দেখুন"], ["edit", "ti-pencil", "এডিট"], ["split", "ti-layout-columns", "পাশাপাশি"]].map(([k, icon, l]) => (
                      <button key={k} type="button" role="tab" aria-selected={mode === k} onClick={() => setMode(k)}
                        className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 font-bold ${mode === k ? "bg-white text-[#1D3FA8] shadow-sm" : "text-[#475467]"} ${k === "split" ? "hidden lg:inline-flex" : ""}`}>
                        <i className={`ti ${icon}`} aria-hidden="true" />{l}
                      </button>
                    ))}
                  </span>
                </div>
              )}
              {!canManage || mode === "view" ? (
                <div className="max-h-[60vh] min-h-[30vh] overflow-y-auto rounded-lg border border-[#EAECF0] bg-white px-4 py-3">
                  {text.trim() ? <MarkdownView text={text} keepLines /> : <p className="py-6 text-center text-xs text-[#667085]">ফাইলে কোনো লেখা নেই।</p>}
                </div>
              ) : mode === "split" ? (
                <div className="grid gap-3 lg:grid-cols-2">
                  <MarkdownEditor value={text} onChange={setText} />
                  <div className="max-h-[calc(50vh+2.5rem)] overflow-y-auto rounded-lg border border-[#EAECF0] bg-white px-4 py-3">
                    <MarkdownView text={text} keepLines />
                  </div>
                </div>
              ) : (
                <MarkdownEditor value={text} onChange={setText} />
              )}
              {canManage && (
                <div className="flex flex-wrap items-center gap-2">
                  <Btn className="h-8" onClick={save} disabled={busy || !dirty} title="লেখা ঠিক করলে AI নতুন লেখা থেকে আবার শিখবে">{busy ? "সংরক্ষণ হচ্ছে…" : "সংরক্ষণ ও আবার শেখান"}</Btn>
                  <label className={`inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-lg border border-[#D0D5DD] bg-white px-3 text-xs font-bold text-[#344054] hover:bg-[#F9FAFB] ${busy ? "pointer-events-none opacity-50" : ""}`}
                    title="বাংলা লেখা ভাঙা থাকলে মূল ফাইলটি আবার দিন — নতুন করে পড়ে AI আবার শিখবে">
                    <i className="ti ti-file-upload" aria-hidden="true" />{busy ? "পড়া হচ্ছে…" : "ফাইল আবার দিন"}
                    <input type="file" className="sr-only" onChange={replace} disabled={busy}
                      accept=".pdf,.docx,.odt,.pptx,.xlsx,.csv,.tsv,.txt,.md,.html,.htm,.json" />
                  </label>
                </div>
              )}
            </>
          ) : (
            <ol className="max-h-[60vh] space-y-2 overflow-y-auto">
              {file.entries.map((e, i) => (
                <li key={e.id} className="rounded-lg border border-[#E4E7EC] p-3">
                  <div className="text-xs font-bold text-[#101828]">{i + 1}. {e.question}</div>
                  <p className="mt-1 whitespace-pre-wrap text-xs text-[#475467]">{e.answer}</p>
                </li>
              ))}
              {file.entries.length === 0 && <li className="py-6 text-center text-xs text-[#667085]">এই ফাইল থেকে কিছু শেখা যায়নি — লেখা যোগ করে সংরক্ষণ করুন।</li>}
            </ol>
          )}
          <ErrorLine>{error}</ErrorLine>
        </div>
      )}
    </Modal>
  );
}

export default function AiFiles({ canManage }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [queue, setQueue] = useState([]); // [{name, state: waiting|uploading|done|error, msg, pct}]
  const [category, setCategory] = useState("");
  const [open, setOpen] = useState(null);
  const [drag, setDrag] = useState(false);
  const input = useRef(null);

  const load = useCallback(() => listAiFiles().then(({ data: d }) => setData(d)).catch((err) => setError(errorText(err))), []);
  useEffect(() => { load(); }, [load]);

  async function add(files) {
    const list = [...files];
    if (!list.length) return;
    setQueue(list.map((f) => ({ name: f.name, state: "waiting", pct: 0 })));
    for (let i = 0; i < list.length; i += 1) {
      const mark = (patch) => setQueue((q) => q.map((x, j) => (j === i ? { ...x, ...patch } : x)));
      mark({ state: "uploading" });
      try {
        const { data: f } = await uploadAiFile(list[i], category.trim(), (e) => e.total && mark({ pct: Math.round((e.loaded / e.total) * 100) }));
        mark({ state: f.note ? "warn" : "done", msg: f.note || `${f.entry_count}টি অংশ শেখা হয়েছে` });
      } catch (err) {
        mark({ state: "error", msg: errorText(err) });
      }
    }
    load();
  }

  async function toggle(f) {
    try { await updateAiFile(f.id, { enabled: !f.enabled }); load(); } catch (err) { setError(errorText(err)); }
  }
  async function remove(f) {
    if (!window.confirm(`"${f.title}" ও এর থেকে শেখা ${f.entry_count}টি অংশ মুছে ফেলবেন?`)) return;
    try { await deleteAiFile(f.id); load(); } catch (err) { setError(errorText(err)); }
  }

  return (
    <div className="space-y-3">
      {canManage && (
        <div onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
          onDrop={(e) => { e.preventDefault(); setDrag(false); add(e.dataTransfer.files); }}
          className={`flex flex-wrap items-center gap-2 rounded-lg border border-dashed px-3 py-2 transition-colors ${drag ? "border-[#2554C7] bg-[#F5F8FF]" : "border-[#D0D5DD] bg-white"}`}>
          <Btn className="h-8" onClick={() => input.current?.click()}><i className="ti ti-file-upload" aria-hidden="true" /> ফাইল বাছুন</Btn>
          <input className="h-8 w-44 rounded-lg border border-[#D0D5DD] bg-white px-2.5 text-xs outline-none focus:border-[#2554C7]" maxLength={60} value={category}
            onChange={(e) => setCategory(e.target.value)} placeholder="বিভাগ (ঐচ্ছিক)" aria-label="বিভাগ" />
          <span className="min-w-0 flex-1 text-xs text-[#667085]"
            title={`PDF, Word (.docx), Excel (.xlsx), PowerPoint (.pptx), CSV, TXT, Markdown, HTML, JSON · প্রতিটি সর্বোচ্চ ${data?.max_mb || 15} MB। প্রশ্ন ও উত্তরের কলাম থাকা Excel / CSV সরাসরি প্রশ্নোত্তর হয়; বাকি ফাইল ছোট ছোট অংশে ভাগ হয়। পুরনো .doc / .xls / .ppt হলে নতুন ফরম্যাটে সেভ করে দিন।`}>
            অথবা টেনে আনুন · সর্বোচ্চ {data?.max_mb || 15} MB
          </span>
          <input ref={input} type="file" multiple accept={ACCEPT} className="hidden" onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
        </div>
      )}

      {queue.length > 0 && (
        <ul className="space-y-1.5" aria-live="polite">
          {queue.map((q, i) => (
            <li key={`${q.name}-${i}`} className="flex flex-wrap items-center gap-2 rounded-lg border border-[#E4E7EC] bg-white px-3 py-2 text-xs">
              <i className={`ti ${q.state === "done" ? "ti-circle-check text-[#067647]" : q.state === "error" ? "ti-circle-x text-[#D92D20]"
                : q.state === "warn" ? "ti-alert-triangle text-[#B54708]" : "ti-loader-2 animate-spin text-[#2554C7]"}`} aria-hidden="true" />
              <span className="font-semibold text-[#101828]">{q.name}</span>
              <span className={`min-w-0 flex-1 ${q.state === "error" ? "text-[#B42318]" : "text-[#667085]"}`}>
                {q.state === "uploading" ? `পড়া হচ্ছে… ${q.pct ? `${q.pct}%` : ""}` : q.state === "waiting" ? "অপেক্ষায়" : q.msg}
              </span>
            </li>
          ))}
        </ul>
      )}
      <ErrorLine>{error}</ErrorLine>

      <section aria-label="যোগ করা ফাইল" className="overflow-hidden rounded-xl border border-[#E4E7EC] bg-white">
        <div className="flex items-center justify-between border-b border-[#EAECF0] px-4 py-2.5">
          <h3 className="text-sm font-bold text-[#101828]">যোগ করা ফাইল</h3>
          {data && <Badge tone="gray">{data.items.length}</Badge>}
        </div>
        {!data ? <p className="px-4 py-6 text-sm text-[#667085]">লোড হচ্ছে…</p> : data.items.length === 0 ? (
          <p className="px-4 py-8 text-center text-sm text-[#667085]">এখনো কোনো ফাইল যোগ হয়নি।</p>
        ) : (
          <ul className="divide-y divide-[#F2F4F7]">
            {data.items.map((f) => (
              <li key={f.id} className={`flex flex-wrap items-center gap-3 px-4 py-2.5 ${f.enabled ? "" : "opacity-60"}`}>
                <i className={`ti ${ICON[ext(f.filename)] || "ti-file-text"} text-xl text-[#667085]`} aria-hidden="true" />
                <button type="button" onClick={() => setOpen(f.id)} className="min-w-0 flex-1 text-left">
                  <span className="block truncate text-sm font-bold text-[#101828] hover:text-[#1D3FA8]">{f.title}</span>
                  <span className="block truncate text-[11px] text-[#667085]">
                    {f.filename} · {size(f.size_bytes)} · {f.entry_count}টি অংশ{f.category ? ` · ${f.category}` : ""}
                    {f.note && <span className="font-semibold text-[#B54708]"> · লেখা দেখে নিন</span>}
                  </span>
                </button>
                <div className="flex flex-shrink-0 items-center gap-1">
                  <Btn variant="outline" className="h-8" onClick={() => setOpen(f.id)}><i className="ti ti-eye" aria-hidden="true" /> দেখুন</Btn>
                  {canManage && (
                    <>
                      <Btn variant="ghost" className="h-8 w-20" onClick={() => toggle(f)} title={f.enabled ? "AI এটা ব্যবহার করবে না" : "AI আবার ব্যবহার করবে"}>{f.enabled ? "বন্ধ করুন" : "চালু করুন"}</Btn>
                      <Btn variant="ghost" className="h-8 w-8 px-0" onClick={() => remove(f)} aria-label="মুছুন" title="মুছুন"><i className="ti ti-trash text-[#D92D20]" aria-hidden="true" /></Btn>
                    </>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
      {open && <FileView id={open} canManage={canManage} onClose={() => setOpen(null)} onChanged={load} />}
    </div>
  );
}
