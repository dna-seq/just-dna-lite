# Adoption ledger: just-dna-format, compiler and enricher 0.15.0 (preview)

Upstream note: just-dna-compiler `docs/INTEGRATION_0_15.md` on the branch `0.15` at 11806eca, read whole 2026-12-25. **It is
a preview and still grows**: 0.15 is not cut, and is cut only once this repository, the registry and just-module-creator
have taken 0.14. Read the note again at the cut and add a row for each new section. Ledger kept by `pm-winternewt` under D10.
A row is closed when it names its commit and test, or why not. Nothing here is built before 0.14 is on main.

**Size: a small release for us.** The floors, one test, a few words, and [#63](https://github.com/dna-seq/just-dna-lite/issues/63),
which does not wait for 0.15. **Needed on the day: rows 2, 3 and 4.** Our code was read at ad8b79f and, for what 0.14 changes,
at `bump/format-0.14` (7611a7e7). "The scan" is the latest version of every module on both stores, read 2026-12-25: 103
modules, 97 distinct artifacts, all on format 0.13 or older.

| # | Upstream item | State | What our code does today, and the work |
|---|---|---|---|
| 1 | Structural variants: the new table `sv_extents`, and one shared rule for "is this call the module's variant" (RM688) | open, two parts | **Withholding, now:** a row for people without a large deletion is filled in from a whole genome that lists small variants only, so a carrier reads "you do not have this deletion". Shown on a made-up module through the published compiler and `restoration.restored_rows`; no published module has such a row (the scan). Filed as [#63](https://github.com/dna-seq/just-dna-lite/issues/63). **Matching, later:** `sv_call_verdict` needs a call's type, length and intervals, and the normalized file keeps none of them. Size it when a published module carries such a variant. The table's file reaches our publish and upload lists by itself, since both are built from `ARTIFACT_PARQUETS` |
| 2 | Raise the floors together, format first; six new closed values a 0.14 reader refuses | open, **needed on the day** | as for 0.14: the floors and the registry client move the hour both stores serve 0.15, never before |
| 3 | A compiler stamp that cannot be read now gives the species of the build, no longer an error (RM696) | open, **needed on the day**, small | the 0.14 branch handles the error as "unknown species", and its test expects 0.14's `ValueError` (`test_module_species.py`, the test on a stamp the format cannot parse). On 0.15 that test fails and the fallback is dead code. Such a module on GRCh38 then reads as human, which is right |
| 4 | New reasons for a check that did not run: `no_credential`, `no_client` (RM689, RM711) | open, **needed on the day**, small | the report prints an unknown reason as its bare name ("not run (no credential)"). Two lines in `SKIPPED_CHECK_WORDS`: the author's machine had no key, or lacked the program, for that check. It was not a fault of the module |
| 5 | New warning codes: `haplotype_multiple_bases`, `resolution_off_primary`, `sv_extent_describes_nothing`, `breed_on_human_module` | open, small | read by row 2. A gene-pair module's codes are printed as they are under *Notes for the module's authors*, which is their place. `haplotype_multiple_bases` (RM716) will appear on `drug_response` 0.1.3 once it is recompiled: it gives one version two letters at four places (the scan), as we asked for in [#52](https://github.com/dna-seq/just-dna-lite/issues/52). Upstream says to keep those lines until every reader takes the new open-positions table; ours does from the 0.14 release |
| 6 | Two gene pairs disagree by result, direction, significance or drug advice, no longer by their text (RM708, RM717) | open, a rule to reuse | we do not read upstream's groups (0.14 ledger, row 8). The new rule is nearly the one [#60](https://github.com/dna-seq/just-dna-lite/issues/60) asks of our own caller, so build #60 to it. One difference stays ours: #60 also asks that two texts are not printed as one answer |
| 7 | CPIC's own curation is free to use (CC0); its allele definitions keep the no-sale terms, on a row of their own (RM721) | open, for just-dna-curation | `drug_response` 0.1.3 and `statin_response` 0.3.0 carry the old single no-sale row (the scan). It is stricter than the source now asks, so nobody is misled into selling. Upstream says to draft afresh, never edit the row. Our report prints each licence row as it stands, so the two rows need no change here. The no-sale terms stay on both modules either way |
| 8 | An rsID also placed on a side contig of the reference no longer counts there (RM707) | not applicable today | no table on either store has a row off the main chromosomes (the scan), so no result moves |
| 9 | A deletion genotype the cited annotation cannot host is warned about again (RM703) | open, only for a `pharmgkb` rebuild | this is the fix row 12 of the 0.14 ledger waits on. Rebuild that module on 0.15, not on 0.14 |
| 10 | Upstream's cache lookups no longer export a `.env` into the process (RM710); `${VAR}` in a `.env` (RM719) | met; one line of `CLAUDE.md` to correct | we pass `load_dotenv_file=False` everywhere in the application, and the argument stays. The build note that says upstream's own calls still export a parent folder's `.env` becomes false. They still **read** cache folders from the nearest `.env`, so the argument is still needed. `scripts/finish_pathogenic.py` calls one lookup without it |
| 11 | `breed` on a study of an animal (RM687) | open, for the first animal module | the report does not show it. No module on either store is about an animal. It belongs in the Evidence column, beside the population |
| 12 | Human-only passes refuse a module that names an animal's build and no species (RM706); model frequencies the same (RM715) | not applicable now | we author no animal module, and our module builders write GRCh38. Upstream is adding a named cause to that refusal before the cut (RM728) |
| 13 | A variant drafted only because the gene is the nearest one gets no gene name (RM704); the MITOMAP lane's `[VUS*]` (RM285); indels in `gwas_summary_stats` (RM695); CPIC drafting under a commercial declaration (RM721) | not applicable | authoring tools; we draft none of these here |
| 14 | A download cut in the middle resumes (RM690); clearer refusals for a file that is not UTF-8 or is a broken CSV (RM693), an override of a table outside the overlay (RM675), an invalid species (RM697) | met by row 2 | we get them by the raise. A refusal reaches the author as upstream's own words, and we match none of them |
| 15 | `fully_resolved` for a module with nothing to resolve (RM686); species placement counts and rows (RM699, RM700, RM701); Catalog score terms (RM680, RM682, RM702); summary-statistics time limits and reasons (RM691); remote key comparison (RM692); snapshot checks (RM705, RM714); `field_first_seen` (RM698) | not applicable | none of these names is used here (searched 2026-12-25). A model bound to a Catalog score is not evaluated by our model caller |

**Order proposed to the leads:** [#63](https://github.com/dna-seq/just-dna-lite/issues/63) after 0.3.27, on any format; then rows
2 to 4 in one change when the stores move; row 6 with #60. Rows 7 and 9 are other builders' work and hold nothing here.

The scan, its scripts and the made-up module are kept with this seat's surveys (private), folder `format-0.15-2026-12-25`.

Preview probe, `correspondence-winternewt`'s (2026-12-26, on 11806eca over `bump/format-0.14` 7611a7e7): no upstream fault. Pipelines
2151 passed, 3 failed, all three row 3's test. Root 1151 passed, 7 failed: five from the test environment, two timeouts while the
data disk was stuck; the PRS views file passed whole once the disk was quiet, 7 of 7.
Second probe (2026-12-26, compiler af3efd31 with registry 55783fd, on main 3c5073d4): no upstream fault. Pipelines 2219 passed, 3 failed,
again row 3's test. Root 1230 passed, 3 failed, all from the test environment (no Gemini key, an outer `.env`); no timeouts.

Registry 0.45, from its draft note (`docs/INTEGRATION_0_45.md` at 55783fd, expected 2027-01-05), as `correspondence-winternewt` read it: one
small item. A publish refused with `422 species_unstated` reaches the person as a generic error; name the species to state. It gets its own
ledger when 0.45 is cut.
