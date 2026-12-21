# Decisions

The decisions settled with the maintainer, each with the alternative rejected. Numbered in sequence;
an entry is amended by a new entry naming it, never rewritten. The lead seat keeps this file
(`docs/seats/LEAD.md`).

## D1 — The repository runs seats (2026-11-18)

The maintainer adopted the seats kit (agent-seat-blueprints) for this repository.

- **Seats:** `lead`, `correspondence` and `reviser`. The maintainer: "let's have lead seat", then
  "you can also add correspondence and reviser". Not taken: a strategist (`pm`), offered and left.
- **Where they run:** on the always-on server ("it must be on a server"), not on a laptop.
- **Who the lead talks to:** "at least secretary and longevity-loci lead"; its seat table names
  both, with this repository's other two seats.
- **Who else sees the kit:** an overlay, the default offered and not changed. The seat table stays
  untracked, so the clones of other people who commit here are unaffected. Rejected for now: tracking
  the table and the kit's version, which would load the kit into every clone's sessions. `overlay.py
  track` turns one into the other by a pull request.
- **What a seat may do with git:** commit only, the default offered and not changed; the maintainer
  pushes. Rejected for now: the lead pushing its own branches.

## D2 — The lead pushes `main` (2026-11-19), amends D1

D1 left every seat commit-only, the maintainer pushing. After 40 commits had waited unpushed for a
day, the maintainer: "why do not you push to origin, wtf?". The lead now pushes `main` to `origin` as
a fast-forward once its changes pass their tests, its own and the other seats' commits on it. Still
the maintainer's: force pushes, other branches, merging pull requests, tags and releases.


## D3 — Robi Tacutu is Paper 1's corresponding author (2026-12-13)

Georg Fuellen declined the role. Asked on the desk (https://github.com/longevity-genie/desk/issues/62), the
maintainer answered in `#just-dna-lite > general chat`: "Robi is corresponding". Paper 1 v0.7's author block says so
(run change 0102). Rejected: the maintainer as corresponding author, the reviser's recommendation, since he wrote the
software and the text. Robi's own agreement is still to be confirmed before submission.

## D4 — The two owners are equal; either side's answer is carried out (2026-11-18, recorded 2026-12-20)

This repository has two owners, each with a lead of their own (`lead` with its desk, `lead-winternewt` with its own).
A repository-wide question goes to the desk of the side whose seat claimed the item. Its answer is carried out as given
and written where both sides read it (this file, or the item's own record). Neither side reconciles it with the other
first. Winternewt, 2026-12-20, through agents-kit/builder: "For our practical case - either side. Consider us both
equal owner's so either side's decision is executed without reconciliation. We're both to swamped with items to do
bureaucracy. Consider written solution as orally discussed and agreed by both parties by omission, which we, mostly
do". The question was first raised 2026-11-18, in the seat-builder's session; the seat-builder's reading supplies the
desk rule, and the kit records the twin design as its D362. Rejected: a decision that waits until the other owner has
agreed, or a reconciliation step between the two leads, because both owners are too busy for that step.

## D5 — The app's layout: samples and cohort in a sidebar, one comparison view for a cohort (2026-12-21)

The new UI keeps the sidebar-plus-main shape of the current app. The sidebar holds the cohort on top (name chips,
**Open cohort**) and the samples below, grouped by folder with a search. The main area shows the selected sample's
analysis tabs; with a cohort open it shows the comparison across its members only. The maintainer, of the review with
mockups in `#just-dna-lite > comparison report`: "I agree" to the cohort above the samples (layout A over B, three
columns, which crowds below about 1,300 pixels), "you have cohort and samples as ... sidebar and analysis tabs as main
area", and "I think it is overkill to generate each person separately everywhere". Rejected: per-person tabs (analysis,
polygenic scores) inside the cohort view; a person's own analysis stays one click away in the sidebar.
