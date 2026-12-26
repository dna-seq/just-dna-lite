# Adoption ledger: just-dna-registry 0.44.0

Upstream note: just-dna-registry `docs/INTEGRATION_0_44.md` at 4fd7e77, complete for the release and read whole 2026-12-25.
On PyPI since that day. **Both stores are planned to move at 03:00 CET on 2026-12-26** (an estimate by upstream's lead); a sweep
then re-publishes each module as a patch. Ledger kept by `pm-winternewt` under D10. **Split between the two leads,
2026-12-25** (#59): the other side's `lead` builds rows 1, 2 and 4, `lead-winternewt` checks row 6 and the moved stores. Needed on the day: 1, 2 and 4; 1 and 4 are done. The sweeps ended at 01:28 CET: 35 of 35 modules on production and 68 of 68 on the test store.

| # | Upstream item | State | What it means here |
|---|---|---|---|
| 1 | Move to format 0.14 first, then to 0.44, server and clients together (§ 1) | **done** | 4dcb90f. Both stores serve 0.44.0 since 00:03 CET on 2026-12-26 |
| 2 | Cards, details and versions carry `species`; `null` means match nothing (§ 1, § 2) | **open: a fault**, no module shows it yet ([#65](https://github.com/dna-seq/just-dna-lite/issues/65)) | the card's `species` is an object (`{species: 9606, name, source}`), read from the live store 2026-12-26. `species._stated` keeps numbers and text only, so the object is dropped and a dog module would be listed as human, on its dog build. The installed module is read rightly, from its manifest. Every module on production is human today |
| 3 | `list_modules(species=9615)` filters on the server (§ 2) | open | our store page filters after the fetch and reports `filtered_out`; the server's filter could replace that |
| 4 | A non-human module is withheld from a client older than format 0.14 (§ 2) | **done** | by row 1 |
| 5 | `haplotype_open_positions.csv` may arrive in a module and in a draft; add it to any own list of authored files (§ 2) | **done** | format ledger, row 11; `haplotype_open_positions` is in `LEAD_TABLES` |
| 6 | After the sweep, modules are new patch versions | **mostly done** | lead-winternewt, 2026-12-26: a fresh first start on main installed all 19 defaults from the swept production store into an empty folder, none failed, in about 17 minutes. Left: that reports made before still open, not checked in a browser |
| 7 | The store can be read from HuggingFace without the server (`RegistryClient("hf://datasets/just-dna-seq/registry")`) | open, for later | a possible second source when the server is down. It refuses an older format too, at opening a version, so it does not help an old app |
| 8 | `compilation.diplotype_pairs` and `diplotype_ambiguities` in the manifest | open | format ledger, rows 8 and 18 |
| 9 | Server-side checks and drafts: `replayed`, `spellable_deletions`, `licence` on lanes, `sides`, `ref` on claims, `missing_ref_count`, `unread_supplements`, `gwas_summary_stats`, `errors_summary`, `species_link`, `would_refuse`, `lane_unreachable`, `species_mismatch`, `declined` (§ 2) | not applicable | our client lists, installs, publishes and runs the store's check; it shows that check's verdict and none of these fields. Extra keys are ignored |
| 10 | Two species mistakes are refused at check and publish; state `species` on an animal module (§ 4) | not applicable now | we publish no animal module; the refusal reaches the user as the store's own words |
