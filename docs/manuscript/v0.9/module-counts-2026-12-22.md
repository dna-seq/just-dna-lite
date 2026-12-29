# Modules in the production registry, counted on 2026-12-22

Evidence for Table 1 and Sections 3, 3.3 and 3.4 of the paper. The list is the production registry's own
(`GET /api/v1/modules`, registry 0.39.0, format 0.12.1), read on 2026-12-22. The counts of the 19 default modules
(`modules.yaml`, `default_modules`) are read from each module's installed files, whose version equals the registry's
latest for every one. Variants are distinct `variant_key` values of the lead table, genes are distinct `gene` values of
`annotations.parquet` (or of the lead table where there is none), papers are distinct PMIDs of `studies.parquet`.
Who made a module is its manifest's `authorship`, declared by the builder and not verified.

## The 19 default modules (namespace just-dna-seq)

| Module | Version | Variants | Genes | Papers (distinct PMIDs) | Study rows | Other tables | Licence | Authorship in the manifest |
|---|---|---|---|---|---|---|---|---|
| Big Five Personality SNPs (`big_five_personality_snps`) | 3.2.9 | 1568 | 997 | 24 | 2294 | pgs: 11 scores | CC-BY-4.0 | ai-module-creator (created, ai/agent) |
| Muscle and strength (`bodybuilding`) | 2.0.2 | 244 | 243 | 8 | 249 | pgs: 9 scores | not stated | ai-module-creator (created, ai/agent); claude-opus-5-5 (edited, ai/agent) |
| Cancer (`cancer`) | 2.1.1 | 72832 | 288 | 9811 | 142137 |  | public-domain | Olga Borysova (created, human_expert); Alex Karmazin (created, human); Maria Koval (created, human); just-dna-seq (edited, human) |
| Cardio (`cardio`) | 2.1.1 | 61828 | 294 | 8701 | 126496 |  | public-domain | Olga Borysova (created, human_expert); Alex Karmazin (created, human); Maria Koval (created, human); just-dna-seq (edited, human) |
| Coronary (`coronary`) | 2.4.3 | 342 | 285 | 40 | 427 | pgs: 3 scores | not stated | Olga Borysova (created, human_expert); AI agent (just-module-creator tooling), 2026 evidence rebuild (edited, ai/agent) |
| Your genes and medicines (`drug_response`) | 0.1.1 |  | 1 |  |  | haplotypes: 8 rows, 5 positions; diplotypes: 60 rows | CC-BY-SA-4.0 | claude-opus-5-5 (created, ai/agent) |
| Eyes and ears (`eyes_ears`) | 0.3.1 | 643 | 459 | 8 | 1127 |  | not stated | claude-opus-5-5 (created, ai/agent) |
| Gut, liver and teeth (`gut_liver_teeth`) | 0.3.4 | 596 | 508 | 18 | 656 |  | not stated | claude-opus-5-5 (created, ai/agent) |
| Lactose Tolerance & Lactase Persistence (`lactose_tolerance`) | 2.0.2 | 6 | 1 | 6 | 12 |  | not stated | ai-module-creator (created, ai/agent); claude-opus-5-5 (edited, ai/agent) |
| Lipid Metabolism (`lipidmetabolism`) | 3.0.7 | 1061 | 843 | 11 | 1181 |  | not stated | Olga Borysova (created, human_expert); just-dna-seq rebuild agent (AI-assisted, 2026) (edited, ai/agent); claude-opus-5-5 (edited, ai/agent) |
| Longevity genetics (`longevitymap`) | 3.0.2 | 171 | 49 | 54 | 697 | haplotypes: 6 rows, 2 positions; diplotypes: 12 rows | not stated | claude-opus-5-5 (created, ai/agent) |
| Pathogenic (`pathogenic`) | 2.0.1 | 309398 | 4793 | 51758 | 626088 |  | public-domain | just-dna-seq (created, human/ai) |
| Pharmacogenomics (`pharmgkb`) | 1.0.4 | 154 | 35 |  |  | pharm_variants: 1531 rows, 65 drugs | CC-BY-SA-4.0 | just-dna-seq (created, human/ai) |
| Skin and looks (`skin_looks`) | 0.4.4 | 349 | 297 | 10 | 656 |  | CC-BY-4.0 | not stated |
| Sleep, rhythm and quirks (`sleep_rhythm_quirks`) | 1.0.9 | 385 | 356 | 8 | 642 |  | CC-BY-4.0 | not stated |
| Statin response genetics (`statin_response`) | 0.2.2 | 9 | 7 | 11 | 16 | haplotypes: 118 rows, 35 positions; diplotypes: 4446 rows | CC-BY-SA-4.0 | claude-opus-5 (created, ai/agent); claude-opus-5-5 (edited, ai/agent) |
| Superhuman (`superhuman`) | 2.4.4 | 80 | 28 | 29 | 74 |  | not stated | not stated |
| Thrombophilia (`thrombophilia`) | 3.0.3 | 222 | 146 | 14 | 238 |  | not stated | Olga Borysova (created, human/human_expert); ai-agent:module-rebuild-2026 (edited, ai/agent); claude-opus-5-5 (edited, ai/agent) |
| VO2 Max (`vo2max`) | 3.0.2 | 152 | 146 | 11 | 166 |  | not stated | Olga Borysova (created, human/human_expert); ai-agent (2026 rebuild, just-module-creator) (edited, ai/agent); claude-opus-5-5 (edited, ai/agent) |

## All 33 modules the registry lists

| Module | Latest version | Variants (registry card) | Genes (registry card) | Licence | Updated |
|---|---|---|---|---|---|
| `antonkulaga/aggression_anger_snps` Irritability & Aggression — Neurobiological SNPs | 2.0.5 | 28 | 22 | CC0-1.0 | 2026-12-21 |
| `antonkulaga/apoe_epsilon` APOE type (ε2, ε3, ε4) | 1.1.4 | 0 | 1 | MIT | 2026-12-21 |
| `antonkulaga/big_five_personality_snps` Big Five Personality SNPs | 2.1.5 | 330 | 185 | CC-BY-4.0 | 2026-12-21 |
| `antonkulaga/blood_groups` Blood Groups (ABO and Rh) | 0.1.4 | 0 | 3 | not stated | 2026-12-21 |
| `antonkulaga/bodybuilding` Bodybuilding genetics — lean mass, strength & fibre-type variants | 1.0.5 | 13 | 13 | not stated | 2026-12-21 |
| `antonkulaga/cognitive_intelligence` Cognitive & Intelligence | 2.0.5 | 32 | 31 | CC-BY-4.0 | 2026-12-21 |
| `antonkulaga/fut2_secretor` Secretor status (FUT2) | 1.1.4 | 0 | 1 | MIT | 2026-12-21 |
| `antonkulaga/hfe_compound_het` Iron storage gene (HFE) | 1.1.4 | 0 | 1 | MIT | 2026-12-21 |
| `antonkulaga/risk_impulsivity_snps` Risk-Taking & Impulsivity SNPs | 2.0.5 | 474 | 325 | CC-BY-4.0 | 2026-12-21 |
| `antonkulaga/smell` Body odor and sense of smell | 0.1.4 | 31 | 6 | CC-BY-4.0 | 2026-12-21 |
| `eric-mods/lactose_tolerance` Lactose Tolerance & Lactase Persistence | 1.0.6 | 2 | 1 | not stated | 2026-12-21 |
| `just-dna-seq/big_five_personality_snps` Big Five Personality SNPs | 3.2.9 | 1568 | 997 | CC-BY-4.0 | 2026-12-21 |
| `just-dna-seq/bodybuilding` Muscle and strength | 2.0.2 | 244 | 243 | not stated | 2026-12-21 |
| `just-dna-seq/cancer` Cancer | 2.1.1 | 72832 | 288 | public-domain | 2026-12-21 |
| `just-dna-seq/cardio` Cardio | 2.1.1 | 61828 | 294 | public-domain | 2026-12-21 |
| `just-dna-seq/coronary` Coronary | 2.4.3 | 342 | 284 | not stated | 2026-12-21 |
| `just-dna-seq/drug_response` Your genes and medicines | 0.1.1 | 0 | 1 | CC-BY-SA-4.0 | 2026-12-21 |
| `just-dna-seq/eyes_ears` Eyes and ears | 0.3.1 | 643 | 459 | not stated | 2026-12-21 |
| `just-dna-seq/gut_liver_teeth` Gut, liver and teeth | 0.3.4 | 595 | 508 | not stated | 2026-12-21 |
| `just-dna-seq/lactose_tolerance` Lactose Tolerance & Lactase Persistence | 2.0.2 | 6 | 1 | not stated | 2026-12-21 |
| `just-dna-seq/lipidmetabolism` Lipid Metabolism | 3.0.7 | 1061 | 843 | not stated | 2026-12-21 |
| `just-dna-seq/longevitymap` Longevity genetics | 3.0.2 | 171 | 49 | not stated | 2026-12-21 |
| `just-dna-seq/pathogenic` Pathogenic | 2.0.1 | 308990 | 4793 | public-domain | 2026-12-21 |
| `just-dna-seq/pharmgkb` Pharmacogenomics | 1.0.4 | 0 | 35 | CC-BY-SA-4.0 | 2026-12-21 |
| `just-dna-seq/skin_looks` Skin and looks | 0.4.4 | 349 | 297 | CC-BY-4.0 | 2026-12-21 |
| `just-dna-seq/sleep_rhythm_quirks` Sleep, rhythm and quirks | 1.0.9 | 385 | 356 | CC-BY-4.0 | 2026-12-21 |
| `just-dna-seq/statin_response` Statin response genetics | 0.2.2 | 9 | 7 | CC-BY-SA-4.0 | 2026-12-21 |
| `just-dna-seq/superhuman` Superhuman | 2.4.4 | 74 | 28 | not stated | 2026-12-21 |
| `just-dna-seq/thrombophilia` Thrombophilia | 3.0.3 | 222 | 146 | not stated | 2026-12-21 |
| `just-dna-seq/vo2max` VO2 Max | 3.0.2 | 152 | 146 | not stated | 2026-12-21 |
| `ksuha-dna/placebo_response_claude` Placebo Response Genetics — OPRM1, COMT and FAAH | 1.0.5 | 3 | 3 | not stated | 2026-12-21 |
| `ksuha-dna/placebo_response_research` Placebo Response Genetics - Research Evidence | 2.0.5 | 3 | 3 | CC-BY-4.0 | 2026-12-21 |
| `winternewt/adhd_gwas_loci` ADHD GWAS Index Loci (Demontis 2023) | 1.0.4 | 27 | 0 | not stated | 2026-12-21 |

By namespace: antonkulaga 10, eric-mods 1, just-dna-seq 19, ksuha-dna 2, winternewt 1. The registry card's variant count covers `variants.csv` alone, so it is 0 for a module led by another table.
