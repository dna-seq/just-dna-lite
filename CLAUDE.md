# Agent Guidelines: just-dna-lite

## Repository layout

A **uv workspace** with two members: `just-dna-pipelines/` (pipeline + CLI library) and `webui/`
(Reflex UI). Shared folders at the root: `data/`, `docs/`, `logs/`, `notebooks/`. `prepare-annotations`
and `just-prs` are sometimes added to the workspace; both are **read-only**. Check
`prepare-annotations/AGENTS.md` for shared Dagster patterns and adopt better ones here.

### Running

- `uv run start` from the repo root starts everything (`uv run dagster` for pipelines only): Dagster, the MCP server and
  the API (3007, `--port`), which serves the cohort interface (`ui/`; docs/DECISIONS.md, D21, 2026-12-28; `start-next` is
  the same command). `just_dna_lite.ui_build.ensure_ui_build` runs `bun install` / `bun run build` only when `ui/` is newer
  than `ui/dist` (an install stopped halfway is run again: `ui_build.INSTALL_UNFINISHED`); without bun it fetches the pinned one into `ui/.bun`, held to its published SHA-256 (`BUN_DOWNLOADS`;
  raise version and checksums together). `ui_build.py` is standard library only: the installers' workflow and the
  Containerfile run it as a script before anything is installed, so a person's computer builds nothing. A server this
  checkout left on the port is replaced (`process.reap_api_leftover`); any other program there is refused by name of the
  port. **`uv run start-old`** (`start_old`) is the previous Reflex interface on 3000, until it is deleted. Tests:
  `tests/test_ui_build.py`, `tests/test_cli_entrypoints.py`, `tests/test_process_shutdown.py`.
  `uv run serve` is the single-process server (demos, workshops, no hot reload); it owns the Granian
  workers and the compute pool, so it never `waitpid(-1)`s.
- **Launchers never exec a uv console-script wrapper.** Locked-down Windows (AppLocker, Smart App
  Control) blocks the unsigned `.venv\Scripts\*.exe`. Every hop is `sys.executable -m <module>`:
  `just_dna_lite.cli start`, `webui.run`, `just_dna_lite.dg dev` (a shim; `dagster_dg_cli` has no
  `__main__`, and `python -m dagster dev` is deprecated). Build argv with `process.dg_dev_argv` /
  `webui_dev_argv`. Fenced by `tests/test_cli_entrypoints.py`.
- **Ctrl+C must kill the whole Dagster daemon tree.** `dg` is detached (`start_new_session` on POSIX,
  `CREATE_NEW_PROCESS_GROUP` on Windows); `just_dna_lite.process` sends SIGINT then SIGKILL (POSIX) or
  `CTRL_BREAK_EVENT` then `TerminateProcess` (Windows). `start-old` reaps stale Reflex processes holding
  port 3000. A second `uv run start` is last-writer-wins. See `tests/test_process_shutdown.py`.
- **Preflight before anything spawns** (`start_old`, and `webui.run` unless `JUST_DNA_INOTIFY_CHECKED` says the
  launcher already did): an outdated Node (`frontend_runtime`) and, on Linux, too few free inotify instances
  (`just_dna_lite.inotify`: refuse below 4 free, warn below 32, naming the holders and the `sysctl` fix).
  Out of instances the stack died in watchfiles with "Too many open files (os error 24)".
  Tests: `tests/test_node_preflight.py`, `tests/test_inotify_preflight.py`.
- **Dagster's SQLite files are created once, by one process** (`annotation_runner.create_dagster_storage_once`, called by
  `ensure_dagster_home`, which the API, the MCP server and every worker run first): Dagster makes and migrates its
  databases at first open, and several processes doing that at once on an empty home failed with "database is locked"
  and could leave two heads in `alembic_version`, after which every request that opens Dagster answered 500 (the
  writer, 2026-12-25, with the API polled on a fresh home; measured 5 of 6 processes failing). The first caller does it
  under a file lock and leaves `.storage_ready`. A home already broken that way is deleted, not repaired: it holds no
  sample data. **The launchers make it first** (`process.create_dagster_storage_first`, a child running
  `ensure_dagster_home`, in `start`, `start-old`, `dagster` and `serve`, after `DAGSTER_HOME` is set and before any
  child): `dg dev` opens the home outside that lock, its webserver and daemon together, and on an empty home it and the
  web UI left two heads; the Windows installer trial died so (issue 67). Tests:
  `just-dna-pipelines/tests/test_dagster_first_run.py`, `tests/test_dagster_storage_first.py`.
- **The launchers hold Dagster's shared SQLite files open** (`just_dna_lite.dagster_sqlite.DagsterDatabaseKeepalive`
  in `start`, `dagster` and `serve`: one idle read-only connection each to `history/runs.db` and
  `schedules/schedules.db`). Dagster connects per query (`NullPool`); when the last connection closes, SQLite
  deletes `-wal`/`-shm` and the next one rebuilds them under an exclusive lock, so daemons, webserver, web UI
  and workers kept failing with "database is locked", each logged with a full stack. Run and schedule storage
  use SQLite's 5 s timeout (only the event log gets Dagster's 30 s). Measured: 5 of 36 reads locked without
  it, 0 of 199 with it. The held connection has no transaction, so writers and checkpoints are never blocked.
  Tests: `tests/test_dagster_sqlite_keepalive.py`.
- Port cleanup (`_kill_port_owner`, `uv run kill-ports`) goes through `process.find_port_listeners`,
  **listeners only** (a bare `lsof -ti :port` also matches a browser connected to 3000).
  `JUST_DNA_START_KILL_PORTS` stays off by default: 8000/8001 may belong to unrelated tools.
- If `uv run start` resolves to a dependency's `start` (e.g. `prs-ui`'s), uv kept stale wrappers: bump
  the root `just-dna-lite` version and `uv sync`. Never rename the command or duplicate entries.

## Dependency pins

- The **only** `==` pin in the workspace (including sibling repos) is `reflex==0.12.0` in
  `webui/pyproject.toml`. Everything else floats on `>=`. No `constraint-dependencies` exist.
- **No overrides.** Enricher 0.8.1–0.8.4 floored `tenacity>=9.2.1` while every google-genai caps it
  below 9.2.0, so the 0.8 trio needed a temporary `override-dependencies`; 0.8.5 (RM436, our S149) accepts
  `tenacity>=9.0` again and the override is gone. A plain `uv lock --upgrade` under the conflict silently
  kept enricher 0.7.3 beside format 0.8.4: after a relock, check the three format libs share one version.
  An override for a workspace goes in the root `pyproject.toml` `[tool.uv]`; uv ignores it in a `uv.toml`.
- One platform marker: `onnxruntime` is left out on Intel Macs (no wheel since 1.24; see "Predictions").
- Deliberate ceilings: `google-genai<2.0`; `requires-python >=3.13,<3.14`; `granian<2.8.6` (webui): on
  2.8.6 to 2.8.8 a Granian worker deadlocks in its own signal handler (`granian/_signals.py`
  `signal_event.set()` while the Rust `serve` runs), so `uv run serve` ignores SIGINT and SIGTERM until the
  worker is killed; on 2.8.5 it stops in 5 s. Measured 2026-11-12 with a faulthandler dump. The old `grpcio<1.82` cap is
  gone: dagster 1.13.28 allows `protobuf<8` (it excludes only grpcio-health-checking 1.82.0), so grpcio
  1.85 and protobuf 7 resolve and dagster imports. Keep the dagster floors at `>=1.13.28` for that.
- `agno[mcp]>=3.0.10`: agno 3 imports the mcp 2.x names, so depend on its extra; never re-add a bare
  `mcp<2.0` cap.
- **Polars 2** (`polars>=2.1.0`, `polars-bio>=0.37.0`, which lifted polars-bio's `<2` cap). Lazy
  `collect()` now runs the streaming engine, which does not keep row order through joins, group-bys or
  unpivots: sort, or pass `maintain_order`, wherever order matters. `explode` defaults to
  `empty_as_null=False` (always pass it), horizontal `concat` requires equal heights, `read_csv` keeps the
  requested `columns=` order. Upgrade guide: polars `docs/source/releases/upgrade/2.md`.
  The report sorts with a total order (`report_logic._display_tiebreak`): rows tied on |weight| once
  listed in a different order on every run (rs429358 / rs7412 swapped between two runs on one sample). Our polars now
  matches the compiler workspace's, so `compilation.toolchain` no longer differs on that axis.
- **A CPU without AVX2** (a Xeon E5 v2 server, some virtual machines): polars' ordinary runtime and polars-bio's PyPI
  wheel (built for skylake) both end the process with an illegal instruction, exit 132, which no `try/except`
  catches. `uv sync --extra compat` brings `polars[rtcompat]`; it stays an extra because polars prefers that runtime
  wherever it is installed (`polars/_plr.py`; `POLARS_PREFER_PKG=32` overrides). **polars-bio has no such build yet**, and
  `import just_vcf` and `import just_prs` both load it, so the app does not start on such a CPU from the lock alone.
  just-vcf asked upstream for a baseline wheel (biodatageeks/polars-bio#533; its RM315, our S8, 2026-12-15); build no workaround here.
- Format libs: `just-dna-format/compiler>=0.15.0`, `just-dna-enricher>=0.15.1` (taken 2026-12-28, both registries on format 0.15.0; 0.13 was taken 2026-12-23, the evening both registries switched to format 0.13.0 with registry 0.42.0: no client publishes to or checks against both a 0.12 and a 0.13 server, so the bump lands the hour the servers move, never before (installing reads across the step, #68, "Registry stores"); upstream's guide for 0.13 asked nothing of us beyond the floors; before it `>=0.12.1`, taken 2026-12-21, once both registries served
  format 0.12.1; the floors rise together, as for 0.10 and 0.11; 0.12 adds the `model_terms` lead family (prediction
  models), which `LEAD_TABLES` lists and `annotation/model_caller.py` evaluates (RM24, "Prediction models from a
  module" below); the 0.8 line's adoption guide is upstream `docs/INTEGRATION_0_8.md`). After an upgrade, read upstream's "After upgrading" steps
  **before** the next cache pull: 0.8.8 asks to check each lane's `pull-record.json` for a missing
  `release_sha256` first (on 2026-11-18 only `ensembl_variations` lacked it, and that lane publishes no
  `release.json`, so nothing was mislabelled). `just-dna-registry>=0.45.1` **moves with the format
  pin**: `contract_compatible` treats a `0.x` format minor as breaking on either side, so a mismatched
  pair refuses to publish with no obvious cause; both registries serve format 0.13.0 with registry 0.42.0 (2026-12-23). Registry client
  changes since 0.27 are additive. Check a server with `curl -s $REGISTRY_URL/api/v1/version`.
- **Upgrading reflex does not upgrade `reflex-components-*`.** Upgrade them explicitly, then compare
  `uv pip list | grep reflex` with the release notes:
  `uv lock --upgrade-package reflex-components-core --upgrade-package reflex-components-radix && uv sync`.
  Transitive caps shift between reflex releases (e.g. `wrapt`); either direction is expected.
- `webui/reflex.lock/package.json` and `bun.lock` are generated; never hand-edit, regenerate both
  together (`frozen_lockfile` fails fast on drift).

## Coding standards

- Type hints everywhere. `pathlib` for paths. Absolute imports only. **No inline imports** (the one
  exception: a module-level `try/except ImportError` for an optional dependency).
- Avoid try/except unless the error is genuinely expected; never nest them.
- Polars over pandas; lazy (`scan_parquet`) and streaming (`sink_parquet`); pre-filter before joins.
- Typer for CLIs, Pydantic 2 for data classes, Eliot for structured logging.
- Data lives in `data/input`, `data/interim`, `data/output`. Create missing directories in code.
- No placeholder paths, no legacy shims: refactor aggressively.
- Read terminal warnings, deprecations especially; your API knowledge may be stale.
- Versions live in `pyproject.toml`, never `__init__.py`. Avoid `__all__`.
- `uv sync` / `uv add` only, never `uv pip install`.
- **No paths outside this repo in this file**, except cache dirs (`~/.cache/...`). Name another repo by
  its PyPI package or `https://github.com/dna-seq/<repo>`; a sibling `../` or absolute path resolves
  only on the machine that wrote it.
- **`[tool.uv.sources]` holds workspace members only.** A `path =` / `editable =` source pointing at a
  sibling checkout makes `uv sync` fail on every other machine. Test unpublished libs with an
  uncommitted override.
- **A pin that won't resolve is waited for, not rerouted.** Poll `curl -s https://pypi.org/pypi/<pkg>/json`
  with backoff (30s, 1m, 2m, 4m, 8m, 15m), then stop and report. No path source, vendoring or downgrade.
- When an outdated-API mistake causes a crash or major logic failure, record the correct usage in this
  file.

## Module configuration (`modules.yaml`)

`modules.yaml` lists module **sources** (any fsspec URL), optional **display metadata** (`title`,
`description`, `icon`, `color`, `report_title`), `quality_filters`, `registries` and `immutable_mode`.
Modules are always auto-discovered; unlisted ones get generated defaults.

- **Layering**: the git-tracked repo-root file holds defaults (bundled fallback:
  `just-dna-pipelines/src/just_dna_pipelines/modules.yaml`). Runtime writes go to the gitignored working
  copy `data/interim/modules.yaml` via `get_config_path()`. `_load_config()` **merges** the working copy
  over the defaults (`module_metadata` dict-merged, `sources` unioned by url, `registries` by key). Never
  substitute one for the other: a working copy that replaced the defaults stripped every built-in
  module's metadata.
- **A broken working copy is recovered from; a broken default is not.** `_load_config()` runs at import
  (`MODULES_CONFIG`), so a raise there shows up as Dagster's traceback-less `Error loading repository
  location`. `_read_yaml_tolerant` falls back to defaults and `_warn_unusable_working_copy` reports on
  eliot **and** as a `UserWarning`. The default keeps the raising `_read_yaml` (recovering would yield
  zero sources and a healthy-looking app that annotates nothing). `save_config` moves an unparseable copy
  to `modules.yaml.corrupt` instead of overwriting it. `module_registry`'s three register/unregister
  paths read the copy alone (unmerged) through `module_config.read_config_for_update`. Tests:
  `just-dna-pipelines/tests/test_modules_yaml_recovery.py`, which derives its baseline by running the
  loader with no working copy, never by reading `modules.yaml`: `_drop_project_runtime_sources` strips
  the repo-local sources whenever `JUST_DNA_PIPELINES_OUTPUT_DIR` is set, so the test unsets it (the shipped
  defaults are all repo-local since RM21, and any test module's `load_env()` may set it session-wide).
- Never hardcode module lists, metadata, HF repo URLs or the Ensembl repo id: use `get_module_meta()`,
  `build_module_metadata_dict()`, `MODULES_CONFIG.sources`, and for Ensembl the enricher's
  `locations.SNAPSHOT_REPO_IDS["ensembl"]` (`annotation.assets.ENSEMBL_REPO_ID`). `ensembl_source:` is gone
  from `modules.yaml` (a working copy that still has it loads; the key is ignored).
- Source URL forms: `org/repo` or `hf://datasets/org/repo`, `github://org/repo`, `https://…`, `s3://…`,
  `gcs://…`. A lead table at the root means a single module; subfolders with one mean a collection;
  override with `kind: module|collection`.
- A **lead table** is any family in `module_config.LEAD_TABLES` (`weights` for most, or `pharm_variants`,
  `diplotypes`, `pgs`, …). Adding a family there teaches discovery and the publisher at once. Never test
  for `weights.parquet` alone: that hid `pharm_variants`-led modules from discovery and the publish pane.
  `module_config.has_lead_table` / `find_lead_table` are the local twin of discovery's
  `hf_modules._find_lead_table`.
- Key files: `module_config.py` (models, loader, helpers), `annotation/hf_modules.py` (discovery,
  `MODULE_INFOS`, `DISCOVERED_MODULES`).

## HTTP API (`just_dna_lite.api`) and the new UI (`ui/`)

Stage 1 and the start of stage 2 of `docs/UI_REWRITE_PLAN.md` (built by a Fable subagent, reviewed by the lead,
2026-12-21). `uv run pipelines api` (or `python -m just_dna_lite.api`) serves on 127.0.0.1:3007 (`JUST_DNA_API_PORT`)
the MCP server's surface over HTTP (the cohort and sample routes call `just_dna_pipelines.lite_mcp.cohort_ops`, the
functions the MCP's cohort tools call, so neither side has logic of its own; Anton, 2026-12-22): samples, modules, annotation jobs (`POST /api/annotations`, an event stream at
`/api/jobs/{id}/events`), results, validation, report files. Routes call the MCP's own functions, so a job started
here is the MCP's job on disk; nothing is annotated in the API process. Path components are checked
(`safe_component`); immutable mode answers 403 on every mutating route and reads only the `public` user. `uv run start` starts it
with the stack (see Running). `ui/` is Astro + Solid on bun (MitoAge's stack), built to `ui/dist` and served at `/` when present;
it lists samples and opens their reports. It loads the old app's Fomantic UI 2.9.4 CSS (with its icon font) and logo, and
follows [docs/DESIGN.md](docs/DESIGN.md): top bar, teal sample cards, gradient banner, tabular menu with count labels.
Tests: `tests/test_api.py`.

**The score catalog fetches its own files** (2026-12-29): `prs_catalog.catalog()` downloads the reference distributions
where this computer has none (about 25 s with the list of scores). It once read them with `allow_network=False` alone, which
only worked where the old interface or a finished score had fetched them: on a new computer the picker answered 500. A failed
download is `CatalogUnavailable`, a 503 whose sentence the page shows, and is never kept. Tests: `tests/test_api.py`
(`test_the_score_picker_works_on_a_computer_that_never_scored_anything`).

**Scores by trait** (Anton, 2026-12-22: the old PRS tab let him pick scores by trait with a chart and summary cards):
`GET /api/prs/traits?query=&group_by=concept|ontology|reported&limit=&offset=` groups the catalog as the PRS tab's By trait
table does (`prs_catalog.search_traits`: the curated concept, else the EFO term, else the reported trait; rebuilt from
`prs_ui.mixin.trait_group_label_expr` so the API loads no Reflex; aliases from `just_prs.trait_search.group_aliases`; a
group kept whole when its label or any of its scores matches), largest first, each with `n_with_percentile`.
`GET .../prs/summary?pgs_ids=` (a sample's or a cohort's) gives each person's cards from
`just_prs.trait_summary.summarize_trait_rows` over the High and Moderate models: median percentile, spread, most reliable
model, absolute risk, signal, consistency and the models not counted with why. **Models of one trait point
opposite ways** (kidney function: 59 scores one way, 42 the other), so a trait's middle percentile is taken on its curated
axis by just-prs's own rule: `cohort_prs._member_rows` lays today's curation (`prs_catalog.curated_directions`: polarity,
cluster, axis) over the saved rows, which hold neither; without them just-prs silently takes a plain median (chronotype
read 61st, "more evening", 2026-12-30). A cell's `axis_percentile` (None with `not_counted` saying why) is what the trait
row's figure is the middle of, a trait's `axis` what a higher one means; `percentile` stays the model's own number. Test:
`test_models_that_point_opposite_ways_are_brought_onto_one_axis_before_the_median`. A chart draws the scores that have a curve in the drawn ancestry and leaves the rest out (an audit-withheld
score has none); none at all is a 422 (it was a 500 on Anton's machine). A row's panel may be written as a code or a
name ("European"); `cohort_prs._ancestry` turns it into the code the distributions are keyed by. Tests: `tests/test_api.py`. **A trait's *How heritable* card** is just-prs's
estimate on the liability scale for the person's reference group (`cohort_prs.trait_heritability`), "not known" where there is none;
**ticked scores are removed** by `DELETE .../prs?pgs_ids=` (every reading and the PRS tab's checkpoint, everyone or nobody, 400
while an analysis of one of them runs; genomes and written reports stay). A test states its own curation: the `home` fixture
turns the published one off.

**Shared files and secrets** (the independent review, 2026-12-22): `cohorts.json` is changed under this process's lock
and a file lock beside it (`cohorts._locked`, filelock), since `uv run start` runs the MCP server and the API as separate
processes, and `catalog.write_json` names each temporary file per call (one shared `.tmp` name left unparseable JSON with
two writers); a file that does not parse is `CohortFileBroken`, a 409 naming it, never written over. A comparison whose
manifest names sample folders under another output directory (the data moved) is mapped by their last two parts, and an
unreadable manifest no longer hides the list. The local-model test sends the saved key only to the saved address. A
store that cannot be reached is a 502 naming it. `/api/status` never opens Dagster (every page asks for it; opening an instance reads 264 migration files, 0.7 to 52 s on a loaded shared disk): it counts the sample files, `catalog.count_samples`. On the public demo `/api/status` names no folders, `/api/jobs*` lists and serves no job, and `?sort=` is a 403 (a sorted page is cut from a sorted copy of the whole file). `POST /api/annotations` checks `user` like every route. Tests:
`tests/test_api.py` (`test_two_processes_changing_one_user_s_cohorts_lose_nothing` runs three writer processes),
`tests/test_api_settings_and_runs.py`.

**The module store** (`just_dna_lite.api.store`; Anton, 2026-12-22: the new Module Catalog must install and remove as
the old one does): `GET /api/store/stores` (`get_registry_stores`, the default marked), `GET /api/store/modules?store=&q=&page=&per_page=`
(the registry's cards, each with the version installed here read from its manifest, or null, and whether `default_modules`
lists it; `logo_url` made absolute; `first_released` and `last_updated` are the registry's `created_at` and
`updated_at`, Anton's "first release and last update dates", never this repository's history), `POST /api/store/modules/{namespace}/{name}/install` (201; latest unless a version is
given; `module_store.install_registry_module`, the Catalog's own path) and `DELETE /api/store/modules/{namespace}/{name}`
(`unregister_custom_module`, then `decline_if_default`, so a removed default stays removed). Immutable mode browses only.
`GET /api/store/modules/{namespace}/{name}/versions` lists what can be installed, newest first by SemVer
(`module_store.version_order`), each with its date and notes, leaving out withdrawn versions and those that wait for
an upgrade; a card carries `variant_count`, `gene_count` and `downloads` (null where the store states 0). `GET
/api/modules/{name}/download` is a local module's folder as a zip (`own_modules.pack_module`). The Catalog shows both:
*All versions* on a card (`StoreVersions.tsx`) and *Download* beside a module on this machine. An older version
installed there is offered *Update* as any outdated one is.
A registry 404 is a 404, any other registry failure a 502 naming the server. **`GET /api/jobs` opens Dagster only when a
listed genome is still running** (`server.list_jobs`, one instance shared): opening it costs about a second, and a listing
of 17 finished jobs took 9 s while the UI polled it. Tests: `tests/test_api.py` (a fake registry client).

**Cohorts** (the plan's "Cohorts in the sample panel", Anton 2026-12-21): a user's cohort is saved as
`<user output dir>/<user>/cohorts.json` (`just_dna_pipelines.lite_mcp.cohorts`), so both UIs can read it: a list of cohorts, newest
first, each with an id (`c-` and 8 hex digits), a name, a description (*About cohort*'s text, at most 4000 characters)
and members (sample ids `user/sample`, in order). `POST /api/users/{user}/cohorts` (201, `Location`), `GET`, `PATCH`
(what the body leaves out stays) and `DELETE` (204) on `.../cohorts/{cohort_id}`; an id of another shape is a 404 (the
lead, 2026-12-22, on Anton's "make sure the backend fits": the many-cohorts store of `ui-sidebar-cohorts`, without its
layout). Every change is read, edit and atomic write under one process lock, since sync routes run in a thread pool
(`test_concurrent_changes_to_one_user_s_cohorts_all_land` fails without it). A file of the first shape (`current` and
`previous` keys) is read as its two cohorts and rewritten once, so their ids stay. `GET .../cohorts` (`CohortState`)
also serves the first two cohorts as `current` and `previous` with their names, the shape the strip on main reads.
**Public genomes not downloaded yet** (`just_dna_pipelines.lite_mcp.examples`; Anton, 2026-12-21: "samples on this machine and
samples scheduled for download"): a configured public genome a user lacks may join a cohort under the id it will get,
`<user>/<file stem>` (placing copies the VCF under its own name), and every cohort served lists such members in
`not_downloaded` (computed per read, never stored), the UI's warning. `modules.yaml` `example_cohorts` (`ExampleCohort`:
id, name, description, members by public-genome alias; Anton & Livia ships) are listed per user at `GET
/api/users/{user}/example-cohorts` (each member's id and `on_this_machine`) and added in one call, `POST
.../cohorts/from-example/{example_id}` (201): a member found on this machine is named by that sample (the user's own
first), else by its future id. **Downloading them**: `POST /api/users/{user}/downloads` {samples: future ids, each one
the user lacks} answers 202 with a job of kind `download` (`jobs.create_download_job`, `DownloadRequest`: the user and
one alias per genome, `examples.alias_of`, the shortest alias resolving to that genome alone), run by
`python -m just_dna_pipelines.lite_mcp.download_worker` through `resources.resolve_default_sample` (Zenodo, cached,
placed under its own name), one entry per genome, so one that fails names its reason and the job is `partial`.
Tests: `tests/test_api.py` (the worker in process with the fetch patched). **Import from Zenodo** (the old app's form, in the new one's Sample editor): `POST /api/users/{user}/zenodo-imports` {record: an address, a DOI `10.5281/zenodo.N` or the number} answers 202 with a `download` job whose `DownloadRequest` carries `zenodo_url` (the canonical `https://zenodo.org/records/N`, `resources.zenodo_record_url`; any other text is a 400 before a job, ASCII digits only) instead of `aliases`; the worker runs `samples.import_zenodo_record`: the record must be open, permissively licensed and hold a VCF (`validate_zenodo_record`), its file keeps its name and is never written over a file of that name (the job fails saying so), the download is cached per record (`download_vcf_from_zenodo(..., per_record=True)`: two records may both hold `genome.vcf`) and checked against the size the record states, and it is registered with the Reflex import's metadata (`source`, `zenodo_url`, DOI, licence, creator, title; the title as `study_name`). A refusal reads as a sentence, never an exception's name. Tests: `tests/test_api.py` (a fake zenodo.org over `requests.get`). **Samples over HTTP**
(`just_dna_pipelines.lite_mcp.samples`, as the Reflex UI does them): `POST /api/users/{user}/samples` (multipart `file`, 201 with
the listed sample) writes `<input>/<user>/<name>` through a hidden temp name renamed when complete, takes the file
name's last component only, refuses a name the app does not look at (400: a VCF's `.vcf`/`.vcf.gz`, or a chip
export's `.txt`/`.txt.gz`/`.zip`, see "Genotyping-chip files") or one already there (409 unless
`replace=true`), reads a chip-named file's content before keeping it (400 with the sentence when it is no genotype
file in an accepted format; nothing is kept), refuses a second file for a sample the folder already has (`a.txt`
beside `a.vcf`: 409 whatever `replace` says), and registers the partition and a `user_vcf_source` materialization as `UploadState.handle_upload`
does; `GET /api/samples/formats` lists what is accepted; `DELETE /api/samples/{user}/{sample}` (204) removes the VCF only, outputs and reports staying, and a cohort
listing it names it under `missing` (served, never stored). `python-multipart` is declared for the form. The listing
(`catalog.SampleInfo`; Anton, 2026-12-22: a lifted file must show as lifted) gives each file `analysed_build` and
`lifted_from` from the facet record beside its parquet (`builds.read_parquet_build`, null before normalization),
`declared_build` (the details' `reference_genome`, else the public genome's config) and `species` (the details', else
null); `reference_genome` is the analysed build, else the declared one, else GRCh38. The details of every sample are read
through one Dagster instance (`samples.read_details_many`). **A cohort route asks only which samples exist, through
`catalog.sample_refs()` (file names, no Dagster), never `list_samples()`**, which took many seconds on a slow disk. `GET` and
`PATCH /api/samples/{user}/{sample}/details` (`samples.SampleDetails`: species, build, subject, sex, tissue, study,
notes, custom fields) read and write the Reflex form's record, the latest `user_vcf_source` materialization: a change
writes a new one holding the last one's metadata with only the given fields replaced (`notes` stored as
`description`), so neither UI loses what the other wrote; the test reads it back through
`webui.dagster_reads.file_info_from_metadata`. **A cohort's
polygenic scores** (`just_dna_pipelines.lite_mcp.cohort_prs`): `POST .../cohorts/{cohort_id}/prs` {pgs_ids} answers 202 with a job
of kind `prs` (`lite_mcp.prs_worker`, a Dagster run per member), reading first a file nothing has read yet and refusing only a member whose file is not on this machine;
each person is scored against their own inferred superpopulation (`sample_ancestry`, EUR when inconclusive) through
`module_prs.score_ids_cached`, one cache file per score id under `<sample>/prs_scores/` (keyed on the normalized file,
just-prs and its reference distributions; the ancestry is stored and must match), so a scored id is not scored again
and two cohorts never overwrite each other (`requested_prs.json` is keyed on its whole id set). **Scoring is
bounded** (Anton, 2026-12-25: never "hundreds of PRS-es together to overflow memory"): `score_ids_cached` is the one
path every scoring takes (a PRS job, a module's own scores at report time, `annotate --pgs`), in chunks of
`prs_files.prs_chunk_size()` ids (`JUST_DNA_PRS_CHUNK_SIZE`, 20), each id cached before the next chunk starts
(`partial_file`'s measurement, which reads the parquet's distinct positions, is kept per file as on disk, so the
chunks of one sample pay for it once: `_measured_partial_file`); a chunk
that raises costs only its own ids, named in `ScoredIds.failed` with the error (apart from `unscored`, the scorer's
own answer) and shown as "scoring failed: the score files or reference distributions could not be read", in the
report as in the job's entry, never as "not scored for this file", which reads as the sample's doing; the module's
whole-set cache file is then left unwritten, so the next report scores just those. When the first chunk fails the
rest are not tried and are `failed` alike, cached scores still returned; nothing is raised for a chunk. Measured on a whole genome, 4
cores: a batch peaks at 3.0 to 3.2 GB whether it holds one genome-wide score, 10, 50 or 200 ids (just-prs scores one
at a time; memory follows the largest score), 200 ids took 12.7 minutes, and two batches side by side took 2.9 GB each
and 2.2 times as long each. So a request names at most `prs_files.max_pgs_ids()` ids (`JUST_DNA_PRS_MAX_IDS`, 200; a
limit on time in the one heavy slot, not on memory): more is a 400 saying to send several requests, from the two PRS
routes, `POST /api/annotations`, the MCP tools and `annotate --pgs` alike (`check_pgs_id_count`). A PRS job's entries
carry `progress` (`{done, total, unit: "scores"}`: ids settled, cached, scored or found unscorable, moving once a
chunk) and the job view sums them. Tests: `tests/test_job_queue.py`, `just-dna-pipelines/tests/test_module_prs.py`. `GET
.../cohorts/{cohort_id}/prs` lays every score any member has side by side, a cell from a cohort job first, else from
the Reflex PRS tab's `prs_results.json`, each cell naming its `source`; reading scores nothing. **Distribution charts** (Anton, 2026-12-22: "proper
distribution charts like it did with just prs ui and vega, with by trait distribution by default"): each cell carries
`score`, `z_score` and `quality_label` (`MODULE_PRS_VERSION` 3 keeps them, so older caches are scored again), the
answer's `traits` group the score ids by curated concept, else reported trait, and `GET .../prs/chart?pgs_ids=A,B`
returns just-prs's own Vega-Lite spec (`just_prs.viz.plot_trait_scores`, the PRS tab's chart, width `container`), one
series per member named by sample, the reference curves from `prs_catalog.distributions`; 422 when no member has one
of the ids scored against a reference distribution. A sample has the same as a cohort of one (`GET` and `POST /api/samples/{user}/{sample}/prs`, `.../prs/chart`). A chart takes `names`, repeated, one per member in order, to name its series as the UI does. **Sequencing quality** (`just_dna_pipelines.lite_mcp.sample_qc`; Anton, 2026-12-22: "technical info on sample: depth, number of variants and so on"): `GET /api/samples/{user}/{sample}/qc` reads the normalized parquet once (about 10 s for a genome) and caches `sample_qc.json` beside it, keyed on its size, mtime and `QC_VERSION`: records before and after the quality filter and normalization's version (its materialization), SNVs, indels, multi-allelic sites, het and hom-alt counts, Ti/Tv over biallelic SNVs, phased share, FORMAT/DP and GQ median with p10/p90, callset scope by the restoration gate's own `detect_callset_scope`, calls per chromosome, chrX het share, chrY and MT calls, build and lift from the facet record, `input_format`, `input_kind` and a chip's own counts (`chip`), rows with no alternate allele as `reference_calls` (a chip's reference genotypes, never among the variants; `callset_scope` is then `chip`), and the cached ancestry when it is for this file; `status: not_normalized` before normalization, null for what the file does not state. **`sex` and `species` are what the file itself shows** (`annotation/sample_sex.py`, `species_shown`; Anton, 2026-12-26: "can we not detect male female from genomes if they are not manually set?"): the sex from the copies of chromosome X alone, by just-vcf's `karyotype.measure` / `estimate` on the normalized parquet (about 1 s), never from Y, which the quality filter makes read "XXY" on a two-X genome; None with `sex_basis` where the file does not settle it (an exome, a thin genome whose caller wrote one X). The table shows them where the details say nothing, marked *from the genome* / *from the file*; they are never saved and no analysis reads them. **A file whose header names a dog's assembly (or another species' of `species_assemblies`) and has no species saved gets that species saved before it is read** (`dagster_run.read_file`, `species_in_file`), instead of the refusal. Tests: `just-dna-pipelines/tests/test_sample_sex.py`, `tests/test_reading_new_files.py`. Not served: just-prs's `pct_<population>`, which skips the
coverage adjustment of the headline percentile (Anton's PGS000004: 8.15 against EUR, `pct_EUR` 0.5). `GET /api/prs/scores`
(`query`, `limit`, `offset`; `just_dna_pipelines.lite_mcp.prs_catalog`) is the score picker: one `PRSCatalog` per process (about
2 s to build, then milliseconds), searched as the Reflex trait search does (names, trait, EFO, concept labels and
aliases), quarantined scores left out, those whose trait or concept names the query first, then curated ones, each row's `percentile_available` saying whether the score
has a reference distribution (PGS000018 has none today). Older routes:
`PUT .../cohorts/current` (the
member list it becomes; each a listed sample, no repeats), `POST .../cohorts/new` (the replaced cohort becomes
`previous`) and `POST .../cohorts/restore` (swaps the two). Each cohort may carry a name (`current_name`,
`previous_name`; `PUT .../cohorts/current/name`, at most 80 characters, or `name` on `.../new`; Anton, 2026-12-21), which travels
with its members through new and restore and heads the cohort view. A cohort may take samples of any folder. `POST /api/users/{user}/comparisons` checks each sample's
file is on this machine and starts a job of kind `comparison`: `jobs.create_comparison_job` spawns
`python -m just_dna_pipelines.lite_mcp.compare_worker`, which executes the Dagster job `compare_samples_job` (asset
`user_comparison_report`, `annotation/compare_assets.py`; partition `user/sampleA+sampleB`, one per group whatever its
order, in `user_comparisons`; it depends on `user_hf_module_annotations`) into `<user>/comparisons/` and owns
`job.json` like the annotation worker, so `/api/jobs/{id}` and its events follow it (`JobView.kind`, `output_path`).
**A comparison is a Dagster run** (Anton, 2026-12-25: "comparison must be a dagster asset"; the design in
`docs/MULTI_SAMPLE_REPORT.md` said so and the first worker skipped it): one for all its samples, so its id is the job's
own `run_id`, set as the run starts, and the runs tab links that run, never Dagster's front page.
**A new file is read by itself** (Anton, 2026-12-26, five genomes uploaded into a cohort that then said "not read yet"
and offered nothing: "I do not see anything happening, I even do not see a way to run it"): an upload, a public genome
downloaded and a Zenodo import each start a job of kind `normalize` (`lite_mcp.reading.read_new_files`,
`python -m just_dna_pipelines.lite_mcp.normalize_worker`, a run of `normalize_vcf_job` per sample under the sample's
lock), which is in the heavy queue. A reading that cannot start is logged and never undoes the upload. The species a file
is uploaded with (`species`, a form field of the upload and a field of the Zenodo import) is saved before the reading,
which depends on it. `POST /api/users/{user}/readings` {samples} (202) reads files that were here before; 409
(`reading.Busy`) when all of them are being read already. **Every analysis runs what is missing before it**, in the same
job: scores, ancestry and relatedness read an unread file first (`dagster_run.read_file_first`, sample status
`preparing`), and a comparison annotates a person nothing was run on (below). A route refuses only what the app cannot
do: a file that is not on this machine (`cohort_prs.cannot_run_reason`), another species. A prediction still needs the
file read, since its variants come from an annotation or a region. Tests: `tests/test_reading_new_files.py`.
**Normalizing starts by itself, annotating and comparing are started one by one** (Anton, 2026-12-26: "should I not be
able to first get normalization myself before running full cohort? Also, I should be able to add annotations before I
decide on running the cohort", then "normalize should start automatically by default without the manual button pushing
but you can pause if needed"). An upload starts it; for a file copied into a folder the page asks `POST
/api/users/{user}/readings/waiting` once it lists one (`reading.start_waiting_files`: every unread file of the folder
and its cohorts that no reading has tried, a job each; one whose last reading was stopped or failed is left alone).
*Pause* in the file's column stops its job, *Resume* starts it from the beginning (about a minute for a whole genome).
*New analysis* holds only what a person has to start (*Choose annotation modules*, scores, *Compare everyone*): an item
for normalizing stood there for a day and Anton asked why. What an analysis does by itself is only the step missing before
it.
**A new sample shows in the table of samples at once** (his rule the same day, after a version with notices over the
cohort, buttons on each member's row and people to tick in the module picker, which he called overengineered: "we had a
cohort with horizontal table with samples as columns and I only complained that it does not do anything when I add new
sample, even normalization with indicator"): `SampleQualityTable` (About cohort, and a sample's Files tab) has a column
per sample as soon as it is a member. Its first row, *Normalized*, is a progress bar with the step (`Progress.doing`,
from `run_progress.report_progress`: reading the file, the genome build or the conversion to GRCh38, the quality filter,
counting; `normalization.PROGRESS_STEPS`) and *Pause*, the wait for its turn, *Paused* with *Resume*, or the reason with
*Try again*; then Person, Sex, Species, Sample taken from, Study and Notes, edited in the cell
and saved by themselves; then the values, which fill in without a reload. Add nothing over the page for a state this
table can show.
**A run's card says what Dagster knows** (Anton, 2026-12-26: "give some stats on dagster in analysis runs so the user
will not have to open it explicitly ... say how many of them processed already"). All modules of an annotation are one
Dagster asset, so there is no asset per module to count: the step reports each module it begins
(`run_progress.report_progress(done, total, unit, doing)`, heard through `jobs.progress_of` into `samples[].progress`),
and a finished run leaves `samples[].steps` (`run_progress.step_stats`: each asset's seconds and peak memory; the job's
own run, a comparison or relatedness, in the job's `steps`) with `modules_read` of `modules_asked` and the variants
matched. The card shows a bar with *7 of 19 modules, now Longevity Map* while it goes and a line per person once done
(`jobWords.doing`, `doneSoFar`). **Normalizations are not listed in Analysis runs** (Anton called that "overkill"); the top bar's
panel still shows them while they go. A new kind of step that takes minutes reports its units the same way. Tests:
`tests/test_comparison_versions.py`, `tests/test_jobs_as_dagster_runs.py`, `test_hf_modules.py`.
**All work going on is said in the page** (Anton, 2026-12-26: "if any work is happening as a user I should be informed
about it in ui"): `Activity.tsx` in the top bar of every page says how many runs go, wait or have finished; its panel
names each one, its people, what it is doing now (`jobWords.doing`: the job's `step`, the sample's Dagster step or
progress), for how long, its run in Dagster, and what ended or failed since the person last looked. The same feed
(`jobsFeed.ts`, one poll a page: every 3 s while something goes, 15 s otherwise) feeds the table above, a spinner on a
cohort's card and a member's chip, the run's name on a sample's row and *Now* on a run's card. A new kind of job gets
its words in `jobWords.KIND` and a `step` where its samples' states do not say what it does. A step's failure is told in
the app's own sentence, without the exception's name (`annotation_runner.failure_reason`; other libraries' errors keep
theirs).
**Module versions are the app's to settle, never the person's** (his rule the same day: "things not working asking for
user to manually update by default is definately no go"): `lite_mcp.version_settling.settle_versions`, which the worker
and `pipelines compare-report` both call first, annotates each sample that is behind again with its own modules, as
installed now (`annotation/compare_update.plan_updates`; a bare name of the
retired collection, `cancer`, is the installed `just_dna_seq__cancer`). Each is a Dagster run of its own on that
sample's entry, and its `note` says what changed. **A person nothing was run on is annotated first**
(`compare_update.has_results`: `modules/manifest.json`), with the modules the others have, else with every installed one,
and the job's `step` says so while it goes; one whose first annotation fails ends the job. Samples that agree with each other on an older version are redone too: the comparison is drawn anew and takes texts, studies and
descriptions from the installed module, so old results stood beside new texts (Thrombophilia, 2026-12-28). Nobody is redone when
one of them cannot be (its genome file is gone, or a module is no longer installed, whose results a new annotation
would lose): they are compared as they are, the note says why, and the report marks the module. Only an annotation
that fails ends the job, with that reason. `allow_mismatch` compares the annotations as they are. Never add a refusal
that tells the person to annotate again. `GET .../comparisons` lists them newest first with their manifest's labels, samples and modules, and
`GET .../comparisons/{name}` serves one. Immutable mode refuses every cohort change and every comparison (one shared
`public` cohort file would be every visitor's, and a comparison holds a CPU for minutes); it still lists and serves the
public user's comparisons written beforehand with `pipelines compare-report`. **The UI** (the layout Anton approved in
`docs/ui_mockups/cohort_open.html`, built on his go, 653692725) is a sidebar and a main area: the sidebar holds the folder
choice, New cohort, *My cohorts* and *Example cohorts* as cards (the open one teal, bridged to the panel; the example is the
configured example cohorts from `GET .../example-cohorts`, *Make it my cohort* posting `.../from-example/{id}`; a card counts its members not on this machine with a download icon, and About cohort offers *Download*, a `download` job it follows, then reads samples and cohorts again) and a *Sample
editor* button at its foot, which opens every sample grouped by folder with a search in the main area (the long sample list
left the sidebar). A sample opens on its banner (*New analysis*) and tabs (Reports first, Polygenic scores, Files; the look
in docs/DESIGN.md, "The page and its tabs"). *New analysis* opens the Analysis runs tab, where the choices stand on top of
the runs, the module picker opens under them over the full width and the started run shows right below (Anton, 2026-12-26:
"maybe be on top of analysis runs ... as choosing the modules needs space"). A cohort opens on the banner with *New analysis*, its members as chips, and
three tabs: **About cohort first** (name and About text, the API's `description`, edited in place; who is in it and where
each file is; Add samples, whose list, *Samples you can add*, stands in two parts, *On this machine* and *Public genomes, to download first*: each public genome no folder holds yet (`public_not_downloaded`, added under the id it will get, then fetched by the cohort's Download; a sample may sit in several cohorts: Anton, 2026-12-23); Delete; an example is read-only with *Make it my cohort*), Reports (the comparisons of exactly
these people, then each person's own reports; a comparison opens inside the view, in a frame a window high with *All reports* and *Full screen*, a Ctrl or middle click still opening a new tab: Anton, 2026-12-22, "fine to use the panel", desk #236's default) and Polygenic scores. A sample and a cohort also have **Annotated tables** (`AnnotatedTables.tsx`; Anton, 2026-12-25: "modules produce annotated parquets but I do not see a tab for it"): the person, then the module, its table from `.../outputs`, opened on about twenty main columns with *Show all N columns* and Download. Each *New analysis* item names the tab it fills; while
its run goes that tab carries a running badge and pulses, and the run opens it; a comparison started there heads each column
with the person's name (`ui/src/components/CohortPanel.tsx`: `CohortCard`, `CohortView`; `SampleView.tsx`: `SampleView`,
`NewAnalysisPanel`, `NewAnalysisButton`, `TabButton`; `SampleBrowser.tsx`: the shell, `SampleEditor` with Upload and remove on the sample routes, and each row's *Details* (`SampleDetailsForm.tsx` on `.../details`: the Reflex form's fields as free text with its choices as suggestions, a field of the person's own added or removed there, kept by Save (one typed but not added is saved too), Save sending only the fields that changed, *Saved* kept across the list refresh it causes)). **New files come in by two equal paths** (`SampleSources.tsx`; Anton, 2026-12-25: "There must be two alternative paths: through cohorts and form sample editor"): the Sample editor and a cohort's Add samples, open by itself in an empty cohort, show the same upload (several files at once), Zenodo import and species choice, saved on each new sample before anything reads it; in a cohort the new samples also join it, by the cohort's id (`SampleBrowser.join`), so one finished after another cohort was opened still reaches its own. **Polygenic scores** (`CohortPrs.tsx`, on `.../cohorts/{id}/prs`, and the sample's tab on `/api/samples/{user}/{sample}/prs`, scoring through its POST as a cohort of one): it opens **By trait** (`PrsByTrait.tsx`): a row per `traits` entry with each person's middle percentile over its scores, the open row (the first at first) drawing `.../prs/chart`'s Vega-Lite spec (given the report's look by `prsChartLook.reportLook`: legend labels whole, the reference percentiles' labels at the top edge, on a phone the legend below; Anton, 2026-12-24) (its series named as the UI labels people, `names`; `seriesNames` keeps them distinct) with vega 6, vega-lite 6 and vega-embed 7 loaded from jsdelivr (just-prs's own versions; no npm dependency), a trait with no reference saying so in words; **By score** is the table (over 600 px `PrsScoreGrid.tsx`, Tabulator in local mode: the trait frozen, a click on a person sorts by their percentile, one without a percentile last, the ticks the tab's own selection, kept for scores a search hides; a click on a row opens that score's distribution chart under it, a second click closes it; on a phone the plain table, each result under the person's name). Scores added by PGS Catalog id (or New analysis → Polygenic scores for everyone) are computed for every member, each against their own inferred ancestry; one row per score, a column per sample with its percentile bar, or "No population percentile yet" with the reason on hover, never an empty or zero bar; ticked rows are scored again; a finished job that left an id unscored for someone (the worker's per-sample `error`) says so instead of *Scored*; the tab badges and pulses while a run goes. **Ancestry** (`AncestryTab.tsx`, a sample's tab where its species allows `ancestry`, and a cohort's; Anton, 2026-12-24: "ancestry tab in results with possible models"): built against the lead's contract (`GET /api/ancestry/models`, `GET`/`POST .../ancestry` for a sample or a cohort, a job of kind `ancestry`) before its backend lands; a block per model with its description, reference and caveats shown, never in a tooltip; a population model finer than continents leads with the broad group alone ("Broad group: European") for everyone, its nearest populations folded under *Technical details*, here and in the HTML report, and a genome not close to the panel is not on the map (Anton, 2026-12-25, a Ukrainian shown as "North-western European 92 %" and a Romanian as "Tuscan 89 %": "going to granular shows users some shit"); the tab and the report's section open on what this is good for (`Scope`: the continental group polygenic scores need) and what it is not (commercial services' countries and regions; Anton, 2026-12-25); a mixture share reads "like <reference>'s group X"; `not_installed` says the files are not on this machine and offers no Run; uncertainty ranges are a box, off by default (minutes per genome). Each group has a colour of its own, the same for every person within a model (assigned in the order the answers rank them; Anton, 2026-12-24, of commercial pages: "more colorful"), a population list is headed by region (each served group's `region`: a fine population's broad group, a continental group its own, none for gnomAD's), a mixture opens on a stacked bar with gnomAD's three European groups as one share and the three folded (`ancestry_report.merged_shares` and the tab's `mergedShares`, one rule; a Ukrainian read 17 % "Finnish", a Romanian 24 % "Ashkenazi"), and a muted answer keeps its colours faded. **The map** (`AncestryMap.tsx`; Anton, 2026-12-24: "a nice interactive map like ancestry"): a population model whose groups carry `lat`/`lon` gets one, plain SVG over `ui/public/world-land.svg` (Natural Earth 1:110m, public domain; no map library): a dot is where the panel's people were sampled, said under it as not where the person's ancestors lived, one person's nearest in the lists' colours (only people close to the panel have one), a dot clicked giving each person's number, a group without a place named under the map. A model runs when `installed` or `downloadable` (its first run fetches the files, the cell saying their size). **Relatedness** (`KinshipTab.tsx`; Anton, 2026-12-24: "relatedness feature and labels for it in samples"): built against the lead's contract before its backend (branch `exomes-kinship`) lands, every word from `GET /api/kinship/vocabulary`: the Details form's *Family* fields (family name, role, father and mother picked from this machine's samples, note; shown only when the server's details carry `family_role`), a role label on each sample card and cohort chip (`FamilyLabel`, from the listing's `family_role`/`family_id`), and a cohort's *Family* tab (neither it nor the form asks for the vocabulary unless the server's samples carry `family_role`: a refused request is a console error, which fails the browser test): a map of everyone against everyone (`KinshipMap`; Anton, 2026-12-26: "a heatmap with relatedness in cell and colors"; the kinship coefficient in every cell, unrelated people's near 0 too, one hue darker the closer the relation, red kept for a disagreement with the labels, a hatched cell where there is no answer), a click on a cell opening its pair under the map, and under a fold every pair as a list: the DNA's relation (kinship and IBS0 on hover), the labels' relation and from where, the server's `agreement_words` as given, disagreements first and red, an estimate that can only understate (`lower_bound`) as "at least …" with the server's reason and never red by itself, a refused parent link (422) said beside the two parent fields, a Run control (a `kinship` job, followed like ancestry). **Sequencing quality** (`SampleQuality.tsx`, `SampleQualityTable`, on `.../qc`): a row per measure, a column per
person, each measure in plain words with its term beneath and what it means and what is usual on hover; a value the file does
not state reads "not recorded". Above them the progress of a new sample and its editable fields ("A new sample shows in
the table of samples at once"). On the sample's Files tab and at the foot of About cohort for the members on this machine. *Choose from the catalog* (`ScorePicker`, on `GET /api/prs/scores`; over 600 px its list is `ScorePickerGrid.tsx`, Tabulator loading 200 rows at a time as it scrolls, in the catalog's own order, a click on a row ticking it; its *By trait* list is `TraitPickerGrid.tsx`, the same in `GET /api/prs/traits`' order, as tall as its rows up to 440 px; both pickers sort the whole list on the server, `sort` and `descending` on the two routes, empty cells last, and every grid's sortable head shows one arrow, `gridSort.ts`: strong and pointing the way the list is sorted, pale otherwise, never the double icon; **a funnel in every head opens a filter form** (`gridFilter.tsx`, `GridFilters`, `FilterBar`: words, bounds, choices, filled or empty; applied by Apply, Enter or a click elsewhere, never while typing, dropped by Escape), sent as `filter=column:op:value` to the table routes and to both picker routes (`search_scores` / `search_traits`' `where`, over the cells as shown, `prs_catalog._shown_scores`), never held for the loaded rows alone; only the computed-scores grid, whose rows are all in the page, filters there: Anton, 2026-12-25) searches names, traits and curated concepts, ticks rows (curated first, *Show 50 more*), marks a score already scored and one that gives no percentile today, and scores the chosen for everyone. **Missing default modules are said on
every page** (issue 66): `GET /api/store/missing-defaults` lists the defaults neither installed nor removed by the user, from
disk, and `MissingModules.tsx` names them and installs them (the count and Install first, the names in a fold: on a phone the list pushed the cohort off the screen, the model reviewer, 2026-12-28). **What a cohort lacks is one rule, `ui/src/components/cohortNeeds.ts`** (samples to add, then genomes to download, then files taken away), asked by About cohort and every *New analysis* choice; counting only the files on this machine told the example cohort to add two samples it already lists. **The Module Catalog opens on human**, a
species filter first and then a reference-genome filter (Anton, 2026-12-26: "by default we show human"; `?species=all` for
every one); each store card, installed module and report heading says what the module is for ("Human · GRCh38", the species'
icon from `annotation/icons/species.json`, one file for both), and the module picker offers only what fits the open genomes,
naming the rest. The store is asked for the species itself (`browse`; its card states it as an object, issue 65). `?user=`, `&cohort=ID`, `&example=KEY`,
`&sample=USER/SAMPLE` and `&page=samples` name a view in the address. **Under 900 px the shell is one column** (`global.css`, the last two media blocks; the independent review, 2026-12-22: at 390 px the page was up to 690 px wide): the panels take the window's width, the sidebar is as tall as its cards, the top bar's pages, the banner and the tabs wrap, and an opened view is brought to the top (`toOpenedView`), also from a link, until the person scrolls. Measured by a script beside the seat's notes on every view and tab at 390, 768 and 1500 px: nothing past the window. **Explain** (`ExplainScore.tsx`, under a score's distribution chart in both views; the old PRS tab's): one person's one score, by ChatGPT, Claude, Perplexity or Grok (links that open with the question filled in, read before the click; the addresses are `report_logic.AI_EXPLAIN_ASSISTANTS`', and nothing is sent until one is clicked) or by the local model through `POST /api/explain-local` with the question `GET /api/samples/{user}/{sample}/prs/{pgs_id}/question` serves (`cohort_prs.score_question`: just-prs's `build_prs_ai_prompt`, no name and no file), which *Show the question* shows whole; Stop, and the answer is plain text naming the model that wrote it. **A row the PRS tab saved spells two fields differently** from a cohort job's: `percentile` is text and `match_rate` a percentage (`_percentile`, `_match_share` read both; until 2026-12-25 such a row showed no percentile), and the prompt wants a percentage. **The PRS tab's reading choices** (2026-12-28, before the old UI goes): `prs_files.ScoreBasis` (`against`, one of the
five reference groups, null being each person's own; `as_read`, a whole genome's missing positions not counted as
reference) travels as `against` / `as_read` on every PRS read route and as `basis` in the scoring request and its job
record. Each reading keeps results of its own (`<sample>/prs_scores/<GROUP|own>[-as_read]/`), so the default ones, which
reports and comparisons read, never change; a chosen group that is the person's own reads the default result, and a
score not computed in the chosen reading is listed with empty cells and a *Compute* button. `models`
(`high_quality`, `high_moderate`, `usable`, `all`) on the summary route says which models the cards count.
**What moves a score**: `GET /api/samples/{user}/{sample}/prs/{pgs_id}/variants?top=&format=csv|parquet` (0 is all) downloads
the variants by the size of what each adds, from `annotation/score_variants.py` in a process of its own, one at a time
(4 to 45 s and under 3 GB on a whole genome; the rows add up to the saved score). It hands just-prs the genotypes and not
the parquet: given the parquet, just-prs looks for a column `pos`, which ours calls `start`, and fails. Tests:
`tests/test_api.py`, `just-dna-pipelines/tests/test_module_prs.py`, `just-dna-pipelines/tests/test_score_variants.py`.
A sample's *New analysis* menu also opens **Run a prediction** (`PredictionPanel.tsx`): the model cards of `GET /api/predictions/models`, the variant set, the cap, Run; every refusal is the API's own words, and the started job opens Analysis runs. **What the old app had and this one now has too** (Anton, 2026-12-22, after cloning main: dead top-bar tabs, an empty
start page, no runs, no module choice): the top bar's three pages are links (`AppHeader.tsx`: `/`, `/catalog/` listing
`GET /api/modules` in `ModuleCatalog.tsx`, `/faq/` being `docs/FAQ.md` written in at build, `pages/faq.astro`); with
nothing open the main area is the old start page (`StartView.tsx`, its two diagrams in `journey.ts`, extracted from
`webui/pages/annotate.py`; the pills of step 1 open the Sample editor and the example cohort); a sample and a cohort
have an **Analysis runs** tab (`Runs.tsx` on `GET /api/jobs`: a sample lists every run touching it, a cohort the runs of
its own people; kind, status, times, samples, modules, error, log tail, each annotation sample's run at
`${dagster_ui}/runs/${run_id}`; read again every 3 s while a run is active, never two reads at once; a run still going has *Stop*, which asks once more in place and then posts `/api/jobs/{id}/cancel`, and an annotation, comparison, scoring, ancestry run or prediction that ended has *Run again*: `POST /api/jobs/{id}/again` (`lite_mcp.rerun.run_again`), which starts the same request through the function that first started it, so every check is made again; an annotation also has *Run again from the file*, `read_file_again`); and *New analysis
→ Choose annotation modules* opens `ModulePicker.tsx` (a tick per module, all ticked, `POST /api/annotations` for the
sample or every member; the run shows below it). The Module Catalog page takes the app's two-column shell: the left panel has the store choice, the species, the store's own Show (its listings: featured, curated, popular, new, test; none hides test namespaces), Namespace (those seen so far) and Order (`group`, `namespace`, `sort` on `GET /api/store/modules`, passed to the store as they are and kept in the address), the search and the modules on this machine, the main area the store's cards with Install, Update and Remove (`/api/store/...`). A sample's Files tab shows the input as it was read (counts kept and dropped, both tables), every data file with *Look inside* (`FileTable`: over 600 px `DataGrid.tsx`, Tabulator 6.7.1, the comparison report's version, bundled as an npm dependency of `ui/`, in remote mode on the table routes: pages and sorts asked of the server, columns resizable, the first frozen, each type on hover; on a phone `PagedTable`, a card per row with a *Sort by* choice; Anton, 2026-12-24: "let's rebuild large tables to tabulator"; 100 rows a page, a filter per column; the phone's cards take the same form from a *Filter by* list, `GridFilters.inline`), Download and the per-module VCF export (`SampleFiles.tsx`; the combined export is not offered until it runs as a job: it took 48 GB in the API process), and each report has a download button. **A UI change is checked by clicking every control in a browser** (his
rule the same day): scripts beside the seat's notes click the top bar, the start page, the runs tab and the picker. Tests: `tests/test_api.py` (the worker's `run_comparison` in
process with `build_report_context` patched, and the spawn path on two samples with empty `modules/`).

**A sample's files** (`just_dna_lite.api.sample_files`; the Reflex Files tab's features for the new UI, 2026-12-22):
`GET /api/samples/{user}/{sample}/outputs` lists what the old tab lists (each module's parquets in `modules/` without
`*_unread_sites.parquet`, the `*_ensembl_annotated.parquet`, `vcf_exports/`; a dot name is an export being written),
newest first, each with kind, module, size, download and table URLs; `.../outputs/{name}` downloads one (attachment) and
`.../outputs/{name}/table?offset&limit&sort&descending` pages a parquet (columns with dtypes, rows, total; at most
`MAX_PAGE_ROWS`). A name is served only when the listing holds it and it resolves inside the sample's folder. Pages are
O(page): a sorted page is cut from a copy sorted once (nulls last, ties in file order) under
`<interim>/lite_mcp/table_sort_cache/`, keyed on path, size, mtime and sort, the 32 latest kept.
**Filters** (`api/table_filters.py`; the three table routes: an output's `/table`, `.../input`,
`.../input/filtered-out`): a repeatable `filter=<column>:<op>:<value>`, joined with AND, `op` one of `contains`,
`eq`, `gt`, `lt`, `ge`, `le`, or `filter=<column>:null` / `<column>:notnull` with no value. The column is matched
against the table's own names (the longest the text starts with), so a name may hold a colon with no escape, and the
value is everything after the second separator, colons included (`variant_key:eq:1:100:A`; `alt:eq:` is the empty
text). The value is read by the column's dtype (a whole number, a number, `true`/`false`, an ISO date, text as it
is); one the type cannot read, an unknown column or operator, a missing value, or more than `MAX_FILTERS` (16) is a
400 naming it. `contains` is a case-insensitive literal substring on text and matches any element of a list (a
substring for a list of text, equality for a list of numbers); it is refused on numbers. The comparisons are of
the column's own type (text as text: `chrom:gt:1` is not numeric), a null cell matches `null` alone, list columns
take only `contains`, `null`, `notnull`, struct and binary only the last two. `total` is the filtered count,
`unfiltered_total` the file's, `filters` echoes what was applied. The filter is applied lazily to the file, or to
its sorted copy (the whole file's, shared by every filter), before the page is cut. On Anton's normalized genome
(4,257,537 rows, 4 threads): a filtered page 0.14 to 0.76 s, the first sorted page 2.2 s (it writes the copy), a
filtered sorted page after that 0.07 to 0.19 s, 0.54 s at offset 1,000,000. Filters write nothing, so the public
demo takes them (sort stays refused there). `POST
.../vcf-exports` {modules?, compression, combined} writes the `user_vcf_exports` asset's files through the same
`vcf_export_logic.export_sample_vcfs` (each written under a `.partial-` name, then moved) in a job of kind `vcf_export`
(`lite_mcp.vcf_export_worker`, 202; `output_path` is the folder), never in the API: the combined export of Anton's genome
held 48 GB and three minutes there (2026-12-22). The combined file is written one chromosome at a time
(`_write_by_chromosome`, one header kept; `.bgz` by a zlib BGZF writer, there being no htslib here), so memory holds one
chromosome. One export per sample (409 for a second while one is active); the job is a run of `export_vcf_job`, the one the Reflex UI starts. `GET .../input` pages
`user_vcf_normalized.parquet` with normalization's counts (`sample_qc.normalization_record`) and how many positions the
filter dropped, `.../input/filtered-out` pages them; `GET /api/reports/{user}/{sample}/{name}/download` is a report as
an attachment. Reads are the public user's alone in immutable mode; an export is refused there. Tests: `tests/test_api.py`.

**The old panels' routes** (route modules beside `app.py`, sharing `api/guards.py`: `refuse_when_immutable`,
`safe_component`). *Predictions* (`api/predictions.py`, checks in `lite_mcp.prediction_ops`, the old panel's in its
order: `build_refusal` on the parquet's record, prepared, analysis matches or a region of at most `MAX_REGION_BP`, cap
1 to 200, 409 while another prediction of the sample is active): `GET /api/predictions/models`, `POST
/api/samples/{user}/{sample}/predictions` (202, a job of kind `prediction`; `lite_mcp.predict_worker` executes
`predict_variant_effects_job` under the job's run id, waiting its turn like every heavy job (`lite_mcp.turn`), and keeps the
report as `output_path`); `ReportFile.kind` marks a prediction report. *Local model* (`api/local_model.py`): GET, PUT
and `POST .../test` on `/api/settings/local-model`, the old form's three variables through `set_env_var`; the key is
write-only (`api_key_set`), `null` keeps it, `clear_api_key` drops it; the test is bounded by `TEST_TIMEOUT_S`; on a
public demo GET says `available: false`. *Store account and publishing* (`api/registry.py`, under `/api/registry/`, apart
from the lead's `/api/store/` install routes): stores with `token_set` and the account last seen (no network); `PUT
.../stores/{key}/token` asks `whoami`, refuses a token the store rejects, keeps an unchecked one as `verified: false`,
and writes that store's slot and `token_env` only; `POST .../stores/{key}/publish` sends a registered module's spec
with the slot's token, in the request's thread (minutes for a large module: a job would put the token in `job.json`),
wording failures with `describe_contract_mismatch` / `report_registry_failure`; `POST .../stores/{key}/check` asks the store whether it would accept the module (its full check up to `CHECK_MAX_VARIANTS` rows, else its files only, `scope`, said so; a refusal to check is never a verdict) and `DELETE .../stores/{key}/token` signs out, emptying `token_env` only where it holds the same token. **Its screen** is the Module Catalog's *Publish a module* (`StorePublish.tsx`), for the store chosen in the left panel, asking once more before a publish. **The account made here, and what it has published** (`api/registry_account.py`, `StorePublished.tsx`, 2026-12-25): `POST .../stores/{key}/account` (the store keeps one account per installation id, so asking again returns the same account), `POST .../namespaces`, `GET .../published/{namespace}` and `.../{name}/versions`, `PATCH .../versions/{version}` (`withdrawn` or `notes`) and `PUT .../logo` (PNG or JPEG by its bytes). The store lists no module whose every version is withdrawn, so the published list also asks it about the names of this machine's modules, else such a module could never be brought back. Tests run the real registry server on 127.0.0.1 with throwaway folders. *Your own module* (`api/own_modules.py`,
`POST /api/modules/uploads`, a zip): extracted entry by entry under size, entry and unpacked limits (absolute, `..`, link
and device entries refused); a spec is validated now (422 with the findings, nothing kept) and compiled by
`register_custom_module` in a `module_build` job (`lite_mcp.module_build_worker`, a run of `build_module_job`, so the Ensembl provisioning and the
compile never run in the API; the API sees it after `GET /api/modules?refresh=true`); a compiled module is installed by
`catalog.install_module` (201). No answer carries a secret. A spec's name already on this machine is a 409 with `replace=false`, one another source supplies always a 400, and a built module enters the MCP's install ledger (`catalog.record_own_build`), so it can be removed. **Its screen** is the Module Catalog's *Add your own module* (`OwnModule.tsx`): the check's errors listed, warnings folded, the build followed, a taken name asked about before it is replaced; *Remove* beside each module added here. Tests: `tests/test_api_settings_and_runs.py`.

**Other species** (RM22; Anton, 2026-12-23: cow, mouse, cat, dog and horse prepared, a dog never run with human
modules, what a species lacks not shown). `just_dna_pipelines.species` is the one vocabulary (`SPECIES`: id such as
`canis_lupus_familiaris`, common and scientific name, NCBI taxon id, assemblies, `SpeciesCapabilities`:
`annotation_modules`, `prs`, `ancestry`, `restoration`, `predictions`, `liftover`, `ensembl`; only human has any). It holds eight:
the six named, and rat and zebrafish because the Reflex sample form offers them (no capability, no plan). A sample's
species stays the free text of its details; `resolve_species` maps it, label forms included (`Human (Homo sapiens)`,
`Homo sapiens (human)`, `NCBITaxon:9606`; a label whose two names disagree names nothing): `recognised`; `not_given`,
read as human (nothing saved, `N/A`, `unknown`); `other`, the form's own "Other", refused with "No analysis exists for
other species yet"; or `unrecognised`, never human, no capability, the one case told to set the species. A module
states `ModuleInfo.species` / `assembly` / `species_source`, filled at discovery by `species.module_requirement`: the
manifest's `species` (a name, or the NCBI taxon id as a whole number, as format 0.14 writes it: 9615 is dog) and `assembly` or `genome_build` (top level or `identity`; the format's `T2T-CHM13` is our `T2T-CHM13v2.0`), else `modules.yaml`
`module_metadata.<key>.species` / `.assembly`, else human on GRCh38; a manifest this app cannot validate (one a newer format wrote) is still read for those two as written (`hf_modules._manifest_as_written`), since probing alone made a dog module human; the source is the species', else the assembly's.
**`<key>` is the name discovery finds the module by**, which for a store module is its install key
(`module_store.local_key`, `{namespace}__{name}`), never its bare name; the store listing looks up the same key, in
`module_config.MODULES_CONFIG` as it is when asked (a refresh rebinds it; a name imported from the module goes stale).
**Format 0.14:** a validated manifest is read
through the format's `just_dna_format.manifest.module_species`, and `species_source` is then the format's own word:
`stated`, `pre_0_14_default` (compiled before 0.14: human; `modules.yaml`
may still state a species for such a module), `genome_build` (the species of its build) or `unknown` (no species, `""`:
it is listed under no species, fits no sample, and `modules.yaml` cannot make it one). A store card and a mapping keep
the raw-key reading (`manifest`). **The assembly is checked by one rule, `builds.module_assembly_refusal`**, in the
engine: a module on another assembly than the sample is analysed on is left out of the run with both named, and the
other modules run; `annotation_refusal` is about species only. **A run that names no modules** (`config.modules is None`, `annotate` without `-m`) leaves out each installed module that is for another species or states none, under `skipped_modules` with the reason, and runs the rest; a module named by the caller that does not fit still refuses the run (`SpeciesMismatchError`). Test: `test_other_species_samples.py::test_a_run_that_names_no_modules_leaves_out_the_ones_not_for_the_sample_and_runs_the_rest`. A human sample is always analysed on GRCh38
(a GRCh37 file is lifted at normalization, the rest are refused by `annotation.builds`), so
a GRCh38 module runs, and a module written on GRCh37 or T2T is skipped, never joined by position
on the wrong reference; a sample of another species is compared on its parquet's assembly
(`species_assemblies.analysis_build` is the one build a species is analysed on). Assemblies are compared through
`species.our_assembly`, the one mapping between the format's spelling
(`T2T-CHM13`) and ours (`T2T-CHM13v2.0`; the released format knows both). Tests:
`just-dna-pipelines/tests/test_module_species.py` (a dog module compiled at test time from `fixtures/species/canine_coat`).
**One verdict, `hf_modules.species_refusal`** (`species.annotation_refusal` over `MODULE_INFOS`), asked by the MCP's
`start_annotation` before a job exists (so by `POST /api/annotations`, a 400), by `annotation_runner.run_annotation`
(a failed outcome, no partition, no run) and by the engine (`require_modules_fit`); `builds.build_refusal` refuses a
sample of a species without modules with "No modules exist yet for …". **A VCF given by its path is the sample it
names**: the species saved for `<input>/<user>/<file>` where the path lies in a user's input folder, and for the
partition it is placed as (`samples.vcf_partitions`, `vcf_species`), is read by `catalog.requested_species_many`, the
worker's `resolve_sample` and `annotate PATH` (a path read as "none stated" annotated a saved dog with the human
modules). **Reads**: a request asks Dagster about the samples it names only, through one instance
(`samples.species_by_partition`, `member_species`; `catalog.get_sample` for one sample's routes), never through
`list_samples()`, which reads every sample. Predictions ask `builds.prediction_refusal` (the species in words about
prediction models, then the build; the Reflex panel's `selected_prediction_refusal`). Routes: `GET /api/species`;
`GET /api/samples/{user}/{sample}/species` and each listed sample's `species_id`, `species_status`, `capabilities`;
`?species=` on `GET /api/modules` and `GET /api/store/modules` (422 for an unknown one; the store page counts what it
left out in `filtered_out`). **Polygenic scores**: a sample without `prs` answers 409 on every PRS route, and so does
a cohort with no member left; **a cohort with some such members is served for the others**: `GET .../prs` lists the
member under `not_for_species` and gives it a cell `{source: "not_for_species", reason}` in every row (a score saved
for it earlier is not shown), the chart leaves it out and names it under the spec's `usermeta.not_for_species`, the
summary under `not_for_species`, and `POST .../prs` scores the others, the member's entry in the job `skipped` with
the reason (the job ends `partial`). **Comparisons**: `POST .../comparisons` answers 409 before any job when a sample
is of a species without modules or the samples are not of one species, naming each (`species.comparison_refusal`).
**The new UI follows the listing** (`ui/src/api/client.ts`: `canDo`, `speciesProblem`): a sample's Polygenic scores tab and each *New analysis* item show only where the sample's `capabilities` say so, a sample with none left gets one notice instead, `other` and `unrecognised` say why in the API's words; a cohort's *New analysis* items stay and are judged over its members (`CohortView`'s `lacking`): *Compare everyone* is off naming a member whose species has no modules, or saying the samples are not of one species, as `comparison_refusal` would; scores and modules run for the members that can, the item naming each one left out with its species, and are off when none can; the Details form offers the species of `GET /api/species` and that species' assemblies, with a note under a species that has no analysis or is not known; the Catalog has a species choice kept in the address (`/catalog/?species=ID`) that narrows both the store and this machine's modules. The browser test's step `06c-other-species` clicks it. The QC view shows no cached ancestry for a sample without `ancestry`. A species gains a capability in
`species.SPECIES` alone, never by a check elsewhere. Tests: `tests/test_api.py` ("Other species"),
`tests/test_reference_build_refusal.py`, `tests/test_api_settings_and_runs.py` (the prediction refusal).

**The sample side of another species** ([docs/OTHER_SPECIES.md](docs/OTHER_SPECIES.md), with what was measured and
on which files; the lead's subagent, 2026-12-24). just-vcf names human assemblies only and its authors do not plan
other species, so `annotation/species_assemblies.py` names the build and the chromosomes of a dog, cat, cow, horse or
mouse file (twelve assemblies: NCBI's chromosome lengths and GenBank and RefSeq accessions; held to
`species.SPECIES` by `vocabulary_gaps`). **A file of such a species is never read as GRCh38**: `normalize_vcf(...,
species=, stated_build=)` takes none of the human path for it (`_species_build`), never lifts it, and refuses a file
whose assembly cannot be named. How the assembly is known is recorded (`assembly_known_from` in the facet record, the
normalization's metadata, the annotation manifest and the run's metadata): `contig_lengths` (at least three
chromosome lengths match one assembly and none contradicts, just-vcf's own rule), else `caller_reference` (the
reference file the header names, read from the header because just-vcf's facet withholds the path: **only**
`##reference=` and the reference argument of a known caller's command line, `species_assemblies.reference_arguments`,
GATK, bcftools/samtools mpileup, freebayes, DeepVariant, DRAGEN; an annotation against `CanFam3.1_dbsnp.vcf.gz` once
named the assembly; UCSC's names, `canFam3`, `mm10`, are read as ours), else `declared`
(the sample's details; the only source for a header without lengths). Lengths that fit no assembly are refused
whatever is stated, a statement the lengths overrule is named in the recorded reason, and one or two unmatched
lengths are "too few to tell", never "fit none"; ARS-UCD1.2 and ARS-UCD2.0 share every length but the Y, so a cow's
header without one needs a statement. **An assembly is declared only when a person chose it**: the Reflex form's
species picker filled in the species' first assembly, and a CanFam3.1 dog file without lengths was read on
ROS_Cfam_1.0 "as declared" (the review, 2026-12-24). Picking a species other than human now states none
(`webui.species_choices`, which also gives the form its species and assemblies from the one vocabulary); never
default-fill an assembly for another species anywhere. **The asset reads species, assembly and sample column from the
sample's saved details and nothing from its run config** (`assets.saved_sample_statement`, the one source its
staleness test reads too): no caller passes them in the run config, and a value only the config carried made the
parquet stale after every run.
**One analysis build per species, its newest** (Anton, 2026-12-24: "let's just use latest highest qualities and
recompute coordinates to them, too much headache to support old builds"): `species_assemblies.analysis_build`, the
first of `species.SPECIES`' assemblies (dog ROS_Cfam_1.0, cat F.catus_Fca126_mat1.0, cattle ARS-UCD2.0, horse
EquCab3.0, mouse GRCm39). A file on an older build is, at normalization (`normalization._to_analysis_build`): on the
same coordinates already and relabelled (`same_sequences`: ARS-UCD1.2, whose chromosomes are ARS-UCD2.0's by
accession; the record keeps `assembly_as_file`); **lifted** where `species_liftover.SPECIES_LIFTS` lists the pair
and its inputs are in place (today the dog's CanFam3.1 to ROS_Cfam_1.0; `uv run pipelines prepare-liftover --species
dog`, UCSC's chain and NCBI's two FASTAs pinned by SHA-256, kept under `<cache>/liftover/<species id>/` in a store
of their own so the human store is untouched); else **refused** ("not supported; the analysis build for mouse is
GRCm39"), never read on the old build. just-vcf's lift matches contigs by its human canonical names, so both FASTAs
are reduced to the chromosomes and named as UCSC names them and the chain's target side is renamed
(`chromosomes_fasta`, `named_chain`); it reads REF only from a collection it can show is the facet's, so the label
we decided is written into the facet before `resolve_ref` (`species_liftover.lift`). Rows named by accession are
not lifted (refused, never an emptied sample: `MIN_LIFTED_SHARE`). A lifted sample's record carries `lifted_from`
and `liftover` (rows in, lifted, left behind by reason, the source REF check), and restoration is off for it twice
over. `builds._species_refusal` analyses a sample only on its species' analysis build. Tests:
`just-dna-pipelines/tests/test_species_liftover.py` (a synthetic pair of dog assemblies, prepared by the command's
own functions from accession-named files). A human sample, or one of no stated species, whose header names a dog's assembly
is refused (`_refuse_another_species_file`). **Chromosome names**: just-vcf reads bare `23`, `24`, `25`, `26` as
PLINK's X, Y, XY and MT, which merges a dog's, cow's or horse's chromosome 23 into its X; such a file is read again
from a copy that writes the four, and every bare number past 22 (a bare `31` never met the reference's `chr31`, so the
lift left chromosomes 27 to 38 behind, 2026-12-29), with `chr` (`contigs_to_rewrite`, `rewrite_contigs`, beside the output, removed after; a copy and not a
setting, because just-vcf's spill is keyed by the file). A `chr` just-vcf leaves on (`chr23`, `chrA1`) and a sequence
accession of the file's assembly (`NC_058368.1`) are written as the species' bare chromosome name, one batch at a
time; a file none of whose contigs is a chromosome of the species is refused by name (`_refuse_unreadable_contigs`),
never annotated at nothing. A BCF cannot be copied as text: it is BGZF, so `BCF` shows only once unpacked
(`_open_text`, `NotATextVcf`), and it is refused before anything is written. **A VCF of several samples** is refused
with their names (`MultiSampleVcfError`) unless a sample column is named, which every way of starting a run can do:
`pipelines annotate --vcf-sample`, `vcf_samples` (requested sample to column) in the MCP's `start_annotation` and
`POST /api/annotations`, `AnnotationRequest.vcf_sample`, or `vcf_sample` in the sample's details. It is **saved in
the details** (`assets.save_vcf_sample`, by `run_annotation` before the run) and read from there by the asset, so
later runs reuse it and a changed column makes the parquet stale; neither UI has a field for it yet.
`run_annotation` reports a failed step with the asset's own reason (`_failure_reason`), not Dagster's wrapper. A parquet is stale once the sample's
species differs from the one it was read as (`normalized_as_species` on the materialization,
`normalized_parquet_is_current`), so no `NORMALIZATION_VERSION` bump was needed and no human genome is prepared again.
**The verdict** (`builds._species_refusal`): a sample of a species that has modules is analysable on a parquet
normalized as that species on one of its assemblies; a module on another assembly of the species is skipped with both
named (`builds.module_assembly_refusal`; a human module is held to GRCh38 by the same function). **Human-only
steps are off in their own code path**, each with its reason in `species.steps_off` (the annotation manifest's
`steps_off`, the run's metadata, the report's run manifest and its "This is a dog genome" section): restoration
(`RestorationContext.species_refused`; the human mask is never loaded, and the "mask unavailable" rule is not used,
since it is the human rule and no other species' callset was measured against it), ancestry, polygenic scores (the
report's three sources, and the Reflex PRS set-up), the Ensembl annotation and the variant-biology badges (the new
`ensembl` capability; both Ensembl functions raise), predictions (the packaged ONNX graph fixes the species context to
human DNA; KronGenome's weights know other species, so never call the model human-only). A report about another species builds no
link to dbSNP, HGNC or Ensembl (`report_environment(human_links=False)`), asks assistants about the animal (`_ask_about_animal`:
species, reference genome, position, OMIA; rows without an rsID too), and its *How to read* says the file's unlisted
places are not filled in instead of explaining inferred genotypes. A module whose manifest this format cannot validate (a newer compiler's warning code) still renders:
`report_logic._own_display` reads its three display texts as written. **No species
but human has `annotation_modules`**: the tests turn the dog's on for themselves, so turning it on is one line once a
module exists. Tests: `just-dna-pipelines/tests/test_species_assemblies.py`, `test_other_species_samples.py` (synthetic
files from `species_fixtures.py`; nothing from a real animal's genome is in the repository), `tests/test_species_form.py`.

## MCP server (`just_dna_pipelines.lite_mcp`)

`uv run pipelines mcp` (stdio) and `uv run pipelines mcp --transport http` expose samples, modules,
trial installs, background annotation jobs, results and module validation to MCP clients, and cohorts, their
polygenic scores and charts, comparisons and a sample's quality through `cohort_ops`, the functions behind the HTTP
API's routes. The HTTP transport is stateless (`server.STATELESS_HTTP`; Anton, 2026-12-22): no session id, each
request alone; `test_the_http_mcp_serves_clients_that_hold_no_session` fails on a stateful server. `uv run
start` also serves HTTP on `JUST_DNA_MCP_PORT` (default 3006) unless `JUST_DNA_MCP_HTTP=false`.
Full reference: **[docs/MCP_SERVER.md](docs/MCP_SERVER.md)**. Rules that keep it working:

- **On the public demo no tool changes anything** (`server._refuse_on_demo`, the API's refusal for the 13 tools that
  write: install, cohorts, downloads, scoring, runs, comparisons, sample details; `uv run start --immutable` still serves
  the MCP). `test_every_changing_tool_is_checked_on_the_demo` fails when a new tool is neither read-only by its name nor
  listed as changing.
- **No tool does annotation work in-process.** `start_annotation` writes
  `data/interim/lite_mcp/jobs/<id>/job.json` and spawns `python -m just_dna_pipelines.lite_mcp.worker`
  (never a fork, never a console-script wrapper); the worker owns `job.json` from then on, and the
  server records the pid in `worker.pid` rather than rewriting it. State lives on disk so a stdio
  server restarted by the next client session can still report on an earlier job.
- **One queue for heavy jobs** (`lite_mcp.turn`; Anton, 2026-12-25). A job of a kind in `turn.HEAVY_KINDS`
  (normalize, annotation, prs, comparison, prediction, ancestry, kinship, vcf_export, module_build: each reads whole genomes or holds
  gigabytes; `download` only waits on the network and is not one) starts when fewer than `JUST_DNA_MAX_HEAVY_JOBS`
  (default 1) heavy jobs are ahead of it: those running, and those recorded earlier that still wait. Until then it stays
  `queued` and its process writes `queue_position` (1 = next) and `queued_behind` (job ids) to `job.json` whenever they
  change; the job view serves both. A cancel while it waits ends it as `canceled` without running. A heavy job runs at a lower priority
  (`turn.give_way`, nice 10), so the page and other programs go first. One at a time stays the default: three genomes
  normalized side by side took 152 s against 63 s for one (measured, 2026-12-26), since one already keeps five cores
  busy. **`uv run annotate`
  takes no turn**: the CLI runs at once, beside the queue. Four things keep it sound at scale (the review of 2026-12-25):
  - **What waits is small.** `jobs._spawn_worker` starts every worker as `python -m just_dna_pipelines.lite_mcp.turn
    <worker module> <job_dir>`; `turn` waits and only then runs the worker module in the same process (`runpy`), so the
    pid stays. `turn.py` imports the standard library and psutil only and reads records as plain JSON: never import
    Polars, pydantic, Dagster or a pipelines module there (`test_the_waiting_process_loads_none_of_the_heavy_libraries`).
    A worker that waited after its imports held about 310 MiB and 21 threads, 30 GB for a hundred queued jobs; a waiting
    job now holds 17 MiB and one thread (measured). No worker module calls `take_turn` or writes its own pid.
  - **Active jobs come from an index**, `<interim>/lite_mcp/active_jobs/<job id>` (empty files, kept by
    `turn.write_record`, which every save of a record goes through: `jobs.save_job`). The queue once read the newest
    200 records, so a running job behind 200 newer ones was not seen and a second heavy job started beside it. It now
    reads every active job and no finished one (2,000 finished records: two reads). A missing index is built once from
    the records. `jobs.list_jobs` still reads every record, for listings only.
  - **A worker is its pid and when that process started** (`JobRecord.pid_started`, psutil's `create_time`; `worker.pid`
    holds both). `turn.worker_alive` takes a pid whose process started at another time for dead, so a stale `running`
    record whose pid passed to another program is failed by `reconcile` instead of holding the queue for ever; a record
    without a start time is believed only when the process's command line names the job's folder. `cancel_job` signals
    only through `turn.may_signal`: the start time matches **and** the command line names the job. Never `terminate` a
    recorded pid directly.
  - A job recorded but never given a worker stops counting after `SPAWN_GRACE_SECONDS`.

  A new job kind is started through `_spawn_worker` and joins `HEAVY_KINDS` or says why not
  (`test_every_kind_of_job_is_either_heavy_with_a_stated_reason_or_the_download`). The queue is ours although every
  heavy job is a Dagster run: Dagster's concurrency keys would bound only what runs under one daemon. Tests:
  `tests/test_job_queue.py` (real spawned workers whose scorer waits at a gate, `tests/job_queue_worker.py`).
- **Every heavy job is a Dagster run a person can open** (Anton, 2026-12-25: "comparison must be a dagster asset"; the
  other kinds the same day). One run per sample, its id on `samples[].run_id`: annotation, `normalize` (`user_vcf_normalized`,
  `normalize_vcf_job`), `prs` (asset
  `user_prs_scores`, `score_prs_job`), `ancestry` (`user_ancestry`, `compute_ancestry_job`), `vcf_export`
  (`user_vcf_exports`, `export_vcf_job`), prediction. One run for the whole job, on the job's own `run_id`: comparison,
  `kinship` (`user_kinship_estimates`, `estimate_kinship_job`; partition `user/sampleA+sampleB` in
  `user_kinship_groups`, since a run per pair would read each genome again for every other person), `module_build`
  (`registered_custom_module`, `build_module_job`; partition the module's name in `custom_modules`). `download` is none:
  it only waits on the network. A new kind gets an asset, a job with the hook and a worker on `lite_mcp.dagster_run`
  (`execute_run`, `run_each_sample`, `end_job`), never work done in the worker's own code. Rules there:
  - The run id is set as the run starts; no run made means no id (a skipped member, a job stopped while it waited), so
    a card never links a run that does not exist.
  - What a run could not do (an id not scored, a model without an answer) is its materialization's `not_done`
    (`run_progress.SHORTFALL_KEY`; `pairs_not_assessed` for kinship), which the worker reads back as the sample's
    `error` and `partial`. The run fails only when nothing came of it.
  - Progress crosses through `run_progress.report_progress` / `listen_to_progress` (a context variable, since the job
    executes in the worker's process); without a listener, as in a run launched from the Dagster UI, it does nothing.
  - An asset launched from the Dagster UI checks what the route checks: `user_prs_scores` refuses a species without
    scores from the sample's saved details.
  - **`cancel_job` marks each live run CANCELING before it stops the worker**, then reports it canceled. The other way
    round Dagster catches the signal inside the run and ends it as failed ("interrupted unexpectedly"): every stopped
    annotation and comparison read as a failure in Dagster until 2026-12-25.
    It returns once a worker it had to kill is gone (`wait_procs` after `kill`), never while it still ends (2026-12-29).
  - **A worker that dies by itself (killed when memory runs out, a native crash) has its run ended by a server.**
    `turn.reconcile` notices the death, most often in the next job's waiting process, which holds no Dagster: it
    lists the job in `<interim>/lite_mcp/runs_to_close/<job id>` before it writes the job failed, and
    `server.close_dead_runs` reports each unfinished run failed, naming the worker's pid, the job and its log, then
    takes the job off the list. Until 2026-12-25 such a run stayed STARTED for ever. It is asked on every read of a
    job (`server.read_job`, which the API and `rerun` use too: never `jobs.reconcile` alone in a server), on
    `list_jobs` and `status`, and at the start of the API and the MCP server (`settle_dead_jobs`, for a job that died
    while neither ran). An empty list opens no Dagster, so a listing of finished jobs still costs nothing; a Dagster
    that cannot be opened is logged, leaves the job listed and hides no job.
  - **A person whose step the stop interrupted is `canceled`, not failed** (`jobs.cancel_job`): the step catches the
    signal as an exception, and the worker writes it down as that person's failure before it ends. A failure from before
    the stop stays. Test: `tests/test_job_queue.py`.
  - A dead worker whose job was being stopped (the `cancel` file is there) is `canceled`, job and run, not failed: a
    stop kills the worker before it writes the record, and another process may look in between.
  - **A run of anyone else whose process is gone is ended at the next start** (`annotation/abandoned_runs.py`: `uv run
    annotate`, the web UI's child, a job that died before the rule above). Dagster keeps a process id on a run's events;
    the run is ended only when its events name a process and none of them still runs (a process younger than the event
    is another program with the same id), so a live run is never touched and one naming no process is left alone. The
    API and the MCP server (`settle_dead_jobs`), the web UI and `pipelines cleanup-runs` all ask `end_abandoned_runs`;
    a server first asks the run table directly (`none_in_progress`), so a start with nothing in progress opens no
    Dagster. Tests: `tests/test_abandoned_runs.py` (real processes, one killed with SIGKILL beside a live one).
  - **`pipelines ancestry run` and `pipelines kinship pairs` execute the same jobs** (`dagster_run.run_for_command`, tag
    `source: cli`, no job record and no turn in the queue, like `uv run annotate`); the step hands its objects over
    through `run_progress.give_answer`, since some are stored nowhere. A folder that is no sample of this app
    (`samples.sample_id_of` is None) is computed in the command and says so: a partition for it would list a sample
    that does not exist. Pairs read with `--regions` are in the run's log only. Tests:
    `tests/test_commands_as_dagster_runs.py`.

  Tests: `tests/test_jobs_as_dagster_runs.py` (a real spawned worker per kind, run, stopped and killed, its run read
  back from Dagster; `tests/dagster_job_worker.py`); `scripts/ui_click` holds each run card to its runs' links.
- **`annotation_runner.run_annotation` is the one path for a sample's run**, shared by `uv run
  annotate` and the worker. It picks `annotate_modules_and_report_job` (no normalization) when
  `normalized_parquet_is_current` says the parquet matches the quality-filter hash in force, else
  `annotate_and_report_job`. A run holds its sample's lock (`sample_run_lock`, a file lock in the sample's output
  folder) from choosing the job to the report: two runs of one sample started together wrote one `modules/` folder and
  a report showed the other run's module (2026-12-23; `just-dna-pipelines/tests/test_sample_run_lock.py`). The lock covers `run_annotation` only (`uv run annotate`, the MCP and API workers): the Reflex Start Analysis path, the comparison worker and the prediction job do not take it yet, so a web UI run beside a CLI run of one sample is still unguarded. A run's own start time is taken inside the lock, and each module's stale `_phenotypes.parquet` / `_model.parquet` is removed before the module is processed, so a run that waited and then failed never reports the other run's report or an earlier run's predictions. Config for a job must only name assets in its selection;
  `test_the_runner_config_validates_against_the_job_it_is_for` fences that for all three jobs.
  The web UI asks the same `normalized_parquet_is_current`, both at select time
  (`_normalize_run_config_if_stale`) and on Start Analysis (`_analysis_job_name`, which picks the
  reuse job and drops `user_vcf_normalized` from the config). Tests:
  `tests/test_analysis_reuses_normalized.py`. `user_vcf_normalized` writes a per-run temp file
  (`…<run_id>.tmp.parquet`) because two runs of one sample can still overlap while the first
  normalization is in flight; a shared name made one read the other's half-written file (`must end
  with PAR1`).
- **`install_module` copies, never recompiles or symlinks,** and only replaces what its own ledger
  (`data/interim/lite_mcp/installs.json`) says it installed: a registry install under the same name
  is refused, as is a name another source already supplies (discovery would shadow it).
- **Validation reads presence from `user_vcf_normalized.parquet` and matches from the job's own
  snapshot** of `{module}_weights.parquet` (`jobs/<id>/results/<user>__<sample>/`). In a run's
  output the module's rsID is `rsid_{module}`; plain `rsid` is the VCF's ID cell, often empty.
- **Findings stay three-valued**: `not_assessed` when a check could not run, never silence.
- **A phenotype module goes through `get_results`, not `validate_module`.** The worker snapshots
  `{module}_phenotypes.parquet`, `get_results` returns its per-gene calls (`phenotype_calls`), and
  `validate_module` refuses it with the reason, because every check there is about per-variant weights.
- **When the stack is up, give the live UI URLs.** A reply that uses the MCP while `uv run start` is up
  includes the web UI and Dagster addresses, read from the launcher banner or the listening ports, never
  assumed: Reflex prints another port when 3000 is taken (a leftover `prs-ui` often holds it); Dagster
  is `http://127.0.0.1:3005` unless `DAGSTER_PORT` / `--dagster-port` moved it. `:3006/mcp` is the
  protocol endpoint, not a page.
- **Seeing the tools means the MCP Inspector**: `npx @modelcontextprotocol/inspector
  http://127.0.0.1:3006/mcp` against the running server (substitute the live port). `fastmcp dev apps`
  lists only `@app.ui()` tools (none here), and `fastmcp dev inspector` starts a second server. Quote the
  URL the Inspector prints, token included, and leave it running.

## Shared format libraries

The module schema, compiler and enricher are published libraries shared with `just-dna-marketplace` and
`just-dna-agents`. **Never vendor or fork them, and never assume a symbol is unused** because this repo
does not call it.

- `just_dna_format`: `spec` (authored models), `manifest`, `integrity`, `identity`, `vocab`
  (`RSID_PATTERN` lives here, not in `spec`), `alleles`, `derive`, `layout`, `vrs`.
- `just_dna_compiler`: import from **`just_dna_compiler.compiler`** (`validate_spec`, `compile_module`,
  `reverse_module`); the package root exports nothing. `resolution` is table-injected only.
- `just_dna_enricher`: enrichment and the DuckDB Ensembl `resolver` (`resolve_variants`,
  `EnsemblReferenceError`), inject-only, and its snapshot lanes (`download.ensure_snapshot`,
  `caches.prepare_caches`), which own the cache directories. The Ensembl cache is its `ensembl` lane.
- `just_dna_pipelines.module_compiler` is a re-export shim; import from the libs in new code. The one
  local piece is `module_compiler/resolver.py::ensure_resolver_db` (the lane's `ensure_snapshot`, then our
  DuckDB view), which
  `register_custom_module` and the pipelines `resolve_variants` wrapper use to auto-provision.
- **Filing upstream**: never edit or commit the
  [just-dna-compiler](https://github.com/dna-seq/just-dna-compiler) repo (renamed from `just-dna-format`;
  the PyPI names are unchanged), and never touch its `ROADMAP.md` or `CHANGELOG.md`. Append a
  `## Sn — <what happened>` section to its `docs/CONSUMER_SUGGESTIONS.md`, claiming the id with
  `.claude/triage-state.py --next` in that repo. Write a report (what you ran, expected, got, did
  meanwhile), not a request. That note is the whole job. Its ROADMAP's "Not format scope" section rules
  out diplotype *callers* (measurement is ours) and assigns RM7, the report-card schema, to us.

### Contract facts that bite

- **Versioning**: a new optional column is a minor. `artifact.digest` moves on every recompile across a
  version boundary; `content_signature` (authored identity) does not. Re-pin anything that caches a
  digest; keying on `content_signature` needs nothing. We cache neither. 1.0 will remove `state`.
- **Four artifact generations are live**: 0.3 on HuggingFace, 0.5 (backup at
  `data/interim/v1_port_0_5/`, gitignored), 0.7 (the rebuilt `data/interim/v1_port/`) and 0.8 (whatever the
  0.8 compiler writes, which both registries now run). Every read path must handle all four; classify by the columns and values present, never by family name or era.
- `variant_key` is the authored identity: the rsid for rsid-authored rows, a `ga4gh:VA.…` id for a
  coordinate-authored SNV, else `chrom:start:ref[:alts]`. Per-ALT VRS ids for rsid modules are in
  `resolution.csv`. `ModuleInfo.version` is a SemVer **string**.
- **`direction` and `clin_sig` are authored-optional and often empty.** The compiler never fills a blank
  cell. Read through `report_logic._effective_direction` / `_effective_clin_sig`: column first, else
  `derive.direction_from_state(state, weight)` / `derive.clin_sig_from_booleans`. Any new parquet-side
  read must do the same. Never round-trip `clin_sig` through the booleans (they cannot say
  `likely_pathogenic`). `direction == "contested"` is a finding, distinct from `unknown`; sign 0, no
  colour.
- **`locus_count > 1` marks an expansion member** (one rsid placed at N loci). Defaults to 1, so test
  `> 1`, never truthiness. `None` (pre-0.6) and `1` render nothing; do not coalesce `None` to `1`. Keep
  the pre-0.6 `ref`-spelling guard beside it; it only sees members disagreeing on `ref`. Restoration
  withholds an expansion member (it would fabricate N results); a *called* one is a real observation, so
  the report keeps it with a *Position ambiguous* caveat naming N.
- **`ARTIFACT_PARQUETS`, `LEAD_PARQUETS`**: import, never re-list. `module_config.LEAD_TABLE_CSVS` is the
  single lead-family to CSV map. `tests/test_format_0_6.py` asserts set equality with the compiler.
- **Licence sidecar**: reach it through `just_dna_format.layout` (`resolve_sidecar`,
  `sidecar_write_path`, `sidecar_candidates`), never by name. Both spellings present raises
  `SidecarCollision`. The rename stops at the file: `licensing.csv` → `sources.parquet` →
  `manifest.sources`; do not rename the latter two.
- **`manifest.weighting`** says what scale `weight` is on. Absent means unstated, never comparable. We
  never aggregate `weight` across modules; if you do, that block is the gate.
- **`StudyRow.variant_key` may be `None`** (a citation for a bin boundary). Do not coerce it; handle the
  null in any join on it.
- `studies.parquet` `confidence` renders **with its `confidence_unit` or not at all**.
  `pharm_variants.pmid` renders as *Citation* beside *Evidence level*, both or neither.
- `clin_sig_concordance.parquet` (via `ModuleInfo.concordance_url`) is joined on
  `(variant_key, genotype)`; `discordant` renders *Authorities disagree*. Nothing picks a winner;
  `unchecked` renders nothing.
- Restoration never reads a missing call as reference inside GIAB's low-mappability + segdup mask
  (`hard_regions.py`); outside it, on WGS with a call in the flank, `requires_callable` rows restore too.
  Mask unavailable → old rule: `requires_callable == True` blocks; `False` and null keep the row. Write
  `is_null() | ~col`, not `fill_null(False)`.
- Enricher exceptions: we hold no `except` around enricher passes. If you add one, order narrow-first
  (the unavailability type is a subclass).
- **Never match warning prose.** Classify a compiler finding with `Compilation.warnings_summary` /
  `carried`. `trusted` is read from the registry (`_trust_word` keeps it tri-state); `UNJOINABLE_PHRASE`
  is the registry's. `pharmgkb` publishing as `trusted: false` is correct, not a defect.
- `validate_spec().stats` keys: `variant_count`, `unique_rsids`, `gene_count`, `genes`, `categories`,
  `study_count`, `module_name`.

### Build traps

- **`compile_module(resolve_with_ensembl=False)` disables all resolution**, including an injected
  `resolution.csv`, and compiles "successfully" with `chrom=None` everywhere. Use
  `compile_module(spec, out, resolve_with_ensembl=True, ensembl_cache=None)`.
- **`load_env()` before the first `resolve_*_reference()` in a process**, or the first default cache dir
  resolves from platformdirs and returns `None`. **Then call the enricher's resolvers with
  `load_dotenv_file=False`**: its own `.env` search (`find_dotenv(usecwd=True)`) climbs past the workspace root and
  exports every key of the first `.env` it meets (a worktree read its parent checkout's whole `.env` into the test
  session, 2026-12-25). Its own internal calls still climb; that is upstream's.
- **Provision caches with `uv run pipelines prepare-caches`** (`caches.prepare_caches` after our bounded
  `load_env()`, plus the GIAB mask). With no `--lane` it takes every lane the enricher registers except
  `cli.LEFT_OUT_LANES` (`gwas_catalog`, which nothing here reads, and `gtex_eqtl`, about 900 MB, optional; format 0.14 row 17),
  naming what it left out; `--lane NAME` still takes one. Tests: `tests/test_prepare_caches_lanes.py`. The enricher's own commands are mounted whole as `pipelines enrich`
  (`enrich cache status`, `enrich cache pull --only ensembl`); run them through `pipelines`, not the bare
  `just-dna-enricher` script, so `.env` is ours.
- `pipelines enrich` imports `just_dna_enricher.cli` directly. The guarded import and its stub
  (`enricher_cli.py`, S107) are gone: they existed because dagster capped `protobuf<7` below the Atlas
  gencode, and protobuf 7 now resolves. `just_dna_lite.cli` owns the installed `pipelines` script; the library's own is
  `just-dna-pipelines` (both were `pipelines` once, and the last package installed won). A command added to
  `just_dna_pipelines.cli` is registered in the root app too. Tests: `tests/test_cli_entrypoints.py`.
- **Our own Ensembl downloader is gone** (`annotation/ensembl_download.py`, `download-ensembl`,
  `verify-ensembl`). It wrote `just-dna-seq/ensembl_variations` into the directory the enricher's lane owns;
  after the enricher pulled the split repo, that leaves a cache it reads as mixing releases and resolves
  nothing (INTEGRATION_0_8 § 1.29). `ensembl_annotations`, `ensure_resolver_db` and `ensembl-setup` all
  call `ensure_snapshot`. The split core carries `chrom, start, ref, alt, id, row_idx`, one row per ALT.
  Its column groups (enricher 0.9, RM437) are pulled by `ensembl_annotations`
  (`configs.ENSEMBL_DEFAULT_GROUPS`: `consequence`, `clinical`, `predictors`, `frequency`, all Ensembl-licensed;
  `cadd` is non-commercial and left out, `declared_use` stays `unstated`) and joined on
  `(chrom, row_idx)` after the core lookup (the group files are read directly; the catalog's view stays the core's).
  Reach a group through `logic.ensembl_group_dirs`
  (`locations.ensembl_group_dir`, which refuses a group from another release); a group not ready is left out with
  its reason in the run's metadata, never joined by path. **There is one engine, DuckDB**
  (`logic.annotate_vcf_with_duckdb`): `annotate_vcf_with_ensembl` runs it on a throwaway catalog of the cache folder.
  **A change is looked up as a change, never as text** (`annotation/ensembl_lookup.py`, 2026-12-29): each alternative
  of a record by itself (`alt` is joined with `|`), both sides cut to the change alone (shared letters at the end,
  then at the start, one kept), since Ensembl writes `ATTTTT>ATTTT` where a caller writes `AT>A`. As text, 44 % of one
  genome's insertions and deletions and every record of several alternatives came out unannotated, 11 % of its
  variants; VEP found them. The report's badges and frequencies (`variant_biology`) ask through `core_rows_of`, the
  same rule. The output has one row per sample row (issue 40): an allele the release lists several times is merged per
  column (texts distinct, sorted, joined with `;`; numbers by max; `_merge_expr`), keyed by a sample-row number so a
  VCF that repeats a site keeps both rows. A record of several alternatives has each one's text in the order of `alt`,
  joined with `|`; its number columns are null and the figures stand in `numbers_by_alternative`
  (`af_gnomad_genomes:0.21|0.003/revel:|0.4`). Tests: `just-dna-pipelines/tests/test_ensembl_groups.py`.
- `draft_gene_panel` aborts on ClinVar's malformed 9-digit PMIDs; `v1_port/clinvar_panel.py` passes
  `max_citations=0` and drafts its own filtered `studies.csv`. Its genotype fill and study rows key
  each variant the way the drafted `variants.csv` does (rsID or coordinate), read back from the draft,
  never restated: enricher 0.8.9 (RM449) moved every indel to a coordinate row, and a restated rule
  left `<<REPLACE>>` genotypes and ungrounded variants.
- **`v1-port clinvar` sets the version first (`--version`, one module), and writes ClinVar's own MONDO ids and the
  gene-validity table** (2026-12-29). The checks `enrich` records are bound to `module_spec.yaml`, so a version changed
  afterwards drops them. The ids (`variants.csv` `trait_efo_id`) are ClinVar's pairing of `CLNDN` with `CLNDISDB`, read by
  `v1_port/clinvar_conditions.py` from the release VCF the snapshot was built from (its SHA-256 or nothing; kept in
  `<cache>/clinvar_vcf`, 200 MB): the snapshot holds names only. A name with several MONDO ids gets none and is reported.
  `clinical_assertions.csv` has no column for an id. `gene_validity.csv` comes from ClinGen and GenCC over the network; a
  source that cannot be reached is a warning. Tests: `test_clinvar_conditions.py`.
- Since format 0.6 the compiler places `pharm_variants` / `haplotypes` / `heteroplasmy` from
  `resolution.csv` too (`manifest.compilation.positional_rows[_placed]`; `None` = not counted). Older
  artifacts still carry null coordinates, hence value-based routing below.
- `v1_port/runner.py` clears every sidecar candidate before `enrich` so the rebuild writes
  `licensing.csv`. `clinvar_panel.py` writes no `panel:` block; its provenance (incl. `panel_genes`) is
  in `clinvar_panel.log`.
- **`v1_port/reanchor.py` is retired** (2026-11-12). It moved Ensembl-dump insertions anchored one base
  off the caller/ClinVar convention to ClinVar's spelling (S117/S120/S121). Upstream fixed the class in 0.8
  (RM267 placement witness, RM270 left-aligned fills, RM381 per-ALT trim) and the split snapshot places
  those insertions on dbSNP's event: 20 of its 21 superhuman re-anchors are in the snapshot verbatim and
  the 21st (`rs606231279`, a padded `AC>AAA`) trims to ClinVar's `C>AA`. On 0.8 the re-anchor did harm: a
  superhuman build with it flipped two insertions into deletions and failed compile on duplicate
  `(variant, genotype)` keys; without it the build compiles with 118 resolved and 0 unresolved. An authored
  genotype in a padded frame now needs a curation respelling (`data/curation/superhuman.csv`,
  `rs606231279 AAA/AAA -> AA/AA`), since `prune_unmatchable_rows` drops a genotype the locus cannot host.

### Building and releasing modules

Runbook: [docs/MODULE_RELEASE_0_5.md](docs/MODULE_RELEASE_0_5.md); what each module is:
[docs/V1_PARITY.md](docs/V1_PARITY.md). Republishing is the maintainer's call.

```bash
uv run pipelines v1-port port --all        # six curated Gen-I ports
uv run pipelines v1-port clinvar --all     # cardio / cancer / pathogenic
uv run pipelines v1-port pharmgkb          # drug response (ClinPGx)
uv run python scripts/registry_precheck.py --namespace sandbox   # publish dry run
```

The pre-check token must own the namespace: `REGISTRY_TOKEN` owns `test-namespace*`,
`REGISTRY_TOKEN_SANDBOX` owns `sandbox` (on prod). Neither owns `just-dna-seq`.

## Annotation engine (`hf_logic.py`)

The engine reads five lead-table columns (`rsid`, `chrom`, `start`, `ref`, `genotype`) and left-joins
the rest opaquely, so every artifact column reaches the output parquet. Anything missing from a report
was lost in the report, not here.

- **Discovery attests from `manifest.artifact.files`** where a source publishes a manifest (all ten
  modules in `just-dna-seq/annotators` do), and probes only when there is none (`None`, never an empty
  set). The HF publisher never deletes, so probing can find a stale parquet and misread the module's
  kind. A partial manifest that omits the lead parquet makes the module invisible to discovery while
  `list-custom` still lists it. `logo` and `metadata` always probe.
- Discovery keeps `identity.version`, `artifact.digest` and `weighting` on `ModuleInfo`
  (`manifest_version` / `manifest_digest` / `manifest_weighting`) for `read_module_provenance`, and
  `published_at` / `identity.namespace` (`manifest_published_at` / `manifest_namespace`) for
  `module_source` (`hf` | `catalog` | `local` | `remote`), the analysis picker's source tag. A
  Catalog install is a local directory whose manifest carries the registry's `published_at`; never
  infer it from the `{namespace}__{name}` install key, since `__` is legal in a module name.
- **Everything discovery calls must be defined above `MODULE_INFOS = discover_hf_modules()`.** A
  `NameError` there is caught per source, so discovery silently returns nothing.
  `tests/test_consumer_handoff.py` probes a local directory to catch this offline.
- **Classify a lead table by schema** (`_lead_join_strategy` → `position` | `rsid` | `unsupported`).
  Keyless families raise `UnsupportedLeadTable`, which the per-module loop records and skips. Null
  coordinates downgrade to an rsid + genotype join; a VCF with no rsIDs then raises
  `UnsupportedLeadTable` (`step="vcf_has_no_rsids"`) before writing anything, because that pairing is
  unassessable, not zero.
- **`_normalize_lead_genotype` splits on `/` or `|` and never sorts** (sorting folds phased `A|G` and
  `G|A` into one key). The VCF side always sorts, so a phased authored genotype in non-sorted order can
  never match; `_unmatchable_phased_rows` logs it (`step="phased_rows_cannot_match"`).
  `report_logic._genotype_alleles` is the Python twin via `just_dna_format.alleles.split_genotype`;
  `tests/test_format_0_6.py::TestOneGenotypeSplit` holds them equal. `report_logic._genotype_join_key`
  is the opposite operation (rebuilds the authored key, so it sorts unphased). Document the three
  together.
- **The position join requires `ref` agreement** where the module states one. Without it `G>A` matched
  `GTGTCT>A` at the same locus (6 of 9 "pathogenic" findings on one sample were that).
- **One copy is one statement, however each side writes it** (`hf_logic._as_module_writes_one_copy`, 2026-12-29): on X, Y
  and MT `A` and `A/A` meet, in both joins, since callers write a man's X as `1` or `1/1` while our X rows hold two letters
  and our mitochondrial rows one. The output's `genotype` takes the module's form (the report joins on it), `GT` stays the
  file's. `./1` is no reading, and a module that writes both forms at a place is read by the file's own. Until then a man's
  `1` on X met no row, and a mitochondrial `1/1` none. The phenotype caller is still diploid only. Tests:
  `test_hf_modules.py::TestOneCopyIsOneStatement`.
- **An indel the file spells at another position is read at the module's** (`annotation/indel_spelling.py`,
  2026-12-25). Inside a repeat one deletion has several spellings (the dog's ABCB1 deletion: `14:13726593 GCTAT>G`
  left-aligned, `14:13726595 TATCT>T` two bases on), and position plus `ref` saw one of them: the carrier read as
  not listed, and on a whole-genome file was then inferred as reference. `compare_events` is the one definition,
  for this engine and the phenotype caller (which adds its own letters-only tolerance, see "Compound phenotypes"): both spellings applied to the reference the two `ref` strings give, no
  FASTA; `same` only when the results are equal whatever the bases neither names, `different` on a contradiction,
  `unproven` otherwise (the same letters some bases on are not proof: one T removed at 100 and at 108 are two
  changes unless everything between is T). `find_respellings` collects only the sample's indel records within
  `INDEL_WINDOW_BP` (10) of a module indel site (an equi-join on the windows, never the sample), and
  `window_verdict` reads exactly one record shown to be the event; two candidates (`not_unique`) or one only
  possible (`not_shown`) are refused and logged. A respelled record is added at the module's position in the
  module's spelling (`with_respellings`; `file_start`, `file_ref`, `file_alt`, `file_genotype` keep the file's
  own, and the columns exist only in an output that has such a row), so the join, the `ref` agreement and the
  sort below are untouched; the report row says "As the file writes it". **No site whose event was seen is
  restored** (`restored_rows(seen_elsewhere=Respellings.sites)`): read, refused, or only among the records the
  quality filter dropped (found when the run passes its dropped calls). `site_coverage(respellings=)` counts a
  respelled genotype the module has no row for as `other_genotype`, a refusal as `nearby_indel_unresolved`, and a
  dropped record as `quality_filtered` only when it is shown to be the event (`set_aside`); a dropped record that
  is only possibly the event is a refusal too (`dropped_not_shown`), since "read here, but not clearly enough"
  would say it is this change. SNV sites are never looked for elsewhere. The output's schema therefore varies
  (the `file_*` columns): a comparison joins people on the view models, not the frames, and
  `scripts/regression_snapshot.py` reports the columns as added. **Open:** (1) a pair that is the same change but
  whose `ref` strings leave a base between them unknown stays `unproven` and is refused, never read (29% of the
  truly identical pairs in the independent review's fuzz, 2026-12-25; a one-base deletion written at both ends of
  a long run of one letter is the usual case); only a reference FASTA settles it, and none is read here. (2) A
  module that lists one deletion under two spellings gets a row at each for one record, so the change counts
  twice in that module's section. (3) `site_genotypes` (a comparison's outer join) and the phenotype caller still
  infer reference where only a dropped record is the event. Tests:
  `just-dna-pipelines/tests/test_indel_respelling.py` (the proof held against thousands of seeded pairs applied to
  a made-up reference), `tests/test_regression_snapshot.py`.
- **One absence written twice is read once** (`hf_logic._covered_reference_rows`, 2026-12-29): a file that writes
  `G>T 0/0` and `GA>G 0/0` as two records meets a module that reads the place both as `G>T` and as `GA>TA,T`; the
  narrower reference row goes when the wider one's alternates hold its own. Two records where a change **is** called are
  never joined (which copy carries which needs phase): the module's narrow row then speaks for its one change alone.
  Tests: `test_hf_modules.py::TestOneAbsenceWrittenTwice`.
- **Contigs go through `just_dna_format.vrs.normalize_chrom`**, mapped over distinct contigs as one
  vectorized replace. A `^chr` strip turns `chrM` into `M` and silently drops all mtDNA.
- **The rsid join explodes semicolon-separated VCF IDs** (`_vcf_rsid_join_keys` → `_rsid_join_key`,
  dropped after the join). It requires `ref` agreement too, where the module states one: an rsID and a genotype say
  which letters, not which event, so a deletion row and an SNV under one rsID can spell the same genotype (the compiler
  team's note on format 0.14, 2026-12-24). `TestPositionJoinRequiresRefAgreement` holds both joins.
- **A local module URL is a bare path, never `file://`** (`hf_modules._build_url`): `file://C:/…` parses
  `C:` as a host. Ask `local_module_path` / `is_local_module_url`, never `startswith("/")`. Tests:
  `just-dna-pipelines/tests/test_local_module_urls.py`.
- **Return matched rows, not the parquet height** (the position join keeps unmatched rows on purpose).
  `annotate_vcf_with_module_weights` returns `(path, num_matched, restoration_stats)`.
- **Sort immediately before `sink_parquet`.** The streaming left join emits a non-deterministic
  multiset; the sort is a barrier that fixes it without `collect()`. Never remove it or turn it into a
  `collect()`. Its keys must reach each lead family's row identity, or ties stay unordered: pharmgkb's
  rows for one call differing only by `drug` came out in a new order every run until `drug`,
  `phenotype_category` and `annotation_id` (the format's `PharmVariantRow` key) joined them. A new lead
  family on this path needs its key columns added there. `restoration._with_flanking_distance` sorts its `join_asof` inputs for the same reason.
  After touching the engine, report or restoration, run `scripts/regression_snapshot.py`
  (`snapshot --user USER --samples NAME` / `compare`; baseline in `data/interim/regression_baseline/`). Its four gate
  modules are found by their store install key (`just_dna_seq__coronary` for `coronary`); a snapshot that ran nothing
  is an error record, `snapshot` exits 1 on any and `compare` never calls two of them identical (on 2026-12-23 it
  printed IDENTICAL over eight runs that had found no module). Tests: `tests/test_regression_snapshot.py`.
- `AnnotationManifest` records `output_dir`, per-module `lead_table`, `skipped_modules` and
  `failed_modules`. Never derive the output dir from `modules[0]`.

### Compound phenotypes (`phenotype_caller.py`)

A module with `haplotypes` plus a combiner (`diplotypes`, or `allele_function` + `activity_phenotype`)
is a phenotype module (`hf_modules.module_kind`). `annotate_vcf_with_all_modules` dispatches it to
`phenotype_caller.call_phenotype_module` before the weights path, writing `{module}_phenotypes.parquet`
and counting calls apart from variants (`manifest.phenotype_calls`). A weights-led module that also carries
haplotypes and a combiner (`hf_modules.has_pair_combiner`; Longevity Map 2.0.0 reads APOE as its ε pair)
runs the weights path **and** the caller: kind stays `variant`, `phenotypes_path` is set, the report shows
its pairs in *Combined results*, and a failed pair call is recorded as `failed["<module> (haplotype
pairs)"]`, never as the module's (RM8). A pair may carry several result rows, one per trait: where no
single label decides, the call is made when every consistent pair gives the same rows, headed
`<gene> <a>/<b>`, and the report shows each row's text (`report_logic.called_conclusions`), the row naming no
trait first. Its rule tables are read too (`phenotype_rules` asks `has_pair_combiner`; without it the positions
table said "reference in every version"), its pairs anchor at `module-<name>-pairs` beside the per-position
section's `module-<name>`, and the provenance table names it once. Tests:
`tests/test_longevitymap_v2_routing.py`. Both combiners are read; phase
comes from `GT` `|` plus an equal non-null `PS` (already in the normalized parquet when the VCF has it,
so do not add it to normalization); an indel site also matches its event respelled within 10 bp (the same trimmed letters, or, for a shift inside a repeat, two spellings that turn the reference into the same sequence, proven from their own `ref` strings: `indel_spelling.same_event`, the proof the per-position engine uses alone; CYP2C9 *25 has eight placements. The letters clause, `letters_suffice`, is the caller's only: it keeps a module spelled one base off its anchor matching, ABO's rs8176719, and also takes one T removed 8 bases from another for the same change, an open fault), and a
non-unique window is `no_call`, never restored. Diploid only. **A haplotype may carry "either letter" at a position** (CPIC marks CYP2C19 *2 with `R`, A or G, at rs3758581, SLCO1B1 *45 with `Y` at rs4149056). The format refuses an ambiguity letter, so a module writes it as **two lines for one haplotype and position**, and the loader folds them into the caller's own spelling, `[AG]` (`phenotype_caller.either_allele`, `either_letters`, `_with_alternative`), only where every line at the site has the same one-base `ref` (an `A>G` and a deletion `AT>A` on one anchor are two events). That copy may show any of the letters, the position never names the haplotype, a deleted copy beside it is still compared through `_fits_letter`, and `_markers_seen` counts such a haplotype among a letter's carriers. A bare IUPAC letter in a table is **not** read as either (`D` is how some sources spell a deletion); a position a haplotype does not list at all is still the reference letter (`_allele_at`), which is how a dropped `R` refuses a *2 carrier who is G/G there (found 2026-12-24). **Format 0.14 states the same fact in a table of its own, `haplotype_open_positions.parquet`** (RM669; `ModuleInfo.haplotype_open_positions_url`, `ModuleTable.HAPLOTYPE_OPEN_POSITIONS`): one row per haplotype and position, `allowed` the plain letters that fit (`A,G`), and a module that takes it drops the lines from `haplotypes`, so a loader that skips the table reads the reference letter there again (RM694). `load_phenotype_definition` writes each row into the same `[AG]` spelling (`_apply_open_positions`), so the two forms are one behaviour: placed by the row's coordinate, else by the gene's site with its rsID. A position no `haplotypes` line of the gene names is left out: it tells no haplotype apart, and made a site it forced every other haplotype to the reference letter there (a *1/*2 carrier read `no_match`). A row naming no gene goes to the one gene with a haplotype of that name, and is left out where several have one (CYP2C19 and CYP2C9 both have `*2`; `_open_rows_by_gene`). A haplotype stating one position both ways is read once when the letters agree and raises `OpenPositionConflict` when they differ (one required letter beside a choice too, the compiler's `haplotype_position_defining_and_open`), which the engine records as the module's failure. **A row that may be about a position the gene reads and could not be applied withholds the gene** (`GeneDefinition.definition_unread`, `PhenotypeCall.definition_unread`, a column of the calls parquet; `not_assessable`, no pair, label or drug row, the reason shown): a row without coordinates whose rsID no position of the gene carries (the 0.14.0 compiler writes one when `resolution.csv` does not place the rsID, `positional_rows_unjoinable`) or several positions carry (`by_rsid` keeps every key of an rsID), a row whose `ref` differs from the position's, and a row at a position the gene reads as another event (the site's `ref` is longer than one letter: an indel on the anchor). **A `haplotypes` line without `ref`** (the compiler's `haplotype_site_without_ref`; its own `cpic_gene_pairs` and `cyp2c9_warfarin_grch37` examples, issue 61) takes the reference letter another line of the same position states; where no line states it the position is kept out of the definition, never given a guessed letter, and the gene is withheld the same way (`TestAHaplotypeLineWithoutAReferenceLetter`, the two examples vendored and compiled at test time). Such a gene has its own line in At a glance, *Not decided: the module's own definition could not be applied* (`phenotype_unapplied`), never under *Not decided from your file*, and its AI prompt says the fault is the module's. Logged alone, the haplotype read as the reference letter there. A row for a haplotype `haplotypes` does not define, and one for a haplotype that itself states another event there (an indel, a symbolic allele), are logged (`open_position_not_read`) and change nothing. In the positions table an either-letter position never marks its version and reads *either letter in \*2 (A or G)* (`phenotype_members`' `either`, both forms), never "reference in every version". The compiler lists the table among `LEAD_PARQUETS`, so it is last in `LEAD_TABLES`; a directory holding it alone is skipped as unsupported with that reason. Tests: `test_phenotype_caller.py::TestOpenPositionsTable` (a synthetic CYP2C19 spec compiled at test time), `TestOpenPositionRows`, `TestAnOpenRowThatCannotBePlaced`, `TestAnOpenPositionNoLineNames` and `TestAnOpenRowNamingNoGene`. A `<DEL:n>` allele is read from coverage only when its span is longer than the restoration flank: a shorter stretch without calls is ordinary, so it settles nothing and the pair stays unconfirmed (statin 0.3.0's one-base CYP2C9 *6 was read as deleted on both copies, 2026-12-23). **A no_call site is a wildcard except where the module marks it
`requires_callable`** (issue 48): `call_gene` then tries every genotype the gene's alleles allow there, and when the
answers differ the gene is `not_assessable` with no pair, label or drug row, naming the site in `undecided_sites` (a new
parquet column; the report says the file has no reading there). CYP2C19 with rs3758581 unread fitted *1/*2 and three
clopidogrel rows only because the panel lists five pairs (just-dna-curation's model reviewer, 2026-12-20). A withheld call lists each change read directly with its copies (`markers_seen`), naming a version only for a change no other version carries (issue 49: a shared G at rs3758581 named *1 while *17/*2 also fitted). A called *1/*1 drug pair (the star-allele reference version on both copies; `tested_change_found` false) leads with "No tested change found in <gene>", the panel's limit and the guideline's term after it (drug_response 0.1.0 *1/*1; a trait pair such as APOE e3/e3 keeps its label). Every medicine result, called or open, names the gene versions the module knows (`versions_limit`, `report_logic.versions_known`; in a comparison above everyone's table, since each person's block is folded; on the Overview in *Worth confirming* and *At a glance*, `medicine_limit.html.j2` from `action_steps.medicine_test_limits`): a version outside the list is unseen and reads as a listed one (CYP2C19 *8/*17 as *1/*17, GeT-RM people, 2026-12-28); the engine cannot detect it, since the module lists no place for it. A pair row's authored registers (just-dna-format 0.10, `conclusion_lay` and `conclusion_concise`) are carried by the caller: the lay text is what the reader sees (`_reader_text`), the detailed conclusion moves to More details (`detailed_conclusions`), and the concise text is At a glance's line (statin's CYP2C9 drugless pairs, the model reviewer, 2026-12-20). Tests:
`tests/test_phenotype_caller.py`. A called result with several clinical contexts says the sentences every
conclusion opens or ends with once (`factor_conclusions`), drops a panel line that only restates "gene pair: label"
(`_restates_label`), lists each pair once however many drug rows repeat it, and words CPIC's context codes with the
code on hover only (`clinical_context_words`); an empty possible-results fold is not shown (drug_response 0.1.0,
the model reviewer, 2026-12-20). **An undecided gene says what every fitting pair has in common** (`shared_by_every_pair`, from the module's
`allele_function.function_status` alone: "Every pair of versions that fits has at least one copy of TPMT that does not
work."), never where a usual pair fits or a function is uncertain or unstated; each paragraph of a possible result names
its medicine (`name_medicines`). **Only positions that tell a gene's versions apart count as assumed** (`telling_sites`:
some version has another letter there; TPMT's usual version is spelled out at 44 places, three tell versions apart;
the module seat, 2026-12-28). Tests: `tests/test_phenotype_report.py`. **A result resting partly on assumed positions is marked wherever it is named** (`report_logic.positions_assumed`:
"partly inferred: 4 of 7 positions assumed", in At a glance, the comparison's gene row and the result's own heading;
only a wholly assumed one goes to the *Inferred* row), its closing note counts the positions left open with the assumed
ones, and an unread position says the gate that withheld it (`SiteEvidence.unread_reason`, `_unread_reasons`, the keys
of `COVERAGE_REASONS`; a run from before 2026-12-25 says it did not record why). A called result is headed by the
module's concise line with the panel's term after it (`plain_result`) where every confirmed pair has the same line. A
comparison with gene types alone shows no "0 modules" count and no maps (the module seat's review of drug_response
0.1.3, 2026-12-25). **Several fitting pairs with one label** (issue 60): where they
disagree on the direction, the clinical significance or a medicine's response or strength (`_pairs_contradict`, only
what both state), the gene is `ambiguous` and each pair is shown apart; where only their texts differ it stays called
and `report_logic.conclusion_parts` puts each text under its own pair (`own_for`, `fits`). A called result takes its
drug rows from confirmed pairs only. Contract and pilots (ABO, FUT2, APOE,
HFE): [docs/PHENOTYPE_CALLS.md](docs/PHENOTYPE_CALLS.md). Hom-ref sites reuse
`restoration.restorable_sites`. `validate_modules` drops a module name discovery does not know without
an error, so a script that imports discovery before `load_env()` silently runs none of the locally
registered modules — load `.env` first.

### Prediction models from a module (`model_caller.py`, RM24)

A module may carry a published statistical model (eye colour from a few positions): format 0.12's `model_terms.parquet`
(one row per position per outcome: `model`, `phenotype`, the locus, `effect_allele`, `coefficient`; one intercept per
outcome as `covariate == "constant"`, the only covariate the format allows) and scored rows of `meta.parquet`
(`members == "model_terms[model=X]"`, `link`, `phenotype`, and `versus` naming the reference class, empty on that
class's own row). **The link is on the meta rows, never on the terms.** `hf_modules.has_prediction_model` asks for both
tables; a module led by `model_terms` is kind `model` (`module_kind`), and `annotate_vcf_with_all_modules` dispatches it
to `model_caller.call_model_module` before the weights path, writing `{module}_model.parquet` (one row per outcome)
and counting models apart (`manifest.model_predictions`, `total_models_predicted`). `model_terms` comes after every variant family in
`LEAD_TABLES`, so a module that also has variant rows is weights-led: it runs the weights path **and** the model
caller, `model_path` is set, and a failed model is `failed["<module> (prediction model)"]`, never the module's. A
phenotype-led module with a model gets its pairs and its model the same way (`hf_logic._evaluate_side_model`, the one
path for a model beside another lead table), and `model_terms` without the `meta` table beside another lead table is
`skipped["<module> (prediction model)"]` with the reason, never dropped without a word.

- **Two links**, the format's `VALID_LINKS`. `multinomial_logit`: one softmax; each non-reference outcome's linear
  predictor is its constant plus coefficient times dosage, the reference outcome's is 0, and every term is needed.
  `identity`: the sum is the score, with no constant and no outcome; `weight_coverage_floor` (empty means 1.0) is the
  share of absolute weight that must be read, and `score_references.parquet` (mean, sd, quantiles per ancestry or
  cohort) says where a score lies.
- **Dosage is the count of `effect_allele` among the sample's two letters**, read through the diplotype caller's own
  `gather_site_evidence` (position with agreeing `ref`, rsID, an indel respelled nearby, then restoration). A restored
  site is `[ref, ref]`, so it counts 2 where the counted letter is the reference one. **A site neither called nor
  restorable makes the model `not_assessed` and names it, never a zero.**
- **A record found by rsID is rewritten into the site's spelling, like one found in the indel window**
  (`phenotype_caller._translate`, for the diplotype caller too): rs8176719 is `9:133257520 G>GC` in one reference cache
  and `9:133257521 T>TC` in a caller's file, and unrewritten its `TC` counted as 0 copies of `GC`, shown "called". An
  ALT that is another event but spells one of the site's letters (`AT>A` under the rsID of an `A>G` site) is written
  `ref>alt`, never as that letter.
- **Only a reading the term can hold is counted** (`model_caller._reading_problem`): one letter where two are expected,
  or a letter that is neither the term's `ref` nor one of its `alts`, makes the model `not_assessed` with the reason,
  never a count. An `effect_allele` outside `{ref, *alts}` is refused before the file is read (`_unreadable_terms`), as
  are two terms counting one letter at one position for one outcome, two constants for one outcome, and meta rows of
  one model that disagree on `link`, `sex` or `weight_coverage_floor` (`_rows_disagree`; nothing is taken from the
  first row alone).
- **Status**: `called` (every position read), `inferred` (some restored), `partial` (an identity score the module's
  floor allows with positions unread: they add nothing to it, the section says which, and the score is **not** set
  against `score_references`, whose means are of whole scores), `not_assessed` with
  `reason`: an unread site, a model scoped to one sex (`meta.sex`) on a sample whose sex is unrecorded or other, a term
  the module did not place, a term on X, Y or MT (the format does not say how one copy is counted), a model bound to a
  PGS Catalog score by `pgs.parquet` (scored as a polygenic score, not here), an identity model whose weights are all
  zero with a site unread (no share of weight to speak of).
- **An outcome is named only when it alone is largest and reaches the module's calling threshold.** `most_likely` marks
  no row where outcomes are level on the largest probability (the section: "No outcome is more likely than the
  others"). The threshold is the line `Calling threshold: 0.7` (or `70%`) in the README's `## How accurate is it`
  section (`report_logic.model_calling_threshold`, the interim source like the accuracy text; the line itself is not
  printed): under it the section shows every probability, says the model gives no result, names no outcome
  (`data-most-likely` absent, `most_likely` null in the run manifest) and says no "leaning"; at or over it the outcome
  is named and the threshold said. Without a threshold, under one half is still "a leaning, not an answer".
- **Report**: `report_logic.build_model_report_data` and `model_section.html.j2`, a section per module after
  *Combined results*: the most likely outcome and each probability (`probability_text`: never "0%" or "100%"; under
  one half it says "a leaning, not an answer"), that it is a statistical prediction from N positions, how each was
  read, limits last. The published accuracy is the module README's `## How accurate is it` section, the interim
  source until the format has a field; without it the section says the module does not state it. Each shown model is
  in the run manifest's `predictions`, and `check-report` holds the page to it (`_check_predictions`: one finding per
  prediction, `failed` for a fault on the page with or without a manifest, `not_assessed` for a consistent page with
  no manifest, never both; the named outcome against ties, the threshold and the manifest).
- **The MCP and the API**: the worker snapshots `{module}_model.parquet` with the other outputs (`catalog.RESULT_KINDS`),
  `get_results` returns `model_status` and `model_predictions` (`model_caller.prediction_summaries`; a model-only
  module is `annotated`, not `no_output`), and a sample's `annotated_modules` counts a module by any of its outputs
  (`catalog.annotated_module_names`), so a model-only or pairs-only module is listed.
- Not built: the comparison report, *At a glance* and the web UI's own views do not show predictions;
  `validate_module` refuses a model module with the reason.

Tests: `just-dna-pipelines/tests/test_model_caller.py`, on two synthetic specs compiled at test time
(`tests/fixtures/models/`, invented coefficients, hand-worked softmax); `test_model_caller_review.py`, one case per
defect an independent review found (2026-12-23), plus the mixed path (variant rows and a model in one module);
`test_lite_mcp.py` for the snapshot, `get_results` and the listing.

### Reference-genotype restoration (`restoration.py`)

A variant-only VCF has no record where the sample is hom-ref, so an authored hom-ref row (e.g.
lactose `G/G`) could never match. Restoration infers those rows, scoped to the module's authored
hom-ref sites, marking them `genotype_evidence = restored_hom_ref` (vs `called`). Design follows
`just_prs.reference_allele`, but gated far more strictly because each row becomes a sentence about a
person. **No on/off flag**: `RestorationContext.enabled` measures the callset. Gates, all required:

- **Variant-only**, per `infer_genotype_input_mode` run on the **normalized parquet** (our
  `pass_filters` already drops `RefCall`; a gVCF's variant rows still carry `<*>`, just-vcf's spelling of
  `<NON_REF>`, and read as all-sites).
- **The file does not say an absent position is a no-call**: just-vcf's facet, kept beside the parquet as
  `restoration.VCF_FACET_NAME` and read by `restoration.absence_refusal`. `absence_means == "blocks"` (a
  gVCF: just-vcf moves its reference blocks out of the calls, so the parquet no longer shows them) turns
  restoration off, as does a parquet without the record; `weak_reference`, `reference` and `unknown`
  leave it to the gates below.
- **Not lifted**: a sample lifted from GRCh37 (`lifted_from` in the facet record) is refused whatever its
  `absence_means` says. just-vcf marks a lifted facet `unknown`, which alone would allow restoration, but a row
  the chain could not carry is absent from the lifted file without being a reference call.
- **The build is named**: a human file whose facet record has no `assembly_label` (no contig lengths, no
  reference line; normalized before version 10) was read as GRCh38 without proof, so restoration is off for it
  (`BUILD_UNKNOWN_REFUSAL`, `restoration.build_unknown`; GitHub issue 54: a GRCh37 file read so showed APOE
  e4/e4 as e3/e3). A `blocks` facet keeps its own reason. The report's count of places not read says why
  (`report_logic.say_build_unknown`), a comparison's column head prints the refusal, and `gnomad_mixture` is at
  version 2 for it. Since normalization version 10 such a file's build is told from its rows or the file is
  refused (GitHub issue 57, "The build is decided in normalization"), so a true GRCh38 file with no build in its
  header has its inferred results again, and only a record from before meets this gate; a report made
  from one opens on a warning saying that (`opening_summary["build_unknown"]`, the template's
  `build_unknown_warning`, in a comparison per person above its At a glance table). Tests: `just-dna-pipelines/tests/test_vcf_normalization.py`,
  `test_other_species_samples.py` (`test_a_report_on_a_file_naming_no_build_says_why_nothing_was_inferred`).
- **Whole-genome**, per `detect_callset_scope`: `MIN_WGS_SITES` (1M) and `MIN_WGS_BREADTH` (0.75, share
  of span within one flank of a call; WGS measures ~0.95, a clustered callset ~0.21). Do not replace
  breadth with a gap percentile; clustered calls fool it.
- The site was **not emitted** by the caller, **counting records the quality filter dropped**: a rejected `0/1`
  is not evidence of `0/0` (GitHub issue 39). `user_vcf_normalized` writes their `(chrom, start)` to
  `restoration.FILTERED_OUT_SITES_NAME` beside the parquet (always, empty when nothing was dropped); the engine
  passes it to `build_restoration_context`, and a normalized parquet without it turns restoration **off**, with
  the reason logged. Only passing calls count as coverage for the flank and the scope. The dropped records themselves are kept too, with the caller's numbers, as `restoration.FILTERED_OUT_CALLS_NAME` (normalization version 6; Anton, 2026-12-24: the caller's confidence must be shown), and a module's `{module}_unread_sites.parquet` carries them as `dropped_ref`, `dropped_alt`, `dropped_qual`, `dropped_filter`, `dropped_GT`, `dropped_GQ`, `dropped_DP`, `dropped_AD` on each `quality_filtered` position (the surest record where there were several, null elsewhere), so a page can say what was set aside; they are never read as a call. A gene-pair module carries the same on each unread site of `{module}_phenotypes.parquet` (`sites[].dropped`, filtered to the gene's positions before it is collected): on a real file a withheld CYP2C19 names its set-aside *2 reading, one copy, quality 12.4, 8 of 33 reads. `RefCall` records are
  dropped records too, so a low-confidence reference call is never upgraded to a restored one. Tests:
  `just-dna-pipelines/tests/test_filtered_out_sites.py`.
- A called variant within `restoration_max_flank_bp` (default 10 kb), recorded on `restored_flank_bp`.
  Not a callability proof, so restored rows render with an `inferred` badge. Never merge the two
  categories.
- Not an expansion member (`locus_count > 1`, plus the pre-0.6 `ref` guard). Not `requires_callable`.
- Not an indel site whose event the file writes under another spelling within 10 bp (`indel_spelling`, see
  "Annotation engine"): that record is the observation, whether it was read, refused or dropped by the filter.
- Not a pathogenic assertion (`PATHOGENIC_TIERS` on the effective `clin_sig`, else the legacy `pathogenic`
  boolean): ClinVar never calls the reference genotype pathogenic, so such a hom-ref row is a misspelled indel.
  Cancer 2.0.2, cardio 2.0.2 and pathogenic 2.0.0 carry 150, 65 and 403 of them (one locus, one `ref`, so
  neither guard above sees them), and restored they showed nearly every reader a pathogenic variant.
- Not about a large change (`without_large_changes`, issue 63): a row whose `alts` hold a symbol (`<DEL:926>`) or a
  breakend, since a file of small variants lists none of these either way; its position reads `large_change` in the
  coverage, whatever `requires_callable` says. A one-letter change at the same place is unaffected.
- `hom_ref_rows` returns `None` for a lead table without `ref`/coordinates (exclusion by schema).
- **Not a genotyping-chip export** (`restoration.chip_refusal`, from the facet record's `input_kind`, else just-vcf's
  callset type `array`): the file lists what the chip tested, reference genotypes included, so a position it does
  not list was not tested. `RestorationContext.chip_refused` turns restoration off whatever the other gates say
  (tested with every one forced open and the lift removed from the record), and coverage then says `not_on_chip`,
  never `restoration_off`. See "Genotyping-chip files".

The restored frame is built from `vcf_lf.limit(0)` + `hstack`, so it inherits the schema. Restored
counts (`total_variants_restored`) stay apart from annotated counts. Tests: `tests/test_restoration.py`.

**Do not implement `requires_callable`/`callable_from`/`quality_from`/`min_quality` as bare column
lookups.** `user_vcf_normalized` flattens INFO and FORMAT into one namespace (`AF`, `DP`, `MQ`, `AD`
collide). Prerequisites: keep the namespaces distinct and accept `INFO/DP` / `FORMAT/DP` (RM53); QUAL
inverts on reference records (RM57); for gVCF use `MIN_DP` with interval containment. Read
`just-dna-format/docs/PROPOSAL_0_6.md` (RM53–RM67) before touching this seam.

## Report (`report_logic.py` + `longevity_report.html.j2`)

- **Join `annotations.parquet` by the finest key present** (`_annotations_keying`): `genotype`
  (0.6+, via `_genotype_key_expr`), else dedup on `variant_key` (0.5), else `rsid` (0.3). Joining a
  poly-effect module on `rsid` alone multiplied rows up to ×2.85. `tests/test_module_roundtrip.py` checks
  `_genotype_key_expr` reproduces every key the compiler wrote.
- **Render if present, never a fixed field list.** `_AUTHORED_AXES` flows into the view model, each with
  an `{% if %}` row. `test_a_populated_0_5_axis_reaches_the_html` guards it. `stat_significance`
  `unknown` (the vocabulary's "not stated") renders nothing (`_axis_text`).
- **The meta-table (format 0.8, `meta.parquet` + `meta_resolved.parquet`, via `ModuleInfo.meta_url` /
  `meta_resolved_url`).** `apply_meta_combinations` shows a `replaces` row's finding when **every**
  member matches the sample (member count from `parse_members(members)`, never from `matches`, which
  lists only what matched) and drops the member rows it names from the table; the combined result
  names them in its fold. `_join_meta_resolved` adds `meta_tier`, `meta_age_of_action(_confidence)`,
  `meta_tradeoff` (true or null) on the `(variant_key, genotype)` key. The report knows neither the
  sample's sex nor a drug, so it reads the `(sex=null, drug=null)` rows only. Only `variants` members
  are read: a combination naming a diplotype, a `pharm_variants` row or an allele is skipped
  (`meta_combination_not_assessed`) and its members show as a 0.7 reader shows them. No published
  module carries `meta.csv` yet (prod checked 2026-11-12). Tests: `tests/test_meta_table.py` on the
  vendored upstream `pleiotropy_tradeoff` spec.
- Routing dispatches on the manifest's `lead_table` (default `"weights"`). `pharm_variants` gets a
  drug-keyed section ranked by ClinPGx evidence.
- **Modules not read in this run** renders `skipped` (about the module, retry won't help) and `failed`
  (about this run, usually actionable) separately via `build_module_exclusions`, with the engine's reason
  verbatim. Otherwise a silent skip reads as "nothing found".
- **Modules in this report** renders `version` / `digest` / `source_url` / `weighting` from
  `read_module_provenance`. Beside them, **Checks not run** (`report_logic.skipped_checks`: the manifest's
  `verification.checks[].skipped`, read from the module's folder; the curator, 2026-12-23): `no_reference` reads "not
  run: there was no reference to compare against", `nothing_to_check` "does not apply", the manifest's detail on
  hover; shown where a module's limits are, never beside a result. All tri-state: `None` renders *Not stated*. Version falls back to the spec
  (`module_config.spec_version`). The digest is the module's claim; **whether the files match it is
  `hf_modules.check_module_files`** (RM7), run per module by the engine and kept on
  `ModuleOutputMapping.files_match` / `files_check`: `verify_manifest` with
  `require_marketplace=True` for a Catalog install (`module_source == "catalog"`), `False` for a local
  compile (`True` would reject every one). Tri-state: a module read in place from HuggingFace or another
  remote source, or one with no readable manifest, is *Files not checked*, never "fine". A mismatch is
  desk #92's default: a warning at the top of the module's section (`files_mismatch.html.j2`, included
  in all four section kinds) and in the table, results still shown; leaving the module out instead is
  `skipped[...]; continue` beside the check in `annotate_vcf_with_all_modules`. **The README is outside the digest**, by the format's design (`manifest.readme` is hashed on its own, so correcting a caveat is a patch): the report reads section intros, the heritability table and trait descriptions from it, so two renders of one digest can differ (2026-12-24: one digest, identical tables, two READMEs). `hf_modules.module_readme_hash` gives the publisher's `readme.sha256` and whether the file read matches it, and the run manifest records both per module (`readme_sha256`, `readme_matches`; None is not checked). **Download a module again before every render**, whatever its digest says. **Results and texts of two builds are never mixed silently**: a page takes its texts, studies and descriptions from the module as installed when it is drawn, so `build_module_provenance` compares that build with the one that read the results (`builds_differ`: digest, else version) and a difference is said at the top of the module's section (`texts_moved.html.j2`, by person in a comparison) and in the manifest (`texts_differ`, `texts_version`, `texts_digest`; a comparison's `texts_moved`). In the app a comparison annotates such people again first (`compare_update`); the note is for `allow_mismatch`, `compare-report` on other folders and a page drawn again later. Tests:
  `just-dna-pipelines/tests/test_module_files_check.py`.
- **Each variant section says how many of the module's positions this run read, and why not the rest**
  (`coverage_note.html.j2`, RM14 item 6; the sentence stays visible, never inside the *How to read this section*
  fold, where a curator took 23 variants for unaccounted, 2026-12-23). The engine counts distinct `(chrom, start)` with
  `restoration.site_coverage` and keeps it on `ModuleOutputMapping.coverage`; each position not read falls
  to the first of `COVERAGE_REASONS` (an entry whose genotype is empty or half-empty, `./.` or `./1`: `no_reading`, by the one rule `no_complete_genotype_expr`, which also keeps it out of the uncovered calls and of a comparison's cells; a call with another genotype, an indel nearby that may be this one, a quality-filtered call, restoration off,
  no authored hom-ref row, an expansion member, the mask or `requires_callable`, no call within the flank),
  else `unexplained`; `report_logic.COVERAGE_REASON_TEXT` words them. A module without coordinates has
  none. On Anton's genome Big Five 3.0.0 reads 1,519 of 1,569 (2, 8, 30, 10, 0 unexplained). Tests:
  `just-dna-pipelines/tests/test_site_coverage.py`.
- **A multi-section report opens on *At a glance*** (`build_opening_summary`, RM14 item 1): first read rows listed as (likely) pathogenic, named ClinVar's only where the row's `clinvar` flag is set (`in_clinvar`; from format 0.13 `clin_sig` and the `pathogenic`/`benign` flags mirror any source's call, RM640/641, issue 50; a row's *Clinical significance* detail is headed *ClinVar* on the same rule) (conditions from the row's `phenotype`, with an inheritance label read from those names, `inheritance_of` / `inheritance_label`: "Carrier: recessive condition, one copy", its meaning on hover, and "inheritance not stated by ClinVar" where the names say neither; never both branches with "a genetic counsellor can tell which applies": Anton, 2026-12-22, D7; two different read one-copy findings for a recessive condition in one gene, across every section, are relabelled on the row and in At a glance by `apply_two_variant_genes`: "one copy of each" naming the other, or, where the caller phased both in one phase set, "one on each copy" or "Carrier: two variants on the same copy" (issue 55; one variant in two modules counts once; tests `test_two_variants_in_one_recessive_gene_are_not_two_carrier_results`)), rows in a module's `tier:S` with a risk or protective direction (the conclusion's first sentence),
  drugs with a read 1A/1B result, called phenotype results (a call none of whose positions the file lists is shown too, saying all its positions are absent from the file and read as the usual letters: Anton, 2026-12-22, D6, "it is full-genome sequencing and the stuff is known"; from 2026-12-19 it was hidden as "function unknown" on the model reviewer's statin review. Every ambiguous or unread gene is listed as *Not decided from your file*, so the summary never falls back to "no drug with a prescribing guideline" over it), then each section's read and inferred counts. **Inferred results are shown too, apart and
  marked** (Anton, 2026-12-23: "Why do we exclude inferred results? We should just have to mark them so users know not
  to rely on it much"): under *Inferred from positions your file does not list*, each with the inferred badge, an
  inferred top-tier row with a direction (`inferred_strong`), a combined result none of whose positions the file lists
  (`inferred_calls`, never under *Combined results*, and counted in the section table's Inferred column) and a
  guideline-level drug with inferred results only (`inferred_drugs`); a comparison gives them its last row. One
  variant in several modules is named once. Sections order clinical (a row with `clin_sig`), then directional,
  then trait (`medical_sections_first`). Tests: `tests/test_report_logic.py`.
- **Results that call for a step come first, under one line of warning** (`annotation/action_steps.py`,
  `confirm_first_section.html.j2`; Anton, 2026-12-26, D16): *Worth confirming with a doctor*, at the top of a single
  report and of a comparison, where people with the same result and advice share a line. **Each medicine says what happens
  in the body and what the guideline tells the prescriber**, in the module's own sentences (`medicine_advice` cuts them out
  of the pair's conclusion; `advice_in_a_word` puts "Another medicine", "Usual dose at first, then less" before them only
  where the guideline's phrases say so, else nothing; no advice reads "No dose advice in the module"). Anton, 2026-12-28, of
  a red box over medicines with no effect: "It should be a smaller warning ... I do not know if I have to take more or
  less". `phenotype_rules`' `medicines` joins each text to its medicine and situation, and only a text the run itself holds
  is used. Listed only by the module's word: a read genotype with `actionability: actionable` (the step is
  `conclusion_concise`), or a called gene pair's medicine row with a strong or moderate `recommendation_strength` **and**
  `direction: risk`. The strength alone listed people with a normal result, whose strong advice is the ordinary dose; an
  empty direction is never guessed. An undecided gene is listed apart where the file shows a change that is a risk on two
  copies and that no neutral version carries (`phenotype_caller.open_medicines`). Results resting only on unlisted
  positions stay out, and no list means no section, never "nothing to act on". The warning is never folded, and
  `check-report` ("steps") fails a list without it or one that differs from the manifest's `confirm_first`, on a
  comparison too. A position's step is `conclusion_concise`, which the compiler writes to `annotations.parquet` alone
  (`_ANNOTATION_FIELDS` carries it), and a comparison of one module, which has no Overview, shows the list all the same
  (2026-12-29: it was on no such page, and the step read "Show this result to a doctor"). Tests:
  `tests/test_action_steps.py`, `test_compare_report.py`.
- **What a ClinVar finding's conditions are comes from `annotation/condition_facts.py`**, one entry per condition: its
  own mode of inheritance (GenCC by gene and disease, CC0) and how common it is (Orphanet, CC BY 4.0, or a paper: credit its `source`, and show
  `meaning` and `counted` with the figure). Never from the gene alone, never a section's average; unknown stays None. The opened row and At a glance
  list them through `condition_groups` (one copy can be enough, two needed, not stated; each with the label it gives a person with one copy, and the row's *Higher risk* names only the condition it is about, `specific_finding`: the rest of ClinVar's terms, *Direction* and the inheritance sentence are left to the grouped list, and a comparison's opened head carries no label of its own), the figure opening to the disease it
  was counted for; a finding with a condition one copy can cause is never a carrier result (`one_copy_can_cause`). The
  table is rebuilt by `scripts/build_condition_facts.py`. Tests: `tests/test_condition_facts.py`.
- **The Condition column beside the odds** (`annotation/section_facts.py`; Anton, 2026-12-28: the heading naming a table's
  condition scrolls away): how common the row's own section is, at what age, women against men, from `section_facts.tsv`
  (just-dna-curation's `scout/leads/how-common-age-sex.tsv`, copied whole: refresh it there; a section of several
  conditions gets no line, since one condition's figure read as every row's). Who was counted, what the
  figure counts and the paper are in the opened row, once per position in a comparison. A section without a figure
  says "No estimate in this report", a table with no figure at all keeps the README's line above it and shows no column, and a module's
  figure never stands on another section's row. Tests: `tests/test_section_facts.py`.
- **An empty ClinVar panel says what it looked for** (`clinvar_panel_positions`: distinct positions its lead
  table lists as (likely) pathogenic through the effective `clin_sig`; 0 for other modules, read only for an
  empty section), at how many of its positions the file gives a clear result (`site_coverage`'s `called`: passing
  calls of any genotype, never inferred ones; not said for a run before it was counted) and what a variant-only
  file cannot see, instead of "No annotated variants were found"; never "reassuring" (just-dna-curation's model
  reviewer, 2026-12-18). It ranks with the clinical sections (`medical_sections_first`). Tests:
  `tests/test_report_logic.py`, `tests/test_site_coverage.py`.
- **A ClinVar finding shows ClinVar's review stars** from the module's `clinical_assertions.parquet`
  (`ModuleInfo.clinical_assertions_url`; the ClinVar builder runs `enrich_clinical_assertions` after `enrich`
  and clears the old table first, since the pass merges). `_join_clinical_assertions` joins on
  `(chrom, start, ref)` and an allele of the sample's genotype, never `variant_key` (published ClinVar modules
  key rows by rsID, the table by coordinate id); `_best_assertion` keeps the best-reviewed record making the
  row's own effective `clin_sig`, never another call's. No table, no stars. Tests: `tests/test_report_logic.py`.
- **A module section orders rows by the module's `tier:` flag** (S, A, B, C, then none; `_tier_rank`, within one
  module only), then the larger authored effect (`_effect_magnitude`: |log| of a ratio, else |value|; order only, never
  shown), weight and evidence level breaking ties (Anton, 2026-12-21: "sort by tier -> effect size"); the tier is its own
  column after Gene, coloured S to D, and the higher-risk list is a line of chips, eight shown and the rest folded; shows each
  genotype's `phenotype` as a Result column, and, when its annotations state two or more `category` values,
  one table per category (`group_by_category`, rows with none last as *Other*), each opened once by its plain-language text before key, table or empty state (`describe_groups`: the README's "What each trait is" (or "What each section is") entry `- **Label:** prose`, the category matched exactly, then with an expansion such as "(IBS)" set aside; ambiguous shows nothing; else a `##`/`###` section named after it; the interim source agreed with the model reviewer, 2026-12-19, until the format has a field; a module whose rows name one `category` shows that section's title and text the same way, `only_section`), with an index of them when
  there are three or more; each table's anchor is `module-<name>-<the title as a slug>` (`anchor_slug`), never a number by
  position, so one link reaches the same trait in every person's report. A directional module without weights shows no lower-/higher-risk count boxes (Anton, 2026-12-21:
  which side a row lands on follows the allele each study named, and linked positions count twice), never
  *Positive / Negative*, and says the rows are not added up; its higher-risk chips stay. Under them **What stands out**
  names the three largest effects read from the file (`standout_rows`: ratio bars only, so inferred and unsized rows
  never appear, a beta's units being per trait; positions of one trait within `STANDOUT_NEAR_BP` share one place, said as "may be the same finding"; a tier C or D one says its evidence is weak; a figure for one-copy carriers says so), linking a higher-risk one to its row; the table keeps tier, then effect. The copies column counts the study's effect
  allele (`_effect_copies`, "1 of 2 (G)"), never "same" / "different", and the genotype cell bolds that allele
  (`_genotype_marks`). Two equal letters on X outside the ends it shares with Y may be a man's one copy (`x_pair`): the report
  does not know the sex, so every count of copies says both, and no effect is doubled there: words and bar show the figure per copy and say so (`_one_or_two_copies`). The "why not in your report" box speaks plain words (`COVERAGE_REASON_TEXT`: no "call",
  "genotype", "position", "quality filter", "map"). Tests: `tests/test_report_logic.py`.
- **Every variant table shows its heritability, visible with rows closed** (a cell's figure is its first number, a range only where it starts there, and "at least" or "at most" only beside that figure, `heritability_bar`; "62 % (…, where at least one had it)" once read "at least 62 %", 2026-12-28) (issue 44; the maintainer, 2026-12-20:
  "users see 5x higher odds but do not know if it is 1% or 70% heritable"). `report_logic.readme_heritability` reads
  the README's `## How heritable is it` table (just-dna-curation's contract, 77b87300: `| Report section | Genes
  overall (twin or family studies) | Common DNA spots | What it means |`, the first cell a row `category`), and
  `heritability_for` matches each group's category the way trait descriptions are matched (exact, then expansion set
  aside; two matches read as not found); a one-table module takes a README's only row, and Longevity Map's pathway
  tables share one label. A section with no row keeps the label, "Heritability: this module gives no estimate for this
  section", never a neighbour's figure or a zero; a README cell "not yet found" is shown as "no estimate quoted here" (the module seat's reviewer, 2026-12-24: often one is published and curation has not read it yet; on 2026-12-23 it was "no estimate published for
  genes overall" (or "for common DNA spots", `heritability_words`; the curator, 2026-12-23: "genes overall not yet
  found" read as "no genes were found")). One sentence per section (`heritability_note`) says it describes a population, not the reader,
  and is not what the panel explains. The run manifest lists each table's label under `heritability`. Tests:
  `tests/test_report_logic.py`.
- **Above a table, how common its condition is** (`readme_commonness`, `commonness_for`; Anton, 2026-12-24: an odds figure
  beside nothing says little): the README's `## How common is it` table (`| Report section | How common | Population |
  Source |`), matched as heritability is (`readme_row_for`). A module without that table shows no label (`None`); a
  section it gives no figure for says so. Never derived from case counts, and never multiplied by a row's odds: many of
  these conditions are common, where that sum is wrong. The manifests list it under `commonness`. A comparison's bar names its
  unit in each person's cell (`effect_bar(c, true)`), whose column scrolls away from the one naming it.
- **One copy for a recessive condition is a carrier result, never *Higher risk*** (Anton, 2026-12-28, D19;
  `annotation/gene_inheritance.py`). `finding_inheritance` reads ClinVar's condition names together with how the gene's
  diseases are inherited (`gene_inheritance.tsv`, GenCC, CC0, moderate or better;
  `uv run python scripts/build_gene_inheritance.py` renews it): names alone called a TTN variant a carrier result although
  the same list holds a dominant heart disease. Whatever the two do not settle stays red. Such a row has `carrier`, a
  violet mark *Carrier: matters for children*, its own count in a person's column head and its own filter, and
  `_reader_sign` 0, so no risk count, list or heat map holds it. Two such variants in one gene are higher risk again,
  unless the file places both on one copy. A ClinVar panel's composed line ("A|B|C | genotype: ...") is shown as a list.
  Tests: `tests/test_report_logic.py` (`..._is_a_carrier_result_and_no_higher_risk`).
- **The medicine card names each situation** (`action_steps._SITUATIONS`): the fold says which other reasons have the same
  advice, and a context marked `no_recommendation` is said ("the guideline gives no advice"), never folded in as the same.
- **Notes on a number live on its hover, not under every cell** (Anton, 2026-12-28): a bar's unit and "inferred, so a weaker
  reading", a study dot's scale and "did not specify how the effect changes"; the table's one help line is said once per
  section. *In this tab* is a plain wrapping row under the tab bar; over 12 topics it keeps the main headings.
- **A common change listed only as a susceptibility is no higher risk** (the lead, 2026-12-28, of IL10 rs1800896 in red
  beside disease findings): `report_logic.apply_common_susceptibilities` gives it the neutral mark *Linked to
  susceptibility*, outside the red count, only when every condition name says "susceptibility" **and** each changed letter
  the person carries is at `COMMON_SUSCEPTIBILITY` (5 %) or more in gnomAD's genomes, matched by exact change in the local
  Ensembl `frequency` group (`variant_biology.allele_frequencies`), and ClinVar's call has fewer than two review stars
  (`_review_stars`). Never by the names alone: ClinVar words 892 BRCA1 and
  1,003 BRCA2 variants the same way. No figure on this machine: it stays red. Tests: `tests/test_variant_biology.py`.
- **Higher-risk rows are red and first, and reachable from the summary** (issue 46; the maintainer, 2026-12-20, of
  Livia's thrombophilia report: "highlight stuff with red which are high risk and we should give them first").
  `report_logic.apply_risk_order` marks a read row of a directional module higher risk by the summary card's own rule
  (`_variant_sign` < 0), so every counted row is marked; it sorts higher-risk, then lower-risk, then the rest, each by
  `priority` (high first), stably, after read before inferred; inferred rows are never marked. Nor is a row whose effect cell says the study's version cannot be matched to the reader's (`unmatched_to_reader`, `_reader_sign`: strand unconfirmed, or a size with no allele to count), which also leaves the section's counts and chips: an unknown was shown as a yes (the module seat's review of Bones, joints and pain, 2026-12-23). The one exception is a site read with one copy of each of two mirror letters (A/T or C/G) where the study's allele is one of them (`_strand_settled`): that is one copy whichever strand the study used, so the effect is drawn once and the row keeps its direction, badge and count, no letter is bolded, and the details say "One copy of the version studied, whichever strand was used" (the model reviewer, 2026-12-23: 10 and 11 of Bones' 31 flagged rows); two copies of one letter stay unresolved. A row that names no allele takes it from its studies (Brain ageing's rs11688767). The dose of an insertion or deletion names its length, "per copy of the shorter version", never the letter both versions begin with (`_length_word`). A comparison explains the evidence letters once, in a fold above its tables (`tier_legend`). Each marked row gets an
  anchor (`risk_anchor`, `tabindex=-1`), a red tint and a *Higher risk* badge; the section lists them under its summary
  card (whose count links there), a multi-section report lists all of them at the top (a comparison does not: 581 chips tied to no person on the seven-person page, Anton, 2026-12-22; its sections' own tables mark them per person), and `revealRow` opens a row past
  the preview or in a fold and focuses it. Tests: `tests/test_report_logic.py` (the reveal runs in node).
- **A report of several sections is tabbed** (Anton, 2026-12-20: "a tabbed report instead of a long html one, where
  the first page is stats and the list of what was run and the others are a tab per module"). `<main>` carries
  `data-tabbed` when `multi_section`; each section says its tab, `data-tab="overview"` (contents, higher-risk list, At a
  glance, how to read, modules not read, technical details) or `data-tab-label` (each module, Combined results,
  Polygenic scores). `setupReportTabs` builds the bar and only hides sections, so every id still resolves; the bar wraps and never scrolls sideways (Anton, 2026-12-22: "the tabs must not horizonscroll, they can wrap however"), its tabs somewhat larger, logos included, from 601 px up (Anton, 2026-12-25; a phone keeps the small ones), and it sticks to the top only on a window at least 1000 by 700 px and only while it takes at most a quarter of its height (`tall`, set by `measureBar`): wrapped and sticky it took 610 px of a phone's 844 and 180 of a 900 px window ("super narrow by height sections", 2026-12-22); the page is `min(2000px, 100% - 32px)` wide, not 1,180 px ("so much space wasted!"); a link, a
  hash or `revealRow` opens the tab holding its target. Without the script the page reads as one. A single-section
  report is never tabbed. Tests: `tests/test_report_logic.py` (the tabs run in node).
- **Each module's icon heads its section and its tab** (Anton, 2026-12-25): `annotation/module_icons.py` turns the
  module's Fomantic icon name into an inline SVG path from `annotation/icons/fomantic_solid.json.gz` (built by
  `scripts/build_icon_paths.py`), so the file needs no font or network.
  **A module's own `logo.png` comes first** (just-dna-curation draws one for each module, 2026-12-25), scaled down and
  embedded (`module_logo`); the drawn icon stands in where there is none. The icon is the manifest's, else modules.yaml's
  under the module's install key, else the shipped modules.yaml's (`_shipped_metadata`: installing a module writes an
  entry of its own into the working copy, without an icon, which hides the shipped one), else a plain grey helix, never
  the format's database cylinder. The app's module lists take the same choice (`chosen_icon`) and the manifest's title.
  Tests: `tests/test_module_icons.py`.
- **A comparison says whose results it is reading** (`report_progress`, unit `people`, from `build_comparison`): in the
  job's step and printed by `compare-report`; seven people take minutes (the model reviewer, 2026-12-28). The bars'
  key stacks under 600 px and folds why some rows have no bar. Tests: `tests/test_api.py`, `tests/test_report_logic.py`.
- **A report for several people** (RM20; Anton, 2026-12-20): `uv run pipelines compare-report SAMPLE_DIR... -l NAME
  ...` (`annotation/compare_report.py`). `report_logic.build_report_context` gives each sample's view model (the one its
  single report renders, so no field is dropped); `merge_module` joins a module's rows on `variant_key` (else rsID) and
  `compare_positions` makes one row per position (Anton, 2026-12-21: "column groups by anton and livia"): Gene, Tier,
  Phenotype and Evidence once, a column group per person (genotype, finding, effect), the gene cell saying how they compare
  (`compare_kind`: different and all read, one inferred, read for some only, same; ordered by `COMPARE_ORDER`), the
  expanded row each person's details side by side (`compare_table`, `variant_detail_table`); a position goes under the
  inferred fold only when every person's row there is inferred; one risk anchor per position (each person's report
  numbered its own from 1); Evidence names whose ancestry the studies include, once when it is everyone's; the merged rows' effect bars are rescaled on one scale, so equal lengths mean
  equal effects across people. A position read for some people only names why each other person has no row there, from
  their run's `{module}_unread_sites.parquet` (`restoration.site_coverage(..., reasons_path=)`, written by the engine beside
  each output; the web UI's output list skips it); a run from before it says "not recorded why". **A place the
  module tests in two ways gives each person their own result in both rows** (`result_elsewhere`; the long-haired cats,
  2026-12-29: a file writing G>T fits the row over `G`, one writing GA>T the row over `GA`, both printed T/T, and each row
  said the other cat had no result): the cell reads *Tested differently* and its link, which names the person (the grid's cells do not), opens their own row on their conclusion. Letters written
  over other reference letters are never the same genotype (`SiteGenotype.other_ref`); a longer record is shortened to the
  asked letters where its extra letters are unchanged, never lengthened. An unfilled table says its rows are loading. A position no
  person has a row at stands under its trait's table in a fold, *Positions no one's file gave a result for (N)*
  (`unread_for_everyone`, from the module's lead table through `report_logic.module_places`): gene, rsID, tier, phenotype and
  each person's reason; the heading and the trait index count it apart. At most `UNREAD_LISTED` (300) are listed, strongest
  tier first; the manifest's `unread_by_everyone` keeps each module's count and the listed ones. A position some person's
  run does not record as unread is not claimed there. **Its Overview opens on the comparison** (`comparison_overview`; Anton, 2026-12-22: "it should mention which samples
  went to report and how do they compare"): who is compared (sample file, inferred ancestry), then per section its
  positions counted by how they compare and each person's read + inferred counts side by side; since 2026-12-23 that table is
  gone (it was folded as *The numbers, section by section* until 2026-12-24) under a **heat map** (Anton: "an advanced heatmap ... instead of hard to
  read table"; `section_heat`, `pairwise_differences`, `table.heatmap`): modules down, people across, each cell the
  higher-risk results among those read from that person's file, red by their share, grey for a module that marks no
  risk, and for three or more people a second map, people by people, of the share of positions read from both files
  where they differ (inferred genotypes never counted); At a glance follows as one data table (`glance_findings.py`, `glance_table.html.j2`; Anton, 2026-12-27: "disgraceful lists and cards ... why not just using dataframes", "horizontal scrolling with many people"): a row per finding, a column per person of one width whatever their number (14.5rem, 10rem on a phone; never narrowed to fit everyone, the table scrolls sideways: Anton, 2026-12-27), red only where the copies can be enough for a condition; the header is a copy in a strip of its own, since inside the part that scrolls sideways it could not stick to the window (`setupGlanceTable`); a click on a name sorts by that person (`sortGlance`). Every table wider than the page has a bar that is always drawn, a shaded cut edge and *Back* / *More people* (`sidewaysCue`), whose steps are never smooth, since the bar would stop them; a table of at most `TABLE_PREVIEW_ROWS` positions keeps the ones inferred for everyone in place, greyed, instead of folded; *In this tab* is a button, so tables have the page's width; no per-person per-section table. Each
  person's summary, coverage, uncovered calls and At a glance show in turn (`people`, `opening_summaries`); sections of one tab label share one tab (`setupReportTabs`), so each person's Drug Response section sits under one Drug Response tab. Each person's At a glance, What stands out (`standout_rows` keeps the copies apart from the words, `copies`) and gene pairs in Combined results name that person, never "your file" or "you carry"; their gene-pair and Drug Response ids carry the person's slot, and their At a glance links follow (`_person_renames`). A module
  whose version or digest still differs once the samples were brought up to date (`settle_versions`, see "Cohorts";
  `--allow-mismatch` skips that) is said in its section, never refused. A module only some samples ran is named as not compared; Longevity Map's pathway tables are joined like any
  module, one group per pathway (`longevity_as_module`). It reads
  each sample's latest run. Written to `<user>/comparisons/` with a manifest. **Its hidden rows are written once,
  compressed** (`annotation/deferred_rows.py`, Anton's desk question on the 367 MB seven-person page, 2026-12-22): each
  detail row's contents and each table's rows past its preview go into a gzip block per table (`<tbodyId>Deferred`,
  base64 in a `<script>`), an index (`deferredIndex`) names the table of every id that left the page, and the script
  decodes a table's block when one of its rows is opened, *Open all* or a search is used, or a link points into it
  (`withTableLoaded`; a table without a block runs as before). 367 MB became 29 MB, Anton and Livia's 113 MB 12 MB (opened
  in 0.8 s instead of 7.2 s in headless Chromium). `restore_rows` puts the page back byte for byte: check-report and tests
  read comparisons through it. **A page about animals speaks of animals**: a template or a
  comparison text takes its "person", "people", "everyone" and "doctor" from `report_logic.subject_words` (`subj` in the
  templates), never written out, and `sample_facts` names the assembly the facet record says a file was lifted to. Tests: `tests/test_compare_report.py`. **A comparison's table is a grid on screens over 600 px** (Anton, 2026-12-22: "datagrids with details in the cells";
  Tabulator 6.7.1, MIT, first in his list of 2026-12-23; `annotation/grid_library.py` writes
  `templates/vendor/tabulator-6.7.1/` into two empty elements of a comparison's `<head>` after `strip_indentation`, and
  `without_grid_library` empties them for check-report and tests; a single report gets none). The template still renders
  the table (`compare_table`), which stays the one source: `defer_rows` sends every row of a `compare-table` to its
  block, and `showCompareGrid` reads the rows from it: the shared cells as columns (Details and Gene frozen), each
  person's genotype, finding and effect cells as one column headed by their name with their read and higher-risk counts
  (a click sorts by that person: higher risk, read, inferred, no module entry, not read; `data-rank`, `data-effect`),
  search, *Differences only*, *Higher risk only*, *Protective only*. **A table longer than `TABLE_PREVIEW_ROWS` opens on
  the rows that matter most, under headings** (`markImportantRows`; Anton, 2026-12-23: "focus on something important
  but also ability to show everything", "separate best protective and best risk positions"): rows read from a file
  for someone, the 12 strongest higher-risk ones, the 12 strongest protective ones (`data-side`), the table's best
  evidence tier, and for a table with no direction its largest effects; *Show all N positions* is one click, a search
  or a filter reads every row. The rule uses only what every module's rows carry, never a per-module list. No box a window
  high: the grid is as tall as its rows, its header sticks under the tab bar and a sideways bar sticks to the window's
  foot (`.grid-xscroll`). A grid is drawn when its table nears the window (a hidden tab draws nothing); a link to a row
  (`revealRow` → `withTableLoaded`) opens its tab, draws it and shows every row. On a phone, or without the library,
  the rows go into the table and read as cards, as before. **A row opens on what the module says once per genotype**
  (`compare_report.detail_groups`: people sharing a genotype and its text are one block headed by their names, a
  shared effect sentence naming them all; people with no module entry or no reading are grouped by that), then the
  position's studies once (`studies_table`, `pos.studies_cell`), never per person; Evidence links its first three
  papers to PubMed. A click on one person's cell opens the row on that person: their block comes first and is
  marked (`data-slots`, `group-focus`; Anton, 2026-12-23: a click on one person's result "still got generic info").
  The per-person summary blocks above the table are folded (`details.people-fold`). **A comparison's
  scores are one row per score, a column per person** (`compare_report.compare_scores`; Anton, 2026-12-22: "21 unnamed
  rows"): a module's own scores (`pgs_compare`, `module_pgs_scores.html.j2`) and the section of scores computed per
  sample (`prs_compare`, `prs_section.html.j2`; before 2026-12-23 a comparison showed the first person's section alone,
  as "Your percentile"), each cell naming the reference group that person was placed among. **A drug-response module every person ran is
  one table** (`compare_report.merge_drug_response`, `pgx_compare`; Anton, 2026-12-23: "why in a cohort report I see
  Anton Kulaga only"): every person's rows of every drug go through `merge_module` under a `merge_key` of drug,
  position, kind of effect and evidence level, so one position ClinPGx annotates twice for a drug stays two rows; the
  *Medicine* column (`compare_table`'s `phenotype_head`) names the drug with the kind of effect and the evidence in
  words under it, and each person's finding is the conclusion's first sentence. One only some people ran keeps its
  per-person sections. **Combined results open on everyone's gene
  pairs side by side** (`compare_report.compare_gene_pairs`, `combined_compare`, `phenotype_section.html.j2`): per
  module a row for each gene with each person's result (or *Not decided* and why), then a row for each medicine and
  clinical setting with each person's response; the setting stays in the row (CPIC scopes clopidogrel per setting), a
  person whose gene is not called has no response, the module's short line
  (`DrugRow.concise`) stands where it states no response, and a setting no one has either for is left out; medicines are listed by name, and a result for
  several names them all in its one line (`report_logic.medicines_line`; drug_response 0.2.0, 2026-12-27). A table read as a phone's cards
  becomes a grid when the window widens past 600 px (`takeCards`), and cards again when it
  narrows (`cardsAgain`); open rows, the search and the reader's row (`noteReadingRow`) are kept. Each
  person's own blocks follow under *Each person's result in full*, linked from their cell. **ClinPGx's evidence level is never a bare code** (`report_logic.pgx_evidence_label`,
  `PGX_EVIDENCE_WORDS`, the `pgx_evidence` filter; his "wtf is 1A?"): "Guideline-backed (ClinPGx level 1A)", its
  meaning on hover and in the details, in single reports too. **Above a module's score table stand the PRS tab's
  distribution charts, one per trait** (`annotation/score_chart.py`; Anton, 2026-12-23: "proper prs charts like in old
  ui"): just-prs's `plot_trait_scores` over each person's scored rows (the view row's `scored`), grouped by curated
  concept, else mapped trait, else reported trait, drawn to SVG with vl-convert (a runtime dependency since 69639f2: as a development one it broke every install
  without dev, 2026-12-23; still imported as optional, so its absence costs the charts only) and embedded as
  an `<img>` data address, so the report needs no chart library and two charts' ids never meet. Only assessed rows are
  drawn; a trait with no reference curve, or a machine without just-prs's cached distributions, gets no chart and
  keeps its table. The reference percentiles' labels sit at the plot's top edge (`_percentile_labels_on_top`), each person's label in a pixel row of its own under them, over a white edge and after everyone's lines (`people_labels_in_rows`, for the app's chart too: just-prs steps the labels down in density units, which drew seven people's axis to -0.6), and a phone gets a picture of its own, 330 px wide with the legend below and smaller type (`phone_spec`, a `<picture>` source for windows up to 600 px; the wide picture shrank to a stamp), each person's name above their number. About 3 s a picture. The section of scores computed per sample has no chart yet. The axis starts at zero (`none_below_zero`): just-prs shifts dots at random and some fell under it.
  A link in one person's block opens the row on that person with their column in view (`linkPerson`,
  `openRowOnPerson`; `scripts/report_links_land.py` clicks a sample of them). `--pgs ID` (repeatable) scores PGS
  Catalog ids for everyone. A paper with no PubMed id is linked and counted by its DOI.
- **A score a run asks for (`--pgs`) stands in the section of the module about its trait** (Anton, 2026-12-25: "Why the
  fuck PRSs are done separately from modules in a separate tab"): `report_logic.place_requested_scores` gives it to the
  module whose lead table has the most positions on a PGS Catalog trait id of the score (the module's own table, so
  everyone in a comparison agrees), marked `requested`, with the module's distribution charts in a comparison. The
  *Polygenic scores* tab keeps what no module covers and the web UI's checkpoint. A section with scores links to them
  under its heading. `plain_module_title` keeps "Your genes and ..." out of tabs and headings.
- **Several scores for one trait open with one line per person across them** (`report_logic.score_summaries`, the
  `score_summary_views` macro; Anton, 2026-12-25, who read the first of five intelligence charts as the answer): lowest
  and highest percentile and a dot per score, before the charts, in the page's order of people, never ranked, no middle
  figure; the block says whether any score is rated High, that the rest are weak evidence about one person, and that
  agreement is no certainty (cognitive_intelligence 3.0.2's review, 2026-12-25). A trait name that promises more than its
  test is said plainly (`module_prs.plain_trait`: "fluid intelligence score" is a reasoning test). Only
  scores with a curated direction are read together, "less of it" scores apart; the unchecked ones are counted and named so.
  `compare-report` refuses a sample folder without `modules/manifest.json`. A study dot's axis is its own table's (one per
  category), and a hover text names no data field (`without_field_names`). Tests: `tests/test_compare_report.py`,
  `tests/test_report_logic.py`.
- **One person's report draws the same distribution charts** (`report_logic.draw_score_charts`, the line marked "You";
  Anton, 2026-12-25: "i need proper distribution charts"), over the score table; only assessed scores are drawn. A chart
  of one score carries no score number on its line. **just-prs's "Moderate" is worded by its reason** (`_MODERATE_TEXT`):
  it is also what a well-found score with no AUROC on record gets, which the page calls *Not rated*.
- **Under 600 px every variant row is a card** (a report and a comparison alike, CSS only): gene and tier, then the genotype,
  the finding, the effect and the evidence, each cell naming itself from its `data-label` since the header is hidden; in a
  comparison each person's cells follow their name, the shared Evidence last, and the opened details stack each label over
  its text. Tests match these cells with their `data-label`. Every other table (summary panels, the comparison's overview, score, members and trait tables) is a card per row too: `labelPhoneTables` copies the lowest header cell over each column (merged cells counted) into its cells' `data-label`, labels floated beside the value, a cell spanning the row keeps none, and rows a deferred block adds are labelled when it loads; the table toolbar wraps, its search on a line of its own (Anton, 2026-12-22: "html reports must have a way to be read on phone"); the rule per screen size is [docs/REPORT_LAYOUT.md](docs/REPORT_LAYOUT.md). Test: `test_on_a_phone_every_other_table_names_each_cell_after_its_column`.
- **The "Ages and risks" tab** (`annotation/age_risk.py`, `ages_section.html.j2`; Anton, 2026-12-28, of the paper's figure:
  "so readers will see it is from real ui"), in a comparison and a single report of several sections: per condition, the
  ages it is first recorded at (`condition_ages.tsv`, written by `scripts/build_condition_ages.py` from just-dna-curation's
  `index/condition_facts.csv`, found by the row's `trait_efo_id`, never by words), in three groups so that no condition is
  dropped (Anton, the same day: "all conditions should be visible on the figure, not only top"): England's (PMID 31650125),
  Finland's hospital registers where England has none (a middle age for women and for men, never in England's column), and
  no age found, said in the row; then each person's strongest variant by the report's own bar (so against carrying no copy, which the tab says; the
  paper divides by a population's average), and a dotted line at the age of whoever's details carry the optional
  `birth_date` (`SampleDetails`, YYYY-MM-DD, a past day). The page prints ages, never a birth date, and nothing else reads
  it. No bar is said as what it is: no odds raised, a dosage model not stated, no result. A condition counted in one sex alone
  (prostate cancer) reads "does not apply: men only" for the other (`known_sexes`: the saved sex, else what the genome
  shows; an unknown sex keeps the result). **The condition, its count and
  its age axis stay and only the people scroll** (Anton, 2026-12-28: "freeze non-sample parts in cohorts like people often
  do in google spreadsheets"): sticky opaque cells with shared offsets, `setupAges` sizing the columns so that whole people
  fit, *Back* and *More people* moving by whole columns (`scrollTogether`, shared with At a glance). It turns into cards by
  its own width (a container query), never the window's, once one whole person no longer fits. A variant opens its own row
  (`revealRow`; in a comparison through `compare_report.merged_rows`, since a person's own row ids are not the page's). Any
  other table with a column per person that can be wider than its place takes the class `keep-first`. Tests:
  `just-dna-pipelines/tests/test_age_risk.py`.
- **A comparison's "By gene" tab** (`compare_report.genes_across_modules`, `by_gene_section.html.j2`; Livia, 2026-12-24)
  gathers each gene two or more modules read: every module's own row there (gene pairs and drug response included) with
  each person's genotype and finding, linked by `row_target`. Genes match by exact name; nothing is added up or judged,
  and a position several modules read says so on each line. Its table is not `variants`, so check-report does not count
  its lines twice; the manifest lists genes and rows under `by_gene`. Tests: `tests/test_compare_report.py`.
- **The explanation of the effect bars is short points, closed by default, its finer rules in a second fold** (Anton,
  2026-12-29, of one long paragraph: "super-long, not strictured to paragraphs and thus unreadable by normal users");
  a new rule joins *How the bars are worked out*, never the first points.
- **Each row opens on an effect bar where the module states a size** (`report_logic.apply_effect_bars`, after
  `apply_directionality`; the maintainer, 2026-12-14): copies of the effect allele × the per-copy effect (ln of
  a ratio measure, a `beta` or `log(OR)` as written, read through the format's `EFFECT_MEASURE_NULLS`), divided
  by the largest two-copy effect among the table's rows on the same scale (one trait; for a beta, one
  `effect_unit`), centred on no effect. Colour is the row's effective direction, shading from grey to red
  (risk) or green (protective) as the bar lengthens (`_bar_colour`); where the module gives no direction and the
  trait is a disease (`MONDO_`), the way the reader's own copies move the odds (`bar_tone`; Anton, 2026-12-24: "if a
  trait is bad, higher risk is red, lower is green"); grey for no copy, a contested direction and any trait that is
  no disease (a measurement such as LDL: the module must mark its direction). The *Higher risk* badge and the counts
  still follow the module's direction alone, and the key says so;
  the row's result text stays beside it. A bar only where `effect_unit` (the row's, else the one its studies state for
  the same effect allele, `_study_effect_unit`) states a per-copy model (`_states_per_copy`; a carrier estimate drawn per copy doubled rs5742904's OR 7), or a
  genotype-level one matching the reader's copies (`genotype_model_copies`: "heterozygotes"/"one copy" {1}, "homozygotes"/"two copies" {2},
  "carriers" {1, 2}; drawn once for the reader's genotype, never multiplied, "4.2× the odds for carriers of one copy, like you",
  bar `model: genotype`; issue 47, Factor V Leiden); **an inferred genotype gets its bar too, paler with a dashed
  edge and the words "inferred genotype, so a weaker reading"** (`effect_bar["inferred"]`, the manifest's
  `effect.inferred`; Anton, 2026-12-24: "they have to have progress bars"; until then such a row had none, since a
  reviewer read an inferred bar as a measured one); otherwise a stated size is the study's, never the reader's (`_study_estimate`; the manifest keeps it as
  `as_reported` with `study` naming what showed): a ratio as a grey dot on a log axis centred on 1 headed "Study: 1.3× the odds for allele T ·
  Higher odds" in the study's digits ("per T" only where a per-copy model is stated; check-report fails "per <allele>" beside
  "did not specify how the effect changes with each copy"), numbered axis ends, the reader's allele count on its own line and why there is no bar
  (`_STUDY_NOTES`), and for a person with no copy "about people who carry it" in place of "Higher odds" (the module seat, 2026-12-25); any other measure as the study's direction in words, toward the scale's named end where its unit names
  them (`_scale_ends`: "toward blond"), else for a disease (a `MONDO_` trait) as a higher or lower chance of the
  disease its category names (`_disease_words`; "a higher value" beside an unscaled Beta for glaucoma, the model
  reviewer, 2026-12-19); an allele the module cannot orient (`strand_unconfirmed`) says why (mirror letters,
  or strand unconfirmed) and shows no dot and no count, and `_build_variant` drops its `effect_copies` and bold letter, so
  nothing in the row marks the reader's genotype (check-report reads that from the page, not the manifest). The raw value and its unit sit in the details (a ratio as "4.22× the odds"; "beta −0.064 as reported" was unreadable; the
  maintainer through the model reviewer, 2026-12-18). No bar without a countable
  effect allele, or with a flag in `_NO_BAR_FLAGS`: `strand_unconfirmed`, or `dosage_model_poor` (a stated per-copy
  estimate whose additive model fits poorly, Skin's MC1R sites; shown "study figure: 2.97× the odds (per-copy model fits poorly)").
  No acronym and no "as reported" where a reader looks (issue 47): a ratio is "× the odds" (OR) or "× the risk" (HR, RR,
  `ratio_words`), the details name the measure in words (`measure_name`).
  A headline or collapsed cell shows a multiple at most three significant digits (`_headline_number`: "1.05× the odds", more only where three would read as no effect; the lead, 2026-12-24, of a "1.04702×"); the details' *Study estimate* reads at the same digits; the study's own (up to six) stay in Technical details' Effect size and the run manifest (`effect.study_value`); one key per table and names each beta's short unit
  (`short_unit`). Numbers start at two significant digits and gain digits until the shown value stays on the
  source's side of no effect (`_effect_number`; at two digits 117 coronary sites showed OR 1). A row's studies are those keyed by its rsID plus those keyed by its `chrom:start:ref` (`_row_studies`: eyes_ears 0.1.1 keys a deletion's study by position while its row carries an rsID). The Evidence column counts papers by distinct PMID,
  analyses apart, and names the studies' structured `ancestry`, else *Population not specified* (never the
  free-text `population`); agreement between studies is not computed. The expanded row opens on the conclusion,
  and ref/alt alleles, effect numbers, significance, method, priority, ontology term and flags sit in a closed
  *Technical details* fold. The *Inferred* count carries one plain sentence. Tests: `tests/test_report_logic.py`.
- **What Anton and Livia asked of the cohort page on 2026-12-24** (all in `longevity_report.html.j2` unless named).
  *At a glance* (`glance_*` macros): the gene links to its page, the rsID to dbSNP, *Open its row* to the result's own
  row; every row has an id (`report_logic.set_row_anchors`: `row_anchor` from module and variant key, `row_target` the
  id to link, the risk anchor where there is one), and a comparison points each person's entries at the shared row and
  says who else has the variant (`compare_report.link_glance_to_rows`; a per-category table keeps the id because each
  person's row carries `row_target`). Every ClinVar condition is listed under "ClinVar lists this variant for N
  conditions", with what the copies mean per condition where their names differ (`inheritance_label(...,
  conditions)["per_condition"]`, `copies_meaning`); a drug links to its own block, or to its first row in a
  comparison's one drug table, which keeps its id (`_person_renames(..., shared)`); each kind of result is explained
  in the first column. *Overview*: *How to read this report* is first and folded on a tabbed report (`about_inner`,
  written once) with a glossary of the badge words (`variant_biology.BADGE_GLOSSARY`, one entry per `LABELS` word,
  fenced by a test); no *Report contents*, no folded table of numbers; both heat maps on many-colour scales
  (`compare_report.RISK_SCALE`, `DIFFERENCE_SCALE`, `heat_colour`), a cell with nothing read neutral. *Tables*: the
  column is *Evidence tier* in the tier-list colours (S red to D green); each column name carries an "i"
  (`col_info`, the grid's from `headerTooltip`); **How it was measured** (`report_logic.measure_note`: odds, risk or
  a shift in a measured value, per copy or for carriers, and compared with whom; never a starting chance, which
  modules do not record: the lead with the curation lead); a table whose module gives no size says so.
  **Heritability is a bar per kind of estimate** (`heritability_bar`: twin or family, common DNA spots; blue to the
  lowest figure the cell opens with, yellow on to the highest, the rest of the cell beside it, an empty hatched bar
  where there is no figure), under "Heritability of the whole trait ... not for any single row". **The figures come
  from the module's `heritability.csv` where it has one** (`heritability_estimates`, `estimate_bar`; just-dna-curation's
  export, 115e3734 and 171b8462: `category,kind,low,high,status,groups,pmid,note[,short]`, shares 0 to 1), the README
  table being the fallback and its text kept as the label's meaning: one bar per line, twin or family first; only
  `twin_or_family` (or `twin`) and `common_variants` share the 0 to 100 % scale, while `share_of_heritable` (a share of
  what is inherited) and `one_region` (one stretch's share) are words only, never a bar (Dupuytren's 67 % beside the
  twin 80 % read as more than the paper's 38.1 %); a README spots cell saying "of what is inherited" is read the same
  way (`_SHARE_OF_INHERITED`); `status` other than `found` keeps its row in words (`HERITABILITY_STATUS_WORDS`), never a
  zero; `short` is printed beside the bar and `note` with its PubMed link sits in a fold. Where a label draws both a twin and a common-DNA figure, a
  fold under the bars says why they differ (`heritability_gap`; Anton, 2026-12-25), with the section's own two numbers when
  there is one of each and the second is lower; the two are never added up. Published modules did not ship
  the file on 2026-12-24 (store 404). Checked by
  clicking in Chromium (scripts beside the seat's notes). Tests: `test_report_logic.py`, `test_compare_report.py`,
  `test_variant_biology.py`.
- **Faults of the cohort pages at f10be85** (the module seat's substitute reviewer, cognitive, bones and sleep,
  2026-12-24). An in-page link lands where its target ends up: tables above it draw as they near the window and grow,
  so a trait link stopped up to 16,000 px short; `holdAnchor` keeps the target under the tab bar while the page
  resizes, until its size holds for 1.5 s (15 s at most) or the reader scrolls, taps or types (`setupAnchorHold`, listening in the capture phase, since an opened grid row's panel stops its clicks from bubbling; a row link holds its row the same way from `revealRow`, centred: 11 of 86 missed by up to 51,485 px on three fixed waits, 2026-12-25).
  `uv run --script scripts/report_links_land.py PAGE` clicks every trait index link and a sample of row links at 1280 and 390 px and fails one
  more than 4 px off. **Never build markup as a string in a template**: with autoescape on, `~` escapes its string
  operands, so the caller line (`caller_rows`) showed `<span title=...>` as text on every opened row; write the
  tags out, and check-report now fails a tag shown as text. A unit's short form ends at the first `,` or `;` outside
  brackets (`short_unit`); *How it was measured* keeps the whole unit but its dose clause (`measured_unit`). A unit naming the allele ("per G allele", "per C (13-T) allele") states a per-copy model
  (`_PER_COPY_UNIT`). A README heritability cell naming several traits ("bad cholesterol: about 66 % (...); good cholesterol: ...") gives one bar per named figure, each labelled (`heritability_bars`). A heritability cell giving a bound ("under 20 %", "< 0.2", "at least 40 %") is words only,
  never a bar (`_HERITABILITY_BOUND`, scale `bound`). The tier legend names the module's own grades; an empty Study
  design column is left out; a grid search that leaves nothing says so.
- **A read protective row is green as a higher-risk one is red** (Anton, 2026-12-24): `lower_risk` from
  `apply_risk_order` gives the row a green tint and a *Protective* badge, read rows only, by the module's own
  direction; in a comparison each protected person's cell is green (`side-prot`) and red wins the row's edge where
  someone else is at higher risk.
- **A result that matters in one sex says so in its badge** (`report_logic.ONE_SEX_FLAGS`): the module's flag `males_only` or
  `females_only` makes *Higher risk* read "Higher risk in males" while the sample's sex is unknown. **A known sex settles it**
  (`report_logic.apply_sample_sex`, `age_risk.known_sexes`; Anton, 2026-12-29: "we show as red only the sex matches, otherwise
  it is just carrier for kids risks"): the same sex gets the plain red badge; in the other sex the row is never red, counted,
  drawn as a bar, named among the largest effects, in At a glance's top tier or as a step to confirm, and is *Carrier: matters
  for children* where the read genotype holds the studied version (never a man's mitochondrial DNA). A `study_estimate_only`
  row stays uncoloured for the sex it matters in. The flag alone decides, never the module's text. The run manifest says it
  as `matters_only_in`. The genome's own answer comes from `sample_sex.read_sex`: people by just-vcf's thresholds, dogs and
  cats by the depth of X past its shared end against their other chromosomes (`ANIMAL_RULES`: the cuts come from 219 public
  dogs and from four cats of recorded sex; under 20 reads two X's are never claimed, since the depth filter lifts a single
  X). Every other animal is not answered until one of known sex was read.
- **Each read result carries the caller's own numbers, and a weak reading is marked** (`report_logic.caller_confidence`;
  Anton, 2026-12-24: the caller's confidence must be shown). From the run's output row: QUAL, FILTER, GT, GQ, DP, AD,
  PS. Weak for fewer than `WEAK_DEPTH` (15) reads, a GQ under `WEAK_GENOTYPE_QUALITY` (20), or a two-letter result
  whose rarer letter has under `WEAK_HET_SHARE` (a quarter) of the reads of the two letters called; a field the file
  does not state is unknown, never weak; an inferred genotype has none. A FILTER other than PASS or `.` is weak too (only a run
  that accepts that filter shows such a record). The genotype cell carries *uncertain reading* ("weak" is a module's word for evidence) with
  the reasons on hover, the row's Technical details one line per person (`caller_rows`, a list: a nested table was
  cut off in its cell), the run manifest the record (`rows[].caller`), and check-report holds the mark to the record
  (`_check_weak_reading`). Marks only: nothing is dropped or judged again. Not yet told apart: a man's X chromosome,
  where half the depth is expected. On Anton and Livia's page 64 results are marked.
- **Five faults of the cohort page** (the module seat's reviewer on cognitive_intelligence 3.0.0, 2026-12-24): a
  comparison's section heading and trait index count its positions, never every person's rows; a trait's README text
  opens with a capital once its label is cut (`readme_trait_entries`); the module's own description stands under its
  heading in a tabbed report and a comparison (`mod.description`; a single-module report has it in the page header);
  `measure_note["ratio"]` decides whether *What heritability means* names an odds figure; a hidden *Show all* button
  carries no words.
- **Four more, on the statin page** (the same reviewer, 2026-12-24): both overview heat maps fit a phone (shared
  columns, each name upright in its narrow head; measured 366 px in a 390 px window with seven people); a module's
  *They differ at* is `compare_report.read_differences`, counted as `pairwise_differences` counts a pair (genotypes
  read from the files, a person's own file where the module has no entry, never inferred ones), out of the positions
  read from at least two files, so the row and the pairs table agree; a pair or a module with nothing read from two
  files reads *unknown*, never 0 %; a comparison of one module names it in the page's heading and tab title
  (`only_module`, its own gene pairs not counting as a second section), and the tab title names the people once.
- **Each person's column head says what their file is like** (`compare_report.sample_facts`; Anton through the lead,
  2026-12-24): typical depth and the share of records the quality filter set aside, lifted from GRCh37, inferred
  results off and why, a warning sign for a typical depth under `LOW_TYPICAL_DEPTH` (20), a lifted file or inferred
  results off, the details on hover; the overview's *Who is compared* table carries the same line. The nearest reference group is folded under *How was this estimated?*, never in the open. Read from the
  cached `sample_qc.json` and the facet record beside the sample, never computed in the report: a sample whose
  quality view was never opened states no depth.
  A file just-vcf reads as an exome, a panel or an imputed file is named first (a chip by the chip rule) (`FILE_KIND_WORDS`, from the
  facet's `callset_type`, which `SampleQc.callset_type` also serves); a score's *not assessed* reason is worded about the
  person in a comparison (`compare_scores`).
- **The ancestry models' answers have a tab of their own** (`annotation/ancestry_report.py`,
  `ancestry_section.html.j2`): read from each sample's `ancestry.json` through `ancestry.results.sample_state` (computes
  nothing). **In sight is one card per person and nothing else** (`ancestry_cards`): name, closest group with its bars
  (from 5 %), the three ancient shares, "Uncertain" for a weak placement. Every explanation, count, date and other model
  is in one closed fold after the cards, said once for everyone, a table per model with a column per person. Anton,
  2026-12-28, of the tab before, which repeated a paragraph under each of seven people: "Just give ancestry results and
  all small stuff will be hidden"; this replaces the rule that who else gets an answer stands in sight. The closest group
  is the European model's where that is the person's default and answered, else the continental group, never the finer
  reading. One colour per group for every person. No section when nothing is computed. Tests:
  `just-dna-pipelines/tests/test_ancestry_report.py` (`test_a_card_holds_the_answer_and_its_bars_and_nothing_else`
  holds the words in sight exactly).
- **The section of gene pairs is *Gene types: positions read together*** (`report_logic.GENE_RESULTS_TITLE`: the
  section, its tab, At a glance; Livia, 2026-12-24, read "Combined results", then "Gene results from several
  positions", as a synthesis of every module; it holds only modules with haplotype tables). Where
  this file says *Combined results* it means that section. **A module with a tab of its own shows its gene types
  there** (Longevity Map's APOE, statin's CYP2C9; Anton, 2026-12-24): `phenotype_section.html.j2` maps each module to
  its tab label (`home_tabs`: Longevity Map, `other_modules`, `pgx_compare`), moves its blocks into a section after
  the shared one, `data-tab-label` the module's (id `<anchor>-tab`, the blocks keeping their ids), and the shared tab
  keeps a line per result linking to them. Moved, never copied, so every id stays one. Test:
  `test_a_module_with_a_tab_of_its_own_shows_its_gene_types_there_and_the_shared_tab_links_to_them`.
- **A module may ask for the study's figure only** (just-dna-curation's reviewer on Cancer risk, 2026-12-28: "No personal
  odds"): the row flag `study_estimate_only` (`STUDY_ONLY_FLAG`) gives no bar, no figure beside a person, no place in *What
  stands out* or among "the rows that matter most", and no order by effect; the study's figure stands once per position in
  *How it was measured*, and a comparison's cells drop it from the end of the module's own label
  (`compare_report.finding_beside_the_measure`). A README section `## Who this applies to` (`APPLIES_TO_HEADING`) is shown above the module's
  summary, on its empty page and at the top of a tabbed report. Nothing is inferred from a name or a sex. Tests:
  `tests/test_report_logic.py`.
- **A ClinVar table names only the sources of what it shows** (`condition_facts.sources_line`). Tests: the same file.
- **An animal module's evidence letters are F, S, A, B, D**, strongest first (`ANIMAL_TIERS`, the module seat's words,
  2026-12-28; no C), in the key, the order of rows and the table's sort; a person's module keeps S to D. The key names the
  letters of positions no file gave a result for too. *What heritability means* is left out where every section says it does
  not apply. Tests: `tests/test_report_logic.py`.
- **The collapsed row follows just-dna-curation's shared standard** (its `docs/FORMATS.md`, "The report every module
  shares", 2026-12-14): Gene (rsID under it), Your genotype (*read directly* or *inferred*), Phenotype, Finding (the
  genotype's `phenotype`, whole), the effect bar, Evidence (population, papers, agreement label). Phenotype is
  `apply_trait_labels`: the row's `category`, else the module's name (Longevity Map's categories are pathways, so
  always its name); the compiled module has no trait-label column. The agreement label is *single source* for one
  paper, else *unknown*: the artifact carries no study roles, and same direction / replicated / inconclusive /
  conflicting are never derived from signs. The copies of the effect allele sit in the expanded row.
- **Each row's Evidence says how its population is known and whether it includes the reader's ancestry**
  (Anton, 2026-12-14). Population: coded `ancestry` in words; partly coded, "N studies uncoded"; text only, the
  shortened `population` marked "population not coded"; *Population not specified* only when neither
  (`_evidence_summary`). Ancestry: `just_dna_pipelines.sample_ancestry` infers the sample's superpopulation with
  just-prs (`PRSCatalog.infer_sample_ancestry`, the PRS tab's call, ~20 s) once per normalized parquet and caches
  it as `sample_ancestry.json` beside it (keyed on its size and mtime; an inconclusive result is cached too; raise
  `SAMPLE_ANCESTRY_VERSION` when just-prs would answer differently for the same file, as 0.12.1 does for a partial one). Under
  `MIN_ANCESTRY_CONFIDENCE` (0.8) nothing is matched. A row reads ✓ included, ⚠ not included (all studies coded,
  none the reader's), "no match among coded studies; N uncoded", or ? unknown (no codes); text populations are
  never matched. Each section counts its read rows and names the inference and its confidence, and says it is
  about the evidence, not whether a result applies to the reader. The section sentence counts matches out of
  the rows whose studies carry codes, and says apart when the studies describe populations only in words (never
  "no study names its ancestry" over a details table naming them). Tests: `tests/test_sample_ancestry.py`.
- **Each row says what kind of variant it is and where it lies, as Ensembl predicts** (`annotation/variant_biology.py`, RM19; the badge is coloured by region and opens on a small picture of it, a gene as boxes on a line with the variant's place marked (CSS `::before` per `region-*`; Anton, 2026-12-23: "common icons for stuff like UTR"), and the details carry a *Look it up* row linking the gene (Ensembl, HGNC) and the rsID (dbSNP, Ensembl); `region_of`: coding, splice, UTR, intron, non-coding RNA, near a gene, between genes, and names the exon or intron ("exon 3/4"), with the variant class and predicted impact in its tooltip; Anton, 2026-12-21. Anton,
  2026-12-14: "zero information what type of the mutation it is"). At report time, by the module's own position and
  allele (the effect allele when it is an ALT, else a single ALT; several ALTs and no effect allele: none), from the
  local snapshot's core plus its `consequence` and `predictors` groups (through `logic.ensembl_group_dirs`, never
  downloaded). The most severe term wins (Ensembl's order, `SEVERITY`; terms joined by "&"), worded in `LABELS`
  ("missense", "intron", "near gene", "between genes"), shown as a badge in the collapsed row; the details give
  the consequence, gene, protein change, SIFT, PolyPhen and AlphaMissense, labelled a prediction and kept apart
  from the studies. No snapshot: no badge. The allele is matched with its `ref`: two deletions of
  different length share a start and the letter left, and one took the other's protein change. A report reads the
  snapshot once for all its sections (`read_ahead`) and a comparison once for everyone (`_ANSWERED`); read a section and
  a person at a time, seven people on 24 modules were not done with the first after 25 minutes.
  **Gene activity** (`annotation/variant_expression.py`, the row's *Gene activity* detail) is measured, from the enricher's
  GTEx v8 lane where a machine has it (`pipelines prepare-caches --lane gtex_eqtl`): joined by position and allele, turned
  to the row's effect allele, the module's gene first; "not tested" is never "no link", and GTEx's notice
  (`GTEX_NOTICE`, asked by its terms) stands in *How to read this report* whenever a row shows it. GTEx's gene names are
  from 2016, so the module's gene is matched by Ensembl id (`gene_ids`), and a gene without a link is said as tested, not
  tested or not known. "No clear link" never says there is none (few carriers). The enricher's
  `lookup_eqtl` answers one allele in 0.3 s, so a table is read in one join; the tests hold the two equal.
  Tests: `tests/test_variant_biology.py` (a synthetic snapshot; a real-snapshot case skips without one).
- **`uv run pipelines validate-module MODULE_DIR...`** (`validation/known_answer.py`, RM17 V7, and V6, V5 below): each placed
  authored genotype is written into synthetic callsets (sample k carries the k-th genotype of each site) and run
  through `hf_logic.annotate_vcf_with_all_modules` exactly as a sample is; it must come back matched to its own
  row. Prints n, agreeing, disagreeing, unknown and the 95% Wilson interval per module. Rows without coordinates,
  expansion members, phased and non-diploid genotypes are `not_assessed` with the reason; a non-weights module
  (phenotype, pharmgkb) is not assessed. The module is registered in `MODULE_INFOS` **and**
  `DISCOVERED_MODULES` for the run and restored after (without the second, `validate_modules` drops it silently
  and every genotype reads as a disagreement). First run, 2026-12-14: all 24 production modules, 0 disagreements. The committed per-module tables, V5 to V7 on all 27 production modules as served: `docs/validation/production_<date>.md` (with a JSON of every result beside it); the paper quotes counts only from there.
  Tests: `tests/test_known_answer.py` (the vendored `pleiotropy_tradeoff` spec, compiled at test time).
  **V6** (`validation/pgs_direction.py`, `--checks v6`): each module effect (placed variant, effect allele,
  `trait_efo_id`, sign of `effect_size` against `EFFECT_MEASURE_NULLS`) against every PGS Catalog score whose
  `trait_efo_id` list holds the same id exactly, read from our processed mirror (just-prs `pull_scoring_parquet`, cached
  under `<cache>/pgs_catalog_scores`, resolved, since the mirror's rename failed across the cluster's cache symlink);
  never a fresh EBI download. Matched by GRCh38 position and contig, else rsID; the score's sign flips when its effect
  allele is the module's other allele; a ratio `weight_type` is read around 1; a score row with no other allele at a
  multi-allelic site is not read. **A score's coding comes from just-prs's curation** (`score_directions`): only
  `resolved` with a direction counts, oriented by it (`decreases` flips); in review or uncurated is `not_assessed`
  (three wellbeing scores are coded `less_happy`). A single-answer-category score (`GBE_BIN_FC*`, or curated wording
  `answering "…"`) tests another contrast than a module pooling answers: `related`, counted by side, never in n. Every
  comparison is kept (`comparisons`: raw and oriented sign, coding source, outcome); the module's own coding is never
  flipped. Clumped (at most `CLUMPED_MAX_VARIANTS`) and genome-wide (LD-conditional) scores are counted apart;
  `effects_against_every_score` lists leads for curators, not reversals. Asked for by just-dna-curation's model reviewer.
  Tests: `tests/test_pgs_direction.py`. Shared result type: `validation/result.py`.
  **V5** (`validation/replication.py`, `--checks v5`; the module seat's `replicate.py`, handed over 2026-12-14): each
  effect against the same allele's beta in FinnGen R12 (GRCh38; 34 conditions; a row counts as independent only when every source paper is `false` in `validation/finngen_sources.yaml` or older than mid-2017, else it goes in "source includes FinnGen" or "not settled", so add a module's new papers there) and Pan-UKB flat files (GRCh37 through
  UCSC's hg38ToHg19 chain with `pyliftover`; UK Biobank overlaps most source studies, so reported as its own row,
  never as independent). Cohort files are read by tabix byte ranges in pure Python (`validation/remote_tabix.py`:
  pysam has no Windows build); indexes and the chain are cached under `<cache>/replication`. `TARGETS` maps a trait
  by EFO id, or by category where two traits share an id (handedness) or carry none (walking pace), with each
  phenotype's sign (UKB 4526 wellbeing is reversed). The pair comes from the module's own genotypes, never a site's
  first ALT; the cohort row must carry that pair. A row whose sign is in neither the lead table nor its studies, a
  trait with no public cohort, and every lookup that did not compare are `not_assessed`. Per trait and cohort it
  gives found, same direction, same at P < 0.05, Wilson interval and a one-sided sign test. Sleep reproduces the
  handoff (RLS 25/25, insomnia 39/55 in FinnGen). Tests: `tests/test_replication.py` (local bgzip/tabix fixtures;
  the real FinnGen read runs with `JUST_DNA_NETWORK_TESTS=1`).
- **V8 and V9 compare a result with a person, and run whole files through the app's own path** (Anton, 2026-12-24:
  "the validation code must be in one of our repo and must be more or less production quality (just have a folder
  path configurable)"). What each of V5 to V9 shows and does not, and how to run it: [docs/VALIDATION.md](docs/VALIDATION.md).
  Both annotate in a **private instance** under `--work-dir` (`validation/instance.py`: its own input, output,
  Dagster, module folder and `modules.yaml` working copy, by `JUST_DNA_PIPELINES_OUTPUT_DIR` / `_INPUT_DIR`,
  `DAGSTER_HOME`, `JUST_DNA_MODULES_YAML`), one child per file, `python -m just_dna_pipelines.validation.instance_worker`:
  the folders a process reads are fixed when its modules are imported (`CUSTOM_MODULES_DIR`), so setting the
  environment in the running process is not enough. The child's `annotate` is `pipelines annotate` without the
  console (`run_annotation`); a record per file under `runs/` makes a second run skip it. `--prepare` once, then
  `--shard K/N` in N jobs, then `--no-run --json --md`.
  **V8** (`validation/phenotype_concordance.py`, `pipelines validate-phenotypes --cohort --data-dir --work-dir`): a
  cohort with a survey. A cohort is an adapter in `validation/cohorts.py` (`COHORTS`: `pgp_hms`, the Harvard Personal
  Genome Project, CC0; `giab`, HG002 to HG007 with their Harvard survey rows (`GIAB_PARTICIPANTS`, each code read
  from the sample's Coriell catalogue page); `pgp_uk`, the UK project's listing;
  `genom_austria`, the heading line of each person on the project's page and never the project's own reading of the
  genome under it): survey source in, one row of answers per participant in the source's words, and each person's one
  call set (never a g.VCF; two for one person are refused until `--samples` names one). **Cohorts are never pooled**:
  one run, one cohort, its own tables (a lifted hg19 cohort and a GRCh38 one differ in what the app infers).
  `validation/phenotype_traits.yaml` is the whole definition of what is compared (per cohort the survey question and
  answer categories under the trait's `survey.<survey_key>`, words compared without case, `read: all` for an answer
  given in two questions; the module result, the rule, the limits, and `not_testable` with reasons); a cohort a trait
  does not name was not asked it and its table says so; a test holds it to the modules installed (each mapped genotype is a row the module has, set equality).
  Result kinds: `genotype` (one position), `allele_count` (copies over several positions; "fewer" needs every
  position read), `sample_qc` (a number of the quality record against two thresholds). Read from the run's
  `{module}_weights.parquet` (the row matched to the module under its key) and `{module}_unread_sites.parquet` (the
  engine's reason, verbatim). A file whose assembly normalization could not name (`assembly_unnamed`: a headerless
  hg19 file the app read as GRCh38) is never compared. Three-valued per person and trait; read and inferred results counted apart. **Never
  quote its agreement without "people answered" and "got a result" beside it**: where the common answer is the
  reference genotype, a variant-only file the app does not restore (every lifted file) gives a result to carriers
  only. The sensitivity analysis "absent positions read as reference" (`FILE_HAS_NO_RECORD`: never a dropped call,
  never another genotype) is a table of its own and changes nothing in the app. Tests:
  `just-dna-pipelines/tests/test_phenotype_concordance.py` (a synthetic cohort through the real worker with planted
  disagreements, about 80 s).
  **V9** (`validation/downsample.py`, `validation/file_types.py`, `pipelines validate-file-types`): one person's truth
  set (GIAB benchmark VCF and confident-regions BED; **not a full callset**) as three files: itself, its calls
  inside a capture BED (`make_exome`, by POS), and a 23andMe-style export at a real chip's positions (`make_chip`:
  reference genotypes only inside the confident regions, `--` where an indel or deletion touches the position;
  GRCh37 positions through `annotation.liftover`'s chain with `pyliftover`, letters complemented on a strand change),
  handed to the app as an all-sites VCF (`chip_to_vcf`, `0/0` written out), since the app takes no chip file. Per
  module: positions each run read, and per pair of files the positions both read whose genotype differs, which
  must be 0 (exit 1). Per score: the match rate and percentile in each file's report (a module's scores from the run
  manifest, requested ones from `requested_prs.json`) and how far a percentile moves between two files
  (`percentile_shifts`). The chip's site list comes from a real export (openSNP's dump, CC0), never from a
  manufacturer manifest without an open licence. Tests: `tests/test_downsample.py`, `tests/test_file_types.py`.
- **A lifted whole genome keeps its score percentiles, marked approximate** (`module_prs.lifted_from`,
  `lifted_percentile`, beside `partial_file`, whose verdict is unchanged): just-prs reads a missing variant as the
  reference in a whole genome, but a row the lift could not carry is absent without being reference, and
  restoration itself refuses a lifted file. Marked, never withheld (the lead, 2026-12-26): without restoration a
  variant-only genome matches only the variants it carries, so every GRCh37 file would lose every percentile.
  Measured on HG002's GRCh37 file lifted against his GRCh38 file, 12 scores: median move 5.6 points, 3 over 10,
  largest 15.7, part of it the two benchmark sets differing. The row gets `percentile_reliable` false and one
  sentence, in `just_prs_scorer` and where saved rows are read (`chip_rows`). A g.VCF's scores were not measured
  and are scored as a whole genome's. Tests: `test_a_lifted_whole_genome_keeps_its_percentile_and_says_it_is_approximate`.
- **A file two callers wrote is one callset** (`normalization._facet`, `_per_facet`, `_fold_absence`, `_one_callset`): just-vcf reads
  PGP-HMS's merged freeBayes and VarScan2 genomes as one facet per caller (`caller_split`) and resolves and lifts
  one facet at a time. Normalization requires one assembly for the file, lifts each facet and puts the rows
  together; the facet record is the largest facet's, with `caller` naming all, `absence_means` folded (`blocks`
  if any, else `unknown` where they differ) and each facet under `caller_facets`. It used to end on
  "can only call `.item()` ... shape=(2, 1)". **The header alone does not make two columns one person**
  (`_callers_of_one_person`, in `_load`): the same vcf-merge header describes a father's freeBayes file merged with a
  mother's VarScan2 file. A named `vcf_sample` is that column alone, never a merge (`_only_facets`); records with one
  genotype column (`_genotype_columns`, read from the first record: 19 Harvard files name two samples and write one
  column) are one person's by layout; two filled columns are one person's only when they state the same record and
  genotype at `ONE_PERSON_MIN_CONCORDANCE` (0.85) of at least `ONE_PERSON_MIN_SHARED` (1000) shared positions, else
  `SeveralPeopleError` with the measured share. Measured 2026-12-25 through this code: one person's two callers
  0.921 to 0.926 (the five Harvard files with both columns filled, 4.5 million shared positions each); two Genome in
  a Bottle people merged under the same header, a son and father 0.723 and unrelated spouses 0.626 (chromosome 20). Three or more columns, and a pair named as tumour and normal (which would
  pass on agreement), are refused. **A position the two callers disagree on is set aside, never decided**
  (`_one_callset`, `_shared_positions`): another genotype (7% of shared positions in those files) or another
  spelling. Both callers' records go to the dropped records with FILTER `CallerConflict` and the position to the
  filtered-out sites, as a DRAGEN `TargetedConflict` does, so it is neither read nor inferred as reference; where
  they agree the facet with the most calls keeps the record, and the rows are sorted back into position order.
  The merged rows are written once to a spool folder beside the output and scanned from there (`_write` reads
  them six times; joined and sorted each time, a file with both columns filled took 30 to 40 minutes, and takes 8
  with the same output row for row).
  Counted in the facet record (`caller_overlap`: `positions_two_callers_wrote`, `of_them_set_aside_as_conflicts`,
  `kept_from`, `one_person`) and on the materialization (`caller_conflict_sites`). **A file none of whose records is
  read raises `EmptyCallsetError`**: no empty genome is written (a two-caller file without INFO/SF gave one, and a
  successful run). **`NORMALIZATION_VERSION` 9** is for this and for the dropped records' total order (every column
  a sort key: on `chrom, start, ref, alt` two dropped records of one site changed places between runs). A file of
  one facet is otherwise read as before. Tests: `just-dna-pipelines/tests/test_two_caller_files.py` (each shown
  failing on the code before), `test_a_file_two_callers_wrote_is_lifted_as_the_one_callset_it_is`.
- **`uv run pipelines check-report REPORT.html ...`** (`annotation/report_check.py`, RM18) checks a rendered report
  against its run manifest: Evidence paper and analysis counts against the expanded studies table, its population
  line, the shared columns, bars only on per-copy rows with both ends labelled and each sign held to its word, each
  ancestry mark against the manifest's, section summaries against their rows, each empty section (no rows in the page
  or the manifest, no all-clear word, its clear-result count the run's own: `_check_empty_displays`), and table widths at 1366/1500/1920 px
  through headless Chromium (`not_assessed` where none is installed; there is none on the cluster). Every finding
  names its row; exit 0 pass, 1 fail, 4 not assessed. It parses with the standard library's `html.parser`, so it
  needs no new dependency. **A comparison is read per person**: its manifest (`kind: comparison`) records no rows, so
  checks against a run's rows are `not_assessed`; each person's studies table is set against the shared Evidence cell,
  each bar against the ends in its own cell, and each person's ancestry sentence against the marks naming them on rows
  their genotype was read (never "your"). Before this a comparison crashed it, then gave 5,652 false failures on the
  Anton and Livia pair. Tests: `tests/test_report_check.py`, each tampering of a rendered fixture caught, and
  `tests/test_compare_report.py` (the comparison's).
- **Every report has a run manifest beside it** (`annotation/run_manifest.py`, `<report stem>.manifest.json`,
  RM17): per module its registry id, version, digest and source; the report code's package version and checkout
  commit (read from `.git`, worktrees included, no subprocess); per shown row and uncovered call its variant key,
  genotype, call status (`called` / `inferred` / `uncovered`), result, direction, evidence summary and the effect
  shown with its model (`per_copy`, `as_reported`, none) and, when nothing was drawn, why (`effect_missing`,
  `_bar_missing_reason`), per module its `coverage`, and under `polygenic_scores` each score a module's `pgs.parquet` declares, as its section
  showed it (status and reason, percentile, panel, raw match rate against the floor, training ancestry, curated
  direction only when resolved). Built from the view models the template renders, after the HTML is written. Listings glob
  `*.html`, so it never shows as a report. Asked by just-dna-curation's model reviewer for the paper's validation.
  Tests: `just-dna-pipelines/tests/test_run_manifest.py`.
- **A call at a module position whose genotype the module has no entry for is listed, not dropped**
  (`report_logic.uncovered_calls`, `uncovered_calls.html.j2`): the position join keeps it with no module
  columns, and the section shows it as *called, not covered by this module* beside the genotypes the lead
  table does name there, never matched to the nearest one. Generic module sections only.
- Source credits list terms only for `layer == "annotation"`; permission booleans are tri-state.
- **Polygenic scores have a section of their own** (`prs_section.html.j2`, RM16), after *Combined results*,
  one table per trait, never mixed into the variant tables: `report_logic.load_prs_results` reads the web UI's
  checkpoint beside the sample (`just_dna_pipelines.prs_files.PRS_CHECKPOINT_FILENAME`, the one name both sides
  import; `report_logic` itself runs discovery on import, so the web UI never imports it for that), and
  `build_prs_section` shows "what a higher score means" only for a `resolved` just-prs curation. A report holds
  the scores computed before it was generated. Tests: `tests/test_report_logic.py`. **A run may ask for scores by id** (a comparison too: `compare-report --pgs ID`)
  (`annotate --pgs PGS000018`, the MCP's `start_annotation(pgs_ids=...)`, `AnnotationRequest.pgs_ids` → `ReportConfig.pgs_ids`):
  the report scores them as it scores a module's own (`module_prs.requested_prs_rows`, cached in `requested_prs.json`
  beside the sample, never in the web UI's checkpoint, which the web UI rewrites from its own rows) and
  `merge_prs_rows` shows them with the checkpoint's, a requested score replacing the checkpoint's row for its id.
  An id that could not be scored keeps a row saying why. Ids are checked by `prs_files.normalize_pgs_ids` (`PGS`
  and six digits) before any job starts.
  **A module's own scores** (`annotation/module_prs.py`; Anton, 2026-12-16): a module that ships `pgs.parquet`
  (`ModuleInfo.pgs_url`) gets its declared PGS ids scored with just-prs at report time (`compute_prs_batch` with
  `precomputed_policy="off"`: its published-result lookup hashes the parquet as read, where `pos` is `start`, and
  fails) and shown in its own section after the variant rows (`module_pgs_scores.html.j2`). The module's
  `match_rate_floor` turns a score under it into *not assessed*, `training_ancestry` is set against the reader's
  inferred superpopulation, `research_tier` is said; the direction is just-prs's curation, `resolved` only.
  **A missing position is read as the reference only in a whole genome** (`module_prs.callset_scope`, restoration's
  own gate): nine public exomes each got confident percentiles with "99.9 % matched" for sums that were mostly the
  reference genome's, 504 of 594 exome and score pairs ([docs/EXOMES.md](docs/EXOMES.md)). A file that is not a whole
  genome is scored on the positions it has. **One verdict per sample, `module_prs.partial_file`**: `chip` (the chip
  rule, `restoration.chip_refusal`, asked first), `targeted` (an exome or a panel, by `callset_scope`) or `""` for a
  whole genome; `restores_reference` is its negation, and one rule judges every partial file's rows,
  `chip_percentile` with `CHIP_PERCENTILE_MIN_MATCH` (90 %), worded per kind (`PARTIAL_FILE_WORDS`): under it no
  percentile, z-score, per-population percentile or chart value
  (`partial_score` keeps the sum for the record). `MODULE_PRS_VERSION` 4. The Reflex PRS tab has its own path and is
  not changed. **Each score is joined to its trait's section** (`link_scores_to_sections`; the module seat's review of the lipid
  page, 2026-12-25): the one section whose rows state only traits the score declares gives it its name and a link both
  ways, a mixed section or two candidates leave the catalogue's name; the trait index lists the scores; each says who it
  was tested in (the module's `PgsRow.note`) and just-prs's rating in a sentence (`quality_text`); ancestry codes read as
  people (`ancestry_people`), and the chart's titles and percentile labels are reworded after just-prs
  (`_plain_titles`, `_same_rounding`: it cuts decimals off where the table rounds). Scored
  rows are cached in `<sample>/module_prs/<module>.json`, keyed on the normalized file, the ids and the reference
  ancestry. The percentile is always among the 1000 Genomes people of the reader's group where the score has a
  curve there (`placed_among_people`): just-prs answers first from the allele frequencies some scoring files carry,
  which read 49 where the Europeans and PLINK2 say 92 (PGS000056); a score without a curve keeps that answer, names no
  group and says so. **A score counts the same rows for the
  reader as for that group**: just-prs 0.12.13's `PRSResult.panel_score` (from its `panel_rows.parquet`, part of our cache
  key: without that table it is None and the percentile falls back to the whole sum); every percentile call passes it. **A call the caller passed and our
  quality filter set aside is scored as written** (`set_aside_calls`): 772 of 783 such calls agree with a linked neighbour,
  where leaving them out reads two usual letters. Against PLINK2 on 64 models
  of the maintainer's genome: 51 percentiles within one point, 40 with neither rule.
  Hand `compute_prs_batch` collected genotypes: a lazy join runs again for every score. just-prs's "higher score = more LDL cholesterol level" is shown as a sentence, its direction untouched (`score_meaning`). **A "High" rating names what else the published test used** (`quality_text`, `published_tests`, read from just-prs's `best_performance.parquet` when the report is written, so no cached score is computed again): most tests also used age and sex; glaucoma's 0.70 is 0.60 without them, a figure just-prs does not keep (the module seat, 2026-12-25). Anton's genome, PGS000018 (coronary): 43rd percentile on 2026-12-16; on 2026-12-22 just-prs's reference
  distributions give it no percentile ("no calibrated population percentile"), so the section shows that caveat. Tests:
  `tests/test_module_prs.py`.
- **The Source cell never says "not published" of a local copy**: one whose manifest carries a registry's
  namespace and `published_at` names them (`_shareable_source`), any other reads *This computer (a local
  installation)*.
- Variant tables are one macro (`variant_rows` / `variant_table`). `variant_table` puts read rows in the table and `restored` rows in a `details.inferred-fold` under it (tbody id + `Inferred`), both through `variant_table_shell` with the column choice made over all rows (RM14 item 2). A table over the preview limit gets a search box (`table_controls(..., searchable=true)`, JS
  `filterTableRows`: a row matches on its own text or its detail row's; a query lifts the preview limit and hides
  the toggle, clearing it restores the toggle's state; tested in node against a fake DOM, skipped without node). JS constraints: the detail row is the
  immediate next sibling; preview rows carry `data-preview-row` (the detail row must not);
  `preview_row_limit` comes from `report_logic.TABLE_PREVIEW_ROWS`; detail `colspan` equals the header
  `<th>` count (6, plus one each for the Effect bar `show_bar`, the Result column `show_result`, the Weight
  column `show_weight` and the Evidence column `show_evidence`).
- Title and filename derive from the module: single-module runs use its `report_title` (the module's own manifest
  `display.report_title` first, then `modules.yaml`'s, as for its description: `module_display`) and a slug
  (`report_title_for_modules` / `report_filename_stem`), multi-module runs `Genomic Analysis Report` (the page is Genomic analysis) /
  `report`. **Glob reports as `*.html` and pick by mtime.**
- Each rsID row has four AI prompt links (`_build_variant_ai_links`); clicking sends that genotype to a
  third party, never automatically. The question is written once per row, URL-encoded, as `data-q` on
  the `.ai-explain-links` container; each link's `href` is only its assistant's base URL, and
  `completeAssistantLink` appends the question on mousedown, touch, focus, right-click or click (four full
  copies were 69% of a 41 MB report; RM14 item 10). The link dicts still carry the full `url`. The sentences every question repeats stand once
  on the page (`shared_question_parts`): `data-q` holds `!0` to `!3` for them, put back by the page's `wholeQuestion`, which
  the local-model button calls too. A new fixed sentence goes in that list, never inline in a prompt.
  `generate_longevity_report` writes the page through `strip_indentation` (a line break stays wherever
  whitespace was); never add a `<pre>`, `<textarea>` or multi-line JS string to the report without moving it
  outside that strip. Keep icons as one `<symbol>` set with
  `<use>`. Phenotype results get the same four (`_build_phenotype_ai_links`), whose question says when the result is
  inferred or partly inferred; the privacy note lives in
  each button's tooltip and `aria-label`, and in full under *How to read this report*.
- **The fifth button, "Local model", is added while the backend serves a report, never by the
  generator.** `GET /api/report/...` inserts `window.JUST_DNA_LOCAL_LLM` (endpoint path, model,
  base URL) and `templates/local_model_explain.html` before `</head>` when `LOCAL_LLM_BASE_URL` is set
  and the app is not in immutable mode (`webui.local_llm.inject_local_model_button`), so reports written
  earlier gain it and `/api/download-report/...` stays byte-identical (a downloaded copy has no backend).
  The button reads the container's `data-q`, else (reports written before it) a sibling link's `q`
  parameter, so every `AI_EXPLAIN_ASSISTANTS` base URL must end in `?q=`
  (`test_every_assistant_link_carries_the_whole_question_in_q`); keep one copy of the prompt per row. It POSTs to `/api/explain-local`, which streams plain text from the
  configured OpenAI-compatible endpoint (`openai.AsyncOpenAI`, `LOCAL_LLM_MODEL` or else the first id
  under `/models`, `LOCAL_LLM_API_KEY` optional). The endpoint comes from config only, never the request.
  Refusals: 403 in immutable mode, 503 unconfigured, 413 over `MAX_PROMPT_CHARS`; a failure to start is a
  502 whose text names the endpoint, a failure halfway ends the text with the reason. The answer shows
  in one fixed panel as `textContent`, never in the table (the detail-row sibling rule). Prompts are
  never logged, only their length. Settings: the Reports tab's *Local model* form (`LocalModelState`,
  hidden in immutable mode) saves through `set_env_var`; its Test connection is a background event
  (`local_llm.check_connection`). Tests: `tests/test_local_model_explain.py` (a real fake upstream
  under uvicorn).
- **The new app serves the same button** (`just_dna_lite.api.local_model`): `GET /api/reports/...` and
  `GET /api/users/{user}/comparisons/{name}` go through `serve_report` (the button added while a model is set up, else
  the file byte for byte; the download route never), `POST /api/explain-local` is the same route with the same
  refusals, and `ui/src/components/LocalModelSettings.tsx` is the folded *Local model* form under a sample's and a
  cohort's Reports tab (address, model, API key, Save, Test connection, Remove the saved key; not drawn on a public
  demo). Tests: `tests/test_api_settings_and_runs.py`.
- **Results in the web UI use the same local model through `webui.local_explain.LocalModelExplainMixin`**: a
  state mixes it in and overrides `_local_explain_request` (subject + prompt); the answer streams into
  state (`stream_explanation`, pushed every 0.25 s) and `webui.components.local_explain.local_explain_panel`
  shows it as plain text, never Markdown/HTML. `PRSState` asks prs-ui's own prompt for the selected (or
  first) score or trait: the copy-only entry of the row's `ai_ask` payload, the uncut one
  (`_prs_local_explain_request`). Same rules as the report button: config only, nothing in immutable mode,
  `MAX_PROMPT_CHARS`, a token drops a stale answer, a genome switch clears it. Tests:
  `tests/test_prs_local_explain.py`; the fake OpenAI server is `tests/fake_openai.py`.
- **A combined result's drug table shows only under a decided result, and only the columns some row fills** (the
  module seat, statin 0.3.0, 2026-12-23): with several pairs fitting, the caller's `drug_rows` pool every pair's, so
  "strong" stood under a possibility with no advice. Each possibility is headed by the pair that gives it; the
  two-copies limit is said for it too; the fuller text is a list without "n/a" placeholders
  (`detailed_conclusions`); caller status and build notes sit in their own fold, *Notes for the module's authors*;
  the positions table explains star names once; the tier legend names the grades the module uses. **Jinja has no
  `match` test**: a template branch no test renders fails only on a real report, so render one after a template edit.
- **Phenotype modules render in `phenotype_section.html.j2`**, each as its own subsection so two of them
  never read as one. A result is an open block (plain headline, the
  module's conclusion, a **More details** fold with the fitting pairs, activity score, phase, how each
  position was read, the module's rule tables, build notes), never a card nested in a card. The module's
  title and description come from `modules.yaml`, else its own `manifest.json` (`module_display`), and
  its README's `## How this works` section follows the results, closed (`readme_section`): each result explains its own terms, so an open explanation above it read as repetition.
- **A simple module shows Positive / Negative / Net weight and coloured weights only when it has a
  direction** (`module_is_directional`: some row of its lead table, not just the rows this person
  matched, has an effective direction of `protective` or `risk`). A trait module (personality, taste)
  signs its weights by "more of the trait" and marks directions `unknown`/`neutral`; it renders plain
  weights and one sentence saying so (`apply_directionality`), and its rows lose the placeholder
  `direction` (`neutral`/`unknown`) in the detail and the AI prompt; `contested` stays. **Net weight** shows only when some row
  of the module authors a non-zero weight (`module_authors_weights`): a tier-ranked module with no
  weights (Longevity Map 2.0.0, `weighting.scale: none`) otherwise read as "Net weight 0.0". It also needs
  `manifest.weighting` present (`read_module_provenance`): a sum in unstated units is not shown (RM14). It sums
  called rows only, never `restored_hom_ref` ones, and so do Positive / Negative (RM12). Its
  Positive / Negative counts stay, since they fall back to direction, and read *of N read* beside a *Read from
  your file* box (total minus inferred). A module whose lead table marks no row `risk` (`module_directions`; lactase
  persistence is `protective` only) counts one box, *Version the module marks protective*, never in risk words; a
  section with nothing read opens on "Nothing in this section was read from your file" and counts nothing *of 0
  read* (the model reviewer, lactose 2.0.0, 2026-12-18). `weighting` is free text and is
  never parsed for this. A module that authors no weights also shows no per-row weight and leaves
  `Module weight` out of the AI prompts (`apply_weight_visibility`, `weight_shown`): a "0.0" cell read as "no effect".
- **A comparison's gene types stay short** (Anton, 2026-12-28, of repeated text): each person's full text waits closed
  under their name (`details.person-fold`, its line naming each called result with its gene; a link to anything inside
  opens it, `openFoldsAround`), a module's "heritability does not apply" is said once under its sections, and a README's
  `**bold**` is shown bold (`report_logic.bold_text`, everything else escaped).
- **Phenotype modules share one *Combined results* section after the per-position modules**, with one
  introduction; each module is a subsection that ends with a table of every position it reads
  (`phenotype_members`: gene, rsID, what the file showed, how it was read, which versions it marks).
- **A phenotype result read from assumed positions says so as its last sentence**, visible without a
  click: `restored_hom_ref` sites are an inference from nearby coverage, and a missing call can mean the
  stretch was never read (APOE sits in a GC-rich stretch sequencing often misses). The badge inside
  More details alone left a definite-looking "You have two copies of ε3" on top of it.
- **Only verified link targets.** `dbsnp_url` (rsIDs) and `hgnc_url` (gene symbols, human only) build a
  link only for a well-formed identifier; PubMed uses its canonical `/{pmid}/` form. Ensembl, checked 2026-12-21:
  a variant by rsID (`ensembl_variant_url`, `Variation/Explore?v=`) and a gene by its stable id (`ensembl_gene_url`,
  `ENSG…`, read from the snapshot's `gene_id`) redirect to feature-explorer pages naming them; a gene by symbol is a
  404, so it falls back to HGNC. Positions get no link: UCSC sits behind a bot check; an rsID's dbSNP page states its GRCh38 position. GenAge was dropped
  because a gene it does not index renders a blank page. Before adding a target, fetch a seeded sample
  of rendered links and check each page names the identifier (JS pages via `google-chrome --dump-dom`;
  PubMed blocks scripts, so check PMIDs through E-utilities `esummary`).
- The end of the report: *How to read this report* stays visible; *Modules not read* keeps one visible
  sentence naming them with the reasons folded; module versions and data sources sit in one folded
  *Technical details* section. All templates render through `report_environment()`, shared with tests.

## Report voice (mandatory for module text and templates)

Two audiences with equal weight: people without a science background, and professionals. Full guide:
[docs/REPORT_VOICE.md](docs/REPORT_VOICE.md); the module-author twin is the `module-voice` skill in
[just-module-creator](https://github.com/dna-seq/just-module-creator).

- **Three layers, each in its place.** The result (the `phenotype` label and a conclusion's first
  sentence), what it means (the rest of the conclusion), and **More details** (rsIDs, coordinates,
  subtype codes, statistics: `haplotypes.csv`, `studies.csv`, `README.md`, the fold). No layer-3 codes in a
  label or conclusion.
- **Simple is not telegraphic.** Full sentences about the reader ("You have blood group AB"): what they
  have, what they would notice compared with people who carry the most common version (not always the
  reference genome's) with its size and certainty, what the gene does, how common it is, the practical
  meaning, the main limit. When no noticeable difference is known, say so; a description of the gene's
  job is never a substitute.
- **Every term is explained at first mention, in that text.** Each conclusion is read alone, so ε4 or
  C282Y is explained in the conclusion that uses it, not in another result or in *How this works*.
- **Results first; notices at the end.** Interpretation, research-use and privacy text live once in *How
  to read this report*; a caveat about one result is that result's last sentence.
- Practical notes are welcome when the evidence is clear, always naming who decides anything medical;
  never tell a reader to change a medicine, supplement, diet or treatment.
- Same result, same label, same conclusion (the report groups candidate pairs by label).
- Before publishing a module, two independent reviewer agents read the rendered report: a lay reader and
  a scientific reviewer (`docs/REPORT_VOICE.md` § *Independent review before publishing*).

## Registry stores (`registries:` in `modules.yaml`)

The Catalog talks to one server at a time, chosen in the store selector.

| key | URL | token env |
|-----|-----|-----------|
| `prod` | `https://module-registry.just-dna.life` | `REGISTRY_TOKEN` |
| `polygon` (test ground) | `https://module-polygon.just-dna.life` | `REGISTRY_TOKEN_POLYGON` |

- `RegistryStore` (`module_config.py`) is the model; use `get_registry_stores()` / `get_registry_store()`
  / `default_registry_store()`. Never hardcode a registry URL.
- `$REGISTRY_URL` picks the opening store (the CLI, `registry_org_cli` and `registry_precheck.py` read
  it); an unknown URL joins as store `env`. Selection is per session, never persisted.
- `registry_identity.json` holds one slot per store plus `install_id`. Every client call goes through
  `RegistryState._client_args()`; `_reset_for_store_switch()` clears catalog, account and publish state.
- **Tokens are per store, one-way.** `set_env_var` writes only the selected store's `token_env`, and
  `_ensure_identity` never reads `$REGISTRY_TOKEN` back. A polygon token in `REGISTRY_TOKEN` shows up as
  `403 insufficient_capability`. `REGISTRY_TOKEN_SANDBOX` is the `sandbox` namespace on prod.
- Installs land at `CUSTOM_MODULES_DIR/{namespace}__{name}` regardless of store (known limitation).
- **Failures name the server**: route through
  `webui.registry_errors.report_registry_failure(action, url, exc)`. The public registry is IPv4-only,
  so an IPv6-only client gets ENETUNREACH while HuggingFace works.
- **Contract refusals say which side is behind**: `describe_contract_mismatch(url, e.server, e.client)`
  judges by API version then format version, never the registry package version.
  `RegistryState.contract_mismatch` holds the banner text.
- **Installing reads across a format step, in both directions** (#68; the pm, 2026-12-27): a store on another format
  minor than the app (`VersionMismatchError` with the same API) is opened again with `check_version=False`, which
  just-dna-registry promises for reads (card, versions, manifest, files, download; its INTEGRATION_0_45 section 2), and
  `module_store.install_registry_module` takes the newest version, not withdrawn, whose manifest this app's format
  validates (`newest_readable`: every page of `versions`, SemVer order). An installed app keeps getting modules after
  the store moves, and 0.3.28 on format 0.15 gets them from a store still on 0.14. Only a manifest validation failure
  moves the walk on; any answer of the store's own (`409 client_format_too_old`, a 404, an outage) is raised as it is.
  `version=None` means the newest; a version named (a pinned default, an older pick) is installed only if readable,
  else `UnreadableVersion` (a 409 in the API), never another version in its place. The result (`Installed`) names the
  newest version passed over: `note()` ("this app is older than the module store ...") in the API's answer, the Reflex
  message, the new Catalog's card (`newer_needs_newer_app`, read from `.newer_needs_newer_app.json` beside the modules,
  so no update to the same version is offered; the note names the format it was written on, and one from another format is
  not believed, #71) and the defaults report's `behind`; `count_line` is unchanged. Another
  API version, publishing and checking keep the refusal. Tests: `just-dna-pipelines/tests/test_store_across_formats.py`
  (the real client over `httpx.MockTransport`, stores one minor ahead and behind `VersionInfo.local()`).
- **Card counts are `manifest.stats` as the compiler wrote it**, projected unchanged by the registry:
  `variant_count` counts `variants.csv` alone (0 for a `pharm_variants` or phenotype module) and the
  ClinVar counters count genotype rows. Word them only through `state._catalog_counts` (gene count
  where `variant_count` is 0, a numberless ClinVar label). Upstream: just-dna-compiler S72, S123/RM300,
  S125. Tests: `tests/test_registry_catalog_ui.py`.
- Tests (network-free): `tests/test_registry_stores.py`, `tests/test_registry_error_messages.py`. Behind an
  HTTP proxy three of the error-message tests fail (the proxy answers where DNS should fail): run them with
  `http_proxy`/`https_proxy` and their uppercase twins unset.

## Immutable (public demo) mode

Full docs: [docs/IMMUTABLE_MODE.md](docs/IMMUTABLE_MODE.md). `JUST_DNA_IMMUTABLE_MODE=true` (checked
first) or `immutable_mode.enabled` disables uploads and serves `default_samples`; `allow_zenodo_import`
toggles Zenodo import.

- Never hardcode Zenodo URLs: use `get_immutable_config().default_samples`. Give each sample a
  `filename` so startup resolves locally without a Zenodo metadata call.
- `validate_zenodo_record()` checks open access, permissive licence and a VCF before download. Zenodo
  metadata is recorded on the `user_vcf_source` materialization.
- `safe_user_id` is always `"public"` in this mode.
- Public genomes: Anton Kulaga (Zenodo 18370498, CC0, `antonkulaga.vcf`) and Livia Zaharia (Zenodo
  19487816, CC-BY-4.0, `SIMHIFQTILQ.hard-filtered.vcf.gz`).
- FAQ page `/faq` renders `docs/FAQ.md`.

## VCF quality filtering

`quality_filters` in `modules.yaml` (`pass_filters: ["PASS", "."]`, `min_depth`, `min_qual`; null or 0
disables; absent section = no filtering) is applied in `user_vcf_normalized`. A non-partitioned
`quality_filters_config` asset hashes it, so a change marks normalized partitions stale.

- **Never bypass**: every annotation path reads the normalized parquet, never the raw VCF. The HF engine
  (`annotate_vcf_with_all_modules`) and both Ensembl functions raise `FileNotFoundError` without it; the
  op jobs (`annotate_vcf_job`, `annotate_vcf_duckdb_job`) pass the sample's; the web UI preview shows an
  error instead of reading the VCF (RM15 removed `io.py` and every raw-VCF fallback).
- `RefCall` reference blocks are dropped on purpose.
- `build_quality_filter_expr()` matches column names case-insensitively and casts DP/QUAL to numeric.
- **The caller's verdict first; thresholds judge only what a record states** (`unstated_metrics`,
  default `keep`). `min_depth` reads FORMAT/`DP`, the sample's depth, never INFO/DP (site depth, which the
  frame no longer holds) and never DRAGEN's `JDP`, which sums the reads of every copy of a duplicated gene
  family (RM15, agreed with just-vcf, its S3; this reverses the earlier JDP fallback, and drops Livia's
  10,494 calls with INFO/DP >= 10 but FORMAT/DP < 10). A PASS record stating no depth or QUAL
  is judged by FILTER alone: a VCF `.` is unknown, not zero. Before this, `DP >= 10` evaluated to null
  and dropped every call of DRAGEN's RH, GBA, CYP21A2 and CYP2D6 targeted callers (116 in Livia's VCF),
  at exactly the paralogous loci where they beat the small-variant caller. FILTER is never overridden
  (`TargetedConflict` stays dropped). Normalization reports `kept_depth_unstated` /
  `kept_qual_unstated`; the field is in `config_hash`. Tests: `test_quality_filters.py`.
- `sex="Female"` logs a warning for chrY variants but never removes them.
- **just-vcf reads the VCF** (`annotation.normalization.normalize_vcf`, which the asset calls; RM15). It
  spills each file under `JUST_VCF_CACHE_DIR` (`<cache>/just-vcf` when unset; tests point it at pytest's
  temp dir in both conftests). The frame every consumer reads is in `normalize_vcf`'s module docstring:
  `chrom` canonical (`MT`, never `M`), `alt` joined with `|` (a gVCF's `<NON_REF>` is `<*>`), `GT` as
  written or rebuilt from the call (VCF 4.4+ withholds its text), `PS` from just-vcf's `phase_sets`.
  Fields just-vcf drops (INFO/AC, AF, MQ, FORMAT/VAF, PL, the DRAGEN J* fields) are gone until its
  `keep_fields` is taken here (just-vcf 0.2.0 ships it, RM310; not taken yet). Tests: `test_vcf_normalization.py`, each pinned behaviour shown
  failing on a plain swap.
- **The build is decided in normalization, from just-vcf's facet and the file's own rows**
  (`normalization.build_action`, `_human_build`): GRCh38 is
  read as written, GRCh37 is lifted (`resolve_ref`, then `just_vcf.liftover` through `annotation.liftover`'s
  `LiftoverInputs`: Ensembl's GRCh37 to GRCh38 chain under `<cache>/liftover/`, pinned by SHA-256, and the
  reference store at just-vcf's `reference_dir()` with one GRCh37 and one GRCh38 collection), any other build
  raises `UnsupportedBuildError` with its reason. **Nothing is read as GRCh38 on trust** (GitHub issue 57: a
  GRCh37 file whose header names no build got about 47 false rows a person, nearly all "(likely) pathogenic",
  and lost about 99 % of its true results; the position join's `ref` check does not see it).
  `annotation.build_from_rows` counts a human file's rows against a shipped table of 100,000 common autosomal
  SNVs with their place and reference letter on both builds (`annotation/build_sites/build_sites.parquet`,
  819 KB; a row hits by its position, REF and the site's other allele among its ALTs): a build is told from at
  least `MIN_BUILD_HITS` (25) hits that are at least `MIN_HIT_SHARE` (0.03 %) of the file's single-base rows,
  with at most `MAX_OTHER_BUILD_SHARE` (0.1) as many on the other (measured: real genomes 59,000 to 69,000 hits
  and 0.67 % or more, 11 at most on the other build; a genome with its positions moved, as another build's
  would be, 22 to 30 on each, so the floor of 25 alone is not enough). A file whose
  header names no build takes the build its rows tell (GRCh38: read as written, `assembly_label` ours with
  `assembly_label_by: "just-dna-lite"`; GRCh37: lifted as a labelled one, its REF read from the collection the
  rows named) and is refused with the counts when they do not settle it (a small panel, a mix, T2T, another
  animal); a header the rows contradict is refused naming both; a header the rows cannot judge stands. The facet
  record keeps `build_from_rows` (`grch38_hits`, `grch37_hits`, `sites_tested`, `rows_tested`, `verdict`). Not checked this
  way: a chip export's own table (`just_vcf.resolve_ref` places it), a species with its own assemblies
  (`species_assemblies`), and a species without a table, kept as written and never analysed. `builds.build_refusal`
  refuses a prepared copy whose record names no build (written before version 10) until it is prepared again, and
  `analysed_build` answers `unknown` for it, never GRCh38. The table is rebuilt by **`uv run pipelines build-check
  build-table`** from the Ensembl variation snapshot (core, `frequency`, `consequence`), the pinned chain read
  backwards and the reference store, downloading nothing; `pipelines build-check count FILE` prints a file's
  hits. Measured counts and the sources: `docs/LIFTOVER.md`, "A file that does not name its build". Tests:
  `just-dna-pipelines/tests/test_build_from_rows.py`. Without the lift's
  inputs a GRCh37 file is refused, never read as GRCh38; **`uv run pipelines prepare-liftover`** puts them in
  place (`liftover_problems` is the one readiness check, shared with normalization, so a second run does
  nothing; `--fasta BUILD=PATH` takes a local FASTA; about 2.2 GB of store). **Not UCSC's `hg19ToHg38`**: it
  maps hg19's 16,571-base `chrM`, so every rCRS `MT` row of a b37 file is left behind and the sample loses its
  mtDNA; Ensembl's maps `MT` base for base (`docs/LIFTOVER.md`, with the GIAB HG002 comparison). A lifted row's REF is the target's (`source_ref` is null on it).
  The lift path never runs `just_vcf.normalize`: it splits multi-allelic sites, the fault `rejoin_split`
  undoes. The facet record keeps `lifted_from` and `liftover` (chain, rows in, lifted, left behind by reason).
  Tests: `just-dna-pipelines/tests/test_liftover.py`, on a synthetic two-assembly store (`prepare_liftover`
  against a local HTTP server), and `tests/test_prepare_liftover_cli.py`. What every reader then
  takes for the sample's build is in "PRS" below (`annotation.builds`, the parquet's build over the declared one).
- **A VCF split one row per ALT misreads multi-allelic sites**: `bcftools norm -m-` writes `1/2` as `1/0` +
  `0/1`, whose `0` is the other ALT. Normalization rejoins flagged rows into their site before filtering
  (`just_vcf.rejoin_split`), so a split file's parquet holds the unsplit file's sites; rows it cannot read
  as one site (two records of one REF and ALT, independent records sharing a slot, a no-call) stay as
  written and are counted (`split_rows_left_as_written`). A site split into several `0/0` rows, which just-vcf does not
  flag, is one row too (`_fold_reference_rows`): each row used to match, so one result was counted twice. Tests: `test_split_multiallelic.py`, against the
  same public genome written unsplit.
- **`assets.NORMALIZATION_VERSION`** is recorded on every `user_vcf_normalized` materialization, and
  `normalized_parquet_is_current` reuses a parquet only when it equals the code's (none recorded reads as
  1). Bump it whenever the same VCF and filters would now be written differently: the quality-filter hash
  alone cannot see a code change, so a fix to normalization otherwise never reaches parquets already on
  disk. Version 2 is the split multi-allelic genotype; 3 adds the record of filtered-out sites; 4 is
  just-vcf's reading (RM15); 5 lifts a GRCh37 file to GRCh38. 6 keeps the dropped records with the caller's numbers. 7 is just-vcf 0.2.2's lift (`just-vcf>=0.2.2`, issue 58: 0.1.0 gave an indel in a repeat of another length on the two assemblies a wrong genotype).
  8 records a VCF whose calls just-vcf reads as an array as a chip (see "Genotyping-chip files"). 9 sets aside the
  positions two callers of one file disagree on and writes the dropped records in a total order. 10 tells a human
  file's build from its rows (issue 57): a file normalized as GRCh38 only because its header named no build is
  normalized again, and lifted or refused. 11 folds a site a split file states as reference once per ALT into one row.
  Test:
  `test_a_parquet_from_older_normalization_code_is_normalized_again`.

## Genotyping-chip files (`input_formats`)

A raw download from 23andMe or AncestryDNA is a sample like a VCF (the maintainer, 2026-12-24: "at level of upstream
dependencies 23andme and other arrays should already be ok, but we need to add it to ui"). What was measured on real
files, and what a chip costs: [docs/CHIP_FILES.md](docs/CHIP_FILES.md).

- **One list of what the app takes**: `just_dna_pipelines.input_formats.accepted_formats()` (`GET /api/samples/formats`,
  the MCP's `list_input_formats`): every VCF layout just-vcf loads (`just_vcf.loaders.vcf.FORMATS`, kind `sequencing`),
  then `TESTED_CHIP_FORMATS` (`23andme`, `ancestrydna`, kind `chip`), each described by just-vcf's own spec. just-vcf
  loads more chip layouts (`just_vcf.LOADABLE_FORMATS`: FTDNA, Living DNA, Genes for Good, an Illumina final report, a
  23andMe layout without its preamble); one not in `TESTED_CHIP_FORMATS` is refused by name ("has not been run with
  yet") at upload and at normalization, until it has been run end to end here. Never add an id to the list untested.
- **Recognised by content, never by name** (`recognise`, through `just_vcf.sniff`, which reads through gzip and zip;
  remembered per file version). The name decides only whether a file is looked at (`is_candidate_name`: `.vcf`,
  `.vcf.gz`, and a chip's `.txt`, `.txt.gz`, `.zip`, lower case compared) and what the sample is called
  (`sample_stem`: the name without the suffix it was taken by; `annotation_runner.sample_name_from_vcf` is this). A
  VCF-named file is a sample on its name, as ever; a chip-named one only when its content is an accepted format
  (`is_sample_file`), so a `notes.txt` in an input folder is not listed as a genome. **Never write a second
  suffix list or a `.replace(".vcf", "")`**: every path asks `input_formats` (the API upload and the Reflex upload
  through `samples.store_upload`, `annotate PATH`, the MCP worker, both Zenodo imports through
  `resources.pick_record_file`, which takes a record's VCF first, else its largest chip-named file, and the Dagster
  discovery in `annotation/utils.py`, `sensors.py` and `assets.py`).
- **One sample, one file**: `store_upload` refuses `a.txt` where `a.vcf` already is that sample (`SampleExists`,
  whatever `replace` says). `NotASample`'s message is the sentence a person is shown.
- **Each listed sample says what it is**: `SampleInfo.input_format` (just-vcf's format id) and `input_kind`
  (`sequencing` | `chip`), from the facet record beside the parquet once normalized (`INPUT_FORMAT_KEY`,
  `INPUT_KIND_KEY`), else from the file's head; null when the content is none the app knows.
- **Normalization** (`normalization._chip_calls`; the module's docstring has the rules). A chip states no REF:
  `just_vcf.resolve_ref` reads it from the reference store, so **a chip needs `pipelines prepare-liftover` even on
  GRCh38**, and a GRCh37 export (every 23andMe v3 to v5 and AncestryDNA file) is then lifted like any GRCh37 file.
  **A genotype equal to the reference is a row**: `alt` is `""`, `GT` `0/0`, `genotype` the reference letter twice.
  That is the difference from a VCF of variants, and every consumer must take a row that is no variant: the
  engine's position join matches a module's reference row against it as `called` (no change needed there);
  `restoration.reference_genotype_expr` names such a row; `sample_qc` counts it as `reference_calls`, apart from
  the variants (`QC_VERSION` 2). Left out and counted in the record's `chip` block: no-calls (`--`, `0 0`),
  `I`/`D` indel codes (just-vcf reads them only with the chip's Illumina manifest, which is not shipped), rows on
  a contig the build's label cannot vouch for (**all mitochondrial rows of a 23andMe GRCh37 export**, upstream),
  rows a mixed-strand export withholds. Several probes at one position are one row when they agree, and none when
  they do not: those go to the dropped records with `filter` `CONFLICTING_PROBES_FILTER`, so coverage says read and
  not clear. A chip states no FILTER, so the `pass_filters` list is not applied to it; `min_depth` and `min_qual`
  judge only what a record states (`unstated_metrics`), and `kept_depth_unstated` / `kept_qual_unstated` then count
  every row. An ordinary VCF's three parquets are byte for byte what they were (measured on a 4.6M-record GRCh38
  genome and a GRCh37 one, before and after), and its facet record only gains `input_format` and `input_kind`.
- **An array callset is a chip whatever its container** (the review, 2026-12-25). A VCF that just-vcf reads as an
  array (`callset_type: array`: a chip export converted to VCF, by its header's `##source` or `##workflow_type`) is
  normalized as a VCF (it states REF and FILTER) and recorded `input_kind: chip`; `input_kind_of_record` lets
  `callset_type: array` win over an older record's `sequencing`. Without it such a file was restored and scored with
  restoration. **`NORMALIZATION_VERSION` is 8 for this**, so every sample is normalized once more.
- **What a chip file must not get past** (`_chip_calls`, each counted in the record's `chip` block): a half-call
  (`G-`) is no result, never one copy (`half_calls`); text that is no letter per copy (`00`, `NN`, lower case) is
  counted (`unreadable_genotypes`); rows just-vcf withholds on a mixed-strand file are taken out **before** the lift,
  which writes a call for any row it is given (`not_read.strand_withheld`); letters at a position where another
  probe reads an `I`/`D` code are set aside with the conflicting probes; one id at several positions is counted
  (`ids_at_several_positions`) and both rows stay. **A file whose letters do not fit its stated reference is
  refused** (`_refuse_off_reference`): over `MAX_HET_WITHOUT_REFERENCE_SHARE` (5 %) of heterozygous rows without the
  reference letter, or over `MAX_HOM_NON_REFERENCE_SHARE` (50 %) of rows two copies of another letter; the two real
  exports read 0 % and 18 %, a file shifted by one base about 70 % and more. Under 10 heterozygous rows or 20 rows
  nothing is judged. just-vcf's own strand check needs 200 heterozygous rows.
- **A chip-named upload is capped** (`samples.MAX_CHIP_UPLOAD_BYTES`, 200 MB; a VCF is not), and the Reflex handlers
  place an upload and list a folder in a thread, since a chip-named file's content is read there.
- **One letter where a file has one copy** (X and Y of a male file on 23andMe; AncestryDNA writes the same letter twice)
  stays one letter in the parquet, and meets a module's row by the rule below ("One copy is one statement").
- **Restoration is off** (`restoration.chip_refusal`, see "Reference-genotype restoration"), and coverage has two
  reasons for a chip: `not_on_chip` (the chip did not test the position, or gave no result there) and
  `reference_genotype` (the file reads the reference genotype and the module has no row for it, the norm on a
  ClinVar panel: such a row is never listed among the calls a module does not cover, `report_logic.uncovered_calls`;
  a chip's first report listed 18,459 of them).
- **The report** (`report_logic.chip_file_notes`, context `chip_file`): *How to read this report* says what a chip
  is in place of the paragraph on inferred results, an empty ClinVar panel says a chip never tested most of the
  panel, and the list of disease-causing variants in *At a glance* opens on a caution: **a chip is often wrong about
  rare variants** (on one person, of the pathogenic-panel rows two chips reported, most were absent from the same
  person's whole genome). `compare_report.sample_facts` says "genotyping chip" in a person's column head.
- **Polygenic scores** (`module_prs.restores_reference`, `chip_percentile`): a chip is scored with
  `reference_restoration=False` (restored, a score's untested variants read as the person's reference genotypes at
  a match rate near 100 %), and a row under `CHIP_PERCENTILE_MIN_MATCH` (just-prs's `COVERAGE_TIERS["reliable"]`,
  0.9) keeps its match rate and has no percentile, z-score or placed sum (`partial_score` keeps the raw one), with
  the caveat as its reason; from the bound up it is marked approximate. just-prs alone marked a chip's percentile
  reliable from a third of a score's variants, and it was then as far as 79 points from the genome's. just-prs has an
  array path of its own (`just_prs.array_scoring.compute_array_prs`: LD proxies, MAF fill); it is not wired.
  The Reflex PRS tab reads the record too (`_parquet_is_chip`): a chip is never restored there whatever the
  WGS/array toggle says, and each of its rows passes the same rule (`state._chip_tab_row`) when computed and when a
  saved one is restored. **The report applies the rule where it reads the tab's checkpoint**
  (`report_logic.load_prs_results` through `module_prs.chip_rows`), so rows saved before the rule are covered;
  `variants_share` reads either writer's row (the tab's `match_rate` is a percentage, the report's a share).
- **A gene pair read from a chip keeps its call and ends with what a chip is** (`phenotype_section.html.j2`
  `chip_note`, `gene.from_chip` from `chip_file_notes`; *At a glance* tags it): one probe per position, no read
  depth, a single position sometimes misread, a lab test confirms. One real AncestryDNA file read rs429358 T/T where
  the person's genome and 23andMe file read C/T, and its report said the reference APOE pair with no caveat.
  **"No tested change found" is never said from a chip that lacks one of the gene's positions**
  (`call_gene(absent_untested=True)`, from `context.chip_refused`: `tested_change_found` is then None, the call
  stands, and the note says how many positions gave no result). On a chip nothing is assumed, so a chip-read pair
  carries the chip note and never the *partly inferred* mark; a position it lacks reads `not_on_chip` in the
  caller's own evidence (`phenotype_caller._unread_reasons`), worded in `site_reading`.
- **Ancestry**: just-prs's superpopulation call and the fine-population placement answer `not_assessed` for a chip
  (10 to 14 % of their panel's sites), with the reason; the fine placement asks `chip_refusal` itself
  (`fine.read_panel_dosage`), so a chip listing 40 % of a panel's sites is still no whole genome; the gnomAD mixture is computed from the markers the file
  lists through the truncated likelihood, with a note naming the chip.
- Tests: `just-dna-pipelines/tests/test_chip_input.py` on `tests/chip_files.py` (synthetic 23andMe and AncestryDNA
  exports on a two-assembly reference, the letters and target positions read off the construction),
  `tests/test_api.py` ("Genotyping-chip exports as samples"). Each fencing test was shown failing without its code.
  The fixture holds genotypes that are their own complement (A/T, C/G) on both strands and a mixed-strand file
  (`mixed_strand_rows`).
- **A chip beside the indel respelling** (`indel_spelling`): a chip's `I`/`D` rows are left out and its reference
  rows have no ALT, so neither is an indel record, and a module's indel site beside them reads `not_on_chip`, never
  a respelled row or `nearby_indel_unresolved`. An array VCF's own indel records are read as any VCF's are (a
  shifted spelling is respelled and `called`), and its other sites stay `not_on_chip`: `chip_refused` turns
  restoration off, so `seen_elsewhere` has nothing to block there. In `site_coverage` a respelled site is never
  counted as `reference_genotype`. Tests: `test_chip_input.py`, `test_indel_respelling.py`
  (`TestAnArrayCallsetWithAShiftedIndel`), and `tests/test_chip_prs_tab.py` for the tab's rows.

## Dagster pipeline

Architecture and troubleshooting: [docs/DAGSTER_GUIDE.md](docs/DAGSTER_GUIDE.md); first-run config:
[docs/CLEAN_SETUP.md](docs/CLEAN_SETUP.md).

Jobs: `normalize_vcf_job` (auto on upload, download and Zenodo import, in both UIs), `annotate_and_report_job` (default: normalize → HF modules
→ report), `annotate_all_job` (adds Ensembl DuckDB), `annotate_ensembl_only_job`,
`predict_variant_effects_job` (prediction models, see "Predictions"), `compare_samples_job` (a report for several
samples, see "Cohorts"), and `score_prs_job`, `compute_ancestry_job`, `estimate_kinship_job`, `export_vcf_job`,
`build_module_job` (see "MCP server", "Every heavy job is a Dagster run"). Ensembl assets
(`user_annotated_vcf`, `user_annotated_vcf_duckdb`) **must** depend on `user_vcf_normalized` and take
`normalized_parquet=`; never re-read the raw VCF.

**What a report shows is an asset the report depends on** (Anton, 2026-12-28, after seven people's comparison came out
without its Ancestry tab: "stuff like ancestry should be in dagster assets, so it cannot be 'we forgot' as DAG is
computed and cached"). Every job that writes a report selects `user_ancestry`; its current answers are reused, and an
error there is logged and costs the tab, never the report. A comparison brings each sample's ancestry up to date
first (`ancestry_assets.bring_ancestry_up_to_date`). Tests: `just-dna-pipelines/tests/test_report_ancestry_dependency.py`.

**Mandatory in every asset and job:**

```python
from just_dna_pipelines.runtime import resource_tracker
from just_dna_pipelines.annotation.utils import resource_summary_hook

with resource_tracker("my_asset", context=context):   # context= or no UI charts
    ...
my_job = define_asset_job(name="my_job", selection=..., hooks={resource_summary_hook})  # a set
```

Its *Peak RAM* is the largest resident set while the block ran: the OS high-water mark (`ru_maxrss`, `peak_wset` on
Windows) when the block set the process's record, else the largest of readings every `RSS_SAMPLE_INTERVAL_SEC`
(0.2 s), which can miss a shorter spike. It was the larger of the two ends, so a step that peaked and freed read as
small. Tests: `just-dna-pipelines/tests/test_resource_tracker.py`.

### Patterns

- Software-defined assets over ops; every asset in `Definitions(assets=[...])`.
- IO managers: reference data → `annotation_cache_io_manager` (`~/.cache/just-dna-pipelines/`); user
  data → `user_asset_io_manager` (`data/output/users/{user}/`). `pl.LazyFrame` assets use
  `PolarsParquetIOManager`; `Path` assets add `"dagster/column_schema": polars_schema_to_table_schema(path)`.
- `sink_parquet`, never `.collect().write_parquet()` on large data. DuckDB for big joins with
  `memory_limit` and `temp_directory`. Limit parallelism with `op_tags={"dagster/concurrency_key": …}`.
- **DuckDB spills beside the run's output, never into `/tmp` by default** (`configs.duckdb_temp_dir`, through
  `configure_duckdb_for_memory_efficiency(..., spill_beside=)`): a hidden `.duckdb_spill_*` folder per connection,
  removed once it closes (`remove_duckdb_temp_dir`). `/tmp` is RAM on many Linux desktops, so a spill there spent the
  memory the cap saves. A temp folder the environment names (`TMPDIR`, a Slurm job's scratch) wins; a configured
  `temp_directory` is used as it is and never removed. Tests: `test_duckdb_sizing.py`, and in
  `test_ensembl_groups.py` the real join under a cap that must spill.
- Validation via `@asset_check`, selected with `AssetSelection.checks_for_assets(...)`.
- Dynamic partitions: discovery asset calls `context.instance.add_dynamic_partitions(PARTS.name, keys)`;
  partitioned assets read `context.partition_key`.
- **Ensembl cache**: the enricher's `ensembl` lane, `ensembl_variations/data/homo_sapiens-chr*.parquet`
  beside its `manifest.json` and pull record. `ensembl_annotations` calls `download.ensure_snapshot`, which
  attests each file against the manifest and refetches a truncated one; never put a second downloader in
  front of it (see "Our own Ensembl downloader is gone"). Readers glob `*.parquet`, never the bare
  directory.
- **polars-bio**: VCFs are read through just-vcf (`normalization.normalize_vcf`); nothing here calls
  `scan_vcf` itself, and no path reads a raw VCF past normalization. Don't read PGEN with it (a hardcoded 512 MB `max_companion_bytes` cap refuses
  the PGS Catalog `.pvar.zst`, polars-bio#453); just-prs stays on `pgenlib`. `pb.write_vcf` writes
  `INFO=.` unless `pb.set_source_metadata(df, format="vcf", header={"info_fields": {...}})` registers each
  field first (`number`, `type`, `description`), and it needs all 8 core columns with `start`/`end` as
  `UInt32` (fill `end = start + 1`, `qual = None`, `filter = "."`).
- **fsspec over HTTP passes `client_kwargs={"trust_env": True}`**: aiohttp otherwise ignores
  `http_proxy`/`https_proxy`, and behind a proxy every read fails as `FileNotFoundError` (the GIAB mask on the
  cluster, 2026-11-30). A library's own reads take it from `runtime.honour_proxy_in_fsspec`, which `load_env()` calls; one
  just-prs catalog serves the whole process (`prs_files.shared_catalog`), never a new one per person. Tests:
  `just-dna-pipelines/tests/test_http_proxy.py`, `test_prs_files_catalog.py`.
- **Never `huggingface_hub.snapshot_download`** (duplicates into the HF blob store). Use
  `HfFileSystem(token=get_token())` and `fs.get(remote, local)` file by file.

### Dagster 1.13 API facts

- No `get_dagster_context()`: pass `context`. `context.log.info()` takes no `metadata=`; use
  `context.add_output_metadata()`.
- Run events: `instance.all_logs(run_id, of_type=...)`, not `EventRecordsFilter(run_ids=...)`. Use
  `EventLogEntry.asset_materialization`.
- Timestamps live on `RunRecord` (`instance.get_run_records()`: `start_time`, `end_time`), not
  `DagsterRun`.
- Partition via tags: `create_run_for_job(..., tags={"dagster/partition": pk})`.
- Asset job run config uses the `"ops"` key, not `"assets"`.
- `defs.resolve_job_def(name)`, `defs.resolve_all_asset_specs()`. The `dagster job execute` CLI is out.
- Same `DAGSTER_HOME` for UI and execution.

### Running jobs from the web UI

1. Create the run, then try the daemon, both in a compute worker: `await run_in_compute(create_webui_run, …)`
   then `submit_or_discard_run(run_id)` (`webui.dagster_runs`), which returns `(ok, error)` and deletes the
   placeholder run when the daemon refuses.
2. On failure (usually "External pipeline origin must be set"), run the job in a **spawned child** via
   `webui.compute.jobs` (`submit_job` / `await_job`, see `execute_job_with_run_discovery`). Never run
   `execute_in_process` in the ASGI process or its threads.
3. Track in-flight runs in `UploadState._active_inproc_runs` so shutdown can cancel them; server start
   deletes orphaned `NOT_STARTED` runs once, in a compute worker (`app._delete_orphaned_runs`; it used to run
   on every page load, where it could delete a run another tab had just created). The same worker ends the runs whose process is gone (`end_runs_of_dead_processes`). By hand:
   `uv run pipelines cleanup-runs [--dry-run]`, safe while runs are going on; `--never-started` also cancels
   `NOT_STARTED` and `QUEUED` ones, after asking. Fallback runs cannot be re-executed from the Dagster UI.
   **Event-log size is bounded by `uv run pipelines prune-dagster-history`, not by `cleanup-runs`.**
   `report_runless_asset_event` writes rows with an empty `run_id`, so `delete_run` never reaches them
   and `SqliteEventLogStorage` also mirrors them into a stray `history/runs/.db`. Before #35 the PRS
   checkpoint put the whole results table in each one (~10 MB per compute, 30 GB in total); the rows
   are a file now, but the events still accumulate. The prune keeps the newest runless materialization
   per `(asset_key, partition)` (the one the restore path reads), drops the rest and vacuums. It keeps
   every run unless given `--max-age-days`: a deleted run takes its materializations, so the sample
   reads as only uploaded (status, `normalized_parquet_is_current`) and is normalized again. With
   Dagster running (port listener or `find_dagster_instance_pids`) it prunes rows anyway but defers file
   removals and the vacuum (unlinking a database the daemon holds open frees nothing). Orphaned per-run
   databases are judged by `get_run_by_id`, never by membership of one page of `get_run_records`. It
   opens the instance from its directory and never sets `DAGSTER_HOME`. Weekly cron wrapper:
   `scripts/prune_dagster_history.sh`. Tests: `tests/test_dagster_maintenance.py`.
4. Button state is **per file** (`selected_file_is_running`), never a global `self.running`.

CLI tools may call `job_def.execute_in_process(run_config=..., instance=..., tags=...)` directly, after
adding the dynamic partition if missing.

Anti-patterns: silently falling back to the raw VCF when the normalized parquet is missing (show an
error or a prominent banner); `asyncio.to_thread` with Dagster objects (pyo3 panic `Cannot drop pointer
into Python heap`); run config for unselected assets (validation error); suspended jobs holding DuckDB
file locks; hardcoded asset names (use `defs.resolve_all_asset_specs()`).

## Process model and fork safety (mandatory)

**Never `fork()` a process that has used Polars, polars-bio or DuckDB.** The child inherits the Rayon
pool's latches without its threads and the next parallel op hangs forever, GIL released, SIGKILL only.
Write-up: [docs/GRANIAN_POLARS_FORK_DEADLOCK.md](docs/GRANIAN_POLARS_FORK_DEADLOCK.md).

- `serve()` calls `webui.forksafety.apply_process_model_guards()` **before importing reflex** (pins
  Granian, forces `spawn`, unmutes the fork warning, installs a fork tripwire). Do not remove or reorder.
- All `multiprocessing` passes `multiprocessing.get_context("spawn")` explicitly. Every entry point is
  `__main__`-guarded.
- `POLARS_MAX_THREADS=1` does not help. `run_in_executor` does not make native work safe (pools are
  process-global); use it for blocking I/O only.
- All Polars / DuckDB / polars-bio / Dagster work goes through `webui.compute` (`pool` for short queries,
  `jobs` for runs). The ASGI process only marshals.
- **Grid pages must be O(page)**: sort once to a temp parquet, then slice (a multi-key
  `sort().slice()` re-sorts the whole frame per click). The sort artifact's name includes the source
  path, not just the state class.
- **The serve watchdog** (`webui.serve_watchdog`, a child of `serve`) kills the whole tree when `/ping` stops
  answering, skipping its own pid, and only after `SERVE_HEALTH_FAIL_LIMIT` (6) probes of `SERVE_HEALTH_TIMEOUT`
  (10 s): with 2 of 5 s, a 15 s stall killed a working demo server, and killing itself first left Dagster's code
  server without its parent, so its location stayed dead (whale, 2026-12-15). Tests: `tests/test_serve_watchdog.py`.
- **Ctrl+C**: importing Polars installs a SIGINT handler with `SA_RESTART`, so a blocking `proc.wait()`
  never sees `KeyboardInterrupt`. Call `just_dna_lite.process.install_launcher_signal_handlers` before
  any wait on a child (first signal interrupts, second force-kills; SIGTERM and Ctrl+Z share the path).
  Tests: `tests/test_launcher_shutdown.py`, `tests/test_process_shutdown.py`.

## Reflex UI

Visual design: [docs/DESIGN.md](docs/DESIGN.md) ("chunky and tactile", Fomantic classes, flexbox
layouts, icons ≥2rem, semantic colours `success`/`error`/`info` for benign/pathogenic/VUS).

**Verify UI changes**: watch the running app's terminal for `ImportError`, `AttributeError`,
`Invalid icon tag` or tracebacks during compile, wait for "Compiling: 100%", then check
http://localhost:3000 renders and responds. `Killing worker-0 after it refused to gracefully stop`
during hot reload is harmless. After PRS/Compare changes, restart: hot reload can pair old
`annotate.py` with new state.

### Rules

- **Anything over ~1 s is `@rx.event(background=True)`** with brief `async with self:` blocks and the
  work in a pure function off the state lock; snapshot the inputs into locals in the first block. A
  `yield` generator holds the lock for its whole run and freezes the UI. `@rx.background` does not exist.
  **`background=True` releases the state lock, not the event loop:** a blocking call written between its
  awaits still freezes every client. `compute_selected_prs` was background yet held the loop 9.4 s on
  just-prs downloads, because steps added after the per-score executor ran inline; its setup now goes
  through `_prepare_prs_compute` in the executor and its checkpoint through the compute pool. **No
  Dagster call runs in the ASGI process**: reads are `webui.dagster_reads` (page load, sample state,
  output staleness, run polls and logs, which job an analysis needs), writes `webui.dagster_runs`
  (register a sample, create a run, submit or discard it) and `webui.prs_checkpoint.*_in_worker`, all
  through `await run_in_compute(...)` with plain values in and out. A non-background handler may await
  it too: the loop is free while only its own session waits. A sync handler that needs Dagster returns
  an event that does (`refresh_output_files`, `save_metadata_to_dagster(False)`). Tests:
  `tests/test_dagster_off_loop.py`, `tests/test_dagster_runs_off_loop.py` (a loop ticker must not stall
  0.2 s while the worker runs).
  **A page load sends the sample list before it reads Dagster**: `on_load` lists the files and returns
  `load_dashboard_snapshot`, which reads run history, statuses and builds in a worker and applies them after.
  Awaited inline, the list came ~6 s late after a server start, and "Try a public genome" offered an imported
  genome again. Tests: `tests/test_dashboard_list_first.py`.
- **A long loop never rebuilds a growing table on every step.** `compute_selected_prs` republishes its results
  table and trait summary through `prs_publish_due` (at least 3 s apart, and four times the last republish's
  cost): both run on the event loop with the state locked, and one trait summary costs 0.4 s at 61 results, 1.35 s
  at 632. The larger stalls were the same summary rebuilt when a genome opened or the tab changed (next item).
  Tests: `tests/test_prs_publish_pace.py`.
- **PRS results views are built in worker processes** (`PRSState._publish_prs_views` → `webui.compute.prs_views`,
  two workers started with the server because importing `webui.state` takes ~8 s): prs-ui's `_build_prs_results_grid`
  and `build_trait_summary` run on a fresh, unregistered `PRSState` given the live one's plain fields
  (`_prs_view_values`), and the reassigned fields are applied under the lock only if `_prs_view_generation` still
  matches, each only if the visitor did not change it meanwhile. The table first, the summary after, with a notice
  (`prs_summary_building`); finished builds are remembered by their inputs, so the next visitor gets them at once.
  Restoring a checkpoint, a run's republish, the tab switch and an all-computed run go through it; prs-ui's own
  setting handlers (grouping, quality, population) still build on the loop. **Never in a thread of the web process**:
  that version (f3d8eed) hung whale for 85 s until the watchdog killed it (cause unproven: GIL contention or Polars in
  a new thread). Measured on 4 cores with 220 saved scores: the longest pause 39 s before, 0.5 s now; on just-prs
  0.11 the summary itself takes ~25 s (0.12 makes it ~1 s). **Judge a freeze fix on the rendered page, not on /ping
  alone**: a build that shows nothing also pings well. The page bench does both (`scripts/ui_bench/bench.py`,
  [docs/UI_BENCH.md](docs/UI_BENCH.md): steps in headless Chromium, the slowest `/ping` per step, exit 4 when the page
  never showed its `--ready` text, `--max-ping` failing a pause that ends in an answer; `tests/test_ui_bench.py`).
  **No commit is named for the live demo before `scripts/ui_bench/live_check.py` exits 0** on it (desk #881): the
  site's saved scores and their tag against the tree's `READABLE_FORMATS` and `REVIEWED_LIBRARIES`, read back by its
  own code, then the PRS tab on 4 cores until its built grid shows and its summary notice is gone, under an 8 s ping
  limit (`docs/UI_BENCH.md`; `tests/test_live_check.py`).
  Ancestry detection sets `selected_ancestry` itself, never through
  prs-ui's `set_selected_ancestry`, which rebuilds the summary on the loop even for the same ancestry. The catalog's
  caches are warmed at server start (`state.warm_prs_catalog`) in the web process and in each worker. Tests:
  `tests/test_prs_views_off_loop.py`.
- **Upload / select-file handlers return `list[EventSpec]`, never `yield` them.** Reflex 0.9 marks the
  generator's `EventFuture` done when it exhausts, and a yielded EventSpec re-dispatched after that
  raises `Cannot add a child to an EventFuture that is already done`. Same rule as `poll_run_status`.
- **Icons**: use `fomantic_icon()` from `webui.components.layout`, not `rx.icon()`. Names must be static
  strings (switch with `rx.match`). Fomantic names are space-separated (`arrow up`); the helper maps
  common hyphenated Lucide names, in the order `circle-check`, `heart-pulse` (never underscores).
- Reactive styling via `rx.cond`, never a Python `if`. `class_name`, never `class`.
- `rx.foreach` dict values are `Any`: cast with `.to(int)` / `.to(bool)`.
- Per-row UI state (e.g. a busy button) is a bool stamped on the row (`item["busy"].to(bool)`), not a
  comparison of a global var to the item. Don't blanket `disabled=` primary buttons (looks pressed).
- `_underscore` vars never reach the client: a remount `key=` must be public (`form_key`,
  `agent_input_key`). Reset uploads with `rx.clear_selected_files(...)` and don't debounce those
  setters.
- **Reflex 0.10 state classes**: `State._var` read on the class returns its `Field`, so passing it to
  a component raises `TypeError … Field … LiteralVar` at compile, and `State._var[k] = v` breaks. A
  process-wide value shared by every session (`UploadState._active_inproc_runs`) is a `ClassVar`.
  Assigning a var through the class (`State.x = …`, `monkeypatch.setattr(State, "x", …)`) raises:
  use `State.__fields__["x"].set_default(…)`. `backend_vars` and
  `reflex_base.utils.types.is_backend_base_variable` are gone: `get_fields()` lists every var,
  `base_vars` only the ones that reach the client.
- **Reflex 0.11**: `deploy_url` defaults to `None`, and in prod mode the backend then sends no CORS
  headers and Socket.IO accepts only its own origin. `serve` exports `REFLEX_DEPLOY_URL` from
  `DEPLOY_URL`/`PUBLIC_APP_URL` (an explicit one wins), because behind a TLS-terminating proxy the backend
  sees `http://` while the browser sends `https://`. Read `config.frontend_url`, never `deploy_url`.
  `@rx.event` returns an `EventHandler`: stack other decorators *below* it. A `set[T]` state var is a
  `SetVar` (call `.to_array()` to index it). In dev, a handler blocking the loop over 0.2 s is named in a
  warning; treat it as the "anything over ~1 s is background" rule firing early. That warning is one line
  (handler and our `file:line`): `webui.log_filters` cuts the stack Reflex appends, since a warning never
  prints a traceback (`tests/test_log_filters.py` runs the real monitor). `rx.foreach` warns on an
  index-keyed item with `on_mount`/hooks: give it `key=`.
- **Reflex 0.12** (taken 2026-12-11): a background task gets the state itself, and writes outside
  `async with self` raise `ImmutableStateError` (no `StateProxy`); two mixins declaring a var of one name
  raise `MixinVarNameConflictError` at class creation (declare it on the combining state); form data comes
  from each control's `name` only; Reflex uses `httpx2` (`local_llm` already does); the client token travels
  in the Socket.IO auth payload, with an HttpOnly session cookie from `POST /_reflex/session`, so a reverse
  proxy forwards all of `/_reflex/`. The blocked-loop warning's stack now starts at "Stack when the threshold
  was reached" (`log_filters.STACK_MARKER`).
- Fomantic: segments, buttons, labels, dividers, messages and `top attached tabular menu` +
  `bottom attached segment` tabs (state-toggled `active item`, content via `rx.match`) work. `ui grid`,
  `ui fixed menu` and accordions don't: use flexbox. Checkboxes need the Fomantic
  `div.ui.checkbox > input + label` structure, not `rx.checkbox`.
- **Prerendering must work under Node**: prod runs Node and needs the HTML for crawlers and link
  previews, so turning SSR off is not a fix. `@mui/x-data-grid` imports its own `.css`; Vite leaves
  `node_modules` external in the SSR bundle, and Node's ESM loader refuses the import
  (`ERR_UNKNOWN_FILE_EXTENSION`), so the server bundle fails and every route prerenders as a 500
  ("Prerender: Request failed for /"). `webui.vite_ssr.SsrBundleMuiPlugin` (in `rxconfig.plugins`) patches
  the generated `vite.config.js` with `ssr.noExternal: [/^@mui\//]`, so Vite bundles MUI and its CSS
  import at build time. Reproduce with a user-local Node from the `nodejs-wheel-binaries` wheel on PATH
  and `REFLEX_SSR=true uv run reflex export --frontend-only --no-zip --ssr`. The old bun-only gate is gone.
- Custom routes: pass a FastAPI app as `rx.App(api_transformer=api)`. They are served by the **backend**
  only. Never hardcode port 8000: `webui.run` picks a free port into `API_URL` / `REFLEX_BACKEND_PORT`;
  `webui/deployment_urls.py` builds the browser URL (`PUBLIC_BACKEND_URL` overrides `API_URL`);
  `backend_api_url` never returns `""`.

## Predictions (`just_dna_pipelines.predictions`)

Genome prediction models score a sample's variants and write a **separate** report (never merged into the
annotation report). `predictions/models.py` is the list of models, one `PredictionModel` entry each
(HF repo pinned to a commit, files, window, licence, **heads**, measured seconds per variant). Two entries
(`REGISTERED_MODELS`), both CC BY-NC 4.0, Anton Kulaga, intermediate checkpoints:

| entry | repository | step | heads | state |
|---|---|---|---|---|
| `KRONGENOME_64BP_10X6H` | `just-dna-seq/KronGenome-64bp-10x6h` | 320,000 | `x_splice`, `x_dnase` | **the default** (D12) |
| `KRONGENOME_F` | `just-dna-seq/KronGenome-F-1Mb` | 96,000 | `x_splice`, `x_dnase`, `ntv3` | superseded, still runs |

**D12 (`docs/DECISIONS.md`, 2026-12-25): KronGenome F is no longer the platform's model.** The default is
KronGenome 64bp 10x6h (id `krongenome_64bp_10x6h`, files `krongenome_64bp_10x6h_variant_effects*`; "10x6h"
is in both because the organisation holds a second 64-base model), pinned at `67f59d4b`, 59.4 M parameters,
in the [KronGenome collection](https://huggingface.co/collections/just-dna-seq/krongenome-6b2e90306769c17fe3c3ae93).
F stays registered so its reports are still recognised and it can still be chosen. **No benchmark figure of
the new model goes into its card, summary or report until the maintainer approves one.**

- **Offered means published.** `PREDICTION_MODELS` (what pickers, the API, `is_prediction_report` and a run read)
  holds only entries whose `revision` is a full 40-character commit sha (`is_published`); `UNPUBLISHED_REVISION`,
  a branch name or a typo is not one. An unpublished id is refused with `unpublished_reason` by
  `get_prediction_model` (`ModelNotPublishedError`), `model_refusal` (the API's 400, the CLI's exit 1) and
  `ensure_model_files` / `model_dir`, before HuggingFace is asked anything. Never invent a revision: a model
  whose repository does not exist yet is written with `UNPUBLISHED_REVISION` (how the 64-base model sat here
  for a day).
- **The default is one line**, `DEFAULT_PREDICTION_MODEL = KRONGENOME_64BP_10X6H.id` in `models.py`. The
  module refuses to load with an unpublished default (`require_runnable_default`). KronGenome F names its
  successor in `superseded_by`, so `is_superseded` marks it (a *Superseded* label on its card, the API's
  `superseded`, `predict models`); it stays in the list and still runs.
- **A model declares its heads, and nothing is shown for a head it lacks.** `heads` are the graph's output
  names. `ModelSession(path, outputs=model.heads)` asks the graph for those outputs by name and no others
  (KronGenome 64bp 10x6h's graph has 18; the 16 it never reads are listed above its entry, and `x_dnase196b`
  or `x_spl216` are not the heads), and a declared head the graph lacks stops the run naming both lists. The
  parquet's columns are `scoring.result_schema(model.heads)`: without `ntv3` there is no `top_tracks` column,
  never an empty or zero one. The report's track column, its legend and its technical line (`show_tracks`),
  the Reflex panel's opening sentence (`predictions_state.what_it_estimates`) and both UIs' time per variant
  (`cost_text`, the API's `seconds_per_variant`) follow the chosen model. Splice and DNase are required of
  every model (`REQUIRED_HEADS`: the ranking reads them). Text about how well a model's scores hold is its own
  `evidence_note` (F's ClinVar AUROC; 64bp's "trained on 1 Mb of context, run here on 131,072 bases, so its
  scores here are somewhat lower than its benchmark figures"), never the template's.

- **How**: `predict_variant_effects_job` → `user_variant_effect_predictions` reads `user_vcf_normalized`,
  takes the variants the latest annotation run matched (called rows only, never `restored_hom_ref`), or every
  variant in a region of at most 1 Mb, capped (`DEFAULT_MAX_VARIANTS` = 5), and runs the ONNX graph on
  ONNX Runtime (CUDA when the install offers it, else CPU; the provider is recorded). Each SNV is two calls of
  one row: reference and alternate windows of a **fixed 131,072 bases**, variant at index 65,536. Scores:
  splice delta (max |Δp| of 4 splice channels within ±50 bp), DNase delta and top NTv3 tracks (log1p of the
  128-bp mean, alt minus ref; NTv3 only for a model with that head, restricted to human-sample tracks, the
  rest are other species).
- **Not on an Intel Mac**: ONNX Runtime publishes no macOS x86_64 wheel since 1.24, so the dependency carries the
  marker `sys_platform != 'darwin' or platform_machine != 'x86_64'` (required, the Intel DMG could not install: the
  installer trial, 2026-12-25), `scoring` imports it optionally, and `builds.prediction_refusal` ends on
  `predictions.runtime.runtime_refusal()`. Tests: `just-dna-pipelines/tests/test_prediction_runtime.py`.
- **SNV only.** Indels, mitochondrial sites (the graph fixes nuclear context), alleles the sample does not
  carry, a REF that differs from the FASTA, a window off the contig and rows past the cap stay in the output
  as `not_assessed` with a reason.
- **Files**: model files in `<JUST_DNA_PIPELINES_CACHE_DIR>/models/<repo>/<revision>/` (`HfFileSystem.get`
  file by file; `uv run pipelines predict fetch-model`), plus the session's optimized graph beside it
  (`model.optimized.ort<version>-<provider>.onnx`: building the session took ~6 minutes on a busy CPU, the
  saved graph loads in ~12 s). Outputs: `<sample>/krongenome_variant_effects.parquet` and `.json`, and
  `<sample>/reports/krongenome_variant_effects_<timestamp>.html`, which the Reports tab lists.
- **Reference FASTA is the `grch38_reference_fasta` asset** (unpartitioned, cache, in
  `predict_variant_effects_job`'s selection, so a run on a fresh machine fetches it before scoring). It uses
  `$JUST_DNA_REFERENCE_FASTA`, else `<cache>/reference/grch38/Homo_sapiens.GRCh38.dna.primary_assembly.fa`,
  which `reference.ensure_reference_fasta` fills from Ensembl's `.fa.gz`, uncompressed and indexed with pyfaidx
  (`pipelines predict fetch-reference` does the same). **Never read just-prs's reference-FASTA lane**: it is
  just-prs's precompute cache, filled only by a downloader needing pysam from its `reference` extra, so no
  normal install has it; looking there is what failed on a fresh machine. Read with pyfaidx (polars-bio's
  `scan_fasta` yields whole contigs, no indexed windows); contigs meet through `normalize_chrom`. The parquet's polars-bio `start` is the 1-based VCF POS (tested against GRCh38).
- **Cost**: on the 16-core desktop at nice 19 one row took 34 s quiet and 48 s under load (a batch of two:
  63 s / 86 s, but 5.7 GB peak against 3.3 GB, hence one row per call). About 1.5 minutes per SNV keeps the
  default cap near ten minutes (those are KronGenome F's figures). **KronGenome 64bp 10x6h, measured on 4 cores
  of a cluster node, 2026-12-25** (one SNV of the public genome, chr1:1363986 C>T, through `pipelines predict
  run`): 43 s to score it, 13 minutes to build the session the first time and 25 s to load it after, 7.3 GB at
  peak (8.8 GB during the first build); its builder gives 23 s a window. The fetched `model.onnx` is 687,578,017
  bytes, sha256 `92ff8cc1a1cddc53…`.
- **The session's thread pool is the process's CPU set when that is narrower than the machine**
  (`scoring.intra_op_threads`): ONNX Runtime sizes its pool from the machine's cores, so in a Slurm job on 4 of
  40 cores it started 40 threads on the 4, printed `pthread_setaffinity_np failed` for each, and the same SNV
  took 207 to 230 s instead of 43. An unrestricted machine is left to ONNX Runtime. Tests: `just-dna-pipelines/tests/test_predictions.py` (the real-model test is
  `slow` and skips without the cached model).
- **Web UI**: the **Run a prediction** panel, opened from the banner's *New analysis* menu (`state.RUN_PANELS`), never a tab (`webui/pages/predictions.py`, `webui/predictions_state.py`):
  model cards from the registry, variant set (analysis matches or a region), cap, Run. The run goes through
  Start Analysis's path (`create_webui_run` and `submit_or_discard_run` in a worker, then `execute_job_with_run_discovery`) and `UploadState`'s
  run list, so `selected_file_is_running` blocks a second run on the file either way. A sample whose parquet
  is not on GRCh38 is refused (`selected_build_unsupported`, `builds.build_refusal`); in immutable mode the Run control is hidden (a run holds a CPU for
  many minutes). Its reports are linked in the panel and listed in the Reports tab under *Prediction reports* (`state.is_prediction_report`).
- Research model, not a clinical tool: the report says so, and that its scores are predictions.

## Ancestry models (`just_dna_pipelines.ancestry`)

Six models read a sample's ancestry (RM23; what each answer means and how it was measured:
[docs/ANCESTRY.md](docs/ANCESTRY.md)). `ancestry/models.py` is the list, one `AncestryModel` entry each (title,
description, kind `population`, `mixture` or `share` (one number with its interval: `neanderthal_share`,
`ancestry/neanderthal.py`, docs/ancestry/neanderthal_share.md), groups with a reader's name, reference, artefacts with size and
SHA-256, caveats); a new model is an entry plus its function in `compute.RUNNERS`. Each group also has a
`short_name` (at most 30 characters, a list row's words; left out, the name) and `lat` / `lon` (the fine model's
sampling places from the IGSR population table, `models.FINE_COORDINATES` with its three rules; null for every
group that is not a place and for a sample collected in another country than its name describes), and each model
a `headline` (at most 160 characters, one short sentence that stays visible when its text folds; a field of its
own, not required to be a caveat). **A mixture's `reading` is longer than its headline and is never hidden or
folded**: `MIXTURE_READING` keeps its reason (gnomAD has eight coarse groups, and a person from a population it
lacks is fitted as a mixture of the nearest ones: the maintainer's condition for showing a mixture), and
`ANCIENT_READING` says the shares are rough and 5 to 10 points from other methods, because the interval beside a
share is only the method's own 3 points. The report shows the reading beside every person's shares
(`ancestry_report._mixture_answer`) and leaves it out of the folded caveats. Results' `ranked` and `shares` rows
carry `short_name`. A point (`lat`, `lon`) is where the reference people were sampled: CLM is pinned at Medellin,
and ACB and ASW have none, as the samples collected abroad have none (a diaspora's sampling place reads as an
origin on a map). **`coarse_shares`** on a gnomAD result is the continental view (`compute.coarse_shares`): the
groups sharing a `region` in the registry (nfe, fin, asj are `EUR`) added into one entry, the others each their
own, the interval from the bootstrap draws summed per draw (`mixture.Estimate.bootstrap_draws`; **the one source of
the European sum**: the report's `merged_shares` reads it and adds the three up itself only for a result stored
without the field, and so does the tab's `mergedShares`), never from the
ends added. `ModelState.stale_reason` is `file` or `model`, and the report words the two apart.

**`european_population` is the default population model for a European genome** (D14, Anton, 2026-12-25: "make it
default … provide details for each model (maybe foldable)"; `ancestry/european.py`, built by `european_build.py`
through `pipelines ancestry build-european-model DATA_DIR`): a naive-Bayes classifier with a beta-binomial
likelihood over 185,292 pruned sites, 11 European classes from 752 genomes, counts shrunk toward the classes' mean
with a prior worth 60 alleles, one temperature (158.5) fitted on scores that leave each person out of their class
**and of the prior mean** (leaving them in the mean leaked: 0.979 where the exact figure is 0.920). The class
learned from 96 public Ukrainian genomes is served as `eastern_european`, "Eastern European (Ukrainian reference)",
never "Ukrainian": Belarusians, Lithuanians, Czechs, Croatians and most Russians tested were all placed in it.
**Every result carries a `reading`, shown beside it and never folded** (`models.european_reading`): the leading
group's own sentence saying who else is placed there (`EUROPEAN_GROUP_READINGS`: a Tuscan lead is where Greeks,
Moldavians and the Gagauz land), that a lead under 0.7 is weak, and that one group is named, never a mixture;
`confidence_words` is weak / fair / strong by `EUROPEAN_CONFIDENCE` (21 of 51, 134 of 151, 535 of 550 leads right
when held out). A page draws no map dot for this model's groups.
**Five gates, each a `not_assessed` with its reason** (`compute.run_european_population`): the stored continental
call is EUR at 0.8 or more (`continental_gate`); **the gnomAD mixture reads the genome as European**
(`compute.european_gate`, the ancient mixture's gate, one function with each model's `why`: the continental call
has no Middle Eastern group, and 119 of 120 Druze, Palestinian and Bedouin panel people led "Tuscan" at 0.96 to
1.00 without it; `requires` runs both first; measured 2026-12-26, docs/ANCESTRY.md "The gate by the gnomAD
mixture, measured for the European model": it refuses all 157 Middle Eastern panel people and every simulated child
of a non-European parent, and also the model's own 15 Adygei reference people, 1 of 107 Spanish ones, all 16 Komi
and 3 of 7 Greeks from Macedonia, and keeps a simulated person with one Druze grandparent); restoration is on for the file (`european.read_sample` asks
`mixture.read_sample` and `likelihood_inputs("restore")`, never a second copy of the rules: a chip, an exome, a
lifted file, a gVCF and an unknown build are refused there); the hard-region map was applied (without it, no
answer: that reading was not measured); and 75 % of the sites are read (`european.MIN_SITE_SHARE`, measured by
removing sites). **Never read the listed sites only** for this model: they are the non-reference ones, and the
answer changes (`listed_only_copies` exists for the test that shows it). **A record that read other models'
answers keeps their digests** (`ModelRecord.read_from`, `results.inputs_current`): when the continental call or
the mixture is stored anew with another answer, it is stale (`stale_reason: "inputs"`) and the next run computes it
again. `fine_population` stays as it is. **Every model carries `details`** (`ModelDetails`: `method`,
`training`, `validation`, `accuracy`, `fails_on`, one or two plain sentences each with the measured numbers or "not
measured", no internal codes: `test_every_model_has_details_in_plain_sentences_free_of_internal_codes` holds a new
model to it, and every figure the European model shows a reader must stand in docs/ANCESTRY.md), served on the
listing with `show_populations` (the leading group may head a page) and `default_for`.
A sample's state names its default population model (`SampleAncestry.default_population_model`,
`ModelState.default_for_sample`; `results.default_population_model` reads the stored continental call) **only where
this machine can run it** (`artefacts.can_run`; else `fine_population` with `default_population_reason`: the file
is `published=None` until the maintainer publishes it), and the report puts that model's block first where it has
an answer. Measurements on reference people are scripts, not app code: `scripts/ancestry/european_array_people.py`,
`european_gates_measure.py` (with `ancestry/plink_files.py`). Tests: `just-dna-pipelines/tests/test_ancestry_european.py`.

- **A published file is downloaded on a model's first run, never by the API's process.** `Artefact.published`
  (`repo_id`, `revision`, `path`; `models.published_as`) says where a file lies in the public dataset
  `just-dna-seq/ancestry-models` at one pinned commit (`PUBLISHED_REVISION`); None is "published nowhere" (the
  ancient panel, installed with `install-artefact`). `artefacts.fetch(model)` reads each missing file with
  `HfFileSystem.get` to a temporary name, checks size and SHA-256 against the entry and only then moves it into
  the cache; a mismatch raises `ArtefactMismatch` and removes the partial file, a failed download raises
  `FetchFailed`. `run_models(fetch_missing=True)` calls it; only `pipelines ancestry run` and
  `lite_mcp.ancestry_worker` pass that, and a failure there is `not_assessed` with the reason, not stored.
  `artefacts.is_downloadable` (not installed, every missing file published) is served as `downloadable` beside
  `installed` in the listing and in each model's state, and `can_run` (either) is what `ancestry_ops` asks before
  it starts a job. **Publishing a changed file means moving `PUBLISHED_REVISION` with the entry's size and hash**;
  a version bump that leaves the bytes alone (gnomad_mixture 2) needs nothing. `pipelines ancestry fetch [MODEL...]`
  fetches ahead of time. A test that runs a worker or `run_models(fetch_missing=True)` puts a stand-in in place of
  `artefacts.HfFileSystem` (`tests/test_api_ancestry.py`'s `Hub`, `just-dna-pipelines/tests/test_ancestry_fetch.py`),
  and one that spawns a real worker asks only for a model published nowhere: the child reads the real registry.

- **`superpopulation`** is `sample_ancestry.sample_ancestry` itself, reshaped (`compute.run_superpopulation`): the
  reports' call and its `sample_ancestry.json` are unchanged. It measures no distance, so its `distance` and
  `close_to_panel` are null.
- **`fine_population`** (`ancestry/fine.py`): the sample at the `hgdp_1kg` panel's sites, 30 axes (`DIM`), a
  distance-weighted vote of 20 neighbours in coordinates whitened by the within-population covariance, one
  temperature (`TEMPERATURE`, cross-fitted on real held-out projections). **Unknown sites are left out of the
  projection** (`project_dosage`, just-vcf's `project_restricted`); just-vcf's `project_samples` sets them to the
  panel's mean, which pulls a genome to the centre (leading population right for 0.12 of people at 60 % missing,
  0.84 with them left out). **Labels are merged when a genome is read** (`models.LABEL_MERGES`: CEU and GBR are
  `CEU_GBR`; HGDP's Yoruba, Japanese, Tuscan and Dai go to YRI, JPT, TSI, CDX), never by refitting: the model is
  fitted on the panel's own 73 labels, as it was measured. **`close_to_panel` is false beyond `CLOSE_DISTANCE`**
  (7.68: the 95th percentile of held-out panel people's distance to the nearest population centre); both public
  genomes are beyond it. Absent sites are read as just-prs reads them (`read_panel_dosage`, with its
  40 % whole-genome share), not by restoration; under `MIN_SITE_COVERAGE` no placement is made. **No Ukrainian
  class**: the one tried learned its cohort's processing (docs/ancestry/panel_classifier.md).
- **`gnomad_mixture`** (`ancestry/mixture.py`): supervised ADMIXTURE with gnomAD v4.1's frequencies fixed, eight
  groups, 250,292 markers. Absent markers go through `restoration.build_restoration_context` /
  `restorable_sites` as the engine's do; where restoration is refused for the file the listed markers are read
  through the truncated likelihood and the result says so (`absent_read_as`, `note`). **A share is "like gnomAD's
  group X", never evidence of that ancestry**: `models.MIXTURE_READING` is in the entry's caveats, every group's
  name and every result's `reading`; anything that shows a mixture shows it. Intervals (`intervals=True`, a block
  bootstrap, 8 to 17 minutes) are off by default.
- **Both mixtures leave out every marker inside the hard-region mask under `restore`, called or absent**
  (`mixture.read_sample` marks `in_hard_region`, `likelihood_inputs` drops it; the independent review, 2026-12-24).
  An absent marker there is never restored, so keeping the called ones kept carriers and dropped non-carriers, and
  missingness that depends on the genotype biased the gnomAD shares by about a point on both public genomes
  (`gnomad_mixture` is version 3 for it). The truncated reading keeps them: it conditions on carrying the allele.
  **When the mask cannot be loaded restoration runs without it, and the result says so**: `markers.hard_region_mask`
  is `false` (true: it ran; null: nothing was restored) and `note` carries `mixture.no_mask_note`; never let such a
  run look like a masked one. `markers.left_out_in_hard_regions` counts the called markers dropped. Still open: a
  called marker with no passing call within the flank is read, an absent one there is not.
- **`ancient_mixture`** (`ancestry/ancient.py`; the prototype's measurements: docs/ancestry/ancient_mixture.md):
  shares of Western hunter-gatherers, early farmers and Steppe herders (`whg`, `farmer`, `steppe`) from allele
  counts of 366 ancient people of AADR v62.0 at 166,087 transversion sites. **The estimator is least squares with
  each source's sampling variance subtracted** (`moment_fit`; a source's frequency rests on 33 to 150 alleles, and
  the gnomAD mixture's likelihood, which takes frequencies as exact, gave a wholly Steppe person 72 to 81 %):
  never swap in `mixture.fit_admixture` here. Its 200-draw block bootstrap takes two seconds, so `low` and `high`
  are always filled and `intervals=` changes nothing. `fit_verdict` turns the distance from the model (an F2-like
  distance over heterozygosity) into `fit`: `inside`; `edge` (a source's share or lower interval end under 0.01)
  is `computed` with `models.ANCIENT_EDGE_NOTE` in `note`; **`outside` (distance above `DISTANCE_LIMIT`, 0.06) is
  `not_assessed` with `models.ANCIENT_OUTSIDE_REASON`, and its `result` holds `fit`, `distance`, `distance_limit`
  and `markers` but no `shares`** (the one `not_assessed` record with a result: never show a share from it).
  **Where restoration is off for the file (a gVCF, an exome, a lifted file, no facet record) it is `not_assessed`**,
  never the truncated fallback the gnomAD mixture takes: only the biased estimator could run there and the check
  could not. Absent sites are read by `mixture.read_sample` itself, so both mixtures share the gates and the mask
  rule. Under `compute.MIN_ANCIENT_SITES` (50,000, chosen) nothing is given.
- **The ancient mixture has a second gate, `compute.european_gate`, and never answers without it.** Its distance
  cannot see a person whose parents come from two populations (the heterozygosity term cancels their difference:
  a child of a British and a Han parent scored 0.001 to 0.003, `inside`). So it reads the sample's current
  `gnomad_mixture` record: afr + amr + eas + sas at most `MAX_OUTSIDE_EUROPE_SHARE` (0.13) and mid at most
  `MAX_NEAR_EUROPE_SHARE` (0.30), read with `restore`; no such record is `not_assessed` naming the model to run.
  `AncestryModel.requires` makes a run compute that model first (`artefacts.with_required_models`, also what
  `ancestry_ops` lists in a job), and a stored ancient answer is not reused in a call that made the gnomAD
  answer anew. The limits are where 254 reference Europeans end (docs/ANCESTRY.md, "The European gate", with
  who still gets through: grandchildren of a Middle Eastern, Caucasian or Latin American person); do not tighten
  them without that table. `heterozygosity_excess` is reported, not a gate: it does not separate cleanly.
  `ANCIENT_OUTSIDE_REASON` names the misfit and its three measured causes, never "your genome is too different".
  A test that runs the ancient model end to end stores a gnomAD record first (`test_ancestry_ancient.py`'s
  `gnomad_says`).
- **Small download rules**: a `.downloading` file older than `artefacts.STALE_PARTIAL_SECONDS` is swept by the
  next fetch (a younger one may be in flight); a run with `fetch_missing` replaces an installed file of the right
  size and wrong bytes once; a file the dataset does not hold (404, a missing path) is said to be this app's
  fault, never "try again when online".
- **The ancient panel is built by `pipelines ancestry build-ancient-panel AADR_DIR`** (`ancestry/ancient_panel.py`)
  from the Poseidon packages named in `SOURCE_PACKAGES`: the 1240K `.bim` is GRCh37 and is lifted with the chain
  `prepare-liftover` fetches, each marker's `ref` is the GRCh38 base at the lifted position (the FASTA of `predict
  fetch-reference`), never a `.bim` column; A/T and C/G markers are dropped; the source people come from
  `SOURCE_DEFINITIONS`; **a pseudo-haploid person (no heterozygous site) counts one allele a site**, and the count
  of `alt` is taken from whichever `.bim` column holds that letter. The rebuild gave the registered file byte for
  byte (one minute, 2.5 GB). Before the panel is published the publications of its 366 people must be listed
  beside it (the AADR is CC0 and asks for them); that list is not compiled.
- **`ancestry.run_models(sample_dir, model_ids, species=, declared_build=, intervals=, force=)`** reads
  `user_vcf_normalized.parquet` only, refuses another species (`species.capability_refusal(.., "ancestry")`) and
  another build (`builds.build_refusal`) with every model `not_assessed` and nothing stored, and writes
  `<sample>/ancestry.json`: per model `{model, model_version, status: computed | not_assessed, reason,
  computed_at, normalized_file: {size, mtime}, seconds, result}`. A computed record is reused while the normalized
  file's size and mtime and the model's `version` are the same; a `not_assessed` one is stored for the reader and
  tried again. **Raise a model's `version` when the same file would now get another answer.** What this machine
  lacks (an artefact, the panel) is said and never stored. `results.sample_state` is the reader's view and
  computes nothing: `computed`, `not_assessed`, `not_computed`, `not_installed`, with `stale`.
- **Artefacts are not published.** They live under `<JUST_DNA_PIPELINES_CACHE_DIR>/ancestry/<model>/`
  (`ancestry/artefacts.py`), are put there by `pipelines ancestry install-artefact MODEL PATH` (matched by
  SHA-256 to the registry entry, never by name) and are hashed again before a run reads them. `pipelines ancestry
  build-fine-model` rebuilds `fine_population.npz` from the installed panel with fixed archive dates, so one
  machine gives one hash; after any change to `fit_fine_model` or `save_fine_model`, rebuild, put the new size
  and hash in the entry and raise its `version`. Publishing them is the maintainer's call.
- CLI: `pipelines ancestry models | run SAMPLE_DIR [-m MODEL] [--intervals] [--force] | show SAMPLE_DIR |
  install-artefact | build-fine-model | build-ancient-panel AADR_DIR | simulate-mixture`, registered in both apps.
- **HTTP API** (`just_dna_lite.api.ancestry`, `lite_mcp.ancestry_ops`): `GET /api/ancestry/models`; `GET` and
  `POST /api/samples/{user}/{sample}/ancestry`; the same on `/api/users/{user}/cohorts/{cohort_id}/ancestry`
  (each member as the sample route answers, in member order). A run is a job of kind `ancestry`
  (`jobs.create_ancestry_job`, `python -m just_dna_pipelines.lite_mcp.ancestry_worker`), one entry and one run of
  `compute_ancestry_job` per sample: a
  member of another species or whose file is not here is `skipped` with the reason, an unread file is read first, one that fails says why, a model that
  gave no answer is named in the entry, and any of these makes the job `partial`. A non-human sample's `GET` is
  200 with `species_refusal` and every model `not_assessed`, showing nothing stored. 400 for an unknown or
  not-installed model and a sample whose file is not here, 409 for a run on another species, 403 for any run on the public
  demo, which reads the `public` user only. Neither the routes nor the worker name a model: a new registry entry
  is served and run with no change to them.
- The report has no ancestry section and the MCP server no ancestry tool.
- Tests: `just-dna-pipelines/tests/test_ancestry.py` (a synthetic panel written by just-vcf's builder and a
  synthetic frequency table; the truth is the simulation's), `just-dna-pipelines/tests/test_ancestry_ancient.py`
  (the ancient estimator against the likelihood on sources as thin as the real ones, the fit verdicts, the panel
  build on a Poseidon package written by the test, and the hard-region rule of both mixtures on synthetic
  whole-genome files, with `restoration.MIN_WGS_SITES` lowered and the mask the test's own),
  `tests/test_ancestry_admixture.py` (the estimator),
  `tests/test_api_ancestry.py` (the routes and the worker, in process and spawned), `tests/test_gnomad_aims.py`
  (the marker builder, still a script).

## Relatedness and family labels (`just_dna_pipelines.kinship`, `family`)

How two samples are related is estimated from their normalized parquets and set against what a person labelled them
(RM29; Anton, 2026-12-24: "I DID ASK FOR RELATEDNESS FEATURE AND LABELS for it in samples"). What it is and the
measurements behind its bounds: [docs/KINSHIP.md](docs/KINSHIP.md). It is a check that files are whose they are said
to be and an estimate of relatedness, never a paternity test, and every place that shows it says so.

- **The estimator is KING-robust** (`kinship.pair_kinship`): it needs no allele frequencies and no count of sites
  where both people are homozygous for the same allele, which is why a variant-only file can be read. A position
  missing from a file is read as homozygous reference only where that file's caller would have written a record
  (`kinship._reads_absence`): a whole genome outside the hard-region mask, never at a position its quality filter set
  aside (`FILTERED_OUT_SITES_NAME`) or where it has a record not read (an indel, several alternates, a no-call), a
  file that is not a whole genome only inside the capture regions given (`--regions`) or beside another such file
  (read as one kit, said in the pair's notes); such a file beside a whole genome is read from its own side alone.
  A file that states its reference genotypes (`states_reference`) is silent only where it has no record.
  Autosomal biallelic SNVs only. **Never pick sites by either person's own calls** ("within 50 bases of a call"
  read unrelated exomes as kinship 0.17 to 0.30).
- **Parent and child against full siblings** by the share of opposite homozygotes among the *informative* sites
  (`PARENT_CHILD_MAX_IBS0`), not KING's share of all markers, which these files cannot give.
- **Every fault in a file pulls the estimate down, none up** (the independent review, 2026-12-25). A pair is clean
  or a lower bound (`PairKinship.lower_bound`, reasons in `notes`; `kinship._understated`): a lifted file, one that
  states no depth, the mask not had, two files that are not whole genomes with no regions (two kits), a reading
  from one side. On a lower bound a high opposite share is `first_degree` ("parent and child, or full siblings"),
  never full siblings (a GATK4 child beside a DeepVariant parent, unmasked, crossed the cut in 3 of 6 real pairs);
  a low share is parent and child on any reading. A file with a stated doubt (`SampleSites.doubts`: typical depth
  under `MIN_MEDIAN_DEPTH`, no depth stated unless it states its reference genotypes, het to hom-alt under `MIN_HET_HOM_RATIO`) gives nothing at or below the first-degree
  bound: `not_assessed`. A kinship under `IMPLAUSIBLE_KINSHIP` (-0.4) is never "unrelated": the files do not
  describe the same positions. A sample naming no build is refused (`None == None` once passed). The mask is
  fetched for any pair. A file that states good depth and still misses calls is not detected; say so, never claim
  otherwise.
- **Results**: `PairKinship` per pair, `computed` or `not_assessed` with the reason (under `MIN_SITES`, another
  build, another species, a sample without the filtered-out-sites record); cached as
  `<sample whose folder sorts first>/kinship/<other>.<hash>.json`, keyed on both parquets' size and mtime and
  `KINSHIP_VERSION` (raise it when the same files would get another answer). A run with `regions` neither reads nor
  writes the cache. **The stored text carries no names** (`FIRST_NAME`, `SECOND_NAME`; `_named` puts the reader's
  in), and `stored_pair` never raises: a file cut short or of another shape is `not_computed`.
- **Family labels** are five fields of a sample's details (`SampleDetails`, the `user_vcf_source` metadata, `GET` /
  `PATCH /api/samples/{user}/{sample}/details`): `family_id`, `family_role` (`family.FAMILY_ROLE_LABELS`; a stored
  role outside it reads as not given), `family_note`, `father` and `mother` (sample ids `user/sample`). A record
  written before them reads as empty. The listing (`catalog.SampleInfo`) carries `family_id` and `family_role`,
  which the new UI reads there. The Reflex form does not edit them and must carry them through its save
  (`dagster_reads._PLAIN_METADATA_KEYS`, `UploadState._build_dagster_metadata`): the newest record is the one every
  reader takes, and a save once erased them. A parent link is checked at the change (`family.link_problem`,
  `cohort_ops.Unprocessable`, HTTP 422): a self-link, one sample as both parents, a parent that is no sample here,
  a cycle.
- **A disagreement shown in red must be one a correct family cannot produce.** `family.expected_relation`: links
  alone speak wherever either sample is placed by one, and what they do not say is unknown; roles say only "a
  father or mother with a child of the same family id" for samples no link places (two children may be half
  siblings or cousins, a pedigree file's "father" may be the other's grandfather or uncle, two family ids prove
  nothing). `family.agreement` is by `COMPATIBLE` sets, not equality (second degree is met by second or third;
  unrelated is contradicted only by first degree or a duplicate), and a lower-bound estimate reading *lower* than
  the label is `not_assessed`, never `disagrees`. **Against a parent-child or sibling label a lower estimate
  disagrees only as another person's file reads**: unrelated with an opposite share of `DIFFERENT_PERSON_MIN_IBS0`
  (0.06) or more; siblings, second or third degree there is "not contradicted" (Anton's lead, 2026-12-25: nothing in
  a file proves its depth; a public genome with 30 % of its heterozygous calls removed at a stated depth of 30 read
  third degree with its father, share 0.031, against 0.073 and more for unrelated people).
- **API** (`just_dna_lite.api.kinship`, `lite_mcp.kinship_ops`): `GET /api/kinship/vocabulary`; `GET
  /api/users/{user}/cohorts/{cohort_id}/kinship` (`CohortKinship`: the stored pairs as `LabelledPair`, computing
  nothing); `POST` there (202, a job of kind `kinship` run by `python -m just_dna_pipelines.lite_mcp.kinship_worker` as
  one run of `estimate_kinship_job` for the group;
  400 under two members on this machine, 403 in immutable mode). A file nothing has read yet is read first; a member
  whose file is not here or cannot be read is left out with its reason; a job
  with a pair not assessed is `partial`.
- **CLI**: `pipelines kinship pairs SAMPLE_DIR... [-l NAME ...] [--regions BED] [--force]` (exit 1 when a label
  and the DNA disagree) and `pipelines kinship import-pedigree FILE --user U` (a PLINK `.fam`, `.ped` or `.psam`;
  a person with two candidate samples is left unlabelled and named).
- **The comparison report** (`compare_report.relatedness`) shows the stored pairs under *Who is compared* and opens
  on a warning when a label and the DNA disagree. **It estimates nothing and never fails for relatedness**
  (`relatedness_or_nothing`): a pair not stored reads *not estimated yet*; estimating at report time cost about ten
  seconds a genome and a damaged stored pair once failed the report.
- Tests: `just-dna-pipelines/tests/test_kinship.py` and `test_family.py` (families simulated at test time with
  crossovers, `kinship_fixtures.py`), `tests/test_api_kinship.py` (the routes and the worker).

## PRS (`just-prs>=0.12.8`, `prs-ui>=0.5.6`)

`PRSState(PRSComputeStateMixin, LazyFrameGridMixin, rx.State)` is independent of `UploadState` (own grid
mixin; a substate would clash in the MRO) and defines `genome_build`, `cache_dir`, `status_message`
itself. Genome build: `GRCh38`/`T2T-CHM13v2.0` → `GRCh38`; `GRCh37`/`hg19` → `GRCh37`. Only GRCh38 is
fully supported. The **library** scores a GRCh37 sample against the PGS Catalog's **harmonized** scoring
files for that build. **The web UI does not reach that path**: it analyses human samples on GRCh38
only, which since RM15 includes a GRCh37 file normalization lifted to GRCh38. The build a sample is
analysed on is **its parquet's** (`annotation.builds`: `read_parquet_build` reads the facet record's
`assembly_label` / `lifted_from`), and the declared build (VCF header, else the upload form) speaks only
before normalization, which then tells the build from the header and the rows or refuses the file. `builds.build_refusal` is the one verdict:
the web UI keeps each file's record in `UploadState.parquet_builds` (read in a compute worker on page load
and after each normalization, never written back as the declared build) and asks it for Start Analysis,
both run handlers, the PRS set-up, the comparison peers (`analysed_build`) and the Predictions panel; every
engine (`annotate_vcf_with_all_modules`, both Ensembl functions) calls `builds.require_analysable` before
reading the parquet, so the CLI and the MCP worker refuse the same samples, and records the analysed build
(plus `lifted_from`) as `reference_genome`. A declared GRCh37 file waits for normalization, named as the
step; a prepared copy whose record names no build (written before normalization version 10, when such a file
was read as GRCh38 on trust: desk #59's silent misread, GitHub issue 57) is refused whatever is declared, until
it is prepared again. Desk #59, 2026-11-19, `docs/INVESTIGATE_GRCH37_UI.md`. Tests:
`tests/test_reference_build_refusal.py`. `initialize_prs_for_file` sets GRCh38: correct, since only a
GRCh38 parquet passes the gate. `just_prs.liftover` is not a VCF liftover and cannot be reused for
annotation.

- **Genotypes**: `initialize_prs_for_file(parquet_path, genome_build)` calls
  `set_prs_genotypes_lf(pl.scan_parquet(path))`. Normalized parquets keep polars-bio `start`; just-prs wants `pos`. Always go through
  `_get_genotypes_lf()` / `_scan_prs_genotypes()`; never feed a raw `scan_parquet` to
  `infer_sample_ancestry` or `compute_prs`. Never pass a LazyFrame between states; rescan the path.
- **Everything PRS is per genome.** `UploadState.select_file()` resets Output/PRS/trait grid views
  (`SafeGridMixin.reset_grid_view_state`) **before** changing `selected_file`, then calls
  `PRSState.reset_for_genome_switch`, even while the new parquet is still normalizing. Clear
  `prs_results`, the chart spec and `prs_results_source_file`; compute snapshots `prs_compute_token` and
  discards stale writes. After updating `prs_results`, rebuild `prs_results_rows` / `_columns` /
  `_column_groups`. Switching the file also clears the comparison.
- **The PRS checkpoint is a file, the Dagster event is its index** (#35). `webui.prs_checkpoint` holds it
  (no Reflex import, so a compute worker loads it); `checkpoint_prs_results`
  writes `prs_results.json` beside the sample (temp name + `os.replace`) and reports a runless
  `prs_results` materialization carrying only `path` and small fields; `restore_prs_checkpoint` reads
  the newest one, gated on the row's own format (`PRS_ROW_FORMAT`, `READABLE_FORMATS`), **never on package
  versions**: that gate hid 354 valid scores on the live demo when the libraries moved (2026-12-16). On a prs-ui or
  just-prs bump a test fails until the pair is in `REVIEWED_LIBRARIES`: `uv run python -m webui.prs_review SAMPLE_DIR`
  recomputes the stored scores and names every field that changed (two public genomes, 354 scores, about an hour), then add
  the pair or raise the format. `--over-covered --write` repairs the rows just-prs before 0.12.2 stored as "Very Low" because
  a full coverage summed to 1.0000000000000002 and was read as 1 %; it saves nothing when a score or percentile moved
  (`tests/test_prs_review.py`). Rows in a format no longer shown are set aside, not overwritten.
  A machine without stored rows (`prs_results.json`) cannot run that review; 0.12.5 / 0.5.4 was instead compared with
  0.12.2 / 0.5.2 library against library, the same ids through `prs_review._recompute` on copies of one cache.
- **An absolute risk needs a population prevalence** (GitHub issue 56). just-prs up to 0.12.6 measured it against a
  study's share of cases, which follows recruitment; 0.12.7 withholds it and keeps the odds against the average
  person. Rows saved earlier are corrected as they are read, never rescored: every reader of `prs_results.json`
  (`load_prs_results`, `restore_prs_checkpoint`, the cohort view's `_checkpoint_rows`) passes each row through
  `prs_files.withhold_study_share_risk`, which knows such a row by the prevalence source in its own detail text. A new
  reader must do the same. The new UI shows no line where there is no figure. Tests: `test_prs_saved_risk.py`.
- **Since just-prs 0.12.4 the catalog's score list refreshes itself**: at load, and from 0.12.5 in a running catalog
  from a background thread, at most once per `PRS_CATALOG_MAX_AGE_HOURS` (default 24), it asks Hugging Face whether the
  published list is newer than the local one and swaps it in. `0` asks at every load and starts no thread. **`runtime.load_env` sets it to `0` unless the environment or `.env` names an age**: a thread doing Polars work inside the web process is what hung the demo (below), and the 0.12.5 thread was not tested under the server. A list that
  changes under a running server changes which scores the selectors offer; stored rows are not touched.
  **Never put bulk data in materialization metadata**:
  runless events have no run, so nothing deletes them, and rows there grew the event log to 30 GB.
  JSON, not parquet: `risk_estimates_by_method` is keyed by method name, and a struct column adds
  every key seen in any row. Tests: `tests/test_prs_checkpoint.py`.
- **Annotations and reports are per sample** (`data/output/users/{user}/{sample}/`). `select_file`
  clears `output_files` / `report_files` at once; the background loader publishes only when
  `outputs_loaded_for_file == selected_file`, and tab badges and empty states read those gated lists.
  Both lists sort through `webui.list_sorting.sort_files` by the session's `output_files_sort` /
  `report_files_sort` (first option = the old order); every order ends on the name. The PRS grid's
  "Computed" column is ours, added after prs-ui builds the grid (`PRSState._build_prs_results_grid`) from
  each row's `computed_at`; rows from older checkpoints show it empty. Tests: `tests/test_list_sorting.py`.
- The right-panel workspace is keyed on `UploadState.selected_file`: remount the whole sample tree, never
  keep per-genome widgets.
- Use the prs-ui workbench (`prs_workbench_mode_panel`, `trait_selector`, `prs_scores_selector`), with
  ancestry on the current-sample row. No second upload, no toolbar population selector. **Add for
  comparison** adds a left-panel peer (same species, build, ready parquet) in one click, labelled
  `Sample Name (filename)`. Compute stays on `PRSState`; `PRSTraitState` only selects traits and syncs
  PGS IDs. Comparisons are not checkpointed to Dagster.
- **Curated score directions come from just-prs, never from here.** `PRSCatalog` pulls the published
  curation (`just-dna-seq/pgs-catalog` `data/metadata/`, re-pulled after `PRS_CURATION_MAX_AGE_HOURS`)
  and every result row carries `higher_percentile_means`, `curation_status`, concept, axis, valence and
  polarity. The prs-ui mixin renders them ("Higher score means" column, Direction badge, green
  favourable / red only alarming, in-review rows uncoloured) and `build_trait_summary` aggregates on the
  curated concept axis, listing in-review and uncurated models without counting them. Policy: just-prs
  AGENTS.md, "Consuming curated directions". Do not recolour or re-derive directions in webui.
- **Every visitor's table has a slot of its own** (`SafeGridMixin.set_lazyframe`). reflex-mui-datagrid files a table under its state
  class's name, one slot for all visitors, so an in-process scroll or sort showed the rows of whoever opened a table last. Any grid
  state mixes in `SafeGridMixin` *before* `LazyFrameGridMixin`; `clear_grid_source` forgets the table, since the browser can repeat a
  sort after the table is gone. At most 128 tables a grid are kept. Tests: `tests/test_grid_visitors_apart.py`.
- **A grid with checkboxes places its ticks again after every page** (`SafeGridMixin._after_grid_page_published`, called by both
  paths of `_publish_page`): `__row_id__` is a position in the filtered, sorted view, so after a search or a sort the old ids name
  other rows. The in-memory path skipped it until 2026-12-16: the tick moved to a trait nobody chose, and the next click scored it.
  The chosen names (`selected_traits`, `selected_pgs_ids`) are the truth, never the grid's ids; a click changes the loaded rows only
  (`merge_loaded_grid_selection`), and *Select Filtered* and the header checkbox add every match of `_effective_trait_filter`, not
  the loaded page. A search counts once applied (`_applied_trait_query`). Tests: `tests/test_prs_grid_selection.py`.
- By Trait groups with prs-ui's `trait_group_by`, default `concept` (curated concept, falling back to the
  mapped term; `PRSTraitState` and `PRSState` must default alike). Search and a contains-filter on any
  trait column match **every** name of the group's scores (`trait_search`: mapped and reported names
  plus `PRSCatalog.search_terms()`, i.e. curated concept labels and aliases, so "night owl" finds
  chronotype); `also_known_as` shows a short selection. Longevity / lifespan / life span rows also match
  age, aging and ageing (`_AGING_SEARCH_TOKEN`, whole words, so "imaging" stays out). The page renders
  its own search box, so it passes `trait_selector(..., show_search=False)`.
  `PRSTraitState.load_traits` passes `eager_value_options_row_limit=0`, like prs-ui.
- Pass `normalizing=False` to the workbench, **never** `UploadState.vcf_preview_loading` (it locks the
  grids while the Files tab's input preview pages). The By PRS extract comes from the mixin; don't reimplement it.

## Tests

- Real data, ground truth computed at test time; fixed seeds; run `pytest -vvv`. New markdown goes in
  `docs/`.
- Assert relationships: set equality over counts, input vs output counts, join cardinality and nulls,
  round trips. Domain constants from a spec are fine; counts copied from data inspection are not.
- Include negative, boundary, null, unicode and malformed cases. Use `xfail` with a reason for known
  data issues.
- Parametrize instead of copying; delete tests another test fully covers.
- **Never claim a test would have caught a bug without running it against the buggy code** and showing
  it fail, then pass on the fix.
- Avoid existence-only asserts (`len(df) > 0`) as the sole check, and mocking transformations instead of
  running them.

## Writing preferences

- User docs: images on top, caveats after Quick Start, short jargon-free intros; details go in `docs/`.
- Natural prose: no em-dashes, filler transitions or marketing voice. Never invent documentation.
- Don't overpromise: T2T and ROGEN results are planned, not done. A GRCh37 VCF is lifted
  to GRCh38 at normalization (RM15, `docs/LIFTOVER.md`) after `pipelines prepare-liftover`; say what it costs
  (rows left behind, restoration off, indels not left-aligned), never "liftover support added" or "full GRCh37
  support". **A 23andMe or AncestryDNA export is read** (`docs/CHIP_FILES.md`, run on one person's two chips and
  whole genome); say what a chip costs, never "chip support" or "microarray support": about 600,000 positions
  tested and nothing known or inferred at any other, the file lifted from GRCh37 with 2 to 3 % of its rows left
  out (no-calls, indel codes, a 23andMe file's mitochondrial rows, positions that cannot be converted), a chip
  often wrong about rare variants, and no percentile for most polygenic scores. Other vendors' files (MyHeritage,
  FamilyTreeDNA, Living DNA) are refused by name, not planned by a date. The tool
  annotates an existing VCF by joining it against module databases; it does not call variants or draw
  gene-disease inferences (bioRxiv/medRxiv rejected the preprint on that point; it is on arXiv, framed
  as a methods/software paper).
- Global framing, not EU-only; EHDS is one example among many.
- Workshop proposals: written for organizers; "instructor", not "facilitator"; no manifesto tone; no
  "neat"/"slippery"/"primer"; separate "will get" from "will not get"; Roman numerals for generations.
- Update related docs (this file, `docs/DAGSTER_GUIDE.md`) in the same change as the code.
- For upstream bugs (e.g. `prs-ui`), prefer a copy-paste upstream prompt over a local patch.
- When given a minimal working example, wire it in directly.
- Output filenames describe content (`_ensembl_annotated.parquet`); reports are timestamped.
- CLI commands are uv workspace `[project.scripts]`, not `subprocess` wrappers. Data access goes through
  fsspec, not symlinks.

## Manuscript (`docs/manuscript/`)

- **Edit manuscript and planning documents in place.** Never create a new versioned, per-journal or
  "superseding" copy of the paper or of `manuscript_journal_strategy.md`, and never add pointers to one, without
  asking first. Venue status lives in `manuscript_journal_strategy.md` ("Venues, October 2026").
- Rewritten segments of a manuscript carry `<!-- @rev C3 rounds=N by=name:YYYY-MM-DD -->` …
  `<!-- @/rev C3 -->` markers; `uv run manuscript ledger lint|strip|report|bump PATH`. Builds read the
  stripped `<stem>.clean.md` twin, never the marked source. Rules: `docs/manuscript/README.md`.
- `uv run manuscript build PATH [--out DIR] [--no-pdf] [--template T]`: clean twin → pandoc LaTeX →
  tectonic PDF in `build/` beside PATH (gitignored). `MANUSCRIPT_TECTONIC` overrides the binary,
  `TECTONIC_CACHE_DIR` keeps the TeX bundle off `~/.cache`. A failed render deletes the old PDF.
  Review copies carry page and line numbers in both outputs (PDF lines only without `--template`), and
  the PDF sets a figure from the SVG beside its PNG (cairosvg, else the PNG): `docs/manuscript/README.md`.
- The same build writes `build/<stem>.docx`, the copy uploaded to Google Drive (also with `--no-pdf`).
  `filters/docx_tables.lua` sizes table columns from their content, and `finish_docx_layout` writes the
  widths in twips, because Google Docs reads the column grid. A table too wide for portrait gets its
  own landscape pages with its caption, and an image stays on the page of its "Figure N." caption
  (keep-with-next styles). This is docx-only: the LaTeX PDF still squeezes Table S7.
  Never hand-convert a clean twin with bare pandoc: that is how v0.5 reached co-authors with
  borderless, word-per-line tables. Tests: `tests/test_manuscript_docx.py`.
- Rounds go to co-authors on Google Drive through the `manuscript-coauthors` skill (manuscript-skills ≥ 0.42),
  whose settings sit in `v0.8/.manuscript-skills.yaml` (`coauthors`: rclone remote `gdrive`, the shared
  Manuscript folder's id, each round's Docs, base commit and circulation commits). Before revising a round,
  pull the co-authors' comments on the previous one (`rounds.py pull`) into `vX.Y/comments.yaml`, ids `C<n>`
  continuing the project's numbering (`C1`–`C39` are Robi's v0.3 comments); name answering segments after
  them (`@rev C41`). `rounds.py push X.Y` builds and uploads a release (a dry run without `--go`; never over a
  Doc with comments without asking). Release steps: `docs/manuscript/README.md`, "Releasing a round".
- Before submitting, run the `manuscript-integrity-check` skill from the
  [manuscript-skills](https://github.com/dna-seq/manuscript-skills) plugin (desk-reject screens, reference
  resolution, AI-use disclosure per venue); `manuscript-journal-select` compares venues and
  `manuscript-journal-adapt` adapts the paper to the chosen one. *Bioinformatics* (ISCB) bars LLM-drafted
  paper sections.

## Workspace facts

- Related repos: `just-prs` (read-only here), `reflex-mui-datagrid`, `just-biomarkers`, `dna-seq`,
  `prepare-annotations`.
- Runs on Linux, macOS (incl. Apple Silicon) and native Windows (`windows/` scripts). Nix:
  `nix develop`, `uv sync`, `uv run start`.
- **Installers** (`release.yml`: Inno Setup `.exe`, two `.dmg`): the Mac app keeps `data/` and `.env` in
  `~/Library/Application Support/JustDNALite`, linked back into the bundle at each launch (`macos/keep_data.sh`, #53);
  Windows keeps them in the install folder, which a reinstall leaves and an uninstall deletes (`[UninstallDelete]`).
  After each build, `try-*` jobs install it, start it until port 3000 answers, write a data and a settings marker,
  install the same build over it, start again and check both markers (`macos/try_installer.sh`,
  `windows/try-installer.ps1`; outside CI both refuse to run over an existing install). They report and do not gate
  the release job. No Gatekeeper or SmartScreen dialog appears there: a person still tries the first launch.
- The in-app AI Module Creator (Agno; OpenAI-compatible local models such as Ollama, vLLM) is latent
  code with technical debt: it lags the module-library spec. AI-assisted authoring now goes through
  the just-module-creator plugin in the user's own assistant plus our MCP server, and the paper no
  longer presents the in-app creator.
- README images live in `images/`; use `<img>` inside HTML `<div>` blocks.
- Load `.env` with `runtime.load_env()` before reading `JUST_DNA_PIPELINES_CACHE_DIR` or
  `JUST_DNA_PIPELINES_OUTPUT_DIR`, **never a bare `load_dotenv()`**: it climbs past the checkout and read
  another project's `~/sources/.env` (its `DEPLOY_URL` ended up in every report link). `load_env` stops at
  the workspace root (`find_workspace_root`, `$JUST_DNA_PIPELINES_ROOT` first) and falls back to
  `.env.template`. just-dna-registry calls a bare `load_dotenv()` on import, so every
  `import just_dna_registry…` sits inside `with environ_guard():`, after `load_env()`. Tests:
  `tests/test_load_env_bounded.py`.
- **Default modules come from the module store; the HuggingFace collection is retired** (RM21; Anton, 2026-12-20:
  "drop legacy"). `modules.yaml`'s `default_modules` lists registry ids (`namespace/name[@version]`, the 19
  production modules); `module_store.install_default_modules` installs each one not yet present from the production
  store into `CUSTOM_MODULES_DIR/{namespace}__{name}` (the Catalog's own path, `install_registry_module`). The
  launchers (`start`, `serve`) run it in a child process before anything else (`process.install_default_modules_first`,
  so the launcher never loads Polars), and `pipelines install-defaults` runs it by hand. An installed module is never
  replaced; one the user removes in the Catalog is recorded (`decline_if_default`, the ledger
  `.default_modules.json` in the install folder) and never reinstalled; offline, each failure is printed and the app
  starts with what is installed. A default the store did not serve because it was away (`module_store.store_is_away`: 502, 503, 504, a dropped connection) is tried again after each of `RETRY_PAUSES_S`; after one module exhausts them the rest are tried once (issue 66). `just-dna-seq/annotators` is in `module_config.RETIRED_SOURCES` and dropped at load
  even from a working copy that lists it. Tests: `tests/test_module_store.py`.
- Container: no GHCR image yet; `compose.yaml` builds locally. The `Containerfile` needs
  `chmod -R 777 .venv` (rootless Podman) and `UV_FROZEN=1`. Workshops live in `docs/workshops/`. Keep
  pytest in root dev dependencies. There is no `uv bundle`.

## Seats

Standing roles for agent sessions (a lead, a correspondence seat, a reviser) are described under
`docs/seats/`; the seats kit (agent-seat-blueprints) runs them where its seat table is placed. A session
that holds no seat works from this file alone, as before (`docs/seats/README.md`).
