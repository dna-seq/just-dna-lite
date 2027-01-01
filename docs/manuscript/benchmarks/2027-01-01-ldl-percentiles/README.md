# The LDL cholesterol percentiles of Figure 5, computed again on release 0.3.30

2027-01-01. The 106 PGS Catalog models for LDL cholesterol, for the two public genomes, scored by the app's own code at v0.3.30
on just-prs 0.12.15 with the published comparison table (`panel_rows.parquet`, sha256 `618aaa20...`), European curve, default
path (a scoring place absent from the file counts as two reference copies).

| | A. Kulaga, before | now | L. Zaharia, before | now |
|---|---|---|---|---|
| Median percentile | 1.50 | 1.45 | 47.68 | 46.75 |
| Middle half of the models | 0.3 to 5.9 | 0.3 to 5.7 | 31.0 to 60.5 | 30.7 to 58.7 |
| Models that moved by more than 5 points | | 2 | | 14 |

"Before" is the run behind the figure of 2026-12-28 (`../2026-12-28/figure-5-ldl-percentiles.json`).

**Checked against PLINK2** on the 16 models that moved most in either genome (`against-plink2.csv`). Within one point of PLINK2:
A. Kulaga 16 of 16 (before: 11), L. Zaharia 14 of 16 (before: 0). The other two are 1.2 and 1.3 points off (PGS002654, PGS004793), both models
of which the 1000 Genomes panel lacks about one row in ten. The largest change is PGS000340, 28 variants: from 99.7 to 5.7 and from
100.0 to 16.2; PLINK2 gives 5.6 and 16.2. The sixteen were chosen for their change, so these counts are no rate for all 106.

Nine models of A. Kulaga's genome first failed because the PGS Catalog's server broke off the download, and were computed
again the same day; no model is missing.

- `figure-5-ldl-percentiles.json`: every model's percentile, both genomes.
- `against-plink2.csv`: before, now and PLINK2 for the 16 models.

## With absent places counted, and left out (Section 4.2)

The same 106 models scored a second time with the places absent from the file left out of the sum (`restore=False` of the app's
own scorer, same release and comparison table): `counted-and-left-out.csv`. Medians over the models rated High or Moderate
when absent places are left out; the others are rated Very Low there.

| | A. Kulaga | L. Zaharia |
|---|---|---|
| Models rated Moderate with absent places left out | 98 of 106 | 94 of 106 |
| Median percentile, absent places counted | 1.33 | 44.56 |
| Median percentile, absent places left out | 1.50 | 42.44 |
| Models whose two percentiles differ by more than 5 points | 17 of 98 | 32 of 94 |
| PGS000340 (28 variants), counted and left out | 5.65 and 0.0 | 16.21 and 0.0 |

The largest differences are big: PGS003974 in A. Kulaga's genome is 95.4 counted and 13.1 left out. PLINK2 was run on the counted
way only, and only on the 16 models above; PGS003974 is not one of them.
