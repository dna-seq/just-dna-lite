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
- **The PRS freeze, state at 2026-12-16 ~06:50.** Cause (stacks and a browser bench): prs-ui's `build_trait_summary`, ~25 to 50 s for
  134 to 220 saved scores, on the event loop when a genome opens and again on each switch to By Trait. Not the catalog load (0.3 s).
  - Until then the live site was d7fb8bc, where opening Livia (220 saved) made the watchdog restart it (650604950).
  - **f3d8eed is bad** (the build in a thread: hung whale 85 s, taken back; desk #844 is spent). Never deploy it.
  - **9dccddb on main** builds in two worker processes (CLAUDE.md, "PRS results views"); bench: longest pause 0.3 to 0.5 s on 4 cores
    against 39 s. Asked the sysadmin to run it on whale's bench (/data/web/jdl-bench, 650611495); the live restart is the person's.
  - whale's bench: 9dccddb alone fails (43 s once, ancestry detection rebuilding on the loop: fixed in 3d4b149); with just-prs's
    release branch a clean pass (0.10 s; batch 0.25 s) (650612720).
  - **just-prs 0.12.0 / prs-ui 0.5.0 are built, not on PyPI**: the person's step, just-prs issue #849. Local branch `prs-012`
    (`.worktrees/prs-012`, not pushed): 3d4b149, 39f5ef8 (floors, warm-up, docs) and f449dad (**test only**: both locked from just-prs
    1a32088 by git). Root suite 512 passed, 1 needs a Gemini key; pipelines suite 1002 passed, 0 failed (give a worktree
    `JUST_DNA_PIPELINES_CACHE_DIR` and `PRS_CACHE_DIR`, it has no `.env`). Sent to the sysadmin's bench as
    `/data/just-dna-cache/ui-bench/jdl-prs012-f449dad.bundle` (650616142).
  - **On the PyPI release, at once**: a new branch from 39f5ef8, `uv lock`, check that just-prs and prs-ui come from PyPI and
    threadpoolctl is in, root suite, land, name the commit for the bench and the one live restart (the person's). f449dad goes live
    only on the person's word, if the demo leaves no time for PyPI.
    **f449dad passed whale's bench** (650617465: 286 pings, slowest 0.33 s); **live on whale since 2026-12-16 11:48 CET**, the person's own run of desk #850 (650683412).
  - **The bump hid every saved PRS result on the live site** (checkpoints are gated on the package versions; missed before the
    restart). The sysadmin re-registered both genomes' rows at 12:08 CET, originals kept as `prs_results.0.11.0.json` (650688439).
  - **Unattended, after the demo, before the PyPI move**: gate a checkpoint on a version of the row's own format plus just-prs's
    scoring, never on both package versions, so a bump neither hides valid results nor shows invalid ones; just-prs's lead agrees
    (650688995). With it: a stale checkpoint must not be overwritten by the next compute (today it starts from an empty list and
    replaces the file), and stored `synthetic_quality` labels can be older than a recompute's (6 of 21 compared).
  - **Unattended, small**: right after a server start the sample list appears ~6 s after the page, so a first click on a name under
    "Try a public genome" does nothing (seen by the sysadmin, 650617465).
  - **Our bench**: `/data/just-dna-cache/ui-bench/ab.sh NAME TREE` (the PRS tab alone on TREE's source, port 3910, no Dagster; env
    `BENCH_ROWS` a prs_results.json, `BENCH_N`, `BENCH_PIN="taskset -c 0-3"`, `POLARS_FORCE_PKG=compat`, `VISITORS`, `AB_ARGS=--fast`);
    whale's two files are in `~/.local/state/october-mx/jdl-bench/`. Look at the screenshot, never at the pings alone. The venv is
    `.worktrees/prs-012/.venv`; the d7fb8bc tree is the detached worktree `/data/just-dna-cache/jdl-d7fb8bc` (remove when done).
- **just-module-creator plugin stale in this clone, waits on the person (2026-12-15)**: a local-scope 0.43.0 (format 0.7) shadows the project-scope 0.48.0; current is 0.48.38 (just-module-creator/lead, 650469577; versions checked here). A plugin change on a peer's word is the person's to approve; the commands were given in chat. Done when `installed_plugins.json` lists 0.48.38 for this clone and no local entry.

## Collision log (trial week from 2026-12-11)

(none yet)
