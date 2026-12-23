# Adoption ledger: just-dna-format, compiler and enricher 0.12 (0.12.0 to 0.12.3)

Upstream note: just-dna-compiler `docs/history/INTEGRATION_0_12.md` (read at its `main`, 2026-12-23), § 2 and § 3
"just-dna-lite" and "just-dna-pipelines", plus its 0.12.3 section. Built by the twin's side (Anton): floors in
95d5a6e (format, compiler, enricher `>=0.12.1`, registry `>=0.39.0`), lock 0.12.3 in 7b7928d. Ledger kept by
`lead-winternewt` under D9.

| # | Upstream item | State | Where |
|---|---|---|---|
| 1 | Raise the floors together, format first; `uv lock` with them (§ 2 order 1 to 3; § 3 lite 1) | adopted | 95d5a6e; `tests/test_format_0_6.py` set equalities, registry tests |
| 2 | Old-reader breaks: new warning codes in `warnings_summary` (§ 1) | adopted | by row 1: the format floor is the reader's vocabulary |
| 3 | Ask `needs_recompile` / `needs_rederive` for the modules served (§ 2 order 4; § 3 lite 2) | not applicable | this repository serves modules the store's authors compile; it recompiles none. The v1-port rebuilds are republished on the maintainer's call (CLAUDE.md, "Building and releasing modules") |
| 4 | Pull the ClinVar snapshot with citation roles before drafting panels (§ 2 order 5; change 5, RM495, RM517) | not applicable | `v1_port/clinvar_panel.py` drafts with `max_citations=0` and writes its own `studies.csv` |
| 5 | `dbsnp_history_cache` on `enrich()` (change 1, RM514) | not applicable | we host no dbSNP history lane |
| 6 | `rsid_status` may carry `rsid_retracted_but_placed` (change 2, RM546) | not applicable | read only by an audit script under `docs/longevitymap_v2/audit/` |
| 7 | `resolution.csv` `authority` gains `dbsnp` (change 3, RM519) | not applicable | no code here branches on `authority` |
| 8 | `not_asked` apart from `no_record` in the ClinVar cross-check (change 4, C1; § 3 pipelines 2) | not applicable | nothing here reads `clin_sig_comparison` |
| 9 | Import `REFSEQ_GRCh38` from the format, not `just_dna_enricher._refseq` (change 6, RM516) | not applicable | never imported here |
| 10 | Prediction models: `model_terms` + `meta` (change 7, RM542; § 3 lite 3) | adopted | 407c9bc (RM24, `annotation/model_caller.py`); `just-dna-pipelines/tests/test_model_caller.py` |
| 11 | A bound PGS Catalog score (`pgs.parquet` + `catalog_score_terms.parquet`) | adopted | 407c9bc: such a model is `not_assessed`, scored as a polygenic score by `module_prs` |
| 12 | `match_rate_floor` deprecated for writers (change 8, D15) | not applicable | we never write `pgs.csv`; `module_prs` still honours a stated floor |
| 13 | Wrapped enricher CLI gains `--dbsnp-history-cache`, `--vcv-xml` and the other new flags (§ 3 pipelines 1) | adopted | `pipelines enrich` mounts `just_dna_enricher.cli` whole (`just_dna_pipelines/cli.py`), so the lock brings them |
| 14 | 0.12.3: duckdb 2 supported (RM629) | decided against, for now | 7b7928d: "duckdb stays 1.5.6"; every process sharing a cache must move together |
| 15 | 0.12.3: `resolution.csv` re-derive (RM631) | not applicable | as row 3 |

Every row is filled; nothing here is open.
