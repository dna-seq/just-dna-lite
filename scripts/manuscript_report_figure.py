"""Render the manuscript's worked annotation from its recorded report extract."""

from __future__ import annotations

import json
import textwrap
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    manuscript = root / "docs" / "manuscript" / "v0.7"
    evidence = json.loads(
        (manuscript / "supplementary" / "S13_worked_report_row.json").read_text()
    )
    row = evidence["row"]
    figure, axes = plt.subplots(figsize=(8.6, 6.4))
    figure.patch.set_facecolor("white")
    axes.set(xlim=(0, 1), ylim=(0, 1))
    axes.axis("off")
    ink, muted, accent = "#183342", "#526574", "#137b82"
    axes.text(0.025, 0.97, "From a called genotype to its source studies",
              fontsize=16, weight="bold", color=ink, va="top")
    axes.text(0.025, 0.905, "Fields extracted from an existing Longevity Variants report",
              fontsize=11, color=muted)

    def panel(x: float, y: float, width: float, height: float) -> None:
        axes.add_patch(FancyBboxPatch(
            (x, y), width, height, boxstyle="round,pad=0.014,rounding_size=0.008",
            facecolor="#f4f8fa", edgecolor="#cdd9df", linewidth=1,
        ))

    panel(0.025, 0.54, 0.35, 0.30)
    axes.text(0.045, 0.795, "CALLED GENOTYPE", fontsize=10, weight="bold", color=accent)
    axes.text(0.045, 0.72, f"{row['rsid']}   ({row['result_label'].split(',')[0]})", fontsize=13, weight="bold", color=ink)
    axes.text(0.045, 0.64, f"{row['genotype']}   ·   {row['genotype_evidence']}", fontsize=20, color=ink)
    axes.text(0.045, 0.575, "Anton Kulaga's public genome\nGRCh38", fontsize=10.5, color=muted)

    panel(0.025, 0.11, 0.35, 0.355)
    axes.text(0.045, 0.42, "REPORT ANNOTATION", fontsize=10, weight="bold", color=accent)
    axes.text(0.045, 0.36, "Category: general ageing", fontsize=12, color=ink)
    axes.text(0.045, 0.30, f"Displayed direction: {row['displayed_direction']}", fontsize=12, color=ink)
    axes.text(0.045, 0.24, f"Evidence tier: {row['tier']} (no weight)", fontsize=12, color=ink)
    axes.text(0.045, 0.17, "A tier grades the evidence; it is not\nan effect size or a prediction.",
              fontsize=10.5, color=muted, linespacing=1.45)
    axes.add_patch(FancyArrowPatch((0.20, 0.53), (0.20, 0.48), arrowstyle="-|>",
                                  mutation_scale=17, color=accent, linewidth=1.5))
    axes.add_patch(FancyArrowPatch((0.39, 0.64), (0.44, 0.64), arrowstyle="-|>",
                                  mutation_scale=17, color=accent, linewidth=1.5))

    panel(0.465, 0.11, 0.51, 0.73)
    axes.text(0.485, 0.795, "LINKED STUDY RECORDS", fontsize=10, weight="bold", color=accent)
    axes.text(0.485, 0.73, "Recorded population or sample", fontsize=10.5, color=muted)
    axes.text(0.90, 0.73, "PubMed ID", fontsize=10.5, color=muted, ha="center")
    labels = {
        ("30642433", "parental_lifespan_cox"): "UK Biobank and LifeGen",
        ("30729179", "healthspan_cox"): "UK Biobank",
        ("31413261", "percentile_case_control_p90"): "Longevity meta-analysis, 90th pct.",
        ("31413261", "percentile_case_control_p99"): "Longevity meta-analysis, 99th pct.",
        ("31484785", "parental_lifespan_linear"): "AncestryDNA customers' parents",
        ("32678081", "multivariate_healthspan_lifespan"): "Three studies pooled",
    }
    for index, study in enumerate(evidence["studies"]):
        y = 0.67 - index * 0.058
        axes.text(0.485, y, labels[(study["pmid"], study["study_design"])], fontsize=11, color=ink)
        axes.text(0.90, y, study["pmid"], fontsize=11, color=accent, ha="center")
        axes.plot([0.485, 0.955], [y - 0.021, y - 0.021], color="#dce5e9", linewidth=0.7)
    axes.text(0.485, 0.305, "Start of the module's conclusion for this genotype", fontsize=10.5, color=muted)
    conclusion = ". ".join(row["conclusion"].split(". ")[:2]) + "."
    axes.text(0.485, 0.26, textwrap.fill(conclusion, width=50), fontsize=9.5,
              color=ink, va="top", linespacing=1.5)
    axes.text(0.025, 0.035, "Recorded report content; extracted fields and provenance: Supplementary S13.",
              fontsize=9, color=muted)
    figure.subplots_adjust(left=0.015, right=0.995, top=0.99, bottom=0.01)
    destination = manuscript / "figures"
    destination.mkdir(parents=True, exist_ok=True)
    for extension in ("png", "svg"):
        figure.savefig(destination / f"figure-2-worked-annotation.{extension}",
                       dpi=220, facecolor="white")
    plt.close(figure)


if __name__ == "__main__":
    main()
