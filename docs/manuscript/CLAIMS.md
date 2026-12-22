# Claim plan

Each claim the paper makes or means to make, the evaluation that backs it, that evaluation's state (done,
running, not measured) and its comparison or baseline, or the lack of one. A claim with no evaluation is marked
so and never written into a master as if backed; a new claim enters here before it enters a master. Kept by the
reviser seat (`docs/seats/REVISER.md`); it spans rounds. Entries name the paper and section.

Started 2026-11-29 with the claims that moved that day. The rest of Paper 1 v0.7 is entered section by section;
until a section is listed here, its claims are unplanned, not unbacked.

## Paper 1 (Just-DNA-Lite)

| Claim | Where | Evaluation | State | Baseline |
|---|---|---|---|---|
| The optional Ensembl annotation adds rsID, variant class, consequence with gene and transcript, ClinVar significance, predictor scores and population allele frequencies | 2, step 4; 2.3 | `test_ensembl_groups.py` on the real chr21 cache (6815a4c); whole-genome runs on both public genomes (lead, 2026-11-30) | done; about 1,000 extra rows from sites with several Ensembl entries, open | none needed |
| Runtime and memory with Ensembl annotation on | 3 (benchmark); Supp. S2 | Benchmark a3, run before the groups were joined | done for the old join; not measured with the groups | Generation I with dbSNP |
| Restoration fills a module's hom-ref rows only at sites the caller did not emit | Supp. S12 | `test_filtered_out_sites.py` (f5140aa), fails on the old code | done | the code before f5140aa |
| Uploads of private genomes are disabled on the public demonstration | 2.3 | Live session check of the deployment | done: not true today (desk #83) | none |

### Abstract and Section 4 (entered 2026-11-30)

| Claim | Where | Evaluation | State | Baseline |
|---|---|---|---|---|
| The ten default modules annotate a whole genome in about a minute on one workstation | Abstract; 4.1 | `benchmarks/a3/` (`runs.csv`, `tables.md`): full runs, medians 33.2, 65.1, 38.4 s on three genomes | done | Generation I (OakVar 2.13.1) |
| Generation II is 128- to 181-fold faster than Generation I with Ensembl off | 4.1, Table 2 | `benchmarks/a3/`, 10 vs 3 full runs per genome, two genomes | done | OakVar 2.13.1, same VCF and kind of report, not the same computation |
| About 34-fold with a whole-genome reference database (Ensembl on vs dbSNP only) | 4.1, Table 2 | `benchmarks/a3/`, two runs each | done for the join before 6815a4c; not measured with the Ensembl groups | OakVar dbSNP annotator |
| Peak memory at most 4,525 MB (Ensembl off), 5,750 MB (Ensembl on) | 4.1; Supp. S10 | `benchmarks/a3/` | done; Ensembl-on figure predates the groups | Generation I at most 4,611 MB |
| Results hold on a 63 GiB SSD workstation only; laptops and rotational disks not measured | 4.1 | none | not measured | none |
| just-prs DuckDB and Polars engines agree to 5.68 × 10⁻¹⁴ on 100 scores | 4.2, Table 3 | just-prs 0.10.2 rerun (just-prs repository `docs/benchmarks.md`) | done | each other |
| just-prs agrees with PLINK2: r = 0.99999996, max abs. difference 0.049, 75 of 100 within 10⁻³ | 4.2, Table 3 | same rerun, PLINK2 given the fixed input | done | PLINK2 |
| Median 0.082 s per score (DuckDB) | 4.2; Supp. S3 | same rerun | done | PLINK2 timings in S3 |
| Coverage about half (median 53% just-prs, 51% PLINK2), restoration off | 4.2 | same rerun | done | PLINK2 (not quite the same measure) |
| 6,910 of 6,991 scoring files "as specified", 76 approximated, 5 cannot be scored | 4.3, Table S5 | just-prs 0.10.1 audit, PGS Catalog release of 2026-09-17 | done | none |
| 6,117 of 6,977 scores pass the reference-distribution audit; 860 withheld; 778 EFO traits | 4.3 | reference-distribution release of 2026-09-02 | done | none |
| Ancestry leave-one-out: 99.65% (2,566 of 2,575) assigned own superpopulation | 4.4 | leave-one-out on the reference panel | done, likely optimistic | none; no separate test set |
| Ancestry accuracy on real users' genomes, admixed genomes, unsampled populations | 4.4; 5.4 | none | not measured | none |
| How well an annotation or a score predicts a person's trait | 4 (stated as not measured; reworded 2026-12-22 when 4.5 entered) | none | not measured | none |

### Sections 1 to 3 and 5 (entered 2026-11-30)

Feature descriptions are backed by the code at the commit named; a later change to that code moves the claim.

| Claim | Where | Evaluation | State | Baseline |
|---|---|---|---|---|
| The genome is not uploaded; annotation and scoring run locally | Abstract; 1.2; 5.2 | Architecture (code); no traffic audit | done by design; no network audit | none |
| The public demonstration uses public genomes only, uploads disabled | Box 1; 2.3; 5.6 | Live session check (2026-11-29) | not true today (desk #83) | none |
| Default quality filters: PASS and ".", DP ≥ 10, QUAL ≥ 20; unstated metrics judged by FILTER | 2.1 step 2 | `modules.yaml` and `test_quality_filters.py` (main, 2026-11-30) | done | none |
| Indels match only when written the same way; a differently written indel is missed | 2.1 step 3 | Engine join rule (`hf_logic.py`) | done (described, not counted) | none |
| Each run recomputes an installed or locally compiled module's hashes and digest and warns on a mismatch; remote modules not checked | 2.2 | `test_module_files_check.py`, main 5bf1fbf (RM7) | done | the code before 5bf1fbf |
| Table 1 counts (variants, genes, papers per module), as of 2026-12-13 00:48 UTC, registry namespace `just-dna-seq` | Table 1; Table S4 | `uv run manuscript s4 snapshot` and `render` on 2026-12-13 (`supplementary/S4_module_sources.csv`, `S4_registry_snapshot.json`); pharmacogenomics counts from the registry's `pharm_variants.parquet` | done; the registry holds patch versions of 2026-12-12 for nine modules with the counts of 2026-10-10; Longevity Map 2.1.0 and ClinVar 2.1.0 are on HuggingFace only | the 2026-10-10 snapshot (`v0.6/supplementary/`) |
| Longevity Map: 50 new entries, 876 edited records; 1,022 genotype rows, 975 positive, 47 negative; 12 categories | 3.1 | Module files | done for the published 1.2.0; PR #37 merged 2026-12-11 (2.1.0: 513 rows, 171 rsIDs, tiers A-D, no weights), not yet published (desk 174); 3.1 is redrafted from the published build | none |
| Longevity Map 2.1.0 re-curated from the evidence: tiers A-D, every claim on a verbatim located quote, three adversarial reviewers per batch | 3.1 (planned) | Module files at 6607332; longevity-loci's records (decisions, quote checks) | counts read and written into 3.1 (2026-12-13, published build); the curation method (quotes, reviewers) not stated in the paper; no independent audit of the v2 rows | version 1.2.0 |
| FOXO3-region rs2802292 worked example from a Longevity Map 2.1.0 report (G/T called, general-ageing category, tier B, direction Neutral, no weight, six study rows from five PubMed records) | 3.1; Figures 1b and 4; Supp. S13 | Stored report `data/output/users/release-check/antonkulaga/reports/longevity_variants_20261213_005008.html` (module digest equal to the HuggingFace manifest's), its annotated Parquet row, `data/modules/longevitymap_v2/` (read 2026-12-13); S13 extract | done; replaces the 1.2.0 example (weight 0.475, five studies) under the stated default, the maintainer's choice of example still open | none |
| 3,202 1000 Genomes individuals scored per model; five superpopulations; normal fit | 3.2 | just-prs reference-distribution release | done | Generation I simulated 10,000 genotypes |
| 2,282 scores with a curated direction (2026-09-27), AI-annotated, pending expert review | 3.2 | just-prs curation release | done; not expert-reviewed | none |
| Quality labels and the 0-100 quality score | 3.2; Supp. S15 | Rules only | not validated against measured performance | none |
| Figure 5: 101 LDL models, 94 Moderate | 3.2, Figure 5 | Screenshot of 2026-10-26 | done | none |
| MCP interfaces call one scoring implementation; interfaces not compared; explanations not assessed | 3.2.1 | Section 4.2 for the implementation | interfaces and explanations not measured | none |
| Registry held 24 modules from five accounts on 2026-10-26 | 3.4 | Registry listing at that date | done | none |
| Provenance display improves understanding | 5.3 | none; usability study needed (stated) | not measured | none |
| WES and array VCFs supported (arrays experimental); GRCh37 lifted to GRCh38 at normalization, other builds refused (RM15, 9de0cab) | 5.4; 2.1 step 1; users table | `docs/LIFTOVER.md` (GIAB HG002 v4.2.1, measured 2026-12-11, `scripts/liftover_ground_truth.py`); `test_liftover.py`, `test_reference_build_refusal.py` | done for the lift and the refusal (7,314 of 4,033,796 rows left behind; 3,843,952 of 3,857,501 lifted rows in the GRCh38 benchmark regions match it); the lift measured on one genome only; WES and array not benchmarked | none |
| ROGEN cohort of about 5,000, being sequenced, not used here | 5.5 | Project statement | not a result | none |
| The HuggingFace source read by default holds a different version of each of the ten modules than the registry (2026-12-13): Longevity Map 2.1.0, ClinVar modules 2.1.0 from ClinVar of 2026-11-15, 2.0.0 rebuilds of coronary, lipid metabolism, thrombophilia and VO2 max, superhuman 2.5.0, pharmacogenomics 1.0.0 | Table 1 caption; Data Availability | Manifests under `just-dna-seq/annotators` `data/*/manifest.json` read 2026-12-13; mirror lines of `S4_module_sources.md` | done; which source Table 1 and Section 3.3 should describe is the maintainer's | the registry |
| Longevity Map 2.1.0's manifest names an AI agent (claude-opus-5-5, kind ai, agent) as its only author | 3.1 | `data/modules/longevitymap_v2/module_spec.yaml` and the HuggingFace manifest's `authorship`, read 2026-12-13 | held, not in the master: a new claim, Anton's to decide (the manifest's declaration, not verified further) | version 1.2.x (method expert-curated) |
| Longevity Map 2.1.0 reached HuggingFace on 2026-12-12 23:54 UTC | 3.1 | Commit 1679250c of `just-dna-seq/annotators` (HfApi commit list, read 2026-12-13) | done | none |
| Big Five Personality 3.0.0 as an example of a module re-curated from primary evidence, and of a weightless module (direction and tier only) | 3.1 or 3.4 (planned) | Module files and its on-machine review (just-dna-curation); registry publication | evidence ready, text not started: production `just-dna-seq/big_five_personality_snps` 3.2.9, CC-BY-4.0, direction and tier only, one of the 19 default modules since RM21 (registry and `modules.yaml` read 2026-12-21); where it goes waits on desk #221 (which default set Table 1 and 3.3 describe) and desk #76 item 4 | version 2.1.2 |

### Entered by the revise step of run 20261213T010025Z-ebdf6606 (2026-12-13)

Wordings the run's review stages proposed and the revise step applied; each narrows or dates an existing claim, or states a fact read from a file in that run.

| Claim | Where | Evaluation | State | Baseline |
|---|---|---|---|---|
| The public demonstration offers public genomes on which to try the platform; a private genome belongs on a local installation and should not be uploaded there (replaces "public genomes only, uploads disabled") | Box 1; 2.3 | Live session checks of 2026-11-22, 11-24 and 11-29 found uploads enabled (desk #83); the new wording holds either way | done; revert only if the deployment sets immutable mode and a repeated check confirms it | none |
| The reference-distribution audit's thresholds (four of seven test genomes, outermost 1%, the scale check) are the authors' own choices, not a published standard; four is a majority of seven, and the scale check is meant to spare a score on which genomes sit in a real tail | 3.2 | just-prs `canary_audit.py` (majority default, the docstring's "real tail" reason; no source cited) | rule stated, not validated; other thresholds not tested | none |
| The quality labels and the trait view's ranking are rules of the authors' own design, not validated against measured performance | 3.2 | Rules only (`just_prs/quality.py`); as the row "Quality labels and the 0-100 quality score" above | not validated | none |
| Of the six study rows of rs2802292 in Longevity Map 2.1.0, the healthspan row is nominal only one-sided (two-sided p 0.060) | 3.1 | `data/modules/longevitymap_v2/studies.csv`, row PMID 30729179 (p_value 0.060; "one-sided p 0.03") | done | none |
| just-prs-mcp documents its setup for Codex as well as Claude Code and Cursor | 3.2.1 | just-prs `README.md` ("**Codex:**" block under "Claude Code, Cursor, Codex, Antigravity") | done | none |
| In a survey of 1,137 direct-to-consumer customers recruited through social media, 89% had downloaded their raw data and 94% of those had used at least one third-party tool | 1.1 | Nelson et al., 2019, abstract (read by the run's reference check, finding RF-7) | cited, a self-selected sample | none |
| Generation I's configured workflow also ran a gene mapper and database annotators (28.7% and 17.1% of a run for annotators and mapper), so the 128- to 181-fold ratio compares unequal workloads | 1.2; 5.6; Supp. S2 | `benchmarks/a3/tables.md` (OakVar step times), Supp. S2 | done | OakVar 2.13.1 |
| The PLINK2 agreement covers one genome, 100 scores, chromosomes 1 to 22, the counting of absent loci turned off, and the variants both tools can place | 3.2.1; 4 (opening) | Section 4.2 and Supp. S3 (just-prs 0.10.2 rerun) | done | PLINK2 |
| The annotation benchmark ran on kernel 7.2.9-1-liquorix-amd64 with the performance governor and the registry's module versions of 10 October 2026 | Supp. Table S6 | `benchmarks/a3/env.json` (`machine.kernel`, `machine.governor`, `modules`) | done | none |

### Module validation, RM17 (entered 2026-12-18, numbers 2026-12-19; nothing in v0.7 claims these yet)

Planned claims for a validation paragraph, on Anton's word. The checks of what a module states (V1 to V4) are
just-dna-curation's (its `docs/VALIDATION.md`); V5 to V8 run here (`pipelines validate-module`, `docs/ROADMAP.md`
RM17). Source for every number: `docs/validation/production_2026-12-18.md` (c8cdcf0; the 27 modules production
served on 2026-12-18, each verified against its digest; report code 14eaf79), totals summed from its table.

| Claim | Where | Evaluation | State | Baseline |
|---|---|---|---|---|
| Every placed authored genotype of the production modules comes back matched to its own row when written into a synthetic genome and annotated through the real engine (V7) | 4.5, Table 4 (written 2026-12-22; totals from `docs/validation/production_2026-12-18.md`) | `validation/known_answer.py` (b97230f): per module n, agreeing, disagreeing, unknown, Wilson 95% | done: 897,066 genotypes in 22 of 27 modules, 0 disagreements (pathogenic 616,858; cancer 145,664; cardio 123,398; Longevity Map 3.0.1 513); 5 modules not weights-led, not assessed (APOE, blood groups, FUT2, HFE, PharmGKB) | none (a self-consistency check of the engine, not accuracy against truth) |
| A module's effect directions agree with the PGS Catalog weights for the same trait (V6) | 4.5, Table 4 (written 2026-12-22; totals from `docs/validation/production_2026-12-18.md`) | `validation/pgs_direction.py` (b012b9f; scores oriented by just-prs's curated direction since b78031b) | done: 1,341 of 1,385 comparisons agree in the 6 modules with any; Big Five 3.2.6 1,005 of 1,018, Longevity Map 3.0.1 16 of 17, skin 0.4.0 64 of 64; most rows have no score for their trait (unknown) | PGS Catalog scores sharing the trait's EFO id; clumped and genome-wide counted apart |
| A module's effect directions replicate in cohort summary statistics (V5) | 4.5, Table 4 (written 2026-12-22; totals from `docs/validation/production_2026-12-18.md`) | `validation/replication.py` (b78031b): sign agreement, Wilson 95% | done: FinnGen R12 (independent) only sleep 1.0.7 compares, 64 of 80 (insomnia 39 of 55, restless legs 25 of 25); Pan-UKB (overlaps the source studies) 1,228 of 1,255 in 4 modules; most modules have no public cohort for their traits | FinnGen R12; Pan-UKB not independent |
| Eye colour predicted from open PGP genomes matches the donors' stated eye colour (V8) | not yet in the paper | IrisPlex inputs on PGP genomes (RM17) | not run: waits on eye colour in skin_looks (bd2e372) | IrisPlex |

### Reports for several people and cohorts, RM20 (entered 2026-12-22; nothing in v0.7 claims these yet)

Planned claims, held out of the master while the feature is in work: `docs/ROADMAP.md` gives RM20 the state "building",
and the maintainer asked for layout changes to the comparison on 2026-12-22 (messages 653891477 and 653892465: an
overview that compares the people, one outer-joined table instead of a per-person list of positions not read). The
behaviour below is what the tests fence at 72334ce; the page's layout is not described until it settles.

| Claim | Where | Evaluation | State | Baseline |
|---|---|---|---|---|
| `pipelines compare-report` writes one report for two or more annotated samples: a module's rows are joined by variant, one row per position with a column group per person, positions where the people differ first | 2.3 or 3.3 (planned) | `just-dna-pipelines/tests/test_compare_report.py` (72334ce): the join, the ordering, a cell per person | tests pass on synthetic rows; no figure or count from the two public genomes read yet; text not started | each person's single report |
| A comparison is refused when a module's version or digest differs between the samples, unless explicitly allowed, and then says so in that module's section | same | `test_a_module_version_that_differs_is_refused_or_flagged` | done as a test; text not started | none |
| A position read for one person and not the other names the reason the other has no row, from that person's run | same | `test_a_row_read_for_one_person_says_why_the_other_has_none` | done as a test; the presentation is being changed (653892465) | none |
| Effect bars in a comparison share one scale, so equal lengths mean equal effects across people | same | `test_effect_bars_share_one_scale_across_people` | done as a test | none |
| A user can save named cohorts of samples and start a comparison for one from the second web interface | 2.3 (planned) | `tests/test_api.py` (cohort and comparison routes) | built in the second interface only, which is not the default (`uv run start` serves the Reflex interface); not to be written before it is | none |
| What a comparison of two genomes shows a reader that two single reports do not | not planned | none | not measured: no usability evaluation; the paper may describe the feature, never its benefit | none |

### Entered by the revise step of run 20261222T175151Z-343b21e2 (2026-12-22)

Wordings the run's review stages proposed and the revise step applied; each narrows or dates an existing claim, or states a fact read from the file named, in that run.

| Claim | Where | Evaluation | State | Baseline |
|---|---|---|---|---|
| Of the 19 default modules of Table 1, 13 were in the validated set of 18 December, each in an earlier version; Coronary, Lipid Metabolism and VO2 Max as their Generation I selections (1.1.3; 81, 45 and 39 genotype rows); Pharmacogenomics in the set with no check applying; six not in the set (Muscle and strength, Eyes and ears, Gut, liver and teeth, Lactose Tolerance, Statin response genetics, Your genes and medicines) | 4.5; Table 4 caption | `docs/validation/production_2026-12-18.md`, its module list and V7 rows, against Table 1 (`v0.7/module-counts-2026-12-22.md`); the lactose module validated is `eric-mods/lactose_tolerance`, not the default `just-dna-seq/lactose_tolerance` (`modules.yaml`) | done; the 19 versions of Table 1 themselves not validated | none |
| Of the 1,385 PGS Catalog direction comparisons, 1,291 are the Big Five module's in two versions (the project's 3.2.6, 1,005 of 1,018; the first author's 2.1.4, 243 of 273); the other four modules have 94, of which 93 agree. The comparisons cover 318 module effects: 299 agree with every score compared, 10 with none, 9 with some | 4.5 | `docs/validation/production_2026-12-18.json`, V6 records: sums of `n`, `agreeing`, `effects_compared`, `effects_all_agree`, `effects_all_disagree`, `effects_mixed` over the six modules with n > 0 | done | PGS Catalog scores, which may rest on the same studies |
| FinnGen by trait: restless legs syndrome 25 of 25 (Wilson 86.7 to 100%; one-sided sign test p 3.0 × 10⁻⁸), 17 at p < 0.05; insomnia 39 of 55 (57.9 to 81.2%; p 0.0013), 7 at p < 0.05; intervals and tests treat variants as independent | 4.5 | same file, sleep module's FinnGen record, `by_trait` (`wilson_95`, `sign_test_p`, `same_direction_p05`) | done; linkage between the variants not examined | chance (one half) |
| The cohort check looks up eleven traits listed by hand for the sleep and Big Five modules, two of them (insomnia, restless legs syndrome) with a FinnGen phenotype | 4.5; Table 4 caption | `just-dna-pipelines/src/just_dna_pipelines/validation/replication.py`, `TARGETS` (12 targets, 11 traits, 2 on FinnGen) | done (described) | none |
| The committed validation files hold counts per module and check and every disagreement, not every comparison; made with the code at commit 14eaf79 | 4.5 | `docs/validation/production_2026-12-18.md` ("Report code: commit `14eaf79`") and the keys of the JSON records | done | none |
| The reading of several positions as a pair of gene versions is outside the three module checks, and the paper reports no test of it | 4.5; 4 (closing) | `validation/known_answer.py` leaves out modules not led by weights; neither CPIC module was in the validated set | not measured in the paper (unit tests exist, `tests/test_phenotype_caller.py`, not reported) | none |
| Section 4's tests cover the annotation join for genotypes written as the module writes them, the weighted sum of a score on one genome with absent-locus counting off, and the separation of the reference groups within the panel; gene-version pairs, inferred reference genotypes and report wording are not among them (replaces "the software computes what it is meant to compute") | 4 (closing) | Sections 4.1 to 4.5 as written | narrowed | none |
| The annotation benchmark timed release 0.3.25 (commit bb4b294, 10 October 2026); the just-vcf reader, the Ensembl column groups and the 19-module default set came later and were not timed | 4.1 | Supp. Table S6; `git show bb4b294` (2026-10-10); the row "Runtime and memory with Ensembl annotation on" above | done for the old pipeline; not measured for the current one | none |
| Dagster steps record duration, CPU use and peak resident memory (replaces "resident memory at the step's start and end") | 2.1 | `just_dna_pipelines/runtime.py`, `resource_tracker` | done | none |
| Until December 2026 Generation II shipped ten modules: counterparts of the nine Generation I modules and Pathogenic, which Generation I did not have | 3 | Supp. S1 (nine postaggregators, no counterpart of Pathogenic) | done | none |
| Longevity genetics 3.0.2 (Table 1) is a later release of the 2.1.0 re-curation with the same counts, 513 genotype rows over 171 rsIDs; its rows were not compared with those of 2.1.0 | 3.1; Figure 1 caption | `RECORD.md`, entry "Table 1 and the module text rewritten to the registry of 22 December"; `v0.7/module-counts-2026-12-22.md` (171 variants, registry listing of 2026-12-21) | counts agree; rows not compared | version 2.1.0 |
| Longevity Map 2.1.0's 697 study rows cite 53 PubMed records and one preprint without a PubMed ID (replaces "54 PubMed records") | 3.1 | `data/modules/longevitymap_v2/studies.csv`: 54 distinct `pmid` values, one of them `NONE` on the rs75571981 row (doi 10.21203/rs.3.rs-6869504/v1) | done for 2.1.0; Table 1's 54 papers for 3.0.2 and Table S4's line likely count the same placeholder (3.0.1's `studies.parquet` does), not corrected: 3.0.2's table was not read | none |
| The module records the multivariate analysis for rs2802292 at that analysis's lead variant rs1159806 (r² 0.40 with rs2802292, its T with the G of rs2802292, a pairing the module derives from allele frequencies), so the row's "T on the longer-lived side" names rs1159806's allele | 3.1 | `data/modules/longevitymap_v2/studies.csv`, row rs2802292 / PMID 32678081 (`proxy_rsid`, `statistical_test`, `conclusion`) | stated as the module's record; the r² and the pairing not checked independently; `proxy_rsid` not yet in the S13 extract | none |
| For four default modules the manifest's count differs from the count read from the module's tables (Coronary 284 and 285 genes; Gut, liver and teeth 595 and 596 variants; Superhuman 74 and 80 variants; Pathogenic 308,990 and 309,398 variants) | Table 1 caption | `v0.7/module-counts-2026-12-22.md`, its two tables | done; why they differ not examined | none |
| The lift needs Ensembl's chain file and both reference assemblies, about 2.2 GB fetched once with `pipelines prepare-liftover`; until then a GRCh37 file is refused | 5.4 | `docs/LIFTOVER.md`, "Setting it up" | done | none |
| Restoration skips a position where the quality filter dropped a record, and is off for a file that marks absent positions as not called (a gVCF) and for a sample lifted from GRCh37 | Supp. S12 | `annotation/restoration.py` (`FILTERED_OUT_SITES_NAME`, `absence_refusal`); `test_filtered_out_sites.py` | done | none |
| Conclusion: the module checks show the engine applies a module as written for the genotypes the check covers, and compare the direction of some effects; neither benchmarks nor checks test whether an annotation is correct | 5.6 | Section 4.5 | at the strength of 4.5 | none |
| The Abstract's quality label is given "by rules of our own design, which have not been validated against measured performance" | Abstract | the row "The quality labels and the trait view's ranking are rules of the authors' own design" above | not validated (qualifier added) | none |
| Raw variant data come from genotyping arrays or from sequencing; some direct-to-consumer companies offer exome or genome sequencing, some as a data file without interpretation (replaces "now mostly come from whole-genome DNA sequencing") | 1.1 | O'Daniel et al., 2025, as read by the run's reference check (finding RF-1); not re-read by the revise step | cited, narrowed to the source | none |

### Entered by the journal-adapt step of run 20261222T175151Z-343b21e2 (2026-12-22)

One statement for the AI-use declaration and three narrowings asked for by an additional reader (a seat on GPT-6.3-Astra, at the maintainer's request); each is read from the file named, in that run.

| Claim | Where | Evaluation | State | Baseline |
|---|---|---|---|---|
| Claude Code also wrote and edited source code of Just-DNA-Lite, which the co-author lines of the repository's commits record | Use of AI tools; Supp. S11 | `git log` of the just-dna-lite repository on 2026-12-22: 397 of the 527 commits that change a Python file carry a `Co-Authored-By: Claude ...` line (2026-05-28 to 2026-12-22); `CLAUDE.md`, "HTTP API" ("built by a Fable subagent, reviewed by the lead") | done for this repository; just-prs and the other libraries not read; the counts are not quoted in the paper | none |
| Of the 6,910 scoring files in the "as specified" category, 2,639 carry some weight on rows that cannot be placed or matched, 13 of them 5% or more of the file's absolute weight; the category says a file passed the compatibility checks, not that every row can be scored | 4.3; 4 (opening, without the counts) | `v0.7/supplementary/S5_pgs_coverage.csv`: `category == "as specified"` 6,910 rows, `share_unplaceable > 0` 2,639, `>= 0.05` 13 (largest 0.0983, PGS001287); recounted in the run | done | none |
| Agreement with PLINK2 shows that, on one genome, the two tools produced close totals under their own matching rules, with absent loci not counted (replaces "computes the additive weighted sum over the variants both tools can place") | 4 (opening); 5.4 | Section 4.2 and Supp. S3: just-prs joins on position and checks alleles, PLINK2 matches chr:pos:ref:alt identifiers; no comparison on one shared variant list was made | narrowed | PLINK2 |
| The direction of each reported effect was checked against FinnGen for two sleep traits (replaces "we read agreement in FinnGen as replication"); a cohort separate from the UK Biobank is not shown to be independent of every source study | 4.5 | the FinnGen row above (restless legs syndrome 25 of 25, insomnia 39 of 55); the source studies' cohorts were not read | narrowed; independence from the source studies not examined | chance (one half) |

### Entered at the finish of run 20261222T175151Z-343b21e2 (2026-12-22)

One correction asked by the repository's lead after reading the check's code; it replaces the wording "matched to its own row" of the known-answer row above.

| Claim | Where | Evaluation | State | Baseline |
|---|---|---|---|---|
| Every placed authored genotype of the production modules comes back matched to a module row at its position with that genotype when written into a synthetic genome and annotated through the real engine (replaces "matched to its own row": the check does not compare row ids) | 4 (opening); 4.5 | `validation/known_answer.py`, lines 106 to 114: a genotype agrees when the run's output holds a row with a non-null `variant_key` whose chromosome, position and sorted genotype equal the record's; totals as in the row above (`docs/validation/production_2026-12-18.md`) | done: 897,066 genotypes in 22 of 27 modules, 0 disagreements; which module row matched is not compared | none (a self-consistency check of the engine) |
| In the FinnGen direction check, 17 of the 25 restless-legs comparisons and 7 of the 39 agreeing insomnia comparisons also had the cohort's own p < 0.05, unadjusted for the number of variants (wording made explicit; the counts are unchanged) | 4.5 | `validation/replication.py`, line 278: `same_direction_p05` counts a comparison that agrees in direction and whose cohort p is below 0.05; no adjustment is applied | done | chance (one half) for the direction; none for the p values |
