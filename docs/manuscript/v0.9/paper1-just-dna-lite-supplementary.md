# **Supplementary Data**

**Just-DNA-Lite: a Local-First, Open-Source Platform for Personal Genome Annotation and Polygenic Risk Scoring**

<!-- @rev I4 rounds=4 by=codex:2026-10-19,claude:2026-10-26,claude:2026-10-26,claude:2026-10-27 -->
**S1. Generation I: OakVar-based Just-DNA-Seq platform.** Generation I implemented Just-DNA-Seq as annotation and report modules for OakVar (Kulaga et al., 2024). Its pipeline converted the VCF, mapped variants to genes, ran database annotators, aggregated their outputs, applied the project's trait modules as postaggregators and rendered a report. The 2026 reconstruction used nine project postaggregators covering cancer, cardiac disease, coronary artery disease, drug response, longevity, lipid metabolism, thrombophilia, protective alleles and VO2 max; it had no counterpart of Generation II's Pathogenic module. Table S2 lists the installed versions, Table S8 identifies the software repositories, and Figure S1 gives a historical overview of its module domains. The Generation I preprint describes the original platform in detail (https://arxiv.org/abs/2403.19087). Generation I's stages and annotation resources differ from Generation II's direct module-table joins, so the runtime comparison evaluates the configured workflows rather than equal annotation workloads.
<!-- @/rev I4 -->

<!-- @rev T3 rounds=2 by=codex:2026-10-19,claude:2026-10-27 -->
![](figures/figure-2-module-domains.jpg){width=95% alt="Diagram of the Generation I module domains along a lifespan axis from birth to exceptional longevity, with a grey curve of death probability that rises with age. Report boxes sit along the axis: pathogenic mutations and hereditary cardiac disease early in life; lipid metabolism, coronary artery disease, thrombophilia and cancer risk in mid-life; neurodegenerative disease risk and longevity variants later; and longevity drugs across adult life. Icons on the left name the domains: longevity drugs, longevity variants, neurological, cancer and cardiovascular risks, and deleterious mutations."}

**Figure S1.** Historical overview of Generation I module domains, including longevity-associated variants, drug response, cardiovascular traits, cancer and deleterious mutations. The lifespan axis illustrates the original organization of the modules; it does not represent predicted survival or measured effects on lifespan. Labels marked “in progress” describe the historical diagram, rather than the current module catalogue.
<!-- @/rev T3 -->

<!-- @rev B28 rounds=10 by=claude:2026-10-11,claude:2026-10-12,claude:2026-10-13,claude:2026-10-15,claude:2026-10-19,claude:2026-10-26,claude:2026-10-27,claude:2026-10-28,claude:2026-12-13,claude:2026-12-22 -->
**S2. Generation I vs Generation II speed comparison.** <!-- @rev C146 rounds=1 by=claude:2026-11-20 -->Generation I ran three times on Anton Kulaga's published call set with the machine idle. Both systems were also timed on a second day with the desktop in light use (Generation I on Livia Zaharia's genome), and Generation I with its dbSNP annotator alone was timed against Generation II with Ensembl annotation on.<!-- @/rev C146 --> The individual 2026 Generation I runs (OakVar 2.13.1 on the workstation of Table S6) took 6,005.4, 6,068.5 and 5,889.3 s on Anton Kulaga's published call set on the first night; 10,627.7 and 8,337.6 s on Livia Zaharia's genome on the second day and 8,325.7 s two days later, repeating a third run that a system update had stopped after 1,277.8 s by restarting the Docker daemon; and, with dbSNP alone on the published call set, 7,041.5 s (the warm-up), 3,627.5 and 3,446.8 s. Their peak memory was 3,837 to 4,611 MB. In OakVar's own step times on the published call set (medians of the three runs), the postaggregator step, which runs the Generation I modules, took 38.9% of a run, the annotators 28.7% and the mapper 17.1%. The installed OakVar modules include dbSNP 156.0.1, ClinVar 2026.10.01, gnomAD 2.2.0 (data v2.1), SIFT 1.3.0, GENCODE 46.1.1 and the nine Generation I postaggregators, 0.1.0 to 0.1.2 (Table S2). The two systems differ in architecture, as the main text describes, and in workload: with Ensembl annotation off, Generation II runs no gene mapper and no database annotators. This comparison cannot say how much of the difference in runtime comes from either. All of these values are generated into `docs/manuscript/benchmarks/a3/tables.md`.
<!-- @/rev B28 -->

<!-- @rev J16 rounds=10 by=claude:2026-10-13,claude:2026-10-13,claude:2026-10-15,codex:2026-10-19,claude:2026-10-19,claude:2026-10-26,claude:2026-10-27,claude:2026-10-28,claude:2026-10-28,claude:2026-12-13 -->
**Run protocol.** After one warm-up run, the Generation II runs of each genome were interleaved in a seeded random order (seed 20261010), with the machine idle. On a second day, with the desktop in light use, Generation II made five more full runs, after a warm-up, on each of the two call sets Generation I ran on, and Generation I ran twice on Livia Zaharia's genome, with a third run on hers two days later on the same kernel and Docker 29.9.0 (earlier runs: 29.8.2); the two systems' runs were not interleaved with each other. The dbSNP-only Generation I series and the Ensembl Generation II series had no separate warm-up run, so the first run of each, which read its database from disk for the first time (OakVar's annotator step took 3,520.3 s, against 608.1 and 574.8 s in the next two runs), is dropped as the warm-up; both first runs are in the repository's record of runs. Generation I ran with no warm-up, using its nine postaggregator modules, with OakVar 2.13.1, the latest release at the time (published 2026-08-30), and the Generation I modules and annotation databases installed from the OakVar store in October 2026, in a Docker image that adds one compatibility line for the store's dbSNP annotator. Some store versions of the Generation I modules differ from those on GitHub; Table S2 lists the versions that ran beside the two GitHub versions of each module. All 2026 runs, Generation I included, used the same workstation.
<!-- @/rev J16 -->

<!-- @rev A3d rounds=2 by=claude:2026-10-12,claude:2026-10-26 -->
**Table S2.** The OakVar modules that ran in the 2026 Generation I runs, as installed from the OakVar store on 2026-10-11, beside the version of each Just-DNA-Seq repository on GitHub on the same day and at its last commit by 2023-05-07 (date of the last commit in brackets). Modules not maintained by the Just-DNA-Seq project have no GitHub entries. Widget modules, which do not run during annotation, are omitted.

| OakVar module | Type | Version that ran (store) | Data | GitHub head, 2026-10-11 | GitHub, last commit by 2023-05-07 |
|---|---|---|---|---|---|
| vcf-converter | converter | 4.2.1 | — | — | — |
| gencode | mapper | 46.1.1 | — | — | — |
| cardioboost | annotator | 1.0.0 | v2.1 | — | — |
| clinvar | annotator | 2026.10.01 | 2026.10.01 | — | — |
| dbsnp | annotator | 156.0.1 | v156 | — | — |
| gnomad | annotator | 2.2.0 | v2.1 | — | — |
| ncbigene | annotator | 2026.10.01 | 2026.10.01 | — | — |
| omim | annotator | 1.1.1 | v4.1 | — | — |
| pubmed | annotator | 1.1.5 | — | — | — |
| sift | annotator | 1.3.0 | SIFT4G 2016-02-22 | — | — |
| just_cancer | postaggregator | 0.1.0 | — | 0.1.0 (2026-04-11) | 0.1.0 (2023-01-31) |
| just_cardio | postaggregator | 0.1.1 | — | 0.1.1 (2026-04-11) | 0.1.1 (2023-01-31) |
| just_coronary | postaggregator | 0.1.2 | — | 0.1.2 (2024-10-31) | 0.1.1 (2023-01-31) |
| just_drugs | postaggregator | 0.1.0 | — | 0.1.0 (2024-10-31) | 0.1.0 (2023-01-31) |
| just_lipidmetabolism | postaggregator | 0.1.2 | — | 0.1.1 (2024-10-31) | 0.1.0 (2023-03-24) |
| just_longevitymap | postaggregator | 0.1.2 | — | 0.2.0 (2025-03-05) | 0.1.1 (2023-03-11) |
| just_superhuman | postaggregator | 0.1.0 | — | 0.1.0 (2024-11-13) | 0.1.0 (2023-03-26) |
| just_thrombophilia | postaggregator | 0.1.2 | — | 0.2.0 (2026-04-11) | 0.1.0 (2023-03-24) |
| just_vo2max | postaggregator | 0.1.2 | — | 0.1.2 (2024-10-31) | — |
| vcfinfo | postaggregator | 1.4.0 | — | — | — |
| longevity2reporter | reporter | 0.4.3 | — | 0.4.3 (2025-03-05) | 0.4.0 (2023-04-28) |
<!-- @/rev A3d -->

<!-- @rev B32 rounds=7 by=claude:2026-10-11,claude:2026-10-12,claude:2026-10-13,codex:2026-10-19,claude:2026-10-26,claude:2026-10-27,claude:2026-12-22 -->
**S3. Runtime and memory on large PRS scoring files.** Runtimes and memory for the 7 genome-wide PGS IDs (1.7 to 6.9M variants) with both PLINK2 inputs, the *original* and the *fixed* input defined below; with the original input PLINK2 failed on the four largest (PGS000013, PGS000014, PGS000016 and PGS000017) because a variant appeared twice in its score file ("ALT1 allele … appears multiple times"), the liftover duplicates that the fixed input merges; logs are in the repository. Memory is measured differently per engine: for DuckDB and Polars, the growth of the benchmark process's resident memory during the call, sampled every 10 ms (median over all 100 scores with the fixed input, 5.4 MB and 1,061.2 MB); for PLINK2, the peak resident memory of its own process, sampled every 100 ms (median 511.6 MB, fixed input). The two measures are not directly comparable. All per-score timings exclude the one-time conversion of the VCF to normalized Parquet or PLINK2 genotype files. The benchmark ran on the workstation of Table S6 and used PLINK2 v2.0.0-a.6.33LM (28 February 2026), with four compute threads; the Python environment used Python 3.13.16, DuckDB 1.5.5 and Polars 1.44.2, whose engines ran with their default thread pools (one thread per logical CPU, 16 on that workstation), so the speed comparison is not at equal thread counts. Each engine was timed once for each score after warm-up, so the runtime distribution is across different models, rather than repeated timings of a single model. The 100 scores are PGS000006 to PGS000106, excluding PGS000085, which the PGS Catalog has retired; PGS000001 to PGS000003 ran first as a warm-up. The benchmark harness fixes the list of scores, calls PLINK2 with the same command line as the just-prs script but keeps its log for every score, and includes PLINK2 in the warm-up (`docs/manuscript/benchmarks/a3/prs/`). PLINK2's two inputs: the *original* input is the one the just-prs benchmark script builds, a genotype file from every record, reference calls included, and variant identifiers (in both allele orders) built from each scoring row's first candidate other allele only; the *fixed* input builds the genotype file from the records just-prs reads (FILTER PASS or unset), gives identifiers for every candidate other allele, and sums the weights of identifiers that two scoring rows share after liftover. Both inputs restrict PLINK2 to the autosomes, while just-prs reads every chromosome. <!-- @rev A3i rounds=2 by=claude:2026-10-19,claude:2026-10-27 -->just-prs 0.10.1, the version this harness benchmarked, compared a multi-allelic record's alternate alleles as one string and did not check the other allele; 0.10.2 changed both (Section 3.2). The 0.10.2 rerun reported in Section 4.2, Table 3 and Table S3, with its per-score results and the split of the remaining difference by cause, is in the just-prs repository (`just-prs/benchmarks/results/2026-10-11/`); its PLINK2 input is built as the fixed input above.<!-- @/rev A3i -->
<!-- @/rev B32 -->

<!-- @rev ST4 rounds=1 by=claude:2026-10-27 -->
The 0.10.1 run, which the 0.10.2 rerun supersedes, also scored chrX, which its PLINK2 runs left out. Against PLINK2 it gave Pearson *r* 0.999997 and a largest score difference of 0.501 with the *fixed* input, and 0.999859 and 21.4 with the *original* input, on which PLINK2 lost every candidate other allele but the first, counted reference-call records and scored 96 of the 100 scores. PLINK2's time excludes preparing its score file, as in the just-prs script; in the 0.10.1 run, including it moved PLINK2's median from 0.602 s to 0.604 s.
<!-- @/rev ST4 -->

<!-- @rev C107 rounds=1 by=claude:2026-11-20 -->
The benchmark genome had 4,661,444 records with FILTER PASS or unset (GRCh38). Engines, timing and memory measurement are those of the benchmark script of just-prs 0.10.1, run through the harness above. In the 0.10.2 rerun, the median share of a score's variants that were matched was 53% for just-prs (range 22 to 79%) and 51% for PLINK2 (range 22 to 78%); the counts are not the same measure (scoring rows matched to a called genotype for just-prs, variants processed and matched by identifier for PLINK2). These values describe the benchmark configuration: homozygous-reference restoration, off here, and the LD-proxy estimation of the array workflow (main text, Section 3.2) can raise coverage, and this comparison measures neither. The reported speedups are ratios of median runtimes over the same 100 scores; the medians of the per-score ratios agree with them to the precision shown (Table S3). Per-score timings exclude VCF normalization and genotype-file preparation for every engine. They measure scoring from prepared inputs; scoring-file parsing is included for just-prs, while preparing PLINK2's score file is not.
<!-- @/rev C107 -->

<!-- @rev C103 rounds=1 by=claude:2026-11-20 -->
In the 0.10.2 rerun of Section 4.2, PLINK2 used four compute threads and the just-prs engines one per logical CPU (16), and each PLINK2 time includes starting a separate process, so the speed comparison describes this configuration rather than equal resources. Median runtimes (min–max) were 0.082 s (0.066–2.80) for DuckDB, 0.309 s (0.292–2.92) for Polars and 0.602 s (0.602–3.51) for PLINK2 (Table S3).

**Table S3.** Runtime of PRS computation engines (seconds per PGS ID) in the just-prs 0.10.2 rerun. The speedup is PLINK2's median divided by the engine's; leaving out the 7 PGS IDs with ≥ 1M variants, or taking the median of the per-score ratios instead, gives the same values to the precision shown. PLINK2 runs as a separate process whose end the benchmark script notices only at its next memory sample, taken every 0.1 s, so its times can exceed the true run time by up to 0.1 s (90 of its 100 times are 0.602 s, as in the 0.10.1 run); its median therefore lies between about 0.50 and 0.60 s, and the speedups between about 6.1× and 7.3× for DuckDB and between 1.6× and 1.9× for Polars.

| Engine | *N* scored | Median (min–max), s | Mean, s | PLINK2 median ÷ engine median |
|---|---|---|---|---|
| just-prs DuckDB | 100 | 0.082 (0.066–2.80) | 0.217 | 7.3× |
| just-prs Polars | 100 | 0.309 (0.292–2.92) | 0.438 | 1.9× |
| PLINK2 | 100 | 0.602 (0.602–3.51) | 0.753 | 1.0× |
<!-- @/rev C103 -->

<!-- @rev C13c rounds=10 by=robi:2026-09-25,claude:2026-10-10,codex:2026-10-19,claude:2026-12-13,claude:2026-12-13,claude:2026-12-13,claude:2026-12-22,claude:2026-12-25,claude:2026-12-29,claude:2026-12-30 -->
**S4. Module sources.** For each of the 21 annotation modules the project publishes in the module registry (https://module-registry.just-dna.life, namespace `just-dna-seq`), as of 2026-12-25 12:36 UTC: version, publication date, artifact digest, curator type, the authorship its manifest declares, how its variants were chosen, the source databases with their release, and every paper its rows cite (first author, year, PMID, DOI) with the number of rows citing it. These are the 19 modules the platform installs by default (Table 1) and two that are not installed by default, Bones, joints and pain and Thinking, memory and schooling. Every value is read from the modules' own published files, and later versions may differ. The line on how variants were chosen restates the README each module ships and was not checked against the papers. For the three ClinVar modules the papers are ClinVar's own literature links and are listed in the citations file only. Three earlier tables are kept in the repository: that of 2026-12-22, with the versions the cluster timing of Section 4.1 ran on (`supplementary/S4_2026-12-22/`), that of 2026-12-13, with the ten modules published until then and the versions the HuggingFace source held on that date (`supplementary/S4_2026-12-13/`), and that of 2026-10-10, with the versions used in the speed benchmark (`docs/manuscript/v0.6/supplementary/`). Files: `supplementary/S4_module_sources.md`, `supplementary/S4_module_sources.csv`, `supplementary/S4_module_citations.csv`.

*The versions of Table 1.* Seventeen of the 19 versions were published on 23 December 2026 and two, Skin and looks and Sleep, rhythm and quirks, on 24 December. Cardio and Cancer take their variants from the ClinVar release of 2026-11-15 and Pathogenic from the release of 2026-06-27, as each module's record of its sources states; all three place their variants on the genome with the release of 2026-12-08. The timing on a cluster node (Section 4.1) ran on the versions of 22 December 2026, one release earlier for each module, and the module validation (Section 4.5) on the versions the registry served on 28 December 2026, which the committed results list. Sixteen of the 19 hold the same rows in every table on both dates. Three changed: Skin and looks gained a section on actinic keratosis with 77 variants, Statin response genetics gained the CPIC tables of CYP2C9 for fluvastatin, and Sleep, rhythm and quirks was reworded with its variants unchanged. The speed benchmark of Table 2 ran on an earlier set, named in Section 4.1. The counts and the comparison of the two dates are recorded in the repository (`docs/manuscript/v0.9/module-counts-2026-12-25.md`). For four modules the manifest's count differs from the count read from the module's own tables (Coronary, 284 and 285 genes; Gut, liver and teeth, 595 and 596 variants; Superhuman, 74 and 80 variants; Pathogenic, 308,990 and 309,398 variants); the record gives both.
<!-- @/rev C13c -->

<!-- @rev J17 rounds=5 by=claude:2026-10-13,codex:2026-10-19,claude:2026-10-26,claude:2026-10-26,claude:2026-12-13 -->
**S5. PGS Catalog coverage of just-prs.** For every score of the PGS Catalog release of 2026-09-17 (6,991 scores), the harmonized GRCh38 scoring file was read in full and each row classified by whether just-prs can place and match it. For just-prs 0.10.1, the audit classified 6,910 files as “as specified”, 76 as “approximated” and 5 as “cannot be scored”. The first category is an audit label: it can include files with less than 10% of absolute weight on rows that cannot be placed or matched. The approximated category includes files at or above that threshold and files meeting other rules, such as dominant or recessive terms scored additively. These are file-level compatibility categories; they do not evaluate coverage in a particular genome or validate predictions. Method, rules, threshold sensitivity, the distribution of the weight just-prs cannot place or match (Figure S5) and per-file values are in Table S5 (`supplementary/S5_pgs_coverage.md`, `supplementary/S5_pgs_coverage.csv`).
<!-- @/rev J17 -->

<!-- @rev C24a rounds=2 by=robi:2026-09-25,claude:2026-10-13 -->
**S6. Benchmark hardware and inputs.** The workstation, software versions and input genomes of the annotation benchmark in Section 4.1, recorded at run time (Table S6).
<!-- @/rev C24a -->

<!-- @rev B23 rounds=7 by=claude:2026-10-11,claude:2026-10-12,claude:2026-10-17,codex:2026-10-19,claude:2026-10-19,claude:2026-10-28,claude:2026-12-13 -->
**Table S6.** Benchmark hardware and inputs, recorded at run time (October 2026).

| Parameter | Value |
|---|---|
| CPU | AMD Ryzen 7 3800X (8 cores, 16 threads) |
| RAM | 63 GiB |
| Storage | SATA SSD, NTFS through the Linux ntfs3 driver (data, caches and outputs) |
| OS | Linux, kernel 7.2.9-1-liquorix-amd64 (CPU governor: performance) |
| Generation II | Just-DNA-Lite 0.3.25 (commit bb4b294), Python 3.13.16, Polars 1.44.2, polars-bio 0.36.0, DuckDB 1.5.5 and Dagster 1.13.24; 10 modules in the registry versions of 10 October 2026 (versions and digests in the benchmark record, `docs/manuscript/benchmarks/a3/env.json`; Table S4 lists later versions) |
| Generation I | OakVar 2.13.1 in Docker (Table S2) |
| Input: Anton Kulaga, published call set | 6,079,744 records (4,616,002 SNVs), DeepVariant 1.1.0, GRCh38 |
| Input: Livia Zaharia | 5,064,598 records (4,104,611 SNVs), DRAGEN 13.021.779.4.4.4, GRCh38 |
| Input: Community reference | 7,753,721 records (6,476,847 SNVs), DeepVariant 1.0.0, GRCh38 |
<!-- @/rev B23 -->


<!-- @rev C36b rounds=12 by=robi:2026-09-25,claude:2026-10-13,codex:2026-10-19,claude:2026-10-26,claude:2026-10-26,claude:2026-10-26,claude:2026-10-27,claude:2026-12-13,claude:2026-12-22,claude:2026-12-25,claude:2026-12-25,claude:2026-12-29 -->
**S7. Comparison with other tools.** The features that Just-DNA-Lite and 24 tools for personal-genome annotation, polygenic scoring and AI-assisted interpretation document for themselves, read on 10 October 2026 from each project's own documentation, README or paper and read again, every cell, on 25 December 2026. BioVault, set aside in October, was read and added on 25 December. The evidence for every cell, with links, is in the repository: the first reading in `docs/manuscript/v0.4/c36-tool-comparison-draft.md`, which also lists the tools considered and not tabulated with the reason for each, and the second reading, with each cell that changed and each page that could not be reached, in `docs/manuscript/v0.9/supplementary/S7_reread_2026-12-25.md`.

**Table S7.** Documented features of Just-DNA-Lite and tools for personal-genome annotation, polygenic scoring and AI-assisted interpretation, as of 25 December 2026. Feature comparison only; no cell is a claim about accuracy, speed or usability.

| Tool | Runs locally (no upload) | Graphical interface | Add annotation sets without code | PRS (PGS Catalog) | Ancestry-aware percentiles | Human-readable report | AI-assistant (MCP) access | Open source (licence) | Last release (date) | Reference |
|---|---|---|---|---|---|---|---|---|---|---|
| **Just-DNA-Lite** | Yes | Yes (local web UI) | Yes | Yes | Yes | Yes | Yes | Yes (AGPL-3.0) | v0.3.26 (2026-10-13) | this work |
| *Variant annotation engines* | | | | | | | | | | |
| Ensembl VEP | Yes (also hosted) | Hosted web form only^a^ | Yes | No | n/a | Partial^b^ | No^c^ | Yes (Apache-2.0) | 116.3 (2026-10-09) | McLaren et al., 2016 |
| ANNOVAR | Yes (also hosted: wANNOVAR) | Hosted web form only^a^ | Yes | No | n/a | No | No | No (free for non-commercial use)^kk^ | ? (2025-03-02)^d^ | Wang et al., 2010 |
| SnpEff / SnpSift | Yes | No | Yes | No | n/a | Partial^b^ | Partial^ll^ | Yes (MIT) | 5.4c (2026-02-23) | Cingolani et al., 2012a, 2012b |
| vcfanno | Yes | No | Yes | No | n/a | No | No | Yes (MIT) | 0.3.10 (2026-11-13) | Pedersen et al., 2016 |
| echtvar | Yes | No | Yes | No | n/a | No | No | Yes (MIT) | 0.2.4 (2026-04-30)^mm^ | Pedersen & de Ridder, 2023 |
| *Personal-genome platforms and reports* | | | | | | | | | | |
| OpenCRAVAT | Yes (also hosted) | Yes (local web UI; also hosted) | Partial^cc^ | No | n/a | Partial^dd^ | Partial^ee^ | Yes (MIT) | 3.2.4 (2026-10-19) | Pagel et al., 2020 |
| OakVar^e^ | Yes | Yes (local web UI) | Partial^cc^ | ?^ff^ | ?^ff^ | Partial^dd^ | No | No (proprietary; free for non-commercial use after registration) | 2.13.1 (2026-08-30) | Oak Bioinformatics, 2026 (software) |
| GenomeChronicler | Yes | No | ? | No | n/a | Yes (PDF) | No | ?^gg^ | 0.91 (2019-10-26); fixes merged 2026-07-09 | Guerra-Assunção et al., 2020 |
| SNPedia / Promethease | No (upload to paid service) | Hosted web form | No | ? | ? | Yes (interactive HTML) | ? | No (closed service; SNPedia content CC BY-NC-SA 3.0) | n/a (service operating 2026-12-25)^hh^ | Cariaso & Lennon, 2012 |
| impute.me (discontinued 2022) | Partial (hosted; local Docker route documented) | Hosted web form | ? | Partial^ii^ | Yes (Z-scores per 1000 Genomes superpopulation) | Partial | n/a | Yes (LGPL-3.0; code no longer on GitHub) | 1.0.7 (2021-11-02)^jj^ | Folkersen et al., 2020 |
| VCFshiny | Yes | Yes (local web UI) | Partial^f^ | No | n/a | Partial^g^ | No | Yes (MIT) | none tagged; last code commit 2024-10-16 | Chen et al., 2023 |
| PharmCAT | Yes | No | Partial^h^ | No | n/a | Yes | No | Yes (MPL-2.0) | 3.5.1 (2026-12-18) | Sangkuhl et al., 2020; Li et al., 2023 |
| ACVI-Med | Yes (self-hosted) | Yes (local web UI) | Partial^i^ | ? | n/a | Partial^g^ | No | Yes (MIT) | none tagged; last commit 2026-05-28 | Stadler et al., 2026 |
| OwnGenome (Personal-Genome-Pipeline until November 2026) | Yes | Partial^nn^ | Partial^j^ | Yes | Yes | Yes | Yes (experimental)^oo^ | Yes (GPL-3.0-or-later) | 1.0.1 (2026-12-14) | GeiserX, 2026 (software) |
| BioVault (browser app) | Yes (in the browser, WebAssembly) | Yes (web page, in-browser) | Partial^pp^ | No | n/a | Yes (in the app)^qq^ | No^ss^ | Yes (Apache-2.0) | none tagged; web build 0.3.0 (commit 2026-06-06) | Edupalli et al., 2026 (preprint)^rr^ |
| *Polygenic score tools* | | | | | | | | | | |
| PLINK 2 | Yes | No | n/a^k^ | Partial^l^ | ? | ? | No | Yes (GPL-3.0) | 2.0.0-b.1.6 (2026-12-08) | Chang et al., 2015 |
| PRSice-2 | Yes | No | n/a^k^ | No^m^ | ? | Partial^n^ | No | Yes (GPL-3.0) | 2.3.5 (2021-09-20)^o^ | Choi & O'Reilly, 2019 |
| pgsc_calc | Yes | No | n/a^k^ | Yes^p^ | Yes (optional) | Partial^q^ | No | Yes (Apache-2.0) | 2.3.0 (2026-06-03) | Lambert et al., 2024 |
| GenoPred | Yes | No | n/a^k^ | Yes | Partial^r^ | Yes | No | Yes (GPL-3.0) | 2.3.3 (2025-11-27) | Pain et al., 2024 |
| Imputation Server PGS / pgs-calc | Yes (pgs-calc; server requires upload) | Hosted web form only^a^ | n/a^k^ | Yes | No^s^ | Partial^q^ | No | Yes (MIT) | pgs-calc 1.6.2 (2025-10-28) | Forer et al., 2024 |
| PRSKB | Yes (CLI; web version computes in the browser) | Yes (web page, in-browser) | n/a^k^ | Partial^t^ | Partial^u^ | Partial^v^ | No | No (free for academic use) | 1.0.0 (2022-06-23); last commit 2024-08-22 | Page et al., 2022 |
| PGS Browser / pgsb-cli | Yes (scoring); interpretation hosted | Partial^w^ | n/a^k^ | Yes | Partial^x^ | Partial^v^ | No | No (CC BY-NC-ND 4.0) | none tagged; last commit 2026-05-14 | Kolosov et al., 2026 |
| *AI-assistant and LLM interpretation* | | | | | | | | | | |
| GeneChat MCP | Yes^y^ | No | No | Yes (4 bundled scores) | No | Partial^z^ | Yes | Yes (MIT) | none tagged; last commit 2026-12-15 | Costello, 2026 (software) |
| DeepRare | Partial^aa^ | Hosted web app | ? | No | n/a | Yes (hosted app) | No^bb^ | No (CC BY-NC 4.0) | none tagged; last commit 2026-04-14 | Zhao et al., 2026 |

^pp^ An assay package is installed in the app's settings from a GitHub address. The two packages bundled in the source (APOL1, HERC2) each pair YAML files, which describe the variants and the wording of each result, with a short script in the project's own scripting language. The documentation read does not say whether a package can do without a script.

^qq^ Each assay shows a headline, a short text and a caveat for its outcome; the README also names a ClinVar analysis. No report file for download is documented.

^rr^ The preprint describes BioVault's network for running an analysis where the data are held. The browser app for one's own file is described on the project's site and in the README of its source repository (OpenMined/biovault-app), which are what the cells were read from.

^ss^ The project's architecture note lists an AI agent as a client of the app's own WebSocket protocol, marked as scaffolded; no MCP server is documented.

**Column definitions.** *Runs locally*: the core analysis runs on the user's machine without uploading the genome to a third-party server; "also hosted" marks tools that additionally offer an upload service. *Graphical interface*: a GUI for the core analysis, either local or hosted (stated). *Add annotation sets without code*: a user adds a new annotation source by supplying data files and configuration, without writing program code (n/a for tools that do not annotate variants). *PRS (PGS Catalog)*: computes scores from PGS Catalog scoring files; Partial when only generic user-formatted weights are accepted. *Ancestry-aware percentiles*: places the score against a reference population matched to, or chosen for, the sample's ancestry. *Human-readable report*: output meant to be read by a person (narrative or interpreted summary), beyond an annotated VCF or table; Partial for run statistics, QC dashboards or interactive tables without interpretation. *AI-assistant access*: an MCP server (or documented LLM tool interface) from the project itself. *Last release*: latest tagged release on GitHub or the official download page; where none exists, the last commit.

**Table notes.**

^a^ The local version is command-line only; the graphical interface requires uploading data to the hosted service.

^b^ HTML run summary with variant-consequence statistics and charts; no interpretation of individual findings.

^c^ Ensembl offers no MCP access to VEP: its MCP server, a pilot (Ensembl/ensembl-mcp), covers genomes and genes, and its README says variants are outside the pilot. Third-party wrappers exist (e.g. VEPmcp), which call the Ensembl REST API rather than a local VEP.

^d^ The 2025-03-02 software update is announced without a version label.

^e^ OakVar is a fork of OpenCRAVAT; Generation I of Just-DNA-Seq was built on it, and its author, Ryangguk Kim, co-authored the Generation I preprint (Kulaga et al., 2024) and is thanked in the Acknowledgments.

^f^ Users select from ANNOVAR's database list in the interface; adding a user's own source is not documented.

^g^ Interactive tables and plots (VCFshiny) or ACMG-guided tiering for clinicians (ACVI-Med); no exported narrative report described.

^h^ Custom named-allele definitions (JSON) for pharmacogene diplotype calling only.

^i^ Additional sources are added at the VEP annotation step (`--custom`); the importer then indexes any INFO/CSQ field without code.

^j^ A PGS Catalog score is added by one line in a configuration table (a score the Catalog licenses for academic research only also needs a change in the source code); the annotation databases are a fixed set.

^k^ Not a variant-annotation tool.

^l^ Generic score files (variant, allele, weight); the documentation does not mention the PGS Catalog format, which needs column mapping.

^m^ Computes PRS from GWAS summary statistics by clumping and thresholding; precomputed weights can be supplied (`--no-clump`) but the PGS Catalog is not mentioned.

^n^ Plots of model fit across a cohort, not a per-person result.

^o^ No release since 2021; occasional fixes to 2026-04-10, and the site states the software is being rebuilt.

^p^ The README states that whole-genome sequencing VCFs are not currently supported directly (gVCF conversion suggested).

^q^ HTML report of score distributions and variant-matching QC across samples, not a per-person narrative.

^r^ Scores are standardized against an ancestry-matched reference (PC projection); percentiles are not described.

^s^ Ancestry is estimated, but used only to warn about or exclude mismatched samples.

^t^ Uses NHGRI-EBI GWAS Catalog associations, not PGS Catalog scoring files; user summary statistics accepted.

^u^ Percentile against a user-chosen cohort (UK Biobank by default; 1000 Genomes superpopulations available), not matched automatically.

^v^ Tabular output with standardized scores or percentiles; interactive web views (PGS Browser) or website plots limited to precomputed data (PRSKB).

^w^ A hosted Shiny application that takes the locally computed percentile, sex and age; the genome never reaches it, and scoring itself runs on the command line.

^x^ Scores adjusted for the first five genetic principal components; the reference distribution is FinnGen.

^y^ The VCF stays local, but tool responses (genotypes, interpretations) go to the user's LLM provider unless a local model is used; the same boundary applies to Just-DNA-Lite's MCP server.

^z^ A structured genome summary tool; narrative text comes from the client's language model.

^aa^ Exomiser runs on the VCF locally; the reasoning tier calls a commercial LLM API unless the code is adapted, and the authors recommend their hosted application.

^bb^ The paper describes the agent architecture as "inspired by" MCP; no MCP server is offered to outside clients.

^cc^ Prebuilt annotation modules install from a store through the interface; authoring a new annotator requires editing a Python file.

^dd^ Interactive result viewer and tabular, Excel or VCF reporters; no narrative report described in the core documentation.

^ee^ An official MCP server (Oct 2025) hosted at mcp.opencravat.org (KarchinLab, 2025), which annotates single variants through public OpenCRAVAT services; it has no access to a user's local genome or jobs.

^ff^ Not mentioned in OakVar's own documentation. An OakVar module from the authors' Generation I Just-DNA-Seq (Kulaga et al., 2024) computed PGS Catalog scores as percentiles against simulated gnomAD-frequency genotypes, without ancestry matching.

^gg^ No licence file in the repository; the paper describes the pipeline as "fully open source".

^hh^ Promethease has been owned by MyHeritage since 2019; reports cost US$25. The cited 2012 paper describes Promethease as a free program downloaded to the user's computer; the current service takes uploaded files. SNPedia editing has been sparse since 2023.

^ii^ Scores for 1,859 GWAS traits and 634 UK Biobank traits, mostly from genome-wide significant SNPs, with LDpred weights for 20 major diseases; the paper cites the PGS Catalog once, in passing, and does not describe scoring from its files.

^jj^ The site has redirected to a commercial service (Nucleus Genomics) since June 2022; the repository now holds only a README.

^kk^ The 2010 paper calls ANNOVAR open-source and freely available to the academic community; the current download terms make it free for personal, academic and non-profit use only, with commercial licences from QIAGEN.

^ll^ No MCP server. The project's documentation describes Claude Code skills shipped in its repository, which let that assistant run the local SnpEff and SnpSift commands.

^mm^ The last published release. Tags 0.2.5 and 0.2.6 (both 2026-12-14) have no published release, and the project's change log lists 0.2.5 as unreleased.

^nn^ A local web page shows each person's results and the progress of a run in a browser; runs are started from the command line.

^oo^ An MCP server that is part of the tool's own program, documented as experimental, with two read-only tools over finished results. The boundary of note y applies: every answer goes to the assistant's model provider.

**Cell convention.** "No" means the project's documentation or paper, read in full, describes the tool's scope without the feature; "?" means the material available did not settle it.

### References for Table S7

Works cited elsewhere in this supplement and not listed here (Byrska-Bishop et al., 2022; Manichaikul et al., 2010; Poplin et al., 2017; Poplin et al., 2018; Zhang et al., 2020; Zook et al., 2016) are in the Bibliography of the main text.

Cariaso, M., & Lennon, G. (2012). SNPedia: a wiki supporting personal genome annotation, interpretation and analysis. *Nucleic Acids Research*, 40(D1), D1308–D1312. doi:10.1093/nar/gkr798.

Chang, C. C., Chow, C. C., Tellier, L. C. A. M., Vattikuti, S., Purcell, S. M., & Lee, J. J. (2015). Second-generation PLINK: rising to the challenge of larger and richer datasets. *GigaScience*, 4, 7. doi:10.1186/s13742-015-0047-8.

Chen, T., et al. (2023). VCFshiny: an R/Shiny application for interactively analyzing and visualizing genetic variants. *Bioinformatics Advances*, 3(1), vbad107. doi:10.1093/bioadv/vbad107.

Choi, S. W., & O'Reilly, P. F. (2019). PRSice-2: Polygenic Risk Score software for biobank-scale data. *GigaScience*, 8(7), giz082. doi:10.1093/gigascience/giz082.

Cingolani, P., Platts, A., Wang, L. L., Coon, M., Nguyen, T., Wang, L., Land, S. J., Lu, X., & Ruden, D. M. (2012a). A program for annotating and predicting the effects of single nucleotide polymorphisms, SnpEff: SNPs in the genome of *Drosophila melanogaster* strain w1118; iso-2; iso-3. *Fly*, 6(2), 80–92. doi:10.4161/fly.19695.

Cingolani, P., Patel, V. M., Coon, M., Nguyen, T., Land, S. J., Ruden, D. M., & Lu, X. (2012b). Using *Drosophila melanogaster* as a model for genotoxic chemical mutational studies with a new program, SnpSift. *Frontiers in Genetics*, 3, 35. doi:10.3389/fgene.2012.00035.

Edupalli, M., et al. (2026). BioVault: A privacy-first data visitation platform for equitable global collaboration in biomedicine. *bioRxiv* [preprint]. doi:10.64898/2026.02.12.705603.

Folkersen, L., Pain, O., Ingason, A., Werge, T., Lewis, C. M., & Austin, J. (2020). Impute.me: an open-source, non-profit tool for using data from direct-to-consumer genetic testing to calculate and interpret polygenic risk scores. *Frontiers in Genetics*, 11, 578. doi:10.3389/fgene.2020.00578.

Forer, L., Taliun, D., LeFaive, J., Smith, A. V., Boughton, A. P., Coassin, S., Lamina, C., Kronenberg, F., Fuchsberger, C., & Schönherr, S. (2024). Imputation Server PGS: an automated approach to calculate polygenic risk scores on imputation servers. *Nucleic Acids Research*, 52(W1), W70–W77. doi:10.1093/nar/gkae331.

Guerra-Assunção, J. A., Conde, L., Moghul, I., Webster, A. P., Ecker, S., Chervova, O., Chatzipantsiou, C., Prieto, P. P., Beck, S., & Herrero, J. (2020). GenomeChronicler: the Personal Genome Project UK genomic report generator pipeline. *Frontiers in Genetics*, 11, 518644. doi:10.3389/fgene.2020.518644.

Kolosov, N., Reeve, M. P., Della Briotta Parolo, P., Kurki, M. I., FinnGen, Llorens, V., Sipilä, T. P., Herman, A., Molotkov, I., Aavikko, M., Ripatti, S., Palotie, A., Daly, M. J., & Artomov, M. (2026). PGS Browser: a public platform for personalized polygenic score analysis and interpretation. *Nature Communications*, 17, 7806. doi:10.1038/s41467-026-74461-7.

Kulaga, A., et al. (2024). Just-DNA-Seq, open-source personal genomics platform: longevity science for everyone. *arXiv*:2403.19087. https://arxiv.org/abs/2403.19087.

Lambert, S. A., Wingfield, B., Gibson, J. T., et al. (2024). Enhancing the Polygenic Score Catalog with tools for score calculation and ancestry normalization. *Nature Genetics*, 56(10), 1989–1994. doi:10.1038/s41588-024-01937-x.

Li, B., Sangkuhl, K., Keat, K., Whaley, R. M., Woon, M., Verma, S., Dudek, S., Tuteja, S., Verma, A., Whirl-Carrillo, M., Ritchie, M. D., & Klein, T. E. (2023). How to run the Pharmacogenomics Clinical Annotation Tool (PharmCAT). *Clinical Pharmacology & Therapeutics*, 113(5), 1036–1047. doi:10.1002/cpt.2790.

McLaren, W., Gil, L., Hunt, S. E., Riat, H. S., Ritchie, G. R. S., Thormann, A., Flicek, P., & Cunningham, F. (2016). The Ensembl Variant Effect Predictor. *Genome Biology*, 17, 122. doi:10.1186/s13059-016-0974-4.

Page, M. L., Vance, E. L., Cloward, M. E., et al. (2022). The Polygenic Risk Score Knowledge Base offers a centralized online repository for calculating and contextualizing polygenic risk scores. *Communications Biology*, 5, 899. doi:10.1038/s42003-022-03795-x.

Pagel, K. A., Kim, R., Moad, K., Busby, B., Zheng, L., Tokheim, C., Ryan, M., & Karchin, R. (2020). Integrated informatics analysis of cancer-related variants. *JCO Clinical Cancer Informatics*, 4, 310–317. doi:10.1200/CCI.19.00132.

Pain, O., Al-Chalabi, A., & Lewis, C. M. (2024). The GenoPred pipeline: a comprehensive and scalable pipeline for polygenic scoring. *Bioinformatics*, 40(10), btae551. doi:10.1093/bioinformatics/btae551.

Pedersen, B. S., Layer, R. M., & Quinlan, A. R. (2016). Vcfanno: fast, flexible annotation of genetic variants. *Genome Biology*, 17, 118. doi:10.1186/s13059-016-0973-5.

Pedersen, B. S., & de Ridder, J. (2023). Echtvar: compressed variant representation for rapid annotation and filtering of SNPs and indels. *Nucleic Acids Research*, 51(1), e3. doi:10.1093/nar/gkac931.

Sangkuhl, K., Whirl-Carrillo, M., Whaley, R. M., et al. (2020). Pharmacogenomics Clinical Annotation Tool (PharmCAT). *Clinical Pharmacology & Therapeutics*, 107(1), 203–210. doi:10.1002/cpt.1568.

Stadler, M., Gansberger, S., Borik-Heil, L., Griss, J., Okamoto, I., Weninger, W. P., & Wielscher, M. (2026). ACVI-Med, an open source variant interpretation tool for medical genomics. *BMC Bioinformatics*, 27, 85. doi:10.1186/s12859-026-06414-2.

Wang, K., Li, M., & Hakonarson, H. (2010). ANNOVAR: functional annotation of genetic variants from high-throughput sequencing data. *Nucleic Acids Research*, 38(16), e164. doi:10.1093/nar/gkq603.

Zhao, W., Wu, C., Fan, Y., et al. (2026). An agentic system for rare disease diagnosis with traceable reasoning. *Nature*, 651(8106), 775–784. doi:10.1038/s41586-025-10097-9.

Software without a paper (cite as software, accessed 10 October 2026):

Costello, N. (2026). GeneChat MCP server [software]. https://github.com/natecostello/genechat-mcp.

GeiserX (2026). OwnGenome (called Personal-Genome-Pipeline until November 2026), version 1.0.1 [software]. https://github.com/GeiserX/OwnGenome.

KarchinLab (2025). OpenCRAVAT MCP server [software]. https://github.com/KarchinLab/oc-mcp.

Oak Bioinformatics (2026). OakVar, version 2.13.1 [software]. https://github.com/rkimoakbioinformatics/oakvar.
<!-- @/rev C36b -->

<!-- @rev J18 rounds=1 by=claude:2026-10-13 -->
**S8. Software repositories.**

**Table S8.** Software repositories of both generations.

| Repository | Description | Generation |
|---|---|---|
| [just-dna-lite](https://github.com/dna-seq/just-dna-lite) | Main platform: standalone genomic annotation | Gen II |
| [just-prs](https://github.com/dna-seq/just-prs) | PRS computation library/CLI/UI | Gen II |
| [just-dna-compiler](https://github.com/dna-seq/just-dna-compiler) | Annotation module schema (just-dna-format), manifest/integrity contract, and reference compiler | Gen II |
| [just-dna-registry](https://github.com/dna-seq/just-dna-registry) | Catalogue and versioned distribution of annotation modules | Gen II |
| [just-prs-mcp](https://github.com/dna-seq/just-prs-mcp) | MCP server exposing just-prs to Claude, Cursor, Codex, Antigravity, and other AI agents, with trait-panel graphics and interpretation prompts | Gen II |
| [prepare-annotations](https://github.com/dna-seq/prepare-annotations) | Pipelines converting annotation databases to Parquet | Gen II |
| [reflex-mui-datagrid](https://github.com/dna-seq/reflex-mui-datagrid) | Reflex wrapper for MUI DataGrid | Gen II |
| [just-biomarkers](https://github.com/dna-seq/just-biomarkers) | Methylation and other biomarker analysis tools | Gen II |
| [just-module-creator](https://github.com/dna-seq/just-module-creator) | Authoring plugin (MCP tools and skills) for drafting, checking, compiling, and publishing annotation modules inside AI coding assistants | Gen II |
| [dna-seq](https://github.com/dna-seq/dna-seq) | Original DNA-Seq pipeline | Gen I |
<!-- @/rev J18 -->

**S9. Sex chromosomes and the mitochondrial genome in just-prs.** How just-prs scores X, Y, the pseudoautosomal regions and the mitochondrial genome (Section 3.2), and a benchmark that includes them (Section 4.2).

<!-- @rev A3f rounds=3 by=claude:2026-10-15,validator:2026-10-15,codex:2026-10-19 -->
On the sex chromosomes and the mitochondrial genome, both engines count copies of the effect allele. just-prs infers the sample's karyotype from the share of heterozygous calls on the non-pseudoautosomal part of X, relative to the autosomes, and from the number of calls on the non-pseudoautosomal part of Y, relative to those on X. For a man it counts a homozygous call there as one copy and treats a heterozygous call as a no-call, since a single X cannot be heterozygous. The pseudoautosomal regions count as two copies in either sex and the mitochondrial genome as one; when the karyotype cannot be inferred, X and Y are scored as written.
<!-- @/rev A3f -->

<!-- @rev A3g rounds=4 by=claude:2026-10-15,validator:2026-10-15,claude:2026-10-19,codex:2026-10-19 -->
The comparison in Section 4.2 covers chromosomes 1 to 22. The just-prs project's own benchmark (just-prs 0.10.4) scored 195 PGS Catalog scores on the same genome with X, Y, the pseudoautosomal regions and the mitochondrial genome included: the 100 above and further scores with rows on those chromosomes. The sample was marked male in PLINK2, and just-prs inferred it as male (XY). Against PLINK2 with its X model 1 (half a copy for a heterozygous call on a man's X), Pearson *r* was 0.99999847 and 114 of the 195 scores agreed to within 10⁻³. The largest difference, 2.95 on a PLINK2 score of 854.9 (PGS001108), comes from heterozygous calls on the non-pseudoautosomal part of X, which just-prs treats as no-calls; removing that share leaves a largest remaining difference of 0.14 across the 195 scores. DuckDB and Polars agreed to within 2.27 × 10⁻¹³. This run is not used for timing. Its per-score results, settings and software commit are available at https://github.com/dna-seq/just-prs/tree/main/just-prs/benchmarks/results/2026-10-13-sexchr.
<!-- @/rev A3g -->

**S10. Stage times and resources of the annotation runs.** Stage times, peak memory and CPU use of the full runs of Section 4.1.

<!-- @rev C100 rounds=3 by=claude:2026-11-20,claude:2026-12-13,claude:2026-12-13 -->
The benchmark used SSD storage and a workstation with 63 GiB RAM; a laptop and rotational disks were not tested. Peak memory of a Just-DNA-Lite run with Ensembl off was 2,054 to 2,270 MB on Anton Kulaga's published call set across warm, full and cold runs and at most 4,525 MB on any genome (a cold run of Livia Zaharia's genome), against at most 4,611 MB for Generation I. Table S10 gives the full runs, and the repository's generated tables (`docs/manuscript/benchmarks/a3/tables.md`) give the warm and cold runs. With Ensembl annotation on, peak memory was 5,568 to 5,750 MB over all four such runs: the two Table 2 runs, a run on the first night and the second day's warm-up.
<!-- @/rev C100 -->

<!-- @rev C23 rounds=6 by=claude:2026-10-11,claude:2026-10-13,claude:2026-10-15,claude:2026-10-19,claude:2026-10-26,claude:2026-10-28 -->
**Table S10.** Stage times and resources of the full annotation runs of Section 4.1 (medians unless stated). The stage times are those of the Dagster job; the wall time in Table 2 also includes about 5 s of Python start-up and module discovery.<!-- @rev B25 rounds=2 by=claude:2026-10-11,claude:2026-10-12 --> Peak RAM is the resident memory summed over the whole process tree (for Generation I, the container's processes), sampled ten times a second; pages shared between processes count once per process, which overstates the total, while a peak shorter than the sampling interval can be missed.<!-- @/rev B25 --> CPU is user plus system time divided by wall time; it was not recorded for Generation I, which ran inside Docker. Generation I has no counterpart of the three Generation II stages, so its stage cells are dashes; S2 gives OakVar's own steps. Warm and cold runs are in the repository's generated tables.

| Genome | Run | *n* (runs) | Normalize (s) | Annotate (s) | Report (s) | Peak RAM, median (MB) | Peak RAM, max (MB) | CPU (%) |
|---|---|---|---|---|---|---|---|---|
| Anton Kulaga, published call set | Generation II, full | 10 | 15.7 | 10.2 | 1.9 | 2,235 | 2,270 | 375 |
| Anton Kulaga, published call set | Generation I | 3 | — | — | — | 4,610 | 4,611 | — |
| Livia Zaharia | Generation II, full | 10 | 43.4 | 14.6 | 1.8 | 4,436 | 4,514 | 335 |
| Livia Zaharia | Generation I | 3 | — | — | — | 4,529 | 4,529 | — |
| Community reference | Generation II, full | 5 | 20.9 | 10.6 | 1.8 | 2,893 | 2,925 | 363 |
<!-- @/rev C23 -->

<!-- @rev V27 rounds=3 by=claude:2026-10-19,claude:2026-10-27,claude:2026-12-22 -->
**S11. Use of AI tools.** Claude Code (Anthropic; mostly the Claude Opus 5.5 model) was the main AI assistant. Codex (OpenAI; mostly GPT-6.1 Sol) was used from time to time as a second model to check Claude Code's output. The authors wrote harnesses that run these checks to catch potential mistakes. Claude Code drafted and rewrote passages throughout the manuscript, the Results and Discussion included, and checked the text against the code, the benchmark tables and the cited sources. Claude Code also wrote and edited source code of Just-DNA-Lite, which the co-author lines of the repository's commits record. In the research itself, AI agents running the curation skills of the just-prs plugin for Claude Code annotated what a higher score means for the curated scores of Section 3.2, which await expert review. The authors reviewed the output, and every number in the benchmark tables is generated by a script from the recorded runs in the repository (`docs/manuscript/benchmarks/a3/`).
<!-- @/rev V27 -->


<!-- @rev T1 rounds=7 by=codex:2026-10-19,claude:2026-10-26,claude:2026-10-27,claude:2026-10-27,claude:2026-12-02,claude:2026-12-16,claude:2026-12-22 -->
**S12. Reference-genotype restoration in annotation.** The current annotation engine distinguishes called genotypes from inferred homozygous-reference genotypes. For variant-only call sets classified as whole-genome, it can restore a module's authored reference-genotype rows at sites the caller did not emit. Classification requires at least one million sites and at least 75% of the span between the first and last calls on each chromosome, summed across chromosomes, to lie within the configured flank of a call; a restored site must be within 10 kb of a called variant by default. Ambiguously placed module variants are excluded, and so is any row that labels the reference genotype itself pathogenic or likely pathogenic: ClinVar does not assert that, so such a row is a misspelled insertion or deletion, and inferring it would report a false finding. Where the Genome in a Bottle low-mappability and segmental-duplication mask is available, sites inside it are excluded; otherwise, rows explicitly requiring callability evidence are withheld. Reports label restored rows as inferred, show their number on its own and fold them under each variant table; the count of matched variants includes them, while the positive and negative counts and the summed weight count called rows only. A position where the quality filter dropped a record is not restored, since a rejected call is not evidence of the reference genotype, and nothing is restored in a file that marks absent positions as not called (a gVCF) or in a sample lifted from GRCh37. Nearby calls do not establish per-base callability. This annotation procedure is distinct from the optional PRS restoration described in Section 3.2.
<!-- @/rev T1 -->

<!-- @rev T2 rounds=9 by=codex:2026-10-19,claude:2026-10-27,claude:2026-10-27,claude:2026-10-28,claude:2026-12-13,claude:2026-12-13,claude:2026-12-23,claude:2026-12-25,claude:2026-12-30 -->
**S13. A worked report row of the Longevity genetics module.** This example was extracted on 13 December 2026 from an existing report for Anton Kulaga's public genome, made with Longevity Map 2.1.0. The local input's SHA-256 matches the public call set recorded in `docs/manuscript/benchmarks/a3/inputs.json` (Zenodo 18370498). The normalized genotype, annotated Parquet row and rendered HTML agree on rs2802292, G/T, at chromosome 6 position 108,587,315 (GRCh38). The annotated row records the genotype as `called` and carries no weight. The report places it in the general-ageing category, marks it tier B, displays the direction as Neutral and the priority as medium, and gives the result label "FOXO3 region, ageing"; its Gene cell is empty. It links six study rows from five PubMed records (PMIDs 30642433, 30729179, 31413261 twice, 31484785 and 32678081), whose recorded samples are of mostly European ancestry. These are the module's stored descriptions of the studies, not independently re-estimated effects. The tier grades the evidence for the locus and does not quantify a change in lifespan.

The stored report states module version 2.1.0, displays the build-digest prefix `cbf93a1efbfe` and reports that the module's files match its manifest. It names the source as this computer, because the run read a local compile of the module; the digest equals the one in the manifest of `just-dna-seq/annotators` on HuggingFace, read on 13 December 2026. Version 2.1.0 reached that source on 12 December 2026 (23:54 UTC), where it replaced version 1; the platform read that source by default until 20 December 2026, and the module registry held version 1 until 16 December 2026. The module's source tables in the repository (`data/modules/longevitymap_v2/`) reproduce the extracted row and its six study rows. The machine-readable extract, including the report checksum, called genotype, conclusion, the section's summary counts and the linked study records, is provided as `supplementary/S13_worked_report_row.json`. The source HTML and Parquet paths in that extract identify local working files; the source genome is public, and the extract carries the fields used in the main-text example. Until 25 December 2026 Figure 1 of the main text showed this row as the report renders it, beside the Module Catalog of that date; that picture and its capture record are in the repository (`docs/manuscript/v0.9/figures/figure-1-catalog-and-report.png`). Until December 2026 this example showed the same variant in a report made with version 1.2.0 of the module, where the G/T genotype had the direction Protective, a weight of 0.475 and five other study records; that extract is in the repository's history and in `docs/manuscript/v0.6/supplementary/`.
<!-- @/rev T2 -->

<!-- @rev T4 rounds=5 by=codex:2026-10-19,claude:2026-12-13,claude:2026-12-22,claude:2026-12-29,claude:2026-12-30 -->
**Provenance of the supplied report examples.** One of the authors supplied an [annotation report for Anton Kulaga](https://drive.google.com/file/d/1GN3_GwlYOBQtXHfHzC75RAYv7eJkeScQ/view) and a [separate PRS summary](https://drive.google.com/file/d/1WhxN5YvCjP3dRDFfo7p-vcYs_gPB1cvq/view). The annotation report reproduces the version 1.2.0 row and its five study records that S13 showed until December 2026, not the version 2.1.0 row above. By that author's account, the PRS summary followed a separate computation of approximately 4,000 polygenic scores with Just-DNA-Seq and selection and summary of the most interesting findings. The selection and summary were partly manual; the scores themselves were computed by the software. This example is separate from the 100-score engine benchmark. The summary alone does not identify every scoring model or the exact software version and settings; those would be needed to reproduce its quantitative summaries. Figure 5 of the main text is a screenshot of a later report (29 December 2026, version 3.1.0) and is not drawn from these fields; a drawing made from them is kept in the repository (`figures/figure-2-worked-annotation.png`). The PRS summary is retained as an example of exploration following computation.

*The versions compared.* Version 2.1.0, as held in the repository, was compared cell by cell with registry version 3.0.1 (`scripts/compare_versions.py` and `docs/VERSION_COMPARISON.csv` in https://github.com/dna-seq/longevity-loci, commit a5543e7). No row was added or removed. The short phenotype label changed in 510 rows and the conclusion text in 115. The effect number was removed from 93 rows, and the protective, risk or neutral reading changed in 16 rows at eight variants. Registry version 3.0.5 differs from 3.0.1 in no cell of the authored tables, and 3.0.3 lies between the two.
<!-- @/rev T4 -->

<!-- @rev C85b rounds=6 by=claude:2026-11-20,claude:2026-12-13,claude:2026-12-13,claude:2026-12-22,claude:2026-12-29,claude:2026-12-29 -->
**S15. Quality labels, ranking and recovered loci of polygenic scores.** The rules behind the quality labels and the ranking of Section 3.2, and the two ways just-prs recovers scoring loci a genome does not list.

Each computed score carries one of four quality labels, set by how much of the score's weight the genome covers, by the score's AUROC reported in the Catalog and by the genome build it was developed on. A score is *Very low* when the genome covers less than 20% of its absolute weight; *High* when it covers at least 50% and that AUROC, taken from its largest European-ancestry evaluation or, without one, its largest evaluation, is at least 0.7; otherwise *Moderate*, except *Low* for a score developed on another genome build whose AUROC is below 0.6 or not reported. For a score developed on another build, 0.05 is subtracted from a reported AUROC before these thresholds are applied, so it needs a reported AUROC of at least 0.75 to be *High* and at least 0.65 to be *Moderate*; one that reports no AUROC is *Low*. The labels are rules applied to the Catalog's published metrics and to coverage; they do not measure how reliable a score is for the genome scored, and a score that covers enough of its weight but reports no AUROC is rated Moderate by default unless it was developed on another build. The trait view ranks models by a numeric quality score from 0 to 100, which is 100 times the product of a discrimination term (from the reported AUROC or C-index, or approximated at a penalty from a reported beta, odds ratio or hazard ratio), a cohort-size factor (the base-10 logarithm of the evaluation's sample size divided by 5.5, at most 1), the share of the score's variants matched, and 0.9 for a score developed on another build.

For variant-only whole-genome VCFs, just-prs can count absent scoring loci as homozygous reference, using a reference-allele dataset. This raises coverage for many scores, assuming those loci were callable; it is off by default in the just-prs library and not applied to gVCF input. The web interface turns it on for a sample that the annotation engine's own measurement classifies as whole-genome (S12), and the user can turn it off for a reading of the scores. There, a file that is not a whole genome is scored on the positions it holds (S18).

For consumer arrays (23andMe, AncestryDNA), precomputed linkage disequilibrium (LD) proxy tables estimate untyped scoring variants from typed ones where suitable tables exist; as of October 2026, the just-prs library reads these files but the platform's web upload does not.
<!-- @/rev C85b -->

<!-- @rev C138 rounds=1 by=claude:2026-11-20 -->
**Table S15.** What the prepared PGS catalogue holds for each score (Section 3.2). It is stored as Parquet and downloaded on first use from the HuggingFace datasets `just-dna-seq/pgs-catalog` and `just-dna-seq/prs-percentiles`.

| Part | What it holds | Where it comes from |
|---|---|---|
| Scoring file | The score's variants, effect alleles and weights | The PGS Catalog's harmonized scoring files |
| Metadata | Genome build (nine labels mapped to three builds or "not reported"); performance metrics parsed into estimates, confidence intervals and standard errors | The PGS Catalog, cleaned |
| Curation (2,282 scores) | What a higher score means; the concept the score belongs to | AI agents reading the source publications, pending expert review |
| Reference distribution | Mean and standard deviation of the score in each of five 1000 Genomes superpopulations | The 3,202 individuals of the 1000 Genomes panel, scored with the model |
| Ancestry model (one for all scores) | The principal-component space and the reference individuals of the classifier (S16) | 1000 Genomes high-coverage panel, folder `data/ancestry` of `just-dna-seq/pgs-catalog` |
<!-- @/rev C138 -->

<!-- @rev C140 rounds=2 by=claude:2026-11-20,claude:2026-12-13 -->
**S16. The ancestry classifier.** How the reference superpopulation of Section 3.2.2 is chosen.

The reference superpopulation is chosen by a k-nearest-neighbour classifier on principal components, built once from the 1000 Genomes high-coverage panel (Byrska-Bishop et al., 2022) and downloaded as a fixed model (HuggingFace dataset `just-dna-seq/pgs-catalog`, folder `data/ancestry`). Its training data are the panel's unrelated individuals, 2,575 after related ones were removed with a KING kinship list (Manichaikul et al., 2010), each labelled with one of five superpopulations (AFR 681, AMR 351, EAS 507, EUR 525, SAS 511), and 53,526 autosomal biallelic SNVs kept after quality control and linkage pruning in PLINK2 (Chang et al., 2015): minor allele frequency at least 0.05, Hardy–Weinberg *P* at least 10⁻⁴, and *r*² below 0.05 within windows of 1,000 variants. A principal component analysis of these genotypes defines the space. A user's genome is projected into it with the online augmentation, decomposition and Procrustes method of FRAPOSA (Zhang et al., 2020), and its superpopulation is the one most frequent among its 20 nearest reference individuals on the first 10 components (a plurality, not necessarily a majority; a tie goes to the superpopulation whose code comes first alphabetically). Sites (the 53,526 positions the model reads) that a variant-only VCF does not list are coded as homozygous reference, and sites whose alleles disagree with the model are coded as missing. When fewer than 20% of the model's sites can be used, the ancestry is reported as unknown and the user chooses the reference. Sites coded as homozygous reference count as used, so for exome or array input, where most model sites are not read, the call rests largely on assumed genotypes.
<!-- @/rev C140 -->

<!-- @rev UI1 rounds=6 by=claude:2026-12-25,claude:2026-12-25,claude:2026-12-27,claude:2026-12-29,claude:2026-12-30,claude:2026-12-30 -->
**S17. Further screenshots of the web interface.** They were taken on 28 December 2026 from the local installation (version 0.3.28) and the cohort of Figure 1; the numbered marks and the legends were added by the capture script, and a capture record beside each figure file gives the software commit and the module versions.

![](figures/figure-s-module-catalog.png){width=100% alt="Screenshot of the Module Catalog with numbered marks. A left panel holds choices for the store, species, reference genome, listing, namespace and order, a search box and a list headed On this machine with 19 modules and their versions. The main area is headed Module Catalog 39 and shows four module cards, Cancer, Cardio, Coronary, and Cholesterol and blood fats, each with its publisher and name, the species and reference genome it is for, a description, the dates of first release and last update, counts of variants, genes and downloads, labels for the latest and the installed version and a Remove button."}

**Figure S2.** The Module Catalog of the web interface, which listed the 39 modules of the public registry on 28 December 2026: (1) filters; (2) the modules installed on this computer, with their versions; (3) a module's publisher, description, release dates and, where the registry states one, licence; (4) its newest version and the version installed here.

![](figures/figure-s-ancestry.png){width=100% alt="Screenshot of the upper part of the Ancestry tab for a cohort of two people, with numbered marks. Two opening lines say what the tab is good for, the continental group that polygenic scores need, and what it is not, a match for commercial ancestry services. Three blocks follow, one per model, each with a short statement of the model's limit and the two people side by side. Nearest European reference group: Eastern European, Ukrainian reference, at 98 percent and a strong placement for one person; Tuscan, Italy, at 69 percent and a weak placement for the other, with the nearest groups listed under each. Continental group: both closest to European, 98 and 97 percent. Nearest reference populations: for both only the broad group, European, with the note that the model cannot say more about this genome."}

![](figures/figure-s-ancestry-mixtures.png){width=100% alt="Screenshot of the lower part of the Ancestry tab for the same two people, with numbered marks. Mixture over gnomAD's groups: a ring chart for each person, European 97 percent and South Asian 2 percent for one, European 91 percent and Middle Eastern 9 percent for the other. Ancient sources of European ancestry: ring charts of early farmers, steppe herders and hunter-gatherers, 40, 44 and 16 percent for one person and 50, 42 and 8 percent for the other, each with a range. Neanderthal share: 1.8 percent, range 1.1 to 2.5, and 2.1 percent, range 1.4 to 2.7, drawn as dots with bars on an axis from 0 to 4 percent with dashed lines for the averages of present-day groups."}

**Figure S3.** The ancestry models on the two public genomes, as the Ancestry tab showed them on 28 December 2026 (version 0.3.28), in two pictures. First picture: (1) what the tab is for and what it is not; (2) the model for European genomes (Section 3.2.2), which names the nearest of 11 European reference groups and says how firm the placement is; (3) the nearest of five continental groups; (4) the model of 68 reference populations, which gives only the broad group here because both genomes lie outside the panel's usual range (Section 4.4). Second picture: (1) shares that resemble gnomAD's genetic-ancestry groups, which are not evidence of that ancestry; (2) rough shares of three ancient source populations (Sections 3.2.2 and 4.4); (3) the Neanderthal share with its range (Sections 3.2.2 and 4.4). The files of the model for European genomes and of the ancient sources were not published on that day; the machine that made the pictures held copies of them.

![](figures/figure-s-ages-england-later.png){width=100% alt="Screenshot of the second half of the group Ages from England in the Ages and risks tab for the same two people: 13 rows from osteoarthritis at the top to Alzheimer's disease at the bottom, each with the number of people per 100,000 and, on an axis from 0 to 90 years, a grey bar with a dot; the dots move from about 61 years for osteoarthritis to about 83 for Alzheimer's disease. Prostate cancer is marked men only and has no count. Two dotted vertical lines mark the two people's ages, 35 and 40. Two columns on the right name each person's strongest variant with its genotype and odds, several genotypes labelled inferred; for diverticular disease both cells say that the studies do not say how the odds change with each copy, and for prostate cancer one cell says that and the other says does not apply: men only."}

![](figures/figure-s-ages-other-sources.png){width=100% alt="Screenshot of the lowest part of the table in the Ages and risks tab for the same two people. Under the heading Ages from Finland, 14 conditions from keratoconus to stroke from a clot in the heart each have two round marks on an axis from 0 to 90 years, W for the middle age of women and M for that of men at the first hospital record; the marks lie between about 35 and 75 years, and the women's mark is to the right of the men's in most rows. Under the heading No age found, four conditions, breaking any bone, eosinophilic oesophagitis, hand eczema and weak grip in later life, have the words no age found on the axis. Two dotted vertical lines mark the two people's ages, 35 and 40. Two columns on the right name each person's strongest variant with its genotype and odds; three rows say that the studies do not say how the odds change with each copy, and two cells say none that raises the odds. A closing line names the two sources."}

**Figure S4.** The rest of the table of the Ages and risks tab shown in Figure 4 of the main text (Section 3.1), from the same report of 29 December 2026, in two pictures. First picture: the other 13 of the 26 conditions for which the English source gives an age, drawn as in Figure 4. Second picture: the 14 conditions for which only Finland's hospital registers give an age, with the median age at the first hospital record for women (W) and for men (M), and the four conditions for which neither source gives one. The tab says that the Finnish ages do not compare with the English ones, since a hospital sees many of these conditions late or never. No marks were added to these pictures; the tab's heading and the parts of the table shown elsewhere were hidden for each.
<!-- @/rev UI1 -->

<!-- @rev EX1 rounds=1 by=claude:2026-12-25 -->
**S18. What the software reads from an exome.** The run behind the exome sentences of Section 5.4. It asks what a user of an exome file is shown, and it found one fault, which was then fixed. It does not measure the accuracy of any result. The full record, with every score and each statement marked as measured or assumed, is `docs/EXOMES.md` in the repository.

*Data.* Nine people of the Genome in a Bottle consortium (Zook et al., 2016), whose data are public: HG001 with her parents NA12891 and NA12892, HG002 with his parents HG003 and HG004, and HG005 with his parents HG006 and HG007. Each has a 100x exome from one capture kit (IDT xGen) on GRCh38, called by two variant callers, DeepVariant 1.0 (Poplin et al., 2018) and the GATK4 HaplotypeCaller (Poplin et al., 2017), which gives 18 files. For comparison, five of the same people (HG001 to HG005) were run as 30x whole genomes called by DeepVariant 1.0. These are full call sets, not the consortium's benchmark truth sets. The runs were made on 24 and 25 December 2026 on a private installation with the 19 default modules as the production registry served them on that day.

*Reading the file.* Table S18a gives what the quality filter of Section 2.1 kept. About half of the records in a DeepVariant file are the caller's own reference calls, which the filter sets aside. Of the calls kept from an exome, 22,636 to 25,049 lie inside the kit's target regions; more than half lie outside them.

**Table S18a.** Records read and kept, as ranges over the files. A record is counted under the first reason that fits, from left to right.

| Files | Records in the file | Kept | Set aside: reference call | Depth under 10 | Quality under 20 |
|---|---|---|---|---|---|
| 9 exomes, DeepVariant | 173,226 to 179,688 | 82,830 to 84,279 | 78,429 to 86,080 | 6,348 to 9,479 | 2,301 to 2,539 |
| 9 exomes, GATK4 | 97,222 to 101,767 | 89,898 to 91,802 | 0 | 7,324 to 10,736 | 0 |
| 5 whole genomes, DeepVariant | 7.76 to 7.89 million | 4.49 to 4.58 million | 2.92 to 3.07 million | 104,217 to 110,959 | 211,449 to 220,830 |

*Absent positions.* In a whole genome, a position the file does not list can be inferred as reference under the conditions of Supplementary S12. For all 18 exome files this inference was off, and their runs hold no inferred row; each whole genome held 2,947 to 3,364. The software turns the inference off because the file is too small to be a whole genome: an exome here has 82,830 to 91,802 called sites, and the rule asks for 1,000,000.

*Annotation modules.* Table S18b gives, for each module with positions, how many of them an exome reads. Two kinds of module behave differently. A module made from association studies has most of its positions outside genes; an exome reads 2% to 8% of them where a whole genome reads 94% to 98%, and the kit never sequenced most of the rest. A module made from ClinVar or from drug-response genes has 83% to 90% of its unread positions inside the kit's targets. Those positions were sequenced and the person very likely carries the reference there, but a file that lists only differences does not say so, and the software does not know the capture kit. The report therefore gives one reason for every such position, that the file gave no result there and that no result cannot be taken to mean the common version. That sentence is true of both kinds; the report cannot tell them apart.

**Table S18b.** Positions of each default module that a run read, as the median over the nine people. "Read" is a position with a row in the report. The two callers gave the same count except for the pathogenic module (2 with DeepVariant, 5 with GATK4; the smaller is shown). The last column is the share of the exome's unread positions that lie inside the kit's target regions. The three ClinVar modules hold no reference-genotype rows, so their counts are of variants found, in a whole genome as well. The drug_response module reports gene results and has no position count; on the three exome files looked at, its result was that the gene could not be assessed or that no listed pair fitted.

| Module | Positions | Read from an exome | Read from a whole genome | Unread in the exome but inside the kit's targets |
|---|---|---|---|---|
| big_five_personality_snps | 1,568 | 25 | 1,531 | 1% |
| bodybuilding | 244 | 19 | 234 | 6% |
| cancer | 57,643 | 0 | 0 | 90% |
| cardio | 52,111 | 0 | 0 | 88% |
| coronary | 342 | 14 | 333 | 5% |
| eyes_ears | 643 | 21 | 628 | 4% |
| gut_liver_teeth | 595 | 25 | 581 | 4% |
| lactose_tolerance | 6 | 0 | 6 | 0% |
| lipidmetabolism | 1,061 | 48 | 1,040 | 7% |
| longevitymap | 171 | 8 | 165 | 10% |
| pathogenic | 271,814 | 2 | 3 | 86% |
| pharmgkb | 154 | 7 | 139 | 83% |
| skin_looks | 349 | 14 | 342 | 6% |
| sleep_rhythm_quirks | 385 | 14 | 366 | 2% |
| statin_response | 9 | 2 | 9 | 85% |
| superhuman | 74 | 4 | 6 | 65% |
| thrombophilia | 222 | 9 | 200 | 36% |
| vo2max | 152 | 9 | 144 | 5% |

*Polygenic scores.* We scored 33 scores on the 18 exome files: ten small ones and the 23 that the default modules list. The exomes held a median of 0.6% to 9% of a score's variants for 32 of the 33 scores, and 20% for one (PGS001091). This is where the run found a fault. The report, the scores asked for by identifier and the cohort's score table read every position the exome did not list as the reference. For 504 of the 594 pairs of a file and a score they showed a percentile that was marked reliable, with 85% to 100% of the score counted as matched. Those percentiles were not the person's. For HG002, one score (PGS002213) read the 45th percentile from the exome and the 22nd from the whole genome, a second (PGS001022) the 91st to 92nd against the 8th, and a third (PGS001119) the 1st against the 81st. Since 25 December 2026 a file that is not a whole genome is scored on the positions it holds and is judged by the rule already used for a genotyping chip: a percentile is shown only when the file holds at least 90% of the score's variants. No exome here held more than 22% of any score, so all 594 pairs now show no percentile, and each says why. The older Python interface scores through another path and was not run on an exome.

*Ancestry.* None of the three models of Section 3.2.2 gave an answer for any of the 18 exome files, and none gave a wrong one: the model of 68 populations read 516 to 571 of its 51,802 sites, and the mixture model 3,089 to 3,457 of its 250,292 markers. Without an ancestry, the report cannot mark whether a study's population includes the reader's, and a score has no reference group. On the five whole genomes the answers fit what is known of the families (European for HG001 to HG004, East Asian for HG005), with one limit: the model of 68 populations has no Ashkenazi reference group and placed the HG002 family with the Tuscans, and only the mixture model named them as Ashkenazi.

*Reports and relatedness.* A comparison report for the nine DeepVariant exomes and one for the HG002 trio passed the report checker (`pipelines check-report`; 8,696 and 2,714 checks, none failed), as did HG002's single reports from the exome (1,259 checks) and from the whole genome (27,976). The layout checks, which need a browser, were not run. The relatedness estimates for the same nine people are in Section 2.3.

*What stays open.* A report on one person does not say that its file is an exome. For a ClinVar module the report cannot say that a sequenced position is very likely reference; that would need the capture regions or a file that records reference blocks (a gVCF), and the software reads neither. Exomes from another capture kit, an exome at low depth and a gene panel were not tried, and four of the nine people had no whole genome in the comparison.
<!-- @/rev EX1 -->

**S19. The further ancestry models and their tests.** The models that the Ancestry tab and the report show beside the reference superpopulation (Section 3.2.2), and the tests whose headline results Section 4.4 reports. None of these models chooses the reference population of a score.

*The models.*

<!-- @rev AN1 rounds=5 by=claude:2026-12-25,claude:2026-12-25,claude:2026-12-25,claude:2026-12-27,claude:2026-12-30 -->
**Two further ancestry models.** The superpopulation of Section 3.2.2 has five groups and nothing between them. Two further models, shown beside it in the interface's Ancestry tab (Supplementary Figure S3) and in the report, give a finer answer; neither chooses the reference population of a score. The first places the genome among 3,330 people of the harmonized Human Genome Diversity Project and 1000 Genomes resource (Koenig et al., 2024), at the panel's 51,802 sites and on its first 30 principal components, and gives a probability for each of 68 reference populations from a distance-weighted vote of the 20 nearest reference individuals. Sites the file does not show are left out of the placement, never set to the panel's average, and no placement is made when fewer than 40% of the sites are read. The model can only name populations that are in the panel, so a person from a population the panel lacks is given the nearest ones; a genome that lies further from every population's centre than 95% of the panel's own held-out people is marked as not close to any population in the panel. The second fits the genome as a mixture of eight genetic-ancestry groups of the Genome Aggregation Database, gnomAD v4.1 (https://gnomad.broadinstitute.org), from the allele frequencies gnomAD publishes for each group at 250,292 markers, with the frequencies held fixed in the likelihood model of ADMIXTURE (Alexander et al., 2009). A share is reported as "like gnomAD's group", never as evidence of that ancestry: a person from a population gnomAD does not sample is fitted as a mixture of the nearest groups. The tests below give what was measured for each model and what was not. The two model files (9.5 MB together) are published since 24 December 2026 (https://huggingface.co/datasets/just-dna-seq/ancestry-models), and the file of the Neanderthal estimate below (1.1 MB) since 27 December. The software downloads a missing file the first time its model is run, from a fixed revision of that repository, and keeps it only when its size and SHA-256 checksum are the ones the software records; without a network the model gives no result for that run and says why.
<!-- @/rev AN1 -->

<!-- @rev EU1 rounds=2 by=claude:2026-12-27,claude:2026-12-30 -->
**A model for European genomes.** The 68 populations of the first model hold no eastern European group, so a person from eastern Europe is given the nearest populations of the panel (tests below). A third model is for a genome whose superpopulation is European, and where its file is installed it is the population model shown first for such a genome. It compares the genome with 11 European reference groups at 185,292 positions chosen to be nearly independent of one another. Ten groups come from 656 unrelated Europeans of the Human Genome Diversity Project and 1000 Genomes resource (Koenig et al., 2024). The eleventh, named Eastern European, was learned from 96 unrelated people of the public Ukrainian genomes (Oleksyk et al., 2021). For each group the model computes how likely the genome's genotypes are under that group's allele frequencies, with a small group's frequencies pulled toward the average of all groups. The log-likelihoods are added over the positions read, divided by one constant fitted on held-out people, and turned into a probability for each group. The constant is needed because people of one group are not independent draws from one set of frequencies; without it every answer reads as certain. The model names the single nearest group and never a mixture, and a probability says how sure the model is among its 11 groups, not what share of the genome comes from where. Every result is shown with a sentence that says who else gets the same answer: among the people tested, those with roots in Belarus, Lithuania, Czechia and Croatia and nearly all Russians were placed in the Eastern European group, and Greeks, Albanians and Moldavians in the Tuscan one (tests below). The model answers only when five conditions hold. The superpopulation is European with a confidence of at least 0.8. The mixture model above gives at most 13% to gnomAD's African, Admixed American, East Asian and South Asian groups together and at most 30% to its Middle Eastern group. The file is a whole genome on GRCh38 whose unlisted positions can be read as the reference genotype under the rules of Section 2.1. The list of regions that the Genome in a Bottle consortium marks as hard to map or duplicated could be loaded, since the model leaves out the positions inside them. At least 75% of the model's positions are read. Otherwise the model gives no answer and names the condition that failed. The second condition is there because the superpopulation classifier has no Middle Eastern group and reads a genome from the Levant as European. On 27 December 2026 the model's file (3.5 MB) was not yet published, so on a new installation the model of 68 populations is still the one shown first.
<!-- @/rev EU1 -->

<!-- @rev AM1 rounds=2 by=claude:2026-12-28,claude:2026-12-30 -->
**Three ancient sources of European ancestry.** One more model, also for a European genome, fits the genome as a mixture of three groups of ancient people whose DNA has been read: 84 Western hunter-gatherers (8885 to 4762 BCE), 230 early farmers of north-western Anatolia, central Europe and the Balkans (6366 to 4922 BCE) and 52 Steppe herders of the Yamnaya, Afanasievo and Poltavka cultures (3155 to 2350 BCE). These are the three sources with which Haak et al. (2015) described present-day Europeans. The people come from the Allen Ancient DNA Resource, version 62.0 (Mallick et al., 2024), with their positions moved to GRCh38. The reference file holds each group's allele counts at 166,087 sites where the two alleles are a transversion, a kind of change that the chemical damage of ancient DNA does not imitate. A group's allele frequency at a site rests on a few dozen alleles, a median of 33 for the Steppe group. A fit that takes such frequencies as exact gives the thinnest group too little: a person wholly of the Steppe group came back as 72 to 81% Steppe. The shares are therefore a least-squares fit from which each group's sampling variance is subtracted, the correction that f-statistics make (Patterson et al., 2012), and each share has an interval from a bootstrap over 5 Mb stretches of the genome. The model gives shares only when four conditions hold. The mixture model above reads the genome as European, by the limits the model for European genomes uses. The file's unlisted positions can be read as the reference genotype under the rules of Section 2.1. At least 50,000 sites are read. The genome lies no further than a fixed distance from the best mixture of the three groups. Otherwise it gives no shares and says which condition failed; for the last one it says that the misfit can mean ancestry from outside Europe, parents who are related, or a file with many missed positions, and that the model cannot tell which. When one group's share is at zero the shares are shown with a warning that this usually means ancestry the model has no source for. Every result carries one sentence in sight: the shares describe populations of 5,000 to 9,000 years ago and not recent family, other published methods give shares 5 to 10 points away, and the interval covers only this method's own error of about 3 points (tests below). On 28 December 2026 the model's file (1.4 MB) was not published, and the publications that produced the 366 ancient genomes, which the resource asks its users to cite, had not been compiled for it, so an installation has this model only after building the file from the resource.
<!-- @/rev AM1 -->

<!-- @rev NS1 rounds=3 by=claude:2026-12-27,claude:2026-12-27,claude:2026-12-30 -->
**The Neanderthal share.** A further answer is one number with its error: how much of the genome comes from Neanderthals. It is an f4 ratio (Patterson et al., 2012) with two Neanderthal genomes, as Prüfer et al. (2017) used it. At sites where the Altai Neanderthal (Prüfer et al., 2014) differs from the chimpanzee, the method measures how much more often the sample carries the Neanderthal's allele than a group of African reference people does, and divides that by the same quantity for a second Neanderthal, Vindija 33.19 (Prüfer et al., 2017). The reference file holds 185,779 autosomal sites and the allele counts of 125 Yoruba people, taken from the Allen Ancient DNA Resource, version 62.0 (Mallick et al., 2024), and moved to GRCh38. The error is a jackknife over 5 Mb stretches of the genome. A site the file does not list is read as the reference genotype under the rules of Section 2.1; where those rules do not hold (an exome, a chip file, a gVCF, a file lifted from GRCh37), or when fewer than 90,000 sites are read, no number is given. The interface and the report show each person's number with its range on one scale, beside the averages measured in present-day groups, and say with it that one person's error is larger than the real differences between people of one group. The number depends on the choice of sites, so it can be compared only with numbers from this method (tests below), and it says nothing about which genes came from Neanderthals or about health.
<!-- @/rev NS1 -->

*What was measured.* The measurements are committed with the scripts that made them (`docs/ANCESTRY.md` and `docs/ancestry/` in the repository; `scripts/ancestry/`).

<!-- @rev AN2 rounds=2 by=claude:2026-12-25,claude:2026-12-30 -->
The model of 68 populations was tested on its own panel, held out by person. The 3,329 people who could be scored were split into five folds, with relatives to the second degree kept in one fold; each fold's principal components were computed from the training people alone, and each held-out person was projected from their own genotypes. The leading population was the person's own for 86.8% of them, their own population was among the first three for 99.0%, and the broad group was right for 99.4%. These people were sequenced and called together with the panel, so the figures are an upper bound for a file from another laboratory, which was not measured. Both public genomes show the model's limit: neither a Ukrainian nor a Romanian population is in the panel, the model names north-western European and Tuscan populations for them with probabilities near 0.9, and it marks both as not close to any population in the panel. The mixture model was tested only on simulated people who are exact mixtures of the gnomAD groups; its accuracy on real people of known ancestry was not measured.
<!-- @/rev AN2 -->

<!-- @rev EU2 rounds=6 by=claude:2026-12-27,claude:2026-12-27,claude:2026-12-29,claude:2026-12-30,claude:2027-01-02,claude:2027-01-02 -->
The model for European genomes was tested on its 752 reference people in five folds by person, with the allele frequencies, the average they are pulled toward and the scaling constant taken from the training folds alone. The leading group was the person's own for 91.8% (690 of 752). Eight groups were named almost without error (683 of their 685 people). Three were not: none of the 27 French and 4 of the 15 Orcadian people were named correctly, most of them being placed in the north-western European group, and 22 of the 25 Russian reference people, a sample from northern Russia, were placed in the Eastern European group. A leading probability of 0.9 or more was right for 97% of the people who received one (535 of 550), one from 0.7 to 0.9 for 89% (134 of 151), and one under 0.7 for 41% (21 of 51); the interface calls these strong, fair and weak. One Ukrainian genome that was processed alone, as a user's file is, and left out of the reference received Eastern European at 0.93 on each of two sequencing platforms. The positions and the strength of the pull toward the average were chosen on the same people, so these figures are slightly flattering.

The Eastern European group is wider than its reference. Of 451 present-day people of the Allen Ancient DNA Resource, version 62.0 (Mallick et al., 2024), who were genotyped on the Human Origins array and are in no reference group, read at the 75,898 positions the array shares with the model, all 21 Ukrainians of another collection, all 10 Belarusians, 10 Lithuanians, 10 Czechs and 10 Croatians and 49 of 51 Russians were placed in it, as were 11 of 20 Hungarians and 3 of 10 Romanians. None of 745 western, southern and Finnish Europeans was placed in it: 219 of these array-genotyped people and 526 held-out people of the model's own reference groups. The resource lists these people under seven publications, and which person comes from which was not tabulated, so the resource is cited for all of them. A further 170 people of 20 groups from the Estonian Biocentre's public files (Yunusbayev et al., 2015; Kushniarevich et al., 2015), read at 16 to 25% of the model's positions, gave the same picture: all 33 Russians of seven regions, three of them on the Ukrainian border, were placed in the Eastern European group, and so were 7 of 13 Germans. At so few positions no probability exceeded one half, and what a German whole genome receives was not measured; Austrian whole genomes are reported below. Across both sets, all 36 Greeks, 25 northern Italians, 6 Albanians and 10 Moldavians were placed in the Tuscan group, so south-eastern Europe has no group of its own.

Whole genomes from Central Europe were measured on 2 January 2027 (`docs/ANCESTRY.md` in the repository): the 23 public genomes of Genom Austria and, beside them, 11 genomes of the Personal Genome Project UK, all read from new alignments to GRCh38 at about 176,000 of the model's positions. The Austrian project says no more of its participants' families than that they are European, so Austrian is the project's label. The superpopulation was European for all 23. The model for European genomes placed 17 of them in the north-western European group, 4 in the Eastern European group and 2 in the Tuscan group, and its answer was worded strong for 4, fair for 10 and weak for 9. Six of the 23 received a probability between 0.24 and 0.65 for the Eastern European group. Of the 11 British genomes the condition on non-European shares refused 3; of the other 8, 7 were placed in the north-western European group and 1 in the Tuscan group, all 8 with a strong answer. The model has no Central European group, and for most of these Austrian genomes it says so through a fair or weak answer. One answer was strong and wrong in kind: an Austrian genome placed in the Tuscan group at 0.95 is read by the mixture model as 89% like gnomAD's Ashkenazi Jewish group. The model for European genomes has no such group, and its conditions do not look at that share. Read again at the quality threshold of 15, every placement was the same. A trial taught the model a Central European group on three quarters of the Austrian genomes and placed none of the held-out Austrians in it (0 of 22 over four folds), and none of the 11 British. The 16 or 17 people of such a group are too few beside reference groups of 100 to 200. No Central European group was added, and nothing in the models was changed from these people.

The model for European genomes answers only when the mixture model keeps the shares of gnomAD's non-European groups under the bounds given above, the second of its five conditions. This condition was measured on 824 whole genomes of the panel, 200 simulated children and grandchildren and the same 170 array people, with genotypes known at every position read. It refused all 131 Druze, Palestinian and Bedouin people, for whom the model would otherwise have named a European group, most often Tuscan, at 0.93 or more, and every simulated child of a European and a Han Chinese or Yoruba parent. It kept 651 of the panel's 667 unrelated Europeans and all 60 simulated children of two European groups. Its cost falls on the edges of Europe: it refused all 15 of the model's own Adygei reference people, one of 107 Spanish ones, all 16 Komi and 3 of 7 Greeks from Macedonia. It is also incomplete: all 20 simulated grandchildren with one Druze grandparent passed and were named north-western European at 0.92 to 0.99. A child of two European groups is given one of them, often with a high probability. Real people of mixed parentage were not measured, and none of these people was read from a variant-only file as a user's genome is. The two public genomes, read from their VCF files, received Eastern European at 0.98 (A.K., Ukrainian) and Tuscan at 0.69, a weak placement, with Eastern European at 0.12 (L.Z., Romanian).
<!-- @/rev EU2 -->

<!-- @rev AM2 rounds=3 by=claude:2026-12-28,claude:2026-12-29,claude:2026-12-30 -->
The model of three ancient sources was measured in four ways. On 70 simulated people who are exact mixtures of the three groups, with the groups' real numbers of alleles, no share was off by more than 1.8 points. Each of the 366 ancient people, taken out of the counts of their own group, came back as that group at 98% on average for the Steppe herders, 99% for the farmers and 95% for the hunter-gatherers. The hunter-gatherer group is not one population: 19 of its 84 people came back under 90%, and those of the Iron Gates on the Danube were given 7.5% Steppe. Third, present-day people of 21 European populations of the same resource, up to 25 per population, were compared with the shares of Haak et al. (2015), with the published values measured from the bars of that paper's Figure 3. The order of the populations agreed for the farmer and Steppe shares (rank correlation 0.98 and 0.88) and less for the hunter-gatherer share (0.70). The values differed by 7.5, 5.3 and 6.6 points on average and by up to 20 points for a single population: southern Europeans receive more Steppe and Baltic populations less hunter-gatherer than published. Why the scale differs was not established; the published method is built to ignore the drift since the mixture, and this one is not. Russians, Finns and Mordovians receive three shares although the published work says three sources do not describe them, and the model does not mark them. Fourth, the distance limit was set just above the largest distance among 254 present-day Europeans read from whole genomes, so those people are not a held-out test of it. All 563 people tried from outside West Eurasia were beyond it. People of mixed ancestry were not: all 25 Puerto Ricans passed it, and so did simulated children of a European and a parent from another continent, which is why the first condition was added. Measured on 912 present-day people and on simulated families, that condition kept all 254 Europeans and all 120 children of two European groups and refused all 126 children of a European and an African, East Asian, South Asian, Siberian, Oceanian or Indigenous American parent, but 14 of 18 grandchildren with one Bedouin, Druze or Adygei grandparent passed. These people's genotypes were known at every site. A user's file lists only its variants, and when 3% of the sites a person carries a variant at were read as reference, a European moved to the edge of the limit; how often that happens on real files was not measured. The two public genomes, read from their VCF files, received 16% hunter-gatherer, 40% farmer and 44% Steppe (A.K., Ukrainian) and 8%, 50% and 42% (L.Z., Romanian). Each lies within the spread of the array-genotyped people of the same country in the resource (13 Ukrainians: 17%, 38% and 46% on average; 10 Romanians: 9%, 51% and 40%).
<!-- @/rev AM2 -->

<!-- @rev NS2 rounds=2 by=claude:2026-12-27,claude:2026-12-30 -->
The Neanderthal share was measured on 3,816 present-day people of the Allen Ancient DNA Resource whose whole genomes are in it. The averages follow the published order: 1.77% for 497 Europeans, 1.91% for 498 East Asians, 1.62% for 483 South Asians and 0.09% for 298 West Africans. One person's error is about 0.33 percentage points for a European, and the spread between Europeans is 0.25 points, so two people of one group cannot be told apart by this number. Genomes whose answer is known came out as expected: two Neanderthals that are not in the reference file scored 100.0% and 99.7%, and Oase 1, a man who lived about 40,000 years ago and had a recent Neanderthal ancestor, scored 6.0% against a published 6 to 9%. Twenty West African genomes into which stretches of the Vindija genome were put gave 0.1, 2.0, 4.9 and 18.8% for 0, 2, 5 and 20% put in. Three limits were measured as well. Papuans score 2.85%, too high, because they also descend from Denisovans, whom the method does not separate from Neanderthals. On transversions alone, people from outside Africa score 0.7 to 1.4 points higher, which is why the number is comparable only within this method. The African reference people are set to zero and are not quite zero, so every share is slightly low. The two public genomes, read from their VCF files, gave 1.8% (range 1.1 to 2.5%) and 2.1% (1.4 to 2.7%); the two ranges overlap almost wholly.
<!-- @/rev NS2 -->

**S20. Timing of the current code on a cluster node.** The configurations behind the cluster-node paragraph of Section 4.1.

<!-- @rev CT1 rounds=9 by=claude:2026-12-23,claude:2026-12-23,claude:2026-12-25,claude:2026-12-29,claude:2026-12-29,claude:2026-12-29,claude:2026-12-29,claude:2026-12-30,claude:2027-01-02 -->
Version 0.3.26, the current code on 23 December 2026 (commit 13d01a4), was timed on that day on a different machine, a cluster node (Intel Xeon Gold 6248, eight cores given to the job). Its times are not set beside those of Table 2, except once below, to measure how much slower the node is. Each configuration, a code version with a set of modules, annotated Anton Kulaga's published call set three times as a full run and three times as a warm run, with Ensembl annotation off. As defined in Section 4.1, a full run reads the VCF and a warm run reuses the sample's quality-filtered table. With the 19 default modules of Table 1, in their versions of 22 December, a full run took a median of 216.4 s (216.2 to 220.3) and a warm run 127.4 s (127.2 to 127.5), with a peak memory of about 3.2 GB. Three further configurations with ten modules, on the same node, tell apart what changed since October. In them the current code is commit f162472. Release 0.3.25 with the ten October module versions took 69.1 s for a full run and 40.1 s warm. On the same call set the workstation had taken 33.2 s and 16.3 s (Table 2), so the node is about twice as slow. The current code with the same October versions took 106.7 s and 56.1 s, about one and a half times the old release. The current code with the same ten modules in their versions of 22 December, several of which grew in their rebuild (Section 3.3), took 130.7 s and 77.2 s, a further 1.2 to 1.4 times. Peak memory rose from about 2.1 GB for release 0.3.25 to 3.0 GB for the current code on the same modules. We did not examine which change in the code accounts for the added time. Every run and its script are in the repository (`docs/manuscript/benchmarks/2026-12-23/`).
<!-- @/rev CT1 -->

**S21. A file with one person's calls from two variant callers.** The rule behind step 1 of Section 2.1.

<!-- @rev TC1 rounds=1 by=claude:2026-12-30 -->
A file that holds one person's calls from two variant callers, as some genomes of the Harvard Personal Genome Project do (Section 4.6), is read as one set of calls. Where the two callers agree the record is kept once; a position on which they disagree, 7% of the shared positions in the five such files we read, is set aside and is neither read nor inferred to be the reference genotype. Two genotype columns are taken as one person's only when they agree at 85% or more of at least 1,000 shared positions: one person's two callers agreed at 92 to 93%, and two different people merged in the same way, a son and his father and two unrelated spouses, at 72% and 63%.
<!-- @/rev TC1 -->

**S22. The life of an annotation module.** The path that panel a of Figure 2 shows, with the files of each step named (Section 2.2).

<!-- @rev C133 rounds=2 by=claude:2026-11-20,claude:2026-12-30 -->
![](figures/figure-module-lifecycle.png){width=100% alt="Diagram of a module's life. An author writes module_spec.yaml, variants.csv and studies.csv, optionally drafted with the just-module-creator plugin. just-dna-compiler validates and compiles them into Parquet tables and a manifest. The module is published to just-dna-registry or another source, discovered and installed through the Module Catalog, and read by the annotation engine."}

**Figure S6. The life of an annotation module.** A researcher writes the module as a YAML specification and CSV tables, without code, optionally drafted by an AI assistant with the just-module-creator plugin (Section 3.4 of the main text). just-dna-compiler validates and compiles them into Parquet tables and a manifest that records the module's identity, integrity and version. The module is published to just-dna-registry or to any source listed in `modules.yaml`, and users discover and install it in the Module Catalog with no software update; the annotation engine reads only the compiled tables. Drawn for this paper from the text.
<!-- @/rev C133 -->
