# Module validation on production, 2026-12-22

V7 (known-answer genomes), V6 (direction against PGS Catalog weights) and V5 (direction replicated in FinnGen R12 and
Pan-UKB) run by `uv run pipelines validate-module DIR... --checks v7,v6,v5 --json` on the 19 default modules
(`modules.yaml` `default_modules`) at the version the production registry (`https://module-registry.just-dna.life`)
served on 2026-12-22, each downloaded and verified against its digest (`verify_manifest`, registry policy). Report code:
commit `cc008b8`. What each check does: CLAUDE.md, "Report", `validate-module`. The earlier run on all 27 production
modules, at the versions of 18 December, is `production_2026-12-18.md`.

n counts the comparisons made; *unknown* counts those not assessed (no coordinates, no PGS Catalog score for the
trait, no public cohort, a lookup that did not compare), with the reasons per module in
`production_2026-12-22.json` (the per-comparison rows of V6 are left out of it for size; its disagreements are all kept). The Wilson interval is the 95% interval on agreeing / n. A module of another lead
family (drug_response's phenotype calls, pharmgkb's drug rows) is not assessed by V7.

## Modules

| module | version | digest |
|---|---|---|
| just-dna-seq/big_five_personality_snps | 3.2.9 | `sha256:72810e957ee0…` |
| just-dna-seq/bodybuilding | 2.0.2 | `sha256:2280224017b0…` |
| just-dna-seq/cancer | 2.1.1 | `sha256:9e15abeb8db8…` |
| just-dna-seq/cardio | 2.1.1 | `sha256:1c9130ed012d…` |
| just-dna-seq/coronary | 2.4.3 | `sha256:3d2f7edfea5f…` |
| just-dna-seq/drug_response | 0.1.1 | `sha256:b52f298a300b…` |
| just-dna-seq/eyes_ears | 0.3.1 | `sha256:da262c32d7bc…` |
| just-dna-seq/gut_liver_teeth | 0.3.4 | `sha256:ef52ee7db5bb…` |
| just-dna-seq/lactose_tolerance | 2.0.2 | `sha256:46c2118a92cd…` |
| just-dna-seq/lipidmetabolism | 3.0.7 | `sha256:8628840528ac…` |
| just-dna-seq/longevitymap | 3.0.2 | `sha256:7f0e52569fa6…` |
| just-dna-seq/pathogenic | 2.0.1 | `sha256:aaeab46eee18…` |
| just-dna-seq/pharmgkb | 1.0.4 | `sha256:6260ea6d8299…` |
| just-dna-seq/skin_looks | 0.4.4 | `sha256:dc1f72b472b0…` |
| just-dna-seq/sleep_rhythm_quirks | 1.0.9 | `sha256:482826740484…` |
| just-dna-seq/statin_response | 0.2.2 | `sha256:baa114899b92…` |
| just-dna-seq/superhuman | 2.4.4 | `sha256:997f3121d60b…` |
| just-dna-seq/thrombophilia | 3.0.3 | `sha256:1bf7121374f9…` |
| just-dna-seq/vo2max | 3.0.2 | `sha256:9223ea0b9b65…` |

## Results

| module | check | n | agreeing | disagreeing | unknown | Wilson 95% | note |
|---|---|---|---|---|---|---|---|
| just-dna-seq/big_five_personality_snps | V7 | 4704 | 4704 | 0 | 0 | 0.999–1.000 |  |
| just-dna-seq/big_five_personality_snps | V6 | 1018 | 1005 | 13 | 2120 | 0.978–0.993 | clumped 30/30, genome-wide 975/988 |
| just-dna-seq/big_five_personality_snps | V5 (FinnGen R12) | 0 | 0 | 0 | 866 | – |  |
| just-dna-seq/big_five_personality_snps | V5 (Pan-UKB) | 701 | 701 | 0 | 867 | 0.995–1.000 | Neuroticism 701/701 |
| just-dna-seq/bodybuilding | V7 | 732 | 732 | 0 | 0 | 0.995–1.000 |  |
| just-dna-seq/bodybuilding | V6 | 0 | 0 | 0 | 262 | – | clumped 0/0, genome-wide 0/0 |
| just-dna-seq/bodybuilding | V5 (FinnGen R12) | 0 | 0 | 0 | 244 | – |  |
| just-dna-seq/bodybuilding | V5 (Pan-UKB) | 0 | 0 | 0 | 244 | – |  |
| just-dna-seq/cancer | V7 | 145664 | 145664 | 0 | 0 | 1.000–1.000 |  |
| just-dna-seq/cancer | V6 | 0 | 0 | 0 | 145664 | – |  |
| just-dna-seq/cancer | V5 (FinnGen R12) | 0 | 0 | 0 | 72832 | – |  |
| just-dna-seq/cancer | V5 (Pan-UKB) | 0 | 0 | 0 | 72832 | – |  |
| just-dna-seq/cardio | V7 | 123398 | 123398 | 0 | 129 | 1.000–1.000 |  |
| just-dna-seq/cardio | V6 | 0 | 0 | 0 | 123527 | – |  |
| just-dna-seq/cardio | V5 (FinnGen R12) | 0 | 0 | 0 | 61828 | – |  |
| just-dna-seq/cardio | V5 (Pan-UKB) | 0 | 0 | 0 | 61828 | – |  |
| just-dna-seq/coronary | V7 | 1026 | 1026 | 0 | 0 | 0.996–1.000 |  |
| just-dna-seq/coronary | V6 | 3271 | 3164 | 107 | 638 | 0.961–0.973 | clumped 207/215, genome-wide 2957/3056 |
| just-dna-seq/coronary | V5 (FinnGen R12) | 0 | 0 | 0 | 342 | – |  |
| just-dna-seq/coronary | V5 (Pan-UKB) | 0 | 0 | 0 | 342 | – |  |
| just-dna-seq/drug_response | V7 | 0 | 0 | 0 | 1 | – |  |
| just-dna-seq/drug_response | V6 | 0 | 0 | 0 | 1 | – |  |
| just-dna-seq/drug_response | V5 (FinnGen R12) | 0 | 0 | 0 | 1 | – |  |
| just-dna-seq/drug_response | V5 (Pan-UKB) | 0 | 0 | 0 | 1 | – |  |
| just-dna-seq/eyes_ears | V7 | 1929 | 1929 | 0 | 0 | 0.998–1.000 |  |
| just-dna-seq/eyes_ears | V6 | 293 | 293 | 0 | 491 | 0.987–1.000 | clumped 194/194, genome-wide 99/99 |
| just-dna-seq/eyes_ears | V5 (FinnGen R12) | 0 | 0 | 0 | 643 | – |  |
| just-dna-seq/eyes_ears | V5 (Pan-UKB) | 0 | 0 | 0 | 643 | – |  |
| just-dna-seq/gut_liver_teeth | V7 | 1782 | 1782 | 0 | 6 | 0.998–1.000 |  |
| just-dna-seq/gut_liver_teeth | V6 | 10 | 10 | 0 | 926 | 0.723–1.000 | clumped 10/10, genome-wide 0/0 |
| just-dna-seq/gut_liver_teeth | V5 (FinnGen R12) | 0 | 0 | 0 | 596 | – |  |
| just-dna-seq/gut_liver_teeth | V5 (Pan-UKB) | 0 | 0 | 0 | 596 | – |  |
| just-dna-seq/lactose_tolerance | V7 | 18 | 18 | 0 | 0 | 0.824–1.000 |  |
| just-dna-seq/lactose_tolerance | V6 | 0 | 0 | 0 | 18 | – |  |
| just-dna-seq/lactose_tolerance | V5 (FinnGen R12) | 0 | 0 | 0 | 6 | – |  |
| just-dna-seq/lactose_tolerance | V5 (Pan-UKB) | 0 | 0 | 0 | 6 | – |  |
| just-dna-seq/lipidmetabolism | V7 | 3183 | 3183 | 0 | 0 | 0.999–1.000 |  |
| just-dna-seq/lipidmetabolism | V6 | 17972 | 16936 | 1036 | 1537 | 0.939–0.946 | clumped 1120/1121, genome-wide 15816/16851 |
| just-dna-seq/lipidmetabolism | V5 (FinnGen R12) | 0 | 0 | 0 | 1061 | – |  |
| just-dna-seq/lipidmetabolism | V5 (Pan-UKB) | 0 | 0 | 0 | 1061 | – |  |
| just-dna-seq/longevitymap | V7 | 513 | 513 | 0 | 0 | 0.993–1.000 |  |
| just-dna-seq/longevitymap | V6 | 17 | 16 | 1 | 252 | 0.730–0.990 | clumped 16/17, genome-wide 0/0 |
| just-dna-seq/longevitymap | V5 (FinnGen R12) | 0 | 0 | 0 | 171 | – |  |
| just-dna-seq/longevitymap | V5 (Pan-UKB) | 0 | 0 | 0 | 171 | – |  |
| just-dna-seq/pathogenic | V7 | 616852 | 616852 | 0 | 1779 | 1.000–1.000 |  |
| just-dna-seq/pathogenic | V6 | 0 | 0 | 0 | 618633 | – |  |
| just-dna-seq/pathogenic | V5 (FinnGen R12) | 0 | 0 | 0 | 309398 | – |  |
| just-dna-seq/pathogenic | V5 (Pan-UKB) | 0 | 0 | 0 | 309398 | – |  |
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
| just-dna-seq/statin_response | V7 | 27 | 27 | 0 | 0 | 0.875–1.000 |  |
| just-dna-seq/statin_response | V6 | 0 | 0 | 0 | 27 | – |  |
| just-dna-seq/statin_response | V5 (FinnGen R12) | 0 | 0 | 0 | 9 | – |  |
| just-dna-seq/statin_response | V5 (Pan-UKB) | 0 | 0 | 0 | 9 | – |  |
| just-dna-seq/superhuman | V7 | 93 | 93 | 0 | 12 | 0.960–1.000 |  |
| just-dna-seq/superhuman | V6 | 0 | 0 | 0 | 105 | – |  |
| just-dna-seq/superhuman | V5 (FinnGen R12) | 0 | 0 | 0 | 80 | – |  |
| just-dna-seq/superhuman | V5 (Pan-UKB) | 0 | 0 | 0 | 80 | – |  |
| just-dna-seq/thrombophilia | V7 | 666 | 666 | 0 | 0 | 0.994–1.000 |  |
| just-dna-seq/thrombophilia | V6 | 0 | 0 | 0 | 230 | – | clumped 0/0, genome-wide 0/0 |
| just-dna-seq/thrombophilia | V5 (FinnGen R12) | 0 | 0 | 0 | 222 | – |  |
| just-dna-seq/thrombophilia | V5 (Pan-UKB) | 0 | 0 | 0 | 222 | – |  |
| just-dna-seq/vo2max | V7 | 456 | 456 | 0 | 0 | 0.992–1.000 |  |
| just-dna-seq/vo2max | V6 | 0 | 0 | 0 | 182 | – | clumped 0/0, genome-wide 0/0 |
| just-dna-seq/vo2max | V5 (FinnGen R12) | 0 | 0 | 0 | 152 | – |  |
| just-dna-seq/vo2max | V5 (Pan-UKB) | 0 | 0 | 0 | 152 | – |  |

## Disagreements

- **just-dna-seq/big_five_personality_snps, V6**: 13 of 1018; each listed in the JSON under `disagreements`.
- **just-dna-seq/coronary, V6**: 107 of 3271; each listed in the JSON under `disagreements`.
- **just-dna-seq/lipidmetabolism, V6**: 1036 of 17972; each listed in the JSON under `disagreements`.
- **just-dna-seq/longevitymap, V6**: 1 of 17; each listed in the JSON under `disagreements`.
- **just-dna-seq/sleep_rhythm_quirks, V5 (FinnGen R12)**: 16 of 80; each listed in the JSON under `disagreements`.
