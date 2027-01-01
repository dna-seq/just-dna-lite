# Report and UI builder notes

The state the seat's last holder left. State, not rules: the rules are the priming, `REPORT_UI_BUILDER.md`
beside this file. Everything before 26 December, with each day's landings: this file at commit 48774c5b.


## Making a cohort report (the builder's when the lead does not respond: decision D17, 2026-12-27)

The worked example is the run folder `cohort-1227` under the account's runs, seven people on 24 modules. In order:

1. **Newest code:** a fresh worktree at `origin/main` that nothing else edits while jobs run from it.
2. **Newest modules, in an empty output folder:** `install.py` installs each `just-dna-seq` module at the version the
   production store serves. Never start from an older cohort's results: they carry that day's versions. A version
   "needs a newer app" is said in the post; compare its content signature with the installed one's before calling it old.
3. **People:** `person.sbatch`, one array task a person (2 cores, 32 GB, about 45 minutes with every module's scores).
   Ask for few cores: the group's shared cap leaves only small gaps, and 6-core tasks waited where 2-core ones started.
4. **Read each person's `modules/manifest.json`:** the module count, skipped and failed, before comparing.
5. **Comparison:** `compare.sbatch` runs `compare-report`, then `check-report`.
6. **Click it:** `look.py PAGE OUTDIR` opens every tab at 1440 and 390 px, takes a picture of each and clicks every
   person's cell in At a glance. Look at the pictures before posting.
7. **Post** the page and the pictures under the request, with the module versions and anything left out. The O family's
   pages go to #just-dna-lite only, never into the repository.

## Now (2027-01-01, 15:45 CET)

- **Seven-person report, third version, delivered** (posted under 656395016 as 657827524): run folder `cohort-1229`, its
  README has the checks and the Drive id. Against 30 December, 58 of 126 percentiles moved, the largest by 6 points;
  genotypes and directions are the same. The worktree `cohort-now` is free again. Still open: Cancer risk does not mark
  its prostate places as males only.
- **Ancestry tab on main** (ea2e9877): the report's two sentences and test table in each model's fold, the long account one
  fold deeper; the demo's top bar wraps on a phone. Full click-through passed; pictures in report steps (657822509).
- **Live demo check of 0.3.30: passed**, run by lead-winternewt on the site's data on 1 January at 15:32 CET (their notes).
  Nothing is owed here; a later commit named for the demo needs its own run, which they make.
- **Condition figures as in just-dna-curation at 5bf905b84** (9233a3f4): atrial fibrillation, type 2 diabetes and prostate
  cancer. Draw such a check with `glance-same/draw3.sbatch` (run folder `cohort-1229`, newest modules); `draw2.sbatch` uses
  older modules without those sections. The ages table still waits for the module format's own.
- **This seat does not move the kit pin** (desk question 277 withdrawn, its default applied). All owed pictures are posted.

## Earlier (2026-12-30, 23:50 CET)

- **The search for repeated text in the report's tabs is finished.** On main, each with a picture in report steps: what
  "assumed" and "no data" mean once per positions table (dfbe37be); a called medicine result says shared text once
  (cbd52bcf); a dog's unread places speak of the dog's DNA, chromosomes in counting order (91f43a24).
- **Left on purpose:** the short notices above each Statins table (no effect bar, no figure for how common) and the one
  reason per position in Coronary's closed fold: a reader can jump to one table and read it alone.
- **Reading a test run:** `-k WORD` that matches no test prints nothing in `tl.sh`, which filters the output; run `raw.sh`
  before saying a run was cut off. A suite part that ends with `END 2` and import errors had a broken install: the job
  script now starts its retry from a clean environment.

## Earlier (2026-12-30, 18:00 CET)

- **On main and posted:** "uncertain reading" beside each affected gene in the higher-risk lists, What stands out and At a
  glance; a comparison of many samples counts them in its heading; `check-report` knows "The dog's genotype"
  (0ddcaacf, b9df9861; the lead's 656792526, answered with pictures).
- **On main:** a comparison's undecided gene names the person ("If Livia's two gene versions are ...", d1e7b4ba), and a
  statin paragraph is no longer headed with all five statins (23d6e777). Posted with a picture.
- **On main:** c99897bb, five statin paragraphs that differ only by the medicine's name are said once, "The same holds
  for ...". The suite left only the four known cluster failures (three proxy tests, the Gemini one).
- **The full test suite goes to `GPUrequeue` alone** (`--account=cluster --partition=GPUrequeue`), never with `test` in the
  list: it is an array, and arrays are not allowed in `test`. Five tasks ran there on 30 December by this mistake. Leave
  out node2 as well: it lacks `libatomic.so.1`, which the browser test needs.
- **What is left of "your" in a comparison** is module text, written to one reader on purpose; the app's own headings are
  clean (counted on the comparison of Anton and Livia).
- **The release 0.3.30 is proposed for 2 or 3 January**, so the live check on the real site's data has to fit before it.
- **Test environment:** `envs/report-ui` under the account's data folder, all groups, just-prs 0.12.15. Run tests from it;
  the shared one in `/tmp` is behind main and other programs run from it. On the login node the comparison tests can run
  out of time while Python is still importing: send them to the cluster.

## Earlier the same day (09:00 CET)

- **On main since, pictures posted:** the live check, medicine and dog wording (971b95bd); the comparison's At a glance
  groups conditions by copies needed and says what an undecided gene's results share (230cc3e8); a module's trait index in
  columns (2c0a1666). The medicine wording passed the model reviewer's recheck (656687950).
- **The live site's data:** the lead asked lead-winternewt for a copy or a run there (656679389). Waiting.
- **The check for the live demo** (the lead, 656621962): `scripts/ui_bench/live_check.py`, `docs/UI_BENCH.md`. Runs on a
  stand-in site, run folder `live-check` (`site/`, `live.sbatch`, `out1` to `out4`). It waits for the demo's own
  comparison, about seven minutes after the start. The real site's data has not been through it yet; the release was
  then planned for the week of 5 January.
- **Medicines, 8485f282 on main:** one answer per medicine. The model reviewer's 656660534: "no change" only of places read
  (on main). Not built, since cautions to a reader wait for Anton's review: "show both findings to your
  treating team", "cannot rule out low DPD activity"; "Less" and "Avoid it" stay, on Anton's words of 28 December.
- **Dog reports:** no "population not coded" beside a named breed; the dog's genotype and DNA, never "your"; offspring, never
  children. The file stays "your file": the owner reads the report.
- **The whole-cohort report waits** for just-prs's new table on Hugging Face; the lead says when. Score once.

## Earlier the same day (07:00 CET)

- **The old interface and Reflex are removed from main** (3ab9b3b7; D21), each feature clicked in both first. The list of
  features and what was left out on purpose is in `docs/proposals/PROPOSAL_NEXT_RELEASE.md`; the run folder is
  `no-reflex-1230`. The live demo still runs the old one: moving it is a separate step, last.
- **Polygenic scores tab, on main:** models of one trait that point opposite ways are brought onto one direction
  (0fa1ab30); a heritability card and removal of ticked scores (24533f1c). 0.3.29 has none of it.
- **Whole-cohort report:** the second version is in Anton's REPORTS folder. 16 of its 18 scores have places without a letter
  in just-prs's reference table (just-prs issue 24). The library's fix is in 0.12.13; the app needs a change of its own
  (the lead's, Zulip 656614247) and the new table was not published yet. Score again after both; `cohort-1229/README.md`
  holds the steps.

## Before (2026-12-29, 17:30 CET)

- **The app's scores against PLINK2 are measured (Anton's go, Zulip 656285181).** With just-prs's strand correction off,
  today's app gives the paper's 100 scores exactly; the correction, on by default since, moves 32 of them. Evidence and table:
  `docs/manuscript/benchmarks/2026-12-29-app-against-plink2/`. The writer put it into the
  paper (6f410093).
- **Anton's questions to the writer while Fable is out (656295293):** correspondence answers the referees and similar
  papers; this seat answered user surveys (656296578), the writer applies the wording.
- **Whole-cohort report under way** (the maintainer, 656395016 and 656411505: every public module for people except those
  not updated this month): run folder `cohort-1229`, its `README.md` holds the state and the next steps up to the upload.
- **State at 21:20 CET on 29 December** (the account stop was called off):
  1. Landed: the memory test in a fresh process; results that matter in one sex are red only in that sex (4337c80d).
     Cancer risk's next version has to carry `males_only` on its 40 prostate places before real reports change.
  2. The branch without Reflex at d7df5aef: full suite and the browser click-through (job 7062039) passed. Before it lands:
     0.3.29 out, newer main merged, both versions clicked through side by side, and `uv run serve --immutable` clicked
     through (the lead's condition, 656381552). The proposed release is the week of 5 January.
  3. The percentile against PLINK2 is the lead's measurement (Zulip 656362722); the writer waits for it.

- **The paper's figure is finished:** final picture posted, the writer told, check-report without a failure.
- **On main last:** in Ages and risks the condition, count and axis stay while the people scroll (bc1f013f); names and
  their columns move together, and a condition counted in one sex reads "does not apply" for the other (d1b7b351). The
  lead's two display faults from the 0.3.29 click-through are fixed on main, not in 0.3.29.
- **Report marks (55be06b8, on main):** a module's row flag `males_only` or `females_only` words the badge ("Higher risk
  in males"), and a reading that failed the file's own filter reads "uncertain reading". Dog traits gets the flag in the
  version after 0.1.2, on SLC3A1 with one copy and AMHR2 with two; the dog pages are the lead's to render.
- **Built, held for the release:** branch `no-reflex` at 33982ae9 (local, unpushed; the old interface and its packages
  removed; D21), merged with main up to 718630e8. It lands only after 0.3.29 is out and both interfaces were clicked
  through side by side; merge main again before (the lead's ed3a84e7 changed the comparison since). Tested without
  Reflex: the whole suite on 33982ae9 fails only in three proxy tests, one without a Gemini key, the browser test on a
  node without its library, and `test_a_spike_below_the_process_record...` (memory; passes alone, fails in the full run;
  being compared with main). The browser click-through apart, 13 of 13 steps on 03562fef (`ages/shard/click.sbatch`).
- **Score picker on an empty installation:** says it is loading and lists the traits after 21 s (`ages/shard/first.sbatch`,
  with the lead's 9484d7b5).
- **Stopping a job:** `cancel_job` did not wait for a killed worker (3 of 9 rounds failed on main); the lead landed the
  fix with a test (718630e8). Not in 0.3.29.
- **A fault in 0.3.29 and on main:** a first `uv run start` stopped during `bun install` breaks every later start
  ("astro: command not found"); deleting `ui/node_modules` repairs it. Fixed on main (fc4b2bb7); the lead takes it into 0.3.29.
- **Browser tests on a compute node** need the libraries in `envs/browser-libs` (`LD_LIBRARY_PATH`) and the node's own
  disk for the environment, the checkout and `BUN_INSTALL_CACHE_DIR`; from the shared disk they time out.
- **The improvement loop with the model reviewer** goes on: they use the app as a biohacker, a bioinformatician and a
  medical geneticist, I fix, they check that nothing got worse. The repeated study figure is closed. No change for
  bioethical, legal or gatekeeping reasons without Anton's review.
- **Pictures owed in report steps:** one text per section, heritability, the source line, the animal evidence key, study
  figures without a bar and once per position, the chart axis, comparisons brought to the installed modules.
- **Later, with the lead:** condition ages move into the module format; the lead owns the reading code, I own the tab.
- **Slurm:** `requeue` can wait for days; `test` with account `cluster` takes jobs up to 3 hours and starts at once.
  A changed job keeps its first `MinCPUsNode`, so cancel and submit again.

## Earlier (2026-12-27, 19:45 CET)

- **On main today,** pictures in report steps: a comparison's At a glance is one table, a row per finding and a column per
  person (a8a19632), with wide columns that never shrink and a sideways scroll (5b06e8f2, Anton's word); wide tables show
  that they scroll; a short table keeps its inferred positions, greyed. The Ancestry tab leads with the European model for
  a European genome (ad5b135e; docs/ANCESTRY.md says how the tab reads it).
- **Not looked at:** a full seven-person page with every module, drawn with 5b06e8f2. Seen: the Statins page at a8a19632,
  and the wide columns on the section alone.
- **Waiting:** the Medicines page, `test-just-dna-curation/drug_response` 0.3.1 from the test registry (job 7053858, behind
  the shared core cap; `look/onepage.sh` hands it over). First to the module seat, under 655501752: for TPMT, NUDT15 and
  CYP2D6, how many of the seven genomes get a called pair, an ambiguous one or none (each run's `*_phenotypes.parquet`).
- **Next:** a Cholesterol and blood fats build with `actionability` marks, when the module seat names one: draw it, look at
  "Worth confirming with a doctor", post the picture.
- **Checks to reuse** in `runs/glance`: `preview.py PICKLE OUT "" t` draws At a glance alone from `s7.pkl`; `act.py` presses
  its controls at three widths; `cells.py` clicks every person's cell of a full page. `check-report` measures table widths
  only with a browser named `chromium` on the PATH.
- **App pages in Chromium** need the proxy flags with 127.0.0.1 bypassed, else the stylesheet from the web is missing and the
  page looks broken.
- **Kit:** v0.8.24 is out, held for the batch at 20:11 CET today.

## Earlier (07:10 CET; Anton away since 22:20)

- **On main tonight,** each with a picture in report steps: the X chromosome effect is no longer doubled (befa8ee0); every
  medicine a gene result decides about has its row and is named in its one line (ae36beb2); a comparison's tables become
  grids when the window widens (b9600ae3) and phone cards again when it narrows, the reader's row, open rows and search
  kept (64602f93).
- **Cohort pages handed over:** Clots 3.0.12, Gut 0.3.14, Big Five 3.2.20, Eyes and ears 0.3.11, Coronary 2.4.15 and 2.4.17,
  Bones 0.1.9, Sleep 1.0.18, Drug response 0.2.1. Coronary 2.4.17 passed its review; its page for the release, drawn with
  64602f93, is handed over (`-main-64602f93`). Nothing asked for is left to draw.
- **Drug response for Mom:** no medicine has an answer, because the call at rs4244285 was dropped for low quality.
- **Tests:** `final8/t14/part-v.sbatch` and `files-v.sbatch` with `TREE=<worktree>` run on the `.venv` of the worktree
  `medicine-rows` (just-prs 0.12.7, prs-ui 0.5.6), kept for that; `main-click`'s is older and serves the page jobs. Four files
  fail only on compute nodes: `env4.sh TREE` runs them on the login node (the click-through takes six minutes).
- **A fresh `.venv` on the shared disk** is not whole for other machines at once: tests started a minute after `uv sync`
  missed files that were there two minutes later. Wait, then rerun only what failed.
- **Checks to reuse** in `runs/title-pages/look`: `rotate.py PAGE PNG TABLE` (wide, phone, wide, phone; the table needs seven
  rows shown), `rowlink.py PAGE` (links after widening), `medtable.py PAGE OUTDIR`, `redraw.sh MODULE USERDIR TREE OUT`.

## Earlier (2026-12-26, midnight)

- **Waiting on the module seat:** Gut, liver and teeth 0.3.14 (six hernia texts on X say nothing of a man's one copy; 0.3.13
  is dropped), and a new Cholesterol and blood fats build once the curation export can write `actionability` (3.0.15 has
  none, so lipoprotein(a) does not reach "Worth confirming with a doctor"). When a marked build comes: draw it, look at
  the list, post the picture in report steps.
- **Handed over tonight, in review:** Clots 3.0.11, Coronary 2.4.14, Eyes and ears 0.3.10, Big Five 3.2.19.
- **Issue 66, part 3** is on main (ff84f70a): each start prints "Default modules on this computer: N of M" and the installer
  trials report it. The Windows part first runs with the next installer build; close the issue once all three show the line.
- **Told Anton, no answer needed:** the red warning keeps "Never start, stop or change a medicine because of this page".
- **Drawing pages:** add a line to `runs/title-pages/five.tsv` as `sbatch render3.sbatch` prints the job, then
  `look/onepage.sh JOB LOG SHORT NEW OLD` waits, hands the page over, compares and clicks it in parts; `look/xnote.py OLD
  NEW` compares results setting aside our own note on a single X. `RENDER_TREE` is `.worktrees/render-main`.
- **Before a push that rewords the page:** run every test file, `final8/t14/files-tree.sbatch N 14` plus the parts of
  test_report_logic and test_compare_report. A hand-picked list missed test_sample_ancestry on 26 December.
- **Before telling another seat that something is missing or wrong,** read the whole text and what is visible on the page:
  three messages had to be corrected tonight (a printed excerpt, a hidden count line, a search for one wording).

## Earlier (20:45 CET; Anton present)

- **Landed since 18:35:** two equal letters on X may be a man's one copy, said wherever copies are counted (`x_pair`); an
  assistant question about a gene result says when it is partly inferred; the red warning in Anton's own words, and no
  "this, not that" phrasing (docs/REPORT_VOICE.md, "Say what it is"). Pictures: report steps.
- **Handed over for the model-reviewer (back 01:00 CET, 27 December):** the seven-person Lactose tolerance 2.0.4 page. Eyes 0.3.9,
  bodybuilding 2.0.9 and statin 0.3.8 are public; coronary 2.4.13 waits on the curator dropping rs527052.
- The module texts for men on X (fourteen spots) are the curation team's; they have the list.
- **Reading a comparison page by script:** on a wide screen its rows are `.tabulator-row`, drawn once scrolled into view;
  on a phone they are `tr.compare-row`. `runs/title-pages/xpair.sbatch` redraws a page from annotations already made;
  `xwatch.sh` waits for a page and its test parts.

## Earlier (18:35 CET)

- **On main since 15:30:** "How common is it" above a table, from the module's README (63d67553); a comparison's bars and an
  opened row name their unit (63d67553, f15e8f5a); one paper's same number for two outcomes takes the unit by the row's
  significance (83d9f4f8); the "By gene" tab (51f2da9d; desk question 250 withdrawn, default applied). Pictures: #just-dna-lite,
  topic "report steps".
- **Landed (8f4fae3a, 18:30 CET):** "Worth confirming with a doctor", Anton's list with their red warning (D16,
  `action_steps.py`). Drawn on all seven people with drug response 0.1.4 and Statin response 0.3.8, every link clicked,
  posted to report steps (655311466). Next for it: the curation team marks Factor V Leiden, lipoprotein(a) and TCF4
  `actionable`, and gives SLCO1B1 rows a direction (told the curator, 655311509); then redraw and post.
- This machine's installed drug response is 0.1.2, which matches no CYP2C19 pair for five of the seven: use the
  published 0.1.4 (`runs/title-pages/modules/confirm_first/`) when drawing. `runs/title-pages/confirm.sbatch` draws both.
- **Cohort pages asked by just-dna-curation: the queue is empty.** All handed over and clicked at 1440 and 390 px. Waiting
  for a reviewer (the model-reviewer is back at 20:00 CET): eyes 0.3.9, coronary 2.4.13, bodybuilding 2.0.9.
- **Open at coronary rs527052:** the A/A finding reads "cannot be told" while the effect line still says "carries no copy of
  G". The module seat chooses: empty effect allele and size on that row (no code here), or a new flag built here.
- **CYP2C9 is undecided for all seven people** because rs1304490498 is missing in every file; the curator was asked whether
  that rare place must be read before the common pairs are named (655301155).
- **How a page is made and checked:** `runs/title-pages/batch3.tsv` lists the jobs, `watch.sh` reports each end once, and
  `look/full.sh LOG SHORT NEW OLD` copies a page to the hand-over folder (never over one), compares every person's rows with
  the old page and clicks tabs, links, folds, rows, searches and sorting (a page with many links outlasts its two minutes:
  run `clickall.py` alone in the background). A module needs its own `<module>.yaml` there; `render3.sbatch` says so. A job that "FAILED" with exit 4 only lacked a browser.

## Earlier on 2026-12-26 (14:55 CET)

- **Gene activity (RM19, GTEx v8)** is on main: an opened row says whether a nearby gene is more or less active with the
  variant. Two readers reviewed the rendered report; the scientific one recomputed all 201 rows. It shows only where the
  data are fetched (`pipelines prepare-caches --lane gtex_eqtl`, 900 MB): this machine has them; the live demo was not checked.
  Left, optional: a gene known only by its clone name is listed last even where its link is the widest.
- **On main today:** "What stands out" names the group a figure is about (b50ca29f); the sentences every assistant question
  repeats are stored once a page (d2462db8). Posted with a picture (655267391).
- **Cohort pages:** the six asked for are all handed over (cognition 3.0.5, Big Five 3.2.17, bones 0.1.7, gut 0.3.11, eyes
  0.3.6, blood fats 3.0.14), drawn from d2462db8, none clicked by me; the model reviewer rechecks them.
- **Module pages:** `runs/title-pages/`: rows in `batch2.tsv`, `render3.sbatch`, then `handover.sh` copies a page to the
  curation hand-over folder only if the digest is the asked one and check-report has no failure.
- **Checks to reuse:** `runs/mainclick/ask2.py PAGE RSID PNG` opens a row and clicks an assistant link; tables exist only once
  scrolled into view, and a short table has no search box. `runs/title-pages/intro.sbatch` and `look-*.sbatch` redraw a
  comparison from annotations already made, with another worktree's code.
- **DuckDB:** join a registered table; spelling positions out in an IN list took 27 s where the join took 0.6.
- **Waits for Anton's word, never lands without it:** branch `key-finding` (worktree `missing-defaults`), a violet edge and
  "Key finding" label for rows a module flags `key_finding`: [desk question 266](https://github.com/longevity-genie/desk/issues/266),
  whose default leaves it off.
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
3. Ancestry: a tab per model with "About this model" (655034607, mockup 655037886), once `details` is served.
4. The queue and progress fields on the score page (655033073); more than 200 score ids is a 400.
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
- **RM14** (the report as its owner reads it) and **RM19** (variant biology and gene activity; see Now).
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
