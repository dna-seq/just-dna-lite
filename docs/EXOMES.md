# What the app does with a human exome

Measured on 2026-12-24 and 2026-12-25 on public data, after the maintainer's "test a cohort from public human exomes
and see which problems we will discover in terms of PRS and reporting. I assume many PRS points will not be found
there." Each statement below is marked **measured** (a number from these runs) or **assumed** (read from the code
or reasoned, not run).

**The data.** Nine Genome in a Bottle people, CC0: HG001 with her parents NA12891 and NA12892 (European), HG002
with his parents HG003 and HG004 (Ashkenazi), HG005 with his parents HG006 and HG007 (Han Chinese). Each as a 100x
exome on one capture kit (IDT xGen), GRCh38, called twice: by DeepVariant 1.0 (about half its records are `RefCall`)
and by GATK4 HaplotypeCaller (unfiltered, FILTER `.`). 18 files. For comparison, five of the same people (HG001 to
HG005) as 30x PCR-free whole genomes called by DeepVariant 1.0. These are full callsets, not the GIAB benchmark
truth sets. The kit's target BED and a padded-exon BED came with the exomes. Everything ran on a private instance,
with the 19 default modules as installed from the production store that day.

## The answers in short

1. **An exome never has an absent position read as reference** in annotation: restoration was off for all 18
   files, 0 inferred rows (measured).
2. **A user of an exome could be shown a wrong-looking percentile** for a polygenic score: 504 of 594 exome and
   score pairs got a percentile marked reliable, with "99.9 % of the score matched", because the scorer read every
   position the exome never sequenced as the reference (measured). Fixed in this branch: 0 of 594 now show a
   percentile, each says why (measured).
3. **Most positions of a score are not in an exome**: 0.6 % to 9 % of a score's variants for 32 of the 33 scores
   tried (20 % for one), 0.7 % for PGS000018 (measured).
4. **Ancestry is not answered for an exome**: all three models say `not_assessed` with the number of sites read, for
   all 18 files; none gives a wrong group (measured).
5. **A single report does not say the file is an exome.** The quality view says "Targeted (exome or panel)"; a
   comparison's column head now names it (this branch).

## 1. Normalization (measured)

| Files | Records in | Kept | Dropped: `RefCall` | FILTER | Depth under 10 | QUAL under 20 |
|---|---|---|---|---|---|---|
| 9 exomes, DeepVariant | 173,226 to 179,688 | 82,830 to 84,279 | 78,429 to 86,080 | 0 | 6,348 to 9,479 | 2,301 to 2,539 |
| 9 exomes, GATK4 | 97,222 to 101,767 | 89,898 to 91,802 | 0 | 0 | 7,324 to 10,736 | 0 |
| 5 genomes, DeepVariant | 7.76 to 7.89 million | 4.49 to 4.58 million | 2.92 to 3.07 million | 0 | 104,217 to 110,959 | 211,449 to 220,830 |

A record is counted under the first reason that fits, in that order. The GATK4 files carry no caller verdict
(FILTER `.` on every record), so the depth floor is the only thing that drops a call there; a file filtered by its
producer would lose more.

Of an exome's kept calls only 22,636 to 25,049 lie inside the kit's targets and 38,746 to 42,870 inside padded
exons; the rest, more than half, are off-target reads the caller still called. Typical depth of the kept calls: 64
to 69. Transition to transversion ratio 2.26 to 2.37 (a genome: 2.05).

What just-vcf's facet says: `callset_type` `wes` and `absence_means` `unknown` for all 18 exomes; `wgs` and
`weak_reference` for the five genomes.

## 2. Restoration (measured)

Restoration is off for all 18 exome files, and their runs hold 0 inferred rows (the genomes: 2,947 to 3,364 each).
The gate that turns it off is the callset's scope (`restoration.detect_callset_scope`): 82,830 to 91,802 called
sites, "below the 1,000,000 a whole-genome callset carries". The facet's `absence_means` is `unknown`, which
leaves the decision to that measurement, and the measurement decides it.

Is that the right gate? It is the one that measures the callset, and no exome can pass it: just-vcf's own exome
class ends at 400,000 sites, and these exomes' calls lie within 10 kb of one another over 18 % to 19 % of their
span (measured) against a genome's 95 %, so the breadth floor of 75 % stands behind the count. The facet's `callset_type` (`wes`) is recorded beside every sample and is
not read by the gate; it would add a second, independent refusal, and it was left alone here because just-vcf
also calls a file of 50 to 5,000 sites a `panel`, which many test fixtures are (assumed: not tried against the
suite).

## 3. Annotation: what each module read (measured)

Median over the nine people. "Read" is a position with a row in the report; "clear result" a passing call of any
genotype. The last two columns split the exome's positions with no row by where they lie.

| Module | Positions | Read, exome (DeepVariant / GATK4) | Clear result, exome | Read, whole genome | Not read in the exome: inside the kit's targets | inside padded exons |
|---|---|---|---|---|---|---|
| big_five_personality_snps | 1,568 | 25 / 25 | 25 | 1,531 | 1% | 5% |
| bodybuilding | 244 | 19 / 19 | 19 | 234 | 6% | 14% |
| cancer | 57,643 | 0 / 0 | 31 | 0 | 90% | 90% |
| cardio | 52,111 | 0 / 0 | 24 | 0 | 88% | 88% |
| coronary | 342 | 14 / 14 | 14 | 333 | 5% | 10% |
| eyes_ears | 643 | 21 / 21 | 21 | 628 | 4% | 8% |
| gut_liver_teeth | 595 | 25 / 25 | 25 | 581 | 4% | 10% |
| lactose_tolerance | 6 | 0 / 0 | 0 | 6 | 0% | 0% |
| lipidmetabolism | 1,061 | 48 / 48 | 48 | 1,040 | 7% | 13% |
| longevitymap | 171 | 8 / 8 | 8 | 165 | 10% | 15% |
| pathogenic | 271,814 | 2 / 5 | 190 | 3 | 86% | 86% |
| pharmgkb | 154 | 7 / 7 | 7 | 139 | 83% | 83% |
| skin_looks | 349 | 14 / 14 | 14 | 342 | 6% | 11% |
| sleep_rhythm_quirks | 385 | 14 / 14 | 14 | 366 | 2% | 7% |
| statin_response | 9 | 2 / 2 | 2 | 9 | 85% | 85% |
| superhuman | 74 | 4 / 4 | 9 | 6 | 65% | 81% |
| thrombophilia | 222 | 9 / 9 | 9 | 200 | 36% | 40% |
| vo2max | 152 | 9 / 9 | 9 | 144 | 5% | 12% |

`drug_response` is a phenotype module and has no position count; on the three exome files looked at its call was
`not_assessable` or `no_match`.

Two kinds of module behave differently:

- **Trait and association modules** (the first kind: Big Five, sleep, skin, coronary): their positions are mostly
  outside genes. An exome reads 2 % to 8 % of them where a genome reads 94 % to 98 %, and 85 % to 99 % of what is
  missing lies outside the padded exons: the test never looked there.
- **ClinVar panels and drug genes** (cancer, cardio, pathogenic, pharmgkb, statin_response): 83 % to 90 % of the
  positions with no row lie **inside** the kit's targets. They were sequenced, at a typical depth near 70, and the
  person almost certainly carries the reference there; the file does not say so, because it lists only
  differences. The ClinVar panels read 0 positions on a genome too: they hold no reference-genotype rows, so their
  count is of variants found.

**Is the report's wording true for an exome?** Every such position gets one reason, `restoration_off`: "your test
gave no result here, and with this kind of file no result cannot be taken to mean the common version". That is true
of both kinds: it claims neither that the position was read nor that it was not. The sentence a genome gets for a
gap, "your test did not read this part of the DNA, or not clearly" (`no_nearby_call`), is never used for an exome
(measured: 0 positions), which is right, since it would be false for the nine in ten panel positions the kit did
sequence. What the report cannot do is tell the two kinds apart: the app does not know the capture kit, and a
variant-only file from an exome does not carry it. An exome delivered as a gVCF, or with its BED, would; neither is
read today.

The sentence above that list, "That is normal for a DNA file", is said of 1,543 of 1,568 positions missing. It is
true of an exome and reads oddly at that share.

## 4. Does the app know the file is an exome?

| Where | What it says (measured unless marked) |
|---|---|
| just-vcf's facet beside the sample | `callset_type: wes` for all 18 |
| The restoration gate | `targeted`, with the reason quoted in section 2 |
| Sequencing quality (`sample_qc`, the new UI's view) | "Targeted (exome or panel)"; this branch adds just-vcf's `callset_type` to the record, so a view can say "exome" (the UI does not show it yet) |
| A comparison's column head | before: "no inferred results", and in the hover "the file is not a whole genome"; this branch puts "an exome" first |
| A single report | nothing names the kind of file; each module says how many of its positions are in the report and why not the rest |
| The sample list, the PRS views | nothing (assumed, from the code) |

## 5. Polygenic scores (measured)

33 scores: ten small ones and the 23 the production modules declare in `pgs.parquet`, among them PGS000018. Each was
scored on all 18 exome files three ways: as the app scored it before this branch (every position the file does not
list read as the reference), as just-prs reads the file itself, and as the app scores it now. "Reliable" is
just-prs's own flag on the percentile.

| Score | Variants | In the exome, median (range) | Share | Before: "matched" | Before: percentiles shown, marked reliable | just-prs on the file as it is | Now |
|---|---|---|---|---|---|---|---|
| PGS000001 | 77 | 2 (1 to 4) | 2.6% | 100% | 18 of 18, 90 to 96 | Very Low, 0 reliable | not assessed, 18 of 18 |
| PGS000002 | 77 | 2 (1 to 4) | 2.6% | 100% | 18, 94 to 97 | Very Low, 0 | not assessed |
| PGS000004 | 313 | 5 (2 to 8) | 1.6% | 93% | 18, 36 to 61 | Very Low, 0 | not assessed |
| PGS000010 | 27 | 2 (1 to 3) | 7.4% | 100% | 18, 2 to 10 | Very Low, 0 | not assessed |
| PGS000011 | 50 | 2 (1 to 4) | 4.0% | 100% | 18, 2 to 6 | Very Low, 0 | not assessed |
| PGS000012 | 49,310 | 1,002 (924 to 1,033) | 2.0% | 99.9% | none (no reference distribution) | Very Low | not assessed |
| PGS000019 | 192 | 7 (4 to 9) | 3.6% | 91% | none | Very Low | not assessed |
| PGS000020 | 7,502 | 169 (161 to 182) | 2.3% | 99.9% | 18, 86 to 97 | Very Low, 0 | not assessed |
| PGS000057 | 57 | 2 (1 to 3) | 3.5% | 100% | none | Very Low | not assessed |
| PGS000058 | 204 | 11 (7 to 20) | 5.4% | 99% | 18, 1 to 13 | Very Low, 0 | not assessed |
| PGS001021 | 9,747 | 748 (694 to 771) | 7.7% | 99% | 18, 42 to 87 | Very Low, 0 | not assessed |
| PGS001022 | 7,714 | 666 (621 to 719) | 8.6% | 99% | 18, 87 to 99 | Very Low, 0 | not assessed |
| PGS001091 | 660 | 132 (120 to 145) | 20% | 97% | 18, 50 to 96 | **Moderate, 18 reliable**, 54 to 95 | not assessed |
| PGS001936 | 10,628 | 235 (221 to 256) | 2.2% | 100% | 18, 29 to 53 | Very Low, 0 | not assessed |
| PGS001996 | 54,715 | 1,214 (1,085 to 1,267) | 2.2% | 100% | 18, 7 to 20 | Very Low, 0 | not assessed |
| PGS002154 | 806,011 | 18,917 (18,206 to 19,031) | 2.3% | 100% | 18, 41 to 55 | Very Low, 0 | not assessed |
| PGS002213 | 950,183 | 21,885 (21,202 to 22,114) | 2.3% | 100% | 18, 36 to 53 | Very Low, 0 | not assessed |
| PGS002561 | 469 | 3 (2 to 4) | 0.6% | 85% | 18, 24 to 30 | Very Low, 0 | not assessed |
| PGS002610 | 196 | 2 (1 to 4) | 1.0% | 85% | 18, 23 to 31 | Very Low, 0 | not assessed |
| PGS004430 | 1,059,939 | 24,448 (23,808 to 24,661) | 2.3% | 100% | 18, 55 to 67 | Very Low, 0 | not assessed |
| PGS004608 | 1,000,537 | 24,085 (23,289 to 24,271) | 2.4% | 100% | 18, 36 to 50 | Very Low, 0 | not assessed |
| PGS001119 | 13,767 | 1,065 (952 to 1,115) | 7.7% | 99% | 18, 0 to 10 | Very Low, 0 | not assessed |
| PGS001120 | 12,644 | 1,012 (917 to 1,062) | 8.0% | 99% | 18, 11 to 70 | Very Low, 0 | not assessed |
| PGS001169 | 34,486 | 2,080 (1,909 to 2,106) | 6.0% | 99% | 18, 0 to 13 | Very Low, 0 | not assessed |
| PGS001927 | 73,846 | 1,681 (1,553 to 1,725) | 2.3% | 100% | 18, 78 to 89 | Very Low, 0 | not assessed |
| PGS001950 | 128,827 | 2,911 (2,730 to 2,964) | 2.3% | 100% | 18, 88 to 98 | Very Low, 0 | not assessed |
| PGS003899 | 34,374 | 1,469 (1,346 to 1,495) | 4.3% | 99.7% | 18, 2 to 10 | Very Low, 0 | not assessed |
| PGS003901 | 42,786 | 1,767 (1,627 to 1,823) | 4.1% | 99.7% | 18, 14 to 51 | Very Low, 0 | not assessed |
| PGS003917 | 38,650 | 1,622 (1,502 to 1,682) | 4.2% | 99.7% | 18, 26 to 55 | Very Low, 0 | not assessed |
| PGS005315 | 630 | 27 (21 to 31) | 4.4% | 94% | 18, 66 to 91 | Very Low, 0 | not assessed |
| PGS000018 | 1,745,179 | 11,903 (10,269 to 12,199) | 0.7% | 99.9%, quality "High" | none (no reference distribution) | Very Low | not assessed |
| PGS003725 | 1,296,172 | 27,040 (26,892 to 27,328) | 2.1% | 100% | none | Very Low | not assessed |
| PGS005296 | 1,042,395 | 23,913 (23,268 to 24,122) | 2.3% | 100%, quality "High" | 18, 8 to 22 | Very Low, 0 | not assessed |

**Can a user of an exome be shown a wrong-looking percentile today?** Before this branch, yes, wherever
`module_prs.just_prs_scorer` scores: a module's own scores in the report, scores asked for by id (`annotate
--pgs`, the MCP's `pgs_ids`), and a cohort's score table in the new UI. It always asked just-prs to restore the
reference, so 504 of the 594 exome and score pairs showed a percentile that just-prs marked reliable, with
Moderate or High quality and 85 % to 100 % "matched". The numbers are not the person's: HG002's exome reads the
45th percentile on PGS002213 where his genome reads the 22nd, the 91st to 92nd on PGS001022 where his genome reads
the 8th, and the 1st on PGS001119 where his genome reads the 81st.

Now a file that is not a whole genome (restoration's own gate) is scored on the positions it has, and it is judged
by the rule a genotyping-chip export is judged by. There is one verdict per sample, `module_prs.partial_file`
(`chip`, `targeted` for an exome or a panel, or a whole genome), and one rule for the rows of any partial file,
`module_prs.chip_percentile`: a percentile is given only where the file holds 90 % of a score's variants
(`CHIP_PERCENTILE_MIN_MATCH`, measured on chips, docs/CHIP_FILES.md). Under that the row has no percentile,
z-score, per-population percentile or chart value, and its caveat says why ("This file is not a whole genome (an
exome or a panel), and holds 1% of this score's variants"). On these exomes that is every pair, 594 of 594: the
most any score held was 22 %. A whole genome is scored as before. (The first version of this fix had a bound of
its own, one half; the tables above were measured with it, and no pair falls between the two bounds.)

just-prs's own reading of the file as it is was already cautious for 32 of the 33 scores ("Very Low", not
reliable). The exception is PGS001091: 20 % of its variants are in an exome and just-prs marks its percentile
reliable for all 18 files. The bound of 90 % withholds it.

**Not changed, and why.** The Reflex UI's PRS tab does not go through that scorer. It decides restoration from the
file's row count (an exome of 84,000 rows reads as an array, so nothing is restored) and shows just-prs's own
labels, which were "Very Low" here except for PGS001091 (assumed from the code and the middle column above; the tab
itself was not run on an exome). The brief was not to change just-prs.

## 6. Ancestry (measured)

| Files | Continental group | Fine population | gnomAD mixture |
|---|---|---|---|
| 18 exomes | not assessed: "No continental group could be called for this file" | not assessed: 516 to 571 of the panel's 51,802 sites read (1 %), 40 % needed | not assessed: 3,089 to 3,457 of 250,292 markers read, 5,000 needed |
| HG001 genome | European, 0.99 | North-western European | non-Finnish European |
| HG002, HG003, HG004 genomes | European, 0.96 | Tuscan in Italy | Ashkenazi Jewish, 0.87 to 0.98 |
| HG005 genome | East Asian, 1.00 | Southern Han Chinese, 0.94 | East Asian, 1.00 |

No exome gets a wrong answer; none gets an answer. The genomes' answers fit what is known of the families, with one
caveat: the fine model has no Ashkenazi reference group, so it places that family with its nearest one (Tuscan),
and only the mixture names them.

What follows from no ancestry on an exome: the report's "does the evidence include your ancestry" marks read
unknown for every row, and a score has no group to be placed in.

## 7. The comparison reports (measured)

`pipelines compare-report` for all nine DeepVariant exomes and for the HG002 trio, then `pipelines check-report`
(without the layout checks, there being no browser on the cluster): 8,696 checks passed, 0 failed for the nine;
2,714 passed, 0 failed for the trio. HG002's single reports, written again with this branch's code: the exome's
1,259 checks passed, 0 failed; the genome's 27,976 passed, 0 failed. (A first render of the exome's report, on the
code of the day before, failed 9 bar checks; they are gone on current code, in both reports.) In the exome's
single report all 23 scores its modules declare read *not assessed* with the count of positions held, and no
percentile is printed.

What reads wrong for exomes, in the comparison of nine:

1. Each column head carried a warning sign for "no inferred results" and nothing saying the file is an exome
   (fixed: "an exome" comes first).
2. A score not assessed spoke to "you" under each person's name (fixed: a reason is worded about the person, and
   the caveat of a partial file now says "This file").
3. "53 % of records set aside" in every DeepVariant column head reads as half the data being bad. It is the
   caller's own `RefCall` records. The same is true of a DeepVariant genome (42 % to 43 %). Not changed.
4. The reason a file is not a whole genome is one long sentence of the gate's own words ("only 84,189 called sites
   on the primary assembly, below the 1,000,000 ..."), repeated in every score cell. Not changed.
5. Ancestry: nine times "not inferred with enough confidence", with the same explanation unfolded under each.
6. The relatedness table (docs/KINSHIP.md) is right on these nine: six parent and child pairs, thirty unrelated.

## Problems found, ranked

| # | Problem | State |
|---|---|---|
| 1 | An exome's polygenic scores were shown as confident percentiles computed mostly from the reference genome (504 of 594 pairs) | fixed: `module_prs.partial_file` and `chip_percentile`, `MODULE_PRS_VERSION` 4 so cached rows are scored again |
| 2 | A single report never says the file is an exome, so "25 of 1,568 positions" has no stated cause | open: the template's wording is another seat's; the facts are in `sample_qc.callset_type` and the facet |
| 3 | ClinVar panels on an exome: nine in ten positions with no row were sequenced and are very likely reference, and the report cannot say so | open: needs the capture regions or a gVCF, which the app does not read |
| 4 | A comparison did not name an exome, and worded a withheld score to "you" under a person's name | fixed |
| 5 | The app does not know a capture kit; relatedness between exomes of two kits would read low | open, said in the pair's notes (docs/KINSHIP.md) |
| 6 | No ancestry for an exome, so no ancestry mark on any evidence row | open: correct as it stands, the models need more sites than an exome has |
| 7 | "N % of records set aside" counts a caller's own reference calls | open |
| 8 | The Reflex PRS tab on an exome: just-prs marks PGS001091 reliable at 20 % of its variants | open: just-prs's threshold, not ours to change here |
| 9 | The restoration gate does not read the facet's `callset_type` | open: no exome passes the measured gate; a second refusal was not added |

## Not done

- The Reflex UI was not run on an exome; statements about it are from the code.
- No whole-genome side for NA12891, NA12892, HG006 and HG007 (no public 30x file of the same series was at hand).
- Exomes of another capture kit, a low-depth exome, an exome as a gVCF and a gene panel were not tried.
- The kit's BED was used only to split the counts above and for relatedness; nothing in the app reads one.
