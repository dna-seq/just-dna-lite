# Modules in the production registry, counted on 2026-12-25

Evidence for Table 1 and Sections 3, 3.3 and 3.4 of the paper. It replaces `module-counts-2026-12-22.md`, which stays as the
record of the versions the module validation (Section 4.5) and the cluster timing (Section 4.1) ran on. The list is the
production registry's own (`GET /api/v1/modules`, registry 0.43.8, format 0.13.1), read on 2026-12-25; the
module files are the snapshot `manuscript s4 snapshot` took at 2026-12-25 12:36 UTC (`supplementary/S4_registry_snapshot.json`
holds each version's digest). "Counted" columns are read from each module's tables: variants are distinct `variant_key`
values of the lead table, genes are distinct `gene` values of `annotations.parquet` (or of the lead table where there is
none), papers are distinct PMIDs of `studies.parquet`. "Manifest" columns are `manifest.stats` as the compiler wrote it,
which Table 1 prints. Who made a module is its manifest's `authorship`, declared by the builder and not verified.

## The 19 default modules (namespace just-dna-seq; `modules.yaml`, `default_modules`)

| Module | Version | Published | Variants counted | Variants in manifest | Genes counted | Genes in manifest | Papers (distinct PMIDs) | Study rows | Other tables | Licence | Authorship in the manifest |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Big Five Personality SNPs (`big_five_personality_snps`) | 3.2.10 | 2026-12-23 | 1568 | 1568 | 997 | 997 | 24 | 2294 | pgs: 11 scores | CC-BY-4.0 | ai-module-creator (created, ai/agent) |
| Muscle and strength (`bodybuilding`) | 2.0.3 | 2026-12-23 | 244 | 244 | 243 | 243 | 8 | 249 | pgs: 9 scores | not stated | ai-module-creator (created, ai/agent); claude-opus-5-5 (edited, ai/agent) |
| Cancer (`cancer`) | 2.1.2 | 2026-12-23 | 72832 | 72832 | 288 | 288 | 9811 | 142137 |  | public-domain | Olga Borysova (created, human_expert); Alex Karmazin (created, human); Maria Koval (created, human); just-dna-seq (edited, human) |
| Cardio (`cardio`) | 2.1.2 | 2026-12-23 | 61828 | 61828 | 294 | 294 | 8701 | 126496 |  | public-domain | Olga Borysova (created, human_expert); Alex Karmazin (created, human); Maria Koval (created, human); just-dna-seq (edited, human) |
| Coronary (`coronary`) | 2.4.4 | 2026-12-23 | 342 | 342 | 285 | 284 | 40 | 427 | pgs: 3 scores | not stated | Olga Borysova (created, human_expert); AI agent (just-module-creator tooling), 2026 evidence rebuild (edited, ai/agent) |
| Your genes and medicines (`drug_response`) | 0.1.2 | 2026-12-23 |  | 0 | 1 | 1 |  |  | haplotypes: 8 rows, 5 positions; diplotypes: 60 rows | CC-BY-SA-4.0 | claude-opus-5-5 (created, ai/agent) |
| Eyes and ears (`eyes_ears`) | 0.3.2 | 2026-12-23 | 643 | 643 | 459 | 459 | 8 | 1127 |  | not stated | claude-opus-5-5 (created, ai/agent) |
| Gut, liver and teeth (`gut_liver_teeth`) | 0.3.5 | 2026-12-23 | 596 | 595 | 508 | 508 | 18 | 656 |  | not stated | claude-opus-5-5 (created, ai/agent) |
| Lactose Tolerance & Lactase Persistence (`lactose_tolerance`) | 2.0.3 | 2026-12-23 | 6 | 6 | 1 | 1 | 6 | 12 |  | not stated | ai-module-creator (created, ai/agent); claude-opus-5-5 (edited, ai/agent) |
| Lipid Metabolism (`lipidmetabolism`) | 3.0.8 | 2026-12-23 | 1061 | 1061 | 843 | 843 | 11 | 1181 |  | not stated | Olga Borysova (created, human_expert); just-dna-seq rebuild agent (AI-assisted, 2026) (edited, ai/agent); claude-opus-5-5 (edited, ai/agent) |
| Longevity genetics (`longevitymap`) | 3.0.3 | 2026-12-23 | 171 | 171 | 49 | 49 | 54 | 697 | haplotypes: 6 rows, 2 positions; diplotypes: 12 rows | not stated | claude-opus-5-5 (created, ai/agent) |
| Pathogenic (`pathogenic`) | 2.0.2 | 2026-12-23 | 309398 | 308990 | 4793 | 4793 | 51758 | 626088 |  | public-domain | just-dna-seq (created, human/ai) |
| Pharmacogenomics (`pharmgkb`) | 1.0.5 | 2026-12-23 | 154 | 0 | 35 | 35 |  |  | pharm_variants: 1531 rows, 65 drugs | CC-BY-SA-4.0 | just-dna-seq (created, human/ai) |
| Skin and looks (`skin_looks`) | 0.4.6 | 2026-12-24 | 426 | 426 | 359 | 359 | 11 | 733 |  | CC-BY-4.0 | not stated |
| Sleep, rhythm and quirks (`sleep_rhythm_quirks`) | 1.0.11 | 2026-12-24 | 385 | 385 | 356 | 356 | 8 | 642 |  | CC-BY-4.0 | not stated |
| Statin response genetics (`statin_response`) | 0.3.0 | 2026-12-23 | 9 | 9 | 7 | 8 | 11 | 21 | haplotypes: 304 rows, 123 positions; diplotypes: 7962 rows | CC-BY-SA-4.0 | claude-opus-5 (created, ai/agent); claude-opus-5-5 (edited, ai/agent) |
| Superhuman (`superhuman`) | 2.4.5 | 2026-12-23 | 80 | 74 | 28 | 28 | 29 | 74 |  | not stated | not stated |
| Thrombophilia (`thrombophilia`) | 3.0.4 | 2026-12-23 | 222 | 222 | 146 | 146 | 14 | 238 |  | not stated | Olga Borysova (created, human/human_expert); ai-agent:module-rebuild-2026 (edited, ai/agent); claude-opus-5-5 (edited, ai/agent) |
| VO2 Max (`vo2max`) | 3.0.3 | 2026-12-23 | 152 | 152 | 146 | 146 | 11 | 166 |  | not stated | Olga Borysova (created, human/human_expert); ai-agent (2026 rebuild, just-module-creator) (edited, ai/agent); claude-opus-5-5 (edited, ai/agent) |

Statin response genetics: the seven genes counted are those of its variant rows; the manifest's eighth is CYP2C9, which
the module reads only as a pair of gene versions (haplotype tables: SLCO1B1 118 rows at 35 positions, CYP2C9 186 rows at
88 positions).

## Two further modules of the namespace, not installed by default

| Module | Version | Published | Variants counted | Variants in manifest | Genes counted | Genes in manifest | Papers (distinct PMIDs) | Study rows | Other tables | Licence | Authorship in the manifest |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Bones, joints and pain (`bones_joints_pain`) | 0.1.0 | 2026-12-24 | 765 | 765 | 661 | 661 | 13 | 1098 |  | not stated | not stated |
| Thinking, memory and schooling (`cognitive_intelligence`) | 3.0.1 | 2026-12-24 | 25 | 25 | 25 | 25 | 16 | 46 |  | CC-BY-4.0 | ai-module-creator (created, ai/agent) |

## What changed between the snapshots of 22 and 25 December

Every table of every default module was compared between the two snapshots, row by row over the columns both hold
(all values as text, rows sorted). Signatures and digests were not compared: the registry recompiled every module on
format 0.13, which changes them without any authored cell moving.

- **Sixteen modules hold the same rows in every table.** Their only differences are a new column `variant_loci` in
  `studies.parquet` and, in the three ClinVar modules, the `checked_at` time of `clin_sig_authority_calls.parquet` and
  `clin_sig_concordance.parquet`.
- **Skin and looks** (0.4.4 to 0.4.6): 1,047 to 1,278 lead rows, 349 to 426 variants, 297 to 359 genes, 656 to 733 study
  rows, 10 to 11 papers. Its README names the change: a section on actinic keratosis, 77 variants of one study.
- **Statin response genetics** (0.2.2 to 0.3.0): haplotype rows 118 to 304 (35 to 123 positions), pair rows 4,446 to 7,962,
  allele-function rows 47 to 140, study rows 16 to 21; the nine variants are the same and their texts were reworded. Its
  README names the change: CPIC's CYP2C9 tables, with the fluvastatin result for 666 pairs.
- **Sleep, rhythm and quirks** (1.0.9 to 1.0.11): the same 385 variants and row counts; the result texts, section names
  and study descriptions were reworded (`conclusion`, `phenotype`, `category`, `population`, `statistical_test`,
  `effect_unit`, `flags`).

## All 35 modules the registry lists

| Module | Latest version | Variants (registry card) | Genes (registry card) | Licence | Owner account | Updated |
|---|---|---|---|---|---|---|
| `antonkulaga/aggression_anger_snps` Irritability & Aggression — Neurobiological SNPs | 2.0.6 | 28 | 22 | CC0-1.0 | sheep | 2026-12-23 |
| `antonkulaga/apoe_epsilon` APOE type (ε2, ε3, ε4) | 1.1.5 | 0 | 1 | MIT | sheep | 2026-12-23 |
| `antonkulaga/big_five_personality_snps` Big Five Personality SNPs | 2.1.6 | 330 | 185 | CC-BY-4.0 | sheep | 2026-12-23 |
| `antonkulaga/blood_groups` Blood Groups (ABO and Rh) | 0.1.5 | 0 | 3 | not stated | sheep | 2026-12-23 |
| `antonkulaga/bodybuilding` Bodybuilding genetics — lean mass, strength & fibre-type variants | 1.0.6 | 13 | 13 | not stated | sheep | 2026-12-23 |
| `antonkulaga/cognitive_intelligence` Cognitive & Intelligence | 2.0.6 | 32 | 31 | CC-BY-4.0 | sheep | 2026-12-23 |
| `antonkulaga/fut2_secretor` Secretor status (FUT2) | 1.1.5 | 0 | 1 | MIT | sheep | 2026-12-23 |
| `antonkulaga/hfe_compound_het` Iron storage gene (HFE) | 1.1.5 | 0 | 1 | MIT | sheep | 2026-12-23 |
| `antonkulaga/risk_impulsivity_snps` Risk-Taking & Impulsivity SNPs | 2.0.6 | 474 | 325 | CC-BY-4.0 | sheep | 2026-12-23 |
| `antonkulaga/smell` Body odor and sense of smell | 0.1.5 | 31 | 6 | CC-BY-4.0 | sheep | 2026-12-23 |
| `eric-mods/lactose_tolerance` Lactose Tolerance & Lactase Persistence | 1.0.7 | 2 | 1 | not stated | eric | 2026-12-23 |
| `just-dna-seq/big_five_personality_snps` Big Five Personality SNPs | 3.2.10 | 1568 | 997 | CC-BY-4.0 | just-dna-seq | 2026-12-23 |
| `just-dna-seq/bodybuilding` Muscle and strength | 2.0.3 | 244 | 243 | not stated | just-dna-seq | 2026-12-23 |
| `just-dna-seq/bones_joints_pain` Bones, joints and pain | 0.1.0 | 765 | 661 | not stated | just-dna-seq | 2026-12-24 |
| `just-dna-seq/cancer` Cancer | 2.1.2 | 72832 | 288 | public-domain | just-dna-seq | 2026-12-23 |
| `just-dna-seq/cardio` Cardio | 2.1.2 | 61828 | 294 | public-domain | just-dna-seq | 2026-12-23 |
| `just-dna-seq/cognitive_intelligence` Thinking, memory and schooling | 3.0.1 | 25 | 25 | CC-BY-4.0 | just-dna-seq | 2026-12-24 |
| `just-dna-seq/coronary` Coronary | 2.4.4 | 342 | 284 | not stated | just-dna-seq | 2026-12-23 |
| `just-dna-seq/drug_response` Your genes and medicines | 0.1.2 | 0 | 1 | CC-BY-SA-4.0 | just-dna-seq | 2026-12-23 |
| `just-dna-seq/eyes_ears` Eyes and ears | 0.3.2 | 643 | 459 | not stated | just-dna-seq | 2026-12-23 |
| `just-dna-seq/gut_liver_teeth` Gut, liver and teeth | 0.3.5 | 595 | 508 | not stated | just-dna-seq | 2026-12-23 |
| `just-dna-seq/lactose_tolerance` Lactose Tolerance & Lactase Persistence | 2.0.3 | 6 | 1 | not stated | just-dna-seq | 2026-12-23 |
| `just-dna-seq/lipidmetabolism` Lipid Metabolism | 3.0.8 | 1061 | 843 | not stated | just-dna-seq | 2026-12-23 |
| `just-dna-seq/longevitymap` Longevity genetics | 3.0.3 | 171 | 49 | not stated | just-dna-seq | 2026-12-23 |
| `just-dna-seq/pathogenic` Pathogenic | 2.0.2 | 308990 | 4793 | public-domain | just-dna-seq | 2026-12-23 |
| `just-dna-seq/pharmgkb` Pharmacogenomics | 1.0.5 | 0 | 35 | CC-BY-SA-4.0 | just-dna-seq | 2026-12-23 |
| `just-dna-seq/skin_looks` Skin and looks | 0.4.6 | 426 | 359 | CC-BY-4.0 | just-dna-seq | 2026-12-24 |
| `just-dna-seq/sleep_rhythm_quirks` Sleep, rhythm and quirks | 1.0.11 | 385 | 356 | CC-BY-4.0 | just-dna-seq | 2026-12-24 |
| `just-dna-seq/statin_response` Statin response genetics | 0.3.0 | 9 | 8 | CC-BY-SA-4.0 | just-dna-seq | 2026-12-23 |
| `just-dna-seq/superhuman` Superhuman | 2.4.5 | 74 | 28 | not stated | just-dna-seq | 2026-12-23 |
| `just-dna-seq/thrombophilia` Thrombophilia | 3.0.4 | 222 | 146 | not stated | just-dna-seq | 2026-12-23 |
| `just-dna-seq/vo2max` VO2 Max | 3.0.3 | 152 | 146 | not stated | just-dna-seq | 2026-12-23 |
| `ksuha-dna/placebo_response_claude` Placebo Response Genetics — OPRM1, COMT and FAAH | 1.0.6 | 3 | 3 | not stated | ksuha | 2026-12-23 |
| `ksuha-dna/placebo_response_research` Placebo Response Genetics - Research Evidence | 2.0.6 | 3 | 3 | CC-BY-4.0 | ksuha | 2026-12-23 |
| `winternewt/adhd_gwas_loci` ADHD GWAS Index Loci (Demontis 2023) | 1.0.5 | 27 | 0 | not stated | winternewt | 2026-12-23 |

By namespace: `just-dna-seq` 21, `antonkulaga` 10, `ksuha-dna` 2, `winternewt` 1, `eric-mods` 1; 5 owner accounts.
