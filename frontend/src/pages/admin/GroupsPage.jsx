import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  addGroupMember,
  approveJoinRequest,
  changeGroupMemberRole,
  listPermissionCatalog,
  createGroup,
  deleteGroup,
  listDirectory,
  listGroupMembers,
  listGroups,
  listPendingJoinRequests,
  listRoles,
  rejectJoinRequest,
  removeGroupMember,
  sendJoinRequest,
  cancelJoinRequest,
  listMyJoinRequests,
  updateGroupMemberPermissions,
  getMemberProjectPermissions,
  setMemberProjectPermissions,
  updateGroup,
} from "../../api/guest.js";
import { CheckCircleIcon, PlusIcon, TrashIcon, UsersIcon, XCircleIcon } from "../../components/Icons.jsx";
import { useRealtimeRefresh } from "../../realtime/RealtimeContext.jsx";
import usePermissions from "../../hooks/usePermissions.js";
import { Badge, Btn, Card, Empty, ErrorLine, INPUT, Modal, Person, errorText } from "./ui.jsx";
import { assignableRoles } from "./groupRoles.js";
import UserPicker from "../../components/UserPicker.jsx";
import PermissionLabel from "../../components/PermissionHelp.jsx";
import Pager from "../../components/Pager.jsx";
import useGridPageSize from "../../hooks/useGridPageSize.js";

const MAX_PAGE_SIZE = 100;

/* ------------------------------------------------------------------ */
/* Group card — compact, readable. Each fact appears once.             */
/* avatar + name/creator + menu → members · messages · admins → action */
/* ------------------------------------------------------------------ */

const ACCENTS = [
  ["#5B47E0", "#4C7CF5"],
  ["#0E7490", "#2554C7"],
  ["#4F46E5", "#7C6CF0"],
  ["#0D9488", "#2563EB"],
];

export function accentFor(name = "") {
  let h = 0;
  for (const c of name) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return ACCENTS[h % ACCENTS.length];
}

export function initials(name = "") {
  return (
    name
      .trim()
      .split(/\s+/)
      .slice(0, 2)
      .map((w) => w[0])
      .join("")
      .toUpperCase() || "G"
  );
}

function Svg({ className = "", children, fill = "none" }) {
  return (
    <svg viewBox="0 0 24 24" fill={fill} stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden="true">
      {children}
    </svg>
  );
}

const DotsIcon = ({ className }) => (
  <Svg className={className} fill="currentColor">
    <circle cx="5" cy="12" r="1.6" />
    <circle cx="12" cy="12" r="1.6" />
    <circle cx="19" cy="12" r="1.6" />
  </Svg>
);
const SearchIcon = ({ className }) => (
  <Svg className={className}>
    <circle cx="11" cy="11" r="7" />
    <path d="M21 21l-4.3-4.3" />
  </Svg>
);
const XIcon = ({ className }) => (
  <Svg className={className}>
    <path d="M18 6L6 18M6 6l12 12" />
  </Svg>
);

function CardMenu({ items, variant }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    const close = (e) => {
      if (ref.current && !ref.current.contains(e.target)) setOpen(false);
    };
    const esc = (e) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);

  if (items.length === 0) return null;
  return (
    <div className="relative flex-shrink-0" ref={ref}>
      <button
        type="button"
        aria-label="আরও অপশন"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className={variant === "card" ? "pc-menu-btn" : "flex h-8 w-8 items-center justify-center rounded-lg text-[#667085] hover:bg-[#F2F4F7] focus:outline-none focus-visible:ring-2 focus-visible:ring-[#2554C7]"}
      >
        <DotsIcon className={variant === "card" ? "h-[15px] w-[15px]" : "h-4 w-4"} />
      </button>
      {open && (
        <div role="menu" className="absolute right-0 top-8 z-30 w-44 overflow-hidden rounded-xl border border-[#E4E7EC] bg-white py-1.5 shadow-lg">
          {items.map((item) => (
            <button
              key={item.label}
              type="button"
              role="menuitem"
              onClick={() => {
                setOpen(false);
                item.onClick();
              }}
              className={`block w-full px-4 py-2 text-left text-[13px] font-medium hover:bg-[#F9FAFB] ${item.danger ? "text-[#B42318]" : "text-[#344054]"}`}
            >
              {item.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function GroupCard({ group, myReq, isSuperAdmin, onOpen, onMembers, onJoin, onCancel, onToggle, onDelete }) {
  const inactive = !group.is_active;
  const isMember = Boolean(group.my_role_key);
  const canOpenMembers = Boolean(isMember || group.can_manage || isSuperAdmin);
  const canJoin = !isMember && !isSuperAdmin && group.is_active;
  const admins = group.admins || [];
  const [imgFailed, setImgFailed] = useState(false);
  const showImage = group.image_url && !imgFailed;
  const [from, to] = accentFor(group.name);

  const menuItems = [{ label: "বিস্তারিত দেখুন", onClick: onOpen }];
  if (canOpenMembers) menuItems.push({ label: group.can_manage ? "সদস্য ম্যানেজ" : "সদস্য দেখুন", onClick: onMembers });
  if (isSuperAdmin) {
    menuItems.push({ label: inactive ? "সক্রিয় করুন" : "নিষ্ক্রিয় করুন", onClick: onToggle });
    menuItems.push({ label: "গ্রুপ মুছুন", onClick: onDelete, danger: true });
  }

  return (
    <article
      className={`pc-card ${inactive ? "opacity-80" : ""}`}
      role="link"
      tabIndex={0}
      aria-label={`${group.name} — গ্রুপের বিস্তারিত`}
      onClick={onOpen}
      onKeyDown={(e) => { if (e.key === "Enter" && e.target === e.currentTarget) onOpen(); }}
      title={group.description || undefined}
    >
      <div className="pc-cover pc-cover--tall" style={showImage ? undefined : { background: `linear-gradient(135deg, ${from}22, ${to}33 60%, var(--pc-cover-end, #f8fafc))` }}>
        {showImage ? (
          <img src={group.image_url} alt="" loading="lazy" className={inactive ? "grayscale" : ""} onError={() => setImgFailed(true)} />
        ) : (
          <div className="pc-initial">
            <span style={{ background: `linear-gradient(135deg, ${from}, ${to})` }}>{initials(group.name)}</span>
          </div>
        )}
        <span className={`pc-dot ${inactive ? "" : "on"}`} title={inactive ? "নিষ্ক্রিয়" : "সক্রিয়"} />
        {group.can_manage && group.pending_requests > 0 && (
          <span className="absolute bottom-1.5 left-1.5 rounded-full bg-white/95 px-1.5 py-0.5 text-[10px] font-bold text-[#B54708] shadow-sm" title="বাকি যোগদানের অনুরোধ">
            {group.pending_requests}টি অনুরোধ
          </span>
        )}
      </div>

      <div className="pc-menu" onClick={(e) => e.stopPropagation()}>
        <CardMenu items={menuItems} variant="card" />
      </div>

      <div className="pc-body">
        <h2 className="pc-name" title={group.name}>{group.name}</h2>
        <div className="pc-pills">
          <span className="pc-pill pc-t2" title="সদস্য সংখ্যা">
            <UsersIcon className="h-[11px] w-[11px] flex-shrink-0" />
            <span>{group.member_count ?? 0} সদস্য</span>
          </span>
          {admins.length > 0 ? (
            <span className="pc-pill pc-t0" title={`গ্রুপ এডমিন: ${admins.join(", ")}`}>
              <span>এডমিন: {admins[0]}{admins.length > 1 ? ` +${admins.length - 1}` : ""}</span>
            </span>
          ) : (
            <span className="pc-pill pc-more"><span>এডমিন নেই</span></span>
          )}
          {isMember && <span className="pc-pill pc-t1"><span>আপনি সদস্য</span></span>}
          {inactive && <span className="pc-pill pc-none"><span>নিষ্ক্রিয়</span></span>}
        </div>

        <div className="pc-actions" onClick={(e) => e.stopPropagation()}>
          {canJoin ? (
            myReq ? (
              <button type="button" onClick={onCancel} title="অনুরোধ বাতিল" className="pc-join">অনুরোধ বাতিল</button>
            ) : (
              <button type="button" onClick={onJoin} title="যোগদানের অনুরোধ" className="pc-join !bg-[#2554C7] !text-white hover:!bg-[#1D45A6]">যোগ দিন</button>
            )
          ) : canOpenMembers ? (
            <button type="button" className="pc-group" onClick={onMembers} title={group.can_manage ? "সদস্য ম্যানেজ" : "সদস্য দেখুন"} aria-label="সদস্য">
              <UsersIcon className="h-[18px] w-[18px]" />
            </button>
          ) : null}
          <button type="button" className="pc-chat" onClick={onOpen} title="বিস্তারিত" aria-label="বিস্তারিত">
            <span className="text-[9px] font-bold">বিস্তারিত</span>
          </button>
        </div>
      </div>
    </article>
  );
}

/* ------------------------------------------------------------------ */
/* Page                                                                */
/* ------------------------------------------------------------------ */

export default function GroupsPage({ currentUser }) {
  const { isSuperAdmin } = usePermissions(currentUser);
  const navigate = useNavigate();
  const [groups, setGroups] = useState([]);
  const [roles, setRoles] = useState([]);
  const [pending, setPending] = useState([]);
  const [myRequests, setMyRequests] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [creating, setCreating] = useState(false);
  const [joinTarget, setJoinTarget] = useState(null);
  const [membersOf, setMembersOf] = useState(null);
  const [deleting, setDeleting] = useState(null);
  const [search, setSearch] = useState("");
  const [groupPage, setGroupPage] = useState(0);

  const load = useCallback(async () => {
    try {
      const [g, r, p, mine] = await Promise.all([listGroups(), listRoles(), listPendingJoinRequests(), listMyJoinRequests()]);
      setGroups(g.data);
      setRoles(r.data);
      setPending(p.data);
      setMyRequests(mine.data);
      setError("");
    } catch (err) {
      setError(errorText(err, "গ্রুপ লোড করা যায়নি।"));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);
  useRealtimeRefresh(["groups", "group_members", "join_requests", "roles", "role_permissions"], load);

  const roleChoices = useMemo(() => assignableRoles(roles, isSuperAdmin), [roles, isSuperAdmin]);
  const filteredGroups = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return groups;
    return groups.filter((g) => g.name?.toLowerCase().includes(q) || g.description?.toLowerCase().includes(q) || g.created_by_name?.toLowerCase().includes(q));
  }, [groups, search]);
  const { gridRef, pageSize } = useGridPageSize(true, MAX_PAGE_SIZE);
  useEffect(() => { setGroupPage(0); }, [search, pageSize]);
  const visibleGroups = filteredGroups.slice(groupPage * pageSize, (groupPage + 1) * pageSize);
  const groupPager = {
    rows: visibleGroups,
    total: filteredGroups.length,
    capped: false,
    estimated: false,
    pageIndex: groupPage,
    hasNext: (groupPage + 1) * pageSize < filteredGroups.length,
    hasPrev: groupPage > 0,
    next: () => setGroupPage((page) => page + 1),
    prev: () => setGroupPage((page) => Math.max(0, page - 1)),
    first: () => setGroupPage(0),
  };
  const myPendingByGroup = useMemo(() => {
    const map = {};
    myRequests.forEach((r) => {
      if (r.status === "pending") map[r.group_id] = r;
    });
    return map;
  }, [myRequests]);

  async function run(action) {
    try {
      setError("");
      await action();
      await load();
    } catch (err) {
      setError(errorText(err));
    }
  }

  return (
    <>
      <div className="mx-auto max-w-[1400px] px-0.5 py-1 sm:px-2 sm:py-2">
      <header className="mb-5 flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <p className="mt-1 max-w-2xl text-sm leading-6 text-[#667085]">প্রতিটি গ্রুপের ডেটা সম্পূর্ণ আলাদা। এক গ্রুপের ইউজার অন্য গ্রুপের ডেটা দেখতে পারেন না।</p>
        </div>

        <div className="flex w-full items-center gap-3 sm:w-auto">
          {!loading && <span className="hidden rounded-full bg-[#EEF4FF] px-2.5 py-0.5 text-sm font-semibold text-[#2554C7] md:inline-flex">{groups.length}</span>}
          <div className="relative flex-1 sm:w-72 sm:flex-none">
            <SearchIcon className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[#98A2B3]" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="গ্রুপ খুঁজুন…"
              aria-label="গ্রুপ খুঁজুন"
              className="w-full rounded-xl border border-[#E4E7EC] bg-white py-2.5 pl-10 pr-9 text-sm text-[#101828] placeholder:text-[#98A2B3] focus:border-[#2554C7] focus:outline-none focus:ring-2 focus:ring-[#2554C7]/20"
            />
            {search && (
              <button
                type="button"
                aria-label="খোঁজ মুছুন"
                onClick={() => setSearch("")}
                className="absolute right-2.5 top-1/2 flex h-6 w-6 -translate-y-1/2 items-center justify-center rounded-full text-[#98A2B3] hover:bg-[#F2F4F7] hover:text-[#475467]"
              >
                <XIcon className="h-4 w-4" />
              </button>
            )}
          </div>
          {isSuperAdmin && (
            <button
              type="button"
              onClick={() => setCreating(true)}
              className="flex flex-shrink-0 items-center gap-1.5 rounded-xl bg-[#2554C7] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#17368F] focus:outline-none focus-visible:ring-2 focus-visible:ring-[#2554C7] focus-visible:ring-offset-2"
            >
              <PlusIcon className="h-4 w-4" /> নতুন গ্রুপ
            </button>
          )}
        </div>
      </header>

      <ErrorLine>{error}</ErrorLine>

      {pending.length > 0 && (
        <section className="mb-8" aria-label="বাকি যোগদানের অনুরোধ">
          <h2 className="mb-3 text-base font-bold text-[#101828]">যোগদানের অনুরোধ ({pending.length})</h2>
          <Card className="divide-y divide-[#F2F4F7]">
            {pending.map((req) => (
              <PendingRow
                key={req.id}
                req={req}
                roles={roleChoices}
                onApprove={(roleId) => run(() => approveJoinRequest(req.id, roleId))}
                onReject={() => run(() => rejectJoinRequest(req.id))}
              />
            ))}
          </Card>
        </section>
      )}

      {loading && <div className="py-16 text-center text-sm text-[#667085]">লোড হচ্ছে…</div>}
      {!loading && groups.length === 0 && <Empty>{isSuperAdmin ? "এখনো কোনো গ্রুপ নেই। “নতুন গ্রুপ” দিয়ে শুরু করুন।" : "এখনো কোনো গ্রুপ তৈরি করা হয়নি।"}</Empty>}
      {!loading && groups.length > 0 && filteredGroups.length === 0 && <Empty>এই খোঁজে কোনো গ্রুপ পাওয়া যায়নি।</Empty>}
      <div className="pc-grid" ref={gridRef}>
        {!loading && visibleGroups.map((group) => (
            <GroupCard
              key={group.id}
              group={group}
              myReq={myPendingByGroup[group.id]}
              isSuperAdmin={isSuperAdmin}
              onOpen={() => navigate(`/admin/groups/${group.id}`)}
              onMembers={() => setMembersOf(group)}
              onJoin={() => setJoinTarget(group)}
              onCancel={() => run(() => cancelJoinRequest(myPendingByGroup[group.id].id))}
              onToggle={() => {
                if (group.is_active && !confirmDeactivate(group)) return;
                run(() => updateGroup(group.id, { is_active: !group.is_active }));
              }}
              onDelete={() => setDeleting(group)}
            />
          ))}
      </div>
      {!loading && filteredGroups.length > 0 && <Pager list={groupPager} pageSize={pageSize} className="mt-3" />}

      {creating && (
        <CreateGroupModal
          onClose={() => setCreating(false)}
          onCreated={() => {
            setCreating(false);
            load();
          }}
        />
      )}
      {joinTarget && (
        <JoinModal
          group={joinTarget}
          onClose={() => setJoinTarget(null)}
          onSent={() => {
            setJoinTarget(null);
            load();
          }}
        />
      )}
      {deleting && (
        <DeleteGroupModal group={deleting} onClose={() => setDeleting(null)} onDeleted={() => { setDeleting(null); load(); }} />
      )}
      {membersOf && (
        <MembersModal
          group={membersOf}
          roles={roleChoices}
          isSuperAdmin={isSuperAdmin}
          onClose={() => setMembersOf(null)}
          onChanged={load}
        />
      )}
      </div>
    </>
  );
}

function PendingRow({ req, roles, onApprove, onReject }) {
  const navigate = useNavigate();
  const [roleId, setRoleId] = useState("");
  const openProfile = () => navigate(`/admin/users/${req.user_id}`);
  return (
    <div className="flex flex-wrap items-center gap-3 px-4 py-3">
      <div className="min-w-[180px] flex-1">
        <button type="button" onClick={openProfile} className="block max-w-full rounded-lg text-left hover:opacity-80 focus:outline-none focus-visible:ring-2 focus-visible:ring-[#2554C7]" title="প্রোফাইল দেখুন">
          <Person name={req.user_name} imageUrl={req.profile_image_url} sub={`${req.group_name}${req.user_designation ? ` · ${req.user_designation}` : ""}`} />
        </button>
        {req.message && <p className="mt-1.5 text-sm text-[#475467]">“{req.message}”</p>}
      </div>
      <Btn variant="outline" onClick={openProfile}>প্রোফাইল দেখুন</Btn>
      <select className={`${INPUT} !w-44`} value={roleId} onChange={(e) => setRoleId(e.target.value)} aria-label="রোল">
        <option value="">রোল নির্বাচন…</option>
        {roles.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
      </select>
      <Btn variant="teal" disabled={!roleId} onClick={() => onApprove(roleId)}>
        <CheckCircleIcon className="h-3.5 w-3.5" /> অনুমোদন
      </Btn>
      <Btn variant="danger" onClick={onReject}>
        <XCircleIcon className="h-3.5 w-3.5" /> প্রত্যাখ্যান
      </Btn>
    </div>
  );
}

function CreateGroupModal({ onClose, onCreated }) {
  const [form, setForm] = useState({ name: "", description: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    try {
      await createGroup(form);
      onCreated();
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  return (
    <Modal title="নতুন গ্রুপ" onClose={onClose}>
      <form onSubmit={submit} className="flex flex-col gap-3">
        <label className="flex flex-col gap-1 text-xs font-bold text-[#344054]">
          গ্রুপের নাম
          <input required autoFocus className={INPUT} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
        </label>
        <label className="flex flex-col gap-1 text-xs font-bold text-[#344054]">
          বিবরণ
          <textarea rows={3} className={INPUT} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
        </label>
        <ErrorLine>{error}</ErrorLine>
        <div className="flex justify-end gap-2">
          <Btn variant="outline" onClick={onClose}>বাতিল</Btn>
          <button type="submit" disabled={busy} className="rounded-lg bg-[#2554C7] px-3 py-2 text-xs font-bold text-white hover:bg-[#17368F] disabled:opacity-50">
            {busy ? "তৈরি হচ্ছে…" : "তৈরি করুন"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

export function JoinModal({ group, onClose, onSent }) {
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    try {
      await sendJoinRequest(group.id, message);
      onSent();
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  return (
    <Modal title={`“${group.name}”-এ যোগদানের অনুরোধ`} onClose={onClose}>
      <form onSubmit={submit} className="flex flex-col gap-3">
        <p className="text-xs text-[#667085]">গ্রুপ এডমিন আপনার অনুরোধ দেখে একটি রোল দিয়ে আপনাকে যুক্ত করবেন।</p>
        <textarea rows={3} maxLength={500} placeholder="ঐচ্ছিক: সংক্ষিপ্ত একটি বার্তা" className={INPUT} value={message} onChange={(e) => setMessage(e.target.value)} />
        <ErrorLine>{error}</ErrorLine>
        <div className="flex justify-end gap-2">
          <Btn variant="outline" onClick={onClose}>বাতিল</Btn>
          <button type="submit" disabled={busy} className="rounded-lg bg-[#2554C7] px-3 py-2 text-xs font-bold text-white hover:bg-[#17368F] disabled:opacity-50">
            {busy ? "পাঠানো হচ্ছে…" : "অনুরোধ পাঠান"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

export function MembersModal({ group, roles, isSuperAdmin, onClose, onChanged }) {
  const [members, setMembers] = useState([]);
  const [everyone, setEveryone] = useState([]);
  const [error, setError] = useState("");
  const [addUser, setAddUser] = useState("");
  const [addRole, setAddRole] = useState("");
  const [permissionCatalog, setPermissionCatalog] = useState([]);
  const [editingPermissions, setEditingPermissions] = useState(null);
  const [permissionDraft, setPermissionDraft] = useState([]);
  const [savingPermissions, setSavingPermissions] = useState(false);
  const [projectPermsFor, setProjectPermsFor] = useState(null);
  const canManage = group.can_manage;

  const load = useCallback(async () => {
    try {
      const res = await listGroupMembers(group.id);
      setMembers(res.data);
      if (canManage) {
        const [directory, catalog] = await Promise.all([listDirectory({ limit: 100 }), listPermissionCatalog()]);
        setEveryone(directory.data);
        // "never": system-wide keys no one may give as an extra (the server refuses them)
        setPermissionCatalog(catalog.data.filter((permission) => (permission.extra || "any") !== "never"));
      }
    } catch (err) {
      setError(errorText(err));
    }
  }, [group.id, canManage]);

  useEffect(() => {
    load();
  }, [load]);

  async function run(action) {
    try {
      setError("");
      await action();
      await load();
      onChanged();
    } catch (err) {
      setError(errorText(err));
    }
  }

  async function savePermissions(userId) {
    setSavingPermissions(true);
    try {
      const response = await updateGroupMemberPermissions(group.id, userId, permissionDraft);
      setMembers((current) => current.map((member) => member.user_id === userId ? response.data : member));
      setEditingPermissions(null);
      onChanged();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setSavingPermissions(false);
    }
  }

  const memberIds = new Set(members.map((m) => m.user_id));
  const candidates = everyone.filter((u) => u.is_active !== false && !memberIds.has(u.id) && !u.is_super_admin);
  // Only the Super Admin may touch another admin's membership.
  const isAdminMember = (m) => m.role_key === "admin" || !roles.some((r) => r.id === m.role_id);

  return (
    <Modal title={`${group.name} — সদস্য`} onClose={onClose} width="max-w-2xl">
      <ErrorLine>{error}</ErrorLine>
      {canManage && (
        <div className="mb-3 mt-2 rounded-xl bg-[#F9FAFB] p-3">
          <div className="mb-2 text-xs font-bold text-[#344054]">নতুন সদস্য যোগ করুন</div>
          {/* Stacked on purpose: the user list opens inline and must not stretch its neighbours */}
          <div className="flex flex-col items-stretch gap-2">
            <UserPicker users={candidates} value={addUser} onChange={setAddUser} />
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
              <select className={`${INPUT} sm:flex-1`} value={addRole} onChange={(e) => setAddRole(e.target.value)} aria-label="রোল">
                <option value="">রোল নির্বাচন করুন…</option>
                {roles.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
              </select>
              <Btn
                variant="teal"
                className="self-end sm:self-auto sm:flex-shrink-0"
                disabled={!addUser || !addRole}
                onClick={() =>
                  run(async () => {
                    await addGroupMember(group.id, { user_id: addUser, role_id: addRole });
                    setAddUser("");
                    setAddRole("");
                  })
                }
              >
                <PlusIcon className="h-3.5 w-3.5" /> যোগ করুন
              </Btn>
            </div>
          </div>
        </div>
      )}
      <div className="mt-2 divide-y divide-[#F2F4F7] rounded-xl border border-[#E4E7EC]">
        {members.map((m) => {
          const locked = !isSuperAdmin && isAdminMember(m);
          return (
            <div key={m.user_id} className="flex flex-wrap items-center gap-2 px-3 py-2">
              <div className="min-w-[150px] flex-1">
                <Person name={m.name} imageUrl={m.profile_image_url} sub={m.designation || `@${m.username}`} size="h-8 w-8" />
              </div>
              {canManage && !locked ? (
                <>
                  <select
                    className={`${INPUT} !w-40 !py-1.5 !text-xs`}
                    value={m.role_id}
                    aria-label={`${m.name}-এর রোল`}
                    onChange={(e) => run(() => changeGroupMemberRole(group.id, m.user_id, e.target.value))}
                  >
                    {!roles.some((r) => r.id === m.role_id) && <option value={m.role_id}>{m.role_name}</option>}
                    {roles.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
                  </select>
                  <Btn variant="outline" onClick={() => {
                    setEditingPermissions((current) => current === m.user_id ? null : m.user_id);
                    setPermissionDraft(m.extra_permissions || []);
                  }}>বাড়তি অনুমতি ({m.extra_permissions?.length || 0})</Btn>
                  <Btn variant="outline" onClick={() => {
                    setEditingPermissions(null);
                    setProjectPermsFor((current) => current === m.user_id ? null : m.user_id);
                  }}>প্রোগ্রাম-ভিত্তিক অনুমতি</Btn>
                </>
              ) : (
                <Badge tone={m.role_key === "admin" ? "blue" : "teal"}>{m.role_name}</Badge>
              )}
              {canManage && !locked && (
                <Btn variant="danger" aria-label={`${m.name}-কে সরান`} onClick={() => confirm(`${m.name}-কে গ্রুপ থেকে সরাবেন?`) && run(() => removeGroupMember(group.id, m.user_id))}>
                  <TrashIcon className="h-3.5 w-3.5" />
                </Btn>
              )}
              {projectPermsFor === m.user_id && canManage && !locked && (
                <ProjectPermissionsPanel group={group} member={m} onClose={() => setProjectPermsFor(null)} />
              )}
              {editingPermissions === m.user_id && canManage && !locked && (
                <div className="basis-full rounded-lg border border-[#E4E7EC] bg-[#F9FAFB] p-3">
                  <div className="max-h-64 space-y-3 overflow-y-auto">
                    {Object.entries(permissionCatalog.reduce((groups, permission) => {
                      (groups[permission.category] ||= []).push(permission);
                      return groups;
                    }, {})).map(([category, permissions]) => (
                      <fieldset key={category}>
                        <legend className="mb-1 text-xs font-bold text-[#344054]">{category}</legend>
                        <div className="grid gap-1 sm:grid-cols-2">
                          {permissions.map((permission) => (
                            <label key={permission.key} className="flex items-start gap-2 text-xs text-[#475467]">
                              <input
                                type="checkbox"
                                checked={permissionDraft.includes(permission.key)}
                                disabled={permission.extra === "super" && !isSuperAdmin}
                                onChange={(event) => setPermissionDraft((current) => event.target.checked
                                  ? [...new Set([...current, permission.key])]
                                  : current.filter((key) => key !== permission.key))}
                              />
                              <span className={permission.extra === "super" && !isSuperAdmin ? "opacity-50" : ""}>
                                <PermissionLabel permission={permission} />
                                {permission.extra === "super" && !isSuperAdmin && <span className="ml-1 text-[10px]">(শুধু সুপার এডমিন)</span>}
                              </span>
                            </label>
                          ))}
                        </div>
                      </fieldset>
                    ))}
                  </div>
                  <div className="mt-3 flex justify-end gap-2">
                    <Btn variant="outline" onClick={() => setEditingPermissions(null)}>বাতিল</Btn>
                    <Btn variant="teal" disabled={savingPermissions} onClick={() => savePermissions(m.user_id)}>{savingPermissions ? "সংরক্ষণ হচ্ছে…" : "অনুমতি সংরক্ষণ করুন"}</Btn>
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </Modal>
  );
}

/** One member's extra permissions per program of this group (on top of the role). */
function ProjectPermissionsPanel({ group, member, onClose }) {
  const [data, setData] = useState(null);
  const [open, setOpen] = useState(null); // project id being edited
  const [draft, setDraft] = useState([]);
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    getMemberProjectPermissions(group.id, member.user_id).then((r) => setData(r.data)).catch((err) => setError(errorText(err)));
  }, [group.id, member.user_id]);

  async function save(projectId) {
    setBusy(true);
    setError("");
    try {
      const r = await setMemberProjectPermissions(group.id, member.user_id, projectId, draft);
      setData(r.data);
      setOpen(null);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  const labelOf = (key) => data?.permissions.find((p) => p.key === key)?.label || key;
  const projects = (data?.projects || []).filter((p) => !query.trim() || p.name.toLowerCase().includes(query.trim().toLowerCase()));

  return (
    <div className="basis-full rounded-lg border border-[#B2CCFF] bg-[#F5F8FF] p-3">
      <div className="mb-2 flex items-start justify-between gap-2">
        <div>
          <div className="text-xs font-black text-[#17368F]">{member.name} — প্রোগ্রাম-ভিত্তিক অনুমতি</div>
          <p className="text-[11px] text-[#475467]">রোলের অনুমতির বাইরে শুধু নির্দিষ্ট প্রোগ্রামের জন্য বাড়তি অনুমতি। অন্য প্রোগ্রামে এর প্রভাব নেই।</p>
        </div>
        <button type="button" onClick={onClose} aria-label="বন্ধ" className="rounded-full p-1 text-[#98A2B3] hover:bg-white">
          <i className="ti ti-x" aria-hidden="true" />
        </button>
      </div>
      <ErrorLine>{error}</ErrorLine>
      {!data ? (
        <div className="py-3 text-center text-xs text-[#667085]">{error ? "" : "লোড হচ্ছে…"}</div>
      ) : data.projects.length === 0 ? (
        <div className="py-3 text-center text-xs text-[#667085]">এই গ্রুপে এখনো কোনো প্রোগ্রাম নেই।</div>
      ) : (
        <>
          {data.projects.length > 6 && (
            <input className={`${INPUT} mb-2 !py-1.5 !text-xs`} placeholder="প্রোগ্রাম খুঁজুন…" value={query} onChange={(e) => setQuery(e.target.value)} />
          )}
          <div className="max-h-80 space-y-1.5 overflow-y-auto">
            {projects.map((p) => (
              <div key={p.id} className="rounded-lg border border-[#E4E7EC] bg-white">
                <button type="button" onClick={() => { setOpen(open === p.id ? null : p.id); setDraft(p.permissions); }}
                  className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left">
                  <span className="min-w-0">
                    <span className="block truncate text-xs font-bold text-[#101828]">
                      {p.name}
                      {!p.published && <span className="ml-1 text-[10px] font-semibold text-[#98A2B3]">(অপ্রকাশিত)</span>}
                    </span>
                    <span className="block truncate text-[11px] text-[#667085]">
                      {p.permissions.length ? p.permissions.map(labelOf).join(" · ") : "বাড়তি অনুমতি নেই"}
                    </span>
                  </span>
                  <span className="flex-shrink-0 rounded-full bg-[#EEF4FF] px-2 py-0.5 text-[11px] font-bold text-[#2554C7]">{p.permissions.length}</span>
                </button>
                {open === p.id && (
                  <div className="border-t border-[#F2F4F7] p-3">
                    <div className="grid gap-1.5 sm:grid-cols-2">
                      {data.permissions.map((perm) => (
                        <label key={perm.key} className={`flex items-start gap-2 text-xs text-[#475467] ${perm.can_grant ? "" : "opacity-50"}`}
                          title={perm.can_grant ? undefined : "আপনার নিজের এই অনুমতি নেই, তাই দিতে পারবেন না"}>
                          <input type="checkbox" className="mt-0.5 accent-[#2554C7]" disabled={!perm.can_grant}
                            checked={draft.includes(perm.key)}
                            onChange={(e) => setDraft((d) => (e.target.checked ? [...new Set([...d, perm.key])] : d.filter((k) => k !== perm.key)))} />
                          <PermissionLabel permission={perm} />
                        </label>
                      ))}
                    </div>
                    <div className="mt-3 flex justify-end gap-2">
                      <Btn variant="outline" onClick={() => setOpen(null)}>বাতিল</Btn>
                      <Btn variant="teal" disabled={busy} onClick={() => save(p.id)}>{busy ? "সংরক্ষণ হচ্ছে…" : "সংরক্ষণ করুন"}</Btn>
                    </div>
                  </div>
                )}
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

/** Super Admin: delete a group permanently — needs their own account password. */
export function DeleteGroupModal({ group, onClose, onDeleted }) {
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(e) {
    e.preventDefault();
    if (!password) return;
    setBusy(true);
    setError("");
    try {
      await deleteGroup(group.id, password);
      onDeleted();
    } catch (err) {
      setError(errorText(err, "গ্রুপ মুছে ফেলা যায়নি।"));
      setBusy(false);
    }
  }
  return (
    <Modal title="গ্রুপ স্থায়ীভাবে মুছুন" onClose={busy ? () => {} : onClose} width="max-w-md">
      <form onSubmit={submit} className="space-y-3">
        <div className="rounded-xl border border-[#FECDCA] bg-[#FEF3F2] p-3 text-xs leading-5 text-[#B42318]">
          <b>“{group.name}”</b> গ্রুপ, এর সব সদস্যপদ, যোগদানের অনুরোধ ও গ্রুপ চ্যাট স্থায়ীভাবে মুছে যাবে। এটি ফেরানো যাবে না।
          শুধু বন্ধ রাখতে চাইলে “নিষ্ক্রিয় করুন” ব্যবহার করুন — তাতে কোনো ডেটা মুছবে না।
        </div>
        <label className="block text-xs font-bold text-[#344054]">
          নিশ্চিত করতে আপনার (সুপার এডমিন) অ্যাকাউন্টের পাসওয়ার্ড দিন
          <input type="password" autoFocus autoComplete="current-password" className={`${INPUT} mt-1`} value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        <ErrorLine>{error}</ErrorLine>
        <div className="flex justify-end gap-2">
          <Btn variant="outline" onClick={onClose} disabled={busy}>বাতিল</Btn>
          <button type="submit" disabled={!password || busy} className="rounded-lg bg-[#D92D20] px-4 py-2 text-xs font-bold text-white hover:bg-[#B42318] disabled:opacity-40">
            {busy ? "মুছে ফেলা হচ্ছে…" : "গ্রুপ মুছুন"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

/** Confirmation before deactivating: nothing is deleted. */
export function confirmDeactivate(group) {
  return window.confirm(
    `“${group.name}” গ্রুপ নিষ্ক্রিয় করবেন?\n\nনিষ্ক্রিয় থাকলে সদস্যরা এই গ্রুপের কাজ দেখতে পারবেন না, কিন্তু গ্রুপের কোনো ডেটা (সদস্য, চ্যাট, তথ্য) মুছে যাবে না — পরে আবার সক্রিয় করা যাবে।`,
  );
}
