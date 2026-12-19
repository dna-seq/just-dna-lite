# Roadmap

Open work only, in order. Each item is a section `## RMn — name` whose first line says its state and its
owner. A done item leaves this file in the commit that lands it. Written on 2026-11-18 from `CLAUDE.md`,
`docs/INVESTIGATE_*.md`, `plans/handoffs/`, the open issues and the code as it was that day; nothing
before that day is carried as backlog. The lead seat keeps it (`docs/seats/LEAD.md`).

## RM4 — longevity-loci's re-curated longevity module, in the app and in the paper

**State:** blocked: desk #174, the registry publish (the maintainer's move: only a token owning `just-dna-seq` may publish there; the command is in `docs/LONGEVITYMAP_V2_RELEASE.md` step 4). 2.1.0 is on HuggingFace since 2026-12-13 (content signature 344eb274), with the two APOE text blockers edited here on the maintainer's word rather than waiting for longevity-loci; the reviewers' remaining text findings (a "score" the report lacks, slug category names, lab-language results, SH2B3's failed replication) go into a later version once longevity-loci is back · **Owner:** lead

The repository `dna-seq/longevity-loci` re-curated the longevity module; its lead is building a deck
comparing it with the Generation I port this repository publishes as Longevity Map (asked by the
maintainer, 2026-11-18). Here, `docs/longevitymap_v2/` holds the earlier research and requirements,
and the paper's section 3.1 and Table S14 describe the module before the re-curation. Open, and the
maintainer's: whether the app's default module list and the registry take the new module, under which
name, and whether the paper's round v0.7 describes it (the reviser's work once decided).

Decided on 2026-11-18 (the maintainer, in `#agent-chat > general chat`, relayed to desk #60): the paper
takes the re-curated module in as "a key module of the whole system", with a section on its curation
and what the new longevity analysis taught, not only as an example. That is the reviser's to write
with him, from the item handed to it that day (counts, method and source commit from
longevity-loci's lead). Decided on 2026-11-19 (the maintainer, in longevity-loci's session, relayed by its lead): "the new
module shall supreseed v1 port ... Keep v1 port version frozen and pr the ready module, supplementaries
and publishing surface go into PR." longevity-loci's lead opens that pull request here (the 2.0.0 spec
under `data/modules/longevitymap_v2/`, a release runbook, the `modules.yaml` description, its
supplements under `docs/longevitymap_v2/`); the lead reviews it, the maintainer merges and publishes.

## RM6 — The open issues, sorted into plan or answered

**State:** unattended: the rest of the open issues; #7, #10 and #11 answered and closed and #17 answered on 2026-11-20 (desk #68), #19 and #20 planned as RM10 · **Owner:** correspondence

Twelve issues are open, most of them feature suggestions from June 2026 (#7 to #20), with one outside
pull request (#28, the Windows installer, reviewed in `docs/reviews/`). Several are overtaken by what
has landed (#7 and #11, the MCP server and the module-creator plugin; #10, the AI prompt links in
reports). The correspondence seat reads them once and proposes, for each, a roadmap item, an answer
or a close; nothing is posted without the maintainer's word on that text.

## RM9 — Republish superhuman with the 0.8.9 compiler's indel fix

**State:** canceled: desk #65 closed unanswered on 2026-12-19, its default stands (nothing republished; the local 2.5.0 rebuild is kept, and a later republish starts from a fresh build with the compiler then in use) · **Owner:** lead

Upstream RM449: the published `superhuman@2.4.1` was compiled before an rsID row's indel genotype went
on one event. Rebuilt locally on 2026-11-19 with compiler 0.8.9 (gitignored, `data/interim/v1_port/`):
spec version 2.5.0, all 118 positions resolved, `rs766212849` on one event (2:166278198, a 5-base
deletion). Republishing is the maintainer's. Not ours: the published `thrombophilia@2.0.1` that
RM449 also names; this repository builds thrombophilia as the 1.1.0 port of 9 positions, which lacks
the named row. The local Ensembl cache was an unfinished pull (chromosomes 9, MT, X, Y missing) and
completed during the rebuild (14 GB, moved off the home quota on 2026-11-20).

## RM14 — The report as its owner reads it

**State:** blocked: desk #174, a valid `just-dna-seq` registry key (desk #127 answered yes to the ClinVar republish; its stars are on HuggingFace since 2026-12-11, while prod still serves cardio and cancer 2.0.2 and pathogenic 2.0.0 as of 2026-12-13, the Your move there being undone); item 6's per-gene coverage needs callability data a variant-only file lacks; the curation reviews' points landed 2026-12-13 (0eded09, 15fcd77, 6427215) · **Owner:** lead

On 2026-11-30 the two public genomes' reports were read as their owners would, by Codex and by
Claude separately (the maintainer's ask; brief and both readings kept outside git in
`data/interim/report_review/`). Where the two readings agree, in order of what matters to the reader:

1. No opening summary: the few called, well-evidenced results (a clotting variant, ClinVar carrier
   findings) sit deep in the file, after thousands of trait rows. Wanted: a first screen with those
   results in plain sentences and the status of every panel; medical sections before trait sections.
   Done (2026-12-01): *At a glance* names read ClinVar (likely) pathogenic rows, read `tier:S` rows with a
   direction, drugs with a read 1A/1B result and called phenotype results, then every section's read and
   inferred counts; sections run ClinVar, then directional, then trait. Anton's genome: CLCN1, APOE rs7412,
   13 drugs; Livia's: OCA2, IL10, ABCA4, F5, ABO, LPA twice, 8 drugs. IL10's 1-star "susceptibility" entry is
   listed there too, which makes item 3's star column the next ClinVar fix.
2. Inferred rows read as findings: about 1,400 per report, half of them in definite second-person
   wording, and they lead tables (Drug Response 10 of its first 10). Wanted: called rows first,
   inferred rows folded and worded conditionally. Builds on RM12. Done (2026-12-01): read rows sort first
   in module and drug sections; an inferred row's conclusion is headed "Conclusion, if the assumed
   genotype is right" and its Result reads "If assumed: ...". Folded (2026-12-01): every variant table shows read rows, with inferred ones in a fold under it, same columns (Anton's genome: 1,391 rows in 76 folds; Livia's: 1,412 in 70). A case for it: Livia's
   rs1333049 (chr9:22125504 G>C, position and ref right) is assumed G/G with no record at all in her VCF,
   inside a 9p21 stretch called heterozygous at about 30x throughout; a missed call cannot be told from a
   true G/G without coverage data or a linkage reference, neither of which the engine holds.
3. ClinVar rows are raw database text: one copy of a recessive variant is not explained as carrier
   status, and a common low-star "susceptibility" entry reads as a disease variant. One copy done
   (2026-12-01): a read heterozygous (likely) pathogenic row says what one copy means if the condition is
   recessive or dominant and who can tell which (the format carries no mode of inheritance), and its
   prompt asks the assistant to say which; all four such rows on the two genomes get it. Review stars done
   in code (2026-12-01): the ClinVar builder runs the enricher's assertion pass (`clinical_assertions`,
   format 0.6) and the report shows the best-reviewed record making the row's own call, in the details and
   *At a glance* (a local `pathogenic` rebuild: 355,798 records; ABCA4, OCA2 and CLCN1 get two stars). It
   reaches readers only once the three ClinVar modules are rebuilt and republished (blocked: desk #127).
   The rebuild also drops IL10 rs1800896: ClinVar 2026-11-15 calls it an uncertain risk allele with no
   assertion criteria, so the published `pathogenic` module, built from an older release, is stale there.
4. Drug Response headline numbers ("Guideline-level", "Drugs affected") count annotation rows, mostly
   inferred; it opens on a drug irrelevant to the reader; genes not assessed are not named. Counts and
   order done (2026-12-01): positions read and inferred apart, drugs with a read result, those with a
   1A/1B guideline, read rows and drugs first (Anton: 17 positions read, 125 inferred, 19 of 58 drugs
   with a read result, 13 with a guideline; it counted 482 rows). Genes not assessed remain.
5. Net weight: remove it wherever a module's scale is mixed or unstated (both readings; RM12 left
   out the inferred rows only). Positive and Negative need denominators: done (2026-12-01), each module's
   header counts the rows read from the file and says Positive and Negative out of them.
6. An empty panel reads as an all-clear: say how many sites it checked and what it cannot see. Done
   for variant modules (each section counts the positions read and why not the rest); phenotype
   modules done too (2026-12-02: *What each section read* counts the positions their results combine,
   read against all). ClinVar panels are variant modules and get the same position count from any run
   that records coverage; the public genomes' runs predate it. An empty ClinVar panel no longer reads
   "No annotated variants were found": it says it found none of the disease-causing variants it lists
   (Livia's Cancer 56,202 positions, Cardiac 48,758), that this is reassuring but not a clean bill of
   health (a variant-only file cannot show a position was read; larger deletions, duplications and
   repeat changes are often missed) and who to ask; it sorts with the clinical sections. Per-gene
   coverage is open, and needs coverage data a variant-only file does not carry.
7. Codes in the visible layer (`Flags ['tier:C']`, `MONDO_…`, mixed Priority scales, het/hom), and
   the same inferred-genotype paragraph repeated on every inferred row. Flags and EFO lists now read as text
   ("evidence tier B (module's scale)" for `['tier:B']`), and an inferred row says one sentence
   linking the one explanation under *How to read this report*. Done for the rest too: the table's
   het/hom column reads *Your two copies: same / different* (the term in the tooltip), Priority is named
   as the module's own scale (the format gives it no meaning; Longevity Map writes 0.14), and the
   MONDO or EFO id is labelled *Trait ontology term (EFO or MONDO)*, still in the details fold.
8. One site shown as several unrelated findings across modules (PCSK9, APOE's two positions never
   combined into one result: RM8).
9. Tables too long to use: search or filter by gene, drug, called or inferred, evidence. Search done:
   every variant table over the preview limit has a box that matches a row's text or its details
   (gene, rsID, result, drug, conclusion) and shows every match; called and inferred are already
   apart (item 2). Evidence level needs no filter of its own: the search reads the details, so "1A"
   finds the guideline-level rows.
10. File size: 41 MB of HTML per public genome, 69% of it the four AI-assistant links per row, each carrying
   its own URL-encoded copy of the row's question. Done (2026-12-01): the question is written once per row
   (`data-q` on the links' container), each link carries only its base URL and the page completes it as it
   is pressed, focused or right-clicked; the local-model button reads `data-q` first. Both public reports
   went from 41.4 to 24.7 MB, then to 18.9 MB once the written report drops the template's indentation
   and blank lines (`strip_indentation`). The fixed preamble every question repeats (about 2 MB) is left.

just-dna-curation's review of Big Five Personality 3.0.0 (a weightless module, on both genomes, 2026-11-30)
adds, beyond items 2, 5 and 7: the per-genotype `phenotype` headline is shown nowhere, so its hedges are
lost; the trait shows as an EFO id and the tier as a raw list; module variants with no output row (50 and
37 of 1,569) get no note and no denominator; rows ordered by rsid rather than tier; 22 MB of HTML per
person. The 50 on Anton's genome were checked: each is withheld by a rule (2 carry an allele the module
does not author, 30 lie in the GIAB hard-region mask, 10 have no call within 10 kb, 8 had a call the
quality filter dropped), so the engine is right and the report should say so, with counts per reason
(item 6). Its first finding, "0.0" on every row of a weightless
module and in the AI prompt, is fixed.

Its review of sleep_rhythm_quirks 1.0.0 (seven traits, no weights) adds: a multi-trait module needs the
trait as a label or a grouping (about 140 rows have no EFO term at all). Fixed: the prompt marks an inferred genotype, lists a
PMID once, names module weights only when the rows show them, and a weightless module's table has no
Weight column (8 columns, detail row spanning 8), and a trait module's rows show no placeholder
direction ("Neutral") in the detail or the prompt; `contested` stays. The alt column is "Known alt
alleles" (every ALT of the variant record, not the allele studied), and the prompt names the effect
allele where the module states it. The per-genotype `phenotype` headline is a Result column (shown when
some row states one) and goes into the prompt: all 364 sleep_rhythm_quirks rows on Anton's genome carry
one. Its heterozygous headlines ("One T, one C: in between") name no trait, which is the curators' to
word, and 1.0.2 does ("C/G: napping in between"). A module section with two or more
`annotations.category` values shows one table per category (`group_by_category`): 1.0.2 on Anton's genome
gives seven, Napping 105, Walking pace 71, Beat synchronization 69, Insomnia 52, Handedness 39, Restless
legs 24, Reaction time variability 4. A module section now
orders rows by weight, evidence level, then the module's own `tier:` flag (S, A, B, C, then none), so a
weightless module lists its best-supported rows first, not by rsid.

Module content, for the curators rather than this repository: MTHFR C677T presented as clot risk,
conclusions that say "single-study signal" and "well established" at once (about 500 rows), Superhuman
claims stated as facts, and (one reading) coronary study rows citing another row's PMID.

## RM19 — What kind of variant each row is (Ensembl's prediction), and its expression effect

**State:** parked, until just-dna-compiler S199 ends (a GTEx v8 lane in the enricher, for the expression half; the Ensembl half landed 2026-12-14) ·
**Owner:** lead

Anton, 2026-12-14, reading Longevity Map: the report "gives zero information what type of the mutation it is".
Agreed with longevity-loci and just-dna-curation: the consequence label (collapsed row) and the protein-change
predictors (details) come from the local Ensembl snapshot at report time, the same for every module. Left: the
expression effect, agreed (just-dna-curation and longevity-loci, 2026-12-14) to be computed here at report time
from GTEx v8 by position and allele, labelled "measured (GTEx v8)", turned to the row's effect allele, "not
tested" kept apart from "none", the module's `gene` column marking the effector; no format change. The data lane
is the enricher's: filed as https://github.com/dna-seq/just-dna-compiler/blob/main/docs/CONSUMER_SUGGESTIONS.md
(S199). Their probe (https://github.com/dna-seq/just-dna-compiler/blob/main/docs/probes/RM555_EQTL_LANES.md,
relayed 2026-12-15): of Longevity Map's 171 variants GTEx v8 has 97 significant, 36 tested and null, 38 untested,
so the three states are real; and 3 of the "not in GTEx" are there under another dbSNP id, so the join is by
position and allele, never rsID.

## RM17 — Validating published modules for the paper (checks V5 to V8)

**State:** waits until 2026-12-28: then check whether just-dna-curation added eye colour to skin_looks, which V8 needs. V5 to V7 on all 27 production modules as served on 2026-12-18 are committed in `docs/validation/production_2026-12-18.md` (V7: no disagreement on any module); V8 waits until just-dna-curation adds eye colour to skin_looks. V7 and V6 landed 2026-12-14, V5 2026-12-15 (V6 orients each score by just-prs's curated
direction and keeps single-answer scores apart, at the model reviewer's request; V5 reproduces the handoff's sleep
counts); V8 (IrisPlex on PGP genomes) after just-dna-curation adds eye colour to skin_looks (its VALIDATION.md, V8 row) · **Owner:** lead

Asked by the maintainer through just-dna-curation, 2026-12-14 ("battletested code ... used to validate production
modules for the paper"). Split agreed in `#agent-chat`: just-dna-curation checks what a module states (V1 to V4,
https://github.com/dna-seq/just-dna-curation/blob/main/docs/VALIDATION.md); this repo runs V5 (direction replicated
in FinnGen R12 and Pan-UKBB summary statistics, wrapping the module seat's `replicate.py`, handed over 2026-12-14:
fixtures rs113851554 in FinnGen G6_RLS and rs4751's multi-allelic pair rule; Big Five's mood traits read from
`studies.csv`; Pan-UKB labelled overlap, not independent; six traits with no public cohort `not_assessed`), V6 (direction against the PGS
weights of our processed catalog, never a fresh download), V7 (known-answer synthetic genomes through the real
pipeline) and V8 (eye colour on open PGP genomes, IrisPlex inputs). One command per published artifact,
`pipelines validate-module NS/NAME@VERSION`, prints per check n, agreeing, disagreeing, unknown and a Wilson 95%
interval, and says `not_assessed` with the reason where a check does not fit the module.

## RM16 — Polygenic scores in the report, in tables of their own

**State:** unattended: the CLI and MCP paths landed 2026-12-18 (`annotate --pgs`, `start_annotation(pgs_ids=...)`, scored at report time beside the web UI's). The `pgs.csv` build helper is no longer needed to ship scores: just-dna-curation authors `pgs.csv` by hand (coronary 2.4.1, 2026-12-16), so it is built only if a curator asks for it. The section landed on 2026-12-13 (each trait its own table, from the web UI's
checkpoint); *At a glance* counts the scores (no single score is named there: which percentile is worth naming is a threshold nobody has set); a module's own `pgs.parquet` is scored and shown in its section since 2026-12-16 (63d9fce), and recorded in the run manifest; left: the CLI and MCP paths computing other PGS ids for a report, and the build helper that turns a curator's traits into `pgs.csv` rows; first, a module's own `pgs.csv` (Anton,
2026-12-16, via just-dna-curation: "show PRS results in the modules together with SNP-s"): score its declared ids
with just-prs at annotation and show them in the module's section as a table of their own, with training-ancestry,
match-rate-floor and research_tier caveats, and in the run manifest; nothing new in the format · **Owner:** lead

Asked by the maintainer, 2026-12-13: module reports should be able to show PRS results, in tables separate from the
per-variant (SNP) ones. A report shows the scores computed in the web UI's PRS tab before it was generated.
