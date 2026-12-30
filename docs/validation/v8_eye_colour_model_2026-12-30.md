# Eye colour model against self-reported eye colour: Harvard Personal Genome Project

**The app gives none of the 43 people an eye colour from this model.** It needs all five places, and no file has a record at
all five. If a missing record is read as two reference letters, the model names the reported class for 26 of 40 people
(95 % interval 0.495 to 0.779).

**Model.** just-dna-curation's refitted eye model (`modules/skin_looks/colour_model/model_terms.csv`, commit b7e4d5c8e): five
places, three classes. It was compiled locally for this comparison, read by `annotation/model_caller.py`, and published
nowhere. It was fitted and tested on openSNP people. Nobody checked whether some of them also joined this project.

**People.** 43 people who published a whole genome and a survey answer (CC0). Their files were called on hg19, list only
differences from the reference, and are lifted to GRCh38 by the app. The app infers no missing place from a lifted file.

**Classes.** curation's own rule (`colour_labels.py`), written before its model: blue or grey is blue, brown or amber is brown,
and any answer with green or hazel, or with both blue and brown, is intermediate.

## Places the files have a record at

| Place | People of 43 |
|---|---|
| rs12913832 (HERC2) | 39 |
| rs16891982 (SLC45A2) | 39 |
| rs12896399 (near SLC24A4) | 24 |
| rs1393350 (TYR) | 22 |
| rs1800407 (OCA2) | 6 |

## What the model would say if a missing record meant two reference letters

This is not what the app does. 3 people are left out: 2 because a call at a place was set aside by the quality filter; 1 because the file names no assembly.

| Reported class | People | Model: blue | Model: intermediate | Model: brown | Agreement, 95 % interval |
|---|---|---|---|---|---|
| blue | 8 | 6 | 1 | 1 | 0.409 to 0.929 |
| intermediate | 19 | 5 | 8 | 6 | 0.231 to 0.637 |
| brown | 13 | 0 | 1 | 12 | 0.667 to 0.986 |

Curation's own test on 497 openSNP people gave 88 % for blue, 36 % for intermediate and 86 % for brown, 67 % in all. The
numbers here are small and agree with that: brown and blue are mostly named, and the middle class is often missed.

**What would give a real test:** 318 people of the project have a chip file and an eye-colour answer, and chips record places
with two reference letters too. Their files were not reachable on 24 December 2026, when the project's listing site was down.

`v8_eye_colour_model_2026-12-30.json` holds each person's answer, readings and probabilities.
