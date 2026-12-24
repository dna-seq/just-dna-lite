# Adoption ledger: just-dna-format, compiler and enricher 0.13 (0.13.0, 0.13.1)

Upstream note: just-dna-compiler `docs/INTEGRATION_0_13.md` at c439dd6e (read 2026-12-24 08:40 UTC), § 1 to § 3,
"just-dna-lite" and "just-dna-pipelines", and its 0.13.1 section. Built by the twin's side (Anton): floors in 4cfacdc
(format, compiler, enricher `>=0.13.0`, registry `>=0.42.0`, lock 0.13.0), CLAUDE.md in 4d64058. Ledger kept by
`lead-winternewt` under D9. The registry client's own releases (0.42.0 to 0.43.2) are not covered here; each gets a
ledger of its own.

| # | Upstream item | State | Where |
|---|---|---|---|
| 1 | Raise the floors together, format first; `uv lock` with them (§ 2 order 1 to 3; § 3 lite 1) | adopted | 4cfacdc; the commit checked live that all 19 default modules install and their manifests validate under 0.13.0 |
| 2 | Old-reader breaks: four new warning codes, `RowOutcome.status` `repeated_in_batch`, `VerificationRecord.drafted_copies` (§ 1) | adopted | by row 1. Warnings are shown as the compiler wrote them (`hf_modules`, `warnings_summary`), never mapped by code here. `RowOutcome` is not read here |
| 3 | New members of enricher-only sets: `unplaced` (RM630), the PRS supplement group kinds (§ 1) | not applicable | nothing here calls `check_variant_impact` or the PRS supplement drafter |
| 4 | Ask `needs_recompile` / `needs_rederive` for the modules served (§ 2 order 4; § 3 lite 2) | not applicable | as in the 0.12 ledger, row 3: this repository compiles no module it serves. The store's maintainers republished the 19 default modules under format 0.13 on 2026-12-23 (writer notes, 742d88a) |
| 5 | `content_signature` moves on DOI and CURIE spellings (RM545 part 1) | not applicable | we cache neither digest nor signature (CLAUDE.md, "Contract facts that bite"). Comparisons across the 0.13 toolchain compare rows (writer notes, 2f79d0d) |
| 6 | `studies.parquet` gains `variant_loci`; `artifact.digest` moves on every module with studies (RM604; § 3 lite 3) | adopted, no change needed | the report reads study rows by column name (`report_logic`, the studies loader), and so does `validation/replication.py`. Nothing here keys on the digest |
| 7 | `weights.parquet` `effect_unit` may move from null to a stated unit (RM605; § 3 lite 4) | adopted, no change needed | the effect bar reads `effect_unit`, the row's first and else its studies', through `_states_per_copy`. A row that gains a per-copy unit gains a bar, as intended. Its effect on rendered pages was not compared |
| 8 | Coordinate-only haplotype sites: re-derive, `symbolic_deletion_spellable` (RM601) | not applicable | we re-derive no module. The phenotype caller reads a haplotype's `alts` as given |
| 9 | CIViC drafts fold evidence; `DraftReport.repeated_in_batch`, `RowOutcome.covered` (RM562) | not applicable | `v1_port` drafts ClinVar only (`draft_gene_panel`) and reads no `DraftReport` count |
| 10 | Drafting writes the local `draft_rows.csv` (RM560) | adopted | a6542df ([#51](https://github.com/dna-seq/just-dna-lite/issues/51)): a ClinVar panel rebuild clears it with its other tables, since the 0.13 drafter reads it back and appends; `test_a_clinvar_panel_rebuild_clears_what_the_last_build_would_carry_forward` |
| 11 | `LaneStatus` gains `built_at` and `builder_version` (RM561); `verify_lanes` (RM612) | not applicable | neither is read here. `prepare-caches` calls `caches.prepare_caches` |
| 12 | `py.typed` in all three packages; `HintReport` by keyword; private names made public with aliases (RM544) | not applicable | no type checker runs over this repository, and nothing here builds a `HintReport` |
| 13 | Network clients raise their own error, never a bare `TypeError` (RM646; § 3 pipelines 2) | adopted, no change needed | we hold no `except` around enricher passes (CLAUDE.md), and no `except TypeError` or `except AttributeError` exists under `just-dna-pipelines/src` |
| 14 | Wrapped enricher CLI gains `alphagenome expression --plan` (RM610; § 3 pipelines 1) | adopted | `pipelines enrich` mounts `just_dna_enricher.cli` whole. The installed 0.13.0 carries `--plan` (`just_dna_enricher/cli/alphagenome_commands.py`) |
| 15 | Injected clients and whole-result serialisation: `GwasClient` (RM616), `own_verification_records` (RM613), `SupplementDraftResult.report` and `group_kinds` (RM611, RM615) | not applicable | we inject no client and never `dataclasses.asdict` an enricher result |
| 16 | ClinVar, MITOMAP, PubMind and CIViC drafts write `direction` and `stat_significance` (RM624) | not applicable now | existing rows are untouched. The next ClinVar panel rebuild drafts `direction` (`risk` or `neutral`), which makes those panels directional in the report (`module_is_directional`). Read its rendered page then |
| 17 | `pathogenic` / `benign` mirror `clin_sig` from any source; read `clinvar` for ClinVar membership (RM640, RM641; § 2 change 5) | adopted | fbecd77 ([#50](https://github.com/dna-seq/just-dna-lite/issues/50)): At a glance and a row's detail name ClinVar only where the row's `clinvar` flag is set; `test_the_opening_summary_names_top_tier_or_pathogenic_results_read_first_and_inferred_apart`. No module built here had such a row (all ClinVar panels' pathogenic rows carry the flag) |
| 18 | Match `citation_not_open_access` by code (RM634) | not applicable | just-module-creator's. Nothing here calls `lookup_citation` |
| 19 | Warning text reworded, codes unchanged (RM632, RM635, RM636, RM649, RM655, RM657, RM662) | not applicable | nothing here matches warning prose (CLAUDE.md, "Never match warning prose") |
| 20 | 0.13.1: the lock moves to the patch (RM664, RM602, RM651; no reader break) | adopted | 86598e9, the twin correspondence seat's (lock only, floors stay `>=0.13.0`): registry stores, error messages, catalog UI, module store, format 0.6, local module URLs, module files check, module roundtrip, consumer handoff, meta table and known answer tests, 177 passed and 64 skipped, as the commit records |
| 21 | 0.13.1: re-derive `resolution.csv` (RM602, and RM601 now in the derivation record) | not applicable | as row 4 |

Every row is filled; nothing here is open as of 2026-12-24 16:30 UTC.
