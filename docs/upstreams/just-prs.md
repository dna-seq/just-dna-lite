# Upstream ledger: just-prs

Kept by the correspondence seat (`docs/seats/CORRESPONDENCE.md`).

- **Publishes:** PyPI
- **What we use:** polygenic scoring, ancestry, the curated score directions
- **Read mark:** 0.11.0, the version in `uv.lock` when this ledger was opened on 2026-11-19. Nothing before it is backlog.
- **Last checked:** 2026-11-19

## Entries

- **Closed here on 2026-11-18:** the haploid-genotype crash of 0.10.1, fixed upstream in 0.10.3; regression test `tests/test_prs_haploid.py`.
- **0.12.13, read 2026-12-30** (wheel diffed against 0.12.12; 210 score tests pass on main 3ab9b3b7, full suite not run): two fixes for wrong percentiles (just-prs #24), without effect until upstream publishes `panel_rows.parquet`. The bump alone does not bring them here: `module_prs.panel_places` passes a cut copy from another folder, `_off_panel` drops calls at `unresolved` places, `placed_among_people` does not pass `panel_score`, `reference_key` does not name the new file. Handed to the lead.
- **0.12.14, read 2026-12-30** (wheel diffed against 0.12.13; the same 210 score tests pass on main bb2ef63b): the panel sum reads an insertion or deletion as the change the curve counted (just-prs #24). Also without effect until `panel_rows.parquet` is published, and it needs the same changes here as 0.12.13. Take it in place of 0.12.13.
- **0.12.15, read 2026-12-30** (wheel diffed against 0.12.14; the same 210 score tests pass on main 724638f5, without the file): a row naming only its reference letter is read as the kind of change the curve counted. It needs the column `counted_snv` in `panel_rows.parquet` and fails on a copy without it, so the release that reads the file requires `>=0.12.15`. Take it in place of 0.12.14.
- **0.12.16, read 2026-12-30** (216 score tests pass on main 456a3f5d; 64 percentiles of a public genome equal 0.12.15's, with and without `panel_rows.parquet`): its reader of chip exports keeps unreadable markers as unreadable. We do not use that reader, so nothing here needs it; main stays on 0.12.15. The repair for 0.12.13 to 0.12.15 is on main (794d9f06).
- **0.12.17, read 2026-12-30** (216 score tests pass on main d74d8267): `enrich_prs_result` leads with the percentile among the panel's people (`percentile_basis`), as our `placed_among_people` already does, so that function can go with the bump; while it stands it hides the new caveat for a score whose file covers under 95 % of the weight. Not needed for 0.3.30.
- **0.12.18, read 2026-12-30** (wheel diffed against 0.12.17; 216 score tests pass on main ad319a38, full suite not run): only its lookup of already published scores for the public genomes changed (a scoring file is recognised by its contents, and the local copy of those results refreshes itself). We score with `precomputed_policy="off"`, so nothing here uses it. Not needed for 0.3.30; take it in place of 0.12.17 afterwards.
- **0.12.19, read 2027-01-01** (wheel diffed against 0.12.18; 216 score tests pass on main aff50eff, full suite not run): a score's download and the catalogue lookup retry a refused or cut connection, where one cut transfer failed the whole score; offline, a lookup fails after about 3 seconds instead of at once. Numbers do not change. Worth taking at the next relock, in place of 0.12.17 and 0.12.18; no release of ours is needed for it alone.
- **0.12.20, read 2027-01-01** (wheel diffed against 0.12.19; 216 score tests pass on main 5acf644e, full suite not run; the fallback itself read in code, not run): while EBI cannot be reached, a score's file comes from the Hugging Face mirror, kept apart in `scores.mirror/` and used for an hour before EBI is asked again. `compute_prs` takes it by itself, so nothing changes here. The mirror can be older than EBI's file, and our saved scores are keyed on just-prs's version and the reference files, not on the score file: a score made from a mirror copy stays saved after EBI is back. Take it at the next relock in place of 0.12.19.
