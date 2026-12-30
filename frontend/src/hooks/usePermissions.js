import { useMemo } from "react";

// Mirrors the legacy fallback in the backend (permissions.LEGACY_FLOOR) so the
// UI still works if a cached user object has no effective_permissions yet.
const LEGACY = {
  admin: ["settings.view", "groups.view", "ai_widget.use", "user_list.view", "chat.use", "dashboard.view", "events.view", "events.create", "events.edit", "events.publish", "events.delete", "events.registrations", "events.registrations_edit", "guests.view", "tasks.view", "tasks.assign", "tasks.delete", "tasks.manual_entry", "followups.view", "reports.view", "sheets.view", "sheets.edit", "sheets.export", "performance.view", "insights.view", "users.create", "social.view", "social.manage", "social.view_all", "social.reply", "social.pin", "social.comments", "social.leads", "social.assign", "social.export_chats", "social.export_all", "social.notify", "knowledge.view", "knowledge.edit", "knowledge.approve", "tasks.view_all", "tasks.mark_important", "tasks.delete_own", "tasks.bypass_limits", "users.set_limits", "stages.manage", "calls.make", "calls.view_numbers", "calls.recordings", "guests.programs_edit", "events.view_unpublished", "events.lead_links", "reports.manage_fields", "performance.manage", "guests.export", "followups.export", "social.export", "events.registrations_export", "settings.manage", "calls.manage_providers"],
  executive: ["settings.view", "groups.view", "ai_widget.use", "user_list.view", "chat.use", "events.view", "guests.view", "tasks.view", "followups.view", "reports.view", "sheets.view", "performance.own", "insights.view", "social.view", "social.view_all", "social.reply", "social.comments", "social.leads", "social.export_chats", "tasks.delete_own", "calls.make", "guests.programs_edit", "guests.export", "followups.export", "social.export"],
  user: ["settings.view", "groups.view", "ai_widget.use", "user_list.view", "chat.use", "guests.view", "tasks.view"],
  new_user: ["settings.view", "groups.view"],
};

/**
 * const { can, canAny, canIn, canAnywhere, isSuperAdmin } = usePermissions(currentUser);
 * can("chat.use")                 -> boolean (role)
 * canIn(projectId, "events.edit") -> role, or given for that one program (Group → member)
 * canAnywhere("sheets.view")      -> role, or given for at least one program
 */
export default function usePermissions(currentUser) {
  return useMemo(() => {
    const isSuperAdmin = Boolean(currentUser?.is_super_admin);
    const list = currentUser?.effective_permissions?.length
      ? currentUser.effective_permissions
      : LEGACY[currentUser?.role] || LEGACY.new_user;
    const set = new Set(list);
    const can = (key) => isSuperAdmin || set.has(key);
    const canAny = (...keys) => keys.some(can);
    const perProject = currentUser?.project_permissions || {};
    const canIn = (projectId, key) => can(key) || Boolean(projectId && perProject[projectId]?.includes(key));
    const canAnywhere = (key) => can(key) || Object.values(perProject).some((keys) => keys.includes(key));
    return { can, canAny, canIn, canAnywhere, isSuperAdmin, permissions: set };
  }, [currentUser]);
}
