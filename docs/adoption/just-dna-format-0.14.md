# Adoption ledger: just-dna-format, compiler and enricher 0.14.0

Upstream note: just-dna-compiler `docs/INTEGRATION_0_14.md` at the tag `v0.14.0`, complete for the release and read whole
2026-12-25, with § 5's list of changes since the preview. 0.14.0 is on PyPI since that day. Ledger kept by `pm-winternewt`
under D10. **Split between the two leads, 2026-12-25** ([#59](https://github.com/dna-seq/just-dna-lite/issues/59)): the
other side's `lead` builds rows 1 to 4 and 11 (code to read on `review/format-0.14-code`); `lead-winternewt` builds 14 and 17.
The floors reach main only once both stores serve 0.14.
A row is closed when it names its commit and test, or why not. **Needed on the day: 1 to 4 and 11.**

| # | Upstream item | State | What our code does today (read at 1bd38c4), and the work |
|---|---|---|---|
| 1 | Raise the floors together, format first, with registry 0.44 | open | waits for 0.14.0 on PyPI and for both registries to serve it: no client reads across the minor (CLAUDE.md, "Dependency pins") |
| 2 | Old-reader breaks: new warning codes, `quote_source: supplement`, `missing_ref_count` | open | by row 1 |
| 3 | Read a module's species through `manifest.module_species` (RM652) | open | `species.module_requirement` answers human whenever no species is stated, whatever the build. Right for a module from before 0.14, wrong for a 0.14 one that states only `ROS_Cfam_1.0`. Small: one function and its tests |
| 4 | Match only the same species and build; where the species is unknown, match nothing | open, needs care | `species.annotation_refusal` compares species only, on purpose, since a GRCh37 sample is lifted. D11 gives each species one analysis build, so the check is the module's build against that one, never against the file's |
| 5 | Compare `ref` on `pharm_variants`; no rsID and genotype match for a row with no position (RM533, RM673) | partly met | `ref` is compared on both joins of `hf_logic`. Still open: a table with no placed row at all joins on rsID and genotype, and a null `ref` counts as agreeing |
| 6 | Rules in the new `meta_rules.parquet` (RM28, RM587) | open | not read anywhere. `apply_meta_combinations` reads `meta.parquet`, which leaves these rows out, so such a finding would be missing without a word. The largest row here |
| 7 | `call_floor` on a prediction model (RM653; the column exists only where a module states one, and a reader that ignores it can name an outcome below the floor) | open | not read. The threshold is taken from a line in the module's README (`model_calling_threshold`); the field replaces that interim source |
| 8 | `Compilation.diplotype_ambiguities` and `diplotype_pairs` (RM266, RM594) | open, to size | the phenotype caller works out for itself which pairs fit. Whether upstream's groups agree with it is a check worth running |
| 9 | `gwas_summary_stats.parquet` (RM609) | open, to size | a new optional table; nothing shows it |
| 10 | Rat and zebrafish are in our species list and not in the format's table | open, for the leads | upstream asks whether we need either. Our list holds them only because the sample form offers them |
| 11 | Open positions of a star allele, the new `haplotype_open_positions.parquet` (RM669; read at 560ab3e6) | open, **needed on the day** | not read. `phenotype_caller` takes "either base" only from two `haplotypes.csv` lines at one position (`[AG]`). That form still compiles in 0.14, but not beside an open row for the same position, so a module moving to the new table drops its two lines. Our caller would then read the position as the reference base, and a CYP2C19 *2 carrier with G/G at rs3758581 would be refused again (the fault found 2026-12-24). Upstream's "keeps today's answer" does not hold for such a module here. The work: read the table into the same `[AG]` spelling, matched by rsID or by position. Also, `LEAD_PARQUETS` gains this table, so `LEAD_TABLES` and its equality test follow. **Corrected 2026-12-25:** the published drug_response 0.1.2 and statin_response 0.3.0 hold no such pair of lines, so the fault is live today and is not one 0.14 would bring back ([#52](https://github.com/dna-seq/just-dna-lite/issues/52)). just-dna-curation is asked to add the lines now, and to move to the new table only once a release here reads it; tell `correspondence-winternewt` when it does |
| 12 | Known issue RM703: the ClinPGx check accepts any authored genotype spelling on a row citing a deletion annotation (42 rsIDs); 0.13 reported an unpublished one | open, only for a `pharmgkb` rebuild | `v1_port/pharmgkb_runner.py` runs that check, so a rebuild on 0.14 could let an impossible deletion genotype through. Check those rows by hand, or rebuild after upstream's fix (correspondence-winternewt, 944be21) |
| 13 | New contigs for other species (`23` to `38`, cat's `A1` to `F2`), and a contig held to the module's own build (RM666) | open, check only | our caller-side contig names for a dog or cat file must equal the module's spelling (`species_assemblies`). No published module is about an animal, so nothing shows today |
| 14 | `T2T-CHM13v2.0` is a known build; compare builds through `Assembly.same_as` (RM679) | open, small | `species._ASSEMBLY_SPELLINGS` holds that one pair by hand; the format's table can replace it |
| 15 | Quotes found in supplements: `quote_source: supplement`; read coverage with `LiteratureRow.quotes_checked()`; install `just-dna-enricher[supplements]` where the literature pass runs (RM496) | open, only for a rebuild | `v1_port/runner.py` runs `enrich_literature`. Without the extra some files stay unread and are reported so, never as not found. The report shows no quote coverage |
| 16 | A re-drafted ClinPGx module gains carrier rows for deletions, some without a position (RM533, RM673) | open, only for a rebuild | 82 new rows at 18 rsIDs by upstream's count. Row 5 must be closed before such a `drug_response` is published: an unplaced carrier row matched on rsID and genotype can call a non-carrier homozygous |
| 17 | New cache lanes `gtex_eqtl` (about 900 MB), `gwas_catalog`, `pgs` (RM555, RM607, RM551) | open, small | `pipelines prepare-caches` without `--lane` takes every lane, so it now downloads these too, and nothing here reads the first two. Leave them out of our default, or say their size |
| 18 | Known issue: a `diplotype_ambiguities` group can join pairs that differ only in `conclusion` | with row 8 | compare `phenotype`, `direction` and `clin_sig` before withholding a call |
| 19 | Errors counted by code, `errors_summary` (RM378) | not applicable | we show error sentences to the author and never branch on them |
| 20 | `max_frequency_terms` left `enrich` (RM574); `CpicRecommendation.activity_score` is one string (RM642); CPIC re-drafts and their message texts (RM625); registry comparison text (RM647); `rsid_status` replay (RM633); multi-trait GWAS order (RM607) | not applicable | none of these names is used here (searched 2026-12-25); we draft no module from CPIC |
| 21 | Expression and impact checks: `sides`, `declared_use`, `ExpressionError.result` (RM658, RM665, RM668, RM672); the eQTL lookup; `draft-gwas`; `gwas-summary-stats` pass; model drafting (RM620, RM626); animal rsID placement (RM683) | not applicable | authoring tools; authoring lives in just-module-creator. `pipelines enrich` passes the commands through as they are |
| 22 | Modules from before 0.14 read as human; closed ones keep their closure | met by row 3 | `species.module_requirement` already answers human where nothing is stated |

Preview probes, all `correspondence-winternewt`'s (details in `docs/seats/CORRESPONDENCE_WINTERNEWT_NOTES.md`):

- First, on compiler 242dc246: no failure traced to the preview. Needed a version override.
- Second, on compiler 1e5eeb3e with registry 36f1858 (reported 2026-12-25): the pair installs together with no override.
  Root suite 963 passed, 6 failed, 13 skipped, none of the six traced to upstream; the three timeouts of the first
  probe passed. Pipelines suite 1460 passed, 3 failed (they pass alone, a test-order fault of ours), 61
  skipped, and 37 errors from network resets while fetching data. Those 37 were run again with the caches filled, on the
  same versions, and all pass (reported 2026-12-25), so nothing in either suite is traced to upstream.
- Third, started 2026-12-25 on compiler 9916efc4 (named green by upstream, not cut) with registry a813517: running.
