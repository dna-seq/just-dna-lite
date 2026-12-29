# Genotyping-chip files as samples

What happens to a raw download from 23andMe or AncestryDNA between the file and the report, as of 2026-12-25,
and what a chip costs against a sequenced genome. The rules for the code are in CLAUDE.md, "Genotyping-chip
files"; this page is what was measured.

Each statement is marked **measured** (run here, on the files named) or **assumed** (reasoned, not run).

## What is accepted

`GET /api/samples/formats` lists it (`just_dna_pipelines.input_formats`).

| Format | Kind | File names | State |
|---|---|---|---|
| VCF, every layout just-vcf loads | sequencing | `.vcf`, `.vcf.gz` | As before |
| 23andMe raw data download (`23andme`) | chip | `.txt`, `.txt.gz`, the `.zip` as downloaded | Measured end to end on a v4 export; a v5 export normalized only |
| AncestryDNA raw data download (`ancestrydna`) | chip | `.txt`, `.txt.gz`, the `.zip` as downloaded | Measured end to end on a V2.0 export; a V1.0 export normalized only |

A file is recognised by its content, through just-vcf's `sniff`, never by its name: a `.txt` that is not a
genotype file is refused with a sentence, at upload and again at normalization, and a text file left in an input
folder is not listed as a genome. just-vcf loads more chip layouts (FamilyTreeDNA, Living DNA, Genes for Good, an
Illumina final report, a 23andMe layout whose preamble was removed). Each is refused by name ("has not been run
with yet") until it has been run here: none of them has been.

## The files measured

**The files are one openSNP person's, not the Personal Genome Project's.** One person from the openSNP archive of
2025-04-07 (public, CC0), who gave three files: a 23andMe export
(601,802 rows, build 37, chip inferred by just-vcf as v4), an AncestryDNA export (664,429 rows, build 37.1,
array version V2.0 as its header states) and a whole-genome VCF (4,657,441 records, GATK HaplotypeCaller, hg38).
All three were annotated with the 18 modules the store serves by default, in a private instance, first at commit
`7a4b5fc` and again, with every number on this page recomputed and equal, at `c73b7bb`, before the review fixes of
2026-12-25 (see "After the review"); each report passed `pipelines check-report` (4,874, 6,039 and 28,433 checks, 0 failed; the table
widths are not assessed on a machine without Chromium).

The Personal Genome Project's chip exports, which were to be the test files, could not be fetched: the site's
certificate does not name its own host (see "Not done").

## From the file to the normalized genome

just-vcf reads the file (`just_vcf.load`) and says it is an array (`callset_type: array`). Then, for a chip only
(`normalization._chip_calls`):

1. **The reference letter of each position is read from the reference genome** (`just_vcf.resolve_ref`): a chip
   file states only the person's letters. So a chip needs `uv run pipelines prepare-liftover` even when it is
   already on GRCh38. Measured.
2. **A GRCh37 file is lifted to GRCh38**, as a GRCh37 VCF is. Every 23andMe v3 to v5 and every AncestryDNA file
   states build 37. An export on build 36 (23andMe before 2012) is refused. Refusal assumed, from a synthetic file
   with no build the store holds.
3. **A genotype equal to the reference is kept as a row.** In a VCF of variants a position like that has no
   record; on a chip it is a result the chip read, and it is most of the file. The engine matches a module's
   reference row against it as a called result, never an inferred one. Measured (synthetic and real).
4. **One row per position.** Several probes at one position are one row when they agree, and no row when they
   disagree (the position then counts as read and not clear). Measured: 1,480 probes merged on the 23andMe file,
   3 on the AncestryDNA file, no position with disagreeing probes on either.

What each file lost on the way (measured):

| | 23andMe v4 | AncestryDNA V2.0 |
|---|---|---|
| Rows in the file | 601,802 | 664,429 |
| No result from the chip (`--`, `0 0`) | 5,161 | 1,844 |
| Insertion or deletion written as a code (`I`, `D`), not read | 3,998 | 8,059 |
| Mitochondrial rows with a result, not read | 4,753 | 218 |
| Lifted to GRCh38 | 586,496 | 652,646 |
| Not lifted: no chain block there | 831 | 916 |
| Not lifted: the GRCh38 letter is neither of the person's | 563 | 702 |
| Not lifted: a contig the chain does not cover | 0 | 44 |
| Probes merged into another's row | 1,480 | 3 |
| Positions kept | 585,016 (97.2 %) | 652,643 (98.2 %) |
| of which the reference genotype | 316,515 | 339,528 |
| of which one letter (one copy: X and Y of a male file) | 19,067 | 0 |

- **Strand.** Both vendors say their letters are on the plus strand of the stated build. just-vcf checks it on
  heterozygous rows: 0 of 11,852 sampled rows (23andMe) and 0 of 13,097 (AncestryDNA) carry the complement of
  the reference letter instead of the letter; no heterozygous row of either kept file lacks the reference letter.
  The file-level answer is "forward". One probe can still be wrong: one 23andMe internal probe (`i6007238`)
  reads the complement of what the genome and the other chip read there. Measured.
- **Indel codes.** A chip writes an insertion or deletion as `I` or `D`. just-vcf turns the code into bases only
  with the chip maker's own Illumina manifest, which is not shipped (its licence), so every such row is left out.
- **Mitochondrial DNA of a 23andMe file is lost whole.** just-vcf leaves REF unread "on contig(s) the GRCh37
  label cannot vouch for without a stated length: MT": two mitochondrial sequences go by the name of build 37,
  and the file does not say which it uses. Upstream's to settle; see "Upstream".
- **One copy.** 23andMe writes one letter where a man has one copy (X, Y); AncestryDNA writes the same letter
  twice. Each is kept as written in the sample's table, and a module's row is found from either form
  (`hf_logic._as_module_writes_one_copy`, 2026-12-29); until then a man's X results were missing from every module
  on a 23andMe file. Gene-pair results (`phenotype_caller`) still need two letters.
- **The quality filter** has nothing to judge on a chip, which states no FILTER, depth or quality: the FILTER list
  is not applied, and the thresholds abstain where a record states nothing (`unstated_metrics: keep`). All
  585,016 and 652,643 rows were kept, and counted as `kept_depth_unstated` and `kept_qual_unstated`. Measured.

## What a module sees

Nothing is inferred for a chip (`restoration.chip_refusal`): a position the file does not list was not tested.
Of the 387,620 positions the 18 modules look at (most of them in the three ClinVar panels), measured:

| | 23andMe | AncestryDNA | The genome |
|---|---|---|---|
| A module's row matched | 1,047 | 1,253 | 5,801 (its 6,115 rows include 2,987 inferred ones) |
| Read as the reference, which the module has no row for | 20,586 | 29,779 | 0 |
| Read as a genotype the module has no row for | 100 | 141 | 259 |
| Not on the chip, or no result there | 365,887 | 356,447 | – |
| The chip gave a result at | 21,733 (5.6 %) | 31,173 (8.0 %) | |

Outside the ClinVar panels a chip gives a result at about 10 to 30 % of a module's positions (the Big Five
module: 190 of 1,568 on 23andMe, 223 on AncestryDNA; the genome's report has 1,531 of them), and at most of a few
(the drug-response module 112 of 154 on 23andMe, statin response 8 of 9).

## The chips against the genome

**Every position.** Each position a chip gives a result at, against the genome's file (measured):

| | 23andMe (585,016) | AncestryDNA (652,643) |
|---|---|---|
| Both list it, the same genotype | 262,813 | 311,242 |
| One letter on the chip, that letter twice in the genome | 4,361 | 0 |
| Chip reads the reference, the genome lists no variant | 316,273 | 339,353 |
| Agree, together | 99.73 % | 99.69 % |
| Chip reads a variant, the genome lists nothing | 912 | 1,293 |
| Both list it, different genotypes | 425 | 390 |
| The genome read it and its quality filter set it aside | 213 | 357 |
| Another kind of record in the genome (an indel there) | 19 | 8 |

Of the 1,337 23andMe disagreements 370 lie in the HLA region of chromosome 6 (28.5 to 33.4 Mb), which is hard
for any method; of AncestryDNA's 1,683, 15.

**The positions the modules look at.** 23andMe gives a result at 15,473 of them and disagrees with the genome at
14; AncestryDNA at 21,399 and disagrees at 12. Each was read (`read_disagreements.py` of the run), against the
other chip where it tests the position. No read data is here, so the verdict is which files agree, not which
is right:

- 3 where the other chip agrees with the genome, so one chip is wrong: `rs429358` on AncestryDNA, the APOE ε4
  position, where its reading differs from the genome's and 23andMe's and changes five modules' result;
  `rs1229984` on 23andMe; and the complemented internal probe above.
- 1 position where all three differ, counted once for each chip (`rs460897`, in the CFH gene cluster, a
  duplicated region), and 1 where 23andMe reads a variant and both the other chip and the genome read the
  reference.
- 20 that only one chip tests. In 17 the chip reads a variant (10 of them two copies of it) where the genome
  lists nothing, with a genome call 8 to 4,301 bases away, so the genome did read the region. In 3 the chip
  reads the reference where the genome reads one copy of a variant.

**In the reports.** Of the rows the 23andMe report shows as read, 913 of 936 carry the genotype the genome's
report has for the same variant (520 read there, 393 inferred there), 5 carry another, and 18 have no row in the
genome's report. For AncestryDNA: 1,129 of 1,166 the same, 7 different (5 of them `rs429358`, once per module),
30 with no row.

**The ClinVar panels are where a chip misleads.** Of 9 rows the 23andMe report shows in the cancer, cardio and
pathogenic panels, 8 have no counterpart in the genome's report; of 15 on AncestryDNA, 13. A chip is known to be
often wrong about rare variants, and these are rare. The chip report therefore opens its list of disease-causing
variants with a caution, and *How to read this report* repeats it.

## Polygenic scores

A chip is scored on the variants it tested and nothing is assumed for the others
(`module_prs.restores_reference`). With reference restoration left on, as for a whole genome, just-prs filled every
untested variant with the reference genotype and reported a match rate of 93 to 100 % on all 20 scores below.

The 20 scores are the first 20 PGS Catalog ids that have a reference distribution (PGS000001 to PGS000010,
PGS000020, 23, 25, 26, 29, 33, 34, 37, 39, 40). Share of each score's variants found, measured:

| Share found | 23andMe | AncestryDNA | The genome |
|---|---|---|---|
| 90 % or more | 1 | 5 | 20 |
| 60 to 90 % | 3 | 5 | 0 |
| 40 to 60 % | 6 | 2 | 0 |
| under 40 % | 10 | 8 | 0 |

Scored that way, just-prs still gives a percentile, and marks it reliable from about a third of a score's variants
up (it judges by the share of the score's weight found). Against the same person's genome those percentiles were
wrong, on the 23andMe file: type 2 diabetes (PGS000020) from 40 % of the variants, 22 percentile points from the
genome's; Alzheimer's disease (PGS000025) from 32 %, 71 points; type 1 diabetes (PGS000023) from 43 %, 79 points.
A chip's sum is of part of the score, and the reference distribution is of all of it.

So for a chip (`module_prs.chip_percentile`): **under 90 % of a score's variants no percentile is given**, the
row keeps its match rate and says why; from 90 % up the percentile is shown and marked approximate. The 90 % is
just-prs's own bound for a coverage it calls reliable in array scoring (`COVERAGE_TIERS`). At 90 % or more the
chip's percentile was within 10 points of the genome's on four of six scores (coronary heart disease, PGS000010,
on AncestryDNA: the same to a tenth of a point), 11 off on one and 18 off on one (asthma on 23andMe, 93 % found). A module's own floor
(`match_rate_floor`) is applied as before. Of the 23 scores the default modules declare, neither chip report
shows a percentile: 12 are under their module's floor and 11 under the 90 % bound. The genome's report shows 21.

just-prs has a scoring path made for chips (`just_prs.array_scoring.compute_array_prs`: it fills untested
variants from variants in linkage and from allele frequencies). It is not wired into the app; see "Not done".

## Ancestry

Measured on the three files:

| Model | 23andMe | AncestryDNA | The genome |
|---|---|---|---|
| just-prs superpopulation (the report's ancestry match) | none: could not be called | none | called, confidence 0.98 |
| `superpopulation` | not assessed: "does not cover enough of the genome" | not assessed | computed |
| `fine_population` | not assessed: 5,133 of the panel's 51,802 sites (10 %), needs 40 % | not assessed: 7,419 (14 %) | computed |
| `gnomad_mixture` | computed; its largest share 4 points under the genome's | computed; 11 points under | computed, one group |

No model gives a chip a wrong answer without saying so: two say they cannot answer, and the mixture, read from
the markers the file lists only (14,622 and 19,025 of the table's 250,292 markers; the genome 244,798), carries
a note that says the file is a chip, and spreads a few points of the genome's one group over two neighbouring ones. Because no superpopulation is inferred, a chip report does not match results to the ancestry of
their studies, and says that it could not.

## What the report says

- *How to read this report* explains a chip in place of the paragraph on inferred results: how many places the
  file gives a result at, that a place the chip does not test is not in the file and nothing is assumed there,
  how many places gave no result, how many indel codes were left out, the conversion from GRCh37 and what it
  left behind, and the caution on rare variants.
- Each module section says how many of its variants are in the report and why the others are not. For a chip the
  reasons are "your file comes from a genotyping chip, which did not test this place in the DNA or gave no
  result there, so nothing is known here" and "your DNA was read here and shows the common version, and the
  module describes only other versions".
- An empty ClinVar panel says a chip never tested most of the panel.
- No row is marked *inferred*.
- Gene-pair results (APOE, the drug-response genes) are read from the positions the chip lists, reference
  genotypes included; a position the chip lacks is "no result", never assumed. On these files the APOE pair was
  called from both chips, and the AncestryDNA one differs from the genome's because of that chip's reading of
  `rs429358`; the statin-response gene was called from the genome and left undecided on both chips.

## For the new UI

Routes and fields to use (the screens are not built):

- `GET /api/samples/formats`: `id`, `label` ("23andMe export"), `kind` (`sequencing` | `chip`), `vendor`,
  `description`, `file_patterns` (`*.txt`, `*.txt.gz`, `*.zip`), `recognised_by`, `absent_position`. The upload
  control's accepted names and its help text.
- `POST /api/users/{user}/samples`: the same multipart upload. 400 carries the sentence to show in `detail`
  (not a genotype file, a layout not run yet, a name the app does not look at); 409 says either that the file
  name is taken (`replace=true` overwrites) or that the folder already has this sample under another file.
- Each listed sample: `input_format`, `input_kind` (null when the content is none the app knows). A chip sample
  should say so on its card: nothing is inferred for it, and its polygenic scores mostly have no percentile.
- `GET /api/samples/{user}/{sample}/qc`: `input_format`, `input_kind`, `chip` (the counts of the table above),
  `reference_calls`, and `callset_scope` `chip` with its reason. `depth` and `genotype_quality` state nothing.
- Polygenic score cells: a chip's cell under coverage has `percentile` null, `reliable` false, `match_rate`,
  and the reason in `caveat`.
- A GRCh37 chip needs `pipelines prepare-liftover` like a GRCh37 VCF; without it normalization fails with the
  command named.

## After the review (2026-12-25)

An independent review ran odd and hostile files through the path. What changed, each with a test:

- **A VCF written from a chip export is a chip.** just-vcf reads such a file's calls as an array by its header
  (`##source=open_humans_data_processing.twenty_three_and_me…`, `##workflow_type=Illumina_GenotypingToVCF`). It
  was recorded as a sequenced genome, so absent positions were inferred and scores restored. It is now a chip in
  every respect but how it is read. Normalization's version rose to 7, so each sample is normalized once more.
- **Scores saved by the PRS tab** carried just-prs's percentile at any share of a score's variants. The 90 % rule
  is now applied in the tab and where a report reads the saved rows.
- **Every gene-pair result read from a chip ends with a caveat**: one probe per position, no read depth, a single
  position sometimes misread, a lab test confirms. The AncestryDNA file above reads `rs429358` as T/T and so
  reports the reference APOE pair; the call is kept, the sentence is new. "No tested change found" is not said
  when the chip lacks one of the gene's positions.
- **Rows left out, each counted in the record**: a half-call (`G-`), text that is no letter per copy, rows
  just-vcf withholds on a mixed-strand file (they came back after the lift before), letters at a position where
  another probe reads an indel code. One id at two positions is counted and both rows stay.
- **A file whose letters do not fit its stated reference is refused**: over 5 % of heterozygous rows without the
  reference letter, or over half of all rows two copies of another letter. The two real exports read 0 % and
  18 %; a synthetic file shifted by one base, 70 % and more. Files under 10 heterozygous rows or 20 rows are not
  judged.
- **The fine ancestry placement** treats a chip as no whole genome whatever share of its panel the chip lists.
- **A chip-named upload** is capped at 200 MB.

Measured after the fixes, by normalizing the two real exports again (commit `fbe24d7`; not annotated again, so
the module, score and agreement numbers above are from before): the 23andMe file keeps 584,891 positions (125
fewer) and the AncestryDNA file 652,237 (406 fewer). Every position that went is one where another probe reads
an indel code; each is now set aside as read and not clear. Neither file has a half-call, unreadable text, an id
at two positions or a withheld row, and both still read 0 heterozygous rows without the reference letter.

## Upstream

Reports for just-vcf, written as what was run and what came of it. None is worked around here.

1. **A 23andMe build-37 export loses all its mitochondrial rows in `resolve_ref`.** Ran `just_vcf.resolve_ref`
   on a 23andMe v4 and a v5 export (build 37 stated in the header) against a store holding GRCh37 and GRCh38.
   Expected the MT rows read against the store's GRCh37 mitochondrion, or against rCRS. Got "N row(s) left with
   REF unread, on contig(s) the GRCh37 label cannot vouch for without a stated length: MT" (5,095 and 4,157
   rows), and the rows are then left behind by the lift as `ref_unread`. An AncestryDNA V2.0 export loses 224 the
   same way.
2. **`I`/`D` indel codes are not read without a manifest**: on the 23andMe v4 export 3,846 rows left unread as
   `id_orientation_unverified` and 151 for want of a manifest, on the AncestryDNA V2.0 export 8,053. Expected,
   given the manifests' licence; reported for the count.
3. **An array facet's `absence_means` is `unknown`**, the same word a callset of unknown type gets. The app
   decides "not tested" from `callset_type: array` instead. A value of its own for an array would let a consumer
   read one field.

## Not done

- **The Personal Genome Project's chip exports.** The catalogue on this machine lists sequenced genomes only,
  and the project's site could not be fetched: `my.pgp-hms.org` presents a certificate for
  `my.personalgenomes.org`, which redirects back to it. The check was not switched off. The openSNP person above
  stands in: one person, both chips and a whole genome.
- **One person.** Every number here is from one person's three files. Two more exports of other people were
  normalized and not annotated: a 23andMe v5 file (631,955 rows, 607,436 positions kept, 448,376 of them the
  reference genotype) and an AncestryDNA V1.0 file (701,478 rows, 686,937 kept). A 23andMe v3 file was not run.
- **Other vendors' files**, refused by name until run.
- **just-prs's array scoring path** (LD proxies, allele-frequency fill), which could give a chip a usable
  percentile for more scores.
- **A man's X on a 23andMe file**, and one-copy calls in general: no module row is matched to one letter.
- **The mixture model reads only the chip's variant-carrying markers** (the truncated likelihood, as for an
  exome). A chip also states its reference genotypes, which the model could read.
- **The Reflex PRS tab** scores a chip through prs-ui's own view: it is never restored there, and the 90 % rule
  above is not applied in that tab.
- **The new UI's screens.**
