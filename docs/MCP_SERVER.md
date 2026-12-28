# The just-dna-lite MCP server

just-dna-lite ships a Model Context Protocol server so an AI coding agent (Claude Code, Cursor,
Codex, or anything else that speaks MCP) can see which genomes and annotation modules this
installation holds, run annotations in the background, and read the results back.

The main user is an agent helping someone write a module with
[just-module-creator](https://github.com/dna-seq/just-module-creator): compile the module, install
it here, run it over a few genomes, look at what matched and how the scores are distributed, fix
the module, repeat.

Nothing leaves your machine because of this server. What the agent reads, however, goes to
whichever model provider the agent uses, and annotation results contain real people's genotypes.
Choose the genomes you run on with that in mind.

## Connecting

The server speaks two transports. Both use the same job store and the same `DAGSTER_HOME`, so a
job started through one shows up through the other and in the Dagster UI.

**stdio** (the client starts the server when it needs it; works whether or not the app is running):

```bash
# Claude Code
claude mcp add just-dna-lite -- uv run --project /path/to/just-dna-lite python -m just_dna_pipelines.lite_mcp
```

```json
// Cursor: .cursor/mcp.json (project) or ~/.cursor/mcp.json (global)
{
  "mcpServers": {
    "just-dna-lite": {
      "command": "uv",
      "args": ["run", "--project", "/path/to/just-dna-lite", "python", "-m", "just_dna_pipelines.lite_mcp"]
    }
  }
}
```

`uv run pipelines mcp` does the same thing. The `python -m` form is recommended because it avoids
the `pipelines` console-script wrapper, which locked-down Windows machines refuse to run.

**HTTP** (served by `uv run start` next to the web UI, on port 3006 by default):

```bash
claude mcp add --transport http just-dna-lite http://localhost:3006/mcp
```

```json
{ "mcpServers": { "just-dna-lite": { "url": "http://localhost:3006/mcp" } } }
```

Set `JUST_DNA_MCP_PORT` to move it, `JUST_DNA_MCP_HOST` to bind elsewhere, and
`JUST_DNA_MCP_HTTP=false` to not start it. It binds to `127.0.0.1` by default. If the port is
already taken, `uv run start` says so and carries on without it. To serve HTTP without the rest of
the stack: `uv run pipelines mcp --transport http`. It is **stateless** (`server.STATELESS_HTTP`): no session id is
issued or needed, and each request stands alone, since jobs and cohorts live on disk. A client may reconnect between
calls. `tests/test_api.py` drives it on a real port with two clients and a bare request.

Opening `http://127.0.0.1:3006/mcp` in a browser is not a tool list. The page that lists and calls
the tools is the MCP Inspector, pointed at the server `uv run start` is already serving:

```bash
npx @modelcontextprotocol/inspector http://127.0.0.1:3006/mcp
```

`npx` downloads it the first time. The process prints the page to open (port 6274 by default, and
the query token belongs in the address). `fastmcp dev apps` is a preview for tools registered with
`@app.ui()`; this server has none, so that page stays empty.

While that stack is running, the other two pages are the ones the launcher prints: the web app
(`http://localhost:3007` unless `JUST_DNA_API_PORT` or `--port` moved it) and the Dagster dashboard
(`http://127.0.0.1:3005` unless `DAGSTER_PORT` or `--dagster-port` moved it).

## Tools

| Tool | What it does |
|---|---|
| `status` | Which checkout this is, its versions, `DAGSTER_HOME`, how many modules and genomes, active jobs. Call it first. |
| `list_samples` | Genomes under `data/input/users/*`, whether each is normalized, earlier outputs, plus configured public genomes not downloaded yet. |
| `list_input_formats` | The genotype files taken as a sample: VCF layouts, and the genotyping-chip exports run here (23andMe, AncestryDNA), each with its kind (`sequencing` or `chip`) and what a position the file does not list means. A chip export is given to `start_annotation` by its path like a VCF. |
| `list_modules` | Discovered modules with source, lead table, and the version/digest they state. |
| `install_module` | Copy a compiled module directory in (no recompile, so the digest you tested is the one that runs). Replaces an earlier install of the same name made through this server; refuses to shadow another source's module or overwrite a registry install. |
| `uninstall_module` | Remove a module installed through `install_module`. |
| `start_annotation` | Start a background job: these genomes, these modules, and optionally PGS Catalog score ids (`pgs_ids`) each report computes. Returns a job id at once. |
| `get_job` / `list_jobs` | Status, per-genome progress (live Dagster steps while running), the Dagster runs, errors, worker log tail. |
| `wait_for_job` | Block until the job settles, sending progress notifications. |
| `cancel_job` | Stop a job and cancel the Dagster run it is in; genomes already finished keep their results. |
| `get_results` | Per genome: report path, and per module whether it annotated, was skipped or failed, and rows matched/restored. For a phenotype module, its per-gene calls instead (`phenotype_calls`: gene, status, result, the allele pairs that fit, whether phase would decide). For a module with a prediction model, alone or beside its rows, `model_status` (models by status) and `model_predictions` (per model: status and reason, each outcome's probability, the outcome named most likely or none on a tie, an identity model's score, positions not read). |
| `validate_module` | Coverage, score distribution and join health for one module over every genome in a job. Refuses a phenotype module with the reason: its checks are about per-variant weights, which such a module has none of. |
| `get_variant_rows` | Per-genome rows: each sample's genotype at each module variant and the weight it got, or the coverage matrix filtered by status. |

Cohorts and samples. These tools call the same functions as the HTTP API's routes (`lite_mcp/cohort_ops.py`), so a
cohort made here shows in the web UI at once, and a refusal reads the same words through both.

| Tool | What it does |
|---|---|
| `list_cohorts` / `get_cohort` | A user's cohorts, newest first: id, name, About text, members, and which members are not downloaded yet or gone. |
| `create_cohort` / `change_cohort` / `delete_cohort` | Make, rename, describe, set the members of, or remove a cohort. Deleting one keeps its genomes and comparisons. |
| `list_example_cohorts` / `add_example_cohort` | The configured cohorts of public genomes, and copying one into a user's list. |
| `download_public_samples` | A job that fetches the public genomes a cohort lists as not downloaded. Each is then read by itself, in a job of kind `normalize`. |
| `search_prs_scores` | PGS Catalog scores by name, trait or curated concept, each saying whether it gives a population percentile. |
| `score_cohort` / `score_sample` | A job that scores PGS ids for every member (or one genome), each against their own inferred ancestry. A file nothing has read yet is read first. |
| `get_cohort_scores` / `get_sample_scores` | The scores already computed, side by side and grouped by trait. Reading scores nothing. |
| `get_score_chart` | just-prs's distribution chart as a Vega-Lite spec, one series per person. |
| `start_comparison` / `list_comparisons` | A job writing one report for several genomes (a Dagster run, the job's `run_id`), and the reports written. Genomes annotated with different module versions are annotated again with the installed modules first; each sample's `note` says so. A genome nothing was run on yet is annotated first, with the modules the others have. |
| `start_relatedness` / `get_relatedness` | A job that estimates from DNA how each pair of a cohort's people is related, and the stored pairs beside the relation their family labels imply. An estimate, never a paternity test ([KINSHIP.md](KINSHIP.md)). Reading computes nothing. |
| `get_sample_quality` | Depth, GQ, SNVs and indels, het/hom, Ti/Tv, callset scope, calls per chromosome and chrX heterozygosity of a genome's normalized file. |
| `get_sample_details` / `change_sample_details` | The genome's details as either UI saved them. |

## How jobs run

`start_annotation` writes `data/interim/lite_mcp/jobs/<job_id>/job.json` and starts a worker
process (`python -m just_dna_pipelines.lite_mcp.worker`) that runs the genomes one after another
through the same Dagster jobs as the web UI. The worker is its own process, so a job keeps running after
the agent session that started it ends, and a later session can still ask about it.

A job's view says what it is doing: `step` in words where the samples do not show it (a comparison annotating somebody
first, then writing the report), `samples[].status` `preparing` while an unread file is read before its analysis, and
`queue_position` with `queued_behind` while it waits.

How far a genome's run has come is in `samples[].progress` (`done` of `total`, the `unit`, and what is being done now
under `doing`): an annotation counts its modules, a scoring job its score ids, a normalization its steps.

```json
{"done": 7, "total": 19, "unit": "modules", "doing": "Longevity Map"}
```

Once a run has ended well, `samples[].steps` lists its Dagster steps with `seconds` and `peak_memory_mb`; a job that is one
run for everyone (a comparison, relatedness, a module build) has them in its own `steps`. An annotated genome also has
`modules_read` of `modules_asked`, `variants_annotated` and `variants_restored`.

### Every job is a run in Dagster

Whatever a job computes, it computes as a Dagster asset, so each run shows in the Dagster UI with its log, its
resource use and what it wrote. The job names its runs: `{dagster_ui}/runs/{run_id}` is a run's own page.

| Kind | Dagster job | One run per | Where the run id is |
|------|-------------|-------------|---------------------|
| `annotation` | `annotate_and_report_job` and its variants | sample | `samples[].run_id` |
| `normalize` (a file that arrived is read) | `normalize_vcf_job` | sample | `samples[].run_id` |
| `prs` | `score_prs_job` | sample | `samples[].run_id` |
| `ancestry` | `compute_ancestry_job` | sample | `samples[].run_id` |
| `vcf_export` | `export_vcf_job` | sample | `samples[].run_id` |
| `prediction` | `predict_variant_effects_job` | sample | `samples[].run_id` |
| `comparison` | `compare_samples_job` | group of samples | `run_id` |
| `kinship` | `estimate_kinship_job` | group of samples | `run_id` |
| `module_build` | `build_module_job` | module | `run_id` |
| `download` | none: it only waits on the network | | |

The queue below is the server's own, not Dagster's: a waiting job has no run yet, and a sample that was skipped or never
reached has none. A run that did its work but not all of it (a score without a scoring file, a model that gave no
answer) succeeds in Dagster, with what is missing in its `not_done` metadata; the job is then `partial` and the sample's
`error` says the same.

Stopping a job (`cancel_job`, or *Stop* in the web UI) asks Dagster to cancel the run, ends the worker, and marks the run
canceled if the worker had to be killed.

A worker can also die by itself: the system kills it when memory runs out, or it crashes in native code. It then has no
chance to tell Dagster. The job and its unfinished genomes are marked failed the next time anything looks at the job, and
the run is ended as failed by the next server call that reads jobs (`get_job`, `list_jobs`, `wait_for_job`, `status`, or
the web UI's list of runs), or when the MCP server or the API starts. The run's failure message in Dagster names the
worker's process id, the job and the job's log. Genomes whose runs had already finished keep their results.

### One heavy job at a time

Annotations, polygenic scores, comparisons, predictions, ancestry runs, kinship runs, VCF exports and module builds are heavy
jobs: each reads whole genomes or holds gigabytes of memory. They share one queue. A heavy job starts when fewer
than `JUST_DNA_MAX_HEAVY_JOBS` (default 1) heavy jobs are ahead of it, in the order they were started; until then
its status is `queued` and the job says where it stands:

| Field | Meaning |
|-------|---------|
| `queue_position` | 1 when the job is the next to start, 2 when one more is ahead, and so on. Null once it runs or ends. |
| `queued_behind` | The ids of the jobs it waits for, in order. |

`cancel_job` on a waiting job ends it without running it. Downloads of public genomes only wait on the network; they
neither wait nor make another job wait. `uv run annotate` takes no turn: the command line runs at once, beside the
queue.

A heavy job runs at a lower priority than the page and your other programs (nice 10; "below normal" on Windows), so
they stay responsive while it uses the cores nobody else wants.

A waiting job is a small process (17 MiB and one thread, measured): it loads the pipeline libraries only when its turn
comes, so a long queue costs little memory. A job whose worker process died is marked failed the next time the queue
or a listing looks at it, so it does not hold the queue. A worker is recognised by its process id together with the
time that process started, so a stale record whose process id now belongs to another program is treated as dead, and
cancelling a job never signals a process that is not that job's worker.

Raise `JUST_DNA_MAX_HEAVY_JOBS` only on a machine with memory to spare: two scoring jobs side by side took 2.9 GB
each and ran 2.2 times slower each than one alone (4 cores, a whole genome), and three normalizations side by side took
152 s where one took 63 s (12 cores, 4.3 GB together).

### Polygenic scores in bounded batches

A `prs` job scores one person after another, and each person's ids in chunks of 20 (`JUST_DNA_PRS_CHUNK_SIZE`).
Every score is saved as soon as its chunk ends, so a job that is cancelled or fails halfway keeps what it scored and
the next job scores only the rest. While it runs, each entry of `samples` carries `progress`, and the job carries
the sum over the people it scores:

```json
{"done": 40, "total": 120, "unit": "scores"}
```

`done` counts ids that are settled: already saved, scored now, or not scored. When the person is finished the
entry's `error` names the ids not scored in two groups: `not scored:` for an id just-prs could not score, and
`scoring failed:` for an id lost because scoring itself failed (a download, for example) with the error. The second
kind is worth sending again; a report shows it as "scoring failed", never as something missing from the file.

One request names at most 200 score ids (`JUST_DNA_PRS_MAX_IDS`). More is refused with the number given and the
limit; send the ids as several requests, which queue behind each other. The limit is about time, not memory: a
batch peaks at about 3 GB whether it holds one genome-wide score or 200 ids, because just-prs scores one at a time,
but 200 ids take about 13 minutes a person, and the job holds the one heavy slot for every person in turn. The same
limit applies to `start_annotation`'s `pgs_ids` and to `annotate --pgs`, whose scores are computed by the same
chunked path.

A genome whose normalized parquet is current for the quality filters in force is not normalized
again (`annotate_modules_and_report_job`). The web UI uses the same staleness test. On the three
genomes used for testing, a first pass took 141 s and a second pass 50 s.

Runs write into each sample's normal output directory, exactly like a web UI run: the latest run
is what the UI shows for that sample, and every run adds a timestamped report. The worker also
copies each module's output parquet and the manifest into the job directory, so validating a job
later reads the bytes that job produced, not a later run's.

**Long calls and clients.** No tool call does annotation work itself. `wait_for_job` is the only
tool that blocks, and it sends a progress notification every few seconds. In Claude Code a call
still running after two minutes moves to a background task, and the result arrives when the job
settles. Clients that don't do that can poll `get_job` instead. Progress also keeps the call alive
under idle timeouts (Claude Code's default is 30 minutes for stdio servers and 5 minutes for HTTP).
The server does not use the MCP Tasks extension, because neither Claude Code nor Cursor supports
it yet.

## Phenotype modules

A module with `haplotypes` plus a combiner (see [PHENOTYPE_CALLS.md](PHENOTYPE_CALLS.md)) produces one
call per gene, written as `{module}_phenotypes.parquet`; the worker snapshots it beside the weights
parquets. `get_results` returns those calls. `validate_module` does not score them and says so, rather
than returning an empty report that would read as "nothing wrong". To check calls against ground truth,
run the module on a family and use `scripts/family_check.py`, which tests every call for Mendelian
consistency and reports anything it could not read as unchecked.

## What `validate_module` checks

Every finding says which threshold triggered it. `not_assessed` means the check could not run,
never that it passed. These are readings for an author, not verdicts.

**Coverage.** For each authored locus in each genome, one of:

- `called_matched`: the sample was called there and its genotype matches an authored row.
- `restored_hom_ref`: no call, and the module authors the reference genotype, so the engine
  inferred it (whole-genome, variant-only callsets only).
- `called_unmatched`: called there, but with a genotype the module never authored.
- `called_ref_mismatch`: called there with a different reference allele than the module's `ref`.
  The engine discards these rows.
- `not_observed`: no call at that position.

Findings built from those statuses: `loci_never_observed` (a paper's variant that none of your
genomes carries), `called_but_never_matched` (usually a missing genotype row or a strand/allele
orientation mistake; compare `observed_unmatched_genotypes` with `authored_genotypes`), and
`reference_allele_mismatch` (a wrong coordinate, a different indel spelling, or a GRCh37 position).

**Scores.** Per genome, the sum of authored `weight` over matched rows, the positive and negative
parts, the variant that contributes most, and the share contributed by inferred rows. Across
genomes (at least three):

| Finding | What it means |
|---|---|
| `constant_score` | Every genome gets the same score. |
| `one_sided_scores` | Every genome lands on the same side of zero. |
| `dominated_by_one_variant` | One variant carries over 50% of the summed \|weight\| in most genomes. |
| `score_carried_by_inferred_rows` | Restored hom-ref rows carry over 50% of the \|weight\| in most genomes. |
| `weight_shared_by_all_genomes` | A (locus, genotype) row with non-zero weight matches in every genome, shifting every score. |
| `weight_outliers` | An authored \|weight\| over 10× the module's median non-zero \|weight\|. |

**Join health.** Position join or rsID fallback, rows without coordinates, ambiguous positions
(`locus_count > 1`), phased rows that cannot match, and modules skipped or failed per genome.

Validation reads presence from `user_vcf_normalized.parquet` and matches from the job's copy of the
module output. The full (genome, locus) matrix is written to
`jobs/<job_id>/validation/<module>_coverage.parquet` and can be read through `get_variant_rows`
with `coverage_status`.

## Code

- `just_dna_pipelines/lite_mcp/server.py`: the tools and the `serve` command.
- `just_dna_pipelines/lite_mcp/turn.py`: the small process every worker starts as: the queue, the check of whose process a
  pid is, and the list of dead jobs whose runs a server must end (`data/interim/lite_mcp/runs_to_close/`).
- `just_dna_pipelines/lite_mcp/jobs.py`: the on-disk job store, spawning, reconciling a dead worker, and cancellation.
- `just_dna_pipelines/lite_mcp/worker.py`: runs one annotation job.
- `just_dna_pipelines/lite_mcp/prs_worker.py`, `ancestry_worker.py`, `kinship_worker.py`, `vcf_export_worker.py`, `module_build_worker.py`: one job of that kind, each executing its Dagster job through `dagster_run.py`.
- `just_dna_pipelines/lite_mcp/compare_worker.py`: runs one comparison, after `version_settling.py` brings its genomes to the same module versions.
- `just_dna_pipelines/lite_mcp/cohort_ops.py`: cohorts, sample details and quality, scores, charts, comparisons and
  downloads, shared with the HTTP API (`cohorts.py`, `examples.py`, `cohort_prs.py`, `prs_catalog.py`,
  `sample_qc.py`, `samples.py` beneath it).
- `just_dna_pipelines/lite_mcp/catalog.py`: samples, modules, and trial installs (the ledger is `data/interim/lite_mcp/installs.json`).
- `just_dna_pipelines/lite_mcp/validation.py`: coverage, scores and findings.
- `just_dna_pipelines/annotation/annotation_runner.py`: one sample's run, shared with `uv run annotate`.
- Tests: `just-dna-pipelines/tests/test_lite_mcp.py`; `tests/test_jobs_as_dagster_runs.py` starts a real worker for each kind, runs it, stops it or kills it, and reads its run in Dagster.

If HuggingFace is slow, the server can take 20 s or more to start (module discovery reads every configured source at startup); raise the client's startup timeout (`MCP_TIMEOUT` in Claude Code) if the connection is dropped. A source that could not be reached at startup is skipped until `list_modules(refresh=true)`.

Polygenic scores run as `prs` jobs (`score_cohort`, `lite_mcp/prs_worker.py`). The Reflex UI's PRS tab still scores
in its own process; its saved rows show in `get_cohort_scores` with `source: prs_tab`.
