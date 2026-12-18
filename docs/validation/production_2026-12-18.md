# Module validation on production, 2026-12-18

V7 (known-answer genomes), V6 (direction against PGS Catalog weights) and V5 (direction replicated in FinnGen R12 and
Pan-UKB) run by `uv run pipelines validate-module DIR... --checks v7,v6,v5 --json` on every module the production
registry (`https://module-registry.just-dna.life`) served on 2026-12-18, each downloaded and verified against its
digest. Report code: commit `14eaf79`. What each check does: CLAUDE.md, "Report", `validate-module`.

n counts the comparisons made; *unknown* counts those not assessed (no coordinates, no PGS Catalog score for the
trait, no public cohort, a lookup that did not compare), with the reasons per module in
`production_2026-12-18.json`. The Wilson interval is the 95% interval on agreeing / n.

## Modules

| module | version | digest |
|---|---|---|
| antonkulaga/aggression_anger_snps | 2.0.4 | `sha256:5f86a81a1c0b…` |
| antonkulaga/apoe_epsilon | 1.1.3 | `sha256:adf58bdc0ada…` |
| antonkulaga/big_five_personality_snps | 2.1.4 | `sha256:554f120d460f…` |
| antonkulaga/blood_groups | 0.1.3 | `sha256:c69af10691f3…` |
| antonkulaga/bodybuilding | 1.0.4 | `sha256:c191daee38a8…` |
| antonkulaga/cognitive_intelligence | 2.0.4 | `sha256:630c8f3ead7a…` |
| antonkulaga/fut2_secretor | 1.1.3 | `sha256:97b5301833cd…` |
| antonkulaga/hfe_compound_het | 1.1.3 | `sha256:2354b810fd8b…` |
| antonkulaga/risk_impulsivity_snps | 2.0.4 | `sha256:2b2bc1bb083b…` |
| antonkulaga/smell | 0.1.3 | `sha256:e53a94f499df…` |
| eric-mods/lactose_tolerance | 1.0.5 | `sha256:1d3bb1d5497f…` |
| just-dna-seq/big_five_personality_snps | 3.2.6 | `sha256:66a180c1fcf7…` |
| just-dna-seq/cancer | 2.1.0 | `sha256:e94e33583ff1…` |
| just-dna-seq/cardio | 2.1.0 | `sha256:88f7a5bc29dc…` |
| just-dna-seq/coronary | 1.1.3 | `sha256:50fa5fdcfe40…` |
| just-dna-seq/lipidmetabolism | 1.1.3 | `sha256:054aba9a15c3…` |
| just-dna-seq/longevitymap | 3.0.1 | `sha256:ee689ba0b1a0…` |
| just-dna-seq/pathogenic | 2.0.0 | `sha256:540a59613d80…` |
| just-dna-seq/pharmgkb | 1.0.3 | `sha256:dd3b7c835731…` |
| just-dna-seq/skin_looks | 0.4.0 | `sha256:8d7f8cb08c18…` |
| just-dna-seq/sleep_rhythm_quirks | 1.0.7 | `sha256:9fc22d487207…` |
| just-dna-seq/superhuman | 2.4.3 | `sha256:a4a1ae44cf71…` |
| just-dna-seq/thrombophilia | 3.0.1 | `sha256:b8dbb76aa42f…` |
| just-dna-seq/vo2max | 1.1.3 | `sha256:60faa4985e04…` |
| ksuha-dna/placebo_response_claude | 1.0.4 | `sha256:e64b50f688b8…` |
| ksuha-dna/placebo_response_research | 2.0.4 | `sha256:69cd189d90e5…` |
| winternewt/adhd_gwas_loci | 1.0.3 | `sha256:de7d657e3578…` |

## Results

| module | check | n | agreeing | disagreeing | unknown | Wilson 95% | note |
|---|---|---|---|---|---|---|---|
| antonkulaga/aggression_anger_snps | V7 | 84 | 84 | 0 | 0 | 0.956–1.000 |  |
| antonkulaga/aggression_anger_snps | V6 | 6 | 6 | 0 | 28 | 0.610–1.000 | clumped 0/0, genome-wide 6/6 |
| antonkulaga/aggression_anger_snps | V5 (FinnGen R12) | 0 | 0 | 0 | 27 | – |  |
| antonkulaga/aggression_anger_snps | V5 (Pan-UKB) | 0 | 0 | 0 | 28 | – | Neuroticism 0/0 |
| antonkulaga/apoe_epsilon | V7 | 0 | 0 | 0 | 1 | – |  |
| antonkulaga/apoe_epsilon | V6 | 0 | 0 | 0 | 1 | – |  |
| antonkulaga/apoe_epsilon | V5 (FinnGen R12) | 0 | 0 | 0 | 1 | – |  |
| antonkulaga/apoe_epsilon | V5 (Pan-UKB) | 0 | 0 | 0 | 1 | – |  |
| antonkulaga/big_five_personality_snps | V7 | 990 | 990 | 0 | 0 | 0.996–1.000 |  |
| antonkulaga/big_five_personality_snps | V6 | 273 | 243 | 30 | 327 | 0.848–0.922 | clumped 32/32, genome-wide 211/241 |
| antonkulaga/big_five_personality_snps | V5 (FinnGen R12) | 0 | 0 | 0 | 14 | – |  |
| antonkulaga/big_five_personality_snps | V5 (Pan-UKB) | 268 | 242 | 26 | 62 | 0.862–0.933 | Loneliness 9/10, Mood instability 40/40, Neuroticism 116/124, Wellbeing 14/31, Worry 63/63 |
| antonkulaga/blood_groups | V7 | 0 | 0 | 0 | 1 | – |  |
| antonkulaga/blood_groups | V6 | 0 | 0 | 0 | 1 | – |  |
| antonkulaga/blood_groups | V5 (FinnGen R12) | 0 | 0 | 0 | 1 | – |  |
| antonkulaga/blood_groups | V5 (Pan-UKB) | 0 | 0 | 0 | 1 | – |  |
| antonkulaga/bodybuilding | V7 | 39 | 39 | 0 | 0 | 0.910–1.000 |  |
| antonkulaga/bodybuilding | V6 | 0 | 0 | 0 | 41 | – | clumped 0/0, genome-wide 0/0 |
| antonkulaga/bodybuilding | V5 (FinnGen R12) | 0 | 0 | 0 | 13 | – |  |
| antonkulaga/bodybuilding | V5 (Pan-UKB) | 0 | 0 | 0 | 13 | – |  |
| antonkulaga/cognitive_intelligence | V7 | 96 | 96 | 0 | 0 | 0.962–1.000 |  |
| antonkulaga/cognitive_intelligence | V6 | 7 | 7 | 0 | 60 | 0.646–1.000 | clumped 0/0, genome-wide 7/7 |
| antonkulaga/cognitive_intelligence | V5 (FinnGen R12) | 0 | 0 | 0 | 32 | – |  |
| antonkulaga/cognitive_intelligence | V5 (Pan-UKB) | 0 | 0 | 0 | 32 | – |  |
| antonkulaga/fut2_secretor | V7 | 0 | 0 | 0 | 1 | – |  |
| antonkulaga/fut2_secretor | V6 | 0 | 0 | 0 | 1 | – |  |
| antonkulaga/fut2_secretor | V5 (FinnGen R12) | 0 | 0 | 0 | 1 | – |  |
| antonkulaga/fut2_secretor | V5 (Pan-UKB) | 0 | 0 | 0 | 1 | – |  |
| antonkulaga/hfe_compound_het | V7 | 0 | 0 | 0 | 1 | – |  |
| antonkulaga/hfe_compound_het | V6 | 0 | 0 | 0 | 1 | – |  |
| antonkulaga/hfe_compound_het | V5 (FinnGen R12) | 0 | 0 | 0 | 1 | – |  |
| antonkulaga/hfe_compound_het | V5 (Pan-UKB) | 0 | 0 | 0 | 1 | – |  |
| antonkulaga/risk_impulsivity_snps | V7 | 1422 | 1422 | 0 | 0 | 0.997–1.000 |  |
| antonkulaga/risk_impulsivity_snps | V6 | 0 | 0 | 0 | 752 | – | clumped 0/0, genome-wide 0/0 |
| antonkulaga/risk_impulsivity_snps | V5 (FinnGen R12) | 0 | 0 | 0 | 471 | – |  |
| antonkulaga/risk_impulsivity_snps | V5 (Pan-UKB) | 3 | 2 | 1 | 471 | 0.208–0.939 | Neuroticism 0/1, Wellbeing 2/2 |
| antonkulaga/smell | V7 | 67 | 67 | 0 | 0 | 0.946–1.000 |  |
| antonkulaga/smell | V6 | 0 | 0 | 0 | 67 | – |  |
| antonkulaga/smell | V5 (FinnGen R12) | 0 | 0 | 0 | 31 | – |  |
| antonkulaga/smell | V5 (Pan-UKB) | 0 | 0 | 0 | 31 | – |  |
| eric-mods/lactose_tolerance | V7 | 6 | 6 | 0 | 0 | 0.610–1.000 |  |
| eric-mods/lactose_tolerance | V6 | 0 | 0 | 0 | 6 | – |  |
| eric-mods/lactose_tolerance | V5 (FinnGen R12) | 0 | 0 | 0 | 2 | – |  |
| eric-mods/lactose_tolerance | V5 (Pan-UKB) | 0 | 0 | 0 | 2 | – |  |
| just-dna-seq/big_five_personality_snps | V7 | 4704 | 4704 | 0 | 0 | 0.999–1.000 |  |
| just-dna-seq/big_five_personality_snps | V6 | 1018 | 1005 | 13 | 2120 | 0.978–0.993 | clumped 30/30, genome-wide 975/988 |
| just-dna-seq/big_five_personality_snps | V5 (FinnGen R12) | 0 | 0 | 0 | 866 | – |  |
| just-dna-seq/big_five_personality_snps | V5 (Pan-UKB) | 701 | 701 | 0 | 867 | 0.995–1.000 | Neuroticism 701/701 |
| just-dna-seq/cancer | V7 | 145664 | 145664 | 0 | 0 | 1.000–1.000 |  |
| just-dna-seq/cancer | V6 | 0 | 0 | 0 | 145664 | – |  |
| just-dna-seq/cancer | V5 (FinnGen R12) | 0 | 0 | 0 | 72832 | – |  |
| just-dna-seq/cancer | V5 (Pan-UKB) | 0 | 0 | 0 | 72832 | – |  |
| just-dna-seq/cardio | V7 | 123398 | 123398 | 0 | 129 | 1.000–1.000 |  |
| just-dna-seq/cardio | V6 | 0 | 0 | 0 | 123527 | – |  |
| just-dna-seq/cardio | V5 (FinnGen R12) | 0 | 0 | 0 | 61828 | – |  |
| just-dna-seq/cardio | V5 (Pan-UKB) | 0 | 0 | 0 | 61828 | – |  |
| just-dna-seq/coronary | V7 | 81 | 81 | 0 | 0 | 0.955–1.000 |  |
| just-dna-seq/coronary | V6 | 0 | 0 | 0 | 81 | – |  |
| just-dna-seq/coronary | V5 (FinnGen R12) | 0 | 0 | 0 | 27 | – |  |
| just-dna-seq/coronary | V5 (Pan-UKB) | 0 | 0 | 0 | 27 | – |  |
| just-dna-seq/lipidmetabolism | V7 | 45 | 45 | 0 | 0 | 0.921–1.000 |  |
| just-dna-seq/lipidmetabolism | V6 | 0 | 0 | 0 | 45 | – |  |
| just-dna-seq/lipidmetabolism | V5 (FinnGen R12) | 0 | 0 | 0 | 15 | – |  |
| just-dna-seq/lipidmetabolism | V5 (Pan-UKB) | 0 | 0 | 0 | 15 | – |  |
| just-dna-seq/longevitymap | V7 | 513 | 513 | 0 | 0 | 0.993–1.000 |  |
| just-dna-seq/longevitymap | V6 | 17 | 16 | 1 | 252 | 0.730–0.990 | clumped 16/17, genome-wide 0/0 |
| just-dna-seq/longevitymap | V5 (FinnGen R12) | 0 | 0 | 0 | 171 | – |  |
| just-dna-seq/longevitymap | V5 (Pan-UKB) | 0 | 0 | 0 | 171 | – |  |
| just-dna-seq/pathogenic | V7 | 616858 | 616858 | 0 | 1771 | 1.000–1.000 |  |
| just-dna-seq/pathogenic | V6 | 0 | 0 | 0 | 618629 | – |  |
| just-dna-seq/pathogenic | V5 (FinnGen R12) | 0 | 0 | 0 | 309394 | – |  |
| just-dna-seq/pathogenic | V5 (Pan-UKB) | 0 | 0 | 0 | 309394 | – |  |
| just-dna-seq/pharmgkb | V7 | 0 | 0 | 0 | 1 | – |  |
| just-dna-seq/pharmgkb | V6 | 0 | 0 | 0 | 1 | – |  |
| just-dna-seq/pharmgkb | V5 (FinnGen R12) | 0 | 0 | 0 | 1 | – |  |
| just-dna-seq/pharmgkb | V5 (Pan-UKB) | 0 | 0 | 0 | 1 | – |  |
| just-dna-seq/skin_looks | V7 | 1047 | 1047 | 0 | 0 | 0.996–1.000 |  |
| just-dna-seq/skin_looks | V6 | 64 | 64 | 0 | 401 | 0.943–1.000 | clumped 64/64, genome-wide 0/0 |
| just-dna-seq/skin_looks | V5 (FinnGen R12) | 0 | 0 | 0 | 349 | – |  |
| just-dna-seq/skin_looks | V5 (Pan-UKB) | 0 | 0 | 0 | 349 | – |  |
| just-dna-seq/sleep_rhythm_quirks | V7 | 1155 | 1155 | 0 | 0 | 0.997–1.000 |  |
| just-dna-seq/sleep_rhythm_quirks | V6 | 0 | 0 | 0 | 703 | – | clumped 0/0, genome-wide 0/0 |
| just-dna-seq/sleep_rhythm_quirks | V5 (FinnGen R12) | 80 | 64 | 16 | 76 | 0.700–0.873 | Insomnia 39/55, Restless legs 25/25 |
| just-dna-seq/sleep_rhythm_quirks | V5 (Pan-UKB) | 283 | 283 | 0 | 77 | 0.987–1.000 | Ambidexterity 4/4, Insomnia 56/56, Left-handedness 34/34, Napping 114/114, Walking pace 75/75 |
| just-dna-seq/superhuman | V7 | 93 | 93 | 0 | 12 | 0.960–1.000 |  |
| just-dna-seq/superhuman | V6 | 0 | 0 | 0 | 105 | – |  |
| just-dna-seq/superhuman | V5 (FinnGen R12) | 0 | 0 | 0 | 80 | – |  |
| just-dna-seq/superhuman | V5 (Pan-UKB) | 0 | 0 | 0 | 80 | – |  |
| just-dna-seq/thrombophilia | V7 | 666 | 666 | 0 | 0 | 0.994–1.000 |  |
| just-dna-seq/thrombophilia | V6 | 0 | 0 | 0 | 230 | – | clumped 0/0, genome-wide 0/0 |
| just-dna-seq/thrombophilia | V5 (FinnGen R12) | 0 | 0 | 0 | 222 | – |  |
| just-dna-seq/thrombophilia | V5 (Pan-UKB) | 0 | 0 | 0 | 222 | – |  |
| just-dna-seq/vo2max | V7 | 39 | 39 | 0 | 0 | 0.910–1.000 |  |
| just-dna-seq/vo2max | V6 | 0 | 0 | 0 | 39 | – |  |
| just-dna-seq/vo2max | V5 (FinnGen R12) | 0 | 0 | 0 | 13 | – |  |
| just-dna-seq/vo2max | V5 (Pan-UKB) | 0 | 0 | 0 | 13 | – |  |
| ksuha-dna/placebo_response_claude | V7 | 9 | 9 | 0 | 0 | 0.701–1.000 |  |
| ksuha-dna/placebo_response_claude | V6 | 0 | 0 | 0 | 9 | – |  |
| ksuha-dna/placebo_response_claude | V5 (FinnGen R12) | 0 | 0 | 0 | 3 | – |  |
| ksuha-dna/placebo_response_claude | V5 (Pan-UKB) | 0 | 0 | 0 | 3 | – |  |
| ksuha-dna/placebo_response_research | V7 | 9 | 9 | 0 | 0 | 0.701–1.000 |  |
| ksuha-dna/placebo_response_research | V6 | 0 | 0 | 0 | 9 | – |  |
| ksuha-dna/placebo_response_research | V5 (FinnGen R12) | 0 | 0 | 0 | 3 | – |  |
| ksuha-dna/placebo_response_research | V5 (Pan-UKB) | 0 | 0 | 0 | 3 | – |  |
| winternewt/adhd_gwas_loci | V7 | 81 | 81 | 0 | 0 | 0.955–1.000 |  |
| winternewt/adhd_gwas_loci | V6 | 0 | 0 | 0 | 81 | – |  |
| winternewt/adhd_gwas_loci | V5 (FinnGen R12) | 0 | 0 | 0 | 27 | – |  |
| winternewt/adhd_gwas_loci | V5 (Pan-UKB) | 0 | 0 | 0 | 27 | – |  |

## Disagreements

- **antonkulaga/big_five_personality_snps, V6**: 30 of 273; each listed in the JSON under `disagreements`.
- **antonkulaga/big_five_personality_snps, V5 (Pan-UKB)**: 26 of 268; each listed in the JSON under `disagreements`.
- **antonkulaga/risk_impulsivity_snps, V5 (Pan-UKB)**: 1 of 3; each listed in the JSON under `disagreements`.
- **just-dna-seq/big_five_personality_snps, V6**: 13 of 1018; each listed in the JSON under `disagreements`.
- **just-dna-seq/longevitymap, V6**: 1 of 17; each listed in the JSON under `disagreements`.
- **just-dna-seq/sleep_rhythm_quirks, V5 (FinnGen R12)**: 16 of 80; each listed in the JSON under `disagreements`.
