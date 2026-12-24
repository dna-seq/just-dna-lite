# Ancestry as a mixture of ancient source populations (RM23, the ancient-DNA track)

Roadmap item RM23 has a third track beside the gnomAD mixture and the reference-panel classifier: for a
present-day genome of European ancestry, given as an unphased GRCh38 VCF, how much of it resembles each of
the three classic source populations of Europe (Western hunter-gatherers, early farmers, Steppe
pastoralists). This note describes a prototype built and measured on 2026-12-24. Every number says whether it
was measured or assumed.

**Since then** (the same day) the `moment` estimator, the range check and the panel's build are in the
application as the `ancient_mixture` model (`just_dna_pipelines.ancestry.ancient`, `ancient_panel`; what it
serves: [docs/ANCESTRY.md](../ANCESTRY.md)). Everything below is the prototype's measurement and is left as it
was written. Three things differ in the model: it never runs the `ml` estimator; it gives no answer at all
where this note says "only the truncated `ml` runs"; and it leaves out the sites a file lists inside the
hard-region mask, as it leaves out the absent ones there, which moved the two public genomes' shares by 0.0003
at most (Anton 0.159 / 0.400 / 0.441, distance 0.021; Livia 0.084 / 0.499 / 0.418, distance 0.012). The panel
rebuilt by `pipelines ancestry build-ancient-panel` is the prototype's file byte for byte.

In short: the estimate is stable, runs in seconds from a 1.4 MB table, orders present-day Europeans the way
the literature does, and gives the two public genomes the same answer as array-genotyped people of their
countries. Its absolute shares differ from the published ones by 5 to 8 points on average and up to 20 for
single populations, and the check for "this model does not apply to you" catches people from outside West
Eurasia but not people of mixed or West Asian ancestry. See "Verdict".

## Data

The Allen Ancient DNA Resource, release v62.0 (16 September 2024), in the Poseidon community archive's
packaging: five packages, 21,945 records, PLINK genotypes at the 1240K marker set (1,233,013 markers) or, for
one package of present-day people, at the Human Origins subset.

- Mallick S, Micco A, Mah M, Ringbauer H, Lazaridis I, Olalde I, Patterson N, Reich D (2024). The Allen
  Ancient DNA Resource (AADR) a curated compendium of ancient human genomes. *Scientific Data* 11, 182.
  doi:10.1038/s41597-024-03031-7.
- Mallick S, Reich D. The Allen Ancient DNA Resource (AADR): A curated compendium of ancient human genomes,
  v62.0 data release. Harvard Dataverse, doi:10.7910/DVN/FFIDCW.

**Licence, as found.** The DataCite record of the Dataverse DOI states the rights as Creative Commons Zero
v1.0 Universal. The Dataverse page itself could not be fetched (access denied to automated clients), so any
further terms written on it were not read. The paper asks for two citations (the paper, and the Dataverse
record with the version used) and says that citing the AADR "is not a substitute for citing the original
publications that produced data"; each Poseidon package says it "must be cited according to AADR
specifications" and ships a `.bib` of those publications. The Poseidon archive's repository states no licence
of its own. A table of allele counts derived from 366 people would have to carry the citations of the papers
that published them; that list was not compiled here.

## The coordinate build, and the lift to GRCh38

The `.bim` does not name its assembly. **It is GRCh37** (measured): of 400 autosomal rsIDs drawn at random
(seed 20261224) and looked up at Ensembl's REST service, the `.bim` position equals Ensembl's GRCh37 position
for 400 and its GRCh38 position for 2.

`scripts/ancestry/aadr_sites.py lift` carries the markers to GRCh38 with the repository's own chain
(Ensembl's GRCh37 to GRCh38, the file `pipelines prepare-liftover` fetches) through `pyliftover`, and states
each marker's alleles as `ref` and `alt` by reading the GRCh38 reference base at the new position. Nothing is
assumed about which `.bim` column is the reference allele. Measured:

| step | markers |
|---|---|
| in the `.bim` | 1,233,013 |
| autosomal | 1,150,639 |
| dropped: does not lift to one place | 1,271 |
| dropped: lifts to the other strand | 444 |
| dropped: A/T or C/G alleles (strand-ambiguous) | 14,992 |
| dropped: neither allele is the GRCh38 reference base | 1 |
| **kept** | **1,133,931** |
| of them transversions | 213,237 |

Of the 400 sampled rsIDs 395 are kept, and the lifted position equals Ensembl's GRCh38 position for all 395.
Orientation was checked a second way: the alternate-allele frequency of 25 CEU, YRI, CHB and FIN people read
through this table correlates 0.968 to 0.982 with gnomAD v4.1's frequency for the matching group at the
43,836 sites shared with the gnomAD prototype's marker table (and -0.97 if flipped), with a mean difference
under 0.002.

## Source populations

`scripts/ancestry/ancient_sources.json` holds the filters; `aadr_frequencies.py sources` applies them. A
record is taken when its `Group_Name` matches the source's pattern as a whole, its median date lies in the
source's window, the AADR's own assessment is PASS, MERGE_PASS or PROVISIONAL_PASS, and at least 100,000
autosomal 1240K markers are covered. The patterns end at the data-type tag, so every group the AADR marks as
an outlier (`_o`), contaminated, low coverage, a duplicate or a named relative is left out. Where the AADR
holds several records of one person (its master id: Loschbour is `I0001.AG`, `Loschbour.DG` and
`Loschbour_snpAD.DG`), the one covering most markers is kept. The first pass keyed people on the record id
and counted 13 people twice; the numbers below are from the corrected run.

| source | people | pseudo-haploid | median markers covered (of 1.15 M) | dates, BCE | groups |
|---|---|---|---|---|---|
| `whg` Western hunter-gatherers | 84 | 83 | 814,187 | 8885 to 4762 | Mesolithic of Luxembourg, Germany, France, Spain, Belgium, Doggerland, England, Sicily, and the Iron Gates (Serbia, Romania) |
| `farmer` early farmers | 230 | 228 | 705,111 | 6366 to 4922 | Barcin and Menteşe (north-west Anatolia, 24 people); LBK of Austria, Germany, Slovakia, Hungary; Starčevo and Körös |
| `steppe` Steppe pastoralists | 52 | 52 | 634,842 | 3155 to 2350 | Yamnaya (Samara, Caucasus, Kalmykia, Remontnoye, Ishkinovka, Ukraine, Kazakhstan), Afanasievo, Poltavka |
| `iran_chg` (fourth, tried only) | 13 | 13 | 809,757 | 11332 to 7264 | Ganj Dareh, Tepe Abdul Hosein, Wezmeh; Kotias, Satsurblia |

All measured. Sequencing depth is not in the janno table; "markers covered" is the nearest thing to a
coverage figure it has. Two narrower sets were run as checks: `whg_west` (44 people, without the Iron Gates)
and `farmer_anatolia` (24 people, Anatolia only).

**Pseudo-haploid genotypes.** For most ancient people one read was drawn per site and written as a
homozygote. Such a person is counted as one allele per site, not two. Which people are pseudo-haploid was
read from the genotypes (no heterozygous site at all among up to 1.1 M) and agrees with the janno's
`Genotype_Ploidy` for all 366; the three diploid ones are Loschbour, Stuttgart and one Hungarian LBK genome.

## Markers

A site is used when it is a transversion and every source has at least 20 alleles counted. Measured:
**166,087 sites** (897,869 with transitions; 200,217 transversions at a floor of 10 alleles, 19,347 at 40).
Median alleles per source on the panel: `whg` 62, `farmer` 150, `steppe` 33. So a Steppe frequency rests on
about 33 alleles, and that drives everything below.

Transversions only is the usual guard against ancient-DNA damage, which imitates C>T and G>A. With and
without it the results are the same to the second decimal (leave-out, present-day groups and both genomes,
below), which says damage is not what limits this model; the transversion panel is kept because it is five
times smaller and no worse.

## Two estimators

**`ml`: the gnomAD prototype's estimator, unchanged.** `scripts/ancestry/admixture_estimate.py` is the file
from that prototype's branch; `ancient_mixture.py` calls its `fit_admixture`, `estimate_from_frame` and
`read_sample` (the restore and truncated readings of a variant-only file). It takes the source frequencies as
exact. Here they are not, and it is biased: a frequency resting on 33 alleles is noisy, the noise makes a
source look less like its own people than it is, and the thinnest source loses most. Measured below: a person
who is wholly Steppe comes back as 72 to 81 % Steppe.

**`moment`: least squares with the sampling noise subtracted.** It minimises
`sum_s (y_s - sum_k q_k f_ks)^2 - sum_k q_k^2 v_ks` over the simplex, where `y` is the person's
alternate-allele share at a site, `f_ks = x_ks / n_ks` the source's observed frequency and
`v_ks = f_ks (1 - f_ks) / (n_ks - 1)` the unbiased estimate of its sampling variance. This is the correction
the f-statistics of ADMIXTOOLS make (Patterson et al. 2012). The three-source problem is solved exactly (every
subset of sources is tried). Intervals are a block bootstrap over 5 Mb stretches, 200 draws.

The shares reported to a person are `moment`'s. `ml` is shown beside it everywhere because it was the brief's
estimator and because the gap between the two is itself a finding. `moment` needs a genotype at every site, so
on a file whose absences cannot be read (an exome, a gVCF, a lifted file) only the truncated `ml` runs, with
its bias.

**Distance from the model.** For a diploid person
`sum_s [(y_s - p_s)^2 - h_s / 4 - sum_k q_k^2 v_ks] / sum_s p_s (1 - p_s)`, with `p` the fitted mixture's
frequency and `h` the heterozygous indicator, estimates the squared frequency difference between the person's
own population and the fitted mixture, over heterozygosity (an F2 distance in F_ST-like units). It is near
zero for an exact mixture of the sources and grows with ancestry the sources lack. The verdict is `outside`
above 0.06, `edge` when the fit is close but a source is at zero (its share, or the lower end of its
interval, under 0.01), else `inside`.

## Validation

### (a) Simulation: a lower bound

People are drawn from the panel's observed frequencies taken as the truth; the estimators get counts drawn
again with each source's real number of alleles, so they face real sampling noise. Sites are independent and
the person is an exact mixture, so real errors are larger. 10 people per mixture, 3 % of sites uncovered, seed
20261224. Measured; errors in share units (0.01 is one point).

| mixture | `moment` bias (whg, farmer, steppe) | `moment` largest error | `ml` bias (whg, farmer, steppe) | `ml` largest error |
|---|---|---|---|---|
| 100 whg | -0.003, 0.002, 0.001 | 0.007 | -0.058, 0.034, 0.024 | 0.064 |
| 100 farmer | 0.002, -0.003, 0.002 | 0.015 | 0.022, -0.047, 0.025 | 0.055 |
| 100 steppe | 0.001, 0.002, -0.003 | 0.010 | 0.063, 0.123, -0.186 | 0.194 |
| 15 / 45 / 40 | 0.002, 0.001, -0.003 | 0.014 | 0.024, 0.033, -0.057 | 0.062 |
| 5 / 80 / 15 | 0.000, 0.001, -0.001 | 0.012 | 0.021, -0.017, -0.003 | 0.028 |
| 20 / 30 / 50 | -0.001, 0.003, -0.002 | 0.016 | 0.021, 0.058, -0.079 | 0.086 |
| 34 / 33 / 33 | 0.001, -0.003, 0.002 | 0.018 | 0.003, 0.037, -0.040 | 0.047 |

`ml` given the true frequencies is unbiased (largest error 0.013), so its bias is the frequency noise and
nothing else. The truncated `ml` (carrier sites only) has the same bias and slightly larger errors (largest
0.214 for 100 steppe, 0.053 to 0.091 for the mixtures).

### (b) Leave-out: each source person against sources that no longer hold them

Each of the 366 source people is taken out of their source's counts and fitted. Measured, share given to the
person's own source:

| source | people | `moment` mean | `moment` lowest | `moment` under 0.90 | `ml` mean | `ml` lowest |
|---|---|---|---|---|---|---|
| steppe | 52 | 0.978 | 0.742 | 1 | 0.723 | 0.564 |
| farmer | 230 | 0.986 | 0.879 | 1 | 0.939 | 0.850 |
| whg | 84 | 0.949 | 0.840 | 19 | 0.906 | 0.795 |

Without leaving the person out the same run gives 0.994 to 1.000 (`moment`) and 0.989 to 0.997 (`ml`): that
is how much not holding out flatters.

- The `whg` source is not one population (measured): the 35 people of western and central Europe come back
  as 1.000 `whg` (lowest 0.990); the 40 of the Iron Gates as 0.907 with 0.075 Steppe; the 9 of Spain as 0.938
  with 0.042 farmer. The Iron Gates people are known to carry eastern hunter-gatherer ancestry, which this
  model can only express as Steppe. Dropping them (`whg_west`) does not make the remaining source cleaner on
  this test (mean 0.956, 11 of 44 under 0.90) and fits present-day people no better, so they stay.
- The one Steppe person at 0.742 is a Yamnaya individual from Ozera, Ukraine (26 % farmer).
- With transitions: 0.978, 0.989, 0.949. No gain.
- Pulling the `ml` frequencies towards the sources' mean with 30 prior alleles lifts its leave-out to 0.969,
  1.000, 1.000, but that is a correction tuned to pure people; it was not carried further.
- With `iran_chg` as a fourth source: its 13 people come back at 0.932 on average (lowest 0.679), and Steppe
  falls to 0.960 (lowest 0.595), because Yamnaya ancestry is itself partly Caucasus-related.

### (c) Present-day populations against the literature

Up to 25 people per group from the Human Origins package (array genotypes, 92,000 of the panel's sites) and
from the 1240K package (whole genomes read at the panel's sites, 160,000 to 167,000 sites). Published values
for comparison: Haak et al. 2015 (*Nature* 522:207), Figure 3, which models present-day Europeans as WHG,
Early Neolithic and Yamnaya; **the paper gives no table, so the values were measured from the figure's vector
bars** (precision about 0.003; the Corded Ware bar measures 0.041 / 0.170 / 0.787 against the text's 4, 17,
79 %). And Lazaridis et al. 2014 (*Nature* 513:409), SI Table S14.10, read as text; its third source is
Ancient North Eurasians, not Steppe, so only its farmer (EEF) share is comparable.

Measured, `moment`, mean over the group's people:

| population | n | WHG ours / Haak | farmer ours / Haak | Steppe ours / Haak | farmer, Lazaridis EEF |
|---|---|---|---|---|---|
| Norwegian | 11 | 0.161 / 0.164 | 0.389 / 0.296 | 0.450 / 0.539 | 0.417 |
| Lithuanian | 10 | 0.207 / 0.301 | 0.315 / 0.174 | 0.478 / 0.524 | 0.352 |
| Estonian | 10 | 0.193 / 0.370 | 0.312 / 0.117 | 0.494 / 0.512 | 0.323 |
| Icelandic | 12 | 0.164 / 0.196 | 0.370 / 0.311 | 0.466 / 0.492 | 0.409 |
| Scottish | 4 | 0.153 / 0.228 | 0.377 / 0.281 | 0.469 / 0.490 | 0.408 |
| Czech | 10 | 0.146 / 0.161 | 0.410 / 0.350 | 0.444 / 0.488 | 0.489 |
| Belarusian | 10 | 0.177 / 0.279 | 0.360 / 0.250 | 0.463 / 0.470 | 0.426 |
| Hungarian | 20 | 0.132 / 0.164 | 0.440 / 0.391 | 0.427 / 0.444 | 0.548 |
| Ukrainian | 13 | 0.166 / 0.279 | 0.376 / 0.285 | 0.459 / 0.435 | 0.463 |
| English | 10 | 0.144 / 0.142 | 0.425 / 0.443 | 0.431 / 0.413 | 0.503 |
| Orcadian | 13 | 0.153 / 0.252 | 0.395 / 0.337 | 0.452 / 0.409 | 0.465 |
| Croatian | 10 | 0.116 / 0.178 | 0.478 / 0.448 | 0.407 / 0.373 | 0.564 |
| French | 25 | 0.134 / 0.122 | 0.496 / 0.506 | 0.370 / 0.371 | 0.563 |
| Spanish_North | 5 | 0.157 / 0.100 | 0.535 / 0.590 | 0.308 / 0.309 | 0.612 |
| Bulgarian | 10 | 0.069 / 0.146 | 0.529 / 0.548 | 0.402 / 0.305 | 0.718 |
| Basque | 25 | 0.163 / 0.191 | 0.551 / 0.539 | 0.286 / 0.269 | 0.569 |
| Italian_North (Haak: Bergamo) | 25 | 0.082 / 0.127 | 0.588 / 0.631 | 0.330 / 0.240 | 0.721 |
| Spanish | 25 | 0.125 / 0.000 | 0.563 / 0.767 | 0.312 / 0.231 | 0.759 |
| Greek | 20 | 0.045 / 0.141 | 0.594 / 0.662 | 0.361 / 0.196 | 0.791 |
| Albanian | 6 | 0.054 / 0.173 | 0.582 / 0.650 | 0.364 / 0.176 | 0.781 |
| Sardinian | 25 | 0.094 / 0.074 | 0.771 / 0.876 | 0.135 / 0.050 | 0.818 |

Across the 21 populations (measured):

| share | correlation with Haak | rank correlation | mean difference | mean absolute | largest |
|---|---|---|---|---|---|
| farmer | 0.970 | 0.977 | +0.019 | 0.075 | 0.204 |
| Steppe | 0.895 | 0.881 | +0.027 | 0.053 | 0.188 |
| WHG | 0.579 | 0.696 | -0.045 | 0.066 | 0.177 |

Farmer against Lazaridis' EEF: correlation 0.938, rank 0.973, ours lower by 0.088 on average.

What this shows:

- **The ordering is right for farmer and Steppe.** Sardinians are the most farmer and least Steppe, the
  Baltic and northern groups the most Steppe and hunter-gatherer, Basques and Spaniards low in Steppe.
- **The scale is compressed.** Our Steppe shares for Europeans run from 0.135 to 0.526, Haak's from 0.050 to
  0.539; southern groups get too much Steppe (Greek +0.165, Albanian +0.188, Sardinian +0.085) and the Baltic
  groups too much farmer and too little hunter-gatherer (Estonian 0.193 WHG against 0.370).
- **The hunter-gatherer share is the weak one**: rank correlation 0.70.
- Neither narrowing the sources (`whg_west`; Anatolia-only farmers) nor adding transitions changes this
  (farmer rank correlation 0.978 to 0.979, Steppe 0.879 to 0.891, WHG 0.62 to 0.67). The fourth source moves
  Steppe closer to Haak (correlation 0.959, mean absolute difference 0.042) by taking 0.02 to 0.18 from every
  European group, and is not what Haak modelled.
- Why the scale differs was not established. Haak's method (differences of f4 statistics against 15 outgroup
  populations) is built to ignore drift since the mixture; ours compares raw frequencies and is not. The
  sources also differ (Haak: Loschbour, LBK, Yamnaya from Samara; ours pool more groups).
- `ml` has the same ordering (farmer 0.978, Steppe 0.894, WHG 0.753) and a shifted scale: Steppe 0.052 lower,
  farmer 0.064 higher than Haak on average.
- Russians, Finns and Mordovians get plain three-way shares here (Russian 0.170 / 0.312 / 0.518). Both papers
  say these populations do not fit a three-way model and need a Siberian-related source. Our distance does not
  flag them (0.014 to 0.022). Their numbers should not be read as correct.

The same groups in both packages agree: Sardinian 0.094 / 0.771 / 0.135 on the array and 0.097 / 0.766 / 0.137
from whole genomes; Basque 0.163 / 0.551 / 0.286 and 0.157 / 0.552 / 0.292; Russian 0.170 / 0.312 / 0.518 and
0.169 / 0.310 / 0.521; French 0.134 / 0.496 / 0.370 and 0.128 / 0.481 / 0.391. The spread between people of
one group is 0.01 to 0.03 per share (0.05 for French).

### (d) What a variant-only whole-genome file changes

The present-day people above are genotyped at every panel site; a user's VCF lists only sites where the
person carries a non-reference allele, and the rest is restored or missing. 50 whole-genome people (10 each of
CEU, Sardinian, Russian, Basque, French) were refitted as such a file would show them. Measured, change from
the fit on every genotype:

| reading | `moment` mean change (whg, farmer, steppe) | `moment` largest | `ml` largest | mean distance from model |
|---|---|---|---|---|
| every genotype | 0 | 0 | 0 | 0.016 |
| 3 % of sites missing and known to be | 0.000, 0.000, 0.000 | 0.003 | 0.002 | 0.016 |
| carrier sites only (truncated `ml`) | | | 0.038 | not stated |
| 1 % of carrier sites wrongly read as reference | -0.001, -0.001, 0.002 | 0.006 | 0.007 | 0.028 |
| 3 % wrongly read as reference | -0.002, -0.002, 0.004 | 0.017 | 0.018 | 0.054 |
| 10 % wrongly read as reference | -0.007, -0.008, 0.016 | 0.044 | 0.051 | 0.142 |

Missing sites cost nothing. What costs is restoration reading a carrier site as reference (a site the file did
not cover that passes the gates): the shares move little, towards Steppe, but **the distance from the model
rises fast**, so a file with 3 % of such errors would sit at the `outside` limit for no ancestral reason. How
often restoration errs on a real file was not measured here. The two public genomes argue it is rare on those
files: their distances (0.020 and 0.011) are in the range of array-genotyped Europeans.

Not covered by this test: genotype error of the caller, and whether a WGS caller and the AADR's pulldown call
the same site alike. The comparison of the two public genomes with their countries' groups, below, is the only
evidence on that.

### The out-of-range check

Distance from the model, per person, measured on 1,690 present-day people (912 whole genomes, 778 array):

| people | n | median (or the groups' means) | 95th percentile | largest | `outside` at 0.06 |
|---|---|---|---|---|---|
| European groups, array | 432 | 0.015 | 0.035 | 0.063 | 1 |
| European groups, whole genomes | 254 | 0.015 | 0.032 | 0.054 | 0 |
| East Asian, Siberian, Kalmyk, African, African American, Papuan, Karitiana, Peruvian groups | 563 | 0.16 to 0.52 by group | | lowest person 0.071 | all |
| South Asian (PJL, GIH, BEB, ITU, STU, Punjabi) | 133 | 0.065 to 0.104 by group | | | 117 |
| Bedouin B | 38 | 0.095 | | | 31 |
| Druze, Iranian, Turkish, Cypriot | 108 | 0.029 to 0.049 by group | | | 24 |
| Armenian, Georgian, Adygei | 71 | 0.019 to 0.025 by group | | | 0 |
| Puerto Rican, Colombian, Mexican (1000 Genomes) | 75 | 0.025, 0.049, 0.065 | | | 0, 7, 13 of 25 each |

The limit of 0.06 was set on these same people (just above the largest whole-genome European), so the first
two rows are not a held-out test of it.

- **People from outside West Eurasia are refused**: every Han, Japanese, Yakut, Nganasan, Yoruba, Mbuti,
  Papuan, Karitiana, Peruvian and African American person, and nearly all South Asians. Without the check they would be
  told, for example, "5 % hunter-gatherer, 46 % farmer, 50 % Steppe" (Yoruba) or "7 / 26 / 67" (Han).
- **People of the Caucasus and the Near East are not refused by distance.** They are caught by the second
  rule: their hunter-gatherer share is zero (Armenian 10 of 10, Georgian 23 of 23, Adygei 37 of 38, Druze,
  Iranian, Cypriot all) and the verdict is `edge`. That rule also marks 7 of 432 Europeans (3 southern
  Italians, 2 Greeks, 2 Ashkenazi).
- **People of mixed ancestry pass.** All 25 Puerto Ricans, 18 of 25 Colombians and 12 of 25 Mexicans are
  `inside`, with shares that mean nothing for the African and Native American parts of their genomes. Chuvash
  (16 of 16) and Mordovians pass too. The distance is an average over the genome and a minority ancestry
  moves it little. **This check is necessary and not sufficient.**

## The two public genomes

Both are whole-genome, variant-only files, read from `user_vcf_normalized.parquet` with the repository's
restoration (`--absent restore`). Measured on 2026-12-24, 200 bootstrap draws of 5 Mb blocks; share with its
95 % bootstrap interval.

**Anton Kulaga (Ukrainian by self-report)**: of 166,087 sites 69,077 called, 94,366 restored as reference,
2,615 absent and not restorable (1.6 %), 29 unreadable.

| source | `moment` (reported) | `ml`, restore | `ml`, truncated (69,077 sites) |
|---|---|---|---|
| Western hunter-gatherers | 0.159 (0.135 to 0.180) | 0.194 (0.177 to 0.213) | 0.203 (0.177 to 0.234) |
| early farmers | 0.400 (0.369 to 0.429) | 0.456 (0.433 to 0.473) | 0.459 (0.430 to 0.491) |
| Steppe pastoralists | 0.440 (0.401 to 0.473) | 0.350 (0.327 to 0.372) | 0.339 (0.304 to 0.372) |

Distance from the model 0.020; verdict `inside`.

**Livia Zaharia (Romanian)**: 70,175 called, 94,265 restored, 1,614 absent (1.0 %), 33 unreadable.

| source | `moment` (reported) | `ml`, restore | `ml`, truncated (70,175 sites) |
|---|---|---|---|
| Western hunter-gatherers | 0.084 (0.061 to 0.105) | 0.127 (0.109 to 0.143) | 0.122 (0.095 to 0.148) |
| early farmers | 0.499 (0.468 to 0.524) | 0.549 (0.529 to 0.571) | 0.538 (0.510 to 0.580) |
| Steppe pastoralists | 0.417 (0.381 to 0.454) | 0.325 (0.302 to 0.347) | 0.340 (0.312 to 0.366) |

Distance from the model 0.011; verdict `inside`.

How to read these:

- **They match array-genotyped people of the same countries.** The 13 Ukrainians of the Human Origins package
  average 0.166 / 0.376 / 0.459 (spread between people 0.016 / 0.025 / 0.024) and the 10 Romanians
  0.089 / 0.513 / 0.398 (0.013 / 0.025 / 0.019). Both genomes lie within one spread of their group on every
  share, on another technology and through restoration. This is the strongest evidence here that the
  variant-only reading works, and it rests on two people.
- The restore and truncated readings of `ml` agree within their intervals, as in the gnomAD prototype.
- The interval is the sampling error of the fit, about ±3 points. **It does not contain the model's error.**
  Against the published values for Ukrainians (Haak: 0.279 / 0.285 / 0.435) our hunter-gatherer share is 11
  points lower and our farmer share 9 higher, far outside the interval.
- Other choices move the shares by more than the interval: with transitions 0.155 / 0.398 / 0.448 and
  0.080 / 0.503 / 0.418; with the narrow sources (73,441 sites) 0.144 / 0.395 / 0.460 and 0.092 / 0.440 /
  0.467; with a fourth source Anton is 0.166 / 0.372 / 0.373 and 0.089 Iran-Caucasus, Livia 0.094 / 0.458 /
  0.329 and 0.120.
- The relative statement holds under every choice: the Romanian genome has more farmer and less
  hunter-gatherer ancestry than the Ukrainian one; their Steppe shares do not differ beyond the intervals.

## The artefact and the run time (measured)

- **What a user downloads: 1.43 MB** (1,433,664 bytes): a zstd parquet of 166,087 sites with `chrom`, `pos`,
  `ref`, `alt` and each source's alternate count and allele count. Nothing else: no AADR file, no reference
  genome.
- **One genome: 20 seconds** wall clock on the shared login node at nice 15, from process start to result,
  with both estimators and their bootstraps (11 seconds inside the command, the rest is imports); 1.5 GB peak
  memory. With transitions (897,869 sites) it takes about 200 seconds, for the same answer.
- Building the panel: the lift 27 seconds; reading the 366 source people from 4.2 GB of `.bed` about 3
  minutes; 1.3 GB peak.

## Pitfalls looked at

- **Reference bias in ancient pseudo-haploid data.** Present-day people carry the alternate allele slightly
  more often than their fitted mixture predicts: +0.001 to +0.003 for Europeans, measured (`alt_excess`), on
  frequencies near 0.3. That is the direction reference bias in the sources would give, and it is small. It
  was not separated from other causes, and capture and shotgun sources (38 of 366 people are shotgun) were not
  compared.
- **Strand.** A/T and C/G markers are dropped (14,992). For the rest a strand flip would change the allele
  letters to ones the site does not have, and the sample reader refuses such a record.
- **Allele orientation.** Sites are joined on position and both alleles; `alt` is whichever `.bim` allele is
  not the GRCh38 reference base. Checked against gnomAD (above).
- **Damage.** Transversions only; with transitions nothing changes at the second decimal.
- **Time depth.** These are sources thousands of years old. The shares say nothing about recent ancestors,
  countries or ethnic groups, and every present-day European has all three.
- **The sources are models.** "Steppe" is itself a mixture of eastern and Caucasus hunter-gatherers; the
  Iron Gates hunter-gatherers are partly eastern; LBK farmers carry a little hunter-gatherer ancestry. A
  share is "resembles these ancient people", not a count of ancestors.

## Verdict

Fit to show, with these limits, as a research result and not as a measurement:

- Show it only when the verdict is `inside`. For `outside`: "This model describes ancestry in Europe. Your
  genome is too different from any mixture of its three sources for the numbers to mean anything." For
  `edge`: show the shares with "one of the three sources is at zero, which usually means ancestry this model
  has no source for (for example from the Caucasus or the Near East)".
- Words for the result: "Compared with ancient people whose DNA has been read, your genome resembles a
  mixture of about 16 % Western hunter-gatherers, 40 % early farmers and 44 % Steppe pastoralists. The
  method's own uncertainty is about 3 points; other published methods give shares that differ by 5 to 10
  points, so read these as rough proportions. They describe populations of 5,000 to 9,000 years ago, not your
  recent family, and nearly every European has all three."
- Do not show: the interval alone as the uncertainty; a comparison between two people's hunter-gatherer
  shares finer than about 5 points; anything for a person who says their ancestry is mixed or non-European,
  whatever the check says; the fourth source.
- Not fit yet for: files whose absences cannot be read (exome, gVCF, lifted GRCh37), where only the biased
  truncated `ml` runs and the out-of-range check does not run at all.

## Not checked

- The cause of the scale difference from Haak et al.; no qpAdm or f4-based estimate was run on the same
  people to separate method from source choice.
- Haak's values are read off a figure. The numbers behind its supplementary figures were not retrieved.
- The out-of-range limit on people it was not set on. Mixed ancestry is known to pass.
- How often restoration reads an uncovered site as reference on real files; genotype discordance between a
  WGS caller and the AADR pulldown. Only two real VCFs were run, both high-coverage whole genomes.
- A gVCF, an exome, a lifted GRCh37 file, a microarray file.
- Reference bias by library type; contamination beyond the AADR's own assessment; relatives among source
  people (only those the AADR labels are excluded).
- Sequencing depth of the sources (not in the janno table).
- The licence terms on the Dataverse page itself, and the list of original publications a published panel
  would have to cite.
- A fourth source properly: `iran_chg` has 13 people and 9 alleles per site at the median; its limit for the
  distance was not calibrated.
- Linkage between sites is allowed for only by the block bootstrap; no LD pruning was done.
- No test module; nothing is wired into the application, and the panel is not published anywhere.

## Reproducing

The panel, from the package:

```bash
uv run pipelines ancestry build-ancient-panel AADR_DIR --out panel.parquet
uv run pipelines ancestry run SAMPLE_DIR -m ancient_mixture
```

The measurements above were made with the prototype's scripts, which are on the branch `ancient-ancestry`
(commit ec4925e) and are not in the package: `aadr_sites.py check-build` (the build check against Ensembl),
`aadr_frequencies.py people` and `ancient_mixture.py leave-out | simulate | people | mask`. Their commands:

```bash
uv run python scripts/ancestry/aadr_sites.py lift PACKAGE/NAME.bim --chain GRCh37_to_GRCh38.chain.gz \
    --fasta GRCH38.fa --output sites.parquet
uv run python scripts/ancestry/aadr_sites.py check-build PACKAGE/NAME.bim --sites sites.parquet
uv run python scripts/ancestry/aadr_frequencies.py sources --package NORTH --package SOUTH --package BEYOND \
    --sites sites.parquet --out-dir sources
uv run python scripts/ancestry/aadr_frequencies.py people --package HO_MODERN --sites sites.parquet \
    --groups Sardinian.HO,Ukrainian.HO --output moderns.npz
uv run python scripts/ancestry/ancient_mixture.py panel --counts sources/source_counts.parquet --output panel.parquet
uv run python scripts/ancestry/ancient_mixture.py leave-out --counts sources/source_counts.parquet \
    --source-dir sources --output leave_out.tsv
uv run python scripts/ancestry/ancient_mixture.py simulate --counts sources/source_counts.parquet --output sim.tsv
uv run python scripts/ancestry/ancient_mixture.py people --counts sources/source_counts.parquet \
    --genotypes moderns.npz --output people.tsv
uv run python scripts/ancestry/ancient_mixture.py mask --counts sources/source_counts.parquet \
    --genotypes moderns_wgs.npz --groups CEU.DG,Sardinian.DG --output mask.tsv
uv run python scripts/ancestry/ancient_mixture.py estimate SAMPLE_DIR/user_vcf_normalized.parquet \
    --counts panel.parquet --output result.json
```

Each archive is unpacked into its own empty directory and only read as data. The heavy steps ran as Slurm
jobs of 2 cores and 16 to 24 GB.
