import type { VegaLiteSpec } from "../api/client";

/** just-prs's titles in words a reader knows, as the report has them (`score_chart._PLAIN_TITLES`). */
const PLAIN: Record<string, string> = {
  "Density": "How common a score is",
  "Population": "Reference group",
  "Sample": "Person",
  "PGS ID": "Score",
  "Variants": "Positions in the score",
  "AUROC": "Published test (AUROC: 0.5 is chance, 1 is perfect)",
  "Z-score": "Distance from the average",
};
/** The axis title, on two lines since one line was cut beside the legend (the phone picture's, `_PHONE_TITLES`). */
const Z_TITLE = "Z-Score (each model independently normalized)";
const Z_WORDS = ["Distance from the group's average", "(0 is average; most people: -2 to 2)"];

/** The look the report gives just-prs's distribution chart (`annotation/score_chart.py`: `_uncut_legends`,
 * `_percentile_labels_on_top`, `live_spec`, and `phone_spec` on a phone), so the app's chart reads as the report's:
 * every legend label whole, the reference percentiles' labels ("5th", "50th") at the plot's top edge where a person's
 * label cannot write over them, no title, the width the container's; on a phone the legend under the plot and smaller type. */
export function reportLook(spec: VegaLiteSpec, phone: boolean): VegaLiteSpec {
  const look = structuredClone(spec) as Record<string, unknown>;
  // The open row names the trait. just-prs's own title lists every reported trait, and one wider than the chart left
  // "fit-x" no room for the plot: 106 LDL scores drew a single line.
  delete look.title;
  walk(look, (node) => {
    if (typeof node.mark === "undefined" && Array.isArray(node.layer)) delete node.title;
    if (node.title === Z_TITLE) node.title = Z_WORDS;
    else if (typeof node.title === "string" && node.title in PLAIN) node.title = PLAIN[node.title];
    const legend = node.legend;
    if (legend && typeof legend === "object") (legend as Record<string, unknown>).labelLimit = 0;
    const mark = node.mark, encoding = node.encoding;
    if (mark && typeof mark === "object" && (mark as Record<string, unknown>).type === "text"
        && encoding && typeof encoding === "object" && !("y" in (encoding as object))) {
      (encoding as Record<string, unknown>).y = { value: 0 };
      Object.assign(mark as object, { dy: 2, baseline: "top", ...(phone ? { fontSize: 10 } : {}) });
    } else if (phone && mark && typeof mark === "object" && (mark as Record<string, unknown>).type === "text") {
      (mark as Record<string, unknown>).fontSize = 9;
    }
  });
  look.width = "container";
  look.autosize = { type: "fit-x", contains: "padding" };
  if (phone) {
    const config = ((look.config ??= {}) as Record<string, Record<string, unknown>>);
    config.legend = { ...(config.legend ?? {}), orient: "bottom", direction: "vertical", layout: { bottom: { direction: "vertical", anchor: "start" } } };
    config.axis = { ...(config.axis ?? {}), labelFontSize: 11, titleFontSize: 9 };
    look.padding = { left: 5, top: 5, right: 10, bottom: 5 };
  }
  return look as VegaLiteSpec;
}

function walk(node: unknown, visit: (node: Record<string, unknown>) => void): void {
  if (Array.isArray(node)) { for (const item of node) walk(item, visit); return; }
  if (node && typeof node === "object") {
    visit(node as Record<string, unknown>);
    for (const value of Object.values(node)) walk(value, visit);
  }
}
