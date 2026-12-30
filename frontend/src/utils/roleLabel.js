// The account's role label. Roles live inside groups, and one person may hold different roles in
// different groups (e.g. admin in one, communicator in another). Showing only the first membership hid an
// admin role behind "বাণীবাহক", so the page looked wrong for a "communicator". Every distinct role is shown,
// the admin one first.
export function roleLabel(user, { withGroups = false } = {}) {
  if (user?.is_super_admin) return "সুপার এডমিন";
  const memberships = user?.memberships || [];
  if (!memberships.length) return "";
  const rank = (m) => (m.role_key === "admin" ? 0 : m.role_key === "communicator" ? 1 : 2);
  const sorted = [...memberships].sort((a, b) => rank(a) - rank(b));
  if (withGroups) return sorted.map((m) => `${m.group_name} · ${m.role_name}`).join(", ");
  return [...new Set(sorted.map((m) => m.role_name).filter(Boolean))].join(" · ");
}
