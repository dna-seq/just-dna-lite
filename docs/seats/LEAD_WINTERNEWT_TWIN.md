# What Anton's side did: the twin's trunk, as lead-winternewt read it

The story of the other side's work on the shared trunk, one dated entry per read, newest first. Kept by
`lead-winternewt` (winternewt, 2026-12-24: "You need to see what Anton's side does and record the story at least").
Read from the read mark `LEAD_WINTERNEWT_READ_TO` beside this file to the trunk's head; the mark then moves to the head,
alone in its commit. Each entry names the seat (the commit's `Seat:` trailer), what now works in plain words, and what
touches this side's work or ledgers.

## 2026-12-24, 301a3e4..a1213bb (18 commits, all Anton's)

- **Ancestry models, RM23** (lead, 10 commits, merged from the branch `ancestry-models`, built by a subagent, the
  roadmap says not reviewed when written): a panel classifier over HGDP + 1000 Genomes (`fine_population`) and a
  gnomAD v4.1 frequency mixture (`gnomad_mixture`) beside the old `superpopulation`; `pipelines ancestry run`, a job of
  kind `ancestry` over the HTTP API, `ancestry.json` beside the sample, `docs/ANCESTRY.md`. A Ukrainian class was tried
  and dropped: it learned its cohort's processing (4667e41). Then an independent review's three fixes (07070a8): no
  private just-vcf/just-prs names behind API routes, a lock on `ancestry.json`, a broken file no longer a 500. Left:
  the new UI's tab, publishing the two model files (9.5 MB, installed by hand until then), a report section.
- **Other species, sample side** (lead, c35c18b, a1213bb): a dog, cat, cow, horse or mouse VCF is read on its own
  assembly (named from contig lengths, else its header's reference, else the declared assembly), never as GRCh38; one
  whose assembly cannot be named is refused. `docs/OTHER_SPECIES.md`.
- **Module reading** (lead): a manifest from a newer format no longer drops the module's own species and build, so a
  dog module is no longer offered as human (14ccb7b); a report's run manifest names the README it read by the
  publisher's hash and whether it matched (c210b35).
- **Locks** (correspondence): format, compiler and enricher 0.13.1 (86598e9); registry client 0.43.4, 0.43.5,
  0.43.6 (5e99604, cd36d48, f493c3e), lock only, floors unchanged. Ledgers filled in 87151f2: format 0.13 row 20,
  registry 0.43 rows 6 to 8.
- **Touches this side:** nothing claimed here overlaps; #50 and #51 (this side, closed) are untouched by these commits.
