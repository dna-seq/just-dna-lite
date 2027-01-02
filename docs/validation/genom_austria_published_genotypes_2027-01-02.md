# Genom Austria: our genotypes against the ones the project published

The [Genom Austria page](https://www.genomaustria.at/unser-genom/) describes findings in each of its 23 genomes, many with
the exact variant and genotype. Here each stated genotype is compared with our call at the same position. Our calls come from
the project's own sequencing reads, aligned again to GRCh38 and called with DeepVariant by just-pipelines.

## Result

**370 of 379 stated genotypes agree with our calls. In the other 9 the page's text is wrong.** In all 9 the original
reads and the project's own variant files support our call and not the page.

| | Genotypes |
|---|---|
| Stated on the page, one answer per person and variant | 380 |
| Not compared: NCF1 deletion rs273585651 (PGA12), not in our Ensembl snapshot under that id | 1 |
| Compared (131 variants, 23 people) | 379 |
| Same genotype | 370 |
| of these, no record in our file, which was taken as two reference copies | 5 |
| Different | 9 |

## The nine differences

| Person | Variant | Page | Our call | Original reads | Project's variant file |
|---|---|---|---|---|---|
| PGA1 | rs10830963 | G/G | C/G | 28 G, 24 C | C/G |
| PGA1 | rs944289 | T/T | C/T | 29 T, 25 C | C/T |
| PGA1 | rs6152 | A/A | G (no record) | 30 G | no record |
| PGA16 | rs10491924 | G/T | G/G (no record) | 33 G | no record |
| PGA17 | rs1333049 | C/C | C/G | 21 C, 14 G | C/G |
| PGA18 | rs279585 | G/G | G/T | 12 G, 15 T | G/T |
| PGA23 | rs2070744 | T/T | C/T | 16 T, 21 C | C/T |
| PGA23 | rs5848 | A/A | C/C (no record) | 30 C | no record |
| PGA23 | rs33978901 | C/T | C/C (no record) | 30 C, 1 A | no record |

## How it was done

- **What counts as stated** was fixed before any genome was read: a genotype that opens its line on the page, or follows only
  other genotypes. Genotypes inside explanations ("people with C;C have ...") are left out. So are three positions the
  page gives with two or more genotypes: rs4988235 and rs182549 for PGA4, rs1057910 for PGA22.
- **Positions** come from the local Ensembl snapshot by rsID.
- **Strand**: 62 of the 370 agree only when read on the other DNA strand, as the page often follows dbSNP's older orientation.
  Each is at a site whose common letters cannot be confused with their strand partners.
- **A man's single X copy** is printed twice on the page (A;A) and once in our file (A); this counts as the same.
- **Three insertions and deletions** (rs80338939, rs2066847, rs80356491) were matched by hand.
- **The original reads** at the nine differences were counted in the project's b37 alignment (base quality 13 or more, mapping
  quality 20 or more).

## What it does not show

- It says nothing about sequencing errors: both sides come from the same reads.
- It tests the files that go into the app, not the report's text. Every compared record passes the caller's filter and has a
  depth of 10 or more, so the app's quality filter keeps it.
- The published findings were chosen because they looked interesting, so they are not a random sample of the genome.

Every row: [genom_austria_published_genotypes_2027-01-02.csv](genom_austria_published_genotypes_2027-01-02.csv).
