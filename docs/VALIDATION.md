# Validation: what each check shows, what it does not, and how to run it

The checks of RM17, numbered as the paper numbers them. V1 to V4 check what a module *states* and belong to
[just-dna-curation](https://github.com/dna-seq/just-dna-curation/blob/main/docs/VALIDATION.md). V5 to V9 check this
software and live in `just_dna_pipelines.validation`. Each prints, per unit, how many comparisons it made (n), how
many agree and disagree, how many it could not make and why, and a 95% Wilson interval on agreeing / n. A comparison
that could not be made is `not_assessed` with its reason; it is never counted as agreeing.

Results are committed under [`docs/validation/`](validation/), each table with a JSON of every result beside it.

| check | question | command | data it needs |
|---|---|---|---|
| V5 | Does a module's effect point the same way in an independent cohort? | `pipelines validate-module DIR --checks v5` | FinnGen R12 and Pan-UKB, read over the network |
| V6 | Does it point the way the PGS Catalog's scores for the trait weight the variant? | `pipelines validate-module DIR --checks v6` | our mirror of the PGS Catalog |
| V7 | Does the engine find every genotype a module authors? | `pipelines validate-module DIR --checks v7` | none |
| V8 | Does a report's result match what a person says about themselves? | `pipelines validate-phenotypes --cohort C --data-dir D --work-dir W` | a cohort with a survey (four are built in) |
| V9 | Does one person get the same results from a genome, an exome and a chip? | `pipelines validate-file-types --truth-dir T ... --work-dir W` | truth sets (GIAB), a capture BED, a chip export |

## V5 to V7: a module against other studies and against itself

The latest run covers all 24 published `just-dna-seq` modules:
[`production_2026-12-28.md`](validation/production_2026-12-28.md) (V5 to V7 for each module) and
[`finngen_2026-12-28.md`](validation/finngen_2026-12-28.md) (V5 in FinnGen for each condition, with effect sizes).

`uv run pipelines validate-module MODULE_DIR... [--checks v7,v6,v5] [--json OUT]`, on compiled module folders (a
verified registry download or a local compile).

- **V5, replication.** Each effect's sign against the same allele's beta in FinnGen R12, for every condition with an
  endpoint of the same meaning (34, in `replication.TARGETS`), and in Pan-UKB. FinnGen is independent only of studies
  that did not use it, so the source papers were read (`validation/finngen_sources.yaml`: yes, no or not settled, with
  how it was settled; a paper before mid-2017 cannot hold FinnGen data) and the result is four rows: independent,
  source includes FinnGen, source not settled, and Pan-UKB, which overlaps most sources. Only the first is
  replication. Where both sides state odds per copy, `size_agreement` gives the slope of the cohort's log odds on the
  module's (1 = equal sizes; under 1 is expected, since published effects are chosen for being large). *Shows*: the
  direction was transcribed right and holds in another cohort. *Does not show*: anything about a person.
- **V6, PGS Catalog weights.** Each effect's sign against the weight of the same variant in the Catalog's scores for
  the same trait, each score oriented by just-prs's curated direction. *Shows*: allele and sign agree with published
  scores. *Does not show*: biology; a score is often built from the same GWAS the module cites.
- **V7, known-answer genomes.** Every authored genotype is written into a synthetic callset and must come back
  matched to its own row by the real engine. *Shows*: the pipeline loses or mismatches nothing a module authors.
  *Does not show*: that what the module authors is true.

None of the three compares a result with a person. V8 and V9 do.

## Gene pairs against the CDC's reference people

Medicine results that come from a pair of gene versions are compared with the consensus genotypes of the CDC's GeT-RM
programme on public 1000 Genomes files of the same people: CYP2C19 and CYP2C9 by pair, SLCO1B1 by copies of
rs4149056. Versions a module does not know are counted apart, with what the app then says. It is a one-off run with its
rules fixed beforehand, and has no command yet: [`gene_pairs_getrm_2026-12-28.md`](validation/gene_pairs_getrm_2026-12-28.md).

Animal modules are tried the same way before release: are the known changes found in the breeds known for them?
[`animals_2026-12-28.md`](validation/animals_2026-12-28.md) does it on 11,036 cats of a public survey,
and reads 219 public dogs against their own file.

## V8: results against what people report about themselves

A few projects publish whole genomes and what the same participants say about themselves, by participant code.
V8 annotates each person's file through the app's own path (`annotation_runner.run_annotation`, in a private
instance under `--work-dir`), reads from the run the result a report shows, and compares it with the person's own
answer.

### The cohorts

A cohort is a small adapter (`just_dna_pipelines/validation/cohorts.py`): it turns the project's survey source into
one row of answers per participant, in the source's own questions and words, and finds each person's one file.
`--cohort` chooses it. **One run reads one cohort, and cohorts are never pooled**: files lifted from GRCh37 and
files called on GRCh38 answer different questions about the app (it never infers a reference genotype in a lifted
file), so each cohort has its own tables.

| `--cohort` | people and answers | survey source (`--survey`) | files (`--vcf-dir`) |
|---|---|---|---|
| `pgp_hms` | Harvard Personal Genome Project: 43 people who answered sex, hair colour, eye colour and the lactose question, 35 of them blood type | the project's trait table, tab-separated | the project's hg19 VCFs (freeBayes and VarScan2, merged), lifted by the app; `--samples` names each person's file |
| `giab` | Genome in a Bottle HG002 to HG007, who are Harvard participants: blood type for six, the lactose question for four, sex at birth for one; no hair or eye colour | the same trait table (rows found by the project's codes for the six, `cohorts.GIAB_PARTICIPANTS`) | a GRCh38 call set per person, named `HG002*.vcf.gz` |
| `pgp_uk` | Personal Genome Project UK: 107 participants in the listing, 13 with answers (sex, hair colour, both eye colours; blood type known to 7), 11 of them with a genome | the listing `/api/v1/all_participants`, saved (one JSON object per line) | the project's own b37 VCFs (GATK, PASS only; lifted by the app), or a new GRCh38 call set from its reads |
| `genom_austria` | Genom Austria: 23 people; sex for all, hair colour for two, eye colour for one | the page `/unser-genom/` saved as text | the project's b37 calls, or a new GRCh38 call set |

- **The UK answers are free text** ("Brown, a dark mid brown a little grey"). Only an answer that is exactly one of the
  words the trait file lists is read (case ignored); a sentence is never interpreted, and counts as "outside the
  compared categories". Both eyes are read and must name one category.
- **The Austrian page says little about a person**: each has one heading line (`PGA 21: Männlich, etwa 25 Jahre alt,
  braune Haare`). The rest of a person's block is the project's own reading of the genome (lines such as
  "Laktose-Toleranz: rs4988235(C;T)"), which is a genotype reading, not an answer: comparing ours with it would check
  one reading against another, so it is never read.
- Without a samples table (`--samples`: `participant_id` and `file`), the three newer cohorts take the VCF named after
  the participant; a g.VCF beside it is never chosen, and two call sets of one person are refused until the table
  names one.
- Terms: the Harvard data are CC0. For the UK and Austrian projects the tables say "terms not yet checked" until
  they are.
- A trait a cohort's survey has no question for (lactose in the UK and Austrian cohorts) is left out of that
  cohort's tables and named there.

### What is compared

`just_dna_pipelines/validation/phenotype_traits.yaml` is the whole definition: per trait and cohort the survey
question and how an answer becomes a category, the module result and how it becomes a category, the rule in words and its limits.
Only traits with one clear genetic answer; no disease-risk rows. With the production modules of December 2026:

| trait | survey answer | the result compared | rule |
|---|---|---|---|
| lactase persistence | lactose intolerance ticked or not | `lactose_tolerance`, rs4988235 | A carriers against "not ticked", G/G against "ticked" |
| blood group O | blood type | `thrombophilia`, rs8176719 (ABO) | T/T against O; one or two inserted bases against A, B or AB. Rh ignored |
| blue or brown eyes | eye colour | `skin_looks`, rs1129038 (HERC2) | T/T against blue or grey, C/C against brown; C/T and mixed answers not assessed |
| red hair | hair colour | `skin_looks`, four strong MC1R variants | two or more copies in total against red; fewer, all four read, against blond, brown or black |
| sex | sex at birth | the sample's heterozygous share of chrX calls | under 0.25 male, over 0.40 female, between them undecided |

Not testable with these modules, each with its reason in the file's `not_testable` list and in every results table:
the full ABO group (no production module calls A, B and AB), rhesus, an eye-colour model (no module carries
`model_terms` yet), earwax type (no trait label in the module and no survey question), hair colour other than red,
handedness, height, colour blindness, and every disease in the survey's condition list (left out on purpose).

### How a person and trait is counted

One of three, never forced into two: `agrees`, `disagrees`, or `not_assessed` with the reason (no usable survey
answer, the position not read with the engine's own reason, a genotype that does not decide, a file that could not
be analysed). A result read from the file and one the app inferred (a restored reference genotype) are counted apart.

**Two numbers per trait, always together**: how many of the people who answered got a result at all, and how many
of those matched. Where the common answer is the reference genotype (no persistence allele, blood group O, brown
eyes, no MC1R variant), a file that lists variants only gives a result to carriers alone unless the app infers the
reference genotype, and the app does not infer it for a lifted file. A concordance over the assessed alone would
then describe carriers only. The first number shows how many that is.

**A named sensitivity analysis, "absent positions read as reference"**, in its own table: what the comparison
would be if a position the file has no record at (no call, and no call the quality filter dropped) were homozygous
reference. It changes nothing in the app. It is what a reader should look at to judge the traits whose common
answer is the reference genotype, with the caveat that it assumes the caller looked there.

### Running it

```bash
uv run pipelines prepare-liftover        # once, if the files are on GRCh37
uv run pipelines validate-phenotypes --cohort pgp_hms --data-dir DATA --work-dir WORK --json out.json --md out.md
```

For `pgp_hms`, `DATA` holds `catalog/traits.tsv` (the survey, one row per participant), `cohort43.tsv` (participant
and file, by a `file` column or the last part of `keepweb_url`) and `cohort43/` (the VCFs). The other cohorts look
for `catalog/traits.tsv` and `giab_grch38/` (`giab`), `all_participants.json` and `vcf/` (`pgp_uk`),
`unser-genom.txt` and `vcf/` (`genom_austria`). `--survey`, `--samples` and `--vcf-dir` name any of them otherwise,
and `--data-dir` may then be left out. Use one work folder per cohort. `WORK` receives the private instance (its own input, output, Dagster and module folders; the
checkout's samples and module list are never touched), one record per annotated file and the logs. A second run
skips everyone already annotated, so an interrupted run continues. `--traits a,b` compares some traits, `--limit N`
the first N people, `--no-run` only compares. On a cluster: `--prepare` once (installs the default modules from the
module store into the instance; `--modules-from DIR` copies installed ones instead), then `--shard K/N` in N jobs,
then `--no-run --json --md`. About five minutes per whole genome on eight cores, three modules. A file with both
callers' columns filled (nine to ten million rows, lifted caller by caller, joined and sorted) takes longer to
normalize: 8 minutes on four cores for one of the five Harvard ones, after the merged rows were made to be written
once and scanned (30 to 40 minutes before, the same output row for row).

### Limits, stated wherever a number from V8 is quoted

- **Self-report.** An answer is what a participant typed, once. Nobody measured a lactase level or a blood group.
- **"Took the survey and did not tick" is not "no".** The condition list records what was ticked; an unticked
  lactose intolerance is the absence of a report, and most adults without the persistence allele never call their
  digestion a condition. The lactase row is expected to disagree in that direction.
- **Small n.** Forty-three people, fewer per trait; every interval is wide and is printed.
- **Simple traits only.** One or a few positions with a textbook reading. Nothing here says a risk result is right.
- **Mostly one ancestry.** 38 of the 43 describe themselves as White; rs4988235 and the HERC2 position are
  European-ancestry markers.
- **The files.** PGP's hg19 callsets from two callers, lifted to GRCh38 at normalization; variant-only, with an
  absent position meaning "unknown" by just-vcf's reading. See the results table for what that does to each trait.
- The participant codes in the results JSON are PGP's public codes (CC0), with the genotype at a trait position and
  the survey answer for that trait. Nothing else about a participant is committed.

### Results, 2026-12-25

Tables, each with a JSON beside it, one per cohort: [Harvard](validation/v8_pgp_hms_2026-12-25.md),
[UK](validation/v8_pgp_uk_2026-12-25.md), [Genome in a Bottle benchmark files](validation/v8_giab_benchmark_2026-12-25.md),
[the realigned trio](validation/v8_giab_realigned_trio_2026-12-25.md), [Austria](validation/v8_genom_austria_2026-12-25.md).
A participant's row is written only when asked for (`--with-people`): the Harvard JSON has them (public CC0
codes); the others hold counts, reasons and disagreements without codes until their terms are checked.

**Harvard, 43 lifted hg19 genomes**, on the code of 2026-12-25 evening (after the indel respelling and the
two-caller rules). Of those who answered, got a result, and of those matched:

| trait | answered | got a result | matched | if absent positions were reference |
|---|---|---|---|---|
| lactase persistence | 43 | 31 | 29 of 31 | 31 of 42 |
| blood group O | 35 | 18 | 17 of 18 | 30 of 32 |
| blue or brown eyes | 21 | 7 | 7 of 7 | 9 of 9 |
| red hair | 37 | 2 | 1 of 2 | 35 of 36 |
| sex | 31 | 15 | 15 of 15 | 15 of 15 |

- **The first column is the finding.** These files are variant-only and lifted, so the app infers nothing: every
  lactase result is a carrier's (all 31 are A/A or A/G), and the 29 of 31 says only that carriers seldom report
  intolerance. The 11 people with no record there are the non-carriers; read as reference, 9 of them did not tick
  intolerance and so "disagree" with the rule, as its limits predict (most G/G adults never call it a condition).
- **Blood group O reads since the indel respelling landed** (543c7ac). freeBayes writes the ABO insertion as
  `TA>TCA`, the module as `T>TC`; before, 18 people's call there matched no module row and nobody got a result.
  Now those 18 are read and 17 match (12 A+, 3 A-, 1 AB+ and 1 B+, each with one or two inserted copies). The 14 with no record
  are the O/O people (13 say O, one B+), and 2 more have a call the depth filter dropped. Again the people who got
  a result are the carriers only.
- **The four disagreements, read**: two A/A people who ticked lactose intolerance (the module's own figure: 7% of
  carriers test intolerant); an O+ person with one inserted copy (T/TC), which is a non-O allele by this marker (an
  O allele of another kind, O03 and rarer, carries the inserted base: the rule's limits name it; or a wrong
  record); a blond person with one copy each of R151C and R160W, two strong MC1R variants without red hair.
- **Sex: 15 of 15 outside the undecided band, and the band holds 15 more people.** 14 reported men at 0.255 to
  0.368 and one reported woman at 0.257 fall between the thresholds and are not compared. Under any single cut at
  0.26 or above that woman would be the one disagreement, and the two thresholds were first committed after this
  cohort had been run, so "15 of 15" is the agreement outside a band not fixed blind, and nothing more.
- **Two callers in one file**: 37 of the 42 hold one genotype per record and are one person's by layout. Five fill
  both callers' columns; there the callers state the same record and genotype at 92.1 to 92.6% of 4.45 to 4.62
  million shared positions (one person's, by the measured floor of 85%: two different people merged the same way
  read 62.6% unrelated and 72.3% parent and child, and are refused). The 325,758 to 344,238 positions per file
  where the two callers disagree are set aside, not decided for one caller. Such a file takes about 8 minutes
  to normalize (see the note under "Running it").
- One file has no header, is on hg19, and was read by the app as GRCh38: it is not compared. See "Open faults".

**UK, 11 of the project's own b37 genomes, lifted.** Sex 11 of 11; blood group O 5 of 5 (7 answered); eyes 2 of 2
(4 answered); red hair 0 of 7 got a result, since "not red" needs four reference positions read. No
disagreement. Thirteen people answered at all, two of them without a genome.

**UK, the same 11 people with reads realigned to GRCh38** (2027-01-02, [page](validation/v8_pgp_uk_2027-01-02.md)). Every
answer that could be compared agrees: sex 11 of 11; blood group O or not 7 of 7 (5 read, 2 inferred); blue or brown eyes 4 of 4
(2 read, 2 inferred); "not red" hair 7 of 7 (all inferred). The project's old files left 2 of the 7 blood groups, 2 of the 4 eye
colours and all 7 hair colours without a result. Nobody of the 11 has red hair, so a false "not red" could not show here. The sex check first read all seven men as women, because
DeepVariant writes a man's single X as one letter and `sample_qc` counted only two-letter calls; the count was mended and the
comparison repeated.

**Genome in a Bottle, six benchmark VCFs** (not full call sets): blood group 3 of 3 read and 2 of 3 inferred;
lactase 1 of 1 read and 1 of 3 inferred. The inferred blood-group disagreement is one person whose record says
B+ and who reads T/T; the realigned trio below shows that reading is the genome's, not the benchmark file's.
The six people are tied to their survey rows by the Coriell catalogue, which names each one's Personal Genome
Project participant code (see the trio).

**Austria, 23 genomes realigned to GRCh38** (2027-01-02, [page](validation/v8_genom_austria_2027-01-02.md)). Every stated answer
agrees: sex 23 of 23 (read), "not red" hair 2 of 2 (inferred), blue eyes 1 of 1 (read). The project's page has no survey: one line a
person. What these genomes test better: [the genotypes the project published](validation/genom_austria_published_genotypes_2027-01-02.md)
and [percentiles against PLINK2](manuscript/benchmarks/2027-01-02-austrian-percentiles-against-plink2/README.md).

**The same 34 genomes at the quality limit of 15** (2027-01-02, the day the limit moved from 20). Both tables come out the same, answer for
answer, for the Austrian and the British people. Each Austrian genome gains 210,000 to 273,000 calls and each British one 112,000 to
135,000. The 1,587 Austrian polygenic scores do not move, because scoring already read the calls the filter set aside.

### The first realigned trio (HG002 with his parents HG003 and HG004), 2026-12-25

The first full call sets on GRCh38 (reads realigned to Ensembl's reference, DeepVariant 1.10; depth 44.7, 33.6 and
38.2), run on this branch's code over main of that evening. Three people: a first look, not a cohort.

- **Normalization**: 4.44, 4.41 and 4.50 million rows. just-vcf names GRCh38 as stated, a whole genome, an absent
  position "weak_reference", so restoration is on. On the two men a one-allele genotype outside the shared
  regions of X and Y is read as one allele (`GT` `1`, genotype one letter): X 99,916 and 94,488 one-allele rows
  beside 8,323 and 8,886 two-allele ones, every Y row one allele; the mother's X rows all have two.
- **V8** (blood group and the lactose question; the three answered neither hair nor eye colour, and no sex at
  birth): blood group 1 of 1 read (the mother, T/TC, reports B+) and 1 of 2 inferred (the father, T/T, reports O+).
  **The son reads T/T, inferred, against a recorded B+, as he did from the benchmark file.** What is known:
  - *Who is who is checked*, not remembered: the Coriell catalogue pages of NA24385, NA24149 and NA24143 (HG002,
    HG003, HG004; fetched 2026-12-26) name the Personal Genome Project participants huAA53E0 (proband, male),
    hu6E4515 (father) and hu8E87A9 (mother), and those of NA24631, NA24694 and NA24695 name hu91BD69, huCA017E
    and hu38168C: the six codes of `cohorts.GIAB_PARTICIPANTS`.
  - *The survey side*: the blood type is in the catalogue's `hr_blood_type` column for all three (B+, O+, B+);
    the `blood_type` column is empty for them.
  - *The genome side*: at rs8176719 the son's g.VCF has a reference block (the 1,000-base block 133,257,001 to
    133,258,000, lowest depth 42, genotype quality 50). DeepVariant's own output, which keeps the candidates it
    rejected (2,454,389 `RefCall` records genome-wide), has no record of any kind within 220 bases of the
    position, for him or for his father; GIAB's benchmark has none either. His mother has the insertion (T/TC,
    depth 36) and a heterozygous SNV on each side of it (133,257,486 and 133,257,567), neither of which he
    carries. An O/O father and a B/O mother can have an O/O son.
  - *So*: by this marker his genome is O/O in three independent call sets, and the record says B+. That is a
    disagreement between a genotype and a recorded blood type; which of the two is wrong, or whether the
    record is his, this check cannot say. What was written of the benchmark run ("an absent position there is
    not reference") was the wrong explanation for this row.
  Lactase: the father A/G read, agreeing; the son and the mother G/G inferred with the question not ticked, the
  direction the rule's limits predict.
- **Relatedness** (`pipelines kinship pairs`): son and father kinship 0.2414 (IBS0 0.0013), son and mother 0.2464
  (0.0015), both read "parent and child"; father and mother -0.0204 (IBS0 0.0828), "unrelated". About 3.9 to 4.4
  million sites per pair.
- **The son's g.VCF**: read (4,443,190 variant rows; 54,788,877 reference blocks moved out of the calls, an absent
  position means "blocks"), and restoration is off, as intended: nothing is inferred. The cost is visible: at the
  lactase position the module's six positions are all unread ("restoration off") and the ABO position has no
  row, although the file's own blocks state a confident reference genotype at both. The same person's plain VCF
  gets those two results by inference; his g.VCF, which holds the evidence, gets none. Reading reference blocks
  as reference calls is the missing piece (the `requires_callable` seam).

### Polygenic scores against reported IQ, education and height (openSNP), 2026-12-27

On chip files of openSNP members, a height score follows reported height (rank correlation 0.37, 147 people), which shows the
method works. One of three intelligence scores follows reported IQ (0.34, 93 people, P = 0.001); the other two do not, and
the education scores are weak (main one 0.13, 225 people, P = 0.06). The IQ result needs a second cohort. Numbers, limits and
how to repeat it: [opensnp_scores_2026-12-27.md](validation/opensnp_scores_2026-12-27.md).

## V9: the same person as a genome, an exome and a chip

A result must not depend on the kind of file a person brings, except by what the file does not hold. V9 makes the
smaller files *from* the larger one, so a difference between them is a difference in what was kept.

- **Genome**: a Genome in a Bottle benchmark VCF (GRCh38, v4.2.1), as published. **A benchmark VCF is not a full
  callset**: it holds the variants of the confident regions of chromosomes 1 to 22 only, so it has less than a
  sequenced genome, and no chrX, chrY or mitochondrial calls.
- **Exome** (`downsample.make_exome`): the same records whose position lies inside a capture kit's regions (BED).
- **Chip** (`downsample.make_chip`): a 23andMe-style export (rsid, chromosome, GRCh37 position, genotype) at the
  positions of a real chip export. A chip states a genotype everywhere, reference genotypes included, which needs a
  source that knows them: a position inside the truth set's confident regions with no variant is homozygous
  reference; outside them, or where an indel or a deletion covers the position, the chip row is a no-call. The
  positions are lifted with the chain the app lifts with, and letters are complemented where the chain changes strand.

**The chip's site list** is taken from a real export, whose positions are the chip's whoever's genotypes it holds:
a 23andMe v5 export of the openSNP data dump of 2025-04-07 (CC0, https://opensnp.org/). No openly licensed
manufacturer manifest was used: Illumina's GSA manifests are public downloads without an open licence.

**The app takes no chip file** (upload accepts `.vcf` and `.vcf.gz`; microarray input is planned, not done). For V9
the export is converted to an all-sites VCF on GRCh38 with every genotype written out, `0/0` included
(`downsample.chip_to_vcf`), and that file goes through the app. What the app makes of it is in the results table.

Each of the three files is annotated on every installed module and a fixed list of twenty PGS Catalog scores
(`file_types.DEFAULT_PGS`). Per module the output counts the positions each run read and, for each pair of files,
the positions both read whose genotype differs: **that number must be zero**, and the command exits 1 when it is
not. What a smaller file loses is counted and is not an error. Per score it gives the match rate and whether a
percentile is shown. Where a real exome of the same person exists it is compared with the synthetic one.

```bash
uv run pipelines validate-file-types --truth-dir GIAB --capture-bed KIT.bed --chip-export EXPORT.txt \
    --work-dir WORK [--exome-dir REAL_EXOMES] --json out.json --md out.md
```

`GIAB` holds per person `NAME_*.vcf.gz` and the one confident-regions `NAME_*.bed`. The GRCh38 FASTA and the chain
are the app's own (`pipelines predict fetch-reference`, `pipelines prepare-liftover`) unless `--fasta` and `--chain`
name others. `--prepare`, `--shard K/N`, `--no-run`, `--modules-from` and `--people` as for V8.

### Results, 2026-12-25

[The tables](validation/v9_giab_2026-12-25.md), seven people (HG001 to HG007), 19 modules, on the code of
2026-12-25 evening (indel respelling, chip input and the score rule for partial files included).

- **No position two files of one person both read states another genotype**: 0 differing over every module and pair
  (for example lipid metabolism: 177 positions read in both genome and exome, 1,106 in both genome and chip).
- **What a smaller file loses**: per person the genome run reads about 5,700 module positions, the chip about 840,
  the exome about 130. The exome (about 21,700 of 4 million records) and the chip are read with restoration off, so
  only positions with a call of a genotype the module has a row for are read.
- **What the app makes of an all-sites chip-like VCF**: it keeps every record, the 0/0 ones included (HG002: 591,134
  records, 440,862 of them 0/0); the quality filter drops none (no depth or quality is stated); just-vcf names no
  call set type and says an absent position is "unknown", so restoration is off, as it should be for a file that is
  not variant-only. Of 11,738 module positions with a record, 838 are read: at the others the record's genotype
  (mostly 0/0) is one the module has no row for. It is not recognised as a chip (it is a VCF with no array
  header); the score rule treats it as a file that is not a whole genome, which is the right outcome.
- **CYP2C19 (drug response)** is called from the genome for five people (no pair fits for the other two) and is
  never called from the exome or the chip: "not assessable" in 13 of those 14 runs, no fitting pair in one. A
  withheld call, never a different one.
- **Polygenic scores, before and after the rule for partial files** (`module_prs.partial_file`, landed on main
  2026-12-25). Over the person-and-score pairs whose genome shows a percentile:

  | | before | after |
  |---|---|---|
  | pairs with a genome percentile | 231 | 231 |
  | exome also shows a percentile | 231, at a median match rate of 0.999 | 0 (median match rate 0.013) |
  | exome percentile more than 10 points from the genome's | 168 (median move 26 over all 231, largest 93) | none shown |
  | chip-like file also shows a percentile | 231, at a median match rate of 0.999 | 25, each at a match rate of 0.9 or more (median 0.157 over all) |
  | chip percentile more than 10 points from the genome's | 149 (median move 19 over all 231, largest 95) | 8 of the 25 (median move 3, largest 37) |

  Each score is counted once a person. The later result file lists the coronary score twice for each person, once as
  requested and once as the module's own; an earlier edition of this table counted both (238 pairs, 31 chip
  percentiles) and was one short in the two "before" counts. Recounted from the two result files on 2027-01-02, after
  the paper's second reviewer found the difference.

  Before, a position the file lacked was counted as reference, so the match rate read near 1 and a percentile was
  shown that was not the person's (PGS000010 for HG002: 61 from the genome, 4 from the exome, both "match rate
  1.000"). After, the exome's match rate is what it holds (2 of that score's 27 positions) and no percentile is
  given under 90%. The chip-like file's explicit 0/0 rows make its match rate honest by themselves, so it is
  covered by the same rule.
- **Open: eight chip-like percentiles at 90% coverage or more that sit over 10 points from the genome's.** All
  are of three scores (PGS000001, PGS000002 and PGS000062), at 92 to 94% of the score's variants, marked
  "approximate" by the rule and shown:

  | person | score | share of the score's variants in the chip-like file | genome percentile | chip-like percentile | apart |
  |---|---|---|---|---|---|
  | HG007 | PGS000002 | 0.935 | 40 | 77 | 37 |
  | HG007 | PGS000001 | 0.935 | 46 | 82 | 36 |
  | HG006 | PGS000062 | 0.923 | 75 | 40 | 35 |
  | HG005 | PGS000001 | 0.935 | 45 | 76 | 31 |
  | HG005 | PGS000002 | 0.935 | 44 | 75 | 31 |
  | HG002 | PGS000062 | 0.923 | 47 | 28 | 19 |
  | HG001 | PGS000062 | 0.923 | 78 | 61 | 17 |
  | HG003 | PGS000062 | 0.923 | 32 | 19 | 13 |

  A bound on the share of a score's variants does not see how much of the weight the missing ones carry; whether
  that is what happens in these three was not looked into. No code is changed for it here.
- **A lifted whole genome is restored for scoring, and its percentile says so.** `partial_file` asks whether the
  file is a whole genome, not `restoration.absence_refusal`, so a genome lifted from GRCh37 is scored with a
  score's missing variant read as the reference, although a row the chain could not carry is absent without
  being reference. Measured on one person: HG002's GRCh37 benchmark file, lifted by the app (6,960 of 4,033,796
  rows left behind), against his GRCh38 file. Every match rate equals the other file's to three decimals; of the
  12 scores with a percentile in both, the percentile moves by a median of 5.6 points, by more than 10 in 3, at
  most 15.7 (PGS000062: 32 against 47). Part of that is the two benchmark sets differing (their confident
  regions are not the same), not the lift. The percentile is therefore kept and marked
  (`module_prs.lifted_percentile`: "Approximate: this file was converted from the older reference genome ..."),
  not withheld: scored without restoration a variant-only genome matches only the variants it carries, and every
  GRCh37 file would lose every percentile for a typical error of about five points.
- **A g.VCF's scores were not measured.** The app scores a g.VCF as a whole genome with missing variants read as
  the reference, while its own restoration is off for such a file (its reference blocks are moved out of the
  calls). Whether its percentiles differ from the same person's plain VCF was not run, so nothing is claimed
  and the code is as it was.
- **Synthetic exome against the real exome** (DeepVariant, same kit): of about 21,700 synthetic calls 20,100 to
  20,800 are in the real one, with the same genotype in 99.7 to 99.9% of those; 850 to 930 are in the truth set only
  and 2,800 to 3,400 in the real exome only (calls outside the benchmark's confident regions among them).

*Shows*: the same position gives the same genotype and the same module row whichever file it came from, and how
much each file type reads. *Does not show*: that a real exome or a real chip of the person would agree with the
genome; real files differ by caller, coverage and probe failure, which the comparison with a real exome measures
for one person and nothing here measures for chips.

## Open faults the checks found

Written up as the checks found them; an entry that has been fixed says so at its end.

### A file that names no assembly is read as GRCh38

*Rule as documented*: "an unknown label is read as GRCh38" (`normalization.build_action`; the web UI refuses such a
file only when the upload form declares GRCh37, `builds.build_refusal`).

*The case*: one of the 43 Harvard files (`VTHIVCM.vcf.gz`, participant huCE6228) begins at its `#CHROM` line: no
`##` header at all, so no contig lengths and no reference line, and just-vcf can name no assembly
(`assembly_label` null, `absence_means: weak_reference`). The file is on hg19 like its 42 siblings; its first
records are the same hg19 positions as theirs. Through `pipelines annotate` (no form, nothing declared) the app:

- read it as GRCh38 without lifting it and without a warning, 2,247,436 calls;
- judged it a whole genome with weakly-reference absences, so **restoration was on**;
- showed, as *inferred* results, two copies of the T version at the ABO position (rs8176719) to a person who
  reports blood group A+, and two copies of the brown-eye C version at HERC2 (rs1129038) to a person who reports
  blue eyes; both are reference genotypes inferred at GRCh38 positions the file, being on hg19, says nothing
  about; lactase was not read (no call near);
- recorded the run as a success, with the analysed build shown as GRCh38.

Every module position in that report is an hg19 coordinate read as a GRCh38 one, so each "read" row is another
place in the genome and each "inferred" row is an inference from the wrong neighbourhood. V8 leaves the file out
(`assembly_unnamed`), which hides nothing about the app: this section is where it is said.

**Closed 2026-12-26** (https://github.com/dna-seq/just-dna-lite/issues/57): since normalization version 10 a
person's file whose header names no build is counted against a table of common variants whose positions differ
between the two builds. This file hits 59,246 of them read as GRCh37 and 11 read as GRCh38, so it is told as GRCh37
and lifted; a file its rows do not settle is refused (`docs/LIFTOVER.md`). The V8 tables above were made before this
and still leave the file out.

