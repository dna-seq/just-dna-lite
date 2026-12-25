# Supplementary Table S4. Module sources

Registry state at 2026-12-25 12:36 UTC, https://module-registry.just-dna.life, namespace `just-dna-seq` (registry 0.43.8, module format 0.13.1). The registry is a live catalogue: modules published or versioned after this time are not described here, and later versions of these modules may differ. Each published version is immutable, so the version and artifact digest below identify exactly the artifact this table was read from.

Every value is read from the module's own published files: `manifest.json` (identity, curator, method, publication time, digest), `sources.parquet` (the source databases, with their release where the build recorded one), `studies.parquet` and the lead table (the PubMed IDs each row cites), `literature.parquet` (the DOI PubMed gives for each PMID) and the build log shipped with the module. First author and year come from PubMed (esummary) and are given for every module except the database-derived ones. For those the curated source is the database release; the papers that database links to are counted here and listed in `S4_module_citations.csv`.

Curator types, read from each manifest's method and authorship: **Expert**, method `expert-curated`, variants chosen by a human expert; **Expert selection, rebuilt by an AI agent**, the same, with an authorship entry stating an AI agent rebuilt the evidence; **AI-generated**, every authorship entry is an AI's; **Authorship not stated**, the manifest names no author; **Database-derived**, the rows were drafted from a database's own records (ClinVar, ClinPGx). A literature module may still name a database such as the GWAS Catalog or CPIC on its annotation layer. Ensembl and ClinVar entries on the *resolution* layer only place an rsID on GRCh38; they are not evidence.

## Summary

| Module | Version | Published | Curator type | Authorship declared | Source database (release) | Lead rows | Study rows | Cited papers |
|---|---|---|---|---|---|---|---|---|
| Big Five Personality SNPs (`big_five_personality_snps`) | 3.2.10 | 2026-12-23 | AI-generated | ai-module-creator (created; ai, agent) | NHGRI-EBI GWAS Catalog `GWAS Catalog 2026-08-05` | 4,704 | 2,294 | 24 |
| Muscle and strength (`bodybuilding`) | 2.0.3 | 2026-12-23 | AI-generated | ai-module-creator (created; ai, agent); claude-opus-5-5 (edited; ai, agent) | EBI/NHGRI GWAS Catalog (release not stated); PGS Catalog (release not stated) | 732 | 249 | 8 |
| Bones, joints and pain (`bones_joints_pain`) | 0.1.0 | 2026-12-24 | Authorship not stated | none stated | none (literature curation) | 2,295 | 1,098 | 13 |
| Cancer (`cancer`) | 2.1.2 | 2026-12-23 | Database-derived (ClinVar) | Olga Borysova (created; human_expert); Alex Karmazin (created; human); Maria Koval (created; human); just-dna-seq (edited; human) | ClinVar `clinvar_2026-11-15` | 145,664 | 142,137 | 9,811 |
| Cardio (`cardio`) | 2.1.2 | 2026-12-23 | Database-derived (ClinVar) | Olga Borysova (created; human_expert); Alex Karmazin (created; human); Maria Koval (created; human); just-dna-seq (edited; human) | ClinVar `clinvar_2026-11-15` | 123,527 | 126,496 | 8,701 |
| Thinking, memory and schooling (`cognitive_intelligence`) | 3.0.1 | 2026-12-24 | AI-generated | ai-module-creator (created; ai, agent) | NHGRI-EBI GWAS Catalog `GWAS Catalog 2026-08-04` | 75 | 46 | 16 |
| Coronary (`coronary`) | 2.4.4 | 2026-12-23 | Expert selection, rebuilt by an AI agent | Olga Borysova (created; human_expert); AI agent (just-module-creator tooling), 2026 evidence rebuild (edited; ai, agent) | none (literature curation) | 1,026 | 427 | 40 |
| Your genes and medicines (`drug_response`) | 0.1.2 | 2026-12-23 | AI-generated | claude-opus-5-5 (created; ai, agent) | CPIC `cpic_snapshot_b0ffd4c6f010`; PharmVar `pharmvar_snapshot_56d4125c2ce4` | 60 | 0 | 0 |
| Eyes and ears (`eyes_ears`) | 0.3.2 | 2026-12-23 | AI-generated | claude-opus-5-5 (created; ai, agent) | none (literature curation) | 1,929 | 1,127 | 8 |
| Gut, liver and teeth (`gut_liver_teeth`) | 0.3.5 | 2026-12-23 | AI-generated | claude-opus-5-5 (created; ai, agent) | none (literature curation) | 1,788 | 656 | 18 |
| Lactose Tolerance & Lactase Persistence (`lactose_tolerance`) | 2.0.3 | 2026-12-23 | AI-generated | ai-module-creator (created; ai, agent); claude-opus-5-5 (edited; ai, agent) | none (literature curation) | 18 | 12 | 6 |
| Lipid Metabolism (`lipidmetabolism`) | 3.0.8 | 2026-12-23 | Expert selection, rebuilt by an AI agent | Olga Borysova (created; human_expert); just-dna-seq rebuild agent (AI-assisted, 2026) (edited; ai, agent); claude-opus-5-5 (edited; ai, agent) | none (literature curation) | 3,183 | 1,181 | 11 |
| Longevity genetics (`longevitymap`) | 3.0.3 | 2026-12-23 | AI-generated | claude-opus-5-5 (created; ai, agent) | none (literature curation) | 513 | 697 | 54 |
| Pathogenic (`pathogenic`) | 2.0.2 | 2026-12-23 | Database-derived (ClinVar) | just-dna-seq (created; human, ai) | ClinVar `clinvar_2026-06-27` | 618,633 | 626,088 | 51,758 |
| Pharmacogenomics (`pharmgkb`) | 1.0.5 | 2026-12-23 | Database-derived (ClinPGx) | just-dna-seq (created; human, ai) | ClinPGx `clinpgx_2025-07-05` | 1,531 | 0 | 0 |
| Skin and looks (`skin_looks`) | 0.4.6 | 2026-12-24 | Authorship not stated | none stated | none (literature curation) | 1,278 | 733 | 11 |
| Sleep, rhythm and quirks (`sleep_rhythm_quirks`) | 1.0.11 | 2026-12-24 | Authorship not stated | none stated | none (literature curation) | 1,155 | 642 | 8 |
| Statin response genetics (`statin_response`) | 0.3.0 | 2026-12-23 | AI-generated | claude-opus-5 (created; ai, agent); claude-opus-5-5 (edited; ai, agent) | CPIC `cpic_snapshot_b0ffd4c6f010` | 27 | 21 | 11 |
| Superhuman (`superhuman`) | 2.4.5 | 2026-12-23 | Expert | none stated | none (literature curation) | 105 | 74 | 29 |
| Thrombophilia (`thrombophilia`) | 3.0.4 | 2026-12-23 | Expert selection, rebuilt by an AI agent | Olga Borysova (created; human, human_expert); ai-agent:module-rebuild-2026 (edited; ai, agent); claude-opus-5-5 (edited; ai, agent) | none (literature curation) | 666 | 238 | 14 |
| VO2 Max (`vo2max`) | 3.0.3 | 2026-12-23 | Expert selection, rebuilt by an AI agent | Olga Borysova (created; human, human_expert); ai-agent (2026 rebuild, just-module-creator) (edited; ai, agent); claude-opus-5-5 (edited; ai, agent) | none (literature curation) | 456 | 166 | 11 |

## Big Five Personality SNPs (`big_five_personality_snps`)

Common DNA variants associated with the five broad personality traits (extraversion, agreeableness, conscientiousness, neuroticism, openness), from the lead variants of Schwaba et al. 2026 (Nature, PMID 42686911), with the earlier module's neuroticism-related variants (worry, loneliness, wellbeing, mood instability) re-read against their own GWAS. Each row shows direction and evidence tier only; no per-variant weights. Every effect is tiny and says nothing useful about one person.

- **Version** 3.2.10, published 2026-12-23 21:19 UTC; artifact `sha256:7ccf7a843041c9f272b3111095864e0c8bc0cca09da8972c71303f6d13841180`.
- **Curator type** AI-generated (manifest curator `just-dna-curation curator seat`, method `lead variants of Schwaba 2026 (PMID 42686911), legacy variants re-read against their own GWAS`; authorship kinds ['agent', 'ai']; annotation layer from NHGRI-EBI GWAS Catalog).
- **Authorship declared** ai-module-creator (created; ai, agent).
- **Built from** no build log in the artifact.
- **Databases by layer** ClinVar (resolution layer, public-domain, release `clinvar_2026-12-08`); Derived from NCBI's ClinVar. If you use or redistribute these data (resolution layer, CC0-1.0, release `clinvar_gkm_2026-11-29`); Ensembl (resolution layer, Apache-2.0, release `ensembl-variation-2026_07_13-vep116.0`); NHGRI-EBI GWAS Catalog (annotation layer, EMBL-EBI terms of use, release `GWAS Catalog 2026-08-05`); PubMed (literature layer, public-domain, release `PubMed`).
- **Curation** Built on the lead variants of Schwaba et al. 2026 (PMID 42686911, its Supplementary Tables 6 to 10) for the five personality traits. Each variant of the earlier module, which came from the GWAS Catalog and covered mostly neuroticism and related mood traits, was re-read against that study or its own genome-wide study. A lead the study marks as replicated is tier A, a new lead tier B, and a variant significant only in its own earlier study tier C. Twelve earlier variants whose study table could not be reached carry no direction (ModuleReadme).
- **Counts** 4,704 `weights` rows, 1,568 variants, 997 genes; 2,294 study rows citing 24 distinct PubMed IDs (24 with a DOI).

| First author | Year | PMID | DOI | Rows citing |
|---|---|---|---|---|
| Kim HN | 2013 | 23903073 | 10.1038/jhg.2013.75 | 1 |
| Okbay A | 2016 | 27089181 | 10.1038/ng.3552 | 1 |
| Smith DJ | 2016 | 27067015 | 10.1038/mp.2016.49 | 1 |
| Lo MT | 2017 | 27918536 | 10.1038/ng.3736 | 5 |
| Ward J | 2017 | 29187730 | 10.1038/s41398-017-0012-7 | 2 |
| Baselmans BML | 2018 | 30279531 | 10.1038/s41598-018-32638-1 | 3 |
| Day FR | 2018 | 29970889 | 10.1038/s41467-018-04930-1 | 4 |
| Luciano M | 2018 | 29255261 | 10.1038/s41588-017-0013-8 | 172 |
| Nagel M | 2018 | 29500382 | 10.1038/s41467-018-03242-8 | 418 |
| Nagel M | 2018 | 29942085 | 10.1038/s41588-018-0151-7 | 302 |
| Turley P | 2018 | 29292387 | 10.1038/s41588-017-0009-4 | 10 |
| Abdellaoui A | 2019 | 31518406 | 10.1093/hmg/ddz219 | 3 |
| Baselmans BML | 2019 | 30643256 | 10.1038/s41588-018-0320-8 | 73 |
| Kichaev G | 2019 | 30595370 | 10.1016/j.ajhg.2018.11.008 | 3 |
| Hill WD | 2020 | 30867560 | 10.1038/s41380-019-0387-3 | 14 |
| Nagel M | 2020 | 31972866 | 10.1111/acps.13155 | 5 |
| Ward J | 2020 | 31168069 | 10.1038/s41380-019-0439-8 | 5 |
| Bralten J | 2021 | 34054130 | 10.1038/s41386-021-01044-z | 2 |
| Kim S | 2022 | 35589828 | 10.1038/s41562-022-01343-5 | 6 |
| Yin B | 2022 | 35898629 | 10.3389/fpsyt.2022.910432 | 1 |
| Hindley G | 2023 | 37365406 | 10.1038/s41562-023-01630-9 | 3 |
| Schoeler T | 2023 | 37106081 | 10.1038/s41562-023-01579-9 | 1 |
| Wendt FR | 2023 | 36244801 | 10.1016/j.biopsych.2022.07.019 | 2 |
| Schwaba T | 2026 | 42686911 | 10.1038/s41586-026-10992-9 | 1257 |

## Muscle and strength (`bodybuilding`)

DNA spots linked to lean mass of the arms and legs, to grip strength and to being a power athlete. Every effect is tiny; training, food, age and sex matter far more. Not a talent test, not a training plan, not a diagnosis.

- **Version** 2.0.3, published 2026-12-23 21:17 UTC; artifact `sha256:2866586b029bde5e244187207b691a14ea6201de95b9dc041f12eb6d27232c62`.
- **Curator type** AI-generated (manifest curator `ai-module-creator`, method `literature-review`; authorship kinds ['agent', 'ai']; annotation layer from EBI/NHGRI GWAS Catalog, PGS Catalog).
- **Authorship declared** ai-module-creator (created; ai, agent); claude-opus-5-5 (edited; ai, agent).
- **Built from** no build log in the artifact.
- **Databases by layer** ClinVar (resolution layer, public-domain, release `clinvar_2026-12-08`); Derived from NCBI's ClinVar. If you use or redistribute these data (resolution layer, CC0-1.0, release `clinvar_gkm_2026-11-29`); Ensembl (resolution layer, Apache-2.0, release `ensembl-variation-2026_07_13-vep116.0`); EBI/NHGRI GWAS Catalog (annotation layer, licence not stated, release not stated); PGS Catalog (annotation layer, CC BY 4.0, release not stated); NCBI/NLM PubMed (literature layer, licence not stated, release not stated).
- **Curation** Created by an AI module creator and re-curated from its sources by an AI agent in December 2026. It holds every variant for lean mass of the arms and legs in Pei et al. 2020 (PMID 33097823) that is genome-wide significant in men and in women alike, has an rsID and is a single-base change; grip-strength variants from Tikkanen et al. 2018 (PMID 29691431) and Schoeler et al. 2025 (PMID 40374629); and three power-athlete variants read from meta-analyses. Insertions, deletions and variants significant in one sex only are left out (ModuleReadme).
- **Counts** 732 `weights` rows, 244 variants, 243 genes; 249 study rows citing 8 distinct PubMed IDs (8 with a DOI).

| First author | Year | PMID | DOI | Rows citing |
|---|---|---|---|---|
| Tikkanen E | 2018 | 29691431 | 10.1038/s41598-018-24735-y | 3 |
| Pei YF | 2020 | 33097823 | 10.1038/s42003-020-01334-0 | 237 |
| Yvert T | 2020 | 32867330 | 10.3390/genes11091012 | 1 |
| El Ouali EM | 2024 | 38609671 | 10.1186/s40798-024-00711-x | 1 |
| Chelly A | 2025 | 40845214 | 10.1519/JSC.0000000000005192 | 1 |
| Schoeler T | 2025 | 40374629 | 10.1038/s41467-025-59383-0 | 3 |
| Su W | 2025 | 41574190 | 10.3389/fphys.2025.1733458 | 2 |
| Fernández-Lorenzo S | 2026 | 42931598 | 10.3390/sports14100461 | 1 |

## Bones, joints and pain (`bones_joints_pain`)

Spots in the DNA tied to painful joints, long-lasting back pain, migraine headaches, a squeezed nerve at the wrist, broken bones at any site and at the forearm and hip, pain in several places at once, a weak grip in later life, how many health problems add up with age, a finger that catches or locks, and fingers that slowly curl into the palm. Each one is read from the largest published study of that condition, and almost every effect is small.

- **Version** 0.1.0, published 2026-12-24 02:07 UTC; artifact `sha256:27a774816b6178d6c88b97a7dc9d7efaa3a9d7bfbbdd113525a7b299a41b05a2`.
- **Curator type** Authorship not stated (manifest curator `ai-module-creator`, method `literature-review`; authorship kinds none).
- **Authorship declared** none stated.
- **Built from** no build log in the artifact.
- **Databases by layer** ClinVar (resolution layer, public-domain, release `clinvar_2026-11-15`); dbSNP (resolution layer, public-domain, release not stated); Ensembl (resolution layer, Apache-2.0, release `ensembl-variation-2026_07_13-vep116.0`).
- **Curation** Not in the default set. For each of eleven conditions (osteoarthritis at any joint, the hip and the knee; long-lasting back pain; migraine; carpal tunnel syndrome; a broken bone at any site, the forearm and the hip; pain at several body sites; a frailty count; a weak grip in later life; trigger finger; Dupuytren's disease), each lead variant that the source study calls independent is one row. Tier A is a lead that replicated in the paper's own replication sample or in a later study with no sample overlap, with the same allele and direction; tier B a lead significant in the source study alone; one row is tier S (an odds ratio of at least 2 with a replication). The effect allele is the one the paper prints. Seventeen insertions and deletions are keyed by position because one rs number names several events there (ModuleReadme).
- **Counts** 2,295 `weights` rows, 765 variants, 661 genes; 1,098 study rows citing 13 distinct PubMed IDs (0 with a DOI).

| First author | Year | PMID | DOI | Rows citing |
|---|---|---|---|---|
| Johnston KJA | 2019 | 31194737 |  | 39 |
| Morris JA | 2019 | 30598549 |  | 28 |
| Atkins JL | 2021 | 34431594 |  | 28 |
| Jones G | 2021 | 33510174 |  | 15 |
| Hautakangas H | 2022 | 35115687 |  | 119 |
| Nethander M | 2022 | 36260985 |  | 5 |
| Patel B | 2022 | 36043126 |  | 7 |
| Skuladottir AT | 2022 | 35332129 |  | 51 |
| Nethander M | 2023 | 37919453 |  | 100 |
| Riesmeijer SA | 2024 | 38172110 |  | 163 |
| Hatzikotoulas K | 2025 | 40205036 |  | 331 |
| Stanaway IB | 2025 | 39934103 |  | 140 |
| Gasperi M | 2026 | 41420111 |  | 72 |

## Cancer (`cancer`)

Pathogenic variants in cancer-predisposition genes (ClinVar gene panel).

- **Version** 2.1.2, published 2026-12-23 21:49 UTC; artifact `sha256:13834caeb42e3c9cfd61eaca79eaeb6106daeb3e7b07f6d62e20fb4c3e9c21e3`.
- **Curator type** Database-derived (ClinVar) (rows drafted from ClinVar; manifest curator `just-dna-seq`, method `clinvar-aggregate`; authorship kinds ['human', 'human_expert']; annotation layer from ClinVar).
- **Authorship declared** Olga Borysova (created; human_expert); Alex Karmazin (created; human); Maria Koval (created; human); just-dna-seq (edited; human).
- **Built from** no build log in the artifact.
- **Databases by layer** ClinVar (annotation layer, public-domain, release `clinvar_2026-11-15`); ClinVar (clin_sig_authority_call layer, public-domain, release `clinvar_2026-12-08`); ClinVar (clinical_assertion layer, public-domain, release `clinvar_2026-11-15`); ClinVar (resolution layer, public-domain, release `clinvar_2026-12-08`); Derived from NCBI's ClinVar. If you use or redistribute these data (resolution layer, CC0-1.0, release `clinvar_gkm_2026-11-29`); dbSNP (resolution layer, public-domain, release `dbsnp_157`); Ensembl (resolution layer, Apache-2.0, release `ensembl-variation-2026_07_13-vep116.0`); PubMind (clin_sig_authority_call layer, CC-BY-NC-ND-4.0, release `pubmind_ca224ebf5ef3`).
- **Counts** 145,664 `weights` rows, 72,832 variants, 288 genes; 142,137 study rows citing 9,811 distinct PubMed IDs (0 with a DOI).

The 9,811 PubMed IDs are the source database's own literature links, transcribed as the release gives them and not checked here; see `S4_module_citations.csv`.

## Cardio (`cardio`)

Pathogenic variants in cardiac-disease genes (ClinVar gene panel).

- **Version** 2.1.2, published 2026-12-23 21:55 UTC; artifact `sha256:e0abe489647f735a9bf35b34c697d9eef20702554ef005a8b746c7484556c8e2`.
- **Curator type** Database-derived (ClinVar) (rows drafted from ClinVar; manifest curator `just-dna-seq`, method `clinvar-aggregate`; authorship kinds ['human', 'human_expert']; annotation layer from ClinVar).
- **Authorship declared** Olga Borysova (created; human_expert); Alex Karmazin (created; human); Maria Koval (created; human); just-dna-seq (edited; human).
- **Built from** no build log in the artifact.
- **Databases by layer** ClinVar (annotation layer, public-domain, release `clinvar_2026-11-15`); ClinVar (clin_sig_authority_call layer, public-domain, release `clinvar_2026-12-08`); ClinVar (clinical_assertion layer, public-domain, release `clinvar_2026-11-15`); ClinVar (resolution layer, public-domain, release `clinvar_2026-12-08`); Derived from NCBI's ClinVar. If you use or redistribute these data (resolution layer, CC0-1.0, release `clinvar_gkm_2026-11-29`); dbSNP (resolution layer, public-domain, release `dbsnp_157`); Ensembl (resolution layer, Apache-2.0, release `ensembl-variation-2026_07_13-vep116.0`); PubMind (clin_sig_authority_call layer, CC-BY-NC-ND-4.0, release `pubmind_ca224ebf5ef3`).
- **Counts** 123,527 `weights` rows, 61,828 variants, 294 genes; 126,496 study rows citing 8,701 distinct PubMed IDs (0 with a DOI).

The 8,701 PubMed IDs are the source database's own literature links, transcribed as the release gives them and not checked here; see `S4_module_citations.csv`.

## Thinking, memory and schooling (`cognitive_intelligence`)

Spots in the DNA tied to scores on tests of thinking and reasoning, to remembering events, and to how long people stayed in education, each read from a large published study of that measure. Every effect is small, and none of them tells a person how well they think. A research preview.

- **Version** 3.0.1, published 2026-12-24 23:51 UTC; artifact `sha256:1d709a9cb138fe04e810661126af487ef62623bb0a5555b242ebef144003c5b9`.
- **Curator type** AI-generated (manifest curator `just-dna-seq`, method `literature-review`; authorship kinds ['agent', 'ai']; annotation layer from NHGRI-EBI GWAS Catalog).
- **Authorship declared** ai-module-creator (created; ai, agent).
- **Built from** no build log in the artifact.
- **Databases by layer** ClinVar (resolution layer, public-domain, release `clinvar_2026-11-29`); Derived from NCBI's ClinVar. If you use or redistribute these data (resolution layer, CC0-1.0, release `clinvar_gkm_2026-11-29`); Ensembl (resolution layer, Apache-2.0, release `ensembl-variation-2026_07_13-vep116.0`); NHGRI-EBI GWAS Catalog (annotation layer, EMBL-EBI terms of use, release `GWAS Catalog 2026-08-04`); PubMed (literature layer, public-domain, release `PubMed 2026-08-04`).
- **Curation** Not in the default set; the README calls it a research preview. A rewrite of the module once published as "Cognitive & Intelligence": seven of its eight earlier single-gene rows were dropped because the cited papers did not measure what the rows claimed, and 24 rows from large genome-wide studies of test scores, of remembering events and of years in education took their place. Tier A is genome-wide significant and repeated in an independent sample (2 rows), tier B genome-wide significant in one scan (22 rows), tier E a pooled candidate-gene finding (1 row) (ModuleReadme).
- **Counts** 75 `weights` rows, 25 variants, 25 genes; 46 study rows citing 16 distinct PubMed IDs (16 with a DOI).

| First author | Year | PMID | DOI | Rows citing |
|---|---|---|---|---|
| Milnik A | 2012 | 23065961 | 10.1002/ajmg.b.32101 | 2 |
| Ramanan VK | 2015 | 25385369 | 10.1038/mp.2014.142 | 2 |
| Davies G | 2018 | 29844566 | 10.1038/s41467-018-04362-x | 2 |
| Lee JJ | 2018 | 30038396 | 10.1038/s41588-018-0147-3 | 5 |
| Savage JE | 2018 | 29942086 | 10.1038/s41588-018-0152-6 | 5 |
| Hill WD | 2019 | 29326435 | 10.1038/s41380-017-0001-5 | 1 |
| Demange PA | 2021 | 33414549 | 10.1038/s41588-020-00754-2 | 1 |
| de la Fuente J | 2021 | 32895543 | 10.1038/s41562-020-00936-2 | 2 |
| Kulminski AM | 2022 | 34743297 | 10.1007/s11357-021-00484-1 | 1 |
| Lahti J | 2022 | 35974141 | 10.1038/s41380-022-01710-8 | 3 |
| Okbay A | 2022 | 35361970 | 10.1038/s41588-022-01016-z | 6 |
| Kang M | 2023 | 37349795 | 10.1186/s13024-023-00633-4 | 1 |
| Soo CC | 2023 | 36973338 | 10.1038/s42003-023-04636-1 | 1 |
| Williams CM | 2023 | 36378351 | 10.1007/s10519-022-10127-6 | 1 |
| Archer DB | 2024 | 37985223 | 10.1002/alz.13508 | 5 |
| Schoeler T | 2025 | 40374629 | 10.1038/s41467-025-59383-0 | 8 |

## Coronary (`coronary`)

Coronary artery disease is the narrowing of the heart's own arteries by fatty plaque, which can cause chest pain (angina) or a heart attack. This module shows DNA spots that went with slightly higher or lower odds of it in large studies; each is an association, not a diagnosis. Blood pressure, cholesterol, smoking, diabetes and family history matter far more.

- **Version** 2.4.4, published 2026-12-23 21:19 UTC; artifact `sha256:52a9fe18ce49a399c15d9c55101c625e06d4bde29cbc912a33dc4bcf8e1a8c3e`.
- **Curator type** Expert selection, rebuilt by an AI agent (manifest curator `just-dna-seq`, method `expert-curated`; authorship kinds ['agent', 'ai', 'human_expert']).
- **Authorship declared** Olga Borysova (created; human_expert); AI agent (just-module-creator tooling), 2026 evidence rebuild (edited; ai, agent).
- **Built from** no build log in the artifact.
- **Databases by layer** ClinVar (resolution layer, public-domain, release `clinvar_2026-12-08`); Derived from NCBI's ClinVar. If you use or redistribute these data (resolution layer, CC0-1.0, release `clinvar_gkm_2026-11-29`); Ensembl (resolution layer, Apache-2.0, release `ensembl-variation-2026_07_13-vep116.0`); gnomAD (frequency layer, CC0-1.0, release not stated).
- **Curation** Began as 27 variants curated by hand in Generation I (Olga Borysova), chosen by p-values from meta-analyses and the number of studies across populations. Rebuilt in 2026 with an AI agent under a stated inclusion rule: every conditionally independent genome-wide significant signal of Aragam et al. 2022 (PMID 36474045), each new locus of Tcheandjieu et al. 2022 (PMID 35915156) lying more than 500 kb from those and from each other, and two rare functional variants (APOB R3527Q, APOC3 R19X). A candidate whose effect allele could not be established was left out. The 27 original variants were kept and most were later re-read against their own studies. The README states that no human has reviewed the new rows (ModuleReadme; Kulaga2024).
- **Counts** 1,026 `weights` rows, 342 variants, 284 genes; 427 study rows citing 40 distinct PubMed IDs (38 with a DOI).

| First author | Year | PMID | DOI | Rows citing |
|---|---|---|---|---|
| Tybjaerg-Hansen A | 1998 | 9603795 | 10.1056/NEJM199805283382203 | 1 |
| Cohen JC | 2006 | 16554528 | 10.1056/NEJMoa054013 | 1 |
| McPherson R | 2007 | 17478681 | 10.1126/science.1142447 | 1 |
| Samani NJ | 2007 | 17634449 | 10.1056/NEJMoa072366 | 7 |
| Wellcome Trust Case Control Consortium | 2007 | 17554300 | 10.1038/nature05911 | 5 |
| Schunkert H | 2008 | 18362232 | 10.1161/CIRCULATIONAHA.107.730614 | 2 |
| Baudhuin LM | 2009 | 19956433 |  | 1 |
| Chasman DI | 2009 | 18775538 | 10.1016/j.atherosclerosis.2008.07.019 | 1 |
| Clarke R | 2009 | 20032323 | 10.1056/NEJMoa0902604 | 2 |
| Muendlein A | 2009 | 19380133 | 10.1016/j.atherosclerosis.2009.02.040 | 1 |
| Samani NJ | 2009 | 19164808 | 10.1161/ATVBAHA.108.181388 | 4 |
| Yan Y | 2009 | 20017983 | 10.1186/1753-6561-3-s7-s118 | 5 |
| Benn M | 2010 | 20579540 | 10.1016/j.jacc.2010.02.044 | 1 |
| Bressler J | 2010 | 19955471 | 10.1093/aje/kwp377 | 2 |
| Linsel-Nitschke P | 2010 | 19660754 | 10.1016/j.atherosclerosis.2009.06.034 | 1 |
| Martinelli N | 2010 | 20810930 | 10.1182/blood-2010-03-277079 | 1 |
| Shen H | 2010 | 21059979 | 10.1001/archinternmed.2010.384 | 1 |
| Franceschini N | 2011 | 22042884 | 10.1161/CIRCGENETICS.111.960096 | 4 |
| Koch W | 2011 | 21264445 | 10.1160/TH10-10-0641 | 1 |
| Saade S | 2011 | 22216278 | 10.1371/journal.pone.0029427 | 1 |
| Schunkert H | 2011 | 21378990 | 10.1038/ng.784 | 19 |
| Angelakopoulou A | 2012 | 21804106 | 10.1093/eurheartj/ehr225 | 2 |
| Arregui M | 2012 | 22207032 | 10.1016/j.gene.2011.12.009 | 1 |
| Deloukas P | 2013 | 23202125 | 10.1038/ng.2480 | 6 |
| Huang Y | 2013 | 23531450 | 10.1016/j.gene.2013.02.047 | 1 |
| Zhang L | 2013 | 23380588 | 10.1016/j.clinbiochem.2013.01.013 | 1 |
| Crosby J | 2014 | 24941081 | 10.1056/NEJMoa1307095 | 1 |
| Santos PC | 2014 | 24776095 | 10.1186/1476-511X-13-74 | 1 |
| Nikpay M | 2015 | 26343387 | 10.1038/ng.3396 | 7 |
| Piryaei M | 2015 | 26629484 |  | 1 |
| Zhong JY | 2015 | 26436499 | 10.4238/2015.October.2.8 | 1 |
| Liu S | 2016 | 27664493 | 10.1016/j.arcmed.2016.07.014 | 1 |
| Chen M | 2017 | 28614256 | 10.1097/MD.0000000000007179 | 1 |
| Xu B | 2018 | 30278588 | 10.1097/MD.0000000000012641 | 1 |
| Karami F | 2019 | 30507093 | 10.22074/cellj.2019.5692 | 1 |
| Rodríguez-Arellano ME | 2020 | 32858814 | 10.3390/medicina56090427 | 1 |
| Song Y | 2021 | 33632238 | 10.1186/s12967-021-02751-3 | 1 |
| Aragam KG | 2022 | 36474045 | 10.1038/s41588-022-01233-6 | 277 |
| Rayat S | 2022 | 35768776 | 10.1186/s12872-022-02695-6 | 1 |
| Tcheandjieu C | 2022 | 35915156 | 10.1038/s41591-022-01891-3 | 59 |

## Your genes and medicines (`drug_response`)

How inherited differences in genes that switch medicines on or clear them change what a named medicine does, read as pairs of gene versions and the CPIC prescribing guideline. First release: clopidogrel and CYP2C19. Each medicine is its own answer; nothing here tells anyone to start, stop or change a medicine.

- **Version** 0.1.2, published 2026-12-23 21:21 UTC; artifact `sha256:b52f298a300ba1ef9d82efcb5edb145a0f3e1a03419d43152d8145de399a2fee`.
- **Curator type** AI-generated (manifest curator `just-dna-seq`, method `clinical-guideline`; authorship kinds ['agent', 'ai']; annotation layer from CPIC, PharmVar).
- **Authorship declared** claude-opus-5-5 (created; ai, agent).
- **Built from** no build log in the artifact.
- **Databases by layer** ClinVar (resolution layer, public-domain, release `clinvar_2026-12-08`); Derived from NCBI's ClinVar. If you use or redistribute these data (resolution layer, CC0-1.0, release `clinvar_gkm_2026-11-29`); CPIC (annotation layer, CC-BY-SA-4.0, release `cpic_snapshot_b0ffd4c6f010`); Ensembl (resolution layer, Apache-2.0, release `ensembl-variation-2026_07_13-vep116.0`); PharmVar (annotation layer, CC-BY-SA-4.0, release `pharmvar_snapshot_56d4125c2ce4`).
- **Curation** One gene and one medicine: five positions of CYP2C19 that tell apart the versions *1, *2, *3, *4 and *17, with the result for each pair taken from the 2022 update of the CPIC guideline for CYP2C19 and clopidogrel (PMID 35034351). The definitions of the gene versions and the tables from pair to result are CPIC's and PharmVar's as published. No finding in the module is this project's own measurement (ModuleReadme).
- **Counts** 60 `diplotypes` rows, 1 genes; 0 study rows citing 0 distinct PubMed IDs (0 with a DOI).

No row of this artifact cites a PubMed ID; its evidence is the database release above.

## Eyes and ears (`eyes_ears`)

DNA spots linked to glaucoma, Fuchs dystrophy, keratoconus and the thickness of the cornea, and to two ear and balance conditions, otosclerosis and vertigo. Two spots have a large effect, the rest small ones. An eye or ear check, not DNA, finds these conditions.

- **Version** 0.3.2, published 2026-12-23 21:23 UTC; artifact `sha256:6d6b395a91f2e176a41bb0a242821a398df222ce234c6a3d9da2f42e07779cf2`.
- **Curator type** AI-generated (manifest curator `just-dna-seq`, method `gwas-lead`; authorship kinds ['agent', 'ai']).
- **Authorship declared** claude-opus-5-5 (created; ai, agent).
- **Built from** no build log in the artifact.
- **Databases by layer** ClinVar (resolution layer, public-domain, release `clinvar_2026-12-08`); Derived from NCBI's ClinVar. If you use or redistribute these data (resolution layer, CC0-1.0, release `clinvar_gkm_2026-11-29`); Ensembl (resolution layer, Apache-2.0, release `ensembl-variation-2026_07_13-vep116.0`).
- **Curation** For each trait, the genome-wide significant lead variants of one source study: open-angle glaucoma (Gharahkhani et al. 2021, PMID 33627673), corneal thickness, keratoconus, Fuchs corneal dystrophy, otosclerosis, vertigo and the cornea's response to an air puff. Sixteen corneal-thickness variants are second signals that the study's conditional analysis found near a lead. A variant confirmed in an independent sample is tier A, any other tier B, and tier S marks a confirmed variant that at least doubles the odds (ModuleReadme).
- **Counts** 1,929 `weights` rows, 643 variants, 459 genes; 1,127 study rows citing 8 distinct PubMed IDs (5 with a DOI).

| First author | Year | PMID | DOI | Rows citing |
|---|---|---|---|---|
| Choquet H | 2020 | 32528159 | 10.1038/s42003-020-1037-7 | 86 |
| Simcoe MJ | 2020 | 32716492 |  | 838 |
| Gharahkhani P | 2021 | 33627673 | 10.1038/s41467-020-20851-4 | 121 |
| Hardcastle AJ | 2021 | 33649486 | 10.1038/s42003-021-01784-0 | 35 |
| Skuladottir AT | 2021 | 34620984 |  | 6 |
| Rämö JT | 2023 | 36653343 |  | 27 |
| Gorman BR | 2024 | 38582945 | 10.1038/s42003-024-06046-3 | 12 |
| Lo Faro V | 2024 | 38382466 | 10.1016/j.xcrm.2024.101430 | 2 |

## Gut, liver and teeth (`gut_liver_teeth`)

Fifteen traits of the gut, gullet, liver and teeth, from haemorrhoids and gallstones to liver fat, bilirubin and tooth decay. Every effect but a few is small, and diet, weight, alcohol and dental care matter far more. A doctor or dentist, not DNA, diagnoses these.

- **Version** 0.3.5, published 2026-12-23 21:24 UTC; artifact `sha256:80fcfacc76cf609c5685215033645f8375318eb6be376f04c848ba5da789e7a0`.
- **Curator type** AI-generated (manifest curator `just-dna-seq`, method `gwas-lead`; authorship kinds ['agent', 'ai']).
- **Authorship declared** claude-opus-5-5 (created; ai, agent).
- **Built from** no build log in the artifact.
- **Databases by layer** ClinVar (resolution layer, public-domain, release `clinvar_2026-12-08`); Derived from NCBI's ClinVar. If you use or redistribute these data (resolution layer, CC0-1.0, release `clinvar_gkm_2026-11-29`); Ensembl (resolution layer, Apache-2.0, release `ensembl-variation-2026_07_13-vep116.0`).
- **Curation** For each of 18 traits of the gut, gullet, liver and teeth, the genome-wide significant lead variants of one source study, from diverticular disease (Wu et al. 2023, PMID 37492107) and gallstones (Fairfield et al. 2022, PMID 34651315) to tooth decay (Shungin et al. 2019, PMID 31235808). A variant confirmed in an independent sample, same allele and direction, is tier A, any other tier B. Three lower-confidence groups are tier C, shown in sections of their own (ModuleReadme).
- **Counts** 1,788 `weights` rows, 595 variants, 508 genes; 656 study rows citing 18 distinct PubMed IDs (18 with a DOI).

| First author | Year | PMID | DOI | Rows citing |
|---|---|---|---|---|
| Johnson AD | 2009 | 19414484 | 10.1093/hmg/ddp202 | 1 |
| Coltell O | 2019 | 30621171 | 10.3390/nu11010090 | 1 |
| Shungin D | 2019 | 31235808 | 10.1038/s41467-019-10630-1 | 84 |
| Wilman HR | 2019 | 31226389 | 10.1016/j.jhep.2019.05.032 | 6 |
| Bonfiglio F | 2021 | 34957435 | 10.1016/j.xgen.2021.100069 | 14 |
| Cordell HJ | 2021 | 34033851 | 10.1016/j.jhep.2021.04.055 | 38 |
| Eijsbouts C | 2021 | 34741163 | 10.1038/s41588-021-00950-8 | 10 |
| Schwantes-An TH | 2021 | 32853455 | 10.1002/hep.31535 | 5 |
| Zheng T | 2021 | 33888516 | 10.1136/gutjnl-2020-323868 | 100 |
| Chang X | 2022 | 34506852 | 10.1016/j.jaci.2021.08.018 | 10 |
| Fadista J | 2022 | 35680855 | 10.1038/s41467-022-30921-4 | 72 |
| Fairfield CJ | 2022 | 34651315 | 10.1002/hep.32199 | 57 |
| Miao Z | 2022 | 35047847 | 10.1016/j.xhgg.2021.100056 | 83 |
| Chen Y | 2023 | 37709864 | 10.1038/s41588-023-01497-6 | 17 |
| Grgic O | 2023 | 36437532 | 10.1177/00220345221132268 | 6 |
| Schröder J | 2023 | 35882562 | 10.1136/gutjnl-2021-326698 | 17 |
| Wu Y | 2023 | 37492107 | 10.1016/j.xgen.2023.100326 | 134 |
| Díaz-Muñoz C | 2026 | 41558814 | 10.1136/gutjnl-2025-337059 | 1 |

## Lactose Tolerance & Lactase Persistence (`lactose_tolerance`)

Whether your DNA keeps the milk-sugar enzyme lactase working in adults, read from the European variant and four African and Arabian ones. Strongly inherited. It predicts the enzyme, not how milk makes you feel. Where your genome file does not list a spot, the result is inferred as the reference version, not read. Not a diagnosis.

- **Version** 2.0.3, published 2026-12-23 21:25 UTC; artifact `sha256:e65c2e727b781f5bb68d485884c74884342c84f5f16c2ce15923efdd7c19836c`.
- **Curator type** AI-generated (manifest curator `ai-module-creator`, method `literature-review`; authorship kinds ['agent', 'ai']).
- **Authorship declared** ai-module-creator (created; ai, agent); claude-opus-5-5 (edited; ai, agent).
- **Built from** no build log in the artifact.
- **Databases by layer** ClinVar (resolution layer, public-domain, release `clinvar_2026-12-08`); Derived from NCBI's ClinVar. If you use or redistribute these data (resolution layer, CC0-1.0, release `clinvar_gkm_2026-11-29`); Ensembl (resolution layer, Apache-2.0, release `ensembl-variation-2026_07_13-vep116.0`).
- **Curation** Six variants of lactase persistence: the European persistence variant rs4988235 and its marker rs182549, and four persistence variants found mainly in East Africa and Arabia, each from the functional and population studies the README names. Every claim rests on a quote of its paper (ModuleReadme).
- **Counts** 18 `weights` rows, 6 variants, 1 genes; 12 study rows citing 6 distinct PubMed IDs (6 with a DOI).

| First author | Year | PMID | DOI | Rows citing |
|---|---|---|---|---|
| Enattah NS | 2002 | 11788828 | 10.1038/ng826 | 2 |
| Olds LC | 2003 | 12915462 | 10.1093/hmg/ddg244 | 1 |
| Imtiaz F | 2007 | 17911653 | 10.1136/jmg.2007.051631 | 1 |
| Tishkoff SA | 2007 | 17159977 | 10.1038/ng1946 | 3 |
| Jones BL | 2013 | 23993196 | 10.1016/j.ajhg.2013.07.008 | 4 |
| Khan SD | 2024 | 39425916 | 10.1080/00365513.2024.2417273 | 1 |

## Lipid Metabolism (`lipidmetabolism`)

Read first: the Lp(a) spots lie close together in one gene and share one signal, so never add their effects up. DNA spots linked to LDL and HDL cholesterol, triglycerides and lipoprotein(a), grouped by trait, with the strong PCSK9, APOC3 and LPA changes, whose figures are for the study's carriers. Most spots move a level only a little. A blood test shows your actual level. Not a diagnosis.

- **Version** 3.0.8, published 2026-12-23 21:29 UTC; artifact `sha256:e8b5e87eb2d0a86a2382682926d624560f8adf51abb5d2e515c8872bbf3fe1ea`.
- **Curator type** Expert selection, rebuilt by an AI agent (manifest curator `just-dna-seq`, method `expert-curated`; authorship kinds ['agent', 'ai', 'human_expert']).
- **Authorship declared** Olga Borysova (created; human_expert); just-dna-seq rebuild agent (AI-assisted, 2026) (edited; ai, agent); claude-opus-5-5 (edited; ai, agent).
- **Built from** no build log in the artifact.
- **Databases by layer** ClinVar (resolution layer, public-domain, release `clinvar_2026-12-08`); Derived from NCBI's ClinVar. If you use or redistribute these data (resolution layer, CC0-1.0, release `clinvar_gkm_2026-11-29`); Ensembl (resolution layer, Apache-2.0, release `ensembl-variation-2026_07_13-vep116.0`); gnomAD (frequency layer, CC0-1.0, release not stated).
- **Curation** Began as a hand-curated Generation I module (Olga Borysova) and was rebuilt in 2026 by AI agents. The main block is the lead variants for LDL cholesterol, triglycerides and HDL cholesterol in Supplementary Table 5 of Graham et al. 2021 (PMID 34887591). Beside it are variants of the LPA gene from Sinnott-Armstrong et al. 2021 (PMID 33462484) and a few rare changes with large effects in PCSK9, APOC3, LPA and CETP. Every row was re-read against its source and rests on a quote of the paper. One variant whose alleles in the study's table did not fit the public record was left out (ModuleReadme; Kulaga2024).
- **Counts** 3,183 `weights` rows, 1,061 variants, 843 genes; 1,181 study rows citing 11 distinct PubMed IDs (11 with a DOI).

| First author | Year | PMID | DOI | Rows citing |
|---|---|---|---|---|
| Cohen JC | 2006 | 16554528 | 10.1056/NEJMoa054013 | 2 |
| Kathiresan S | 2008 | 18193044 | 10.1038/ng.75 | 1 |
| Aulchenko YS | 2009 | 19060911 | 10.1038/ng.269 | 1 |
| Clarke R | 2009 | 20032323 | 10.1056/NEJMoa0902604 | 2 |
| Kathiresan S | 2009 | 19060906 | 10.1038/ng.291 | 5 |
| Crosby J | 2014 | 24941081 | 10.1056/NEJMoa1307095 | 4 |
| Nomura A | 2017 | 28506971 | 10.1161/CIRCRESAHA.117.311145 | 1 |
| Hopewell JC | 2018 | 29020353 | 10.1093/eurheartj/ehx373 | 1 |
| Graham SE | 2021 | 34887591 | 10.1038/s41586-021-04064-3 | 1136 |
| Harshfield EL | 2021 | 34503513 | 10.1186/s12916-021-02087-1 | 2 |
| Sinnott-Armstrong N | 2021 | 33462484 | 10.1038/s41588-020-00757-z | 26 |

## Longevity genetics (`longevitymap`)

Variants linked to lifespan and healthy ageing, each graded by evidence tier: A, well established (genome-wide significant and independently replicated); B, likely (genome-wide significant, replication missing or partial); C, early evidence (suggestive, or replicated only in small studies, or a preprint); D, not supported (a candidate finding with no adequate replication, or contradicted).

- **Version** 3.0.3, published 2026-12-23 21:29 UTC; artifact `sha256:5250e0e8d4bb5a7e52425e801d4490f0c7ec678c49b95bf57c978fa9f25a289c`.
- **Curator type** AI-generated (manifest curator `just-dna-seq`, method `literature-curated, evidence-tiered`; authorship kinds ['agent', 'ai']).
- **Authorship declared** claude-opus-5-5 (created; ai, agent).
- **Built from** no build log in the artifact.
- **Databases by layer** ClinVar (resolution layer, public-domain, release `clinvar_2026-12-08`); Derived from NCBI's ClinVar. If you use or redistribute these data (resolution layer, CC0-1.0, release `clinvar_gkm_2026-11-29`); Ensembl (resolution layer, Apache-2.0, release `ensembl-variation-2026_07_13-vep116.0`).
- **Curation** A re-curation by an AI agent of the Generation I module, which drew on the LongevityMap database. Each variant linked to lifespan or healthy ageing is graded by evidence tier: A, genome-wide significant and independently replicated; B, genome-wide significant with replication missing or partial; C, suggestive, or replicated only in small studies, or a preprint; D, a candidate finding with no adequate replication, or contradicted. The module authors no weights. It ships no README, so the rule by which variants entered is not stated in the artifact (ModuleManifest; Tacutu2017; Kulaga2024).
- **Counts** 513 `weights` rows, 171 variants, 49 genes; 697 study rows citing 54 distinct PubMed IDs (0 with a DOI).

| First author | Year | PMID | DOI | Rows citing |
|---|---|---|---|---|
| Arking DE | 2002 | 11792841 |  | 1 |
| Arking DE | 2005 | 15677572 |  | 1 |
| Invidia L | 2010 | 19421891 |  | 1 |
| Codd V | 2013 | 23535734 |  | 2 |
| Garagnani P | 2013 | 23804578 |  | 1 |
| Deelen J | 2014 | 24688116 |  | 2 |
| Broer L | 2015 | 25199915 |  | 1 |
| Yashin AI | 2015 | 25918517 |  | 2 |
| Pilling LC | 2016 | 27015805 |  | 3 |
| Zeng Y | 2016 | 26912274 |  | 2 |
| Joshi PK | 2017 | 29030599 |  | 5 |
| Pilling LC | 2017 | 29227965 |  | 35 |
| Tanisawa K | 2017 | 27154906 |  | 2 |
| Wright DJ | 2017 | 28346444 |  | 1 |
| Lu AT | 2018 | 29374233 |  | 2 |
| Revelas M | 2018 | 29890178 |  | 1 |
| Yashin AI | 2018 | 30299504 |  | 2 |
| Deelen J | 2019 | 31413261 |  | 153 |
| Thompson DJ | 2019 | 31748747 |  | 1 |
| Timmers PR | 2019 | 30642433 |  | 141 |
| Wright KM | 2019 | 31484785 |  | 49 |
| Zenin A | 2019 | 30729179 |  | 102 |
| Zhu Z | 2019 | 30633899 |  | 1 |
| Li C | 2020 | 32109421 |  | 6 |
| Timmers PRHJ | 2020 | 32678081 |  | 12 |
| Atkins JL | 2021 | 34431594 |  | 2 |
| Codd V | 2021 | 34611362 |  | 6 |
| Gurinovich A | 2021 | 33948810 |  | 8 |
| Liu X | 2021 | 33657282 |  | 3 |
| McCartney DL | 2021 | 34187551 |  | 4 |
| Torres GG | 2021 | 33491046 |  | 2 |
| Amin HA | 2022 | 34893828 |  | 1 |
| Bae H | 2022 | 36613555 |  | 1 |
| Chang X | 2022 | 35927272 |  | 2 |
| Lin WY | 2022 | 34962275 |  | 1 |
| Timmers PRHJ | 2022 | 37118362 |  | 7 |
| Akiyama M | 2023 | 36737517 |  | 1 |
| Gupta R | 2023 | 37587338 |  | 3 |
| Rosoff DB | 2023 | 37550455 |  | 25 |
| Zaidi AA | 2023 | 37255673 |  | 2 |
| Koller A | 2024 | 38267512 |  | 2 |
| Foote IF | 2025 | 40759756 |  | 6 |
| Gurinovich A | 2025 | 39751714 |  | 2 |
| Jawinski P | 2025 | 41044200 |  | 2 |
| Kolbe D | 2025 | 40232348 |  | 19 |
| Mendoza-Mejía N | 2025 | 41116190 |  | 3 |
| Park J | 2025 | 40021682 |  | 23 |
| Putter PC | 2025 | 41427385 |  | 1 |
| Beccacece L | 2026 | 42176242 |  | 4 |
| Hoque R | 2026 | 41964836 |  | 1 |
| Hsieh MS | 2026 | 41949656 |  | 34 |
| Rahmouni M | 2026 | 41135092 |  | 1 |
| Wissel S | 2026 | 40674461 |  | 1 |
|  |  | NONE |  | 1 |

## Pathogenic (`pathogenic`)

Genome-wide ClinVar pathogenic / likely-pathogenic variant flag.

- **Version** 2.0.2, published 2026-12-23 22:12 UTC; artifact `sha256:c7b4fa0052b3a21604ad1ab0786cfc70d08f140857d7badc556bf71c855e029d`.
- **Curator type** Database-derived (ClinVar) (rows drafted from ClinVar; manifest curator `just-dna-seq`, method `clinvar-aggregate`; authorship kinds ['ai', 'human']; annotation layer from ClinVar).
- **Authorship declared** just-dna-seq (created; human, ai).
- **Built from** no build log in the artifact.
- **Databases by layer** ClinVar (annotation layer, public-domain, release `clinvar_2026-06-27`); ClinVar (clin_sig_authority_call layer, public-domain, release `clinvar_2026-12-08`); ClinVar (resolution layer, public-domain, release `clinvar_2026-12-08`); Derived from NCBI's ClinVar. If you use or redistribute these data (resolution layer, CC0-1.0, release `clinvar_gkm_2026-11-29`); dbSNP (resolution layer, public-domain, release `dbsnp_157`); Ensembl (resolution layer, Apache-2.0, release `ensembl-variation-2026_07_13-vep116.0`); PubMind (clin_sig_authority_call layer, CC-BY-NC-ND-4.0, release `pubmind_ca224ebf5ef3`).
- **Counts** 618,633 `weights` rows, 308,990 variants, 4,793 genes; 626,088 study rows citing 51,758 distinct PubMed IDs (0 with a DOI).

The 51,758 PubMed IDs are the source database's own literature links, transcribed as the release gives them and not checked here; see `S4_module_citations.csv`.

## Pharmacogenomics (`pharmgkb`)

Drug response by genotype, from the ClinPGx (PharmGKB) clinical annotations at evidence levels 1A/1B/2A/2B.

- **Version** 1.0.5, published 2026-12-23 21:45 UTC; artifact `sha256:6260ea6d82995c2c3942b0fbb08af13aba7f239f042922e1305e826d4973a5ab`.
- **Curator type** Database-derived (ClinPGx) (rows drafted from ClinPGx; manifest curator `ai-module-creator`, method `literature-review`; authorship kinds ['ai', 'human']; annotation layer from ClinPGx).
- **Authorship declared** just-dna-seq (created; human, ai).
- **Built from** no build log in the artifact.
- **Databases by layer** ClinPGx (annotation layer, CC-BY-SA-4.0, release `clinpgx_2025-07-05`); ClinVar (resolution layer, public-domain, release `clinvar_2026-12-08`); Derived from NCBI's ClinVar. If you use or redistribute these data (resolution layer, CC0-1.0, release `clinvar_gkm_2026-11-29`); Ensembl (resolution layer, Apache-2.0, release `ensembl-variation-2026_07_13-vep116.0`).
- **Counts** 1,531 `pharm_variants` rows, 35 genes; 0 study rows citing 0 distinct PubMed IDs (0 with a DOI).

No row of this artifact cites a PubMed ID; its evidence is the database release above.

## Skin and looks (`skin_looks`)

Common DNA variants linked to how skin, hair and eyes look and to some skin conditions: eye colour, hair colour, red hair, tanning, skin colour, eczema, acne, hand eczema, melanoma and the rough, scaly patches years of sun leave on the skin, each from the largest genome-wide study found. Most effects are small. Melanoma and eczema results say whether odds are higher or lower, never that you have or will get the condition. Not a diagnosis.

- **Version** 0.4.6, published 2026-12-24 23:29 UTC; artifact `sha256:b6be1e39158748b2bc7a0105816db72a8854a2cbbc39571dce1bed825b226f93`.
- **Curator type** Authorship not stated (manifest curator `just-dna-curation curator seat`, method `lead variants of the source GWAS, read from its own tables`; authorship kinds none).
- **Authorship declared** none stated.
- **Built from** no build log in the artifact.
- **Databases by layer** ClinVar (resolution layer, public-domain, release `clinvar_2026-11-15`); Ensembl (resolution layer, Apache-2.0, release `ensembl-variation-2026_07_13-vep116.0`).
- **Curation** For each trait, the lead variants of one source study, read from the study's own tables: eye colour (Simcoe et al. 2021, PMID 33692100), hair colour (Hysi et al. 2018, PMID 29662168), red hair, tanning response, skin colour in Europeans and skin lightness in East Asians, atopic dermatitis, acne, hand eczema, melanoma and, from version 0.4.6, actinic keratosis (77 variants of Eecen 2026; twelve further places of that study are shown under another trait of the module and not repeated). Rows are graded tier A or B; for eye colour and actinic keratosis, tier A means the lead held when tested again in an independent sample (ModuleReadme).
- **Counts** 1,278 `weights` rows, 426 variants, 359 genes; 733 study rows citing 11 distinct PubMed IDs (10 with a DOI).

| First author | Year | PMID | DOI | Rows citing |
|---|---|---|---|---|
| Liu F | 2015 | 25963972 | 10.1007/s00439-015-1559-0 | 12 |
| Hysi PG | 2018 | 29662168 | 10.1038/s41588-018-0100-5 | 219 |
| Morgan MD | 2018 | 30531825 | 10.1038/s41467-018-07691-z | 21 |
| Visconti A | 2018 | 29739929 | 10.1038/s41467-018-04086-y | 38 |
| Landi MT | 2020 | 32341527 | 10.1038/s41588-020-0611-8 | 53 |
| Simcoe M | 2021 | 33692100 | 10.1126/sciadv.abd1239 | 98 |
| Budu-Aggrey A | 2023 | 37794016 | 10.1038/s41467-023-41180-2 | 162 |
| Kim B | 2024 | 38849341 | 10.1038/s41467-024-49031-4 | 29 |
| Rosenberg FM | 2024 | 38924601 | 10.1111/cod.14619 | 1 |
| Teder-Laving M | 2024 | 36922633 | 10.1038/s41431-023-01326-8 | 23 |
| Eecen CMW | 2026 | 43218619 |  | 77 |

## Sleep, rhythm and quirks (`sleep_rhythm_quirks`)

How often you nap, how well you sleep, restless legs, how fast you walk, whether you can clap in time, which hand you write with and how steady your reactions are, each read from the largest study of that trait. Most of these traits are people describing themselves. Every effect is small, and none of them is a diagnosis.

- **Version** 1.0.11, published 2026-12-24 22:52 UTC; artifact `sha256:a23978920ebe3d266d5d6baadc08decf573e39b7e7a583803c46082e1f30edf3`.
- **Curator type** Authorship not stated (manifest curator `just-dna-curation curator seat`, method `lead variants of each trait's source GWAS, read from its own tables`; authorship kinds none).
- **Authorship declared** none stated.
- **Built from** no build log in the artifact.
- **Databases by layer** ClinVar (resolution layer, public-domain, release `clinvar_2026-11-15`); Ensembl (resolution layer, Apache-2.0, release `ensembl-variation-2026_07_13-vep116.0`).
- **Curation** For each trait, the genome-wide significant independent lead variants (P < 5e-8) of the largest study of that trait, read from the study's own tables: daytime napping, insomnia symptoms, restless legs, walking pace, keeping time to a musical beat, handedness and the variability of reaction time. A lead that replicated in an independent sample is tier A, a lead significant in its source study only tier B, and a suggestive lead the study lists tier C (ModuleReadme).
- **Counts** 1,155 `weights` rows, 385 variants, 356 genes; 642 study rows citing 8 distinct PubMed IDs (8 with a DOI).

| First author | Year | PMID | DOI | Rows citing |
|---|---|---|---|---|
| Lane JM | 2019 | 30804566 | 10.1038/s41588-019-0361-7 | 171 |
| Didriksen M | 2020 | 33239738 | 10.1038/s42003-020-01430-1 | 50 |
| Timmins IR | 2020 | 33128006 | 10.1038/s42003-020-01357-7 | 75 |
| Cuellar-Partida G | 2021 | 32989287 | 10.1038/s41562-020-00956-y | 56 |
| Dashti HS | 2021 | 33568662 | 10.1038/s41467-020-20585-3 | 214 |
| Niarchou M | 2022 | 35710621 | 10.1038/s41562-022-01359-x | 70 |
| Wootton O | 2023 | 37864076 | 10.1038/s41380-023-02292-9 | 5 |
| Zimmerman AJ | 2026 | 42186847 | 10.1111/jsr.70356 | 1 |

## Statin response genetics (`statin_response`)

Inherited variants that change how much statin reaches the blood, how likely muscle symptoms are, how quickly the body clears fluvastatin, and how far LDL cholesterol falls. The SLCO1B1, ABCG2 and CYP2C9 results follow the prescribing guideline of the international group that writes them (CPIC); the LDL-lowering findings are research only. Nothing here decides whether to take or change a statin.

- **Version** 0.3.0, published 2026-12-23 22:07 UTC; artifact `sha256:5ce962830cb422b8043d030b4a6978250753e3eb89ae7f78a47b4fce0e4cb804`.
- **Curator type** AI-generated (manifest curator `just-dna-seq`, method `literature-review`; authorship kinds ['agent', 'ai']; annotation layer from CPIC).
- **Authorship declared** claude-opus-5 (created; ai, agent); claude-opus-5-5 (edited; ai, agent).
- **Built from** no build log in the artifact.
- **Databases by layer** ClinVar (resolution layer, public-domain, release not stated); Derived from NCBI's ClinVar. If you use or redistribute these data (resolution layer, CC0-1.0, release `clinvar_gkm_2026-11-29`); CPIC (annotation layer, CC-BY-SA-4.0, release `cpic_snapshot_b0ffd4c6f010`); dbSNP (resolution layer, public-domain, release not stated); Ensembl (resolution layer, Apache-2.0, release `ensembl-variation-2026_07_13-vep116.0`).
- **Curation** Nine variants in three sections (muscle symptoms, statin blood levels, LDL lowering). Three sit in a gene and statin pair on which the CPIC guideline acts (PMID 35152405), five are exploratory findings with no guideline behind them, and one (KIF6) is carried as a settled negative result. Beside them the module carries CPIC's SLCO1B1 star-allele tables as published and, from version 0.3.0, CPIC's CYP2C9 tables: 93 gene versions and 2,850 pairs with CPIC's function label, 666 of which say what the result means for fluvastatin (ModuleReadme).
- **Counts** 27 `weights` rows, 9 variants, 8 genes; 21 study rows citing 11 distinct PubMed IDs (11 with a DOI).

| First author | Year | PMID | DOI | Rows citing |
|---|---|---|---|---|
| Link E | 2008 | 18650507 | 10.1056/NEJMoa0801936 | 1 |
| Hopewell JC | 2011 | 21458191 | 10.1016/j.jacc.2011.02.015 | 1 |
| Ridker PM | 2011 | 21493817 | 10.1161/CIRCGENETICS.110.959353 | 1 |
| Chasman DI | 2012 | 22331829 | 10.1161/CIRCGENETICS.111.961144 | 3 |
| Postmus I | 2014 | 25350695 | 10.1038/ncomms6068 | 1 |
| K Siddiqui M | 2017 | 29020356 | 10.1093/eurheartj/ehx467 | 5 |
| Cooper-DeHoff RM | 2022 | 35152405 | 10.1002/cpt.2557 | 4 |
| Lehtisalo M | 2023 | 35942816 | 10.1111/bcp.15485 | 1 |
| Gougeon A | 2025 | 39488449 | 10.1016/j.atherosclerosis.2024.118624 | 1 |
| Haldar T | 2025 | 40047317 | 10.1002/cpt.3624 | 1 |
| Asiimwe IG | 2026 | 41702864 | 10.1002/bcp.70493 | 2 |

## Superhuman (`superhuman`)

Elite performance and rare beneficial variants.

- **Version** 2.4.5, published 2026-12-23 21:54 UTC; artifact `sha256:aa4e6004e01b15f1c7fd5ed3d70117a8aa117608c63d26177690ec0bcf25e157`.
- **Curator type** Expert (manifest curator `just-dna-seq`, method `expert-curated`; authorship kinds none).
- **Authorship declared** none stated.
- **Built from** no build log in the artifact.
- **Databases by layer** ClinVar (resolution layer, public-domain, release `clinvar_2026-12-08`); Derived from NCBI's ClinVar. If you use or redistribute these data (resolution layer, CC0-1.0, release `clinvar_gkm_2026-11-29`); Ensembl (resolution layer, Apache-2.0, release `ensembl-variation-2026_07_13-vep116.0`).
- **Curation** Rare protective and enhancing alleles taken from the Church laboratory's Protective and Enhancing Alleles list in Generation I, each variant checked against the primary literature in the 2026 revision (the papers listed below) (Church2026; JustSuperhumanGenI).
- **Counts** 105 `weights` rows, 74 variants, 28 genes; 74 study rows citing 29 distinct PubMed IDs (28 with a DOI).

| First author | Year | PMID | DOI | Rows citing |
|---|---|---|---|---|
| Indo Y | 1996 | 8696348 | 10.1038/ng0896-485 | 25 |
| Samson M | 1996 | 8751444 | 10.1038/382722a0 | 1 |
| Barzilai N | 2003 | 14559957 | 10.1001/jama.290.15.2030 | 1 |
| Egan MF | 2003 | 12553913 | 10.1016/s0092-8674(03)00035-7 | 1 |
| Lindesmith L | 2003 | 12692541 | 10.1038/nm860 | 1 |
| Zubieta JK | 2003 | 12595695 | 10.1126/science.1078546 | 1 |
| Johnson ML | 2004 | 15615112 |  | 1 |
| Schuelke M | 2004 | 15215484 | 10.1056/NEJMoa040933 | 5 |
| Cohen JC | 2006 | 16554528 | 10.1056/NEJMoa054013 | 1 |
| Cox JJ | 2006 | 17167479 | 10.1038/nature05413 | 9 |
| Duerr RH | 2006 | 17068223 | 10.1126/science.1135245 | 1 |
| Yoshiura K | 2006 | 16444273 | 10.1038/ng1733 | 1 |
| Zuo L | 2006 | 16603077 | 10.1186/1744-9081-2-13 | 1 |
| Corella D | 2007 | 17446329 | 10.1373/clinchem.2006.084863 | 1 |
| Downes K | 2010 | 20844740 | 10.1371/journal.pone.0012646 | 1 |
| Genovese G | 2010 | 20647424 | 10.1126/science.1193032 | 2 |
| Jonsson T | 2012 | 22801501 | 10.1038/nature11283 | 1 |
| Junnila RK | 2013 | 23591370 | 10.1038/nrendo.2013.67 | 1 |
| Flannick J | 2014 | 24584071 | 10.1038/ng.2915 | 1 |
| Asante EA | 2015 | 26061765 | 10.1038/nature14510 | 1 |
| Bosch L | 2017 | 28499359 | 10.1186/s12879-017-2448-z | 3 |
| Laas K | 2017 | 28342337 | 10.1016/j.jad.2017.03.045 | 1 |
| Abul-Husn NS | 2018 | 29562163 | 10.1056/NEJMoa1712191 | 1 |
| Ilardo MA | 2018 | 29677510 | 10.1016/j.cell.2018.03.054 | 1 |
| Arboleda-Velasquez JF | 2019 | 31686034 | 10.1038/s41591-019-0611-3 | 1 |
| Habib AM | 2019 | 30929760 | 10.1016/j.bja.2019.02.019 | 1 |
| Koromina M | 2019 | 29243543 | 10.1080/15622975.2017.1417637 | 1 |
| Xing L | 2019 | 31619542 | 10.1126/scitranslmed.aax2014 | 1 |
| Paul MM | 2022 | 35022694 | 10.1093/brain/awac011 | 7 |

## Thrombophilia (`thrombophilia`)

DNA changes that alter the odds of a blood clot in a vein: factor V Leiden, prothrombin G20210A, rare antithrombin, protein C and protein S deficiencies, and the common risk spots of the largest clot studies. Not a diagnosis.

- **Version** 3.0.4, published 2026-12-23 21:55 UTC; artifact `sha256:e0854f7a3150e797c666cba398a08b05c0c95ac7115ce31f7bd3e73ae5e331cc`.
- **Curator type** Expert selection, rebuilt by an AI agent (manifest curator `just-dna-seq`, method `expert-curated`; authorship kinds ['agent', 'ai', 'human', 'human_expert']).
- **Authorship declared** Olga Borysova (created; human, human_expert); ai-agent:module-rebuild-2026 (edited; ai, agent); claude-opus-5-5 (edited; ai, agent).
- **Built from** no build log in the artifact.
- **Databases by layer** ClinVar (resolution layer, public-domain, release `clinvar_2026-12-08`); Derived from NCBI's ClinVar. If you use or redistribute these data (resolution layer, CC0-1.0, release `clinvar_gkm_2026-11-29`); Ensembl (resolution layer, Apache-2.0, release `ensembl-variation-2026_07_13-vep116.0`); gnomAD (frequency layer, CC0-1.0, release not stated).
- **Curation** Began as a hand-curated Generation I module (Olga Borysova) and was rebuilt in 2026 by AI agents. It holds the well-known inherited clotting changes with their odds ratios by genotype from a pooled analysis (Simone et al. 2013, PMID 23900608), 72 rare variants of the antithrombin, protein C and protein S genes that ClinVar lists as pathogenic or likely pathogenic with two or more stars (read on 2026-12-16), the lead variants of two genome-wide studies of venous clots (Ghouse et al. 2023, PMID 36658437; Thibord et al. 2022, PMID 36154123), and four variants still sold in test panels that show no proven effect on clots. One variant whose risk allele no readable source names was dropped (ModuleReadme; Kulaga2024).
- **Counts** 666 `weights` rows, 222 variants, 146 genes; 238 study rows citing 14 distinct PubMed IDs (14 with a DOI).

| First author | Year | PMID | DOI | Rows citing |
|---|---|---|---|---|
| Koster T | 1995 | 7742536 | 10.1182/blood.v85.10.2756.bloodjournal85102756 | 29 |
| Weiss EJ | 1996 | 8598867 | 10.1056/NEJM199604253341703 | 1 |
| Heit JA | 2011 | 21463476 | 10.1111/j.1538-7836.2011.04272.x | 2 |
| Simone B | 2013 | 23900608 | 10.1007/s10654-013-9825-8 | 5 |
| Hu X | 2017 | 29235504 | 10.1038/s41598-017-17537-1 | 1 |
| Croles FN | 2018 | 29452444 | 10.1055/s-0038-1625983 | 28 |
| Canseco-Avila LM | 2019 | 31354890 | 10.1155/2019/5769514 | 1 |
| Zeng J | 2019 | 30466296 | 10.1177/2047487318799467 | 1 |
| Geng B | 2020 | 31948344 | 10.1177/0268355519897552 | 1 |
| Thibord F | 2022 | 36154123 | 10.1161/CIRCULATIONAHA.122.059675 | 56 |
| Ghouse J | 2023 | 36658437 | 10.1038/s41588-022-01286-7 | 92 |
| He XY | 2024 | 38561338 | 10.1038/s41467-024-47178-8 | 4 |
| Chaudhry SA | 2025 | 40029645 | 10.1001/jama.2025.0155 | 15 |
| Wolford BN | 2025 | 40554366 | 10.1182/bloodadvances.2024015790 | 2 |

## VO2 Max (`vo2max`)

DNA spots linked to fitness (VO2max), to gains from training and to being an endurance athlete. Effects are tiny and most evidence is weak, and flagged so. Training matters far more. Not a diagnosis.

- **Version** 3.0.3, published 2026-12-23 21:55 UTC; artifact `sha256:ed6e25add545833aca365be0782ff046a301a90fe5d016e21fae70dd6705bd78`.
- **Curator type** Expert selection, rebuilt by an AI agent (manifest curator `just-dna-seq`, method `expert-curated`; authorship kinds ['agent', 'ai', 'human', 'human_expert']).
- **Authorship declared** Olga Borysova (created; human, human_expert); ai-agent (2026 rebuild, just-module-creator) (edited; ai, agent); claude-opus-5-5 (edited; ai, agent).
- **Built from** no build log in the artifact.
- **Databases by layer** ClinVar (resolution layer, public-domain, release `clinvar_2026-12-08`); Derived from NCBI's ClinVar. If you use or redistribute these data (resolution layer, CC0-1.0, release `clinvar_gkm_2026-11-29`); Ensembl (resolution layer, Apache-2.0, release `ensembl-variation-2026_07_13-vep116.0`); gnomAD (frequency layer, CC0-1.0, release not stated).
- **Curation** Began as a hand-curated Generation I module (Olga Borysova) and was rebuilt in 2026 by AI agents. It holds the 14 lead variants for fitness of Cai et al. 2023 (PMID 37400433), 123 variants the same study found through resting heart rate, and the training-response variants of Bouchard et al. 2011 (PMID 21183627) and smaller training studies, with two athlete-status variants read from meta-analyses. The README says that 137 of the 152 variants rest on weak evidence, and each such row is flagged (ModuleReadme).
- **Counts** 456 `weights` rows, 152 variants, 146 genes; 166 study rows citing 11 distinct PubMed IDs (11 with a DOI).

| First author | Year | PMID | DOI | Rows citing |
|---|---|---|---|---|
| Rico-Sanz J | 2003 | 12783984 | 10.1152/physiolgenomics.00165.2002 | 1 |
| Thompson PD | 2004 | 14767871 | 10.1016/j.metabol.2003.09.010 | 2 |
| Bouchard C | 2011 | 21183627 | 10.1152/japplphysiol.00973.2010 | 15 |
| Thomaes T | 2011 | 21967077 | 10.1186/1471-2156-12-84 | 1 |
| Yu B | 2014 | 24571688 | 10.1186/1476-511X-13-40 | 2 |
| Zarebska A | 2014 | 25435667 | 10.5604/20831862.1120932 | 1 |
| Chen Y | 2019 | 31938000 | 10.5114/biolsport.2019.88752 | 1 |
| Cai L | 2023 | 37400433 | 10.1038/s41467-023-38234-w | 138 |
| El Ouali EM | 2024 | 38609671 | 10.1186/s40798-024-00711-x | 1 |
| Chelly A | 2025 | 40845214 | 10.1519/JSC.0000000000005192 | 2 |
| Su W | 2025 | 41574190 | 10.3389/fphys.2025.1733458 | 2 |

## References

- **Church2026** Church, G. M. (2026). Protective and Enhancing Alleles. Harvard Molecular Technologies. https://arep.med.harvard.edu/gmc/protect.html (list version of 29 March 2026, 87 genes; accessed 10 October 2026; archived at https://web.archive.org/web/20260922213032/https://arep.med.harvard.edu/gmc/protect.html).
- **JustSuperhumanGenI** dna-seq/just_superhuman, Generation I OakVar module, README: "based on Prof. George Church's Protective and Enhancing Alleles spreadsheet". https://github.com/dna-seq/just_superhuman (accessed 10 October 2026).
- **Kulaga2024** Kulaga, A., et al. (2024). Just-DNA-Seq, open-source personal genomics platform: longevity science for everyone. arXiv:2403.19087.
- **ModuleManifest** The description in the module's manifest.json, in the version this table lists.
- **ModuleReadme** The README.md the module ships in the registry, in the version this table lists. Read from the registry snapshot of 25 December 2026.
- **Tacutu2017** Tacutu, R., et al. (2017). Human Ageing Genomic Resources: new and updated databases. Nucleic Acids Research, 46(D1), D1083-D1090. doi:10.1093/nar/gkx1042.
