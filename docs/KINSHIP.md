# Relatedness between samples, and family labels

A cohort holds several people's files. This feature estimates, from the files alone, how every two of them are
related, and sets that beside what the person labelled the samples. Its purpose is a check: a file uploaded under
the wrong name, one file uploaded twice, a label typed wrong. It is an estimate of relatedness. **It is not a
paternity test**, and every place that shows it says so.

Code: `just_dna_pipelines/kinship.py` (the estimate and its cache), `just_dna_pipelines/family.py` (labels, the
relation they imply, agreement, pedigree files), `lite_mcp/kinship_ops.py` and `lite_mcp/kinship_worker.py` (a
cohort's pairs and the job), `just_dna_lite/api/kinship.py` (the routes), `lite_mcp/server.py`
(`start_relatedness`, `get_relatedness`: the same for an AI assistant), `kinship_cli.py` (`pipelines kinship`),
`annotation/compare_report.py` (`relatedness`, the comparison report's table).

## The estimate

KING-robust (Manichaikul et al. 2010, Bioinformatics 26:2867), over the sites known in both people:

    kinship = (N_het,het - 2 * N_opposite) / (2 * min(H_a, H_b)) + 1/2 - (H_a + H_b) / (4 * min(H_a, H_b))

`N_het,het` counts sites heterozygous in both, `N_opposite` sites where the two are homozygous for different
alleles, `H_a` and `H_b` each person's heterozygous sites. It needs no allele frequencies, so no reference
population, and no count of sites where both people are homozygous for the same allele. That second property is what
lets a variant-only VCF be read: such a file is silent where the person matches the reference, and where both files
are silent the estimator asks nothing.

Only autosomal single-nucleotide sites with one alternate allele, a called diploid genotype and a pass through the
sample's quality filter are read. Where both files have a record, reference and alternate alleles must agree.

| Kinship above | Relation named |
|---|---|
| 0.354 | the same person or identical twins |
| 0.177 | parent and child, or full siblings (told apart below, where the reading allows) |
| 0.0884 | second-degree relatives (grandparent, half sibling, aunt or uncle) |
| 0.0442 | third-degree relatives (first cousins) |
| otherwise | unrelated |

**Parent and child against full siblings.** Both have a kinship near 1/4. A parent and a child share one allele
everywhere, so they are never opposite homozygotes; full siblings share none over a quarter of the genome. These
files do not count the sites where both people match the reference, so KING's share of all markers cannot be
formed. The share used is of the informative sites (those where at least one of the two differs from the
reference): under 0.006 is parent and child, above it full siblings.

Two people of different continental ancestry get a clearly negative kinship (measured −0.09 to −0.18 between the
European, Ashkenazi and Han Chinese families below). That is the estimator's known behaviour across populations and
reads as unrelated.

## What a missing position means

The estimator does need each person's genotype at a site the other varies at. There a variant-only file is read as
homozygous reference, and only where its caller would have written a record had the person differed:

- **A whole genome** (`restoration.detect_callset_scope`): everywhere outside GIAB's low-mappability and
  segmental-duplication mask, never at a position the sample's quality filter set aside, never where the file has a
  record that is not read (an indel, several alternates, a no-call).
- **A file that is not a whole genome** (an exome, a panel): inside the capture regions when they are given
  (`pipelines kinship pairs --regions KIT.bed`). The app does not know a file's capture kit, so without them two such
  files are read as if they reached the same positions, and the pair says so in its notes: files of two different
  kits look less related than they are.
- **An exome beside a whole genome**, no regions: the exome is silent about everything the genome varies at
  outside its targets, so the pair is read from the exome's side alone, on the positions the exome varies at. The
  estimate then assumes the two people are about equally heterozygous, and the pair's notes say so.
- **A file that states its reference genotypes** (an array export, an all-sites VCF): a missing position was not
  genotyped, so only positions the file has a record at count.

A wrong reference reading pulls the estimate down, never up.

One rule was tried and is not used: reading an exome's silence as reference only within 50 bases of one of its own
calls. It keeps a site by whether the person carries a variant beside it, neighbouring variants are inherited
together, and unrelated exomes read as kinship 0.17 to 0.30.

## What can go wrong goes one way

Every fault in the files pulls the estimate down and the opposite-homozygote share up: a call a shallow file
missed, a position a lift could not carry, a target one exome kit has and the other lacks, a hard region read
without the mask. Nothing in a file makes two people look more related than they are. Each pair therefore says
whether its reading is clean or a **lower bound** (`lower_bound`, with the reasons in `notes`):

| The reading | What it is |
|---|---|
| two whole genomes, the mask applied, both stating a typical depth of 15 or more, neither lifted | clean |
| a file with its capture regions given, the same conditions | clean |
| two files that are not whole genomes, no regions given | lower bound: two kits may differ |
| a file that is not a whole genome beside a whole genome, no regions | lower bound: read from one side |
| a lifted file, the mask not available | lower bound |
| a genotyping-chip export (23andMe, AncestryDNA) | lower bound: read only at the positions it tested, where it states every genotype; it states no depth or quality to judge it by |
| a file with a reason to doubt it: typical depth under 15, no depth stated at all (unless it states its reference genotypes, as an array does), or fewer heterozygous calls than homozygous ones | lower bound, and see below |

Three rules follow.

- **Parent and child against full siblings.** A low opposite share is parent and child on any reading, since no
  fault lowers it. A high one is full siblings only on a clean reading; on a lower bound the pair is named
  *parent and child, or full siblings* (`first_degree`), the two not told apart. A child called by GATK4 beside a
  parent called by DeepVariant, read without the mask, had a share of 0.0066 to 0.0077 in three of six real pairs,
  over the cut of 0.006; with the mask all six were under 0.0041.
- **A doubted file gives no distant answer.** With a file of typical depth under 15, one that states no depth, or
  one with fewer heterozygous than homozygous calls, an estimate at or below the first-degree bound is `not_assessed`: a child whose caller
  missed 30 % of its heterozygous sites reads as unrelated to its father. An estimate still in the first-degree or
  duplicate range is given, as a lower bound.
- **A strongly negative estimate is not "unrelated".** Unrelated people of different continents measured down to
  −0.18; below −0.4 the two files do not describe the same positions (two reference builds, chromosomes named
  differently), and the pair is `not_assessed` with that reason.

The mask is fetched on first use for any pair, exomes included.

A pair is also `not_assessed`, with the reason, when fewer than 2,000 informative sites could be read, when the two
samples are on different reference builds or either names none, when either is not human, or when a sample has no
record of the positions its quality filter set aside (prepare it again).

## Measured on public data (2026-12-25)

Genome in a Bottle samples, public and CC0: nine 100x exomes on one capture kit (IDT xGen) called by DeepVariant 1.0
and by GATK4, and five 30x whole genomes called by DeepVariant 1.0. HG001's parents are NA12891 and NA12892, HG002's
are HG003 and HG004, HG005's are HG006 and HG007.

| Input | Pairs | Parent and child (6 expected; 2 among the genomes) | Every other pair |
|---|---|---|---|
| 9 exomes, DeepVariant, no regions | 36 | 6 named; kinship 0.241 to 0.253, opposite share 0.0008 to 0.0027 | unrelated; kinship −0.175 to −0.002, opposite share 0.075 to 0.122 |
| the same with the kit's BED | 36 | 6 named; 0.241 to 0.254, 0.0004 to 0.0021 | unrelated; −0.175 to 0.000, 0.074 to 0.120 |
| 9 exomes, GATK4, no regions | 36 | 6 named; 0.241 to 0.252, 0.0010 to 0.0030 | unrelated; −0.159 to 0.006, 0.073 to 0.119 |
| 5 whole genomes (HG001 to HG005) | 10 | 2 named; 0.244 and 0.249, 0.0008 and 0.0010 | unrelated; −0.148 to −0.016, 0.082 to 0.118 |

With family labels imported from a pedigree file for the nine DeepVariant exomes, all 36 pairs read `agrees`.

Exomes beside whole genomes (no regions, read from the exome's side): HG002's exome against HG002's genome 0.498
(DeepVariant exome) and 0.494 (GATK4 exome), named the same person; HG003's exome against HG003's genome 0.498;
HG002's exome against the genomes of HG003 and HG004 0.246 to 0.251, parent and child; HG003's exome against
HG002's genome 0.251, parent and child; against HG004's genome −0.001 and HG005's genome −0.09, unrelated. One
person's exome by two callers: 0.495.

Two callers in one pair (each child's exome by GATK4 beside its parents' by DeepVariant, no regions): without the
mask the six parent and child pairs read kinship 0.221 to 0.238 with an opposite share of 0.0053 to 0.0077, three
of them over the cut of 0.006, and those three are named *parent and child, or full siblings*; with the mask the
share is 0.0018 to 0.0041 and all six are parent and child (kinship 0.235 to 0.247). Before the lower-bound rule
the three read "full siblings". These files' typical depth is 69 to 72 and their heterozygous to homozygous ratio
1.30 to 1.80.

**Whole genomes by four callers (2026-12-29).** HG002 and his parents HG003 and HG004, 30x, each called by DeepVariant
1.0, GATK4, Strelka2 and Octopus (Google's public call sets on GRCh38): twelve files, 66 pairs, the mask applied. Every
pair is named as it is, and every reading is clean (no lower bound).

| Pairs | One caller for both files | Two callers |
|---|---|---|
| Parent and child | 8 of 8; kinship 0.242 to 0.249, opposite share 0.0008 to 0.0023 | 24 of 24; 0.233 to 0.246, 0.0017 to 0.0042 |
| The two parents, unrelated | 4 of 4; −0.016 to −0.007, 0.080 to 0.082 | 12 of 12; −0.021 to −0.012, 0.081 to 0.083 |
| One person's two files | none | 18 of 18 named the same person; 0.485 to 0.496, 0.0013 to 0.0040 |

A second caller lowers a parent and child's kinship by about 0.01 at most and can double the opposite share. The largest,
0.0042 (GATK4 beside Octopus), stays under the cut of 0.006. One family of one ancestry at one depth: siblings and more
distant relatives by mixed callers are not measured.

The two public genomes of the app's example cohort (Zenodo 18370498 and 19487816): kinship −0.028, unrelated, on
4.3 million sites.

Full siblings, second-degree and third-degree relatives were not measured on public data: no public sample set at
hand holds them. They are covered by the simulated families of the tests (crossovers drawn per meiosis, the truth
computed from the simulation). The lead ran the estimate on a private family with siblings; its figures are not
kept in the repository.

**Time**, on two cores of a shared compute node, nothing cached: five whole genomes, 10 pairs, 49 s; four whole
genomes and three exomes, 21 pairs, 34 s; nine exomes, 36 pairs, 6.5 s; two whole genomes, one pair, 9 s. Nearly
all of it is reading each file once (about 10 s a genome, under a second an exome); a pair of genomes takes well
under a second. Seven whole genomes, 21 pairs, nothing cached: 46 s on four cores (the lead's run). A stored pair
is read back without opening the files (nine exomes, 36 stored pairs: 4 s, most of it start-up).

## Family labels

Five fields of a sample's details (`GET` / `PATCH /api/samples/{user}/{sample}/details`), stored with the other
details on the sample's `user_vcf_source` record. A record written before them reads as empty. The sample listing
(`GET /api/samples`) carries `family_id` and `family_role` on each entry. A save of the old web UI's sample form
keeps all five.

| Field | Meaning |
|---|---|
| `family_id` | free text; samples of one family share it |
| `family_role` | `father`, `mother`, `child`, `sibling`, `grandparent`, `other_relative`, `unrelated`, `unknown`, or empty |
| `family_note` | free text beside the role |
| `father`, `mother` | the parent's sample id (`user/sample`), or empty: pedigree links, as in a PED file |

A parent link is checked when it is saved, and refused with 422 and the reason: a sample as its own parent, one
sample as both parents, a parent that is no sample of this installation, a link that would make the sample its
own ancestor.

**A disagreement is shown in red, so it must be one a correct family cannot produce.** The rules are built to
that.

*What the labels expect* (`family.expected_relation`). Where either sample is placed by a link (it names a
parent, or another sample names it as one), only links speak: one linked as the other's parent (parent and
child), the same father and mother (full siblings), exactly one parent in common with all four named, or a
parent's parent (second degree), the father and the mother of one child (unrelated). What the links do not say
is unknown and is not checked: an uncle and a nephew, cousins, two children who share a father where no mother
is named. Roles are read only for two samples no link places, and say one thing: a father or a mother with a
child of the same family id is parent and child. Two children of one family (full siblings, half siblings or
cousins), a grandparent, two different family ids (two branches of one family) expect nothing.

*What meets a label* (`family.COMPATIBLE`):

| Labelled | Met by an estimate of |
|---|---|
| parent and child | parent and child; parent and child, or full siblings |
| full siblings | full siblings; parent and child, or full siblings |
| second degree | second or third degree |
| third degree | second or third degree, unrelated |
| unrelated | unrelated, third or second degree (a couple may be distant relatives) |
| the same person | the same person |

Agreement is `agrees`, `disagrees`, `no_label` (no label decides the pair) or `not_assessed`. An estimate *closer*
than the label (labelled unrelated, the DNA says parent and child; one file under two names) is a disagreement on
any reading: no fault in a file makes two people look more related. An estimate *lower* than the label is
`not_assessed`, "not contradicted", wherever a fault in a file could explain it:

- on a lower-bound reading, always: two exomes of different kits read a true parent and child as unrelated;
- **against a label of parent and child or full siblings, unless the reading is the one another person's file
  gives**: an estimate of unrelated *and* an opposite-homozygote share of 0.06 or more (`DIFFERENT_PERSON_MIN_IBS0`).
  Full siblings, second or third degree under a parent-and-child label never disagrees. Nothing in a file proves
  how completely it was read: HG002's public genome with 10 %, 20 % and 30 % of its heterozygous calls removed,
  still stating a depth of 30, reads full siblings, second degree and third degree with his father (kinship 0.201,
  0.141, 0.064), with an opposite share of 0.010, 0.020 and 0.031. Unrelated people read 0.073 to 0.087 within one
  ancestry and up to 0.12 across two. The cut of 0.06 is about twice the worst damaged true pair and under every
  unrelated pair measured. (With 40 % removed the file has fewer heterozygous than homozygous calls and is refused
  as doubted.)

A disagreement is worded plainly, "labelled parent and child, DNA says unrelated".

`pipelines kinship import-pedigree FILE --user U` labels a user's samples from a PLINK `.fam`, `.ped` or `.psam`
file. A person is matched to the sample of that name, else of that subject id, else the one sample whose name starts
with the id and a dot. A person with two candidate samples is left unlabelled and named, as is one whose links in
the file cannot be (a cycle). The role written is for a reader: father or mother when a matched sample names the
person as one, child when one of the person's parents is matched.

## Where it shows

- `pipelines kinship pairs SAMPLE_DIR SAMPLE_DIR... [-l NAME ...] [--regions BED] [--force]` prints the pairs table
  and exits 1 when a label and the DNA disagree. For samples of this app it is a run of the Dagster job
  `estimate_kinship_job`; with `--regions` the pairs are in that run's log and stored nowhere else. Folders elsewhere are
  read without a run.
- `GET /api/kinship/vocabulary`: the roles, relations and agreement values with their words.
- `GET /api/users/{user}/cohorts/{cohort_id}/kinship`: every pair of the cohort's members as stored, computing
  nothing. `{cohort_id, members, disagreements, pairs}`; each pair carries `a`, `b` (sample ids), `status`
  (`computed`, `not_assessed`, `not_computed`), `reason`, `estimated_relation`, `estimated_relation_words`,
  `kinship`, `ibs0`, `sites`, `expected_relation`, `expected_relation_words`, `expected_from` (`pedigree_links`,
  `family_roles` or empty), `agreement`, `agreement_words`, `region`, `notes`, `computed_at`.
- `POST` on the same path, body `{"force": false}` or none: 202 with a job of kind `kinship` (followed at
  `/api/jobs/{id}` like any job), run in a worker process as one run of the Dagster job `estimate_kinship_job` for the
  whole group (its id is the job's `run_id`). A file nothing has read yet is read first. A member whose file is not on
  this machine, or cannot be read, is left out with its reason; the job is `partial` when somebody was left out or a
  pair could not be assessed. 400 with fewer than two members on this machine, 403 on the public demo.
- The comparison report: *How the people are related, by their DNA* under *Who is compared*, with the labelled
  relation beside the estimate when any sample is labelled, and a warning at the top of the page when they
  disagree. **The report reads what is stored and estimates nothing**: a pair nobody has estimated for these files
  shows as *not estimated yet* (run the cohort's Relatedness or `pipelines kinship pairs` first), and no fault in
  a stored pair or a label stops the report; at worst it is written without the table.

A pair's result is stored under the sample whose folder sorts first, in `kinship/`, keyed on both normalized files
(size and modification time) and the estimator's version, so it is computed again when either file is prepared
again. The stored text carries no names; each reader's own are put in. A stored file that cannot be read (cut
short, an older shape) is a pair not computed. A run with `--regions` is neither read from nor written to that
store. Each pair also carries `lower_bound`.

## What the estimate cannot do

- **It is not a paternity test.** It says how much two files share, with the faults of two files; nothing about a
  person should be decided from it.
- **Ancestry shifts it.** KING-robust assumes the two people come from one population. Two unrelated people of
  different continental ancestry read clearly negative (−0.09 to −0.18 here), and relatives of mixed or different
  ancestry read lower than they are: a true second-degree pair can read third degree or unrelated.
- **A file that looks sound and is not.** The checks on a file are its stated depth and its balance of
  heterozygous to homozygous calls. A file that states a good depth and still misses a tenth of its heterozygous
  calls is read as clean, and its relatives read lower than they are: the relation named is then wrong (full
  siblings, second or third degree for a true parent and child). It is not shown as a disagreement with a
  first-degree label; against a label of second or third degree a lower clean estimate still is.
- **Capture kits are unknown.** Two exomes of different kits, read without regions, look less related than they
  are. The pair is a lower bound and never contradicts a label by reading low, but its relation is still named.
- **Read from one side** (an exome beside a genome), the estimate assumes equal heterozygosity. Between people of
  very different ancestry that shifts it (HG002's exome against HG005's genome: −0.09, against −0.14 genome to
  genome); the relations named on the public data were the same.
- The sex chromosomes and the mitochondrial genome are not read, so the estimate cannot tell a father from a
  mother, or which of parent and child is which.
- Relatives beyond the third degree read as unrelated. Parents who are themselves related shift a child's figures.
- Human samples on one named reference build only.
