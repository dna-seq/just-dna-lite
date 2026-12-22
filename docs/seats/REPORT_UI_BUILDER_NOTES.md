# Report and UI builder notes

The state the seat's last holder left. State, not rules: the rules are the priming, `REPORT_UI_BUILDER.md`
beside this file.

## Open (2026-12-22 ~00:15 CET)

- **Cohort UI built on Anton's go (653692725) and pushed: 07c58ae**, on the lead's many-cohorts API (223e275). Series
  of 13 screens posted under his go (653699392). About cohort first and editable (`description`), Add samples, Sample
  editor, Public genomes example (built in the UI from the sample listing), New analysis items name their tab, running
  comparison badges and pulses Reports, comparison columns named after people. Waiting on Anton's word.
- **Split (Anton 653694836, the lead 653695562): the lead owns the API (`src/just_dna_lite/api` and its tests), I own
  the screens and `ui/src/api/client.ts`. Do not change the API.** The lead's order: (b) example cohorts with download
  state (then swap my listing-built example for its route), (c) sample routes (upload, delete, metadata, download a
  public genome) for the Sample editor, (d) cohort PRS, then the Polygenic scores tab: a grid to pick scores plus each
  person's computed results, like the Reflex PRS tab (Anton: "similar to current UI ... datagrid with selection").
  Anton (653695648): focus on the TypeScript UI for cohorts.
- Branch `ui-sidebar-cohorts` (c3a86fb) and worktree `.worktrees/named-cohorts` are superseded by 07c58ae: remove the
  worktree once nothing there is wanted.
- lm3-review now has the new cohort shape and three more comparisons (12-22, two named, one by folder names).
- Daily line for 12-21 posted 12-22.
- **Tonight's loop (Anton 653698439, asleep): cohort computed, real screenshots, kron-fm/astra reviewing, fixes landed,
  a morning summary.** Split agreed with the lead (653702690): API theirs, compute/screens/astra/report+UI fixes mine.
  Job 6984381 (compute, 25 min) annotated Anton + Livia into `cohort-review` and the five O-family genomes (Anton's
  word through correspondence, 653701286) into `ofamily-private`, all production modules. **O-family: results and
  screens to Anton by direct message only, never in a channel, to astra or in `public`, until Oksana agrees.**
  Landed tonight (all pushed): b7177b9 example cohorts and downloads; 61722df astra round 1 (six fixes) + Sample
  editor upload/remove + "Neither file"; 2ffb86d double negative; 63ad2b3 Polygenic scores tab; 43caff4 score picker
  on the lead's `/api/prs/scores` (4d7b47f); 2308bf3 per-person blocks name the person and read their own ancestry
  (they all showed the first person's); 4e43179 one Drug Response tab in a comparison.
  Sent: round 2 to astra 653711493 (public pair, comparison report), no answer yet; private seven-person screens to
  Anton by DM 653715535 (cohort `c-a7c628d6` "Anton, Livia and the O-family" in `ofamily-private`).
  **Open:** (1) the seven-person comparison is 367 MB of HTML, >30 s to load: a design change (per-module pages on
  demand, or each person's details written once); Anton wants UI ideas as a picture, so bring a mockup with the
  proposal. (2) astra's round 2 findings. (3) the morning summary in `#just-dna-lite > comparison report` (public
  pair screens only there; O-family only by DM). (4) a rerun of the private comparison on the fixed code
  (job 20261222T001825Z-3e5bedb2) to check the two report fixes on it. (5) Sample details (lead's d6c37ef
  GET/PATCH .../details) not in the editor yet. (6) The lead's score search ranks curated scores first, so "height"
  lists BMI first: tell the lead.
- Test server: my API on 127.0.0.1:3917 from `.worktrees/cohort-ui` (check `/proc/PID/environ` before stopping it; never
  `pkill -f`). Screenshot scripts: playwright via `uv run --script`, chromium under the data disk's ms-playwright cache.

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
