import { useEffect, useMemo, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { listSipNumbers, removeUserSip, setUserSip, switchUserSip } from "../../../api/guest.js";
import ProfileAvatar from "../../../components/ProfileAvatar.jsx";
import { useRealtimeRefresh } from "../../../realtime/RealtimeContext.jsx";
import { Modal } from "../ui.jsx";
import CallProvidersSection from "./CallProvidersSection.jsx";
import PbxServerPanel from "./PbxServerPanel.jsx";

const input = "w-full rounded-lg border border-[#D0D5DD] bg-white px-3 py-2 text-[13px] outline-none focus:border-[#2554C7]";

/** Who has which SIP number on the trunk. Nobody has one by default: an admin / Super Admin gives a user an
 *  extension (+ নতুন), switches it on / off, edits or removes it. Passwords are never shown.
 *  Super Admin: everyone; a group admin: the members of their own groups. */
export function SipNumbersList() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [editing, setEditing] = useState(null); // null = closed, {} = new, row = edit
  const [trunkOpen, setTrunkOpen] = useState(false);
  const [busy, setBusy] = useState("");

  const load = () => listSipNumbers()
    .then((res) => { setData(res.data); setError(""); })
    .catch((err) => setError(err.response?.data?.detail || "তালিকা লোড করা যায়নি"));
  useEffect(() => { load(); }, []);
  useRealtimeRefresh(["app_settings", "users"], load);

  const numbered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (data?.users || []).filter((u) => u.sip_number
      && (!q || `${u.name} ${u.username} ${u.sip_number} ${u.designation}`.toLowerCase().includes(q)));
  }, [data, query]);
  const canAddAny = (data?.users || []).some((u) => u.can_manage && !u.sip_number);

  async function act(key, fn) {
    setBusy(key);
    setError("");
    try { setData((await fn()).data); } catch (err) { setError(err.response?.data?.detail || "করা যায়নি"); } finally { setBusy(""); }
  }
  function remove(u) {
    if (!window.confirm(`${u.name}-এর SIP নম্বর (${u.sip_number}) মুছে ফেলবেন? তিনি আর সফটওয়্যার থেকে কল করতে পারবেন না।`)) return;
    act(`del:${u.user_id}`, () => removeUserSip(u.user_id));
  }

  if (!data) return <div className="py-6 text-center text-xs text-[#98A2B3]">{error || "লোড হচ্ছে…"}</div>;
  return (
    <div>
      {!data.trunk && (
        <div className="mb-2 rounded-lg bg-[#FFFAEB] px-3 py-2 text-[11px] text-[#B54708]">
          SIP ট্রাঙ্ক এখনো সেট করা হয়নি — {data.can_manage_trunk ? "উপরের \"SIP ট্রাঙ্ক\" বোতামে সেট করুন।" : "সুপার এডমিন সেট করবেন।"}
        </div>
      )}
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <span className="rounded-full bg-[#ECFDF3] px-2.5 py-1 text-[11px] font-bold text-[#027A48]">SIP নম্বর আছে: {numbered.length}</span>
        <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="নাম বা নম্বর খুঁজুন…"
          className="w-44 rounded-lg border border-[#D0D5DD] bg-white px-2 py-1.5 text-[12px] outline-none focus:border-[#2554C7]" />
        <div className="ml-auto flex gap-2">
          {data.can_manage_trunk && (
            <button type="button" onClick={() => setTrunkOpen(true)}
              className="rounded-lg border border-[#D0D5DD] bg-white px-3 py-1.5 text-[12px] font-bold text-[#344054] hover:border-[#84ADFF] hover:bg-[#EEF4FF]">
              <i className="ti ti-settings mr-1" aria-hidden="true" />SIP ট্রাঙ্ক
            </button>
          )}
          {canAddAny && (
            <button type="button" disabled={!data.trunk} onClick={() => setEditing({})} title={data.trunk ? "" : "আগে SIP ট্রাঙ্ক সেট করুন"}
              className="rounded-lg bg-[#2554C7] px-3 py-1.5 text-[12px] font-bold text-white hover:bg-[#17368F] disabled:opacity-50">
              + নতুন
            </button>
          )}
        </div>
      </div>
      {error && <div className="mb-2 rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs text-[#D92D20]">{error}</div>}
      <div className="max-h-[60vh] overflow-y-auto rounded-lg border border-[#E4E7EC]">
        <table className="w-full border-collapse text-left text-[12px]">
          <thead className="sticky top-0 bg-[#F9FAFB] text-[10.5px] font-bold uppercase tracking-wide text-[#667085]">
            <tr>
              <th className="px-3 py-2">ইউজার</th><th className="px-3 py-2">SIP নম্বর</th><th className="px-3 py-2">কলারের নাম</th>
              <th className="px-3 py-2">চালু</th><th className="px-3 py-2" />
            </tr>
          </thead>
          <tbody>
            {numbered.map((u) => (
              <tr key={u.user_id} className={`border-t border-[#F2F4F7] ${u.enabled ? "" : "bg-[#F9FAFB] text-[#98A2B3]"}`}>
                <td className="px-3 py-2">
                  <div className="flex items-center gap-2">
                    <ProfileAvatar name={u.name} imageUrl={u.profile_image_url} className="h-7 w-7" />
                    <div className="min-w-0">
                      <div className="truncate font-semibold text-[#101828]">{u.name}</div>
                      <div className="truncate text-[10.5px] text-[#98A2B3]">{u.designation || `@${u.username}`}</div>
                    </div>
                  </div>
                </td>
                <td className="px-3 py-2 font-mono font-bold text-[#2554C7]">{u.sip_number}</td>
                <td className="px-3 py-2 text-[#475467]">{u.display_name || "—"}</td>
                <td className="px-3 py-2">
                  <button type="button" role="switch" aria-checked={u.enabled} aria-label={`${u.name}-এর SIP চালু / বন্ধ`}
                    disabled={!u.can_manage || Boolean(busy)} onClick={() => act(`sw:${u.user_id}`, () => switchUserSip(u.user_id, !u.enabled))}
                    title={u.enabled ? "চালু — বন্ধ করলে ইনি কল করতে পারবেন না" : "বন্ধ — চালু করতে চাপুন"}
                    className={`relative h-5 w-9 rounded-full transition disabled:opacity-50 ${u.enabled ? "bg-[#0E9384]" : "bg-[#D0D5DD]"}`}>
                    <span className={`absolute top-0.5 h-4 w-4 rounded-full bg-white shadow transition-all ${u.enabled ? "left-[18px]" : "left-0.5"}`} />
                  </button>
                </td>
                <td className="whitespace-nowrap px-3 py-2 text-right">
                  {u.can_manage && (
                    <>
                      <button type="button" onClick={() => setEditing(u)} className="rounded-md px-2 py-1 text-[11px] font-bold text-[#2554C7] hover:bg-[#EEF4FF]">সম্পাদনা</button>
                      <button type="button" disabled={Boolean(busy)} onClick={() => remove(u)} className="rounded-md px-2 py-1 text-[11px] font-bold text-[#D92D20] hover:bg-[#FEF3F2]">মুছুন</button>
                    </>
                  )}
                </td>
              </tr>
            ))}
            {numbered.length === 0 && (
              <tr><td colSpan={5} className="px-3 py-6 text-center text-[#98A2B3]">
                {query ? "কেউ মেলেনি" : "এখনো কাউকে SIP নম্বর দেওয়া হয়নি — \"+ নতুন\" চেপে ইউজার ও নম্বর দিন।"}
              </td></tr>
            )}
          </tbody>
        </table>
      </div>

      {editing && (
        <SipForm row={editing.user_id ? editing : null} users={data.users} onClose={() => setEditing(null)}
          onSaved={(res) => { setData(res); setEditing(null); }} />
      )}
      {trunkOpen && (
        <Modal title="SIP ট্রাঙ্ক সেটআপ" onClose={() => { setTrunkOpen(false); load(); }} width="max-w-3xl">
          <CallProvidersSection embedded />
        </Modal>
      )}
    </div>
  );
}

/** Pop-up: give a user an extension (new) or change one (edit). */
function SipForm({ row, users, onClose, onSaved }) {
  const choices = users.filter((u) => u.can_manage && (row ? u.user_id === row.user_id : !u.sip_number));
  const [form, setForm] = useState({
    user_id: row?.user_id || "", username: row?.sip_number || "", password: "", display_name: row?.display_name || "",
    enabled: row ? row.enabled : true,
  });
  const [find, setFind] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  const shown = choices.filter((u) => !find.trim() || `${u.name} ${u.username} ${u.designation}`.toLowerCase().includes(find.trim().toLowerCase()));
  const picked = choices.find((u) => u.user_id === form.user_id);

  async function save(event) {
    event.preventDefault();
    if (!form.user_id) { setError("ইউজার বাছুন।"); return; }
    if (!form.username.trim()) { setError("SIP নম্বর (এক্সটেনশন) দিন।"); return; }
    if (!row && !form.password) { setError("SIP পাসওয়ার্ড দিন।"); return; }
    setBusy(true);
    setError("");
    try {
      const { data } = await setUserSip(form.user_id, {
        username: form.username.trim(), password: form.password, display_name: form.display_name.trim(), enabled: form.enabled,
      });
      onSaved(data);
    } catch (err) {
      setError(err.response?.data?.detail || "সংরক্ষণ করা যায়নি");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title={row ? `SIP নম্বর সম্পাদনা — ${row.name}` : "নতুন SIP নম্বর"} onClose={onClose}>
      <form onSubmit={save} className="space-y-3">
        {!row && (
          /* not a <label>: a label around the search box AND the list sent every click on a name to the search box,
             so the chosen name never stuck */
          <div className="text-xs font-bold text-[#344054]">
            <div>ইউজার * {picked && <span className="font-normal text-[#027A48]">— বাছা হয়েছে: <b>{picked.name}</b></span>}</div>
            <input className={`${input} mt-1`} value={find} onChange={(e) => setFind(e.target.value)} placeholder="নাম খুঁজুন…"
              aria-label="ইউজার খুঁজুন" />
            <div role="listbox" aria-label="ইউজার" className="mt-1 max-h-48 overflow-y-auto rounded-lg border border-[#D0D5DD]">
              {shown.map((u) => {
                const active = form.user_id === u.user_id;
                return (
                  <button key={u.user_id} type="button" role="option" aria-selected={active} onClick={() => set({ user_id: u.user_id })}
                    className={`flex w-full items-center justify-between gap-2 border-b border-[#F2F4F7] px-3 py-2 text-left text-[13px] font-normal last:border-b-0 ${
                      active ? "bg-[#EEF4FF] font-bold text-[#1D3FA8]" : "text-[#101828] hover:bg-[#F9FAFB]"}`}>
                    <span className="min-w-0 truncate">{u.name}{u.designation ? <span className="text-[#98A2B3]"> — {u.designation}</span> : null}</span>
                    {active && <i className="ti ti-check text-[#2554C7]" aria-hidden="true" />}
                  </button>
                );
              })}
              {shown.length === 0 && (
                <div className="px-3 py-3 text-center font-normal text-[#98A2B3]">
                  {choices.length === 0 ? "নম্বর ছাড়া কোনো ইউজার নেই।" : "কেউ মেলেনি"}
                </div>
              )}
            </div>
          </div>
        )}
        <label className="block text-xs font-bold text-[#344054]">SIP নম্বর / এক্সটেনশন *
          <input className={`${input} mt-1 font-mono`} value={form.username} autoComplete="off"
            onChange={(e) => set({ username: e.target.value.replace(/\s+/g, "") })} placeholder="যেমন 1001" />
        </label>
        <label className="block text-xs font-bold text-[#344054]">SIP পাসওয়ার্ড {row ? "" : "*"}
          <input type="password" className={`${input} mt-1`} value={form.password} autoComplete="new-password"
            onChange={(e) => set({ password: e.target.value })} placeholder={row ? "খালি রাখলে আগেরটাই থাকবে" : ""} />
          <span className="mt-0.5 block text-[10.5px] font-normal text-[#98A2B3]">এনক্রিপ্ট করে রাখা হয়; পরে কেউ দেখতে পারেন না।</span>
        </label>
        <label className="block text-xs font-bold text-[#344054]">কলারের নাম (ঐচ্ছিক)
          <input className={`${input} mt-1`} value={form.display_name} onChange={(e) => set({ display_name: e.target.value })} placeholder="খালি রাখলে ইউজারের নাম" />
        </label>
        <label className="flex items-center gap-2 text-sm text-[#344054]">
          <input type="checkbox" className="h-4 w-4" checked={form.enabled} onChange={(e) => set({ enabled: e.target.checked })} /> চালু (এই নম্বর দিয়ে কল করতে পারবেন)
        </label>
        {error && <div className="rounded-lg bg-[#FEF3F2] px-3 py-2 text-[12px] text-[#D92D20]">{error}</div>}
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onClose} className="rounded-lg border border-[#D0D5DD] px-4 py-2 text-xs font-bold text-[#344054]">বাতিল</button>
          <button type="submit" disabled={busy} className="rounded-lg bg-[#2554C7] px-4 py-2 text-xs font-bold text-white hover:bg-[#17368F] disabled:opacity-50">
            {busy ? "সংরক্ষণ হচ্ছে…" : "সংরক্ষণ"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

const TABS = [["", "SIP নম্বর তালিকা"], ["#pbx-server", "PBX সার্ভার সেটআপ"]];

export default function SipNumbersSection({ onBack, canPbx = false }) {
  const { hash, search } = useLocation();
  const tab = canPbx && hash === "#pbx-server" ? hash : "";
  return (
    <main className="mx-auto max-w-4xl px-3 py-3">
      <button onClick={onBack} className="back-button mb-4">সেটিংসে ফিরে যান</button>
      {canPbx && (
        <nav aria-label="SIP সেটিং" className="mb-3 flex gap-1 border-b border-[#E4E7EC]">
          {TABS.map(([id, label]) => (
            <Link key={id} to={{ search, hash: id }} replace aria-current={tab === id ? "page" : undefined}
              className={`-mb-px flex min-h-[44px] items-center border-b-2 px-3 text-[13px] font-bold ${tab === id ? "border-[#2554C7] text-[#2554C7]" : "border-transparent text-[#667085] hover:text-[#344054]"}`}>
              {label}
            </Link>
          ))}
        </nav>
      )}
      <section hidden={tab !== ""} className="rounded-xl border border-[#E4E7EC] bg-white p-5">
        <h2 className="text-sm font-bold text-[#101828]">SIP নম্বর তালিকা</h2>
        <p className="mb-3 mt-1 text-[12px] text-[#667085]">
          শুরুতে কারও SIP নম্বর থাকে না। এডমিন / সুপার এডমিন "+ নতুন" চেপে ইউজার ও তাঁর এক্সটেনশন সেট করে দেন; সুইচ দিয়ে কারও SIP বন্ধ রাখা যায়।
          পাসওয়ার্ড কখনো দেখানো হয় না।
        </p>
        <SipNumbersList />
      </section>
      {/* hidden, not removed: what is typed but not saved stays when the tab changes */}
      {canPbx && <div hidden={tab === ""}><PbxServerPanel /></div>}
    </main>
  );
}
