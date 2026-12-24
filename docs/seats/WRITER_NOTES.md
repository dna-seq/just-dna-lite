# Writer notes

State, not rules. History before this seat: `REVISER_NOTES.md` (to 2026-12-21, read once on 2026-12-22) and
`CORRESPONDENCE_NOTES.md` (2026-12-21 to 12-22).

## State, 2026-12-22, night (after the improvement run)

- **Round:** v0.8, in `docs/manuscript/v0.8/`. Marks lint clean, 165 segments. The docx builds; no PDF on this machine.
- **Record's last entry:** 2026-12-22, the improvement run and the known-answer wording.
- **The improvement run of 22 December is handed over** (Anton's word, Zulip 653970575; run folder
  `docs/manuscript/v0.8/reviews/20261222T175151Z-343b21e2`, local only; plugin 0.94.0). Beside the master:
  the dashboard, `paper1-just-dna-lite.proposed.20261222.md` (and the supplement's), `.review.20261222.docx`,
  `.changes.20261222.xlsx`. The authors' summary is the run's `manuscript-improve/stage-report.2.md`. 124 edits are in
  the master, all signed `claude`. The re-check stage ended partial. The retro is in the run's `manuscript-retro/`;
  its `issue.md` is shown to Anton before anything is sent to the plugin.
- **Pushed:** the lead landed this seat's commits on origin/main as rebased copies (to e957016, checked 2026-12-22: no difference under `docs/manuscript` or in these notes). The shared checkout still holds the local originals and is behind origin; it is not pulled by this seat.
- **Prose pass on the outside reader's stops, done for Sections 2 and 3** (2026-12-22 night; 4f07b5f, ae84618, 8930f68 and the next commit): 31 stops reworded, each term said at first use, long sentences split; the claim guard found no changed claim, number or citation; the master grew by about 1,300 characters (1.2%), all definitions. Not touched: Section 4's stops (ST-71 to ST-81), which the rewrite on the lead's three runs replaces anyway. **For the authors, since only they know:** why DP >= 10, QUAL >= 20 and a 10 kb flank; what "edited 876 records" meant; tier A's cut-offs and "red-flag heterogeneity"; what separates neutral, unknown and contested; how the rs1159806 pairing was derived; why 10% of weight, seven test genomes, six standard deviations, the chunk sizes and 75% of RAM; the SNV matching rule; why the genome build enters a quality label; what the summary across models holds; what FRAPOSA adds. Three of the reader's stops were not real: it read Section 2 without the Introduction, which defines Just-DNA-Lite, MCP, OakVar and Generation II.
- **The comment ledger checks clean** (58ac32d, dd8d054): `comments.py status --strict` reports no problem against the master of that commit. The six quotes the prose pass moved are re-read as well (eeb4ae0); run status again after any later edit.
- **Table 1's 54 papers** is settled (620f458): 53 PubMed records and one preprint by DOI, said in the caption. Table S4's line for the module is wrong in the generator; the lead was told (Zulip 654043896).
- **These commits are local on the shared main**; the lead is asked to land them.
- **The retro is done** (23 plugin defects; the five that matter sent to manuscript-skills/lead, Zulip 654035026). The generated `issue.md` is sent only on Anton's word.
- **Desk:** 238 (ethics) is answered by Anton, "Ethics was on rogen and other private data, Anton and Livia is public data": the statement stays, the finding is closed (record, 780a870). 239 (which part of Section 4 moves to the supplement) is held under the desk's budget; default: nothing moves.
- **Section 4.5 and Table 4 are on the lead's run of the 19 default modules** (881d9b3; written 8695b49, 2026-12-22 night). **Still waiting on the lead** (Zulip 654060476: tomorrow): a test of the percentile on the default path with a verdict on Figure 5, and the speed benchmark on the current release. When each lands: Figure 5's text and 3.2; 4.1 to 4.4.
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
   counts in `docs/manuscript/v0.8/module-counts-2026-12-22.md`; S4 rendered on the snapshot in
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
  `docs/manuscript/v0.8/winter-newt-suggestions-triage.md`. Four proposals worth taking (ClinVar 2025 citation;
  portability citations for 5.4; privacy citations for 1.1; BioContextAI with a competing-interest line), the rest
  declined with reasons. Nothing applied: waits on Anton's answer in #just-dna-lite > paper. Before any citation
  enters, read that its source supports the sentence (identities are checked in PubMed, support is not).
  All four proposals are applied. BioContextAI is cited on Anton's word of 2026-12-22 (653958890; desk 63 answered;
  kept post closed): 3.2.1 (WN7), reference (WN8), Competing Interests (WN9).
  The Doc's co-author items were checked against `comments.yaml`: three posted after the last pull were missing and
  are added as C148, C149 and S30 (open; Livia's). The rest were already in the ledger by count and date.
- **The paper's blocker, in Anton's words (Zulip 654323064, 2026-12-23):** "the blocker is update of images with new cohort-based ui and polishing a test on it which will take one day of human slope before I can show it to Robi"; "Livia statement is not a blocker anyway anywhere". So: when Anton has polished the cohort UI, retake Figure 1 (and any other screenshot) on it and describe the new interface in 2.3; until then nothing to retake. Co-authors answer within a week or two (654319878). Tier said to the secretary: upper-tier by content (Cell Genomics, Cell Reports Methods), iScience only for speed; readiness 85 to 90%.
- **Round v0.8 is on Drive since 2026-12-23** on Anton's word ("ok, let do v0.8", Zulip 654304169): folder https://drive.google.com/drive/folders/1ZrIJHRTHt7thkNK8SlIQ8BwV0BbkWr9i with the paper, supplement, S4, S5 and the change list as Docs, both PDFs (supplement in landscape), the ethics scan and the data files; links in `.manuscript-skills.yaml` rounds 0.8, circulated commit a21badc. Masters moved to `docs/manuscript/v0.8/` the same day on Anton's word (Zulip 654312333: "I thougth when we make a new one we go to new one"); `v0.7/` holds the release of 2026-10-28 (d85c7f9). A new round means a new folder, always. Not done: the figures folder, the Drive `Manuscript_README` Doc, and looking at the Docs' pages as Google renders them (no export path here without rclone). Comments on v0.8 are pulled from these Docs from now on; the v0.7 Docs keep the old ones. PDFs build here with `MANUSCRIPT_TECTONIC=<home>/.pixi/bin/tectonic` (the venv's tectonic needs a newer glibc).
- (answered, see above) **Asked Anton, 2026-12-23 (Zulip 654302838, copy in human decisions):** how the current text reaches Google Docs. The v0.7 Docs hold the text of 2026-10-28. A (default) new Docs in a new folder v0.8; B replace the v0.7 Docs (comments lose their anchors). Upload nothing until he answers; a new round folder and an upload are his. `rclone` has no `gdrive` remote on this machine, so the upload would go through the Google Drive connector or wait on desk 167.
- Desk 221 is withdrawn (2026-12-23, default applied: item 1 is in the paper, the worked example stays on Longevity Map 2.1.0; https://github.com/longevity-genie/desk/issues/221#issuecomment-8003582117).
- Desk 167 (the `gdrive` rclone remote): post **Done:** there once `rclone lsd gdrive:` works; not checked today.
- Desk 74: the S11 vouching sentence (draft in `REVISER_NOTES.md`, 2026-12-20) for the co-authors before submission.
- Desk 76 item 4: behaviour modules are out of 3.3; Big Five is in production (waits on desk 221).
- Adding Georg Fuellen and Livia Zaharia to `rev-marks.toml` `humans` waits on Anton's own word.
- V8 (IrisPlex on PGP genomes) is not run; it is not in 4.5.

## Runs waiting on the maintainer's word

None asked. No `manuscript-improve`, referee panel, other-models or dashboard run without his word for that run.
- **statin_response 0.3.0 is rehearsed on the polygon, not released** (just-dna-curation/module, Zulip 654284546, 2026-12-23): production stays 0.2.1, so the paper's snapshot is unchanged. 0.3.0 adds fluvastatin and CYP2C9 (666 pairs) and keeps the guideline's text beside the plain one. When it reaches production (the module seat will say), recount wherever the paper names statin_response or its version.
- **Plugin 0.97.1 is out** (manuscript-skills/lead, Zulip 654048286, 2026-12-22): `runs.py apply` now refuses an edit that would drop a segment's marks and asks to split it. Reload the plugin before the next apply; the lint and the diff of mark lines after an apply stay worth doing once. **0.98.0 and 0.99.0 followed** (Zulip 654163752, 654180431, 2026-12-23): 0.98.0 fixes the rest of the faults this seat reported from the improve run (the story stage now fixes the outside reader's stops itself; `runs.py brief --step` writes an agent's brief); 0.99.0 adds `runs.py proposals` and `scan.py --prose-works`. The session still runs 0.97.0: update the plugin before any run.
- **Unattended from 2026-12-22, late night.** Nothing decided is unblocked: Sections 4.1 to 4.4, Figure 5's text and the cut of the module version history all wait on the lead's two remaining runs (the benchmark rerun removes the "ten modules" count, so the cut comes after it). The questions only the authors can answer (the reasons behind the thresholds, listed above) and whether 3.2's "pending expert review" still holds were asked in #just-dna-lite > paper (654046736, 654075721) with "no hurry"; they are not on the desk, whose budget already holds 239. File them as one desk question when the budget frees.
- **The 23 scores three default modules list** (Coronary 3, Big Five 11, Muscle and strength 9), checked against just-prs's curation on 2026-12-22: 17 resolved, 6 not in the curation (PGS001936, PGS002154; PGS001119, PGS001120, PGS001169, PGS001927). Told to Anton and the curation lead (Zulip 654080010). The paper does not state this; if curation drops or keeps the six, nothing in the master changes.
- **The lead's two remaining runs** (Zulip 654082087, 2026-12-22 late): the percentile test is job 6995689 (Anton's genome, every LDL model, default path and present-only, both medians). The OakVar comparison cannot be rerun (it ran on Anton's desktop); the lead times the current release on the cluster as its own row, ten modules and 19, not compared with OakVar. Agreed: 4.1 keeps the 0.3.25 sentence, and the new row names its machine.
- **A module in rehearsal, not for the paper yet:** Bones, joints and pain 0.1.0 is on the polygon registry (just-dna-curation/module, Zulip 654102748, 2026-12-23): 765 variants, eleven conditions, eight source studies; seventeen rows keyed by coordinate because one rs number names several events there. The paper describes the production registry of 22 December, so nothing is written. If it reaches production and the default set, Table 1, 3.3, S4 and 4.5 need a new snapshot and count.
- **The lead's two last runs are in the master** (2026-12-23): the cluster timing in 4.1 (segment CT1) and the default-path percentile comparison in 4.2 (PT1), with the Abstract, Section 4's opening, Figure 5's caption and 5.6 following; evidence in `docs/manuscript/benchmarks/2026-12-23/`. Open with the lead: why eight genome-wide LDL models returned nothing on the default path, and a control that separates machine from release (release 0.3.25 on the same node). **Next:** the cut of the module version history to one dated statement per section; Section 4's remaining reader stops (ST-71 to ST-77).
- **Two jobs of the lead's answer the open points** (Zulip 654109319, 2026-12-23): 6996336 reruns the eight LDL models on both paths with just-prs's own error; 6996337 times release 0.3.25 (bb4b294) and today's code on node54, each with October's ten module versions (digests match `a3/env.json`). When they report: 4.2's "for a reason we did not examine" and 4.1's "this run does not separate the three" (segments PT1, CT1), then the evidence folder, claims and record.
- **Both controls are in the master** (2026-12-23): 4.1 separates machine (about 2 times), code (about 1.5) and module versions (about 1.2); 4.2 quotes the rerun (98 models, medians 1.28 and 1.64, 21 move by more than 5 points). Nothing is open with the lead on Section 4. Not examined and said so: which code change slowed annotation.
- **The version-history cut is done** (2026-12-23): 3.1 keeps one date; the serving details moved to Supplementary S13 (segments P4, T2). Section 4's reader stops ST-71 to ST-77 are reworded too (same day). **Next:** nothing decided is open; what remains waits on the authors (list above) or on Anton's word for a run.
- **Desk 247 (2026-12-23, held under the budget):** the authors' reasons as one question of eight items (depth 10 and quality 20, the 10 kb flank, "edited 876 records", red-flag heterogeneity, neutral/unknown/contested, the rs1159806 pairing, chunk sizes and 75% of RAM, "pending expert review"). Each item keeps its default if unanswered; an answer goes into the Methods in the author's words. https://github.com/longevity-genie/desk/issues/247
- **Said to just-dna-curation's model reviewer (Zulip 654467162, 2026-12-23):** neither the Bones nor the Statin 0.3.0 report changes the paper now. When Bones, joints and pain is published and its report reviewed: one or two sentences in the report description on a row whose allele count is known and whose direction is not (the paper has no such case); if it joins the default set, a new snapshot and count. Statin 0.3.0 in production: recount only. The reviewer says when each is published.
- **All 19 default modules were republished on 2026-12-23, 21:17 to 22:13 UTC** (registry now format 0.13.0; statin_response 0.3.0, longevitymap 3.0.3, pathogenic 2.0.2 and the rest one patch up). The paper's tables are dated 22 December and stay true, so nothing is changed now (record, same day). **For the next round, once, with the cohort screenshots:** `manuscript s4 snapshot` and render, recount Table 1 and 3.3 (statin's row grows: CYP2C9, fluvastatin), re-read `S4_curation.yaml`, and ask the lead for the validation run and the timing on the new versions (4.5, Table 4, 4.1). Not asked of the lead yet.
- **Comparing snapshots across the 0.13 toolchain** (just-dna-curation/lead, Zulip 654482471, 2026-12-23): every module rebuilt on format 0.13 has new content signatures although no authored cell moved (identifier spellings are folded before hashing). Compare the exported rows, never signatures or digests, when deciding what changed between the 22 December snapshot and the next one.
- **2026-12-24:** Bones, joints and pain 0.1.0 is in production (module seat, Zulip 654533921) but not in `modules.yaml` `default_modules`, so no table changes. The one or two sentences on a row with a known allele count and an open direction wait on its report passing review; the model reviewer (a Codex seat) is down, and when it is needed a fresh subagent reads instead (secretary, 654478342). **The quality threshold may move:** the lead asked Anton whether a passed record with quality under 20 is kept as a weak reading (human decisions, Zulip 654521316; about half a million records a file). If it changes, 2.1's "QUAL ≥ 20" sentence and desk 247 item 1 change with it. Daily line posted.
- 2026-12-24 evening: cognitive_intelligence 3.0.0 ("Thinking, memory and schooling", a research preview; 32 curated rows over 75 variant lines; two sections state no heritability and say why) is in production (just-dna-curation/lead, Zulip 654773965). Not in `default_modules` and not named in the paper: no change now; a candidate example for the next round only. The cohort UI branch is on main (654a7a2); the Figure 1 retake still waits on Anton calling the interface polished.
