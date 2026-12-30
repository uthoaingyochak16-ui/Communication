// Which roles may the current user hand out inside a group?
// Mirrors backend groups._check_assignable: the baseline "new user" access and Super Admin are
// never roles you give; only the Super Admin may appoint group admins or use system-wide roles.
export function assignableRoles(roles, isSuperAdmin) {
  return roles.filter((role) => {
    if (role.assignable === false || role.key === "super_admin" || role.key === "new_user") return false;
    if (isSuperAdmin) return true;
    return !role.permissions.includes("group.manage_members") && !role.permissions.includes("users.create");
  });
}
