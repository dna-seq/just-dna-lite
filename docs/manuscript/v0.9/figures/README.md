# Manuscript figures

The master embeds these files. Standalone copies for submission (`Figure_1.png` to `Figure_5.png`, with the SVG where one exists) are in `submission/`, written by `uv run --script scripts/manuscript_export_figures.py`; rerun it after any figure changes. Figure 4 is a reconstruction of selected fields from an actual report, not an interface screenshot. Its source extract is `../supplementary/S13_worked_report_row.json`; regenerate it with `uv run python scripts/manuscript_report_figure.py` from the repository root. It is drawn for one column: an 85 by 88 mm canvas with 6.5 to 10 pt text (2,007 by 2,078 pixels, 600 dpi), with no title and no conclusion text.

| Figure | File | Source | Status |
|---|---|---|---|
| 1 | figure-1-cohort-interface.png | Drawn by `scripts/manuscript_ui_figures.py` from the running app at a17bd9b2 (version 0.3.28) on 2026-12-28; see `figure-1-cohort-interface.capture.json` | (a) the cohort Anton & Livia on About cohort; (b) two rows (both LPA) of the Coronary Artery Disease table of their comparison report. Numbered marks and panel titles added by the script |
| 2 | figure-system-overview.svg, .png and .pdf | Drawn by `uv run --script scripts/manuscript_system_figure.py` from the code and package metadata at c1809b6 | How the components work together: making a module, reading a genome, starting a run. 178 by 162 mm, text 6.5 pt or larger, set as outlines. Redrawn 2026-12-25; the Graphviz source it replaces is in the history |
| 3 | figure-3-report-opening.png | Photographed by `report_capture.py` (in this folder) from the single report of 2026-12-29 on Anton Kulaga's public genome; see its `.capture.json` | The top of a report: tabs and the Overview's first block. 1,300 CSS px wide, 199 mm tall at 178 mm. Replaced the module-lifecycle drawing on 2026-12-30 (Anton, Zulip 656731285) |
| 4 | figure-4-report-row.png | The same script and report; see its `.capture.json` | The opened rs2802292 row of Longevity genetics 3.1.0, cut after the second study. 192 mm tall at 178 mm. Replaced the redrawn diagram on 2026-12-30 |
| S6 | figure-module-lifecycle.png, .svg and .dot | Graphviz, drawn from the text | Life of a module; Figure 3 until 2026-12-30, now in Supplementary S22 |
| retired | figure-2-worked-annotation.png and .svg | `scripts/manuscript_report_figure.py`, from the S13 report extract | The redrawn diagram that was Figure 4 until 2026-12-30; kept for Supplementary S13's pointer |
| 5 | figure-5-ldl-scores.png | Drawn by `scripts/manuscript_ui_figures.py` from the running app at a17bd9b2 on 2026-12-28; see `figure-5-ldl-scores.capture.json`; percentiles in `../../benchmarks/2026-12-28/figure-5-ldl-percentiles.json` | The cohort's Polygenic scores tab on LDL cholesterol: 106 models for each of the two public genomes, default path. The capture script needed one more click (the filtered trait row now stays closed) |
| 6 | figure-6-ages-and-risks.png | Photographed by `ages_capture.py` (in this folder) from the report-ui-builder comparison report of 2026-12-29 (report code 0f0d726b); see `figure-6-ages-and-risks.capture.json` | The Ages and risks tab, group Ages from England, its first 13 of 26 conditions, both public genomes; split on 2026-12-30 because the whole group was 362 mm tall at page width. 1,118 CSS px wide, 182 mm tall at 178 mm; 13.6 px text prints at about 6 pt. The rest of the table is `figure-s-ages-england-later.png` and `figure-s-ages-other-sources.png` (Supplementary Figure S4, two pictures). Submission copy `submission/Figure_6.png` |
| retired | figure-3-prs-ldl-trait-view.png | Captured at https://lite.just-dna.life/ on 2026-10-26 (see below) | Figure 5 until 2026-12-25 (the earlier interface's trait report, one genome). The section "How Figure 5 was captured" below describes this retired picture |
| S1 | figure-2-module-domains.jpg | images/longevity_risks.jpg | Historical Generation I overview, retained in Supplementary S1 |
| S2 | figure-s-module-catalog.png | Drawn by `scripts/manuscript_ui_figures.py` from the running app on 2026-12-28; see the capture record | The Module Catalog, 39 modules in the public registry on 2026-12-28 |
| S3 | figure-s-ancestry.png and figure-s-ancestry-mixtures.png | Drawn on 2026-12-28 from the running app at a17bd9b2 by `scripts/manuscript_ui_figures.py` as changed that day (two clips of one page, new marks; on main since 107b389b); see the two capture records | The Ancestry tab for the two public genomes, six models: upper picture the European group, the continental group and the 68 populations; lower picture the gnomAD mixture, the ancient sources and the Neanderthal share. The European and ancient model files were not published; the machine held copies |
| retired | figure-1-catalog-and-report.png | (a) captured at https://lite.just-dna.life/registry/ on 2026-12-13; (b) captured on 2026-12-13 from a local report (see below); `scripts/manuscript_figure1.py` | Figure 1 until 2026-12-25; kept for Supplementary S13. The section "How Figure 1 is captured" below describes this retired picture |

The author's separate PRS reports summarize a computational run of approximately 4,000 scores followed by selection and summary of interesting findings. They are not evidence that PRS calculation was manual. Their provenance is described in Supplementary S13; they do not supply the model-level metadata needed to reproduce every percentile.

## How Figure 1 is captured

`nice -n 15 uv run --script scripts/manuscript_figure1.py` from the repository root captures both panels and
writes the figure and `figure-1-catalog-and-report.capture.json`, the record of what the pages showed (texts,
versions, viewports, text sizes, the report's SHA-256, the time). It drives Playwright 1.66.0's headless Chromium
shell (`uv run --with playwright==1.66.0 playwright install chromium-headless-shell` once) and takes the proxy
from `https_proxy`. The figure of 13 December 2026 is 3,230 by 3,654 pixels: 178 by 201 mm at 461 dpi.

- **Figure 1a**: https://lite.just-dna.life/registry/ on 13 December 2026, at an 860-pixel-wide viewport and a
  device scale factor of 3.63 (so that both panels have the same pixel width). The catalog held 24 modules;
  the script types "Longevity" into its search, presses Search, opens Details on the one card left (Longevity
  Map, `just-dna-seq`, v1.2.2), sets the selected module's version picker from 1.2.0, which it opens on, to
  1.2.2, and scrolls the catalog pane to its filter row. The capture is one viewport, 860 by 435 pixels, cut
  under the selected-module panel; the import button and the list of installed modules below it are outside.
  Nothing was installed, uploaded or signed in to. Text is Lato, the site's own web font; in print the
  descriptions are 6.4 pt and the smallest text, the count tags, 5.1 pt (digits 3.7 pt tall).
- **Figure 1b**: the stored report
  `data/output/users/release-check/antonkulaga/reports/longevity_variants_20261213_005008.html` (SHA-256 in
  `../supplementary/S13_worked_report_row.json` and in the capture record), opened as a local file at a device
  scale factor of 3, the rs2802292 row opened with its `+` control and the floating back-to-top button hidden.
  The viewport is 1,082 pixels wide, the narrowest at which the variant table (least width 1,040 pixels) does
  not scroll sideways; the script measures it. Clips of the page are stacked: the section's title, opening
  sentence and summary cards; the heading and header of the general-ageing table; the open row with its
  Conclusion line; and the Direction, Possible downsides and Flags lines. A thin white gap marks each place
  where the page has more between two clips. The row's other eight detail lines, among them Supporting
  studies with its six rows, are left out (`--study` adds that line down to its first study, 49 mm more).
  The report's CSS asks for Inter and ships no font, so the script fetches Inter 4.1 (SIL Open Font License,
  checksum in the script) into `~/.cache/just-dna-lite/fonts/` and points the browser's fontconfig at it;
  nothing is installed on the machine. The serif of the title and the card numbers is the machine's fallback,
  because Georgia is not free. In print the table text is 6.3 pt and the smallest, the column headers, 5.4 pt.
- The panels are assembled with Pillow, with the labels (DejaVu Sans Bold) in a left margin.

Until 13 December 2026 panel a was a capture of 26 October 2026 at a 1,440-pixel viewport (Longevity Map 1.2.0
selected) and the figure was 2,320 by 3,554 pixels, 273 mm tall across the page.

## How Figures 2 and 3 are drawn

Figure 2: `uv run --script scripts/manuscript_system_figure.py` writes the SVG, the PNG (4,205 by 3,833 pixels,
600 dpi) and the PDF. A line of text wider than its box stops the script.

Figure 3: `dot -Tsvg figure-module-lifecycle.dot -o figure-module-lifecycle.svg` and
`dot -Tpng -Gdpi=300 figure-module-lifecycle.dot -o figure-module-lifecycle.png` (Graphviz 2.44). It is 713 pt wide
with 11 pt labels, 7.8 pt in print (2,971 by 908 pixels, 178 by 54 mm).

## How Figure 6 was captured

A screenshot of the public demonstration, taken on 26 October 2026 with Playwright driving Google Chrome at a
device scale factor of 2, so the PNG is twice the CSS pixel size (1,990 pixels wide: 284 dpi at 178 mm, 300 dpi
at 168 mm). Nothing outside the public genomes is in it: the sample list in the left panel, which on that day
also held four other uploaded files, is cropped out. v0.5's Figure 1
(`../../v0.5/figures/figure-1-annotation-interface.jpg`) showed other people's sample names and is not used
again.

- **Figure 6**: the Polygenic Risk Scores tab for Anton Kulaga's public genome, trait "low density lipoprotein
  cholesterol measurement" found with the trait search, selected with *Select Filtered* and computed with
  *Compute PRS for Selected Traits* (DuckDB engine, harmonized scores included, absent-locus recovery off);
  the result row then selected in *PRS Results*. The demo scored all 101 models in the background (about an
  hour, 15:00 to 15:39 UTC). The report card renders in an iframe; the clip is that card down to the start of
  its "How to read Quality" note.

The capture script of Figure 6 is not kept in the repository.
