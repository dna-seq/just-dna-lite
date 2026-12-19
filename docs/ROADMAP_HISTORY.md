# Ended items from ROADMAP.md

## RM9 — Republish superhuman with the 0.8.9 compiler's indel fix
**Ended:** 2026-12-19 · canceled in c2b3365 (desk #65 closed on its default)

**State:** canceled: desk #65 closed unanswered on 2026-12-19, its default stands (nothing republished; the local 2.5.0 rebuild is kept, and a later republish starts from a fresh build with the compiler then in use) · **Owner:** lead

Upstream RM449: the published `superhuman@2.4.1` was compiled before an rsID row's indel genotype went
on one event. Rebuilt locally on 2026-11-19 with compiler 0.8.9 (gitignored, `data/interim/v1_port/`):
spec version 2.5.0, all 118 positions resolved, `rs766212849` on one event (2:166278198, a 5-base
deletion). Republishing is the maintainer's. Not ours: the published `thrombophilia@2.0.1` that
RM449 also names; this repository builds thrombophilia as the 1.1.0 port of 9 positions, which lacks
the named row. The local Ensembl cache was an unfinished pull (chromosomes 9, MT, X, Y missing) and
completed during the rebuild (14 GB, moved off the home quota on 2026-11-20).

