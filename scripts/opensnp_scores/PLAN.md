# openSNP: intelligence and education scores against what people report (fixed before any score was computed, 2026-12-27)

- People: every openSNP user with a numeric IQ (60 to 200) or a stated education, and a 23andMe or AncestryDNA file.
  One file a person: 23andMe before AncestryDNA, the largest first. A person with two different answers: the mean IQ,
  the highest education.
- Reading: the app's own chip path (`normalize_vcf`, lifted to GRCh38), scores by `module_prs.just_prs_scorer`.
- Main comparisons (Spearman rank correlation, two-sided): PGS004427 (fluid intelligence) with IQ; PGS003573 (years of
  education) with education; PGS004407 (standing height) with reported height, the positive control: height is well
  predicted, so if it does not show here, a null result for the others says nothing.
- Supporting: PGS003510 and PGS002135 (fluid intelligence); PGS002231 and PGS002685 (education); PGS002146 (height);
  each family against both outcomes.
- Adjusted: rank correlation within chip company and version, in people inferred European (confidence 0.8 or more);
  height within sex. Unadjusted given beside it.
- Known limits, before looking: IQs are self-reported, from different tests, nearly all above average (median about 138),
  so the range is cut and a true relation looks weaker; openSNP members are not a population sample; relatives may be in it.

## Change before any outcome was looked at (2026-12-27, after two test people)

just-prs gives no ancestry for a chip (too few of its panel's positions). In place of "inferred European", people are
grouped by a principal component analysis of the cohort itself on autosomal sites every person's chip lists; the main
cluster is people within 5 median absolute deviations of the median on the first four components, and the first four
components are covariates. The cluster is not named by a population. Pairs of close relatives or the same person under
two accounts (genotype agreement over 0.9 of shared sites is the same person) are reduced to one.
Height is read from the "Height" answer where it gives centimetres or feet and inches; worded answers are left out.
