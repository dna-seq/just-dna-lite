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

## Agents of mine that were running when this was written

Each works in its own agent worktree on a local branch, never pushed. They were stopped once by a
session restart and resumed with "commit first". None had given its final report.

- **`ancient-model`**: the ancient-ancestry mixture as a fourth model, the download of published model
  files on first run, `short_name` / `lat` / `lon` per group and `headline` per model for the UI.
- **`regional-ancestry`**: a regional model from the present-day people of the ancient-DNA dataset;
  two tests decide what may be shown (a population left out; array against whole genome).
- **`species-ensembl`** (in the prepare-annotations clone): per-species Ensembl variation files for the
  newest build of dog, cat, cattle, horse and mouse, in the human snapshot's layout; publishing them
  is approved, pushing that branch is not.
- **`exomes-kinship`**: relatedness between samples with family labels (the maintainer was angry it
  was never built; the UI is already on main against its contract), and the nine public exomes.
- **`validation-phenotypes`**: validation against what people report about themselves, and one person
  as genome, exome and chip; new cohorts added tonight (below).
- **`indel-respelling`**: the engine misses an indel written at an equivalent position; only added
  matches at indel sites may change in the regression comparison.
- **`chip-input`**: 23andMe and AncestryDNA exports as samples, and filters on the paged table routes
  (commit 2ae6996, which the UI seat waits for).
- **`job-limits`**: one queue for heavy jobs and scoring in bounded batches, memory measured first.

When one reports: have an independent agent review it, rebase, run the touched suites, land, and say
so where it was asked for.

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
