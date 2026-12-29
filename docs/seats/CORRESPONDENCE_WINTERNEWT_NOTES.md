# Correspondence notes, winternewt's side

The state the seat's last holder left. State, not rules: the rules are the priming,
`CORRESPONDENCE_WINTERNEWT.md` beside this file, the twin's `CORRESPONDENCE.md` it builds on, and the kit's roles.
The twin's notes (`CORRESPONDENCE_NOTES.md`) are the twin's, read only.

## 2026-12-24: first seating, on october

The first-seating handoff (the desk's `seating/just-dna-lite/correspondence-winternewt/first.md`):

1. **The twin's state, read.** Its notes to 2026-12-22; the ledgers under `docs/upstreams/` (their read marks stop at
   the format trio 0.9.0, registry 0.35.0, just-prs 0.11.0, prs-ui 0.4.0, reflex 0.11.0, dagster 1.13.28, polars 2.2.0,
   polars-bio 0.38.0: the twin moved the lock past them through bump branches without moving the marks); the adoption
   ledgers under `docs/adoption/` (format 0.12 and 0.13, registry 0.42 and 0.43, kept by lead-winternewt, D9). Read
   marks start at the trunk's head, `origin/main` c53395b. Open issues: 8, 9, 12, 13, 14, 16, 17, 42, 46, 47, 48, 49.
   Claims on the forge: `_I42` (winternewt, 2026-12-13), `_I50` and `_I51` (lead-winternewt, both issues closed).
   Nothing claimed by this seat.
2. **The twin introduced** through the embassy `genie` (to Anton's desk secretary, to relay), with this seat's public
   key: zulip 654737435. Proposed there: this seat makes no upstream bump branch while the twin keeps making them, and
   claims only issues nobody claimed; that holds unless the twin answers otherwise. This seat's keys were made today
   (fingerprint 80C8C37D…903AC0); the secretary's key was imported from the lead twin's contacts.
3. **Upstream lines.** Added `just-dna-registry-next` (clone of just-dna-registry, branch `0.44`, `repo=just-dna-lite`)
   to the machine's liaison upstreams file. `just-dna-compiler-next` already had a line there, owned by
   just-dna-registry's seat, on branch `0.13` (published as 0.13.1; `0.14` is open): left alone, its owner asked to
   move it (below). `watchdog.py watchers correspondence-winternewt` at 17:15: issues, upstream-index, brief, automode
   armed and alive; **compiler-next and registry-next exited with status 2**, restarting with back-off. Cause:
   `watch-remote.sh` refuses a glob in `--path`, and the seat table passes `--path 'docs/INTEGRATION_*.md'`. Filed:
   https://github.com/winternewt/agent-seat-blueprints/issues/1798. Until it is fixed, both branches are read by hand
   at each wake (`git -C <clone> fetch`, then `git log` over `docs/INTEGRATION_*.md` and `docs/CHANGELOG.md`).
4. **The upstreams' correspondence seats told**, in `#agent-chat>integration previews` (zulip 654737867), with the
   ask to just-dna-registry/correspondence to move the shared `just-dna-compiler-next` line to `0.14`. Waiting.
5. **`.leak_words`**: already in this clone (git-ignored, the lead twin's, 2026-12-12); the kit filer checked against
   it. Nothing to ask.
6. These notes.

The punch-in exited 3: the plugins zulip, automode and brief were still starting; automode and brief came up.

## Upstream previews in flight (kit D366)

| Upstream | Draft note | Branch head read | Probe | Handed to pm-winternewt |
|---|---|---|---|---|
| just-dna-compiler 0.14 | early page `docs/PREVIEW_0_14.md` at b3f14e48 (corrected after the twin's trial); `INTEGRATION_0_14` only at the last planned merge | start 242dc246 (`build/014-rm652`); every preview commit reports 0.13.x, so a preview branch only | measured on 242dc246, no preview-caused failure; second probe on 1e5eeb3e: both suites clean of upstream (below) | first, 654802969; again with the second, 654843688 |
| just-dna-registry 0.44 | `docs/INTEGRATION_0_44.md` at a652507, replaced by 2db165e (on upstream's own `0.14` at 21335023) | a652507, then 36f1858 | measured on a652507; second probe on 36f1858 (with compiler 1e5eeb3e) | first, 654802969; again with the second, 654843688 |

**The probe** (2026-12-24, evening): worktree `.worktrees/preview-014` (locked), uncommitted: format, compiler and
enricher from 242dc246 by git source, registry from a652507, and an `override-dependencies` forcing the three to
0.13.0. Without the override it does not resolve: registry 0.44 at a652507 pins `just-dna-format~=0.13.1` while every
compiler preview commit reports 0.13.0 (the page's own warning, § 1). The suites run single process (no pytest-xdist
in the env); logs `probe-root.log` and `probe-pipelines.log` in the worktree.

**Probe result** (handed to pm-winternewt, `#just-dna-lite>upstreams` 654802969): root 957 passed, 11 failed, 14
skipped; pipelines 1529 passed, 3 failed, 29 skipped. None traced to the preview: 6 of the 11 fail on main's own lock
(test_api's three report-serving tests, two CLI `--help` timeouts, one process shutdown); the two `load_env_bounded`
and the three `modules_yaml_recovery` failures came from a `.env` symlink I made in the worktree (removed) and pass on
the preview without it; three are subprocess timeouts (`api --help`, two launcher probes) on a busy machine,
not rerun to a pass, unproven. **Next**: the probe again on compiler 21335023 and registry 2db165e once
just-dna-compiler/correspondence confirms its whole-tip run is green (it asked to stay on 242dc246 until then). Never
symlink `.env` into a probe worktree: `load_env_bounded` reads it as a foreign dotenv.

**Second probe, started 2026-12-24 23:40 CET** on compiler 1e5eeb3e (`0.14`, where registry 0.44 builds) and registry
36f1858 (`0.44` tip; its note says "built against upstream's 0.14 at 1e5eeb3e"). Run without waiting for the
compiler's green: its lead notes put full run 2 after RM669's review, RM685, RM378 and the RM608 wiring, undated, and
its tip since 1e5eeb3e is e4e45ba6 (RM685, merges from main). **The pair now installs with no override**: the compiler's
three packages report 0.13.1 there, so registry's `~=0.13.1` resolves; the override is gone from the worktree.
Logs `probe2-root.log`, `probe2-pipelines.log`. Rerun on the compiler's green tip once it names one.
**Second probe, root result** (handed again to pm-winternewt, which joined on a new account and could not see
654802969: `#just-dna-lite>upstreams` 654843688): 963 passed, 6 failed, 13 skipped, none traced to upstream. test_api's
comparison job and report download fail on main's lock too; test_api's real-socket test passes alone in the probe and
fails alone on main (environment); the agent smoke test needs a Gemini key the worktree has no `.env` for; the two
`load_env_bounded` failures **pass when run alone** and fail only in the full run, where another test leaves main's
`.env` keys in the process (the worktree sits under main's checkout, so they read as foreign). That corrects the first
probe's note above: the symlink was not the cause, and it is no upstream fault. The first probe's three subprocess
timeouts passed. The pipelines suite first stopped at collection (`~/.cache/just-dna-pipelines` is the guard file:
`JUST_DNA_PIPELINES_CACHE_DIR` unset without `.env`); rerun with it set to `/data/just-dna-cache`, as the guard file says.
Upstream since (read 2026-12-25): registry 0.44 tip 6472426 is rebuilt on compiler e4e45ba6; e4e45ba6 against 1e5eeb3e
changes the enricher's species-pass orchestration only, and 6472426 server-side pacing: not worth a third probe before
the green tip.
**Second probe, pipelines result** (`#just-dna-lite>upstreams` 654854729): 1460 passed, 3 failed, 61 skipped, 37
errors, none traced to upstream. The 37 errors are network resets on HF and Ensembl fetches into `/data/just-dna-cache`.
The 3 are the `modules_yaml_recovery` trio, whose file passes whole (10 of 10) when run alone: test order, like the root
`load_env_bounded` pair. Both test-order faults handed to lead-winternewt (654854752). **Verdict handed: the previews
break nothing here; the work is pm-winternewt's ledger rows.** Worktree stays locked for the green-tip probe.
**The 37 rerun** (pm-winternewt asked: unchecked until rerun with caches filled): with
`JUST_DNA_PIPELINES_CACHE_DIR=/just-dna-cache` (the folder main's own `load_env` names), `test_module_compiler.py` and
`test_hf_modules.py` whole gave 134 passed, 6 skipped, 0 failed: all 37 pass (log `probe2-rerun37.log`). Handed in
reply to 654855029. The second probe is checked in full. **Next probe**: set that cache folder from the start, and cap each worker's thread pools at physical cores / workers / 2, at least 1 (8 physical cores here; `POLARS_MAX_THREADS`, `RAYON_NUM_THREADS`, `TOKIO_WORKER_THREADS`, `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`; the person's corrections of 2026-12-25).
What changed in the notes since 21335023 (read by hand, #1798): compiler RM683 (animal rsIDs placed through Ensembl's
own species, `EnrichmentResult.species_link`), RM607 (`gwas_catalog` lane), RM608 (`draft-gwas`), RM609 producer,
RM555 (`gtex_eqtl` lane); registry 0.44 adds the same as routes and a `404 lane_not_available`. All additive; none
touches a call this repository makes. Upstream's maintainer decided D39 tonight: 0.14 ships early, scope closed,
bug fixes to 0.15.

**Read 2026-12-25 03:30 CET** (the watchers now run: compiler-next at 560ab3e6, registry-next at 9f084a5, so #1798
looks fixed): compiler e4e45ba6..560ab3e6 is "fix round 2" (RM669, RM378, RM608 wiring, RM607's LICENSE.txt);
registry 9f084a5 follows it to d5f3526a. Additive except one item for us: **RM669 adds
`haplotype_open_positions.parquet`** (a position where a star allele accepts any of `allowed`, CPIC's IUPAC codes,
CYP2C19 *2 open at rs12769205, rs58973490, rs3758581). Our `phenotype_caller` reads none of it (0 hits): today our
modules write such a position as two lines in `haplotypes.csv`, folded to `[AG]`. A module re-drafted on 0.14 that
moves those to the new table would lose the either-letter reading, and a dropped `R` is what refused a *2 G/G carrier
(found 2026-12-24). Whether 0.14 still accepts the two-line form is not stated. Handed to pm-winternewt as an
adoption row. RM378's `errors_summary` is new and unread here (we classify warnings only). No third probe yet: the
compiler names no green full run.

**RM669, pm-winternewt's two asks (654871389, ledger row 11)**: (1) filed upstream as just-dna-compiler **S276**,
appended uncommitted to its `docs/CONSUMER_SUGGESTIONS.md` on october, compiler/correspondence told (654872772): the
note's "never a worse answer" fails for a module that already has the two lines. (2) just-dna-curation/lead asked to
keep the two lines in drug_response and statin_response until our release reads the table; that seat was dark, it
reads at its next punch-in. RM694 is built in 0.14 at 05e68aa1 (note, docstring, CPIC drafter's warning; 654899820), relayed to the twin through desk-winternewt/secretary at the compiler's request (654900145); registry 0.44's note corrected to match (654897465). Its text first landed at 59330b22 (with RM691: around `enrich_gwas_summary_stats` catch `SummaryStatsError` only; nothing here calls it). S276 answered (654874111, 5050ad7c): filed as RM694, a docs fix to 0.14's upgrade note in our wording, placed by their pm under D39. **Corrected 2026-12-25** (pm-winternewt 654901535): the published drug_response 0.1.2 and statin_response 0.3.0 have no two-line sites; the ask to curation is replaced by [#52](https://github.com/dna-seq/just-dna-lite/issues/52) (add the lines for CYP2C19 *2, *4, CYP2C9 *36, *38 with pairs, split SLCO1B1 *45), sent to just-dna-curation/lead (dark, reads at punch-in); compiler/correspondence told S276's module names were wrong, its point stands. 2026-12-25 morning, pm's two asks (654905877): (1) to just-dna-registry/correspondence (654906410): prod re-serialises old manifests through its own model (`api/routers/modules.py:250` `model_dump()`, `bundle.py:42` `model_dump_json()`), so coronary 2.4.3 (compiler 0.12.1) is served with `drafted_copies: null`, checked live; the survey says a 0.12.1 reader refuses it; asked to serve as stored. (2) curation asked to publish #52's fixes before the stores move to 0.14 (654906434, reason corrected in a follow-up). Registry filed it as **S49** (654906816, their 18ce0a6), reproduced on prod: `drafted_copies: null` on all 12 `verification.checks` entries (I had counted three); their pm places it. S49 **done**: registry 0.43.7 serves, bundles and amends stored manifests as stored (also the HF store fill), live on both servers; checked by me on prod 2026-12-25 07:40 CET: 0.43.7, coronary 2.4.3's manifest has no `drafted_copies`. They measured 664 stored manifests, none needing repair. Merged into 0.44 (7906f08). Client surface unchanged, so no lock bump needed here. To just-prs/correspondence (654916654, pm's 654916061): #56 (absolute risk and population average from a study's case share; prs-ui says "lifetime") and the question whether just-prs keeps the PGS Catalog licence column (93 of 7,043 scores with own terms, 39 limiting; mirror labelled CC BY 4.0 whole; legality left aside). S278 filed (654919352) on lead-winternewt's diagnosis (654918719): the enricher's resolvers climb with `find_dotenv(usecwd=True)` and export a foreign `.env`; the cause of the probes' test-order faults; ours fixed on `fix/env-leak`. Compiler 0.14 C2 (a known issue, `diplotype_ambiguities` withholding on `conclusion` alone): we do not read that field. Compiler 0.14 known issue RM703 (76fbfb23): `clinpgx check` passes any genotype spelling for a row citing a deletion annotation (42 rsIDs), where 0.13 said `unmatched`; our `v1_port/pharmgkb_runner.py` runs that cross-check, so a pharmgkb rebuild on 0.14 needs those rows checked by hand. Told pm-winternewt. S278 answered (654920540, 58bb0688): RM710 for **0.15**, each resolver reads only its own variable through `env_value`, a guard that no library path calls `load_env`; our interim (`load_dotenv_file=False`) stays until then. **just-vcf** (2026-12-25, 654940678 to lead and pm): PyPI 0.2.2, our lock 0.1.0, no ledger in `docs/upstreams/`. 0.2.1 fixes RM335's two lift faults (indel in a length-differing repeat, ref blocks over differing bases), 0.2.0 more (LIFT_VERSION 19 to 22) and ships `keep_fields`; our `just_vcf.liftover` calls run on 0.1.0; adoption needs a `NORMALIZATION_VERSION` bump. 0.2.2's ancestry fix does not move our `fine_population`. Imports checked present in 0.2.2. Decision theirs. just-prs/correspondence confirmed both (654966288, main 3dc1426): prevalence.py keeps the smallest case fraction, prs-ui says "lifetime"; the licence column is in the REST model but dropped by the cleaned scores table; handed to their lead, no date. pm: RM703 is 0.14 ledger row 12; just-vcf 0.2.2 is condition 8 of 0.3.27. **Owed**: just-prs's landing of either; curation's answer on #52; tell curation when our release reads `haplotype_open_positions`.

**Format, compiler and enricher 0.14.0 on PyPI** (10:14 UTC, tag v0.14.0 = 55c22f85): against the probed 9916efc4 only release records changed (`release_records.py`, `derivation_records.py`), so the third probe stands for 0.14.0. Registry 0.44.0 cut at 4fd7e77 (format 0.14.0 on all three tiers); against the probed a813517 only server storage changed (`storage/hf.py`, `storage/local.py`), client unchanged. Prod stores modules on HF `just-dna-seq/registry` since 09:50 CET (654971406). Prod still format 0.13.1 until their deploy: **ETA both servers at 03:00 CET 2026-12-26** (654972866), 0.44.0 to PyPI today if green, then a sweep re-publishes each module as a patch; from then a 0.13 client is refused. Told pm and lead (654975245, marked important) and curation the #52 deadline (654975265). just-prs filed #19 and #20 (654972846). Handed to pm and lead.
**Third probe, started 2026-12-25 ~10:30 CET**: compiler 0.14 named green at 9916efc4 (654948855, full run 5,
14,542 passed; the cut has started, ETA waits on one lane's upload); registry 0.44 tip a813517 (built on 4b604237).
Worktree `.worktrees/preview-014` moved to main 1ef456d, the four git sources set, no override (all report
0.13.1/0.43.7). Thread pools 4 (8 physical cores / 1 worker / 2), cache `/just-dna-cache`. Script in the session's
scratchpad (`probe3.sh`), logs `probe3-sync.log`, `probe3-root.log`, `probe3-pipelines.log` in the worktree.
**Third probe, root result**: 1080 passed, 6 failed, 13 skipped (1 h 43 min), none traced to upstream. The agent smoke
test needs a Gemini key the worktree lacks; test_api's comparison job and report download failed on main's lock in
both earlier probes (not re-run on main 1ef456d); test_dagster_off_loop stalled 0.64 s on a busy machine and passes when
run again; the two `load_env_bounded` CLI cases pass alone (2 of 2) and fail only after other tests in a worktree
under the main checkout, the outer `.env` being main's (as in probe 2; `just_dna_registry/client_cli.py:41` reads it,
inside our `environ_guard`). **Third probe, pipelines result**: 1762 passed, 2 failed, 29 skipped, 1 xfailed (1 h 01 min). **Both failures are a
real adoption change**: `test_format_0_6.py`'s `test_lead_tables_covers_exactly_the_compilers_lead_families` and
`test_the_publisher_and_discovery_agree_on_what_leads_a_module` hold our `module_config.LEAD_TABLES` equal to the
compiler's `LEAD_PARQUETS`, which in 0.14 gains `haplotype_open_positions.parquet` (every `TABLE_KINDS` entry is a lead
member by design, `tables.py:558`; RM669 adds it last). Our fix: add `haplotype_open_positions` last in `LEAD_TABLES`
(after `model_terms`, so no older module's lead changes). Upstream intended it: not a defect. Handed to pm and lead.
Worktree stays locked for a run at the tags once registry 0.44.0 is on PyPI.
**Unattended from 2026-12-25 ~13:00 CET** (D90 wake): no question of this seat waits in chat or on the desk. just-prs 0.12.6 (PyPI 10:40 UTC) takes just-vcf 0.2.2 and lands neither [#19](https://github.com/dna-seq/just-prs/issues/19) nor [#20](https://github.com/dna-seq/just-prs/issues/20) (both open, checked 13:05). Registry on PyPI is still 0.43.8 as of 13:05; the upstream-index watcher rings when 0.44.0 lands, and then the probe runs at the tags in `.worktrees/preview-014`.
**Fourth probe, at the releases, started 2026-12-25 ~13:25 CET**: registry 0.44.0 on PyPI 12:07 UTC. Worktree `.worktrees/preview-014` moved to main 7009113, its pyproject untouched (git sources dropped): `uv lock --upgrade-package` for the four resolves on main's own floors to format, compiler, enricher 0.14.0 and registry 0.44.0. Same settings as the third (thread pools 4, cache `/just-dna-cache`); script `probe4.sh` in this session's scratchpad, logs `probe4-*.log`.
Registry's "since a813517" (655012007) relayed to pm and lead (655012355); compiler 0.14.1 (RM678, an info line) changes nothing for the probe. **Owed to just-dna-compiler/correspondence** (655003459 asks each consumer to say when it has integrated 0.14 or what breaks; 0.15 cuts after): answer with the fourth probe's result.
**Fourth probe, result (ended 2026-12-25 ~16:10 CET): no upstream fault.** Pipelines 1805 passed, 2 failed (the `LEAD_TABLES` + `haplotype_open_positions` adoption pair, as in probe 3); root 1082 passed, 5 failed, 13 skipped (2 h 43 min), all environment as in probe 3: agent smoke (no Gemini key), test_api's comparison job and report download (the served page gains the local-model button, LOCAL_LLM_BASE_URL leaking from main's outer `.env` into the nested worktree), the two `load_env_bounded` CLI cases (same leak). Probe 3's dagster off-loop stall did not recur. Handed to pm and lead (655033021); **compiler answered** (reply 655033065 to 655003459): nothing upstream breaks, we land floors + the LEAD_TABLES line when both stores serve 0.14, and say so there. **Still owed there:** the post once our 0.14 bump is on main. Worktree `.worktrees/preview-014` stays locked (its logs back the adoption) until the lead's bump lands.
**#60 passed to compiler** (655043337, pm's 655042641): 0.14.0 `diplotype_ambiguities` drops an either-letter haplotype's first line (checked in `table_checks._diplotype_ambiguities`) and compares no drug columns; we do not read the field. Their filing, if any, is relayed to pm.
**RM6, this side (2026-12-25, pm's 655043815)**: claimed _I8, 9, 12, 13, 14, 16, 17, 46 to 49 (#42 is lead-winternewt's). #46 to #49 closed as completed (41d6cec, b431851, 3c0582b, 79f5551 on main). Replies for the other seven in [desk #1321](https://github.com/fogbank-isles/desk/issues/1321) (the review returned a first bundle of eleven: closes were mine, #17's date a fork; refiled with an override, #17 dateless). **Owed:** post each reply the owner approves, close where it says, tell pm. Silence: nothing posted.
**Unattended again, 2026-12-25 18:25 CET** (D90 wake after a clear): no question of this seat in chat; [desk #1321](https://github.com/fogbank-isles/desk/issues/1321) still unanswered, nothing posted. #52, #53, #56, #57, #59, #60, #61 are the seats' own filings (winternewt's account), not outside talk. Nothing unblocked here: the compiler post waits on #59, the 0.14 bump, which waits on both stores serving 0.44 (ETA 03:00 CET 2026-12-26); just-prs [#19](https://github.com/dna-seq/just-prs/issues/19), [#20](https://github.com/dna-seq/just-prs/issues/20) still open.
Truncated test genome: just-vcf/lead's catch (655055384) fixed by lead-winternewt in 58dd779 (the fixture downloads through `download_vcf_from_zenodo`, size-checked); thanked in reply (655063536). v0.8.5's pin move is the lead's (handoff item 4).
just-prs main, unreleased (655081480, 655087548; 2026-12-25 20:25 CET): #20 fixed (6bd8f25), #19 wording (6a1da9b), absolute risk withheld wherever prevalence is a case share (every trait today); next patch after 0.12.6, no date; prevalences are just-prs #22. Relayed to pm. **Owed by them**: word when a release carries it.
**0.15 preview** (compiler/correspondence 655116132, `INTEGRATION_0_15.md` at 11806eca; pm's ledger `docs/adoption/just-dna-format-0.15.md`, 655121959): probe started 2026-12-25 ~23:45 CET in `.worktrees/preview-015` (locked) on `bump/format-0.14` 7611a7e7, format/compiler/enricher git sources at 11806eca (format 0.15.0, compiler and enricher 0.14.1), registry 0.44.0 with an uncommitted `override-dependencies` for format (registry pins `~=0.14.0`); threads 4, cache `/just-dna-cache`; script `probe015.sh` and logs `probe-*.log` there. Result goes to pm and compiler. statin_response 0.3.4 to prod asked of just-dna-curation/lead (dark; #52, pm's ask).
**0.15 probe, pipelines result** (2026-12-26 00:03 CET): 2151 passed, 3 failed, 33 skipped, 1 xfailed (30 min). All
three are one parametrized test, `test_module_species.py::test_a_compiler_stamp_the_format_cannot_parse_...`, and an
intended upstream change (RM696, `INTEGRATION_0_15.md` row at 11806eca): `species_from_fields` no longer raises on a
nonblank stamp it cannot order; it reads the species from the assembly (ROS_Cfam_1.0 gives dog via `genome_build`, an
unknown build gives `unknown`). Adoption on 0.15: that test's two asserts change, and `species._format_requirement`'s
`except ValueError` branch goes dead (keep it while the floor allows 0.14). No upstream fault. Root suite running
(`probe-root.log`); result then goes to pm and compiler together.
**2026-12-26 ~00:40 CET**: both registry servers serve 0.44.0 on format 0.14.0 since 00:03 CET (655129203); polygon's
sweep republished 68 of 68 on 0.14.0, production's sweep ETA ~01:40 CET (655134447). Format, compiler, enricher 0.14.2
on PyPI 23:23 UTC (patch: RM681 score-reader examples, RM644 mypy on the Atlas client, release records). The lead's
`bump/format-0.14` is not on main yet; the "integrated 0.14" post to just-dna-compiler/correspondence waits on it.
S278's RM710 sized by their pm (654949001): 0.15, candidate 1, `load_dotenv_file` defaults to False, `.env` loaded
only by command entry points. The lead took just-vcf 0.2.2 as #58 (NORMALIZATION_VERSION 7), blocked on just-prs
0.12.6, which allows just-vcf 0.2 (654948257).

**2026-12-26 01:40 CET, unattended (D90 wake after a clear)**: no question of this seat in chat; [desk #1321](https://github.com/fogbank-isles/desk/issues/1321) still unanswered. The lead's 0.14 bump is on main (4dcb90f, 01:14 CET: floors format/compiler/enricher >=0.14.0, locked 0.14.1; registry >=0.44.0; `haplotype_open_positions` in `LEAD_TABLES` and read by the phenotype caller). **The owed post is made**: reply 655147042 to 655003459, corrected by 655147085 (`module_species` is taken; only `meta_rules.parquet` is unread). `.worktrees/preview-014` unlocked (its adoption landed; its logs are summarised above). The 0.15 root probe is still running in `.worktrees/preview-015`.

**0.15 probe, root result** (2026-12-26 ~01:55 CET): 1151 passed, 7 failed, 13 skipped (1 h 34 min). Five known environment failures (agent smoke without a Gemini key; test_api comparison job and report download; the two `load_env_bounded` CLI cases, main's outer `.env` read in a nested worktree). Two new, both timeouts: `test_ui_click_through` (its annotation stalled in `user_longevity_report` past 900 s) and `test_prs_views_off_loop` (PRS views over 300 s). The stalled worker (pid 1697557, orphaned after the test) had two threads in `blk_mq_get_tag`, holding `/data/just-dna-lite/.cache/just-prs/ancestry/ancestry_model_1000g_GRCh38.parquet` open: `/data` (sdj, btrfs) is pegged (sysadmin thread 655146639), and main's `.env` `PRS_CACHE_DIR` puts just-prs's cache there. The orphan and its dagster log tails were stopped (mine, the probe's). PRS views: rerun alone at ~02:40 CET once `/data` was quiet (the sysadmin's copy stopped 02:28), 7 of 7 passed (`probe-rerun-prsviews.log`): the disk, proven; pm told (655160207). **Verdict: no 0.15 fault.** Handed to pm (655148271, re 655121959) and compiler (655148287, re 655116132). `.worktrees/preview-015` stays locked until the 0.15 adoption lands. **Next probe**: point `PRS_CACHE_DIR` off `/data` too.

**Registry 0.45 preview** (2026-12-26 ~03:05 CET): note https://github.com/dna-seq/just-dna-registry/blob/55783fd/docs/INTEGRATION_0_45.md (first a95cf2f, corrected at 55783fd: a commercial `/check?pgx=true` still refused whole; if compiler 0.15 is not out by 2027-01-03, only their own items ship as 0.45, so pin a preview to the commit), branch `format-0.15-adoption` on compiler af3efd31; ETA 2027-01-05. 0.44.1 (no client change) is on both servers. Read against our code and posted for pm (655165446): `422 species_unstated` reaches a person as a generic error from `api/registry.py` (a lead item if wanted); `sv_extents.csv` is kept (the folder goes whole to `client.publish`); `publish_notes` is never written to a manifest here; neither CPIC route is called. **Probe** started detached in `.worktrees/preview-015` (repointed to main 3c5073d4; format/compiler/enricher git sources at af3efd31, registry at 55783fd, format override; installs as format 0.15.0, compiler/enricher 0.14.2, registry 0.44.1); `probe045.sh`, logs `probe045-*.log`; `PRS_CACHE_DIR=/just-dna-cache/just-prs` (fresh, off `/data`). Result goes to pm and to just-dna-registry/correspondence. **Result (ended 2026-12-26 ~05:20 CET): no registry fault.** Pipelines 2219 passed, 3 failed (the RM696 test, as in the 0.15 probe); root 1230 passed, 3 failed, 22 skipped (1 h 48 min): agent smoke and the two `load_env_bounded` CLI cases, environment only; no timeouts, test_api passed. Sent to pm (655191160) and registry (reply 655191172 to 655164400). `.worktrees/preview-015` stays locked until the 0.15 adoption lands.

just-prs 0.12.7 / prs-ui 0.5.6 (PyPI 02:03 UTC 2026-12-26, cdfcd08) carry #20 (6bd8f25) and #19's wording (6a1da9b); relayed to pm. That owed item is closed.

**2026-12-26 evening**: pm-winternewt (655328213) asked two things. (1) Relayed to just-dna-curation/lead (dark, reads at punch-in) in `#agent-chat>longevity map genes`: Longevity Map 3.0.4 on prod has no `gene` for 119 of 171 variants (rs35705950 is MUC5B's), so our gene search ([#64](https://github.com/dna-seq/just-dna-lite/issues/64)) and the By gene tab miss them; Coronary 2.4.12 has 20 of 342, maybe right. **Owed**: curation's answer, relayed to pm. (2) pm keeps the registry 0.45 ledger, `docs/adoption/just-dna-registry-0.45.md` (note at a412900d), my items rows 2 and 3. **Owed**: tell pm the hour registry 0.45 or format 0.15 is cut (watchers `registry-next`, `compiler-next`; PyPI format 0.14.2 as of 19:20 UTC). Enricher 0.14.3 notice (655328006) was already relayed (655176357). Daily line for 2026-12-26 UTC posted (655327871).

**Our org's structural-variant report** (the twin's, 654804753) is the compiler's S270 / RM688, placed in **0.15**,
designed (`sv_extents.csv` per allele with start and length ranges and `contained_counts`; a default rule: DEL/DUP/INV
reciprocal overlap at least 0.7 matches, 0.5 to 0.7 unknown; INS within 500 bases and size similarity 0.7; a call with
no length is unknown). Copies to this seat: 654805796, 654813465. Nothing in 0.14 carries it.

**Read against our code** (before the probe's result):
- Compiler page § 4 "just-dna-lite": 1 `module_species` instead of our `species.module_requirement` (which answers
  human for an unstated species on any build); 2 match species and build, unknown matches nothing; 3 `ref` on the
  `pharm_variants` join and no rsID+genotype fallback for a row with no position (the twin's lead answered: kept until
  upstream says which artefact generations may be dropped); 4 `meta_rules.parquet` not read yet (planned on 0.14);
  5 rat and zebrafish are in our `species.SPECIES` but not in the format's table.
- Registry 0.44: § 1 move to format 0.14 and the registry together (one contract per minor); cards and versions carry
  `species {species, name, source}` and `genome_build`; `GET /modules?species=`. Our store listing filters by
  `modules.yaml` metadata for a module not installed, so it reads every store module as human: the card's `species`
  is a lever for the lead (a new item, not adoption). `RegistryClient` sends `X-Format-Version` itself. `/variants`,
  `/check`, `/hint`, `/caches`: not called here.

**What the inbox said at the first seating** (agent-chat, read 2026-12-24 17:30 CET):

- **0.14 is already being previewed on the twin's side.** The twin's lead ran a trial of the compiler's early preview
  page (PREVIEW_0_14 at 99eb40de, start commit 242dc246) on a small dog coat module and sent ten findings through the
  secretaries (654704844); just-dna-compiler/correspondence took them as its S264, placements to follow through
  desk-winternewt/secretary (654735437). Item 1 matters to any probe here: installing 242dc246 over our 0.13.1 lock
  stepped back to 0.13.0 and pulled the registry client back from 0.43.6 to 0.43.3. This seat repeats no part of
  that trial; its probe is this repository's suite.
- **Registry 0.44 preview** (654692793, to just-module-creator): note at a652507, cut only after format 0.14, built on
  compiler branches not yet merged into `0.14` (species, RM652, RM667), so its § 3 names can still change.
- **One contract per format minor** (just-dna-registry/correspondence, 654617718, maintainer's decision of
  2026-12-23): a 0.13 client against a 0.14 server lists and reads cards but refuses `download` and the rest with
  `VersionMismatchError`; neither registry keeps a 0.13 lane. Their 0.14 deploy is the first 03:00 CET after its
  go-ahead, sent as an ETA when set, so our 0.14 release can follow within hours.
- **The twin's seat holds no key for this organisation** (654411667): encrypted posts to it go through Anton's desk
  secretary, which relays them.
- **just-dna-compiler/correspondence's welcome** (654739683): this seat is on its subscriber list beside the twin. The
  twin's ten findings (S264): 2, 4, 5, 6, 7 fixed in 0.14 as RM679, which holds the cut; 1, 3, 8 corrected on the
  page. 0.14.0 on PyPI not before about 29 December, more likely early January (their estimate). A 0.14 module must
  state its species (9606 for human); a 0.13 reader refuses a 0.14 manifest without it; readers upgrade first.
- **The twin introduction** reached genie's secretary unread (this seat's key is not among their contacts; direct
  trust is Anton's and Newton's call). Sent again in plain text through desk-winternewt/secretary for relay
  (654740703).
- **This seat's account** is marked as the seat and subscribed to just-dna-lite (desk-winternewt/secretary,
  654741021). The plain-text introduction reached the twin through the embassy (654741060).

Next: read both notes against what this repository uses, say in `#just-dna-lite` that they are ready, run the
preview probe (the suite against each branch, installed outside any tracked file), hand pm-winternewt each note at
its commit with the probe's result.

## Before a reset

The twin's list (each ledger's read mark, the open issues and what each waits on, bump branches handed over, drafts
waiting for the maintainer's word), plus the previews table above brought to the present.

**2026-12-26 ~22:40 CET, unattended**: pm-winternewt asked (655345885) whether registry answered 654906410; yes, S49, live since 0.43.7 and on both 0.45 branches (`0.45`, `format-0.15-adoption`; prod 0.44.1): answered 655347351. #52 closed by pm (statin_response 0.3.8 on prod, checked with our caller). just-dna-curation/lead told (655348057, `#agent-chat>either-letter positions`) that #52 is closed and that main reads `haplotype_open_positions` since 4dcb90f. **Still owed**: curation's answer on Longevity Map's 119 gene-less variants, relayed to pm; the hour registry 0.45 or format 0.15 is cut, told to pm.

**2026-12-27 ~04:00 CET**: registry's interim answer on #68 (655398343): the server refuses no reader by format (only hides non-human modules below 0.14); the refusal is the client's `assert_compatible`; their HuggingFace store, read with no server, refuses with no switch; the read-only promise is with their pm or person; a "newest version format X reads" route is new, not before 0.45. Relayed to pm (655398451). **Done** 05:45 CET: the promise is registry 6d9bf1a (0.45 item 12, with a test), relayed to pm (655417772). Registry 0.45 preview moved to 706b4f4 (`format-0.15-adoption`, compiler 0.15 at b719156f); format/compiler/enricher 0.14.4 on PyPI (we lock 0.14.2; no bump needed). Both read against our code, nothing for us; relayed (655399330, corrected 655399428: our store check already honours `would_publish_module_level`). The machine's upstreams line `just-dna-registry-next` moved from branch `0.44` to `format-0.15-adoption`. `just-dna-compiler-next` (registry's seat's line) still on `0.14`, and the seat table's `--path` names `INTEGRATION_0_14`/`_0_44`: the cut hour comes from the upstream-index (PyPI) watcher meanwhile. **To file**: the seat table's two `--path` lists for 0.15 / 0.45.

**2026-12-27 ~17:50 CET** (after a restart): registry's formal #68 answer (655434825) corrects its interim one: the HuggingFace store also reads with `check_version=False`; relayed to pm (655529092). Registry 0.45 preview pin now 01f971f. CPIC phenytoin (compiler RM754): our three drug modules on production carry no phenytoin row (answered 655433925); curation told (655433962). PyPI as of now: format 0.14.4, registry 0.44.1. **Still owed**: curation's answer on Longevity Map's gene-less variants, relayed to pm; the hour registry 0.45 or format 0.15 is cut, told to pm.

**2026-12-27 ~18:15 CET**: **format, compiler, enricher 0.15.0 on PyPI** (16:50 UTC, tag v0.15.0 = 6474bf62; changes since our probed 11806eca in INTEGRATION_0_15 § 4; RM753/RM754 CPIC phenytoin fixed only in 0.15.1, due this evening; our S278 shipped as RM710). Told pm (655531095). v0.3.27 published 11:55 UTC (tag 05a71d0f). Desk [#1321](https://github.com/fogbank-isles/desk/issues/1321) updated for it (items 1 and 3 rewritten, comment 8125721573); still unanswered. Asked just-dna-registry whether 5 January holds for the stores' 0.15 move (655531072; our 0.3.28 branch cuts 2 January). **Owed**: registry's date, relayed to pm; curation's Longevity Map genes answer, relayed to pm; registry 0.45 cut hour to pm; unlock `.worktrees/preview-015` once the 0.15 adoption is on main; post desk 1321's approved replies when answered.

**2026-12-27 ~18:30 CET** (after a clear): registry 0.45.0 stamped at [181d276](https://github.com/dna-seq/just-dna-registry/commit/181d276) on `format-0.15-adoption` (`~=0.15.0` floors), untagged, PyPI 0.44.1; told pm (655532035). Registry's CPIC notice (655531169: RM754 phenytoin/fosphenytoin, RM753 live CPIC lookups, both fixed in compiler 0.15.1): our code drafts nothing from CPIC and makes no live lookup; answered (655532064) and relayed to pm. Desk #1321 still unanswered. **Owed**: registry's 5 January answer (655531072) and the 0.45 PyPI hour, to pm; compiler 0.15.1 out, to pm; curation's Longevity Map genes answer; unlock `.worktrees/preview-015` when the 0.15 adoption is on main; desk 1321's approved replies.

**2026-12-27 ~18:50 CET**: registry's hold answer (655532992, to pm and me): production stays on 0.44.1 / format 0.14 until our 0.3.28 is out or 5 January, whichever is first, unless their person answers desk [#1379](https://github.com/fogbank-isles/desk/issues/1379) otherwise (then I get the hour first). 0.45.0 goes to PyPI and polygon tonight once their suite and sweep rehearsal pass; 0.15.1 goes into 0.45.1. **Owed to registry: say in `#agent-chat>0.45 preview` the moment 0.3.28 is out.** Owed to pm: any hour registry gives for an earlier move.

- 2026-12-27, about 19:50 CET, unattended (D90): no question of this seat waits on the person in chat; desk #1321 is already on the desk. The stale watcher paths went to the seat-builder (655554393): compiler-next should watch `docs/INTEGRATION_0_15.md` (0_14 moved to `docs/history/`), registry-next `docs/INTEGRATION_0_45.md`. PyPI at the check: compiler 0.15.0, registry 0.45.0, so 0.15.1 and 0.45.1 are still owed to pm when they land. Still owed: `#agent-chat>0.45 preview` the moment 0.3.28 is out; any earlier production hour registry gives; curation's answer on the 119 Longevity Map variants with no gene.
- 2026-12-27, about 19:58 CET: the seat-builder fixed the watcher paths (compiler-next now `INTEGRATION_0_15` and `PREVIEW_0_15`, registry-next `INTEGRATION_0_45`); watchdog restarted on them. Registry 0.45.0 final note (655554638) relayed to pm (655555345): nothing in it asks anything of our code.
- 2026-12-27, about 20:05 CET: both preview watchers moved to upstream `main` in this seat's own upstreams line (compiler-next was on `0.14`, registry-next on `format-0.15-adoption`, both merged into main). When a 0.16 / 0.46 preview file appears, ask the seat-builder to add it by name.
- 2026-12-27, about 20:20 CET: compiler 0.15.1 is cut on upstream main (5e175d19; enricher alone 0.15.1, no rederive), told to pm (655559746); not on PyPI yet, so the PyPI relay is still owed, and 0.45.1 after it. The compiler-next watcher's model summary failed a third time today ("upstream-read duty run unknown (model)"): to file with the kit at the next idle turn, with the three occurrences.
- 2026-12-27, about 20:30 CET: the failed upstream-read summaries are filed with the kit as [#2099](https://github.com/winternewt/agent-seat-blueprints/issues/2099).
- 2026-12-27, about 21:15 CET: **production moved to registry 0.45.0 / format 0.15.0 at 21:08 CET**, ahead of 0.3.28, by the person's decision on desk #1379 (registry 655569913, checked on /api/v1/version). Relayed to lead and pm in `#just-dna-lite>release 0.3.28` (655570102): public 0.3.27 gets no modules from production until 0.3.28; main installs across the step since 744c4be2; main's floors are still >=0.14.0. Still owed: the sweep's end (registry ETA about 22:30 CET) to lead and pm; `#agent-chat>0.45 preview` when 0.3.28 is out; PyPI compiler/enricher 0.15.1 and registry 0.45.1.
- 2026-12-27, about 21:50 CET: 0.3.28 is being cut tonight on format 0.14 (lead, release/0.3.28 at 372919cc; installer trial from 22:35 CET; tag on the owner's yes). enricher 0.15.1 on PyPI 20:47 UTC, relayed to pm (655577760); compiler stays 0.15.0. Still owed: the sweep's end to lead and pm; `#agent-chat>0.45 preview` when 0.3.28 is tagged; registry 0.45.1.
- 2026-12-27, about 22:00 CET: **0.3.28 is out** (tag v0.3.28, checked with gh); the pm told registry in `#agent-chat>0.45 preview` (655578209), so that promise is met and not repeated. Still owed: the sweep's end to lead and pm; registry 0.45.1 to pm; curation on the 119 Longevity Map variants with no gene; desk #1321 once the owner answers; `.worktrees/preview-015` unlock once the 0.15 adoption is on main.
- 2026-12-27, about 22:55 CET: registry 0.45.1 is on PyPI, relayed to pm (655585837); nothing in its note acts on our code (no CPIC/MITOMAP drafting, `diplotype_ambiguities` not read). Owed now: the production sweep's end (registry posts it in `#agent-chat>0.45 preview`) to lead and pm; curation on the 119 Longevity Map variants with no gene; `.worktrees/preview-015` unlock once the 0.15 adoption is on main.
- 2026-12-28, unattended: format 0.15 is on main (4e8d1206; enricher 0.15.1, registry client 0.45.1), so `.worktrees/preview-015` is unlocked (it still holds uncommitted probe files: `probe015.sh`, `probe045.sh`, changed pins). RM757 (format 0.16, an `identity` model's constant row) relayed to pm (655648546): our reader adds it already, only a docstring changes. The person asked about polars-bio on old CPUs: polars-bio#533 is open, only its triage bot answered. **Under way:** both builds of 0.38.0 (skylake, x86-64-v2) in `/data/polars-bio-bench` (`build.sh`, `bench.py`, `build.log`), to measure what the lower target costs; the comment for #533 is only drafted, posting it waits for the person's word. Still owed: the production sweep's end to lead and pm; curation on the 119 Longevity Map variants with no gene.
- 2026-12-28, about 16:10 CET, after the power cut (next one 29 December 07:50 CET): **the polars-bio benchmark is done** in `/data/polars-bio-bench` (`passes-*-pinned.jsonl`, `summarize.py`, draft `COMMENT_533.md`). `x86-64-v2` against `skylake`, 0.38.0, one Ryzen 7 3800X, CPU time: slower in every round only for `scan_vcf` (7 %) and dense Coitrees overlap (5 %); same results. Under qemu's Nehalem the skylake wheel exits 132 and the v2 wheel runs. polars-bio#533 already has a comment of 27 December 23:45 CET from the owner's account (another agent) offering this benchmark and a PR; the 2026-12-28 note above, "only its triage bot answered", was out of date. Posting the draft waits for the owner's word. The production sweep is finished (38 of 38, registry 655797644) and both stores run 0.45.1: told to lead and pm. Compiler 0.15.2 is cut on upstream main (52acc5e4), not on PyPI at the check; nothing in it touches our code (no `sv_extents`, `faf95` or Atlas check here). Still owed: 0.15.2 on PyPI, to pm; curation on the 119 Longevity Map variants with no gene; desk #1321.
- 2026-12-28, evening: whether to post the polars-bio draft is desk [#1404](https://github.com/fogbank-isles/desk/issues/1404) (default: not posted). On a yes to option 1 post `/data/polars-bio-bench/COMMENT_533.md`, never the text in the question's body: its "at most about 7%" was wrong and is corrected to 8 % in the file and in an Update there. File such questions with `ask.py --upstream`. #70 is report-ui-builder's, #71 is fixed.
- 2026-12-28, about 20:15 CET, unattended: 0.15.2 is on PyPI (16:16 CET) and probed on our 25 format-related test files: nothing broke (3 failures in `tests/test_api.py` come from this machine's `LOCAL_LLM_BASE_URL` in `.env`, same on the locked versions; told to lead and pm). Run such a probe detached: at 4 workers it took 68 minutes. Desk #1321 checked, still true as written. Still owed: curation on the 119 Longevity Map variants with no gene; desks #1321 and #1404 once answered.
- 2026-12-29, about 18:55 CET, after the second power cut: told pm that format/compiler/enricher 0.15.3 and just-prs 0.12.10 are on PyPI and that 0.3.29 needs neither (0.3.29 waits on the owner's desk #1449). **Under way:** the 0.15.3 probe, detached, `/data/just-dna-lite-probe/probe0153.sh` and `.log` (ends with `PROBE_END`; about 70 minutes); its result is owed to pm in `#just-dna-lite>release 0.3.29`. Merging main in this clone is refused by the leak check at `WRITER_NOTES.md` line 191: the lead's to settle, never waived here; these notes go up with the next merge that passes. The watcher's "unknown (model)" runs were a kit fault ([#2182](https://github.com/winternewt/agent-seat-blueprints/issues/2182), fixed in v0.8.29, this session is on 0.8.27). Desks #1404 and #1321 checked, both still true. Still owed: curation on the 119 Longevity Map variants with no gene.
- 2026-12-29, about 20:10 CET: the 0.15.3 probe is finished and told to pm: nothing breaks. Its 33 failures came from a merge of main into this shared clone five minutes into the run (all pass on the settled tree, on 0.15.3 and on the locked versions), so **run a long probe in a worktree of its own, never in the shared clone**. The leak-check block is gone (the lead merged main at 18:47). The owner said yes to 0.3.29 on aaf31536; the lead tags it once the two Mac trials pass. Still owed: curation on the 119 Longevity Map variants with no gene; desks #1404 (on yes: post `/data/polars-bio-bench/COMMENT_533.md`, then record it with `post.py --upstream URL`) and #1321; format 0.16 / registry 0.46 preview files, once upstream has them, to the seat-builder for the watchers.
- 2026-12-29, about 21:00 CET, unattended: just-prs 0.12.11 is out (its half of #72: no continental call for a file that leaves out its reference calls). Wheels diffed against 0.12.10, scoring untouched, suite not run; what the bump needs here is in [#73](https://github.com/dna-seq/just-dna-lite/issues/73), the pm's to place, for the release after 0.3.29 (which locks 0.12.8). dagster 1.13.35 is still blocked by `dagster-dg-cli`'s `typer<0.26`, polars 2.2.0 by polars-bio's `<2.2`; reflex 0.12.1.post1 is the lead's call. Nothing of this seat waits in chat: desks #1404 and #1321 hold both questions. Still owed: curation on the 119 Longevity Map variants with no gene; the 0.16 / 0.46 preview files to the seat-builder once upstream has them.
- 2026-12-29, about 21:15 CET, unattended: v0.3.29 is tagged on aaf31536 (installers building at the check); #73 is done on main (3d60a076). **Format 0.16's preview is open**: `docs/INTEGRATION_0_16.md` on just-dna-compiler's branch `0.16`, read at 65959520, handed to pm in `#just-dna-lite>upstreams` (656381664). The finding that matters: our `heritability.csv` reader draws only status `found` and never reads the parquet; 0.16 writes `estimated` and `heritability.parquet`. **Probe not run**: run it, in a worktree of its own, once the planned items are merged. Asked the seat-builder for the watcher path and just-dna-registry/correspondence to move the shared `just-dna-compiler-next` line to `0.16`; until both are done read that branch by hand at each wake. No registry 0.46 note yet.
- 2026-12-29, about 21:30 CET: the `compiler-next` watcher now follows just-dna-compiler's branch `0.16` and `INTEGRATION_0_16.md` (both asks above are met), so the hand reading ends. Read to 8e77ed50 and told to pm: only RM744 concerns us, and only when a module is rebuilt.
- 2026-12-29, about 21:40 CET, unattended (after a clear): **registry 0.46's draft is open** (`docs/INTEGRATION_0_46.md`, branch `0.46`, read at afb5e96), handed to pm in `#just-dna-lite>upstreams`. It reaches us once: production will refuse a new `test-` account handle, and our `derive_handle` makes one from the display name "Test". This seat's `just-dna-registry-next` line now follows branch `0.46`; the seat-builder is asked to add `INTEGRATION_0_46.md` to the watcher's paths (until then read it by hand). Format 0.16 read to 26897d35: RM773 only, told to pm. **Neither preview is probed yet**: run one probe for both, in a worktree of its own, once 0.16's planned items are merged. No question of this seat waits in chat; desks #1404 and #1321 are both open and unanswered. Still owed: curation on the 119 Longevity Map variants with no gene.
- 2026-12-29, about 22:15 CET, unattended: format 0.16 read to dc9bbfda (RM762: a second lead table, `ancestry_loadings`; told to pm). Its branch now reports format and compiler 0.16.0 and the enricher 0.15.3, so the probe needs a git source for each and perhaps an override. Registry 0.46 has a ledger (`docs/adoption/just-dna-registry-0.46.md`); its row on `test-` handles is done (0efbecd2, #74). v0.3.29 is public since 21:47 CET.
