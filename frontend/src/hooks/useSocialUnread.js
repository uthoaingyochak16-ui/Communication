import { getSocialUnreadCount } from "../api/social.js";
import { useSharedCount } from "../utils/sharedCount.js";

/** Unread Messenger / Instagram / WhatsApp message count for the sidebar badge (shared request). */
export default function useSocialUnread(enabled) {
  return useSharedCount("social-unread", () => getSocialUnreadCount().then((r) => r.data.count || 0), {
    enabled: Boolean(enabled),
    events: ["qf:social", "qf:social-read-local"],
  });
}
