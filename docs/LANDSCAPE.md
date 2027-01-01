# Landscape

Projects that do some of what just-dna-lite does: what we take from each, and what we leave. Kept by
`pm-winternewt`. Each entry holds only at its pinned version and date; the full surveys are kept outside this repository.
The paper's Table S7 (`docs/manuscript/v0.8/`) is the wider feature list, read 2026-10-10.

## PharmCAT 3.5.1 (commit 5cef39c7, surveyed 2026-12-25)

Turns one person's VCF into star-allele pairs and drug-response statements, and ships CPIC's tables with the program.
We keep the tables in modules instead.

- **Take, in the modules:** CPIC's "either letter" positions and the *38 allele for CYP2C19, and the two forms of
  SLCO1B1 *45 ([#52](https://github.com/dna-seq/just-dna-lite/issues/52)).
- **Take, in the report (small):** a result the module does not list should say the panel is short, since that is the
  usual cause; and the possibilities of an undecided gene in one sentence.
- **Research:** accepting a gene result from another caller, the only way CYP2D6 could be answered (R9).
- **Skip:** naming the best-scoring pair when several fit, naming a pair from one position, reading every absent
  position as the reference by a switch, and copying the tables into this repository.
- **Ours and not theirs:** absent positions read from coverage under measured conditions and marked as inferred, and a
  plain sentence for each kind of undecided result.

## OwnGenome 1.0.1 (formerly Personal-Genome-Pipeline; commit bcac48d0, surveyed 2026-12-25)

A command-line pipeline from raw reads to a report, with a local results website. From a VCF alone it runs about a
dozen of its steps. Its report and assistant server were run on made-up data; the steps that need Docker were read only.

- **Learned about ourselves:** an unknown build can end in a wrong result
  ([#54](https://github.com/dna-seq/just-dna-lite/issues/54)), and two variants in one gene are each called "Carrier"
  ([#55](https://github.com/dna-seq/just-dna-lite/issues/55)). It guards against both.
- **Take, next:** upgrade instructions that also say how to go back and how to back up; a notice when a score was
  built for the other sex; each score's own terms of use; styling and chart scripts shipped with the app.
- **Research:** what changed since the last report (R1); asking before APOE and similar results are shown (R10); telling
  the build from the data (R11).
- **Skip:** everything that needs the raw reads, withholding every percentile from a VCF of variants only, and its gene
  and trait lists, which are modules here.
- **Ours and not theirs:** traits, APOE and percentiles from a VCF alone, GRCh37 files converted, installers, and
  modules a user can add.

## OpenCRAVAT 3.2.5 (commit 6010d514, surveyed 2026-12-25)

A local app with a store of 418 modules, which are code plus data; ours are tables. Its result is a table for
specialists. Its web interface and installers were read, not run.

- **Take, now:** tell the user in plain words when the store has moved past their app, before they click install.
- **Take, proposed:** an old app is offered the newest module version it can run. Their store publishes a list per app
  release; ours could pick from the versions it already keeps. We would say so each time; theirs hides it.
- **Take next:** a warning when an installed module version has been withdrawn.
- **Learned about ourselves:** they keep user data outside the app, and our Mac app does not
  ([#53](https://github.com/dna-seq/just-dna-lite/issues/53)).
- **Skip:** the genome build as a choice in a menu, modules that run code, usage reporting on by default, and a hosted
  service that takes the user's file.
- **Ours and not theirs:** the build read from the file, a reason for every position not read, sentences instead of a
  table, and each module's licence as a stated field.

## Allelix 3.0.2 (commit cb52a0b2, surveyed 2027-01-01)

A command-line lookup of one genotype file in ClinVar, ClinPGx, the GWAS Catalog and a frozen copy of SNPedia, printed as
a table for people who know the terms. Run on made-up files with part of its databases; the rest was read.

- **Learned about ourselves:** a chip file or a GRCh37 genome is a dead end without a terminal ([#75](https://github.com/dna-seq/just-dna-lite/issues/75)); a gVCF's own
  reference blocks are dropped ([#76](https://github.com/dna-seq/just-dna-lite/issues/76)); an imputed file is reported as measured ([#77](https://github.com/dna-seq/just-dna-lite/issues/77)).
- **Take, next:** name the important places that could not be read in a one-person report, a chip's insertion and deletion
  codes among them.
- **Research:** a mark for two copies of a very rare disease-listed change, which is often a misreading.
- **Skip:** SNPedia's texts (non-commercial), a severity score of its own making, 19 GB of raw databases, the build forced by hand,
  and a page that takes the user's file.
- **Ours and not theirs:** missing positions read from coverage and marked, the build told from 100,000 positions, sentences,
  scores, ancestry, gene pairs, and an app with installers.
