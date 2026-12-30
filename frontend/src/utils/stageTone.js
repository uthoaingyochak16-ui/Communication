/**
 * Row colour for a guest's stage, from bad to good:
 *   Dropped → deep red · early stages → lighter and lighter red →
 *   middle → pale yellow · later stages → green · last (Organier) → deepest green.
 *
 * The order is the stage list's own order (Settings → অতিথির স্টেজ), so moving a
 * stage there moves its colour too. "Dropped" is always the red end; stages that
 * are not a step on the way (Foreigner) and "no stage" get no colour.
 */
const OFF_SCALE = new Set(["Foreigner"]);

export function stageTone(stage, stages, dropStage = "Dropped") {
  if (!stage) return null;
  if (stage === dropStage) return { background: "hsl(0 82% 80%)", borderLeft: "5px solid hsl(0 75% 42%)" };
  const scale = stages.filter((s) => s !== dropStage && !OFF_SCALE.has(s));
  const i = scale.indexOf(stage);
  if (i < 0) return null;
  const t = scale.length > 1 ? i / (scale.length - 1) : 1; // 0 = earliest, 1 = best
  const hue = 8 + t * 124; // red → yellow → green
  const light = 88 - 8 * Math.abs(2 * t - 1); // a little paler in the middle, deeper at both ends
  return {
    background: `hsl(${hue.toFixed(0)} 72% ${light.toFixed(1)}%)`,
    borderLeft: `5px solid hsl(${hue.toFixed(0)} 70% 38%)`,
  };
}

const STAGE_TEXT_COLORS = {
  Interested: "#0369A1",
  Dropped: "#BE123C",
  Counselling: "#B45309",
  Associate: "#6D28D9",
  "Course Acc": "#4338CA",
  "Potential Batch": "#0F766E",
  QG: "#047857",
  Quantier: "#15803D",
  QPM: "#A21CAF",
  Ardentiar: "#C2410C",
  Organier: "#0E7490",
  Foreigner: "#4D7C0F",
};

const EXTRA_STAGE_COLORS = [
  "#1D4ED8", "#7E22CE", "#0F766E", "#B45309", "#BE123C", "#0369A1",
  "#A21CAF", "#15803D", "#C2410C", "#4338CA", "#047857", "#0E7490",
];

/** Give every configured stage its own readable label colour — for a `qf-tone qf-tone-chip` element (index.css). */
export function stageTextTone(stage, stages, dropStage = "Dropped") {
  if (!stage) return null;
  let color;
  if (stage === dropStage) color = STAGE_TEXT_COLORS.Dropped;
  else if (STAGE_TEXT_COLORS[stage]) color = STAGE_TEXT_COLORS[stage];
  else {
    const i = stages.indexOf(stage);
    color = EXTRA_STAGE_COLORS[(i < 0 ? 0 : i) % EXTRA_STAGE_COLORS.length];
  }
  return {
    "--tone": color,
    "--tone-bg": `${color}14`,
    "--tone-line": `${color}40`,
  };
}
