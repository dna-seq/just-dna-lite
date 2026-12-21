# Report and UI builder notes

The state the seat's last holder left. State, not rules: the rules are the priming, `REPORT_UI_BUILDER.md`
beside this file.

## Open (2026-12-21 ~22:50 CET)

- **Anton: "keep it in a separate branch and put main branch back" (653650344).** Done: 74770bf reverts c3a86fb on main;
  the sidebar layout (named cohorts API, no top bar, cohort tabs) lives on origin branch `ui-sidebar-cohorts` (c3a86fb);
  lm3-review's `cohorts.json` restored to the old shape. Told Anton (653650845) and the lead (653650771).
- **The lead (653650754): the layout work stays on `ui-sidebar-cohorts` until Anton says it goes to main; other fixes go
  to main as before.** Worktree `.worktrees/named-cohorts` tracks that branch (push there, never to main).
- Next on the branch: a route serving one module's rows for a sample, then module tabs.
- **Tab look built in both UIs on main (Anton's go 653671471), pushed:** 2e4bb9f new UI, c7ec5d5 report title
  "Genomic Analysis Report", c46e439 Reflex app (Reports/Polygenic scores/Files, New analysis menu opening
  `state.RUN_PANELS`, bridge via `two_column_layout(joined=True)`). Screenshots posted per step (653675377, 653679824).
  The Reflex shots show "No reports yet": the demo was re-normalizing Livia's VCF (a run started on the main clone's
  Dagster by my test serve, stopped with it; may sit as STARTED: `uv run pipelines cleanup-runs --status STARTED`).
  Waiting on Anton's word on the result.
- **Cohort design (Anton, 653673766 to 653676556):** a cohort opens like a sample (Reports with comparison reports,
  Polygenic scores per person, New analysis) plus an About cohort tab; sidebar: New cohort on top, My/Example cohorts,
  a download icon on a cohort with a sample not on this machine, a Sample editor button instead of the sample list.
  My mockup posted (653680800; `docs/ui_mockups/cohort_open.html`, views #reports #menu #prs #about); astra drew the
  example-cohort download flow (653675754). Next: build on `ui-sidebar-cohorts` once Anton picks parts.
- Anton also floated: Anton+Livia as a downloadable example cohort (653674510), with the O-family after a word with
  Oksana Lobko (653674612).

## Landed 2026-12-21 evening (all pushed)

- deecc3b `uv run start-next` (bun handled by uv, `just_dna_lite.ui_build`); run here from a clean ui/dist.
- 27a2369 new UI shell (D5); 39f0ce6 + 30747e2 cohort names; 72ed0a8 add-sample form folded.
- View the old app without a backend: `cd webui && REFLEX_SSR=true uv run reflex export --frontend-only --no-zip --ssr`,
  serve `.web/build/client` with `uv run --no-project python -m http.server`, screenshot `/annotate/` (unstyled).
- Push only my own commits: the shared clone's `main` often holds other seats' unpushed commits; cherry-pick onto
  origin/main in a throwaway worktree and `git push origin HEAD:main`.

## Owned (moved from the lead, 9f69ca7, 2026-12-21)

- **RM20, the comparison report:** step 2 done (07ef66c); the column-group layout landed (69d1e5b, pushed): one row
  per position, a column group per person, each person's details side by side; picture sent to Anton under 653510094
  (653518479), his population note answered (653518525). The expanded row was checked by tests only, not viewed
  (headless screenshot cannot click). Anton's follow-up (653527071, Evidence before the people) landed in 4d30ce1, pictured (653588295). Step 3 landed (4164957, 7cadc3a): the cohort panel in the new UI, built by a subagent, reviewed and viewed by me; picture posted (653601056). Layout A (cohort above, samples by folder) landed c12955e on Anton's pick (653604196). RM20 left: UI labels, a live demo comparison (needs a visitor identity).
- **RM14** (the report as its owner reads it) and **RM19** (variant biology; parked on just-dna-compiler S199).
- **The UI rewrite stages:** stage 1 and the first page of stage 2 are on main; the API's tests are `tests/test_api.py`.

## Landed 2026-12-21 (1a5a726, pushed)

- Anton's call A: no lower-/higher-risk count boxes; call B: *What stands out* (`report_logic.standout_rows`).
  Posted with a screenshot to `general chat` (653514464).
- `with_run_sources`: a module discovery no longer knows is read from the run's recorded source. This was why the
  comparison said "no study gives a population" (Longevity Map rows had lost every study).
- Comparison: per-person summaries in two columns (`people-columns`); posted (653509709).

## Requests answered 2026-12-21

1. lipidmetabolism 3.0.7 (653509066): 0 `Lp(a)` on the rendered page (Anton); the README still has two, and the section says
   "21 spots" over a 20-row header; answered 653519620.
2. vo2max 3.0.2 (653511549): pair on both genomes (`users/vo2max302-review`), rows equal to the 12-20 render, check-report 0
   failed; sent to model-reviewer (653520818). Its new title was hidden by our modules.yaml default: fixed in 783d0c5;
   3cc7d96 logs `module_display_source` where our default differs (curation's ask). Catalog card title/icon/color still
   come from modules.yaml (told the curation lead, 653588567).
3. coronary 2.4.3 (653516470): pair in `users/coronary243-review`, rows equal to 2.4.2, check-report 0 failed, 0 `Lp(a)`;
   answered 653592257, sent to model-reviewer 653592324.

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
- Worktrees in `.worktrees/` (the kit's `bin/wt.sh`); each needs its own `uv sync`. None open.

## Pushed

Everything of mine is on origin (c12955e), except this notes commit until pushed.

## Seeing the new UI on this machine

`JUST_DNA_UI_DIST=<checkout>/ui/dist JUST_DNA_PIPELINES_ROOT=<main clone> JUST_DNA_API_PORT=3917 uv run python -m
just_dna_lite.api` from a worktree (build first: `cd ui && bun run build`), then Chromium `--no-proxy-server` on
`http://127.0.0.1:3917/?user=lm3-review`. No playwright in the venv, so no clicks: drive the flow through the API with
`curl --noproxy '*'` (quote the star).
