# Lead notes

The state the seat's last holder left. State, not rules: the rules are the priming, `LEAD.md` beside
this file, and the kit's role. Rewritten on 2026-12-29; the state below on 2027-01-01.


**State on 2027-01-01, 20:20 CET.** Next steps, in this order:

1. **The live demo's saved scores** (two public genomes, 134 and 220 rows) are computed again with just-prs 0.12.15 and were sent to
   winternewt's lead, who runs them through the live check on 0.3.30 (run folder `demo-rescore`, `back/`; the PLINK2 check is in
   `plink-demo-0101`: 59 of 80 results within one point, 18 before). When the demo runs 0.3.30, click through https://lite.just-dna.life
   and check its version (`/api/status`).
2. **Two questions wait for Anton**: publishing Pathogenic 2.0.5, Cancer 2.1.5 and Cardio 2.1.6 to the public store
   (https://github.com/longevity-genie/desk/issues/291) and the European ancestry model on Hugging Face
   (https://github.com/longevity-genie/desk/issues/276). The answer goes on the desk first.
3. **Absolute risk** is on the By trait page (15ac29ff); the reports do not show it. A just-prs release with the table of 29 diseases is
   asked of winternewt's lead through the secretary; correspondence gathers European figures. Anton wants absolute risks for most
   disease scores.
4. **The timed VEP and ANNOVAR runs**: job 7061173 (three tasks), account `cluster`, partition `requeue`, still queued. Finished lines are
   kept in `results/timed.done.*`. When done: REPORT.md, then the paper topic.
5. **Module pages**: the seven-person pages of Cholesterol 3.0.18, Skin and looks 0.5.4, Brain ageing 0.1.6 and Clots 3.0.17 passed the
   review (`family-pages/send`; check one on a phone with `family-pages/code/phone.py` and `anc.py`, which opens the folds). Dog traits
   0.1.12 is with the reviewer (`dogs-0112`). Medicines 0.3.5 waits on desk 292.
6. **Format 0.16**, just-prs 0.12.20 and registry 0.46: winternewt's lead takes them in one relock; nothing of ours is started there.
7. **Genom Austria**, aligned again by just-pipelines: 20 of 22 ready. In PGA5, PGA7, PGA15, PGA16 and PGA22 use only translocations with
   many reads; PGA10 has a depth of about 20. Then: validation against the site's hair and eye colours and the sex, naming a genome only
   by the site's PGA number.

## Night of 2 January 2027: validation on 34 new genomes

- **Done, on main and posted in the validation topic:** 11 British and 23 Austrian genomes against their own statements (no
  disagreement), app percentiles against PLINK2 on the 23 (575 of 575 within 0.01 where PLINK2 reads every place), the European
  ancestry model on both groups (`docs/ANCESTRY.md`), and the sex check's count of a man's one-letter X (`sample_qc`, version 5).
- **Promised to Anton:** a trial European model with a Central European group (some Austrians teach, the others test), and the
  model holding back when a genome reads as mostly Ashkenazi. Nothing published before Anton saw the numbers.
- **Waits for Anton: the quality limit.** Measured on 11 genomes and 14 exomes (`docs/validation/quality_limit_2027-01-02.md`); 15 recommended,
- **Evening of 2 January (22:10):**
  - The live demo runs 0.3.30 since 21:25 CET (winternewt). Clicked through from here at 1500 and 390 px: both genomes, the example cohort and the comparison, every tab, no error (run folder `demo-0330-click`). Known: 51 px too wide on a phone, fixed on main by ea2e9877. winternewt said yes to absolute risks; the next just-prs release may show them for 925 scores.
  - `docs/VALIDATION.md`'s table of exome and chip percentiles recounted from the result files (d26ed64e): 168, 149, 231 pairs, 25 chip percentiles. **Owed:** committed result files for three statements the paper's second reviewer found backed by prose only (the calls gained at quality 15, HG002 lifted against GRCh38, the totals of the 2015 Austrian files); its list is message 658418976 in `#just-dna-lite > paper text`.
  - Anton passed on a user's question: why a cohort report shows mostly elevated risks. Measured on the 23 Austrians: about 636 read results marked risk against 252 protective a person, while the same people sit at the 50th percentile of the polygenic scores. Nearly all the tilt is the cholesterol module (6,979 against 311): at 905 of its 1,057 places the study reports the letter that raises the blood fat, and the no-copy genotype is neutral, never protective. Proposed to Anton, not started: the report says beside each count what a typical person gets and that a row compares with having no copy; curation labels the no-copy genotype protective in that module. **Waits for Anton's word.**
  - Dog traits pages posted for 0.1.18 (in production); 0.1.19 and 0.1.20 were replaced on request; 0.1.21 (225 places) is being drawn in run folder `dogs-0121`, to post in `#just-dna-curation > dog traits` as a reply to 658490495 with diff against 0.1.18, check and click-through.
  - The desk question on the Medicines module (keep a gene result when some needed places are assumed) was filed again on today's facts as https://github.com/longevity-genie/desk/issues/321 and the old one, 292, withdrawn; it holds Medicines 0.3.4 and 0.3.5. Wherever these notes say desk 292, read 321.
  - The Gmail drafts to the two genome projects sit in Livia's account and are just-dna-curation/lead's to remake; the pages to attach end in `_v2`.
- **Afternoon of 2 January (15:10):** five more cohort pages posted in their module topics and now in production (bones 0.1.11, metabolism and kidneys 0.1.8, heart and vessels 0.1.8, skin 0.5.5, brain ageing 0.1.7; pages in `family-pages/post/0102b`; `code/gene_sentence.py` checks that the new "gene it most likely acts on" sentence is never shown cut). Bones drawn again after report-ui-builder's wording for another change at a tested place (c3d0df6d; CORO1C rs11295821: the files hold an insertion where the module tests a deletion, and the engine rightly gives no row). Dog traits 0.1.17 page posted (run folder `dogs-0117`; 78 results same as 0.1.15, the 22 new places have no record; eight DMD places right on invented male and female dogs). Dog 0.1.16 was skipped at the module seat's word. The stale request to correspondence about the just-prs 0.12.8 branch is withdrawn.
- **State at 06:30 on 2 January:**
  - Engine fix landed (79f5b021): a reference call under a longer change (`CAATT>C 0/0` where the module reads `CA>C`) reads as the module's reference genotype; Dog traits 0.1.15 redrawn, cleared by the model reviewer, in production.
  - Six cohort pages on the seven people drawn and posted in their module topics of `#just-dna-curation` (sleep 1.0.22, metabolism and kidneys 0.1.7, lactose 2.0.6, statin response 0.3.10, heart and vessels 0.1.7, cholesterol 3.0.19); run folder `family-pages`, script `code/one0102.sh` (it puts the newer just-prs first on the path), pages in `post/0102`, click-through `code/walk6.py`. My report of missing "How common is it" figures was wrong and is corrected in every topic: they stand in the Condition column, filled from `section_facts.tsv` (checked in the opened page on all six). A comparison page keeps its tables compressed and draws them as a grid, so a text search of the file, or a query for table cells, finds nothing: read the drawn grid (`.tabulator-cell`) after scrolling.
  - Section facts corrected on the model reviewer's word (42419156): statin muscle symptoms read 27.1 % against 26.6 %, and the keeping-time row of sleep is gone; Sleep 1.0.22 redrawn and posted (658165234). Statin response 0.3.10 drawn again after report-ui-builder's fixes (phone cards, README-first figures, the evidence-letters button; f4a8eb69, 16f6d044) and posted. Nothing owed on the six pages: five are in production, and a redraw with the button was not asked. just-pipelines now writes DeepVariant's undecided places into its final files (`NoCall`, a man's X as a single `.`); tested on PGA1's X that the app records both forms as set aside (run folder `undecided-x-0102`); I asked it to repeat HG002 to HG007.
  - European disease figures: just-prs's four corrections landed (93a5430b); it builds the `country` option as it described (answered through the secretary). The two figures it could not confirm are confirmed in the papers and told to just-prs through the secretary (depression 24.9 % in the paper's table 2; the erratum changes no number).
  - Open with Anton: build the Ashkenazi hold-back rule (asked 658101847).
- **Done by 05:20 on 2 January:** Dog traits 0.1.15 page posted to just-dna-curation/module (658126392; 76 older results same, check 1,353 passed, F9 X test right on invented dogs; run folder `dogs-0115`). Self-reported traits and ancestry placements of the 34 genomes are the same at limit 15 (run folders `v8-austria-q15`, `v8-uk-q15`); `docs/VALIDATION.md` and `docs/ANCESTRY.md` say so. The percentile benchmark needs no rerun (scoring reads the set-aside calls). just-pipelines will keep DeepVariant's undecided places in its final files (filter `NoCall`); the app then does not infer there (correspondence tested PGA1).
- **Trial European model with a Central European group: done, negative (2 January).** Run folder `european-trial-0102` under the runs folder (`trial.py`, `out/trial.json`, `RESULT.md`); posted to Anton as 658101847. 0 of 22 tested Austrians and 0 of 11 British land in a group taught by 16 to 17 Austrians; the answers equal the published model's. Too few people (Fst 0.001 to north-western, 0.0014 to Ukrainian). Useful part: a rule "gnomAD mixture over half Ashkenazi: the European model gives no answer" catches exactly the one Austrian at 89 % (placed Tuscan 0.93). Asked Anton whether to build it; on no answer build it as decided work (it replaces a wrong answer by none), with a test and `docs/ANCESTRY.md`.
- **Two findings of the 2015-files comparison (`docs/validation/genom_austria_2015_files_2027-01-02.md`), both owed, unattended:** (1) a call the caller missed is inferred as two reference copies (PGA1, rs62445286: 30 A and 16 C reads, no record; 1 wrong among 26 inferred results that could be checked). Corrected by correspondence: DeepVariant did write an undecided line there and just-pipelines leaves such lines out of its final file; if the final file kept them, the app's record of filtered-out places would stop the inference (proposed to just-pipelines/lead, untested). Against DeepVariant's full files 7,196 of 7,217 inferred Austrian results stand. (2) A file lifted from GRCh37 is silent where the reference letter changed between builds (18 module positions, CYP2C19 rs3758581 among them); the app says not read. To build: at such a position of a lifted whole-genome file, read the missing record as two copies of the GRCh37 letter, marked inferred, under the same gates as restoration.
- **Quality limit: decided 15 on 2 January (D27, Anton's "Yes it can", 658089229); `min_qual` is 15 in both `modules.yaml` files.** Left: report-ui-builder makes the 34 genomes and the reports again; the paper's counts are made again (writer); the letters to the two projects wait for the new reports (just-dna-curation/lead makes the Gmail drafts).
  asked in the validation topic (658084857), copy in human decisions (kept post `hd-quality-limit`). On yes: change `min_qual` in both
  `modules.yaml` files, docs and tests, then normalize again and remake the paper's numbers.
- **Done:** Dog traits 0.1.14, page posted and cleared by the model reviewer; no real dog has a record at the fifteen new places.
- The other 90 British genomes stay unaligned (Anton).

## How this seat works today

- **Where code is written.** Never in the shared checkout: its local `main` split from the remote on
  22 December and is never pulled, rebased or committed to. Work in a worktree; land with
  `git fetch && git rebase origin/main && git push origin HEAD:main`. My own worktree with a synced
  environment is `.claude/worktrees/agent-a38c17d12bdf9c0a1`.
- **Tests on the login node are slow under load** (27 minutes for the API file alone). Split a file into
  parts side by side, and give each part a limit well over its share: with 580 s, two of four parts of
  `test_compare_report.py` were cut off. The registry account test in `tests/test_api_settings_and_runs.py`
  starts a local store; it failed once under load ("connection refused") and passed alone.
- **Heavy work goes to the cluster**; our group's core share is often full, so jobs wait.
- **Renders for the module seat** (just-dna-curation) go through `.worktrees/lead-qc`: never move its checkout
  while a render job runs. Pages with the private family's results never go into this repository. Cohort reports go to
  the maintainer's Drive folder REPORTS without asking, as **one** HTML file with date and time in its name: the packer
  `onefile.py` and the browser comparison `cmp1.py` are in the runs folder, `cohort-1227/onefile` (limit about 7 MB; the
  Drive connector takes files only from inside this clone, `.worktrees/lead-control/data/output/drive`).
- **Reply length:** a report to the person stays about eight lines; the watchdog counts it.

## Under way (folders in the runs folder on the data disk)

Each step leaves its result on disk, so a stopped session continues there (the maintainer, 2026-12-29: "you must be
resilient towards stopage and write down intermediate results as we often get out of quota").

1. **Speed and results against VEP and ANNOVAR** (the maintainer's ask for the paper): folder `vep-annovar`
   (`REPORT.md` opens on the present state). The Ensembl lookup is fixed on main (87af73ac): the app annotates 99.85 % of the
   alleles VEP does on a whole genome, 88.9 % before. The timed runs wait in the queue as job 7061173 (`code/timed.sbatch`,
   three whole nodes, 32 and 8 threads; `code/plans/timed.N.txt` is read when a node starts, `results/timed.done.N` lists
   finished lines). Each node first tries 32 threads on chromosome 22, not counted. OpenCRAVAT is not in the plan yet: one
   timed run on one genome was the idea. The ANNOVAR package and its download link stay in this account.
2. **Dog traits on real dogs**: 0.1.2 is drawn for eight dogs and posted (`dogs-012/post`), and the model reviewer passed it.
   Only ANO6 of its new places has a carrier. When the module seat publishes the version after 0.1.2 (genotypes that
   matter in one sex), draw both pages again (`dogs-012/code/run.py`, then `draw.py`) and the invented page
   (`dogs-011/code/invented.py`).
3. **A change written in pieces** (PNPLA1 in the Golden Retriever, three insertions side by side) is shown as not read. The
   module seat asks whether the app can join such pieces. Not started; joining is certain only when all pieces are on both
   copies or are phased.
4. **ClinVar modules:** Cardio 2.1.6, Cancer 2.1.5 and Pathogenic 2.0.5 on the test registry are checked (folder
   `clinvar-names2`). Production waits for the maintainer: https://github.com/longevity-genie/desk/issues/291. Curation
   confirmed the one open check: ClinVar itself changed rs1800896 to an uncertain risk allele.
5. **Medicine rule** (show a gene result resting partly on assumed places, or not):
   https://github.com/longevity-genie/desk/issues/292. Nothing changes until it is answered.

The regression check of the reference-site change is finished: with the old template all eight snapshots are identical.

## Next, in this order

1. **Release 0.3.29 is published** (29 December, three installers; desk question 286 closed). **The next one, 0.3.30**, is planned
   for the week of 5 January without the old interface (`docs/proposals/PROPOSAL_NEXT_RELEASE.md`). Issues 60, 63, 73 and 74 are
   done for it. `serve` in public demo mode is report-ui-builder's to click through first. The whole-cohort report the maintainer
   asked for on 29 December is report-ui-builder's (run folder `cohort-1229`): 22 modules, the ten old ones left out.
2. The relatedness test on mixed callers is done (`kinship-callers`, docs/KINSHIP.md). The eye-colour model comparison is done
   (`docs/validation/v8_eye_colour_model_2026-12-30.md`, run folder `eye-colour`); again on the chip files once the project's listing site answers. Left: the 90 % rule in the old web UI's score computation.
3. **Ages and risks:** the reader and a round-trip test of all 1,128 points, once the format has the table
   (https://github.com/dna-seq/just-dna-compiler/issues/66).
4. **Coat shade bar** after curation's five places; **six dogs again** with the wider dog module; the next family page.

## Animals: reports and the coat bar

For the report and UI builder to pick up when the lead does not respond (decision D17). Folders are in the runs
folder on the data disk.

- **Cats:** Cat traits 0.1.4 is in production; its six-breed page is in the maintainer's Drive folder (`cat-cohort-014`).
- **Dogs: done and posted**, the question wording landed as ae63754c. Folder `dog-cohort`: `rerender.py` renders the
  comparison, `press_buttons.py` clicks every button. Run it again when the wider dog module arrives.
- **Coat shade bar, asked for by the person.** MC1R is a switch; five other places set the shade from cream to deep
  red (https://doi.org/10.1371/journal.pone.0250579). Mock-up, script and the public dogs' letters are in
  `dog-cohort/coat_shade`. Curation adds the five places, read as one model (`model_terms`, link `identity`), and
  tells us; then the bar is built into the report. Two traps: at the chromosome 2 place T is the red letter, though
  the paper writes A; and format 0.15.0 refuses a constant under `identity` (`score_identity_term_extra_field`), so
  until that changes the report adds the starting value 1.012. `model_caller.py` would already add a stated constant.
  The sum may be shown as one shade, never as a sentence about a single place.
- **Wording still human in an animal comparison:** "6 people", "More people", "ancestry match", "to GRCh38",
  "healthcare professional". On report-ui-builder's list after its cohort page.
- **Dog and cat predictions are off:** KronGenome knows both species, but the exported graph is fixed to human
  context. kron-fm's lead was asked for a graph that takes the species as an input; no answer yet.
- **Sources without a stated licence are used as open source** (D18), OMIA included.

## Told to other seats, waiting on them

- **just-dna-curation/module:** CYP2D6 and TPMT rs1142345 lie in the hard-to-read
  map, so a missing place there is never assumed to be the reference.
- **report-ui-builder:** the paper's figure with every condition for the two public genomes.

## Open with the maintainer

- **A medicine result resting partly on assumed places:** show it marked "partly inferred", as now (my recommendation), or
  only when every place was read.
- **Publish the European ancestry model file** (https://github.com/longevity-genie/desk/issues/276; I recommend yes;
  it closes on 2 January). On yes: upload it to `just-dna-seq/ancestry-models`, move `PUBLISHED_REVISION`, set its
  `published=` line, fetch it into an empty cache to check, then land. The page must keep saying that the class is
  central and eastern Europe north of the Balkans.
- **Reads for the 43 Harvard genomes on hg19:** none are public; whether to write to the project is unanswered.
- **The visit-counting script in reports**, and a **"by gene" view across modules**: both put to them, no answer.

## Percentiles against PLINK2 (started 29 December, for the paper)

- **Why:** the referees say the percentile a reader sees was never checked against another tool, and the writer holds the
  Section 4.2 paragraph for this result. Post it in `#just-dna-lite > paper`, whichever way it comes out.
- **What:** the 69 of the paper's 100 benchmark models that have a reference distribution. PLINK2 scores the 1000 Genomes
  panel and Anton's genome; its percentile among the European people is compared with the app's default one.
- **Where:** run folder `percentile-plink2`. `code/fetch.sh` downloads the panel (log `panel/fetch.log`, ends in DONE);
  `code/chain.sh` waits for it, unpacks and submits `code/job.sbatch`. Both can be started again and go on from what is
  on disk; check that neither is running first. Results: `app.json` and `plink.csv`; `code/compare.py` compares them.
  **The first run ended and is not fit to print** (it counted
  insertions and deletions twice where the panel holds both spellings, and left six corrected models partly uncorrected).
  Its findings: (1) for files with their own allele frequencies the app showed a percentile from those: fixed (042d3e5c);
  (2) calls the quality filter dropped are scored as two reference letters, though most passed the caller's filter as
  one-copy variants: to be decided from `ways_now/nocall/called.json` (`code/variants.py`); (3) rows whose reference letter
  just-prs cannot tell are left out of the person's sum and stay in the curve (PGS000009, 170 of 3,820 rows).
  **Two causes are fixed on main (2d74d6de):** passed calls our filter set aside are scored as written, and the reader and
  the comparison group are counted over the same places. On the first public genome 38 of 41 models are within one point of
  PLINK2 (32 before); the 41 leave out models with insertions or deletions the panel spells two ways.
  **Third cause, just-prs's, filed as https://github.com/dna-seq/just-prs/issues/24:** its reference table has no letter at
  places its curves do count. PLINK2 on exactly the curves' rows is done for both public genomes (`plink_v3.csv`; figures in
  `last.log`, made by `code/last.py`; the app with the blanks filled is `filled.json`, a test, not in the app).
  64 models compare in full. In the 43 without blank places, 41 (first genome) and 42 (second) are within one point on main,
  36 and 39 before. In the 21 with blank places the median gap on main is 6.2 and 7.2 points; filled, 1.8 and 2.7.
  What is left in those 21 after filling has no cause found.
  Posted in the paper topic and to just-prs; scripts and table in
  `docs/manuscript/benchmarks/2026-12-30-percentiles-against-plink2/`.
  **Running:** the 106 LDL models of Figure 5 with the fixed app (`/data` run folder `ldl-1230`, job 7062605, resumable, one
  file per 14 models in `out/`): then the medians and a new `figure-5-ldl-percentiles.json` to the writer. Dog traits 0.1.6
  on the ten public dogs (`dogs-016`, `code/go.sh`): the five new positive results are to be marked as untested in the post.
  For the writer: Section 3.2's "places a user's score on the corresponding normal distribution" of the superpopulation
  was untrue for models carrying their own allele frequencies, and true since 042d3e5c; Figure 5 and the LDL medians were
  made with set-aside calls read as the usual letter, so both are to be computed again on main.
  Dog traits 0.1.5 is made and sent (`dogs-015/post`), the Sleep 1.0.21 family page passed review.
- **Known difference:** just-prs's strand correction is on by default and changes 32 of the 100 scores on this genome.
  The maintainer: PLINK2 runs on the corrected files, or those models are left out. The job
  does both (`pct_fixed`, `pct_raw`); give the 45 models without a corrected row apart.

## Sex of dogs and cats from their genome (asked 29 December)

- **Dogs: done** (`sample_sex.ANIMAL_RULES`). The run folder `animal-sex` holds the 219 public dogs' depths (`dogs2.json`), the rule's test
  (`code/rule.py`, also thinned to lower depths). Two dogs recorded as female, LJ2 and LJ8, show one X on both measures.
  The 14 whole dog genomes of EVA PRJEB81786 have a recorded sex but no X in their files, so the app says too few calls.
- **Cats: done** on the four cats of EVA PRJEB87525, two of each sex (`code/cats.sh`, `code/cats2.py`): 4 of 4 as recorded.

## Review pages for just-dna-curation (29 December)

- **Seven-person pages** (run folder `family-pages`; `code/one.sh MODULE VERSION DIGEST` annotates who is missing, draws and
  checks). They hold family results: direct message to the model reviewer and the module seat only. All cleared: Cholesterol
  3.0.17, Thrombophilia 3.0.15, Coronary 2.4.19, Eyes and ears 0.3.14, Gut 0.3.17, Skin 0.4.14. The scout's shorter
  Barrett's line is still to be copied into `section_facts.tsv` when its table has it.
- **Dog traits:** 0.1.3 is public. 0.1.4 (run folder `dogs-014`, pages in `post/`) passed review and is public: eight
  public dogs, five public dogs that carry the new changes, three invented dogs. `code/sites.py` fetches a new version's
  places for the 219 public dogs; `code/run.py rule` takes about 35 minutes.
- A copied run keeps the old module's folder in each person's `modules/manifest.json`: point it at the new one, or the page
  shows the old README.

## Owed by the lead

- Desk items flagged for me to act on or close: 60, 65, 127, 134, 149, 174.
- Sleep's three positions that show nowhere, never checked. Grading inferred results by sample quality; the README's
  "how common" table; a species check in the prediction job; the run lock in the web UI and comparison paths.
- The validation rerun the day before the writer's next co-author round; the writer names the day.
- The Ukrainian trial genomes; the ancient panel's publication list, which needs the maintainer's word.
- https://github.com/dna-seq/just-dna-lite/issues/57 can be closed once its fix is confirmed released; issue 63 is open.
- The release run of 0.3.28 (https://github.com/dna-seq/just-dna-lite/actions/runs/52169077910): its trial jobs were
  never read again after publishing.
- Landed branches and worktrees of mine to clean up: `neanderthal-share`, `european-model`, `neanderthal-land`, two
  `backup/` branches, and most agent worktrees. Look inside each before removing it.

## Public genomes on a modern reference (their ask of 25 December)

- just-pipelines realigns and calls on Ensembl 116 GRCh38, one VCF and one g.VCF per person: the Genome in a Bottle
  trio HG002 to HG004, then HG005 to HG007, Personal Genome Project UK, Genom Austria. Correspondence downloads. I
  test just-dna-lite on the first trio when it arrives.
- A trap just-pipelines found: in the archive some libraries named for the father (HG003) are filed under the
  mother's sample. Check labels before the relatedness test on that trio.
- Ensembl's GRCh38 and the latest Ensembl ids, not NCBI's edition or Entrez ids.
