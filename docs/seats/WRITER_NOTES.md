# Writer notes

State, not rules. History before this seat: `REVISER_NOTES.md` (to 2026-12-21, read once on 2026-12-22) and
`CORRESPONDENCE_NOTES.md` (2026-12-21 to 12-22).

## State, 2026-12-22 (first seating)

- **Round:** v0.7, worked in place (`docs/manuscript/v0.7/`). Marks lint clean, 168 segments. The docx builds
  (`uv run manuscript build ... --no-pdf`); no PDF on this machine (tectonic needs a newer glibc).
- **Record's last entry:** 2026-12-22 (Section 4.5 written; the second web interface in work; Big Five published).
- **Written by this seat:** Section 4.5 Module validation with Table 4, marks MV1 to MV3, ST5 bumped. Signed
  `claude`, so it is shaded as unreviewed until Anton reads it.
- **Local, not pushed:** main is ahead of origin by other seats' commits outside `docs/manuscript/`, so this seat's
  push grant (a fast-forward of commits touching only its paths) does not cover a push now. The lead lands.

## To write next, in order of evidence

1. Table 1 and Sections 3, 3.3, 3.4 against today's registry: decided by Anton on 2026-12-22 (653958020, "describe real
   situation with modules now"; desk 221 item 1 answered, item 2, the worked example, keeps its default). Counts are in
   `docs/manuscript/v0.7/module-counts-2026-12-22.md` (33 modules, 19 default, counted from installed files). The curator
   of just-dna-curation is asked (653958583, `#agent-chat > modules in the paper`) which reports passed review, which
   legacy versions were dropped, and whether the 18 December validation still holds. Write on its answer. Watch: most
   default modules now declare AI authorship in their manifests, so "curated by experts" and Table 1's Curator column
   must change; Longevity Map 3.0.2 has 171 variants where 3.1 describes 528 (2.1.0); the speed benchmark ran on the ten
   modules of 10 October and must say so once Table 1 no longer lists ten; Table S4 covers the ten only.
2. Reports for several people (`pipelines compare-report`, RM20) and cohorts: entered in `CLAIMS.md` as planned claims
   (a58054b), held out of the master while RM20 is "building" and Anton asks for layout changes (2026-12-22).
   The test file is `just-dna-pipelines/tests/test_compare_report.py`.
3. The second web interface (`ui/`, `start-next`): not the default yet; nothing to write until it replaces Reflex.
4. Ensembl-on runtime and memory with the column groups (benchmark a3 predates 6815a4c): not measured; the lead's.

## Open items carried over

- Desk 63: Winter Newt's suggestions are read (2026-12-22): 69 open, triaged in
  `docs/manuscript/v0.7/winter-newt-suggestions-triage.md`. Four proposals worth taking (ClinVar 2025 citation;
  portability citations for 5.4; privacy citations for 1.1; BioContextAI with a competing-interest line), the rest
  declined with reasons. Nothing applied: waits on Anton's answer in #just-dna-lite > paper. Before any citation
  enters, read that its source supports the sentence (identities are checked in PubMed, support is not).
  All four proposals are applied. BioContextAI is cited on Anton's word of 2026-12-22 (653958890; desk 63 answered;
  kept post closed): 3.2.1 (WN7), reference (WN8), Competing Interests (WN9).
  The Doc's co-author items were checked against `comments.yaml`: three posted after the last pull were missing and
  are added as C148, C149 and S30 (open; Livia's). The rest were already in the ledger by count and date.
- Desk 221 is this seat's since 2026-12-22 (relabelled, https://github.com/longevity-genie/desk/issues/221#issuecomment-7953479607).
- Desk 167 (the `gdrive` rclone remote): post **Done:** there once `rclone lsd gdrive:` works; not checked today.
- Desk 74: the S11 vouching sentence (draft in `REVISER_NOTES.md`, 2026-12-20) for the co-authors before submission.
- Desk 76 item 4: behaviour modules are out of 3.3; Big Five is in production (waits on desk 221).
- Adding Georg Fuellen and Livia Zaharia to `rev-marks.toml` `humans` waits on Anton's own word.
- V8 (IrisPlex on PGP genomes) is not run; it is not in 4.5.

## Runs waiting on the maintainer's word

None asked. No `manuscript-improve`, referee panel, other-models or dashboard run without his word for that run.
