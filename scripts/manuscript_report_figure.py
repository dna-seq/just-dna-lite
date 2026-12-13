"""Render the manuscript's worked annotation (Figure 4) from its recorded report extract.

The drawing is sized for one journal column: an 85 mm canvas with text of 6.5 to 9 pt, so it
is printed at its own size and not scaled. It has no title and no conclusion text: the caption
carries the first and Figure 1b shows the second.

    uv run python scripts/manuscript_report_figure.py
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

COLUMN_MM = 85.0
HEIGHT_MM = 88.0
PNG_DPI = 600
INK, MUTED, ACCENT = "#183342", "#526574", "#137b82"
# Short names for the six study rows, keyed by what the extract records for each.
STUDY_LABELS = {
    ("30642433", "parental_lifespan_cox"): "UK Biobank and LifeGen",
    ("30729179", "healthspan_cox"): "UK Biobank",
    ("31413261", "percentile_case_control_p90"): "Longevity meta-analysis, 90th pct.",
    ("31413261", "percentile_case_control_p99"): "Longevity meta-analysis, 99th pct.",
    ("31484785", "parental_lifespan_linear"): "AncestryDNA customers' parents",
    ("32678081", "multivariate_healthspan_lifespan"): "Three studies pooled",
}


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    manuscript = root / "docs" / "manuscript" / "v0.7"
    evidence = json.loads(
        (manuscript / "supplementary" / "S13_worked_report_row.json").read_text()
    )
    row = evidence["row"]
    figure, axes = plt.subplots(figsize=(COLUMN_MM / 25.4, HEIGHT_MM / 25.4))
    figure.patch.set_facecolor("white")
    axes.set(xlim=(0, 1), ylim=(0, 1))
    axes.axis("off")

    def panel(x: float, y: float, width: float, height: float) -> None:
        axes.add_patch(FancyBboxPatch(
            (x, y), width, height, boxstyle="round,pad=0.0,rounding_size=0.015",
            facecolor="#f4f8fa", edgecolor="#cdd9df", linewidth=0.8,
        ))

    def arrow(start: tuple[float, float], end: tuple[float, float]) -> None:
        axes.add_patch(FancyArrowPatch(start, end, arrowstyle="-|>", mutation_scale=9,
                                       color=ACCENT, linewidth=1.1, shrinkA=0, shrinkB=0))

    # Called genotype, top left.
    panel(0.01, 0.60, 0.44, 0.39)
    axes.text(0.035, 0.945, "CALLED GENOTYPE", fontsize=6.5, weight="bold", color=ACCENT)
    axes.text(0.035, 0.865, row["rsid"], fontsize=9, weight="bold", color=INK)
    axes.text(0.035, 0.81, row["result_label"].split(",")[0], fontsize=7, color=INK)
    axes.text(0.035, 0.725, f"{row['genotype']}  ·  {row['genotype_evidence']}", fontsize=10, color=INK)
    axes.text(0.035, 0.625, f"Anton Kulaga's public\ngenome, {row['genome_build']}", fontsize=6.5,
              color=MUTED, linespacing=1.35)

    # Report annotation, top right.
    panel(0.52, 0.60, 0.47, 0.39)
    axes.text(0.545, 0.945, "REPORT ANNOTATION", fontsize=6.5, weight="bold", color=ACCENT)
    axes.text(0.545, 0.875, "Category: general ageing", fontsize=7, color=INK)
    axes.text(0.545, 0.82, f"Direction: {row['displayed_direction']}", fontsize=7, color=INK)
    axes.text(0.545, 0.765, f"Evidence tier: {row['tier']} (no weight)", fontsize=7, color=INK)
    axes.text(0.545, 0.625, "A tier grades the evidence;\nit is not an effect size\nor a prediction.",
              fontsize=6.5, color=MUTED, linespacing=1.35)
    arrow((0.455, 0.795), (0.515, 0.795))

    # Linked study records, across the bottom.
    panel(0.01, 0.01, 0.98, 0.52)
    arrow((0.23, 0.595), (0.23, 0.535))
    axes.text(0.035, 0.485, "LINKED STUDY RECORDS", fontsize=6.5, weight="bold", color=ACCENT)
    axes.text(0.035, 0.425, "Recorded population or sample", fontsize=6.5, color=MUTED)
    axes.text(0.86, 0.425, "PubMed ID", fontsize=6.5, color=MUTED, ha="center")
    for index, study in enumerate(evidence["studies"]):
        y = 0.36 - index * 0.062
        axes.text(0.035, y, STUDY_LABELS[(study["pmid"], study["study_design"])], fontsize=7, color=INK)
        axes.text(0.86, y, study["pmid"], fontsize=7, color=ACCENT, ha="center")
        if index:
            axes.plot([0.035, 0.965], [y + 0.043, y + 0.043], color="#dce5e9", linewidth=0.5)
    figure.subplots_adjust(left=0, right=1, top=1, bottom=0)
    destination = manuscript / "figures"
    destination.mkdir(parents=True, exist_ok=True)
    for extension in ("png", "svg"):
        figure.savefig(destination / f"figure-2-worked-annotation.{extension}",
                       dpi=PNG_DPI, facecolor="white")
    plt.close(figure)


if __name__ == "__main__":
    main()
