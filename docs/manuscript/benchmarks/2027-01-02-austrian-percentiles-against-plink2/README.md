# Percentiles of the app against PLINK2 on 23 new people (2 January 2027)

**Question.** Does the app place a person at the same percentile of the 1000 Genomes Europeans as PLINK2 does, for people who
played no part in choosing the app's rules?

**Who.** The 23 genomes of [Genom Austria](https://www.genomaustria.at/unser-genom/), named by the project's public numbers.
Their reads were realigned to GRCh38 and called with DeepVariant. The rules were chosen on one public genome and checked on a
second ([30 December](../2026-12-30-percentiles-against-plink2/README.md)); these 23 were not used for either.

**What was run.** The same 69 PGS Catalog models. The app scored with just-prs 0.12.15. PLINK2 scored each person and the 633
Europeans of 1000 Genomes; its percentile is the normal distribution's at the person's place among them. The app gives no
percentile for PGS000038, which leaves 68 models and 1,564 results.

## Result

| Models | Results | Median gap (points) | Within 1 point | Within 5 points | Largest gap |
|---|---|---|---|---|---|
| PLINK2 reads every place of the score (25) | 575 | 0.00 | 575 | 575 | 0.01 |
| PLINK2 leaves some places out (40) | 920 | 0.35 | 568 | 866 | 9.4 |
| The score has places on the X chromosome (3) | 69 | 3.31 | 15 | 45 | 42.8 |
| All (68) | 1,564 | 0.00 | 1,158 | 1,486 | 42.8 |

**Where both tools read the same places, they agree.** The gaps appear where they do not:

- **40 models:** PLINK2's run leaves out places that the panel does not hold under the same two letters, or holds twice. The app
  reads them.
- **3 models (PGS000067, PGS000049, PGS000044):** the PLINK2 run covers chromosomes 1 to 22 only, and the app also counts the X. In PGS000067
  the X holds 17 % of the weight. These three say nothing about which tool is right.

## What it does not show

- It does not show that a score predicts a disease.
- Both sides use the same genotype files and the same way of reading a place the file does not list (two reference letters).
  The comparison tests the scoring and the placing among the panel's people, and not the genotypes.

**Files.** `app_against_plink2.csv` holds every result. `plink2_panel_and_genomes.py`, `compare.py` and `by_coverage.py` are kept as
run, with folders replaced by `WORK_DIR`.
