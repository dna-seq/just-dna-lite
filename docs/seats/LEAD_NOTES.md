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

Each works in its own agent worktree on a local branch, never pushed. State on 25 December, midday:

- **`ancient-model`**: reported. The ancient mixture as a third model, hard-region markers left out of
  both mixtures (`gnomad_mixture` becomes version 3), download of the published model files on a first
  run, and `headline` / `downloadable` / `short_name` / `lat` / `lon` for the UI. It shortened the
  gnomAD mixture's `reading` sentence, which was the maintainer's condition for showing a mixture: the
  review is asked whether meaning was lost. Under independent review.
- **`regional-ancestry`**: reported, and the answer is no. The model places a genome on its continent
  and cannot tell neighbouring European regions apart (9 of 37 regions pass, one European). Told to
  the maintainer in the population detection topic. The write-up is `docs/ancestry/regional_mixture.md`
  on the branch; whether to land a negative result's write-up is open.
- **`species-ensembl`** (in the prepare-annotations clone): done. Five datasets are published, one per
  species on its newest build, and announced in the other-species topic. The branch is local, for the
  maintainer to land.
- **`exomes-kinship`**: relatedness. An independent review found it not safe to land (nine findings:
  false alarms for correct families, low coverage read as unrelated). The fixes are committed and not
  tested yet. The rule given: a red disagreement must be one a correct family cannot produce.
- **`validation-phenotypes`**: still running; its jobs wait in the queue.
- **`indel-respelling`**: reported, 22 tests, regression identical on two genomes. Under independent
  review, which looks hardest for a false match. The phenotype caller keeps a looser letters-only match
  (`letters_suffice`) because the ABO reading relies on it: an open fault, named in the docs.
- **`chip-input`** and **`job-limits`**: written, waiting on their own test jobs.
- **Open star-allele positions** (format 0.14, ledger row 11), on the local trial branch
  `trial/format-0.14-preview`, never pushed: started when the compiler named its tested commit.

When one reports: have an independent agent review it, rebase, run the touched suites, land, and say
so where it was asked for.

**A restart kills these agents, and a message to a dead one is only queued.** After the restart of
25 December I messaged the dead agents and told the maintainer for two and a half hours that they
were running. I then started fresh ones, and the old ones woke hours later from the queued messages
and worked beside the new ones in the same worktrees. After a restart: check each worktree's file
times before saying anything runs, start fresh agents from the briefs, and never message the old ids.
The briefs are kept outside the repository, in the module-review folder's `briefs/`.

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
