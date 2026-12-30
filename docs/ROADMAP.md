# Roadmap

Open work only, in order. Each item is a section `## RMn — name` whose first line says its state and its
owner. A done item leaves this file in the commit that lands it. Written on 2026-11-18 from `CLAUDE.md`,
`docs/INVESTIGATE_*.md`, `plans/handoffs/`, the open issues and the code as it was that day; nothing
before that day is carried as backlog. The lead seat keeps it (`docs/seats/LEAD.md`).

## RM20 — A report for several people

**State:** building, claimed by report-ui-builder since 2026-12-21; the cohort UI's backend (Anton, 2026-12-21, 653694612, built by the lead with HTTP tests, 2026-12-22): (a) many named cohorts by id with About text (223e275), (b) example cohorts and public genomes not downloaded (19fa99b, 24410db), (c) the download job (a8a7658) and sample upload and delete (31509c0), (d) a cohort's polygenic scores, scored per person and cached per score id (0f11601), and a sample's details shared with the Reflex form (d6c37ef), all on main; the cohort screens of `docs/ui_mockups/cohort_open.html` are on main (07c58ae, b7177b9); step 3 landed 2026-12-21 in the new UI (4164957, c12955e: a cohort strip above the samples, `cohorts.json` per user,
comparisons rendered into `<user>/comparisons/` and listed there, since 2026-12-25 as the Dagster asset
`user_comparison_report`, after samples on older module versions are annotated again; refused in immutable mode, where a
comparison written beforehand is still listed and served); left: a picker in the Reflex UI is not planned (the plan
builds it in the new UI only), labels chosen in the UI, a live comparison on the demo (needs a visitor identity);
the column-group layout landed the same day (69d1e5b, 4d30ce1); step 2 landed 2026-12-21 (the
shared effect scale, per-position coverage reasons, Longevity Map's pathway tables joined like any module); step 1
landed 2026-12-20 (`pipelines compare-report`, the position join and the version check) ·
**Owner:** report-ui-builder (from the lead, 2026-12-21)

**Landing (report-ui-builder, as of 2026-12-25; rough):** the comparison report and the cohort pages are on main. Left: the Family tab shown to users, by 27 December. **Blocked:** a comparison started on the public demo needs a way to tell visitors apart, which is not scheduled.

Anton, 2026-12-20 ("can you work on blockers" of `docs/MULTI_SAMPLE_REPORT.md`): one report with a column per person
on the real template. In the note's order: (1) the per-position join and the module-version check, with a CLI command
writing a comparison from N samples' existing annotations; (2) a shared effect scale and per-position coverage reasons;
(3) the web UI's sample picker and a home for the report. The prototype that showed the shape is in the note.

## RM22 — Other species, and builds other than GRCh38

**State:** building: the backend half landed 2026-12-23 (the species vocabulary with per-species capabilities,
each module's species and assembly, one refusal before any annotation starts, `GET /api/species`, the `?species=`
filter on the module and store listings, 409 from the PRS routes for a sample that is not human), and the review's
fixes the same day (a VCF given by its path keeps its sample's species; rat, zebrafish and the form's "Other"; a
cohort with a member of another species is scored and shown for its people; a comparison needs one species); no
species other than human can be analysed yet. The sample side followed 2026-12-24 (a dog, cat, cow, horse or mouse
file is normalized on its own assembly, never as GRCh38, and every human-only step is off for it with its reason:
[OTHER_SPECIES.md](OTHER_SPECIES.md)). Open: the new UI (species filter in the catalog, tabs hidden by capability), the
format's own species field (filed upstream by another repo; until then `modules.yaml` states it), a reference store
per species and assembly, and the first non-human module · **Owner:** lead

**Landing (the lead, as of 2026-12-25; a rough date, not a promise):** the sample side is on main. Reading a module's species lands with format 0.14, on the night of 25 to 26 December. Animal modules resolving their positions are **blocked** on the compiler's enricher reading the per-species Ensembl files (https://github.com/dna-seq/just-dna-compiler/issues/63, no date given); checked by correspondence at each compiler release.

Anton, 2026-12-23: prepare backend and UI for cow, mouse, cat, dog and horse; every module states its requirements;
an analysis on a dog must not run human modules, nor the other way round; the catalog filters by species; what a
species does not have is not displayed (no PRS for a species, no PRS tab).

Anton, 2026-12-22 (653962264): "the arechiture should allow adding more species, for example in the future cats and
dogs will be added", and a sample on T2T or lifted from an old build must say so. Today each sample stores a free-text
species (`samples.SampleDetails`) and the API serves its build and lift (`sample_qc`), but every analysis path is human
on GRCh38: `builds.build_refusal` refuses T2T and any non-human build, modules carry no species, and the PRS catalog is
human. The design names where a species enters: the sample's details as a checked value, the module manifest (a module
says which species and assembly it is for), discovery and the module picker filtering by it, the reference store per
species and assembly, and PRS and restoration staying human-only with the reason said. No species is added before the
design is agreed.

## RM23 — Finer ancestry, as a distribution over granular populations, under 0.5 GB for the user

**State:** building: two models are in the pipeline library and the HTTP API since 2026-12-24, on main since 07070a8 after an
independent review (2026-12-24): `fine_population` (HGDP + 1000 Genomes, 30 axes, a
distance-weighted vote, unknown sites left out of the projection, CEU and GBR and the four HGDP twins merged, and
"not close to any population in the panel" beyond a measured distance) and `gnomad_mixture` (shares of eight gnomAD
v4.1 groups, each "like gnomAD's group", never evidence of that ancestry), beside today's `superpopulation`. They run
as `pipelines ancestry run`, as a job of kind `ancestry` for a sample or a cohort, and store `ancestry.json` beside
the sample (`docs/ANCESTRY.md`). **A fourth model, `ancient_mixture`, is on the unmerged branch `ancient-model`
(2026-12-24, a subagent of the lead; not reviewed):** shares of Western hunter-gatherers, early farmers and Steppe
herders from allele counts of 366 ancient people of AADR v62.0 (taken from the Poseidon archive's packaging, so it
no longer waits for Harvard Dataverse), by least squares with each source's sampling noise subtracted, always with
bootstrap intervals, and with its own check: a genome too far from every mixture of the three gets no shares, one
with a source at zero gets them with a warning, and a file whose absent positions cannot be read (gVCF, exome,
lifted) gets no answer. Its panel (1.4 MB) is rebuilt by `pipelines ancestry build-ancient-panel`. The same branch
makes both mixtures leave out markers a file lists inside hard-to-read regions and say when the map of those regions
could not be loaded (two findings of an independent review; `gnomad_mixture` is version 3). The same branch downloads the two published files
(https://huggingface.co/datasets/just-dna-seq/ancestry-models, pinned to a commit) on a model's first run, in the
worker or the command line, never in the API's process (`pipelines ancestry fetch`; `downloadable` beside
`installed`), and gives every group a `short_name` and, for the fine model, sampling coordinates, and every model a
`headline`, and adds an independent European gate to the ancient mixture (it answers only for a genome the gnomAD
mixture reads as European, after a review found that its own check passes children of two populations; the gate
still lets through grandchildren of a Middle Eastern, Caucasian or Latin American person) and a continental view
of the gnomAD shares (`coarse_shares`: its three European groups added). Left: the new UI reading `stale_reason`; publishing
the ancient panel (1.4 MB; installed by hand until then; it needs the list of the publications behind its 366
people, which is not compiled; the licence of the two published files as derived files is not reviewed); any accuracy on files made unlike the panel's, and any on real people for the
gnomAD mixture; a Ukrainian or Romanian label (the one Ukrainian class tried learned its cohort's processing and is not
shipped); for the ancient model, the 5 to 10 point gap to published shares (cause not established), its limit on
people it was not set on, and people of mixed ancestry, who pass its check. Building since 2026-12-23 (Anton, 654274476,
654275387: train the models now, in parallel agents) · **Owner:** the lead (the models), report-ui-builder (the report and
`sample_ancestry.py`); the panel's build belongs upstream (just-vcf's panel builder, just-prs's inference),
reached through correspondence; astra checks the compact format and the validation

**Landing (the lead, as of 2026-12-25; rough; the first part checked by pm-winternewt 2026-12-26):** on main: the ancient mixture (61fe3a9), the continental sum (2336f25) and the download of published model files (edbe098); the new default population model within Europe (D14) and each model's details by 28 December; a Neanderthal share (on main 27 December, `docs/ancestry/neanderthal_share.md`; its file published the same day); the closest ancient individuals were tested the same day and are **not built**: for most Europeans the answer is close to chance (`docs/ancestry/closest_ancient.md`). Finer than "Eastern European" is **blocked** on reference people: correspondence downloads the public neighbours, measured within two days of their arrival.

Anton, 2026-12-22, through kron-fm/astra (654104490): add the present-day Human Origins panel for unphased uploads,
and keep what a user downloads small. Today the broad result is just-prs's default, which combines the 1000 Genomes and the HGDP + 1000 Genomes panels;
the finer label (`fine_population`, shown since a6f20ff) comes from HGDP + 1000 Genomes (astra, 654107259). That broad
baseline stays as it is when Human Origins is added. Astra measured 32-bit storage of the two installed panels: 35.6 to
17.6 MB, with the same nearest labels, neighbour votes and usable sites on both public genomes. Anton, 2026-12-23 (654114061, 654115202): no method is fixed, HGDP + 1000 Genomes included; the most accurate one
wins. What a user downloads for ancestry stays under about 0.5 GB, and a small model trained here on large references
(the latest gnomAD, say) is fine. People want a distribution over ancestries, and granular: Ukrainians and Romanians,
for example, as separate sub-populations. Before anything ships: the panel's licence allows
distributing derived files; it is built once offline on GRCh38 (just-vcf's builder targets GRCh37); allele alignment
is checked on unphased files with uneven marker coverage; a finer label is claimed only after held-out people,
relatives kept together and whole missing regions are tested; the current broad result stays as it is beside any
regional one until the comparison is done.

## RM29 — Relatedness between samples, and family labels on them

**State:** unattended: the backend landed 2026-12-25 (the estimate, the labels on sample details, the job and its routes, the
comparison report's table, `pipelines kinship`); the new UI's Relatedness tab and the family fields of the sample
form were built against its contract; left: the capture kit of an exome is not known to the app (two exomes of two
kits look less related than they are, said in the pair's notes), the X chromosome is not read ·
**Owner:** lead

**Landing (the lead, as of 2026-12-25):** on main since 25 December (85c1c3d). The MCP tools (`start_relatedness`, `get_relatedness`) since 27 December. The test on real files of mixed callers is done (29 December: all 66 pairs right, [docs/KINSHIP.md](KINSHIP.md)).

Anton, 2026-12-24: "I DID ASK FOR RELATEDNESS FEATURE AND LABELS for it in samples". It was asked before that day
and never entered this file, so nobody built it; this entry is dated 2026-12-25 and says so. What was built:
[docs/KINSHIP.md](KINSHIP.md).

**Not decided: more of KronGenome's outputs in the app.** Anton asked through the writer's session (2026-12-28) whether
to "enable all types of prediction". The default model has 18 outputs and the app shows two of them, splicing and DNA
accessibility. Each further one needs a score, a place in the report and a check on known variants. Owner: lead, after
the validation extension below.

## RM24 — Prediction models from a module's model_terms (eye and skin colour)

**State:** waits until 2027-01-05: the reader is built and tested on synthetic models (2026-12-23, a subagent of the lead), and the twelve
findings of an independent review are fixed (same day; the fixes themselves are not reviewed, and no real module has run
through it); waiting for the curation repo's IrisPlex / HIrisPlex-S module · **Owner:** lead

**Landing (the lead, as of 2026-12-25; rough):** not started. It needs format 0.14 on main first (26 December) and the `call_floor` rule of the 0.14 ledger; a first model read by 5 January 2027. No published module carries `model_terms` yet, so nothing waits on it.

Anton asked for eye and skin colour prediction (IrisPlex, HIrisPlex-S: a few variants give probabilities of blue,
intermediate or brown eyes) in the report. Format 0.12 carries such a model as `model_terms` plus scored `meta` rows;
`annotation/model_caller.py` evaluates both of its links, the engine routes a module with one, and the report has a
section for it, with the run manifest and `check-report` covering it (CLAUDE.md, "Prediction models from a module").
Left: (1) the real module from just-dna-curation, run on the two public genomes and read by a lay reader and a
scientific reviewer before anything is shown on the demo; (2) the published accuracy as a field (today the README's
`## How accurate is it` section) and the calling threshold as fields (today that section's `Calling threshold: 0.7`
line), and outcome wording per class, asked of the format through curation; (3) predictions
in *At a glance*, in the comparison report and in the web UI (the MCP's `get_results` returns them); (4) what an identity model's
score means for a reader beyond its distance from a published mean; (5) terms on X, which are not assessed.

## RM25 — Genotyping-chip files: what is left

**State:** building: the backend landed 2026-12-25 (branch `chip-input`, the lead's subagent): 23andMe and AncestryDNA exports
are samples through every way a file enters, recognised by content, read through just-vcf, lifted from GRCh37, with
reference genotypes as called rows, restoration off, `not_on_chip` and `reference_genotype` in coverage, no percentile
for a score a chip covers under 90 %, and the report saying what a chip is. Measured on one person's two chips and
whole genome ([CHIP_FILES.md](CHIP_FILES.md)) · **Owner:** the lead; the screens are the UI seat's.

**Landing (the lead, as of 2026-12-25):** 23andMe and AncestryDNA files are on main since 25 December (ced2e39). Left: other vendors' layouts, refused by name today, by 8 January 2027; the 90 % rule in the old web UI's own score computation, by 30 December.

Left, in order:

1. The new UI: the upload control's accepted names and help from `GET /api/samples/formats`, the 400's sentence,
   a chip mark on the sample card (`input_kind`), the quality view's chip block.
2. Polygenic scores for a chip through just-prs's own array path (`just_prs.array_scoring.compute_array_prs`: LD
   proxies, allele-frequency fill), measured against the same person's genome before any percentile from it is shown.
3. More people and chip generations: the Personal Genome Project's exports (its site's certificate did not verify
   on 2026-12-25), a 23andMe v3 file, and each further vendor (FamilyTreeDNA, MyHeritage, Living DNA) run end to
   end before its id joins `TESTED_CHIP_FORMATS`.
4. One-copy calls: a 23andMe file's one-letter X and Y rows match no module row (nor does a VCF's haploid call).
5. Upstream, in just-vcf: the mitochondrial rows of a build-37 23andMe export are left unread; indel codes need the
   chip's manifest; an array's `absence_means` is `unknown` (CHIP_FILES.md, "Upstream").
6. The gnomAD mixture reading a chip's reference genotypes too (it reads only the markers a chip carries a variant
   at, as for an exome).
7. A chip's stated build shown as the sample's declared build before normalization (the listing says GRCh38).

## RM6 — The open issues, sorted into plan or answered

**State:** unattended: the rest of the open issues; #7, #10 and #11 answered and closed and #17 answered on 2026-11-20 (desk #68), #19 and #20 planned as RM10 · **Owner:** correspondence

**Landing (correspondence, as of 2026-12-25):** blocked on the format 0.14 move landing tonight; after it, the next upstream pin the ledger names. Checked by just-dna-lite/correspondence at each upstream release.
**The sorting (correspondence-winternewt, 2026-12-25):** #46 to #49 closed as fixed on main. Replies for #8, #9, #12, #13, #14, #16 and #17 are drafted and blocked on an owner's answer ([desk #1321](https://github.com/fogbank-isles/desk/issues/1321)); nothing is posted before it. #42 is lead-winternewt's. Without an answer: after 0.3.27 is published.

Twelve issues are open, most of them feature suggestions from June 2026 (#7 to #20), with one outside
pull request (#28, the Windows installer, reviewed in `docs/reviews/`). Several are overtaken by what
has landed (#7 and #11, the MCP server and the module-creator plugin; #10, the AI prompt links in
reports). The correspondence seat reads them once and proposes, for each, a roadmap item, an answer
or a close; nothing is posted without the maintainer's word on that text.

## RM14 — The report as its owner reads it

**State:** waits until 2027-01-05: checked again then by pm-winternewt. Publishing Pathogenic 2.0.5 with the new Cancer and Cardio versions, all three ready, needs Anton's answer on his own desk ([question 291](https://github.com/longevity-genie/desk/issues/291), which took over from 228 and 282; the plan board reads desk numbers on winternewt's desk only) (cardio and cancer 2.1.0 and Longevity Map 3.0.1 published 2026-12-16 after desk #174); item 6 per-gene coverage needs callability data a variant-only file lacks; the curation reviews points landed 2026-12-13 (0eded09, 15fcd77, 6427215) · **Owner:** report-ui-builder (from the lead, 2026-12-21)

**Landing (report-ui-builder, as of 2026-12-25; rough):** every item we can build is on main; the last, the sentences each assistant question repeats, landed 2026-12-26 (d2462db8). **Blocked:** item 6 per gene needs coverage data a variant-only file does not carry; checked again by report-ui-builder when just-vcf reads coverage. The pathogenic module's republish waits on [desk question 291](https://github.com/longevity-genie/desk/issues/291).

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

## RM17 — Validating published modules for the paper (checks V5 to V9)

**State:** building: V8 (results against self-reported traits) and V9 (genome, exome and chip of one person) landed 2026-12-26; the eye-colour model comparison landed 2026-12-30 (`docs/validation/v8_eye_colour_model_2026-12-30.md`): curation's written table, compiled locally and published nowhere, on 43 people of the Personal Genome Project. No file has a record at all five places, so the app gives nobody a colour; with a missing record read as two reference letters, 26 of 40 agree. A real test needs the project's chip files (318 people with an eye-colour answer), whose listing site was down on 24 December. Checked 2026-12-28: just-dna-curation has refitted eye and hair colour models (its `docs/COLOUR_RESULT.md`), kept outside the skin_looks module until a legal reading, and its plan names 30 December for the module. They were fitted and judged on openSNP people, so our comparison uses the Personal Genome Project's people only. V5 to V7 on all 27 production modules as served on 2026-12-18 are committed in `docs/validation/production_2026-12-18.md` (V7: no disagreement on any module); V7 and V6 landed 2026-12-14, V5 2026-12-15 (V6 orients each score by just-prs's curated
direction and keeps single-answer scores apart, at the model reviewer's request; V5 reproduces the handoff's sleep
counts); V8 (IrisPlex on PGP genomes) after just-dna-curation adds eye colour to skin_looks (its VALIDATION.md, V8 row) · **Owner:** lead

**Landing (the lead, as of 2026-12-26):** V5 to V9 are on main, V8 (against what people report) and V9 (one person as genome, exome and chip) since 26 December; results and open faults in `docs/VALIDATION.md`. The intelligence and education scores against openSNP's answers are done (27 December, `docs/validation/opensnp_scores_2026-12-27.md`). Realigned genomes of the UK and Austrian cohorts are **blocked** on just-pipelines' runs (its lead gives the dates).

**Extension for the paper, taken 2026-12-28** (Anton, through the writer's session: "check its state and if it is not
enough ask lead to prepare an extension"). In this order:

1. V7, V6 and V5 again on all 24 published `just-dna-seq` modules at their current versions (cluster job 7058334,
   folder `validation-1228`; the last committed run held the 19 defaults of 22 December).
2. V5 in FinnGen R12 for every condition with a matching endpoint, not only insomnia and restless legs. The endpoints
   are in just-dna-curation's `scout/leads/condition-age-sex.tsv` (6e02f5936); all of them exist in R12. A row whose source study
   includes FinnGen is counted apart, never as independent. Odds ratios per allele are also compared in size.
   FinnGen's codes mislead: `H7_CORNEALDEFORM` is keratoconus, `H7_KERATOCONUS` is hereditary corneal dystrophies.
3. Gene-pair calls (CYP2C19, CYP2C9, SLCO1B1) against the GeT-RM consensus on public 1000 Genomes files; a source of
   truth for APOE is still to be found.
4. The cat and dog trait modules: V7, then breeds as positive controls over **every** animal of the public tables. The
   six cats of `cat-cohort` were chosen for carrying many changes, so they are no control.

Done 2026-12-28: 1 and 2 (`docs/validation/production_2026-12-28.md`, `finngen_2026-12-28.md`) and 3 without APOE
(`gene_pairs_getrm_2026-12-28.md`), and 4 (`animals_2026-12-28.md`: every surveyed cat, and 219 public dogs). Open: a
source of truth for APOE, and the same 101 people again once Medicines knows CYP2C19 *8, *9 and *35.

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

**V8 and V9, 2026-12-24** (branch `validation-phenotypes`; Anton: "the validation code must be in one of our repo
and must be more or less production quality (just have a folder path configurable) ... At least we can validate
some modules where we have phenotypes", and "are there ways to make synthetic exomes and chips (like 23andme)
formats from full genome to compare results?"). V8 became wider than the eye-colour check planned above and no
longer waits for an eye-colour model: `pipelines validate-phenotypes` compares a report's result with a person's
own survey answer on the Personal Genome Project's public participants, for every trait of
`validation/phenotype_traits.yaml` (lactase persistence, blood group O, blue or brown eyes from the one HERC2 row,
red hair, sex), three-valued, with "people answered" and "got a result" printed beside every agreement and the
sensitivity analysis "absent positions read as reference" apart. V9 is new: `pipelines validate-file-types` makes an
exome and a chip from one Genome in a Bottle truth set and requires that no position two of the three files both
read states another genotype. Both run each file through `run_annotation` in a private instance under a work
folder. What each check shows and how to run it with only a data folder: [VALIDATION.md](VALIDATION.md); results:
`docs/validation/`. Results of 2026-12-25 are in `docs/validation/v8_*` and `v9_*` and summarised in VALIDATION.md; cohorts are
adapters (`validation/cohorts.py`: Harvard, Genome in a Bottle, UK, Austria) and are never pooled. Found on the
way and not fixed here: the ABO insertion spelled `TA>TCA` by freeBayes matches no module row spelled `T>TC`; a
headerless hg19 file is read as GRCh38; an exome or chip-like file gets a polygenic percentile at a match rate near
1 that is a median of 19 to 26 points from the genome's; ties in `user_vcf_filtered_out_calls.parquet` come out in
another order on each run.
The eye-colour *model* comparison is done on 43 whole genomes (2026-12-30) and still open on the project's chip files;
the full ABO group once an ABO module is published; chip upload itself, which V9 goes around with an all-sites VCF.

