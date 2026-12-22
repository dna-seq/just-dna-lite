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
