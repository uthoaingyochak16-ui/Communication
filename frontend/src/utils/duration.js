/** Real time from seconds: "2ঘ 15মি", "45মি 10সে", "30সে" (— for none). */
export function formatSeconds(seconds) {
  const total = Math.max(0, Math.round(Number(seconds) || 0));
  if (!total) return "—";
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  if (h) return `${h}ঘ ${m}মি`;
  if (m) return s ? `${m}মি ${s}সে` : `${m}মি`;
  return `${s}সে`;
}
