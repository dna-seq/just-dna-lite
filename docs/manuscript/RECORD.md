# Running record for the papers

One entry per result or decision a paper may use, written the day it lands, never reconstructed later from
memory. Each entry says what was run or decided, on what data, what came out, and where it came from (a
commit, a benchmark file, a message). Kept by the reviser seat (`docs/seats/REVISER.md`); it spans rounds.

The record starts on 2026-11-29, when the seat took on writing. Earlier results are in the round folders, their
`changes-from-*.md` files, `benchmarks/` and the git history; they are not copied here.

## 2026-11-29

- **Restoration never treats a quality-filtered call as an absent site** (main f5140aa, lead; GitHub issue 39,
  outside reporter, synthetic data). Before it, a site the caller emitted but the quality filter dropped could be
  restored as homozygous reference. Normalization now keeps the dropped positions beside the parquet
  (`user_vcf_filtered_out_sites.parquet`, normalization version 3) and restoration counts them as emitted,
  RefCall records included; with no such record, restoration is off. Its test fails on the old code and passes on
  the new (commit message). Paper: Supplementary S12, "at sites the caller did not emit", holds as written.
- **Format, compiler and enricher 0.9 and registry 0.35 taken** (main 857d0b7, lead). Both registries
  report registry 0.35.0, format 0.9.0 (correspondence seat). The Ensembl lane's Parquet files still carry
  `chrom, start, ref, alt, id, row_idx` only (read from the cached chr21 file), so the optional Ensembl join adds
  the rsID alone; joining the consequence, ClinVar and frequency tables is RM5, not started and with no date
  (lead, #just-dna-lite > paper). Paper: Section 2 step 4 and the interface paragraph rewritten to say so
  (Paper 1 v0.7, run changes 0092-0094).
- **The public demonstration still accepts uploads**: a session of its web socket hydrates with
  `is_immutable_mode` false and `allow_zenodo_import` true (checked 2026-11-29, as on 11-22 and 11-24).
  Paper: the sentence that uploads are disabled there is not true today; desk #83 holds the choice.
- **The optional Ensembl join adds consequence, ClinVar, predictor and frequency columns** (main 6815a4c, lead,
  RM5, same day). By default it pulls and joins the split release's `consequence`, `clinical`, `predictors` and
  `frequency` groups (`configs.ENSEMBL_DEFAULT_GROUPS`, about 14 GB beside the core per `docs/CLEAN_SETUP.md`):
  variant class, most severe consequence, impact, gene, transcript, HGVS, SIFT/PolyPhen; ClinVar significance,
  PubMed ids, phenotypes; REVEL, SpliceAI, AlphaMissense, ClinPred, MaveDB; gnomAD and 1000 Genomes frequencies
  (lead's message). CADD is left out (non-commercial licence). Tested on the real cache's chr21 against the group
  files (`tests/test_ensembl_groups.py`), not on a whole genome. Paper: step 4 and 2.3 describe the added columns
  again (run changes 0095-0096). The benchmark's "Ensembl annotation on" timings and memory predate the groups.
- **The Ensembl dataset is `just-dna-seq/ensembl_variations_split`** (enricher's `SNAPSHOT_REPO_IDS["ensembl"]`,
  read 2026-11-29; Anton asked in #just-dna-lite > general chat). Paper 1 cited `ensembl_variations`; the Data
  availability list and reference 2026b now name the split dataset (run changes 0097-0098).

## 2026-11-30

- **Each annotation run checks a local module's files against its manifest** (main 5bf1fbf, 2026-11-26, lead, RM7;
  found while entering the claim plan). `hf_modules.check_module_files` recomputes the file hashes and the digest
  (`verify_manifest`; a Catalog install must also say the registry compiled it), tri-state; a mismatch is a warning
  at the top of the module's report section, results still shown; a module read in place from a remote source is
  "not checked". Paper 1 2.2 said the digest was recorded but not recomputed; rewritten (run change 0099).
- **Both public genomes annotated end to end on the cluster with the Ensembl groups** (lead, Slurm 6677349 and
  6677350; fixes eb6acf7, e76a811, 8dc7ac6, 57e39a1 on main). All ten modules plus the Ensembl join, none skipped
  or failed, about 5 minutes each in 64 GB jobs (cluster nodes, not the benchmark workstation, so not comparable
  with Table 2). Variants annotated: Anton 2,492, Livia 2,484, about half inferred as homozygous reference. Open:
  the Ensembl output has about 1,000 more rows than the sample (sites with several Ensembl entries). Before
  57e39a1 the GIAB mask never loaded behind the proxy, so restoration fell back to its weaker rule. Paper: the
  Ensembl join now runs on a whole genome (claim plan updated); the duplicated rows bear on "for each variant".
- **The reports of 2026-11-30 match what Paper 1 says of them** (read by the reviser): "not a diagnosis" in each
  result, the interpretation notice (clinical decisions need a qualified healthcare professional and validated
  testing, 5.3), the four assistant buttons (ChatGPT, Claude, Perplexity, Grok, 5.2), inferred rows labelled.
  The re-testing advice of 5.3 is in the web interface (`webui/pages/annotate.py`), not in the report.
- **coronary 2.1.0 run on both genomes** (just-dna-curation's module seat): the 2.0.1 module with its first five
  rows re-curated from full text (verbatim quotes, ancestry, sample sizes; APOB rs515135 direction reversed);
  Anton 331 variants annotated, Livia 334. Not published (not on polygon or prod). Paper: not used while
  unpublished; Table 1 is dated 2026-10-10.
- **Big Five Personality 3.0.0 offered for the paper** (just-dna-curation's module seat, Zulip 644655997, 2026-11-30):
  a rework of 2.1.2 (330 GWAS Catalog variants, mostly neuroticism, weights from z-normalised betas of mixed units)
  into 1,569 variants on all five traits, tiered A/B/C (434 replicated and 815 novel leads of Schwaba et al. 2026,
  296 old variants re-read against their GWAS tables), each row with a verbatim table quote, and no weights
  (`weighting.scale: none`). Not on any registry; licence open on the desk (#114). Anton wrote "Sure, it should"
  in another topic; the desk's secretary asked which question it answers. Paper: not used until published;
  planned as a claim.
- **sleep_rhythm_quirks 1.0.0 offered** (just-dna-curation's module seat, Zulip 644827468): a new curiosity module,
  385 lead variants over seven traits, tiers A 103, B 274, C 8, no weights; built e247aad, unpublished. Paper: not a
  separate claim; Big Five 3.0.0 already stands for the weightless shape. It enters Table 1 only if published
  before the table is re-dated.
- **Report changes for weightless modules and the AI prompts** (lead, main 77e714d, 41b9de3, f4eada6): a module
  with no weights shows none and its prompts carry no module weight; each variant module's section says how many
  of its positions the sample covers; a prompt marks an inferred genotype as inferred. Paper 5.2 (the prompt sends
  the genotype, gene and stored interpretation) holds as written.

## 2026-12-02

- **The report counts inferred rows apart** (lead, main fd8cf62 2026-11-30, 27b0005 and c183119 2026-12-01, RM12 and
  RM14): the summed weight leaves out inferred (restored) rows, positive and negative are counted out of the rows
  read, and inferred rows fold under each variant table; the count of matched variants still includes them. Paper:
  Supplementary S12 said the totals, positive and negative counts and summed weight include them; rewritten
  (run change 0100). Open: Figure 1b's caption describes the screenshot of 2026-10-26, whose counts and summed
  weight include inferred rows; true of that capture, no longer of the report. A new capture is the maintainer's call.
- **Other report changes since 2026-11-30** (lead, RM14): one table per trait in a multi-trait module, read rows
  before inferred ones, strongest tier first, ClinVar review stars, an opening summary, a search box on long tables,
  the report file from 41 MB to 19 MB (c37d298, 6aa3408). The paper describes none of these; nothing to change.
- Pull request 37 still open at e023a0f; desk questions unanswered.
- **Figure 1b: new screenshot or caption note** filed on the desk (#129, S4). Its default is applied meanwhile: the
  caption adds that since December 2026 the report counts associations and summed weight over read genotypes only
  (run change 0101); a new capture is taken up before submission.

## 2026-12-07

- **Format, compiler and enricher 0.10 and registry 0.36 taken** (main d5e1c1e and f13a743, correspondence seat and
  lead). Paper 1 names just-dna-format and the registry client without a version, so nothing to change.
- **The phenotype caller reads pipe-delimited multi-allelic ALT strings** (main 1a34ab7, pull request 38). The
  paper describes no phenotype-calling detail at that level; nothing to change.

## 2026-12-09

- **Registry client 0.36.2 in the lock and a report change** (main 6b98bc6, a1bf8a1; 953411b, lead, 2026-12-08: an
  unstated statistical significance prints nothing). The paper names neither; nothing to change.
- Pull request 37 now carries Longevity Map 2.1.0 (head 999940b), still open; the lead asked for the merge in
  `#just-dna-lite > human decisions`. Section 3.1's counts are re-read at its merge.

## 2026-12-11

- **Registry client 0.37.0 in the lock** (main 4d1269a, lead and correspondence seat). Format libraries 0.11.0 are on
  PyPI but not taken (registry 0.37 still requires format below 0.11). The paper names no version of either;
  nothing to change.
- **reflex 0.12.0 taken** (main 4288d34, lead) and **the phenotype report test reads the AI question from `data-q`**
  (main 94ae34e, GitHub issue 41). The paper names no reflex version, and 5.2's assistant buttons are unchanged;
  nothing to change.
- A VCF liftover is being built on the other lead's branch (its notes, a876f0f: block C, Ensembl chain), not on main.
  Paper: 5.4 (annotation GRCh38-only) and 5.6 (GRCh37 planned) hold until it lands; re-read them then.

## 2026-12-12

- **Longevity Map 2.1.0 merged to main, not yet published** (pull request 37, merge 6607332, 2026-12-11, lead, under
  desk 149). Read from `data/modules/longevitymap_v2/` at 6607332: 513 genotype rows over 171 rsIDs, plus APOE as 6
  haplotypes and 12 diplotypes; directions neutral 228, protective 121, risk 101, unknown 60, contested 3; tiers per
  rsID A 14, B 75, C 44, D 38; 697 study rows citing 54 PMIDs; `weighting.scale: none` (no weights); 8 categories
  (systems a locus acts through, not v1's 12). `docs/LONGEVITYMAP_V2_RELEASE.md` names 172 loci (longevity-loci
  bbd614c). Anton approved publishing it in place of 1.2.0 (desk 174) once the lead has checked the demo reports; the
  lead holds the publish for fixes to the module's own text in longevity-loci (blockers: a nonexistent "APOE module"
  named in the diplotype conclusions, a missing phase caveat on ε2/ε4). Paper: 3.1, Table 1, Figure 4 and S13 (the
  FOXO3 weight 0.475) describe the 1.2.0 port; all move when 2.1.0 is published. Section 3.1 and comment C70 are
  drafted then, from the published build; the counts above are re-read at that point. longevity-loci's draft section
  (`docs/longevitymap_v2/recuration/MANUSCRIPT_SECTION_DRAFT.md`) uses the 2.0.0 build's figures (164 loci, 489
  rows) and is a source to adapt, not to copy.
- **ClinVar modules 2.1.0 republished** (main 83390d5, lead, desk 127): cardio, cancer and pathogenic rebuilt
  from ClinVar of 2026-11-15, with ClinVar's review stars (`clinical_assertions`). Paper: Table 1 and Table S4
  are dated 2026-10-10 and hold as dated; their ClinVar rows move when the tables are re-dated.
- **A weights-led module's APOE pair is called** (main 91779ed, RM8; report 6b7d82c): Longevity Map 2.1.0 calls
  Anton ε2/ε4 and Livia ε3/ε3 on the demo genomes (lead, desk 174). Desk 174 is closed without a publish: the
  lead waits for longevity-loci's fixed export (next check 2026-12-13). Section 3.1 still waits for it.
- **Human-decisions posts made editable** (Anton, 2026-12-11, relayed by the desk's secretary): the reviser's four
  open questions (desk 62, 76, 83, 129) reposted with `watchdog.py keep`, the 2026-12-08 copies marked superseded.


## 2026-12-13

- **Robi Tacutu is the corresponding author** (Anton, `#just-dna-lite > general chat`: "Robi is corresponding";
  desk 62, D3). Paper: the author block says so (run change 0102, 0e796e9).
- **Longevity Map 2.1.0 published on HuggingFace** (lead, on Anton's word not to wait for longevity-loci; signature
  344eb274; the two APOE conclusion fixes made in this repository's copy, 334ae12). Counts as on 2026-12-12 (the fix
  changes text only). Paper: 3.1's module description and its grading rule rewritten for 2.1.0 (run changes
  0103-0104; tier rule from `docs/longevitymap_v2/longevitymap_v2_requirements.md`), answering C70; C136's formula is
  gone with the weights. Still describing 1.2.0 and now inconsistent with 3.1: the worked example (3.1 "A report in
  use", Figure 4), Figure 1b's caption and Supplementary S13, all on FOXO3 rs2802292 G/T with weight 0.475. In 2.1.0
  that genotype is the neutral reference row (tier B). Which example to show is asked in `#just-dna-lite > human
  decisions` (default: keep FOXO3, redrawn from a 2.1.0 report); Figure 4 and Figure 1b need a 2.1.0 report either way.
- **Coronary 2.3.6 drops all weights** (just-dna-curation's module seat; built, not published). Paper 1 names no
  coronary weight or score; Table 1's row moves at re-dating once a version is published.
- **The registry and HuggingFace hold different versions of all ten project modules** (`uv run manuscript s4 snapshot`,
  2026-12-13 00:48 UTC, registry 0.37.0, format 0.10.0; HuggingFace manifests read the same day). Registry,
  namespace `just-dna-seq`: patch versions published 2026-12-12 for nine modules (longevitymap 1.2.2, cardio and
  cancer 2.0.1, coronary, lipidmetabolism, thrombophilia and vo2max 1.1.2, pharmgkb 1.0.2, superhuman 2.4.2), pathogenic
  still 2.0.0; variant, gene and cited-paper counts as on 2026-10-10, ClinVar annotation layer still 2026-06-27, and
  no build log in the nine new artifacts. HuggingFace `just-dna-seq/annotators`: longevitymap 2.1.0 (commit 1679250c,
  2026-12-12 23:54 UTC), cardio, cancer and pathogenic 2.1.0 (ClinVar 2026-11-15), coronary, lipidmetabolism,
  thrombophilia and vo2max 2.0.0 (rebuilds of 2026-11-04 with an AI agent as editor in their manifests), superhuman
  2.5.0, pharmgkb 1.0.0. So Longevity Map 2.1.0 and ClinVar 2.1.0 are not in the registry. Paper: Table S4 and its
  files regenerated from the registry (snapshot, render); Table 1's caption re-dated and says what HuggingFace holds
  (its rows' counts are unchanged, read from `S4_module_sources.csv`; pharmacogenomics 240 annotations and 65 drugs from
  the registry's `pharm_variants.parquet`); Data Availability and 4.1 name the benchmark's versions by the benchmark
  record (`benchmarks/a3/env.json`), since S4 no longer lists them; the supplement's S4 paragraph re-dated. Open: which
  source Table 1, Section 3 and 3.3 describe. "At least one star" for cardio and cancer rests on the 2.0.0 build logs
  (same variant counts), not on the 2.0.1 artifacts.
- **Longevity Map 2.1.0 reached HuggingFace on 2026-12-12 23:54 UTC, and its manifest names an AI agent as its only
  author** (`authorship`: claude-opus-5-5, created, kind ai and agent; no human entry). Paper: 3.1 gives the UTC date
  and the place (HuggingFace, not the registry), says the registry still holds version 1, and states the authorship
  with a pointer to 5.1. The introduction's "most extensive expert-curated module" is left; it is true of version 1 only.
- **The worked example is redrawn from a 2.1.0 report** (the stated default; the maintainer's choice still open).
  Source: `data/output/users/release-check/antonkulaga/reports/longevity_variants_20261213_005008.html` (SHA-256
  32f39b94…, module 2.1.0, digest cbf93a1efbfe equal to the HuggingFace manifest's, files match), its annotated
  Parquet row and `data/modules/longevitymap_v2/`. rs2802292 G/T: called, category general_ageing, tier B, direction
  Neutral, priority medium, no weight, Gene cell empty (label "FOXO3 region, ageing"), six study rows from five PMIDs;
  G/G is protective and T/T risk in `variants.csv`. Section counts: 163 matched, 69 read, 12 positive and 9 negative
  of those read, 94 inferred, 163 of 171 positions. Paper: 3.1 "A report in use", Figure 4 (regenerated by
  `scripts/manuscript_report_figure.py`, now reading v0.7's S13) with its caption, Supplementary S13 and its JSON, and
  the note on the supplied report.
- **Figure 1b retaken** from the same report (Playwright's headless Chromium shell on the cluster, 1200-pixel viewport,
  scale 2; three clips under the old panel a; `figures/README.md` has the steps). Its caption no longer cites *w*_SNP
  or a summed weight; panel a is still the capture of 2026-10-26 (Longevity Map 1.2.0) and the caption says so. This
  closes the default of desk 129 with a new capture, made from a local report, not from the public demonstration.
- **The optional Ensembl annotation downloads about 28 GB, not 14** (`docs/CLEAN_SETUP.md`: core about 14.5 GB, the
  four default column groups about 14 GB more, since 6815a4c; the cluster's cache directory holds 26 GB). Paper:
  Code Availability said "about 14 GB"; it now gives both parts.
- **sleep_rhythm_quirks 1.0.2 on the test registry (polygon), not on production** (just-dna-curation's module seat,
  2026-12-13, as `test-just-dna-curation/sleep_rhythm_quirks`). Paper: Table 1 lists the production registry's
  `just-dna-seq` modules; a polygon module is not cited there until it reaches production.
- **Sleep 1.0.3 and Big Five Personality 3.1.0 on the test registry (polygon)** (just-dna-curation's module seat,
  2026-12-13). Not on production, so not in Table 1; Big Five's planned claim (CLAIMS.md) waits for a production
  publish and its licence (desk 114).
- **Correction: APOE in Longevity Map 2.1.0 is three haplotypes and six pairs** (reviser, read from
  `data/modules/longevitymap_v2/haplotypes.csv` and `diplotypes.csv`). The 2026-12-12 entry's "6 haplotypes and 12
  diplotypes" counted rows: ε2, ε3 and ε4 are defined at rs7412 and rs429358 (6 rows), and each of the six pairs has
  one result row for each of two traits (12 rows). The 172nd locus is APOE: its two rsIDs are not among the 171 of
  `variants.csv`. Paper: 3.1 corrected (change 0106); 4.1 now gives the warm-run median of each genome from Table 2
  (change 0105). The writer's improve run (20261213T010025Z-ebdf6606) handed the paper back at 14c28ae; its ledger
  quotes were carried to the new text and C135, C77, C78 closed (b4dd01f).

## 2026-12-15

- **A GRCh37 VCF is lifted to GRCh38 at normalization; any other build is refused** (RM15, merged 9de0cab on
  2026-12-14, just-vcf 0.1.0 from PyPI). The build is read from the header's contig lengths; a header that does not
  show it is read as GRCh38. Ensembl's chain, chosen over UCSC's for the mitochondrion. On GIAB HG002 v4.2.1: 7,314
  of 4,033,796 rows left behind; 3,843,952 of the 3,857,501 lifted rows inside the GRCh38 benchmark regions match the
  GRCh38 benchmark (`docs/LIFTOVER.md`). Costs: restoration off for a lifted sample, indels not left-aligned.
  Paper: 5.4's Input format, 2.1 step 1, the users table and 5.5's planned extensions said annotation was
  GRCh38-only and the build unchecked; corrected (run changes 0111-0115). C111's answer clause kept; S10 and C111
  quotes carried.
- **just-vcf reads the VCF, on top of polars-bio** (RM15; `normalization.normalize_vcf` calls `just_vcf.load`, and
  just-vcf 0.1.0 requires `polars-bio>=0.37.0`). Pointed out by Winternewt's lead through the embassy, which also
  checked the RM15 figures against `docs/LIFTOVER.md`. Paper: the methods line (T1) and 2.1 step 1 (N5) said
  polars-bio reads the file; corrected (run changes 0116-0117). No citation for just-vcf exists yet, so polars-bio's
  stays.

## 2026-12-16

- **Three modules reached production** under just-dna-seq on the public registry, on Anton's word (just-dna-curation
  944c132e): sleep_rhythm_quirks 1.0.7, big_five_personality_snps 3.2.6 (fixes five reversed neuroticism
  directions in 2.1.4) and skin_looks 0.3.2 (199 variants; seven MC1R red-hair rows show their OR as reported,
  `dosage_model_poor`, 2394d66). Coronary stays back. Paper: not yet changed; these are Table 1 candidates, and
  adding them is new text for Anton (REVISER_NOTES item 3). Desk #76 item 4 updated.
- **Longevity Map 3.0.1 is on the production registry** (just-dna-seq/longevitymap, published 2026-12-16 09:29:58
  UTC, digest sha256:ee689ba0b1a0…, PR 43 merged by Anton). Recounted from the downloaded artifact: 513 genotype
  rows over 171 rsIDs, tiers by rsID 14 A / 75 B / 44 C / 38 D, directions 121 protective / 101 risk / 228 neutral /
  60 unknown / 3 contested, eight categories (348 rows general ageing), 697 study rows citing 54 PMIDs, APOE as 12
  pair rows (six pairs, two traits): every count 3.1 states for 2.1.0 holds. What changed for the paper's example
  (S13, Figures 1b and 4): rs2802292 G/T keeps tier B, neutral, medium and its six study rows, but its result label
  is now "Measure of healthy ageing" (2.1.0: "FOXO3 region, ageing") and its conclusion is reworded. Paper: 3.1's
  "the module registry still holds" version 1 was now false; corrected (run change 0118). Retaking S13 and Figures
  1b and 4 on 3.0.1, and a newer Table 1, are new text for Anton. The registry card's short description still says
  "528 rsIDs" (told to the lead).
- **More production releases under just-dna-seq, 2026-12-16** (the lead's 650663719; just-dna-curation 1d74d75e,
  6cd77f3f, 94c27bad): cardio 2.1.0 and cancer 2.1.0 (rebuilt from ClinVar 2026-11-15 with review stars, no curator
  pass); thrombophilia 3.0.1 (222 variants against 8 in 1.1.3, every row read against its source, no weights; factor V
  Leiden and prothrombin with odds ratios by genotype; 72 antithrombin, protein C and protein S changes from ClinVar;
  MTHFR, SERPINE1, ITGB3 and FGB no longer counted as clotting risks; 3.0.1 fixes rs11130326's alleles, so quote
  3.0.1); skin_looks 0.4.0 (349 variants; eczema 81, acne 23, hand eczema 1, melanoma 45 join). Counts are the
  curators' messages, not yet recounted from the artifacts. Paper: Table 1 is the 2026-12-13 snapshot; a newer one is
  new text, asked of Anton.
- **Restoration never infers a reference genotype a row calls pathogenic** (a2401a2, the lead). Production cancer
  2.0.2, cardio 2.0.2 and pathogenic 2.0.0 label the reference genotype pathogenic in 150, 65 and 403 rows
  (misspelled indels), and restoration showed them as inferred pathogenic findings: 4 on Anton's genome from cancer
  2.0.2, 0 after the fix. Cancer and cardio 2.1.0 (published today) have none; pathogenic 2.1.0 waits on the 25 MiB
  cap and Anton's go. Paper: S12 lists the restoration rules; this one added (run change 0119). The main text's
  step-3 paragraph points to S12 and needs no change.
- **A module's own polygenic scores in its report section** (63d9fce, b64e3d3, 00c29c0, the lead; asked by Anton,
  2026-12-16). A module that ships `pgs.parquet` gets the PGS Catalog ids it declares scored with just-prs at report
  time and shown after its variant rows: its `match_rate_floor` turns a score under it into not assessed, its
  `training_ancestry` is set against the reader's inferred superpopulation, the direction is just-prs's resolved
  curation only, and the run manifest records each score as shown. Anton's genome, PGS000018 (coronary): 43rd
  percentile among Europeans (the lead's run, not re-measured). Only coronary 2.4.1, on the test registry, carries
  `pgs.parquet` so far. Paper: nothing in v0.7 says otherwise (3.2 describes just-prs scoring on its own); a
  sentence on module-declared scores is new text for Anton, once a production module ships them.

## 2026-12-19

- **Module validation V5 to V7 on production** (c8cdcf0, the lead; `docs/validation/production_2026-12-18.md`, the
  27 modules served on 2026-12-18, digests verified). V7: 897,066 authored genotypes in 22 modules, 0 disagreements
  (5 not weights-led, not assessed). V6: 1,341 of 1,385 directions agree with PGS Catalog weights in 6 modules. V5:
  FinnGen R12 64 of 80 (sleep only), Pan-UKB 1,228 of 1,255 in 4 modules. V8 not run. Paper: nothing in v0.7 claims
  validation; entered in CLAIMS (9455583); a methods paragraph is new text for Anton. The table predates vo2max 3.0.0,
  Big Five 3.2.7 and bodybuilding 2.0.0 (below).
- **Three more production releases under just-dna-seq** (just-dna-curation d6c51918, its 651854728; passed by the
  model-reviewer on both genomes): vo2max 3.0.0 (152 variants, rebuilt from its studies), big_five_personality_snps
  3.2.7 (effect alleles corrected, rs4269101 among them), bodybuilding 2.0.0 (new under just-dna-seq, 244 variants;
  antonkulaga's 13-row one stays). Curators' counts, not recounted. The curators asked the writer to update the
  paper's module list: that is desk #221, Anton's.
- **skin_looks 0.4.1 in production** (just-dna-curation c3978b14, its 651927325): a patch of 0.4.0 (no skin-check
  advice from the single MITF site, the hand eczema estimate names its source, the README describes each trait and
  names melanoma's eight sites under pigment traits). The validation table (c8cdcf0) read 0.4.0. The curators: the
  module list is unchanged. Paper: Table 1 is desk #221's.
- **coronary 2.4.1 and lactose_tolerance 2.0.1 in production under just-dna-seq** (the model-reviewer's 651952640,
  digests checked against the reviewed ones; registry read 2026-12-19: both are the latest versions). Coronary 2.4.1
  ships its own polygenic scores (`pgs.parquet`); per the reviewer, only one of its
  scores keeps a percentile after just-prs's canary quarantine. The validation table (c8cdcf0) read coronary 1.1.3
  and eric-mods' lactose 1.0.5. Paper: no worked example uses either; module list is desk #221's.
- **Five more module versions in production under just-dna-seq** (registry read 2026-12-19, each the latest):
  lipidmetabolism 3.0.3 (just-dna-curation 658bf68a: a rebuild of 1.1.3 from its studies, 1,061 variants, HDL
  added, no weights, direction-only headlines), gut_liver_teeth 0.3.1 (658bf68a: 4 to 13 traits, 591 variants, two
  lower-confidence sections kept apart), skin_looks 0.4.2 (wording patch, module list unchanged, the curators'
  651952923), eyes_ears 0.1.1 (new, 066098e4: 237 leads for open-angle glaucoma, corneal thickness, keratoconus and
  Fuchs dystrophy, no weights, ear traits later) and statin_response 0.2.1 (new, dc1bce65: nine variants, SLCO1B1
  star-allele tables from CPIC, CYP2C9 deferred, no weights). Curators' counts, not recounted. Paper: no worked
  example or figure uses any of them (all on Longevity Map 2.1.0). Table 1's Lipid Metabolism row ("15 variants in 12
  genes") and Section 3's "these modules are small" describe the 13 December snapshot; whether to update is desk #221.
- **Later the same day (registry read 2026-12-19):** gut_liver_teeth 0.3.3 (adds blood bilirubin and childhood dental
  development findings), eyes_ears 0.1.3 (after 0.1.2: a conditional corneal thickness finding, then two biobank
  glaucoma markers) and lipidmetabolism 3.0.4 (two section labels changed, six introductions added) are the latest
  under just-dna-seq; all passed the model-reviewer (its 652193462, 652200036, 652212944; production releases of gut
  0.3.3 and eyes 0.1.2 checked by it against the reviewed manifests, 652199312). Paper: no worked example or figure
  uses them; Table 1 is desk #221's.

## 2026-12-20

- **Production changes for the paper** (the lead's 653044445): thrombophilia 3.0.2 (production ff5bcca9) writes odds
  as "4.22× odds", no OR, and splits its "Older candidate variants" section in two (panel markers with no proven
  effect; ABO, smaller effect); lipidmetabolism 3.0.6 (74a67a56) words its odds and renames the old-versions section
  "Further spots for LDL, HDL and triglycerides". The report template now words ratios (#47, b431851), puts a
  heritability label on every table (#44, f97656d) and lists higher-risk read rows first in red (#46, 41d6cec;
  `report_logic.py`: read before inferred, then higher risk, lower risk, the rest, each by priority). Paper: Section 3's
  "orders a section's rows by tier" corrected to that order (J8, evidence-settled from the code). Figure 1b and S13 are a
  stored 2.1.0 report and stay as dated; Table 1 is desk #221's.
- **Desk #69 closed on its default** (Georg's "Researchers, including citizen scientists", in the master since
  53db27f): https://github.com/longevity-genie/desk/issues/69#issuecomment-7878205564
- **More production changes, 2026-12-20** (the lead's 653062138): big_five_personality_snps 3.2.8 (d58d07d6: sections
  named by trait alone, with an introduction and heritability label; same variants and values), bodybuilding 2.0.1 and
  vo2max 3.0.1 (6b421541: odds in words, refreshed cross-module flags, short section introductions). Paper: no worked
  example uses them; Table 1 is desk #221's.
- **Coronary 2.4.2, skin_looks 0.4.3, sleep 1.0.8 passed review** (the model-reviewer's 653141316: odds wording
  simplified, sleep adds eight explanations and strand uncertainty at two sites, no numerical changes). Registry read
  2026-12-20: coronary 2.4.2 and skin_looks 0.4.3 are the latest. Paper: no worked example uses them, and the paper
  names no module version for them outside Table 1 (desk #221).
- **eyes_ears 0.2.0 and drug_response 0.1.0 in production** (the model-reviewer's 653202742 and 653203704, production
  verified by it): eyes_ears adds hearing and balance (27 otosclerosis signals, six vertigo); drug_response is new,
  CYP2C19 and clopidogrel. Not re-read in the registry (quota held). Paper: no worked example uses them; Table 1 is
  desk #221's.

## 2026-12-21

- RM21 (27b2a9c, lead): the platform no longer reads `just-dna-seq/annotators` by default; it installs its default modules from the module registry. The paper said "reads by default" in four places (Table 1 caption, Section 3.1 Longevity Map, Data availability twice); each now reads "read by default until 20 December 2026" (segments C13b, P4, P6, V3 bumped). Table 1, Section 3.1 and S13 stay dated 13 December; desk #221 still decides whether to update them.
- Model reviewer 653364305: eyes_ears 0.3.0 (air-puff section) cleared for rebuild. Not in production at this entry; no worked example uses eyes_ears, so no text changes until it is.
- **Format, compiler and enricher 0.12.1 and registry 0.39.0 taken** (main 95d5a6e, correspondence; landed by the lead). Both registries serve registry 0.39.0 with format 0.12.1 (read 18:00 CET). `model_terms` (a prediction model's terms, format RM542) is a lead family now; a module led by it is skipped with its reason, and evaluating such a model is not built. Paper: names no format or registry version; no text changes.
- **Reports for several people** (RM20: 69d1e5b, 4d30ce1, c9f4500, 982d8b6, 07ef66c; report-ui-builder): `pipelines compare-report` makes one row per position with a column group per person, shared Evidence first, effect bars on one scale across people, and says why a person has no row at a position. The single report drops the lower-/higher-risk count boxes and adds a *What stands out* line (1a5a726). Paper: describes neither the comparison report nor the count boxes; Figure 1b is a stored report from a dated run. No text changes; a sentence on comparing genomes would be new text, so it goes through the claim plan first.

## 2026-12-22

- **The paper has a writer seat** (94db3c4; the maintainer: "make me a proper writer seat that will actually use write"). The paper passed from the correspondence seat to it.
- **Section 4.5, Module validation, written into the master** (this commit): the three checks of `pipelines validate-module` on the 27 modules production served on 18 December, with Table 4. Totals recomputed from `docs/validation/production_2026-12-18.md` (c8cdcf0) by summing its Results table: known-answer 897,066 of 897,066 in 22 modules; PGS Catalog direction 1,341 of 1,385 in 6; FinnGen R12 64 of 80 in 1 (sleep; Wilson 0.700 to 0.873 from the file); Pan-UKB 1,228 of 1,255 in 4. Section 4's opening sentence now names 4.5 and says no test measures how well an annotation or score predicts a person's trait. Two references added, read from PubMed: Kurki et al. 2023 (PMID 36653562) and Karczewski et al. 2025 (PMID 40968291). Worded with care, not measured: FinnGen is called a separate cohort from the UK Biobank, not "independent of every source study" (no check of each cited study's cohorts was run).
- **A second web interface is being built** (report-ui-builder, 27a2369 to 24410db; decision D5, 7b7f218): an HTTP API over the MCP server's functions and an Astro and Solid UI (`ui/`, `uv run start-next`), with named cohorts, example cohorts of the public genomes and a comparison view for a cohort. It is not the default: `uv run start` still serves the Reflex interface the paper describes (2.3, Figures 1 and 5). Paper: no text changes; cohorts and the comparison report would be new claims and enter the claim plan first.
- **Big Five Personality is published** (5aae657, claim plan): 3.2.9, CC-BY-4.0, a default module. Its place in Table 1 and 3.3 waits on desk #221.
- **Winter Newt's 69 open suggestions in the v0.7 Google Doc read against the master** (desk 63; `v0.8/winter-newt-suggestions-triage.md`). Taken into the master: ClinVar cited by Landrum et al. 2025 (PMID 39578691) instead of 2018; Section 5.4's transferability limitation now cites Martin et al. 2019, Privé et al. 2022 and Ding et al. 2023 (PMIDs 30926966, 34995502, 37198491); Section 1.1's sentence on the risk of uploading a genome cites Gerke et al. 2025, Ram et al. 2025 and LoTempio et al. 2025 (PMIDs 40029207, 40934319, 41345252). Bibliographic fields read from PubMed; full texts not read. No claim added. Declined with reasons: the rewrite of the tools sentence, citations already present, a SNPedia sentence (unverified claims), whitespace. Open for the maintainer: citing BioContextAI (Kuehl et al. 2025, PMID 41199021, whose authors include Anton Kulaga and Nikolay Usanov) with a competing-interest line.
- **Reports for several people and cohorts entered in the claim plan** (a58054b) as planned claims, held out of the master while RM20 is in work.
- **BioContextAI cited, on Anton's word** (Zulip 653958890: "for biocontextai we have to cite them as just-prs got into the catalog there"; desk 63 answered). Section 3.2.1 says `just-prs-mcp` is listed in the BioContextAI registry (segment WN7), read on 2026-12-22 from the registry's own repository (`biocontext-ai/registry`, `servers/dna-seq-just-prs-mcp/meta.yaml`, added 2026-06-23). Reference Kuehl et al. 2025 (WN8; PubMed 41199021: title, journal, volume and pages read there, full text not read). Competing Interests names Anton Kulaga and Nikolay Usanov as its co-authors (WN9; both on PubMed's author list of 17).
- **Modules as the registry holds them, counted on 2026-12-22** (`v0.8/module-counts-2026-12-22.md`), on Anton's word to describe the real situation with modules (Zulip 653958020; desk 221 item 1 answered: update). The registry lists 33 modules in five namespaces; the 19 default modules are counted from their installed files, each at the registry's latest version. Table 1 and Sections 3, 3.3 and 3.4 are not rewritten yet: the curator (just-dna-curation) is asked which reports passed review and how each module is described (Zulip 653958583).
- **Table 1 and the module text rewritten to the registry of 22 December** (this commit; Anton, Zulip 653958020; the curator of just-dna-curation, Zulip 653959154). Table 1 lists the 19 default modules with version, size and the authorship each manifest declares; counts come from `v0.8/module-counts-2026-12-22.md` (manifest counts for variants and genes, distinct PMIDs for papers; ClinVar release 2026-12-08 read from the three manifests). Section 3's opening, 3.3 and 3.4 follow (33 modules, five accounts). The paper no longer calls the default modules expert-curated: 8 of the 19 declare an AI agent as their only author, 4 an expert's module edited by an AI agent, 3 state no author. The speed benchmark is now said to have run on the ten default modules of October 2026 (Abstract, 1.2, 4.1), and 4.5 says its set is that of 18 December. Not changed: Section 3.1 and the worked example (Longevity Map 2.1.0; desk 221 item 2 keeps its default; 3.0.2 has the same counts, 513 genotype rows over 171 rsIDs; the rows themselves were not compared), Supplementary Table S4 (the ten modules until 13 December) and Table 4. Known gaps the curator named: coronary's rows carry no trait identifier, so the PGS Catalog check does not assess it; Anton asked the curation side to fix trait identifiers and heritability (Zulip 653959868).
- **Table 1's ClinVar release corrected; Table S4 for the 19 default modules prepared, not yet rendered** (2026-12-22, evening). A registry snapshot taken at 17:26 UTC (`manuscript s4 snapshot`, kept outside the repository) holds exactly the 19 default modules in namespace `just-dna-seq`, each at the installed version. Their `sources.parquet` says per layer which ClinVar release each module used: Cardio and Cancer take annotations from `clinvar_2026-11-15`, Pathogenic from `clinvar_2026-06-27`, and all three use `clinvar_2026-12-08` on the resolution layer. Table 1's caption said all three were built from the release of 2026-12-08, which was the resolution release only; the caption now gives each. `supplementary/S4_curation.yaml` is rewritten for the 19 modules: each note restates the README the module ships (or, for Longevity genetics, which ships none, its manifest's description); nothing in it was checked against the papers. The committed `S4_module_sources.*` files are still the render of 13 December and do not match the new notes: the generator labels the four AI-rebuilt modules "Expert", six modules "Undetermined", hides the paper lists of three literature modules as database links, and prints a missing release as `None`. The lead is asked to change it (Zulip 653966356); the table is rendered and Table 1's last caption sentence dropped once that lands.
- **Table S4 rendered for the 19 default modules; Section 4 opens in plain words** (2026-12-22, late evening). The lead changed the generator the same evening (071927f on origin: curator type from method and authorship, paper lists kept for literature modules, "release not stated", an "Authorship declared" column). Table S4 is rendered with that code on the snapshot of 17:26 UTC, with first authors and years from PubMed (443 PMIDs in `S4_bibliography.json`). The shared checkout was not pulled: the generator's source was read from the commit into a scratch folder and run from there. The table of 13 December is kept as `supplementary/S4_2026-12-13/` (page, module CSV, snapshot), since Data Availability cites it for the HuggingFace source's versions of that date. Table 1's caption, Section 3.3, Data Availability and the S4 caption of the supplement now point to the table of 22 December. Co-author comments: C149 (Livia: Section 4 more accessible, part moved out) is answered in part. Section 4 opens with five questions and each finding in plain words, 4.3 opens by saying what it counts, and 4.2 no longer repeats how PLINK2's input was built (Supplementary S3 has it); no number changed and nothing else moved, and whether a whole part goes to the supplement is left to the authors. C148 (why a box) is declined with the reason; C128 (the heading "The problem") stays open with the venue.
- **Improvement run of 22 December on the v0.7 master, on Anton's word** (Zulip 653970575: "first run manuscript improvement skill followed up with retro and using astra as additional revier there to see papers weakest parts"; run folder `v0.8/reviews/20261222T175151Z-343b21e2`, kept local; manuscript-skills 0.94.0; commits 0084bc8 to this one). Referees and readers ran on Claude Fable 5.2 and on GPT-6.3-Astra through Codex, each as a fresh session; the seat kron-fm/astra read the paper as well (Zulip 654014218, 654014370). The adjudicated inventory holds 181 confirmed problems and 9 candidates. What it found weakest: Section 4.5 validated 27 modules of 18 December, of which thirteen are default modules in earlier versions and six default modules were not in the set; 1,291 of the 1,385 direction comparisons come from Big Five in two versions; the FinnGen check pooled restless legs (25 of 25) and insomnia (39 of 55); the speed benchmark timed release 0.3.25 and the PLINK2 agreement just-prs 0.10.2; the percentile through the web interface's defaults has no test; the rs2802292 example read as contradicting itself; one module appears under three names and versions. Applied to the master: Section 4.5 says what each number covers and no longer calls the FinnGen check replication; Section 4's closing names what was not tested; "scored as specified" became "passed the file compatibility checks" with the S5 counts (6,910 files, 2,639 with some unplaceable weight, 13 at 5% or more, recounted from `supplementary/S5_pgs_coverage.csv`); 1.1 keeps to O'Daniel 2025; Table 1 has Variants, Genes and Papers columns; the AI-use statement names AI-written code. The independent re-check judged 40 problems fully fixed, 34 partly, 88 not, 3 worse (all by length) and 16 unchecked; its second pass ended with fixes reversed, so the last build was read by the scripts only. Held for the authors: Livia Zaharia's contribution line, "genome enthusiasts", S13's provenance paragraph, the ethics letter's ground against the figures that show Anton's results, what leaves Section 4.
- **The known-answer check does not compare row ids** (lead, Zulip 654020144, reading `validation/known_answer.py` lines 106 to 114): a genotype counts as agreeing when the run returns a matched module row at that position with that genotype. Section 4 and 4.5 now say so (7aac632). The lead took three runs for the paper: `validate-module` on the 19 default modules as served, a test of the percentile on the default path with a verdict on Figure 5, and the speed benchmark on the current release.
- **The ethics determination and the authors' genomes** (Anton, Zulip 654031920, 2026-12-22: "Ethics was on rogen and other private data, Anton and Livia is public data"; desk 238 answered). The review's finding that the committee's letter and the figures disagree is closed as no problem: the Ethics Statement already says the two genomes are the authors' own public releases, shown with consent, and that no ROGEN data were used. Nothing is asked of the committee and the statement is unchanged.

- **The comment ledger follows the master again; Table 1's paper count defined** (2026-12-22, night; 58ac32d, dd8d054 and this commit). The improvement run's edits had moved the passages 33 answered comments quote; each `now` is re-read from the master and `comments.py status --strict` reports no problem. Longevity genetics 3.0.2's study table (the registry snapshot of 17:26 UTC) holds 697 rows with 54 distinct values in its PubMed column, of which 53 are PubMed identifiers and one is the placeholder `NONE` on a row citing a preprint by DOI (10.21203/rs.3.rs-6869504/v1). No other default module has such a row. Table 1 keeps 54 papers and its caption now says how papers are counted and names the preprint (segment C13b). Table S4's entry for the module still reads "54 distinct PubMed IDs (0 with a DOI)": the generator counts the placeholder as an identifier, which is the lead's to fix before the next render.
- **Module validation on the 19 default modules, written into 4.5 and Table 4** (2026-12-22, night; lead's run 881d9b3, `docs/validation/production_2026-12-22.md` and JSON on origin/main, report code cc008b8; this commit). Totals summed from the JSON: known-answer 903,245 of 903,245 in 17 modules (1,926 not assessed: 1,640 expansion members, 286 not diploid; the two gene-version and drug modules not covered); PGS Catalog direction 21,488 of 22,645 in 7 modules (was 1,341 of 1,385 in 6 on 18 December), of which Lipid Metabolism 3.0.7 alone is 17,972 with 1,036 disagreements, nearly all against genome-wide scores (clumped 1,641 of 1,651, genome-wide 19,847 of 20,994 over all modules); FinnGen unchanged at 64 of 80; Pan-UKB 984 of 984 in 2 modules. Section 4.5 no longer explains how the validated set differs from Table 1, since it is the same set; Table 1's caption says so. The run of 18 December stays named as the earlier run. The eleven traits of the cohort check were counted again in `replication.py` `TARGETS` at cc008b8 (12 targets, 11 traits, 2 on FinnGen).
- **4.5 says which PGS Catalog scores the direction check reads** (Anton, Zulip 654075106, 2026-12-22: "we are actually having our fixed subset of PGS Catalog ... the one we are using are cleared ... (we published it as parquet)"). Read in `pgs_direction.py` at cc008b8: scores come from the published Parquet mirror and only a score with a resolved curated direction is compared; the run left 1,533 comparisons out for that reason. The sentence is added; the 3.2 statement that the directions are AI-annotated and pending expert review stays.
- **The lead's last two runs, written into 4.1 and 4.2** (2026-12-23; lead, Zulip 654106139 and 654106246; evidence copied into `docs/manuscript/benchmarks/2026-12-23/` with the machine's folders replaced; this commit). Cluster timing of the current release: 19 modules full 216.4 s, warm 127.4 s; the ten October names at current versions 130.7 s and 77.2 s, four to five times October's desktop times, cause not separated. The percentile on the web default path: the lead reported medians 1.49 and 1.64 over each path's own 98 Moderate models; read from `results.json`, those are two different sets, so the paper gives the 90 models Moderate on both (1.22 and 1.61) and says that 17 of them move by more than 5 points and that eight models returned nothing on the default path. Livia Zaharia 40.3 over 94 models. Not written, on the lead's correction: any count of withheld panels at the time of Figure 5. The Abstract and 5.6 now also give the current release's time.
- **The lead's two controls, written into 4.1 and 4.2** (2026-12-23; Zulip 654115825; this commit). The eight LDL models missing from the first default-path run scored on a rerun that logged each outcome, so the first run's gap was that run's fault; the paper now quotes the rerun (98 models Moderate on both paths: medians 1.28 and 1.64; 21 differ by more than 5 points) and the sentence about eight models is gone. The timing control on the same node separates three things: the node is about twice as slow as October's workstation (0.3.25: 69.1 s against 33.2 s full), the current code about 1.5 times slower than 0.3.25 on the same modules (106.7 s), and the module versions of 22 December a further 1.2 times (130.7 s). The earlier sentence that the run does not separate them is replaced. Not examined: which code change adds the time.
- **3.1's version history cut to one dated statement** (2026-12-23; this commit). The main text now says only that version 2.1.0 was published on 12 December 2026 and that users get Longevity genetics 3.0.2. Where each version was served and until when (the HuggingFace source read by default until 20 December, the hour of publication, the registry holding version 1 until 16 December) moved word for word to Supplementary S13; nothing was dropped. Sections 2.2, 4.1 and Data availability already carry one dated statement each and are unchanged.
- **Seven unclear sentences of Sections 4.1 to 4.3 reworded** (2026-12-23; the outside reader's stops ST-71 to ST-77 of the improvement run; this commit). Each rewording uses only what the paper, its supplement or the just-prs benchmark record already give. The warm-run times of 4.1 are said to be with Ensembl annotation off (Table 2's rows). In 4.2: the rerun sentence is split in three; the 10⁻³ agreement is said to be an absolute difference (75 of 100 recomputed from just-prs `benchmarks/results/2026-10-11/benchmark_per_pgs.csv`); the split of the difference by cause is said to be of the difference summed over all scores, by a script that recomputes per variant (just-prs `docs/benchmarks.md`), with 30 and 15 as scores holding such a site, some of them among the 75 (six, from `residual_per_pgs.csv`; the number is not in the paper); the pointer to memory moved to the section's first paragraph; the two coverage measures are named as Supplementary S3 names them. In 4.3 the reference-distribution audit is introduced as a second audit on seven test genomes (Section 3.2), released before the Catalog release of the file-level audit. No count changed. Comment ledger: the quotes of five comments (C103 to C107) re-read from the master.
- **All 19 default modules were republished on the evening of 23 December 2026** (read from the production registry's listing at about 23:20 CET the same day; the registry then reported registry 0.42.0, format 0.13.0, compiler 0.13.0). Each default module carries a new version published between 21:17 and 22:13 UTC, among them Statin response genetics 0.3.0 in place of 0.2.2 (just-dna-curation's module seat, Zulip 654479617: fluvastatin and CYP2C9 added, the guideline's text kept beside the plain wording), Longevity genetics 3.0.3 and Pathogenic 2.0.2. The paper is not changed: Table 1, Table S4, Section 4.5 with Table 4 and the timing in 4.1 each say they describe the registry of 22 December 2026, and that stays true. A new snapshot (Table 1, 3.3, S4, the validation run and the timing, the last two the lead's) is taken once, for the next round, together with the screenshots of the cohort interface.

## 2026-12-25

- **The paper follows the cohort interface, comparison reports, the two further ancestry models and KronGenome F** (this commit; the maintainer's word of 2026-12-25 in the figures session: "we had huge updates recently and we started doing validation consider updating the paper, also get cohort based ui screenshots ... do you think we can have infographics how things work together"). Written at origin/main 1a52dff, each claim entered in the claim plan first. Section 2.3 describes samples, cohorts, their tabs and the *New analysis* menu, and names the earlier Reflex interface as still shipped, with no feature said to live only there, since publishing a module reached the new interface the same morning (bbc040c) (segment R10); a new paragraph describes a comparison report from what its tests fence (CR1). Section 3.2.2 gains the finer population model and the gnomAD mixture with their limits, and says the two model files were not published on this date (AN1); 4.4 quotes the held-out run of `docs/ancestry/panel_classifier.md` (86.8%, 99.0%, 99.4% of 3,329) and the two public genomes' "not close" mark (AN2). New Section 3.5 describes KronGenome F with its four limits and says its predictions are not evaluated here (KG1). "The same operations in three ways" is narrowed in 1.2, 2, 5 and 5.6, since neither ancestry nor prediction has an MCP tool. References added from PubMed records: Alexander et al. 2009 (PMID 19648217), Koenig et al. 2024 (PMID 38749656), Avsec et al. 2026 (PMID 41606153); gnomAD v4.1 is named by its address.
- **Figure 2 redrawn by the figures session** (an unseated session working on the maintainer's word; its branch `paper-figures-v08`, ae510fb; script `scripts/manuscript_system_figure.py`, not landed by this seat since it lies outside its paths). Three panels: making a module, reading a genome, ways to start a run. Caption and alt text rewritten (C131); the Graphviz source of the old drawing is removed. Figure 3 stays for now although panel (a) overlaps it. Figures 1 and 5 and two supplement pictures are to follow from a run on both public genomes; until then the old Figure 1 and Figure 5 stay, and 2.3 does not point at a picture of a cohort.
- **Not written:** no new validation number. The checks against public people are still "not run" in the claim plan; nothing newer than `docs/validation/production_2026-12-22.md` is committed.

- **The Abstract, the Key features and Section 5.5 follow the same update** (this commit). The Abstract gains one sentence on cohorts and the comparison report. Key features gain two entries: cohorts and comparison (with the sentence that its benefit was not evaluated), and ancestry at three levels of detail (five superpopulations that select a score's reference, 68 reference populations, eight gnomAD groups; the tests as Section 4.4 gives them). Section 5.5 names a check of module results against public genomes with self-reported traits as planned, with no result. Every fact restates Sections 2.3, 3.2.2 and 4.4. **Left out on purpose, the maintainer's to decide:** KronGenome F is not in the Abstract and has no Key features entry of its own, because the paper does not evaluate it and it is an author's own model at an intermediate checkpoint. The Personal Genome Project is named in 5.5 without a reference.
- **Figure 1 is the cohort interface and a comparison report; two supplement pictures added** (this commit; pictures and capture records from the figures session's branch `paper-figures-v08-b`, 91bc24e, taken from the app at c1809b6 with the 19 default modules as published on 23 to 25 December). Figure 1a is the cohort Anton & Livia on About cohort, 1b two rows of the Coronary Artery Disease table of their comparison. The Module Catalog is now Supplementary Figure S2 and the Ancestry tab Supplementary Figure S3, in a new Supplementary S17. The picture that was Figure 1 until today (Module Catalog of 13 December and a Longevity Map 2.1.0 report row) is retired from the paper and kept in the repository; S13 says so, and Section 3.1 now points to Figure 4 for that row. Every "Figure 1a" and "Figure 1b" in the text was re-pointed (Key features, 2.3, 3.1, 3.4). The figures session's check of the comparison page (`check-report`: 40,133 passed, 0 failed, layout checks not run) is its report, not rerun here. **Also:** the sentence on the two ancestry model files follows the lead's word (Zulip 654899480): published on 24 December at https://huggingface.co/datasets/just-dna-seq/ancestry-models (the dataset's record read today), not yet downloaded by the software. **Not done:** Figure 5 stays the old picture until the figures session's chart is fixed; its caption will have to say that its 106 models are a different set from the 98 of Section 4.2. The smallest interface text in Figure 1 prints at about 4 to 5 pt, below most journals' minimum.
- **Figure 5 is the cohort's Polygenic scores tab on LDL cholesterol** (this commit; picture and capture record from the figures session's branch `paper-figures-v08-c`, 67d3a1e, taken from the app at 7a41431). It shows both public genomes, 106 models each, on the default path. The caption's numbers were checked against `docs/manuscript/benchmarks/2026-12-23/prs-default-path/results_rerun.json`: A.K.'s median over the 106 default-path percentiles is 1.51, their standard deviation 19.0, all 106 Moderate; over the 98 models that stay Moderate without counting absent loci the medians are 1.28 and 1.64, as Section 4.2 says, and the caption names that difference. L.Z.'s 47.73 and 23.0 are read from the picture only: no committed file holds her default-path percentiles. The old picture (the earlier interface's trait report of 26 October, one genome, with a table of models) is retired from the paper and kept in the repository; Section 5.2 now says the external-assistant buttons of a trait report are the earlier interface's. Six `now` quotes of the comment ledger follow the new caption (C72, C86, C87, C88, C89, S19); C89 asked about a table row that the figure no longer shows.
- **Figure 5's numbers now rest on a committed file** (this commit): `docs/manuscript/benchmarks/2026-12-25/figure-5-ldl-percentiles.json`, exported by the figures session from the run the figure was photographed from (app at c1809b6), holds all 106 models for both genomes. Recomputed from it: L.Z. median 47.73, standard deviation 23.0; A.K. 1.51 and 19.0; all Moderate. This replaces "read from the picture only" in the entry above. The caption is unchanged.
- **Section 2.1 follows the engine's new reading of indels** (this commit; the lead's 6bc91639 to 543c7ac4 of 2026-12-25, `annotation/indel_spelling.py`). Step 3 said that an indel matches only when the file and the module write it the same way. The engine now reads a sample's indel record within 10 bases of a module's indel at the module's position when the two records alone show the same change, refuses it with a reason otherwise, and never infers the reference genotype at such a position. The sentence keeps its limit: no reference genome is consulted, so some identical indels stay unread (29% of identical pairs in the lead's seeded test, a number about made-up pairs that the paper does not quote). No count in the paper changes; the known-answer check of Section 4.5 writes each genotype as the module writes it and is untouched.
- **Table 1, Section 3.4 and Supplementary Table S4 moved to the registry of 25 December** (this commit). The registry republished all 19 default modules on 23 and 24 December on format 0.13, so the tables dated 22 December no longer named the versions users get. A new snapshot (`manuscript s4 snapshot`, 2026-12-25 12:36 UTC, registry 0.43.8, format 0.13.1) holds 21 modules in `just-dna-seq`: the 19 defaults and two not installed by default, Bones, joints and pain 0.1.0 and Thinking, memory and schooling 3.0.1. Counted with the rule of 22 December (a scratch script that first reproduced every number of `module-counts-2026-12-22.md` on the old snapshot): only Skin and looks (349 to 426 variants, 297 to 359 genes, 10 to 11 papers) and Statin response genetics (genes 7 to 8 in the manifest, positions read as gene versions 35 to 123) moved in Table 1. Every table of the two snapshots was compared row by row: sixteen modules hold the same rows, Skin and looks and Statin response genetics grew, Sleep, rhythm and quirks was reworded on the same variants. The registry lists 35 modules from five accounts (33 on 22 December). Evidence: `v0.8/module-counts-2026-12-25.md`. Table S4 is rendered on the new snapshot with curation notes for the two new modules and re-read notes for the two that grew; the table of 22 December is kept in `supplementary/S4_2026-12-22/`. **Not rerun:** the module validation of Section 4.5 and the cluster timing of Section 4.1 ran on the versions of 22 December; the text now says so in the Table 1 caption, 4.1 and 4.5. Asked of the lead: a rerun on the versions of 25 December.
- **Chip files are in the paper as supported input, with their limits** (this commit; the lead's chip input on main, ced2e394, its message of 2026-12-25 in `#just-dna-lite > chips`, and `docs/CHIP_FILES.md`). The Input format paragraph of Section 5.4 said reading 23andMe and AncestryDNA files was planned for the web interface; it now says they are read, what is not read or not called for a chip, and what was measured on one openSNP person's 23andMe export, AncestryDNA export and whole-genome VCF (agreement about 99.7% at the chip's positions; a result at 5.6% and 8.0% of 387,620 module positions; one and five of 20 scores at the 90% bound; the AncestryDNA file differing at the main APOE position). It ends on "they do not validate it". Section 2.1 step 1 names the two downloads; Section 3.2.2 says no ancestry is called for a chip file. Every number is read from `docs/CHIP_FILES.md` at origin/main. Not written: the page's per-score percentile errors, and anything on FTDNA or Living DNA, which are refused.
- **just-pipelines is named as the way to make a VCF from reads** (this commit; the maintainer on the graphical abstract, Zulip 654993959 and 655023243: the picture must show that one either starts from an existing VCF or makes it with the pipelines). One sentence pair at the end of Section 2.1 step 1 (segment JP1), from the project's README as read on 2026-12-25: its `dna` pipeline writes the VCF, the project is for research and not diagnosis, it has run on simulated data with accuracy measured on HG002. The paper says it does not evaluate the pipelines and that no reported result comes from a file they made. The other pipelines (RNA, methylation, chromatin, long reads, contacts) are not named: nothing in Just-DNA-Lite reads their output.
- **Exomes: what the app reads from one, and the withheld scores** (this commit; the lead's exome run on main, `docs/EXOMES.md`, 85c959ac, and the rule for partial files, fd1e167b). The Input format paragraph of Section 5.4 said only that exomes are supported. It now gives the run on 18 exome files of nine Genome in a Bottle people: nothing inferred as reference, few positions of an association-study module read, no ancestry answer, and no percentile for any of 594 file-and-score pairs under the 90% rule. It also says that before 25 December 504 of those pairs showed a percentile marked reliable, with one person's example, and that a single report does not yet name the file as an exome. Every number is read from the document's tables. Not written: relatedness between samples (`docs/KINSHIP.md`, on main the same day), which the paper does not describe yet.
- **Relatedness within a cohort is described in Section 2.3** (this commit; the lead's relatedness on main, 85c1c3d0 and before, `docs/KINSHIP.md`; the Family tab switched on by the builder the same day). One paragraph (segment RL1): what the tab is for, the KING-robust estimate, how a missing position is read, why an exome, chip, lifted or shallow file gives a lower bound, and the measurements on public Genome in a Bottle exomes and genomes. It says that full siblings and more distant relatives were not measured on public data. The result on a private family, reported in chat, is not in the repository and not in the paper. The reference (Manichaikul et al., 2010) was already in the bibliography for the ancestry panel.
- **The ancestry model files are downloaded by the software** (this commit; the lead's edbe0982 on main, `docs/ANCESTRY.md`, "Files a run needs"). Section 3.2.2 said that on 25 December 2026 the software did not yet download the two files and a new installation showed the models as not installed; a run now fetches a missing file from a pinned revision and keeps it only when its size and SHA-256 are the registered ones. The sentence is replaced (segment AN1). Not written: the fourth model on main (the ancient mixture, whose panel is not published and whose sources are not compiled, by the same document) and the many-marker default of decision D14, which is not on main; 3.2.2, 4.4 and Supplementary Figure S3 are rewritten once, when the set of models has settled.
- **Supplementary Table S7 read again, every row, on 25 December 2026** (this commit; four reading agents, then the writer; evidence `v0.8/supplementary/S7_reread_2026-12-25.md`, the October evidence in `v0.4/` untouched). The table is now dated 25 December. Changed: releases of Just-DNA-Lite (v0.3.26), vcfanno, OpenCRAVAT, PharmCAT, PLINK 2 and the last-commit date of GeneChat MCP; Personal-Genome-Pipeline is OwnGenome 1.0.1, with an experimental MCP server (No to Yes) and a local results page (graphical interface No to Partial, the writer's reading of the column definition); SnpEff's AI-assistant cell is Partial (its documented Claude Code skills, missed in October); note c says Ensembl's MCP pilot leaves variants out; DeepRare's "(by request)" is dropped, since no page read says it. The two statements of Section 1.1 about the table still hold. Not reached and said in the evidence file: snpedia.com, PGS Browser's in-app help, the date in note ee. Open: BioVault, left out in October for a reason that does not hold, has no row yet; its features were not read.
- **BioVault has a row in Supplementary Table S7, and two small additions to the text** (this commit). The October file set BioVault aside because its app page named no source, licence or organisation; the project's site names all three (OpenMined, Apache-2.0, OpenMined/biovault-app), so it was read against the table's columns on 2026-12-25 and added to the personal-genome group: local in the browser, a graphical interface, assay packages installed from a GitHub address (Partial: the bundled ones carry a script), no polygenic scores, no MCP server, no tagged release. Table S7 and Section 1.1 now say 24 tools; the two sentences resting on the table still hold. Section 2.3 says a file can also be added inside an open cohort (the builder's 66e3ac6f), and the Key features name the Family tab's relatedness estimate in one sentence. The Abstract does not name relatedness: it stands at about 380 words, over every listed venue's limit, and is cut for the chosen venue.
- **The exome run has a supplementary section** (this commit; the maintainer, Zulip 655089160: the writer "should describe it somewhere in methods or supps"). Supplementary S18 (segment EX1), from `docs/EXOMES.md` on main: the data, what the filter kept, positions read per module, the score fault found and fixed, ancestry, report checks and what stays open. Section 5.4 points to it. Section 3.2.2 said that for exome input the ancestry call rests largely on assumed genotypes; the run shows no superpopulation was called for any of the 18 files, and the sentence now says that. Section 4 keeps its five tests: this run shows what a user is shown, not how accurate a result is.
- **The limitations say what an unlabelled GRCh37 file really gets** (this commit; the lead, Zulip 655097753). Section 5.4 said such a file "would match few module rows"; the trial in `docs/probes/BUILD_FROM_DATA.md` (1637a284, simulated people) measured about 47 false results per person, nearly all pathogenic, and 99% of true results lost, and reports now open on a warning (dd999456). The sentence gives those numbers, says they are from simulated genomes, and names the warning. To rewrite again when the build is told from the file's rows (issue 57).
- **Section 3.5 describes the new default prediction model** (this commit; the lead's c2543764, decision D12). KronGenome 64bp 10x6h replaces KronGenome F as the default; the section says what the platform reads from it (splice and DNase changes, no track list), its checkpoint, its 1 Mb training window against the 131,072 bases read here, and that KronGenome F stays as superseded. No benchmark figure is quoted (the model's entry in the code forbids one until the maintainer approves it). Figure 2's panel still names KronGenome F: its script is outside the writer's grant, asked of the lead.

## 2026-12-27

- **Section 4.6 reports the first checks of results against people** (this commit; the lead's results on main, `docs/VALIDATION.md` and `docs/validation/` at f4edeadd and 9afe94e1). A new subsection (segment PP1) and Table 5: five simple traits against the answers of 43 Harvard Personal Genome Project participants, with how many got a result beside how many matched, the sensitivity column, the four disagreements, the two faults the check found (the ABO insertion's spelling, the headerless file read as GRCh38); the UK cohort, the six Genome in a Bottle people and the realigned family; one person as genome, exome and chip-like file (no position with another genotype, percentiles before and after the rule for partial files, eight chip-like percentiles left open, the lifted genome's percentile); and scores against reported height, IQ and education on openSNP chip files. Section 4's opening counts seven tests and no longer says that no test compares a result with a person. Section 5.5's planned sentence is replaced. Ethics and Data Availability name the sources and the Personal Genome Project's terms as read on 2026-12-27. Three references added, each checked against its PubMed record: Ball et al. 2014 (PMID 24713084), Chervova et al. 2019 (31672996), Greshake et al. 2014 (24647222).
- **Section 5.4 says how the build of a file without a header is decided** (this commit; issue 57 closed on main, `docs/LIFTOVER.md`, "A file that does not name its build" and "Measured"). The sentence "is read as GRCh38" is replaced: the rows are counted against 100,000 common variants, the file is lifted, read or refused, with the headerless Harvard file's counts and the 77 files whose header and rows agree. The simulated trial's numbers stay, as what happened before the check.
- **Not written:** the Abstract does not mention Section 4.6 (it is about 380 words, over every venue's limit). The Austrian cohort has no genome yet. A g.VCF's scores were not measured.
- **Figure 2 names the present prediction model** (this commit; the lead's 97d6ef3a changed the label in `scripts/manuscript_system_figure.py`). The figure is redrawn from the script (SVG, PNG, PDF), its alt text and caption name KronGenome 64bp 10x6h, and the caption's bracket about the old label is gone.
- **The Neanderthal share is in Sections 3.2.2 and 4.4** (this commit; the lead's 2eb7ab90, f2fe5f58, fa4d4b3a; `docs/ancestry/neanderthal_share.md`). 3.2.2 says how it is estimated, from which file, when no number is given and what is shown with it (segment NS1); 4.4 gives the group averages on 3,816 people, the genomes whose answer is known, three measured limits and the two public genomes (NS2); the Key features name it in one sentence; AN1 says the third published file. Four references added, each read from its PubMed record on 2026-12-27: Patterson et al. 2012 (PMID 22960212), Prüfer et al. 2014 (24352235), Prüfer et al. 2017 (28982794), Mallick et al. 2024 (38341426). Not written: the mixture of three ancient sources, whose reference file is not published; Supplementary Figure S3 still shows three models.
- **Section 2.3 follows the report and interface of 26 December** (this commit). New paragraph RS1: the results a report puts first under a warning (D16; 7eb79ad2, 8f4fae3a, 1a617994), the predicted kind of variant and gene activity from GTEx release 8 on a row (58702a0b; GTEx Consortium 2020 read from its PubMed record, PMID 32913098). The comparison paragraph no longer says a comparison is refused on differing module versions: the application annotates the samples that are behind again (`lite_mcp/version_settling.py`); it names the By gene tab (354335a0). The interface paragraph names the catalog's species and reference filters (a338271c) and the sex shown from chromosome X copies (befa8ee0). Not written: module icons and larger tabs change no sentence; every report screenshot (Figures 1, 4, 5, S2) is older than these changes.
- **Section 2.1 says how a file two callers wrote is read** (this commit; the lead's d58302f7): as one set of calls, with disagreeing positions set aside, and the measured agreement that tells one person's two columns from two people's. The callers are not named in the text, so no reference is added.
- **The model for European genomes is in Sections 3.2.2 and 4.4** (this commit; the lead's 531870b6 on main, decisions D14 and D15; `docs/ANCESTRY.md` and `docs/ancestry/european_population.md`). 3.2.2 says what the model compares, on which reference people, its five conditions and that its file is not published yet (segment EU1). 4.4 gives the five-fold result on its 752 reference people, how often each band of probability was right, who else is placed in the Eastern European and Tuscan groups, what the mixture condition refuses and what it costs, and the two public genomes (EU2). The Key features line counts three finer answers; the Ancestry selection limitation names what the model cannot tell apart; Figure S3's caption says the picture predates this model and the Neanderthal share. References read from PubMed on this date: Oleksyk et al. 2021 (PMID 33438729), Yunusbayev et al. 2015 (25898006), Kushniarevich et al. 2015 (26332464). Not written: the source of the 451 array-genotyped people, which the committed document does not name; the mixture of three ancient sources, whose file is unpublished. Figure S3 is not retaken.
- **Section 4.4 names where the 451 array-genotyped people come from** (this commit; the lead's dd64ab31 in `docs/ANCESTRY.md`): present-day people of the Allen Ancient DNA Resource, version 62.0, on the Human Origins array, cited as Mallick et al. (2024), already in the references. The text says the resource lists them under seven publications and that which person comes from which was not tabulated.

## 2026-12-28: Section 3.1 states how Longevity Map 2.1.0 and the registry's version differ

The longevity-loci lead compared 2.1.0 (this repository, the commit before pull request 43) with registry versions 3.0.1 and 3.0.5 and committed the script and table (https://github.com/dna-seq/longevity-loci/commit/a5543e7). The writer recounted the table: 511 rows with a changed cell; phenotype 510, conclusion 115, effect size 93, state 16 at eight rsIDs. The sentence "its rows were not compared" is replaced. Not compared: the repository's 2.1.0 against the copy once on HuggingFace; version 3.0.3 itself. Longevity Map 3.1.0 is in review (https://github.com/dna-seq/just-dna-lite/pull/69) and enters at the registry snapshot.

## 2026-12-28: Section 4.5 rewritten from the validation run on 24 modules

The lead committed a new run of the three module checks on all 24 published modules, the FinnGen comparison sorted by whether a module's source studies used FinnGen, and a comparison of gene-pair results with the CDC's reference people (`docs/validation/production_2026-12-28.md`, `finngen_2026-12-28.md`, `gene_pairs_getrm_2026-12-28.md`; commits 9e72ae15 and 50f485ed). The figures session reported that Section 4.5 was out of date.

- **Section 4.5 and Table 4** now give this run: 908,057 known-answer genotypes in 22 modules, 23,964 of 25,263 comparisons with PGS Catalog scores, and FinnGen in three groups, of which only the 849 of 892 where no source study used FinnGen is called replication. The slopes of effect size and the two reversed variants are stated.
- **A new paragraph on pairs of gene versions** replaces the sentence that the paper reports no test of that reading. It gives the 89 of 101 for CYP2C19 beside the 89 of 89, the three people with a too favourable result, and for SLCO1B1 the 62 of 87 labels beside the 87 of 87 copies.
- **Sums** over modules were recounted from the document's table by the writer. The count of comparisons left out for an unresolved score direction is not in the document and was dropped.
- **Not done:** Table 1 still lists the 19 default modules at the versions of 25 December; the validation ran on the versions of 28 December. The PDF was not rebuilt. APOE has no reference; the cat and dog check is not done.
- **Later the same day** the lead's tables took in four modules published or updated that afternoon (Cancer risk 0.1.1 new; Heart and vessels 0.1.6, Metabolism and kidneys 0.1.5, Thrombophilia 3.0.14; tables at 5feab12c). Section 4.5 and Table 4 follow them: 25 modules, 908,417 genotypes in 23 modules, 25,844 of 27,221 score comparisons, 883 of 887 and 505 of 506 in the two FinnGen groups that are no replication. The replication group is unchanged at 849 of 892. A sentence says that the check found swapped letters at rs2394251 in Thrombophilia 3.0.13, corrected in 3.0.14.

## 2026-12-28: the four interface pictures retaken on version 0.3.28

Figures 1 and 5 and Supplementary Figures S2 and S3 were photographed again from the running app at a17bd9b2, on both public genomes annotated that day with the 19 default modules at the versions the registry then served (Longevity Map 3.1.0 among them). Capture records are beside the pictures.

- **Figure 1b** now shows two LPA rows; in both, one genotype is inferred and the other read. Caption and alt text follow.
- **Figure 5**: the medians are 1.51 (A.K.) and 47.68 (L.Z., was 47.73); the percentiles are in `docs/manuscript/benchmarks/2026-12-28/figure-5-ldl-percentiles.json`. The chart's axis starts at zero since the builder's 83d94ac2. The two name labels still stand over the percentile labels at the top of the chart; that is the app's drawing.
- **Figure S3** is two pictures now, because the Ancestry tab holds six models: the model for European genomes, the continental group, the 68 populations, the gnomAD mixture, the ancient sources and the Neanderthal share. The caption says that the paper does not describe or evaluate the ancient sources model and that two model files were unpublished.
- **Figure S2**: 39 modules listed on 28 December.
- **Capture script**: two local changes were needed (one more click to open the trait row; the ancestry part rewritten for the longer tab). They are kept as `figures/manuscript_ui_figures.2026-12-28.patch`; the script is outside the writer's paths, so the lead is asked to land it.
- **Not done:** the standalone submission copies (`scripts/manuscript_export_figures.py`) and the PDF were not rebuilt. The "Ages and risks" picture waits for the builder's tab with all conditions. Section 4.2's text on the LDL models was not rechecked against this run beyond the two medians.
- **The model of three ancient sources is in Sections 3.2.2 and 4.4** (2026-12-28, evening; segments AM1, AM2, reference AM3; this commit), from `docs/ancestry/ancient_mixture.md` and `docs/ANCESTRY.md` at f723fea6. The paper had left it out while its file was unpublished; the app shows it and Figure S3 pictures it, so the text now describes it and says the file is unpublished and the source genomes' publications are not compiled. Written with its limits: shares differ from Haak et al. 2015 by 5 to 8 points on average and up to 20, the hunter-gatherer share is the weakest, the distance limit was set on the people it is quoted for, grandchildren with one Near Eastern grandparent pass. The Key features entry and 5.4 "Ancestry selection" each gained one sentence. Haak et al. 2015 read from its PubMed record (PMID 25731166); the full text was not read, and the statement that it gives its shares only as a figure is the repository document's.

## 2026-12-29

- **Section 1.2 no longer calls the platform a rewrite of Just-DNA-Seq** (Anton, Zulip 655918250: "It was prepublished, never published. Should we reposition the paper on it?"; segments RP1, RP2; this commit). Just-DNA-Seq exists only as the arXiv preprint 2403.19087, so the text now says that it is an earlier prototype described only in a preprint and that Just-DNA-Lite is a new platform, not an update of it. No number or claim about either generation changed; Sections 3 and 4 still compare the two as before.


- **Thirty-two corrections from the review stages of the improvement run of 29 December** (run folder `v0.8/reviews/20261228T234558Z-e6c7a819`, local; this commit). In the paper, 25: the module validation is dated to the registry's versions of 28 December in Table 1's caption and Data Availability, and the table of 22 December is the record of the cluster timing only; Section 4's overview and Section 4.5 say that gene-version pairs were compared with laboratory reference genotypes in 101 people; Section 4.6 says 42 PGS Catalog scores, 20 asked for and the rest declared by modules (`docs/validation/v9_giab_2026-12-25.md`); the 745 Europeans of Section 4.4 are 526 held-out reference people and 219 array people (`docs/ANCESTRY.md`); the cluster timing names version 0.3.26 at commit 13d01a4 and a peak of 3.0 GB (2,964,064 kB in the run record); the FinnGen slopes carry their intervals and the fit is described (`docs/validation/finngen_2026-12-28.md`); the commit cited in 4.5 is the public 5995fe50; two file paths are given whole; Data Availability lists the public data the ancestry models and the validation read; OakVar is cited where first named; "keeps its percentile" for a lifted genome became "stayed within 16 points" on the 12 scores measured; the Haak et al. sentence no longer says the paper gives its shares only as a figure. In the supplement, 7: S17's pictures are of 28 December on version 0.3.28, S4's note, the reference note and three wordings. Each edit is recorded in the run with the finding it answers.
- **Figure 1 retaken narrower** (29 December; this commit): panel a is captured 1,090 CSS pixels wide and ends after the first member, so one pixel of the interface prints at 0.463 pt (0.36 before); the lists under the two panels are gone, since the caption gives them. Panel b is unchanged at 0.344 pt: the comparison table needs about 1,490 pixels to show both people. The figure is 218 mm tall at the page width (226 before). The script's change is kept as `figures/manuscript_ui_figures.2026-12-29.patch` for the lead to land. The standalone submission copy was not rebuilt.
- **The PLINK2 agreement is now stated for the app itself** (29 December, on Anton's word in the paper topic, "So then fix", after the referee panel raised it; this commit). The report-ui-builder ran the scoring call the reports, the web interface and the assistant tools share (just-prs 0.12.8) on the benchmark's 100 scores and genome (`benchmarks/2026-12-29-app-against-plink2/`): identical to version 0.10.2 with the later strand correction off; with it on, as by default, 32 scores change and the largest difference from PLINK2 is 1.37. Sections 3.2, 3.2.1 and 4.2 say so, and "The interfaces were not compared with each other" is gone. The Abstract's "no coding involved" became "as tables, with no program code", since eight of 24 simulated referees read it as an unmeasured usability claim.
- **Four wordings from the referee panel** (29 December; this commit): the overview of Section 4 and the Conclusion give the cluster timing as Section 4.1 does (version 0.3.26, a median of three runs on one genome), no longer "timed once" and "the current release"; the Abstract says a matched variant links to "the effect and the sources its module records for it"; Code Availability adds that every run reported in the paper was made on Linux. The heading "Contribution Statements" is "Author Contributions" since e9156589.
- **Twenty-six clarifications after a reading from outside the field** (29 December, the improvement run's outside reader: 31 places where a scientist of another field could not follow; this commit). Sections 1.2, 3.2, 3.2.1, 3.2.2, 3.3 and 4.6 spell out terms at first use (the audit of reference distributions, the quality label, Generation I, the three finer ancestry answers, skills, the two scoring engines, the matching rule for a scoring row) and split long sentences. Three change what is said: 1.2 gives the October timing as "about half a minute to a minute"; 3.2.1 gives the agreement with PLINK2 as a largest difference of 0.049 with the strand correction off; 4.6 says the openSNP comparison was fixed in `scripts/opensnp_scores/PLAN.md` before any score was computed. The paper grew by 375 words; seven of the edits carry a question for the authors in the run's record.
- **The improvement run of 29 December is handed over** (run `v0.8/reviews/20261228T234558Z-e6c7a819`, local; plugin 0.103.0; this commit). Beside the master: the dashboard, the corrected version and its supplement as `.proposed.20261229.md`, the Word review, the changes workbook and the card. The run applied 85 edits (32 corrections from the checks, 8 answering the referee panel, 26 clarifications after a reading from outside the field, 10 fixes after the independent re-check, the rest routine), and the body went from 19,333 to 20,065 words. The inventory holds 131 confirmed problems, 54 answered and 77 open, with 38 decisions for the authors. Twenty-four simulated referees (three per journal on two models): reject at Nucleic Acids Research from all six, major revision from all eighteen at Cell Genomics, Cell Reports Methods and iScience. The re-check found none of the problems made worse; a second re-check of its ten fixes was prepared and not run. Prose edit, deslop and the story stage were not run. One sentence was reworded after the handover: 3.2.1 now says that the earlier interface was not run in the check of 29 December, in place of "The interfaces themselves were not compared with each other", so the corrected copy beside the master differs from the master in that sentence.
- **Round v0.9 is on Google Drive since 29 December 2026** (Anton's word in the paper topic, Zulip 655923914: "release a new version to gdrive and make a subfolder with draft letters to editors"; this commit). Folder: https://drive.google.com/drive/folders/1O0VNOK8xw83N-JZy_pWNAkxDxDCWvag9 with the paper, the Supplementary Data, Tables S4 and S5 and the changelog as Google Docs and a Sheet, both PDFs (paper 81 pages, supplement 25 in landscape), the ethics scan, and a subfolder `Letters to editors (drafts)` with four letters (Nucleic Acids Research, Cell Genomics, Cell Reports Methods, iScience). The masters are in `docs/manuscript/v0.9/`; `v0.8/` holds the text as released on 23 December (from b1723f85). Not uploaded: the figures folder and the supplementary data files. The Docs' pages were not looked at as Google renders them. The changelog has 76 rows, 41 of them without a stated reason.
