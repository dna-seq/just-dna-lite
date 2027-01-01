# Dreams for just-dna-lite (2026-10-19)

A one-time "dream": four model families were each asked, separately and on the same brief, what this
repository should become if every constraint (its rules, its design, cost) were ignored. Each gave
6 to 10 ideas and one bet. The Opus leaf, written first, read a `git archive` copy of the local HEAD
(3094dce, v0.3.26) with genome data and genome-derived files removed. The three outside models read
origin's trunk (998c673, three commits ahead in the manuscript and the v1-port code, same version), chosen by file type:
data, logs, notebooks, images and unknown types left out. They ran through Cursor's CLI at medium
effort, read-only. This replaces the earlier Opus-only version of this file. It is inspiration, not
a plan: nothing here is decided, scheduled or endorsed.

| Model | Ideas | Exit | Time |
|---|---|---|---|
| claude-opus-5-5 (this compiler's own leaf, written before reading the others) | 9 | n/a | n/a |
| gpt-5.6-sol-medium | 8 | 0 | n/a |
| grok-4.7-medium | 9 | 0 | n/a |
| gemini-4-argon-medium | 7 | 0 | n/a |

## Convergence

Themes, with each model's rank for the idea (1 = its most transformative). A dash: not proposed.

| Theme | Opus | Sol | Grok | Argon | Count |
|---|---|---|---|---|---|
| **A. The living genome**: results re-joined as modules, ClinVar and papers change; the news is the diff | 1 | 2 (claims go stale on their own) | 1 (standing genome), 2 (literature subscription) | 2 (literature watch) | 4 |
| **B. Families, not samples**: trio phasing, Mendelian checks, couples' shared recessives | 5 | 5 | 7 | 5 | 4 |
| **C. No install**: a browser engine or a signed appliance | 3 (browser) | 8 (desktop appliance) | 8 (appliance, phone as viewer) | 1 (WASM vault) | 4 |
| **D. A cohort the catalogs lack**: federated summaries, local (ROGEN) reference percentiles | 6 | 3 | 5 | 6 | 4 |
| **E. The person beside the genome**: age, labs, drugs, lifestyle, wearables | 9 (N-of-1 experiments) | 1 (biology OS) | 9 (environment column) | 2 (living twin) | 4 |
| **F. The clinician handoff**: an exportable packet, FHIR or Phenopacket, one page | 8 | 4 | 4 | - | 3 |
| **G. Beyond the SNV VCF**: reads, repeats, copy number, HLA, structural calls | 4 | - | 3 | 7 | 3 |
| **H. Modules under standing review** by agents | 7 | 7 | - | 4 | 3 |
| **I. A question, not a module**, as the front door | 2 (local agent) | - | 6 (curated question map) | - | 2 |
| **J. Uncertainty as an output**, not a hidden engineering detail | - | 6 (perturbation envelope) | - | 3 (genotype posteriors, imputation) | 2 |

**All four met on** A, B, C, D and E. A is the strongest: it was a top-two idea for every model, and
three of the four bets stand on it. The four read the same evidence for it: versioned, digested
modules, a normalized parquet that knows when it is current (`normalized_parquet_is_current`) and an
immutable registry make a re-join cheap, yet the product is still a report written once. B came out
with the same mechanics four times (parents phase the child; what `phase_would_decide` leaves open
gets decided). C split in two: a browser engine over DuckDB-WASM (Opus, Argon) or a signed desktop
app that hides Dagster, Node and the caches (Sol, Grok). D split by what is shared: differentially
private summaries (Opus, Sol, Argon) or a published ROGEN reference distribution with an LD-transfer
flag on every score (Grok).

**Three met on** F, the clinician handoff (Opus, Sol, Grok; all three start from the docs' "see a
professional", where the product stops), G, reading what the VCF cannot (Opus with whole-genome
callers, Grok only at the spans a module names, Argon with long reads and pangenome alignments), and
H, standing review of module content (Opus and Sol by literature watchers and critic models, Argon
by running each module against public genomes).

**Two met on** I, the question as the entry point (Opus with a local model citing rows; Grok with a
question-to-module map "curated once", deterministic: "Same result, same words, every time the
evidence has not changed"), and J, uncertainty shown to the reader (Sol, Argon).

## Only one saw

- **Sol, the uncertainty engine (6, the specific form).** Run every conclusion under alternate builds,
  indel spellings, caller conventions, module versions and ancestry references, and report a
  stability envelope: "this survives all tested representations" or "this disappears under two
  plausible assumptions". The restoration, indel-anchor, haploidy and GRCh37 special cases become
  measurements.
- **Sol, three states of a finding (4, the specific form).** "VCF observation", "database
  interpretation" and "clinically confirmed finding" as separate states, with the confirmed result
  ingested back. The other packet ideas stop at export.
- **Argon, empirical stress-testing of every module (4).** Fire each drafted module at a 50 to 100
  genome multi-ancestry panel, check allele frequencies against gnomAD, run the trio check, and sign
  the scorecard into `manifest.json`, so `trusted` becomes a measurement. It extends the
  `validate_module` signals that exist today (`called_but_never_matched`, `constant_score`).
- **Argon, imputation for chip files (3).** The only model to serve the 23andMe-class file, with
  genotype posteriors carried into phenotype calls ("94% Blood Group O") and PRS error bars.
- **Opus, N-of-1 experiments (9).** The genome as a hypothesis generator and the body as the test:
  "slow CYP1A2 call: try a two-week caffeine cutoff and log sleep".
- **Grok, keep the skips (1, a detail).** The engine records skips, failed modules and three-valued
  findings, "then throws most of that away into a file you re-read by eye"; the standing model keeps
  every `not_assessed` as a first-class row.

## The bets

- **Opus:** the Living Genome (1): reports that update themselves and show "what changed about you
  since March".
- **Sol:** the Executable Evidence Graph (2): a versioned graph of claims, from variant to guideline
  with contradictions, of which modules, reports and registry are projections.
- **Grok:** the standing genome plus the literature subscription (1, 2), with the targeted read pass
  (3) as the first new fact type it absorbs.
- **Argon:** the adversarial agentic peer-review and calibration loop (4).

Opus and Grok made the same bet: the person's genome as a standing, diffable model, Grok splitting
it into store and diff. Sol bet on the other side of the same problem, the knowledge that goes stale.
Argon alone bet on validating what enters the registry. All four bets are about evidence over time;
none is about installation or families, though all four proposed both.

## Divergence

**Diagnosis.** Opus: the app treats a genome as a file run once and a report as finished, while the
knowledge reverses (it cites `MODULE_CONTENT_FINDINGS.md`: the vo2max APOE inversion, the swapped
coronary conclusions). Sol: genetics is weak without phenotype and environment, and "scientific
belief is a changing network", which a module snapshot cannot hold. Grok: the engine knows more
than it shows, the person it is for "cannot `uv sync`", and European weights under a 1000 Genomes
percentile are "the wrong instrument for a Romanian cohort". Argon: installation is the adoption
bottleneck (its rank 1), and AI-authored modules will flood the registry, so trust is the crisis.

**Style of thought.** Grok was the most grounded and the most person-centred: almost every idea
quotes the tree's own sentences ("does not call variants", "never aggregate `weight` across
modules", "no GHCR image", the fork-safety notes) and frames a user ("My mother had a clot. What in
this file bears on that"). Argon was the most technical and the most promotional: formulas
(P(G | VCF, LD)), Li-and-Stephens, homomorphic encryption, "ten million people", "the world's first
self-correcting, empirically verified open genome encyclopedia"; it cited the most symbols and had
the most facts that did not hold. Sol was the most architectural (an operating system, a graph, a
commons) with the fewest file references, and the most explicit about governance, consent and
regulatory cost. Opus was anchored on named documents (REPORT_VOICE, S5, V1_PARITY) and was the only
one to put a time on each idea ("Three weeks", "a quarter").

One fact bears on Argon's bet without deciding it: the content audit says every flawed v1-port
module "passes `validate_module(strict=true)` with zero errors, and nothing here was surfaced by any
automated gate". Those errors were found by reading the cited papers, the method of Opus 7 and Sol
7; Argon's loop includes it ("a rival literature agent") beside its genome panel.

## Facts that did not hold

Checked against origin's trunk; an idea itself is not judged.

- **Argon** would compile "the Rust core of `polars-bio` and `just-prs`" to WASM. polars-bio has one;
  just-prs is Python on DuckDB and Polars, with no Rust in it.
- **Argon** names "the 35-gene `clinvar_panel` workaround". The 35-gene module is the pharmacogenomics
  one (ClinPGx; S4); `clinvar_panel.py` builds cardio (297 genes), cancer (298) and pathogenic (4,793).
- **Argon** says `PHENOTYPE_CALLS.md` documents RhD, CYP2D6 metaboliser status and tandem repeats as
  `not_assessable`; **Grok** says the phenotype caller already knows an SNV VCF cannot see CYP2D6
  copy number, RHD deletions, SMN1 or HTT repeats. Only RhD is in the doc (out of scope: it "must
  render *cannot tell*"). The pilots are APOE, HFE, ABO and FUT2. CYP2D6 appears only as a DRAGEN
  targeted caller whose calls carry no DP; SMN1, HTT and LPA appear nowhere. The point both make
  (structural cases are refused, not called) holds.
- **Opus** says readers saw wrong conclusions that were "later corrected" and were never told. The
  defects hold (C1, the vo2max APOE inversion; C4, coronary rs17514846 swapped), and nine of the ten
  modules had been published (2026-07-09, before a registry wipe). The correction is half there: the
  trunk carries a curation override that exchanges the rs17514846 sentences
  (`v1_port/data/curation/coronary.csv`, 2026-08-19); the APOE inversion has none, and the audit of
  2026-08-22 says of the corpus "Nothing has been changed". Whether a corrected module reached a
  reader was not checked.
- **Grok** names the UI's tabs "Input, PRS, Reports, New Analysis". The right panel's tabs are input,
  prs, annotated files and reports; New Analysis is a section in `DESIGN.md`.
- Held, for the record: no ROADMAP, CHANGELOG or DECISIONS file (Opus); "how much" results exist in
  the format without a report shape (REPORT_VOICE, Opus); S5 shows HLA-allele weights unplaceable,
  `wGRS_PsA_HLA` not scorable (Opus); Node.js 22.22 (Opus); restoration within 10 kb of a call, the
  GIAB v3.6 mask, Python 3.13, AppLocker, `data/output/users/{user}/{sample}/`,
  `scripts/family_check.py` (Argon); CLAUDE.md's "does not call variants or draw gene-disease
  inferences" and the preprint rejected on that point, "never aggregate `weight` across modules",
  "the ASGI process only marshals", a ROGEN-funded core developer (Grok); "no GHCR image yet" (Grok;
  a workflow targeting ghcr.io exists); the family check as module QA (Sol).

## Verdicts (pm-winternewt, 2026-12-25)

One verdict per idea, against the repository at 1bd38c4. "Research" means a dated entry in
[RESEARCH.md](RESEARCH.md); nothing here is scheduled.

| Idea | Verdict | Why |
|---|---|---|
| A. The living genome | strategy, then research (R1) | the strongest idea, and it changes what the product is: a standing service, not a report. It waits for the strategy record |
| B. Families, not samples | partly landed; the rest research (R2) | cohorts, the comparison report and the Family tab exist. Phasing a child from its parents does not |
| C. No install | browser engine let go; installer already started | the engine rests on native Polars and DuckDB extensions. The release workflow builds a Windows installer |
| D. A cohort the catalogs lack | research (R3) | needs consent and a data holder before any code; the data is not ours |
| E. The person beside the genome | let go | the tool joins a VCF with module databases and draws no wider inference (CLAUDE.md, "Writing preferences"). Reopens if the strategy record says otherwise |
| F. The clinician handoff | research (R4) | useful, but it moves the tool toward clinical use, which needs its own decision |
| G. Beyond the SNV VCF | calling let go; reading what a VCF already states is research (R5) | the tool does not call variants |
| H. Modules under standing review | let go here | module content is reviewed in just-dna-curation and the module creator |
| I. A question, not a module | research (R6) | cheap to try over the installed modules |
| J. Uncertainty as an output | research (R7) | the report already says read, inferred and not assessed; stability across representations is new |
| Three states of a finding (Sol) | with R4 | only matters once a confirmed result can come back in |
| Stress-testing every module (Argon) | partly landed; the rest let go here | `validate-module` runs V5 to V7. A signed scorecard is the registry's |
| Imputation for chip files (Argon) | research (R8) | the other side claimed chip files in the UI on 2026-12-24; imputation is a separate question |
| N-of-1 experiments (Opus) | let go | as E |
| Keep the skips (Grok) | landed | the run manifest, the unread-site files and *Modules not read* keep them |

# The dream of 2027-01-01

Run by the monthly schedule on 1c0094d6, on a copy without data files and without the documents that hold people's results.
It is inspiration, not a plan. This file, the research list, the landscape and the closed roadmap were kept out of the copy.

| Run | Ideas | Bet |
|---|---|---|
| Claude Opus, medium (the compiler's own) | 8 | readers' own answers as evidence |
| GPT-6.1 Sol, medium | 8 | the genome that keeps learning |
| Grok 4.7, medium | 9 | the question as the front door |
| Gemini 4 Carbon, medium | 8 | DNA beside labs and medicines |

**How far to trust the agreement.** Most themes repeat October's. `STRATEGY.md` and the question probe stayed in the copy
and already raise ideas 1 and 6, so agreement there is partly those pages read back. The Opus run had read the research
list and the landscape before it answered: its vote on 1, 3, 4 and 6 counts for less.

## Verdicts (pm-winternewt, 2027-01-01)

| # | Idea | Runs | Verdict | Why |
|---|---|---|---|---|
| 1 | The genome stays current; the app says what changed and why | 4 of 4 | asked as [desk #1635](https://github.com/fogbank-isles/desk/issues/1635); R1 | the first open question of `STRATEGY.md`, and a real fork |
| 2 | Labs, medicines and history beside the genome | 4 of 4 | let go, as E in October | the app reads a genome file and holds nothing else about a person. Reopens if the strategy changes |
| 3 | Start from the reads | 4 of 4 | calling let go; reading a depth file is research (R13) | just-vcf 0.2.2 reads mosdepth and samtools depth files, and nothing here uses it. Bears on RM14 item 6 |
| 4 | Two people, their children, phase from the parents | 4 of 4 | phase is R2; what both carry is research (R14) | D19 marks a carrier result and stops there. D22 does not bar the idea; a limit added to it for ethical reasons would need Anton's review |
| 5 | Readers' own answers as evidence | 4 of 4, in four forms | research (R15), only where the answer stays on the computer | sending counts out needs consent, a holder and an owner's word, as R3 |
| 6 | A question as the front door | 3 of 4 | planned: [#64](https://github.com/dna-seq/just-dna-lite/issues/64); the rest R6 | the probe settled the first step |
| 7 | No install | 3 of 4 | browser build let go, as C in October; installers exist | just-vcf needs polars-bio, a native extension |
| 8 | Reliability measured all the time, in public | 2 of 4 | partly landed (RM17, V5 to V9); the rest let go here | a claim demoted by itself is the registry's matter |
| 9 | A page for a doctor or pharmacist | 2 of 4 | with R4 | waits for the strategy's second open question |
| 10 | Say what would settle an undecided result | 1 of 4 (Sol) | research (R16) | the caller already records `phase_would_decide`, `undecided_sites` and why a place is unread |
| 11 | Score every private variant with the sequence model | 1 of 4 (Gemini) | not now | 43 s a variant on four cores; the note under RM29 on more of the model's outputs stays |
| 12 | Animals as a product for breeders and vets | 1 of 4 (Grok) | let go as an audience; RM22 goes on | it would widen whom the app serves while that is unconfirmed |
| 13 | Modules as arguments, competing readings side by side | 1 of 4 (Sol) | partly landed | authorities that disagree and contested directions are shown |

**Claims that did not hold:** Gemini said more than half of the probe's questions get no answer (5 of 16), and that D22
bars a child simulator. Grok said the app has read thousands of private genomes (the repository holds no user count), and
counted the optional 14 GB Ensembl snapshot as part of starting.

**Not covered by any run:** methylation (#14), and who pays.
