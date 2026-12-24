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
| just-dna-compiler 0.14 | `docs/INTEGRATION_0_14.md` | f681d06f | not run yet | no |
| just-dna-registry 0.44 | `docs/INTEGRATION_0_44.md` | a652507 | not run yet | no |

Next: read both notes against what this repository uses, say in `#just-dna-lite` that they are ready, run the
preview probe (the suite against each branch, installed outside any tracked file), hand pm-winternewt each note at
its commit with the probe's result.

## Before a reset

The twin's list (each ledger's read mark, the open issues and what each waits on, bump branches handed over, drafts
waiting for the maintainer's word), plus the previews table above brought to the present.
