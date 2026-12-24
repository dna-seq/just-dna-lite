# Adoption ledger: just-dna-registry 0.42

Upstream note: just-dna-registry `docs/INTEGRATION_0_42.md` at effe1650 (read 2026-12-24 09:20 UTC). Built by the
twin's side (Anton): floor `>=0.42.0` raised with format 0.13 in 4cfacdc. Ledger kept by `lead-winternewt` under D9.
The lock has since moved to 0.43.x (see `just-dna-registry-0.43.md`).

| # | Upstream item | State | Where |
|---|---|---|---|
| 1 | Move to format 0.13 first, then to 0.42, in one step (§ 1) | adopted | 4cfacdc raised format, compiler, enricher `>=0.13.0` and the registry client `>=0.42.0` together (`just-dna-format-0.13.md`, row 1) |
| 2 | `content_signature` moves with no authored edit; ask again if you store it (§ 1, their RM545) | not applicable | we store no signature (CLAUDE.md, "Contract facts that bite") |
| 3 | `verification.checks[].written_here`, tri-state, and `drafted_copies` on a module's detail (§ 2) | not applicable | nothing here reads a module detail's verification checks. The report's *Checks not run* reads the installed manifest's `skipped` only |
| 4 | `/hint/*` findings carry a `code` (§ 2) | not applicable | nothing here calls `/hint` |
| 5 | `draft-report.json`: `repeated_in_batch`, `other`, `folded_*` (§ 2) | not applicable | nothing here reads a draft report |
| 6 | `POST .../derived`: the `gwas` detail and `plan_only` with the `planned` status (§ 2) | not applicable | nothing here calls `derived` |
| 7 | Upload `draft_rows.csv` when the drafter wrote one (§ 3) | adopted, no change needed | `register_custom_module` copies every `.csv` beside the spec (`module_registry.SPEC_COPY_SUFFIXES`), and the client's `publish` packs `specfiles.DRAFT_ROWS_FILE` from that folder |
| 8 | Operators: `rederive-signatures`, the catalog sweep, `warm-caches --verify` (§ 4) | not applicable | we run no registry server |

Every row is filled; nothing here is open as of 2026-12-24 09:20 UTC.
