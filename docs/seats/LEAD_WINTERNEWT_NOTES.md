# Lead notes (winternewt's side)

The state this side's lead, `lead-winternewt`, left for its next holder. State, not rules: the rules are the
priming, `LEAD_WINTERNEWT.md` beside this file, then `LEAD.md`, and the kit's role. The other side's lead keeps
`LEAD_NOTES.md`; this seat never writes it.

## 2026-12-11: first seating, on october

- **Seated** at kit v0.1.363 (overlay table from winternewt's desk; account seat-53). Watchers desk, plan, trunk,
  brief, duties, automode: armed and alive.
- **Tools:** the repository had no hooks or watchers of its own; nothing retired, moved or kept beyond what the
  twin kept (`plans/handoffs/`, `.cursor/rules/`).
- **Picture:** not set. Cursor refuses to draw headless (kit #1081); asked in `#agent-chat>avatars` for a seat that
  can draw "Red panda holding two lanterns by a DNA helix". Set with `watchdog.py avatar lead-winternewt --from ID
  --says TEXT` when one replies.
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

- **RM15, building (unclaimed until #703)**: just-vcf in place of the built-in VCF reader, then GRCh37 to GRCh38
  liftover. Branch `build/RM15`, worktree `.worktrees/rm15` (locked for this seat), at af76651 (the spike's parity
  script). The full brief is the first-seating handoff, kept at `.git/seats/handoffs/lead-winternewt/delivered/first.md`.
  New since it: just-vcf answered S3, S6, S7 (their 250a27e, FEEDBACK_HISTORY): genotype threshold reads FORMAT/DP
  (`calls.dp`); INFO/DP and FORMAT/JDP come opt-in via RM310 `keep_fields` in `extra`, never as `dp`; S7 fixed in
  df79474 (unreleased): two records of one REF and ALT are no longer a split, so `rejoin_split` leaves the GBA pair
  as written and warns. Their machine found polars-bio 0.37.0's native library damaged in the shared uv cache:
  check the worktree's `.venv` (`uv sync --reinstall-package polars-bio --refresh-package polars-bio --no-cache`).

## Collision log (trial week from 2026-12-11)

(none yet)
