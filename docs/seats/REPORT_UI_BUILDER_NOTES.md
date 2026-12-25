# Report and UI builder notes

The state the seat's last holder left. State, not rules: the rules are the priming, `REPORT_UI_BUILDER.md`
beside this file.

## State, 15:55 CET, 2026-12-25

**Landed and posted today:** row links open on the person clicked (c60e23d0); `compare-report --pgs`; requested scores in
their module's tab with charts, no "Your genes and ..." titles, charts in a one-person report, "Not rated" for a score
whose record has no AUROC (0afcfe7b; Anton's 655013625, 655012903, 655013428, 655023406). Second seven-person report
posted (655024845) with pictures of the one-person charts (655024969).

**On the cluster:** `cohort-compare4` redraws the seven-person report with "Not rated" (runs/final8/compare4.log, output
`ofamily-final/comparisons-4`): click it through (`clicks/iq.py`, runs/seven-dm/check.py), zip it (`send/`), post it in
*comparison report* as promised (655024909). `title-*` draw three module pages for the module seat (655024125, runs/title-pages):
answer there with the paths and check results. All of these run from the worktree `single-charts`: no edits to its code
until they end. `cohort-ui` holds nothing unlanded.

**Next, in order**
1. The ancient DNA model: Anton said yes (654995592) and has the picture (655001237). It waits for the lead's review of
   `ancient-model`, then its reference file must be published. Module seat asked for intelligence scores in
   cognitive_intelligence (655001378, match counts 655007745).
2. Answers may come to 654990219 (invented factor V Leiden person, module seat) and 654990241 (pictures for Anton).
3. When the Ukrainian class ships (the lead's): show it in the open, "Ukrainian or a neighbouring population" with its
   probability, and correct the `Scope` sentence in AncestryTab.tsx and ancestry_section.html.j2, which says Ukrainians
   are missing from the panel. The lead answers Anton in *population detection*.
4. When they land: the new default prediction model (KronGenome 64bp 10x6h; click a prediction, post a picture);
   `exomes-kinship` (Family tab with *Run*); `ancient-model` (compute the ancient mixture for the public pair, look at
   `edge` and `outside`); `job-limits` (`queue_position`, `queued_behind`, `progress` in the runs tab).
5. Main moves to format 0.14 at 03:00 CET on 26 December (lead and correspondence): rebase before landing.
6. Waiting on the lead: chip-file routes, slow `GET /api/samples`. Not built: Personal Genome Project cohort as a
   download, a `vcf_sample` field in the UI. Optional: `_drug_rows` keeps only the first of two differing responses.
   Plain "High" in score tables waits on just-prs.

**Kits:** runs/drugpage (prep.py, render.py, shots.py: the seven-person drug page), runs/fvl2 (make.py, shot.py: the
invented person), runs/chartfix (y.py: draws a saved chart spec), runs/ancestry-map (serve.sh on 3925, mix.py).

**Lessons of the day**
- Splitting test_report_logic.py: list ids with grep on `^def test_|^class Test`, never `--collect-only | grep ::` (it
  gave an empty list, and each part then ran the whole suite on the login node). Stop when the id list is under 200 lines.
  Three or four parts at once take about a minute.
- `watchdog.py reply ID "done: ..."` needs a bare commit id first, not a link.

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

## State at ~02:30 CET, 2026-12-25 (read this first; "Open with the lead" and "Next" below still hold)

- **On main:** 1f4a5cd (pickers sorted on the server), 75ae186 (why twin and common-DNA figures differ), 502a7e4 (one
  sort arrow, Annotated tables tab, filter form on the computed scores). Anton's 654843388, 654843620, 654843768 answered.
- **Waiting on the lead (654854934):** land 2ae6996 (table route filters), or say yes to pushing it. The rest is on the
  local branch `ui-filters-next`: 2ae6996's copy, then beb4a2d (picker routes take `filter`, funnels in the pickers, 5
  tests). Never push it before the lead's yes. When 2ae6996 is on main: cherry-pick beb4a2d, build, click, push, and
  post the pictures of the filters on the module tables and the trait list to Anton.
- Not built: filters on the phone's cards.
- Browser scripts: `runs/tabulator/`: `serve.sh` (port 3920), `filter.py BASE OUT pickers|tables`, `one.py`,
  `partA.py`. Two status tests fail when `JUST_DNA_PIPELINES_ROOT` names another checkout; run them without it.

## State at ~01:10 CET, 2026-12-25, after the restart

- **Done and on main:** 861a994 (a row link holds its row; study estimate at three digits; "the module gives no unit"),
  38805cb (positions no one's file gave a result for: `unread_for_everyone`, manifest `unread_by_everyone`), fc9507b
  (a comparison's shared text names the people; whom the module table is for), ec18312 (trait picker in Tabulator). Items 1,
  2, 3 and 5 below are closed. The lead renders Bones and Lipid from 38805cb.
- The Bones page is `module-review-bones5` (not `-bb1`). Fresh renders of Bones, Sleep (seven people) and Skin (two):
  check-report 0 failed without page widths; "(how chosen)" whole at 1280 px (x 959 to 1263).
- **Not seen in a browser:** the "gives no unit" line (no such row on Bones or Sleep).
- **Open with the lead:** `GET /api/samples` asks Dagster once per sample (`samples.read_details_many`): 7 s quiet, 46 s on
  a busy node for 268 samples, and a cohort link shows nothing meanwhile. Asked whether I take it (654837287).
- **Next:** the chip screens once `chip-input` is on main (contract: item 4 below); column filters on the file tables once
  the filter commit lands (grammar in the lead's 654829030); the Family tab on the real seven once `exomes-kinship` lands.
- Tests: `test_report_logic.py` takes over 110 s whole on a busy node; four parts by test name side by side take under 60 s.
  A seven-person render takes 2 to 4 minutes: run it in the background, or on a compute node.

## State at ~01:15 CET, 2026-12-25 (Anton present, restarting the session)

- **Anton's rule (654826364, in CORRECTIONS.md):** a picture from invented data carries a bold red "Not real data:
  invented" banner on the picture itself. Answered.
- **Next, in order (the lead's 654826264 and 654826512):**
  1. **Bones 0.1.1 HELD:** position links in "Each person's counts…" land far from their rows (LTBP3 24,813 px off,
     FOXP2 lands on the carpal tunnel table). Likely the anchor hold / grid drawing; reproduce with
     `scripts/report_links_land.py` on the bones comparison in `data/output/users/module-review-bb1/comparisons/`.
  2. **Sleep:** the lead's "(how chosen)" note was at 0add47f, before 495c690 (verified fixed there): tell it. Still
     to fix: "Study estimate" shows 1.04702×: apply `_headline_number` (three significant digits) there too. Bones:
     effect lines with no unit ("-0.014, 1 copy") where the module gives none.
  3. **Unread by everyone:** per section a fold "Positions no one's file gave a result for (N)" (gene, rsID, tier,
     phenotype from the lead table; each person's reason from `{module}_unread_sites.parquet` in
     `COVERAGE_REASON_TEXT` words, else "not recorded why"); heading count and trait index include them, said apart.
     Bones' rs4988321, rs2696531, rs12260159. Ask the lead to record them in the comparison manifest for check-report.
  4. **Chips UI**, on the lead's contract: listing `input_format` + `input_kind` ("sequencing" | "chip"),
     `GET /api/samples/formats` (labels) for the editor's accepted files.
  5. **Trait picker in Tabulator:** built (`TraitPickerGrid.tsx`, uncommitted in the worktree, tsc and build pass);
     the click script `runs/tabulator/trait.py BASE OUT c-d75170d3` timed out finding the Polygenic scores tab: run
     again (server `runs/tabulator/serve.sh`, port 3920), view, then commit and post.

## State at ~00:50 CET, 2026-12-25 (Anton unattended since ~00:45; read this first)

- **Pushed since 00:10:** 495c690 the three sleep items (viewed, sent to the lead 654814896); 2accec5 check-report
  matches a row within its module (the 50 failures were the checker's: 31,845 passed, 0 failed on Anton's all-module
  report; lead told 654822688); 4caac62 the Files tab on a phone (posted 654823175).
- **Everything left waits on the lead:** the table `filter=` parameter (then column filters), the `exomes-kinship`
  backend (then validate on the O-family seven in `module-review-sleep6` and the report's relatedness table), the chip
  upload and its format field (then the chip screens), `lat`/`lon` (then the map). No question waits on Anton.
- Not asked, could fill a quiet turn: the trait picker (634 traits) in Tabulator.

## State at ~00:10 CET, 2026-12-25 (Anton present; read this first)

- **Pushed 611b64b: the relatedness UI** (Anton's 654806066, urgent; the lead's 654808743 items 1 to 3, contract 654808963):
  Details family fields, role labels on cards and chips (`FamilyLabel`), the cohort's Family tab (`KinshipTab.tsx`).
  Built on a stub, since the backend (branch `exomes-kinship`) is not on main yet. Pictures posted under 654806066
  (654811818). I asked the lead (654811885) to have the backend serve `family_role`/`family_id` on `GET /api/samples`.
  Scratch: the data disk's `runs/kinship/` (`stub.py PORT`, the API with the contract's routes stubbed in front, a
  made-up seven-person family; `shots.py BASE OUT`). Server stopped.
- **Anton asked (654814418) whether relatedness was validated on the O-family: no, the backend is not pushed anywhere; answered (654814605), asked the lead for a run on the seven (module-review-sleep6 has them). The stub's red rows were invented; label invented data as such in pictures.**
- **Chip files (Anton 654817654):** claimed the UI half (654818073). just-vcf 0.1.0 reads 23andMe etc. already; the lead owns upload suffixes, normalization and restoration-off for chips. Waiting for its listing field naming the format; then: editor accepts chip files, card says the kind, chip results say they cover tested positions only.
- **When `exomes-kinship` lands:** click the Family tab, Run and Details through on real pairs (not the stub); style the
  comparison report's relatedness table (item 4) once the lead's template has it.
- **Sleep items done (495c690), viewed on the pair and posted to the lead (654814896).** Next: column filters, check-report's 50 failures, the map.

## State at ~00:00 CET, 2026-12-25 (Anton present; read this first)

- **Pushed tonight (topic `large tables`, each with pictures):** ab68846 Files tab tables in Tabulator (654804251);
  2de163d By score in Tabulator, phone cards name each person (654805941); 2afd505 score picker in Tabulator, loaded
  as it scrolls (654808188); 0added0 a By score row opens its distribution chart, every app chart drawn with the
  report's look (`ui/src/components/prsChartLook.ts`), interactive, posted under Anton's ask (654809238).
- **Waiting on the lead:** `filter=<column>:<op>:<value>` on the three table routes (its 654805276; ops `contains`, `eq`,
  `gt`, `lt`, `ge`, `le`, `null`, `notnull`; I answered 654807856: text header filter sends `contains`, number `eq`).
  When it lands: Tabulator `headerFilter` on `DataGrid.tsx` columns, `filterMode: "remote"`, pass them in `TableAsk`.
- **Next, in order:**
  1. **Three sleep template items at 0add47f** (the lead's 654805276, promised): "(how chosen)" box runs off the right
     edge at 1280 px (x 1168 to 1472); person cards print "(+0.013 per copy in the study)" with no unit and the words
     "effect allele"; the Technical details fold shows "odds ratio (OR)" and "gwas-lead" without saying for whom.
  2. Column filters once the lead's parameter lands.
  3. check-report's 50 failures on an all-module single report (item 2 of the old list below).
  4. The map, when the lead serves `lat`/`lon`.
  5. Maybe: the trait picker (634 traits, `PrsTraitPicker.tsx`) is a large plain table too; not asked.
- Scratch: the data disk's `runs/tabulator/` (`serve.sh` port 3920 over the main clone's data; `shots.py`, `prs.py`,
  `picker.py`, `legend.py` click scripts, each `BASE OUT [COHORT]`, cohort `c-d75170d3` of user `cohort-review`).
  Server stopped.
- Small, to fix: on a phone the Files tab's *Data files* heading breaks into "Dat / a / files".
- Relatedness (Anton's 654806066) is the lead's (its 654805589); not mine unless asked for the UI.

## State at ~22:15 CET, 2026-12-24 (Anton present again since ~21:50; read this first)

- **Pushed 9e24f14: species icons, option B** (`ui/src/components/SpeciesIcon.tsx`, generated from the data disk's
  `runs/species-icons/src/`; licences in `ui/public/third-party-notices.txt`). Shown in editor rows, banner, cohort
  chips, details form, Catalog. Posted under Anton's pick (654798306). Scratch installation with eight species:
  `runs/species-icons/inst/` (`serve.sh`, port 3919), click script `runs/species-icons/shots.py`.
- **The writer's documentation pictures: sent** (654800960, ten JPGs; facts on the old features answered in 654797283).
  Scripts `runs/doc-shots/shots.py`, `retake.py`; Anton's single report at today's code `runs/doc-shots/single/`.
  Re-scored the cohort's eight PGS ids (job 20261224T210511Z-f71e45b4) because its old cohort job had gone.
- **Next, in order:**
  1. **Tabulator in the app** (the lead's 654797111, Anton's word "let's rebuild large tables to tabulator"; answered
     654799697): 6.7.1 bundled as an npm dependency of `ui/` (Anton's word relayed is the go for the dependency), one
     Solid wrapper; data-file viewer (`PagedTable`, remote mode on the existing routes) first, then By score, then the
     score picker; cards under 600 px; extend `scripts/ui_click`'s click-through.
  2. **check-report on a single report of every module: 50 failures**, `ancestry` and `bars` on variants several modules
     list (rs429358, rs7412, rs10455872, rs738408): it seems to pair a row with the same variant's row in another
     module. Pre-existing (the 07:50 report of the same sample failed them too). Log `runs/doc-shots/single-7021882.log`.
  3. **The app's live score chart puts a person's label over the percentile marks** (picture 8 of 654800960): give the
     app the report's `_percentile_labels_on_top` treatment, or ask the lead to apply it in the served spec.
  4. The map, when the lead serves `lat`/`lon`.

## State at ~22:00 CET, 2026-12-24 (Anton away, unattended since ~21:15)

- **Pushed a2744f8: a module's gene types inside its own tab** (Anton's 654775740, done; posted with five pictures under
  it, 654796458). Longevity genetics and the statins module hold their pairs; the shared tab lists links. Also fixed: a
  result block (`article[id]`) had no scroll margin, and the tab bar's height was not measured again when the topic
  list made it wrap (now a ResizeObserver on the bar). Render at a2744f8: the data disk's `runs/gene-types-home/`
  (`pair.sbatch`, `click.py PAGE OUT`), check-report 45,535 passed, 0 failed.
- **Answered the curation lead (654791838):** the dose of a unit cut at its first comma is not lost; *How it was
  measured* reads the whole unit and the bar counts copies. Offered to test units naming a dose in other words.
- Anton's PLINK question was answered by correspondence (just-vcf roadmap link); nothing of mine.
- **Next:** the map (item 6) still waits on the lead's `lat`/`lon` (654785680; origin had no such commit at 21:55).
  Meanwhile species icons, option B (decided by Anton, 654772518; block below at ~21:00), `unattended`.

## State at ~22:45 CET, 2026-12-24 (Anton present; read this first)

- **Pushed 7a9afd5: the Ancestry tab, items 1 to 5 of the lead's 654778202** (the report has 1 to 4; on a phone it
  still stacks by model). Posted to `population detection` (654789677, pictures 654789478 to 654789585). Asked the lead
  (654785680) for three optional API fields: `groups[].short_name`, `groups[].lat`/`lon`, a per-model `headline`. The
  UI and the report read them where present (`shortName`/`short_name`, `headlineOf`/`headline`), so nothing to change
  when they land except checking the pictures.
- **Next: the map (item 6)** once `lat`/`lon` are served: a world outline bundled in the page (Natural Earth 110 m land,
  public domain, equirectangular SVG path, no tile server, no npm dependency), a marker per panel population, each
  person's nearest highlighted; in the app tab and in `ancestry_section.html.j2`.
- **Then Anton's 654775740:** each module's gene types also inside its own module tab, the shared tab linking to them.
- Scratch seven-person instance: the data disk's `runs/ancestry-fold/` (`out/seven` symlinks to the lead's final7
  samples, `input/seven` empty VCFs, cohort `c-0000a7a7`); start the API with `JUST_DNA_PIPELINES_INPUT_DIR`,
  `JUST_DNA_UI_DIST=<worktree>/ui/dist`, `JUST_DNA_PIPELINES_OUTPUT_DIR`, port 3918; `shots.py BASE OUT` clicks the tab,
  `report_section.py OUT.html` renders the report section. Server stopped.

## State at ~21:45 CET, 2026-12-24 (Anton present; read this first)

- **Pushed to main today, evening:** bdc8d81 (Skin Hair colour: "no stated rule for two copies" names no genotype
  model), 0add47f (a tap on a row opens it; a tap on a person's cell opens it on them; `runs/tap/tap.py`, 6 of 6 at
  390 px). Lead told (654779561); it re-renders skin and thinking.
- **Landed and pushed: ab3913a** Livia's topic list per tab (fixed on the right from 1280 px, a fold at the top below;
  headings stop under the sticky bar, whose height counts only where it sticks); `runs/topics/topics.py PAGE OUT`, 17 of
  17. **6d651cf** a cohort's Reports tab lists the latest three comparisons, then *Individual reports: one part per
  person* (Anton 654781009, answered 654782845). Livia has pictures and the whole page zip (654784807).
- **Next, the lead's wait 654778202 (taken, 654779688):** the Ancestry tab, app and report: fold model text to one
  line, short population names (`short_name` from the API, the lead adds it), hide mixture shares under 1 %, a
  distance gauge against `distance_threshold` for everyone, one compact card per person on a phone; then a world map
  with markers (`groups[].lat`/`lon`, drawn outline bundled, no tile server).
- **Then, from Anton (654775740):** each module's gene types also inside its own module tab (the shared tab stays and
  links to them). Promised to Anton in 654777937. The fixed cohort page went to Livia's thread (654784807).
- UI screenshots for Livia posted (654780655): `runs/topics/ui_reports.py BASE OUT` (Chromium needs the proxy for the
  CSS: pass the cluster proxy from `~/.bashrc` as `--proxy-server`, bypassing 127.0.0.1).
- Answered the curation lead on which fields the report prints (654777503).
- Open as before: desk #250 (By gene tab); species icons option B (not started); the lead's three non-holding items
  (tip off the edge at 1280, sideways scroll at 1280, "your DNA file" on a cohort page).

## State at ~21:00 CET, 2026-12-24 (Anton present; read this first)

- **`cohort-ui` is on main: 654a7a2** (77 commits, fast-forward, Anton's "finalize it"; desk #249 answered and done;
  940 tests passed, UI built). Backup branch `cohort-ui-before-rebase-1224` deleted. Keep working on `cohort-ui`,
  rebasing on main.
- **Next, decided: species icons, option B** (Anton 654772518: "b is better"): two-tone Phosphor icons (MIT) in a
  disc tinted per species; mouse and rat share Lucide's `rat` (ISC), told apart by colour. Mockup and sources:
  `runs/species-icons/` (`mockup.html`, `src/`). Key on the API's resolved `species_id` (module: manifest species or
  genome_build through the assembly table; sample: its details); an unrecognised species gets a neutral icon, never
  human (curation lead 654771223). Places: sample card, Details species choice, cohort member chip, Catalog species
  filter. Licence lines in the UI's credits. Post pictures under 654771481.
- Open: desk #250 (By gene tab) waits on Anton; Livia's page (654727823); the lead's ancient-DNA model, and Anton's
  PLINK point forwarded to it (654771069): show what lands in both Ancestry tabs.

## State at ~19:30 CET, 2026-12-24 (Anton away, unattended; read this first)

- **8541f0f: catalog descriptions open whole by *Read more*** (item 7's "cut mid-sentence"). Clicked by
  `runs/catalog-more/shots.py BASE OUT` (34 cards, 11 cut at 1366 px, 17 at 390 px, each with its button);
  posted 654754089 to 654754216. Not handled: a window resized after load keeps the first measure.
- **0956b59: the report HTML has an Ancestry tab** (Anton's 654757606): `annotation/ancestry_report.py` +
  `ancestry_section.html.j2`, single and comparison; check-report 39,702 passed on the pair
  (`runs/ancestry-report/out2/`). Posted 654761892, 654762088.
- **Anton's "Yes, publish to hf org" (654755804)** answered a post this seat cannot find; asked him and the lead whose
  question it was (654758021). If it was this seat's, do what he names.
- **ad24f5d: Ancestry tab in colour** (Anton's 654753649, commercial pages "more colorful"): a colour per group per
  model, region headings from the new `Group.region`, mixture stacked bar, phone share on its line. Posted 654757230 to
  654757428 (lead told of the backend field). Scripts: `runs/ancestry-ui/real.py`, `runs/ancestry-colour/phone_block.py`.
  Not built: a map (no map library loaded); offer it if Anton asks.
- Stale items checked and closed: the phone tables landed in c5e48c4; `pair_diff` lives as `scripts/report_pair_diff.py`
  (c311798); the chart label and phone picture faults are fixed (`_percentile_labels_on_top`, `phone_spec`).
- Still open as in the block below (push, By gene tab, Livia's page, the fourth ancestry model).

## State at ~18:45 CET, 2026-12-24 (Anton away, unattended; read this first)

- **The lead's four holds (654730635): f3f00be, verified on the render at f3f00be** (`runs/final7/fixed8/`, 141,595
  passed): badge counts read only, units whole (36 keys, none cut), Hair colour sorts for all 7, acne "at most 85 %" in
  words. Answered with the "to follow" answers (654737163). The lead renders thinking and skin from the tip.
  Check scripts in `runs/final7/`: `holds4.py` (items 2, 4), `gridprobe.py` (badges in drawn grids), `hairsort.py`
  (scroll to draw lazy grids, then sort), `folds.py`. Grids draw only near the window: scroll before probing.
- **Done:** the key's whole unit has its test (`test_the_key_names_a_unit_with_commas_whole`, fails on the old
  `short_unit` key). **Open:** Desk #249 (push) and #250 (By gene tab) wait on Anton;
  rebase again if main moves. Livia may want the page itself (offered, 654727823). The lead's ancient-DNA model as a
  fourth ancestry model: check the tab shows it once on main.

## State at ~17:30 CET, 2026-12-24 (Anton away, unattended; read this first)

- **18:00: `cohort-ui` rebased onto origin/main a1213bb**, 66 commits, fast-forward again; 832 tests passed, UI builds.
  Conflicts: issue 50's `in_clinvar` kept inside the branch's At a glance (heading "Variants listed as
  disease-causing", "its module marks" / "Its module lists" when not ClinVar's); `human_links` filters kept with
  `badge_glossary`. Old tip kept as branch `cohort-ui-before-rebase-1224` (delete once pushed). Desk #249 updated
  (comment 8038328363). Commit ids above this line are pre-rebase. Livia's bold "In <module>" line: 1366aa0 (now c4a8b18).

- **The ancestry backend is on main (07070a8).** bef6557 fits the tab to it, clicked against the real API. Posted to the
  lead (654717253) and `new ui` (654717340). Scratch worktree removed, API stopped. Not clicked: a Run from the tab.
  The lead wires an ancient-DNA model in as a fourth model (654714923): when it lands, check the tab shows it.
- **Livia's three:** a52bcab (no "They differ at"; "Also in" bold), c7de1c8 (tab renamed *Gene types: positions read
  together*). By gene tab: [desk #250](https://github.com/longevity-genie/desk/issues/250), default: build it after the
  open cohort-page fixes; the lead asked the same (654714619), aligned (654722097).
- **21f6d14: Close on a phone keeps its button in view** (keepInView compared with a tab bar that had scrolled away). Found
  by `click5.py` at 390 px; checked on a patched copy (`runs/final7/patched/`, `close_check.py`), 457 px down in all three
  Lipid tables. 4b (tall row link on a phone) not checked: no visible row link on Lipid at 390 px.
- **Render at 21f6d14:** job 7018027 into `runs/final7/fixed7/` (`fixed7g.sbatch`). Then `click5.py` (absolute path!),
  pictures of the heat map and an "Also in" line, post to the lead under 654699912 and for Livia in `comparison report`,
  and send the zip as 654701359 did if she wants the page.
- Module text items (the "per copy of T" tail, "comes", stray ")") are the curation seats'; none is in report code.

## State at ~17:00 CET, 2026-12-24 (read this first; the 15:00 block below still holds where not replaced)

- **The lead's 654699912 done in 65bf301** (headlines at most three significant digits, `effect.study_value` in the
  manifest; no "your" on a cohort page, check-report's `_check_comparison_your`, 1,786 hits on the morning's
  corrected page; a column's (i) never sorts). Replied 654705874.
- **The lead's "to follow" items done in a655276**: mirror-letter bar says "whichever strand", key names it; a
  study-figures-only table gets *How to read the effect column* (`effect_study_key`); "(how chosen)" on tap and Tab;
  Close keeps its button in view, help names both buttons; a tall row link aligns to its top. Not done: the "only ,
  per copy of T" tail (module text) and "GWAS meta analysis" gloss.
- **Ancestry tab against the real backend: taken (654710038), not started.** The lead's 654709595 lists seven
  differences from the contract on branch `ancestry-models` (tip 6601f94, local, not pushed): cohort GET
  `{cohort_id, members: [{sample_id, species_refusal, models}]}`; population `result.ranked` (+ `broad_group_name`,
  `note`; fine model `broad_groups`, `distance_threshold`, `sites`; superpopulation has `distance`/`close_to_panel`
  null and `confident`); mixture `result.shares`, `markers{in_table,used,called,restored,absent,unreadable}`,
  `absent_read_as`, `intervals`, `converged`, `note`, `reading` (the mandatory sentence); models list adds `version`,
  `artefacts`; POST without `models` runs all installed, 400/409/404 as listed; cohort job `skipped`/`partial`;
  `stale: true` still served. Must-have: with `close_to_panel: false` the "not close" line above, list headed
  "nearest populations", probabilities muted (fine model: CEU/GBR 0.92 Anton, Tuscan 0.89 Livia). Try it: merge or
  check out `ancestry-models` into a scratch worktree with this branch's `ui/`, the two public genomes under
  `cohort-review/` have `ancestry.json`; `runs/ancestry-ui/shots.py` without `page.route`; post real pictures to the
  lead and in `new ui`.
- **Render round for lipid and skin:** job 7017202 (pending on the 320-core cap at 17:15) renders at 890b3d3 into
  `runs/final7/fixed5/` (script `fixed7e.sbatch`). Then: `runs/final7/click5.py PAGE OUT` on the login node under
  `nice -n 15` (`uv run --script`), pictures, post to the lead (the module seat's round) and in `new ui`/`comparison
  report` with screenshots.

## State at ~15:00 CET, 2026-12-24 (Anton present since ~14:15)

- **Branch `cohort-ui`, not pushed** (desk #249 waits on Anton; it needs a rebase onto origin/main first: issue 50's
  fbecd77 and the 0.13.1 / registry 0.43.6 bumps are there). Today's commits on it, newest first: b019842 (README
  heritability cell naming several traits gives a named bar each), d434a35 (**Ancestry tab**), 427154f (in-row links
  land: capture phase; `measured_unit`; GWAS in words), d5b73c7 (tier help names no fixed scale; README tier key as a
  list item), c592c45, 60e88ac (anchor hold until the page stops growing; heritability.csv `bound`), c1d4f53 (link
  landing, escaped caller markup, units, per-G-allele, bounds), lead's checks 3925c32 and b9941a9, 4b20dd7 (cohort
  New analysis by species).
- **Corrected seven-person page sent** (427154f, 0 failed of 141,594, 21 tabs clicked, 14 of 14 in-row links):
  under Livia's ask (654701217) and by DM to Livia, Oksana Lobko, Winternewt, Anton, lead (654701359). Files:
  `runs/final7/send2/`. Anton told of the morning copy's faults (654674921). **Livia's feedback on it is next.**
- **The lead's 654699912 (first, before the "to follow" items):** (1) rounding, its word: a headline or collapsed
  cell shows a multiple at **at most three significant digits** ("1.05× the odds"), never fewer than `_effect_number`
  needs to stay on the source's side; the study's digits (up to six) stay in the row's details and the manifest;
  update CLAUDE.md's "An as-reported value keeps the study's digits" to say where. (2) On a cohort page no sentence
  about a person says "your": "Son 2: your DNA was read here…" in a cell, "your report" in the counts fold; extend
  check-report's "says 'your'" check to cells and folds. (3) A click on a column's (i) also sorts the column: stop
  it. Then one render round for lipid and skin (b019842 already fixes the unnamed lipid bars).
- **Lead's open "to follow" items (654697630, 654690472), not done:** grey bar on strand-unresolved heterozygotes;
  lipoprotein(a) effect-bar fold; "(how chosen)" by tap and keyboard; Close and phone jump offsets; the "only , per
  copy of T" tail (module text); unrounded 1.04702× (the report keeps study digits by design: needs Anton's word).
- **Ancestry tab (d434a35)** built on the lead's contract (654694787) against made-up answers: when the lead's
  branch `ancestry-models` lands, run `runs/ancestry-ui/shots.py` without the routes faked (remove `page.route`),
  fix moved fields, post real pictures. Posted with made-up pictures (654698832). Ancient DNA: answered Anton by DM
  (654696886); correspondence downloaded AADR, the lead's agent builds the model.
- **Other species:** Anton "go all in" (654690578); the lead and correspondence run it; 0.14 not released (PyPI
  0.13.1). My part: the UI already follows species.
- Link check: `uv run --script scripts/report_links_land.py PAGE [--rows-only]`; playwright fails on compute
  nodes ("Connection closed while reading from the driver"): run it on the login node under `nice -n 15`.

## State at ~13:30 CET, 2026-12-24 (read this first)

- **c1d4f53 on `cohort-ui`: the cohort-page faults** of the lead's 654662229, 654666312, 654668626 (link landing,
  raw caller markup, unit cut at a comma, per-G-allele units, heritability bounds, tier legend, small wordings), on
  the lead's cherry-picked checks 3925c32 and b9941a9. Told the lead (654671554), who gives it to the module seat.
- **The seven-person page sent this morning** has 232,330 tags shown as text and 511 contradicting study cells
  (`runs/final7/sent-recheck.log`). Anton told in `comparison report` (654674921), with a picture. **Corrected page:
  `runs/final7/fixed/` (job script `fixed7.sbatch`), 0 failed of 141,594, 21 tabs clicked
  (`runs/seven-dm/check.py`). Open step: when `runs/final7/fixed-check/links.log` ends with no MISSED, zip it and
  send under 654674921 and by one direct message to Livia, Oksana Lobko, Winternewt, Anton and the lead, as 654617447
  did.**
- The curation lead added a `bound` status to `heritability.csv` (654670471): read it in `estimate_bar` (words only,
  like the README path's `_HERITABILITY_BOUND`). Not done.
- Branch needs a rebase onto origin/main before the push (desk #249; issue 50's fix fbecd77 is there).
- Context was past 300k at this point: reset after the send.

## State at ~11:00 CET, 2026-12-24 (after a /clear; Anton away, unattended; the "11:45" heading below was written at ~10:40)

- **The curator's `short` cells (f2607f68, 654640559) render where asked**: Lipid's three twin lines read "Good cholesterol,
  twin study" and so on; answered with a picture (654643427). Pair at `runs/heritability-bars/pair5/` (job script
  `pair5.sbatch`, picture script `shot_short.py`). No code change: `estimate_bar` reads `short` since fdbe875.
- **A cohort's New analysis by its members' species** (this commit): Compare refused naming a member whose species has no
  modules, or samples of two species (the API's `comparison_refusal`); scores and modules run for the members that can,
  the item naming those left out, turned off when none can. Pictures `runs/cohort-species/*.png` (script `shots.py`,
  `picker.py` over the scratch installation `runs/ui-click/run-20261223-205737`, cohorts "Human and dog", "Dog alone"
  made there); browser step `06c-other-species` checks a dog's cohort.
- **Chat questions to Anton, unattended check**: nothing filed. The drop-down box (654432769) is a taste choice with the
  searchable list built, default stands; the six mockups (654279987) were mostly built since; Livia's "cut column" was
  done (the numbers fold removed). Only desk #249 (the push) waits on him.

## State at 11:45 CET, 2026-12-24 (read this first; the 09:10 block below still holds)

- **Branch `cohort-ui`: 39 commits on origin/main f6dcfce, not pushed** (desk #249's command unchanged).
- **Zenodo import in the new app landed (a7fc9aa)**, posted with six pictures in `new ui` (654639137): the Sample
  editor's form, `POST .../zenodo-imports`, a `download` job with `zenodo_url`, `samples.import_zenodo_record`;
  per-record download cache (the flat one gave two records' `genome.vcf` one file: test fails on it); the old app
  accepts a DOI too. Clicked against real Zenodo with the data disk's `runs/zenodo-ui/click_import.py` (a scratch
  installation there; the browser needs `--proxy-server` with a localhost bypass, or the CDN stylesheet is missing).
- **Phone tables in About cohort and Sequencing quality landed (c5e48c4)**, posted with three pictures (654640348):
  `phone-labelled` tables get `data-label` / `data-empty` per cell, CSS under 768 px in `global.css`'s last block.
  Script `runs/app-phone/tables.py BASE OUT USER COHORT SAMPLE` (read-only). To serve this worktree's build over the
  main data: `JUST_DNA_PIPELINES_ROOT=<main clone> JUST_DNA_UI_DIST=<worktree>/ui/dist python -m just_dna_lite.api --port N`.
- **Next:** a cohort's New analysis items by its members' species; then a view of a run's module results (the new
  app shows none; the lead's "a `partial` model result in the views" has nothing to land in until it exists, and no
  published module carries a model as of 2026-12-24 morning: reordered by me, say so to the lead when it lands).

## State at 09:10 CET, 2026-12-24

- **Branch `cohort-ui`: 35 commits on origin/main f6dcfce, not pushed** (desk #249's command unchanged).
- **Final seven-person report sent** on Anton's ask 654505393: under it in `comparison report` (654617372) and by
  direct message to Livia, Oksana, Winternewt, Anton and the lead (654617447), zip from the data disk's
  `runs/final7/send/`. Rendered at f10be85 (job 7013479) over job 7013022's annotations: the 20 just-dna-seq store
  modules at their latest in the run's own installation (`runs/final7/inst/`, `install.py`); check-report 41159
  passed, 0 failed; 21 tabs and every At a glance link clicked (13 needed a longer wait, all land); 390 px: no table
  in an opened row wider than its box (`runs/final7/check/phone_rows.py`). Not built: the starting chance (curation).
- **Landed today on the branch:** 2f79271 (phone cards in an opened row, no "The Your ... module", the dot's axis
  labelled; the lead relays to the module seat), 6d2bde6 (comparison manifest `rows` and cell `data-row` /
  `data-person` for the lead's checker; told it 654611824), f10be85 (an empty cell is no line of a phone card).
- **Next:** the lead's list (Zenodo import in the new app, a `partial` model result, a cohort's New analysis by
  species, the phone tables in About cohort and Sequencing quality).
- Never set `HF_HUB_OFFLINE=1` for a run that scores: just-prs's `prs-percentiles` cannot be fetched then.

## State at 08:30 CET, 2026-12-24 (read this first; the 07:30 block below is history)

- **Branch `cohort-ui`: 28 commits on origin/main, not pushed** (desk #249, Anton's move). New since 07:30: fdbe875 and
  b8008f2 (heritability from `heritability.csv` with the README as fallback, words-only for a share of the inherited part
  and `one_region`, a short note beside each bar; the reviewer's four items), 7aee393 (score charts: percentile labels
  on top, a phone picture, names over each number). Report tests: 550 passed.
- **Landed by the lead:** the Catalog-step fix as 8197e2d on main; the worktree `catalog-step` is removed. The lead
  rebuilds cognitive, sleep and bones pages from b8008f2 for the module seat.
- **Posted:** chart pictures under 654504190 (654582528, then the fixes 654595033); asked the curator for `short` cells
  naming the trait on Lipid's three twin lines (654595170). heritability.csv **will not ship**: the module seat's
  polygon rehearsal shows the registry keeps only the files the format names (654589954); the README stays the source.
- **Next: the final seven-person report on the newest modules.** 12 installed modules are behind the store (cancer,
  cardio, lipidmetabolism, longevitymap, pathogenic, pharmgkb, skin_looks, sleep_rhythm_quirks, statin_response 0.2.2 to
  0.3.0, superhuman, thrombophilia, vo2max), and newer modules (bones_joints_pain, cognitive) are not installed. My
  default: a separate installation for the run (its own output and modules folders), never the shared
  `data/interim/registered_modules`, install the store's latest there, annotate the seven on SLURM, render, `click.py`,
  check-report, then post to `comparison report` and send by direct message to the same people as last time (654505393).
  Not started.
- Seen, not fixed: a report opened on a hash in headless Chromium shows the page header blank above the tab bar
  (`runs/heritability-bars/shots/lipid.png`); the same page opened plainly shows the header (`top.png`).

## State at 07:30 CET, 2026-12-24

- **Branch `cohort-ui`: 25 commits on origin/main, not pushed** (desk [#249](https://github.com/longevity-genie/desk/issues/249)
  is Anton's move). The tooling seat added no rule (654585365): the refusal was right, the family's data had been in two
  notes commits (rewritten). Never write the family's results or names anywhere tracked.
- **Done this session:** chart pictures posted under 654504190 (654582528), with two faults named: Livia's label sits on
  the 50th and 75th marks; on a phone the still chart is too small and the number row loses Anton's name. Not yet fixed.
- **The lead's browser-test failure (654581641): fixed in 4056da9 on branch `catalog-step`** (worktree
  `.worktrees/catalog-step`, from origin/main 184f43a). The cause was the empty-search sentence 899c17a reworded, never
  the store's speed. The full click-through passed here; handed to the lead to cherry-pick (654585131). Remove the
  worktree once it is on main.
- **Heritability from `heritability.csv`, uncommitted in the worktree when this was written** (`report_logic`:
  `heritability_estimates`, `estimate_bar`; template: a words-only row for `share_of_heritable`, a fold with each
  figure's note and PubMed link). The README stays the fallback; a README spots cell stating a share "of what is
  inherited" is now words only too (`_SHARE_OF_INHERITED`). **Published modules do not ship the file** (store 404 for
  eyes_ears 0.3.2; curation keeps it in `modules/<name>/`, beside `spec/`, so a publish from `spec/` leaves it out):
  asked the module seat (654585338). Render with the curation files linked in: `runs/heritability-bars/render_pair.py`.
- **The lead's four items from the module seat's reviewer (654585166), built in the same uncommitted change:** the bones
  67 % (above); the no-size note reworded so it agrees with sized headlines; the tier pointer now quotes the README's
  own tier paragraph (`readme_tier_text`) or says the module does not explain its letters; the sort hint shows only where
  a grid is drawn (`html.grids-on`, `markGridsOn`). To do: run the four report test files, commit, tell the module seat
  the commit (the lead rebuilds both pages from it), and post pictures.

## State at 06:45 CET, 2026-12-24

- **Branch `cohort-ui` was rebased onto origin/main 72a5028 (06:00) and now holds 24 commits; nothing is pushed.** The push waits
  on Anton, desk [#249](https://github.com/longevity-genie/desk/issues/249) (its command still works: `git -C <worktree> push
  origin HEAD:main`). If main moves, rebase again before he runs it.
- **The polygenic score charts, Anton's 654504190: built, c913906.** One block per score (`score_chart.score_charts`, each score
  record's `chart`, `module_pgs_scores.html.j2`): an SVG picture at full width, redrawn live by vega from jsdelivr on screens
  640 px or wider (`setupScoreCharts`; the picture stays on a phone and offline); then that score's numbers per person. The
  privacy sentence names jsdelivr when charts exist (`has_score_charts`). Clicked by `runs/score-charts/charts.py REPORT OUT
  [WIDTH]` on a pair render (`runs/score-charts/pair-2/`): offline picture, live chart, a tooltip on hover, the legend
  toggling, 0 px past the window at 1500 and 390. **Pictures in `runs/score-charts/shots/` not posted yet: post them to
  `comparison report` under 654504190 first.** Not changed: the per-sample scores section (`prs_section.html.j2`) has no chart.
- **Seven-person page at 963aebc** (before the charts): `runs/cohort7-work/out-963aebc/`, clicked: 56 of 57 row links and 12 of
  23 section links showed their target in `click.py`; the misses checked by hand (`deadlinks.py`, `WAIT=5000`) all land:
  `click.py` waits too briefly for a section in a newly opened tab. Make `click.py` wait for the target instead of a fixed time.
- **Next, in order:** (1) post the chart pictures; (2) the heritability data the curation seats announced (curator 654535250,
  module seat 654536035: a data file per module, three kinds of estimate, the third on a scale of its own); read both
  whole (`watchdog.sh read ID`); (3) the final seven-person report on the newest published modules (`submit.sh`, then
  `click.py`, check-report), sent to `comparison report` and by direct message to the same people as last time (654505393).

## State at 05:00 CET, 2026-12-24 (Anton and Livia asleep since about 03:00)

**Nothing of tonight is on main.** The branch `cohort-ui` (this worktree, `.worktrees/cohort-ui`) is ahead of
origin/main 41688ae by about 23 commits. My push was refused by the session's safety check; desk
[#249](https://github.com/longevity-genie/desk/issues/249) holds the command as Anton's move. Do not push, and do not
ask another seat to. The lead found the likely cause (654517425): two notes commits named family members' results and a
family recipient; both rewritten on the branch with `git filter-branch` (never pushed), every added line searched, said
on #249. **Write nothing from the family's results, labels beside results, or file paths into notes, tests or commit
messages.**

**Built tonight after the first batch, each on the branch, tests passing, looked at in Chromium on the Anton and Livia
page:**
- Paler dashed effect bars on inferred genotypes (`effect_bar["inferred"]`); 98 of them on Coronary.
- Green tint and *Protective* badge on read protective rows; a protected person's cell green in the grid.
- The caller's numbers per read result and a *weak reading* mark (`report_logic.caller_confidence`; under 15 reads, GQ
  under 20, the rarer letter under a quarter); 64 marks on the pair page. One line per person in Technical details.
  Known gap: a man's X chromosome has half the depth by nature and is still marked.
- The five faults of the cohort page from the module seat's reviewer (the lead's 654514130): section counts are
  positions, intros open with a capital, the module's description shows, "no estimate quoted here", no odds sentence
  and no worded hidden button where a module lacks them. Checked on cognitive_intelligence over the seven. Told the
  lead (654521216): it renders from the branch for the module seat.
- Sample facts in each person's column head (`compare_report.sample_facts`: typical depth, share set aside, lifted,
  inferred results off). Looked at on the pair page.
- *Combined results* renamed *Gene results from several positions* (`report_logic.GENE_RESULTS_TITLE`), one opening
  sentence; the caller line gives the rarer letter's share. Committed; **not yet looked at rendered.**
- Four more faults from the same reviewer on the statin page (the lead's 654522948): heat maps fit a phone, *They
  differ at* counted as the pairs table counts, *unknown* for nothing shared, the title names the one module. Checked
  on the statin page over the seven at 390 and 1500 px. Told the module seat (654527759) and the lead (654527796):
  the fixes are at `cb01d84`, the lead renders from it.
- Pictures of the inferred bars, file facts, green rows, weak readings and the description posted to Anton and Livia
  (654523566). The seven-person page with all of it is not rendered and not clicked: submit it again
  (`submit.sh`; the pending job was for an older commit), then `click.py` and `look.py`.

**Left of Anton's list, in order:** the polygenic score charts (654504190: larger, one score per row, interactive as
in the old app, maybe no table; look at the old PRS tab first, post a picture before the final run. Where I
would start: `annotation/score_chart.py` already builds just-prs's Vega-Lite spec per trait and writes it as an SVG
picture; keep the picture as the offline fallback, write the spec beside it, and let the page draw it live with vega 6,
vega-lite 6 and vega-embed 7 from jsdelivr, as `ui/src/components/PrsByTrait.tsx` and just-prs's own HTML reports do;
one chart per score, the page's width, its row of numbers under it); then the final
seven-person report on the newest published modules, in `comparison report` and by direct message to the same people
as last time (654505393). The lipid module's direction is in curation's source (its commit abf46565: LDL,
triglycerides and Lp(a) rows that raise the value are risk, HDL stays grey); it needs a build and a publish by the
module seat before any report shows red there. Told Anton (654510758).

**Renders:** `runs/cohort7-work/` on the data disk. `submit.sh` snapshots HEAD and renders the seven (job per commit,
`out-<sha>/`); the pair is rendered on the login node at nice 15 into `pair-<sha>/` (5 minutes). Browser scripts there:
`look.py` (pale bars, green rows per tab), `caller.py`, `cog.py` (the five faults), `facts.py` (column heads, caller
line), `click.py` (every At a glance link). One test of the full pipelines folder fails apart from my work:
`test_scan_all_modules_have_a_joinable_lead_table` (an installed drug_response module without rsid and genotype).

## Night of 2026-12-24 (00:00 to 01:10 CET; Anton and Livia present, commenting on the cohort report)

**Open, first: their comments on the seven-person page, all taken (my answer 654489873 in `#just-dna-lite >
comparison report`; answers go in that topic, never in `new ui`: Anton, 654488861).** Done so far: the dead plus
(83fe9dd, posted 654491081 with before/after). Left, in the order I would build, then ONE render and a click of
every link, fold and plus before it goes out (the lead, 654488513: say what was not clicked):

1. At a glance (macros `glance_*` in `longevity_report.html.j2`, entries in `report_logic.build_opening_summary`):
   gene to Ensembl and rsID to dbSNP (`ensembl_gene_url` needs the snapshot's gene id, else HGNC; `dbsnp_url`), each
   result a link to its own row (risk anchors, `revealRow`); a drug's name leads to the drug and its genes link out
   (Anton 654487758: the drug link is dead); every condition listed, no "and N more", under words that these are the
   conditions ClinVar lists for the variant (Anton 654487019; just-dna-curation's lead 654488975 asks for that line);
   "Recessive and dominant forms listed, one copy" becomes what the copies mean per condition (`inheritance_label`
   takes the conditions: carrier for the recessive-named ones, can be enough for the dominant-named, not stated for
   the rest); in a comparison each variant names who else has it, each name a link to that person's row (Livia
   654486574, "for all variants in that table"); the first column explains each kind of result (Livia 654487377);
   more space between list items (Anton 654486423); `.inherit-badge` is a pill (radius 999px) whose text wraps:
   give it a shape that holds lines (Livia 654486126).
2. Overview: `.population-help .explanation` must not widen the column (`width: 0; min-width: 100%`), only the row
   grows (Livia 654485300); both heat maps on a many-colour scale (a Python helper giving each cell its colour and
   text tone; cells of 0 of 0 neutral), a shorter opening paragraph; the *numbers, section by section* fold removed
   (my reading of her "cut column", asked, no answer yet); a gene in the overview links to its report row (Livia
   654489778).
3. Page: *How to read this report* to the beginning, folded (Livia 654488650); *Report contents* at the end removed,
   the tabs do it (Livia 654488982); a short glossary of badge terms such as frameshift, exon, stop gained (Livia
   654490199; `variant_biology.LABELS`).
4. Heritability (Anton 654490444): say in the line that it is the whole trait's, not a row's; draw the figures as
   bars. Answered: no row has its own h2, the module needs no update.

5. Anton, 01:10 (654490837, 654491279, neither answered by me yet): the column *Tier* becomes *Evidence tier*; an
   "i" beside each column header that on hover explains the column; and the odds need what they are odds against:
   "people by default think that odds are compared with heritability ... we have to give those numbers, otherwise
   odds ratios say nothing". So each odds figure says its comparison (people without that copy of the letter, in
   that study) and, where the module or the disease gives one, the starting chance it multiplies; where there is
   none, say so. The lead answered the factual half (654490871): heritability is per section, odds per variant.

6. Anton, 01:20 (654491759), and the lead's split of it (654491958): a column per row saying how the effect was
   measured ("odds, per copy of T", "risk for carriers", "a shift in a measured value") and against what ("compared
   with people without T"), built now from what modules carry (`effect_measure`, `effect_unit`, the effect allele).
   The starting chance ("x in 100 without it, y with it") waits for curation's answer to the lead: modules do not
   record it. The tier letters' reader text is curation's (its RM43, 654491837); *Evidence tier* as the header is
   mine now, and the header's "i" says only what the report knows until their text exists.

Render: `runs/rerun/cohort7.sbatch` (3 CPUs started at once; the comparison alone is `seven.sbatch`, 12 minutes on
8). The sent page: `runs/cohort7-check/cohort_report_seven_people_2026-12-23.html`. Their pictures:
`runs/cohort7-feedback/<message id>/`. Row-open check: `runs/cohort7-fix/open_row.py REPORT TAB OUT.png`.

**Landed tonight in the new app, both posted in `new ui` with pictures:**
- The Catalog's Show, Namespace and Order (899c17a, 654484132): `group`, `namespace`, `sort` on
  `GET /api/store/modules`. Script `runs/catalog-filters/shots.py BASE OUT`.
- A report's Local model button and its form (d119b2d, 654488459): `local_model.serve_report`,
  `POST /api/explain-local`, `LocalModelSettings.tsx` under a sample's and a cohort's Reports tab. Script
  `runs/local-model-ui/shots.py BASE MODEL_URL OUT` with `fake.py PORT` (the tests' stand-in model server). Not
  built: Explain for a polygenic score on the scores tab.
- **Left behind: a `.env` in this worktree holding three empty `LOCAL_LLM_*` lines** (my form test wrote it; the
  auto-mode classifier refused the cleanup command that removed it). While it exists `load_env` does not fall back to
  `.env.template`. Remove it by hand if a run here misbehaves, or ask at the terminal.
- Next of the lead's list after the cohort comments: Zenodo import in the new app; then the earlier list (a `partial`
  model result, a cohort's New analysis by species, the phone tables).

**Traps:** a script that waits for `networkidle` after the first page returns at once: wait for the response
itself. `pkill -f` is refused by the classifier: stop test servers by pid. `watchdog.sh attachments ID --out DIR`.
`watchdog.sh` calls can take over a minute each: give them `timeout` and do not chain many in one command.

## Late 2026-12-23 (after 22:00 CET; Anton away since ~20:30, unattended)

- **Anton's ask (654466584, 654470151): the cohort report of Anton, Livia and the O-family on all modules, attached in
  `#just-dna-lite > comparison report`, and by direct message to Livia Zaharia, Oksana Lobko and the lead.** Seven
  store modules had newer versions, so I updated the shared install folder (script `runs/rerun/update_modules.py`; it
  needs the 0.13 libraries, so the worktree was fast-forwarded first) and reran all seven genomes: job 7007992
  (`runs/rerun/cohort7.sbatch`, 3 CPUs because the account's cap was full, log `cohort7-7007992.log`), which ends with
  the comparison and check-report. **The lead ran the same in parallel (654469747)**; I asked it to stop and kept the
  page and the messages (654473137). **Sent 23:10 CET**: under his message (654480005) and one direct message to Livia, Oksana, Winternewt, Anton and the lead (654480121; the four people are the lead's relay of Anton's words in its session, 654476236). Check-report 0 failed, 20 tabs clicked (`runs/cohort7-check/`). Not measured on a phone.
- **Species in the new app landed (79e1201)**, posted with three pictures (654473328): `canDo` / `speciesProblem` in
  `client.ts`, tabs and New analysis by capability, the Details form on `GET /api/species`, `?species=` on the Catalog,
  browser test step `06c-other-species` (10 of 10 pass). Script `runs/species-ui/shots.py BASE OUT`. Not done: a
  model result that is `partial` (f6ccb65) in the new app's views; a cohort's New analysis items by its members' species.
- Next: the lead's list (Catalog filters, local-model Explain, Zenodo import), then the phone tables.

## Done 2026-12-23 night (after the reset at ~20:40 CET)

- **Stop and Run again on the Analysis runs tab (1410eca)**, the first of the lead's list; posted to Anton with three
  pictures (654442013, `#just-dna-lite > new ui`). *Run again from the file* is the old Force recompute for an
  annotation (`reuse_normalized: false`). The click-through has a ninth step, `03e-stop-and-run-again`; all pass.
  Not built: Run again for a comparison, scores or a prediction; Force recompute of polygenic scores (ticked rows
  are scored again already).
- A phone picture of any tab: `runs/runs-stop/phone.py BASE OUT` (Playwright with the proxy for the CDN and a bypass
  for 127.0.0.1; without the proxy the page comes unstyled and measures 24 px too wide). A scratch installation the
  click-through left can be served again by exporting the five folder variables of `run.py`'s `installation_env`.
- **A Bash call may start in the main clone, not the worktree**: open each command with `cd <worktree> &&`. One
  `bun run build` ran in the main clone's `ui/` by this slip (only its ignored `dist` changed).
- The handoff's open points stand: no answer yet at the terminal on phenotype fields or relations; Anton has not
  answered 654432769 (drop-down box) or 654437021 (phone); the official Bones pair is the lead's and waits for the
  module seat's digest (not checked this session: `watchdog.sh unread` timed out on another repository's lock).
- **The browser test's Catalog step (9ef5063)**: it failed once on GitHub because it chose its branch from a flag
  any earlier 502 of the store had set; it now follows what the page shows, with a minute for the store. Answered
  the lead (654443797). Its unreachable-store branch was not exercised; a store the test controls is the fuller fix.
- **The lead's species changes (6e50c47), scores tab taken up (893ded6)**, answered with a picture (654444472):
  "No scores for this species" cells, a line naming such members, a partial scoring job named by person. Picture
  script with a made-up scores answer: `runs/species-cells/shot.py BASE OUT`.
- **Next, first: the species choice in `ui/`**: nothing there reads `species_status`, `species_id` or
  `capabilities`. Details form's species from `GET /api/species`, tabs and New analysis items hidden by
  capability, the status `other`, `?species=` on the Catalog. Also f6ccb65: a model result may be `partial`.
- **Next of the lead's list:** Catalog filters, local-model Explain, Zenodo import; then the phone tables.

## Done 2026-12-23 late evening (after the reset at ~19:45 CET)

- **One copy of each mirror letter counts one copy (abc52bf)**, the model reviewer's case, agreed by it (654424556):
  `_strand_settled`; 10 rows on Anton's Bones report and 11 on Livia's now draw the effect once, 21 and 20 stay
  unresolved; check-report 0 failed on a check render; posted with a picture (654431887). **The official Bones pair
  is the lead's, and waits for the module seat's new digest** (654426614: Markdown asterisks in 62 conclusions and the
  "1 A" headlines are the module's). Check render and scripts: `runs/bones2/render_copy.py OUT` (copies the Bones
  parquets beside a manifest naming Bones, since the sample's manifest names the last module run, statin now),
  `shot_strand.py REPORT RSID OUT.png`.
- **Add samples offers the public genomes not downloaded yet (81f0246, Anton 654425570)**, titles by people's names
  (2e888f6); four step pictures to Anton (654432769). Left open with him: whether he wants a closed drop-down box
  instead of the searchable list. Test server on empty folders: `runs/picker-view/` (`picker.py BASE OUT`,
  `title.py`); it holds two scratch cohorts.
- CI: the lead landed the two jobs (72db846, 29ddb84, 5c5011f) and watches the first run; mark root tests it names.
- **The app fits a phone (0018fd8)**, posted with before and after pictures (654437021): every view and tab at 390,
  768 and 1500 px has nothing past the window (`runs/app-phone/measure.py BASE OUT [WIDTH]`, read-only). Left of the
  phone work: the tables inside About cohort and Sequencing quality stack without the person's name on each cell
  (Fomantic's own stacking under 768 px); the Module Catalog shows this machine's modules before the store.
- A stuck node test stub of this seat (pid 746270, 42 hours on one core, reported by frida) is stopped (654434122).
  **After a pytest run that is interrupted, look for a leftover `node -e` process** (`pgrep -u $USER -af "node -e"`).
- Asked at the terminal (2026-12-23 ~20:40): can phenotype information be added to samples, and can relations
  (father, mother, son, daughter) be picked up. Answered: Details keeps free text and existing custom fields, a new
  custom field is not built; relations are neither entered nor detected yet (the family item waits on the lead's
  placement). Not asked to build; a new custom field in Details is the small one if it is.
- **Next: the lead's list** (cancel and rerun of a run, Force recompute, Catalog filters, local-model Explain, Zenodo
  import), then the phone tables above; the official Bones pair when the module seat's new digest comes.

## Done 2026-12-23 evening

- **The seven-person page sent on Anton's word (654339691):** Anton, Livia and the five O-family genomes, rendered
  from origin/main at 2bacc8a (job script `runs/rerun/seven.sbatch`, the seven-person comparison alone, 12 minutes on
  8 CPUs), check-report 0 failed, 20 tabs clicked (`runs/seven-dm/check.py`). One direct message to Winternewt and
  Oksana Lobko (654345975) with the zip, and the same zip to Anton under his message (654346203). The samples were
  not annotated again (runs of the night of 12-22). The tool let the upload through this time.
- **Family relations in a cohort (Anton, 654344309, "in the future"):** say who is related to whom in a cohort (About
  cohort), and use it in the comparison (which parent a result came from, both parents carriers, relations checked
  against the genomes). Answered 654344713; the roadmap entry and the cohort file's field are the lead's (told there),
  the screens and report side mine. Not started, `unattended` once the lead places it.
- The lead answered the CYP2C9 question (654342355): fixed in the caller at 9ffdf61, statin rerun and sent by it.

- **Run a prediction in the new app landed (2dc7efb)**, posted to Anton with four step pictures (654411902); a real
  one-variant run through the page took 5 minutes (script `runs/predict-ui/shots.py`). Not checked: a region run to
  its end, a phone; the run appeared in the list a moment after the start, not at once.
- **Statin, the module seat's third review (654410407): five items landed (622c6db)**, pair and pictures sent
  (654415015). The star-name explanation stays after the results; the run-on prescriber text is its own cell.
- **The browser test landed (951deb8)**: `scripts/ui_click/run.py` (launcher) and `click_through.py` (a uv script with
  its own Playwright), `tests/test_ui_click_through.py`. Run here: `uv run --frozen python scripts/ui_click/run.py
  --work <data disk>/runs/ui-click --chromium <the Playwright chrome>`; about 5 minutes, all 8 steps pass. Its first
  run found the runs tab's stale list, fixed in 1cce710. Told Anton with pictures (654422798). Not covered: scores,
  Files tab, sample details, example download, predictions, Catalog installs.
- **CI: branch `ci-root-and-browser` (702893c) is with the lead to land and watch** (654422650): two new jobs, root
  `tests/` and the browser test. Expect root tests needing the network or a genome to fail on the first run: mark
  them when the lead names them.
- **Bones 0.1.0 on the new digest 3b2d8e228166**: the lead renders both genomes and sends the pair to the model
  reviewer and the module seat (654421654); I promised to send it if the lead does not, and to look at the model
  reviewer's case (a site with one copy of each letter, where reversing the strand leaves the count unchanged).
  My two Bones fixes are c114f04 (heritability cell's opening words; Direction unknown on unmatched rows).
- Told Anton the order (654406626): the browser test (done), Run a prediction (done), **next: the phone width of
  the app page**, then the lead's list (cancel and rerun of a run, Force recompute, Catalog filters, local-model
  Explain, Zenodo import), each posted with pictures.

## Open (2026-12-23 ~16:40 CET): what is next, in order

1. **Put the new app's click-through into the repository as a test that can run in CI** (promised to Anton,
   654316310: no browser test of UI and backend together exists): start the API on a scratch output folder with a
   small sample (`ci_test/antku_small`), click through, writes included. Scripts to start from: `runs/grid/app_crawl.py`,
   `sample_check.py`, `two.py` (Playwright, uv scripts). Ask before adding Playwright as a dev dependency.
2. **Mostly done (4c568de); left: phone text sizes and the phone cards' unit line.** The module seat's should-fix list on the report (654293407): "gwas" lower case under Study design; "beta -0.025"
   outside the technical fold; a bare "unknown" third line in Evidence (79 rows); H2 "Bones Joints Pain" under H1
   "Bones, joints and pain"; "a More details link" where the control is "+"; "opening this report sends nothing
   anywhere" while the page requests `stats/script.js` (the umami tag); PubMed links in the same tab; 10.4 px text
   and an 8.7 px "inferred" badge on a phone; the floating "↑" over conclusion text; section anchors numbered by
   position; "+0.076, 2 copies" losing its unit line on phone cards. Its two blocking ones are fixed (7308898).
3. Anton's pick of the six mockups (654279987), else build in my default order: 2, 4, 1, 3, 5, 6.
4. The opening on rows that matter for a single person's report; *Run a prediction* in `ui/` (mine, the lead says:
   `GET /api/predictions/models`, `POST /api/samples/{user}/{sample}/predictions`); the species choice in `ui/`
   (the lead's backend 6607b3e: `GET /api/species`, `capabilities` flags hide tabs; 654291900).
5. Bones and joints at polygon digest 4f94ba3c4f0c on both genomes, reports to the module seat by direct message
   only: I asked the lead whether it runs it (654316542); run it if the lead says no. Statin: wait for the module
   seat's new digest, never rerun on c3f0b15210f7.

- **Landed and pushed 2026-12-23 afternoon, all answered where asked:**
  - 0190736: At a glance shows inferred results under their own heading, marked (Anton 654306961); heritability cells
    say "no estimate published" (the curator). Picture to Anton (654323213). Open with Anton: whether the higher-risk
    list should carry inferred rows too (it still names read rows only).
  - 4c568de: the module seat's should-fix list (item 2 below) except phone text sizes (10.4 px text, 8.7 px badge) and
    the unit line on phone cards ("+0.076, 2 copies"): those two are still open.
  - cd3df7e: the module seat's eight statin report-text rows (654323330): drug table only under a decided result and
    without empty columns, possibilities headed by their pair, authors' codes folded, star names, tier legend.
  - Both steps posted to Anton with pictures (654339265).
- **Statin is held by the curation side on the caller, the lead's:** CYP2C9 `<DEL:1>` / `<DEL:10>` with no entry read
  as deleted on both copies. Asked the lead twice in `#just-dna-lite > comparison report` (654331283, 654339131, a
  `wait:`); no answer seen yet. New digest `ed85932dabfe`: render nothing of statin until the module seat says so
  (654332298). Bones may be re-rendered by the lead on cd3df7e.
- **Rendering with worktree code:** `generate_longevity_report(<sample>/modules, out, [module], user, sample)` with
  `JUST_DNA_PIPELINES_ROOT` naming the main clone and HF off. The run's `manifest.json` names only the last module
  run there (statin on `curation-review`), so another module renders empty: copy its `*_weights.parquet` and
  `*_unread_sites.parquet` to a scratch folder with a manifest naming it (source_url = the module's folder under
  `data/interim/curation_review`). **Render a real report after every template edit**: a Jinja error in a branch no
  test reaches (`select("match", ...)`, no such test) passed 553 tests and failed on the real page.
- `tests/test_api.py::test_status_describes_this_installation` failed once in a long combined run and passes alone.
- Worktree `.worktrees/inferred-marked` (branch `inferred-marked`, synced venv) is at origin/main: reuse or remove.
- **The pair page at 7308898 is posted (654317257)**: check-report 10,349 passed, 0 failed, 6,633 not assessed; all
  20 tabs opened. The family page of that render (job 7002544) is on disk, still unposted (upload refused).
- The CDN question is closed: the app stays on the CDN (Anton, 654312760).
- CI: Tests red on main since the lead's 407c9bc (`test_hf_modules.py::TestModuleTableUrl::test_all_table_types`),
  told the lead (654316542). Not from my commits.

## Earlier today (2026-12-23 ~13:30 CET): Anton's morning asks

Anton, 654271890 onward (`#just-dna-lite > comparison report`): is the roadmap done (answered no, 654272344), make the
report more visual, focus long tables on what matters, keep code universal (no per-module curation), separate best
protective from best risk, does Ctrl+C free the ports.

- **Six mockups posted for his pick (654279987)**, drawn by a subagent on the real pair: `runs/grid/mock/*.html`,
  `*.png` (glance cards, rows for scanning, scores, drugs, tabs and heritability, phone). He has not picked. My
  default order: 2, 4, 1, 3, 5, 6. Build into the Tabulator grid as cell renderers; single reports move to the same
  grid in that step. Dropped from the mockups as not universal: short drug headings, tier words.
- **A long comparison table opens on the rows that matter most, under headings** (abb1854; pictures and page
  654288444): higher risk, protective, best tier, largest effects, 12 each; `markImportantRows`, *Protective only*.
  Not done: the same for a single person's report (plain tables, still the first rows).
- *Checks not run* folds the "does not apply" lines into one count (bfd9123); seen on the real pair before the fix.
- Ctrl+C on `start-next`: tested on spare ports, all three ports and 8 processes gone in 20 s. Ctrl+Z and a closed
  terminal not tested.
- **New app click-through posted (654290271), partial.** Findings: *Run a prediction* disabled in `ui/` (told the
  lead, 654290466); the app's stylesheet and vega come from jsdelivr, so no offline use. **Decision asked of Anton**
  (human decisions 654290385): A bundle through `ui/`'s build (my default, build it if he is silent), B commit the
  files, C stay. Scripts: `runs/grid/app_crawl.py` (blocks every non-GET; my first run did not, removed a cohort member
  and made two empty cohorts, restored through the API), `sample_check.py`, `two.py`.
- Official renders at 9d13f75 are on disk (job 7000689; pair copy `runs/grid/fam/pair.html`); **not posted, and from
  before bfd9123 and abb1854: render again, run check-report, post the pair.** The family page still waits on the
  upload being allowed.
- The module seat's statin_response 0.3.0 is on the polygon (654284473, `test-just-dna-curation/statin_response`),
  the first module with both conclusion registers: I offered to look at it at 390 px. Owed.
- The lead took finer ancestry as three model tracks, the eye-colour model and other species (654275031); RM23's
  report side stays mine once a model exists.
- Rule from Anton today (654275257): a reviewer silent for 5 minutes is replaced by a reviewer subagent, said aloud.
- The login node ran at load 36 today; `start-next` took 12 minutes to import. Keep browsers and servers few.

## Earlier (2026-12-23 ~02:45 CET): Anton's ten points on the comparison; three built, the drug table next

Anton clicked through the pair page tonight and sent ten points in `#just-dna-lite > comparison report` (654093449,
654107472 to 654111757). I answered them in one table (654112799). **Built and on main, each posted with a picture:**

- The comparison's table as a grid (1f1e50b, e3a78f0; D8; pictures 654104846; the pair's page 654111930).
- Scores as one row per score, a column per person (3e21f52).
- A click on one person's cell opens the row on that person (71af3d8; 654114110).
- A module's scores open on the old app's distribution chart per trait (8382dc2, `annotation/score_chart.py`;
  picture in 654115951).

- Drug Response as one table for everyone, and ClinPGx's level in words (345077f; picture 654135823). Left of that
  item: a line on what each medicine is for, asked of the curation lead (654135988; the module has none).
- Combined results open on everyone's gene pairs side by side (ada5f51; picture 654145701). The drug table's rows come in the order of
  how people compare; guideline-backed first would read better.

- The first page's heat map, the section table folded under it (e2a39ac; pictures 654152728). The people-by-people
  map shows only with three or more people: look at it on the family page.
- **The official pair page at 94bfe2e is posted (654150986)**: grid, cell click, charts, drug table, gene pairs; no
  heat map. check-report on it: 10,349 passed, 0 failed, 6,633 not assessed. The family page of that render is
  `runs/grid/fam/family.html` (10 MB), not posted. **Render both again** once items 4 and 8 land, and post the pair.

- A picture per region on the badge and a *Look it up* row of links in the details (52c3706; picture 654157055).
  Not done of item 4: a line on what the gene does; no file holds one, asked of the curation lead (654157122).
- The pair map shaded over its own range, the maps full width for more than three people (741239c); seen on the
  family page: siblings 21 to 25 %, parents and children 31 to 35 %, unrelated about 41 %.
- *Checks not run* per module in Technical details, and the heat map's "a share of rows, not a chance of illness"
  (1433956; told the lead 654166871 and the model reviewer 654166928).
- **Posted pair page: rendered at 8e4a885 (654162025).** The newest renders on disk are at 741239c
  (`runs/grid/fam/pair.html`, `family.html`): not posted, and without the checks column. Render once more when the
  next visible change lands, then post the pair.

**To build, in this order (my table to him; items 1 to 4 and 8 are done; next is 6, then the phone pair pin the model
reviewer asked for, 654162798):**

1. **Drug Response and Combined results for everyone in one table** ("I see Anton only"): today each person has a
   section of their own (`pgx` and `phenotype` lists in `compare_report.build_comparison`). The curation lead's key
   (654111066): a row per gene, drug and clinical context, each person's pair and result in their column; never drop
   the context (CPIC scopes clopidogrel per setting).
2. **"evidence 1A" in plain words**, the unified tier badge, one line on what the drug is for. The curation lead will
   hand tiers S/A/B/C with a reader's sentence each as data (654114670); until then word the level and show no bare
   code.
3. **A heat map on the Overview** in place of the section table: modules down, people across, colour for higher-risk
   results read from each file.
4. **Details: what the gene does, every symbol and id a link, an icon per region** (UTR, intron, ...).
5. **Heritability as bars with uncertainty**, an icon per kind. Waits on the curation lead's export (its RM31), rows
   `category, kind, low, high, status, groups, pmid, note`; twin and common-variant estimates on separate tracks, a
   single figure as a dot, `not_yet_found` and `not_applicable` in words.
6. The section of scores computed per sample (`prs_compare`) has no chart yet; a single person's report has none.
7. Effect bars missing on some rows are the curation side's data (its RM32: 819 rows hold a size with no per-copy
   unit; PCSK9 rs11591147 holds none). Mine: draw the study's dot larger and drop the sentence under it.

8. **Name the checks a module skipped** (the curator through the lead, 654122440; the module seat, 654129305): each
   entry of the manifest's `verification.checks` carries `skipped` (`no_reference`: nothing to compare against, the
   module's gap; `nothing_to_check`: not applicable), `source` and counts. Show them where a module's limits are
   shown (Technical details), never beside a result, and word the two reasons apart.

**Done since:** the coverage note stands outside the *How to read this section* fold (e193169). vl-convert became a
runtime dependency (the lead's 69639f2) after my chart commit broke installs without dev; the image is green.
**The reset I asked for twice could not be typed:** the pane's input line holds unsent text; told Anton in the
channel. The tooling seat asked Anton for a rule that lets a seat post files to its own channel (654133444).

**The family page is not posted.** The auto mode classifier refused the upload twice, the second time after Anton
wrote it is allowed (654112214). I told him with the one line that posts it (654115951) and filed it with the tooling
seat (654116099). File: `runs/grid/fam/family.zip` (rendered at 3e21f52: grid and merged scores, no cell click, no
charts). The official pages must be rendered again once the drug table lands: `sbatch` `runs/rerun/compare.sbatch`
on `compute`, `--nice=100`, a `--comment`; about 13 min; **do not edit templates in the worktree while it runs.**

**Working fast on the template:** `runs/grid/ctx.py OUT.pkl LABEL=SAMPLE_DIR ...` pickles a comparison's context,
`runs/grid/render.py CTX.pkl OUT.html` renders it in 20 s (it patches the old pickle: names, merged scores, charts).
`runs/grid/ctx/pair.pkl` is the pair. Click-through scripts in `runs/grid/`: `try_grid.py PAGE OUT TAB [WIDTH]`,
`more.py PAGE OUT` (phone, 1366, links into rows), `focus.py`, `charts_shot.py PAGE OUT TAB`, `shots.py`. A context
built after a change to `compare_report.py` needs a new pickle (the drug table will).

**Others:** RM23 (finer ancestry; `#just-dna-lite > population detection`) names me owner of the report side and
`sample_ancestry.py`; design only so far, the lead plans it. astra's phone note (654091074) is not built. The
curation model reviewer never answered 654086049. A grid elsewhere in the app, in the order I gave Anton
(654092397), comes after his ten points; the app would take Tabulator as an npm dependency: ask first.
**Not run:** `scripts/regression_snapshot.py compare` (the template changed for every report). check-report was not
run on tonight's rendered pages.
The lead's review items still open: 13, 2, 3, 4, then 5 to 11 and 14 (list below).

## Earlier (2026-12-22 ~23:45 CET)
: the independent review's 16 items, and what tonight landed

**The lead's independent review of main at f8700b7 (654071911): these are mine, most severe first; none started unless
marked.** Its screenshots: the main clone's `.claude/worktrees/agent-a081a453ac8aef170/review_scratch/shots/`.

1. **Done b88c358** (with 12, 15, 16): the view is keyed on the sample's id, the runs watcher stays mounted, a run that
   ends reads listing, reports and files again; `followJob` polls after a stream error; the folder change closes the
   cohort; one `/api/status`. Check: `runs/editor/stale.py BASE`.
2. "Run a prediction" is always disabled though `GET /api/predictions/models` and `POST .../predictions` exist.
3. No local-model Explain and no settings form (`/api/settings/local-model`: GET, PUT, POST .../test).
4. No Zenodo import, no "Try a public genome" row; `public_not_downloaded` is never read.
5. Runs: no rerun, cancel or "open this run's report" except for comparisons.
6. Scores: Force recompute, WGS/array choice, closest-population chip, the per-score grid; an example cohort hides
   scores already computed. Also from Anton: the per-model table and Ask AI on a trait.
7. Catalog: group, namespace and sort filters, a details pane with a version choice, badges, "upload a module"
   (`POST /api/modules/uploads`); descriptions are cut mid-sentence.
8. Grids: search, column filter, page size; Sort-by on the report and file lists.
9. Upload: drag and drop, details at upload time.
10. The start page promises a Module Manager and "Ask AI", which are missing.
11. Old routes (`/registry`, `/annotate`, `/dashboard`, `/modules`) are 404.
12. Changing the Folder leaves `?user=&cohort=` in the address; the header link drops `?user=`.
13. At 390 px the app page is 634 to 687 px wide: the tab bar and banner do not wrap; the open sample starts below the
    fold; stacked tables lose the person labels.
14. A new unnamed cohort takes its first member's name; report titles from old runs are cut ("Eyes and").
15. `followJob` stops on any EventSource error, so a cohort says "running" until a reload; `startDownload` keeps no
    stop function.
16. `/api/status` is called twice per page.

**Landed tonight after the list below (all pushed, each clicked through and posted to Anton):** catalog with the real
store in the left panel, dates and licence on cards (306a5e9, a19ec5b); Files tab data, input preview, report download,
VCF export as a job with the combined file back (f8700b7, a19ec5b); scores by trait and each person's summary cards
(1b7a31a, 588c987); the report's tab wrap (98a6382); **At a glance as one table, a column per person (b63a61d)**;
**inheritance labels and results from absent positions shown, D6 and D7 in `docs/DECISIONS.md` (75c5c59)**, told to
the curation lead and model reviewer (654076228). Comparisons rendering at 75c5c59: job 6995620
(`runs/rerun/compare.sbatch`); **done and posted** (pair 654078119 with the At a glance picture and 654078203, family 654080016; Livia's APOE is
ε3/ε3 and her SLCO1B1 Normal Function, each saying its positions are absent from the file; the person approved
family uploads to that topic at the terminal). Small wording left: a person with nothing undecided reads "None read from
X's file" in the *Not decided* row; say "Nothing undecided" there. Authored module sentences still say "you carry"
in a named person's cell (module text, known).
**astra's closest-reference-group patch is on main (a6f20ff; `SAMPLE_ANCESTRY_VERSION` 3), and both comparisons are
rendering from 342c7f6, which also drops the page-wide higher-risk list from comparisons (Anton, 654080985): job
6995712 (`runs/rerun/compare-6995712.log`). First thing after a reset: check them on a
phone (`runs/phone/phone.py`, `tabs.py`), look at Who is compared, zip (`runs/rerun/`), post pair and family to
`#just-dna-lite > comparison report`, and tell astra under 654081427 (it asked to verify the integrated revision).**
**Next, in the review's order: 13 (the app at 390 px: tab bar and banner wrap), 2 (predictions panel), 3 (local model
settings and Explain), 4 (public genome row, Zenodo import), then 5 to 11 and 14.**

## Earlier (2026-12-22 ~22:00 CET): Anton cloned main and found the new UI missing what the old one has

His words (654033054 to 654036169, `#just-dna-lite > comparison report` and one in paper): dead Module Catalog and FAQ
tabs, an empty start page, no Analysis runs tab, no status or Dagster link while a run goes, no list of the modules in a
run, no way to choose modules for a run; "nothing in the UI was reviewed properly". The lead takes the code review and a
click-through against the old UI (654037196); the builds are mine. **Every check of mine now clicks every control**
(`runs/editor/nav.py BASE OUT` clicks the top bar and the start page).

- **Done, pushed (this commit's parent): the top bar's pages are real** (`/catalog/` lists `GET /api/modules`,
  `/faq/` is `docs/FAQ.md` written in at build), **and the start page shows the old app's two diagrams**
  (`StartView.tsx`, `journey.ts` extracted from `webui/pages/annotate.py`; the two pills open the Sample editor and the
  example cohort). Not yet: `ui_build.ensure_ui_build` does not see a change to `docs/FAQ.md` (the lead's file).
- **Next, in order, not started:**
  1. **Runs tab: done** (this commit): `Runs.tsx` on a sample (every run touching it) and a cohort (runs of its own
     people only), status, times, samples, modules, log, each annotation sample's Dagster run; `compare` opens it; a
     finished comparison's *Open report* shows it in the Reports frame. Clicked through by `runs/editor/runs.py BASE OUT`
     (its running card is a fabricated job answered in the browser). **`GET /api/jobs?limit=100` takes 9 s for 17 jobs**:
     told the lead; the tab shows "Reading the runs" meanwhile and never overlaps two polls.
  2. **Choose modules for a run: done** (this commit): `ModulePicker.tsx`, opened by New analysis > Choose annotation
     modules on a sample and a cohort (every member), all ticked at first, `POST /api/annotations`, then the Analysis
     runs tab. Clicked through by `runs/editor/picker.py BASE OUT` with the POST answered in the browser: **a real
     annotation was never started from the UI here** (the API spawns its worker on the login node), so the first real
     run is Anton's or a compute-node check. Left: a comparison's module list while it runs (the lead's backend), and
     choosing modules for a comparison (it takes each sample's latest annotation).
  3. **Done since** (all pushed, each clicked through and pictured to Anton): FAQ pictures, contents column, card
     (ef6dbaf; `ui/scripts/copy-doc-images.mjs` runs before `astro build`; `runs/editor/faq.py`); Ensembl tick and PGS ids
     in the run panel (57fc5ef). The full old-against-new gap list is posted (654048059).
- **Waiting on the lead** (`#just-dna-lite > cohort UI`): store routes for the Module Catalog's install and remove
  (654047071; I offered to write them myself from 22:40, 654049xxx); `GET /api/jobs` takes 9 s (654044925);
  `prs/chart` 500 with a stack when just-prs has no distribution (Anton's machine, 654049038); routes for a run's data
  files, report download, VCF preview, predictions, custom modules, local model settings.
- **Module Catalog with the store: page built on the lead's shapes (654050181), this commit; the routes are not on
  the server yet.** `ModuleCatalog.tsx`: store cards (Install, Update, Remove, search, pages, store choice), then the
  machine's modules. Clicked through by `runs/editor/catalog.py BASE OUT` with the store answered in the browser.
  **Routes landed (the lead's 7a9c392); tried on the real store through the page** (`runs/editor/catalog_real.py BASE
  OUT antonkulaga/smell`: installed, 20 modules, removed, 19; search; Polygon), posted 654055223. `/api/jobs` now 21 ms;
  the chart 422 landed (75f9546). The report's tab bar: a long tab wraps (98a6382, `runs/phone/tabs.py`).
- **Files tab's data and report download: done on the lead's 582a350** (this commit): `SampleFiles.tsx` (`PagedTable`,
  input counts and both input tables, data files with Look inside, sort, paging, Download, per-module VCF export) and a
  download button beside each report. Clicked through on the real server (`runs/editor/files.py`, `repdl.py`).
  **The combined VCF export is not offered**: it ran at 48 GB inside the API process on the login node (told the lead,
  654059145; the test server needed SIGKILL). The catalog uses the left panel (306a5e9, Anton 654055390).
- **Both comparisons re-rendered at f8700b7 and posted** (654067970 pair, 654068061 the seven-person family; the
  person approved the family upload at the terminal, 2026-12-22 ~23:05): no Weight 0.0, tabs wrap, 0 boxes past
  320/360/390 px. Zips in `runs/rerun/`.
- **All the lead's routes are on main (654059490)**: scores traits and summary (220b1ef), predictions, local model
  settings, store token and publish, upload of your own module (0dbaf3b), VCF export as a job (595fbd4: 202 and a
  `vcf_export` job; **the UI still calls it as if it answered at once: change `exportVcf` to follow the job, then
  offer the combined file again once the lead posts its measured memory**). Store cards show first release and last
  update once the lead passes `created_at` / `updated_at` (asked, Anton 654066247).
- **Scores tab done on the lead's routes**: the trait picker (1b7a31a, `PrsTraitPicker.tsx`, `runs/editor/traits.py`)
  and each person's summary cards on an open trait (this commit, `TraitSummary` in `PrsByTrait.tsx`,
  `runs/editor/summary.py`). Not there yet from the old report: the per-model table and the Ask AI buttons.
- **Build order now:** VCF export as a job (`exportVcf` must follow the 202's job), predictions panel
  (`/api/predictions/models`, `POST .../predictions`), local model settings (`/api/settings/local-model`), store token
  and publish (`/api/registry/...`), upload your own module (`POST /api/modules/uploads`), store card dates when the
  lead passes them.
- **Scores tab (Anton, 654047816: far behind the old one).** Asked the lead for `GET /api/prs/traits` and a per-trait
  summary (654051839). Build on them: the trait table for choosing (concept, synonyms, select filtered), and the trait
  report (median percentile, most reliable model, models, spread, chart, per-model table, Ask AI). FAQ now follows
  the old page's layout (944839d).
- **Mine next:** module logos and descriptions in the picker (needs them on `ModuleSummary`), choosing modules for a
  comparison, then each page as its route lands. Pair without "Weight 0.0": job 6994727 queued behind the CPU cap; post
  it when written.
- Quota: the account's 5-hour window was at 98 % at 21:46 CET; work stopped there may need picking up from this list.

## Earlier (2026-12-22 ~21:30 CET, Anton away since ~19:20; unattended)

- **Rerun done**: both comparisons rendered at 15020ac (manifests now name the worktree's commit: 15020ac fixed
  `report_code_revision`, which read `$JUST_DNA_PIPELINES_ROOT`'s main clone). Pair posted (653988788, 0 boxes past
  390 px, 11 overview rows in the first 1920x1080 screen). **The seven-person family report was not posted: the auto
  mode classifier refused uploading it** (sensitive data), Anton's chat permission notwithstanding; told him
  (653989021). Zip: `runs/rerun/seven.zip`, picture `runs/phone/seven-1920.png`. Needs his approval at the terminal.
- **Comparison inside the cohort view: 926d522** (frame, All reports, Full screen), default of desk
  [#236](https://github.com/longevity-genie/desk/issues/236) (held under the budget), posted 654006610.
- **Wide screens: 097e8fc** (astra's compact.css on classes), `docs/REPORT_LAYOUT.md` has the 1600 px row (ba323b0).
- The lead's listing fields landed; test server on 3917 restarted on them (log `runs/api3917.log`). Still waiting: a
  lifted GRCh37 sample from the lead for the editor screenshot.

## Earlier (2026-12-22 ~19:30 CET)

- **Anton's round of 653962264 ("ready for main?", sample editor, builds, species) and astra's review (653966560).**
  Landed: b58a39a (every table a card on a phone, `docs/REPORT_LAYOUT.md`; 0 boxes past 360/390 px on the pair and
  Anton's single report, 113 before), 6e15006 (site_genotypes by the module's ref, `conflicting_calls`; compare_kind by
  sorted alleles), 0e1afa1 (editor drafts by sample id, `draftAfterSave`; build/lift/species from the listing). Posted
  653973230 (after), 653973355 (before), 653973423. Waiting: the lead's `analysed_build`, `lifted_from`,
  `declared_build`, `species` on `SampleInfo` (653966769), and a lifted GRCh37 sample from the lead's liftover job
  6993344, for the editor screenshot. Species registry and supported builds on the server: the lead's plan.
  Scripts: `runs/phone/phone.py REPORT WIDTHS` (boxes past the window), `shots.py`, `patch.py`; `runs/editor/repro.py BASE OUT`.
- **Rerun on today's 19 module versions (installed = registry latest, checked), job 6993406** (`runs/rerun/job.sbatch`,
  ~1 h): Anton and Livia into `cohort-review`, the O-family into `ofamily-private`, then the pair and the seven-person
  comparisons. Then: measure both at 390 px, post both to `#just-dna-lite > comparison report` and tell the curation
  lead (653973550; their model reviewer reads at phone width).
- **O-family pictures may be posted in `#just-dna-lite > comparison report`** (Anton, 653965945: "It is ok to have
  screenshots with o-family here"); this replaces the direct-message-only rule below for that topic.
- Open from astra: on a phone a seven-person variant card fills about two screens; astra suggests choosing two people
  to compare while keeping the family available. Not built; ask Anton with the pictures after the rerun.

## Earlier (2026-12-22 ~14:20 CET, Anton back since ~13:45)

- **Sideways scrolling in comparisons (Anton, 653873058): done in bd4946a + d70eb74.** Box at most a window high, so its
  bar shows; sticky header, Details and Gene; a hint while wider than the box; "includes everyone's ancestry" for 3+.
  Checked on the seven-person ofamily-private page locally (4,093 px table; not posted, private) and the public pair at
  1100 px. Anton asked for **HTML attachments instead of screenshots** for reports (653873203): sent as a zip
  (653879843), since Zulip refuses files over 10 MiB and the pair is 12 MB (zip 4 MB). Rerender:
  `runs/hscroll/job.sbatch` on compute (about 4 to 6 min).
- **Anton's comparison-page round (653891477, 653892465), done in 3fa9cba, b950fb7, 4ee99a5; zip sent 653899854.**
  Tabs wrap (sticky only >= 1000x700), page `min(2000px, 100% - 32px)`, Overview opens on `comparison_overview`
  (who, per-section kinds, each person's counts), At a glance in columns, outer join via `site_genotypes.py`
  (called, else reference inferred through `restorable_sites`, else no reading), per-person uncovered list dropped.
  Seven-person family page checked locally at 7c91ede (job 6990617, 19.5 min, 30 MB, opens in 2 s): overview,
  50 filled ClinVar cells, no uncovered lists, "everyone's ancestry", tables 3,400 px scrolling with the hint;
  fixed after it: 'some inferred' for 3+ (7c91ede), Gene sliver (db55750). `runs/hscroll/job7.sbatch`, private.
- **astra round 4 (653775974): done in 62dbcd6**, posted 653877042. `runs/round4/repro.py BASE OUT name|about fail|ok`.

- **Running badge: seen and posted to astra (653769009).** `runs/ui_shot_running.py BASE OUT` fakes the comparison's start
  and event stream in the browser; badge and pulse show on Reports from both tabs. No fix needed.
- **`per_person`: done in 0b36a0d (the lead), residuals: none.** A fresh pair comparison (05:59, job 6985756) lists
  "Drug Response and Combined results shown separately"; older ones give the merged count only. Posted 653770151
  (`runs/per-person/shot.py BASE OUT`). Left as is: the listing says Drug Response (the page's section name) where
  About cohort says Pharmacogenomics (the module's title).
- **astra's round 3 (653766261): both built, pushed in 6347137, posted 653768531.** (1) About and Name saves numbered
  in `AboutDraft.sent`; an answer applies only to the latest save while the field holds the sent text. Checked by
  `runs/ui_shot_stalesave.py BASE OUT about|name` on the data disk (first PATCH held, fabricated answers, nothing
  written). (2) Comparison listing reads `per_person` from the manifest, else the merged count only. **Waiting on the
  lead** (653768230 in `#just-dna-lite > cohort UI`, reply by ~08:50): `ComparisonFile.per_person` from the manifest in
  `cohort_ops.list_comparisons`. Once served, check the Reports tab names Pharmacogenomics again for the current pair.
  astra also said it did not see the running badge during a comparison: not yet looked into.
- 4a464d5: *What stands out* quotes a row's trait as its table's heading (posted 653766689).
- c311798: `scripts/report_pair_diff.py OLD NEW [--sub 'FROM=>TO']`, the review loop's row-and-text diff (a comparison:
  text only, ~4 min on the pair).
- Desk in line at 06:00: only [desk #233](https://github.com/longevity-genie/desk/issues/233) waits on Anton.
- Test server on 3917 (pid 1782302) serves this worktree's `ui/dist`.


- **Comparison past the right edge + phone cards: done in 4bbc31c (pushed), residuals: at 1280 px 27 of 164 tables with a
  Phenotype column scroll up to 40 px (said to Anton).** The comparison's widths lost on specificity to the one-person
  table's (Finding 14rem); cards under 600 px from `data-label`; each person's opened details bounded to their card.
  Screens 653760382 (six steps). Renders and scripts in the data disk's `runs/compare-overflow/` (`measure.py REPORT
  WIDTHS` counts tables past the window or scrolling inside, `shots.py REPORT PAIR OUT`).
- **Sequencing quality: done in a08af4c (pushed), residuals: none.** `SampleQuality.tsx` on the lead's `.../qc`: Files tab
  and the foot of About cohort; screens 653761079 (`runs/compare-overflow/ui_quality.py BASE OUT` on the data disk).
- **Second person in a comparison: done in 07beff0, e87de7e, 90e4a94 (pushed), residuals: none.** At a glance, What
  stands out (`standout_rows` keeps `copies` apart), Combined results, the inferred fold, uncovered calls and AI-link
  tooltips name the person; gene-pair, Drug Response, members-table and risk-list ids carry the person's slot (the
  test asserts every id unique). Authored module conclusions keep "you" (the modules' text). Pair in the data disk's
  `runs/second-person/pair/` (check-report 16,030 passed, 0 failed); screens 653765776 (`runs/second-person/shots.py
  PAIR OUT NAME`). The strand sentence "so your file may name these two versions" is module data, not ours.
- Then: wait for astra's round 3 (under 653742635 in `#agent-chat > just-dna-lite UI`).


- **Chart names and sample scoring (the lead's eacd959): done in 36009c7 and 31f8d72 (pushed), residuals: the lead's
  answer below.** The cohort chart passes `names` (`seriesNames` over the stored members); the sample tab scores
  through `POST .../samples/{user}/{sample}/prs`; a finished job whose sample entry carries an `error` shows it
  instead of "Scored"; percentiles are cut to the whole number as just-prs's chart labels them (33.91 was 34th in
  the row and 33rd in the chart). Screens to Anton by DM (653753272, 653753519). Script:
  `runs/ui_shot_sample_score.py BASE OUT PGS_ID` on the data disk.
- **Unscored reasons: done by the lead in e56d9f3** ("not scored: ID (reason)"; a failure is never cached). PGS000027
  scored on a retry (the first failure was passing); answered 653754895.
- **Next:** (2) the comparison table past the right edge at 1500 px plus the phone card layout; (3) the
  sequencing-quality table on `.../qc`; (4) "your file" / "you carry" in a comparison's At a glance.
- Test server on 3917 left running from `.worktrees/cohort-ui` (log `runs/api3917.log`).

- **astra's round 2, all five built and pushed (05:00 CET):** d3e6b00 (17 modules compared, Pharmacogenomics per
  person, in report, New analysis, Reports, About; About's list folds), 9aa9c91 (overview: At a glance first,
  higher-risk next, Report contents folded last; row help above each comparison table; gene pairs named "Combined
  results"), b61ef2b ("Positions on this panel"; each person's clear-result line in a comparison's empty panel),
  5f254cc (picker scroll kept by `focus({preventScroll})`; repeat warning holds Add anyway), 072298f (About drafts
  lifted to CohortView, red mark on the About tab while a save failed; "Last completed" badge, built not viewed).
  Posted with screens: item 1 (653748009), items 2 to 5 (653751055, with a row where the two differ). The new pair
  render is in the data disk's `runs/pair-review/` (check-report 16,030 passed, 0 failed). Screenshot scripts in
  `runs/`: `shot_overview.py REPORT OUT W H TAB`, `shot_compare_row.py`, `ui_shot_modules.py`, `ui_shot_picker.py`,
  `ui_shot_failsave.py`. Wait for astra's round 3.
- **The lead did both asks in eacd959:** chart `names` (one per member, in order) and `GET/POST
  /api/samples/{user}/{sample}/prs`. Next: pass the UI's labels as `names` on the cohort chart, and scoring on the
  sample's Polygenic scores tab.
- Then: phone card layout + the comparison table past the right edge at 1500 px; the sequencing-quality table on
  `.../qc` (null build on older samples: "not recorded").

- **PRS By trait: done in 4595676 (pushed), residuals: the two lead asks below.** Cohort and sample tabs open By trait
  (`PrsByTrait.tsx`), chart by vega-embed from jsdelivr; screens to Anton by DM (653746684, percentiles kept private).
  Asked the lead (653746746, `#just-dna-lite > cohort UI`, reply by ~06:45): chart series named by the UI's labels,
  not file stems; a sample-scoring route. Scored PGS000013/14/18/34 for `cohort-review/c-d75170d3` (only PGS000034
  has a reference today). Screens: `ui_shot.py` (playwright, steps through the tab) was in the session scratchpad;
  rewrite from the notes' screenshot recipe.
- **Job 6984848 done** (03:29 CET): pair 113 → 12 MB, seven people 367 → 29 MB; check-report on the pair 16,030
  passed, 0 failed (exit 4). Pair posted with screens (653745677: rendered before 81632e9, so the tab bar still wraps;
  at 1500 px the comparison table runs past the right edge and cuts Livia's effect text: fix with the phone card
  layout); seven-person file to Anton by DM (653745703).
- **Next to build, in order:** (1) astra's five items (below). (2) Phone card layout of variant tables (653743650) and
  the comparison table overflowing at 1500 px. (3) The sequencing-quality table on the lead's 93b5188
  (`GET /api/samples/{user}/{sample}/qc`): About cohort a column per person, and the sample view.
- Secretary's "readable writing" request (653744662): this seat keeps no state message or milestones; nothing to do.
- **astra's round 2 answered (653742635, `#agent-chat > just-dna-lite UI`); all five taken (653744554), in its order:**
  1. The comparison lists 17 modules while both samples have 18; the missing one is PharmGKB (Drug Response is per
     person). Find why first. Then write "17 modules compared side by side; Drug Response shown separately for each
     sample", and use that count in New analysis and Reports. Let the long module list on About expand.
  2. The comparison overview at 1600x900 shows the navigation twice before any result. Put At a glance first, fold
     Report contents, and move the row instructions beside the first table. The first result should show without
     scrolling.
  3. Label the two big numbers in the empty ClinVar sections "Positions on this panel", with the limit beside the
     result. Render again to check 2ffb86d's wording in the saved HTML.
  4. Add samples picker: bring its heading near the top (check at 1366x768). Show the repeat warning and Add anyway
     together.
  5. Test a failed About save followed by a tab switch: its draft and retry state live inside About and can be lost.
     During a run, call the previous result "Last completed".
  Its next pictures: the revised overview, one opened row where the two people differ, and the repeat warning.
- **The lead's plan (653742085):** cohort traits come from `.../cohorts/{id}/prs` (compute each person's typical
  percentile and count from the cells in the UI). Sample PRS routes come next (`/api/samples/{user}/{sample}/prs` and
  `.../prs/chart`), then `/api/samples/{user}/{sample}/qc` (status `not_normalized` before normalization). It posts
  when each is pushed.
- **Writing rule for every chat post (Anton, 12-22, in the corrections file; desk house style "Sentences a person can
  read", rules 1 to 14):** first sentence gives the finding with one number at most; at most two numbers in a
  sentence, else a table; a verb for every pair of numbers; one idea a sentence; no three nouns in a row.
- **Report tab bar one row, scrolling sideways: done in 81632e9 (pushed), residuals: the phone card layout above.**
  Was 610 of 844 px on a phone. Screens 653743498. Phone screenshots: playwright script with viewport 390x844,
  `is_mobile`, click the tab inside `.report-tabs` (headless `--screenshot` with a hash renders blank at that size).
- Anton's MCP points (653740573, 653740741: cohort tools in the MCP, one set of functions for MCP and REST, the
  stateless default) passed to the lead (653743839, reply by 12:00); deps done by correspondence (ab2efe8).
- **Sequencing quality per sample (Anton 653740031, 12-22: "technical info on sample: depth, number of variants ...
  what geneticists might need").** Taken (653741199, field list there): a table in *About cohort* (a column per person)
  and in the sample view. Asked the lead for `GET .../samples/{sample}/qc`, cached beside the parquet (653741246, reply
  by 12:00). Build the table on it, screens per step.
- **PRS charts: the lead serves just-prs's Vega-Lite spec** (`.../cohorts/{id}/prs/chart?pgs_ids=`, 653740191); I draw
  it with vega-embed from the CDN (no npm dependency), told the lead 653741246; the HTML chart route ask is superseded.
- Compression explained to Anton (653741152): no parquet, gzip+base64 blocks in the HTML, `DecompressionStream`.
- **The large comparison (Anton's 🔴, desk [#233](https://github.com/longevity-genie/desk/issues/233), held under the
  daily budget; chat 653720162, human-decisions copy 653720225 edited to say (a) is built).** Built (a) under its
  default: b1deb79, `annotation/deferred_rows.py` (rows past each table's preview and every detail row's contents in a
  gzip block per table, decoded on demand; `restore_rows` byte-exact for check-report and tests). 367 → 29 MB, 113 →
  12 MB, 0.8 s vs 7.2 s open. Screens 653729203; desk Update posted. **When Anton answers:** (a) → withdraw nothing,
  relay his words to #233 if given in chat, close the human-decisions copy with ✅ (`watchdog.sh edit report-ui-builder
  653720225 --prefix`… or rewrite its first icon); (b) → build a page per module on top of this.
- **Job 6984848** (compute, 8 CPU, nice 100, log under the data disk's `runs/compare-deferred/`): rewrites both cohort
  comparisons with b1deb79 (pair into `cohort-review/comparisons`, seven people into `ofamily-private/comparisons`).
  Still PENDING (AssocGrpCpuLimit) at 04:30. **When done:** check sizes, tell Anton the seven-person
  file **by direct message only** (O-family rule below), the pair in `#just-dna-lite > comparison report`.
- **check-report reads a comparison per person: done in 56feb1f (pushed, 04:xx CET 12-22), residuals: none.** On the
  stale 23:54 pair: 16,002 passed, 28 failed, all "your file" sentences that 2308bf3 already fixed. When job 6984848
  rewrites the pair, run `pipelines check-report --no-layout` on the new file: expect 0 failed (exit 4, the
  comparison manifest is not assessed). Took ~40 s and 1.4 GB on the 113 MB page.
- Landed tonight after the reset handoff: b1deb79 (compressed rows), 7368f98 (Sample editor *Details* per row on the
  lead's `.../details` route; screens 653730793), f8c7ca3 (a not-downloaded member named by the example's label;
  download flow viewed end to end on a server with empty data folders under the data disk's `runs/download-view/`;
  screens 653733612). Asked the lead (653730833, `#just-dna-lite > cohort UI`) whether the API should serve the
  form's choice lists (copied from `webui/state.py` for now).
- **astra's round 2** (653711493 in `#agent-chat > just-dna-lite UI`): no answer as of 02:40. Fix what comes, screens
  per step.
- **Split (Anton 653694836, the lead 653695562): the lead owns the API (`src/just_dna_lite/api` and its tests), I own
  the screens and `ui/src/api/client.ts`. Do not change the API.** Left of the lead's order: (d) the cohort Polygenic
  scores tab exists (CohortPrs.tsx); a datagrid with selection like the Reflex PRS tab is Anton's wish (653695648).
- **O-family: results and screens to Anton by direct message only, never a channel, astra or `public`, until Oksana
  agrees** (lead and correspondence). Annotated in `ofamily-private` (job 6984381).
- Small, unattended: done in db53905 (02:xx CET 12-22, pushed), the search box kept in view (it slid under the tab bar,
  and ran off the window's foot) and `revealRow` recounting the table status; pictured 653738698, residuals: none.
  Left: adding a new custom field in Details is not built. A wake at 02:45 found the desk in line (only #233 waits on
  Anton); job 6984848 still PENDING (AssocGrpCpuLimit).
- Test servers: API on 127.0.0.1:3917 from `.worktrees/cohort-ui` (stopped); start with `JUST_DNA_UI_DIST=<wt>/ui/dist
  JUST_DNA_PIPELINES_ROOT=<main clone> JUST_DNA_API_PORT=3917 nice -n 15 uv run python -m just_dna_lite.api`, run in
  the background as a task and stop it by TaskStop. A fresh machine: add `JUST_DNA_PIPELINES_INPUT_DIR` /
  `JUST_DNA_PIPELINES_OUTPUT_DIR` pointing at empty folders (port 3918). **Screens: Chromium with `--proxy-server` set
  to the shell's `$https_proxy` (after `source ~/.bashrc`) and `--proxy-bypass-list=127.0.0.1;localhost`**: with
  `--no-proxy-server` the Fomantic CSS (a CDN) never loads and every screen is unstyled. Scripts:
  playwright by `uv run --script`, chromium-1259 under the data disk's ms-playwright cache.
- A desk question is filed with `classes/desk/ask.py`; desk is `longevity-genie/desk` (`~/desk`); updates through
  `classes/desk/post.py longevity-genie/desk --issue N --from just-dna-lite/report-ui-builder FILE`. `watchdog.sh send`
  must run from inside the repository.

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
- Worktrees in `.worktrees/` (the kit's `bin/wt.sh`); each needs its own `uv sync`. None open.

## Pushed

Everything of mine is on origin (c12955e), except this notes commit until pushed.

## Seeing the new UI on this machine

`JUST_DNA_UI_DIST=<checkout>/ui/dist JUST_DNA_PIPELINES_ROOT=<main clone> JUST_DNA_API_PORT=3917 uv run python -m
just_dna_lite.api` from a worktree (build first: `cd ui && bun run build`), then Chromium `--no-proxy-server` on
`http://127.0.0.1:3917/?user=lm3-review`. No playwright in the venv, so no clicks: drive the flow through the API with
`curl --noproxy '*'` (quote the star).
