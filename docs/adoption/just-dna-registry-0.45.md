# Adoption ledger: just-dna-registry 0.45

Upstream note: just-dna-registry `docs/INTEGRATION_0_45.md`, read whole as a draft (a412900d, 2026-12-26); its § 4 (what changed since the
preview) and § 5 (known limits) read at the release commit 181d276 on 2026-12-27. **0.45.0 is on PyPI and on the test store since 2026-12-27**; production moved the same evening, and
both servers run 0.45.1 since 2026-12-28; the client's floor is 0.45.1. Ledger kept by `pm-winternewt` under D10; our code read at 00cb8084.

**Size: small.** Needed on the day: row 1, which is row 2 of the [format 0.15 ledger](just-dna-format-0.15.md). Rows 2 and 3 are small
and make a publish easier to understand. `correspondence-winternewt`'s probe on 55783fd found no fault for us.

| # | Upstream item | State | What it means here |
|---|---|---|---|
| 1 | Move to format 0.15 first, then to 0.45, server and clients together (§ 1) | **met**: 4e8d1206 (2026-12-28) | with [#68](https://github.com/dna-seq/just-dna-lite/issues/68) built, the floors can go up before production moves; without it, the hour production serves 0.15, never before. An installed 0.3.27 then loses the store, as 0.3.26 did, until a release on 0.15 is out: plan that release with the move |
| 2 | `422 species_unstated` where a module on an animal's assembly states no species (§ 1) | open, small | the new Catalog's publish and check show the store's raw answer with "HTTP 422" (`api/registry.py`, `_upstream_failure`), the old one "Publish failed: ..." (`webui/state.py`). Say instead which `species` to add, from `species_to_state`. `/validate` instead answers `valid: true` with the reason among its warnings, which our check already handles: it says the store would refuse the module and passes the warning on. We publish no animal module yet |
| 3 | `publish_notes` on a publish's answer: what the server rewrote, and each check that did not run (§ 2) | open, small, worth taking | our publish result says only whether the store recompiled the module. The notes are what an author wants to read there. `null` means not known, never "nothing to say". We write no publish answer to disk, so the warning about `manifest.json` does not touch us |
| 4 | Add `sv_extents.csv` to any own list of authored files (§ 1) | met | a publish sends the module's folder whole; the parquet lists are the compiler's own |
| 5 | CPIC's curation is free to use; its allele definitions are a separate, stricter row (§ 2) | for just-dna-curation | row 7 of the format 0.15 ledger. We draft nothing through the store |
| 6 | `GET /hint/eqtl`: is an allele linked to a gene's activity, was it tested, or is nothing known (§ 3) | not needed | the report reads the same GTEx data from this machine and already tells "tested" from "not tested" (`variant_expression.py`). Asking the server would send it a person's variants |
| 7 | `/check` and lane fields: `enrichment.subjects`, `partial_reason`, `table_terms`, `efo_traits`, `gwas-summary-stats` status, `variant_impact`, `errors_summary` (§ 1, § 2) | not applicable | our check shows the verdict, errors and warnings, and none of these fields |
| 8 | `diplotype_ambiguities` lists only pairs that differ in result, not in text (§ 2) | not applicable now | we do not read it (0.44 ledger, row 8); the rule itself is [#60](https://github.com/dna-seq/just-dna-lite/issues/60)'s |
| 9 | After the sweep a module may move one patch with nothing changed by its author (§ 5) | **met** 2026-12-28 | the sweep republished 38 of 38 modules and no signature moved (the registry's report); every installer trial since installed 19 of 19 defaults. As in 0.44: a fresh first start installs all 19 defaults, and a comparison of two people brings a behind sample up to date by itself |
| 10 | Since the preview (§ 4) and known limits (§ 5): `variant_impact` reasons, `gwas-summary-stats` reasons, a run's `seconds` for site admins, a deletion bound to its allele, CPIC's phenytoin defect | not applicable | our code reads none of these fields (searched 2026-12-27); the phenytoin defect is row 18 of the format 0.15 ledger, and our modules are clean |
| 11 | 0.45.2: patch, client surface unchanged; a logo is checked by its bytes | met | our own route already asks for PNG or JPEG by the bytes. Taken at the next relock |
