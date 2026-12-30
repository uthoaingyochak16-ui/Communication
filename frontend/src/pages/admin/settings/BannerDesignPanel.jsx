import { useRef, useState } from "react";
import { API_BASE, uploadBannerImage } from "../../../api/guest.js";
import { ACCENTS, BACKGROUNDS, ICONS, TEXT_COLORS } from "../../../components/banners/bannerThemes.js";

/** The advanced design tools of the banner editor (text · background · photo · button & icon · size). */
export default function BannerDesignPanel({ draft, set, setStyle }) {
  const st = draft.style || {};
  const [tab, setTab] = useState("text");
  const tabs = [
    { key: "text", label: "লেখা", icon: "ti-typography" },
    { key: "bg", label: "ব্যাকগ্রাউন্ড", icon: "ti-palette" },
    { key: "photo", label: "ছবি", icon: "ti-photo" },
    { key: "button", label: "বোতাম ও আইকন", icon: "ti-click" },
  ];
  return (
    <section className="rounded-xl border border-[#E4E7EC] bg-white">
      <div className="flex gap-1 overflow-x-auto border-b border-[#EAECF0] p-1.5">
        {tabs.map((t) => (
          <button key={t.key} type="button" onClick={() => setTab(t.key)}
            className={`flex flex-shrink-0 items-center gap-1 rounded-lg px-3 py-1.5 text-[12px] font-bold ${tab === t.key ? "bg-[#EEF4FF] text-[#2554C7]" : "text-[#475467] hover:bg-[#F9FAFB]"}`}>
            <i className={`ti ${t.icon}`} aria-hidden="true" /> {t.label}
          </button>
        ))}
      </div>
      <div className="space-y-4 p-4">
        {tab === "text" && <TextTools draft={draft} set={set} st={st} setStyle={setStyle} />}
        {tab === "bg" && <BackgroundTools draft={draft} set={set} st={st} setStyle={setStyle} />}
        {tab === "photo" && <PhotoTools draft={draft} set={set} st={st} setStyle={setStyle} />}
        {tab === "button" && <ButtonTools draft={draft} set={set} st={st} setStyle={setStyle} />}
      </div>
    </section>
  );
}

const LABEL = "mb-1.5 block text-[11px] font-black uppercase tracking-wide text-[#667085]";
const chip = (on) => `rounded-full border px-2.5 py-1 text-[11.5px] font-bold transition ${on ? "border-[#2554C7] bg-[#EEF4FF] text-[#2554C7]" : "border-[#E4E7EC] bg-white text-[#475467] hover:border-[#98A2B3]"}`;

function Chips({ label, value, options, onChange }) {
  return (
    <div>
      <span className={LABEL}>{label}</span>
      <div className="flex flex-wrap gap-1.5">
        {options.map((o) => <button key={o.key} type="button" className={chip(value === o.key)} onClick={() => onChange(o.key)}>{o.icon && <i className={`ti ${o.icon}`} />} {o.label}</button>)}
      </div>
    </div>
  );
}

function Range({ label, value, min, max, step = 1, unit = "", onChange }) {
  return (
    <label className="flex items-center gap-3 text-[12px] font-bold text-[#344054]">
      <span className="w-28 flex-shrink-0">{label}</span>
      <input type="range" min={min} max={max} step={step} value={value} onChange={(e) => onChange(Number(e.target.value))} className="min-w-0 flex-1 accent-[#2554C7]" />
      <span className="w-12 flex-shrink-0 text-right text-[11px] tabular-nums text-[#667085]">{value}{unit}</span>
    </label>
  );
}

function Swatches({ label, value, colors, onChange, allowNone, custom = true }) {
  return (
    <div>
      <span className={LABEL}>{label}</span>
      <div className="flex flex-wrap items-center gap-1.5">
        {allowNone && (
          <button type="button" onClick={() => onChange("")} title="ডিফল্ট"
            className={`flex h-7 w-7 items-center justify-center rounded-full border text-[10px] font-bold ${!value ? "border-[#2554C7] text-[#2554C7] ring-2 ring-[#2554C7] ring-offset-1" : "border-[#D0D5DD] text-[#667085]"}`}>অটো</button>
        )}
        {colors.map((c) => (
          <button key={c} type="button" title={c} onClick={() => onChange(c)}
            className={`h-7 w-7 rounded-full border border-black/10 ${value?.toLowerCase() === c.toLowerCase() ? "ring-2 ring-[#2554C7] ring-offset-1" : ""}`} style={{ background: c }} />
        ))}
        {custom && (
          <label className="relative flex h-7 cursor-pointer items-center gap-1 rounded-full border border-[#D0D5DD] px-2 text-[11px] font-bold text-[#475467]" title="নিজের রং">
            <i className="ti ti-color-picker" aria-hidden="true" /> নিজের
            <input type="color" value={value || "#2554C7"} onChange={(e) => onChange(e.target.value.toUpperCase())} className="absolute inset-0 cursor-pointer opacity-0" />
          </label>
        )}
      </div>
    </div>
  );
}

/** 3 × 3 picker for where the text sits */
export function PositionGrid({ st, setStyle, align }) {
  const px = st.pos_x || (align === "center" ? "center" : "left");
  const py = st.pos_y || "middle";
  return (
    <div>
      <span className={LABEL}>লেখার অবস্থান</span>
      <div className="grid w-[132px] grid-cols-3 gap-1 rounded-xl border border-[#E4E7EC] bg-[#F9FAFB] p-1.5">
        {["top", "middle", "bottom"].map((y) => ["left", "center", "right"].map((x) => {
          const on = st.text_x == null && px === x && py === y;
          return (
            <button key={`${x}-${y}`} type="button" onClick={() => setStyle({ pos_x: x, pos_y: y, text_x: null, text_y: null })} title={`${{ left: "বাঁয়ে", center: "মাঝে", right: "ডানে" }[x]} · ${{ top: "উপরে", middle: "মাঝখানে", bottom: "নিচে" }[y]}`}
              className={`flex h-9 items-center justify-center rounded-lg transition ${on ? "bg-[#2554C7]" : "bg-white hover:bg-[#EEF4FF]"}`}>
              <span className={`block h-1.5 rounded-full ${on ? "w-5 bg-white" : "w-4 bg-[#98A2B3]"}`} />
            </button>
          );
        }))}
      </div>
      <p className="mt-1 max-w-[150px] text-[10.5px] text-[#98A2B3]">{st.text_x != null ? "এখন নিজের মতো সরানো আছে — এখানে চাপলে ঘরে বসবে।" : "প্রিভিউতে লেখা ধরে টেনেও সরানো যায়।"}</p>
    </div>
  );
}

function TextTools({ draft, set, st, setStyle }) {
  return (
    <>
      <div className="flex flex-wrap gap-6">
        <PositionGrid st={st} setStyle={setStyle} align={draft.align} />
        <div className="min-w-[200px] flex-1 space-y-3">
          <Chips label="শিরোনামের আকার" value={st.title_size || "md"} onChange={(v) => setStyle({ title_size: v })}
            options={[{ key: "sm", label: "ছোট" }, { key: "md", label: "মাঝারি" }, { key: "lg", label: "বড়" }, { key: "xl", label: "অনেক বড়" }]} />
          <Range label="লেখার চওড়া" value={st.text_width ?? 80} min={40} max={100} unit="%" onChange={(v) => setStyle({ text_width: v })} />
          <Range label="সব লেখার আকার" value={st.text_scale ?? 100} min={50} max={250} unit="%" onChange={(v) => setStyle({ text_scale: v })} />
        </div>
      </div>
      <div>
        <span className={LABEL}>ছোট লেবেল (শিরোনামের উপরে)</span>
        <input value={st.eyebrow || ""} maxLength={40} onChange={(e) => setStyle({ eyebrow: e.target.value })} placeholder="যেমন: নতুন · জরুরি · আজ"
          className="w-full rounded-lg border border-[#E4E7EC] px-3 py-2 text-[13px] outline-none focus:border-[#2554C7]" />
      </div>
      <div className="flex flex-wrap gap-6">
        <Chips label="লেখার রঙের ধরন" value={draft.text_theme} onChange={(v) => set({ text_theme: v })}
          options={[{ key: "light", label: "হালকা (সাদা)" }, { key: "dark", label: "গাঢ়" }]} />
        <Swatches label="লেখার নিজস্ব রং" value={st.text_color || ""} colors={TEXT_COLORS} allowNone onChange={(v) => setStyle({ text_color: v })} />
      </div>
    </>
  );
}

function BackgroundTools({ draft, set }) {
  return (
    <div>
      <span className={LABEL}>ব্যাকগ্রাউন্ড টেমপ্লেট</span>
      <div className="grid grid-cols-3 gap-2 sm:grid-cols-4">
        {BACKGROUNDS.map((b) => (
          <button key={b.key} type="button" onClick={() => set({ background: b.key, text_theme: draft.image_url ? draft.text_theme : b.text })}
            className={`group text-left ${draft.background === b.key ? "" : ""}`}>
            <span className={`block h-14 rounded-lg transition ${draft.background === b.key ? "ring-2 ring-[#2554C7] ring-offset-2" : "group-hover:scale-[1.03]"}`} style={{ background: b.css }} />
            <span className="mt-1 block truncate text-[10.5px] font-semibold text-[#475467]">{b.label}</span>
          </button>
        ))}
      </div>
      {draft.image_url && <p className="mt-2 rounded-lg bg-[#FFFAEB] px-3 py-2 text-[11px] text-[#B54708]">ছবি দেওয়া আছে — টেমপ্লেট ছবির নিচে থাকবে। শুধু টেমপ্লেট দেখাতে "ছবি" ট্যাব থেকে ছবি সরান।</p>}
    </div>
  );
}

function PhotoTools({ draft, set, st, setStyle }) {
  const fileRef = useRef(null);
  const [status, setStatus] = useState({ busy: false, error: "", ok: "" });
  const [url, setUrl] = useState("");
  const [drag, setDrag] = useState(false);
  const src = draft.image_url ? (draft.image_url.startsWith("http") ? draft.image_url : `${API_BASE}${draft.image_url}`) : "";

  async function uploadFile(file) {
    if (!file) return;
    if (!file.type.startsWith("image/")) return setStatus({ busy: false, error: "শুধু ছবির ফাইল দিন (JPG, PNG, WEBP)", ok: "" });
    if (file.size > 20 * 1024 * 1024) return setStatus({ busy: false, error: "ছবি সর্বোচ্চ 20 MB হতে পারবে", ok: "" });
    setStatus({ busy: true, error: "", ok: "" });
    try {
      const r = await uploadBannerImage(file);
      set({ image_url: r.data.url });
      setStatus({ busy: false, error: "", ok: "✓ ছবি বসানো হয়েছে" });
    } catch (e) {
      setStatus({ busy: false, error: e.response?.data?.detail || "ছবি আপলোড করা যায়নি — আবার চেষ্টা করুন", ok: "" });
    }
  }
  function useUrl() {
    const value = url.trim();
    if (!/^https:\/\/\S+$/i.test(value)) return setStatus({ busy: false, error: "https:// দিয়ে শুরু হওয়া ছবির লিংক দিন", ok: "" });
    set({ image_url: value });
    setUrl("");
    setStatus({ busy: false, error: "", ok: "✓ ছবির লিংক বসানো হয়েছে" });
  }
  function pickFocus(e) {
    const r = e.currentTarget.getBoundingClientRect();
    setStyle({ img_x: Math.round(((e.clientX - r.left) / r.width) * 100), img_y: Math.round(((e.clientY - r.top) / r.height) * 100) });
  }

  return (
    <>
      <div
        onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); uploadFile(e.dataTransfer.files?.[0]); }}
        className={`rounded-xl border-2 border-dashed p-4 text-center transition ${drag ? "border-[#2554C7] bg-[#EEF4FF]" : "border-[#D0D5DD] bg-[#F9FAFB]"}`}>
        <input ref={fileRef} type="file" accept="image/*" className="hidden" onChange={(e) => { uploadFile(e.target.files?.[0]); e.target.value = ""; }} />
        <i className="ti ti-cloud-upload text-[#2554C7]" style={{ fontSize: 28 }} aria-hidden="true" />
        <p className="mt-1 text-[12.5px] font-bold text-[#344054]">ছবি এখানে টেনে আনুন অথবা</p>
        <button type="button" onClick={() => fileRef.current?.click()} disabled={status.busy}
          className="mt-2 rounded-full bg-[#2554C7] px-4 py-1.5 text-xs font-bold text-white hover:bg-[#17368F] disabled:opacity-50">
          {status.busy ? "আপলোড হচ্ছে…" : draft.image_url ? "অন্য ছবি বাছাই করুন" : "কম্পিউটার / ফোন থেকে বাছাই করুন"}
        </button>
        <p className="mt-1.5 text-[10.5px] text-[#98A2B3]">JPG, PNG, WEBP · সর্বোচ্চ 20 MB · চওড়া (যেমন 1600×500) ছবি সবচেয়ে ভালো দেখায়</p>
      </div>
      <div className="flex gap-2">
        <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="অথবা ছবির লিংক দিন — https://…"
          className="min-w-0 flex-1 rounded-lg border border-[#E4E7EC] px-3 py-2 text-[12.5px] outline-none focus:border-[#2554C7]" />
        <button type="button" onClick={useUrl} className="rounded-lg border border-[#D0D5DD] px-3 text-xs font-bold text-[#344054] hover:border-[#2554C7] hover:text-[#2554C7]">বসান</button>
      </div>
      {status.error && <div className="rounded-lg bg-[#FEF3F2] px-3 py-2 text-[12px] font-semibold text-[#D92D20]">{status.error}</div>}
      {status.ok && <div className="rounded-lg bg-[#ECFDF3] px-3 py-2 text-[12px] font-semibold text-[#027A48]">{status.ok}</div>}

      {src && (
        <>
          <div>
            <span className={LABEL}>ছবির কোন অংশ দেখাবে — ছবিতে ক্লিক করুন</span>
            <div className="relative cursor-crosshair overflow-hidden rounded-lg border border-[#E4E7EC]" onClick={pickFocus}>
              <img src={src} alt="ব্যানারের ছবি" className="block max-h-44 w-full object-contain" draggable={false}
                style={{ transform: `rotate(${st.img_rot || 0}deg) scale(${st.img_flip_x ? -1 : 1}, ${st.img_flip_y ? -1 : 1})`, filter: [st.img_bright != null && `brightness(${st.img_bright}%)`, st.img_contrast != null && `contrast(${st.img_contrast}%)`, st.img_sat != null && `saturate(${st.img_sat}%)`, st.img_gray && `grayscale(${st.img_gray}%)`].filter(Boolean).join(" ") || undefined }} />
              <span className="pointer-events-none absolute h-6 w-6 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white bg-[#2554C7]/60 shadow-[0_0_0_2px_rgba(37,84,199,.6)]"
                style={{ left: `${st.img_x ?? 50}%`, top: `${st.img_y ?? 50}%` }} />
            </div>
          </div>
          <div>
            <span className={LABEL}>ঘোরানো ও উল্টানো</span>
            <div className="flex flex-wrap items-center gap-1.5">
              <button type="button" className={chip(false)} onClick={() => setStyle({ img_rot: (((st.img_rot || 0) - 90 + 540) % 360) - 180 })} title="বাঁয়ে ৯০°"><i className="ti ti-rotate-2" /> বাঁয়ে</button>
              <button type="button" className={chip(false)} onClick={() => setStyle({ img_rot: (((st.img_rot || 0) + 90 + 540) % 360) - 180 })} title="ডানে ৯০°"><i className="ti ti-rotate-clockwise-2" /> ডানে</button>
              <button type="button" className={chip(Boolean(st.img_flip_x))} onClick={() => setStyle({ img_flip_x: !st.img_flip_x })} title="ডান-বাঁ উল্টান (আয়না)"><i className="ti ti-flip-vertical" /> আয়না</button>
              <button type="button" className={chip(Boolean(st.img_flip_y))} onClick={() => setStyle({ img_flip_y: !st.img_flip_y })} title="উপর-নিচ উল্টান"><i className="ti ti-flip-horizontal" /> উপর-নিচ</button>
            </div>
          </div>
          <Range label="সূক্ষ্ম ঘোরানো" value={st.img_rot ?? 0} min={-180} max={180} unit="°" onChange={(v) => setStyle({ img_rot: v })} />
          <Range label="জুম" value={st.img_zoom ?? 100} min={100} max={250} unit="%" onChange={(v) => setStyle({ img_zoom: v })} />
          <div className="rounded-lg border border-[#EAECF0] p-3">
            <span className={LABEL}><i className="ti ti-photo-edit" /> ছবির রং ও আলো</span>
            <div className="space-y-2">
              <Range label="উজ্জ্বলতা" value={st.img_bright ?? 100} min={40} max={160} unit="%" onChange={(v) => setStyle({ img_bright: v })} />
              <Range label="কনট্রাস্ট" value={st.img_contrast ?? 100} min={40} max={160} unit="%" onChange={(v) => setStyle({ img_contrast: v })} />
              <Range label="রঙের গাঢ়তা" value={st.img_sat ?? 100} min={0} max={200} unit="%" onChange={(v) => setStyle({ img_sat: v })} />
              <Range label="সাদা-কালো" value={st.img_gray ?? 0} min={0} max={100} unit="%" onChange={(v) => setStyle({ img_gray: v })} />
              <Range label="ঝাপসা" value={st.img_blur ?? 0} min={0} max={12} unit="px" onChange={(v) => setStyle({ img_blur: v })} />
              <Range label="ছবির স্বচ্ছতা" value={st.img_opacity ?? 100} min={10} max={100} unit="%" onChange={(v) => setStyle({ img_opacity: v })} />
            </div>
          </div>
          <Chips label="ছবির উপর ছায়ার রং" value={st.overlay_color || (draft.text_theme === "dark" ? "light" : "dark")} onChange={(v) => setStyle({ overlay_color: v })}
            options={[{ key: "dark", label: "কালো" }, { key: "light", label: "সাদা" }, { key: "brand", label: "নীল" }]} />
          <Range label="ছায়া কতটা গাঢ়" value={draft.overlay} min={0} max={85} unit="%" onChange={(v) => set({ overlay: v })} />
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={() => setStyle({ img_x: 50, img_y: 50, img_zoom: 100, img_blur: 0, img_rot: 0, img_flip_x: false, img_flip_y: false, img_bright: 100, img_contrast: 100, img_sat: 100, img_gray: 0, img_opacity: 100 })} className="rounded-lg border border-[#D0D5DD] px-3 py-1.5 text-xs font-bold text-[#344054]">ছবির সব সেটিং আগের মতো</button>
            <button type="button" onClick={() => { set({ image_url: "" }); setStatus({ busy: false, error: "", ok: "" }); }} className="rounded-lg border border-[#FDA29B] px-3 py-1.5 text-xs font-bold text-[#D92D20]">ছবি সরান</button>
          </div>
        </>
      )}
    </>
  );
}

function ButtonTools({ draft, set, st, setStyle }) {
  return (
    <>
      <Chips label="বোতামের ধরন" value={st.cta_style || (draft.text_theme === "dark" ? "dark" : "light")} onChange={(v) => setStyle({ cta_style: v })}
        options={[{ key: "light", label: "সাদা" }, { key: "dark", label: "গাঢ়" }, { key: "outline", label: "শুধু বর্ডার" }, { key: "accent", label: "রঙিন" }]} />
      <Swatches label="বোতাম ও লেবেলের রং" value={st.accent || ""} colors={ACCENTS} allowNone onChange={(v) => setStyle({ accent: v, ...(v && !st.cta_style ? { cta_style: "accent" } : {}) })} />
      <Chips label="ব্যানারের উচ্চতা" value={st.height || "md"} onChange={(v) => setStyle({ height: v })}
        options={[{ key: "sm", label: "নিচু" }, { key: "md", label: "মাঝারি" }, { key: "lg", label: "উঁচু" }]} />
      <Chips label="আইকনের আকার" value={st.icon_size || "md"} onChange={(v) => setStyle({ icon_size: v })}
        options={[{ key: "none", label: "লুকান" }, { key: "sm", label: "ছোট" }, { key: "md", label: "মাঝারি" }, { key: "lg", label: "বড়" }]} />
      <div>
        <span className={LABEL}>আইকন</span>
        <div className="flex flex-wrap gap-1.5">
          <button type="button" className={`${chip(!draft.icon)} h-9 w-9 !px-0`} onClick={() => set({ icon: "" })} title="আইকন নেই">—</button>
          {ICONS.map((ic) => (
            <button key={ic} type="button" onClick={() => set({ icon: ic })} title={ic.replace("ti-", "")}
              className={`flex h-9 w-9 items-center justify-center rounded-lg border ${draft.icon === ic ? "border-[#2554C7] bg-[#EEF4FF] text-[#2554C7]" : "border-[#E4E7EC] text-[#475467] hover:border-[#98A2B3]"}`}>
              <i className={`ti ${ic}`} style={{ fontSize: 18 }} />
            </button>
          ))}
        </div>
      </div>
    </>
  );
}
