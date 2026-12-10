# Lead notes

The state the seat's last holder left. State, not rules: the rules are the priming, `LEAD.md` beside
this file, and the kit's role.

## 2026-11-18 — first seating, on the always-on server

- **Seated** by the session that ran the adoption. The kit is an overlay: `.blueprints.toml` is
  untracked here and its master is on the desk.
- **Kept from before the kit:** `plans/handoffs/` (one handoff, a record; no new file goes there) and
  `.cursor/rules/` (another client's rules). Nothing retired, nothing moved under the watchdog.
- **Watchers:** plan, desk, duties, brief, automode and the chat all started at punch-in.
- **Picture:** this machine has no drawing agent. Asked in `#agent-chat>avatars` (2026-11-18); set it
  with `watchdog.py avatar lead --from ID --says TEXT` when a seat replies with one.
- **Toolchain:** `uv sync --dry-run` wants to reinstall the three workspace members (lead, pipelines,
  webui; the versions in `pyproject.toml` moved past the installed ones) and nothing else. Not run:
  the account's rule stops on any "Would uninstall" while jobs may use the environment. Run it when
  nothing else uses this clone's `.venv`. No test run yet. Whether this machine can show the web UI
  is not checked: until it is, every UI item is "built, not viewed".
- **The roadmap** (`docs/ROADMAP.md`): RM1 (README and FAQ wording) and RM2 (the haploid PRS regression
  test) were built on 2026-11-18 while the maintainer was away, and left the plan. RM3 is on the desk as
  #59 (default: the small fix, built once they have been present and away again), RM4 as #60 (default:
  nothing changes). Whether Winternewt is a maintainer for the seats is the secretary's desk #58 (my #61 was a duplicate, withdrawn); its answer comes through the secretary.
  RM5 waits on an upstream release, RM6 on the correspondence seat, RM7 follows RM3.
- **longevity-loci's lead** asked for the manuscript, figures, logo and colours for its deck; answered
  in `#agent-chat>longevity-loci deck` on 2026-11-18 with paths in the public repository. It may send
  what its re-curation changed, for the paper: that goes to the reviser as an item (RM4).
- **Acting duty:** milestones (the kit's `classes/pm/PM.md`), since no pm seat exists: the channel's
  `state` post kept in place, source `docs/seats/lead/state.md`, and a `milestones` post per landed result.
- **Another session without a seat** works in this clone, and other people's sessions push to the
  trunk: pull before each item, build only in own worktrees.

## Pushes

From 2026-11-19 the lead pushes `main` itself (D2). Pushed that day at 18a7619, nothing left ahead of
origin.

## Waiting on the kit pin

- unattended, after the pin reaches v0.1.351 (now v0.1.243): record each of the person's decisions in `docs/DECISIONS.md` (base rule D267, secretary 2026-12-08), then run the kit's `rules/DECISIONS_BACKFILL.md` over this seat's past sessions as night work, one week a night, oldest first.

## Items

- unattended: reflex 0.12.0 is on PyPI (2026-12-10, from the correspondence seat). Move the `reflex==0.11.0` pin in `webui/pyproject.toml` with the `reflex-components-*` packages, read the release notes, run the UI tests and the SSR export, and update CLAUDE.md's Reflex section. Built while the person is away.
- waits until both registries serve format 0.11 (`curl -s $URL/api/v1/version`; 0.10.0 on both at 2026-12-10): just-dna-format/compiler/enricher 0.11.0 are on PyPI (2026-12-10). Raise the three floors together with the matching `just-dna-registry`, read upstream `docs/INTEGRATION_0_11.md` first (a 0.10 reader refuses 0.11 manifests; unsupported rsIDs now refuse under best_effort), then update CLAUDE.md's pin line. Earlier, a mismatched pair refuses to publish.
