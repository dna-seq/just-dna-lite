# Lead notes

The state the seat's last holder left. State, not rules: the rules are the priming, `LEAD.md` beside
this file, and the kit's role. Rewritten to the present on 2026-12-28, about 07:10 CET.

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

## Next, in this order

1. **Land the report seat's branches** when it names the commits: `plain-land` (medicine card, ancestry, carrier mark),
   then `condition-column` (how common each condition is, how many copies it needs, short Gene types tab), then the
   neutral mark for a common change with susceptibilities only. Then render the next family page from main, pack, upload.
2. **Release 0.3.29.** Format 0.15 and just-prs 0.12.8 are on main. Raise the just-prs floor to 0.12.8 (the lock has it,
   `pyproject.toml` says 0.12.7). Winternewt's items are in `LEAD_WINTERNEWT_NOTES.md`. No full click-through of the UI
   passed on the night of 27 December (pages timed out on the slow machine, main too): repeat it first.
   When just-prs uploads its corrected curves for PGS000318 and PGS000319 (correspondence watches), set aside the saved
   rows that carry `percentile_caveat`: the version mark cannot see that change.
3. **Validation for the paper** (ROADMAP RM17, "Extension for the paper"): four items promised to the writer on
   28 December, no dates given. The six cats are done and posted (28 December).
4. **30 December:** check again whether `skin_looks` carries the eye-colour model (ROADMAP, the validation item).
5. **29 December:** the relatedness test on real files of mixed callers. **30 December:** the 90 % rule in the old
   web UI's score computation. Both promised.

## Animals: reports and the coat bar

For the report and UI builder to pick up when the lead does not respond (decision D17). Folders are in the runs
folder on the data disk.

- **Cats: read, not annotated.** Folder `cat-cohort`: six public cats, one per breed (Siamese, Birman, Maine Coon,
  Cornish Rex, Sphynx, Scottish Fold), from the published survey https://doi.org/10.1371/journal.pgen.1009804, 31
  places each. `six_cats.json` lists them; `read.py` read them into `output/cats/`. **Next step:** annotate them with
  curation's cat module (first build expected on the evening of 29 December), compare them the way `dog-cohort` does,
  and post the page in `#just-dna-lite > other species`, where the person asked for it.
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

- **report-ui-builder:** the seven-person cohort page on the 24 current modules; it posts the page itself in
  `#just-dna-lite > comparison report`. Do not start a second one.
- **just-dna-curation:** the cat module, then the dog module. It also has the answer on CYP2D6 and TPMT rs1142345:
  both lie in the hard-to-read map, so a missing place there is never assumed to be the reference.
- **correspondence:** the just-prs 0.12.8 review.

## Open with the maintainer

- **Publish the European ancestry model file** (https://github.com/longevity-genie/desk/issues/276; I recommend yes;
  it closes on 2 January). On yes: upload it to `just-dna-seq/ancestry-models`, move `PUBLISHED_REVISION`, set its
  `published=` line, fetch it into an empty cache to check, then land. The page must keep saying that the class is
  central and eastern Europe north of the Balkans.
- **Reads for the 43 Harvard genomes on hg19:** none are public; whether to write to the project is unanswered.
- **The visit-counting script in reports**, and a **"by gene" view across modules**: both put to them, no answer.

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
