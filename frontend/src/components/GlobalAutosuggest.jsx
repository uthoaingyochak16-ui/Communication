import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { getSuggestions } from "../api/guest.js";

/**
 * Type-ahead for (almost) every text box in the app, mounted once in AdminApp.
 *
 * While the user types, a small list appears under the box with
 *  - values this user typed in the same kind of box before (kept in this browser), and
 *  - related data from the software (/api/suggest — guest names, places,
 *    professions, program names, designations …, only what the user may see).
 * ↑/↓ choose, Enter / click fills the box, Esc closes. The box's own React
 * onChange still runs (the value is set through the native setter + an input event).
 *
 * Skipped: password / number / date fields, read-only boxes, and anything inside
 * [data-no-autosuggest] or with autocomplete="off" set on purpose by a form.
 */

const HISTORY_KEY = "qf_autosuggest_history_v1";
const MAX_HISTORY = 40;
const TEXT_TYPES = new Set(["", "text", "search", "email", "tel", "url"]);
const SECRET_RE = /password|passwd|secret|token|api.?key|private|otp|পাসওয়ার্ড|পাসওয়ার্ড|টোকেন|গোপন/i;

// field kind from the box's name / id / placeholder / label (Bangla + English)
const KIND_RULES = [
  ["mobile", /mobile|phone|tel\b|contact|মোবাইল|ফোন|নম্বর/i],
  ["email", /e-?mail|ইমেইল|ইমেল/i],
  ["location", /location|address|area|district|city|এলাকা|ঠিকানা|জেলা|থানা/i],
  ["profession", /profession|occupation|পেশা/i],
  ["program", /program|event|purpose|প্রোগ্রাম|ইভেন্ট|উদ্দেশ্য|অনুষ্ঠান/i],
  ["designation", /designation|পদবী/i],
  ["center", /center|centre|branch|সেন্টার|শাখা|সেল/i],
  ["stage", /stage|স্টেজ/i],
  ["user", /communicator|assignee|বাণীবাহক|ইউজার খুঁজুন/i],
  ["name", /name|নাম|অতিথি|guest/i],
];

// per signed-in user, so a shared computer never shows one person's entries to another
function historyKey() {
  try { return `${HISTORY_KEY}:${JSON.parse(sessionStorage.getItem("qf_current_user") || "null")?.id || "anon"}`; } catch { return HISTORY_KEY; }
}

function readHistory() {
  try { return JSON.parse(localStorage.getItem(historyKey()) || "{}") || {}; } catch { return {}; }
}

function writeHistory(history) {
  try { localStorage.setItem(historyKey(), JSON.stringify(history)); } catch { /* storage full / blocked */ }
}

function labelText(el) {
  const parts = [el.name, el.id, el.placeholder, el.getAttribute("aria-label"), el.dataset.suggest];
  const label = el.closest("label") || (el.id && document.querySelector(`label[for="${CSS.escape(el.id)}"]`));
  if (label) parts.push(label.textContent);
  else {
    // forms here often put the caption in a sibling <span>/<label> right above the box
    const prev = el.previousElementSibling;
    if (prev && prev.textContent && prev.textContent.length < 60) parts.push(prev.textContent);
  }
  return parts.filter(Boolean).join(" ").slice(0, 200);
}

function fieldKind(el) {
  if (el.dataset.suggest) return el.dataset.suggest;
  if (el.type === "email") return "email";
  if (el.type === "tel") return "mobile";
  const text = labelText(el);
  for (const [kind, re] of KIND_RULES) if (re.test(text)) return kind;
  return "text";
}

function eligible(el) {
  if (!el || el.tagName !== "INPUT") return false;
  if (!TEXT_TYPES.has((el.getAttribute("type") || "").toLowerCase())) return false;
  if (el.readOnly || el.disabled) return false;
  if (el.closest("[data-no-autosuggest]") || el.dataset.autosuggest === "off") return false;
  if ((el.getAttribute("autocomplete") || "").toLowerCase() === "off" && !el.dataset.suggest) return false;
  // never remember or suggest secrets (API keys, tokens, passwords shown as text)
  if (SECRET_RE.test(labelText(el))) return false;
  return true;
}

function setNativeValue(el, value) {
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value")?.set;
  if (setter) setter.call(el, value);
  else el.value = value;
  el.dispatchEvent(new Event("input", { bubbles: true }));
}

export default function GlobalAutosuggest() {
  const [state, setState] = useState(null); // { el, kind, items, active, rect }
  const stateRef = useRef(null);
  stateRef.current = state;
  const timer = useRef(null);
  const cache = useRef(new Map());
  const requestId = useRef(0);

  const close = useCallback(() => setState(null), []);

  const remember = useCallback((el) => {
    if (!eligible(el)) return;
    const value = (el.value || "").trim();
    if (value.length < 2 || value.length > 120) return;
    const kind = fieldKind(el);
    const history = readHistory();
    const list = (history[kind] || []).filter((v) => v.toLowerCase() !== value.toLowerCase());
    history[kind] = [value, ...list].slice(0, MAX_HISTORY);
    writeHistory(history);
  }, []);

  const lookup = useCallback((el) => {
    const q = (el.value || "").trim();
    if (!q) return close();
    const kind = fieldKind(el);
    const lower = q.toLowerCase();
    const local = (readHistory()[kind] || []).filter((v) => v.toLowerCase().includes(lower) && v.toLowerCase() !== lower);
    const show = (remote) => {
      const merged = [];
      for (const value of [...local, ...remote]) {
        if (value && value.toLowerCase() !== lower && !merged.some((m) => m.toLowerCase() === value.toLowerCase())) merged.push(value);
      }
      if (!merged.length || document.activeElement !== el) return close();
      setState({ el, kind, items: merged.slice(0, 8), active: -1, rect: el.getBoundingClientRect(), localCount: local.length });
    };
    show([]);
    const key = `${kind}|${lower}`;
    if (cache.current.has(key)) return show(cache.current.get(key));
    const id = ++requestId.current;
    getSuggestions(kind, q)
      .then((res) => {
        const items = res.data?.items || [];
        cache.current.set(key, items);
        if (cache.current.size > 300) cache.current.delete(cache.current.keys().next().value);
        if (id === requestId.current) show(items);
      })
      .catch(() => {});
  }, [close]);

  const choose = useCallback((value) => {
    const current = stateRef.current;
    if (!current) return;
    setNativeValue(current.el, value);
    remember(current.el);
    close();
    current.el.focus();
  }, [close, remember]);

  useEffect(() => {
    const onInput = (event) => {
      const el = event.target;
      if (!eligible(el) || !event.isTrusted) return;
      clearTimeout(timer.current);
      timer.current = setTimeout(() => lookup(el), 180);
    };
    const onKeyDown = (event) => {
      const current = stateRef.current;
      if (!current || event.target !== current.el) return;
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        const delta = event.key === "ArrowDown" ? 1 : -1;
        setState((s) => s && { ...s, active: (s.active + delta + s.items.length) % s.items.length });
      } else if (event.key === "Enter" && current.active >= 0) {
        event.preventDefault();
        event.stopPropagation();
        choose(current.items[current.active]);
      } else if (event.key === "Escape") {
        event.stopPropagation();
        close();
      } else if (event.key === "Tab") {
        close();
      }
    };
    const onFocusOut = (event) => {
      remember(event.target);
      // a click on the list happens before blur finishes — keep it open a moment
      setTimeout(() => {
        const current = stateRef.current;
        if (current && document.activeElement !== current.el) close();
      }, 150);
    };
    const onScroll = () => {
      const current = stateRef.current;
      if (current) setState((s) => s && { ...s, rect: s.el.getBoundingClientRect() });
    };
    const onSubmit = (event) => {
      event.target.querySelectorAll?.("input").forEach((el) => remember(el));
    };
    document.addEventListener("input", onInput, true);
    document.addEventListener("keydown", onKeyDown, true);
    document.addEventListener("focusout", onFocusOut, true);
    document.addEventListener("submit", onSubmit, true);
    window.addEventListener("scroll", onScroll, true);
    window.addEventListener("resize", onScroll);
    return () => {
      clearTimeout(timer.current);
      document.removeEventListener("input", onInput, true);
      document.removeEventListener("keydown", onKeyDown, true);
      document.removeEventListener("focusout", onFocusOut, true);
      document.removeEventListener("submit", onSubmit, true);
      window.removeEventListener("scroll", onScroll, true);
      window.removeEventListener("resize", onScroll);
    };
  }, [lookup, choose, close, remember]);

  if (!state || !state.items.length) return null;
  const { rect } = state;
  const below = window.innerHeight - rect.bottom > 220 || rect.top < 220;
  const style = {
    position: "fixed",
    left: Math.max(8, Math.min(rect.left, window.innerWidth - Math.max(rect.width, 200) - 8)),
    width: Math.max(rect.width, 200),
    zIndex: 1000,
    ...(below ? { top: rect.bottom + 4 } : { bottom: window.innerHeight - rect.top + 4 }),
  };
  return createPortal(
    <ul
      role="listbox"
      aria-label="পরামর্শ"
      data-autosuggest-list
      style={style}
      className="max-h-56 overflow-y-auto rounded-xl border border-[#D0D5DD] bg-white py-1 text-sm shadow-xl"
      onMouseDown={(event) => event.preventDefault()}
    >
      {state.items.map((item, index) => (
        <li key={item} role="option" aria-selected={index === state.active}>
          <button
            type="button"
            onClick={() => choose(item)}
            className={`flex w-full items-center gap-2 px-3 py-1.5 text-left ${index === state.active ? "bg-[#EEF4FF] text-[#1D3FA8]" : "text-[#344054] hover:bg-[#F9FAFB]"}`}
          >
            <i className={`ti ${index < state.localCount ? "ti-history" : "ti-database-search"} text-[13px] text-[#98A2B3]`} aria-hidden="true" />
            <span className="truncate">{item}</span>
          </button>
        </li>
      ))}
    </ul>,
    document.body,
  );
}
