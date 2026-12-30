import { getChatUnreadCount } from "../api/guest.js";
import { useSharedCount } from "../utils/sharedCount.js";

/** Unread chat message count for the sidebar badge. Updates from the WebSocket;
 * every badge on the screen shares one request. */
export default function useChatUnread(enabled) {
  return useSharedCount("chat-unread", () => getChatUnreadCount().then((r) => (r.data.direct_count || 0) + (r.data.group_count || 0)), {
    enabled: Boolean(enabled),
    events: ["qf:chat", "qf:chat-read-local"],
  });
}
