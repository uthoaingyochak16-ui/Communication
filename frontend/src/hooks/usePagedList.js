import { useCallback, useEffect, useRef, useState } from "react";

/**
 * Part-by-part loading for lists that can hold millions/billions of rows.
 *
 * Only ONE page (e.g. 50 rows) is ever fetched and rendered at a time. The
 * server returns a keyset cursor for the next page (X-Next-Cursor); "Next"
 * replaces the rows on screen with that page, "Prev" goes back. The next page
 * is prefetched in the background so moving forward feels instant, and
 * visited pages are kept in a small cache (max 10).
 *
 *   const list = usePagedList((cursor) => listCustomers({ q, cursor, limit: 50 }), [q]);
 *   list.rows · list.total · list.capped · list.next() · list.prev() · list.reload()
 */
const MAX_CACHED_PAGES = 10;
const MAX_SAVED_PAGES = 50;

function savedStackKey(persistKey) {
  return persistKey ? `qf:pager:${persistKey}` : "";
}

function readSavedStack(persistKey) {
  if (!persistKey) return [""];
  try {
    const value = JSON.parse(localStorage.getItem(savedStackKey(persistKey)) || "null");
    if (!Array.isArray(value) || value[0] !== "" || !value.every((item) => typeof item === "string")) return [""];
    return value.slice(-MAX_SAVED_PAGES).map((item, index) => (index === 0 ? "" : item));
  } catch {
    return [""];
  }
}

function saveStack(persistKey, stack) {
  if (!persistKey) return;
  try { localStorage.setItem(savedStackKey(persistKey), JSON.stringify(stack.slice(-MAX_SAVED_PAGES))); } catch { /* storage blocked */ }
}

export function parsePage(res) {
  return parse(res);
}

function parse(res) {
  const h = res.headers || {};
  const get = (k) => (typeof h.get === "function" ? h.get(k) : h[k] ?? h[k.toLowerCase()]);
  return {
    rows: Array.isArray(res.data) ? res.data : res.data?.rows || [],
    next: get("x-next-cursor") || res.data?.next_cursor || null,
    total: Number(get("x-total-count") ?? res.data?.total ?? NaN),
    capped: get("x-total-capped") === "1" || Boolean(res.data?.total_capped),
    estimated: get("x-total-estimated") === "1",
    data: res.data,
  };
}

export default function usePagedList(fetchPage, deps = [], {
  enabled = true,
  persistKey = "",
  initialPageSize = 0,
  pageSize = 0,
} = {}) {
  const [stack, setStack] = useState(() => readSavedStack(persistKey)); // cursors of visited pages
  const [pages, setPages] = useState(() => new Map());
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [meta, setMeta] = useState({ total: null, capped: false, estimated: false }); // from page 1
  const fetchRef = useRef(fetchPage);
  const generation = useRef(0);
  const inflight = useRef(new Map());
  fetchRef.current = fetchPage;

  const load = useCallback((cursor, gen, { silent = false, requestLimit = 0 } = {}) => {
    const key = `${gen}|${cursor}|${requestLimit || "default"}`;
    if (inflight.current.has(key)) return inflight.current.get(key);
    if (!silent) setLoading(true);
    const p = fetchRef.current(cursor || undefined, requestLimit ? { limit: requestLimit } : {})
      .then((res) => {
        if (gen !== generation.current) return null;
        const page = parse(res);
        if (!cursor && Number.isFinite(page.total)) setMeta({ total: page.total, capped: page.capped, estimated: page.estimated });
        setPages((old) => {
          const m = new Map(old);
          m.set(cursor, page);
          while (m.size > MAX_CACHED_PAGES) m.delete(m.keys().next().value);
          return m;
        });
        if (!silent) setError("");
        return page;
      })
      .catch((err) => {
        if (!silent && gen === generation.current) setError(err.response?.data?.detail || err.message || "লোড করা যায়নি");
        if (err.response?.status === 401) throw err;
        return null;
      })
      .finally(() => {
        inflight.current.delete(key);
        if (!silent && gen === generation.current) setLoading(false);
      });
    inflight.current.set(key, p);
    return p;
  }, []);

  // filters changed → start again at page 1
  useEffect(() => {
    if (!enabled) return;
    const restoredStack = readSavedStack(persistKey);
    const restoredCursor = restoredStack[restoredStack.length - 1] || "";
    generation.current += 1;
    inflight.current.clear();
    setPages(new Map());
    setStack(restoredStack);
    setMeta({ total: null, capped: false, estimated: false });
    const gen = generation.current;
    const quickFirstPage = !restoredCursor && initialPageSize > 0 && pageSize > initialPageSize;
    // reopened on a later page: the total only comes with page 1, so fetch that
    // in the background too (it is cached for "first" / "prev" as well)
    if (restoredCursor) load("", gen, { silent: true });
    load(restoredCursor, gen, quickFirstPage ? { requestLimit: initialPageSize } : {})
      .then((page) => {
        // Paint a small useful batch first, then replace it with the complete
        // first page in the background. No full-page spinner is shown meanwhile.
        if (page && quickFirstPage && gen === generation.current) {
          load("", gen, { silent: true, requestLimit: pageSize });
        }
      });
  }, [enabled, persistKey, initialPageSize, pageSize, ...deps]); // eslint-disable-line react-hooks/exhaustive-deps

  const cursor = stack[stack.length - 1];
  const current = pages.get(cursor);

  // prefetch the following page in the background
  useEffect(() => {
    if (current?.next && !pages.has(current.next)) load(current.next, generation.current, { silent: true });
  }, [current, pages, load]);

  const next = useCallback(() => {
    if (!current?.next) return;
    const c = current.next;
    setStack((s) => {
      const nextStack = [...s, c];
      saveStack(persistKey, nextStack);
      return nextStack;
    });
    if (!pages.has(c)) load(c, generation.current);
  }, [current, pages, load, persistKey]);

  const prev = useCallback(() => {
    if (stack.length <= 1) return;
    const nextStack = stack.slice(0, -1);
    const target = nextStack[nextStack.length - 1] || "";
    saveStack(persistKey, nextStack);
    setStack(nextStack);
    if (!pages.has(target)) load(target, generation.current);
  }, [stack, pages, load, persistKey]);
  const first = useCallback(() => {
    saveStack(persistKey, [""]);
    setStack([""]);
    if (!pages.has("")) load("", generation.current);
  }, [pages, load, persistKey]);

  const refreshFirst = useCallback(() => {
    const gen = generation.current + 1;
    generation.current = gen;
    inflight.current.clear();
    saveStack(persistKey, [""]);
    setStack([""]);
    setPages((old) => old.has("") ? new Map([["", old.get("")]]) : new Map());
    return load("", gen);
  }, [load, persistKey]);

  const reload = useCallback(() => {
    const gen = generation.current;
    setPages((old) => {
      const m = new Map(old);
      [...m.keys()].forEach((k) => k !== cursor && m.delete(k));
      return m;
    });
    return load(cursor, gen, { silent: Boolean(current) });
  }, [cursor, current, load]);

  /** Optimistic local edit of the rows on screen: updateRows(rows => rows.map(...)) */
  const updateRows = useCallback((fn) => {
    setPages((old) => {
      const page = old.get(cursor);
      if (!page) return old;
      const m = new Map(old);
      m.set(cursor, { ...page, rows: fn(page.rows) });
      return m;
    });
  }, [cursor]);

  const pageIndex = stack.length - 1;
  const rows = current?.rows || [];
  return {
    rows,
    data: current?.data,
    hasLoaded: Boolean(current),
    loading: loading && !current,
    refreshing: loading,
    error,
    total: Number.isFinite(current?.total) ? current.total : meta.total,
    capped: Number.isFinite(current?.total) ? Boolean(current?.capped) : meta.capped,
    estimated: Number.isFinite(current?.total) ? Boolean(current?.estimated) : meta.estimated,
    pageIndex,
    hasNext: Boolean(current?.next),
    hasPrev: pageIndex > 0,
    next,
    prev,
    first,
    refreshFirst,
    reload,
    updateRows,
  };
}
