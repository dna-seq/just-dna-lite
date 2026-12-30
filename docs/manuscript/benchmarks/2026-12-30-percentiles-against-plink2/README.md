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

## The same comparison with just-prs 0.12.13 (30 December 2026)

just-prs 0.12.13 sums a reader's score over the rows the comparison group's curve counted (`panel_score`). Its table
`panel_rows.parquet` was not published yet, so it was built here for 68 models with just-prs's own builder. 64 models
are comparable in each genome. Per model: [just-prs-0.12.13.csv](just-prs-0.12.13.csv).

| Percentiles within one point of PLINK2, of 64 | A.K. | L.Z. |
|---|---|---|
| the app on main (just-prs 0.12.8, commit 2d74d6de) | 45 | 45 |
| just-prs 0.12.13 | 51 | 49 |
| just-prs 0.12.13, a call of another event left out | 52 | 58 |

**What the last row changes.** The panel can hold a deletion and an insertion of the same letters at one place (chromosome 8,
127248524: `TTTTA>T` and `T>TTTTA`), and the curve counts one of them. just-prs compares only the letters, so a reader's
deletion is counted as one copy of the insertion record's shorter form, where the panel's people with that deletion have
two. The test ([same_event.py](same_event.py)) leaves out a reader's call whose REF differs from the counted record's.
20 of the 68 models have such a call in each genome.

**Limits.** The PLINK2 input was made by the same rule (a record matches by its exact REF), so this agreement shows that the
reader and the panel are then read alike; it is no independent proof of the genotype. The largest gap left for A.K.,
PGS000073 at 15 points, is one of ten places without an accepted reading: PLINK2 fills it with the European average, the
app reads two reference letters. The other gaps left have not been looked into one by one.

## In the app with just-prs 0.12.15 (30 December 2026)

just-prs 0.12.14 stopped counting a reader's deletion as the panel's insertion, the fault described above, and 0.12.15 added a
column to `panel_rows.parquet`. The app's own scorer (`module_prs.just_prs_scorer`) was run on both genomes with the table
built here by 0.12.15 and without it ([app_on_just_prs_0_12_15.py](app_on_just_prs_0_12_15.py)). Per model:
[just-prs-0.12.15.csv](just-prs-0.12.15.csv).

| Percentiles of the 64 against PLINK2 | A.K. | L.Z. |
|---|---|---|
| within one point, without the table | 45 | 45 |
| within one point, with the table | 53 | 55 |
| within five points, without the table | 50 | 50 |
| within five points, with the table | 59 | 64 |

The app without the table gives the same percentiles as the version on main that day. The table is published after a release
that reads it, and the app then scores saved results again. The limits above hold here too.
