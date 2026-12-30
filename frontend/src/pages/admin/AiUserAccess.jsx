// Roles → AI অ্যাক্সেস → ইউজার অনুযায়ী (user, 20 Dec 2026: "role wise and user wise ai chat agent er access daw"):
// one person's AI access on top of their role — give (চালু), take away (বন্ধ) or leave it to the role (রোল অনুযায়ী).
import { useEffect, useMemo, useState } from "react";
import { getAiUserAccess, listUsers, setAiUserAccess } from "../../api/guest.js";
import { ErrorLine, INPUT, errorText } from "./ui.jsx";
import PermissionLabel from "../../components/PermissionHelp.jsx";

const CHOICES = [
  [null, "রোল অনুযায়ী"],
  [true, "চালু"],
  [false, "বন্ধ"],
];

export default function AiUserAccess({ items }) {
  const [users, setUsers] = useState([]);
  const [query, setQuery] = useState("");
  const [userId, setUserId] = useState("");
  const [data, setData] = useState(null);
  const [overrides, setOverrides] = useState([]);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    listUsers().then((r) => setUsers(Array.isArray(r.data) ? r.data : r.data?.items || [])).catch(() => {});
    getAiUserAccess().then((r) => setOverrides(r.data.overrides || [])).catch(() => {});
  }, []);

  useEffect(() => {
    if (!userId) { setData(null); return; }
    let alive = true;
    getAiUserAccess(userId)
      .then((r) => { if (alive) { setData(r.data.person); setOverrides(r.data.overrides || []); setError(""); } })
      .catch((err) => { if (alive) setError(errorText(err, "লোড করা যায়নি।")); });
    return () => { alive = false; };
  }, [userId]);

  const found = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return [];
    return users.filter((u) => `${u.name || ""} ${u.username || ""} ${u.email || ""}`.toLowerCase().includes(q)).slice(0, 8);
  }, [users, query]);

  async function choose(key, value) {
    setBusy(key);
    setError("");
    try {
      await setAiUserAccess(userId, key, value);
      const r = await getAiUserAccess(userId);
      setData(r.data.person);
      setOverrides(r.data.overrides || []);
    } catch (err) {
      setError(errorText(err, "সংরক্ষণ করা যায়নি।"));
    } finally {
      setBusy("");
    }
  }

  return (
    <div className="flex flex-col gap-3">
      <p className="rounded-lg bg-[#F5F3FF] px-3 py-2 text-xs text-[#5B21B6]">
        একজন ইউজারকে তাঁর রোলের বাইরে আলাদা করে কোনো AI অ্যাক্সেস দিন বা বন্ধ করুন। <b>রোল অনুযায়ী</b> = রোল যা দেয় তা-ই।
        ইউজারের রোল বদলালেও এই আলাদা নিয়ম থাকে। অ্যাক্সেস না থাকলে AI চ্যাট বলে: “এটার অ্যাক্সেস আপনার নেই। লাগলে এডমিনের সাথে যোগাযোগ করুন।”
      </p>
      <div className="relative">
        <input className={INPUT} placeholder="ইউজারের নাম / ইমেইল লিখে খুঁজুন" value={query} onChange={(e) => setQuery(e.target.value)} aria-label="ইউজার খুঁজুন" />
        {found.length > 0 && (
          <ul className="absolute z-20 mt-1 w-full overflow-hidden rounded-lg border border-[#E4E7EC] bg-white shadow-lg">
            {found.map((u) => (
              <li key={u.id}>
                <button type="button" onClick={() => { setUserId(u.id); setQuery(""); }} className="w-full px-3 py-2 text-left text-sm hover:bg-[#F9FAFB]">
                  <b className="text-[#101828]">{u.name || u.username}</b> <span className="text-xs text-[#667085]">{u.email}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      {overrides.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <span className="font-semibold text-[#667085]">আলাদা নিয়ম আছে:</span>
          {overrides.map((o) => (
            <button key={o.user_id} type="button" onClick={() => setUserId(o.user_id)}
              className={`rounded-full border px-2 py-0.5 ${o.user_id === userId ? "border-[#7C3AED] bg-[#F5F3FF] text-[#5B21B6]" : "border-[#E4E7EC] text-[#344054]"}`}>
              {o.name} · {Object.keys(o.rules).length}
            </button>
          ))}
        </div>
      )}

      {data && (
        <div className="rounded-lg border border-[#E4E7EC]">
          <div className="flex items-center justify-between border-b border-[#F2F4F7] px-3 py-2">
            <b className="text-sm text-[#101828]">{data.name}</b>
            {data.is_super_admin && <span className="text-xs text-[#17368F]">সুপার এডমিন সবসময় সব পান</span>}
          </div>
          <ul className="divide-y divide-[#F2F4F7]">
            {items.map((item) => {
              const rule = Object.prototype.hasOwnProperty.call(data.rules || {}, item.key) ? data.rules[item.key] : null;
              const has = data.access[item.key];
              return (
                <li key={item.key} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm">
                  <span className="min-w-0 flex-1 text-[#344054]">
                    <PermissionLabel permission={item} />
                    <span className={`ml-2 text-[11px] font-semibold ${has ? "text-[#027A48]" : "text-[#B42318]"}`}>
                      {has ? "আছে" : "নেই"}{rule === null ? ` (রোল থেকে)` : ""}
                    </span>
                  </span>
                  <span className="inline-flex overflow-hidden rounded-lg border border-[#E4E7EC]" role="group" aria-label={`${item.label} — এই ইউজারের জন্য`}>
                    {CHOICES.map(([value, label]) => (
                      <button key={label} type="button" disabled={busy === item.key || data.is_super_admin} aria-pressed={rule === value}
                        onClick={() => choose(item.key, value)}
                        className={`px-2 py-1 text-[11px] font-bold disabled:opacity-50 ${rule === value ? (value === false ? "bg-[#FEF3F2] text-[#B42318]" : value ? "bg-[#ECFDF3] text-[#027A48]" : "bg-[#F2F4F7] text-[#344054]") : "bg-white text-[#667085]"}`}>
                        {label}{value === null ? ` (${data.from_role[item.key] ? "আছে" : "নেই"})` : ""}
                      </button>
                    ))}
                  </span>
                </li>
              );
            })}
          </ul>
        </div>
      )}
      <ErrorLine>{error}</ErrorLine>
    </div>
  );
}
