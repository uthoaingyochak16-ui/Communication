import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { listDirectory, listGroups, startConversation } from "../../api/guest.js";
import { PlusIcon } from "../../components/Icons.jsx";
import ProfileCard from "../../components/ProfileCard.jsx";
import { useRealtimeRefresh } from "../../realtime/RealtimeContext.jsx";
import usePermissions from "../../hooks/usePermissions.js";
import { Btn, Empty, ErrorLine, INPUT, PageHeader, errorText } from "./ui.jsx";
import { CreateAccountModal } from "./AccountModals.jsx";
import { AddToGroupModal, ProfileMenu, useGroupAdminData } from "./profileParts.jsx";
import usePagedList from "../../hooks/usePagedList.js";
import useDebounced from "../../hooks/useDebounced.js";
import LiveSearch from "../../components/LiveSearch.jsx";
import useGridPageSize from "../../hooks/useGridPageSize.js";
import useIsMobile from "../../hooks/useIsMobile.js";
import Pager from "../../components/Pager.jsx";
const MAX_PAGE_SIZE = 100;

/** Users — compact profile cards. Click a card to open the full profile. */
export default function UserDirectoryPage({ currentUser }) {
  const navigate = useNavigate();
  const { can } = usePermissions(currentUser);
  const admin = useGroupAdminData(currentUser);
  const [groups, setGroups] = useState([]);
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("all"); // all | none | <group id>
  const [error, setError] = useState("");
  const [addTarget, setAddTarget] = useState(null);
  const [creating, setCreating] = useState(false);
  const debouncedSearch = useDebounced(search.trim(), 150);
  const isMobile = useIsMobile();
  const { gridRef, pageSize: gridPageSize, ready } = useGridPageSize(true, MAX_PAGE_SIZE);
  const pageSize = isMobile ? 30 : gridPageSize;
  const directory = usePagedList((cursor) => {
    const params = { limit: pageSize, ...(cursor ? { cursor } : {}) };
    if (debouncedSearch) params.q = debouncedSearch;
    if (filter === "none") params.ungrouped = true;
    else if (filter !== "all") params.group_id = filter;
    return listDirectory(params);
  }, [debouncedSearch, filter], { enabled: ready, persistKey: `directory:${debouncedSearch}:${filter}:${pageSize}` });
  const users = directory.rows;

  const loadGroups = useCallback(async () => {
    try {
      const grp = await listGroups();
      setGroups(grp.data);
      setError("");
    } catch (err) {
      setError(errorText(err, "ইউজার তালিকা লোড করা যায়নি।"));
    }
  }, []);

  const load = useCallback(() => {
    directory.reload();
    loadGroups();
  }, [directory.reload, loadGroups]);

  useEffect(() => { loadGroups(); }, [loadGroups]);
  useRealtimeRefresh(["users", "group_members", "groups", "roles"], load);

  async function openChat(user) {
    try {
      const res = await startConversation(user.id);
      navigate(`/admin/chat?c=${res.data.id}`);
    } catch (err) {
      setError(errorText(err));
    }
  }

  return (
    <div className="mx-auto w-full max-w-6xl px-1 py-3 sm:px-3">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        {Number.isFinite(directory.total) && (
          <span
            className="inline-flex h-[38px] flex-shrink-0 items-center rounded-lg bg-[#EEF4FF] px-3 text-sm font-bold text-[#2554C7]"
            title={search || filter !== "all" ? "এই খোঁজ / ফিল্টারে পাওয়া অ্যাকাউন্ট" : "আপনি দেখতে পারেন এমন মোট অ্যাকাউন্ট"}
            data-testid="user-count"
          >
            {directory.total}{directory.capped ? "+" : ""}
          </span>
        )}
        <LiveSearch
          className="min-w-[110px] flex-1 md:ml-auto md:w-64 md:flex-none"
          rounded="rounded-full"
          inputClassName="h-[38px]"
          autoGrow
          placeholder="খুঁজুন…"
          ariaLabel="নাম, ইউজারনেম বা পদবি দিয়ে খুঁজুন…"
          value={search}
          onChange={setSearch}
        />
        <div className="flex items-center gap-2">
          {can("users.create") && (
            <Btn variant="primary" onClick={() => setCreating(true)} title="নতুন অ্যাকাউন্ট">
              <PlusIcon className="h-3.5 w-3.5" /> <span className="hidden sm:inline">নতুন অ্যাকাউন্ট</span><span className="sm:hidden">নতুন</span>
            </Btn>
          )}
          {/* only the icon shows (user, 22 Dec 2026); the real select lies over it, unseen. Blue + dot = a filter is on */}
          <label title={filter === "all" ? "গ্রুপ ফিল্টার" : `ফিল্টার: ${groups.find((g) => g.id === filter)?.name || "কোনো গ্রুপে নেই"}`}
            className={`relative flex h-[38px] w-[38px] flex-shrink-0 items-center justify-center rounded-lg border focus-within:ring-2 focus-within:ring-blue-200 ${filter === "all" ? "border-slate-200 bg-white text-slate-500" : "border-[#2554C7] bg-[#EEF4FF] text-[#2554C7]"}`}>
            <i className="ti ti-adjustments-horizontal text-lg" aria-hidden="true" />
            {filter !== "all" && <span className="absolute -right-1 -top-1 h-2.5 w-2.5 rounded-full bg-[#2554C7] ring-2 ring-white" aria-hidden="true" />}
            <select className="absolute inset-0 h-full w-full cursor-pointer opacity-0" value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="গ্রুপ ফিল্টার">
              <option value="all">সব ইউজার</option>
              {currentUser?.is_super_admin && <option value="none">কোনো গ্রুপে নেই</option>}
              {groups.map((g) => (
                <option key={g.id} value={g.id}>{g.name}</option>
              ))}
            </select>
          </label>
        </div>
      </div>

      <ErrorLine>{error}</ErrorLine>

      {(directory.error || error) && <ErrorLine>{directory.error || error}</ErrorLine>}

      {(!ready || directory.loading) && <div className="py-12 text-center text-sm text-[#667085]">লোড হচ্ছে…</div>}
      {ready && !directory.loading && users.length === 0 && <Empty>কোনো ইউজার পাওয়া যায়নি।</Empty>}
      <div className="pc-grid" ref={gridRef}>
        {!directory.loading && users.map((user) => {
            const isMe = user.id === currentUser.id;
            const canAdd = (admin.managed || []).some((g) => !(user.groups || []).some((ug) => ug.group_id === g.id)) && !isMe && !user.is_super_admin;
            return (
              <ProfileCard
                key={user.id}
                user={user}
                onOpen={() => navigate(`/admin/users/${user.id}`)}
                onChat={can("chat.use") && !isMe ? () => openChat(user) : undefined}
                onAddToGroup={canAdd ? () => setAddTarget(user) : undefined}
                menu={
                  <ProfileMenu
                    variant="card"
                    user={user}
                    currentUser={currentUser}
                    admin={admin}
                    onEdit={() => navigate(`/admin/users/${user.id}?edit=1`)}
                    onChanged={load}
                    onDeleted={load}
                  />
                }
              />
            );
          })}
      </div>
      {!directory.loading && users.length > 0 && <Pager list={directory} pageSize={pageSize} className="mt-3" />}

      {addTarget && (
        <AddToGroupModal
          user={addTarget}
          managed={admin.managed}
          roles={admin.assignable}
          onClose={() => setAddTarget(null)}
          onDone={() => {
            setAddTarget(null);
            admin.reload();
            load();
          }}
        />
      )}
      {creating && (
        <CreateAccountModal
          onClose={() => setCreating(false)}
          onCreated={() => {
            setCreating(false);
            load();
          }}
        />
      )}
    </div>
  );
}
