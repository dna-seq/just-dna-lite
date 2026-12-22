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

1. Section 3.1 and Table 1 against today's registry: blocked on desk 221
   (https://github.com/longevity-genie/desk/issues/221), default keeps the 13 December snapshot.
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
  Three of the four proposals are applied (54d4271). The BioContextAI citation is not taken: the desk's review
  returned the question as the writer's own call (2026-12-22), the default stands, and the kept post
  `hd-biocontext-citation` is closed as withdrawn. It enters only on Anton's own word, with a Competing Interests line.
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
