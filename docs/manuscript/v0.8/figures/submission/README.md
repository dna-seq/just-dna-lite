# Figures for submission

One file per main-text figure of `paper1-just-dna-lite.md`, copied from the files the manuscript embeds by
`scripts/manuscript_export_figures.py`; rerun it after any figure changes, and do not edit these copies.
A PNG has the pixels of its source, with the resolution at its print width written into the file.

| Figure | Files | Pixels (PNG) | Print size | dpi at that width | Source in `v0.8/` | Title |
|---|---|---|---|---|---|---|
| 1 | Figure_1.png | 3154 × 3919 | 178 × 221 mm | 450 | `figures/figure-1-cohort-interface.png` | The cohort interface and a comparison report. |
| 2 | Figure_2.png, Figure_2.svg, Figure_2.pdf | 4205 × 3833 | 178 × 162 mm | 600 | `figures/figure-system-overview.png` | How the components of Just-DNA-Lite work together. |
| 3 | Figure_3.png, Figure_3.svg | 2971 × 908 | 178 × 54 mm | 424 | `figures/figure-module-lifecycle.png` | The life of an annotation module. |
| 4 | Figure_4.png, Figure_4.svg | 2007 × 2078 | 85 × 88 mm | 600 | `figures/figure-2-worked-annotation.png` | A genotype linked to its annotation and sources. |
| 5 | Figure_5.png | 1990 × 2351 | 178 × 210 mm | 284 | `figures/figure-3-prs-ldl-trait-view.png` | Polygenic scores for one trait in the current web interface. |

Figure 5 is below 300 dpi at 178 mm; it reaches 300 dpi at 168 mm wide.

How each source is made: `../README.md`.
