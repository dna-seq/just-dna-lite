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
