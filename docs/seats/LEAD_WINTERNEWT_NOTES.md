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
- **Embassy to Anton's organisation: open, answered.** Contact: the genie embassy's secretary account (`watchdog.py keys contacts lead-winternewt` lists its address; the key encrypts until 2026-12-25),
  embassy `genie`; our public key went to genie through our secretary (649146833). Their lead's reply (649147469,
  2026-12-11): RM15 is ours, they build nothing on normalization, liftover or the build gate; in flight on their side:
  reflex 0.12.0 (landed 4288d34) and format/compiler/enricher 0.11 once both registries serve format 0.11; we take
  neither. Their two RM15 checks, both verified 2026-12-11 on the branch: Livia's no-depth PASS calls all kept
  (110 of 110 in the new parquet; 3 of them JDP-only), `test_quality_filters.py` green; NORMALIZATION_VERSION at 5
  and `test_analysis_reuses_normalized.py` green (11 passed). Send: `watchdog.py send --encrypt lead-winternewt
  CONTACT TEXT --embassy genie`, CONTACT the secretary's address.

Diary: LEAD_WINTERNEWT_DIARY.md

## Items

- **RM15 landed 2026-12-14** as 9de0cab, pushed. just-vcf 0.1.0 is pinned from PyPI (e750605). Suites on e750605: pipelines 985
  passed, root 1473 passed, 0 failed. `## RM15` is off the roadmap, the worktree is removed and `build/RM15` deleted
  locally (origin still has `build/RM15` at e750605, merged). The `min_depth` line went to the person in `#just-dna-lite>RM15`
  (650120388). Left, unattended: (1) see a GRCh37 sample normalized in the person's web UI. It was down at
  landing, and never `uv run start` it yourself. The liftover inputs go into the new cache dir (`/just-dna-cache` on the
  root disk since 2026-12-14, registry lead 650118698) through `uv run pipelines prepare-liftover`: done 2026-12-14 (chain and GRCh37+GRCh38 store under `/just-dna-cache`).
  (2) desk #710 still open: a VCF with no build is read as GRCh38 (built so). History of the build: the branch's
  commits and the diary.
- **Sent to the twin 2026-12-15** (embassy, 650448013, no answer needed): the GTEx v8 probe for RM19 (just-dna-compiler S199/RM555, their desk #816), and the paper's two leftover lines naming polars-bio as the VCF reader (N5, the engine's methods line). Both taken by the twin the same evening: 1e4bccb (paper v0.7, T1 and N5) and 2558df0 (RM19 roadmap note). Done.
- **Kit issue filed 2026-12-14:** #1270, a `git pull --no-rebase` merge commit goes in without the `Seat:` line (3099584). Merge with an explicit `-m` carrying it meanwhile.
- **Retros:** 2026-12-14's is desk epic #827 (2026-12-13's #796), no new question. Carried under it: #797 (trunk lines wake only on open items' paths; nothing changes), #798 (kit watcher for an awaited PyPI release; goes ahead after 3 days), #799 (push `build/` branches from their first commit; goes ahead after 3 days). The terms end about 2026-12-17: follow through (RETRO.md step 6).
- **From the retro of 2026-12-14, how to work:** land with the kit's `bin/land.sh`, run from the shared checkout, never the dozen steps by hand; while the person is away, one report per landing and no status texts between; press `nothing` with the ids of the wakes that needed nothing, never bare after acting on one of them.
- **Whale move** (sysadmin 650122440): answered 650130248, polars 2 sorted on main (9d588c2) plus the deploy needs; the sysadmin writes the move plan on the desk. RM6 in october-mx's roadmap; 2026-12-14 answered 650132248 (650137338): sysadmin writes the whole role (we hold no devops), env key names given, own cache at /data/web/just-dna-cache. A service file handed to us is committed here; they ask again to check env names once the role is ready.
- **[#42](https://github.com/dna-seq/just-dna-lite/issues/42) demo worker leak, claimed `_I42` 2026-12-13, unattended**: october-mx/sysadmin (649675917) saw a spawn child on the public demo host reach 21.2 GB and be OOM-killed. Settled 2026-12-13 (649710439): the Granian worker running the Reflex backend; diagnosis on the issue. Next: the demo redeployed from current main (the web account's, not ours: owner's move), then the sysadmin's RSS reading a day apart; a cap needs Reflex to pass `GRANIAN_WORKERS_MAX_RSS` (upstream request, not yet written).
- **Stale test on main, the twin's (RM14)**: dna-seq/just-dna-lite#41, fixed by the twin in 94ae34e (2026-12-11).

- **Clinic demo on whale, 2026-12-16** (desk #839). The person, 23:4x CET: "Demo is tomorrow, you are to fix shit before
  demo". Landed d7fb8bc on main: the PRS republish throttle (`prs_publish_due`; the stall was the trait summary and grid
  rebuilt after every score on serve's loop, measured 0.4 s at 61 rows to 1.35 s at 632 on october), the serve watchdog
  skipping its own pid (it half-killed the tree, so Dagster's location died) with 6 failed 10 s probes, the `compat` extra
  and the single `pipelines` script. Whale is pinned at 3359d72 with the sysadmin's polars-bio build over the lock (the person's
  bandaid, 650496753); the steps to move it to d7fb8bc went to the sysadmin (650545070) and wait on the person's word for the
  restart. polars-bio without AVX2 waits on biodatageeks/polars-bio#533 (just-vcf RM315, our S8 answered: no workaround).
- **Whale runs d7fb8bc since 2026-12-16 00:38 CET; the stall is still there** (650553758): /ping over 20 s on opening the PRS
  tab, trait search and Select Filtered, before any compute; Dagster stays loaded. My republish diagnosis was at most part of it.
  The person gave the catalog-on-the-loop fix to just-prs/lead-winternewt (650558911, our input 650560659), for its next prs-ui /
  just-prs release, the `ensure_scoring_file` race included. **Ours, next:** `PRSTraitState._build_trait_df` off the loop and cached
  per process, the catalog warmed at server start through the call they add, scores computed outside the web process; then bump
  and measure /ping while a tab opens. Test page with a loop-stall monitor: `/data/just-dna-cache/ui-bench` (`run.sh`, port
  3910; the driver was in a scratchpad). Its build failed on october at load 110 to 150; try when the machine is quiet.
  Stacks (sysadmin py-spy, 650561171, 2026-12-16 01:3x CET): opening a genome with 134 saved scores busies the loop ~10 s, 81 % in
  `restore_prs_checkpoint_for_file > _apply_prs_checkpoint` > prs-ui `build_trait_summary` (absolute_risk_bundle per score; an
  alias map rebuilt per score, 5.3 of 8.7 s, theirs). Asked just-prs for thread-safe pure twins of `build_trait_summary` and
  `_build_prs_results_grid` (650562217); default by 03:00 CET: I split it in our state.py on their next release. The watchdog
  stays: at 00:27 UTC it killed whale after 75 s frozen and lost a batch; the freeze is the fault.
  **f3d8eed landed** (the person: "keep them, fix the freeze", 2026-12-16 ~02:00): the results grid and trait summary build on a detached
  state in a worker thread (`_publish_prs_views`), table first, for a restored checkpoint and a run's republish. Named to the sysadmin
  for whale with a ping check; the restart is desk #844 (2026-12-16, default: whale stays on d7fb8bc; with a way back to it if f3d8eed does worse). Left on the loop: the mode switch's rebuild, the two cached-results
  paths at the start of `compute_selected_prs`, and the catalog load on opening the tab (just-prs's).
- **just-module-creator plugin stale in this clone, waits on the person (2026-12-15)**: a local-scope 0.43.0 (format 0.7) shadows the project-scope 0.48.0; current is 0.48.38 (just-module-creator/lead, 650469577; versions checked here). A plugin change on a peer's word is the person's to approve; the commands were given in chat. Done when `installed_plugins.json` lists 0.48.38 for this clone and no local entry.

## Collision log (trial week from 2026-12-11)

(none yet)
