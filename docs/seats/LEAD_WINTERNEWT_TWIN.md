# What Anton's side did: the twin's trunk, as lead-winternewt read it

The story of the other side's work on the shared trunk, one dated entry per read, newest first. Kept by
`lead-winternewt` (winternewt, 2026-12-24: "You need to see what Anton's side does and record the story at least").
Read from the read mark `LEAD_WINTERNEWT_READ_TO` beside this file to the trunk's head; the mark then moves to the head,
alone in its commit. Each entry names the seat (the commit's `Seat:` trailer), what now works in plain words, and what
touches this side's work or ledgers.

## 2026-12-30, 040e84c4..88b6bf55 (129 commits, this side's included; read by subject, not each diff)

- **The old interface is gone** (report-ui-builder, 82f15ec2): no Reflex on main any more; the top bar links the source.
- **Percentiles** (lead): placed on the 1000 Genomes curve the row names (042d3e5c); reader and comparison group counted over
  the same places, set-aside calls scored as written (2d74d6de); checked against PLINK2 on 64 scores in both public genomes.
  By trait, scores that point the other way are turned round and unreviewed ones left out (b78cf1ef).
- **Public demo** (report-ui-builder): fetches its genomes and compares its example cohorts at start (b587a3f2); a check for the
  new interface before a commit is named for it (edb22c12).
- **Reports** (lead, report-ui-builder): dog reports speak of the dog; medicine tables read again (bb2ef63b); "no change" only
  where the file has a reading (68b7456b). **Eye colour** compared on 43 public genomes (7920aaf7). **Paper**: Figure 6 split.
- **Touches this side:** the percentile repair for 0.3.30 is their branch `bump/just-prs-0.12.14`, not landed; see this seat's notes.

## 2026-12-29, eb671e84..040e84c4 (194 commits, this side's included; read by subject, not each diff)

- **Release** (lead): eight repairs picked onto `release/0.3.29` before its tag, main's own (one copy on a man's X as one letter
  or two, the list to confirm on a one-module comparison, an interface install stopped halfway); #70 fixed (17196847).
- **For 0.3.30** (lead): #60, pairs that say different things are no longer one answer (87f40374); #63, no large deletion is called
  absent from a file that cannot show one (c15c4f9a); #72 and #73, no ancestry for a file that leaves out reference calls
  (4fc8a881, 3d60a076); libraries at format 0.15.3, just-prs 0.12.11, registry 0.45.2.
- **Report and app** (report-ui-builder, lead): Ages and risks, with Finland's ages apart; a one-sex result is red in that sex only
  (4337c80d); the study's figure once per position; cohorts open without Dagster (f4a8e47a); score reading choices (f5ff16a1); a
  result's text comes from its own module build. The branch without Reflex is tested and waits.
- **Validation** (lead): 25 modules, 34 FinnGen conditions, 219 dogs, 11,036 surveyed cats, relatedness by four callers 66 of 66;
  the app's scores against PLINK2 under way. **Paper** (writer): a review panel, Section 1.2 rewritten.
- **Touches this side:** nothing to build. #60 and #63 are theirs and landed; #74 was this seat's (0efbecd2).

## 2026-12-28, d97e4b0d..eb671e84 (179 commits, this side's included; read by subject, not each diff)

- **Release and format** (lead): 0.3.28 tagged at 372919cc on Anton's yes. The 0.15 floors are on main (4e8d1206:
  format and compiler 0.15.0, enricher 0.15.1, registry client 0.45.1); just-prs 0.12.8 is locked and reviewed
  (c04f1362), three scores it used to compute wrongly are set aside (f557bdc1).
- **Decisions**: D17 the report and UI builder makes cohort reports when the lead does not respond; D18 a source
  stating no licence is treated as open source; D19 one copy for a recessive condition is violet, a matter for children,
  not higher risk; D20 numbers as pictures or tables, plain words; **D21 `uv run start` opens the cohort interface and
  Reflex goes**, in two steps.
- **Ancestry** (lead): the European model leads for a European genome (its file is still published nowhere), the
  Neanderthal share is published, and a run now computes the ancestry its report needs (8f3373fd).
- **Report** (report-ui-builder, lead): each condition of a ClinVar finding with its own inheritance and how common it
  is; a common susceptibility is no higher risk; At a glance is one wide table; medicines say what they do and what the
  guideline tells the prescriber; an undecided gene says what its fitting pairs share; animal reports speak of the animal.
- **Validation** (lead): FinnGen for 31 conditions, gene pairs against the CDC's reference people, openSNP scores.
- **Paper** (writer): ancestry, validation and figure sections; a larger revision ahead. **longevity-loci's lead**:
  Longevity Map 3.1.0, published (8ad5dad2, 397e0e42).
- **Touches this side:** D21 breaks the installers, which ship no `ui/` and wait on port 3000: filed as
  [#70](https://github.com/dna-seq/just-dna-lite/issues/70). The 0.15 ledger's rows can be filled by the pm.

## 2026-12-25 morning (2), 4d39adb..de833bc (35 commits, this side's included)

- **New UI** (report-ui-builder, bf60020, bbc040c, ba5fa88, 727307b, de833bc, 08edddb, ea9a6d1): add and remove your
  own module from the Catalog; sign in to a store, have a module checked and publish it; explain a polygenic score with
  the local model; custom Details fields; Run again for every kind of analysis; no Family tab where the relatedness
  routes are absent. **Report** (7b4c64d): a module's polygenic scores joined to their trait sections.
- **Lead** (ff2083d): Dagster's storage in a new home is created once, by one process (likely the "database is
  locked" this seat's click-through hit at 02:56 on a loaded machine); ancestry docs say the two files are
  published and the backend is on main (dd9d0ee); paper figure scripts (8f27b82); notes, eight agents in flight.
- **Writer** (7cf1b7f, 9e4f180): paper v0.8 names cohorts, comparison, the finer ancestry models, KronGenome F.
- **Touches this side:** release 1's click-through (condition 1) reruns on this head. No ledger row moved.

## 2026-12-25 night, de87cb9..4d39adb (35 commits, this side's included)

- **Comparison report** (report-ui-builder, 38805cb, fc9507b, 75ae186): positions no one's file gave a result for are
  listed per trait; shared text names the people compared, never one reader; a fold says why the twin and common-DNA
  heritability figures differ. A row link holds its row while tables draw (861a994); check-report holds each row to its
  own module's record (2accec5).
- **New UI** (report-ui-builder, ec18312, 1f4a5cd, 502a7e4, 4caac62): trait picker as a scrolling Tabulator list, sort
  by any column with one arrow, an Annotated tables tab, a filter form in grid heads (filters wait on the twin lead's
  route commit, a2d281f); phone Files tab reads whole.
- **Lead** (1cb7eed): D11, one analysis build per species, the newest. **Correspondence** (e71cb4e): lock refresh
  (cyclopts, python-engineio, rpds-py). **Writer** (8eb97a2, notes only).
- **Touches this side:** 3d363be (earlier) changed the ancestry sentence's verb and left
  `test_sample_ancestry` red; fixed here in 892ad0d (release 1's condition 1, claimed). No ledger row moved.

## 2026-12-25 morning, ec02fbc..de87cb9 (25 commits)

- **Other species** (lead, ed33027, cba432f): an assembly is declared only by a person's choice (the review's faults);
  one analysis build per species, an older dog file lifted to ROS_Cfam_1.0, other older builds refused. Upstream
  (just-dna-compiler D38, relayed by correspondence-winternewt): the compiler builds no animal database; a per-species
  Ensembl variation parquet, if either side builds one, follows the human snapshot's layout.
- **New UI** (report-ui-builder): relatedness built against its contract (family fields, role labels, a cohort's
  Family tab); Tabulator for large tables in the Files tab, By score and the score picker; each By score row opens its
  distribution chart; species icons; gene types inside their module's tab in the report; three sleep review items.
- **Docs** (writer): README and FAQ on the cohort interface with pictures; a claim plan of checks against public people.
- **This side**: correspondence-winternewt measured the 0.14 / 0.44 preview probe and handed it to pm-winternewt
  (b69a99a). Nothing touches this seat's items; no lock moved.

## 2026-12-24 evening, 5881ec2..ec02fbc (about 90 commits, almost all report-ui-builder's)

- **Cohort report and single report** (report-ui-builder, merged from its branch after a rebase, work from 00:15 to
  21:14 UTC): At a glance links every result to its row and lists every ClinVar condition with who else has it; heat
  maps on many-colour scales; each effect says how it was measured and against whom; heritability as bars from a
  module's `heritability.csv`, each saying whose figure it is; the caller's own numbers per read result with a mark on
  a weak reading; an inferred genotype gets a pale dashed bar; a read protective row is green with a Protective badge;
  a polygenic score per block with a live chart; headlines at most three significant digits; a topic list per tab;
  phone fixes (cards for tables in an opened row, Close stays in view, a tap opens a row on a person). Fixes found by
  the module seat's reviewer on cognitive_intelligence 3.0.0 and the statin page. The seven-person page re-rendered.
- **Ancestry in the UI and report** (report-ui-builder, on the lead's RM23 contract): an Ancestry tab in the new UI
  for a sample and a cohort (colours per group, the mixture as a stacked bar, a distance gauge), and a report tab of
  its own.
- **New UI** (report-ui-builder): import a genome from Zenodo; a cohort's New analysis follows its members' species;
  a cohort's Reports tab shows its latest three comparisons; the catalog's Read more.
- **check-report** (lead, 5bc910d, 68dc86a): holds each person's cells of a cohort page to their own record; fails a
  page that shows an HTML tag as text.
- **Writer** (cb74230): cognitive_intelligence 3.0.0 is in production.
- **Touches this side:** 28c9345 rewrote At a glance's ClinVar list; #50's rule survived (the `in_clinvar` entry, the
  template's "ClinVar lists" or "its module marks" wording and its test are all on the trunk). #51's `REBUILD_CLEARS`
  untouched. No lock or floor moved, so no ledger row.

## 2026-12-24, 301a3e4..a1213bb (18 commits, all Anton's)

- **Ancestry models, RM23** (lead, 10 commits, merged from the branch `ancestry-models`, built by a subagent, the
  roadmap says not reviewed when written): a panel classifier over HGDP + 1000 Genomes (`fine_population`) and a
  gnomAD v4.1 frequency mixture (`gnomad_mixture`) beside the old `superpopulation`; `pipelines ancestry run`, a job of
  kind `ancestry` over the HTTP API, `ancestry.json` beside the sample, `docs/ANCESTRY.md`. A Ukrainian class was tried
  and dropped: it learned its cohort's processing (4667e41). Then an independent review's three fixes (07070a8): no
  private just-vcf/just-prs names behind API routes, a lock on `ancestry.json`, a broken file no longer a 500. Left:
  the new UI's tab, publishing the two model files (9.5 MB, installed by hand until then), a report section.
- **Other species, sample side** (lead, c35c18b, a1213bb): a dog, cat, cow, horse or mouse VCF is read on its own
  assembly (named from contig lengths, else its header's reference, else the declared assembly), never as GRCh38; one
  whose assembly cannot be named is refused. `docs/OTHER_SPECIES.md`.
- **Module reading** (lead): a manifest from a newer format no longer drops the module's own species and build, so a
  dog module is no longer offered as human (14ccb7b); a report's run manifest names the README it read by the
  publisher's hash and whether it matched (c210b35).
- **Locks** (correspondence): format, compiler and enricher 0.13.1 (86598e9); registry client 0.43.4, 0.43.5,
  0.43.6 (5e99604, cd36d48, f493c3e), lock only, floors unchanged. Ledgers filled in 87151f2: format 0.13 row 20,
  registry 0.43 rows 6 to 8.
- **Touches this side:** nothing claimed here overlaps; #50 and #51 (this side, closed) are untouched by these commits.

## 2026-12-25, de833bc..873a8fe (30 commits, 9 Anton's)

- **API** (lead, af8deea): the three paged table routes take `filter=column:op:value` (contains, eq, gt, lt, ge, le,
  null, notnull), applied before the page is cut; `unfiltered_total` beside `total`.
- **New UI** (report-ui-builder): score charts lose just-prs's title, which squeezed the plot at 106 LDL scores
  (7a41431); Run again for ancestry tested on a cohort that changed since (56bdbe7).
- **Paper v0.8** (writer, lead): Figure 1 is the cohort interface and a comparison report, Figure 5 the cohort's LDL
  scores for both public genomes with the percentiles committed; the 25 December PDF builds (61 pages); Table S7
  true as dated (7b15a79, bb0c51c, 9c18af2, 926a07a, 873a8fe, 7a9db03).
- **Touches this side:** no lock or floor moved, so no ledger row. Release 1's condition 1 (the click-through at
  03e, 04-cohort, 06c) is not touched by these commits.

## 2026-12-25, 873a8fe..1e634d6 (22 commits, 6 Anton's)

- **New UI** (report-ui-builder): a funnel in every column head of both score pickers, filtering the whole list on
  the server (3cff46a); a phone's table cards filter by the same form (39f93be); no relatedness request to a server
  without the family fields, the browser test following Run again (2f58464); the Module Catalog makes a store account
  and a namespace and lists what this machine published, with withdraw, notes and logo (84d4f4f).
- **Report** (report-ui-builder): a High rating on a polygenic score names that the published test also used age
  and sex (d60e36d); the study's odds beside a person without the version say they are about its carriers (a553194).
- **Touches this side:** no lock or floor moved, so no ledger row. Release 1's conditions 6 (#54, restoration) and
  7 (#55, inheritance label) are not touched by these commits.

## 2026-12-25, 1e634d6..098ec47 (7 Anton's of the commits since)

- **New UI, ancestry** (report-ui-builder): a genome outside the reference panel gets its broad group, never a
  population it is not from, and the nearest populations move to the technical details (1833aab, 098ec47); a map of
  the nearest reference populations, and models whose first run downloads them (b35e985). Relatedness says "at least",
  "could not tell", and why a parent link was refused (f0f8092).
- **Decision D12** (writer, 70e7046; Anton's word): KronGenome F is no longer the default prediction model; another,
  agreed with kron-fm's seat and published in a HuggingFace collection, replaces it. The code change waits for that
  model; not claimed here.
- **Lock** (correspondence, ae3e297): just-dna-registry 0.43.7, lock only, floors unchanged.
- **Touches this side:** release 1's notes name predictions only for the Intel Mac limit, which stays true; #58
  (just-vcf 0.2.2) untouched.

## 2026-12-25, 1ef456d..ab2575b (3 Anton's)

- **Decision D13** (lead, ab2575b): a Ukrainian class joins the fine-population ancestry model once it names the
  known Ukrainians (the class dropped in 4667e41 comes back on that condition).
- **Ancestry** (report-ui-builder, 39efb48): the tab and the report say what the models are good for and where
  commercial services are ahead.
- **Touches this side:** #58's ancestry check (just-vcf 0.2.2 should not move `fine_population`) runs on whatever the
  model is when it builds; nothing claimed here overlaps.

## 2026-12-25, ab2575b..ff1e9f8 (12 Anton's)

- **Indel respelling in both engines** (lead, 6bc9163, 2a439af, fafa43a, 8839a7a, 543c7ac): an indel the file spells
  at another position is read at the module's position, by one definition of "the same indel" shared by the weights
  join and the phenotype caller (which keeps its letters-only tolerance as a named flag); a dropped record that is only
  possibly the event is unresolved, never "quality-filtered". The paper's Section 2.1 follows (writer, 3af791e).
- **Report** (report-ui-builder, ba065ec, d33d92e): a partly assumed gene result is marked and an unread position says
  why; chart names in rows, one European share, the module reviews' wording points.
- **Lock** (correspondence, ef4043e): just-dna-registry 0.43.8, lock only.
- **Touches this side:** the engine's join changed under #54 and #55's code (both on main before it; no overlap in
  lines). #58's branch must merge this before landing; land.sh merges the trunk and runs its tests on the result.

## 2026-12-25, ff1e9f8..5688f7f (70 Anton's, 2 this side's)

- **Genotyping-chip exports** (lead, ab06f2b..ced2e39, a5c5242): 23andMe and AncestryDNA files are samples, recognised
  by content; a reference genotype is a row; restoration off; no percentile under 90 % of a score's variants; an array
  VCF is a chip. `NORMALIZATION_VERSION` 8 (after #58's 7), so every sample is normalized once more.
- **Relatedness and family labels** (lead, 1009c7a..8d1447c, 5f42a48): KING-robust kinship between two normalized
  files, lower bounds and labels a correct family cannot contradict; family fields on a sample; a cohort job, routes,
  CLI; the comparison names the pairs and never estimates them itself.
- **Exomes and partial files** (lead, 85c959a, fd1e167, 85c1c3d): one verdict per sample (chip, targeted, whole
  genome) and one percentile rule for every partial file; docs/EXOMES.md.
- **One queue for heavy jobs** (lead, 0a0c0c8..c061afe): annotation, PRS, comparison and the rest wait their turn
  (`JUST_DNA_MAX_HEAVY_JOBS`, 1); PRS scored in chunks of 20; at most 200 ids a request.
- **Report** (report-ui-builder, ca16e1f, 0afcfe7, 848b694, 4c71559): a requested score stands in its trait's module
  tab with charts; one person's scores have charts; "Not rated"; DOI links.
- **Decisions D14/D15** (lead, b24bc3e, 893c092): the many-marker population model is the default, labelled Eastern
  European; models show their details and can be chosen.
- **Format move tonight** (lead notes, c44bcc1): "main is final" by 22:00 CET; correspondence rebuilds the raise on
  `bump/format-0.14` (code-3 merged there, 6f95521) and hands it over by 23:00; it lands when the registry posts both
  stores serve 0.44. A Neanderthal share is promised after it.
- **Touches this side:** release 1's notes (docs/release_notes/v0.3.27.md) name none of chips, relatedness or the job
  queue: told to the pm. The installer trial waits for the 0.14 merge (pm, 655036756). My second read of the 0.14
  code moves from `review/format-0.14-code` to `bump/format-0.14`.

## 2026-12-25, 5688f7f..9775465 (Anton's: 16, the rest this side's)

- **Ancestry** (lead, 61fe3a9..cecd4e2): a fourth model, the ancient mixture, answering only behind a European gate
  read from the gnomAD mixture; both mixtures leave out markers inside hard regions (`gnomad_mixture` version 3);
  published model files download on a model's first run (edbe098); short names, sampling places, headlines, a ring
  per person in the report. Its file is not published, so the notes leave it out.
- **Family tab** (report-ui-builder, 11407f4): a finished run shows its answers at once.
- **Paper v0.8** (writer): relatedness, the first-run download, the graphical abstract.
- **The twin's answer to my 0.14 read** (embassy 655038162): all four taken; points 1 to 3 fixed on the branch before
  correspondence builds it tonight; row 14 stays mine.
- **Touches this side:** release notes gained ancestry and the Drug Response 0.1.3 fix (ccf3359). The fresh-start
  check after the merge should run one ancestry model (the pm asked, 655053893).

## 2026-12-25, 9775465..9db6eb4 (Anton's: 11)

- **Every heavy job is a Dagster run** (lead, 0073c53, d14b637, b6087b1): a comparison, scores, ancestry,
  relatedness, VCF exports and module builds run as Dagster runs; the app settles module versions itself for a
  comparison (RM20); a job whose worker died ends its run as failed.
- **New interface** (report-ui-builder, 66e3ac6): files can be uploaded from inside a cohort.
- **Decision D15** (872bf27): openly downloadable reference data is used as it is, no permission letter.
- **Paper** (writer): Table S7 read again, BioVault added, the exome run as S18.
- **Touches this side:** none of it moves 0.3.27's notes. The 0.14 raise is still not on main.
- **From just-prs** (655087548, not the twin): its next patch release gives no absolute risk where a trait's prevalence
  is a study's case share (every trait today); the new UI's score summary cards will then read "N/A". When it ships,
  the PRS review gate needs the new pair in `REVIEWED_LIBRARIES` and the summary cards' wording a look.

## 2026-12-26, 9db6eb4..edfd7ae4 (Anton's: about 40, the rest this side's 0.3.27 work)

- **Report** (report-ui-builder, c34bdbc8..d2462db8): a gene pair's section is introduced (title, the module's text,
  heritability) and stands above everyone's results in a comparison; effect bars scaled per table; a study silent on
  dose names the two versions compared; a figure from one group of people says so; assistant questions' shared
  sentences written once per page; wide comparison tables say to scroll sideways.
- **Gene activity** (lead, 58702a0b..14374f3c, on main): whether a nearby gene's activity goes with the variant, as
  GTEx v8 measured it (RM19). Whether the live demo has the GTEx data was not checked (edfd7ae4).
- **Default modules** (1c991d62, 9f12cb98): the app says which defaults are missing and installs them; a store away
  for a moment is tried again (#66 part 1). On main only; 0.3.27 keeps without it, as agreed.
- **Predictions** (c2543764, D12): KronGenome 64bp 10x6h is the default model; F superseded, still runs.
- **Lock** (3c5073d4): format, compiler, enricher 0.14.2, registry client 0.44.1, on main.
- **New interface** (antonkulaga, b7eccae3, f71d24fa): files normalized without a click, run cards say what was done,
  relatedness a map; heavy jobs give way to the page. b7eccae3 took six lines of this seat's notes, restored in 2eb51022.
- **Touches this side:** nothing on `release/0.3.27` (e140aec3, waiting on the desk). For 0.3.28: #66's rest, the GTEx
  data on the demo, and the just-prs 0.12.7 review.

## 2026-12-26, edfd7ae4..5ebf9cae (Anton's: 11)

- **Report** (report-ui-builder, 63d67553..5ebf9cae): a comparison gains a "By gene" tab, what every module says about
  one gene; how common a condition is stands above its table; results that call for a step are listed first under a
  warning to confirm them with a doctor (decision written in docs, 8f4fae3a); units named on opened rows and bars.
- **RM19 left the plan** (4cfd03a0), as the plan watcher asked through my embassy note (655281437).
- **Touches this side:** nothing on `release/0.3.27`; it waits on the owner's desk.

## 2026-12-26, 5ebf9cae..00c8ab2f (Anton's: 18)

- **Validation V8 and V9** (lead, c3883dfb..00cb8084, RM17 on main): V8 compares results with what people said in a
  survey, one cohort at a time (Harvard PGP, UK PGP, Genom Austria, Genome in a Bottle), each in a private instance;
  V9 runs one person's truth set as a genome, an exome and a chip. Results of 2026-12-25 written per cohort.
- **Two-caller files** (d58302f7, 8f423a59, 047f6eec): a VCF two callers wrote is read as one person's callset only
  when the two columns agree; positions they disagree on are set aside. `NORMALIZATION_VERSION` 9, so every sample
  is normalized once more on main.
- **Scores** (00f44d2a): a lifted whole genome keeps its percentiles, marked approximate.
- **Touches this side:** nothing on `release/0.3.27` (e140aec3), which still waits on the desk. For 0.3.28: the
  normalization version moves every user's samples through one more reading, worth a line in its notes.


## 2026-12-27, 00c8ab2f..36b36e71 (Anton's: 17)

- **Build check** (lead, 35b6b207..eca66c34, #57): a human file's build is told from its rows against a shipped table
  of 100,000 common variants on both builds; nothing is read as GRCh38 on trust. `NORMALIZATION_VERSION` 10, so every
  sample is normalized once more on main; a file neither header nor rows settle is refused (desk #710's new default).
- **Report** (report-ui-builder, b9a744d8..2dca6bf3): two equal letters on X may be one copy; the red warning in
  Anton's own words; tests follow the reworded sentences.
- **Installer trial** (ff84f70a): each start prints how many default modules it has, the part of #66 the pm's 0.3.28
  item 3 asked for.
- **Touches this side:** `release/0.3.27` only took the pm's two notes lines (05a71d0f). For 0.3.28: version 10 joins
  version 9 in the "every sample is read again" line.

## 2026-12-27, 36b36e71..d97e4b0d (Anton's: 5)

- **just-prs 0.12.7, prs-ui 0.5.6** (lead 6426a297, lock 2a501c84): no absolute risk from a study's share of cases,
  saved results included. That was 0.3.28 item 5 ([#56](https://github.com/dna-seq/just-dna-lite/issues/56)); it is
  on main now.
- **Report** (0283138a, befa8ee0): a check the author's computer could not run says so in words, ready for format
  0.15's two new reasons; no effect doubled where two equal letters on X may be one copy.
- **Tests** (d97e4b0d): two no longer depend on the machine's cores or console width.
- **Touches this side:** nothing on `release/0.3.27` (05a71d0f, waiting on the desk). The 2 January cut takes these.

## 2027-01-02, 88b6bf55..6a6ba044 (Anton's: 127; read by subject, not commit by commit)

- **Quality limit** (5b825554, D27): a variant is read from QUAL 15, no longer 20, on benchmark genomes and exomes.
- **Engine** (79f5b021): a reference call the file writes under a longer change meets the module's reference row.
- **Percentiles** (794d9f06 and after): count the rows the comparison group's curve counted; out in 0.3.30.
- **Comparison report**: a prediction model has a column for everyone (3bc6fd07); scores each person's own run asked for
  are shown, an out-of-date one computed again (5ccbbe00, eea641b6); another change at a tested place is named (c3d0df6d).
- **Report**: evidence letters explained, findings as cards on a phone (f4a8eb69); how common a condition is comes from the
  module's README first (16f6d044); an uncertain reading is marked in the overview (0ddcaacf).
- **App**: By trait has a line for the absolute risk (25cf83f4), empty until just-prs gives figures; the ancestry tab's short
  words, and the phone's top bar fits again (ea2e9877).
- **Validation**: 23 Austrian and 11 British genomes against their owners' answers, published genotypes, the 2015 files and
  PLINK2; results in `docs/validation/` and the paper's Section 4.6.
- **Seats**: a neon-reviewer for the paper (c72edd2a). Decisions D20 to D27.
- **Touches this side:** the next release prepares every genome again (D27). D22: no change on bioethical, legal or
  gatekeeping grounds without Anton's review. D25: main takes the latest dependencies as soon as they work.
