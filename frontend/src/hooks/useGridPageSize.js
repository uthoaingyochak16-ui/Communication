import { useEffect, useRef, useState } from "react";

const FALLBACK_PAGE_SIZE = 30;
const ROWS_PER_PAGE = 5;

export default function useGridPageSize(enabled, maxItems = 200) {
  const gridRef = useRef(null);
  const [pageSize, setPageSize] = useState(FALLBACK_PAGE_SIZE);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const grid = gridRef.current;
    if (!enabled || !grid) return undefined;

    const measure = () => {
      const columns = Math.max(1, getComputedStyle(grid).gridTemplateColumns.trim().split(/\s+/).length);
      const nextSize = Math.min(maxItems, columns * ROWS_PER_PAGE);
      setPageSize((current) => current === nextSize ? current : nextSize);
      setReady(true);
    };

    measure();
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(measure);
    observer?.observe(grid);
    Array.from(grid.children).forEach((card) => observer?.observe(card));
    window.addEventListener("resize", measure);
    window.addEventListener("orientationchange", measure);
    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", measure);
      window.removeEventListener("orientationchange", measure);
    };
  }, [enabled, maxItems]);

  return { gridRef, pageSize, ready };
}
