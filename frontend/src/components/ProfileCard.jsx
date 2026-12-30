import { profileImageSrc } from "./ProfileAvatar.jsx";
import { BuildingIcon, ChatIcon, UsersIcon } from "./Icons.jsx";

/**
 * Compact people card. Layout and colours follow the shared design (`.pc-*` in index.css).
 * `menu` is a ready-made three-dot menu element, `onOpen` opens the full profile.
 */
export default function ProfileCard({ user, menu, onOpen, onChat, onAddToGroup }) {
  const groups = user.groups || [];
  const shown = groups.slice(0, 2);
  const extra = groups.length - shown.length;

  return (
    <article
      className={`pc-card${user.is_active === false ? " pc-inactive" : ""}`}
      role="link"
      tabIndex={0}
      aria-label={`${user.name} — প্রোফাইল খুলুন`}
      onClick={onOpen}
      onKeyDown={(e) => {
        if (e.key === "Enter" && e.target === e.currentTarget) onOpen();
      }}
    >
      <div className="pc-cover pc-cover--tall">
        {user.profile_image_url ? (
          <img src={profileImageSrc(user.profile_image_url)} alt="" loading="lazy" />
        ) : (
          <div className="pc-initial">
            <span>{(user.name || "?").trim().charAt(0).toUpperCase()}</span>
          </div>
        )}
        <span className={`pc-dot ${user.is_online ? "on" : ""}`} title={user.is_online ? "অনলাইন" : "অফলাইন"} />
      </div>

      {menu && <div className="pc-menu">{menu}</div>}

      <div className="pc-body">
        <h2 className="pc-name" title={user.name}>{user.name}</h2>
        <div className="pc-pills">
          {user.is_active === false && <span className="pc-pill pc-off"><span>নিষ্ক্রিয়</span></span>}
          {user.is_super_admin && (
            <span className="pc-pill pc-t2"><UsersIcon className="h-[11px] w-[11px] flex-shrink-0" /><span>সুপার এডমিন</span></span>
          )}
          {shown.map((g, k) => (
            <span key={g.group_id} className={`pc-pill pc-t${((g.group_name || "").length + k) % 4}`} title={`${g.group_name} · ${g.role_name}`}>
              <BuildingIcon className="h-[11px] w-[11px] flex-shrink-0" />
              <span>{g.group_name} · {g.role_name}</span>
            </span>
          ))}
          {extra > 0 && <span className="pc-pill pc-more">+{extra}</span>}
          {!user.in_any_group && !user.is_super_admin && <span className="pc-pill pc-nogroup"><span>কোনো গ্রুপে নেই</span></span>}
        </div>

        {(onChat || onAddToGroup) && (
          <div className="pc-actions" onClick={(e) => e.stopPropagation()}>
            {onChat && (
              <button type="button" className="pc-chat" aria-label="চ্যাট" title="চ্যাট" onClick={onChat}>
                <ChatIcon className="h-4 w-4" />
              </button>
            )}
            {onAddToGroup && (
              <button type="button" className="pc-group" aria-label="গ্রুপে যোগ করুন" title="গ্রুপে যোগ করুন" onClick={onAddToGroup}>
                <UsersIcon className="h-[18px] w-[18px]" />
              </button>
            )}
          </div>
        )}
      </div>
    </article>
  );
}