# Module validation on production, 2026-12-28

V7 (known-answer genomes), V6 (direction against PGS Catalog weights) and V5 (direction in FinnGen R12 and Pan-UKB) on
all 25 modules of the namespace just-dna-seq, at the versions the production registry
(https://module-registry.just-dna.life) served on 2026-12-28. Each was downloaded and verified against its digest. Code: commit
`75a2273b` for V7 and V6, `c0d3e41b` for V5; `7cad2cc8` for all three on heart_vessels, metabolism_kidneys, thrombophilia
and cancer_risk, which were published or updated later that day (the matching engine is the same in all three commits). What each check shows and does not show: [`docs/VALIDATION.md`](../VALIDATION.md).
FinnGen by condition, with effect sizes: [`finngen_2026-12-28.md`](finngen_2026-12-28.md). The run before this one:
[`production_2026-12-22.md`](production_2026-12-22.md).

**In short**

- **V7:** the engine found 908,417 of 908,417 authored genotypes, none was lost or mismatched.
- **V6:** 25,844 of 27,221 comparisons with PGS Catalog scores point the same way. One effect is compared with every score that
  holds it, so these are comparisons, not separate effects.
- **V5:** in FinnGen, 849 of 892 effects point the same way where no source study used FinnGen.

n counts the comparisons made; *unknown* counts those that could not be made, with the reasons in
`production_2026-12-28.json`. The interval is the 95% Wilson interval on agreeing / n. A V5 row is left out where nothing could
be compared.

## Modules

| module | version | digest |
|---|---|---|
| big_five_personality_snps | 3.2.21 | `sha256:8dc467b30995…` |
| bodybuilding | 2.0.10 | `sha256:6c13f14ea1c5…` |
| bones_joints_pain | 0.1.10 | `sha256:54b609fe5cba…` |
| brain_ageing | 0.1.5 | `sha256:2bbdf13561db…` |
| cancer | 2.1.4 | `sha256:1157e98306cf…` |
| cancer_risk | 0.1.1 | `sha256:91ae15363c47…` |
| cardio | 2.1.4 | `sha256:cdbfcf21d0bf…` |
| cognitive_intelligence | 3.0.7 | `sha256:20e54f03971d…` |
| coronary | 2.4.18 | `sha256:1067933c1d6a…` |
| drug_response | 0.2.2 | `sha256:08aa138fe9dd…` |
| eyes_ears | 0.3.12 | `sha256:b6633580f39b…` |
| gut_liver_teeth | 0.3.15 | `sha256:fe7da0f83d50…` |
| heart_vessels | 0.1.6 | `sha256:2bf5ae1d765a…` |
| lactose_tolerance | 2.0.5 | `sha256:e79601884e75…` |
| lipidmetabolism | 3.0.15 | `sha256:d2407ecc60c2…` |
| longevitymap | 3.1.0 | `sha256:96a9c3a96c4c…` |
| metabolism_kidneys | 0.1.5 | `sha256:9aaa719ef9d9…` |
| pathogenic | 2.0.4 | `sha256:f047498ccc0c…` |
| pharmgkb | 1.0.7 | `sha256:0acb2177c222…` |
| skin_looks | 0.4.13 | `sha256:3f8491d4b358…` |
| sleep_rhythm_quirks | 1.0.19 | `sha256:50f5d33c2434…` |
| statin_response | 0.3.9 | `sha256:f6b2dd925f6a…` |
| superhuman | 2.4.7 | `sha256:60c139b10a4f…` |
| thrombophilia | 3.0.14 | `sha256:b61b247b648b…` |
| vo2max | 3.0.8 | `sha256:2236a9a0bc1b…` |

## Results

| module | check | n | agreeing | disagreeing | unknown | 95% interval | note |
|---|---|---|---|---|---|---|---|
| big_five_personality_snps | V7 | 4704 | 4704 | 0 | 0 | 0.999–1.000 |  |
| big_five_personality_snps | V6 | 1018 | 1005 | 13 | 2120 | 0.978–0.993 | clumped 30/30, genome-wide 975/988 |
| big_five_personality_snps | V5, Pan-UKB, overlapping | 716 | 716 | 0 | 852 | 0.995–1.000 | Loneliness 2/2, Mood instability 2/2, Neuroticism 706/706, Wellbeing 6/6 |
| bodybuilding | V7 | 732 | 732 | 0 | 0 | 0.995–1.000 |  |
| bodybuilding | V6 | 0 | 0 | 0 | 262 | – |  |
| bones_joints_pain | V7 | 2295 | 2295 | 0 | 0 | 0.998–1.000 |  |
| bones_joints_pain | V6 | 0 | 0 | 0 | 1272 | – |  |
| bones_joints_pain | V5, FinnGen R12, independent | 201 | 193 | 8 | 172 | 0.923–0.980 | Dupuytren's disease 80/81, Migraine 108/115, Trigger finger 5/5 |
| bones_joints_pain | V5, FinnGen R12, source includes FinnGen | 101 | 101 | 0 | 165 | 0.963–1.000 | Broken forearm 50/50, Carpal tunnel syndrome 51/51 |
| bones_joints_pain | V5, FinnGen R12, not settled | 289 | 289 | 0 | 167 | 0.987–1.000 | Osteoarthritis 94/94, Osteoarthritis of the hip 108/108, Osteoarthritis of the knee 87/87 |
| brain_ageing | V7 | 636 | 636 | 0 | 0 | 0.994–1.000 |  |
| brain_ageing | V6 | 64 | 62 | 2 | 337 | 0.893–0.991 | clumped 2/2, genome-wide 60/62 |
| brain_ageing | V5, FinnGen R12, independent | 36 | 32 | 4 | 73 | 0.747–0.956 | Parkinson's disease 32/36 |
| brain_ageing | V5, FinnGen R12, source includes FinnGen | 97 | 97 | 0 | 72 | 0.962–1.000 | Alzheimer's disease 88/88, Parkinson's disease 9/9 |
| brain_ageing | V5, FinnGen R12, not settled | 5 | 4 | 1 | 71 | 0.376–0.964 | Stroke from a clot in the heart 4/5 |
| cancer | V7 | 145664 | 145664 | 0 | 0 | 1.000–1.000 |  |
| cancer | V6 | 0 | 0 | 0 | 145664 | – |  |
| cancer_risk | V7 | 120 | 120 | 0 | 0 | 0.969–1.000 |  |
| cancer_risk | V6 | 1 | 0 | 1 | 39 | 0.000–0.793 | clumped 0/1, genome-wide 0/0 |
| cancer_risk | V5, FinnGen R12, source includes FinnGen | 39 | 39 | 0 | 1 | 0.910–1.000 | Prostate cancer 39/39 |
| cardio | V7 | 123398 | 123398 | 0 | 129 | 1.000–1.000 |  |
| cardio | V6 | 0 | 0 | 0 | 123527 | – |  |
| cognitive_intelligence | V7 | 75 | 75 | 0 | 0 | 0.951–1.000 |  |
| cognitive_intelligence | V6 | 0 | 0 | 0 | 75 | – |  |
| coronary | V7 | 1053 | 1053 | 0 | 0 | 0.996–1.000 |  |
| coronary | V6 | 3651 | 3519 | 132 | 676 | 0.957–0.969 | clumped 293/302, genome-wide 3226/3349 |
| coronary | V5, FinnGen R12, independent | 337 | 329 | 8 | 14 | 0.954–0.988 | Coronary heart disease 329/337 |
| drug_response | V7 | 0 | 0 | 0 | 1 | – |  |
| drug_response | V6 | 0 | 0 | 0 | 1 | – |  |
| eyes_ears | V7 | 1926 | 1926 | 0 | 0 | 0.998–1.000 |  |
| eyes_ears | V6 | 293 | 293 | 0 | 490 | 0.987–1.000 | clumped 194/194, genome-wide 99/99 |
| eyes_ears | V5, FinnGen R12, independent | 33 | 30 | 3 | 453 | 0.764–0.969 | Keratoconus 30/33 |
| eyes_ears | V5, FinnGen R12, source includes FinnGen | 151 | 150 | 1 | 455 | 0.963–0.999 | Glaucoma 118/119, Otosclerosis 26/26, Vertigo 6/6 |
| eyes_ears | V5, FinnGen R12, not settled | 1 | 1 | 0 | 453 | 0.206–1.000 | Glaucoma 1/1 |
| gut_liver_teeth | V7 | 1785 | 1785 | 0 | 0 | 0.998–1.000 |  |
| gut_liver_teeth | V6 | 10 | 10 | 0 | 926 | 0.723–1.000 | clumped 10/10, genome-wide 0/0 |
| gut_liver_teeth | V5, FinnGen R12, independent | 155 | 152 | 3 | 180 | 0.945–0.993 | Barrett's oesophagus 16/17, Haemorrhoids 97/99, Irritable bowel syndrome 5/5, Primary biliary cholangitis 34/34 |
| gut_liver_teeth | V5, FinnGen R12, source includes FinnGen | 257 | 257 | 0 | 178 | 0.985–1.000 | Diverticular disease 131/131, Gallstones 55/55, Groin hernia 71/71 |
| heart_vessels | V7 | 459 | 459 | 0 | 0 | 0.992–1.000 |  |
| heart_vessels | V6 | 1786 | 1659 | 127 | 204 | 0.916–0.940 | clumped 105/105, genome-wide 1554/1681 |
| heart_vessels | V5, FinnGen R12, source includes FinnGen | 39 | 39 | 0 | 114 | 0.910–1.000 | Atrial fibrillation 39/39 |
| lactose_tolerance | V7 | 18 | 18 | 0 | 0 | 0.824–1.000 |  |
| lactose_tolerance | V6 | 0 | 0 | 0 | 18 | – |  |
| lipidmetabolism | V7 | 3183 | 3183 | 0 | 0 | 0.999–1.000 |  |
| lipidmetabolism | V6 | 17970 | 16934 | 1036 | 1539 | 0.939–0.946 | clumped 1118/1119, genome-wide 15816/16851 |
| lipidmetabolism | V5, FinnGen R12, independent | 2 | 2 | 0 | 1059 | 0.342–1.000 | Coronary heart disease 2/2 |
| longevitymap | V7 | 513 | 513 | 0 | 0 | 0.993–1.000 |  |
| longevitymap | V6 | 17 | 16 | 1 | 252 | 0.730–0.990 | clumped 16/17, genome-wide 0/0 |
| metabolism_kidneys | V7 | 1329 | 1329 | 0 | 0 | 0.997–1.000 |  |
| metabolism_kidneys | V6 | 2347 | 2282 | 65 | 446 | 0.965–0.978 | clumped 209/211, genome-wide 2073/2136 |
| metabolism_kidneys | V5, FinnGen R12, source includes FinnGen | 55 | 55 | 0 | 348 | 0.935–1.000 | Kidney stones 55/55 |
| metabolism_kidneys | V5, FinnGen R12, not settled | 40 | 40 | 0 | 348 | 0.912–1.000 | Type 2 diabetes 40/40 |
| pathogenic | V7 | 616852 | 616852 | 0 | 1779 | 1.000–1.000 |  |
| pathogenic | V6 | 0 | 0 | 0 | 618633 | – |  |
| pharmgkb | V7 | 0 | 0 | 0 | 1 | – |  |
| pharmgkb | V6 | 0 | 0 | 0 | 1 | – |  |
| skin_looks | V7 | 1278 | 1278 | 0 | 0 | 0.997–1.000 |  |
| skin_looks | V6 | 64 | 64 | 0 | 478 | 0.943–1.000 | clumped 64/64, genome-wide 0/0 |
| skin_looks | V5, FinnGen R12, independent | 45 | 45 | 0 | 200 | 0.921–1.000 | Melanoma 45/45 |
| skin_looks | V5, FinnGen R12, source includes FinnGen | 99 | 98 | 1 | 201 | 0.945–0.998 | Acne 22/23, Actinic keratosis 76/76 |
| skin_looks | V5, FinnGen R12, not settled | 81 | 81 | 0 | 200 | 0.955–1.000 | Eczema 81/81 |
| sleep_rhythm_quirks | V7 | 1155 | 1155 | 0 | 0 | 0.997–1.000 |  |
| sleep_rhythm_quirks | V6 | 0 | 0 | 0 | 703 | – |  |
| sleep_rhythm_quirks | V5, FinnGen R12, independent | 80 | 64 | 16 | 80 | 0.700–0.873 | Insomnia 39/55, Restless legs 25/25 |
| sleep_rhythm_quirks | V5, Pan-UKB, overlapping | 279 | 279 | 0 | 81 | 0.986–1.000 | Insomnia 56/56, Left-handedness 34/34, Napping 114/114, Walking pace 75/75 |
| statin_response | V7 | 27 | 27 | 0 | 0 | 0.875–1.000 |  |
| statin_response | V6 | 0 | 0 | 0 | 27 | – |  |
| superhuman | V7 | 93 | 93 | 0 | 12 | 0.960–1.000 |  |
| superhuman | V6 | 0 | 0 | 0 | 105 | – |  |
| thrombophilia | V7 | 666 | 666 | 0 | 0 | 0.994–1.000 |  |
| thrombophilia | V6 | 0 | 0 | 0 | 302 | – |  |
| thrombophilia | V5, FinnGen R12, independent | 3 | 2 | 1 | 75 | 0.208–0.939 | Blood clots in the veins 2/3 |
| thrombophilia | V5, FinnGen R12, source includes FinnGen | 49 | 47 | 2 | 76 | 0.863–0.989 | Blood clots in the veins 47/49 |
| thrombophilia | V5, FinnGen R12, not settled | 90 | 90 | 0 | 79 | 0.959–1.000 | Blood clots in the veins 90/90 |
| vo2max | V7 | 456 | 456 | 0 | 0 | 0.992–1.000 |  |
| vo2max | V6 | 0 | 0 | 0 | 182 | – |  |

V5 compared nothing for these modules, whose traits have no endpoint of the same meaning in the list of the two cohorts: bodybuilding, cancer, cardio, cognitive_intelligence, drug_response, lactose_tolerance, longevitymap, pathogenic, pharmgkb, statin_response, superhuman, vo2max.

## Disagreements

- **big_five_personality_snps, V6:** 13 of 1018 comparisons; 1 of 188 effects disagree with every score, 8 with some. 13 listed in the JSON.
- **brain_ageing, V6:** 2 of 64 comparisons; 0 of 8 effects disagree with every score, 2 with some. 2 listed in the JSON.
- **cancer_risk, V6:** 1 of 1 comparisons; 1 of 1 effects disagree with every score, 0 with some. 1 listed in the JSON. It is rs5759167 in PGS003419, which gives the letter T a weight of +0.83. That is probably an odds ratio stored as a beta, and then the two would agree; this was not confirmed.
- **coronary, V6:** 132 of 3651 comparisons; 6 of 311 effects disagree with every score, 87 with some. 132 listed in the JSON.
- **heart_vessels, V6:** 127 of 1786 comparisons; 1 of 120 effects disagree with every score, 56 with some. 127 listed in the JSON.
- **lipidmetabolism, V6:** 1036 of 17970 comparisons; 8 of 1008 effects disagree with every score, 374 with some. 1036 listed in the JSON.
- **longevitymap, V6:** 1 of 17 comparisons; 1 of 17 effects disagree with every score, 0 with some. 1 listed in the JSON.
- **metabolism_kidneys, V6:** 65 of 2347 comparisons; 0 of 156 effects disagree with every score, 33 with some. 65 listed in the JSON.
- **V5:** listed by condition in the FinnGen document, each row in the JSON.
