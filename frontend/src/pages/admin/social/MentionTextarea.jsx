import { forwardRef, useImperativeHandle, useRef, useState } from "react";
import useAutoGrow from "../../../hooks/useAutoGrow.js";
import { TOKEN } from "./mentions.js";

// A textarea where typing "@" lists the people who commented on the post (like tagging on Facebook / Instagram).
// Picking one writes "@Name " into the text and remembers {id, name}; `mentionsIn(text, picked)` gives the ones still
// in the text when it is sent. The server turns them into the platform's real tag (Facebook @[id], Instagram @username)
// and only for people who commented on that same post.

function Face({ person, size = 24 }) {
  const [broken, setBroken] = useState(false);
  const letter = (person.name || "?").replace(/^@/, "").charAt(0).toUpperCase();
  if (person.avatar && !broken) {
    return <img src={person.avatar} alt="" referrerPolicy="no-referrer" onError={() => setBroken(true)}
      className="rounded-full bg-[#EAECF0] object-cover" style={{ width: size, height: size }} />;
  }
  return <span className="flex items-center justify-center rounded-full bg-[#EAECF0] text-[10px] font-bold text-[#475467]" style={{ width: size, height: size }}>{letter}</span>;
}

const MentionTextarea = forwardRef(function MentionTextarea({ value, onChange, people = [], onMention, onKeyDown, ...rest }, ref) {
  const box = useRef(null);
  const growRef = useAutoGrow(value || "", 160, box);
  const [query, setQuery] = useState(null); // null = list closed
  const [active, setActive] = useState(0);
  useImperativeHandle(ref, () => box.current);

  const matches = query === null ? [] : people
    .filter((p) => p.name && p.name.toLowerCase().includes(query.toLowerCase()))
    .slice(0, 6);

  function look(text, caret) {
    const found = TOKEN.exec(text.slice(0, caret));
    setQuery(found && people.length ? found[2] : null);
    setActive(0);
  }

  function pick(person) {
    const el = box.current;
    const caret = el ? el.selectionStart : value.length;
    const before = value.slice(0, caret).replace(TOKEN, (_m, space) => `${space}@${person.name} `);
    const next = before + value.slice(caret);
    onChange(next);
    onMention?.({ id: person.id, name: person.name });
    setQuery(null);
    setTimeout(() => { if (el) { el.focus(); el.setSelectionRange(before.length, before.length); } }, 0);
  }

  return (
    <div className="relative min-w-0 flex-1">
      <textarea ref={growRef} {...rest} value={value}
        onChange={(e) => { onChange(e.target.value); look(e.target.value, e.target.selectionStart); }}
        onClick={(e) => look(e.target.value, e.target.selectionStart)}
        onBlur={() => setTimeout(() => setQuery(null), 150)}
        onKeyDown={(e) => {
          if (matches.length) {
            if (e.key === "ArrowDown") { e.preventDefault(); setActive((i) => (i + 1) % matches.length); return; }
            if (e.key === "ArrowUp") { e.preventDefault(); setActive((i) => (i - 1 + matches.length) % matches.length); return; }
            if (e.key === "Enter" || e.key === "Tab") { e.preventDefault(); pick(matches[active]); return; }
            if (e.key === "Escape") { e.preventDefault(); setQuery(null); return; }
          }
          onKeyDown?.(e);
        }} />
      {matches.length > 0 && (
        <ul role="listbox" aria-label="ট্যাগ করার জন্য বেছে নিন"
          className="absolute bottom-full left-0 z-30 mb-1 max-h-56 w-64 max-w-[80vw] overflow-y-auto rounded-xl border border-[#E4E7EC] bg-white py-1 shadow-lg">
          <li className="px-3 pb-1 pt-0.5 text-[10px] font-semibold text-[#98A2B3]">এই পোস্টে যারা কমেন্ট করেছেন</li>
          {matches.map((p, i) => (
            <li key={p.id} role="option" aria-selected={i === active}>
              <button type="button" onMouseDown={(e) => { e.preventDefault(); pick(p); }} onMouseEnter={() => setActive(i)}
                className={`flex w-full items-center gap-2 px-3 py-1.5 text-left text-sm ${i === active ? "bg-[#EEF4FF] text-[#17368F]" : "text-[#344054]"}`}>
                <Face person={p} />
                <span className="truncate">{p.name}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
});

export default MentionTextarea;
