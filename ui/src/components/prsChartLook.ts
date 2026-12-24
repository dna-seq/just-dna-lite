import type { VegaLiteSpec } from "../api/client";

/** The look the report gives just-prs's distribution chart (`annotation/score_chart.py`: `_uncut_legends`,
 * `_percentile_labels_on_top`, `live_spec`, and `phone_spec` on a phone), so the app's chart reads as the report's:
 * every legend label whole, the reference percentiles' labels ("5th", "50th") at the plot's top edge where a person's
 * label cannot write over them, the width the container's; on a phone the legend under the plot and smaller type. */
export function reportLook(spec: VegaLiteSpec, phone: boolean): VegaLiteSpec {
  const look = structuredClone(spec) as Record<string, unknown>;
  walk(look, (node) => {
    const legend = node.legend;
    if (legend && typeof legend === "object") (legend as Record<string, unknown>).labelLimit = 0;
    const mark = node.mark, encoding = node.encoding;
    if (mark && typeof mark === "object" && (mark as Record<string, unknown>).type === "text"
        && encoding && typeof encoding === "object" && !("y" in (encoding as object))) {
      (encoding as Record<string, unknown>).y = { value: 0 };
      Object.assign(mark as object, { dy: 2, baseline: "top", ...(phone ? { fontSize: 10 } : {}) });
    }
  });
  look.width = "container";
  look.autosize = { type: "fit-x", contains: "padding" };
  if (phone) {
    const config = ((look.config ??= {}) as Record<string, Record<string, unknown>>);
    config.legend = { ...(config.legend ?? {}), orient: "bottom", direction: "vertical" };
    config.axis = { ...(config.axis ?? {}), labelFontSize: 11, titleFontSize: 11 };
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
