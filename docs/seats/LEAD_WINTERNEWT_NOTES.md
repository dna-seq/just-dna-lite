# Lead notes (winternewt's side)

The state this side's lead, `lead-winternewt`, left for its next holder. State, not rules: the rules are the
priming, `LEAD_WINTERNEWT.md` beside this file, then `LEAD.md`, and the kit's role. The other side's lead keeps
`LEAD_NOTES.md`; this seat never writes it.

## 2026-12-11: first seating, on october

- **Seated** at kit v0.1.363 (overlay table from winternewt's desk; account seat-53). `watchdog.py watchers
  lead-winternewt`, 2026-12-11 ~06:45Z (kit v0.1.364): `desk: armed and alive`, `plan: armed and alive`,
  `trunk: armed and alive`, `brief: armed and alive`, `duties: armed and alive`, `automode: armed and alive`.
- **Tools:** the repository had no hooks or watchers of its own; nothing retired, moved or kept beyond what the
  twin kept (`plans/handoffs/`, `.cursor/rules/`).
- **Picture:** set 2026-12-11 (drawn by agents-kit/presenter, message 649095157).
- **Hello** to the secretary posted in `#agent-chat>seating`.
- **Kit issue filed:** #1122, a claim held by another organisation's seat never lapses here (twins-surface gap).
- **Not taken, the twin's:** the duties watcher made this seat acting holder of `milestones` and `upstream-index`,
  because it cannot see the other organisation's table. Both are the other side's (priming). Left undone. Filed on
  the kit as #1128 (2026-12-11), open.
- **Plan watcher lines on RM4, RM8, RM9, RM14** (desk #134, #65 closed): those desk numbers are the other side's
  desk and the items the twin lead's. Not acted on.

## Open, waiting on the person

- **`.leak_words`**: #703 answered 2026-12-12 "reuse registry's list"; the registry runs none (its lead, 649554278, checked october and whale). Wrote option 2 from #703 (12 patterns from just-vcf's and just-module-creator's lists: private sample ids, host, chat address, home and temp paths; authors, affiliation and published donors left out, this repo names them), gate installed 2026-12-12, update posted on #703. The chat address was removed from these notes then (it had shipped in 2026-12-11's notes). Asked in chat, then on the desk as #703 (2026-12-11, default:
  build RM15 unclaimed, claim once the list exists). Until then `claim.sh` refuses, so RM15 is unclaimed. Update posted
  2026-12-12 (desk silence reminder): now blocks only the claim, roadmap entry and twin issue, not landing.
- **Embassy to Anton's organisation: open, answered.** Contact: the genie embassy's secretary account (`watchdog.py embassy` lists its address),
  embassy `genie`; our public key went to genie through our secretary (649146833). Their lead's reply (649147469,
  2026-12-11): RM15 is ours, they build nothing on normalization, liftover or the build gate; in flight on their side:
  reflex 0.12.0 (landed 4288d34) and format/compiler/enricher 0.11 once both registries serve format 0.11; we take
  neither. Their two RM15 checks, both verified 2026-12-11 on the branch: Livia's no-depth PASS calls all kept
  (110 of 110 in the new parquet; 3 of them JDP-only), `test_quality_filters.py` green; NORMALIZATION_VERSION at 5
  and `test_analysis_reuses_normalized.py` green (11 passed). Send: `watchdog.py send --encrypt lead-winternewt
  CONTACT TEXT --embassy genie`, CONTACT the secretary's address.

Diary: LEAD_WINTERNEWT_DIARY.md

## Items

- **RM15, built, claimed, waiting (#710 unanswered and just-vcf 0.1.0 not on PyPI as of 2026-12-12 ~12:50Z; a session watch, re-armed then, polls PyPI every 10 min for 24 h, lost on reset)**: branch `build/RM15`, worktree
  `.worktrees/rm15` (locked for this seat). Local commits only, nothing pushed. Brief: the first-seating handoff
  (`.git/seats/handoffs/lead-winternewt/delivered/first.md`). On the branch:
  - c8b927d `annotation/normalization.normalize_vcf`, the asset's work as a plain function.
  - 125365d the swap: just-vcf load + rejoin_split, the frame, facet sidecar `user_vcf_facet.json`
    (`restoration.absence_refusal`: `blocks` or a missing record turns restoration off), `<*>` read as
    `<NON_REF>`, NORMALIZATION_VERSION 4. Six tests shown failing on a naive swap.
  - 0c4ed34 depth: `min_depth` reads FORMAT/DP, never JDP; CLAUDE.md rule reversed (tell the person in one
    line when RM15 lands).
  - 3d6b6bc no raw-VCF path: `io.py` removed, the engine and both Ensembl functions require the parquet, the
    ops pass it, the web UI preview shows an error instead of parsing (not yet seen in a running app: the
    person's instance hot-reloads only on main). Full suites: 1254 passed, 5 failed, none from RM15 (in the
    commit message).
  - Parity on the three public genomes vs the frozen old reader (`/data/just-dna-cache/rm15/{old,new}/`):
    antku_small and Anton equal on every row and every filtered-out site; Livia equal on 4,657,289, the
    10,494 INFO/DP rows moved to filtered-out (the depth decision). Both facets `weak_reference`, WGS, so
    restoration still runs. Time: Anton 119 s, Livia 79 s; peak 3-4 GB.
  - just-vcf's deps ship Windows and macOS-arm wheels (gtars, polars-bio; refget pure Python).
  - Run tests: `uv run --no-sync --no-cache --with-editable /data/sources/just-vcf pytest ...` at nice 18, with
    `JUST_DNA_PIPELINES_CACHE_DIR` set (this host's `~/.cache/just-dna-pipelines` is the guard file), except
    `tests/test_load_env_bounded.py`, which fails in a nested worktree anyway (just-dna-registry's import-time
    `load_dotenv` reads the main clone's `.env`).
  - Regression snapshot, old vs new parquet through the branch's engine (`/data/just-dna-cache/rm15/regress/`):
    every manifest count and match equal on Anton and Livia; Anton's sections identical; Livia's differ by one
    restored row's flank distance (a depth-dropped call no longer counts as coverage).
  - b443af7 (2026-12-11, second seating) liftover block A: `normalize_vcf` decides the build
    (`build_action`: GRCh38 read, GRCh37 lifted, others refused, unknown read as GRCh38), lifts through
    `LiftoverInputs` (chain under `<cache>/liftover/`, store at just-vcf's `reference_dir()`), skips
    `just_vcf.normalize` (it splits multi-allelic sites); lifted `ref` from the target; facet record keeps
    `lifted_from` + counts; restoration refuses a lifted sample; NORMALIZATION_VERSION 5. Tests
    `test_liftover.py` on a synthetic store (14 + 1), two shown failing on the naive code. just-vcf API used is
    unchanged between a01ebd2 (0.1.0's build) and HEAD.
  - 4b8fe55 (2026-12-11) liftover block B: `annotation/builds.py` (`build_refusal`, `read_parquet_build`,
    `analysed_build`, `require_analysable`, `build_metadata`; constants moved there). Web UI
    `UploadState.parquet_builds` (worker-read on page load and after normalization); engines gate on it. Full
    suites 1284 passed, 2 pre-existing failures (#41's test, coronary clinical_assertions).
  Block C facts found (2026-12-11): `predictions/reference.download_reference_fasta(dest, url)` takes any Ensembl
  `.fa.gz` URL (GRCh37: `https://ftp.ensembl.org/pub/grch37/current/fasta/homo_sapiens/dna/Homo_sapiens.GRCh37.dna.primary_assembly.fa.gz`);
  just-vcf `ReferenceStore.add_fasta` reads gzipped FASTA too and refuses a label its contig-1 length contradicts.
  This host already has `/data/just-dna-cache/grch38_reference/GCF_000001405.40_GRCh38.p14_genomic.fna` (RefSeq
  names) and `/data/just-dna-cache/liftover/GRCh37_to_GRCh38.chain.gz` (285 KB, likely Ensembl's chain, not UCSC's
  hg19ToHg38). MT trap to settle in ground truth: UCSC hg19 `chrM` is NC_001807 (Yoruba), b37/Ensembl GRCh37 `MT` is
  rCRS like GRCh38; lifting b37 MT through UCSC's chrM block would shift it. Decide chain (UCSC vs Ensembl) by the
  GIAB HG002 37-vs-38 comparison, not by assumption.
  Chain smoke test (2026-12-11 ~07:10Z, script in the session scratchpad, store read-only
  `/data/just-dna-cache/reference/store`: just-vcf's dogfood store, Ensembl GRCh37 `fOP7cq…` and GRCh38 `oLfPx0…`,
  never `add_fasta` into it): the cache's `GRCh37_to_GRCh38.chain.gz` is Ensembl's FTP file (285,250 bytes,
  2014-07-25, every contig twice, `1`/`chr1`, `MT`/`chrM` 16569), accepted by just-vcf. b37 `MT` rows lift
  unchanged through it; through UCSC's `hg19ToHg38` every `MT` row is `chain_contig_mismatch`. An hg19 `chrM` file
  (16,571 stated) is `ref_unread` under both. Nuclear choice: GIAB HG002 v4.2.1 37 vs 38 under
  `/data/just-dna-cache/rm15/giab/`. Decision rule, written before the run: wrong placements first, MT second, rows
  lifted third; UCSC better nuclear but MT lost is a desk fork, never a stitched chain.
  - d75481d (2026-12-11 ~08:00Z) liftover block C: `annotation/liftover.py` (`LIFT_CHAIN` Ensembl, pinned
    SHA-256; `liftover_problems` the one readiness check; `prepare_liftover`, `fasta_source`), `pipelines
    prepare-liftover [--check] [--fasta BUILD=PATH]`. GIAB result in `docs/LIFTOVER.md` (Ensembl: misplaced SNVs
    43 vs UCSC 195, MT kept; UCSC lifts 2,048 more rows). Real run into `/data/just-dna-cache/rm15/e2e/store`:
    chain fetched, 2.2 GB, 4 min, rerun no-op. README, FAQ, CLAUDE.md updated. GIAB inputs and outputs kept in
    `/data/just-dna-cache/rm15/giab/` (lifted parquets per chain, `summary.json`).
  Landing: B and C go to main together (without C, a GRCh37 file fails naming a command that does not exist).
  - 0c770f6 follow-ups: unsized hg19 `chrM` left behind under both chains (checked), empty-store tests,
    `fasta_source` fetch tests, LIFTOVER.md's unmeasured indel claim replaced (376 of 1,905 near a GRCh38 call).
    613a40e merged main (carries the #41 fix). Full suites on 613a40e (2026-12-11): pipelines 823 passed, 1 known failure
    (coronary `clinical_assertions`); root 475 passed, 1 failed on the network (`test_prs_trait_search`, ftp.ebi.ac.uk
    refused), `test_agent_smoke` needs a Gemini key the worktree lacks, `test_load_env_bounded` deselected.
  - 2026-12-12: main (b98f3fa: Longevity Map 2.x, RM8 haplotype calls in hf_logic/phenotype_caller, reflex 0.12,
    ClinVar 2.1.0) merged into `build/RM15` with no conflict; worktree venv synced (reflex 0.12.0). The project has
    no pytest-xdist: run suites serially (pipelines 33 min, root 4 min). Suites on the merge (worktree HEAD,
    2026-12-12): pipelines 852 passed, 20 skipped, 0 failed (the coronary failure is gone with ClinVar 2.1.0); root
    488 passed, 1 failed (`test_agent_smoke`, no Gemini key in the worktree).
  - 2026-12-13: main (f359c8a lock upgrade, 6b37632) merged into `build/RM15` as 24933c3, no conflict, venv synced;
    suites not rerun (they run once just-vcf is pinned). just-vcf 0.1.0 still 404 on PyPI at ~02:55Z.
  Blocks A, B, C built; nothing of RM15 pushed. Next: (1) done 2026-12-12: `_RM15` claimed, `## RM15` in the roadmap (1a7eca2); the twin's
  issue dropped, the roadmap entry and the embassy reply cover it; (2) after just-vcf 0.1.0 is on PyPI (their RM311, the person's upload,
  waits until 2026-12-12): pin `just-vcf>=0.1.0`, `uv lock`, full suites without `--with-editable`, then merge
  `build/RM15` into main and push; (3) after landing, see a GRCh37 sample normalized in the person's running
  web UI (never seen yet), and tell the person in one line that `min_depth` now reads FORMAT/DP only.
  Open fork on the desk: #710, a VCF with no build: default read as GRCh38 (built so).
- **[#42](https://github.com/dna-seq/just-dna-lite/issues/42) demo worker leak, claimed `_I42` 2026-12-13, unattended**: october-mx/sysadmin (649675917) saw a spawn child on the public demo host reach 21.2 GB and be OOM-killed. Settled 2026-12-13 (649710439): the Granian worker running the Reflex backend; diagnosis on the issue. Next: the demo redeployed from current main (the web account's, not ours: owner's move), then the sysadmin's RSS reading a day apart; a cap needs Reflex to pass `GRANIAN_WORKERS_MAX_RSS` (upstream request, not yet written).
- **Stale test on main, the twin's (RM14)**: dna-seq/just-dna-lite#41, fixed by the twin in 94ae34e (2026-12-11).

## Collision log (trial week from 2026-12-11)

(none yet)
