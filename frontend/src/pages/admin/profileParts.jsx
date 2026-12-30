// Shared bits of the profile card (list) and profile detail page.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  addGroupMember,
  addSuperAdmin,
  listGroups,
  listRoles,
  deleteUser,
  removeGroupMember,
  removeSuperAdmin,
  resetUserPassword,
  startConversation,
  updateUser,
} from "../../api/guest.js";
import ProfileAvatar from "../../components/ProfileAvatar.jsx";
import ConfirmCard from "../../components/ConfirmCard.jsx";
import { BuildingIcon, DotsIcon } from "../../components/Icons.jsx";
import { Badge, Btn, ErrorLine, INPUT, Modal, errorText } from "./ui.jsx";
import { assignableRoles } from "./groupRoles.js";
import { useRealtimeRefresh } from "../../realtime/RealtimeContext.jsx";

export function OnlineAvatar({ user, size = "h-24 w-24", dot = "h-4 w-4" }) {
  return (
    <div className={`relative flex-shrink-0 rounded-full border-4 border-white bg-white shadow-md ring-1 ring-[#E4E7EC] ${size}`}>
      <ProfileAvatar name={user.name} imageUrl={user.profile_image_url} className={`${size} !flex-shrink-0`} fallbackClassName="bg-[#2554C7] !text-2xl" />
      <span
        title={user.is_online ? "অনলাইন" : "অফলাইন"}
        className={`absolute bottom-0.5 right-0.5 rounded-full border-2 border-white ${dot} ${user.is_online ? "bg-[#12B76A]" : "bg-[#98A2B3]"}`}
      />
    </div>
  );
}

/** "Group · Role" pills. Roles only ever come from a group, so nothing else is shown. */
export function GroupPills({ user, className = "" }) {
  return (
    <div className={`flex w-full min-w-0 flex-wrap items-center gap-1.5 ${className}`}>
      {user.is_super_admin && <Badge tone="blue">সুপার এডমিন</Badge>}
      {(user.groups || []).map((g) => (
        <span
          key={g.group_id}
          className="inline-flex min-w-0 max-w-full items-center gap-1.5 rounded-full bg-[#E6F7F5] px-2.5 py-1 text-[11px] font-bold text-[#0B6E63] sm:text-xs"
        >
          <BuildingIcon className="h-3.5 w-3.5 flex-shrink-0" />
          <span className="truncate">
            {g.group_name} · {g.role_name}
          </span>
        </span>
      ))}
      {!user.in_any_group && !user.is_super_admin && <span className="inline-flex items-center rounded-full bg-[#D92D20] px-2 py-0.5 text-[11px] font-semibold text-white">কোনো গ্রুপে নেই</span>}
      {!user.is_active && <Badge tone="red">নিষ্ক্রিয়</Badge>}
    </div>
  );
}

/** Groups (and roles) the current person is allowed to put others into. */
export function useGroupAdminData(currentUser) {
  const [groups, setGroups] = useState([]);
  const [roles, setRoles] = useState([]);
  const load = useCallback(async () => {
    try {
      const [g, r] = await Promise.all([listGroups(), listRoles()]);
      setGroups(g.data);
      setRoles(r.data);
    } catch {
      /* actions just stay hidden */
    }
  }, []);
  useEffect(() => {
    load();
  }, [load]);
  useRealtimeRefresh(["groups", "group_members", "roles", "role_permissions"], load);
  const managed = useMemo(() => groups.filter((g) => g.can_manage && g.is_active), [groups]);
  const assignable = useMemo(() => assignableRoles(roles, Boolean(currentUser?.is_super_admin)), [roles, currentUser]);
  return { groups, managed, assignable, reload: load };
}

export function AddToGroupModal({ user, managed, roles, onClose, onDone }) {
  const available = (managed || []).filter((g) => !(user.groups || []).some((ug) => ug.group_id === g.id));
  const [groupId, setGroupId] = useState(available[0]?.id || "");
  const [roleId, setRoleId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event) {
    event.preventDefault();
    if (!groupId || !roleId) return setError("গ্রুপ ও রোল দুটোই নির্বাচন করুন।");
    setBusy(true);
    try {
      await addGroupMember(groupId, { user_id: user.id, role_id: roleId });
      onDone();
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  return (
    <Modal title={`${user.name}-কে গ্রুপে যোগ করুন`} onClose={onClose}>
      {available.length === 0 ? (
        <p className="text-sm text-[#667085]">এই ইউজার আপনার পরিচালিত সব গ্রুপেই আছেন।</p>
      ) : (
        <form onSubmit={submit} className="flex flex-col gap-3">
          <label className="flex flex-col gap-1 text-xs font-bold text-[#344054]">
            গ্রুপ
            <select className={INPUT} value={groupId} onChange={(e) => setGroupId(e.target.value)}>
              {available.map((g) => (
                <option key={g.id} value={g.id}>{g.name}</option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-xs font-bold text-[#344054]">
            রোল
            <select className={INPUT} value={roleId} onChange={(e) => setRoleId(e.target.value)}>
              <option value="">— রোল নির্বাচন করুন —</option>
              {roles.map((r) => (
                <option key={r.id} value={r.id}>{r.name}</option>
              ))}
            </select>
          </label>
          <p className="text-[11px] text-[#667085]">রোল দেওয়ার সাথে সাথে ওই রোলের সব সুবিধা ইউজারের জন্য চালু হয়ে যাবে।</p>
          <ErrorLine>{error}</ErrorLine>
          <div className="flex justify-end gap-2">
            <Btn variant="outline" onClick={onClose}>বাতিল</Btn>
            <Btn variant="primary" onClick={submit} disabled={busy}>{busy ? "যুক্ত হচ্ছে…" : "যুক্ত করুন"}</Btn>
          </div>
        </form>
      )}
    </Modal>
  );
}

function RemoveFromGroupModal({ user, managed, isSuperAdmin, onClose, onDone }) {
  const removable = (user.groups || []).filter((g) => isSuperAdmin || (managed || []).some((m) => m.id === g.group_id));
  const [error, setError] = useState("");
  async function remove(g) {
    if (!confirm(`${user.name}-কে “${g.group_name}” থেকে সরাবেন?`)) return;
    try {
      await removeGroupMember(g.group_id, user.id);
      onDone();
    } catch (err) {
      setError(errorText(err));
    }
  }
  return (
    <Modal title={`${user.name} — গ্রুপ থেকে সরান`} onClose={onClose}>
      {removable.length === 0 ? (
        <p className="text-sm text-[#667085]">সরানোর মতো কোনো গ্রুপ নেই।</p>
      ) : (
        <ul className="divide-y divide-[#F2F4F7] rounded-xl border border-[#E4E7EC]">
          {removable.map((g) => (
            <li key={g.group_id} className="flex items-center justify-between gap-3 px-3 py-2.5">
              <div className="min-w-0 text-sm">
                <div className="truncate font-bold text-[#101828]">{g.group_name}</div>
                <div className="text-[11px] text-[#667085]">{g.role_name}</div>
              </div>
              <Btn variant="danger" onClick={() => remove(g)}>সরান</Btn>
            </li>
          ))}
        </ul>
      )}
      <div className="mt-3"><ErrorLine>{error}</ErrorLine></div>
    </Modal>
  );
}

/**
 * Three-dot menu shared by the list card and the detail page.
 * onEdit is only offered to yourself / the Super Admin (the server enforces it too).
 */
export function ProfileMenu({ user, currentUser, admin, onEdit, onChanged, onDeleted, align = "right", variant = "round" }) {
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [modal, setModal] = useState(null); // add | remove | delete
  const [error, setError] = useState("");
  const [side, setSide] = useState(align); // which edge of the button the dropdown hangs from
  const ref = useRef(null);
  const isSuper = Boolean(currentUser?.is_super_admin);
  const isMe = user.id === currentUser?.id;
  // Profile details are self-edit only — not even a Super Admin may edit someone else's.
  const canEdit = isMe;
  const userGroups = user.groups || [];
  const managedGroups = admin?.managed || [];
  const canAdd = managedGroups.some((g) => !userGroups.some((ug) => ug.group_id === g.id)) && !user.is_super_admin && !isMe;
  const canRemove = userGroups.some((g) => isSuper || managedGroups.some((m) => m.id === g.group_id)) && !isMe;

  useEffect(() => {
    if (!open) return undefined;
    const close = (e) => ref.current && !ref.current.contains(e.target) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  async function run(action) {
    setOpen(false);
    setError("");
    try {
      await action();
      onChanged?.();
    } catch (err) {
      setError(errorText(err));
      alert(err?.response ? errorText(err) : err?.message || errorText(err));
    }
  }

  const items = [
    canEdit && onEdit && { label: "প্রোফাইল সম্পাদনা করুন", onClick: () => onEdit() },
    !isMe && { label: "চ্যাট করুন", onClick: () => run(async () => navigate(`/admin/chat?c=${(await startConversation(user.id)).data.id}`)) },
    canAdd && { label: "গ্রুপে যোগ করুন", onClick: () => setModal("add") },
    canRemove && { label: "গ্রুপ থেকে সরান", onClick: () => setModal("remove"), danger: true },
    isSuper && !user.is_super_admin && { label: "সুপার এডমিন করুন", onClick: () => confirm(`${user.name}-কে সুপার এডমিন করবেন?`) && run(() => addSuperAdmin(user.id)) },
    isSuper && user.is_super_admin && !isMe && { label: "সুপার এডমিন থেকে সরান", onClick: () => confirm(`${user.name}-এর সুপার এডমিন রোল সরাবেন?`) && run(() => removeSuperAdmin(user.id)), danger: true },
    isSuper && !isMe && { label: user.is_active ? "নিষ্ক্রিয় করুন" : "সক্রিয় করুন", onClick: () => run(() => updateUser(user.id, { is_active: !user.is_active })), danger: user.is_active },
    isSuper && !isMe && {
      label: "পাসওয়ার্ড রিসেট করুন",
      onClick: () =>
        run(async () => {
          const pw = prompt(`"${user.name}"-এর জন্য নতুন পাসওয়ার্ড দিন (কমপক্ষে ১০ অক্ষর, ইংরেজি অক্ষর ও সংখ্যা মিলিয়ে):`);
          if (!pw) return;
          if (pw.length < 10 || !/[A-Za-z]/.test(pw) || !/\d/.test(pw)) throw new Error("পাসওয়ার্ডে কমপক্ষে ১০ অক্ষর, অন্তত একটি ইংরেজি অক্ষর ও একটি সংখ্যা থাকতে হবে।");
          await resetUserPassword(user.id, pw);
          alert("পাসওয়ার্ড রিসেট হয়েছে।");
        }),
    },
    isSuper && !isMe && !user.is_super_admin && {
      label: "অ্যাকাউন্ট মুছুন",
      danger: true,
      onClick: () => setModal("delete"),
    },
  ].filter(Boolean);

  return (
    <div ref={ref} className="relative" onClick={(e) => e.stopPropagation()}>
      <button
        type="button"
        aria-label="আরও"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={(e) => {
          // open towards the side that has room, so the menu never leaves the screen
          const r = e.currentTarget.getBoundingClientRect();
          const width = variant === "card" ? 176 : 208;
          const fitsLeft = r.right - width >= 8;
          const fitsRight = r.left + width <= window.innerWidth - 8;
          setSide(fitsLeft ? "right" : fitsRight ? "left" : align);
          setOpen((v) => !v);
        }}
        className={
          variant === "card"
            ? "pc-menu-btn"
            : "flex h-9 w-9 items-center justify-center rounded-full border border-[#E4E7EC] bg-white text-[#344054] shadow-sm transition hover:border-[#0E9384] hover:text-[#0E9384]"
        }
      >
        <DotsIcon className={variant === "card" ? "h-[15px] w-[15px]" : "h-5 w-5"} />
      </button>
      {open && (
        <div role="menu" className={`absolute top-full z-30 mt-1.5 ${variant === "card" ? "w-44" : "w-52"} overflow-hidden rounded-xl border border-[#E4E7EC] bg-white py-1 shadow-lg ${side === "right" ? "right-0" : "left-0"}`}>
          {items.map((item) => (
            <button
              key={item.label}
              type="button"
              role="menuitem"
              onClick={() => {
                setOpen(false);
                item.onClick();
              }}
              className={`block w-full px-3.5 py-2.5 text-left text-xs font-semibold hover:bg-[#F9FAFB] ${item.danger ? "text-[#D92D20]" : "text-[#344054]"}`}
            >
              {item.label}
            </button>
          ))}
        </div>
      )}
      {modal === "add" && (
        <AddToGroupModal
          user={user}
          managed={admin.managed}
          roles={admin.assignable}
          onClose={() => setModal(null)}
          onDone={() => {
            setModal(null);
            admin.reload();
            onChanged?.();
          }}
        />
      )}
      {modal === "delete" && (
        <DeleteAccountModal
          user={user}
          onClose={() => setModal(null)}
          onDone={() => {
            setModal(null);
            if (onDeleted) onDeleted();
            else navigate("/admin/users");
          }}
        />
      )}
      {modal === "remove" && (
        <RemoveFromGroupModal
          user={user}
          managed={admin.managed}
          isSuperAdmin={isSuper}
          onClose={() => setModal(null)}
          onDone={() => {
            setModal(null);
            admin.reload();
            onChanged?.();
          }}
        />
      )}
      {error && <span className="sr-only">{error}</span>}
    </div>
  );
}


/**
 * Super Admin only: delete a user account. Its data is kept (archived); signing
 * up again with the same phone / email brings the account and its data back.
 * Two safety steps: type the username to unlock the button, then a final card.
 */
export function DeleteAccountModal({ user, onClose, onDone }) {
  const [typed, setTyped] = useState("");
  const [confirming, setConfirming] = useState(false);
  const expected = (user.username || user.email || user.name || "").trim();
  const matches = typed.trim().toLowerCase() === expected.toLowerCase() && expected.length > 0;

  function submit(event) {
    event.preventDefault();
    if (matches) setConfirming(true);
  }

  async function remove() {
    await deleteUser(user.id);
    onDone();
  }

  if (confirming) {
    return (
      <ConfirmCard title="শেষবার নিশ্চিত করুন" subtitle={user.name} onClose={onClose} onConfirm={remove}>
        <p><b>{user.name}</b>-এর অ্যাকাউন্ট মুছে যাবে, তিনি আর লগইন করতে পারবেন না।</p>
      </ConfirmCard>
    );
  }

  return (
    <Modal title="অ্যাকাউন্ট মুছুন" onClose={onClose} width="max-w-md">
      <form onSubmit={submit} className="space-y-3">
        <div className="flex items-start gap-3 rounded-xl border border-[#FECDCA] bg-[#FEF3F2] p-3 text-[#B42318]">
          <span className="mt-0.5 text-lg leading-none" aria-hidden="true">⚠️</span>
          <div className="text-xs leading-5">
            <div className="font-bold">অ্যাকাউন্ট বন্ধ হবে, কিন্তু ডেটা থেকে যাবে।</div>
            <div>
              <b>{user.name}</b>{user.email ? ` (${user.email})` : ""} তালিকা ও সব গ্রুপ থেকে সরে যাবে; বাকি করণীয়গুলো অন্যদের জন্য খালি হবে।
              সম্পন্ন কাজ, কল, রিপোর্ট ও চ্যাট সংরক্ষিত থাকবে। একই ফোন বা ইমেইল দিয়ে আবার অ্যাকাউন্ট খুললে আগের ডেটা ও রোল স্বয়ংক্রিয়ভাবে ফিরে আসবে।
            </div>
          </div>
        </div>
        <label className="block text-xs font-bold text-[#344054]">
          নিশ্চিত করতে নিচে <span className="rounded bg-[#F2F4F7] px-1.5 py-0.5 font-mono text-[#D92D20]">{expected}</span> লিখুন
          <input
            autoFocus
            className={`${INPUT} mt-1`}
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
            placeholder={expected}
            autoComplete="off"
          />
        </label>
        <div className="flex justify-end gap-2">
          <Btn variant="outline" type="button" onClick={onClose}>বাতিল</Btn>
          <button
            type="submit"
            disabled={!matches}
            className="rounded-lg bg-[#D92D20] px-4 py-2 text-xs font-bold text-white hover:bg-[#B42318] disabled:cursor-not-allowed disabled:opacity-40"
          >
            অ্যাকাউন্ট মুছুন
          </button>
        </div>
      </form>
    </Modal>
  );
}
