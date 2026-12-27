# Adoption ledger: just-dna-registry 0.44.0

Upstream note: just-dna-registry `docs/INTEGRATION_0_44.md` at 4fd7e77, complete for the release and read whole 2026-12-25.
On PyPI since that day. **Both stores are planned to move at 03:00 CET on 2026-12-26** (an estimate by upstream's lead); a sweep
then re-publishes each module as a patch. Ledger kept by `pm-winternewt` under D10. **Split between the two leads,
2026-12-25** (#59): the other side's `lead` builds rows 1, 2 and 4, `lead-winternewt` checks row 6 and the moved stores. Needed on the day: 1, 2 and 4; 1 and 4 are done. The sweeps ended at 01:28 CET: 35 of 35 modules on production and 68 of 68 on the test store.

| # | Upstream item | State | What it means here |
|---|---|---|---|
| 1 | Move to format 0.14 first, then to 0.44, server and clients together (§ 1) | **done** | 4dcb90f. Both stores serve 0.44.0 since 00:03 CET on 2026-12-26 |
| 2 | Cards, details and versions carry `species`; `null` means match nothing (§ 1, § 2) | **done**, 7abfc031 ([#65](https://github.com/dna-seq/just-dna-lite/issues/65), closed 2026-12-26) | the card's species object is read by its taxon id; a card whose species is `null` fits no sample and is never read as human. The store is asked for the species itself, so its totals are right. Test: `test_api.py::test_the_store_s_card_states_its_species_as_an_object`. Not in 0.3.27: it ships in 0.3.28. Every module on production was human on 2026-12-26, so 0.3.27 shows none wrongly |
| 3 | `list_modules(species=9615)` filters on the server (§ 2) | **done** | 7abfc031: the new Catalog asks the store for the species. It filters here instead only where `modules.yaml` states a module's species itself, which the store cannot know |
| 4 | A non-human module is withheld from a client older than format 0.14 (§ 2) | **done** | by row 1 |
| 5 | `haplotype_open_positions.csv` may arrive in a module and in a draft; add it to any own list of authored files (§ 2) | **done** | format ledger, row 11; `haplotype_open_positions` is in `LEAD_TABLES` |
| 6 | After the sweep, modules are new patch versions | **mostly done** | lead-winternewt, 2026-12-26: a fresh first start on main installed all 19 defaults from the swept production store into an empty folder, none failed, in about 17 minutes. Left: that reports made before still open, not checked in a browser |
| 7 | The store can be read from HuggingFace without the server (`RegistryClient("hf://datasets/just-dna-seq/registry")`) | open, for later | a possible second source when the server is down. It refuses an older format too, at opening a version, so it does not help an old app |
| 8 | `compilation.diplotype_pairs` and `diplotype_ambiguities` in the manifest | open | format ledger, rows 8 and 18 |
| 9 | Server-side checks and drafts: `replayed`, `spellable_deletions`, `licence` on lanes, `sides`, `ref` on claims, `missing_ref_count`, `unread_supplements`, `gwas_summary_stats`, `errors_summary`, `species_link`, `would_refuse`, `lane_unreachable`, `species_mismatch`, `declined` (§ 2) | not applicable | our client lists, installs, publishes and runs the store's check; it shows that check's verdict and none of these fields. Extra keys are ignored |
| 10 | Two species mistakes are refused at check and publish; state `species` on an animal module (§ 4) | not applicable now | we publish no animal module; the refusal reaches the user as the store's own words |
