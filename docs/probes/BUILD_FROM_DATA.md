# Can the genome build be told from the rows of a VCF that does not name it?

A trial by `pm-winternewt`, 2026-12-25, for [#57](https://github.com/dna-seq/just-dna-lite/issues/57) and R11 of
[RESEARCH.md](../RESEARCH.md). Code at 960193a, format 0.13.1, just-vcf 0.2.2, the 19 default modules.

**Short answer: yes, on simulated genomes, with a table of about 0.8 MB. And the fault it would end is worse than #57 says.**

**Simulated people only.** Three people were drawn from public allele frequencies, about 5 million rows each. No real
person's file was read. That leaves unproven: a caller's own errors, rare private variants, neighbouring variants
inherited together, and how the counts differ by ancestry.

## What happens today

A GRCh37 file whose header names no build is read as GRCh38. Mean over the three people, results read from the file:

| Module | True results | False results shown | True results lost |
|---|---|---|---|
| pathogenic | 3.3 | **31.3** | 3.3 |
| cancer | 0 | **10.3** | 0 |
| cardio | 0 | **5.3** | 0 |
| coronary | 169 | 0.3 | 169 |
| all others with variant rows | 2,779 | 0 | 2,753 |

- **141 of the 142 false rows, over the three people, say pathogenic or likely pathogenic.** They are about 32 different
  variants a person; one variant can stand in two modules.
- **Why these modules:** they list many rare variants, so a common variant of the other build often lies at the same
  number with the same letters. The join's check of `ref` cannot see it, because the letters do agree.
- **About 99 % of the true results are missing.** Gene pairs gave no false result; some turn *not assessable*.
- An exome gave 3, 0 and 0 false rows; a small gene panel none.
- A true GRCh38 file without its header loses its inferred results (3,205 rows for the first person) and two gene results.

Three of the false findings, checked against Ensembl's own two servers the same evening. Each pair shares one number:

| Shown as | At, on GRCh38 | What the person really has there, on GRCh37 |
|---|---|---|
| rs869025584, Hurler syndrome, pathogenic, three stars | 4:1001742 T>C | rs10018140, C in about two thirds of people |
| rs63751711, Lynch syndrome, pathogenic, three stars | 3:37012099 G>A | rs11718237, A in about 22 % |
| rs786201058, CDH1 stomach and breast cancer, pathogenic, three stars | 16:68738324 G>T | rs11640736, T in about 47 % |

**Mitochondrial rows are a case of their own.** hg19's `chrM` is another sequence than the one GRCh38 uses. A `chrM
12706 T>C` row written with one letter gives "Leigh syndrome, likely pathogenic". None of the three ways below looks at it.

## Three ways to tell

- **A. The reference store:** the share of rows whose REF is each build's own base.
- **B. The installed modules:** the same share, at the positions the modules list.
- **C. A small shipped table** of common variants with their place and letters in both builds: how many rows hit it under each.

| File | A: share fitting 38 / 37 | B: share fitting 38 / 37 | C: hits on 38 / 37, 100,000 sites |
|---|---|---|---|
| GRCh38 genome | 1.000 / 0.253 | 1.000 / 0.310 | 70,804 / 23 |
| GRCh37 genome | 0.255 / 1.000 | 0.357 / 0.996 | 22 / 70,804 |
| GRCh37 lifted to GRCh38 | 1.000 / 0.253 | 1.000 / 0.294 | 70,696 / 26 |
| hg18, T2T, shifted or random positions | 0.23 to 0.25 on both | 0.12 to 0.30 | 78 at most |
| half and half | 0.625 / 0.629 | 0.938 / 0.937 | 35,375 / 35,444 |
| 90 % GRCh38, 10 % GRCh37 | 0.925 / 0.329, **said 38** | 0.992 / 0.688, **said 38** | 63,730 / 7,097 |
| GRCh37 with its REF rewritten from GRCh38 | 1.000 / 0.256, **said 38, wrong** | 1.000 / 0.257, **said 38, wrong** | 59 / 17,486 |

"Said" applies just-vcf's two limits for chip tables (a share of at least 0.60, 0.20 above the next). The trial set none of its own.

| | A | B | C, 100,000 sites |
|---|---|---|---|
| Rows needed (300 random cuts per build) | 30, the smallest tried | unreliable even at 10,000 | 1,000; at 300, 3 of 600 cuts had no hit |
| Wrong and sure of it | the rewritten file; uneven mixes | those, and chance on under 5 scored rows | none seen; a mix shows as hits on both |
| Must be installed | 2.2 GB | the modules, and a 285 KB chain | a file of 799 KB |
| Time, peak memory | 53 s first, then 22 s; 1.0 GB | 13 s; 0.4 GB | 2 s; 0.4 GB |

Smaller tables need more rows: 20,000 sites (164 KB) need 3,000 rows, 5,000 sites need 10,000. A table of 20,000 sites
inside genes (155 KB) gave 76 hits on a panel of about 250 rows and 14,131 on an exome.

**just-vcf refuses to do this for a VCF, and its reason holds here.** Choosing the build by REF makes the later check of
REF confirm the choice. The rewritten file shows it: A is fully fooled. C asks which variants the person has, not which
reference letters the file prints, and still points to GRCh37.

## What this seat proposes to the leads

1. **C, in normalization,** for a human file whose build is unknown, with the 100,000 sites and some inside genes added
   for panels and exomes.
2. **Hits on GRCh37 only:** treat it as a file whose header says GRCh37 (lift it, or refuse with the command to run).
3. **Hits on GRCh38 only:** treat the build as known, which gives inferred results back.
4. **Hits on both, or too few:** still unknown. Then no result may be called pathogenic without a warning beside it.
5. The limits are to be set on real public genomes of both builds with their headers removed, which this trial did not read.

**Rejected:** A, for its 2.2 GB and because a rewritten REF fools it; B, for its chance answers on small files.

**Terms of the table's sources** (read 2026-12-25): gnomAD's data are CC0
([terms](https://raw.githubusercontent.com/broadinstitute/gnomad-browser/main/browser/about/policies/terms.md)), so draw the
shipped table from gnomAD. The trial drew it from the HGDP + 1000 Genomes site list, whose terms were not read. Ensembl's
chain, used for the second place, states no licence in its README; UCSC's chains are for non-commercial use.

## Checked again

This seat ran the first person's GRCh37 genome again through the whole path: the same rows, table and examples, byte for
byte. The three examples were looked up at Ensembl, apart from the trial's own tables. The rest is the trial's report. Scripts and
results are kept on october, outside the repository.
