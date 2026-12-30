import { useEffect, useMemo, useRef, useState } from "react";
import { createSocialPost, getPostAiSettings, savePostAiSettings } from "../../../api/social.js";
import useDraft from "../../../hooks/useDraft.js";
import { ErrorLine, errorText } from "../ui.jsx";
import { BrandMark, Icon } from "./postIcons.jsx";

// The two dialogs of Social Inbox → পোস্ট: writing a new post (text, photos or a video, to several Pages at once,
// now or scheduled) and the AI comment agent's settings (off by default).

const FOCUS = "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF]";
const BOX = "w-full rounded-lg border border-[#D0D5DD] bg-white px-3 text-sm text-[#101828] outline-none transition placeholder:text-[#98A2B3] hover:border-[#98A2B3] focus:border-[#2554C7] focus:ring-2 focus:ring-[#EEF4FF]";
const IMAGE = ["image/jpeg", "image/png", "image/gif", "image/webp"];
const VIDEO = ["video/mp4", "video/quicktime", "video/webm"];

/** A full-height dialog with a header and a footer; Esc / backdrop close it. */
export function Dialog({ title, icon, onClose, children, footer, width = "max-w-5xl" }) {
  useEffect(() => {
    const key = (e) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-[70] flex items-end justify-center bg-[#0C111D]/50 sm:items-center sm:p-6"
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div role="dialog" aria-modal="true" aria-label={title}
        className={`flex max-h-[94vh] w-full ${width} flex-col overflow-hidden rounded-t-2xl bg-white shadow-2xl sm:rounded-2xl`}>
        <header className="flex h-14 flex-shrink-0 items-center gap-2.5 border-b border-[#EAECF0] px-5">
          {icon && <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#EEF4FF] text-[#2554C7]"><Icon name={icon} size={17} /></span>}
          <h2 className="min-w-0 flex-1 truncate text-base font-semibold text-[#101828]">{title}</h2>
          <button type="button" onClick={onClose} aria-label="বন্ধ করুন" className={`flex h-9 w-9 items-center justify-center rounded-lg text-[#667085] hover:bg-[#F2F4F7] ${FOCUS}`}>
            <Icon name="x" size={18} />
          </button>
        </header>
        <div className="min-h-0 flex-1 overflow-y-auto">{children}</div>
        {footer && <footer className="flex flex-shrink-0 items-center gap-2 border-t border-[#EAECF0] bg-[#FCFCFD] px-5 py-3">{footer}</footer>}
      </div>
    </div>
  );
}

function Switch({ checked, onChange, label, disabled }) {
  return (
    <button type="button" role="switch" aria-checked={checked} aria-label={label} disabled={disabled} onClick={() => onChange(!checked)}
      className={`relative inline-flex h-6 w-11 flex-shrink-0 items-center rounded-full transition disabled:opacity-40 ${FOCUS} ${checked ? "bg-[#2554C7]" : "bg-[#D0D5DD]"}`}>
      <span className={`inline-block h-5 w-5 rounded-full bg-white shadow transition ${checked ? "translate-x-[22px]" : "translate-x-0.5"}`} />
    </button>
  );
}

function Btn({ variant = "outline", children, ...props }) {
  const tones = {
    outline: "border border-[#D0D5DD] bg-white text-[#344054] hover:bg-[#F9FAFB]",
    primary: "bg-[#2554C7] text-white hover:bg-[#1E44A8]",
  };
  return (
    <button type="button" {...props}
      className={`inline-flex h-10 items-center justify-center gap-2 rounded-lg px-4 text-sm font-semibold transition disabled:cursor-not-allowed disabled:opacity-50 ${FOCUS} ${tones[variant]}`}>
      {children}
    </button>
  );
}

// ── new post ─────────────────────────────────────────────────────────────

export function NewPostDialog({ channels, onClose, onDone }) {
  const [selected, setSelected] = useState(() => channels.filter((c) => c.platform === "facebook").slice(0, 1).map((c) => c.id));
  const [message, setMessage, draft] = useDraft("social-new-post", "");
  const [link, setLink] = useState("");
  const [files, setFiles] = useState([]); // { file, url, video }
  const [scheduleOn, setScheduleOn] = useState(false);
  const [when, setWhen] = useState("");
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState(0);
  const [error, setError] = useState("");
  const [results, setResults] = useState(null);
  const [drag, setDrag] = useState(false);
  const input = useRef(null);

  useEffect(() => () => files.forEach((f) => URL.revokeObjectURL(f.url)), []); // eslint-disable-line react-hooks/exhaustive-deps

  const chosen = channels.filter((c) => selected.includes(c.id));
  const hasIg = chosen.some((c) => c.platform === "instagram");
  const hasVideo = files.some((f) => f.video);
  const toggle = (id) => setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));

  function add(list) {
    setError("");
    const next = [...files];
    for (const file of list) {
      const video = VIDEO.includes(file.type);
      if (!video && !IMAGE.includes(file.type)) { setError(`${file.name}: শুধু ছবি (JPG, PNG, GIF, WEBP) বা ভিডিও (MP4, MOV)`); continue; }
      if (file.size > (video ? 500 : 10) * 1024 * 1024) { setError(`${file.name}: ${video ? "ভিডিও ৫০০MB" : "ছবি ১০MB"} পর্যন্ত`); continue; }
      if (video && next.length) { setError("ভিডিও পোস্টে শুধু একটি ভিডিও দেওয়া যায়"); continue; }
      if (!video && next.some((f) => f.video)) { setError("ভিডিওর সঙ্গে ছবি দেওয়া যায় না"); continue; }
      if (next.length >= 10) { setError("সর্বোচ্চ ১০টি ছবি"); break; }
      next.push({ file, url: URL.createObjectURL(file), video });
    }
    setFiles(next);
  }
  const remove = (i) => setFiles((list) => { URL.revokeObjectURL(list[i].url); return list.filter((_, j) => j !== i); });

  const problems = useMemo(() => {
    const out = [];
    if (!chosen.length) out.push("অন্তত একটি Page / অ্যাকাউন্ট বেছে নিন");
    if (!message.trim() && !files.length && !link.trim()) out.push("লেখা, ছবি বা ভিডিও দিন");
    if (hasIg && !files.length) out.push("Instagram-এ ছবি বা ভিডিও লাগবে");
    if (hasIg && scheduleOn) out.push("Instagram-এ শিডিউল করা যায় না");
    if (scheduleOn && !when) out.push("শিডিউলের সময় দিন");
    return out;
  }, [chosen.length, message, files.length, link, hasIg, scheduleOn, when]);

  async function submit() {
    const names = chosen.map((c) => c.name).join(", ");
    if (!window.confirm(`${scheduleOn ? "শিডিউল করবেন" : "এখনই প্রকাশ করবেন"}?\n\n${names}`)) return;
    setBusy(true);
    setError("");
    setProgress(0);
    const form = new FormData();
    chosen.forEach((c) => form.append("channel_ids", c.id));
    form.append("message", message.trim());
    form.append("link", link.trim());
    if (scheduleOn) form.append("scheduled_at", when);
    files.forEach((f) => form.append("files", f.file));
    try {
      const { data } = await createSocialPost(form, (e) => e.total && setProgress(Math.round((e.loaded / e.total) * 100)));
      setResults(data.results || []);
      if ((data.results || []).every((r) => r.ok)) {
        draft.clear();
        setMessage("");
      }
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  const first = chosen[0];
  const minWhen = new Date(Date.now() + 15 * 60000 - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16);

  if (results) {
    const firstOk = results.find((r) => r.ok && r.id);
    return (
      <Dialog title="পোস্টের ফলাফল" icon="send" onClose={() => onDone(firstOk)} width="max-w-lg"
        footer={<><span className="flex-1" /><Btn variant="primary" onClick={() => onDone(firstOk)}>ঠিক আছে</Btn></>}>
        <ul className="divide-y divide-[#F2F4F7]">
          {results.map((r) => (
            <li key={r.channel_id} className="flex items-start gap-3 px-5 py-3.5">
              <span className={`mt-0.5 flex h-6 w-6 flex-shrink-0 items-center justify-center rounded-full ${r.ok ? "bg-[#ECFDF3] text-[#039855]" : "bg-[#FEF3F2] text-[#D92D20]"}`}>
                <Icon name={r.ok ? "check" : "x"} size={14} />
              </span>
              <div className="min-w-0">
                <p className="text-sm font-semibold text-[#101828]">{r.name}</p>
                <p className={`text-sm ${r.ok ? "text-[#475467]" : "text-[#B42318]"}`}>{r.ok ? (r.scheduled ? "শিডিউল হয়েছে" : "প্রকাশ হয়েছে") : r.error}</p>
              </div>
            </li>
          ))}
        </ul>
      </Dialog>
    );
  }

  return (
    <Dialog title="নতুন পোস্ট" icon="compose" onClose={onClose}
      footer={(
        <>
          <p className="min-w-0 flex-1 truncate text-xs text-[#667085]">{problems[0] || `${chosen.length}টি Page / অ্যাকাউন্টে ${scheduleOn ? "শিডিউল হবে" : "এখনই প্রকাশ হবে"}`}</p>
          <Btn onClick={onClose}>বাতিল</Btn>
          <Btn variant="primary" onClick={submit} disabled={busy || problems.length > 0}>
            {busy ? <><Icon name="loader" size={16} spin />{progress && progress < 100 ? `আপলোড ${progress}%` : "প্রকাশ হচ্ছে…"}</>
              : <><Icon name={scheduleOn ? "calendar" : "send"} size={16} />{scheduleOn ? "শিডিউল করুন" : "প্রকাশ করুন"}</>}
          </Btn>
        </>
      )}>
      <div className="grid lg:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="space-y-5 p-5">
          <section>
            <h3 className="mb-2 text-sm font-semibold text-[#344054]">কোথায় পোস্ট হবে</h3>
            <div className="flex flex-wrap gap-2">
              {channels.map((c) => {
                const on = selected.includes(c.id);
                return (
                  <button key={c.id} type="button" onClick={() => toggle(c.id)} aria-pressed={on}
                    className={`inline-flex h-10 items-center gap-2 rounded-full border pl-1.5 pr-3.5 text-sm font-medium transition ${FOCUS} ${on ? "border-[#2554C7] bg-[#EEF4FF] text-[#17368F]" : "border-[#D0D5DD] text-[#344054] hover:border-[#98A2B3]"}`}>
                    <BrandMark platform={c.platform} size={26} ring={false} />
                    {c.name}
                    {on && <Icon name="check" size={15} />}
                  </button>
                );
              })}
            </div>
          </section>

          <section>
            <label htmlFor="np-text" className="mb-2 block text-sm font-semibold text-[#344054]">লেখা</label>
            <textarea id="np-text" rows={7} value={message} onChange={(e) => setMessage(e.target.value)} maxLength={63000}
              placeholder="কী জানাতে চান?" className={`${BOX} resize-y py-2.5 leading-6`} />
            <p className="mt-1 text-right text-xs tabular-nums text-[#98A2B3]">{message.length} অক্ষর{hasIg && message.length > 2200 ? " · Instagram ২২০০ পর্যন্ত নেয়" : ""}</p>
          </section>

          <section>
            <h3 className="mb-2 text-sm font-semibold text-[#344054]">ছবি / ভিডিও</h3>
            <div onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
              onDrop={(e) => { e.preventDefault(); setDrag(false); add([...e.dataTransfer.files]); }}
              className={`rounded-xl border-2 border-dashed p-3 transition ${drag ? "border-[#2554C7] bg-[#F5F8FF]" : "border-[#D0D5DD]"}`}>
              {files.length > 0 && (
                <div className="mb-3 grid grid-cols-3 gap-2 sm:grid-cols-4">
                  {files.map((f, i) => (
                    <div key={f.url} className="group relative aspect-square overflow-hidden rounded-lg bg-[#F2F4F7]">
                      {f.video ? <video src={f.url} className="h-full w-full object-cover" muted /> : <img src={f.url} alt="" className="h-full w-full object-cover" />}
                      {f.video && <span className="absolute bottom-1.5 left-1.5 rounded bg-black/60 px-1.5 text-[11px] font-medium text-white">ভিডিও</span>}
                      <button type="button" onClick={() => remove(i)} aria-label={`${f.file.name} সরান`}
                        className="absolute right-1.5 top-1.5 flex h-7 w-7 items-center justify-center rounded-full bg-black/60 text-white hover:bg-black/80">
                        <Icon name="x" size={14} />
                      </button>
                    </div>
                  ))}
                </div>
              )}
              <div className="flex flex-wrap items-center gap-2">
                <button type="button" onClick={() => input.current?.click()} disabled={hasVideo || files.length >= 10}
                  className={`inline-flex h-9 items-center gap-2 rounded-lg border border-[#D0D5DD] bg-white px-3 text-sm font-medium text-[#344054] hover:bg-[#F9FAFB] disabled:opacity-50 ${FOCUS}`}>
                  <Icon name="upload" size={16} />ছবি বা ভিডিও যোগ করুন
                </button>
                <span className="text-xs text-[#667085]">এখানে টেনে আনুন · ছবি সর্বোচ্চ ১০টি (১০MB) · অথবা ১টি ভিডিও (৫০০MB)</span>
              </div>
              <input ref={input} type="file" multiple accept={[...IMAGE, ...VIDEO].join(",")} className="hidden"
                onChange={(e) => { add([...e.target.files]); e.target.value = ""; }} />
            </div>
          </section>

          {!files.length && (
            <section>
              <label htmlFor="np-link" className="mb-2 block text-sm font-semibold text-[#344054]">লিংক <span className="font-normal text-[#98A2B3]">(ঐচ্ছিক, শুধু Facebook)</span></label>
              <div className="relative">
                <Icon name="link" size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[#98A2B3]" />
                <input id="np-link" type="url" value={link} onChange={(e) => setLink(e.target.value)} placeholder="https://" className={`${BOX} h-10 pl-9`} />
              </div>
            </section>
          )}

          <section className="flex flex-wrap items-center gap-3 rounded-xl bg-[#F9FAFB] p-3">
            <Switch checked={scheduleOn} onChange={setScheduleOn} label="পরে প্রকাশ করুন" />
            <div className="min-w-0 flex-1">
              <p className="text-sm font-semibold text-[#344054]">পরে প্রকাশ করুন</p>
              <p className="text-xs text-[#667085]">Facebook Page-এ ১০ মিনিট থেকে ৩০ দিনের মধ্যে যেকোনো সময়</p>
            </div>
            {scheduleOn && (
              <input type="datetime-local" value={when} min={minWhen} onChange={(e) => setWhen(e.target.value)} aria-label="প্রকাশের সময়"
                className={`${BOX} h-10 w-auto`} />
            )}
          </section>
          <ErrorLine>{error}</ErrorLine>
        </div>

        {/* how it will look */}
        <aside className="border-t border-[#EAECF0] bg-[#F9FAFB] p-5 lg:border-l lg:border-t-0">
          <h3 className="mb-3 text-sm font-semibold text-[#344054]">যেমন দেখাবে</h3>
          <div className="overflow-hidden rounded-xl border border-[#EAECF0] bg-white shadow-sm">
            <div className="flex items-center gap-2.5 p-3">
              <span className="relative h-9 w-9 flex-shrink-0">
                <span className="flex h-full w-full items-center justify-center rounded-full bg-[#2554C7] text-sm font-bold text-white">{(first?.name || "P").charAt(0).toUpperCase()}</span>
                {first && <span className="absolute -bottom-0.5 -right-0.5"><BrandMark platform={first.platform} size={15} /></span>}
              </span>
              <div className="min-w-0">
                <p className="truncate text-sm font-semibold text-[#101828]">{first?.name || "Page বেছে নিন"}</p>
                <p className="text-xs text-[#667085]">{scheduleOn && when ? when.replace("T", " ") : "এখনই"}</p>
              </div>
            </div>
            {message && <p className="line-clamp-6 whitespace-pre-wrap break-words px-3 pb-3 text-sm leading-6 text-[#101828]">{message}</p>}
            {files.length > 0 && (
              <div className={`grid gap-0.5 ${files.length > 1 ? "grid-cols-2" : ""}`}>
                {files.slice(0, 4).map((f, i) => (
                  <div key={f.url} className="relative aspect-square bg-[#F2F4F7]">
                    {f.video ? <video src={f.url} className="h-full w-full object-cover" controls /> : <img src={f.url} alt="" className="h-full w-full object-cover" />}
                    {i === 3 && files.length > 4 && <span className="absolute inset-0 flex items-center justify-center bg-black/50 text-2xl font-semibold text-white">+{files.length - 4}</span>}
                  </div>
                ))}
              </div>
            )}
            {link && !files.length && <p className="truncate border-t border-[#EAECF0] bg-[#F9FAFB] px-3 py-2 text-xs text-[#475467]">{link}</p>}
            <div className="flex items-center gap-4 border-t border-[#EAECF0] px-3 py-2 text-[#667085]">
              <Icon name="like" size={18} /><Icon name="comment" size={18} /><Icon name="share" size={18} />
            </div>
          </div>
          {hasIg && <p className="mt-3 flex gap-1.5 text-xs text-[#667085]"><Icon name="info" size={14} className="mt-px" />Instagram ফাইলটি এই সফটওয়্যারের পাবলিক ঠিকানা থেকে নেয়, তাই সফটওয়্যারটি https-এ চালু থাকতে হবে।</p>}
        </aside>
      </div>
    </Dialog>
  );
}

// ── AI comment agent ────────────────────────────────────────────────────

const AI_ACTIONS = [
  { key: "reply", label: "রিপ্লাই দেবে", hint: "প্রশ্নের উত্তর দেবে, তথ্য না জানলে ইনবক্সে মেসেজ করতে বলবে", icon: "reply" },
  { key: "inbox", label: "দাম জানতে চাইলে ইনবক্সে জানাবে", hint: "কোর্স / প্রোগ্রামের ফি জানতে চাইলে জানা দাম মেসেঞ্জারে পাঠাবে (শুধু Facebook)", icon: "dm" },
  { key: "like", label: "লাইক দেবে", hint: "ধন্যবাদ বা প্রশংসার কমেন্টে (শুধু Facebook)", icon: "like" },
  { key: "hide", label: "লুকাবে", hint: "স্প্যাম, প্রতারণা, অন্যের বিজ্ঞাপন, গালিগালাজ", icon: "eyeOff" },
  { key: "delete", label: "মুছে ফেলবে", hint: "শুধু স্পষ্ট বেআইনি বা বিপজ্জনক কমেন্ট (ফেরানো যায় না)", icon: "trash", danger: true },
];

export function AiSettingsDialog({ channels, canManage, onClose, onSaved, inline = false }) {
  const [cfg, setCfg] = useState(null);
  const [llm, setLlm] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    getPostAiSettings().then(({ data }) => { setCfg(data.settings); setLlm(data.llm); }).catch((err) => setError(errorText(err)));
  }, []);

  async function save() {
    setBusy(true);
    setError("");
    try {
      const { data } = await savePostAiSettings(cfg);
      onSaved(data.settings);
      if (!inline) onClose();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  const set = (patch) => setCfg((c) => ({ ...c, ...patch }));
  const allPages = !cfg?.channels?.length;

  return (
    <Frame inline={inline} onClose={onClose}
      footer={canManage ? <><span className="flex-1" />{!inline && <Btn onClick={onClose}>বাতিল</Btn>}<Btn variant="primary" onClick={save} disabled={busy || !cfg}>{busy ? "সেভ হচ্ছে…" : "সেভ করুন"}</Btn></> : null}>
      {!cfg ? (
        <div className="p-6">{error ? <ErrorLine>{error}</ErrorLine> : <p className="text-center text-sm text-[#98A2B3]">লোড হচ্ছে…</p>}</div>
      ) : (
        <div className="space-y-4 p-4 sm:p-5">
          {llm && !llm.configured && (
            <p className="flex gap-2 rounded-lg bg-[#FFFAEB] p-3 text-sm text-[#93370D]"><Icon name="alert" size={16} className="mt-0.5" />
              AI মডেল সেট করা নেই — শুধু লাইক, স্প্যাম লুকানো আর নলেজের নিশ্চিত উত্তর চলবে।</p>
          )}
          <div className={`flex items-start gap-4 rounded-xl border p-4 ${cfg.enabled ? "border-[#84ADFF] bg-[#F5F8FF]" : "border-[#EAECF0]"}`}>
            <div className="min-w-0 flex-1">
              <p className="text-sm font-semibold text-[#101828]">AI নিজে নতুন কমেন্ট সামলাবে</p>
              <p className="mt-0.5 text-xs text-[#667085]">চালুর পরের কমেন্টই শুধু পড়বে; আগেরগুলো টিমের জন্য থাকে।</p>
            </div>
            <Switch checked={cfg.enabled} onChange={(v) => set({ enabled: v })} label="AI এজেন্ট চালু" disabled={!canManage} />
          </div>

          <fieldset disabled={!canManage} className="space-y-2">
            <legend className="mb-2 text-sm font-semibold text-[#344054]">AI কী কী করতে পারবে</legend>
            <div className="grid gap-2 sm:grid-cols-2">
            {AI_ACTIONS.map((a) => (
              <label key={a.key} className={`flex cursor-pointer items-start gap-3 rounded-lg border p-3 transition ${cfg.actions[a.key] ? (a.danger ? "border-[#FDA29B] bg-[#FEF3F2]" : "border-[#D1E0FF] bg-[#F5F8FF]") : "border-[#EAECF0] hover:border-[#D0D5DD]"}`}>
                <input type="checkbox" className="mt-1 h-4 w-4 accent-[#2554C7]" checked={!!cfg.actions[a.key]}
                  onChange={(e) => set({ actions: { ...cfg.actions, [a.key]: e.target.checked } })} />
                <Icon name={a.icon} size={18} className={`mt-0.5 ${a.danger ? "text-[#D92D20]" : "text-[#475467]"}`} />
                <span className="min-w-0">
                  <span className="block text-sm font-medium text-[#101828]">{a.label}</span>
                  <span className="block text-xs text-[#667085]">{a.hint}</span>
                </span>
              </label>
            ))}
            </div>
          </fieldset>

          <label className={`flex items-start gap-3 rounded-lg border p-3 ${cfg.hide_negative ? "border-[#FEC84B] bg-[#FFFAEB]" : "border-[#EAECF0]"} ${canManage && cfg.actions.hide ? "cursor-pointer" : "opacity-60"}`}>
            <input type="checkbox" className="mt-1 h-4 w-4 accent-[#2554C7]" disabled={!canManage || !cfg.actions.hide}
              checked={!!cfg.hide_negative && !!cfg.actions.hide} onChange={(e) => set({ hide_negative: e.target.checked })} />
            <span className="min-w-0">
              <span className="block text-sm font-medium text-[#101828]">নেতিবাচক / খারাপ কমেন্টও লুকাবে</span>
              <span className="block text-xs text-[#667085]">উপরের "লুকাবে" চালু থাকতে হবে। লুকানো কমেন্ট "সরানো" অংশে থাকে।</span>
            </span>
          </label>

          <fieldset disabled={!canManage}>
            <legend className="mb-2 text-sm font-semibold text-[#344054]">কোন Page / অ্যাকাউন্টে</legend>
            <div className="flex flex-wrap gap-2">
              <button type="button" onClick={() => set({ channels: [] })} aria-pressed={allPages}
                className={`inline-flex h-9 items-center rounded-full border px-3.5 text-sm font-medium ${FOCUS} ${allPages ? "border-[#2554C7] bg-[#EEF4FF] text-[#17368F]" : "border-[#D0D5DD] text-[#344054]"}`}>সব</button>
              {channels.map((c) => {
                const on = cfg.channels.includes(c.id);
                return (
                  <button key={c.id} type="button" aria-pressed={on}
                    onClick={() => set({ channels: on ? cfg.channels.filter((x) => x !== c.id) : [...cfg.channels, c.id] })}
                    className={`inline-flex h-9 items-center gap-2 rounded-full border pl-1.5 pr-3.5 text-sm font-medium ${FOCUS} ${on ? "border-[#2554C7] bg-[#EEF4FF] text-[#17368F]" : "border-[#D0D5DD] text-[#344054]"}`}>
                    <BrandMark platform={c.platform} size={22} ring={false} />{c.name}
                  </button>
                );
              })}
            </div>
          </fieldset>

          {/* YouTube comments (19 Dec 2026, user: "sudu comment er reply dibe ai. kono user info chabe na") — youtube_ai.py */}
          <div className={`flex items-start gap-4 rounded-xl border p-4 ${cfg.youtube ? "border-[#FDA29B] bg-[#FFFBFA]" : "border-[#EAECF0]"}`}>
            <BrandMark platform="youtube" size={22} ring={false} />
            <div className="min-w-0 flex-1">
              <p className="text-sm font-semibold text-[#101828]">YouTube কমেন্টে AI উত্তর দেবে</p>
              <p className="mt-0.5 text-xs text-[#667085]">
                চালুর পরের নতুন কমেন্টে চ্যানেলের নামে ছোট উত্তর — শুধু কমেন্টের কথার জবাব; নাম, ফোন নম্বর বা কোনো ব্যক্তিগত তথ্য কখনো চাইবে না।
                তথ্য শুধু নলেজ বেস থেকে; স্প্যাম / গালি / না বোঝা কমেন্টে উত্তর দেয় না (টিম দেখবে)। AI মডেল লাগে।
              </p>
            </div>
            <Switch checked={!!cfg.youtube} onChange={(v) => set({ youtube: v })} label="YouTube কমেন্টে AI উত্তর" disabled={!canManage} />
          </div>

          {/* the comment rules now live with every other AI instruction (scope "কমেন্ট" or "দুটোই"), 19 Dec 2026 */}
          <p className="rounded-xl border border-[#EAECF0] bg-[#F9FAFB] p-3 text-sm text-[#475467]">
            কমেন্টের উত্তর দেওয়ার নিয়ম এখন চ্যাটের নির্দেশের সঙ্গে এক জায়গায় — "শুধু পোস্টের কমেন্ট" বা "চ্যাট ও কমেন্ট দুটোই" বেছে দিন।{" "}
            <a href="/admin/agent-actions?tab=social&s=rules" className="font-semibold text-[#2554C7] underline-offset-2 hover:underline">স্থায়ী নির্দেশ খুলুন</a>
          </p>

          <div className="flex items-start gap-4 rounded-xl border border-[#EAECF0] p-4">
            <span className="flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-lg bg-[#F4F3FF] text-[#6938EF]"><Icon name="sparkles" size={18} /></span>
            <div className="min-w-0 flex-1">
              <p className="text-sm font-semibold text-[#101828]">রিপ্লাই লেখার সময় AI সাজেশন (ইনবক্স ও কমেন্ট)</p>
              <p className="mt-0.5 text-xs text-[#667085]">নিজে রিপ্লাই লিখলে AI তিনটি তৈরি উত্তর দেখাবে।</p>
            </div>
            <Switch checked={cfg.suggestions} onChange={(v) => set({ suggestions: v })} label="AI সাজেশন চালু" disabled={!canManage} />
          </div>
          {!canManage && <p className="text-xs text-[#667085]">বদলাতে সোশ্যাল ম্যানেজ অনুমতি লাগবে।</p>}
          <ErrorLine>{error}</ErrorLine>
        </div>
      )}
    </Frame>
  );
}


/** The comment-AI settings as a dialog (পোস্ট tab) or as a page of its own (AI এজেন্ট section). */
function Frame({ inline, onClose, footer, children }) {
  if (!inline) {
    return <Dialog title="কমেন্ট ও ইনবক্সের AI এজেন্ট" icon="bot" onClose={onClose} width="max-w-2xl" footer={footer}>{children}</Dialog>;
  }
  return (
    <div className="w-full overflow-hidden rounded-xl border border-[#E4E7EC] bg-white">
      {children}
      {footer && <div className="flex items-center justify-end gap-2 border-t border-[#EAECF0] bg-[#FCFCFD] px-4 py-3 sm:px-5">{footer}</div>}
    </div>
  );
}
