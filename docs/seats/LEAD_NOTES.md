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

## Agents and branches, as of 25 December about 16:10 CET

Each agent works in its own agent worktree on a local branch. An agent dies with the session and
hangs when the account's usage limit hits: after either, check each worktree's file times before
saying anything runs, stop the hung ones and resume them. Never message a dead agent's old id beside
a fresh one: the old one wakes hours later and both work in one worktree (it happened on 25 December).
The briefs are kept outside the repository, in the module-review folder's `briefs/`.

**Landed today, each after an independent review and its fixes:** the indel respelling (543c7ac),
chip input (ced2e39, normalization version 8), relatedness (85c1c3d, with the module-score gate
`module_prs.partial_file`). The API test file was started on the landed tip after the last push and
its result was not read yet.

**Still out, in landing order:**

- **`job-limits`**: reviewed, four findings fixed (the queue reads an index of active jobs; a waiting
  job costs 17 MiB through `lite_mcp/turn.py`). Rebasing onto main; `kinship` must join the heavy
  kinds and its worker must start through `turn.py`.
- **`ancient-model`**: reviewed and fixed (a European gate before the ancient model, the gnomAD
  sentence restored, `coarse_shares`). The gate lets through grandchildren of a Middle Eastern or
  Caucasian person, accepted with a written caveat. It conflicts with the builder's own European sum
  in `ancestry_report.py`: one source, the backend's.
- **`trial/format-0.14-preview`**: reviewed, pushed as `review/format-0.14-code-3` for correspondence
  to merge into `bump/format-0.14`. It lands when the registry posts that both stores serve 0.44, never
  by the clock. `refuse-open-positions` is the unused fallback.
- **`validation-phenotypes`**: its numbers stand; its reading of a two-caller file can merge two
  people and is being fixed. Its normalization bump must be 9.
- **`krongenome-64bp`**: ready, hidden until the model's repository exists. The upload waits for the
  maintainer at the KronGenome builder's terminal. Then set the revision and flip one line in
  `predictions/models.py`; the display name is "KronGenome 64bp 10x6h".
- **The proper ancestry classifier** (measurement only, scratch folder `rm23-proper`, its `NOTES.md`):
  a Ukrainian is separable from western and southern Europeans and not from Belarusians, Czechs,
  Hungarians or most Russians; the limit is reference people, not markers. Models and the family
  table were still to come. The first run was stopped by the model's safety filter; the maintainer
  said to restart on the same model.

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
