# Manuscript figures

The master embeds these files; keep standalone copies for submission. Figure 4 is a reconstruction of selected fields from an actual report, not an interface screenshot. Its source extract is `../supplementary/S13_worked_report_row.json`; regenerate it with `uv run python scripts/manuscript_report_figure.py` from the repository root.

| Figure | File | Source | Status |
|---|---|---|---|
| 1 | figure-1-catalog-and-report.png | (a) captured at https://lite.just-dna.life/ on 2026-10-26; (b) captured on 2026-12-13 from a local report (see below) | (a) Module Catalog with Longevity Map 1.2.0 selected; (b) Longevity Variants section of `longevity_variants_20261213_005008.html` (Longevity Map 2.1.0) for Anton Kulaga's public genome, rs2802292 row expanded |
| 4 | figure-2-worked-annotation.png and .svg | S13 report extract (Longevity Map 2.1.0 report of 2026-12-13) | Called genotype at rs2802292, recorded annotation (general ageing, Neutral, tier B) and six study rows |
| 3 | figure-3-prs-ldl-trait-view.png | Captured at https://lite.just-dna.life/ on 2026-10-26 (see below) | PRS trait report for LDL cholesterol on Anton Kulaga's public genome |
| S1 | figure-2-module-domains.jpg | images/longevity_risks.jpg | Historical Generation I overview, retained in Supplementary S1 |

The author's separate PRS reports summarize a computational run of approximately 4,000 scores followed by selection and summary of interesting findings. They are not evidence that PRS calculation was manual. Their provenance is described in Supplementary S13; they do not supply the model-level metadata needed to reproduce every percentile.

## How Figures 1 and 3 were captured

Both are screenshots of the public demonstration, taken on 26 October 2026 with Playwright driving Google
Chrome at a device scale factor of 2, so the PNGs are twice the CSS pixel size. Nothing outside the public
genomes is in either figure: the sample list in the left panel, which on that day also held four other uploaded files, is
cropped out. v0.5's Figure 1 (`../../v0.5/figures/figure-1-annotation-interface.jpg`) showed
other people's sample names and is not used again.

- **Figure 1a**: `/registry` at a 1440 × 900 viewport; Details opened on Longevity Map, the card grid scrolled
  to the Lactose Tolerance row; cropped to the page header, the selected-module panel and the first card row.
  No module was installed.
- **Figure 1b** (retaken 2026-12-13): the stored report
  `data/output/users/release-check/antonkulaga/reports/longevity_variants_20261213_005008.html` (SHA-256 in
  `../supplementary/S13_worked_report_row.json`), opened as a local file in Playwright's headless Chromium
  shell at a 1200-pixel-wide viewport and device scale factor 2, the rs2802292 row opened with its `+` control
  and the floating back-to-top button hidden. Three clips (the section's kicker, title, intro and summary
  cards; the heading and header of the general-ageing table; the open row down to the end of its first linked
  study) are stacked under the old panel a and its "b" label, which were kept from the capture of 26 October.
  The headless shell has no web fonts, so the text is set in the machine's fallback fonts. Until then panel b
  showed `/api/report/anonymous/antonkulaga/report_20260927_120929.html` of the public demonstration
  (Longevity Map 1.2.0), captured on 26 October 2026.
- **Figure 5**: the Polygenic Risk Scores tab for Anton Kulaga's public genome, trait "low density lipoprotein
  cholesterol measurement" found with the trait search, selected with *Select Filtered* and computed with
  *Compute PRS for Selected Traits* (DuckDB engine, harmonized scores included, absent-locus recovery off);
  the result row then selected in *PRS Results*. The demo scored all 101 models in the background (about an
  hour, 15:00 to 15:39 UTC). The report card renders in an iframe; the clip is that card down to the start of
  its "How to read Quality" note.

The panels were assembled with Pillow (labels in DejaVu Sans Bold); the capture and assembly scripts are not
kept in the repository.
