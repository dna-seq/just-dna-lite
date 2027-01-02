# Seats

The standing roles agent sessions take in this repository, run by the seats kit
(agent-seat-blueprints). A seat is a standing job one session holds, with a written job description
(its priming, below) and a notes file it keeps between sessions. A session takes a seat with
`/seats:seat NAME`, one session per seat.

The kit is an overlay here: the seat table (`.blueprints.toml`) is placed untracked in the clone of
whoever runs seats, and its master copy is on their desk. A clone without it is unaffected, and its
sessions work as `CLAUDE.md` says.

| Seat | Role (the kit's) | Owns | Priming | Notes |
|---|---|---|---|---|
| `lead` | `lead` | `docs/ROADMAP.md`, `docs/DECISIONS.md`, the code, its tests and their docs | [LEAD.md](LEAD.md) | [LEAD_NOTES.md](LEAD_NOTES.md) |
| `correspondence` | `correspondence` (triage and liaison) | `docs/upstreams/`, the issues and outside pull requests, dependency bumps | [CORRESPONDENCE.md](CORRESPONDENCE.md) | [CORRESPONDENCE_NOTES.md](CORRESPONDENCE_NOTES.md) |
| `reviser` | `reviser` | `docs/manuscript/`, the open round | [REVISER.md](REVISER.md) | [REVISER_NOTES.md](REVISER_NOTES.md) |
| `lead-winternewt` | `lead` | shared with `lead` by claim: the plan, the decisions, the code | [LEAD_WINTERNEWT.md](LEAD_WINTERNEWT.md) | [LEAD_WINTERNEWT_NOTES.md](LEAD_WINTERNEWT_NOTES.md) |
| `neon-reviewer` | advisory reviewer & writing editor (Antigravity Neon) | `NEON_REVIEWER_NOTES.md`; advisory reviews and prose edits on demand across this and other repositories | [NEON_REVIEWER.md](NEON_REVIEWER.md) | [NEON_REVIEWER_NOTES.md](NEON_REVIEWER_NOTES.md) |

`lead`, `correspondence` and `reviser` run on one always-on server in Anton's organisation. The lead pushes
`main` (a fast-forward); the other two commit and the lead pushes what they committed. `neon-reviewer`
runs on Antigravity (Neon), advisory by default, on demand from the maintainer or peer review pings.

`lead-winternewt` is the lead's twin in winternewt's organisation, on winternewt's machine october, its table an
overlay from winternewt's desk. The two leads are equal; a work item is claimed on the forge before either builds
it, and each keeps its own notes file ([LEAD_WINTERNEWT.md](LEAD_WINTERNEWT.md), "Two owners, two leads").
