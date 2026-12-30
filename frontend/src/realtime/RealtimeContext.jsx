import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { useQueryClient as useQueryGuest } from "@tanstack/react-query";
import { API_BASE, acknowledgeChatReceived, receivePendingChat } from "../api/guest.js";

const RealtimeContext = createContext(null);
// Polling is only the safety net for a missing WebSocket: while the socket is
// connected, every change already arrives as a targeted "data_update".
const FALLBACK_REFRESH_MS = 15_000;
// a tab that comes back after at least this long catches up once
const STALE_AFTER_MS = 60_000;
// React Query keys refetched for a server change of one resource (the rest stay)
const QUERY_KEYS_FOR = {
  form_fields: ["registration-fields"],
  users: ["agent-config"],
  app_settings: ["agent-config"],
};

function websocketUrl(token) {
  const url = new URL(API_BASE, window.location.origin);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  url.pathname = "/api/ws";
  url.search = token
    ? `?token=${encodeURIComponent(token)}`
    : "?public=true";
  return url.toString();
}

export function RealtimeProvider({ children }) {
  const queryGuest = useQueryGuest();
  const socketRef = useRef(null);
  const reconnectTimerRef = useRef(null);
  const heartbeatRef = useRef(null);
  const pongTimeoutRef = useRef(null);
  const reconnectAttemptRef = useRef(0);
  const manuallyClosedRef = useRef(false);
  const [authVersion, setAuthVersion] = useState(0);
  const [connectionState, setConnectionState] = useState("disconnected");
  const [onlineUserIds, setOnlineUserIds] = useState(() => new Set());
  const [lastDataUpdate, setLastDataUpdate] = useState(null);

  const connectedRef = useRef(false);
  const lastSyncRef = useRef(Date.now());

  // Catch-up after missed events (reconnect, back online, tab shown again,
  // fallback poll without a socket): every open screen refetches its own data
  // in the background — no browser reload, no loading screen, forms and
  // scroll stay put.
  const refreshActiveData = useCallback((reason, detail = null) => {
    lastSyncRef.current = Date.now();
    queryGuest.invalidateQueries({ refetchType: "active" });
    window.dispatchEvent(new CustomEvent("qf:global-refresh", { detail: { reason, update: detail } }));
  }, [queryGuest]);

  // One server change: only the screens that show that resource update
  // (useRealtimeRefresh filters on detail.resource) — nothing else refetches.
  const applyServerUpdate = useCallback((message) => {
    lastSyncRef.current = Date.now();
    const keys = QUERY_KEYS_FOR[message?.resource] || [];
    keys.forEach((key) => queryGuest.invalidateQueries({ queryKey: [key], refetchType: "active" }));
  }, [queryGuest]);

  useEffect(() => {
    const handleAuthChange = () => setAuthVersion((value) => value + 1);
    window.addEventListener("qf:auth-changed", handleAuthChange);
    window.addEventListener("storage", handleAuthChange);
    return () => {
      window.removeEventListener("qf:auth-changed", handleAuthChange);
      window.removeEventListener("storage", handleAuthChange);
    };
  }, []);

  useEffect(() => {
    const token = sessionStorage.getItem("qf_admin_token");
    const publicParams = new URLSearchParams(window.location.search);
    const isPublicEventPage = Boolean(
      publicParams.get("q") || publicParams.get("project") ||
      [...publicParams.entries()].some(([key, value]) => key && !value),
    );
    if (!token && !isPublicEventPage) {
      setConnectionState("disconnected");
      setOnlineUserIds(new Set());
      return undefined;
    }

    manuallyClosedRef.current = false;

    const clearTimers = () => {
      clearTimeout(reconnectTimerRef.current);
      clearInterval(heartbeatRef.current);
      clearTimeout(pongTimeoutRef.current);
    };

    const connect = (isReconnect = false) => {
      if (manuallyClosedRef.current) return;
      setConnectionState("connecting");
      const socket = new WebSocket(websocketUrl(token));
      socket.qfReconnect = isReconnect;
      socketRef.current = socket;

      socket.onopen = () => {
        reconnectAttemptRef.current = 0;
        connectedRef.current = true;
        setConnectionState("connected");
        if (sessionStorage.getItem("qf_admin_token")) receivePendingChat().catch(() => {});
        // only a REconnect may have missed changes (the first connect follows the page's own load)
        if (socket.qfReconnect) refreshActiveData("reconnected");
        clearInterval(heartbeatRef.current);
        heartbeatRef.current = setInterval(() => {
          if (socket.readyState !== WebSocket.OPEN) return;
          socket.send(JSON.stringify({ type: "ping", timestamp: Date.now() }));
          clearTimeout(pongTimeoutRef.current);
          pongTimeoutRef.current = setTimeout(() => socket.close(4000, "Heartbeat timeout"), 10_000);
        }, 25_000);
      };

      socket.onmessage = (event) => {
        let message;
        try {
          message = JSON.parse(event.data);
        } catch {
          return;
        }

        if (message.type === "pong") {
          clearTimeout(pongTimeoutRef.current);
          return;
        }
        if (message.type === "presence_snapshot") {
          setOnlineUserIds(new Set((message.online_user_ids || []).map(String)));
          return;
        }
        if (message.type === "status_change") {
          setOnlineUserIds((current) => {
            const next = new Set(current);
            if (message.status === "online") next.add(String(message.user_id));
            else next.delete(String(message.user_id));
            return next;
          });
          return;
        }
        if (
          message.type === "chat_message" ||
          message.type === "chat_read" ||
          message.type === "chat_updated" ||
          message.type === "group_updated" ||
          message.type === "group_message" ||
          message.type === "broadcast_message"
        ) {
          // Targeted to this user only by the backend; ChatPage / unread badge listen for it.
          window.dispatchEvent(new CustomEvent("qf:chat", { detail: message }));
          if (message.type === "chat_message" || message.type === "group_message") {
            acknowledgeChatReceived(message.type === "chat_message" ? { direct_ids: [message.message.id] } : { group_ids: [message.message.id] }).catch(() => {});
          }
          return;
        }
        if (message.type === "social_ai_step") {
          // one step of the Social Inbox AI's work on a reply (AI কাজের লগ)
          window.dispatchEvent(new CustomEvent("qf:social-ai-step", { detail: message }));
          return;
        }
        if (message.type === "social_typing") {
          // a colleague is writing a reply in a Social Inbox chat
          window.dispatchEvent(new CustomEvent("qf:social-typing", { detail: message }));
          return;
        }
        if (message.type === "social_update") {
          // Messenger / WhatsApp activity; the Social page and sidebar badge refetch.
          window.dispatchEvent(new CustomEvent("qf:social", { detail: message }));
          applyServerUpdate(message);
          return;
        }
        if (message.type === "cpu_usage") {
          window.dispatchEvent(new CustomEvent("qf:cpu-usage", { detail: message }));
          return;
        }
        if (message.type === "sync_required") {
          refreshActiveData("server-resync", message);
          return;
        }
        if (message.type === "data_update") {
          setLastDataUpdate(message);
          applyServerUpdate(message);
          window.dispatchEvent(new CustomEvent("qf:data-update", { detail: message }));
        }
      };

      socket.onerror = () => socket.close();
      socket.onclose = (event) => {
        clearInterval(heartbeatRef.current);
        clearTimeout(pongTimeoutRef.current);
        if (socketRef.current === socket) socketRef.current = null;
        connectedRef.current = false;
        setConnectionState("disconnected");
        if (event.code === 4401) {
          sessionStorage.removeItem("qf_admin_token");
          sessionStorage.removeItem("qf_current_user");
          sessionStorage.removeItem("qf_perf_session_id");
          window.dispatchEvent(new Event("qf:auth-changed"));
          return;
        }
        if (manuallyClosedRef.current || event.code === 1008) return;

        const attempt = reconnectAttemptRef.current++;
        const baseDelay = Math.min(30_000, 1_000 * (2 ** attempt));
        const delay = baseDelay + Math.floor(Math.random() * 500);
        reconnectTimerRef.current = setTimeout(() => connect(true), delay);
      };
    };

    connect();
    return () => {
      manuallyClosedRef.current = true;
      clearTimers();
      const socket = socketRef.current;
      socketRef.current = null;
      if (socket?.readyState === WebSocket.OPEN) {
        socket.close(1000, "Guest closed");
      } else if (socket?.readyState === WebSocket.CONNECTING) {
        socket.onmessage = null;
        socket.onerror = null;
        socket.onclose = null;
        socket.onopen = () => socket.close(1000, "Guest closed");
      }
    };
  }, [authVersion, refreshActiveData, applyServerUpdate]);

  useEffect(() => {
    const refreshIfVisible = (reason) => {
      if (!document.hidden && navigator.onLine) refreshActiveData(reason);
    };
    // focus / tab shown: catch up only when the screen may really be out of date
    const stale = () => Date.now() - lastSyncRef.current > STALE_AFTER_MS || !connectedRef.current;
    const onFocus = () => { if (stale()) refreshIfVisible("focus"); };
    const onOnline = () => refreshIfVisible("online");
    const onVisible = () => {
      if (document.visibilityState === "visible" && stale()) refreshIfVisible("visible");
    };
    // Catch up quickly while disconnected; a healthy socket remains push-only.
    const interval = window.setInterval(() => {
      if (!connectedRef.current) refreshIfVisible("fallback-poll");
    }, FALLBACK_REFRESH_MS);
    window.addEventListener("focus", onFocus);
    window.addEventListener("online", onOnline);
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      window.clearInterval(interval);
      window.removeEventListener("focus", onFocus);
      window.removeEventListener("online", onOnline);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [refreshActiveData]);

  const isUserOnline = useCallback(
    (userId) => onlineUserIds.has(String(userId)),
    [onlineUserIds],
  );

  const value = useMemo(
    () => ({ connectionState, onlineUserIds, isUserOnline, lastDataUpdate }),
    [connectionState, onlineUserIds, isUserOnline, lastDataUpdate],
  );

  return <RealtimeContext.Provider value={value}>{children}</RealtimeContext.Provider>;
}

export function useRealtime() {
  const context = useContext(RealtimeContext);
  if (!context) throw new Error("useRealtime must be used inside RealtimeProvider");
  return context;
}

/**
 * Re-run `callback` when the server says one of `resources` changed.
 * Throttled: with hundreds of users and a registration arriving every
 * second, a page refreshes at most once per `minInterval` ms (trailing call
 * guaranteed) and not at all while the tab is hidden — otherwise every
 * change would make every open screen reload at the same moment.
 */
export function useRealtimeRefresh(resources, callback, minInterval = 4000) {
  const callbackRef = useRef(callback);
  callbackRef.current = callback;
  const resourceKey = Array.isArray(resources) ? resources.join(",") : resources;

  useEffect(() => {
    const accepted = new Set(resourceKey.split(",").filter(Boolean));
    let last = 0;
    let timer = null;
    let pendingDetail = null;
    let missedWhileHidden = false;
    const fire = () => {
      timer = null;
      last = Date.now();
      const detail = pendingDetail;
      pendingDetail = null;
      callbackRef.current(detail);
    };
    const handleDataUpdate = (event) => {
      if (!accepted.has(event.detail?.resource)) return;
      pendingDetail = event.detail;
      if (document.hidden) { missedWhileHidden = true; return; }
      if (timer) return;
      const wait = Math.max(0, last + minInterval - Date.now());
      timer = setTimeout(fire, wait);
    };
    const handleGlobalRefresh = () => {
      if (document.hidden) { missedWhileHidden = true; return; }
      if (timer) return;
      const wait = Math.max(0, last + minInterval - Date.now());
      timer = setTimeout(fire, wait);
    };
    const onVisible = () => {
      if (!document.hidden && missedWhileHidden) {
        missedWhileHidden = false;
        if (!timer) timer = setTimeout(fire, 0);
      }
    };
    window.addEventListener("qf:data-update", handleDataUpdate);
    window.addEventListener("qf:global-refresh", handleGlobalRefresh);
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("qf:data-update", handleDataUpdate);
      window.removeEventListener("qf:global-refresh", handleGlobalRefresh);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [resourceKey, minInterval]);
}
