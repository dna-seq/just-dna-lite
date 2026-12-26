# Report and UI builder notes

The state the seat's last holder left. State, not rules: the rules are the priming, `REPORT_UI_BUILDER.md`
beside this file. Everything before 26 December, with each day's landings: this file at commit 48774c5b.


## Now (2026-12-26, 13:35 CET)

- **Landed at 12:10 CET** (a338271c): species and reference genome filters and icons (#65, closed), the notice for missing
  default modules (#66 part 2; part 3, the installer trial's count, is open), the scroll hint, build codes out of the
  results, the rounded inverse, and a unit that says the study "does not say" whether it is per copy (gut 0.3.10).
- **Landed at 13:00 CET** (52c12515): a gene pair's section is introduced above its gene (`gene_pair_sections`, from the
  pair table's `category`), heritability that does not apply is said in words, and *How it was measured* compares two
  versions, never carriers with non-carriers, where the study is silent on the dose. Statin's F3 and F7 are done.
- **Landed at 13:30 CET** (a7e92942): a bar is scaled to its own table (`_effect_scale_key` holds the category); in a
  comparison a gene pair's section stands above everyone's results and each "result in full" link reaches its own gene
  (`_pair_anchor`); a study silent on the dose names no comparison group (the model reviewer's sentence).
- **Checks to reuse:** `runs/mainclick/look.py statin|gut|thr` clicks those pages in a browser; `runs/title-pages/
  intro.sbatch` redraws a comparison from annotations already made, with another worktree's code.
- **Next, small:** "What stands out" in gut gives 2.07 times the odds of alcohol-related cirrhosis without saying it is
  about heavy drinkers (VERDICT_gut_liver_teeth_0.3.10.md, no. 11).
- **Waits for Anton's word, never lands without it:** branch `key-finding` (worktree `missing-defaults`), a violet edge
  and "Key finding" label for rows a module flags `key_finding` (picture 655192239). Tested and rebased on main locally;
  origin's copy is the older base, since a force push is not in the grant. No module carries the flag until then.
- **Module pages:** `runs/title-pages/`: rows in `batch2.tsv`, `render3.sbatch`, then `handover.sh` copies a page to the
  curation hand-over folder only if the digest is the asked one and check-report has no failure. All eleven of the night
  are delivered; a new gut build and cognition 3.0.5 come next. Each delivery mentions the module seat and the model reviewer.
- A comparison packs its detail rows until opened: read a page in a browser, never by searching its HTML.
- The kit pin (v0.8.9) was not moved: `move-to-tag.py --take` rewrites the clone's settings, which needs Anton's word.

## State, 01:50 CET, 2026-12-26 (Anton away, unattended)

**On main:** module logos and icons, the score block, undecided genes, larger tabs with larger logos (2f11e219), and the
review fixes that waited for format 0.14 (ea1a7d75, 77a00654: mirror letters, evidence letters said once, statin's
unplaced *48 and *49, each prescriber text under its pair). The lead's freeze is over; format 0.14 is in (38ce022e).
The app from main was clicked on real data and by `scripts/ui_click/run.py`, and said in *bumps* (655148087).

**Worktree `main-click`** (detached at main, own `.venv` on format 0.14) is the environment for tests, page jobs and the
app: `runs/mainclick/serve.sh` (port 3948, scratch installation `inst2` with Anton's and Livia's genomes, cohort
c-f1cd1dee), `real.py sample|cohort|catalog`, `deep.py report|install`. Never lean on another seat's `.venv`: the lead
removed `bump-014` after landing while my tests ran from it.

**Next, in order**
1. statin_response 0.3.5 redrawn on main (job `title-statin035c`; the first page is handed over, 655124554): copy it over
   curation-seed-audits/cohort_pages_2100/statin-0.3.5.html and tell the module seat.
2. Statin's smaller template points (cohort_pages_1630/review_statin/VERDICT.md): F3 (gene pairs have no introduction or
   heritability), F6 (build tokens in the notes for authors), F7 (raw "Indeterminate" in a heading), F9 (sideways scroll). Thrombophilia's: a carrier's bar is scaled to another table's largest effect.
3. Ancestry: a tab per model with "About this model" (655034607, mockup 655037886), once `details` is served.
4. The queue and progress fields on the score page (655033073); more than 200 score ids is a 400.
5. Desk question 250 (a "By gene" tab) is open and still holds as written (read 26 December).
6. A position is about 2,300 px tall on a phone; drug response's "Marks the version" column; the assistant question
   does not say "partly inferred".
7. `cohort-ui` (branch ancestry-ring, landed as cecd4e20) stays: two API servers I did not start run from it.

**Drawing a module's seven-person page:** `runs/title-pages/render3.sbatch MODULE VERSION USER NAMESPACE URL`, with
`RENDER_TREE=<worktree>` for the code (default `main-click`) and `<module>.yaml` beside it. Never edit the tree a render
or a test job runs from. Report tests: `runs/final8/t14/part.sbatch FILE i n` or `rest` (tree `ui-notes`).

**Lessons**
- An annotation sometimes ends in a bus error (exit 135) on a compute node and passes on the second try; cause not known.
- A check that greps a comparison page reads nothing of its rows: they are compressed. Unpack with
  `deferred_rows.restore_rows` first, and split rows on `compare-row`, since a row holds nested tables.
- Splitting test_report_logic.py: list ids with grep on `^def test_|^class Test`, never `--collect-only | grep ::`.
- `done:` in a reply needs a message id, a bare commit id or a URL first.
- An `info:` or a seat's post does not wake an idle session at once: statin's request waited 90 minutes.

## Gaps found against Anton's list, ~03:15 CET, 2026-12-25 (his question: "have you checked if you implemented all ui improvements?")

- **Done 2026-12-25:** upload your own module (`OwnModule.tsx` in the Module Catalog; clicked on an empty installation, scripts in runs/ownmodule).
- **Done 2026-12-25:** store token, check and publish (`StorePublish.tsx`; clicked against a stand-in store, runs/ownmodule/stub, never a real one).
- **Done 2026-12-25:** Explain on a polygenic score (`ExplainScore.tsx`; clicked with a stand-in model, runs/explain, never a real one).
- **Done 2026-12-25:** a custom field in Details, added and removed (`SampleDetailsForm.tsx`).
- **Done 2026-12-25:** Run again for every kind of analysis (`lite_mcp/rerun.py`; scores clicked to the end, a comparison started and stopped, a prediction and an ancestry run tested, not clicked).
- **Done 2026-12-25:** the store account's rest: new account, new namespace, withdraw and bring back a version, its notes and logo (`registry_account.py`, `StorePublished.tsx`; clicked and tested against the real registry server run locally, runs/storeaccount, never the public store).
- **Done 2026-12-25:** the score chart with 106 scores (7a41431, for the paper's Figure 5). Left: on a phone the percentile labels lie over each other.
- **Done 2026-12-25:** a filter in every column head of the file tables and both pickers, over the whole data (the lead's af8deea and mine). Clicked: runs/tabulator/filter2.py.
- **Done 2026-12-25:** main's browser test (2f58464): run `scripts/ui_click/run.py` before pushing a change to a label, a route or a heading.
- **Done 2026-12-25:** "High" on a score says the published test also used age and sex (d60e36d, 654909122). The rating rule is just-prs's; the lead was asked to pass it on.
- **Done 2026-12-25 (654909122, 654910335):** the study's odds beside a person with no copy say the figure is about carriers; the scale no longer claims the module's highest figure; "Moderate" names every way to it; a score's curated reading is a sentence (`score_meaning`).
- **Done 2026-12-25:** filters on phone cards (runs/storeaccount/phonef.py clicks them).
- **Done 2026-12-25 (654947607):** the Family tab and Details follow the relatedness contract after its review; clicked on the branch's own Details route (runs/kinship/v2). When `exomes-kinship` lands: click it once more on a real cohort, Run included.
- **Done 2026-12-25 (654951430):** the Ancestry tab follows the next backend (branch `ancient-model`): the map, `downloadable`, short names; clicked on that branch's API with the public pair (runs/ancestry-map: serve.sh, shots.py, download.py). When it lands: compute the ancient mixture for the pair and look at a computed, an `edge` and an `outside` answer, none seen yet.
- **Mine, next:** the queue and progress fields once `job-limits` is on main (654903444: `queue_position`, `queued_behind`, `progress` {done, total, unit}, per sample too).
- **Waits on a branch:** chip files (`chip-input`);
  relatedness (`exomes-kinship`): the Family tab opened on "Not Found" on main, now hidden until the server has the route.
- **Asked, not built:** interactive ancestry map (654777454), Personal Genome Project cohort (654803875), queue and
  progress on runs (654842260, the lead's fields).
- Method: `runs/links/routes.py` lists API routes the UI never calls; `runs/tabulator/audit.py` opens every cohort tab.

## Owned (moved from the lead, 9f69ca7, 2026-12-21)

- **RM20, the comparison report:** step 2 done (07ef66c); the column-group layout landed (69d1e5b, pushed): one row
  per position, a column group per person, each person's details side by side; picture sent to Anton under 653510094
  (653518479), his population note answered (653518525). The expanded row was checked by tests only, not viewed
  (headless screenshot cannot click). Anton's follow-up (653527071, Evidence before the people) landed in 4d30ce1, pictured (653588295). Step 3 landed (4164957, 7cadc3a): the cohort panel in the new UI, built by a subagent, reviewed and viewed by me; picture posted (653601056). Layout A (cohort above, samples by folder) landed c12955e on Anton's pick (653604196). RM20 left: UI labels, a live demo comparison (needs a visitor identity).
- **RM14** (the report as its owner reads it) and **RM19** (variant biology; parked on just-dna-compiler S199).
- **The UI rewrite stages:** stage 1 and the first page of stage 2 are on main; the API's tests are `tests/test_api.py`.

## Small items to file or fix (unattended)


- `users/public` and `users/prod-review` runs used the retired HuggingFace coronary 2.0.0 (no genes, no studies):
  never use them for screenshots.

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
- Worktrees in `.worktrees/` (the kit's `bin/wt.sh`); one without a `.venv` runs on `cohort-ui`'s with `PYTHONPATH`.

## Seeing the new UI on this machine

`JUST_DNA_UI_DIST=<checkout>/ui/dist JUST_DNA_PIPELINES_ROOT=<main clone> JUST_DNA_API_PORT=3917 uv run python -m
just_dna_lite.api` from a worktree (build first: `cd ui && bun run build`), then Chromium `--no-proxy-server` on
`http://127.0.0.1:3917/?user=lm3-review`. No playwright in the venv, so no clicks: drive the flow through the API with
`curl --noproxy '*'` (quote the star).
