// The AI side panel and the page beside it (user, 20 Dec 2026: "templete gulo fillup kore dite parbe, kothai ki likhte
// hobe suggestion dite parbe, kon button, kon box er ki kaj bole dite parbe. but final send, submit button click korte
// parbe na"). pageControls() = the boxes and buttons the person sees (for the AI to explain / fill); fillPage() = the AI's
// values typed into those boxes. NOTHING here ever clicks a button or submits a form — the person presses send / submit.

const SKIP_TYPES = new Set(["hidden", "password", "file", "submit", "button", "reset", "image"]);
const SECRET = /pass|token|secret|api.?key|otp|pin\b|cvv|card/i;

function roots() {
  // an open dialog (a form in a pop-up) first, then the page itself — never the AI panel
  const dialogs = [...document.querySelectorAll("[role=dialog], dialog[open]")].filter((d) => !d.closest("[data-ai-panel]"));
  const main = document.querySelector("main.qf-main") || document.body;
  return dialogs.length ? [...dialogs, main] : [main];
}

const visible = (el) => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length) && !el.closest("[data-ai-panel], [data-ai-launcher]");

function labelOf(el) {
  const byFor = el.id ? document.querySelector(`label[for="${CSS.escape(el.id)}"]`) : null;
  const wrap = el.closest("label");
  const above = el.parentElement?.querySelector(":scope > label")?.innerText; // the form's own name, before a "লিখুন…" hint
  const near = el.parentElement?.querySelector("label, .label, span, p");
  const raw = el.getAttribute("aria-label") || byFor?.innerText || (wrap && wrap.innerText !== el.value ? wrap.innerText : "")
    || above || el.getAttribute("placeholder") || el.getAttribute("title") || (near && near !== el ? near.innerText : "") || el.name || "";
  return raw.replace(/\s+/g, " ").trim().slice(0, 60);
}

function boxes() {
  const seen = new Set();
  const out = [];
  for (const root of roots()) {
    for (const el of root.querySelectorAll("input, textarea, select, [contenteditable=true]")) {
      if (seen.has(el) || !visible(el) || el.disabled || el.readOnly) continue;
      const type = (el.getAttribute("type") || el.tagName).toLowerCase();
      if (SKIP_TYPES.has(type)) continue;
      const label = labelOf(el);
      if (SECRET.test(`${label} ${el.name || ""} ${el.autocomplete || ""}`)) continue;
      seen.add(el);
      out.push({ el, label, type });
    }
  }
  return out;
}

const buttonName = (el) => (el.getAttribute("aria-label") || el.innerText || el.getAttribute("title") || "").replace(/\s+/g, " ").trim().slice(0, 40);

function buttons() {
  const seen = new Set();
  const out = [];
  for (const root of roots()) {
    for (const el of root.querySelectorAll("button, [role=button], a[role=tab], [role=tab]")) {
      if (seen.has(el) || !visible(el)) continue;
      const name = buttonName(el);
      if (!name) continue;
      seen.add(el);
      out.push(name);
    }
  }
  return [...new Set(out)].slice(0, 40);
}

let sent = []; // the boxes of the last list the AI got: "b3" = that very box, even when the page changed meanwhile

/** "boxes: [b1] নাম (text) = "…" | … ; buttons: সেভ করুন · বাতিল …" — what the AI may explain / fill. */
export function pageControls() {
  try {
    sent = boxes().slice(0, 80);
    const list = sent.map((b, i) => {
      const value = b.el.isContentEditable ? b.el.innerText : b.el.type === "checkbox" ? (b.el.checked ? "✓" : "☐") : b.el.value;
      const opts = b.el.tagName === "SELECT" ? ` বিকল্প: ${[...b.el.options].map((o) => o.text.trim()).filter(Boolean).slice(0, 8).join(" / ")}` : "";
      return `[b${i + 1}] ${b.label || "(নামহীন ঘর)"} (${b.type}${b.el.required ? ", আবশ্যক" : ""})${value ? ` = "${String(value).slice(0, 60)}"` : " = খালি"}${opts}`;
    });
    const btn = buttons();
    return `ঘর: ${list.join(" | ") || "নেই"}\nবোতাম: ${btn.join(" · ") || "নেই"}`.slice(0, 9500);
  } catch {
    return "";
  }
}

const BN = "০১২৩৪৫৬৭৮৯";
/** What a number / date / time box takes: English digits, 2026-12-22. */
function forBox(type, value) {
  let v = String(value).trim();
  if (!["number", "date", "time", "tel"].includes(type)) return String(value);
  v = v.replace(/[০-৯]/g, (d) => BN.indexOf(d));
  const day = type === "date" && /^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$/.exec(v);
  return day ? `${day[3]}-${day[2].padStart(2, "0")}-${day[1].padStart(2, "0")}` : v;
}

function setValue(el, value) {
  if (el.isContentEditable) {
    el.focus();
    el.innerText = value;
    el.dispatchEvent(new InputEvent("input", { bubbles: true }));
    return true;
  }
  if (el.tagName === "SELECT") {
    const want = String(value).trim().toLowerCase();
    const opt = [...el.options].find((o) => o.value.toLowerCase() === want || o.text.trim().toLowerCase() === want)
      || [...el.options].find((o) => o.text.trim().toLowerCase().includes(want));
    if (!opt) return false;
    el.value = opt.value;
  } else if (el.type === "checkbox" || el.type === "radio") {
    const on = /^(true|1|yes|হ্যাঁ|✓|on)$/i.test(String(value).trim());
    if (el.checked === on) return true;
    // a React checkbox listens to clicks; this toggles the box only — never a button or a submit
    el.click();
    return true;
  } else {
    const proto = el.tagName === "TEXTAREA" ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, "value").set.call(el, forBox(el.type, value)); // React sees the new value
    if (String(value).trim() && !el.value) return false; // the box refused it (letters in a number box)
  }
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.dispatchEvent(new Event("change", { bubbles: true }));
  return true;
}

/** Type the AI's values into the page's boxes ({box: "b3" or a label, value}); returns what was filled / not found.
 *  Never presses send / submit (the person reviews and presses it). */
export function fillPage(fields) {
  const list = boxes();
  const filled = [];
  const missed = [];
  for (const f of fields || []) {
    const key = String(f.box || "").trim();
    const m = /^b(\d+)$/i.exec(key);
    const low = key.toLowerCase();
    const old = m && sent[Number(m[1]) - 1];
    const hit = m ? (old?.el.isConnected ? old : list.find((b) => old && b.label === old.label))
      : list.find((b) => b.label.toLowerCase() === low) || list.find((b) => low && b.label.toLowerCase().includes(low));
    if (!hit || !setValue(hit.el, f.value ?? "")) { missed.push(key); continue; }
    hit.el.style.outline = "2px solid #7C3AED";
    hit.el.style.outlineOffset = "2px";
    setTimeout(() => { hit.el.style.outline = ""; hit.el.style.outlineOffset = ""; }, 6000);
    filled.push(hit.label || key);
  }
  list.find((b) => filled.includes(b.label))?.el.scrollIntoView({ block: "center", behavior: "smooth" });
  return { filled, missed };
}

const wait = (ms) => new Promise((done) => { setTimeout(done, ms); });

/** Wait until the page stopped changing (same boxes and buttons three looks in a row, nothing "লোড হচ্ছে"); at most 8 s. */
async function settled() {
  let last = "";
  let same = 0;
  for (let i = 0; i < 40 && same < 3; i += 1) {
    await wait(200);
    const now = pageControls();
    const loading = /লোড হচ্ছে|খুলছে…/.test(document.querySelector("main.qf-main")?.innerText || "");
    same = now === last && !loading ? same + 1 : 0;
    last = now;
  }
}

// open_form presses ONLY a button that opens a form ("নতুন রিপোর্ট", "সম্পাদনা", a tab) — never one inside a form or a
// dialog, never save / submit / send / delete (the user's rule of 20 Dec 2026 stays)
const OPENS = /নতুন|সম্পাদনা|এডিট|\bnew\b|\bedit\b/i;
const NEVER = /সেভ|সংরক্ষণ|সাবমিট|জমা|পাঠা|মুছ|ডিলিট|নিশ্চিত|অনুমোদন|প্রকাশ|রিসেট|বাতিল|save|submit|send|delete|remove|confirm|approve|publish|reset|cancel/i;
function pressOpener(name) {
  const want = name.trim().toLowerCase();
  const el = [...document.querySelectorAll("main.qf-main button, main.qf-main [role=button], main.qf-main [role=tab]")]
    .find((b) => visible(b) && !b.disabled && buttonName(b).toLowerCase() === want);
  if (!el) return `"${name}" বোতাম পাতায় নেই`;
  const tab = el.getAttribute("role") === "tab";
  if (NEVER.test(buttonName(el)) || (!tab && (!OPENS.test(buttonName(el)) || el.closest("form, [role=dialog], dialog")))) {
    return `"${name}" ফর্ম খোলার বোতাম নয় — ব্যবহারকারীকে নিজে চাপতে বলো`;
  }
  el.click();
  return "";
}

/** open_form: go to the page and / or open the form on it now; returns what went wrong ("" = open). */
export async function openForm({ to, button }, navigate) {
  if (to && to !== window.location.pathname + window.location.search) navigate(to);
  if (to) await settled();
  const problem = button ? pressOpener(button) : "";
  if (button && !problem) await settled();
  return problem;
}

/** After fill_form: let the page take the values in, then say what is really written (for the AI's next step). */
export async function filledNote(results) {
  await wait(300);
  const filled = results.flatMap((r) => r.filled);
  const missed = results.flatMap((r) => r.missed);
  return `এইমাত্র লেখা হয়েছে: ${filled.join(" · ") || "কিছুই না"}${missed.length ? `; লেখা যায়নি: ${missed.join(" · ")}` : ""}`;
}
