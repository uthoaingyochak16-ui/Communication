import { useRef } from "react";
import { Link } from "react-router-dom";
import { API_BASE } from "../../api/guest.js";
import { backgroundOf } from "./bannerThemes.js";

/**
 * One banner, the same everywhere (editor preview, PC slideshow, phone carousel).
 * size: "wide" (PC) | "phone" (card) | "mini" (thumbnail in lists)
 * `preview` = not clickable. `editable` (editor only) = drag the text with the
 * mouse / finger, drag its corner to make it bigger or smaller → onStyle(patch).
 * banner.style (all optional):
 *   text:  pos_x/pos_y (9-point) · text_x/text_y (free, % centre) · text_scale 50-250 ·
 *          title_size · text_color · eyebrow · text_width
 *   photo: img_x/img_y focus · img_zoom · img_rot -180..180 · img_flip_x/img_flip_y ·
 *          img_bright · img_contrast · img_sat · img_gray · img_blur · img_opacity
 *   other: overlay_color · height · cta_style · accent · icon_size
 */
const HEIGHTS = { wide: { sm: 104, md: 132, lg: 184 }, phone: { sm: 112, md: 136, lg: 176 }, mini: { sm: 64, md: 64, lg: 64 } };
const TITLE = { wide: { sm: 16, md: 20, lg: 26, xl: 32 }, phone: { sm: 14, md: 16, lg: 19, xl: 22 }, mini: { sm: 12, md: 12, lg: 12, xl: 12 } };
const ICON = { wide: { sm: 44, md: 72, lg: 104 }, phone: { sm: 36, md: 58, lg: 80 }, mini: { sm: 22, md: 32, lg: 38 } };
const OVERLAY_RGB = { dark: "2,6,23", light: "255,255,255", brand: "37,84,199" };
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

export function photoStyle(st) {
  const zoom = (st.img_zoom ?? 100) / 100;
  const filters = [
    st.img_bright != null && st.img_bright !== 100 ? `brightness(${st.img_bright}%)` : "",
    st.img_contrast != null && st.img_contrast !== 100 ? `contrast(${st.img_contrast}%)` : "",
    st.img_sat != null && st.img_sat !== 100 ? `saturate(${st.img_sat}%)` : "",
    st.img_gray ? `grayscale(${st.img_gray}%)` : "",
    st.img_blur ? `blur(${st.img_blur}px)` : "",
  ].filter(Boolean).join(" ");
  return {
    objectPosition: `${st.img_x ?? 50}% ${st.img_y ?? 50}%`,
    transform: `rotate(${st.img_rot || 0}deg) scale(${zoom * (st.img_flip_x ? -1 : 1)}, ${zoom * (st.img_flip_y ? -1 : 1)})`,
    transformOrigin: `${st.img_x ?? 50}% ${st.img_y ?? 50}%`,
    filter: filters || undefined,
    opacity: st.img_opacity != null ? st.img_opacity / 100 : undefined,
  };
}

export default function BannerCard({ banner, size = "wide", preview = false, className = "", style, bare = false, editable = false, onStyle }) {
  const st = banner.style || {};
  const boxRef = useRef(null);
  const textRef = useRef(null);
  const drag = useRef(null);
  const bg = backgroundOf(banner.background);
  const dark = (banner.text_theme || bg.text) === "dark";
  const image = banner.image_url ? (banner.image_url.startsWith("http") ? banner.image_url : `${API_BASE}${banner.image_url}`) : "";
  const free = st.text_x != null && st.text_y != null;
  const posX = st.pos_x || (banner.align === "center" ? "center" : "left");
  const posY = st.pos_y || "middle";
  const scale = (st.text_scale ?? 100) / 100;
  const height = HEIGHTS[size][st.height || "md"];
  const titlePx = TITLE[size][st.title_size || "md"] * scale;
  const iconKey = st.icon_size || "md";
  const textColor = st.text_color || (dark ? "#0F172A" : "#FFFFFF");
  const subColor = st.text_color ? st.text_color : dark ? "#334155" : "rgba(255,255,255,.86)";
  const accent = st.accent || "#2554C7";
  const pad = size === "mini" ? "10px 12px" : size === "phone" ? "16px" : "18px 26px";

  const a = (banner.overlay ?? 45) / 100;
  const rgb = OVERLAY_RGB[st.overlay_color || (dark ? "light" : "dark")];
  const side = free ? (st.text_x < 40 ? "left" : st.text_x > 60 ? "right" : "center") : posX;
  const shade = side === "center"
    ? `rgba(${rgb},${a})`
    : `linear-gradient(${side === "left" ? "90deg" : "270deg"}, rgba(${rgb},${Math.min(0.95, a + 0.12)}) 0%, rgba(${rgb},${a}) 55%, rgba(${rgb},${Math.max(0, a - 0.25)}) 100%)`;

  const cta = {
    light: { background: "#FFFFFF", color: "#101828" },
    dark: { background: "#101828", color: "#FFFFFF" },
    outline: { background: "transparent", color: textColor, boxShadow: `inset 0 0 0 1.5px ${textColor}` },
    accent: { background: accent, color: "#FFFFFF" },
  }[st.cta_style || (dark ? "dark" : "light")];

  const eyebrow = st.eyebrow || (banner.auto ? "স্বয়ংক্রিয় পরামর্শ" : "");
  const textAlign = free ? side : posX;
  const alignItems = { left: "flex-start", center: "center", right: "flex-end" }[textAlign];
  const justify = { top: "flex-start", middle: "center", bottom: "flex-end" }[posY];
  const iconSide = side === "right" ? { left: 16 } : { right: 16 };
  const iconVert = posY === "bottom" ? { top: 10 } : { bottom: 10 };

  // ── dragging the text (editor) ──
  function startMove(e) {
    if (!editable || !boxRef.current || !textRef.current) return;
    e.preventDefault();
    e.stopPropagation();
    const box = boxRef.current.getBoundingClientRect();
    const t = textRef.current.getBoundingClientRect();
    const cx = ((t.left + t.width / 2 - box.left) / box.width) * 100;
    const cy = ((t.top + t.height / 2 - box.top) / box.height) * 100;
    drag.current = { mode: "move", box, dx: (e.clientX - box.left) / box.width * 100 - cx, dy: (e.clientY - box.top) / box.height * 100 - cy };
    e.currentTarget.setPointerCapture?.(e.pointerId);
    if (!free) onStyle?.({ text_x: Math.round(cx), text_y: Math.round(cy) });
  }
  function startScale(e) {
    if (!editable || !textRef.current) return;
    e.preventDefault();
    e.stopPropagation();
    const t = textRef.current.getBoundingClientRect();
    drag.current = { mode: "scale", x: e.clientX, w: t.width, start: st.text_scale ?? 100 };
    e.currentTarget.setPointerCapture?.(e.pointerId);
  }
  function onMove(e) {
    const d = drag.current;
    if (!d) return;
    if (d.mode === "move") {
      const x = clamp(((e.clientX - d.box.left) / d.box.width) * 100 - d.dx, 3, 97);
      const y = clamp(((e.clientY - d.box.top) / d.box.height) * 100 - d.dy, 5, 95);
      onStyle?.({ text_x: Math.round(x), text_y: Math.round(y) });
    } else {
      const next = clamp(Math.round(d.start * (1 + (e.clientX - d.x) / Math.max(60, d.w))), 50, 250);
      onStyle?.({ text_scale: next });
    }
  }
  function endDrag() { drag.current = null; }

  const textBlockStyle = free
    ? { position: "absolute", left: `${st.text_x}%`, top: `${st.text_y}%`, transform: "translate(-50%, -50%)", alignItems, textAlign, width: `${st.text_width ?? 70}%`, maxWidth: "96%" }
    : { alignItems, textAlign, maxWidth: `${st.text_width ?? (posX === "center" ? 90 : 80)}%` };

  const body = (
    <>
      {image && (
        <>
          <img src={image} alt="" draggable={false} className="pointer-events-none absolute inset-0 h-full w-full object-cover" style={photoStyle(st)} />
          <div className="pointer-events-none absolute inset-0" style={{ background: shade }} />
        </>
      )}
      {banner.icon && iconKey !== "none" && (
        <i className={`ti ${banner.icon} pointer-events-none absolute`} aria-hidden="true"
          style={{ fontSize: ICON[size][iconKey], color: dark ? "rgba(15,23,42,.10)" : "rgba(255,255,255,.22)", ...iconSide, ...iconVert }} />
      )}
      {!bare && (
        <div ref={textRef} className={`relative flex min-w-0 flex-col ${editable ? "cursor-move rounded-md outline-dashed outline-1 outline-offset-4 outline-white/70 hover:outline-2" : ""}`}
          style={{ ...textBlockStyle, touchAction: editable ? "none" : undefined }}
          onPointerDown={editable ? startMove : undefined} onPointerMove={editable ? onMove : undefined}
          onPointerUp={editable ? endDrag : undefined} onPointerCancel={editable ? endDrag : undefined}>
          {eyebrow && (
            <span className="font-bold uppercase tracking-wider" style={{ fontSize: (size === "mini" ? 8 : size === "phone" ? 10 : 11) * scale, color: st.accent && !image ? accent : subColor, opacity: 0.9 }}>{eyebrow}</span>
          )}
          <div className="line-clamp-2 font-extrabold leading-snug" style={{ fontSize: titlePx, color: textColor, textShadow: image ? "0 1px 8px rgba(0,0,0,.25)" : undefined }}>
            {banner.title || "শিরোনাম লিখুন"}
          </div>
          {banner.subtitle && (
            <div className="mt-0.5 line-clamp-2" style={{ fontSize: (size === "mini" ? 9.5 : size === "phone" ? 11.5 : 13.5) * scale, color: subColor }}>{banner.subtitle}</div>
          )}
          {banner.cta_label && size !== "mini" && (
            <span className="mt-2.5 inline-flex w-fit items-center gap-1 rounded-full font-bold shadow-sm"
              style={{ ...cta, fontSize: (size === "phone" ? 11 : 12.5) * scale, padding: size === "phone" ? "4px 12px" : "6px 15px" }}>
              {banner.cta_label} <i className="ti ti-arrow-right" aria-hidden="true" />
            </span>
          )}
          {editable && (
            <span role="slider" aria-label="লেখা ছোট-বড় করুন" aria-valuenow={st.text_scale ?? 100} title="টেনে ছোট-বড় করুন"
              onPointerDown={startScale} onPointerMove={onMove} onPointerUp={endDrag} onPointerCancel={endDrag}
              className="absolute -bottom-2.5 right-0 h-4 w-4 cursor-nwse-resize rounded-sm border-2 border-white bg-[#2554C7] shadow" style={{ touchAction: "none" }} />
          )}
        </div>
      )}
    </>
  );
  const radius = size === "phone" ? 24 : size === "mini" ? 12 : 18;
  const cls = `relative flex flex-col overflow-hidden ${className}`;
  const boxStyle = { background: bg.css, minHeight: height, height: size === "phone" || size === "mini" ? height : undefined, padding: pad, borderRadius: radius, justifyContent: justify, alignItems: free ? undefined : alignItems, ...style };
  const link = banner.cta_link;
  if (preview || editable || !link) return <div ref={boxRef} className={cls} style={boxStyle}>{body}</div>;
  if (/^https?:\/\//i.test(link)) return <a href={link} target="_blank" rel="noopener noreferrer" className={`${cls} transition active:scale-[.99]`} style={boxStyle}>{body}</a>;
  return <Link to={link} className={`${cls} transition active:scale-[.99]`} style={boxStyle}>{body}</Link>;
}
