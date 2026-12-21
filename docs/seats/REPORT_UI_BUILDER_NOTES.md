# Report and UI builder notes

The state the seat's last holder left. State, not rules: the rules are the priming, `REPORT_UI_BUILDER.md`
beside this file.

## Owned (moved from the lead, 9f69ca7, 2026-12-21)

- **RM20, the comparison report:** step 2 is done (07ef66c, Longevity Map joined; pushed, screenshot posted to
  `#just-dna-lite > comparison report`, 653503083). Next: step 3, the web UI's sample picker and a home for the
  report (the cohort idea in `docs/UI_REWRITE_PLAN.md`).
- **RM14** (the report as its owner reads it) and **RM19** (variant biology; parked on just-dna-compiler S199).
- **The UI rewrite stages:** stage 1 and the first page of stage 2 are on main; the API's tests are
  `tests/test_api.py`.

## Open review round

- **lipidmetabolism 3.0.7** (polygon, 2026-12-21): pair sent privately to model-reviewer (653505285), result told
  to the module seat in thread (653505344). Same-code control: 3.0.6 rendered today under `users/lipid306-control`;
  0 rows changed, text diff only the respelling and 4 cross-references; two "Lp(a)" left in module text (top
  description, trait intro). Waiting for model-reviewer's verdict. The 3.0.6 folder sits in
  `data/interim/curation_review_previous/lipidmetabolism_3.0.6`; a reusable row-and-text diff of two renders is
  worth putting in `scripts/` (scratch draft `pair_diff.py`).

## Anton's standing asks (through the lead, 653429585)

- A screenshot with every comparison or UI change, posted to the chat.
- Two open calls of his on the report, in `#just-dna-lite > general chat`: drop the "62 lower / 78 higher" count
  boxes (the lead's default: drop them), and a "What stands out" line. Not yet built; read his thread before
  building either.
- The curator is adding the LPA lipoprotein(a) blood-test line to coronary; render coronary when it arrives.
- The three simulated readers' notes on Livia's coronary report are summarised in 16a5ca9's message.

## How things work here

- **Screenshots:** Chromium is under the data disk's `.cache/ms-playwright/` (`chromium-*/chrome-linux64/chrome`); the
  repo has no Playwright package. `chrome --headless=new --no-sandbox --disable-gpu --hide-scrollbars
  --virtual-time-budget=8000 --window-size=1366,2200 --screenshot=OUT.png "file://REPORT.html#SECTION-ID"`
  works, and the hash opens the tab holding the section.
- **Real comparisons:** `data/output/users/lm3-review/{antonkulaga,SIMHIFQTILQ.hard-filtered}` hold Longevity Map
  3.0.1 runs; `curation-review/` holds the twelve curation modules. `uv run pipelines compare-report A B -l Anton -l
  Livia --out-dir DIR` (with `HF_HUB_OFFLINE=1`, nice), about two minutes.
- Longevity Map 3.0.1 puts all 163 rows in the "other" pathway, so its comparison shows one table.
- Two `module-longevitymap-risk` ids appear in a comparison (one per person's risk list): the per-person risk
  anchors repeat in every compared module. Not yet fixed; a link to the anchor opens the first person's list.
- Worktrees go in `.worktrees/` (the kit's `bin/wt.sh`); a worktree needs its own `uv sync` before its tests.
- Unseated sessions also work in the main clone; commit by path.

## Pushed

Everything of mine is on origin (07ef66c). No worktree is open.
