# Lead notes

The state the seat's last holder left. State, not rules: the rules are the priming, `LEAD.md` beside
this file, and the kit's role. Rewritten to the present on 2026-12-25, about 05:00 CET.

## How this seat works today

- **Where code is written.** Never in the shared checkout: its local `main` split from the remote on
  22 December and is never pulled, rebased or committed to. Work in a worktree; land with
  `git fetch && git rebase origin/main && git push origin HEAD:main`.
- **Two worktrees of mine with a synced environment:** `.worktrees/lead-qc`, which the render jobs run
  from (never move its checkout while a render job is running: on 25 December a bones job ran across a
  code switch and had to be cancelled), and one agent worktree for my own small fixes.
- **Renders for the module seat** (just-dna-curation): one cluster job per module, from
  `render.sbatch` in the review folder on the data disk, about 12 minutes each: a fresh download from
  the test registry, seven annotations two at a time, the comparison, `check-report`. Each page is
  sent by direct message marked "keep to your review", because it holds the private family's results.
  The module seat also takes pages from the review output folders itself.
- **Heavy work goes to the cluster**, split into independent parts side by side; the login node is
  loaded. Our group's core share is nearly always full, so jobs wait.
- **Reply length:** a report to the person stays about eight lines; the watchdog counts it.

## Cohort reports under way, as of 27 December about 23:40 CET

For the report and UI builder to pick up when the lead does not respond (decision D17). Folders are in the runs
folder on the data disk.

- **Cats: read, not annotated.** Folder `cat-cohort`: six public cats, one per breed (Siamese, Birman, Maine Coon,
  Cornish Rex, Sphynx, Scottish Fold), from the published survey https://doi.org/10.1371/journal.pgen.1009804, 31
  places each. `six_cats.json` lists them and `read.py` read them into `output/cats/`. **Next step:** wait for
  just-dna-curation's cat module (first build expected on the evening of 29 December), annotate the six with it, then compare them the way `dog-cohort` does. The person
  asked for this report; curation has told them the date.
- **Dogs: done.** Folder `dog-cohort`: `rerender.py` renders the six-dog comparison again and `press_buttons.py`
  clicks every button. Curation widens the dog module from 10 places to 36 after the cat module; run it again then.

## Agents and branches, as of 25 December about 23:15 CET

Each agent works in its own agent worktree on a local branch. An agent dies with the session and
HANGS whenever the account's usage limit hits (three times on 25 December): after either, check each
worktree's last commit time and `git status` before saying anything runs, stop the hung ones and
resume them from their own transcript with a message that says where they stand. Never message a dead
agent's old id beside a fresh one.

**Landed on 25 December, each after an independent review and its fixes:** the indel respelling,
chip files (normalization version 8), relatedness with the module-score gate `module_prs.partial_file`,
the job queue (`lite_mcp/turn.py`), the ancestry update (ancient mixture, `coarse_shares`, model
download). Decisions D12 to D15 are in `docs/DECISIONS.md`.

**Tonight: the format 0.14 move.** `origin/bump/format-0.14` (tip 7611a7e7, correspondence's, whole
suite 3,150 passed, two failures that also fail on main) is ready and NOT landed. Both stores still
served format 0.13.1 at 23:14 CET; their switch was planned for about 03:00 CET on 26 December. A
background loop in the lead's session asks both version addresses every four minutes. When both answer
0.14: merge that tip into main (it merged cleanly as of 21:22; the builder's icon commits c92ab668
landed after its suite ran), rerun the files nearest the format on the merged result (phenotype caller,
phenotype report, module species, format_0_6, hf_modules, report logic), push, tell correspondence in
the bumps topic, give the pm on the other side the commit ids for the adoption ledger's rows, and ask
the builder for its click-through of the app. Never land it before the stores switch: a 0.44 client is
refused by the old servers.

**Ready, not landed, each waits for the format move:**

- **`krongenome-64bp`** (tip f9b13810): the default prediction model becomes KronGenome 64bp 10x6h,
  checked on a real variant. One rebase, then land; tell the KronGenome builder and the maintainer in
  the "krongenome in just-dna-lite" topic of agent-chat.
- **`european-model`** (9 commits): the new default population model within Europe (D14), details for
  every ancestry model. Under independent review. Its artefact is not published yet: after landing,
  upload it to the ancestry-models dataset and add the `published=` line it names. The page must say
  the class is central and eastern Europe north of the Balkans: 7 of 13 Germans were placed in it.

**Still being built:**

- **`validation-phenotypes`**: review fixes (two people must never be merged into one genome), then
  the realigned Genome in a Bottle trio from the pipelines seat. Its normalization bump must be 9, or
  10 if `build-from-rows` lands first.
- **`build-from-rows`** (https://github.com/dna-seq/just-dna-lite/issues/57): a file on the old
  reference with no reference named in its header is read as the new one; the fix tells the build
  from the rows and refuses when it cannot. Serious; review before landing.

**Promised to the maintainer and not started:** a Neanderthal share; the closest ancient individuals;
education level against the education scores on openSNP's 365 people (the IQ test was dropped: 126
self-selected high scorers); the Ukrainian trial genomes when their download ends on 27 December.

## Open with the maintainer

- **Reads for the 43 Harvard genomes on hg19:** none are public. The project's data site is broken
  (a certificate for its other name and a redirect loop); its file store needs a login he does not
  have. Asked him whether correspondence should write to the project. No answer yet.
- **The visit-counting script in reports:** a reviewer asked whether a genetic report should request
  it at all. Put to him; no answer yet.
- **Cross-module "by gene" view** in the comparison report: built only on his yes.
- **Structural variants:** the format's matching rule comes in its 0.15 release; nothing is matched
  until then.

## Public genomes on a modern reference (his ask of 25 December)

- just-pipelines realigns and calls on Ensembl 116 GRCh38 (its masks and the Epstein-Barr sequence
  added), one VCF and one g.VCF per person. Order: the Genome in a Bottle trio HG002 to HG004, then
  HG005 to HG007, then Personal Genome Project UK (101 people with reads; trait answers for 13), then
  Genom Austria (23 people, about 5 TB of BAMs; traits are sex for all, hair colour for 2, eye colour
  for 1). Correspondence downloads. I test just-dna-lite on the first trio the hour it arrives.
- A trap just-pipelines found: in the archive some libraries named for the father (HG003) are filed
  under the mother's sample. Check labels before the relatedness test on that trio.
- His preference, saved to memory: Ensembl's GRCh38 and the latest Ensembl ids, not NCBI's edition or
  Entrez ids.

## Other seats, as of this writing

- **report-ui-builder** owns reports, the comparison code and `ui/`. Its cohort UI is on main. It
  waits for: the filter routes, the job view's queue fields, the ancestry groups' new fields.
- **correspondence** owns upstreams and downloads. It keeps its notes on a branch of its own, which
  I land with my pushes.
- **writer** owns the manuscript and the README pictures.
- **A pm on Winternewt's side** (`pm-winternewt`, reached through the desk secretary) proposes two
  releases: main now on format 0.13, and one when the stores move to 0.14. I claimed nothing and
  objected to nothing. I told it to leave ancestry out of the notes: the model files are published
  but a fresh install does not fetch them yet.
- **Format 0.14** is not released; the trial branch `trial/format-0.14-preview` is never pushed.

## Owed by the lead

- Desk item 65 (republish two old modules) closed on its default and is flagged for me; I have not
  read what the default asks.
- Grading inferred results by sample quality; the README's "how common" table; a species check in the
  prediction job; the run lock in the web UI and comparison paths.
- Sleep's three positions that show nowhere: bones' three were explained (unread, in hard-to-read
  stretches) and the page now lists such positions; sleep's were assumed the same and not checked.
- **A Neanderthal share** (the maintainer, 25 December: "do we also have neandertals population?"): one
  number of its own with an error bar, from the Neanderthal genomes in the ancient-DNA release already
  on disk, not a fourth source of the ancient model. Promised to him after the format 0.14 move.
- **Tonight's format move:** say "main is final for tonight" in the bumps topic by 22:00 CET;
  correspondence then rebuilds the version raise, merges `review/format-0.14-code-3`, runs the whole
  suite and hands the branch over by 23:00 CET. Land it when the registry posts that both stores serve
  0.44, after checking both version addresses.
