// Enter → next box, in every bigger form of the app (login, sign-up, account, program registration, …).
//
// Rules:
// - Works inside a <form> (or any element marked data-enter-nav) that has at least 2 boxes to fill,
//   so one-box search / chat forms keep "Enter = send".
// - Enter in a box moves the cursor to the next box; in the LAST box Enter does what it always did
//   (submits the form).
// - Textareas keep Enter = new line. Shift / Ctrl / Alt / Cmd + Enter are left alone.
// - A box that handles Enter itself (calls preventDefault), a suggestion list (role="combobox", list=…),
//   or anything inside data-no-enter-nav is left alone.
// - Phones: the keyboard's Enter key shows "Next" (enterkeyhint) on every box except the last.

const SKIP_TYPES = new Set(["hidden", "button", "submit", "reset", "image", "file", "range", "color"]);
const MIN_FIELDS = 2;

function container(el) {
  if (!el || el.closest("[data-no-enter-nav]")) return null;
  return el.closest("[data-enter-nav]") || el.form || el.closest("form");
}

function isFillable(el) {
  if (el.disabled || el.readOnly) return false;
  if (el.tagName === "INPUT" && SKIP_TYPES.has((el.type || "text").toLowerCase())) return false;
  if (el.tabIndex < 0) return false;
  if (el.closest("[hidden], [aria-hidden='true'], [inert]")) return false;
  return el.getClientRects().length > 0; // visible
}

function fieldsOf(root) {
  return Array.from(root.querySelectorAll("input, select, textarea")).filter(isFillable);
}

function handles(el) {
  if (!el || (el.tagName !== "INPUT" && el.tagName !== "SELECT")) return false;
  if (el.tagName === "INPUT" && SKIP_TYPES.has((el.type || "text").toLowerCase())) return false;
  if (el.getAttribute("role") === "combobox" || el.hasAttribute("list")) return false;
  if (el.getAttribute("aria-expanded") === "true") return false;
  return true;
}

function onKeyDown(event) {
  if (event.key !== "Enter" || event.defaultPrevented || event.isComposing || event.keyCode === 229) return;
  if (event.shiftKey || event.ctrlKey || event.altKey || event.metaKey) return;
  const el = event.target;
  if (!handles(el)) return;
  const root = container(el);
  if (!root) return;
  const fields = fieldsOf(root);
  if (fields.length < MIN_FIELDS) return;
  const index = fields.indexOf(el);
  if (index < 0 || index === fields.length - 1) return; // last box: Enter submits as before
  event.preventDefault();
  const next = fields[index + 1];
  next.focus();
  if (next.tagName === "INPUT" && typeof next.select === "function" && /^(text|tel|email|number|password|search|url)$/i.test(next.type)) {
    try { next.select(); } catch { /* some types cannot be selected */ }
  }
}

function onFocusIn(event) {
  const el = event.target;
  if (!handles(el) || el.dataset.enterHintAuto === undefined && el.hasAttribute("enterkeyhint")) return;
  const root = container(el);
  if (!root) return;
  const fields = fieldsOf(root);
  if (fields.length < MIN_FIELDS) return;
  const last = fields.indexOf(el) === fields.length - 1;
  el.setAttribute("enterkeyhint", last ? "done" : "next");
  el.dataset.enterHintAuto = "";
}

let installed = false;

export function installEnterToNext() {
  if (installed || typeof document === "undefined") return;
  installed = true;
  // bubble phase on document: React's own handlers (on the root) run first, so a box that
  // already uses Enter (preventDefault) keeps its behaviour
  document.addEventListener("keydown", onKeyDown);
  document.addEventListener("focusin", onFocusIn);
}
