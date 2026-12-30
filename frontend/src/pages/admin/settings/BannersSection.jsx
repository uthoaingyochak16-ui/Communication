import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  createBanner, deleteBanner, listActiveBanners, listBanners, listProjects, reorderBanners, setBannerDisplay, updateBanner,
} from "../../../api/guest.js";
import BannerCard from "../../../components/banners/BannerCard.jsx";
import BannerSlideshow from "../../../components/banners/BannerSlideshow.jsx";
import {
  AUDIENCES, EMPTY_BANNER, KINDS, LINK_PICKS, READY_MADE, backgroundOf, kindLabel,
} from "../../../components/banners/bannerThemes.js";
import BannerDesignPanel from "./BannerDesignPanel.jsx";
import { useRealtimeRefresh } from "../../../realtime/RealtimeContext.jsx";
import { formatDate, parseDhakaDate } from "../../../utils/format.js";
import DateInput from "../../../components/DateInput.jsx";

/** Settings → ব্যানার: list · ready-made gallery · advanced editor with live preview. */
export default function BannersSection({ onBack }) {
  const [view, setView] = useState("list"); // list | gallery | edit
  const [banners, setBanners] = useState([]);
  const [auto, setAuto] = useState(true);
  const [interval, setIntervalSec] = useState(6);
  const [projects, setProjects] = useState([]);
  const [draft, setDraft] = useState(EMPTY_BANNER);
  const [editingId, setEditingId] = useState(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  const load = useCallback(() => {
    listBanners().then((r) => { setBanners(r.data.banners || []); setAuto(r.data.auto !== false); setIntervalSec(r.data.interval || 6); }).catch((e) => setError(e.response?.data?.detail || "ব্যানার লোড করা যায়নি"));
  }, []);
  useEffect(() => {
    load();
    listProjects().then((r) => setProjects(r.data || [])).catch(() => {});
  }, [load]);
  // only the list refreshes; an open editor keeps its own draft
  useRealtimeRefresh(["banners", "app_settings"], load);

  function startFrom(template) {
    const base = { ...EMPTY_BANNER, ...(template || {}) };
    delete base.key;
    delete base.name;
    if (base.kind === "event" && !base.project_id) {
      const running = projects.filter((p) => p.published)[0];
      base.project_id = running?.id || null;
    }
    base.text_theme = template?.text_theme || backgroundOf(base.background).text;
    setDraft(base);
    setEditingId(null);
    setError("");
    setView("edit");
  }
  function edit(banner) {
    setDraft({ ...EMPTY_BANNER, ...banner, style: { ...(banner.style || {}) } });
    setEditingId(banner.id);
    setError("");
    setView("edit");
  }

  async function save(run) {
    if (!draft.title.trim()) return setError("শিরোনাম লিখুন");
    if (draft.kind === "event" && !draft.project_id) return setError("প্রোগ্রাম বাছাই করুন");
    setSaving(true);
    setError("");
    const payload = { ...draft, is_active: run };
    ["id", "sort_order", "auto"].forEach((k) => delete payload[k]);
    try {
      if (editingId) await updateBanner(editingId, payload);
      else await createBanner(payload);
      load();
      setView("list");
    } catch (e) {
      setError(e.response?.data?.detail || "সংরক্ষণ করা যায়নি");
    } finally {
      setSaving(false);
    }
  }

  async function toggleActive(b) {
    setBanners((list) => list.map((x) => (x.id === b.id ? { ...x, is_active: !b.is_active } : x)));
    await updateBanner(b.id, { is_active: !b.is_active }).catch(load);
  }
  async function remove(b) {
    if (!window.confirm(`"${b.title}" ব্যানারটি মুছবেন?`)) return;
    await deleteBanner(b.id).catch(() => {});
    load();
  }
  async function move(i, dir) {
    const next = [...banners];
    const j = i + dir;
    if (j < 0 || j >= next.length) return;
    [next[i], next[j]] = [next[j], next[i]];
    setBanners(next);
    await reorderBanners(next.map((b) => b.id)).catch(load);
  }
  async function toggleAuto() {
    setAuto(!auto);
    await setBannerDisplay({ auto: !auto }).catch(() => setAuto(auto));
  }
  const intervalTimer = useRef(null);
  function changeInterval(v) {
    setIntervalSec(v);
    clearTimeout(intervalTimer.current);
    intervalTimer.current = setTimeout(() => setBannerDisplay({ interval: v }).catch(() => {}), 400);
  }

  return (
    <div className="mx-auto max-w-6xl px-3 py-3">
      <button onClick={view === "list" ? onBack : () => setView("list")} className="back-button mb-4">
        {view === "list" ? "সেটিংসে ফিরে যান" : "ব্যানারের তালিকায় ফিরুন"}
      </button>
      {error && <div className="mb-3 rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs font-semibold text-[#D92D20]">{error}</div>}

      {view === "list" && <RunningNow banners={banners} auto={auto} onEdit={edit} onToggle={toggleActive} onRemove={remove} />}
      {view === "list" && (
        <ListView banners={banners} auto={auto} onToggleAuto={toggleAuto} interval={interval} onInterval={changeInterval} onNew={() => setView("gallery")}
          onEdit={edit} onToggle={toggleActive} onRemove={remove} onMove={move} />
      )}
      {view === "gallery" && <Gallery onPick={startFrom} projects={projects} />}
      {view === "edit" && (
        <Editor draft={draft} setDraft={setDraft} projects={projects} saving={saving} isNew={!editingId}
          onSave={save} onCancel={() => setView("list")} />
      )}
    </div>
  );
}

/** What is on the front pages right now — a live slideshow + the list of running banners. */
function RunningNow({ banners, auto, onEdit, onToggle, onRemove }) {
  const [active, setActive] = useState([]);
  useEffect(() => {
    listActiveBanners().then((r) => setActive(Array.isArray(r.data) ? r.data : [])).catch(() => {});
  }, [banners, auto]);
  const running = [
    ...banners.filter((b) => statusOf(b).label === "চলছে"),
    ...active.filter((b) => b.auto),
  ];
  return (
    <section className="mb-5 rounded-2xl border border-[#E4E7EC] bg-white p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="relative flex h-2.5 w-2.5"><span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-[#12B76A] opacity-60" /><span className="relative inline-flex h-2.5 w-2.5 rounded-full bg-[#12B76A]" /></span>
          <h2 className="text-[15px] font-black text-[#101828]">এখন চলছে</h2>
          <span className="rounded-full bg-[#ECFDF3] px-2 py-0.5 text-[11px] font-bold text-[#027A48]">{running.length}টি ব্যানার</span>
        </div>
        <span className="text-[11px] text-[#98A2B3]">আপনি সামনের পাতায় যেভাবে দেখছেন</span>
      </div>
      {running.length === 0 ? (
        <p className="rounded-xl bg-[#F9FAFB] px-4 py-6 text-center text-xs text-[#667085]">এই মুহূর্তে কোনো ব্যানার চলছে না।</p>
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1fr)_360px]">
          <BannerSlideshow />
          <ul className="max-h-[260px] space-y-1.5 overflow-y-auto pr-1">
            {running.map((b) => (
              <li key={b.id} className="flex items-center gap-2 rounded-lg border border-[#F1F2F4] p-1.5">
                <BannerCard banner={b} bare size="mini" preview className="w-16 flex-shrink-0" style={{ padding: 0, height: 40, minHeight: 40 }} />
                <div className="min-w-0 flex-1">
                  <div className="truncate text-[12px] font-bold text-[#101828]">{b.title}</div>
                  <div className="text-[10.5px] text-[#667085]">
                    {b.auto ? <span className="font-bold text-[#A21CAF]">স্বয়ংক্রিয়</span> : kindLabel(b.kind)} · {AUDIENCES.find((a) => a.key === b.audience)?.label || "সবাই"}
                  </div>
                </div>
                {!b.auto && (
                  <div className="flex flex-shrink-0 gap-1">
                    <IconBtn icon="ti-player-stop" title="থামান" onClick={() => onToggle(b)} />
                    <IconBtn icon="ti-pencil" title="সম্পাদনা" onClick={() => onEdit(b)} />
                    <IconBtn icon="ti-trash" title="মুছুন" danger onClick={() => onRemove(b)} />
                  </div>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

function statusOf(b) {
  if (!b.is_active) return { label: "বন্ধ", cls: "bg-[#F2F4F7] text-[#667085]" };
  const now = Date.now();
  if (b.starts_at && parseDhakaDate(b.starts_at)?.getTime() > now) return { label: "নির্ধারিত", cls: "bg-[#FFFAEB] text-[#B54708]" };
  if (b.ends_at && parseDhakaDate(b.ends_at)?.getTime() < now) return { label: "মেয়াদ শেষ", cls: "bg-[#FEF3F2] text-[#B42318]" };
  return { label: "চলছে", cls: "bg-[#ECFDF3] text-[#027A48]" };
}
const fmtDate = (d) => (d ? formatDate(d) : "");

function ListView({ banners, auto, onToggleAuto, interval, onInterval, onNew, onEdit, onToggle, onRemove, onMove }) {
  return (
    <>
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-black text-[#101828]">ব্যানার</h2>
          <p className="text-xs text-[#667085]">PC-তে ওভারভিউ ও "আমার পারফরম্যান্স" পাতার উপরে, আর মোবাইলের হোমে দেখাবে — একটার পর একটা।</p>
        </div>
        <button type="button" onClick={onNew} className="rounded-full bg-[#2554C7] px-4 py-2 text-xs font-bold text-white hover:bg-[#17368F]">+ নতুন ব্যানার</button>
      </div>

      <label className="mb-4 flex cursor-pointer items-center justify-between gap-3 rounded-xl border border-[#E4E7EC] bg-white px-4 py-3">
        <span className="min-w-0">
          <span className="block text-sm font-bold text-[#101828]"><i className="ti ti-sparkles text-[#A21CAF]" /> স্বয়ংক্রিয় পরামর্শ ব্যানার</span>
          <span className="block text-[11.5px] text-[#667085]">চলমান প্রোগ্রাম, আজকের ফলোআপ আর এসাইনের অপেক্ষায় থাকা লিড — নিজে থেকে তৈরি হয়ে যার যার জন্য দেখাবে।</span>
        </span>
        <button type="button" onClick={onToggleAuto} role="switch" aria-checked={auto}
          className={`relative h-6 w-11 flex-shrink-0 rounded-full transition-colors ${auto ? "bg-[#2554C7]" : "bg-[#D0D5DD]"}`}>
          <span className={`absolute left-0 top-0.5 h-5 w-5 rounded-full bg-white shadow transition-transform ${auto ? "translate-x-5" : "translate-x-0.5"}`} />
        </button>
      </label>

      <div className="mb-4 flex flex-wrap items-center gap-3 rounded-xl border border-[#E4E7EC] bg-white px-4 py-3">
        <span className="min-w-0">
          <span className="block text-sm font-bold text-[#101828]"><i className="ti ti-clock-play text-[#2554C7]" /> স্লাইড বদলানোর সময়</span>
          <span className="block text-[11.5px] text-[#667085]">প্রতিটি ব্যানার কত সেকেন্ড দেখাবে, তারপর পরেরটি আসবে (PC ও মোবাইল দুই জায়গাতেই)।</span>
        </span>
        <div className="ml-auto flex items-center gap-2">
          {[3, 5, 8, 12].map((v) => (
            <button key={v} type="button" onClick={() => onInterval(v)}
              className={`rounded-full border px-2.5 py-1 text-[11.5px] font-bold ${interval === v ? "border-[#2554C7] bg-[#EEF4FF] text-[#2554C7]" : "border-[#E4E7EC] text-[#475467]"}`}>{v}s</button>
          ))}
          <input type="range" min="2" max="60" value={interval} onChange={(e) => onInterval(Number(e.target.value))} className="w-28 accent-[#2554C7]" aria-label="স্লাইডের সময় (সেকেন্ড)" />
          <span className="w-12 text-right text-[12px] font-bold tabular-nums text-[#101828]">{interval} সে.</span>
        </div>
      </div>

      <div className="mb-2 flex items-center justify-between">
        <h3 className="text-[13px] font-black text-[#101828]">সব ব্যানার <span className="font-semibold text-[#98A2B3]">({banners.length})</span></h3>
        <span className="text-[11px] text-[#98A2B3]">আগে থেকে বানিয়ে রাখুন — দরকার হলে "চালান" চাপুন</span>
      </div>
      {banners.length === 0 ? (
        <div className="rounded-xl border border-dashed border-[#D0D5DD] bg-white px-4 py-12 text-center">
          <i className="ti ti-photo text-[#98A2B3]" style={{ fontSize: 34 }} />
          <p className="mt-2 text-sm font-semibold text-[#344054]">এখনো কোনো ব্যানার নেই</p>
          <p className="text-xs text-[#667085]">তৈরি ব্যানার থেকে শুরু করুন — শুধু কয়েকটি লেখা বদলালেই হবে।</p>
          <button type="button" onClick={onNew} className="mt-3 rounded-full bg-[#2554C7] px-4 py-2 text-xs font-bold text-white">ব্যানার তৈরি করুন</button>
        </div>
      ) : (
        <div className="overflow-hidden border border-[#E4E7EC] bg-white">
          {banners.map((b, i) => {
            const st = statusOf(b);
            return (
              <div key={b.id} className="flex flex-wrap items-center gap-3 border-b border-[#F1F2F4] px-3 py-2.5 last:border-b-0 hover:bg-[#FAFBFF] sm:flex-nowrap">
                <BannerCard banner={b} size="mini" preview className="w-full flex-shrink-0 sm:w-56" />
                <div className="min-w-0 flex-1">
                  <div className="truncate text-[13px] font-bold text-[#101828]">{b.title}</div>
                  <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[10.5px] font-semibold">
                    <span className={`rounded-full px-2 py-0.5 ${st.cls}`}>{st.label}</span>
                    <span className="rounded-full bg-[#EEF4FF] px-2 py-0.5 text-[#2554C7]">{kindLabel(b.kind)}</span>
                    <span className="rounded-full bg-[#F4F3FF] px-2 py-0.5 text-[#5925DC]">{AUDIENCES.find((a) => a.key === b.audience)?.label}</span>
                    {(b.starts_at || b.ends_at) && <span className="text-[#667085]">{fmtDate(b.starts_at) || "এখন"} – {fmtDate(b.ends_at) || "চলবে"}</span>}
                  </div>
                </div>
                <div className="flex flex-shrink-0 items-center gap-1">
                  <IconBtn icon="ti-arrow-up" title="উপরে" onClick={() => onMove(i, -1)} disabled={i === 0} />
                  <IconBtn icon="ti-arrow-down" title="নিচে" onClick={() => onMove(i, 1)} disabled={i === banners.length - 1} />
                  <button type="button" onClick={() => onToggle(b)} title={b.is_active ? "থামান" : "চালান"}
                    className={`inline-flex h-8 items-center gap-1 rounded-lg px-2.5 text-[11.5px] font-bold transition ${b.is_active ? "border border-[#FDA29B] bg-[#FEF3F2] text-[#B42318] hover:bg-[#FEE4E2]" : "bg-[#039855] text-white hover:bg-[#027A48]"}`}>
                    <i className={`ti ${b.is_active ? "ti-player-stop" : "ti-player-play"}`} aria-hidden="true" /> {b.is_active ? "থামান" : "চালান"}
                  </button>
                  <IconBtn icon="ti-pencil" title="সম্পাদনা" onClick={() => onEdit(b)} />
                  <IconBtn icon="ti-trash" title="মুছুন" danger onClick={() => onRemove(b)} />
                </div>
              </div>
            );
          })}
        </div>
      )}
    </>
  );
}

function IconBtn({ icon, title, onClick, disabled, danger }) {
  return (
    <button type="button" title={title} aria-label={title} onClick={onClick} disabled={disabled}
      className={`flex h-8 w-8 items-center justify-center rounded-lg border border-[#E4E7EC] bg-white text-[#475467] transition disabled:opacity-30 ${danger ? "hover:border-[#FDA29B] hover:bg-[#FEF3F2] hover:text-[#D92D20]" : "hover:border-[#2554C7] hover:text-[#2554C7]"}`}>
      <i className={`ti ${icon}`} aria-hidden="true" />
    </button>
  );
}

function Gallery({ onPick, projects }) {
  const sample = projects.find((p) => p.published) || projects[0];
  const facts = { program: sample?.name || "প্রোগ্রামের নাম", date: sample?.display_date || "২০ অক্টোবর", place: sample?.place || "ঢাকা", count: sample?.registrations_count ?? 120 };
  return (
    <>
      <h2 className="text-lg font-black text-[#101828]">তৈরি ব্যানার থেকে শুরু করুন</h2>
      <p className="mb-4 text-xs text-[#667085]">পছন্দের নকশাটি বাছাই করুন — পরের ধাপে লেখা, রং, ছবি সব বদলানো যাবে।</p>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <button type="button" onClick={() => onPick(null)}
          className="flex min-h-[118px] flex-col items-center justify-center rounded-2xl border-2 border-dashed border-[#B2CCFF] bg-[#F5F8FF] text-[#2554C7] transition hover:bg-[#EEF4FF]">
          <i className="ti ti-sparkles" style={{ fontSize: 26 }} />
          <span className="mt-1 text-sm font-bold">ফাঁকা থেকে তৈরি করুন</span>
        </button>
        {READY_MADE.map((t) => (
          <button key={t.key} type="button" onClick={() => onPick(t)} className="group text-left">
            <BannerCard preview size="wide" className="transition group-hover:-translate-y-0.5 group-hover:shadow-lg"
              banner={{ ...t, text_theme: t.text_theme || backgroundOf(t.background).text, title: fill(t.title, facts), subtitle: fill(t.subtitle, facts) }} />
            <div className="mt-1.5 flex items-center justify-between px-1 text-[11.5px]">
              <span className="font-bold text-[#344054]">{t.name}</span>
              <span className="text-[#98A2B3]">{kindLabel(t.kind)}</span>
            </div>
          </button>
        ))}
      </div>
    </>
  );
}

function fill(text, facts) {
  return Object.entries(facts).reduce((s, [k, v]) => s.replaceAll(`{${k}}`, String(v ?? "")), text || "");
}
const toDateInput = (v) => (v ? String(v).slice(0, 10) : "");

function Editor({ draft, setDraft, projects, saving, isNew, onSave, onCancel }) {
  const [device, setDevice] = useState("wide");
  const set = (patch) => setDraft((d) => ({ ...d, ...patch }));
  const setStyle = (patch) => setDraft((d) => ({ ...d, style: { ...(d.style || {}), ...patch } }));
  const project = projects.find((p) => p.id === draft.project_id);
  const facts = project ? { program: project.name, date: project.display_date || "", place: project.place || "", count: project.registrations_count ?? 0 } : null;
  const shown = useMemo(() => (facts ? { ...draft, title: fill(draft.title, facts), subtitle: fill(draft.subtitle, facts) } : draft), [draft, facts]);

  const chip = (on) => `rounded-full border px-2.5 py-1 text-[11.5px] font-bold transition ${on ? "border-[#2554C7] bg-[#EEF4FF] text-[#2554C7]" : "border-[#E4E7EC] bg-white text-[#475467] hover:border-[#98A2B3]"}`;
  const label = "mb-1 block text-[11px] font-black uppercase tracking-wide text-[#667085]";
  const input = "w-full rounded-lg border border-[#E4E7EC] bg-white px-3 py-2 text-[13px] outline-none focus:border-[#2554C7] focus:ring-2 focus:ring-[#EEF4FF]";

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1fr)_420px]">
      {/* form */}
      <div className="space-y-3">
        <h2 className="text-lg font-black text-[#101828]">{isNew ? "নতুন ব্যানার" : "ব্যানার সম্পাদনা"}</h2>

        <Box title="বিষয়">
          <div className="flex flex-wrap gap-1.5">
            {KINDS.map((k) => (
              <button key={k.key} type="button" className={chip(draft.kind === k.key)}
                onClick={() => set({ kind: k.key, icon: draft.icon === KINDS.find((x) => x.key === draft.kind)?.icon ? k.icon : draft.icon, project_id: k.key === "event" ? draft.project_id : null })}>
                <i className={`ti ${k.icon}`} /> {k.label}
              </button>
            ))}
          </div>
          {draft.kind === "event" && (
            <div className="mt-3">
              <span className={label}>প্রোগ্রাম</span>
              <select className={input} value={draft.project_id || ""} onChange={(e) => set({ project_id: e.target.value || null })}>
                <option value="">— প্রোগ্রাম বাছাই করুন —</option>
                {projects.map((p) => <option key={p.id} value={p.id}>{p.name}{p.published ? "" : " (খসড়া)"}</option>)}
              </select>
              <p className="mt-1 text-[11px] text-[#667085]">লেখায় <code>{"{program}"}</code> <code>{"{date}"}</code> <code>{"{place}"}</code> <code>{"{count}"}</code> দিলে প্রোগ্রামের নাম, তারিখ, স্থান আর রেজিস্ট্রেশনের সংখ্যা নিজে থেকে বসে যাবে। বোতামের লিংক খালি রাখলে প্রোগ্রামের পাতায় যাবে।</p>
            </div>
          )}
        </Box>

        <Box title="লেখা">
          <span className={label}>শিরোনাম</span>
          <input className={input} value={draft.title} maxLength={120} onChange={(e) => set({ title: e.target.value })} placeholder="যেমন: রেজিস্ট্রেশন চলছে" />
          <span className={`${label} mt-2`}>উপশিরোনাম</span>
          <input className={input} value={draft.subtitle} maxLength={240} onChange={(e) => set({ subtitle: e.target.value })} placeholder="ছোট একটি লাইন — তারিখ, স্থান বা বিস্তারিত" />
          <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-[160px_minmax(0,1fr)]">
            <div>
              <span className={label}>বোতামের লেখা</span>
              <input className={input} value={draft.cta_label} maxLength={40} onChange={(e) => set({ cta_label: e.target.value })} placeholder="বিস্তারিত" />
            </div>
            <div>
              <span className={label}>বোতামের লিংক</span>
              <input className={input} value={draft.cta_link} maxLength={500} onChange={(e) => set({ cta_link: e.target.value })} placeholder="/admin/tasks অথবা https://…" />
            </div>
          </div>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {LINK_PICKS.map((l) => (
              <button key={l.to} type="button" className={chip(draft.cta_link === l.to)} onClick={() => set({ cta_link: l.to })}>{l.label}</button>
            ))}
          </div>
        </Box>

        <BannerDesignPanel draft={draft} set={set} setStyle={setStyle} />

        <Box title="কারা দেখবে ও কখন">
          <div className="flex flex-wrap gap-1.5">
            {AUDIENCES.map((a) => <button key={a.key} type="button" className={chip(draft.audience === a.key)} onClick={() => set({ audience: a.key })}>{a.label}</button>)}
          </div>
          <div className="mt-3 grid grid-cols-2 gap-2">
            <div>
              <span className={label}>শুরু (ঐচ্ছিক)</span>
              <DateInput className={input} value={toDateInput(draft.starts_at)} onChange={(e) => set({ starts_at: e.target.value ? `${e.target.value}T00:00:00` : null })} />
            </div>
            <div>
              <span className={label}>শেষ (ঐচ্ছিক)</span>
              <DateInput className={input} value={toDateInput(draft.ends_at)} onChange={(e) => set({ ends_at: e.target.value ? `${e.target.value}T23:59:59` : null })} />
            </div>
          </div>

        </Box>

        <div className="flex flex-wrap gap-2 pb-4">
          <button type="button" onClick={() => onSave(true)} disabled={saving} className="inline-flex items-center gap-1.5 rounded-full bg-[#039855] px-5 py-2.5 text-xs font-bold text-white hover:bg-[#027A48] disabled:opacity-50">
            <i className="ti ti-player-play" aria-hidden="true" /> {saving ? "সংরক্ষণ হচ্ছে…" : isNew ? "সংরক্ষণ করে চালু করুন" : "সংরক্ষণ করে চালু রাখুন"}
          </button>
          <button type="button" onClick={() => onSave(false)} disabled={saving} className="rounded-full border border-[#2554C7] bg-white px-5 py-2.5 text-xs font-bold text-[#2554C7] hover:bg-[#EEF4FF] disabled:opacity-50">
            খসড়া হিসেবে রাখুন (পরে চালাবেন)
          </button>
          <button type="button" onClick={onCancel} className="rounded-full border border-[#D0D5DD] px-5 py-2.5 text-xs font-bold text-[#344054]">বাতিল</button>
        </div>
      </div>

      {/* live preview */}
      <div className="lg:sticky lg:top-2 lg:self-start">
        <div className="rounded-xl border border-[#E4E7EC] bg-white p-3">
          <div className="mb-2 flex items-center justify-between">
            <span className="text-[11px] font-black uppercase tracking-wide text-[#667085]">লাইভ প্রিভিউ</span>
            <div className="flex rounded-lg bg-[#F2F4F7] p-0.5 text-[11px] font-bold">
              <button type="button" onClick={() => setDevice("wide")} className={`rounded-md px-2.5 py-1 ${device === "wide" ? "bg-white text-[#101828] shadow-sm" : "text-[#667085]"}`}><i className="ti ti-device-desktop" /> PC</button>
              <button type="button" onClick={() => setDevice("phone")} className={`rounded-md px-2.5 py-1 ${device === "phone" ? "bg-white text-[#101828] shadow-sm" : "text-[#667085]"}`}><i className="ti ti-device-mobile" /> মোবাইল</button>
            </div>
          </div>
          <div className={`rounded-xl bg-[#F3F6FC] p-3 ${device === "phone" ? "mx-auto max-w-[300px]" : ""}`}>
            <BannerCard banner={shown} size={device} editable onStyle={setStyle} />
          </div>
          <p className="mt-2 text-[11px] text-[#667085]"><i className="ti ti-hand-move" /> লেখা mouse দিয়ে ধরে যেকোনো জায়গায় সরান · নিচের কোণার নীল চৌকো টেনে লেখা ছোট-বড় করুন।</p>
          {(draft.style?.text_x != null || draft.style?.text_scale) && (
            <button type="button" onClick={() => setStyle({ text_x: null, text_y: null, text_scale: null })} className="mt-1 text-[11px] font-bold text-[#2554C7] hover:underline">লেখার অবস্থান ও আকার আগের মতো করুন</button>
          )}
        </div>
      </div>
    </div>
  );
}

function Box({ title, children }) {
  return (
    <section className="rounded-xl border border-[#E4E7EC] bg-white p-4">
      <div className="mb-2.5 text-[13px] font-extrabold text-[#101828]">{title}</div>
      {children}
    </section>
  );
}
