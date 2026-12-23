# RM23, panel track: a classifier over the installed reference panels

A prototype, measured on 2026-12-23. Nothing here is wired into the report. Scripts:
`scripts/ancestry/panel_classifier.py` (describe, validate, train, predict) and
`scripts/ancestry/extra_class.py` (a new population from a multi-sample VCF).

## What the panels hold

just-prs (`PRSCatalog.infer_sample_ancestry`) reads a sample at a panel's sites with just-vcf, projects it
onto the panel's PCA with shrinkage correction (OADP, vendored from FRAPOSA), reads **10** coordinates and
takes the vote of the 20 nearest reference people. The broad result pools both panels; `fine_population` is
the same vote over HGDP + 1000 Genomes population labels.

| Panel | People | Populations | Sites | Sites file | People's coordinates |
|---|---|---|---|---|---|
| `1000g` | 2,575 | 26 | 53,526 | 17.0 MB | 0.8 MB |
| `hgdp_1kg` | 3,330 | 73 | 51,802 | 16.7 MB | 1.0 MB |

The files keep, per site, the mean, deviation and 40 loadings, and per person 40 coordinates. **They keep no
genotypes.** Eight to ten people is the usual size of an HGDP population (26 of the 73 have at most 12; one,
BantuSouthAfrica, has a single person and is not scored). The 1000 Genomes pedigree joins no two members of
either panel by a parent-child line (checked); HGDP relatives are not marked in anything on this machine, and
cryptic relatives were not looked for.

## What was tried

Coordinates are whitened by the pooled within-population covariance. Then: a shared-covariance Gaussian per
population, multinomial logistic regression, a distance-weighted vote of the 20 nearest people, and today's
plain vote. The first two were run with equal priors and with the panel's shares as priors. One temperature
per model is fitted on inner held-out folds. Five folds, stratified by population.

Held-out people were scored two ways, because the files hold no genotypes:

- **Stored**: on their stored coordinates. Optimistic: those coordinates come from a PCA that saw the person.
- **Re-projected (simulated)**: the fold's PCA is rebuilt without the held-out people from the rank-40
  factors; each held-out person is rebuilt as their rank-40 part plus Gaussian noise carrying the squared norm
  the factors leave unexplained; sites are removed; the rest is projected as a user is. The genotypes are
  simulated. The noise is isotropic, real residuals are not, and some populations move as a block
  (YRI to ESN, KHV to CDX below), which a real projection may not do. Read it as a lower bound of unknown
  tightness.

## Results, HGDP + 1000 Genomes (73 labels, 3,329 people scored)

Top-1 / top-3 with Yoruba = YRI, Japanese = JPT, Tuscan = TSI, Dai = CDX read as one label each; ECE is the
expected calibration error of the leading probability.

| Coordinates | Method | Stored top-1 | Re-projected top-1 | top-3 | log loss | ECE | 60 % of sites missing, top-1 | chr1 missing, top-1 |
|---|---|---|---|---|---|---|---|---|
| 10 | plain vote (today) | 0.80 | 0.73 | 0.96 | 0.89 | 0.05 | 0.71 | 0.73 |
| 10 | Gaussian, panel priors | 0.80 | 0.68 | 0.95 | 0.84 | 0.03 | 0.67 | 0.68 |
| 20 | plain vote | 0.81 | 0.74 | 0.95 | 0.84 | 0.05 | 0.73 | 0.74 |
| 20 | **Gaussian, panel priors** | 0.82 | 0.74 | 0.97 | 0.70 | **0.016** | 0.73 | 0.74 |
| 20 | logistic, panel priors | 0.84 | 0.73 | 0.97 | 0.75 | 0.04 | 0.71 | 0.72 |
| 20 | weighted vote | 0.84 | 0.76 | 0.97 | 0.86 | 0.07 | 0.75 | 0.75 |
| 30 | Gaussian, panel priors | 0.87 | 0.76 | 0.97 | 0.60 | 0.07 | 0.76 | 0.76 |
| 30 | weighted vote | 0.88 | 0.78 | 0.98 | 0.93 | 0.13 | 0.77 | 0.78 |

- On stored coordinates the weighted vote is the best calibrated (ECE 0.02 to 0.03) and the parametric models
  are under-confident (ECE 0.10 to 0.14). Re-projected, it is the reverse. Which holds for real users is not
  settled by this data.
- 20 coordinates beat 10 on every measure; 30 gains accuracy and loses calibration.
- The broad group, summed from the fine probabilities, is right for 99.3 % (20 coordinates, Gaussian), at every
  level of missing sites tried.
- **Missing sites**: with the PCA recomputed on the kept sites (just-vcf's `project_restricted`, which its
  jackknife already uses) top-1 moves by one to two points at 30 % and 60 % missing and without chromosome 1
  or 6. With missing sites set to the panel mean, which is what `project_samples` does for a sample today,
  top-1 at 60 % missing falls to 0.14 (10 coordinates; 1000 Genomes: 0.27 to 0.48). Simulated.
- Reliability of the chosen model (20 coordinates, Gaussian, re-projected): of people given 0.5 to 0.6, 55 %
  were right; 0.7 to 0.8, 72 %; 0.9 to 1.0 (1,172 people), 96 %.

1000 Genomes alone (26 labels), 20 coordinates, Gaussian: stored 0.89, re-projected 0.83, top-3 0.99.

### Which populations separate

Re-projected, 20 coordinates, Gaussian with panel priors (stored top-1 in brackets where it differs much).

- **Separate (top-1 at least 0.9)**: FIN, Russian, Basque, Sardinian, Orcadian, Adygei, IBS, TSI; JPT and
  Japanese, CDX, Yakut, Lahu; LWK, ESN, GWD, Mandenka, BantuKenya; PEL, Maya, Pima, Surui, Karitiana,
  Colombian; BEB, Kalash, Burusho, Hazara; Mozabite, Palestinian.
- **Partly (0.5 to 0.9)**: GBR 0.81 and CEU 0.52, each called the other; CHB and CHS 0.81, each other; CLM,
  PUR, MXL 0.80 to 0.83, each other and IBS; ACB 0.53 and ASW 0.55, each other and YRI; MSL 0.82 (GWD);
  STU 0.80, PJL 0.58, GIH 0.70; Druze 0.88, Bedouin 0.56 (Palestinian); Italian 0.73 and Tuscan 0.62.
- **Not separable here**: ITU 0.32 (STU); Balochi 0.00, Makrani 0.20, Pathan 0.19, Sindhi 0.50 (Brahui and
  each other); French 0.41 (Orcadian, Basque); HGDP Han 0.02 (She, Naxi, Yi), and the small East Asian
  groups Tujia, Miao, Daur, Hezhen, Xibo, Mongola, Tu, Naxi, Yi, Uygur (0.00 to 0.44, 8 to 10 people each).
- **Disagreement between the two scorings**: YRI 0.19 re-projected against 0.85 stored (called ESN), KHV 0.12
  against 0.94 (CDX). The true figure lies between and needs genotypes.

Top-3 is 1.00 for most of the "partly" groups: the distribution is usually spread over the right neighbours.
The full table for every population is in the `validate` output (`per_population`).

## The model file

Whitening, weights or centroids, temperature and labels, 32-bit, compressed: **16 kB** (Gaussian or logistic,
20 coordinates, 73 labels); **259 kB** for the weighted vote, which keeps every person's coordinates. Either
needs the panel's sites file and people's coordinates for the projection, which a user already downloads
(17.7 MB for `hgdp_1kg`; astra measured 32-bit storage at about half). Far below 0.5 GB.

## The two public genomes

`hgdp_1kg`, 20 coordinates, sites read as just-prs reads them (about 51,300 of 51,802 used, half of them
absent from the file and read as reference). One prediction takes about five seconds.

| Sample | Model | All sites | 60 % of sites removed |
|---|---|---|---|
| antonkulaga | Gaussian | CEU 0.57, GBR 0.42 | CEU 0.54, GBR 0.45 |
| antonkulaga | weighted vote | CEU 0.96, GBR 0.01 | CEU 0.88, GBR 0.07 |
| SIMHIFQTILQ | Gaussian | TSI 0.43, IBS 0.23, CEU 0.15, GBR 0.12, PUR 0.04, French 0.02 | TSI 0.29, CEU 0.29, GBR 0.22, IBS 0.16 |
| SIMHIFQTILQ | weighted vote | TSI 0.83, CEU 0.08, IBS 0.03 | CEU 0.60, TSI 0.18, GBR 0.07 |

Removing chromosome 1 or 6, or 30 % of sites, leaves the first sample unchanged and the second with the same
leader. Both lie further from their nearest population centre (6.4 and 6.8 in whitened units) than the median
panel member lies from their own (3.4; 95th percentile 7.2): neither person's population is in the panel, and
the distribution says which panel groups are nearest, not where the person is from. It is not an admixture
estimate. just-prs today says CEU (0.75) and IBS (0.90) for the two.

## A Ukrainian class (GigaDB 100835, 97 genomes, CC0)

The joint-called VCF (GRCh38) was cut to the panel's positions and each person projected like a user: 49,073
of 51,802 positions listed, 3,047 of those not usable (filter, alleles), 2,729 not listed and read as
reference for everyone, 7.5 % of cells unknown.

- **Without their class** the 97 are called CEU (95 at 20 coordinates; mean distribution CEU 0.54, GBR 0.39,
  Orcadian 0.04, Russian 0.01). Not Russian.
- **With their class** (their projected coordinates as one more label; five folds; 20 coordinates): 96 of 97
  held-out Ukrainians are called Ukrainian by every method; 91 to 93 with 60 % of their real sites removed,
  95 to 96 without chromosome 1 or 6. Mean own probability 0.67 (Gaussian) and 0.97 (weighted vote). Of the
  panel, 3 or 4 people are then called Ukrainian (FIN, CEU, French, Orcadian), and the panel's own top-1 is
  unchanged (0.823 to 0.820). With 10 coordinates only 75 to 83 are, and 16 to 20 panel people (CEU, GBR) are
  called Ukrainian: the separation sits in coordinates 11 to 20.
- The first public genome, a different sequencer and caller, moves to Ukrainian 0.62 (Gaussian) or 0.99
  (weighted vote) and nearer a centre (4.8). The second gets 0.06 or 0.01.

**Not shown**: that the class is ancestry and not the cohort's sequencing and joint calling. One platform, one
pipeline, one class; positions absent from the joint file are assumed reference; relatives among the 97 are
not marked. One independent genome landing there is weak evidence for ancestry. A second Ukrainian cohort from
another platform, or neighbouring cohorts (Polish, Romanian, Belarusian) processed the same way, would test it.

How a class is added: `extra_class.py dosages` on the VCF cut to the panel's positions, then `evaluate`,
which projects the cohort, validates and writes the model file. The PCA is not rebuilt, so the cohort does not
shape the axes; rebuilding the panel with it (just-vcf's builder) would likely separate it better.

## Not done, and why

- **Validation on real held-out genotypes of panel people.** The panel files have none and nothing was
  downloaded for this. It is the test that decides between the stored and the simulated figures, and between
  the vote and the Gaussian. It needs the 1000 Genomes and HGDP genotypes at the 51,802 sites.
- Related people beyond 1000 Genomes parent-child lines.
- Romanians or any second new population; a class for "none of these".
- A panel with more than 40 stored components, or sites chosen to separate neighbours.
- Wiring into `sample_ancestry.py`; the licences of derived files.

## Reproduce

```bash
uv run python scripts/ancestry/panel_classifier.py describe
uv run python scripts/ancestry/panel_classifier.py validate --out OUT --pedigree 1KG_PEDIGREE.txt
uv run python scripts/ancestry/panel_classifier.py train --out OUT/model.npz --dim 20 --method gaussian_prior
uv run python scripts/ancestry/panel_classifier.py predict SAMPLE/user_vcf_normalized.parquet --model OUT/model.npz
cd scripts/ancestry
uv run python extra_class.py dosages COHORT_AT_PANEL_SITES.vcf --out OUT/cohort.npz
uv run python extra_class.py evaluate OUT/cohort.npz --out OUT --label Ukrainian --method gaussian_prior
```

`validate` with re-projection takes 10 to 25 minutes per panel and number of coordinates on 8 cores.
