// Dark mode: generates src/styles/dark-theme.css from the colour classes the app really uses.
//
//   node scripts/gen-dark-theme.mjs        (or: npm run gen:dark)
//
// Run it again after adding new colours (a new bg-[#…] / text-slate-… class); `npm run build` runs it by itself). It scans src/**/*.{js,jsx} for colour
// utilities — arbitrary hex (bg-[#F9FAFB], text-[#101828]/80 …), the Tailwind palette (bg-white, text-slate-700 …)
// and this app's own tokens (tailwind.config.js: brand, ink, line, surface …) with their variants (hover:, focus:,
// group-hover:, placeholder:, sm:/md:/lg: …) — and writes `html.dark` overrides: same hue, lightness turned around
// for a dark screen (light backgrounds → dark surfaces, dark text → light text, light borders → dark borders,
// coloured text a little lighter so it stays readable). Light mode is untouched: every rule starts with html.dark.
import { readdirSync, readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import twColors from "tailwindcss/colors.js";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const SRC = join(ROOT, "src");
const OUT = join(SRC, "styles", "dark-theme.css");

// ── colours by name: Tailwind palette + this app's tokens ────────────────────
const NAMED = { white: "#ffffff", black: "#000000" };
const DEPRECATED = new Set(["lightBlue", "warmGray", "trueGray", "coolGray", "blueGray"]);
for (const name of Object.keys(twColors)) {
  if (DEPRECATED.has(name)) continue; // reading these getters prints a warning
  const v = twColors[name];
  if (typeof v === "object" && v) for (const [shade, hex] of Object.entries(v)) NAMED[`${name}-${shade}`] = hex;
}
const config = (await import(pathToFileURL(join(ROOT, "tailwind.config.js")).href)).default;
for (const [name, val] of Object.entries(config.theme?.extend?.colors || {})) {
  if (typeof val === "string") NAMED[name] = val;
  else for (const [k, hex] of Object.entries(val)) NAMED[k === "DEFAULT" ? name : `${name}-${k}`] = hex;
}

// ── colour maths ─────────────────────────────────────────────────────────────
function parseHex(h) {
  let s = h.replace("#", "");
  if (s.length === 3 || s.length === 4) s = s.split("").map((c) => c + c).join("");
  const n = (i) => parseInt(s.slice(i, i + 2), 16) / 255;
  return { r: n(0), g: n(2), b: n(4), a: s.length === 8 ? n(6) : 1 };
}
function toHsl({ r, g, b }) {
  const max = Math.max(r, g, b), min = Math.min(r, g, b), l = (max + min) / 2;
  let h = 0, s = 0;
  if (max !== min) {
    const d = max - min;
    s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
    h = max === r ? (g - b) / d + (g < b ? 6 : 0) : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
    h *= 60;
  }
  return { h, s, l };
}
function fromHsl(h, s, l) {
  const k = (n) => (n + h / 30) % 12, a = s * Math.min(l, 1 - l);
  const f = (n) => l - a * Math.max(-1, Math.min(k(n) - 3, Math.min(9 - k(n), 1)));
  return [f(0), f(8), f(4)].map((x) => Math.round(Math.max(0, Math.min(1, x)) * 255));
}
const luminance = (rgb) => rgb.map((v) => v / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
  .reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0); // WCAG relative luminance
const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
const COOL = 218; // the hue muted dark-mode text leans to
const NEUTRAL_HUE = 210, NEUTRAL_SAT = 0.069; // dark surfaces / borders: neutral grey on the user's page colour #1B1D1F
const WARM_TEXT = [244, 241, 234]; // #F4F1EA — bright text in dark mode (warm, matches the light mode's #FAF9F5)

function neutral({ s, l }) {
  const limit = l > 0.85 || l < 0.2 ? 0.5 : 0.28;
  return s < limit;
}

/** role: bg | text | border | ring → the dark colour as "r g b" + alpha. */
function darken(hex, role) {
  const c = parseHex(hex);
  const { h, s, l } = toHsl(c);
  const isNeutral = neutral({ s, l });
  let out;
  if (role === "bg") {
    if (isNeutral) {
      // page #1B1D1F (user's colour) < card (white → #242729) < raised greys (#2D3034 …) — so the layers show
      const L = l >= 0.995 ? 0.152 : l >= 0.975 ? 0.1137 : l >= 0.94 ? 0.19 : l >= 0.88 ? 0.225 : l >= 0.75 ? 0.27
        : l >= 0.5 ? 0.36 : l >= 0.25 ? 0.42 : 0.28;
      out = fromHsl(NEUTRAL_HUE, NEUTRAL_SAT, L);
    // soft tints (alerts, late rows, the open menu item) cover large areas: low saturation, so they do not glare or
    // vibrate against the text on a dark screen
    } else if (l > 0.85) out = fromHsl(h, 0.28, 0.175);
    else if (l > 0.6) out = fromHsl(h, 0.3, 0.23);
    else if (l < 0.12) out = fromHsl(h, s, 0.2);
    else {
      // solid accents (buttons with white text) stay; one where white reads a little too weakly (3–4.5:1, e.g.
      // emerald-600) goes just dark enough for 4.5:1 — it still shows ≥ 3:1 against a dark card
      const white = (rgb) => 1.05 / (luminance(rgb) + 0.05);
      const own = [c.r, c.g, c.b].map((x) => Math.round(x * 255));
      if (white(own) < 3 || white(own) >= 4.5) return { same: true };
      let L = l;
      do out = fromHsl(h, s, (L -= 0.005)); while (white(out) < 4.5);
    }
  } else if (role === "text" || role === "placeholder") {
    if (l >= 0.97) return null; // white / near-white text (on coloured buttons) stays
    // dark ink → light; light-grey "muted" text stays a readable mid grey (never darker than 0.62: ≥ 4.5:1 on cards)
    // placeholders never darker than 0.64 (#96A0B0, the same as dark-base.css): ≥ 4.8:1 even on chip surfaces
    // the bright end (main text, headings) is the warm off-white #F4F1EA (user's choice); muted greys stay cool mid tones
    if (isNeutral) {
      const L = l >= 0.85 ? 0.9 : clamp(0.95 - l * 0.5, role === "placeholder" ? 0.64 : 0.62, 0.92);
      out = L >= 0.8 ? WARM_TEXT : fromHsl(COOL, 0.14, L);
    }
    // coloured text: less saturated (no neon on dark) and light enough for ≥ 4.5:1 on cards / tinted chips
    else out = l >= 0.68 ? null : fromHsl(h, Math.min(s, 0.7), Math.max(0.76, l));
    if (!out) return null;
  } else if (role === "border") {
    // very light borders are decorative dividers (subtle, as in light mode); input / control borders (#D0D5DD …) and
    // strong coloured borders reach ≥ 3:1 on cards; strong colours lose their neon saturation. Input borders #747D86:
    // ≥ 3:1 on page, card and chip / hover surfaces alike
    if (isNeutral) out = fromHsl(NEUTRAL_HUE, NEUTRAL_SAT, l > 0.85 ? 0.25 : l > 0.7 ? 0.49 : l > 0.4 ? 0.5 : 0.6);
    else out = l > 0.75 ? fromHsl(h, 0.35, 0.34) : fromHsl(h, Math.min(s, 0.65), clamp(l, 0.64, 0.72));
  } else { // ring (focus)
    if (isNeutral) out = fromHsl(COOL, 0.2, 0.55);
    else out = fromHsl(h, clamp(s, 0.6, 0.75), clamp(l, 0.6, 0.7));
  }
  return { rgb: out.join(" "), a: c.a };
}

// ── what a class sets ────────────────────────────────────────────────────────
const PROPS = {
  bg: ["bg", (c) => `background-color: ${c}`],
  text: ["text", (c) => `color: ${c}`],
  placeholder: ["text", (c) => `color: ${c}`],
  fill: ["text", (c) => `fill: ${c}`],
  stroke: ["text", (c) => `stroke: ${c}`],
  accent: ["ring", (c) => `accent-color: ${c}`],
  caret: ["text", (c) => `caret-color: ${c}`],
  decoration: ["text", (c) => `text-decoration-color: ${c}`],
  border: ["border", (c) => `border-color: ${c}`],
  "border-t": ["border", (c) => `border-top-color: ${c}`],
  "border-b": ["border", (c) => `border-bottom-color: ${c}`],
  "border-l": ["border", (c) => `border-left-color: ${c}`],
  "border-r": ["border", (c) => `border-right-color: ${c}`],
  "border-x": ["border", (c) => `border-left-color: ${c}; border-right-color: ${c}`],
  "border-y": ["border", (c) => `border-top-color: ${c}; border-bottom-color: ${c}`],
  outline: ["ring", (c) => `outline-color: ${c}`],
  ring: ["ring", (c) => `--tw-ring-color: ${c}`],
  "ring-offset": ["bg", (c) => `--tw-ring-offset-color: ${c}`],
  divide: ["border", (c) => `border-color: ${c}`],
  from: ["bg", (c, z) => `--tw-gradient-from: ${c} var(--tw-gradient-from-position); --tw-gradient-to: ${z} var(--tw-gradient-to-position); --tw-gradient-stops: var(--tw-gradient-from), var(--tw-gradient-to)`],
  via: ["bg", (c, z) => `--tw-gradient-to: ${z} var(--tw-gradient-to-position); --tw-gradient-stops: var(--tw-gradient-from), ${c} var(--tw-gradient-via-position), var(--tw-gradient-to)`],
  to: ["bg", (c) => `--tw-gradient-to: ${c} var(--tw-gradient-to-position)`],
};
const PROP_RE = "(bg|text|placeholder|fill|stroke|accent|caret|decoration|border-[tblrxy]|border|outline|ring-offset|ring|divide|from|via|to)";
const TOKEN = new RegExp(`^((?:[a-z0-9-]+(?:\\[[^\\]]+\\])?:)*)(!)?${PROP_RE}-(\\[#[0-9A-Fa-f]{3,8}\\]|[a-z]+(?:-[a-z0-9]+)*)(?:\\/(\\d{1,3}))?$`);

const PSEUDO = {
  hover: ":hover", focus: ":focus", "focus-visible": ":focus-visible", "focus-within": ":focus-within", active: ":active",
  disabled: ":disabled", enabled: ":enabled", checked: ":checked", first: ":first-child", last: ":last-child",
  odd: ":nth-child(odd)", even: ":nth-child(even)", visited: ":visited", "aria-selected": '[aria-selected="true"]',
  "aria-checked": '[aria-checked="true"]', "aria-pressed": '[aria-pressed="true"]', "aria-expanded": '[aria-expanded="true"]',
  "aria-disabled": '[aria-disabled="true"]', "aria-current": "[aria-current]", open: "[open]",
};
const MEDIA = {
  sm: "(min-width: 640px)", md: "(min-width: 768px)", lg: "(min-width: 1024px)", xl: "(min-width: 1280px)", "2xl": "(min-width: 1536px)",
  "max-sm": "not all and (min-width: 640px)", "max-md": "not all and (min-width: 768px)", "max-lg": "not all and (min-width: 1024px)",
  "max-xl": "not all and (min-width: 1280px)", "motion-safe": "(prefers-reduced-motion: no-preference)",
};
const GROUP = { "group-hover": ".group:hover ", "group-focus": ".group:focus ", "group-focus-within": ".group:focus-within ",
  "group-aria-selected": '.group[aria-selected="true"] ', "group-disabled": ".group:disabled " };

const esc = (s) => s.replace(/[^a-zA-Z0-9_-]/g, (ch) => `\\${ch}`);

// ── scan ─────────────────────────────────────────────────────────────────────
function walk(dir, out = []) {
  for (const e of readdirSync(dir, { withFileTypes: true })) {
    const p = join(dir, e.name);
    if (e.isDirectory()) walk(p, out);
    else if (/\.(jsx?|tsx?)$/.test(e.name)) out.push(p);
  }
  return out;
}
const tokens = new Set();
for (const file of walk(SRC)) {
  for (const t of readFileSync(file, "utf8").split(/[\s"'`{}()<>,;=$]+/)) if (t.includes("-")) tokens.add(t);
}

const rules = new Map(); // media → [rule]
let count = 0;
for (const tok of [...tokens].sort()) {
  const m = tok.match(TOKEN);
  if (!m) continue;
  const [, variantStr, bang, prop, colorRaw, op] = m;
  const hex = colorRaw.startsWith("[") ? colorRaw.slice(1, -1) : NAMED[colorRaw];
  if (!hex || !/^#[0-9A-Fa-f]{3,8}$/.test(hex)) continue;
  if ((/^#0{3}(0{3})?$/.test(hex) || colorRaw === "black") && prop !== "text") continue; // black (backdrops, shadows) stays black; black text turns light
  if (colorRaw === "white" && op && Number(op) <= 40 && prop === "bg") continue; // faint white overlays on coloured parts stay
  const [baseRole, decl] = PROPS[prop];
  // a see-through near-black ground (the backdrop behind a pop-up) stays: turned lighter it was a navy haze
  if (prop === "bg" && op && toHsl(parseHex(hex)).l < 0.15) continue;
  // a border shown on focus is a focus indicator: bright like a focus ring, not a dark divider
  const role = baseRole === "border" && /(^|:)(focus|focus-visible|focus-within):/.test(variantStr || "") ? "ring"
    : prop === "placeholder" || /(^|:)placeholder:/.test(variantStr || "") ? "placeholder" : baseRole;
  const d = darken(hex, role);
  if (!d || d.same) continue;
  // see-through text (text-slate-400/60) fades into a dark ground: keep it full
  const alpha = baseRole === "text" ? 1 : op ? Number(op) / 100 : d.a;
  const color = `rgb(${d.rgb}${alpha < 1 ? ` / ${+alpha.toFixed(3)}` : ""})`;
  const zero = `rgb(${d.rgb} / 0)`;
  // variants
  const variants = variantStr ? variantStr.slice(0, -1).split(":") : [];
  let pseudo = "", group = "", media = [], ok = true, placeholder = prop === "placeholder";
  for (const v of variants) {
    if (PSEUDO[v]) pseudo += PSEUDO[v];
    else if (GROUP[v]) group += GROUP[v];
    else if (MEDIA[v]) media.push(MEDIA[v]);
    else if (v === "placeholder") placeholder = true;
    else if (v === "dark") ok = false; // the page's own dark: classes win anyway
    else { ok = false; break; }
  }
  if (!ok) continue;
  let sel = `html.dark ${group}.${esc(tok)}${pseudo}`;
  if (prop === "divide") sel += " > :not([hidden]) ~ :not([hidden])";
  if (placeholder) sel += "::placeholder";
  const body = decl(color, zero).split("; ").map((x) => `${x}${bang ? " !important" : ""}`).join("; ");
  const key = media.join(" and ");
  if (!rules.has(key)) rules.set(key, []);
  rules.get(key).push(`${sel} { ${body}; }`);
  count += 1;
}

let css = "/* GENERATED by scripts/gen-dark-theme.mjs — do not edit by hand; run `npm run gen:dark` after adding colours. */\n";
for (const [media, list] of [...rules.entries()].sort(([a], [b]) => (a === "" ? -1 : b === "" ? 1 : a.localeCompare(b)))) {
  css += media ? `@media ${media} {\n${list.map((r) => `  ${r}`).join("\n")}\n}\n` : `${list.join("\n")}\n`;
}
mkdirSync(dirname(OUT), { recursive: true });
writeFileSync(OUT, css);
console.log(`dark-theme.css: ${count} rules from ${tokens.size} tokens`);
