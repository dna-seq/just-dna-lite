# Genom Austria: the project's 2015 files against our new ones

Each of the 23 people is compared with themselves. Genom Austria published a variant file for every genome in 2015
(older genome build GRCh37, called with GATK). just-pipelines made new files from the same sequencing reads (GRCh38,
called with DeepVariant). Both went through the same app code (d68c0ebc); the app moved the 2015 files to GRCh38 itself.

## Result

**Where both files have a genotype, they agree almost always: 70,745 of 70,799 single letters (99.9%) and 900 of 911
insertions and deletions (98.8%).** The larger difference is in what is missing: 2,353 genotypes are in one file only,
mostly because the app's quality filter dropped the call on the other side.

The comparison covers the 283,745 positions read by the app's 19 default modules, and counts a position for a person when
at least one file has a change there.

| | Single letters | Insertions and deletions |
|---|---|---|
| Both files, same genotype | 70,745 | 900 |
| Both files, different genotype | 54 | 11 |
| Only in the 2015 file: our new call was filtered out | 882 | 121 |
| Only in the 2015 file: no record in the new file | 97 | 20 |
| Only in the new file: the 2015 call was filtered out | 686 | 79 |
| Only in the new file: no record in the 2015 file | 444 | 24 |

134 of the 900 insertions and deletions are the same change written in two ways.

## What the differences are

- **The 54 different single letters** are mostly a question of one letter or two. In 50 of them the rarer letter stands
  in under 15% of the original GRCh37 reads. By those reads 29 are nearer to the new file and 25 to the 2015 file, so
  neither file is better here. Four of the 25 are one position, 10:17847614. For PGA1 our new alignment has 21 reads with
  the second letter there and the old alignment has none, so the alignment itself differs.
- **Our calls that the filter dropped** were mostly right. This run used the quality limit of 20. 977 of the 1,003
  dropped calls name the same genotype as the 2015 file. The limit of 15, in the app since 2 January 2027, returns 693 of
  them, and 677 of those 693 agree with the 2015 file.
- **The 2015 calls that the filter dropped** mostly had fewer than 10 reads (714 of 765).
- **The reference letter changed between the two builds.** At 18 positions, which make 198 of the 444 single letters
  missing from the 2015 files, the GRCh37 reference already holds the letter that counts as a change in GRCh38. A
  GRCh37 file then says nothing about a person who has two copies of it. One of these positions is in CYP2C19
  (rs3758581, 20 of 23 people), a gene that matters for medicines. This affects every GRCh37 file, and the app
  reports such a position as not read.

## Results in the report

This run reads three modules: lactose tolerance, skin and looks, and thrombophilia.

| | Results |
|---|---|
| Same genotype and same text from both files | 6,929 |
| Different | 7 |
| Only from the 2015 file | 69 |
| Only from the new file, read from it | 100 |
| Only from the new file, inferred as two reference copies | 7,189 |

The app never infers from a file it moved from GRCh37, so the last row is expected.

| Person | Variant | New file | 2015 file | Original reads |
|---|---|---|---|---|
| PGA1 | rs62445286 | A/A, inferred | A/C | 30 A, 16 C |
| PGA15 | rs705705 | G/G, inferred | C/G | 17 G, 3 C |
| PGA16 | rs67766926 | C/C, inferred | C/G | 23 C, 2 G |
| PGA15 | rs9492790 | A/C | C/C | 28 C, 3 A |
| PGA23 | rs37776 | C/T | T/T | 13 T, 1 C |
| PGA3 | rs4759420 | C/C | C/G | 33 C |
| PGA6 | rs11032074 | A/G | A/A | 13 A, 1 G |

**One inferred result is wrong.** PGA1 has both letters at rs62445286: our own new alignment also shows 30 A and 16 C.
DeepVariant could not decide there, and just-pipelines leaves undecided places out of the final file, so the app read the
missing record as two reference copies. The two other inferred
results in the table cannot be settled with so few reads of the second letter. In 25 other cases the 2015 file does
state the genotype the app inferred, and all 25 agree. 23 of them are Factor V Leiden (rs6025), where nobody has the
risk letter.

## Inferred results against the caller's full files

DeepVariant also writes a full file per person that says, for every stretch of the genome, whether it saw the reference,
a change, or could not decide. All 7,217 inferred results of the 23 people were looked up there (28 of them are also in
the 2015 files).

| What the full file says | Inferred results |
|---|---|
| Two reference copies | 7,196 (99.7%) |
| Could not decide, with reads of a second letter | 6 |
| Could not decide, no change seen | 8 |
| No line | 7 |

The six are rs62445286 (PGA1) and rs116400099 (PGA5, PGA20, PGA21, PGA22, PGA6). A final file that kept undecided places
would stop the app from inferring at them.

The same lookup explains the 117 genotypes that stand only in the 2015 file with no record in ours: DeepVariant could not
decide at 57, called two reference copies at 59, and has no line at 1.

## How it was done

- The rules were written down before any result was read. Two things were added afterwards: recognising one insertion or
  deletion written in two ways, and reading all 54 single letters instead of the first 30.
- A genotype is the set of letters called, after the app's quality filter. A man's single X copy equals two copies of
  the same letter.
- The original reads were counted in the project's GRCh37 alignment (base quality 13 or more, mapping quality 20 or
  more). A letter counts as present from 20% of the reads on, a limit chosen when the reads were looked up. The 11
  different insertions and deletions were not looked up in the reads.
- The GRCh37 reference letters come from Ensembl's GRCh37 server.

## What it does not show

- Both files come from the same sequencing reads, so agreement says nothing about sequencing errors.
- The 2015 file is not the truth. A difference says that one of the two is wrong, not which.
- The 7,189 inferred results with no usable call in the 2015 file rest on DeepVariant's full file alone, which comes from
  the same reads.

Read counts for every difference: [genom_austria_2015_files_2027-01-02.csv](genom_austria_2015_files_2027-01-02.csv).
