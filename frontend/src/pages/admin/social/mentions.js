// @-tagging helpers (see MentionTextarea.jsx)

export const TOKEN = /(^|\s)@([^\s@]{0,40})$/u;

/** The picked people still tagged in the text when it is sent (each once). */
export function mentionsIn(text, picked) {
  const seen = new Set();
  return (picked || []).filter((m) => {
    if (seen.has(m.id) || !text.includes(`@${m.name}`)) return false;
    seen.add(m.id);
    return true;
  });
}

/** Add "@Name " for this person at the start of the text (once) and remember the mention. */
export function tagPerson(text, person) {
  const tag = `@${person.name}`;
  return text.includes(tag) ? text : `${tag} ${text}`.replace(/\s+$/, " ");
}
