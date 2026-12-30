import { Fragment, useMemo } from "react";

// A small Markdown subset, shown as React elements (never as HTML): # headings, paragraphs, **bold**, `code`,
// - / 1. lists (indented = nested), | tables |, > quotes. Used by the software documentation and the knowledge base's
// files (the file text is kept in this shape, so what is edited is what is shown).

/** **bold**, `code` — rendered as React elements (never as HTML). */
function inline(text, keyBase) {
  const out = [];
  const re = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let last = 0;
  let m;
  let i = 0;
  while ((m = re.exec(text)) !== null) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const token = m[0];
    out.push(token.startsWith("**")
      ? <strong key={`${keyBase}-${i++}`} className="font-bold text-[#101828]">{token.slice(2, -2)}</strong>
      : <code key={`${keyBase}-${i++}`} className="rounded bg-[#F2F4F7] px-1 py-0.5 font-mono text-[12px] text-[#344054]">{token.slice(1, -1)}</code>);
    last = m.index + token.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

const LIST = /^\s*([-*•]|\d+[.)])\s+/;
// a line that ends a sentence / a label line: the next line is a real new line, not the same sentence wrapped
const ENDS = /([।.!?:;)\]"”]|\p{Extended_Pictographic})\s*$/u;

/** chat mode: lines broken in the middle of a sentence are one line; a line ending a sentence keeps its break. */
function chatLines(lines) {
  const out = [];
  lines.forEach((l) => {
    if (out.length && !ENDS.test(out[out.length - 1])) out[out.length - 1] += ` ${l}`;
    else out.push(l);
  });
  return out;
}

function parseMarkdown(text) {
  const lines = (text || "").replace(/\r\n/g, "\n").split("\n");
  const out = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i += 1; continue; }
    const h = line.match(/^(#{1,6})\s+(.*)$/);
    if (h) { out.push({ type: `h${Math.min(h[1].length, 4)}`, text: h[2] }); i += 1; continue; }
    if (line.trim().startsWith("|")) {
      const rows = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) {
        const cells = lines[i].trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
        if (!cells.every((c) => /^:?-{2,}:?$/.test(c))) rows.push(cells);
        i += 1;
      }
      out.push({ type: "table", rows });
      continue;
    }
    if (LIST.test(line)) {
      const ordered = /^\s*\d+[.)]/.test(line);
      const items = [];
      // a numbered list right after a bullet list (or the other way) is a new list
      while (i < lines.length && LIST.test(lines[i]) && (/^\s*\d+[.)]/.test(lines[i]) === ordered || /^\s{2,}/.test(lines[i]))) {
        const depth = Math.min(Math.floor((lines[i].match(/^\s*/)[0].length) / 2), 4);
        const item = { text: lines[i].replace(LIST, ""), depth };
        i += 1;
        // a wrapped item: the next lines (indented, or a hard-wrapped sentence) belong to the same item
        while (i < lines.length && lines[i].trim() && !LIST.test(lines[i]) && !/^(#{1,6}\s|\||>)/.test(lines[i].trim())
          && (/^\s+/.test(lines[i]) || !ENDS.test(item.text))) {
          item.text += ` ${lines[i].trim()}`;
          i += 1;
        }
        items.push(item);
      }
      out.push({ type: ordered ? "ol" : "ul", items });
      continue;
    }
    if (line.startsWith(">")) {
      const quote = [];
      while (i < lines.length && lines[i].startsWith(">")) { quote.push(lines[i].replace(/^>\s?/, "")); i += 1; }
      out.push({ type: "quote", text: quote.join(" ") });
      continue;
    }
    const para = [];
    while (i < lines.length && lines[i].trim() && !/^(#{1,6}\s|\||>)/.test(lines[i]) && !LIST.test(lines[i])) {
      para.push(lines[i].trim());
      i += 1;
    }
    out.push({ type: "p", lines: para });
  }
  return out;
}

/** keepLines: a file's own line breaks stay; chat: an AI answer — wrapped lines joined, real line breaks kept. */
export default function MarkdownView({ text, keepLines = false, chat = false, className = "" }) {
  const blocks = useMemo(() => parseMarkdown(text), [text]);
  return (
    <div className={`space-y-3 text-sm leading-7 text-[#344054] ${className}`}>
      {blocks.map((b, k) => {
        if (b.type === "h1") return <h1 key={k} className="text-xl font-black text-[#101828]">{inline(b.text, k)}</h1>;
        if (b.type === "h2") return <h2 key={k} className="border-b border-[#EAECF0] pb-1 pt-2 text-base font-black text-[#101828]">{inline(b.text, k)}</h2>;
        if (b.type === "h3") return <h3 key={k} className="pt-1 text-sm font-bold text-[#101828]">{inline(b.text, k)}</h3>;
        if (b.type === "h4") return <h4 key={k} className="text-sm font-semibold text-[#344054]">{inline(b.text, k)}</h4>;
        if (b.type === "p") {
          // a document's own line breaks stay (a file); the documentation joins lines into one paragraph
          if (!keepLines && !chat) return <p key={k}>{inline(b.lines.join(" "), k)}</p>;
          return <p key={k}>{(chat ? chatLines(b.lines) : b.lines).map((l, j) => <Fragment key={j}>{j > 0 && <br />}{inline(l, `${k}-${j}`)}</Fragment>)}</p>;
        }
        if (b.type === "quote") return <p key={k} className="rounded-lg border-l-4 border-[#84ADFF] bg-[#F5F8FF] px-3 py-2 text-[13px]">{inline(b.text, k)}</p>;
        if (b.type === "ul" || b.type === "ol") {
          const List = b.type;
          return (
            <List key={k} className={`space-y-1 pl-5 ${b.type === "ol" ? "list-decimal" : "list-disc"}`}>
              {b.items.map((it, j) => <li key={j} style={it.depth ? { marginLeft: `${it.depth * 1.25}rem` } : undefined}>{inline(it.text, `${k}-${j}`)}</li>)}
            </List>
          );
        }
        if (b.type === "table") {
          const [head, ...rows] = b.rows;
          return (
            <div key={k} className="overflow-x-auto rounded-lg border border-[#EAECF0]">
              <table className="w-full text-left text-[13px]">
                <thead className="bg-[#F9FAFB] text-[#475467]">
                  <tr>{(head || []).map((c, j) => <th key={j} className="px-3 py-2 font-bold">{inline(c, `${k}-h${j}`)}</th>)}</tr>
                </thead>
                <tbody className="divide-y divide-[#F2F4F7]">
                  {rows.map((r, ri) => (
                    <tr key={ri}>{r.map((c, j) => <td key={j} className="px-3 py-2 align-top">{inline(c, `${k}-${ri}-${j}`)}</td>)}</tr>
                  ))}
                </tbody>
              </table>
            </div>
          );
        }
        return <Fragment key={k} />;
      })}
    </div>
  );
}
