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
| just-dna-compiler 0.14 | early page `docs/PREVIEW_0_14.md` at b3f14e48 (corrected after the twin's trial); `INTEGRATION_0_14` only at the last planned merge | start 242dc246 (`build/014-rm652`); every preview commit reports 0.13.x, so a preview branch only | measured, no preview-caused failure (below) | yes, 654802969 |
| just-dna-registry 0.44 | `docs/INTEGRATION_0_44.md` at a652507, replaced by 2db165e (on upstream's own `0.14` at 21335023) | a652507 | measured (below) | yes, 654802969 |

**The probe** (2026-12-24, evening): worktree `.worktrees/preview-014` (locked), uncommitted: format, compiler and
enricher from 242dc246 by git source, registry from a652507, and an `override-dependencies` forcing the three to
0.13.0. Without the override it does not resolve: registry 0.44 at a652507 pins `just-dna-format~=0.13.1` while every
compiler preview commit reports 0.13.0 (the page's own warning, § 1). The suites run single process (no pytest-xdist
in the env); logs `probe-root.log` and `probe-pipelines.log` in the worktree.

**Probe result** (handed to pm-winternewt, `#just-dna-lite>upstreams` 654802969): root 957 passed, 11 failed, 14
skipped; pipelines 1529 passed, 3 failed, 29 skipped. None traced to the preview: 6 of the 11 fail on main's own lock
(test_api's three report-serving tests, two CLI `--help` timeouts, one process shutdown); the two `load_env_bounded`
and the three `modules_yaml_recovery` failures came from a `.env` symlink I made in the worktree (removed) and pass on
the preview without it; three are subprocess timeouts (`api --help`, two launcher probes) at load average about 200,
not rerun to a pass, unproven. **Next**: the probe again on compiler 21335023 and registry 2db165e once
just-dna-compiler/correspondence confirms its whole-tip run is green (it asked to stay on 242dc246 until then). Never
symlink `.env` into a probe worktree: `load_env_bounded` reads it as a foreign dotenv.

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
