# Report and UI builder notes

The state the seat's last holder left. State, not rules: the rules are the priming, `REPORT_UI_BUILDER.md`
beside this file.

## Owned (moved from the lead, 9f69ca7, 2026-12-21)

- **RM20, the comparison report:** step 2 done (07ef66c). **In work now: the column-group layout** Anton asked for
  (653510094, "I assume we have column groups by anton and livia"; the lead's spec in `general chat` 653510173):
  one row per position; Gene/rsID, Tier, Phenotype, Evidence once; a column group per person (genotype read/inferred,
  finding, effect bar on the shared scale `compare_report.merge_module` already computes); the first cell says how
  they compare (with the other person's reason, 982d8b6); the expanded row shows each person's details side by side.
  Promised to Anton with a two-person screenshot, "about an hour" from 13:20 UTC. Then step 3 (web UI sample picker).
- **RM14** (the report as its owner reads it) and **RM19** (variant biology; parked on just-dna-compiler S199).
- **The UI rewrite stages:** stage 1 and the first page of stage 2 are on main; the API's tests are `tests/test_api.py`.

## Landed 2026-12-21 (1a5a726, pushed)

- Anton's call A: no lower-/higher-risk count boxes; call B: *What stands out* (`report_logic.standout_rows`).
  Posted with a screenshot to `general chat` (653514464).
- `with_run_sources`: a module discovery no longer knows is read from the run's recorded source. This was why the
  comparison said "no study gives a population" (Longevity Map rows had lost every study).
- Comparison: per-person summaries in two columns (`people-columns`); posted (653509709).

## Queued requests (answered "queued", 2026-12-21)

1. lipidmetabolism 3.0.7 republished on the polygon (653509066): render its collapsed view and the
   lipoprotein(a) section header on one genome, grep the page for `Lp(a)` (vocab.yaml headline templates are the
   suspect; the curator fixed them in 13bd3d96), answer in the thread.
2. vo2max 3.0.2 on the polygon (653511549): the pair on both genomes, to the thread and model-reviewer.

## Small items to file or fix (unattended)

- In a comparison the per-person column still says "read from your file"; should name the person.
- Long trait labels mid-sentence in *What stands out* ("..., The well-known inherited clotting changes").
- `users/public` and `users/prod-review` runs used the retired HuggingFace coronary 2.0.0 (no genes, no studies):
  never use them for screenshots.
- The scratch row-and-text diff script (`pair_diff.py`) deserves a home in `scripts/`.

## How things work here

- **Current-module runs for screenshots:** `data/output/users/standouts-demo/{antonkulaga,SIMHIFQTILQ.hard-filtered}`
  (coronary + thrombophilia from `data/interim/curation_review`, run 2026-12-21). Made with
  `JUST_DNA_MODULES_YAML=<yaml naming data/interim/curation_review as a collection> HF_HUB_OFFLINE=1 uv run pipelines
  annotate anton -m coronary -m thrombophilia -u standouts-demo` (then `livia`), from the main clone (data lives there).
  Render with worktree code by a script calling `report_logic.generate_longevity_report(modules_dir, out, [mods],
  user, sample)`.
- **Comparison renders:** `uv run pipelines compare-report A B -l Anton -l Livia --out-dir DIR` (HF off, nice), about
  two minutes; `data/output/users/lm3-review/*` hold Longevity Map 3.0.1 runs.
- **Screenshots:** Chromium under the data disk's `.cache/ms-playwright/chromium-*/chrome-linux64/chrome`;
  `--headless=new --no-sandbox --disable-gpu --hide-scrollbars --virtual-time-budget=8000 --window-size=1500,2400
  --screenshot=OUT.png "file://REPORT.html#SECTION-ID"`; the hash opens the tab.
- **Reading a Zulip topic:** the watchdog reads by id only; a small `uv run --script` against `/api/v1/messages` with
  this seat's held zuliprc (pool `seat-60.zuliprc`) reads a whole topic.
- Full suite: 4 known failures on the cluster (3 registry error messages behind the proxy, the agent smoke test with no
  Gemini key); `test_load_env_bounded`'s foreign-dotenv pair fails only when two suites run at once.
- No regression baseline exists on this machine (`data/interim/regression_baseline` absent), so
  `regression_snapshot.py compare` was not run for 1a5a726.
- Worktrees in `.worktrees/` (the kit's `bin/wt.sh`); each needs its own `uv sync`. `report-standouts` is merged and
  can be removed.

## Pushed

Everything of mine is on origin (1a5a726), except this notes commit until pushed.
