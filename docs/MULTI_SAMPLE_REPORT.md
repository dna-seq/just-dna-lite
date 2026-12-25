# A report for several people: what stands in the way

Asked by the maintainer on 2026-12-20: one report built on the existing report template, with a column per person,
next to each person's own report for comparison. A prototype was built from two public genomes (Anton Kulaga and
Livia Zaharia, all 12 production modules) out of each person's run manifests, the module's annotations and README.
It runs outside the app. This note lists what the app lacks before it can make such a report itself.

## What the prototype shows

- One row per position the module reads, one column per person: genotype with the effect allele in bold, read
  directly or inferred, that person's own result text, and the per-copy effect bar where the module states one.
- A *Compared* column: different with both genotypes read, different where one is inferred, same, or read for one
  person only. Differences come first in every table.
- Per section, each person's read and inferred counts. Per table, the heritability label from the README, as in
  the single report.

On the two genomes, most differences involve an inferred genotype. In coronary 2.4.1, 44 positions differ with
both genotypes read and 110 differ where one person's is inferred. So the read-or-inferred state per cell is the
first thing a multi-sample report must keep.

## The pipeline, before and after

Asked by Anton on 2026-12-20, redrawn on 2026-12-21 after RM21 retired the HuggingFace collection (27b2a9c) and its
per-module dataset assets with it. Read from `defs.resolve_all_asset_specs()` on main. Thick borders: partitioned by
sample.

**Now.** Modules come from the module store (the defaults installed on start, plus what the user installs from the
Catalog or registers locally) and enter the graph as one source, `installed_modules`. Every user asset is partitioned
by sample, and a report ends one sample's chain:

```mermaid
flowchart LR
    store["module store<br/>(production registry)"] -. "install-defaults, Catalog" .-> inst["installed_modules"]
    src["user_vcf_source"]:::sample --> norm["user_vcf_normalized"]:::sample
    qf["quality_filters_config"] --> norm
    norm --> ann["user_hf_module_annotations"]:::sample
    src --> ann
    inst --> ann
    ann --> rep["user_longevity_report"]:::sample
    ann --> exp["user_vcf_exports"]:::sample
    norm --> exp
    ens["ensembl_hf_dataset"] --> ensa["ensembl_annotations"] --> ensd["ensembl_duckdb"]
    ensa --> uav["user_annotated_vcf"]:::sample
    ensd --> uavd["user_annotated_vcf_duckdb"]:::sample
    norm --> uav
    norm --> uavd
    fasta["grch38_reference_fasta"] --> pred["user_variant_effect_predictions"]:::sample
    norm --> pred
    classDef sample stroke-width:3px
```

**Suggested.** The annotation asset takes the name of what it now reads (`user_module_annotations`, a migration of
its run history). The report is a per-sample view model plus a renderer (`build_report_context`, on main), and a
comparison is a new asset partitioned by a set of samples, reading each member's view model and
flagging a module whose version or digest differs between members. `pipelines compare-report` is the same code from
the command line and already exists. **Done 2026-12-25** for the comparison: `user_comparison_report`
(`annotation/compare_assets.py`), after samples that are behind are annotated again (`lite_mcp/version_settling.py`):

```mermaid
flowchart LR
    store["module store"] -. "install-defaults, Catalog" .-> inst["installed_modules"]
    src["user_vcf_source"]:::sample --> norm["user_vcf_normalized"]:::sample
    qf["quality_filters_config"] --> norm
    inst --> ann
    norm --> ann["user_module_annotations"]:::sample
    ann --> ctx["report context<br/>(build_report_context)"]:::sample
    ctx --> rep["user_longevity_report<br/>(tabbed)"]:::sample
    ctx -. "one per member" .-> cmp["user_comparison_report<br/>(partition: a set of samples)"]:::set
    chk["module version check<br/>(same version and digest)"] --> cmp
    cli["pipelines compare-report SAMPLE..."] -. "same code" .-> cmp
    cmp --> out["comparison HTML + manifest<br/>(user folder, not a sample's)"]
    classDef sample stroke-width:3px
    classDef set stroke-width:3px,stroke-dasharray:4 3
```

## Blockers in the pipeline

1. **A report belongs to one sample.** `generate_longevity_report` reads one sample's annotation folder, and the
   Dagster report asset is partitioned by sample. A comparison needs an asset that depends on several sample
   partitions and has its own key (the set of samples and module versions), or a CLI path that takes several
   samples.
2. **Rows are per genotype, not per position.** Each view-model row is the module row matching one person's
   genotype (its result, conclusion, effect and AI prompt). A multi-sample row must join on the position
   (`variant_key`) and hold one result per person. The expanded details (conclusion, studies, technical fold)
   also differ per person and need a per-person layout.
3. **Why a position has no row is not kept per position.** The engine counts coverage reasons per module
   (`restoration.site_coverage`), not per position. A column showing "no result" cannot yet say whether the file
   had another genotype, filtered the call, or lacked coverage. That needs a per-position reason in the output. **Done 2026-12-21:** the engine writes `{module}_unread_sites.parquet` beside each output (`restoration.site_coverage`, `reasons_path`), and a comparison row read for some people only names each other person's reason. Runs from before then say it was not recorded.
4. **Module versions can differ between samples.** Each sample is annotated when its owner runs it. A comparison
   must refuse or flag two different versions or digests of one module. The run manifest has what is needed
   (version, digest), but nothing checks it today. **Done 2026-12-25:** the samples that are behind are annotated
   again first; what cannot be is compared as it is and marked.
5. **Ancestry is per person.** The Evidence column's ancestry match and the section's sentence are computed for one
   inferred ancestry. With several people, each needs a mark of their own, or the column says which person each
   mark is about.
6. **The effect bar is scaled per table for one person.** With several columns, the scale must be shared across
   people, or the bars cannot be compared at a glance. **Done 2026-12-21:** `merge_module` rescales the merged rows on one scale.
7. **Report JavaScript assumes one detail row per row** (the preview limit, search, row toggles, the
   `colspan`). A per-person column layout needs those reworked and `check-report` taught the new columns.
8. **Size.** A single report can reach tens of megabytes (Big Five, 1,550 rows). Two people roughly double the
   cells. The prototype shows 15 rows per table and folds the rest; a real report needs the same lazy approach.

## Blockers in the web UI

1. **No way to pick several samples for a report.** The PRS tab's *Add for comparison* (same species, build and a
   ready parquet) is the closest. It would need to cover annotation runs too, and to require the same modules
   annotated for every sample.
2. **No place for a report about several samples.** Reports live in a sample's folder
   (`data/output/users/{user}/{sample}/reports/`), and the Reports tab lists the selected sample's. A comparison
   report needs a folder at the user level and its own list.
3. **The AI explain links send one genotype.** A comparison row's prompt would send several people's genotypes to a
   third party. It must say so, or be left out of comparison reports.
4. **Consent.** Two people's genotypes on one page is only fine when both belong to the account, or are public as
   here. The app has no notion of whose sample is whose beyond the user folder.
5. **Immutable demo mode** serves only the public samples, which suits a demo of the comparison as it is.

## Suggested order

Per-position join and module-version check (pipeline 2 and 4), then a CLI command that writes a comparison
report from N samples' existing annotations, then the shared effect scale and the per-position coverage reasons,
and the web UI selection last.
