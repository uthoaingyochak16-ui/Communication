// The login lives in sessionStorage (one per tab). An installed app (PWA)
// can lose it: opening a picture / link in a new window and coming back, or
// the phone reloading the app in the background, started with an empty
// sessionStorage — the person looked logged out. A copy of the token (until
// it expires) is kept in localStorage and put back when the tab starts
// without one. Logging out removes the copy too.
const BACKUP = "qf_session_backup";

function tokenExpiry(token) {
  try {
    const payload = JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
    return (payload.exp || 0) * 1000;
  } catch {
    return 0;
  }
}

export function saveSessionBackup() {
  try {
    const token = sessionStorage.getItem("qf_admin_token");
    if (token && tokenExpiry(token) > Date.now()) {
      localStorage.setItem(BACKUP, JSON.stringify({ token, user: sessionStorage.getItem("qf_current_user") || "" }));
    }
  } catch { /* storage blocked */ }
}

// login / logout / expired session: the copy follows (removed when logged out)
function onAuthChanged() {
  try {
    if (sessionStorage.getItem("qf_admin_token")) saveSessionBackup();
    else localStorage.removeItem(BACKUP);
  } catch { /* storage blocked */ }
}

function restore() {
  try {
    if (sessionStorage.getItem("qf_admin_token")) return;
    const saved = JSON.parse(localStorage.getItem(BACKUP) || "null");
    if (!saved?.token || tokenExpiry(saved.token) <= Date.now()) {
      localStorage.removeItem(BACKUP);
      return;
    }
    sessionStorage.setItem("qf_admin_token", saved.token);
    if (saved.user) sessionStorage.setItem("qf_current_user", saved.user);
  } catch { /* storage blocked */ }
}

restore();
window.addEventListener("qf:auth-changed", onAuthChanged);
window.addEventListener("pagehide", saveSessionBackup);
document.addEventListener("visibilitychange", saveSessionBackup);
setInterval(saveSessionBackup, 5000);
