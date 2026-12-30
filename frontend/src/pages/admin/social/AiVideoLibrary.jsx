import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { kbVideoAdd, kbVideoRemove, kbVideoSettings, kbVideoSync, kbVideos } from "../../../api/knowledge.js";
import { Badge, Btn, Card, ErrorLine, INPUT, errorText } from "../ui.jsx";
import { Section, StatTile, Toggle } from "./AiBits.jsx";
import { timeLabel } from "./socialData.js";

// ভিডিও লাইব্রেরি (AI এজেন্ট → নলেজ বেস): the team adds any video link — a YouTube channel / playlist / video, a Vimeo /
// TikTok video or a page with a video — and its videos go into the permanent sheet "ভিডিও লাইব্রেরি" (qf_videos), which
// the AI searches. With a YouTube API key a whole channel comes; without one its newest 15 (video_library.py).
// Layout: status on top; the work (add a link, the link list) on the left; settings and the how-to on the right, the
// how-to kept apart in its own card of short, foldable steps (a phone gets one column: work first, then settings / help).

const bn = (n) => Number(n || 0).toLocaleString("bn-BD");
const KIND = {
  channel: "YouTube চ্যানেল", handle: "YouTube চ্যানেল", user: "YouTube চ্যানেল", custom: "YouTube চ্যানেল",
  playlist: "YouTube প্লেলিস্ট", video: "YouTube ভিডিও", oembed: "ভিডিও", page: "পাতার ভিডিও",
};
const FOCUS = "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF] focus-visible:ring-offset-1";

function platformOf(url = "") {
  const u = url.toLowerCase();
  if (u.includes("youtube.com") || u.includes("youtu.be")) return { icon: "ti-brand-youtube", cls: "bg-[#FEF3F2] text-[#D92D20]" };
  if (u.includes("vimeo.com")) return { icon: "ti-brand-vimeo", cls: "bg-[#EEF4FF] text-[#1D3FA8]" };
  if (u.includes("tiktok.com")) return { icon: "ti-brand-tiktok", cls: "bg-[#F2F4F7] text-[#101828]" };
  return { icon: "ti-world", cls: "bg-[#E6F7F5] text-[#0B6E63]" };
}

const LINK_KINDS = [
  ["ti-brand-youtube", "YouTube চ্যানেল", "youtube.com/@নাম"],
  ["ti-playlist", "YouTube প্লেলিস্ট", "…/playlist?list=…"],
  ["ti-player-play", "একটি ভিডিও", "youtu.be/… · shorts/…"],
  ["ti-brand-vimeo", "Vimeo / TikTok", "ভিডিওর লিংক"],
  ["ti-world", "যেকোনো পাতা", "ভিডিও আছে এমন পাতা"],
];

/** The how-to, kept apart from the controls: short steps, each foldable. */
function HowTo() {
  const parts = [
    {
      icon: "ti-route", title: "কীভাবে কাজ করে", open: true, body: (
        <ol className="space-y-2">
          {[
            ["লিংক দিন", "চ্যানেল, প্লেলিস্ট, ভিডিও বা পাতার লিংক “লিংক যোগ করুন” ঘরে দিন।"],
            ["ভিডিও শিটে আসে", "নাম, চ্যানেল, তারিখ, সময়কাল, ভিউ ও লিংক স্থায়ী শিট “ভিডিও লাইব্রেরি”-তে জমা হয়।"],
            ["AI খুঁজে দেয়", "অতিথি ভিডিও চাইলে AI এই শিট থেকে মিল থাকা ভিডিওর নাম ও লিংক দেয়।"],
            ["নিজে হালনাগাদ", "প্রতি ২ ঘণ্টায় সব লিংক আবার পড়া হয়, নতুন ভিডিও নিজে আসে।"],
          ].map(([t, d], i) => (
            <li key={t} className="flex gap-2.5">
              <span className="flex h-5 w-5 flex-shrink-0 items-center justify-center rounded-full bg-[#2554C7] text-[11px] font-bold text-white" aria-hidden="true">{bn(i + 1)}</span>
              <span><b className="text-[#101828]">{t}</b> — {d}</span>
            </li>
          ))}
        </ol>
      ),
    },
    {
      icon: "ti-key", title: "YouTube API কী বানাবেন কীভাবে", body: (
        <>
          <p>কী ছাড়া প্রতিটি চ্যানেলের শুধু নতুন ১৫টি ভিডিও আসে (সময়কাল ছাড়া)। কী থাকলে পুরো চ্যানেল (সর্বোচ্চ ৫,০০০টি), সময়কাল ও ভিউ আসে। কী বিনামূল্যে।</p>
          <ol className="mt-2 list-decimal space-y-1 pl-5">
            <li>console.cloud.google.com-এ গিয়ে একটি নতুন প্রজেক্ট খুলুন।</li>
            <li>“APIs &amp; Services → Library”-তে “YouTube Data API v3” খুঁজে চালু (Enable) করুন।</li>
            <li>“Credentials → Create credentials → API key” চাপুন।</li>
            <li>কী কপি করে এই পাতার “YouTube API কী” ঘরে বসান।</li>
          </ol>
        </>
      ),
    },
    {
      icon: "ti-shield-check", title: "নিয়ম", body: (
        <ul className="list-disc space-y-1 pl-5">
          <li>শিটে আপনি যে সারি বদলান, পরের হালনাগাদে তা বদলায় না।</li>
          <li>লিংক সরালে তার ভিডিও শিট থেকে সরে যায় (মোছা সারি থেকে ফেরানো যায়)। অন্য লিংকেও থাকা ভিডিও থেকে যায়।</li>
          <li>একই ভিডিও দুই লিংকে থাকলেও শিটে একবারই থাকে।</li>
          <li>কয়েকটি ভিডিও প্রায় সমান মিললে নতুন ও বেশি দেখা ভিডিও আগে আসে।</li>
        </ul>
      ),
    },
    {
      icon: "ti-info-circle", title: "যা হয় না", body: (
        <ul className="list-disc space-y-1 pl-5">
          <li>ভিডিওর ভেতরের কথা (ট্রান্সক্রিপ্ট) পড়া হয় না — AI খোঁজে নাম, বিবরণ ও সারাংশ দিয়ে।</li>
          <li>নতুন ভিডিও ওঠামাত্র আসে না — ২ ঘণ্টা পরপর আসে, বা “এখনই আনুন” চাপলে।</li>
          <li>লগইন লাগে এমন বা প্রাইভেট ভিডিও আনা যায় না।</li>
        </ul>
      ),
    },
  ];
  return (
    <Section icon="ti-help-circle" title="নির্দেশনা" flush>
      <div className="divide-y divide-[#F2F4F7]">
        {parts.map((p) => (
          <details key={p.title} open={p.open} className="group">
            <summary className={`flex cursor-pointer list-none items-center gap-2 px-4 py-3 text-sm font-semibold text-[#101828] hover:bg-[#F9FAFB] [&::-webkit-details-marker]:hidden ${FOCUS}`}>
              <i className={`ti ${p.icon} text-[#2554C7]`} aria-hidden="true" />
              <span className="flex-1">{p.title}</span>
              <i className="ti ti-chevron-down text-[#98A2B3] motion-safe:transition-transform motion-safe:duration-200 group-open:rotate-180" aria-hidden="true" />
            </summary>
            <div className="px-4 pb-4 text-xs leading-5 text-[#475467]">{p.body}</div>
          </details>
        ))}
      </div>
    </Section>
  );
}

function KeyBox({ keySet, canAdmin, onSave }) {
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  async function save(next) {
    setBusy(true);
    try { await onSave(next); setValue(""); } finally { setBusy(false); }
  }
  return (
    <div className={`rounded-lg border px-3 py-2.5 ${keySet ? "border-[#ABEFC6] bg-[#F6FEF9]" : "border-[#E4E7EC] bg-white"}`}>
      <p className="flex items-center justify-between gap-2 text-sm font-semibold text-[#101828]">
        <span>YouTube API কী</span>
        {keySet ? <Badge tone="teal"><i className="ti ti-check mr-0.5" aria-hidden="true" />বসানো আছে</Badge> : <Badge tone="gray">নেই</Badge>}
      </p>
      <p className="mt-0.5 text-xs leading-5 text-[#667085]">{keySet ? "পুরো চ্যানেল, সময়কাল ও ভিউ আসছে।" : "কী ছাড়া প্রতিটি চ্যানেলের শুধু নতুন ১৫টি আসে।"}</p>
      {canAdmin ? (
        <form className="mt-2 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (value.trim()) save(value.trim()); }}>
          <label htmlFor="yt-key" className="sr-only">YouTube API কী</label>
          <input id="yt-key" type="password" autoComplete="off" value={value} onChange={(e) => setValue(e.target.value)} className={`${INPUT} min-w-0 flex-1`}
            placeholder={keySet ? "নতুন কী দিয়ে বদলান" : "API কী লিখুন"} />
          <Btn type="submit" className="min-h-[2.5rem]" disabled={busy || !value.trim()}>সংরক্ষণ</Btn>
        </form>
      ) : <p className="mt-2 text-xs text-[#667085]">কী বদলাতে knowledge.admin অনুমতি লাগে।</p>}
      {canAdmin && keySet && (
        <button type="button" disabled={busy} onClick={() => save("")} className={`mt-2 rounded text-xs font-semibold text-[#B42318] hover:underline disabled:opacity-50 ${FOCUS}`}>কী সরান</button>
      )}
    </div>
  );
}

function Source({ s, canEdit, busy, onRemove }) {
  const [asking, setAsking] = useState(false);
  const p = platformOf(s.url);
  return (
    <li className="px-4 py-3">
      <div className="flex items-start gap-3">
        <span className={`flex h-10 w-10 flex-shrink-0 items-center justify-center rounded-lg ${p.cls}`} aria-hidden="true">
          <i className={`ti ${p.icon}`} style={{ fontSize: 20 }} />
        </span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-semibold text-[#101828]" title={s.title || s.url}>{s.title || s.url}</p>
          <a href={s.url} target="_blank" rel="noopener noreferrer" className="block truncate text-xs text-[#2554C7] hover:underline">{s.url}</a>
          <p className="mt-1.5 flex flex-wrap items-center gap-1.5 text-xs text-[#667085]">
            <Badge tone="blue">{KIND[s.kind] || s.kind}</Badge>
            {s.last_sync
              ? <><Badge tone="gray"><i className="ti ti-video mr-0.5" aria-hidden="true" />{bn(s.count)}টি ভিডিও</Badge><span>{timeLabel(s.last_sync)}</span></>
              : <Badge tone="amber">এখনো পড়া হয়নি</Badge>}
            {s.last_sync && !s.complete && !s.error && <Badge tone="amber">শুধু নতুনগুলো — পুরোটা পেতে API কী</Badge>}
          </p>
          {s.error && <p className="mt-1.5 flex items-start gap-1 text-xs font-semibold text-[#B42318]"><i className="ti ti-alert-triangle mt-0.5" aria-hidden="true" />{s.error}</p>}
        </div>
        {canEdit && !asking && (
          <Btn variant="outline" className="min-h-[2.5rem] flex-shrink-0" onClick={() => setAsking(true)} aria-label={`${s.title || s.url} সরান`}>
            <i className="ti ti-trash" aria-hidden="true" /><span className="hidden sm:inline">সরান</span>
          </Btn>
        )}
      </div>
      {asking && (
        <div className="mt-3 rounded-lg border border-[#FDA29B] bg-[#FFFBFA] p-3 text-sm sm:ml-[3.25rem]" role="alertdialog" aria-label="লিংক সরানো">
          <p className="font-semibold text-[#101828]">এই লিংক সরাবেন?</p>
          <p className="mt-1 text-xs text-[#667085]">এই লিংক থেকে আসা ভিডিও শিট থেকে সরবে (মোছা সারি থেকে ফেরানো যায়)। আপনার বদলানো সারি থেকে যায়।</p>
          <div className="mt-2 flex gap-2">
            <Btn variant="danger" className="min-h-[2.5rem]" disabled={busy} onClick={() => { setAsking(false); onRemove(s); }}>হ্যাঁ, সরান</Btn>
            <Btn variant="outline" className="min-h-[2.5rem]" autoFocus onClick={() => setAsking(false)}>থাক</Btn>
          </div>
        </div>
      )}
    </li>
  );
}

export default function AiVideoLibrary({ perms }) {
  const [data, setData] = useState(null);
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const load = useCallback(() => kbVideos().then(({ data: d }) => setData(d)).catch((err) => setError(errorText(err))), []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!data?.running) return undefined;
    const t = setTimeout(load, 3000);
    return () => clearTimeout(t);
  }, [data, load]);

  async function act(fn, msg) {
    setError(""); setNote(""); setBusy(true);
    try { const res = await fn(); if (res?.data?.sources) setData(res.data); else load(); if (msg) setNote(msg); return true; }
    catch (err) { setError(errorText(err)); return false; }
    finally { setBusy(false); }
  }
  async function add(e) {
    e.preventDefault();
    if (await act(() => kbVideoAdd(url.trim()), "লিংক যোগ হয়েছে — ভিডিও আনা হচ্ছে।")) { setUrl(""); setTimeout(load, 1500); }
  }

  const last = data?.last_result || {};
  const sources = data?.sources || [];
  const lastNote = data?.last_run
    ? [`${bn(last.added)} নতুন`, `${bn(last.updated)} হালনাগাদ`, last.removed ? `${bn(last.removed)} সরানো` : "", last.errors ? `${bn(last.errors)}টি লিংকে সমস্যা` : ""].filter(Boolean).join(" · ")
    : "এখনো আনা হয়নি";

  return (
    <div className="space-y-4">
      <Card className="overflow-hidden">
        <div className="flex flex-wrap items-center gap-3 px-4 py-3.5">
          <span className="flex h-10 w-10 flex-shrink-0 items-center justify-center rounded-xl bg-[#FEF3F2] text-[#D92D20]" aria-hidden="true">
            <i className="ti ti-brand-youtube" style={{ fontSize: 22 }} />
          </span>
          <div className="min-w-0 flex-1">
            <h2 className="text-base font-bold text-[#101828]">ভিডিও লাইব্রেরি</h2>
            <p className="text-xs text-[#667085]">যেকোনো জায়গার ভিডিওর লিংক দিন — ভিডিও শিটে জমা হয়, অতিথি চাইলে AI খুঁজে দেয়।</p>
          </div>
          <div className="flex w-full flex-wrap gap-2 sm:w-auto">
            {data && (
              <Link to={`/admin/agent-actions?tab=social&s=sheets&sheet=${data.sheet_id}`}
                className={`inline-flex min-h-[2.5rem] flex-1 items-center justify-center gap-1.5 rounded-lg border border-[#D0D5DD] bg-white px-3 text-xs font-bold text-[#344054] hover:border-[#84ADFF] hover:bg-[#EEF4FF] sm:flex-none ${FOCUS}`}>
                <i className="ti ti-table" aria-hidden="true" /> শিট খুলুন
              </Link>
            )}
            {perms.edit && sources.length > 0 && (
              <Btn className="min-h-[2.5rem] flex-1 sm:flex-none" disabled={busy || data?.running} onClick={() => act(kbVideoSync, "সব লিংক থেকে ভিডিও আনা হচ্ছে।")}>
                <i className={`ti ${data?.running ? "ti-loader-2 motion-safe:animate-spin" : "ti-refresh"}`} aria-hidden="true" /> {data?.running ? "আনা হচ্ছে…" : "এখনই আনুন"}
              </Btn>
            )}
          </div>
        </div>
        {data && (
          <div className="grid grid-cols-2 gap-px border-t border-[#F2F4F7] bg-[#F2F4F7] lg:grid-cols-4 [&>*]:rounded-none [&>*]:border-0">
            <StatTile icon="ti-video" label="শিটে ভিডিও" value={bn(data.videos)} tone="blue" />
            <StatTile icon="ti-link" label="লিংক" value={bn(sources.length)} />
            <StatTile icon="ti-clock" label="শেষবার আনা" value={data.last_run ? timeLabel(data.last_run) : "—"} note={lastNote} />
            <StatTile icon="ti-key" label="YouTube API কী" value={data.key_set ? "আছে" : "নেই"} tone={data.key_set ? "teal" : "amber"}
              note={data.key_set ? "পুরো চ্যানেল আসে" : "চ্যানেলের নতুন ১৫টি আসে"} />
          </div>
        )}
        {data?.running && (
          <p className="flex items-center gap-2 border-t border-[#C7D7FE] bg-[#F5F8FF] px-4 py-2 text-xs font-semibold text-[#1D3FA8]" role="status">
            <i className="ti ti-loader-2 motion-safe:animate-spin" aria-hidden="true" /> লিংকগুলো থেকে ভিডিও আনা হচ্ছে — শেষ হলে এখানে নিজে দেখাবে।
          </p>
        )}
      </Card>

      {(note || error) && (
        <div aria-live="polite">
          {note && <p className="rounded-lg bg-[#ECFDF3] px-3 py-2 text-xs font-semibold text-[#067647]"><i className="ti ti-circle-check mr-1" aria-hidden="true" />{note}</p>}
          <ErrorLine>{error}</ErrorLine>
        </div>
      )}
      {!data && !error && <p className="text-sm text-[#667085]">লোড হচ্ছে…</p>}

      {data && (
        <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_22rem]">
          <div className="min-w-0 space-y-4">
            {perms.edit && (
              <Section icon="ti-link-plus" title="লিংক যোগ করুন">
                <form onSubmit={add} className="flex flex-col gap-2 sm:flex-row">
                  <label htmlFor="video-link" className="sr-only">ভিডিওর লিংক</label>
                  <input id="video-link" type="text" inputMode="url" autoComplete="off" value={url} onChange={(e) => setUrl(e.target.value)} className={`${INPUT} min-h-[2.75rem] min-w-0 flex-1`}
                    placeholder="https://www.youtube.com/@channel" />
                  <Btn type="submit" className="min-h-[2.75rem] px-5" disabled={busy || url.trim().length < 4}><i className="ti ti-plus" aria-hidden="true" /> যোগ করুন</Btn>
                </form>
                <div>
                  <p className="mb-1.5 text-[11px] font-semibold text-[#667085]">যে লিংক দেওয়া যায়</p>
                  <ul className="flex flex-wrap gap-1.5">
                    {LINK_KINDS.map(([icon, label, eg]) => (
                      <li key={label} className="inline-flex items-center gap-1.5 rounded-full border border-[#E4E7EC] bg-[#F9FAFB] px-2.5 py-1 text-[11px] text-[#344054]" title={eg}>
                        <i className={`ti ${icon} text-[#667085]`} aria-hidden="true" /><b className="font-semibold">{label}</b>
                        <span className="hidden text-[#98A2B3] md:inline">{eg}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              </Section>
            )}

            <Section icon="ti-list" title={`লিংকের তালিকা (${bn(sources.length)})`} flush>
              {sources.length === 0 ? (
                <div className="px-4 py-10 text-center">
                  <span className="mx-auto mb-2 flex h-12 w-12 items-center justify-center rounded-full bg-[#F2F4F7] text-[#98A2B3]" aria-hidden="true"><i className="ti ti-video-off" style={{ fontSize: 22 }} /></span>
                  <p className="text-sm font-semibold text-[#344054]">এখনো কোনো লিংক নেই</p>
                  <p className="mt-0.5 text-xs text-[#667085]">{perms.edit ? "ওপরের ঘরে একটি চ্যানেল বা ভিডিওর লিংক দিন।" : "লিংক যোগ করতে knowledge.edit অনুমতি লাগে।"}</p>
                </div>
              ) : (
                <ul className="divide-y divide-[#F2F4F7]">
                  {sources.map((s) => (
                    <Source key={s.sid} s={s} canEdit={perms.edit} busy={busy} onRemove={(x) => act(() => kbVideoRemove(x.sid), "লিংক সরানো হয়েছে।")} />
                  ))}
                </ul>
              )}
            </Section>
          </div>

          <div className="min-w-0 space-y-4">
            <Section icon="ti-adjustments" title="সেটিংস">
              <Toggle label="নিজে আপডেট" hint="প্রতি ২ ঘণ্টায় সব লিংক থেকে নতুন ভিডিও আনে"
                checked={Boolean(data.auto_update)} disabled={!perms.approve || busy} onChange={(v) => act(() => kbVideoSettings({ auto_update: v }))} />
              <Toggle label="AI সারাংশ" hint="নতুন ভিডিওর বিবরণ থেকে ২-৩ লাইনের বাংলা সারাংশ লেখে (প্রতি বার ২০টি; টোকেন খরচ হয়)"
                checked={Boolean(data.ai_summary)} disabled={!perms.approve || busy} onChange={(v) => act(() => kbVideoSettings({ ai_summary: v }))} />
              {!perms.approve && <p className="text-[11px] text-[#667085]">সেটিংস বদলাতে knowledge.approve অনুমতি লাগে।</p>}
              <KeyBox keySet={data.key_set} canAdmin={perms.admin} onSave={(api_key) => act(() => kbVideoSettings({ api_key }), api_key ? "API কী সংরক্ষণ হয়েছে।" : "API কী সরানো হয়েছে।")} />
            </Section>
            <HowTo />
          </div>
        </div>
      )}
    </div>
  );
}
