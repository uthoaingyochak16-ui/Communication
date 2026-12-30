import { useEffect, useState } from "react";

/** Value that only settles `delay` ms after the user stops typing. */
export default function useDebounced(value, delay = 350) {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), delay);
    return () => clearTimeout(t);
  }, [value, delay]);
  return v;
}
