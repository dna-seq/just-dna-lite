# GRCh37 files: the lift to GRCh38

Every annotation path reads GRCh38 positions. A VCF on GRCh37 is lifted to GRCh38 when it is normalized; a
file on any other build is refused with its reason. What the lift reads, why this chain, and how well it
does on a public genome.

## Setting it up

```bash
uv run pipelines prepare-liftover            # chain + both assemblies, about 2.2 GB on disk
uv run pipelines prepare-liftover --check    # say what is missing, fetch nothing
uv run pipelines prepare-liftover --fasta GRCh37=/path/Homo_sapiens.GRCh37.dna.primary_assembly.fa.gz
```

It puts in place only what is missing, so running it again does nothing:

- **The chain**: Ensembl's `GRCh37_to_GRCh38.chain.gz` (285 KB), under `<cache>/liftover/`, checked
  against its pinned SHA-256 every time it is read.
- **The reference store**: just-vcf's refget store (`JUST_VCF_REFERENCE_DIR`, else
  `<cache>/just-vcf/reference`) with one GRCh37 and one GRCh38 collection, about 1.1 GB each. The source REF
  of every row is read from GRCh37 before the lift, and the lifted REF from GRCh38 after it. GRCh37 is
  Ensembl's primary assembly (870 MB download, deleted once stored); GRCh38 is the FASTA the predictions
  read (`pipelines predict fetch-reference`), kept.

Until it has run, a GRCh37 file is refused at normalization with the command to run, never read as GRCh38.

## What a lifted sample looks like

- Positions, REF and ALT are GRCh38's. Where GRCh38's base is one of the row's ALTs, REF and that ALT swap
  and the genotype follows, so a `0/1` can become `1/1` or `0/0` (on HG002, 14,858 of 4 million rows).
- Rows the chain cannot carry are left out and counted by reason in the sample's facet record
  (`user_vcf_facet.json`, `liftover.unlifted_reasons`): about 0.18% on HG002 (7,314 of 4,033,796).
- Restoration (reading a missing call as the reference genotype) is off for a lifted sample: a row the
  chain could not carry is missing without being a reference call.
- Indels are not left-aligned on GRCh38 after the lift, so an indel in a repeat may be spelled at another
  place than a GRCh38 caller would put it. Position-joined modules then miss it; rsID-joined ones do not.

## Why Ensembl's chain, not UCSC's `hg19ToHg38`

The store's GRCh37 is Ensembl's, whose mitochondrion is the rCRS (`MT`, 16,569 bases), the same sequence as
GRCh38's. Ensembl's chain maps `MT` base for base. UCSC's maps hg19's `chrM`, a different sequence of 16,571
bases, so just-vcf refuses its `MT` block (the sizes differ) and every mitochondrial row of a b37 file is
left behind. A file that itself states hg19's 16,571-base `chrM` is left behind under either chain: its REF
cannot be read from the store. So is a `chrM` or `MT` whose length the file does not state, since nothing then
says which mitochondrial sequence it is.

On the nuclear genome the two were compared before choosing, with the order of what counts decided first:
wrong placements, then the mitochondrion, then rows lifted.

**GIAB HG002 v4.2.1**: the GRCh37 benchmark VCF (4,033,796 rows) lifted through each chain, against the
GRCh38 benchmark VCF (4,048,342 rows), counting lifted rows inside the GRCh38 benchmark regions. No quality
filter. Measured 2026-12-11 with `scripts/liftover_ground_truth.py`.

| | Ensembl | UCSC |
|---|---:|---:|
| rows lifted | 4,026,482 | 4,028,530 |
| inside the GRCh38 benchmark regions | 3,857,501 | 3,859,375 |
| same position, alleles and genotype as GRCh38's benchmark | 3,843,952 | 3,846,465 |
| SNV at a place GRCh38's benchmark has no call | 43 | 195 |
| SNV, another call at the same place | 21 | 24 |
| indel at a place GRCh38's benchmark has no call | 1,905 | 1,743 |
| indel, another call at the same place | 506 | 419 |
| hom-ref after a REF/ALT swap (a benchmark never lists one) | 11,074 | 10,529 |
| mitochondrial rows (not in this benchmark) | kept | all left behind |

Rows left behind, by just-vcf's reason (Ensembl / UCSC): no chain block 5,908 / 3,097; span runs off a block
750 / 1,306; allele not a base sequence 516 / 516; source REF disagrees with GRCh37 53 / 53; target REF is none
of the alleles 46 / 16; gap inside the change 41 / 80; UCSC only: target contig not in GRCh38's collection
191, split across chains 6, gap too large 1.

Rows that do not match the GRCh38 benchmark are nearly even (2,475 against 2,381 of 3.86 million), and most
are indels. Only some of those indels have a GRCh38 benchmark call within 50 bases (376 of 1,905 through
Ensembl's chain, 488 of 1,743 through UCSC's), so most are not explained by the lift spelling an event at
another place; the two benchmarks were built separately for each build. Among SNVs, where the spelling is
unambiguous, Ensembl's chain misplaces a quarter as many. UCSC's lifts 2,048 more rows (0.05%): its chain
covers stretches of chromosomes 17, 10, 15 and 6 that Ensembl's has no block for. The mitochondrion decides.

To repeat: download the three GIAB files named in the script's docstring, run `pipelines prepare-liftover`,
then `uv run python scripts/liftover_ground_truth.py GIAB_DIR OUT_DIR STORE CHAIN_DIR` (CHAIN_DIR holding
both chains). A rerun over the same OUT_DIR reuses the normalized parquets and reproduces `summary.json`.
