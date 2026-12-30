# Manuscript tools

`uv run manuscript` holds the tools for the manuscript sources in this folder: the revision ledger
(`manuscript ledger …`), the PDF build (`manuscript build …`) and Supplementary Tables S4
(`manuscript s4 …`) and S5 (`manuscript s5 …`). The Markdown files are the master;
the LaTeX and the PDF are derived from them and never edited by hand.

Each `vX.Y/` folder is one round. `v0.3/` holds Paper 1 as Robi Tacutu reviewed it (the Google Doc,
his suggestions not applied) and stays frozen; `v0.4/` holds the revision that answers the review as
released to Google Drive on 2026-10-13, with its supplementary tables; `v0.5/` holds the next release
(copy-edits, the day-2 benchmark, the split-out supplementary, the venue record and ladders, and the
scan of the ethics committee's determination). The improvement run of 26 October 2026 left its dashboard,
Word review and corrected version beside the paper (`paper1-just-dna-lite.dashboard.html`, `.review.docx` and
`.proposed.md`); its evidence stays local in `v0.5/reviews/`. `v0.6/` is the current release, opened and
released to Google Drive on 26 October 2026: the author list and affiliations changed, and the paper now
leads with its features and the user groups it serves. `v0.6/changes-from-v0.5.md` records every change of
the round as "was, now, why", keyed to the ledger ids, and goes to co-authors as the round's changelog (a
Google Doc beside the paper). The improvement run of 27 October 2026 (manuscript-skills 0.29.1, edits applied
by default) edited `v0.6/paper1-just-dna-lite.md` and its supplement in place and left beside the paper its
dashboard, a Word review that holds only the authors' decisions and questions (`.review.docx`), a workbook of
every applied edit with its before, after and reason (`.changes.xlsx`) and the corrected version
(`.proposed.md`); its evidence stays local in `v0.6/reviews/`. Each round is complete: files that did not change are copied into the new round, so Tables S4 and S5 are in `v0.4/supplementary/`,
`v0.5/supplementary/` and `v0.6/supplementary/`. The tool comparison draft, the evidence behind Table S7, stays in `v0.4/`,
where Table S7 cites it.

## Revision ledger

The manuscript sources (`v0.6/paper1-just-dna-lite.md`, `v0.3/paper2-just-module-creator.md`) record,
inside the text, which segments were rewritten in answer to a review and how many rounds each went
through. The record is a pair of HTML comments around the segment, so GitHub, editors and pandoc show
nothing. `manuscript ledger strip` writes a clean twin without them for any build that should never
see them.

### Syntax

```markdown
<!-- @rev C3 rounds=2 by=robi:2026-09-25,claude:2026-10-10 -->
The rewritten paragraph.
<!-- @/rev C3 -->
```

- **Id**: the comment it answers. `C1` to `C39` are Robi Tacutu's v0.3 comments in paper order,
  `N1` to `N5` our own findings. In v0.6, `AU1` to `AU3` are the author-list changes and `F1` onward
  the segments that put the features and user groups forward. The pattern is capital letters, digits,
  and an optional lowercase letter: `C3`, `N1`, `C3a`.
- **Ids are unique per file.** When one comment changed text in several places, give each place a
  letter: `C3a`, `C3b`. Reports group them back under `C3`. Uniqueness lets `bump C3a` name exactly
  one segment, and catches a marker pair copied along with its text by mistake.
- **`rounds=`**: how many times the segment was rewritten and checked, a whole number of at least 1.
- **`by=`**: who did each round and when, comma-separated `name:YYYY-MM-DD`. Lint warns (does not fail)
  when the number of entries differs from `rounds`.
- Both keys are required; any other key is an error. The closing marker carries the id and nothing else.
- Segments nest when their ids differ (a sentence rewritten for `N2` inside a paragraph rewritten for
  `C5`). Crossed pairs and a segment inside itself are errors, and so is a segment with no text.
- Markers inside fenced code blocks or inline code are examples, not markers (as in this file).

### Where a marker goes

Two placements, and `strip` is the exact inverse of each:

1. **On its own line** (only spaces around it). `strip` removes the whole line with its line break.
   Use this for whole paragraphs, headings and list blocks. At the very end of a file that has no
   final line break, write the closing marker as a new last line; `strip` then removes the line break
   before it, so the twin ends where the original did.
2. **Inline**, glued to the text with no added space: `sentence.<!-- @rev C4 ... -->Next sentence.<!-- @/rev C4 -->`.
   `strip` removes only the comment, so every space beside an inline marker is text. Use this for a
   sentence, a phrase or a table cell. Lint warns when an inline marker has a space on both sides
   (one of them was probably added) and when one starts a line: CommonMark renderers turn such a line
   into raw HTML, so put the marker on its own line instead.

Following these two rules, `strip` returns the file byte for byte as it was before the markers went
in, including CRLF line endings and other HTML comments such as `AUTHOR TODO` notes.

### Commands

```bash
uv run manuscript ledger lint docs/manuscript/v0.6/paper1-just-dna-lite.md   # exit 1 on any error
uv run manuscript ledger lint --strict docs/manuscript/v0.3/*.md              # warnings fail too
uv run manuscript ledger strip docs/manuscript/v0.6/paper1-just-dna-lite.md  # writes paper1-just-dna-lite.clean.md beside it
uv run manuscript ledger strip docs/manuscript/v0.6/paper1-just-dna-lite.md --check   # exit 1 if the twin is missing or stale
uv run manuscript ledger report docs/manuscript/v0.6/paper1-just-dna-lite.md --html /tmp/heat.html
uv run manuscript ledger bump docs/manuscript/v0.6/paper1-just-dna-lite.md C3 --by robi:2026-10-12
```

- `report` prints one row per segment (id, rounds, reviewers, line, first words) and totals. With
  `--html` it also writes a single self-contained page: the document text with each segment shaded
  by its rounds (1 to 5+), a hover note naming the reviewers, and the table linked to each segment.
- **Blind spots.** The ledger exists to find text nobody has looked at, not to gate edits. Every
  prose line (paragraph, list item, table row; headings, rulers and comment-only lines excluded) that
  no segment overlaps is a blind spot. Totals always count `paragraphs` and `blind spots`;
  `report --blind` lists them by line, and the heat map lists them and leaves them unshaded. A whole
  paragraph a reviewer touched carries its own segment (Robi's accepted v0.3 suggestions are `R1` to
  `R26`), so a paragraph he read but left alone still counts as a blind spot.
- `bump` adds one to `rounds` and appends `--by NAME[:DATE]` (date defaults to today). It rewrites
  that one opening marker and leaves every other byte alone.
- `strip`, `report` and `bump` refuse to run while lint reports an error, so a half-written marker can
  never leak into the twin.

### The clean twin

`strip` writes `<stem>.clean.md` next to the source (`--out` to put it elsewhere). It is the source
minus the markers and nothing else, so a build (`manuscript build` below, or any other) can read it
without knowing the ledger exists. It is rewritten only when its content
changes, which keeps make-style builds from rebuilding for nothing.

The twin is derived, so `*.clean.md` is gitignored: regenerate it with `strip` right before a build.
If a build ever needs it from a clone of this repository, commit it deliberately and add
`strip --check` to that build so a stale copy fails instead of shipping.

Code: `src/just_dna_lite/manuscript/ledger.py`. Tests: `tests/test_manuscript_ledger.py`, which
inserts markers into the real paper text and checks the round trip.

## What changed since a round, word by word

A segment's marker says only that something in it was rewritten, so a paragraph that kept nine of its
ten sentences reads as rewritten. `rounds-diff` compares the clean text of consecutive rounds and gives
each word of the newest round the round that last changed it; words carried unchanged from the base round
get none:

```bash
uv run manuscript rounds-diff v0.3=docs/manuscript/v0.3/paper1-just-dna-lite.md \
  v0.4=docs/manuscript/v0.4/paper1-just-dna-lite.md v0.5=docs/manuscript/v0.5/paper1-just-dna-lite.md \
  v0.6=docs/manuscript/v0.6/paper1-just-dna-lite.md --out /tmp/rounds.json
```

The JSON lists `spans` (consecutive words from one round, with offsets into the newest clean text, the
Markdown, the text as the Doc shows it, eight words of context each side and the section) and `deletions`
(text a round removed with nothing in its place, anchored where it stood), so a script can colour the
newest Google Doc by round. Words and punctuation are compared apart, so a changed superscript does not
colour the name beside it. Text moved to another place counts as changed in the round that moved it.
Code: `src/just_dna_lite/manuscript/rounds_diff.py`. Tests: `tests/test_manuscript_rounds_diff.py`.

## Building the PDF

```bash
uv sync                                                                          # dev group: pypandoc-binary, tecto
uv run manuscript build docs/manuscript/v0.6/paper1-just-dna-lite.md            # → docs/manuscript/v0.6/build/
uv run manuscript build docs/manuscript/v0.6/paper1-just-dna-lite.md --no-pdf   # stop at the LaTeX
uv run manuscript build PATH --out /tmp/paper --template venue.latex            # elsewhere, venue template
```

The chain is: ledger strip → `<stem>.clean.md` → pandoc → `<stem>.tex` → tectonic → `<stem>.pdf`, all
in `build/` beside the source (gitignored) unless `--out` names another directory. The build stops
with the lint errors if the ledger markers are broken, before writing anything.

- **Layout.** The paper's single `#` heading becomes the title and `##` headings become sections
  (pandoc's `--shift-heading-level-by=-1`). Pandoc's default LaTeX article is used for now.
- **Venue template.** `--template FILE` takes a pandoc LaTeX template (start from `pandoc -D latex`),
  which is where a journal's class (Bioinformatics/OUP and the like) goes when we pick one.
- **Fonts.** The default is DejaVu Serif and DejaVu Sans Mono from tectonic's bundle. Pandoc's
  default, Latin Modern, has no ≥, ↔ or superscript minus, and XeTeX leaves a blank for a missing
  glyph with only a log line: paper 1 lost eight characters that way. The build prints a warning for
  every character still missing, so check its output, not only the PDF.
- **Tectonic.** The `tecto` wheel's binary needs a recent glibc. On an older host, point
  `MANUSCRIPT_TECTONIC` at the static musllinux build of the same release. Set `TECTONIC_CACHE_DIR`
  (for example `/data/tectonic-cache`) so the TeX bundle is not cached under `~/.cache`. Both can go
  in `.env` (see `.env.template`); an exported value wins. The first build downloads the bundle and
  takes a few minutes; later builds take seconds.
- **Review numbering.** Without `--template`, the PDF numbers every line (`filters/line_numbers.tex`,
  the `lineno` package; table rows are not numbered) and pandoc's article numbers the pages. The .docx
  has a page number in every section's footer and line numbering counting on across sections, the
  filter's landscape pages included. Google Docs may drop the line numbers on import; the page footer
  survives. A venue template decides its own line numbering. (Co-author comment C132 on v0.7.)
- **Vector figures in the PDF.** A drawn figure whose PNG has an SVG of the same name beside it is set
  from that SVG, converted to PDF under `build/vector-figures/` by cairosvg (dev group; it loads the
  system cairo library), and `filters/vector_figures.lua` points the LaTeX at it. Screenshots have no
  SVG and stay raster; the .docx and the paper's own links stay on the PNG. Without cairosvg or cairo
  the build says so and the PDF keeps the PNG. (Co-author comment C72 on v0.7.)
- **No stale PDF.** The previous PDF is deleted before tectonic runs, so a failed render leaves the
  LaTeX and a reported error, never an old PDF that looks current. `--no-pdf` keeps an existing PDF but
  says when it is older than the LaTeX just written.
- **Page count.** The build reports the pages typeset (from the TeX log). just-module-creator's
  `page_budget.py` was not ported: it projects a page count from LaTeX source against a committed
  anchor PDF because that host could not render. Here the Markdown is the master and the PDF builds,
  so the count is measured directly. It is the count for pandoc's default layout, not a venue's.

Code: `src/just_dna_lite/manuscript/build.py`, `cli.py`. Tests: `tests/test_manuscript_build.py`
(the real render is skipped, with the reason, when no tectonic resolves or `TECTONIC_CACHE_DIR` is
unset).

## Supplementary Table S4 (module sources)

S4 lists, for every module the project publishes in the registry, its version, publication time,
artifact digest, curator type, source databases with their release, and every paper its rows cite. The
registry is a live catalogue, so the table is a snapshot with a recorded cutoff. Two steps:

```bash
uv run manuscript s4 snapshot /data/s4-work                    # read-only: list, download, record the UTC time
uv run manuscript s4 render /data/s4-work -o docs/manuscript/v0.6/supplementary --fetch-bibliography
uv run manuscript s4 render data/interim/v1_port -o /tmp/s4 --as-of 2026-10-10   # local builds, no registry
```

- **`snapshot`** uses `default_registry_store()` (or `--store KEY`) and `--namespace` (default
  `just-dna-seq`). It sends no token and makes public reads only: the namespace listing, each module's
  versions, and a verified download of the latest non-yanked version with its build logs. It also reads
  the legacy HuggingFace mirror's manifests (`--no-mirror` skips that). It writes `snapshot.json` beside
  the downloads; keep the work directory outside the repo.
- **`render`** reads every value from the module files (`manifest.json`, `sources.parquet`,
  `studies.parquet`, the lead table, `literature.parquet`, the build log) and refuses when a directory's
  version or digest disagrees with `snapshot.json`. It writes `S4_module_sources.md`,
  `S4_module_sources.csv` (one row per module) and `S4_module_citations.csv` (one row per module and
  PMID, including the database-derived panels' ClinVar links). `S4_registry_snapshot.json` is the
  committed copy of the snapshot the current table was rendered from.
- **Curator type** comes from provenance, never a guess: a database on the licence sidecar's
  `annotation` layer makes it *Database-derived*; else manifest method `expert-curated` makes it
  *Expert*; an AI-only authorship with a stated (non-default) method makes it *AI-generated*; anything
  else is *Undetermined*. A spec that states no `defaults:` block gets the format's `ai-module-creator`
  / `literature-review`, which is not a statement (the published pharmgkb 1.1.0 is such a case; its
  build now states `just-dna-seq` / `clinpgx-aggregate`). The `authorship_kinds` column copies the
  manifests: the published cancer, cardio, pathogenic and pharmacogenomics modules say `ai;human`, a
  default the port scripts wrote. They are Generation I modules designed by Olga Borysova and coded by
  Alex (Alexey) Karmazin and Maria Koval (`v1_port.sources.GENERATION_I_PANEL_AUTHORSHIP`); S4 shows that once
  they are republished and the snapshot is retaken.
- **Curation notes** are the one hand-written part: `S4_curation.yaml`, beside the output, says how each
  Generation I literature module chose its variants, every note citing keys of its own `references`
  map. `render` prints them as each module's *Curation* line plus a References section, and refuses a
  note for a module not in the render or a cited key that is not defined. The paper's text points to S4
  for module provenance instead of citing per module.
- **First author and year** are not in any module file. `--fetch-bibliography` asks PubMed esummary for
  the literature-curated modules' PMIDs not yet in `S4_bibliography.json` and caches them there; the
  request carries no contact email and no NCBI key. Without the flag the render is offline.

Code: `src/just_dna_lite/manuscript/s4.py`, `s4_snapshot.py`, `cli.py`. Tests:
`tests/test_manuscript_s4.py` (offline, on `data/interim/v1_port/`; skipped with the reason when absent).

## Supplementary Table S5 (PGS Catalog coverage of just-prs)

S5 says, for every scoring file in one PGS Catalog release, how much of it just-prs scores as the
Catalog specifies it, how much it approximates, how much it drops, and which files it cannot score at
all. Section 3.2 of Paper 1 quotes its counts. Two steps:

```bash
uv run manuscript s5 scan /data/just-dna-cache/s5/work --cache-dir /data/just-dna-cache/s5/GRCh38
uv run manuscript s5 render /data/just-dna-cache/s5/work -o docs/manuscript/v0.6/supplementary
```

- **`scan`** records the release from the Catalog REST API (`/rest/info`, `/rest/score/all`) with the
  UTC listing time in `s5_catalog.json`, downloads every harmonized scoring file of `--build`
  (default GRCh38, about 78 GB) into `--cache-dir`, and reads each one in full: no sampling, no size
  cut-off. One JSON line per file goes to `s5_measures.jsonl`, so an interrupted scan resumes; a
  resumed scan refuses if the Catalog has released since. Keep both directories outside the repo.
- **`render`** is offline. It sorts every row of every file into one class (no position;
  non-nucleotide effect allele; effect allele equal to the other allele; scored), weighs each class by
  absolute weight, and classifies the file by the rules in `s5.RULES`, each naming the just-prs code it
  mirrors. Every rule is read from the file's columns or the Catalog's score metadata
  (`variants_interactions`, `weight_type`); none is a hand-kept list of IDs. `--threshold` (default
  0.10) is the share of absolute weight that makes a file approximated; the table also gives the
  counts at 1%, 10%, 25%, 50% and any nonzero share. It writes `S5_pgs_coverage.md`,
  `S5_pgs_coverage.csv` (one row per PGS ID) and `S5_unplaceable_weight_histogram.svg`/`.png`
  (matplotlib, in the dev group).

Code: `src/just_dna_lite/manuscript/s5.py`, `cli.py`. Tests: `tests/test_manuscript_s5.py` (offline,
on real scoring files in `tests/data/manuscript/s5/`).

## Releasing a round

Co-authors comment on Google Docs in the project's shared Manuscript folder on Google Drive, one `vX.Y`
subfolder per round. Every release is complete, whether or not a part changed: the paper and the
Supplementary Data as Google Docs and PDFs, Tables S4 and S5 as Google Docs, their data files (the S4
and S5 CSVs and the S5 histogram) in a `Supplementary data files` subfolder, and the scan of the ethics
determination.

For v0.9 (released 2026-12-29), the active co-author copy is [this Google Doc](https://docs.google.com/document/d/1yxJ3BgvjNwu0TLYO5Zlw4vTltBG4psuIFjku2U0OMYM/edit) in [the v0.9 folder](https://drive.google.com/drive/folders/1O0VNOK8xw83N-JZy_pWNAkxDxDCWvag9); its masters are in `v0.9/` of the repository, its changelog is `v0.9/changes-from-v0.8.md`, and four draft cover letters are in the folder's `Letters to editors (drafts)` and in `v0.9/letters/`. It went up through the Google Drive connector. `v0.8/` holds the text as released on 2026-12-23, and the improvement run of 29 December that produced v0.9 keeps its local evidence under `v0.8/reviews/`.

For v0.8 (released 2026-12-23), the active co-author copy is [this Google Doc](https://docs.google.com/document/d/18F_Kc8P_f-jYkWiH7o9oI37PKbd5XIWeFTkwJxsUM30/edit) in [the v0.8 folder](https://drive.google.com/drive/folders/1ZrIJHRTHt7thkNK8SlIQ8BwV0BbkWr9i); its masters are in `v0.8/` of the repository (moved there on the release day; `v0.7/` holds the text as released on 2026-10-28), and its changelog is `v0.8/changes-from-v0.7.md`. It was uploaded through the Google Drive connector, since the cluster has no `gdrive` rclone remote. The comments on the v0.7 Docs stay there and in `v0.8/comments.yaml`, which continues the ledger.

For v0.7, the active co-author copy is [this Google Doc](https://docs.google.com/document/d/1tdYc2Ng9yycUCUI6Zj_-m6PPcajPaRt0bA517kawudM/edit), and the round's changelog is [this Sheet](https://docs.google.com/spreadsheets/d/1BiD600JCeXuku_uNs5hNjrwnuzHphva7k7eM1yd3bI0/edit) (the v0.7 run's changes workbook: every applied edit with its reason). Apply corrections to the repository master first, finish all manuscript changes for the session, then sync them to that existing Doc. Preserve its native tables; the .docx from `manuscript build` brings their borders and column widths, so check them after import or formatting changes. Embed the figures in both the master and Google Doc, and keep standalone copies in `v0.6/figures/` for submission. Reuse existing repository figures rather than retaking them; use Chrome for any missing screenshots and preserve their aspect ratios.

The [manuscript-skills](https://github.com/dna-seq/manuscript-skills) plugin's `manuscript-coauthors` skill
runs these steps from the settings saved in `v0.6/.manuscript-skills.yaml` (the `coauthors` block: rclone remote
`gdrive`, the shared Manuscript folder by its id, what each release uploads and under which title, and for each
round its base commit, Doc links and the commits the co-authors received). `rounds.py pull 0.6 --go` exports the
round's Docs and merges the co-authors' comments into `v0.6/comments.yaml` (ids continue the project's `C<n>`);
`comments.py status` says how the next round answers each; `comments.py changelog` writes the changelog from the
round's base with Why taken from the comments and `--seen` marking what changed since the draft the co-authors
read; `rounds.py push 0.7` prints the builds and uploads of steps 2, 3 and 5 and runs them with `--go`, refusing to
replace a Doc that already has comments. Step 4, looking at the exported pages, stays by hand, and so does the
landscape build of the Supplementary Data PDF that step 5 uploads (`push` lists it as not found until it exists).

1. `git mv` every file changed since the last release into the new `vX.Y/` and copy the unchanged
   ones (`supplementary/`), put the released text back in the old folder with
   `git show <release commit>:<path>`, and relabel the paper's header.
2. `manuscript build` the paper and the Supplementary Data. Each build also writes
   `build/<stem>.docx` (with `--no-pdf` too, and when tectonic fails): A4 with 2 cm margins, tables
   in 9 pt Arial with borders, columns sized from their content and pinned in twips (Google Docs reads
   the column grid, not pandoc's percentage width), group rows spanning the table, a table too wide
   for portrait (Table S7) on its own landscape pages with its caption, and each image kept on the
   page of its "Figure N." caption (`filters/docx_tables.lua`). The LaTeX PDF has none of that
   table handling, so build the Supplementary Data PDF from a copy that starts with a
   `geometry: [landscape, margin=1.6cm]` YAML block: Tables S2, S7 and S10 are too wide for a
   portrait page (S7 has 11 columns). Look at both PDFs.
3. Upload each `build/<stem>.docx` as a Google Doc: the paper, the Supplementary Data, S4 and S5
   (`manuscript build supplementary/S4_module_sources.md --no-pdf`, the same for S5 after pointing
   its figure at the PNG) and the round's `changes-from-vX.Y.md`, as "1. Changes from vX.Y to vX.Z":
   `rclone copyto build/X.docx gdrive:"X.docx" --drive-root-folder-id <folder id>
   --drive-import-formats docx`. Never convert a clean twin with bare pandoc: v0.5 first
   went out that way, with borderless tables that broke words mid-word and no figures. Do not upload
   the Markdown itself: Drive's Markdown import prints pandoc superscripts (`^1^`) literally. The
   same `copyto` with `--ignore-times` replaces a Doc's content and keeps its link, but it can detach
   co-authors' comments from their text, so ask before replacing a Doc that has comments.
4. Export each Google Doc back with `rclone copy gdrive: DIR --drive-root-folder-id <folder id>
   --drive-export-formats pdf`, render the pages with `pdftoppm -r 70 -png`, and look at every
   figure and table page before calling the round released. The paper must contain as many images
   as it has figure captions (`pdfimages -list`; LibreOffice and Docs exports may add an `smask`
   row per image, which is not a second image).
5. Upload both PDFs and the ethics scan as files, and the data files into `Supplementary data files`.
6. Update the Drive `Manuscript_README` Doc (current release, folder contents, version history) the
   same way as step 3, so its link stays the same.

## Pre-submission checks and journal choice

The [manuscript-skills](https://github.com/dna-seq/manuscript-skills) plugin
(`claude plugin install manuscript-skills@dna-seq`) reviews and adapts the manuscript.
`manuscript-integrity-check` checks a draft against what journal desks and preprint servers reject:
references that do not resolve, point to a different work or were retracted, chatbot leftovers and TODOs,
missing declarations and venue length limits. `manuscript-journal-select` compares venues, and
`manuscript-journal-adapt` turns the chosen journal's rules into edits and statements, under a guard that
checks no number, citation or hedge changed. Venue choice and status are in `manuscript_journal_strategy.md`
("Venues, October 2026"). The plugin's policy data was read on 2026-10-15; re-check the venue's live page
before submission.
