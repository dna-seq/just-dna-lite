# `european_population`: how it was built and measured

The model's place in the app, its gates and what its answer means are in [docs/ANCESTRY.md](../ANCESTRY.md). This
file keeps how the reference was prepared, why the model is what it is, and what was not done. Everything here
was measured in a research run on 2026-12-25 on public data; the decision to make it the default population model
for Europeans is D14 in `docs/DECISIONS.md`.

## What limits telling neighbours apart

Before the model, the run asked how well a person of the Ukrainian cohort can be told from a person of each
other group at all, from allele frequencies. Fst is the share of frequency variance that lies between two groups;
d' is the distance between the two groups' scores in units of their spread, measured on people left out of the
frequencies that score them (d' of 4 is an error of about 2 %).

| Ukrainian cohort (96) against | People | Fst | Measured d' at all pruned sites |
|---|---|---|---|
| North-western Europeans of the panel | 210 | 0.0026 | 10.6 |
| The panel's Russians (a northern sample) | 25 | 0.0020 | 6.4 |
| French of the panel | 27 | 0.0027 | 6.3 |
| Finns, Tuscans, Spaniards of the panel | 98, 111, 107 | 0.0057, 0.0051, 0.0046 | 9.2 to 10.0 |
| Romanians (arrays) | 10 | 0.0034 | 3.6 |
| Moldavians (arrays) | 10 | 0.0042 | 5.1 |
| Russians, not the panel's (arrays) | 51 | 0.0003 | 1.4 |
| Hungarians (arrays) | 20 | 0.0008 | 1.0 |
| Lithuanians (arrays) | 10 | 0.0024 | 2.4 |
| Belarusians, Czechs (arrays) | 10 each | 0.0002, 0.0004 | none |
| Ukrainians of another collection (arrays) | 21 | 0.00004 | none |

Two things follow. **Markers are not the limit**: 50,000 independent markers already separate groups at Fst
0.002 when the frequencies are known, and going from 50,000 to all pruned sites raised d' against north-western
Europeans only from 8.9 to 10.6. **The limit is the number of reference people and that people of one group are
not draws from one set of frequencies** (a person's score varies 2 to 25 times more than independent markers
would give, which is what the model's temperature absorbs). Belarusians, Czechs, most Russians and Hungarians
cannot be told from Ukrainians with the data that exists: for d' of 4 the same formula asks for about 240 Czech,
370 Russian and 1,100 Belarusian reference people, and there are 10, 51 and 10. No Polish reference exists here
beyond one genome. The cohort's frequencies are Ukrainian ones and not an artefact of its joint call: against 21
Ukrainians of another collection and technology the Fst is 0.00004.

## The reference genotypes

`pipelines ancestry build-european-model DATA_DIR` fits the model from a folder of genotype matrices.
`scripts/ancestry/european_reference/prepare.sh` makes that folder from the raw reference data with plink2 (about
an hour of 8 cores, 48 GB). The three files there are the research run's own scripts with its folders turned into
arguments. **In that form they have not been run again**; the registered model file was built from the folder the
research run left.

Inputs:

- the HGDP + 1000 Genomes panel as the PGS Catalog releases it (`pgsc_HGDP+1kGP_v1`, unpacked);
- the joint VCF of the 97 public Ukrainian genomes (GigaDB dataset 100835, CC0; Oleksyk et al. 2021);
- a table of the sites the AADR's 1240K genotyping arrays hold, on GRCh38 (`chrom`, `pos`, `ref`, `alt`). Pruning
  prefers these, so that array-genotyped people can be read at as many of the model's sites as possible (75,898
  of 185,292). Another table gives another pruned set and so another model.

```bash
bash scripts/ancestry/european_reference/prepare.sh PANEL_DIR COHORT_VCF ARRAY_SITES.parquet WORK_DIR [THREADS]
uv run pipelines ancestry build-european-model WORK_DIR
```

The steps, with the research run's counts:

1. The cohort's VCF to plink2 files: autosomes, biallelic single-base variants, FILTER pass, a genotype with a
   quality under 20 or a depth under 8 set unknown: 12,667,283 sites.
2. The panel's 667 unrelated Europeans: sites with a minor allele frequency of 5 % or more, read in 98 % of them.
3. `candidate_sites.py`: 5,880,673 such sites; 5,849,212 after the panel's Hardy-Weinberg test; 5,563,932 also
   in the cohort; 5,451,144 unknown in at most 10 % of it; less 35,108 with too few heterozygotes there
   (p < 0.01) and 308 with too many (p < 0.0001); 5,355,404 after six long stretches of linked or difficult sites
   are masked (the MHC, 8p23, 17q21 and three more).
4. Pruning in the panel's Europeans, array sites preferred: 462,590 sites at r2 under 0.5 and 185,309 at r2 under
   0.2. The model uses the second set.
5. `genotype_matrices.py`: both sets' genotypes at the 462,590 sites as `G_panel.npy` and `G_cohort.npy`, with
   `sites.parquet`, `panel.ids` and `cohort.ids`.

The builder (`ancestry/european_build.py`) then:

- keeps the cohort's people unrelated to the second degree: 96 of 97 (one first-degree pair), judged by KING's
  robust kinship on 30,000 of the pruned sites;
- drops the sites where the cohort's frequency lies more than 3.5 standard deviations from both the north-western
  Europeans' and the panel Russians' in the same direction, the pair's Fst counted in the deviation: 17 of
  185,309 (86 would be expected by chance if the two tests were one, so the earlier filters left no excess of
  such sites). **185,292 sites**;
- forms 11 classes: ten panel populations with at least 8 unrelated people (the Bergamo sample has fewer and is
  no class; CEU and GBR are one class, as the 1000 Genomes and HGDP Tuscans are) and the cohort;
- fits the temperature on scores that leave each person out (`european.fit_model`).

## The model

Per class and site, the probability of a genotype is the beta-binomial one for two alleles: with `c` alternate
alleles among `n` read in the class, and a prior worth `m` = 60 alleles at the mean frequency `p` of all classes,
`a = c + m p`, `b = n - c + m (1 - p)`, and the three genotypes have probabilities `b (b + 1)`, `2 a b` and
`a (a + 1)` over `(a + b)(a + b + 1)`. A genome's log-probabilities are added over the sites it is read at,
divided by the temperature and normalized over the classes.

- **The prior** pulls a small class toward the mean, more the fewer people it has. 60 was chosen among 20, 60
  and 200 by the log loss of five folds (0.58, 0.30, 0.35), on the same folds the accuracy is reported on.
- **The temperature** (158.5 for the final model; 150 to 158 in the folds) is the value on a fixed grid under
  which the left-out people's own classes are most probable.
- **Leaving a person out has to be exact.** The first run took each person out of their class's counts but not
  out of the prior mean. That leaks through every small class: one-out accuracy read 0.979 against 0.914 for
  folds, the temperature came out at 35 and every probability at 1.00. With the mean and every table rebuilt
  without the person: 0.920 against 0.918. `test_the_temperature_is_fitted_on_scores_that_leave_the_person_out_of_the_prior_mean_too`
  fences it.
- **A second variant was tried and is not offered**: the same model with 13 more classes of array-genotyped
  neighbours (10 to 51 people each) at the 75,898 shared sites. Its fold accuracy was 0.78, the Ukrainian
  cohort's probability for its own class never exceeded 0.95 and was a coin toss between 0.4 and 0.6, and all
  10 Belarusians were still called Ukrainian. Honest, and of no use as a label.

The registered file's arrays are those of the research run's chosen artefact, value for value: the sites, each
class's counts, the prior mean, the prior's 60 alleles, the temperature and the class names (checked on
2026-12-25 by building it again with the package's builder).

## Not done

- A temperature that scales with the sites read. The label held with 60 % of the sites removed; the number did
  not, hence the floor of 75 %.
- A linkage-based method (phasing the genome and painting it as a mosaic of reference haplotypes). On three
  chromosomes it gave about twice the d' of frequencies, but on people called and phased together, which is the
  within-batch figure that misled before; the test that matters, one genome called alone, was not run. It would
  raise the information per genome, not the number of reference people, which is the limit above.
- Exomes, chips and lifted files (refused, not measured); real people of mixed parentage, and reference people
  read from a variant-only file. Simulated children and the panel's Middle Eastern people were scored on
  2026-12-26 for the gate (docs/ANCESTRY.md, "The gate by the gnomAD mixture, measured for the European model"):
  the gate refuses all of the non-Europeans tried, and with them the model's own 15 Adygei reference people, one
  of 107 Spanish ones, all 16 Komi and 3 of 7 Greeks from Macedonia.
- The cohort's own array data; a nested choice of the prior; pruning and site choice inside the folds;
  relatives between the cohort and the panel.
- The reference-preparation scripts run again in their repository form.
