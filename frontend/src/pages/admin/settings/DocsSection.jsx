import { useEffect, useState } from "react";
import Markdown from "../../../components/MarkdownView.jsx";
import { useNavigate, useSearchParams } from "react-router-dom";
import { getDoc, listDocs, searchDocs } from "../../../api/docs.js";

// Settings → সফটওয়্যার ডকুমেন্টেশন. The pages come from the server (backend/app/docs/*.md), filtered to what this
// person can use — a new / changed doc file shows up here without any frontend change.

export default function DocsSection({ onBack }) {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const [sections, setSections] = useState(null);
  const [doc, setDoc] = useState(null);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState(null);
  const [error, setError] = useState("");
  const slug = params.get("doc") || "";

  useEffect(() => {
    listDocs().then(({ data }) => setSections(data.sections || [])).catch(() => setError("ডকুমেন্টেশন লোড করা যায়নি।"));
  }, []);

  const firstSlug = sections?.[0]?.docs?.[0]?.slug || "";
  const current = slug || firstSlug;
  useEffect(() => {
    if (!current) return;
    setDoc(null);
    getDoc(current).then(({ data }) => setDoc(data)).catch(() => setDoc({ title: "পাওয়া যায়নি", body: "এই ডকুমেন্টটি আপনার জন্য নেই।" }));
  }, [current]);

  useEffect(() => {
    const q = query.trim();
    if (q.length < 2) { setResults(null); return undefined; }
    const timer = setTimeout(() => {
      searchDocs(q).then(({ data }) => setResults(data.results || [])).catch(() => setResults([]));
    }, 250);
    return () => clearTimeout(timer);
  }, [query]);

  const open = (s) => { setParams({ open: "docs", doc: s }); setQuery(""); };
  const backToIndex = () => { setParams({ open: "docs" }); setQuery(""); };

  return (
    <main className="mx-auto max-w-6xl px-3 py-3">
      {onBack && <button onClick={onBack} className={`back-button mb-3 ${slug ? "hidden md:inline-flex" : ""}`}>সেটিংসে ফিরে যান</button>}
      <div className={`mb-3 flex flex-wrap items-center gap-3 ${slug ? "hidden md:flex" : ""}`}>
        <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#EEF4FF] text-[#2554C7]"><i className="ti ti-book-2 text-xl" aria-hidden="true" /></div>
        <div className="min-w-0 flex-1">
          <h1 className="text-base font-black text-[#101828]">সফটওয়্যার ডকুমেন্টেশন</h1>
          <p className="text-xs text-[#667085]">কোথায় কী আছে, কীভাবে কাজ করে, কী করা যায় — আপনার অনুমতির অংশগুলো</p>
        </div>
        <div className="relative w-full sm:w-72">
          <i className="ti ti-search pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[#98A2B3]" aria-hidden="true" />
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="খুঁজুন, যেমন: লিড এসাইন" aria-label="ডকুমেন্টেশনে খুঁজুন"
            className="w-full rounded-lg border border-[#D0D5DD] bg-white py-2 pl-9 pr-3 text-sm outline-none focus:border-[#2554C7] focus:ring-2 focus:ring-[#EEF4FF]" />
        </div>
      </div>
      {error && <p className="mb-3 text-sm text-[#B42318]">{error}</p>}

      <div className="grid gap-4 md:grid-cols-[15rem_1fr]">
        <nav aria-label="ডকুমেন্টেশনের সূচি" className={`space-y-3 md:sticky md:top-3 md:self-start ${slug ? "hidden md:block" : ""}`}>
          {results ? (
            <div className="rounded-xl border border-[#E4E7EC] bg-white p-2">
              <p className="px-2 pb-1 text-[11px] font-bold text-[#667085]">খোঁজের ফল ({results.length})</p>
              {results.length === 0 && <p className="px-2 py-2 text-xs text-[#98A2B3]">কিছু পাওয়া যায়নি</p>}
              {results.map((r) => (
                <button key={r.slug} type="button" onClick={() => open(r.slug)} className="block w-full rounded-lg px-2 py-1.5 text-left hover:bg-[#F2F4F7]">
                  <span className="block text-sm font-semibold text-[#101828]">{r.title}</span>
                  <span className="line-clamp-2 text-[11px] text-[#667085]">{r.summary || r.excerpt}</span>
                </button>
              ))}
            </div>
          ) : (sections || []).map((s) => (
            <div key={s.title}>
              <p className="px-2 pb-1 text-[11px] font-bold uppercase tracking-wide text-[#98A2B3]">{s.title}</p>
              {s.docs.map((d) => (
                <button key={d.slug} type="button" onClick={() => open(d.slug)} aria-current={d.slug === current ? "page" : undefined}
                  className={`block w-full rounded-lg px-2 py-1.5 text-left text-sm ${d.slug === current ? "bg-[#EEF4FF] font-bold text-[#1D3FA8]" : "text-[#344054] hover:bg-[#F2F4F7]"}`}>
                  {d.title}
                </button>
              ))}
            </div>
          ))}
          {sections === null && <p className="px-2 text-xs text-[#98A2B3]">লোড হচ্ছে…</p>}
        </nav>

        <article className={`min-w-0 rounded-xl border border-[#E4E7EC] bg-white p-4 sm:p-6 ${slug ? "" : "hidden md:block"}`}>
          {slug && (
            <button type="button" onClick={backToIndex}
              className="mb-3 inline-flex items-center gap-1.5 rounded-lg border border-[#D0D5DD] bg-white px-3 py-2 text-xs font-bold text-[#344054] hover:bg-[#F9FAFB] md:hidden">
              <i className="ti ti-arrow-left text-sm" aria-hidden="true" />সূচিতে ফিরুন
            </button>
          )}
          {!doc && <p className="text-sm text-[#98A2B3]">লোড হচ্ছে…</p>}
          {doc && (
            <>
              {doc.route && (
                <div className="mb-3 flex flex-wrap items-center gap-2">
                  <button type="button" onClick={() => navigate(doc.route)}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-[#2554C7] px-3 py-1.5 text-xs font-bold text-white hover:bg-[#17368F]">
                    <i className="ti ti-external-link" aria-hidden="true" /> এই পেজটি খুলুন
                  </button>
                  {doc.section && <span className="rounded-full bg-[#F2F4F7] px-2 py-0.5 text-[11px] font-semibold text-[#475467]">{doc.section}</span>}
                </div>
              )}
              <Markdown text={doc.body} />
            </>
          )}
        </article>
      </div>
    </main>
  );
}
