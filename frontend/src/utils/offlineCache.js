// Tab/session scoped: never reuse another login's private data. No writes are queued.
const KEY = "qf_offline_reads_v1";
const MAX_BYTES = 3 * 1024 * 1024;
export function clearOfflineReads() {
  try { sessionStorage.removeItem(KEY); } catch { /* storage unavailable */ }
}
export function createOfflineReads(storage = sessionStorage) {
  function read() {
    try { return JSON.parse(storage.getItem(KEY) || "null"); } catch { return null; }
  }
  function key(config) {
    return JSON.stringify([config.baseURL || "", config.url, Object.entries(config.params || {}).sort(([a], [b]) => a.localeCompare(b))]);
  }
  function eligible(config) {
    return config.offlineCache !== false && (config.method || "get").toLowerCase() === "get" && config.url?.startsWith("/api/") &&
      (!config.responseType || config.responseType === "json") &&
      (!config.url.startsWith("/api/auth/") || config.url === "/api/auth/me") &&
      !/\/social\/(setup|automation|ai\/config)/.test(config.url);
  }
  return {
    get(config, token) {
      if (!eligible(config) || !token) return null;
      const cache = read();
      if (cache?.session !== token) return null;
      const entry = cache.entries[key(config)];
      if (!entry || Date.now() - entry.at > 24 * 60 * 60 * 1000) return null;
      return { data: entry.data, status: 200, statusText: "Offline cache", headers: {}, config, offline: true, cachedAt: entry.at };
    },
    put(response, token) {
      if (!token || !eligible(response.config) || response.status !== 200) return;
      let cache = read();
      if (cache?.session !== token) cache = { session: token, entries: {} };
      cache.entries[key(response.config)] = { at: Date.now(), data: response.data };
      const keys = Object.keys(cache.entries).sort((a, b) => cache.entries[a].at - cache.entries[b].at);
      try {
        while (keys.length > 100 || JSON.stringify(cache).length > MAX_BYTES) delete cache.entries[keys.shift()];
        storage.setItem(KEY, JSON.stringify(cache));
      } catch { /* quota/private browsing: UI still works without persistent reads */ }
    },
  };
}
