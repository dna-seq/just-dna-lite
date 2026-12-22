# Writer notes

State, not rules. History before this seat: `REVISER_NOTES.md` (to 2026-12-21, read once on 2026-12-22) and
`CORRESPONDENCE_NOTES.md` (2026-12-21 to 12-22).

## State, 2026-12-22, night (after the improvement run)

- **Round:** v0.7, worked in place. Marks lint clean, 165 segments. The docx builds; no PDF on this machine.
- **Record's last entry:** 2026-12-22, the improvement run and the known-answer wording.
- **The improvement run of 22 December is handed over** (Anton's word, Zulip 653970575; run folder
  `docs/manuscript/v0.7/reviews/20261222T175151Z-343b21e2`, local only; plugin 0.94.0). Beside the master:
  the dashboard, `paper1-just-dna-lite.proposed.20261222.md` (and the supplement's), `.review.20261222.docx`,
  `.changes.20261222.xlsx`. The authors' summary is the run's `manuscript-improve/stage-report.2.md`. 124 edits are in
  the master, all signed `claude`. The re-check stage ended partial. The retro is in the run's `manuscript-retro/`;
  its `issue.md` is shown to Anton before anything is sent to the plugin.
- **Pushed:** the lead landed this seat's commits on origin/main as rebased copies (to e957016, checked 2026-12-22: no difference under `docs/manuscript` or in these notes). The shared checkout still holds the local originals and is behind origin; it is not pulled by this seat.
- **Next, decided (the handoff of 2026-12-22):** the prose pass on the outside reader's 60 stops (`manuscript-prose-edit`, those passages only); `comments.yaml`'s 12 `now` quotes through the plugin's `comments.py set LEDGER FIELDS --new MASTER` (the script is under the plugin cache's `dna-seq/manuscript-skills/0.97.0/skills/manuscript-coauthors/scripts/`); Table 1's 54 papers. None started: the session of 22 December night ended on the usage limit.
- **The retro is done** (23 plugin defects; the five that matter sent to manuscript-skills/lead, Zulip 654035026). The generated `issue.md` is sent only on Anton's word.
- **Desk:** 238 (ethics) is answered by Anton, "Ethics was on rogen and other private data, Anton and Livia is public data": the statement stays, the finding is closed (record, 780a870). 239 (which part of Section 4 moves to the supplement) is held under the desk's budget; default: nothing moves.
- **Waiting on the lead** (Zulip 654020144, taken): `validate-module` on the 19 default modules as served (a dated
  table in `docs/validation/`), a test of the percentile on the default path with a verdict on Figure 5, the speed
  benchmark on the current release. When each lands: Section 4.5 and Table 4, Section 4.2 to 4.4, Figure 5's text.
- **Waiting on Anton** (posted in #just-dna-lite > paper; desk question filed if the notes below name it): D1 to D6
  of the run's summary, the ethics letter's ground against the figures showing his results (PF-1), Livia's
  contribution line and consent note (line 588's hidden comment), "genome enthusiasts", S13's provenance paragraph,
  the removed "Co-supervising authors" footnote to confirm, what leaves Section 4 and the heading of 1.1.
- **Left in the text by the run:** 60 of the outside reader's 62 stops in Methods and Results (18 in 3.2), listed
  in the run's `manuscript-story/findings.json` (ST-20 to ST-86); a prose pass on them has not run. The comment
  ledger `comments.yaml` has 12 broken `now` quotes; corrections in the run's `manuscript-coauthors/ledger-fields.json`.
  Table 1's 54 papers for Longevity genetics 3.0.2 may be 53 plus a preprint (PR-21): read its study table.
  The supplement jumps S13 to S15; four S14 audit files have no entry.

## To write next, in order of evidence

1. Table 1, Sections 3, 3.3, 3.4 and Supplementary Table S4 describe the registry of 2026-12-22 (19 default modules;
   counts in `docs/manuscript/v0.7/module-counts-2026-12-22.md`; S4 rendered on the snapshot in
   the folder `s4-work-20261222` on the server's data disk, outside the repository, with the lead's generator 071927f, which this shared checkout does not hold yet:
   run it as `PYTHONPATH=<git archive of origin/main src>/src uv run --no-sync python -m just_dna_lite.manuscript.cli
   s4 render ...` until main carries it). If curation ships new versions (trait identifiers, heritability; the
   curator's plan is Zulip 653964481), take a new snapshot (`manuscript s4 snapshot DIR --no-mirror`), render, and
   recount Table 1; `S4_curation.yaml` restates each module's README and needs a re-read then. Left: the worked
   example in 3.1 and S13 stays on Longevity Map 2.1.0 (desk 221 item 2, default); the paper says nothing about which
   module reports passed review; the S4 Google Doc is not rebuilt (`manuscript build
   supplementary/S4_module_sources.md --no-pdf` at the next release); the co-authors have not seen any of it.
   Section 4 was reworked for Livia's C149 (opening as five questions; no number changed): Anton has not read it.
   For the authors, asked in #just-dna-lite > paper on 2026-12-22: whether a whole part of Section 4 moves to the
   supplement (default: nothing more moves), and C128's heading (default: stays until the venue is chosen).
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
