import { getSoftwareFeedbackUnreadCount } from "../api/guest.js";
import { useSharedCount } from "../utils/sharedCount.js";


export default function useFeedbackUnread(enabled = true) {
  return useSharedCount(
    "software-feedback-unread",
    () => getSoftwareFeedbackUnreadCount().then((response) => response.data.count || 0),
    { enabled, events: ["qf:data-update"], intervalMs: 30000 },
  );
}
