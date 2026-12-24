# Other species: the sample side

What happens to a VCF of a dog, cat, cow, horse or mouse between the file and the report, as of 2026-12-24
(roadmap RM22). The module side (a module's own species and assembly, format 0.14) is described in CLAUDE.md,
"Other species"; this page is about the sample.

**No species other than human can be analysed yet.** No module exists for another species, so every such
sample is still refused before annotation ("No modules exist yet for dog"). What changed is what happens
around that refusal: the file is read as its own species' file, on its own assembly, and the code a species
needs once it has modules is in place and tested.

Each statement is marked **measured** (run here, on the files named) or **assumed** (reasoned, not run).

## The files it was measured on

- **Synthetic** VCFs written by `just-dna-pipelines/tests/species_fixtures.py`: real chromosome lengths
  (CanFam3.1, Felis_catus_9.0), seeded calls. These are what the tests run.
- **Five public genomes**, one per species, read on this machine only. They are not in the repository, nothing
  derived from them is, and they are not redistributed (four state no licence). Each was run whole through
  `normalize_vcf` with the repository's quality filters, then through the engine.

| Species | File's shape | Assembly, and how it was known | Records kept by the quality filter | Time |
|---|---|---|---|---|
| Dog | GATK HaplotypeCaller, 1 sample. Header contigs are GenBank accessions (`CM000001.3`) with lengths; rows say `chr1`. No row on X | CanFam3.1, from the chromosome lengths (39 match) | 3,432,093 of 6,045,274 (57%); all 2,613,181 dropped have depth under 10 | 39 s |
| Cat | GATK GenotypeGVCFs, 1 sample. Header and rows are RefSeq accessions (`NC_058368.1`), with lengths | F.catus_Fca126_mat1.0, from the lengths (19 match) | 10,020,229 of 10,393,328 (96%) | 110 s |
| Cow | bcftools, 1 sample. Bare names (`1` … `29`, `X`), no length in the header, reference called `genome.fa` | ARS-UCD1.2, **declared** in the sample's details; refused without it | 4,480,990 of 5,145,948 (87%) | 73 s, the copy and second read included |
| Horse | GATK joint calls, 6 samples. `chr1` names with lengths | EquCab3.0, from the lengths (32 match); refused in 0.2 s until one sample is named | Sample `ARB`: 10,123,460 of 19,483,661 (52%); 7,812,840 dropped have depth under 10 | 194 s |
| Mouse | bcftools (an inbred strain). Bare names with lengths | GRCm38, from the lengths (21 match) | 5,079,699 of 5,872,394 (87%) | 53 s |

Times are one run each on 8 cores of a shared cluster node.

The default depth floor of 10 was left as it is. On the two low-coverage files it drops about half the
records; the count is in the normalization's metadata (`rows_before_filter`, `rows_after_filter`) and the
dropped records are kept beside the parquet, as for a human file.

On each of the five, a module made from 200 of the file's own calls matched 200 of 200 rows, on every
chromosome it touched: the cow's 23 to 26 and X, the cat's A1 to F2 (measured; each species'
`annotation_modules` turned on inside the check). Nothing was restored and the human mask was not asked for,
although just-vcf typed the dog, cow and horse files `wgs` with `absence_means: weak_reference`, which for a
human file allows restoration.

## What was found before the change

All measured, on the synthetic files and then on the real ones.

| Stage | What happened | Whose |
|---|---|---|
| just-vcf reads the file | No error. `assembly_label` null, `absence_means` `unknown` | just-vcf, by design |
| Contig names with `chr` (`chr1` … `chr38`) | `chr1` to `chr22` and `chrX` lose the prefix, `chr23` to `chr38` keep it: one parquet with both spellings | just-vcf |
| Bare contig names (`1` … `38`, `X`) | `23` becomes `X`, `24` `Y`, `25` `XY`, `26` `MT` (PLINK's codes). The real cow file's chromosome 23 was merged into its X | just-vcf |
| Contigs named by accession (`NC_058368.1`) | Kept as written: no row is on a chromosome a module would name | just-vcf, by design |
| A file of six samples | just-vcf refuses it unless a sample is named; normalization passed none, so it failed with just-vcf's message | ours |
| Normalization decides the build | `build_action(None)` is "read": the file is read as GRCh38 | ours |
| A dog's file with no species saved | Normalized and treated as a human GRCh38 sample | ours |
| The species refusal | A sample saved as a dog is refused at analysis. Correct | ours |
| Engine, refusal bypassed, `chr` names | 80 of 80 module rows matched, but the run recorded `reference_genome: GRCh38` | ours |
| Engine, refusal bypassed, bare names | 40 of 80 matched; the 40 on chromosomes 23 to 26 were lost and counted as "restoration off" | just-vcf, then ours |
| Restoration, refusal bypassed, callset forced to whole-genome | A hom-ref row 200 bp from a call was restored, and the human GIAB mask was asked for | ours |
| Report, refusal bypassed | Ancestry inference, the Ensembl badges and the PRS section ran or were asked for; rsID-shaped ids linked to dbSNP, the gene to HGNC | ours |
| A module on another assembly of the species | Matched by position as if on the same assembly | ours |

just-vcf's authors answered on 2026-12-24 that reading other species is not planned: such a file keeps
loading with its build unknown and never guessed. So naming the build and the chromosomes is ours to do, and
`annotation/species_assemblies.py` is where it is done.

## What works now

**Normalization reads the file as its species' file** (`annotation/normalization.py`,
`annotation/species_assemblies.py`). Measured on the synthetic files through `normalize_vcf_job` and
`normalize_vcf`, and on the five real files.

- The species is the sample's saved one. The asset reads it from the sample's details
  (`assets.saved_sample_statement`), because no caller passes it in the run config.
- **The assembly, and how it is known**, in this order:
  1. `contig_lengths`: the header's chromosome lengths against the species' own assemblies, at least three
     matching and none contradicting (the rule just-vcf uses for human). A header that names its contigs by
     accession is read too.
  2. `caller_reference`: where the lengths cannot decide, the reference file the header itself names
     (`##reference`, a caller's command line), when its name holds an assembly's label or NCBI assembly
     accession (`GCA_000002285.2_CanFam3.1_genomic.fna`). Measured on synthetic headers only: none of the five
     real files needed it.
  3. `declared`: the assembly the sample's details state, when it is one of the species' assemblies.

  Lengths that fit no assembly are refused whatever is stated. Where the header's reference and the details
  disagree, the file is refused naming both. The way it was known is written in the facet record
  (`assembly_known_from`, with a sentence in `assembly_known_from_words`), on the normalization's metadata,
  in the annotation manifest and in the run's metadata.
- The table holds the twelve assemblies the species vocabulary lists: ROS_Cfam_1.0, UU_Cfam_GSD_1.0,
  CanFam3.1; F.catus_Fca126_mat1.0, Felis_catus_9.0; ARS-UCD2.0, ARS-UCD1.2, UMD3.1; EquCab3.0, EquCab2.0;
  GRCm39, GRCm38, each with its chromosome lengths and its GenBank and RefSeq accessions.
- ARS-UCD1.2 and ARS-UCD2.0 share every autosome and the X, sequence for sequence (2.0 added a Y). A cow's
  header with 2.0's Y is named ARS-UCD2.0; one without a Y fits both, and a statement decides or the file is
  refused.
- **Chromosome names.** Every chromosome is written bare (`23`, `A1`, `X`, `MT`): a `chr` just-vcf left on
  is cut, and an accession of the file's assembly is replaced by its chromosome. A file with bare `23` to
  `26` is read a second time from a copy that writes those four as `chr23` to `chr26`, so just-vcf keeps them
  apart; the copy lies beside the output and is removed. The facet record lists `contigs_renamed`,
  `contigs_rewritten_before_reading` and `contigs_unmapped` (how many of the file's contigs are no chromosome
  of the species, and the first twelve names: scaffolds, mostly).
- **Refused, with the reason**: no contig of the file is a chromosome of the species as the app can read it
  (the names are listed); no assembly can be named; the lengths are a human assembly's while the sample is a
  dog; the lengths are a dog's assembly while the sample is human or has no species.
- **A file of several samples** is refused with the samples' names unless one is named
  (`NormalizeVcfConfig.vcf_sample`, `normalize_vcf(vcf_sample=)`). None is taken by its position. Neither UI
  has a field for the name yet.
- A sample whose species changes after it was prepared is prepared again
  (`normalized_parquet_is_current` compares the species the parquet was read as).
- A human file is written exactly as before: same parquet, same facet record (measured on a synthetic GRCh38
  header, and by the existing suites on the repository's human samples).

**The verdict on a sample** (`builds.build_refusal`, `require_analysable`). Measured with the dog's
`annotation_modules` capability turned on inside the tests:

- Analysable when the parquet was normalized as that species and its assembly is one of the species' own.
- Refused when the record has no assembly, a human one or another species'; and when the parquet was prepared
  while the sample was read as another species (the other direction too).
- A module on another assembly of the species is left out of the run with both assemblies named
  (`builds.module_assembly_refusal`); the other modules run.
- Human rules are unchanged.

**The engine** (measured, same condition): every module row matches on every chromosome, 23 to 26 and X
included; the run records the assembly, how it was known, the species, and `steps_off`.

## What is off for another species, and why

Each is off in the code path itself, not only hidden by the capability table. The reasons are
`species.steps_off`'s, carried in the annotation manifest, the run's Dagster metadata, the report's run
manifest and a section of the report ("This is a dog genome").

| Step | State | Why | Checked how |
|---|---|---|---|
| Reference-genotype restoration | Off | The mask is GIAB's for human GRCh38. The whole-genome thresholds (1,000,000 sites, 0.75 breadth, a 10 kb flank) and the primary-contig pattern were measured on human callsets only. The documented "mask unavailable" rule is the human rule without its mask; it was not used, because no callset of another species has been measured against it, and without a mask nothing withholds low-mappability and duplicated regions | Measured: nothing restored, the mask never asked for, on the synthetic dog and the five real files |
| Ancestry inference | Off | The reference panels are human (1000 Genomes, HGDP) | Measured: the report does not call it |
| Polygenic scores | Off | The PGS Catalog is human. The report's PRS section, a module's own scores and requested scores are skipped; the Reflex PRS set-up is not started | Report: measured. Reflex set-up: assumed (code read, not run in a browser) |
| Ensembl variation annotation | Off | The snapshot is the human one. Both Ensembl functions refuse with the reason; the Reflex Start Analysis leaves Ensembl out for such a sample | Function: measured. Reflex: assumed |
| Variant-biology badges | Off | Same snapshot | Measured |
| Liftover | Off | The only chain is human GRCh37 to GRCh38. Normalization never lifts a file of another species | Measured |
| Prediction models | Off | Trained on the human genome (`builds.prediction_refusal`, already in place) | Existing tests |
| Links to dbSNP, HGNC, Ensembl | None built | They name human records; an rsID of the same spelling there is another variant | Measured |
| AI prompt links | Left out | The prompt is worded for a person's genome and cites dbSNP | Measured |

A new capability, `ensembl`, stands for the Ensembl snapshot (the Ensembl annotation and the badges); only
human has it.

No Ensembl link was added for other species. Ensembl has pages for all five, but no URL form was verified
against a real identifier, so none is built.

## Not turned on

`annotation_modules` stays off for every species but human. No module of another species exists in the store
yet (the first dog module, on CanFam3.1, is being written), and the Reflex and new UI paths were not run in a
browser. Turning a species on is one line in `species.SPECIES`; the
tests in `test_other_species_samples.py` run with it on.

For that first dog module: CanFam3.1 has no assembled Y (the table has none), its five genes are on
chromosomes 3, 11, 14 and 16, all of which the real dog file carries rows on.

## What we would report to just-vcf

just-vcf 0.1.0. Its authors do not plan to read other species, so these are reports of what a consumer sees,
not requests.

1. **Bare contig names 23 to 26 are read as PLINK codes in a VCF.** Ran `just_vcf.load` on a VCFv4.2 whose
   `##contig` lines are `1` … `38`, `X` (and on a real cow file, `1` … `29`, `X`) with calls on 23 to 26 and
   X. Expected each chromosome kept apart. Got `contig_map` `23 → X`, `24 → Y`, `25 → XY`, `26 → MT`, and
   `calls` with chromosome 23's rows on `X`. The alias suits an array export and not a VCF that declares
   contig `23` beside `X`. Meanwhile we read such a file from a copy with those four names prefixed.
2. **`chr` is stripped from `chr1` to `chr22`, `chrX`, `chrY` only.** `chrom` holds `1` … `22`, `X` and
   `chr23` … `chr38` in one file. Meanwhile we cut the prefix for the species' own chromosomes.
3. **The facet withholds the reference's file name** (`reference: "<file>"`, and `<file>` in
   `method_steps`), which for a file without contig lengths is the only place the header names its assembly.
   Meanwhile we read the header's `##reference` and command lines ourselves.
4. **`callset_type` counts human autosomes**: a synthetic cat file's reason reads "0 autosome(s)", and the
   real cat and mouse whole genomes came out untyped (`callset_type` null) where the dog, cow and horse ones
   were typed `wgs`. We do not read `callset_type` for another species.
5. The spill cache is keyed by the source file, so a file read once with the PLINK aliases keeps that reading;
   this is why our copy is a new file and not a changed setting.

## What waits on the format and on modules

- A dog module that states `species: 9615` and `genome_build: CanFam3.1` is read as such by discovery
  (CLAUDE.md, "Other species"). The engine compares that assembly with the sample's for another species; for
  human it is still shown and not compared.
- A module's chromosome names must be the bare ones the parquet writes (`31`, `A1`, `X`, `MT`), which is what
  the format's 0.14 preview accepts.
- Whether rsIDs in a non-human module are EVA's, and what a report should link them to.
- Restoration needs, per species and assembly, a mask of regions where absence does not mean reference, and
  thresholds measured on that species' callsets. Until a module needs hom-ref rows, it stays off.
- Report text speaks to "you" about "your file". A dog's report keeps that wording; rewording it is a
  report-voice question, not done here.

## Not checked

- Memory during normalization of the real files, and the size of the copy a bare-named file needs (as large
  as the file unpacked; the cow's was not measured).
- A report rendered from a real file: the engine was run on them, the report only on the synthetic dog.
- The cat's INDEL file and the mouse's indel file (only the SNV files were run).
- The other five samples of the horse file; what a single sample's rows of a joint call look like where it is
  homozygous for the reference (they are in the file as called rows, and were not examined).
- A dog's X: the real dog file has no row on it.
- A BCF with bare `23` to `26`: it cannot be copied as text and is refused.
- A sample named in a file of several from either UI: there is no field for it.
- Seven assemblies' lengths have one source only, NCBI's report (ROS_Cfam_1.0, F.catus_Fca126_mat1.0,
  ARS-UCD2.0, ARS-UCD1.2, EquCab3.0, EquCab2.0, GRCm39); two of them were then met in a real file's header
  and matched (F.catus_Fca126_mat1.0, EquCab3.0).
- The names of five assemblies come from the accession (CanFam3.1, Felis_catus_9.0, ARS-UCD1.2, UMD3.1,
  GRCm38): NCBI's API returned their lengths without the name, and UCSC's `chrom.sizes` (canFam3, felCat9,
  bosTau6, mm10) or a real file ties the name to the lengths.
- Rat and zebrafish have no table: a sample of either stays without an assembly and is refused.
- The Reflex UI and the new UI with a species turned on.

## Where the code is

| What | Where |
|---|---|
| Assembly table, accessions, contig rules, the copy for bare names | `annotation/species_assemblies.py` |
| Build decision at normalization, several samples | `annotation/normalization.py` (`_species_build`, `_refuse_unreadable_contigs`, `_refuse_another_species_file`, `_load`) |
| The sample's saved species for the asset; staleness on a species change | `annotation/assets.py`, `annotation/annotation_runner.py` |
| Verdicts | `annotation/builds.py` (`_species_refusal`, `module_assembly_refusal`) |
| Steps off | `species.py` (`steps_off`, the `ensembl` capability), `annotation/hf_logic.py`, `annotation/restoration.py`, `annotation/logic.py`, `annotation/report_logic.py` (`species_report_notes`) |
| Tests | `just-dna-pipelines/tests/test_species_assemblies.py`, `test_other_species_samples.py`, fixtures in `species_fixtures.py` |
