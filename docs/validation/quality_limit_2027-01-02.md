# The quality limit: 20 against 15

**Decided on 2 January 2027: the limit is 15** (Anton, decision D27 in `docs/DECISIONS.md`). This page is the measurement it rests on, written while the limit was 20.

The app dropped a call whose quality (QUAL) was under 20 (`quality_filters.min_qual` in `modules.yaml`). report-ui-builder found that our
own pipeline's DeepVariant calls lose about 520,000 calls a genome to it. This page measures what a limit of 15 would bring back, on people
whose true genotypes are known (Genome in a Bottle v4.2.1, GRCh38, chromosomes 1 to 22).

A call counts as right when its place, letters and genotype all equal the benchmark's. Only the benchmark's confident regions are read (for
an exome, also only the captured places), at a depth of at least 10, among calls the caller passed or left unfiltered.

| Files | Kind | Files read | Found at 20 | Found at 15 | Right calls added | Wrong calls added |
|---|---|---|---|---|---|---|
| Genome, DeepVariant, our pipeline's calls (HG002 to HG007) | single letters | 6 | 94.5 to 98.4 % | 94.9 to 98.9 % | 108,936 | 2,640 |
| Genome, DeepVariant, our pipeline's calls (HG002 to HG007) | insertions and deletions | 6 | 87.6 to 94.4 % | 88.7 to 95.2 % | 73,120 | 2,323 |
| Genome, DeepVariant 1.0, Google's calls (HG001 to HG005) | single letters | 5 | 98.5 to 98.7 % | 98.7 to 99.0 % | 41,669 | 2,395 |
| Genome, DeepVariant 1.0, Google's calls (HG001 to HG005) | insertions and deletions | 5 | 93.5 to 95.0 % | 94.0 to 95.3 % | 10,964 | 1,061 |
| Exome, DeepVariant 1.0 (HG001 to HG007) | single letters | 7 | 95.3 to 96.3 % | 95.3 to 96.3 % | 69 | 98 |
| Exome, DeepVariant 1.0 (HG001 to HG007) | insertions and deletions | 7 | 83.4 to 87.9 % | 83.4 to 87.9 % | 2 | 3 |
| Exome, GATK 4, no filter applied (HG001 to HG007) | single letters | 7 | 95.5 to 96.2 % | 95.5 to 96.2 % | 0 | 0 |
| Exome, GATK 4, no filter applied (HG001 to HG007) | insertions and deletions | 7 | 82.6 to 85.8 % | 82.6 to 85.8 % | 0 | 0 |

"Found" is the share of the benchmark's variants called with the right genotype, lowest to highest file. The added calls are summed over the files.

**Harmful letters.** Among calls at a letter ClinVar lists as pathogenic or likely pathogenic, summed over all files: 67 right calls at 20 and
69 at 15; 17 wrong calls at 20 and 17 at 15.

**Limits.**

- Places outside the confident regions, the hardest to read, are not measured.
- An insertion or deletion written in another equivalent way counts as wrong, at both limits alike.
- HG001 and some others of these people were used to train DeepVariant; HG003 was held out of it.
- The other caller, GATK, was measured on exomes only. Limits of 0, 10 and 30 are in the [table of every file](quality_limit_2027-01-02.csv).
