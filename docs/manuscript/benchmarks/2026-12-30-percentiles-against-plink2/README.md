# Percentiles of the app against PLINK2 (30 December 2026)

**Question.** Does the app place a reader at the same percentile of the 1000 Genomes Europeans as PLINK2 does?

**What was run.** 69 PGS Catalog models, on the two public genomes (Anton Kulaga, Zenodo 18370498;
Livia Zaharia, Zenodo 19487816). just-prs 0.12.8. PLINK2 scored the genomes and the 633 Europeans of 1000 Genomes on exactly the rows that each
published just-prs curve counts (its matched-row list), with the strand corrections just-prs publishes. A percentile is the
normal distribution's at the person's place among those 633. 64 models compare in full. Of the other five, four hold a row
that the PLINK2 file set leaves out (`rows_plink2_found` below `rows_in_curve`), and one has no curve in the app.

| Models | Measure | Kulaga | Zaharia |
|---|---|---|---|
| 43 with a letter for every place in just-prs's reference table | within one point, app before | 36 | 39 |
| the same 43 | within one point, app now | 41 | 42 |
| 21 with places that have no letter there | median gap, app now | 6.2 points | 7.2 points |
| the same 21 | median gap, letters filled in as a test | 1.8 points | 2.7 points |

"App before" is the 1000 Genomes percentile under the rules in force until 30 December; "app now" is commit 2d74d6de. The headline the app showed before
could differ further, since it took the scoring file's own allele frequencies first (fixed in 042d3e5c).

**Causes found.** Places the panel lacks were counted for the reader alone; calls that the caller passed and the app's depth
or quality threshold set aside were read as two usual letters (772 of 783 such calls agree with a neighbour inherited with
them, `set_aside_calls_against_neighbours.py`); both are fixed. The reference table has no letter at places the curves count:
https://github.com/dna-seq/just-prs/issues/24. What is left in the 21 models after filling the letters has no cause found.

**The rules were chosen on the first genome;** the second is the independent test.

**Files.** `percentiles.csv` holds every percentile, `compare.txt` what `compare.py` printed. The scripts are kept as run, with
folders replaced by `WORK_DIR`, `JUST_PRS_CACHE` and `APP_CACHE`; `compare.py` also needs the intermediate files of the others.
