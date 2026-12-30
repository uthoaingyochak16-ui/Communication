import { useCallback, useEffect, useState } from "react";
import { createAccessGrant, listAccessGrants, listDirectory, listGroups, revokeAccessGrant } from "../../api/guest.js";
import { KeyIcon } from "../../components/Icons.jsx";
import { useRealtimeRefresh } from "../../realtime/RealtimeContext.jsx";
import { Badge, Btn, Card, Empty, ErrorLine, INPUT, PageHeader, errorText } from "./ui.jsx";
import UserPicker from "../../components/UserPicker.jsx";
import { formatDateTime } from "../../utils/format.js";
import { localDateTime } from "../../utils/localTime.js";

const PRESETS = [
  { label: "১ ঘণ্টা", hours: 1 },
  { label: "১ দিন", hours: 24 },
  { label: "৭ দিন", hours: 24 * 7 },
];

function toLocalInput(date) {
  return localDateTime(date).slice(0, 16);
}

function formatDate(value) {
  if (!value) return "—";
  // server times are Dhaka local
  return formatDateTime(value);
}

export default function AccessGrantsPage() {
  const [grants, setGrants] = useState([]);
  const [users, setUsers] = useState([]);
  const [groups, setGroups] = useState([]);
  const [form, setForm] = useState({ grantee_id: "", group_id: "", expires: toLocalInput(new Date(Date.now() + 24 * 3600 * 1000)), note: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [g, u, gr] = await Promise.all([listAccessGrants(), listDirectory({ limit: 100 }), listGroups()]);
      setGrants(g.data);
      setUsers(u.data.filter((x) => !x.is_super_admin));
      setGroups(gr.data);
    } catch (err) {
      setError(errorText(err, "লোড করা যায়নি।"));
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);
  useRealtimeRefresh(["data_access_grants"], load);

  async function submit(event) {
    event.preventDefault();
    setError("");
    if (!form.grantee_id) return setError("ইউজার নির্বাচন করুন");
    setBusy(true);
    try {
      await createAccessGrant({
        grantee_id: form.grantee_id,
        group_id: form.group_id || null,
        expires_at: form.expires,
        note: form.note,
      });
      setForm((f) => ({ ...f, grantee_id: "", note: "" }));
      await load();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-4xl px-3 py-3">
      <PageHeader
        title="সাময়িক ডেটা অ্যাক্সেস"
        subtitle="নির্দিষ্ট সময়ের জন্য কাউকে মূল ডেটাবেস অথবা অন্য কোনো গ্রুপের ডেটায় অ্যাক্সেস দিন। মেয়াদ শেষ হলে অ্যাক্সেস নিজে থেকেই বন্ধ হয়ে যাবে।"
      />

      <Card className="mb-6 p-4">
        <form onSubmit={submit} className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div className="flex flex-col gap-1 text-xs font-bold text-[#344054]">
            কাকে
            <UserPicker users={users} value={form.grantee_id} onChange={(id) => setForm({ ...form, grantee_id: id })} />
          </div>
          <label className="flex flex-col gap-1 text-xs font-bold text-[#344054]">
            কোন ডেটা
            <select className={INPUT} value={form.group_id} onChange={(e) => setForm({ ...form, group_id: e.target.value })}>
              <option value="">মূল ডেটাবেস (সব গ্রুপ)</option>
              {groups.map((g) => <option key={g.id} value={g.id}>{g.name} গ্রুপের ডেটা</option>)}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-xs font-bold text-[#344054]">
            মেয়াদ শেষ
            <input required type="datetime-local" className={INPUT} value={form.expires} onChange={(e) => setForm({ ...form, expires: e.target.value })} />
            <span className="mt-1 flex gap-1.5">
              {PRESETS.map((p) => (
                <button
                  key={p.label}
                  type="button"
                  className="rounded-full border border-[#D0D5DD] px-2.5 py-0.5 text-[11px] font-semibold text-[#344054] hover:border-[#84ADFF] hover:bg-[#EEF4FF]"
                  onClick={() => setForm({ ...form, expires: toLocalInput(new Date(Date.now() + p.hours * 3600 * 1000)) })}
                >
                  {p.label}
                </button>
              ))}
            </span>
          </label>
          <label className="flex flex-col gap-1 text-xs font-bold text-[#344054]">
            কারণ (ঐচ্ছিক)
            <input className={INPUT} maxLength={300} value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} />
          </label>
          <div className="sm:col-span-2">
            <ErrorLine>{error}</ErrorLine>
            <div className="mt-2 flex justify-end">
              <button type="submit" disabled={busy} className="inline-flex items-center gap-1.5 rounded-lg bg-[#2554C7] px-4 py-2 text-xs font-bold text-white hover:bg-[#17368F] disabled:opacity-50">
                <KeyIcon className="h-3.5 w-3.5" /> {busy ? "দেওয়া হচ্ছে…" : "অ্যাক্সেস দিন"}
              </button>
            </div>
          </div>
        </form>
      </Card>

      {grants.length === 0 ? (
        <Empty>এখনো কোনো সাময়িক অ্যাক্সেস দেওয়া হয়নি।</Empty>
      ) : (
        <Card className="divide-y divide-[#F2F4F7]">
          {grants.map((g) => (
            <div key={g.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
              <div className="min-w-[200px] flex-1">
                <div className="text-sm font-bold text-[#101828]">{g.grantee_name}</div>
                <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-[#667085]">
                  <Badge tone={g.scope === "main_db" ? "blue" : "teal"}>{g.scope === "main_db" ? "মূল ডেটাবেস" : g.group_name}</Badge>
                  <span>শেষ: {formatDate(g.expires_at)}</span>
                  {g.granted_by_name && <span>· দিয়েছেন {g.granted_by_name}</span>}
                </div>
                {g.note && <div className="mt-1 text-xs text-[#475467]">{g.note}</div>}
              </div>
              {g.active ? <Badge tone="teal">সক্রিয়</Badge> : <Badge tone="gray">{g.revoked_at ? "বাতিল" : "মেয়াদ শেষ"}</Badge>}
              {g.active && <Btn variant="danger" onClick={() => revokeAccessGrant(g.id).then(load).catch((e) => setError(errorText(e)))}>বাতিল করুন</Btn>}
            </div>
          ))}
        </Card>
      )}
    </div>
  );
}
