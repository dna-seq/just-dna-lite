# Polygenic scores against what openSNP members report: IQ, education and height (2026-12-27)

Do the PGS Catalog's intelligence and education scores, computed by this app from a genotyping chip, rank people the way
their own answers do? Data: the [openSNP](https://opensnp.org/) dump of 2025-04-07 (CC0). The comparisons were fixed in
[a plan](../../scripts/opensnp_scores/PLAN.md) before any score was computed; the change made after two test people, before any
outcome was read, is written there.

## Result

Rank correlation (95% interval) between score and answer, within chip version and adjusted for ancestry components (and sex,
for height), in the main ancestry cluster. **Bold** is a comparison the plan named as a main one.

| score | IQ (n 93) | education (n 225) | height (n 147) |
|---|---|---|---|
| [PGS004427](https://www.pgscatalog.org/score/PGS004427/) Fluid intelligence, 1.06 M variants | **+0.34 (+0.14 to +0.51)** | +0.25 (+0.12 to +0.37) | +0.10 (-0.07 to +0.26) |
| [PGS003510](https://www.pgscatalog.org/score/PGS003510/) Fluid intelligence, 0.98 M | -0.01 (-0.21 to +0.20) | +0.15 (+0.02 to +0.28) | +0.04 (-0.13 to +0.20) |
| [PGS002135](https://www.pgscatalog.org/score/PGS002135/) Fluid intelligence, 0.90 M | +0.11 (-0.10 to +0.31) | +0.15 (+0.02 to +0.28) | +0.06 (-0.11 to +0.22) |
| [PGS003573](https://www.pgscatalog.org/score/PGS003573/) Years of education, 0.98 M | +0.05 (-0.16 to +0.26) | **+0.13 (-0.01 to +0.25)** | +0.09 (-0.07 to +0.25) |
| [PGS002231](https://www.pgscatalog.org/score/PGS002231/) Years of education, 0.95 M | +0.08 (-0.13 to +0.28) | +0.11 (-0.02 to +0.24) | +0.18 (+0.01 to +0.33) |
| [PGS002685](https://www.pgscatalog.org/score/PGS002685/) College education, 0.98 M | +0.14 (-0.07 to +0.34) | +0.06 (-0.07 to +0.19) | +0.25 (+0.09 to +0.40) |
| [PGS004407](https://www.pgscatalog.org/score/PGS004407/) Standing height, 1.06 M | -0.17 (-0.37 to +0.04) | +0.15 (+0.02 to +0.28) | **+0.37 (+0.21 to +0.50)** |
| [PGS002146](https://www.pgscatalog.org/score/PGS002146/) Standing height, 0.92 M | -0.16 (-0.36 to +0.05) | +0.03 (-0.10 to +0.16) | +0.35 (+0.20 to +0.49) |

- **Height, the control, works**: P = 0.000006. The app's reading of a chip and the scoring carry real signal.
- **IQ: one score follows it, two do not.** PGS004427 has P = 0.001 (0.003 after allowing for the three main comparisons;
  0.001 by shuffling the answers), with the same sign on each of the five chip versions with at least eight people. PGS003510 and
  PGS002135, scores for the same trait, show nothing that can be told from zero. Those two nearly repeat each other
  (correlation 0.87) and agree with PGS004427 only weakly (about 0.3), so they are closer to one dissenting result than to two.
  The difference between PGS004427 and PGS003510 is itself clear (95% interval 0.09 to 0.54). Why they differ is not established.
- **Education: weak and not settled by the main score** (P = 0.06). PGS004427, the intelligence score, follows education
  better (P = 0.0002); that comparison was a supporting one.

**What it means for one person: very little.** A rank correlation of 0.34 leaves almost 90% of the differences in reported IQ
unexplained, and no score here can state anybody's IQ.

## Who was counted

6,804 openSNP accounts; 394 with a numeric IQ or a stated education and a genotype file; 355 of them with a 23andMe or AncestryDNA
export; 332 read and scored. The other 23 had no file the app reads: exports on build 36, or text in another layout. One account was
dropped as the same person as another. 287 of the 332 are in the main cluster. The result for everyone is in the JSON and
agrees with the table, except that the main education score reaches P = 0.03 there.

## Limits, to be stated with any number from here

- The answers are self-reported, from different tests. The median reported IQ is 138 and few are under 110: people who know and
  post their IQ are not a population sample, and the cut range makes a true relation look weaker.
- The chips hold 38 to 39% of each score's variants. The app gives no percentile at that coverage, so this compares partial
  sums within one chip version; it says nothing about the percentiles the app shows for whole genomes.
- 24 correlations were computed. The three main ones were fixed beforehand; the rest are there to show how consistent the
  picture is, and a lone one at P = 0.03 among them means little.
- Education also depends on age and country, which are not adjusted for. A score for education or intelligence also picks up family
  circumstances, so a correlation here is not a measure of inborn ability.
- One small cohort; the IQ result needs another one before it is relied on.

## Running it again

With `OPENSNP_DUMP` the unpacked dump and `OPENSNP_RUN` a work folder: `python scripts/opensnp_scores/people.py`; `uv run python
scripts/opensnp_scores/score.py PART PARTS` (about 40 s a person on 4 cores); `uv run --script scripts/opensnp_scores/analyse.py`; `check.py`
beside it gives the agreement between scores and the shuffled test. Every correlation: `opensnp_scores_2026-12-27.json`.
