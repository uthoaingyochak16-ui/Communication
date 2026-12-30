import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createRole, deleteRole, listPermissionCatalog, listRoles, updateRole } from "../../api/guest.js";
import { PlusIcon, ShieldIcon, TrashIcon } from "../../components/Icons.jsx";
import { useRealtimeRefresh } from "../../realtime/RealtimeContext.jsx";
import { Badge, Btn, Card, ErrorLine, INPUT, PageHeader, errorText } from "./ui.jsx";
import PermissionLabel from "../../components/PermissionHelp.jsx";
import AiUserAccess from "./AiUserAccess.jsx";

const SAVE_LABEL = { saving: "সংরক্ষণ হচ্ছে…", saved: "স্বয়ংক্রিয়ভাবে সংরক্ষিত", error: "সংরক্ষণ করা যায়নি" };

// ticked on a brand-new role (same as the backend's MEMBER_BASELINE)
const MEMBER_BASICS = ["settings.view", "groups.view", "ai_widget.use", "user_list.view", "chat.use",
  // what the AI chat may do for the role (same as the backend's AI_CHAT_KEYS)
  "ai_chat.read_data", "ai_chat.change_data", "ai_chat.send", "ai_chat.fill_form", "ai_chat.teach", "ai_chat.hermes",
  "ai_chat.web", "ai_chat.files"];

export default function RolesPage() {
  const [roles, setRoles] = useState([]);
  const [catalog, setCatalog] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [draft, setDraft] = useState({ name: "", description: "", permissions: [] });
  const [saveState, setSaveState] = useState("idle"); // idle | saving | saved | error
  const [error, setError] = useState("");
  const [creating, setCreating] = useState(false);
  const [newName, setNewName] = useState("");
  // the AI access list is its own tab (user, 20 Dec 2026: "permission section e ai er jonno alada access list")
  const [tab, setTab] = useState(() => {
    const t = new URLSearchParams(window.location.search).get("tab");
    return ["ai", "ai_users"].includes(t) ? t : "general";
  }); // general | ai | ai_users (?tab= — the AI chat opens it)
  const timer = useRef(null);
  const seq = useRef(0);
  const draftRef = useRef(draft);
  draftRef.current = draft;

  const load = useCallback(async () => {
    try {
      const [r, c] = await Promise.all([listRoles(), listPermissionCatalog()]);
      setRoles(r.data);
      setCatalog(c.data);
    } catch (err) {
      setError(errorText(err, "রোল লোড করা যায়নি।"));
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);
  useRealtimeRefresh(["roles", "role_permissions", "group_members"], load);

  // pick a role on first load
  useEffect(() => {
    if (selectedId === null && roles.length) setSelectedId((roles.find((r) => r.assignable) || roles[0]).id);
  }, [roles, selectedId]);

  const selected = roles.find((r) => r.id === selectedId) || null;

  // The editor only re-seeds when you switch to another role — never while you are typing/toggling.
  useEffect(() => {
    if (timer.current) {
      clearTimeout(timer.current);
      timer.current = null;
    }
    setSaveState("idle");
    setError("");
    const role = roles.find((r) => r.id === selectedId);
    if (role) setDraft({ name: role.name, description: role.description, permissions: role.permissions });
  }, [selectedId]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => () => timer.current && clearTimeout(timer.current), []);

  const locked = selected?.key === "super_admin";
  const baseline = selected?.is_baseline;
  // What the "Default (কোনো group নেই)" role grants, every account has anyway —
  // unticking it in another role would change nothing, so it is shown as inherited.
  const inherited = useMemo(() => new Set((roles.find((r) => r.is_baseline)?.permissions) || []), [roles]);

  const aiItems = useMemo(() => catalog.filter((item) => item.ai), [catalog]);
  const categories = useMemo(() => {
    const map = new Map();
    catalog.filter((item) => (tab === "ai" ? item.ai : !item.ai)).forEach((item) => {
      if (!map.has(item.category)) map.set(item.category, []);
      map.get(item.category).push(item);
    });
    return [...map.entries()];
  }, [catalog, tab]);

  const flush = useCallback(async () => {
    timer.current = null;
    const roleId = selectedId;
    const payload = draftRef.current;
    if (!roleId || !payload.name.trim()) return;
    const mine = ++seq.current;
    setSaveState("saving");
    try {
      const res = await updateRole(roleId, payload);
      if (mine === seq.current) setSaveState("saved");
      setRoles((list) => list.map((r) => (r.id === roleId ? res.data : r)));
    } catch (err) {
      if (mine === seq.current) {
        setSaveState("error");
        setError(errorText(err));
      }
    }
  }, [selectedId]);

  // Every change saves itself shortly after — no Save button.
  const change = (patch, delay = 250) => {
    if (locked) return;
    setDraft((d) => ({ ...d, ...patch }));
    draftRef.current = { ...draftRef.current, ...patch };
    setError("");
    setSaveState("saving");
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(flush, delay);
  };

  const toggle = (key) => {
    const has = draftRef.current.permissions.includes(key);
    change({ permissions: has ? draftRef.current.permissions.filter((k) => k !== key) : [...draftRef.current.permissions, key] }, 150);
  };

  async function submitNew(event) {
    event.preventDefault();
    const name = newName.trim();
    if (!name) return;
    try {
      // a new role starts with the everyday basics every member used to get
      const res = await createRole({ name, description: "", permissions: MEMBER_BASICS.filter((k) => !inherited.has(k)) });
      setNewName("");
      setCreating(false);
      await load();
      setSelectedId(res.data.id);
    } catch (err) {
      setError(errorText(err));
    }
  }

  async function remove() {
    if (!selected || !confirm(`“${selected.name}” রোল মুছে ফেলবেন?`)) return;
    try {
      await deleteRole(selected.id);
      setSelectedId(null);
      await load();
    } catch (err) {
      setError(errorText(err));
    }
  }

  const canDelete = selected && !locked && !baseline;

  return (
    <div className="mx-auto max-w-5xl px-3 py-3">
      <PageHeader
        title="রোল ও অনুমতি"
        subtitle="কোন রোল কোন কোন অংশ ও কাজের অনুমতি পাবে তা এখানে ঠিক করুন। প্রতিটি পরিবর্তন নিজে থেকেই সংরক্ষিত হয় এবং সাথে সাথে ওই রোলের সব সদস্যের ওপর কার্যকর হয়। রোল শুধু গ্রুপে যোগ করার সময় দেওয়া যায়।"
      />
      <div className="mb-3 inline-flex flex-wrap gap-1 rounded-xl bg-[#F2F4F7] p-1" role="tablist" aria-label="অনুমতির তালিকা">
        {[["general", "সাধারণ অনুমতি"], ["ai", "AI অ্যাক্সেস (রোল অনুযায়ী)"], ["ai_users", "AI অ্যাক্সেস (ইউজার অনুযায়ী)"]].map(([k, label]) => (
          <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
            className={`rounded-lg px-3 py-1.5 text-xs font-bold ${tab === k ? "bg-white text-[#17368F] shadow-sm" : "text-[#475467]"}`}>{label}</button>
        ))}
      </div>
      {tab === "ai_users" ? (
        <Card className="p-4"><AiUserAccess items={aiItems} /></Card>
      ) : (
      <div className="grid grid-cols-1 gap-4 md:grid-cols-[250px_1fr]">
        {/* the role list stays in place while the permissions on the right scroll (desktop) */}
        <Card className="h-fit min-w-0 p-2 md:sticky md:top-3 md:z-10 md:max-h-[calc(100dvh-7rem)] md:self-start md:overflow-y-auto">
          <ul className="flex gap-1 overflow-x-auto pb-1 md:flex-col md:overflow-visible md:pb-0">
            {roles.map((role) => (
              <li key={role.id} className="flex-shrink-0 md:flex-shrink">
                <button
                  type="button"
                  onClick={() => setSelectedId(role.id)}
                  className={`flex w-full items-center justify-between gap-3 rounded-lg px-3 py-2 text-left text-sm font-semibold transition ${
                    role.id === selectedId ? "bg-[#EEF4FF] text-[#17368F]" : "text-[#344054] hover:bg-[#F9FAFB]"
                  }`}
                >
                  <span className="whitespace-nowrap md:truncate">{role.is_baseline ? "ডিফল্ট (কোনো গ্রুপ নেই)" : role.name}</span>
                  <span className="text-[11px] font-medium text-[#98A2B3]" title="সদস্য সংখ্যা">
                    {role.assignable ? role.member_count : ""}
                  </span>
                </button>
              </li>
            ))}
            <li className="flex-shrink-0 md:mt-1 md:border-t md:border-[#F2F4F7] md:pt-1">
              <button
                type="button"
                onClick={() => setCreating((v) => !v)}
                className="flex w-full items-center gap-2 whitespace-nowrap rounded-lg px-3 py-2 text-sm font-bold text-[#0E9384] hover:bg-[#E6F7F5]"
              >
                <PlusIcon className="h-4 w-4" /> নতুন রোল
              </button>
            </li>
          </ul>
          {creating && (
            <form onSubmit={submitNew} className="mt-2 flex gap-2 border-t border-[#F2F4F7] p-2">
              <input autoFocus className={INPUT} placeholder="রোলের নাম" value={newName} onChange={(e) => setNewName(e.target.value)} />
              <Btn variant="teal" onClick={submitNew} disabled={!newName.trim()}>তৈরি</Btn>
            </form>
          )}
        </Card>

        <Card className="min-w-0 p-4">
          {!selected ? (
            <div className="py-10 text-center text-sm text-[#667085]">একটি রোল নির্বাচন করুন।</div>
          ) : (
            <>
              <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  {baseline && <Badge tone="amber">গ্রুপে না থাকা অ্যাকাউন্টের ডিফল্ট অনুমতি</Badge>}
                  {locked && <Badge tone="blue">সুপার এডমিন</Badge>}
                  {selected.assignable && <Badge tone="gray">{selected.member_count} জন সদস্য</Badge>}
                </div>
                <div className="flex items-center gap-3">
                  <span
                    aria-live="polite"
                    className={`text-xs font-semibold ${saveState === "error" ? "text-[#D92D20]" : saveState === "saved" ? "text-[#0B6E63]" : "text-[#667085]"}`}
                  >
                    {SAVE_LABEL[saveState] || ""}
                  </span>
                  {canDelete && (
                    <Btn variant="danger" onClick={remove}>
                      <TrashIcon className="h-3.5 w-3.5" /> মুছুন
                    </Btn>
                  )}
                </div>
              </div>

              <div className="mb-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
                <label className="flex flex-col gap-1 text-xs font-bold text-[#344054]">
                  রোলের নাম
                  <input className={INPUT} disabled={locked || baseline} value={draft.name} onChange={(e) => change({ name: e.target.value }, 600)} />
                </label>
                <label className="flex flex-col gap-1 text-xs font-bold text-[#344054]">
                  বিবরণ
                  <input className={INPUT} disabled={locked} value={draft.description} onChange={(e) => change({ description: e.target.value }, 600)} />
                </label>
              </div>

              {locked && (
                <div className="mb-4 flex items-center gap-2 rounded-lg bg-[#EEF4FF] px-3 py-2 text-xs font-medium text-[#17368F]">
                  <ShieldIcon className="h-4 w-4 flex-shrink-0" /> সুপার এডমিন সবসময় সব অনুমতি পান; এটি পরিবর্তন করা যায় না।
                </div>
              )}
              {baseline && (
                <div className="mb-4 rounded-lg bg-[#FFF6E5] px-3 py-2 text-xs font-medium text-[#B54708]">
                  নিজে নিজে অ্যাকাউন্ট খুললে বা সুপার এডমিন অ্যাকাউন্ট বানালে ইউজার এই অনুমতি নিয়ে শুরু করেন। এটি কোনো গ্রুপ রোল নয়, তাই কাউকে আলাদা করে দেওয়া যায় না।
                </div>
              )}

              {tab === "ai" && (
                <p className="mb-3 rounded-lg bg-[#F5F3FF] px-3 py-2 text-xs text-[#5B21B6]">
                  এই রোলের সদস্যরা AI এজেন্ট ও AI চ্যাট দিয়ে কী কী পাবেন আর কী পাবেন না। AI সবসময় ব্যক্তির নিজের অনুমতির ভেতরে কাজ করে।
                  টিক না থাকলে AI চ্যাট বলে: “এটার অ্যাক্সেস আপনার নেই। লাগলে এডমিনের সাথে যোগাযোগ করুন।” একজনকে আলাদা করে দিতে / বন্ধ করতে: <b>AI অ্যাক্সেস (ইউজার অনুযায়ী)</b>।
                </p>
              )}
              <div className="flex flex-col gap-5">
                {categories.map(([category, items]) => (
                  <fieldset key={category} className="min-w-0">
                    <legend className="mb-2 text-xs font-black text-[#101828]">{category}</legend>
                    <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                      {items.map((item) => {
                        const fromDefault = !baseline && !locked && inherited.has(item.key);
                        const checked = locked || fromDefault || draft.permissions.includes(item.key);
                        return (
                          <label
                            key={item.key}
                            className={`flex min-w-0 cursor-pointer items-center gap-2.5 rounded-lg border px-3 py-2 text-sm transition ${
                              checked ? "border-[#84ADFF] bg-[#F5F8FF]" : "border-[#E4E7EC] bg-white hover:border-[#D0D5DD]"
                            } ${locked || fromDefault ? "cursor-not-allowed opacity-70" : ""}`}
                            title={fromDefault ? "ডিফল্ট রোল থেকে সবাই এটি পান — বন্ধ করতে ডিফল্ট রোলে গিয়ে টিক তুলে দিন" : undefined}
                          >
                            <input type="checkbox" className="h-4 w-4 flex-shrink-0 accent-[#2554C7]" checked={checked} disabled={locked || fromDefault} onChange={() => toggle(item.key)} />
                            <span className="min-w-0 break-words text-[#344054]">
                              <PermissionLabel permission={item} />
                              {fromDefault && <span className="ml-1 text-[10px] font-semibold text-[#98A2B3]">(ডিফল্ট রোল থেকে)</span>}
                            </span>
                          </label>
                        );
                      })}
                    </div>
                  </fieldset>
                ))}
              </div>
              <ErrorLine>{error}</ErrorLine>
            </>
          )}
        </Card>
      </div>
      )}
    </div>
  );
}
