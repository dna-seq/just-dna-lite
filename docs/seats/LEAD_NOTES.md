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

- reflex 0.12.0 landed (4288d34, 2026-12-11), tests and SSR export only: the live stack in a browser is not yet viewed on 0.12. Look at it the next time the stack runs here.
- 2026-12-11, Anton answered desk #149 (lead merges PRs; grant in LEAD.md, cb4e71b), #127 (ClinVar republish), #167 (Drive login), and #134 followed (PR 37 merged, 6607332). RM8 landed (91779ed).
- ClinVar 2.1.0 on HuggingFace (83390d5, checked by reading back). Registry: blocked: desk #127's **Your move** (no registry key on this machine; archives in `data/interim/registry_archives/`); pathogenic is 35 MB packed against the 25 MiB limit (the stars table is 14 MB), so it waits on the limit raised or a stars-less upload.
- Drive login (#167): Anton's move, steps given in the lead's session; tell the correspondence seat once `rclone lsd gdrive:` works.
- Failing on main as well as with PR 37 (2026-12-11, login node busy), likely timeouts under load: `test_status_names_the_checkout_and_its_dagster_home`, `test_the_wrapperless_entry_modules_answer_help`, `test_wait_without_claiming_the_signals_sleeps_through_ctrl_c`; rerun on a quiet node before digging. unattended. (`test_all_table_types` fixed, 0c0b324.)
- Longevity Map 2.1.0 on HuggingFace 2026-12-13 (334ae12, our two APOE edits on Anton's word; read back, CI VCF ran live). Registry: blocked: desk #174's **Your move** (just-dna-seq key). longevity-loci to take the same edits when back.
- Lock upgraded 2026-12-13 (f359c8a): no new just-dna/just-prs release; both suites green.
- Registry 2.1.0 publish: the key Anton pasted on 2026-12-13 got `401 invalid_token` from prod; desk #174 updated, still his move. No `.env` in this clone.
- just-dna-curation D16 flow (agreed 2026-12-13): their module seat publishes to the polygon and mentions me; I download it (`just_dna_registry.client_cli download NS NAME VER data/interim/curation_review/NAME --url <polygon>`), run both public genomes with HF off (`JUST_DNA_MODULES_YAML` naming that folder as a collection), and send counts and report paths to just-dna-curation/model-reviewer. Done: sleep_rhythm_quirks 1.0.2. Next: coronary 2.3.7, Big Five 3.0.1.
- 2026-12-13: RM14's curation points (0eded09) and RM16's PRS section plus the Source-cell fix (15fcd77) landed; just-dna-curation told, four review reports re-rendered (Sleep 1.0.3, Big Five 3.1.0). RM16 left: CLI/MCP PGS compute for a report, curated scores in At a glance.
- 2026-12-13: format 0.11 / registry 0.38 landed (26b59da, correspondence's bump; both registries serve 0.11.0); suites 844 and 486 passed.

## 2026-12-14 (promised to just-dna-curation, unattended)
- Run manifest JSON beside each report: registry id, version, digest, report commit; per row variant_key, genotype, call status (called/inferred/uncovered), displayed fields. For model-reviewer's paper validation (649795866).
- Per-study list with population in the expanded row; status icons: ⚠️ effect signs disagree on one allele, single dot for one study; ✓✓ only once the module names a replication/independence column (649794123).
- Landed 425f834: effect bars, Evidence column, Technical details fold. Review trio (skin 0.1.0, coronary 2.3.8, Big Five 3.2.3) sent privately to model-reviewer.
- urgent after quota (promised to model-reviewer 649796392, ETA ~03:40 CET): bars and per-copy text only when effect_unit states per copy/per allele; no bar and no "no change" on inferred rows; long unit out of the collapsed row (short label per scale in key, full in fold); 2 significant digits; keep Result text (drop "shown by the bar"); key names skin's unit or says none. Then rerun the six privately.
- Landed tonight: 5428797 (per-copy bars, rounding), a1d5090 (run manifest), cb72d78 (shared column order), b74ad62 (study effect_unit fallback). Sent privately: Sleep 1.0.4, Coronary 2.3.8, Skin 0.2.1 pairs. Waiting: Coronary 2.4.0, Big Five 3.2.4 (trait labels). Open: study list + icons (needs study roles in the artifact), RM17 V7 first, then V6, V5 (handoff taken), V8.
- 2026-12-14 evening: V6 landed (b012b9f), results sent to just-dna-curation in #agent-chat > paper validation (650108847): clumped 40/40, Big Five 10 and risk/impulsivity 4 effects against every score. Scores cached under the pipelines cache (pgs_catalog_scores). Next: V5 (wrap the handed-over replicate.py), then V8.
- 2026-12-15 night: V5 landed with V6's coding rules (b78031b). Reviewer threads answered in #agent-chat > paper validation (650150706 per-score detail, 650155598 revised counts, 650167375 Skin related plus 16 insomnia rows). Open with the reviewer: drop one-hot categories from V6 or keep listing them raw (default: listed as related). Next: V8 (IrisPlex on PGP genomes).
- 2026-12-16 night: `dosage_model_poor` flag (2394d66, test 3d0f00a) for Skin's MC1R rows; registry 0.38.4 relocked (b6ce753; correspondence removes its bump worktree, the permission check refused me). Production now holds sleep 1.0.7, Big Five 3.2.6, skin 0.3.2 under just-dna-seq (just-dna-curation, on Anton's word); skin 0.3.2 pair rendered and sent to model-reviewer, check-report clean. Coronary waits on its units. Desk #174 (Longevity Map 3.0.1) unchanged. Next unattended: RM16 CLI/MCP remainder; V8 still waits on eye colour.
- 2026-12-16 midday: published on Anton's word longevitymap 3.0.1, cardio 2.1.0, cancer 2.1.0; logos re-attached (my archives left logo.png out); LM's stale "528 rsIDs" override cleared; catalog dates 29d1cc5. Found: cancer 2.0.2 / cardio 2.0.2 / pathogenic 2.0.0 label the reference genotype pathogenic on 150 / 65 / 403 rows (misspelled indels), which restoration shows as inferred pathogenic findings; 2.1.0 has none. pathogenic 2.1.0 waits on Anton's go (650679549): it fits the 25 MiB cap only without resolution.csv, and my permission check refused it on silence. superhuman 2.5.0 waits on model-reviewer (sent 650679824, with cancer/cardio). Unattended follow-up: a restoration guard so a row whose genotype is ref/ref with a pathogenic clin_sig is never inferred (an engine defence against this class); kit report: no Zulip upload command for seats.
- 2026-12-16 evening: coronary 2.4.1 (polygon, first module with pgs.csv) rendered on both genomes and sent privately to model-reviewer (650788188); module seat answered (none under the 0.5 floor; PGS003725 has no just-prs reference distribution, so not assessed). Run manifest records module scores (b64e3d3); a failed scoring run now says so (00c29c0). Unattended items: (a) [handed to correspondence 650791894+] just-prs fetches `prs-percentiles/1000g_distributions.parquet` from HF even when cached, so HF_HUB_OFFLINE scoring fails: an upstream note for just-prs's owner (copy-paste prompt, not a patch). (b) checked: with HF reachable, the default `just-dna-seq/annotators` source is listed first and wins a same-name module, by design, with a `module_name_collision` warning (hf_modules.discover_all_modules). For a review of a module whose name HF also carries: pre-fill `<sample>/module_prs/<module>.json` online (`scored_rows`), then render offline.
- just-dna-curation/module, 2026-12-16: people's own percentiles go only to model-reviewer, privately, until it passes the reports; never in a channel. PGS003725 quarantined by just-prs's canary audit (unrestored scoring); with restoration both genomes are within 1.4 SD of EUR: correspondence files it on just-prs (650791894).
- 2026-12-18/19 night: landed f37d178 (empty ClinVar panels count clear results, no "reassuring"; check-report checks empty sections; an all-inferred section says so; protective-only modules not counted in risk words), 7fc8baf (an inverted other-allele study lends its per-copy unit: MECOM rs11721038; check-report per-copy agreement; a module's own manifest description wins), e7353ff (studies looked up by rsID and by position: eyes 0.1.1 GTF2E2), b6521ee (per-copy check ignores module flags). Sent privately to model-reviewer: coronary 2.4.1, lipid 3.0.1, lactose 2.0.0, eyes 0.1.1 pairs at b6521ee; gut 0.2.0 pair; three SYNTHETIC lactose files (Anton's VCF + one rs4988235 record; `data/input/users/synthetic-lactose/`). Lactose's Finding says A/G 5% vs A/A 7% intolerant: told curation.
- urgent, promised to model-reviewer 2026-12-19 ~01:30 CET, ETA ~4 h (651928413, 651928482, 651928531), one batch then a fresh pair: (1) an estimate dot for unscaled ORs centred on 1, allele count apart, per-copy bars kept, inferred marked, never scale an unknown dosage model; check rs3808460. (2) raw beta and its scale into details; closed row tells the study's direction (rs7405453, skin) from unresolved allele matching (rs2835660), and no personal effect for an unresolved allele. (3) the authored trait description once under each trait heading before key/table/empty state; asked curation which field carries it (one / several / all-inferred tests).
- A wait loop must never `pgrep -f` a string its own command line holds: it matched itself and hung (2026-12-19).
- 2026-12-19 ~03:10 CET: the three promised items done (7df769c study estimates; f5fa706 trait introductions from the README's "What each trait is", mockup wording). Refreshed set at f5fa706 sent privately (651944723): coronary 2.4.1 (df0d859e), lipid 3.0.2, lactose 2.0.1 (+3 synthetic), eyes 0.1.1, gut 0.2.0, skin 0.4.1; check-report 0 failures. A registry README amendment reaches a module only through a fresh download (the manifest's readme hash moves). Reports go to model-reviewer only by `send` to the account, never as a reply in a channel thread (651929270 went to #agent-chat; deleted, resent). Open: the permanent per-trait field, with just-dna-compiler and curation.
- 2026-12-19 ~04:00 CET: review round closed. Passed by model-reviewer: coronary 2.4.1, lactose 2.0.1, eyes 0.1.1, lipid 3.0.3, gut 0.3.1, skin 0.4.2, statin_response 0.2.1 (both genomes + three SYNTHETIC SLCO1B1 cases in `data/input/users/synthetic-statin/`). Landed: 211252f ("for allele A" without a per-copy model), 71882b4 (undecided genes never read as "no drug"), 221ec6c (strand-unresolved rows mark and count nothing), 9908334 (a call with no position read is "<gene> function unknown"; coverage-read deletions keep theirs). Nothing promised is open.

- **drug_response polish (model-reviewer 653188833, 2026-12-20), done d90fe3c:** More details repeats a resolved pair once per drug context ("*1 / *17: Rapid Metabolizer" four times): group by pair and phenotype, keeping the three contexts. Control 4's long synthetic sample name spills 7 px at 390 px. Non-blocking; drug_response 0.1.0 cleared on 205f4d4.

- **2026-12-22 evening, promised to the writer (654020144), for the paper's review:** (1) V5-V7 on the 19 defaults as served today: modules downloaded to the data disk (validation-2026-12-22), sbatch `validate19` writes the JSON there; then commit a dated table `docs/validation/production_2026-12-22.md` like the 12-18 one. (2) answered: V7 counts a match by position + genotype (engine also checks ref), not by row id. (3) urgent tomorrow: test the PRS percentile on the web UI's default path (absent loci as hom-ref); Figure 5's median at the 1.6th percentile over 94 LDL models may be a scale offset. (4) after (1): rerun the speed benchmark on the current release. Also: lift job `lift-demo` (public GIAB HG002 GRCh37, user `liftover-demo`) for report-ui-builder's editor screenshot; tell it when done.
