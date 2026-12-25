# Adoption ledger: just-dna-format, compiler and enricher 0.14 (draft, 0.14 is not cut)

Upstream note: just-dna-compiler `docs/INTEGRATION_0_14.md` at e4e45ba6 on its `0.14` branch, itself a draft, and
`docs/PREVIEW_0_14.md` at b3f14e48 (both read 2026-12-25). Ledger kept by `pm-winternewt` under D10. The rows below are
the items that touch this repository, sized before a lead builds. The rest of the note gets its rows when upstream
calls the note complete. Nobody has claimed this adoption: the
other side's lead does not claim it and offers its unpushed trial branch, `trial/format-0.14-preview` (8764270, 638e9d8:
species and build read the 0.14 way, rows 3 and 4), to whoever does. Nothing here is built until a row names its commit and test.

| # | Upstream item | State | What our code does today (read at 1bd38c4), and the work |
|---|---|---|---|
| 1 | Raise the floors together, format first, with registry 0.44 | open | waits for 0.14.0 on PyPI and for both registries to serve it: no client reads across the minor (CLAUDE.md, "Dependency pins") |
| 2 | Old-reader breaks: new warning codes, `quote_source: supplement`, `missing_ref_count` | open | by row 1 |
| 3 | Read a module's species through `manifest.module_species` (RM652) | open | `species.module_requirement` answers human whenever no species is stated, whatever the build. Right for a module from before 0.14, wrong for a 0.14 one that states only `ROS_Cfam_1.0`. Small: one function and its tests |
| 4 | Match only the same species and build; where the species is unknown, match nothing | open, needs care | `species.annotation_refusal` compares species only, on purpose, since a GRCh37 sample is lifted. D11 gives each species one analysis build, so the check is the module's build against that one, never against the file's |
| 5 | Compare `ref` on `pharm_variants`; no rsID and genotype match for a row with no position (RM533, RM673) | partly met | `ref` is compared on both joins of `hf_logic`. Still open: a table with no placed row at all joins on rsID and genotype, and a null `ref` counts as agreeing |
| 6 | Rules in the new `meta_rules.parquet` (RM28, RM587) | open | not read anywhere. `apply_meta_combinations` reads `meta.parquet`, which leaves these rows out, so such a finding would be missing without a word. The largest row here |
| 7 | `call_floor` on a prediction model (RM653) | open | not read. The threshold is taken from a line in the module's README (`model_calling_threshold`); the field replaces that interim source |
| 8 | `Compilation.diplotype_ambiguities` and `diplotype_pairs` (RM266, RM594) | open, to size | the phenotype caller works out for itself which pairs fit. Whether upstream's groups agree with it is a check worth running |
| 9 | `gwas_summary_stats.parquet` (RM609) | open, to size | a new optional table; nothing shows it |
| 10 | Rat and zebrafish are in our species list and not in the format's table | open, for the leads | upstream asks whether we need either. Our list holds them only because the sample form offers them |
| 11 | Open positions of a star allele, the new `haplotype_open_positions.parquet` (RM669; read at 560ab3e6) | open, **needed on the day** | not read. `phenotype_caller` takes "either base" only from two `haplotypes.csv` lines at one position (`[AG]`). That form still compiles in 0.14, but not beside an open row for the same position, so a module moving to the new table drops its two lines. Our caller would then read the position as the reference base, and a CYP2C19 *2 carrier with G/G at rs3758581 would be refused again (the fault found 2026-12-24). Upstream's "keeps today's answer" does not hold for such a module here. The work: read the table into the same `[AG]` spelling, matched by rsID or by position. Also, `LEAD_PARQUETS` gains this table, so `LEAD_TABLES` and its equality test follow. **Corrected 2026-12-25:** the published drug_response 0.1.2 and statin_response 0.3.0 hold no such pair of lines, so the fault is live today and is not one 0.14 would bring back ([#52](https://github.com/dna-seq/just-dna-lite/issues/52)). just-dna-curation is asked to add the lines now, and to move to the new table only once a release here reads it; tell `correspondence-winternewt` when it does |
| 12 | Known issue RM703: the ClinPGx check accepts any authored genotype spelling on a row citing a deletion annotation (42 rsIDs); 0.13 reported an unpublished one | open, only for a `pharmgkb` rebuild | `v1_port/pharmgkb_runner.py` runs that check, so a rebuild on 0.14 could let an impossible deletion genotype through. Check those rows by hand, or rebuild after upstream's fix (correspondence-winternewt, 944be21) |

Preview probes, all `correspondence-winternewt`'s (details in `docs/seats/CORRESPONDENCE_WINTERNEWT_NOTES.md`):

- First, on compiler 242dc246: no failure traced to the preview. Needed a version override.
- Second, on compiler 1e5eeb3e with registry 36f1858 (reported 2026-12-25): the pair installs together with no override.
  Root suite 963 passed, 6 failed, 13 skipped, none of the six traced to upstream; the three timeouts of the first
  probe passed. Pipelines suite 1460 passed, 3 failed (they pass alone, a test-order fault of ours), 61
  skipped, and 37 errors from network resets while fetching data. Those 37 were run again with the caches filled, on the
  same versions, and all pass (reported 2026-12-25), so nothing in either suite is traced to upstream.
- Third, started 2026-12-25 on compiler 9916efc4 (named green by upstream, not cut) with registry a813517: running.
