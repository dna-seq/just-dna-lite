# Roadmap

Open work only, in order. Each item is a section `## RMn — name` whose first line says its state and its
owner. A done item leaves this file in the commit that lands it. Written on 2026-11-18 from `CLAUDE.md`,
`docs/INVESTIGATE_*.md`, `plans/handoffs/`, the open issues and the code as it was that day; nothing
before that day is carried as backlog. The lead seat keeps it (`docs/seats/LEAD.md`).

## RM4 — longevity-loci's re-curated longevity module, in the app and in the paper

**State:** waits until 2026-12-03: the maintainer's merge of pull request 37 (still open at e023a0f on 2026-11-30), reviewed by the lead on 2026-11-19 at bcd2f7b, and again on 2026-11-22 at ffcfdfe (the literature sweep's 8 loci: 172 loci, 513 rows, 697 studies; spec valid, routing tests 9 pass, recompiled to content signature 997b3356 as claimed); re-checked on 2026-11-26 at e023a0f (re-enriched resolution metadata, polygon rehearsal recorded in the runbook; spec valid, 171 variants, 697 studies, routing tests 9 pass on the branch's own code), checks green, mergeable, not merged; on 2026-11-30 merged cleanly with main at af81510 in a scratch tree, routing and report tests 133 pass · **Owner:** lead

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

## RM8 — A weights-led module's haplotype pairs are never called

**State:** waits until 2026-12-03: pull request 37 merged, so the spec is on the trunk (not merged on 2026-11-30) · **Owner:** lead

Longevity Map 2.0.0 is led by `variants` and also carries `haplotypes` and `diplotypes`, so that APOE
is read once, as its ε pair. The engine sends a module to the phenotype caller only when it is
phenotype-led, so on the public demo genome the 2.0.0 report shows no APOE result (found by
longevity-loci's lead while checking pull request 37, 2026-11-19; not reproduced here yet). Reproduce
it on the compiled spec in `data/modules/longevitymap_v2/` once the pull request is merged, then make
the engine call the pairs of a module that has both, with the result in the report's combined
section. It blocks publishing 2.0.0 (`docs/LONGEVITYMAP_V2_RELEASE.md`), not the merge.

## RM9 — Republish superhuman with the 0.8.9 compiler's indel fix

**State:** blocked: desk #65 (if nobody answers, nothing is republished) · **Owner:** lead

Upstream RM449: the published `superhuman@2.4.1` was compiled before an rsID row's indel genotype went
on one event. Rebuilt locally on 2026-11-19 with compiler 0.8.9 (gitignored, `data/interim/v1_port/`):
spec version 2.5.0, all 118 positions resolved, `rs766212849` on one event (2:166278198, a 5-base
deletion). Republishing is the maintainer's. Not ours: the published `thrombophilia@2.0.1` that
RM449 also names; this repository builds thrombophilia as the 1.1.0 port of 9 positions, which lacks
the named row. The local Ensembl cache was an unfinished pull (chromosomes 9, MT, X, Y missing) and
completed during the rebuild (14 GB, moved off the home quota on 2026-11-20).

## RM12 — What the report says about a module with two weight scales and inferred rows

**State:** done (2026-12-02). Desk #121 answered option 1: the four older modules drop their hand-set weights (just-dna-curation rebuilds them, coronary first), so each module has one scale and the report needs no "more than one scale" signal; Net weight already hides where `weighting` is unstated. The inferred Tier S sentence is done with RM14 item 2's conditional wording (2026-12-01). Done: the inferred rows left the net weight and counts, the local path and the "None" (2026-11-30); tiers read as words, sort within a module and show as a badge in the collapsed row, and read rows sort before inferred ones (2026-12-01; coronary 2.2.0's review found an inferred "1.9x risk" row 8th) · **Owner:** lead

From just-dna-curation's review of two coronary 2.1.0 reports (the module seat, 2026-11-30, in
`#agent-chat > local module runs`); the module's data matched the report on all 665 rows, so each
finding is about rendering:

- The header's *Net weight* sums both of the module's weight scales, which its `weighting.note`
  says must not be summed, and it counts inferred (`restored_hom_ref`) rows, about half the
  number in one report. Positive and negative counts mix the scales too.
- The first ten rows rank by |weight| across both scales, so hand-scale rows lead and Tier S rows
  at weight 0 sit lower.
- Tiers render as raw flags (`Flags ['tier:A']`); priority, "Statistical significance: unknown",
  effect size and the weight's unit go unexplained.
- A Tier S row with an inferred genotype states a definite result, the hedge on its own line.
- *Technical details* prints a local path (`data/interim/registered_modules`); legacy study rows
  show the conclusion as "None".

`weighting` is free text and is never parsed (`CLAUDE.md`, Report); the fix needs a structured
signal for "more than one scale" first, which may be the format's (upstream suggestion) rather
than ours. Restored rows leaving the net weight, the path and the "None" are ours alone.

## RM14 — The report as its owner reads it

**State:** unattended · **Owner:** lead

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
   that records coverage; the public genomes' runs predate it. Per-gene coverage of a panel is open.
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
   apart (item 2). A filter by evidence level is open.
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
