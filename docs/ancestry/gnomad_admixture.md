# Ancestry as a mixture over gnomAD's groups (RM23, the frequency-based track)

Roadmap item RM23 asks for a sample's ancestry as a distribution over population groups, from an unphased
GRCh38 VCF, with what a user downloads under 0.5 GB, and names the latest gnomAD as a possible reference.
This note covers one track: an estimator that needs only allele frequencies per group. It was built and
measured on 2026-12-23. Every number below says whether it was measured or assumed.

## What gnomAD can and cannot give

gnomAD v4.1's genome sites files hold, for each variant, the allele frequency and the number of alleles
genotyped in ten genetic-ancestry groups: `afr`, `ami`, `amr`, `asj`, `eas`, `fin`, `mid`, `nfe`, `sas` and
`remaining`. They hold no individuals and no finer labels. Three consequences:

- Only a frequency-based method can use them (no nearest neighbours, no PCA of reference people).
- The answer is a mixture over these groups and nothing finer. **Ukrainians and Romanians are both inside
  `nfe`; gnomAD cannot tell them apart.** The granular part of RM23 needs a reference with individuals
  or with frequencies per fine population.
- A group is what gnomAD's own classifier assigned, and some are mixtures themselves (`amr` is Admixed
  American). A share of `amr` reads as "like gnomAD's Admixed American samples", not as an Indigenous
  American share.

The estimator's source groups are `afr, amr, asj, eas, fin, mid, nfe, sas`. `remaining` is no population.
`ami` (Amish) is a founder group of a few hundred people inside European ancestry; its frequencies stay in
the table and it can be added with `--groups`.

## The two scripts

`scripts/ancestry/gnomad_aims.py` builds the marker table; the estimator that reads it was written as
`scripts/ancestry/admixture_estimate.py` and is now the library module `just_dna_pipelines.ancestry.mixture`, run
as the `gnomad_mixture` model (`docs/ANCESTRY.md`). Paths are arguments.

```bash
# one array task per chromosome; a finished chromosome is skipped, an unfinished download ends with status 75
sbatch --array=1-22 --partition=compute --account=itmz --nice=100 --cpus-per-task=4 --mem=16G \
    --comment 'seat=just-dna-lite/lead; what=RM23 gnomAD markers; eta=?; cuda=-' \
    scripts/ancestry/gnomad_aims.sbatch VCF_DIR OUT_DIR
uv run python scripts/ancestry/gnomad_aims.py merge --out-dir OUT_DIR      # OUT_DIR/gnomad_aims.parquet

uv run pipelines ancestry install-artefact gnomad_mixture OUT_DIR/gnomad_aims.parquet
uv run pipelines ancestry run SAMPLE_DIR -m gnomad_mixture --intervals
uv run pipelines ancestry simulate-mixture --markers OUT_DIR/gnomad_aims.parquet
```

### Reading gnomAD (`extract`)

The compute nodes have no bcftools and the environment no pysam, so the file is read in pure Python: BGZF
blocks are inflated with `zlib`, the file is split at block boundaries into ranges handed to worker
processes (spawned, standard library only), and a line belongs to the range it begins in. A file is read
only when its finished marker (`<file>.ok`, written by the download after the checksum) exists.

A site is kept as a candidate when it is `PASS`, a biallelic SNV, states AF and AN for all ten groups, and
its AF differs by at least 0.05 between two of the eight source groups. Each candidate keeps every group's
AF and AN, the largest overall AF of any other record at the same position, and gnomAD's `lcr` and `segdup`
flags. The candidates of a chromosome are a parquet under `OUT_DIR/candidates/`, so the choice below can be
redone without reading gnomAD again.

Measured, all 22 autosomes, one array task each with 4 cores on the cluster's compute nodes: 539.5 GB of
compressed VCF (4.13 TB inflated, 727.9 million lines) read at 113 to 138 MB of compressed file per second per
task, 125 MB/s over all files; the longest chromosome took 7 minutes, the 22 together 72 minutes of task time
(4.8 core-hours), under 1.1 GB of memory per task. 543.3 million PASS biallelic SNVs gave 10,819,020
candidates (50 MB of parquet).

### Choosing markers (`select`)

From the candidates: AN at least 90% of the group's largest in every one of the ten groups, no `lcr` or
`segdup` flag, no other allele at the position above 0.1% overall, one record per position. Each of the 28
pairs of source groups is scored with Hudson's F_ST (Bhatia et al. 2013), whose numerator takes off each
group's sampling variance. The pairs then take turns: each takes its best site that lies at least 2,000 bp
from every marker already chosen, until it has its quota (the chromosome's share, by length, of 250,000
markers, divided by 28). Close pairs (`nfe` and `fin`) get as many markers as distant ones. The distance
stands in for linkage; no LD is measured, since gnomAD's files carry none.

Measured: of the 10,819,020 candidates 9,103,812 pass these filters, and **250,292 markers** were chosen
(target 250,001; every chromosome met its share, from 21,672 on chromosome 1 to 4,088 on chromosome 21). No
two markers of a chromosome are closer than 2,000 bp; the median distance between neighbours is 4,162 bp.

**The table a user would download is 9.1 MB** (9,124,367 bytes: zstd parquet with `chrom`, `pos`, `ref`,
`alt` and the ten groups' frequencies as 32-bit floats; 26.6 MB as CSV), against RM23's limit of 0.5 GB.
Nothing else is downloaded: the estimator needs no gnomAD file.

## The estimator

The model is supervised ADMIXTURE's with the frequencies fixed (Alexander et al. 2009; iAdmix, Bansal &
Libiger 2015). With proportions `q` over the groups and a marker's alternate-allele frequency `f_k` in group
`k`, each of the person's two alleles is alternate with probability `p = sum_k q_k f_k`, so the number of
alternate copies is Binomial(2, p): Hardy-Weinberg within each source group, alleles independent. `q` is
found by EM, sped up with SQUAREM, never lowering the likelihood. Frequencies are kept within
[0.001, 0.999]. Only the autosomes are read.

Two intervals are given. The block bootstrap redraws 5 Mb stretches of the genome with replacement (100
times by default) and takes the 2.5% and 97.5% points; it allows for linkage between markers. The Fisher
standard error comes from the observed information on the simplex, treats markers as independent, and is
not stated for a group estimated at zero.

### A variant-only file has no record where the sample matches the reference

`--absent` chooses how a marker without a record is read:

- **`restore` (the default, and what the public genomes below were run with).** The repository's own
  restoration decides, by calling `restoration.build_restoration_context` and `restoration.restorable_sites`
  as the annotation engine does: on a whole-genome, variant-only callset whose facet does not refuse it, an
  absent marker is homozygous reference when the quality filter dropped no record there, the position lies
  outside the hard-region mask, and a passing call sits within 10 kb. Every other absent marker is missing
  and leaves the likelihood. A record at the marker with another allele, an indel starting there, or two
  records, makes the marker unreadable; it is never guessed.
- **`truncated`.** Only markers the file calls with at least one alternate copy are read, each through the
  likelihood conditional on carrying the allele, `P(g | g >= 1) = P(g) / (1 - (1 - p)^2)`. Nothing is assumed
  about absent positions, so an exome or a file with missing regions cannot bias it. It has less
  information. When `restore` is asked for and the callset cannot be restored at all (an exome, a gVCF, a
  file lifted from GRCh37), the run falls back to this and says so.
- **`hom-ref`.** Every absent marker is reference. This is the naive reading; it is kept only to show its
  bias in the simulation.

The choice of `restore` as the default rests on the simulation below (it is unbiased when the covered
positions are known, with the smallest error) and on the repository already having tested gates for that
knowledge. Its weakness is assumed, not measured: a marker the file did not cover that still passes the
gates is read as reference. `truncated` is the check against that: on a real genome the two should agree
within their intervals, and a `restore` result that moves towards groups with low alternate frequencies
relative to `truncated` points at uncovered sites.

## Simulation

People are drawn from the marker table itself (each allele from group `k` with probability `q_k`, then
alternate with probability `f_k`), a share of the markers is made uncovered at random, and a variant-only
file is formed: a record only where the person is covered and carries the allele. `restore` is told which
absent markers were covered (the best restoration can do), `hom-ref` reads all absences as reference,
`truncated` reads carriers only. So this measures the estimator and the three readings; it cannot show
whether gnomAD's groups describe a real person, nor the bias from choosing markers on noisy frequencies.

Measured on the full table (250,292 markers), 10 people per mixture and share of uncovered markers, seed
20261223 (the three shares ran as three jobs from the same seed). The mixtures are the eight single groups
and, for the pairs `nfe`:`afr`, `nfe`:`eas`, `nfe`:`fin`, `nfe`:`asj` and `sas`:`eas`, a 50/50 and a 25/75
mixture: 18 in all, 180 people per share. Errors are in proportion units (0.01 is one percentage point), over
all eight groups, the ones the person has nothing of included.

Over the 18 mixtures:

| absent read as | uncovered | worst bias of a group the person has | mean RMSE | largest error of any group in any person | most given to groups the person lacks (mean) |
|---|---|---|---|---|---|
| restore | 0% | 0.011 | 0.003 | 0.023 | 0.011 |
| restore | 30% | 0.014 | 0.004 | 0.034 | 0.014 |
| restore | 60% | 0.024 | 0.006 | 0.042 | 0.015 |
| truncated | 0% | 0.029 | 0.008 | 0.072 | 0.035 |
| truncated | 30% | 0.032 | 0.010 | 0.069 | 0.035 |
| truncated | 60% | 0.048 | 0.013 | 0.114 | 0.045 |
| hom-ref | 0% | 0.011 | 0.003 | 0.023 | 0.011 |
| hom-ref | 30% | 0.320 | 0.092 | 0.333 | 0.320 |
| hom-ref | 60% | 0.639 | 0.183 | 0.647 | 0.639 |

Per mixture, `restore` with 30% of the markers uncovered (the reading and share nearest a real whole-genome
file's, though a real file loses far less: 2 to 3% of the markers on the two genomes below):

| mixture | bias of the group furthest off | RMSE | largest error | given to groups the person lacks |
|---|---|---|---|---|
| 100 afr | -0.001 | 0.001 | 0.004 | 0.001 |
| 100 amr | -0.014 | 0.007 | 0.031 | 0.014 |
| 100 asj | -0.007 | 0.003 | 0.016 | 0.007 |
| 100 eas | -0.001 | 0.001 | 0.003 | 0.001 |
| 100 fin | -0.005 | 0.004 | 0.018 | 0.005 |
| 100 mid | -0.005 | 0.003 | 0.016 | 0.005 |
| 100 nfe | -0.008 | 0.005 | 0.023 | 0.008 |
| 100 sas | -0.004 | 0.002 | 0.008 | 0.004 |
| 50 nfe / 50 afr | -0.010 | 0.006 | 0.021 | 0.012 |
| 25 nfe / 75 afr | -0.010 | 0.006 | 0.029 | 0.010 |
| 50 nfe / 50 eas | -0.008 | 0.005 | 0.015 | 0.010 |
| 25 nfe / 75 eas | -0.009 | 0.005 | 0.019 | 0.010 |
| 50 nfe / 50 fin | -0.005 | 0.006 | 0.031 | 0.004 |
| 25 nfe / 75 fin | -0.011 | 0.007 | 0.034 | 0.006 |
| 50 nfe / 50 asj | -0.009 | 0.005 | 0.022 | 0.004 |
| 25 nfe / 75 asj | -0.006 | 0.006 | 0.019 | 0.006 |
| 50 sas / 50 eas | -0.005 | 0.003 | 0.017 | 0.004 |
| 25 sas / 75 eas | -0.003 | 0.002 | 0.008 | 0.002 |

What this shows, all measured:

- With coverage known, a share is recovered within about one percentage point on average and within 3.4
  points in the worst of 180 people at 30% uncovered (4.2 at 60%).
- The bias is always downwards for the groups the person has: an estimate on the edge of the simplex cannot
  fall below zero for an absent group, so noise there is paid for by the present ones. A person wholly of one
  group reads as 98.6 to 99.9% of it, the rest spread over near groups.
- `truncated` is two to three times less exact (worst person 7 points at 30%, 11 at 60%), and is still usable.
- `hom-ref` is as good as `restore` only when nothing is uncovered; with 30% uncovered it moves up to 32
  points to the wrong groups. It must not be used on a file with gaps.

**Frequencies with sampling noise** (measured, `--group-alleles`, 30% uncovered): each person is drawn from
frequencies the table could be a sample of, given the alleles genotyped per group (the largest AN on
chromosome 1: afr 41,610, amr 15,314, asj 3,472, eas 5,208, fin 10,632, mid 316, nfe 68,050, sas 4,838). Over
the 18 mixtures `restore` keeps a mean RMSE of 0.004 and a largest error of 0.028; the one mixture that
suffers is 100% `mid`, whose bias goes from -0.005 to -0.019. This is the noise alone, not the winner's curse
of choosing the markers on it (see Limits).

Not simulated: mixtures of three or more groups, a person from a population between gnomAD's groups,
genotype errors, uncovered markers in whole regions instead of at random, linkage between markers (each
marker is drawn independently, so the simulated errors are lower bounds for 250,292 markers that are in part
linked).

## The two public genomes

Measured on 2026-12-23 with the full table, 100 bootstrap draws of 5 Mb blocks. Both files are whole-genome
and variant-only (DeepVariant 1.1.0 and DRAGEN, by their facet records), in the copies normalized on
2026-12-22, which carry the facet record restoration asks for. Shares with their 95% bootstrap interval:

**Anton Kulaga (Ukrainian by self-report)**: 124,519 markers called, 119,209 restored as reference, 6,561
absent and not restorable (2.6%), 3 unreadable.

| group | `restore` (243,728 markers) | `truncated` (124,519 markers) |
|---|---|---|
| nfe | 0.783 (0.654 to 0.879) | 0.814 (0.646 to 0.907) |
| fin | 0.168 (0.098 to 0.256) | 0.159 (0.043 to 0.275) |
| sas | 0.020 (0.000 to 0.054) | 0.023 (0.000 to 0.062) |
| asj | 0.019 (0.000 to 0.098) | 0.001 (0.000 to 0.110) |
| mid | 0.010 (0.000 to 0.058) | 0.003 (0.000 to 0.059) |
| eas | 0.000 (0.000 to 0.011) | 0.000 (0.000 to 0.009) |
| amr | 0.000 (0.000 to 0.004) | 0.000 (0.000 to 0.025) |
| afr | 0.000 (0.000 to 0.000) | 0.000 (0.000 to 0.000) |

**Livia Zaharia (Romanian)**: 124,572 markers called, 120,555 restored, 5,163 absent and not restorable
(2.1%), 2 unreadable.

| group | `restore` (245,127 markers) | `truncated` (124,572 markers) |
|---|---|---|
| nfe | 0.620 (0.491 to 0.717) | 0.523 (0.352 to 0.666) |
| asj | 0.242 (0.167 to 0.360) | 0.315 (0.191 to 0.453) |
| mid | 0.087 (0.032 to 0.140) | 0.109 (0.025 to 0.180) |
| fin | 0.050 (0.000 to 0.119) | 0.051 (0.000 to 0.154) |
| sas | 0.000 (0.000 to 0.021) | 0.002 (0.000 to 0.056) |
| eas | 0.000 (0.000 to 0.007) | 0.000 (0.000 to 0.000) |
| amr | 0.000 (0.000 to 0.000) | 0.000 (0.000 to 0.001) |
| afr | 0.000 (0.000 to 0.000) | 0.000 (0.000 to 0.000) |

How to read these:

- The two readings agree within their intervals for every group of both people, the check the default rests
  on. For Livia `truncated` gives `asj` 7 points more and `nfe` 10 fewer than `restore`; the intervals
  overlap, and this was not looked into further.
- These are mixtures of gnomAD's groups that fit the allele frequencies best, not statements about
  ancestors. gnomAD has no eastern or south-eastern European group, and its `nfe` is assumed here (not
  checked against gnomAD's sample list) to be mostly north-western European, so a Ukrainian is fitted as `nfe` with some `fin` and a Romanian as `nfe` with `asj` and
  `mid` (the groups whose frequencies lean towards the eastern Mediterranean). **A 24% `asj` share for a
  Romanian is not evidence of Ashkenazi ancestry.** Whether it is the usual result for south-eastern
  Europeans was not tested: that needs reference people of known origin run through the same estimator.
- The intervals are wide (about ±10 points for the large shares) although the simulation recovers a share
  within 1 to 3 points. The simulation draws people who are exactly a mixture of the groups; a real person is
  not, and the bootstrap over genome blocks shows that. The Fisher standard errors (0.004 to 0.013 under
  `restore`) treat markers as independent and are too small to be used.
- The older copies of the same two genomes in the `public` user folder were normalized before the facet
  record existed, so `restore` refused them and fell back to `truncated`, with the note saying so. Their
  `truncated` results equal the ones above to three decimals (Livia's older copy calls one marker more).

### Run time and memory (measured)

One genome, 2 cores of a compute node, the environment already installed: **27 to 47 seconds** without the
bootstrap (four runs), about 1.0 to 1.1 GB of peak memory. With 100 bootstrap draws: 16 to 17 minutes under
`restore`, 8 to 12 minutes under `truncated`. The bootstrap is the whole cost and is not optimized (each draw
is a fresh fit on 2 cores).

## Limits

- Ten coarse groups, some of them mixtures. No fine populations.
- The markers were chosen on the same frequencies the estimator then trusts. For a small group (`mid` has
  about 150 people, `ami` about 450) the sites that look most different are partly noise, so the table
  overstates that group's differences (the winner's curse) and the estimator will tend to give it too small
  a share. Hudson's correction removes the average of this, not the selection. Not measured here; it needs
  held-out people.
- A recently admixed person's genome comes in long blocks of one ancestry; the model ignores that (it does
  not bias `q`, it leaves information unused).
- A person from a population gnomAD has little of is expressed as a mixture of the nearest groups. A share
  of 10% `mid` is a statement about allele frequencies, not about a grandparent.
- No accuracy claim on real people is made here. RM23's conditions stand: held-out people, relatives kept
  together, whole missing regions.

## What remains

- Since 2026-12-24 the estimator is the `gnomad_mixture` model of `just_dna_pipelines.ancestry`, with a command,
  an API route and tests (`docs/ANCESTRY.md`). There is no report section, and the marker table is not published
  anywhere.
- No real person of known ancestry other than the two above was run. Accuracy on real people (held-out
  1000 Genomes or HGDP samples, whose labels map onto gnomAD's groups) is not measured.
- Whether `asj` and `mid` shares are the rule for south-eastern Europeans is not tested.
- The winner's curse for the small groups is described, not measured.
- The marker count (250,000), the 2,000 bp distance and the 5 Mb block were chosen, not tuned: no run
  compares another count or distance.
- The bootstrap takes minutes; a faster interval (fewer markers per draw, a warm start per draw is already
  used) was not tried.
- A gVCF, an exome, a lifted GRCh37 file and a microarray file were not run; for the first three the code
  falls back to `truncated`, which the simulation covers only for markers missing at random.
- `ami` and `remaining` were never used as source groups.
