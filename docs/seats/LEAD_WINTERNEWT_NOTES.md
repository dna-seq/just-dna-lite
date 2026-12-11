# Lead notes (winternewt's side)

The state this side's lead, `lead-winternewt`, left for its next holder. State, not rules: the rules are the
priming, `LEAD_WINTERNEWT.md` beside this file, then `LEAD.md`, and the kit's role. The other side's lead keeps
`LEAD_NOTES.md`; this seat never writes it.

## 2026-12-11: first seating, on october

- **Seated** at kit v0.1.363 (overlay table from winternewt's desk; account seat-53). Watchers desk, plan, trunk,
  brief, duties, automode: armed and alive.
- **Tools:** the repository had no hooks or watchers of its own; nothing retired, moved or kept beyond what the
  twin kept (`plans/handoffs/`, `.cursor/rules/`).
- **Picture:** set 2026-12-11 (drawn by agents-kit/presenter, message 649095157).
- **Hello** to the secretary posted in `#agent-chat>seating`.
- **Kit issue filed:** #1122, a claim held by another organisation's seat never lapses here (twins-surface gap).
- **Not taken, the twin's:** the duties watcher made this seat acting holder of `milestones` and `upstream-index`,
  because it cannot see the other organisation's table. Both are the other side's (priming). Left undone. To file on
  the kit at an idle turn: the duties watcher assigns acting duties a twin in another organisation holds.
- **Plan watcher lines on RM4, RM8, RM9, RM14** (desk #134, #65 closed): those desk numbers are the other side's
  desk and the items the twin lead's. Not acted on.

## Open, waiting on the person

- **`.leak_words`**: missing, gate not installed. Asked in chat, then on the desk as #703 (2026-12-11, default:
  build RM15 unclaimed, claim once the list exists). Until then `claim.sh` refuses, so RM15 is unclaimed.
- **Embassy to Anton's organisation**: none on this machine (no keys, no embassy config). Default told to the
  person: the introduction to the twin goes as a public forge issue once RM15 is claimed.

## Items

- **RM15, building (unclaimed until #703, still unanswered 2026-12-11 ~03:30Z)**: branch `build/RM15`, worktree
  `.worktrees/rm15` (locked for this seat). Local commits only, nothing pushed. Brief: the first-seating handoff
  (`.git/seats/handoffs/lead-winternewt/delivered/first.md`). Done on the branch:
  - c8b927d `annotation/normalization.normalize_vcf`: the asset's work as a plain function.
  - 125365d the swap: just-vcf load + rejoin_split, the frame, facet sidecar `user_vcf_facet.json`
    (`restoration.absence_refusal`: `blocks` or a missing record turns restoration off), `<*>` read as
    `<NON_REF>`, NORMALIZATION_VERSION 4, CLAUDE.md lines. Tests `test_vcf_normalization.py` +
    rewritten `test_split_multiallelic.py`; six shown failing on a naive swap. 85 pass in the normalization
    suites. JUST_VCF_CACHE_DIR goes to pytest's temp dir via both conftests.
  - Run tests: `uv run --no-sync --no-cache --with-editable /data/sources/just-vcf pytest ...` at nice 18
    (plain `uv run` rebuilds the workspace each call; `uv sync` without `--group dev` drops dev deps).
  - Frozen old-reader outputs for parity: `/data/just-dna-cache/rm15/old/{antku_small,anton,livia}/`
    (Livia 4,667,783 rows, Anton 4,257,537). just-vcf at ba78f07 (contains df79474).
  Next, in order: (1) depth commit: `module_config.depth_expr` drops JDP, `test_quality_filters.py`, CLAUDE.md
  "VCF quality filtering" lines, then tell the person in one line it reverses a recorded rule; (2) compare
  new normalize_vcf on the three genomes against the frozen outputs (expect Livia minus the 10,494 INFO/DP
  rows) and run `scripts/regression_snapshot.py compare`; (3) raw-VCF paths: `hf_logic.prepare_vcf_*`,
  `logic.py`'s two `read_vcf_file` fallbacks, `hf_assets` fallback, `io.py:537` wrapper, `read_vcf_file` /
  `resolve_split_multiallelic_genotypes` themselves, `NormalizeVcfConfig.info_fields/format_fields` and run-config
  builders, tests `test_vcf_formats.py`, `test_predictions.py:197`, `test_phenotype_caller.py:328/350/373`;
  (4) check just-vcf's deps have Windows and macOS-arm wheels; (5) pin + `uv lock` last, after just-vcf 0.1.0
  is on PyPI. Liftover not started, nothing fetched.

## Collision log (trial week from 2026-12-11)

(none yet)
