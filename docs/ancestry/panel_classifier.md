# RM23, panel track: a classifier over the installed reference panels

Two rounds, both on 2026-12-23. Nothing here is wired into the report. Since 2026-12-24 the 30-axis weighted vote
with the projection on kept sites, merged labels and a distance beyond which a genome is "not close to the panel"
is the `fine_population` model of `just_dna_pipelines.ancestry` (`docs/ANCESTRY.md`); the scripts below stay as
the record of how it was measured.

- **Round 2, real genotypes** (the next section): the PGS Catalog's HGDP + 1000 Genomes panel was unpacked and
  every model scored on held-out people projected from their own genotypes. It replaces the first round's
  accuracy figures and settles what the first round left open.
- **Round 1, coordinates only** (from "What the panels hold" on): kept as written; where the two disagree, round 2
  is the measurement.

Scripts: `scripts/ancestry/panel_genotypes.py` (read the pgen), `real_genotypes.py` (kinship, fold PCA,
projections), `real_classify.py` (models, cohort class, single samples), `cohort_batch.py` (batch checks),
and round 1's `panel_classifier.py` and `extra_class.py`.

## Round 2: measured on real genotypes

Everything in this section is **measured** unless a sentence says *assumed* or *not checked*.

### The panel (`pgsc_HGDP+1kGP_v1`, GRCh38 fileset)

gnomAD v3.1.2's joint callset of 1000 Genomes and HGDP, processed by the PGS Catalog with plink2
(`--geno 0.5 --mac 2`). The archive holds a GRCh37 and a GRCh38 fileset; only GRCh38 was read.

| | |
|---|---|
| People | 3,942 (3,123 from 1000 Genomes, 819 from HGDP) |
| Labels | 73 populations in 6 broad groups: AFR 891, AMR 545, CSA 766, EAS 812, EUR 770, MID 158 |
| Variants | 84,325,213 (69,094,061 single-base; chromosomes 1 to 22, X, Y), ids `chrom:pos:ref:alt` |
| Relatives | the archive lists 612 people to drop (KING cutoff); the psam itself marks none |

The installed `hgdp_1kg` panel is exactly this fileset less those 612 people (3,330), at 51,802 sites, all found
with the same REF and ALT. 3.4 % of the genotypes at those sites are missing (1.0 % for a 1000 Genomes person,
1.5 to 2 % for an HGDP person at well-read sites). 1,571 of the `1000g` panel's 53,526 sites are not in this
fileset; that panel was not validated.

**Relatives.** KING-robust kinship was computed here from the 51,802 sites for all 3,942 people: 1,194
first-degree pairs (1000 Genomes' trios), 2 duplicate or twin pairs (both HGDP). Among the 3,330 panel people 35
pairs remain above the second-degree cut (0.0884) and 98 in the third-degree band. Folds never split a group of
people joined at second degree or closer (0 groups split). Third-degree pairs were not kept together.

### How held-out people were scored

Five folds by person, each population dealt round the folds. For each fold the PCA is **built from the training
people's genotypes alone** (just-vcf's standardisation and SVD; site means from those people), so a held-out
person shaped neither the axes nor the reference coordinates. Each held-out person's genotype vector then goes
through just-vcf's OADP projection, the code path a user's sample takes. A missing call in a held-out person is
left out (the PCA recomputed on the kept sites). Temperatures are cross-fitted: a fold's people are scaled with
the temperature fitted on the other folds' held-out predictions.

*Not the same as a user's file*: a panel person's genotypes come from gnomAD's joint calling. A user's
variant-only VCF from another caller reads absent sites as reference. That gap is not measurable with panel
people; the Ukrainian section below is the only evidence on it, and it is not small.

### Accuracy (n = 3,329 scored; 73 labels, with Yoruba = YRI, Japanese = JPT, Tuscan = TSI, Dai = CDX read as one)

"d*N*" is the number of coordinates read. The missing-site columns give top-1 with 20/40/60 % of sites removed
at random per person: *kept sites* recomputes the PCA on the sites left (`project_restricted`), *panel mean* sets
the removed sites to the panel mean (what `project_samples` does today).

| Model | top-1 | top-3 | broad group | log loss | ECE | 1000 Genomes people (n 2,513) | Europeans (n 667) | kept sites 20 % | 40 % | 60 % | panel mean 20 % | 40 % | 60 % |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| vote, d10 (**today**) | 0.803 | 0.981 | 0.994 | 0.52 | 0.028 | 0.829 | 0.823 | 0.787 | 0.778 | 0.768 | 0.532 | 0.233 | 0.119 |
| vote, d20 | 0.817 | 0.974 | 0.994 | 0.50 | 0.041 | 0.864 | 0.828 | 0.797 | 0.793 | 0.786 | 0.630 | 0.345 | 0.122 |
| Gaussian, d10 | 0.789 | 0.968 | 0.990 | 0.70 | 0.099 | 0.795 | 0.835 | 0.778 | 0.761 | 0.752 | 0.543 | 0.212 | 0.085 |
| Gaussian, d20 | 0.820 | 0.975 | 0.992 | 0.61 | 0.117 | 0.835 | 0.865 | 0.810 | 0.806 | 0.799 | 0.642 | 0.307 | 0.083 |
| **Gaussian, d30** | 0.866 | 0.980 | 0.993 | 0.47 | 0.095 | 0.885 | 0.892 | 0.857 | 0.852 | 0.845 | 0.687 | 0.394 | 0.098 |
| Gaussian, d60 (needs 120 stored components) | 0.874 | 0.983 | 0.992 | 0.45 | 0.095 | 0.894 | 0.900 | 0.869 | 0.860 | 0.856 | | | |
| logistic, d30 | 0.863 | 0.988 | 0.996 | 0.46 | 0.102 | 0.880 | 0.877 | 0.856 | 0.841 | 0.825 | 0.654 | 0.386 | 0.137 |
| weighted vote, d20 | 0.841 | 0.987 | 0.993 | 0.42 | 0.028 | 0.859 | 0.856 | 0.830 | 0.820 | 0.812 | 0.657 | 0.391 | 0.159 |
| **weighted vote, d30** | 0.868 | 0.990 | 0.994 | 0.37 | 0.024 | 0.886 | 0.870 | 0.851 | 0.845 | 0.840 | 0.703 | 0.485 | 0.216 |
| two-stage (broad group, then a PCA of that group alone) | 0.867 | 0.983 | 0.992 | 0.59 | 0.156 | 0.895 | 0.889 | 0.864 | 0.848 | 0.841 | | | |
| allele frequencies, prior 2 people | 0.760 | 0.888 | 0.988 | 1.17 | 0.228 | 0.867 | 0.673 | 0.762 | 0.758 | 0.751 | | | |
| allele frequencies, prior 8 people | 0.810 | 0.954 | 0.991 | 0.70 | 0.084 | 0.864 | 0.792 | | | | | | |

What the table says:

- **Round 1's "stored" figures were right and its simulated ones were too low.** Today's vote is 0.80 on real
  held-out genotypes (stored 0.80, simulated 0.73); the 30-coordinate Gaussian 0.87 (stored 0.87, simulated
  0.76). YRI (0.91) and KHV (0.96) do not collapse as the simulation said.
- **The gain is in the number of coordinates, not in the model.** At 30 coordinates the Gaussian, the logistic
  regression and the weighted vote are within half a point of each other (0.863 to 0.868); 60 coordinates add
  under one point and need a panel with more stored components than the installed 40. Against today's rule the
  gain is 6.5 points of top-1; top-3 (0.98) and the broad group (0.993) do not move.
- **Calibration**: the weighted vote is the best calibrated on real projections (ECE 0.024 to 0.028); the
  Gaussian and logistic models are under-confident after temperature scaling (ECE 0.10). Round 1 could not tell
  which way this went.
- **The two candidates that read genotypes directly did not earn their size.** The two-stage model equals the
  30-coordinate Gaussian (0.867) with worse calibration. The allele-frequency model (a beta-binomial assignment
  test over the 51,802 sites) is worse overall and much worse inside Europe (0.67 to 0.79): with 8 to 120 people
  per population its frequency estimates are noisier than the differences between neighbours. It is the only
  model indifferent to missing sites by construction.
- The singular values of the panel flatten near 280 from about the 25th on, which is the noise level for 51,802
  sites and 3,330 people. More structure needs more sites, not more coordinates of these sites. *Not tried.*

### Missing sites: the mean-fill fault is real

Confirmed on real genotypes, and worse than the simulation said. With missing sites set to the panel mean,
today's vote falls from 0.80 to 0.53 at 20 % missing, 0.23 at 40 % and 0.12 at 60 %; its broad group falls from
0.994 to 0.61 at 60 % (Europeans: 0.2 % right at 60 %, the projection is pulled to the panel's centre and lands
among other groups). No model on those coordinates survives (best 0.22 at 60 %). With the PCA recomputed on the
kept sites the same vote keeps 0.77 at 60 % and the 30-coordinate Gaussian 0.85; the broad group stays 0.993.
The cost is 17 to 22 ms per person.

*Assumed*: sites go missing at random. A real file loses sites by region, by filter or by chip, not at random;
the one real pattern tried is the Ukrainian cohort's (11 % of sites unknown, laid over held-out panel people):
top-1 of the 30-coordinate Gaussian 0.864 to 0.859. A whole-genome variant-only VCF has few missing sites to
begin with (328 and 614 unusable of 51,802 in the two public genomes); the fault bites exomes, panels, chips and
files cut to regions.

### Europeans, per population (held out, real genotypes; rows are the truth, cells the leading label)

| Truth (n) | vote d10 (today) | Gaussian d30 | weighted vote d30 |
|---|---|---|---|
| CEU (120) | CEU 91, GBR 29 | CEU 105, GBR 15 | CEU 104, GBR 16 |
| GBR (90) | CEU 71, GBR 19 | CEU 46, GBR 44 | CEU 61, GBR 29 |
| FIN (98) | FIN 98 | FIN 98 | FIN 98 |
| IBS (107) | IBS 104, TSI 3 | IBS 104, TSI 3 | IBS 105, TSI 2 |
| TSI (103) | TSI 103 | TSI 103 | TSI 103 |
| Tuscan, HGDP (8) | Italian 5, TSI 3 | Tuscan 4, Italian 4 | Italian 8 |
| Italian, Bergamo (11) | Italian 8, TSI 2, French 1 | Italian 9, Tuscan 2 | Italian 11 |
| French (27) | French 25, Basque 1, CEU 1 | French 25, Italian 1, Orcadian 1 | French 27 |
| Basque (22) | Basque 21, IBS 1 | Basque 22 | Basque 22 |
| Orcadian (15) | Orcadian 14, CEU 1 | Orcadian 15 | Orcadian 15 |
| Russian (25), Sardinian (26), Adygei (15) | all right | all right | all right |

CEU and GBR are one group at this resolution (Fst 0.0003 at these sites): no model tells them apart, the best
calls half of GBR "CEU". The other groups are right for 93 to 100 %, except HGDP's eight Tuscans, split
between Tuscan, Italian and TSI. Top-3 among Europeans is 1.00.
Outside Europe the 30-coordinate Gaussian's weak labels are GBR 0.49, ITU 0.57 (STU), GIH 0.67, ASW 0.70, CHB
0.74, Bedouin 0.76, the Pakistani HGDP groups Balochi 0.43, Makrani 0.48, Brahui 0.59, and the small East Asian
HGDP groups (Hezhen and Mongola 0.00, Tujia 0.11, She 0.40, Naxi and Yi 0.44, Han 0.50; 8 to 42 people each).
The full table is `per_population` in the `cv` result.

### A warning inside the panel: the models tell the two projects apart

HGDP and 1000 Genomes sampled four populations twice. Held out, with 20 or more coordinates, HGDP's Japanese are
called "Japanese" and never "JPT" (28 of 28), Yoruba "Yoruba" and never "YRI" (19 of 19), Dai "Dai" and never
"CDX" (8 of 8), and no 1000 Genomes person is called by the HGDP label (0 of 311). Tuscan and TSI separate less (4 or 5 of 8). These are the same
populations; what separates them is the project (sequencing, and a higher share of missing genotypes in HGDP),
not ancestry. Today's 10-coordinate vote does it too for Japanese (28 of 28) and Yoruba (16 of 19). The
allele-frequency model does not (0 of 55 called by the HGDP label). **A classifier on these coordinates can learn
a cohort's processing as if it were a population**, which is the question for the Ukrainian class, and it means
the fine labels of HGDP populations a user gets are partly "looks like an HGDP sample". The table's "one label"
scoring hides this; unmerged and merged top-1 are equal because the pairs are separated almost perfectly.

### The Ukrainian class: ancestry and batch, both present

97 genomes of GigaDB 100835 (DNBSEQ-G50, one GATK joint call, GRCh38), read at the panel's sites: 49,073 of
51,802 listed, 3,052 of those unreadable for everyone (filter or alleles), 43,931 known for at least 90 % of
people. One first-degree pair (EG600052, EG600056), kept in one fold.

For ancestry:

- **Fst follows geography.** Ukrainian to Russian 0.0032, CEU 0.0033, GBR 0.0037, French 0.0041, IBS 0.0054,
  TSI 0.0062, FIN 0.0065, Basque 0.0118, Sardinian 0.0154. Russian (HGDP) is the nearest population and the
  cohort's ranking of the others correlates 0.78 with the Russians' own. Its allele-frequency shift from CEU
  correlates 0.38 with the Russians' shift and 0.37 with the Finns' (Russian with Finnish: 0.37), 0.30 with TSI.
- **The class does not rest on which sites the cohort lacks.** Reading the 2,729 unlisted sites as missing
  instead of as reference (2,177 of them cannot all be reference: the alternate allele is common in Europe)
  leaves 96 of 97 held-out Ukrainians called Ukrainian (Gaussian, d20 and d30). Laying the cohort's pattern of
  unknown sites over held-out panel people makes 10 of 3,330 "Ukrainian" (d20) against 5 without it.
- The allele-frequency model, which did not learn the HGDP / 1000 Genomes split, also calls 96 of 97, and the
  panel people it then calls Ukrainian are Russians (1; 6 of 25 under the cohort's missing pattern).
- Per-person measures are in the Europeans' range: squared norm of standardised genotypes 0.985 (Europeans
  0.965 to 1.005).

For batch:

- **Fewer heterozygous calls**: 35.5 % of well-read sites per person, the lowest in Europe, level with
  Sardinians (35.5; the others 35.7 to 36.7). Inbreeding coefficient at common sites +0.001 against -0.007 to
  -0.011 in the 1000 Genomes Europeans.
- **Artefact sites**: 0.10 % of common sites show a gross heterozygote deficit (1000 Genomes Europeans: 0.000 to
  0.005 %), and 0.13 % differ from CEU far beyond the pair's overall divergence (Russian against CEU 0.05 %, TSI
  0.03 %, FIN 0.01 %).
- **Noise coordinates recognise the cohort.** Among Europeans only, a Gaussian on coordinates 41 to 60, which
  carry no population structure, still finds 46 % of Ukrainians (CEU 38 %, TSI 37 %, FIN 28 %, IBS 24 %, small
  groups 0 to 31 %); on coordinates 21 to 40, 87 %; on 1 to 20, 99 %.
- **The same person moves with the caller.** EG600036 exists three ways: in the joint file, called alone from
  the same DNBSEQ reads, and sequenced on Illumina and called alone. The two single calls agree with each other
  (98.5 % of sites) and sit 3.5 and 3.8 units (d20) from the joint-called self. The
  cohort's own spread is 4.1 and its centre is 5.7 from CEU's. With the class trained on the other 96 joint-called
  people, the 30-coordinate Gaussian gives the single calls **Ukrainian 0.24 and 0.18, CEU 0.47 and 0.52**; the
  vote gives 0.00 and 0.10. One person, and one at the edge of the cohort, but it is the only like-for-like
  comparison there is: sequencer made no difference, joint against single calling did.

**Verdict.** The cohort is where Eastern Europeans should be, and that is not an artefact. But the class as
trained (coordinates of jointly called genomes) is tied to that file's processing strongly enough that a
Ukrainian called alone is not recognised by the coordinate models. 96 of 97 held out is a within-batch figure and
must not be quoted as the accuracy a user would see.

**Cannot be ruled out**: that most of the separation from CEU in coordinates 11 to 30 is processing (there is no
second Ukrainian cohort and no neighbouring cohort processed the same way); that Poles, Belarusians, Romanians or
southern Russians would be called Ukrainian (none are in the panel; 1 to 6 of 25 HGDP Russians already are);
relatives beyond the one pair found, more distant than second degree.

### The two public genomes (models fitted on all 3,330; temperatures from the cross-validation)

| Sample | Model | 73 labels | With the Ukrainian class (96 people; EG600036 left out) |
|---|---|---|---|
| antonkulaga (Ukrainian) | vote d10 (today) | CEU 0.75, GBR 0.25 | Ukrainian 0.75, CEU 0.15, GBR 0.10 |
| | Gaussian d30 | CEU 0.70, GBR 0.30 | Ukrainian 0.61, CEU 0.28, GBR 0.12 |
| | two-stage | CEU 0.73, GBR 0.26 | Ukrainian 0.81, CEU 0.14, GBR 0.05 |
| | allele frequencies | CEU 0.32, GBR 0.22, IBS 0.17, TSI 0.12, FIN 0.11 | Ukrainian 0.77, CEU 0.08, GBR 0.05 |
| SIMHIFQTILQ (Romanian) | vote d10 (today) | IBS 0.90, TSI 0.05, CEU 0.05 | unchanged |
| | Gaussian d30 | TSI 0.56, CEU 0.19, IBS 0.15, GBR 0.10 | TSI 0.54, CEU 0.20, IBS 0.11, GBR 0.11, Ukrainian 0.04 |
| | two-stage | TSI 0.73, CEU 0.12, IBS 0.06, GBR 0.04 | TSI 0.77, CEU 0.08, Ukrainian 0.06 |
| | allele frequencies | TSI 0.30, CEU 0.26, IBS 0.22, GBR 0.15 | Ukrainian 0.36, TSI 0.20, CEU 0.17, IBS 0.15, GBR 0.09 |
| EG600036, DNBSEQ, called alone | Gaussian d30 | CEU 0.63, GBR 0.37 | CEU 0.47, GBR 0.28, Ukrainian 0.24 |
| EG600036, Illumina, called alone | Gaussian d30 | CEU 0.64, GBR 0.35 | CEU 0.52, GBR 0.29, Ukrainian 0.18 |

Broad group EUR at 0.96 to 1.00 for all. Both public genomes lie far from the nearest population centre (6.4
and 6.8 whitened units, d20; panel people from their own: median 3.4, 95th percentile 7.2): neither person's
population is in the panel, and the distribution names the nearest panel groups. The first genome is called
Ukrainian by every model once the class exists, on a different sequencer and caller, which is one independent
point for ancestry; the known Ukrainian EG600036 called alone is not, by the same Gaussian. Two people do not
settle it. The Romanian genome is spread between southern and north-western Europe, which is what a population
absent from the panel should look like; today's "IBS 0.90" is false confidence.

### Size and speed of what a user would download

| Piece | Size | Note |
|---|---|---|
| Installed `hgdp_1kg` panel (sites, 40 loadings, people's coordinates) | 16 MB + 1 MB | already downloaded today |
| Gaussian or logistic model, 30 coordinates, 74 labels | about 10 kB | centroids, whitening, temperature |
| Weighted vote | about 0.3 MB | every person's whitened coordinates |
| A panel rebuilt with 120 components (for d60) | 25 MB (13 MB at 16-bit loadings) | +0.8 points |
| Two-stage: a PCA per broad group | 48 MB at 40 components (14 MB at 20, 16-bit) | no gain |
| Allele-frequency tables | under 10 MB | worse |

Projection with the PCA recomputed on the kept sites: 17 ms per person at 10 coordinates, 22 ms at 30, 126 ms at
60 (two threads), after 0.9 s to load the loadings. Reading the sample at the panel's sites (about five seconds,
round 1) dominates. Building a fold's PCA from genotypes takes under two minutes.

### What follows for RM23

1. Read 30 coordinates instead of 10 and replace the plain vote with the distance-weighted vote (best
   calibrated) or the Gaussian (10 kB, no people's coordinates needed): +6.5 points of top-1, from files users
   already have.
2. Project with the PCA recomputed on the kept sites whenever sites are unknown. This is a correctness fix in
   just-vcf / just-prs, independent of the classifier.
3. Report CEU and GBR as one label, and each HGDP twin with its 1000 Genomes population.
4. Do not ship the Ukrainian class from this cohort alone. It needs genomes called the way users' are (single
   sample, variant-only), which the cohort's raw data would give, and a neighbouring population.

### Not checked in round 2

- The `1000g` panel (26 labels) on real genotypes; the X chromosome; the GRCh37 fileset.
- A user-like file for panel people (single-sample calling from reads). Every panel figure above is for
  gnomAD's joint-called genotypes.
- More sites than the panel's 51,802 (markers chosen to separate neighbours from the 84 million in the
  fileset), which is where further within-continent resolution would have to come from.
- Missing sites in real patterns (an exome's targets, a chip's content), other than the cohort's.
- Third-degree and more distant relatives across folds; relatives between the Ukrainian cohort and the panel.
- The Ukrainian cohort's own genotyping-array data (`array.zip`, the same people on an Illumina chip), which
  would test the class on a third technology; and re-deriving the class from single-sample calls.
- Whether the HGDP / 1000 Genomes split comes from missing genotypes or from the calls themselves.
- A "none of these" class; licences of derived files; wiring into `sample_ancestry.py`.

### Reproduce round 2

```bash
cd scripts/ancestry
uv run --script panel_genotypes.py describe PANEL.pgen --pvar PANEL.pvar.zst --psam PANEL.psam
uv run --script panel_genotypes.py extract PANEL.pgen --pvar PANEL.pvar.zst --psam PANEL.psam \
    --sites ancestry_model_hgdp_1kg_GRCh38.parquet --out OUT/genotypes.npz
uv run python real_genotypes.py kinship OUT/genotypes.npz --out OUT/kinship.npz
uv run python extra_class.py dosages COHORT_AT_PANEL_SITES.vcf --out OUT/cohort.npz
uv run python real_genotypes.py sample-dosage SAMPLE/user_vcf_normalized.parquet --out OUT/singles.npz
for fold in 0 1 2 3 4 -1; do
  uv run python real_genotypes.py project OUT/genotypes.npz --kinship OUT/kinship.npz --out OUT/folds \
      --fold $fold --cohort OUT/cohort.npz --singles OUT/singles.npz
done
uv run python real_classify.py cv OUT/genotypes.npz --kinship OUT/kinship.npz --folds-dir OUT/folds --out OUT/cv.json
uv run python real_classify.py cohort OUT/genotypes.npz --cohort OUT/cohort.npz --kinship OUT/kinship.npz \
    --folds-dir OUT/folds --out OUT/cohort.json
uv run python real_classify.py final OUT/genotypes.npz --kinship OUT/kinship.npz --folds-dir OUT/folds \
    --singles OUT/singles.npz --cohort OUT/cohort.npz --out OUT/final.json
uv run python cohort_batch.py OUT/genotypes.npz --cohort OUT/cohort.npz --out OUT/batch.json
```

A fold takes about 20 minutes on 4 cores (most of it the seven missing-site conditions), `cv` 10 minutes,
`cohort` 17. The archive is unpacked with any zstd and tar; `pgenlib` comes with `uv run --script`.

# Round 1 (coordinates only), as written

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

## Not done in round 1, and why

- Validation on real held-out genotypes of panel people: done in round 2, above.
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
