# Dagster in just-dna-lite

This repo uses Dagster for one reason: make data products (reference caches and per-user outputs) explicit, reproducible, and inspectable.

If you're coming from Prefect/Airflow/scripts, the main shift is: dependencies are expressed as data assets, not task wiring.

| Feature | Prefect / Airflow | Dagster |
|---------|-------------------|---------|
| Core unit | Task / op (imperative) | Asset (declarative) |
| Focus | How to run a function | What data should exist |
| **Lineage** | Manual / Task dependencies | Automatic / Data dependencies |
| Storage | You handle file paths | IO managers handle storage |
| State | External database | Built-in asset catalog |

In Prefect, you might write `task_a >> task_b`. In Dagster, `asset_b` simply declares that it takes `asset_a` as an input. Dagster then knows it must materialize `asset_a` before `asset_b`.

## Why Dagster for a genomic app store

For a platform where users install annotation modules (ClinVar, gnomAD, custom panels, …), Dagster's asset-centric model maps well:

- Each module ships as a `Definitions` bundle; the platform merges them into one graph.
- Lineage answers "which Ensembl snapshot + module version produced this output?" without custom logging.
- Dynamic partitions model "user/sample" so backfills and deletions are scoped per-user.
- IO managers enforce storage contracts; modules don't fight over paths.
- Auto-materialize policies can trigger downstream annotation when a new reference is ingested.

Prefect would require manually layering these concerns (asset catalog, path conventions, partition logic) on top of its run-centric core.

## Key concepts used here

### Software-Defined Assets (SDA)
Most pipeline outputs are assets. An asset is a function that produces a persistent data product (file / dataset).

- `ensembl_annotations`: reference cache under `JUST_DNA_PIPELINES_CACHE_DIR` (default is your user cache).
- `user_annotated_vcf`: per-user result under `data/output/users/` (or `JUST_DNA_PIPELINES_OUTPUT_DIR`).

### IO Managers: No More Manual Paths
In this codebase, assets don't hardcode output locations. IO managers decide where assets live on disk:

1. An asset returns a value (usually a `Path`).
2. An IO manager writes it to the configured location.
3. Downstream assets load via the same IO manager.

### Dynamic Partitions
For multi-user support, we use **Dynamic Partitions**. Each partition key (e.g., `anton/my_sample`) represents a separate instance of an asset. This allows us to track, materialize, and delete data for one user without touching others.

---

## Annotation Pipelines

Our annotation logic (`just-dna-pipelines/src/just_dna_pipelines/annotation/`) provides two annotation systems that share `user_vcf_normalized` as input:

### 1. Ensembl Annotations

Position-based annotation using the Ensembl variation database. Both Ensembl engines now read from `user_vcf_normalized` (quality-filtered, chr-stripped) instead of re-parsing the raw VCF.

**Asset Graph:**
1. `ensembl_hf_dataset`: External HuggingFace dataset source
2. `ensembl_annotations`: Local cache from HuggingFace
3. `user_vcf_source` → `user_vcf_normalized`: Normalized VCF parquet (shared with HF modules)
4. `user_annotated_vcf`: Annotated output (Polars-based), depends on `user_vcf_normalized` + `ensembl_annotations`
5. `user_annotated_vcf_duckdb`: DuckDB-based annotation, depends on `user_vcf_normalized` + `ensembl_duckdb`

Ensembl annotation is available in the Web UI annotate page via the "Include Ensembl Variation Annotations" toggle. When enabled, the `annotate_all_job` runs both HF modules and Ensembl DuckDB annotation in a single pipeline.

### 2. HuggingFace Module Annotations (Recommended)

Self-contained annotation modules auto-discovered from configured sources (see `modules.yaml` at the project root, or `just-dna-pipelines/src/just_dna_pipelines/modules.yaml` as fallback). The default source is [just-dna-seq/annotators](https://huggingface.co/datasets/just-dna-seq/annotators), but any fsspec-compatible URL (GitHub, HTTP, S3, etc.) can be added.

**Available Modules** (auto-discovered, run `uv run pipelines list-modules` for current list):
- `longevitymap`: Longevity-associated variants
- `lipidmetabolism`: Lipid metabolism and cardiovascular risk
- `vo2max`: Athletic performance variants
- `superhuman`: Elite performance variants
- `coronary`: Coronary artery disease associations

Module display metadata (titles, icons, colors) is configured in `modules.yaml` (at the project root). New modules added to any configured source are auto-discovered without code changes.

**Asset Graph:**
1. `hf_annotators_dataset`: External HuggingFace modules source
2. `user_vcf_source`: Partitioned source for input VCFs (metadata: path, size, upload date)
3. `user_vcf_normalized`: Normalized VCF as parquet (strip chr prefix, id→rsid, genotype); **required** before both HF and Ensembl annotation
4. `user_hf_module_annotations`: Partitioned annotation output (one parquet per module: `{module}_weights.parquet` for a per-variant module, `{module}_phenotypes.parquet` for a compound-phenotype module such as ABO or APOE; see [PHENOTYPE_CALLS.md](PHENOTYPE_CALLS.md); `{module}_model.parquet` for a module's prediction model, one row per outcome, counted in `modules_model` / `total_models_predicted`). Phenotype calls are counted in the `modules_phenotype` / `total_phenotypes_called` metadata, never in the variant totals
5. `user_ancestry`: the ancestry models' answers (`ancestry.json`; a current answer is reused)
6. `user_longevity_report`: HTML report generated from annotated parquets (depends on `user_hf_module_annotations` and `user_ancestry`)

**Execution order:** For each partition (e.g. `anonymous/other_livia`), Dagster runs: `user_vcf_normalized` → `user_hf_module_annotations` → `user_longevity_report`. The HF annotation asset **requires** `user_vcf_normalized` as input; if the parquet does not exist, the IO manager raises `FileNotFoundError`.

**Key Features:**
- No Ensembl join required (modules are self-contained)
- Position-based joining (works with VCFs without rsids)
- Genotype-aware scoring (matches on sorted allele lists)
- Memory-efficient streaming with lazy Polars
- Supports local VCF files or Zenodo URLs as input source
- **Report generation**: HTML reports from annotated parquets with expandable variant details

See [HF_MODULES.md](HF_MODULES.md) for detailed documentation.

### 3. Report Generation

Report assets depend on annotation outputs and produce self-contained HTML reports.

**Asset Graph:**
1. `user_hf_module_annotations` → `user_longevity_report`

**Implementation:**
- `report_logic.py`: Reads annotated parquets, enriches with HF annotations/studies tables, builds data structures
- `report_assets.py`: Dagster asset definition with partition support
- `templates/longevity_report.html.j2`: Jinja2 template for the HTML report

**Report structure:**
- **Longevity variants** grouped by 12 pathway categories (lipids, insulin, antioxidant, mitochondria, sirtuin, mTOR, tumor-suppressor, renin-angiotensin, heat-shock, inflammation, genome maintenance, other)
- **Other modules** (lipidmetabolism, coronary, vo2max, superhuman) as flat variant tables
- Summary statistics (total/positive/negative variants, net weight)
- Expandable detail rows with study evidence from PubMed

**Output:**
```
data/output/users/{user}/{sample}/reports/{stem}_{timestamp}.html
```

`{stem}` comes from `report_logic.report_filename_stem`: a two-word slug of the module's curated
`report_title` for a single-module run (`longevity_variants_20260818_221532.html`), or the neutral
`report` when several modules are in the run. Never glob for a fixed report name — list `*.html`
and take the newest by mtime.

### 4. VCF Normalization (user_vcf_normalized)

Before HF module annotation, the raw VCF is normalized and persisted as parquet. This avoids re-parsing the VCF for the UI preview and for the annotation pipeline.

**Normalization steps** (`annotation/normalization.py`, `normalize_vcf`):
1. just-vcf reads the file (`just_vcf.load`): canonical contig names (`1`, `MT`), the call's alleles,
   GT as written (rebuilt where VCF 4.4+ withholds it), the phase set
2. Rows of a VCF split one per ALT (`bcftools norm -m-`) are rejoined into their site
   (`just_vcf.rejoin_split`): a split `1/2` reads `1/0` + `0/1`, whose `0` is the other ALT, not REF
   (counts in the materialization's `split_rows_*` metadata)
3. Quality filters from `modules.yaml`; the dropped positions and just-vcf's facet are kept beside the
   parquet for restoration

**Output path:**
```
data/output/users/{partition_key}/user_vcf_normalized.parquet
```
Example: `data/output/users/anonymous/other_livia/user_vcf_normalized.parquet`

**Jobs:**
- `normalize_vcf_job`: Normalize only (runs automatically on upload in the Web UI)
- `annotate_and_report_job`: Full pipeline (normalize → HF modules → report)
- `annotate_all_job`: Full pipeline with Ensembl (normalize → HF modules + Ensembl DuckDB → report)
- `annotate_ensembl_only_job`: Ensembl only (normalize → Ensembl DuckDB, no HF modules or report)

**When normalize runs:**
- On upload: the Reflex web UI runs `normalize_vcf_job` in a **compute child** (see below) after each VCF upload. The new
  UI's API starts a job of kind `normalize` for every file that arrives (upload, public genome, Zenodo import), a run
  per sample in the queue of heavy jobs, and `POST /api/users/{user}/readings` does it for files that were here before.
- Before an analysis: scores, ancestry and relatedness started from the app read an unread file first, in a run of its
  own that the job's sample entry links while it goes.
- With full pipeline: `annotate_and_report_job` materializes `user_vcf_normalized` first, then downstream assets.

**If normalized parquet is missing:**
- `user_hf_module_annotations` will fail with `FileNotFoundError` when loading via IO manager (no silent fallback in the pipeline).
- Web UI preview: Should show an error or explicit fallback notice — **never silently display raw VCF as if it were normalized**. See "Avoid silent fallbacks" in AGENTS.md.

**Running normalize manually (CLI):**
```bash
# From workspace root, with DAGSTER_HOME set
uv run dg asset materialize --select user_vcf_normalized --partition "user_id/sample_name"
```
Or use a small script that calls `job_def.execute_in_process()` with the correct run config and partition tag — see `webui/src/webui/compute/jobs.py` (`_child_execute`) for the pattern. Note that in the Web UI that call always happens in a **spawned child process**, never in the web process; see below.

**Known quirk (polars-bio) — FIXED:** The `ALLELE_ID` INFO field (Number=R, common in DRAGEN VCFs) triggers a Rust panic in `OptionalField::append_array_string_iter` when REF has value `.` (e.g. `ALLELE_ID=.,NM_000157.4:c.1604G>A`). We exclude `ALLELE_ID` from auto-detected INFO fields in `io.get_info_fields()` via `_VCF_INFO_BLOCKLIST`. If you see similar panics with other fields, add them to the blocklist in `just_dna_pipelines/io.py`.

**Report jobs:**
- `generate_longevity_report_job`: Generate report only (requires prior annotation materialization)
- `annotate_and_report_job`: Full pipeline — normalize + HF annotate + report
- `annotate_all_job`: Full pipeline — normalize + HF annotate + Ensembl DuckDB + report

### Comparing several samples (user_comparison_report)

`compare_samples_job` writes one report for two or more samples (`annotation/compare_assets.py`). The asset has
partitions of its own, `user_comparisons`: one per user and group of samples, `user/sampleA+sampleB`, the same key
whatever order the samples were given in. It depends on `user_hf_module_annotations`; which samples a run read is in
its config and metadata. The page and its manifest go to `data/output/users/{user}/comparisons/`.

Started from the app, the comparison's worker first brings the samples to the module versions installed now: each one that is
behind is annotated again with the installed modules, a run of its own on that sample's partition, and one nothing was
run on yet is annotated for the first time. Launched from the
Dagster UI, the asset compares the annotations as they are. Either way a version that still differs is marked in the
module's section and in the run's `versions_differ` metadata.

### Scores, ancestry, relatedness, exports and module builds

What a person starts beside an annotation is an asset with a job of its own. The app starts each one from a job worker
(`lite_mcp/dagster_run.py`); all of them can also be launched from the Dagster UI.

| Asset | Job | Partition | Writes |
|-------|-----|-----------|--------|
| `user_prs_scores` (`annotation/prs_assets.py`) | `score_prs_job` | `user/sample` | `<sample>/prs_scores/<PGS id>.json` |
| `user_ancestry` (`annotation/ancestry_assets.py`) | `compute_ancestry_job` | `user/sample` | `<sample>/ancestry.json` |
| `user_vcf_exports` (`annotation/vcf_export_assets.py`) | `export_vcf_job` | `user/sample` | `<sample>/vcf_exports/` |
| `user_kinship_estimates` (`annotation/kinship_assets.py`) | `estimate_kinship_job` | `user/sampleA+sampleB` in `user_kinship_groups` | one file per pair, under `kinship/` in one of the two samples' folders |
| `registered_custom_module` (`annotation/module_build_assets.py`) | `build_module_job` | the module's name, in `custom_modules` | the registered-modules folder |

- **Why relatedness is one run for the group:** each genome is read once for all its pairs. A run per pair would read a
  genome again for every other person. Its partition key is built like a comparison's, so the same people are one
  partition whatever order they came in.
- **A scoring or an ancestry run needs little config from the Dagster UI.** `user_prs_scores` takes `pgs_ids`;
  `user_ancestry` takes nothing (every model). The sample's folder comes from the partition and its species from its
  saved details, and a sample of a species without polygenic scores is refused in the run, as the API refuses it.
- **Results already stored are reused**, so running a partition again is cheap: a score cached for this file and
  ancestry, an ancestry answer of the same model version, a pair estimated for these two files.
- **What a run could not do** is a warning in its log and the metadata `not_done` (`pairs_not_assessed` for
  relatedness); the run succeeds. A run fails when nothing came out of it.
- **Progress:** a long step calls `run_progress.report_progress(done, total)`. The worker that executes the run
  listens and writes it to the job; in a run started from the Dagster UI only the log lines remain.
- `user_vcf_exports` reads the module results and the normalized genome from the sample's folder rather than through the
  IO manager: without the normalized genome the per-module files are still written and the combined one is left out,
  with a warning. `combined: false` leaves it out on purpose.
- The web UI's PRS tab keeps its own results under the runless asset key `prs_results`; the two never mix.
- **From the command line**, `pipelines ancestry run` and `pipelines kinship pairs` make the same runs and print the
  run's address. A folder that is not one of this app's samples has no partition, so it is computed without a run.

### 5. Genome prediction models (user_variant_effect_predictions)

`predict_variant_effects_job` selects `grch38_reference_fasta` and `user_variant_effect_predictions`
(`just_dna_pipelines/predictions/`). The first is the Ensembl GRCh38 FASTA in the cache: fetched and
indexed the first time (about 900 MB download, 3.1 GB on disk), only checked afterwards. The second reads the existing `user_vcf_normalized.parquet` through the
IO manager and scores a sample's variants with a sequence model (the entries of `predictions/models.py`: KronGenome 64bp 10x6h, the default, and KronGenome F, superseded; ONNX
on ONNX Runtime). Run config names only the prediction asset (`predictions.run_config.prediction_run_config`).
It needs a normalized sample; the default variant set also needs a finished annotation run.

**Output** (named after the model's `output_stem`: `krongenome_64bp_10x6h_variant_effects` for the default,
`krongenome_variant_effects` for KronGenome F, shown here):
```
data/output/users/{user}/{sample}/krongenome_variant_effects.parquet   # one row per variant and allele
data/output/users/{user}/{sample}/krongenome_variant_effects.json      # what the run did
data/output/users/{user}/{sample}/reports/krongenome_variant_effects_{timestamp}.html
```

**CLI:** `uv run pipelines predict run --user U --sample S [--region chrom:start-end] [--max-variants N]`,
plus `predict models`, `predict fetch-model` and `predict fetch-reference`.

### How the Web UI executes jobs (compute children, not in-process)

The Web UI **never** calls `job_def.execute_in_process()` in its own process. Every run is
handed to `webui.compute.jobs.submit_job()`, which starts one **spawn-context**
`multiprocessing.Process` per run. The child builds its own `DagsterInstance` from the
inherited `DAGSTER_HOME` (`webui.dagster_env.get_dagster_instance`), runs the job, and
reports `(success, run_id, error)` back over a pipe.

Two reasons, both load-bearing:

1. **Fork safety.** Polars' Rayon pool and polars-bio's Tokio runtime do not survive
   `fork()`; a forked child parks forever on its first parallel call, ignores SIGTERM, and
   produces no traceback. A *spawned* child builds its own pools. See
   [GRANIAN_POLARS_FORK_DEADLOCK.md](GRANIAN_POLARS_FORK_DEADLOCK.md).
2. **Liveness.** Production runs a single ASGI worker (`_get_backend_workers()` returns 1
   without Redis), so a minutes-long pipeline on the event loop stops every request,
   WebSocket event and health probe in the process.

State-side, the pattern is a background event that polls the handle:

```python
@rx.event(background=True)
async def execute_job_in_compute(self, job_name, run_config, partition_key, ...):
    handle = submit_job(token, job_name, run_config, partition_key, user_vcf_partitions.name)
    result = await await_job(handle)      # asyncio.sleep loop; never blocks the loop
    async with self:                      # brief lock, only to publish
        ...
```

`await_job` polls a non-blocking `handle.poll()`, so the worker keeps serving throughout.
A child that dies without reporting (OOM kill, SIGKILL) yields a failure result instead of
hanging the caller. `cancel_job(token)` SIGKILLs the child — SIGTERM is useless against a
thread parked in a native pool — and the app lifespan kills every surviving child on
shutdown.

**What this replaced.** The old path tried `instance.submit_run(run_id, workspace=None)`
first and fell back to `execute_in_process` inside a `run_in_executor` thread. That
fallback ran the whole pipeline in the web process *and* wrote Reflex state from a bare
thread with no state lock (its own docstring warned that concurrent events could see torn
state). The daemon-submission attempt and the placeholder-run-id reconciliation remain, so
runs still appear in the Dagster UI as before.

**Still true:** runs created this way are `execute_in_process` runs, so re-executing them
from the Dagster UI is not supported (no `remote_job_origin`).

### Runs whose process was killed

A run whose process is killed or crashes stays `STARTED` in Dagster, because nobody is left to end it. The app ends such
runs by itself: a job's run as soon as its worker is found dead, any other one at the next start of the API, the MCP
server or the web UI. It goes by the process ids on the run's events, so a run still at work is never ended, whoever
started it.

`uv run pipelines cleanup-runs` does the same by hand, at any time, and `--dry-run` only says what each run's process is
doing. `--never-started` also cancels runs that were created or queued and never started, after asking.

### Keeping the event log from filling the disk

`data/interim/dagster` grew to 30 GB on the development machine, and deleting old
runs would have reclaimed 7 MB of it. All the rest sat in two SQLite files that no
run owns.

The web UI checkpoints PRS results with `instance.report_runless_asset_event`
(`webui/src/webui/state.py`, `checkpoint_prs_results`). Those rows carry an empty
`run_id`, which has two consequences: `instance.delete_run` never reaches them, and
Dagster's `SqliteEventLogStorage` opens a per-run database named after the empty id,
so a second file called `.db` mirrors `index.db` byte for byte. Until issue #35 each
checkpoint also carried the whole results table through `MetadataValue.json`, about
10 MB and growing with every score added; roughly 1,600 of them made 15.9 GB, twice
over. The rows now live in `prs_results.json` beside the sample and the event holds
only its path, but one event per compute still accumulates, and only the newest per
partition is ever read back.

`uv run pipelines prune-dagster-history` bounds all of it:

```bash
uv run pipelines prune-dagster-history --dry-run   # report, change nothing
uv run pipelines prune-dagster-history             # what the weekly cron runs
```

It removes per-run databases whose run is gone and the stray `.db`, keeps only the
newest runless materialization per asset and partition, then vacuums `index.db` so
the pages return to the filesystem.

It keeps every run unless you pass `--max-age-days N`. Deleting a run deletes the
materializations it recorded, and the web UI reads the latest one per sample to
decide that the sample is normalized and annotated. A sample whose last run aged out
shows as only uploaded, its normalized parquet counts as stale and is rebuilt, and
its run history is gone; the files on disk stay. Runs were about 7 MB of the 30 GB,
so the default leaves them alone.
Keeping the newest is what preserves the UI's cross-session PRS restore. The
vacuum needs room for a second copy of the live data and says so instead of
failing when the disk is too full, which is exactly when it is reached for.

With the stack running it still prunes rows, because SQLite arbitrates that
transaction and it is the part that reclaims the space. File removals and the
vacuum defer to a pass with Dagster stopped and say so in the output: unlinking a
database the daemon holds open returns nothing to the filesystem, since the writer
keeps its descriptor. Dagster counts as running when something listens on its port
or a Dagster process uses this instance's `DAGSTER_HOME`. `--force` does them anyway.
`scripts/prune_dagster_history.sh` is the cron wrapper; it finds the checkout from its
own location:

```
17 4 * * 0 /path/to/just-dna-lite/scripts/prune_dagster_history.sh
```

It appends to `logs/prune-dagster-history.log` and trims that log to its last 2000
lines.

### Why both assets and jobs?

You'll see `assets.py` plus `ops.py` / `jobs.py`:

- `assets.py`: the main, declarative pipeline (best for tracking and automation).
- `ops.py` / `jobs.py`: job-style entry points used by the UI for ad-hoc runs with parameters that don't always fit the asset-partition model.

---

## Performance & Engine Optimization

We provide two distinct engines for the annotation join, selectable via configuration.

| Engine | Implementation | Best For |
| :--- | :--- | :--- |
| **Polars (Default)** | `user_annotated_vcf` | Fast when the join fits in RAM. |
| **DuckDB (Streaming)** | `user_annotated_vcf_duckdb` | Low-memory / large joins; streams from disk. |

### Polars
*   **Logic**: `annotate_vcf_with_ensembl`
*   **Implementation**: Polars LazyFrames + streaming Parquet writes.
*   **Trade-off**: Fastest when the join fits in RAM; may OOM on join explosion or in low-RAM environments.

### DuckDB
*   **Logic**: `annotate_vcf_with_duckdb`
*   **Implementation**: DuckDB views over Parquet + `COPY ... TO ... (FORMAT PARQUET)` for streaming.
*   **Trade-off**: Low memory usage; slightly slower for small/medium files.

#### DuckDB Memory Optimizations
The DuckDB engine is tuned for out-of-core processing:
1.  **Views instead of tables**: We create views that reference Parquet files directly without copying data into DuckDB.
2.  **Auto-config**: Detects system RAM and CPU count to set DuckDB's `memory_limit` and `threads` (defaults to 75% of system resources).
3.  **Direct streaming**: The join result streams from `Input Parquet -> DuckDB Join -> Output Parquet` without being collected in Python.

---

## Hugging Face Integration & Authentication

The pipeline pulls reference data (like Ensembl shards) from Hugging Face Hub. This data is prepared and maintained using the [dna-seq/prepare-annotations](https://github.com/dna-seq/prepare-annotations) upstream repository.

### Authentication
If the dataset is private or you encounter rate limits, set your Hugging Face token:
```bash
export HF_TOKEN="your_token_here"
```

### Ensembl Reference Dataset

The Ensembl variation reference is just-dna-enricher's `ensembl` lane:
`just-dna-seq/ensembl_variations_split` (dbSNP 157, VEP 116), named in code by
`just_dna_enricher.locations.SNAPSHOT_REPO_IDS["ensembl"]` (`annotation.assets.ENSEMBL_REPO_ID`). It is
not configurable in `modules.yaml`: since format 0.8 the enricher owns the directory, and a second
downloader writing another repo's files into it leaves a cache the enricher reads as mixing releases and
resolves nothing.

The `ensembl_annotations` asset calls `just_dna_enricher.download.ensure_snapshot`. That pull writes a
pull record before the first download, keeps a file only where the snapshot's `manifest.json` attests it
by size and SHA256, removes and refetches a truncated parquet, and re-pulls a cache whose record names
the old `just-dna-seq/ensembl_variations` repo. A cache its pull record calls whole is trusted without the
network. The asset records the repo and the snapshot's release (`ensembl_release_label`) as metadata.
`uv run pipelines enrich cache status` shows the release on disk; `uv run pipelines enrich cache pull
--only ensembl` follows a newer published one.

*   **Default Location**: `$JUST_DNA_ENSEMBL_CACHE`, else `$JUST_DNA_PIPELINES_CACHE_DIR/ensembl_variations/`, else the platform cache dir.
*   **Layout**: the core, one row per ALT, in `data/homo_sapiens-chr*.parquet` (`chrom, start, ref, alt, id, row_idx`), beside `manifest.json` and `pull-record.json`. Its column groups under `groups/<name>/` (consequence, ClinVar, predictors, frequencies; enricher RM437) are pulled by `ensembl_annotations` (`EnsemblAnnotationsConfig.groups`) and joined onto the core's matched rows on `(chrom, row_idx)` by both annotation engines; a group not pulled at the core's release is left out, with the reason in the run's metadata (`ensembl_groups_missing`).
*   **DuckDB catalog**: A single `ensembl_variations` VIEW is created over the core parquet files.

---

## Monitoring & Metrics

Each run in our Dagster setup automatically tracks:
*   **Resource Usage**: CPU% and peak RAM via `resource_tracker`.
*   **File Metadata**: Output size, row count, and column schema.
*   **Lineage**: Which reference cache was used for a given user output.

---

## Developer workflow

### Adding a new data module
Modules are discovered via the registry in `registry.py`. A module typically provides a Dagster `Definitions` object.

---

## Commands

*   Start everything: `uv run start`
*   Start Dagster UI: `uv run dagster-ui`
*   Materialize an asset (CLI):
    ```bash
    uv run dg asset materialize --select ensembl_annotations
    ```
*   Add partitions (CLI):
    ```bash
    uv run dg instance add-dynamic-partitions user_vcf_files "user1/sample1"
    ```
*   **Normalize VCF (when parquet missing):**
    Run `normalize_vcf_job` for a partition so the Web UI preview and HF annotation use normalized data:
    ```bash
    # Ensure DAGSTER_HOME is set (default: data/interim/dagster)
    uv run dg asset materialize --select user_vcf_normalized --partition "user_id/sample_name"
    ```
    Partition key format: `{user_id}/{sample_name}` (e.g. `anonymous/other_livia`). Sample name is filename stem (e.g. `other_livia.vcf.gz` → `other_livia`).
*   **Annotate with HF modules + report (CLI, via Dagster):**
    ```bash
    # List discovered modules
    uv run pipelines list-modules

    # Annotate a local VCF with selected modules (HTML report under data/output/...)
    uv run annotate path/to/sample.vcf.gz -m longevitymap -m coronary --user myuser

    # Built-in public genomes (anton / livia) — no VCF path required
    uv run annotate anton -m longevitymap
    uv run annotate livia -m thrombophilia

    # Same via the pipelines group; optional Ensembl
    uv run pipelines annotate path/to/sample.vcf --all-modules --ensembl --user myuser

    # Watch the run in another terminal (same DAGSTER_HOME)
    uv run dagster-ui
    ```
*   **List available modules:**
    ```bash
    uv run pipelines list-modules
    ```

---

## Environment variables

*   `DAGSTER_HOME`: Dagster instance storage (default: `data/interim/dagster/`).
*   `JUST_DNA_PIPELINES_CACHE_DIR`: base directory for reference caches.
*   `JUST_DNA_PIPELINES_OUTPUT_DIR`: base directory for user outputs.
*   `JUST_DNA_PIPELINES_INPUT_DIR`: base directory for user inputs.
*   `JUST_DNA_REFERENCE_FASTA`: an uncompressed GRCh38 FASTA for the prediction models (optional; see
    `predictions/reference.py` for where else it is looked for).
*   `HF_TOKEN`: Hugging Face token (needed for private datasets).

---

For more details:
*   `docs/CLEAN_SETUP.md`
*   `docs/HF_MODULES.md`
*   `docs/DESIGN.md`
