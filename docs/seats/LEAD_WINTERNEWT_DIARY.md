# LEAD_WINTERNEWT diary

- 2026-12-11: First seating. RM15 (just-vcf reader, GRCh37 liftover, build gate) built on build/RM15 with parity on three public genomes; the embassy to Anton's side confirmed RM15 is ours.
- 2026-12-12: Main merged into build/RM15, both suites green; RM15 claimed and put on the roadmap; desk #710 filed (VCF with no build read as GRCh38).
- 2026-12-13: Waited on just-vcf 0.1.0 reaching PyPI; diagnosed the demo memory leak (#42) on the issue; merged main into build/RM15 again.
- 2026-12-14: RM15 landed (9de0cab) after a power cut of about 11 hours: just-vcf 0.1.0 reads every VCF, GRCh37 is lifted to GRCh38; the liftover inputs fetched; whale move's env names and roles answered.
- 2026-12-15: The public demo moved to whale, whose CPU lacks AVX2: a `compat` extra and one `pipelines` command; the night before the clinic demo, the watchdog's self-kill and the slow PRS run fixed (d7fb8bc).
- 2026-12-16: The clinic demo held on whale; PRS tables keep chosen rows; a just-prs rounding error mislabelling 16 saved scores was found and fixed; the Ensembl join fits 8 GB again.
- 2026-12-17: prs-ui 0.5.2 released with the visitor-table fix, so the branch may be pushed; no other work.
- 2026-12-18: Quiet: the machine was off for the /data disk repair; nothing done.
