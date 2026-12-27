"""One annotation run of one sample: choose the job, build its config, execute it, read what it did.

Shared by ``uv run annotate`` and the MCP worker (``just_dna_pipelines.lite_mcp.worker``). Both run
the same Dagster jobs as the web UI with the same ``ops``-keyed run config, so a run started from any
of them shows up in the Dagster UI when ``DAGSTER_HOME`` matches.

Nothing here prints. The CLI renders an :class:`AnnotationOutcome`; the worker serialises it.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import polars as pl
from dagster import AssetKey, AssetRecordsFilter, DagsterInstance, Definitions
from filelock import FileLock
from pydantic import BaseModel, Field

from just_dna_pipelines.annotation.assets import (
    NORMALIZATION_VERSION,
    normalization_species,
    save_vcf_sample,
    saved_sample_statement,
    user_vcf_partitions,
)
from just_dna_pipelines.annotation.hf_modules import AnnotationManifest, species_refusal
from just_dna_pipelines.annotation.resources import get_user_output_dir, get_workspace_root
from just_dna_pipelines.annotation.run_progress import StepStats, step_stats
from just_dna_pipelines.input_formats import sample_stem
from just_dna_pipelines.module_config import _load_config

DEFAULT_DAGSTER_HOME = "data/interim/dagster"

FULL_JOB = "annotate_and_report_job"
REUSE_NORMALIZED_JOB = "annotate_modules_and_report_job"
ENSEMBL_JOB = "annotate_all_job"

# One run of a sample at a time, whatever started it (the CLI, a worker, another machine on a shared folder).
SAMPLE_RUN_LOCK_NAME = ".annotation_run.lock"


def sample_run_lock(sample_out: Path) -> FileLock:
    """The lock a run of this sample holds from choosing its job to its report.

    Two runs of one sample write the same `modules/` folder and its manifest, and each report reads that folder:
    started together (two modules for review, 2026-12-23) one run's report showed the other's module, 9 rows
    where 746 were due. The second run waits; runs of different samples never wait for each other.
    """
    sample_out.mkdir(parents=True, exist_ok=True)
    return FileLock(sample_out / SAMPLE_RUN_LOCK_NAME)


def ensure_dagster_home() -> Path:
    """Resolve and export ``DAGSTER_HOME`` the same way the launchers do."""
    root = get_workspace_root()
    configured = os.getenv("DAGSTER_HOME", DEFAULT_DAGSTER_HOME)
    dagster_home = Path(configured)
    if not dagster_home.is_absolute():
        dagster_home = (root / dagster_home).resolve()
    dagster_home.mkdir(parents=True, exist_ok=True)
    (dagster_home / "logs").mkdir(parents=True, exist_ok=True)
    os.environ["DAGSTER_HOME"] = str(dagster_home)
    create_dagster_storage_once(dagster_home)
    return dagster_home


#: Written in a Dagster home once its SQLite files and their schema exist.
STORAGE_READY_MARKER = ".storage_ready"


def create_dagster_storage_once(dagster_home: Path) -> None:
    """Create Dagster's SQLite files in a new home, by one process at a time.

    Dagster makes its run, event and schedule databases, and migrates their schema, the first time each is
    opened. Several processes doing that at once on an empty home (the API answering overlapping requests on a
    fresh machine, two workers started together) fail with "database is locked", and the home can be left with
    two heads in ``alembic_version``, after which every request that opens Dagster fails (the writer, 2026-12-25;
    measured: 5 of 6 processes opening an empty home together failed). The first caller creates the files under
    a file lock and leaves a marker; every later call is one ``exists``.
    """
    marker = dagster_home / STORAGE_READY_MARKER
    if marker.exists():
        return
    with FileLock(str(dagster_home / ".storage.lock")):
        if marker.exists():
            return
        instance = DagsterInstance.get()
        instance.get_runs(limit=1)                # run storage
        instance.all_asset_keys()                 # event log storage
        instance.get_dynamic_partitions("_")      # its dynamic-partitions table
        instance.all_instigator_state()           # schedule storage
        instance.dispose()
        marker.write_text(datetime.now(timezone.utc).isoformat(), encoding="utf-8")


def sample_name_from_vcf(vcf_path: Path) -> str:
    """The sample a genotype file is, as partition discovery names it: its name without the suffix it was taken
    by (``.vcf``, ``.vcf.gz``, or a chip export's ``.txt``, ``.txt.gz``, ``.zip``; `input_formats.sample_stem`)."""
    return sample_stem(vcf_path.name)


def parquet_is_empty(path: Path) -> bool:
    """True when the parquet is missing, unreadable, or has zero rows (footer read only)."""
    if not path.exists():
        return True
    try:
        return pl.scan_parquet(path).select(pl.len()).collect().item() == 0
    except Exception:
        return True


def normalized_parquet_is_current(
    instance: DagsterInstance, partition_key: str, normalized_path: Path
) -> bool:
    """Whether ``user_vcf_normalized.parquet`` can be reused for this partition as it is.

    Current means: the latest materialization recorded the quality-filter hash now in force and
    this code's `NORMALIZATION_VERSION` (none recorded reads as 1, written before the version existed),
    the file is on disk, and it is not empty. An empty normalized genome is never legitimate — it is
    the signature of an earlier broken run whose config hash did not change, so it is treated as
    stale and the run self-heals. It was also read as the species the sample's details give now
    (`assets.normalization_species`): a dog's file prepared before its species was set was read as a person's,
    and is prepared again.
    """
    current_hash = _load_config().quality_filters.config_hash()
    result = instance.fetch_materializations(
        records_filter=AssetRecordsFilter(
            asset_key=AssetKey("user_vcf_normalized"),
            asset_partitions=[partition_key],
        ),
        limit=1,
    )
    if not result.records:
        return False
    materialization = result.records[0].asset_materialization
    if materialization is None or not materialization.metadata:
        return False
    stored = materialization.metadata.get("quality_filters_hash")
    stored_hash = str(stored.value) if stored is not None and hasattr(stored, "value") else ""
    version = materialization.metadata.get("normalization_version")
    stored_version = int(version.value) if version is not None and hasattr(version, "value") else 1
    if stored_hash != current_hash or stored_version != NORMALIZATION_VERSION or not normalized_path.exists():
        return False
    # What the asset read from the sample's saved details, against what they say now. A materialization
    # from before either was recorded has neither key and reads as `""`: a human file of one sample, which
    # is what every such parquet is, so none of them goes stale.
    def recorded(name: str) -> str:
        value = materialization.metadata.get(name)
        return str(value.value) if value is not None and hasattr(value, "value") else ""

    statement = saved_sample_statement(instance, partition_key)
    if recorded("normalized_as_species") != normalization_species(statement.species):
        return False
    if recorded("vcf_sample") != statement.vcf_sample:
        return False
    return not parquet_is_empty(normalized_path)


class AnnotationRequest(BaseModel):
    """Everything one run needs. ``vcf_path`` must already sit in the user's input directory."""

    vcf_path: Path
    user_name: str
    modules: list[str]
    ensembl: bool = False
    sex: Optional[str] = None
    reference_genome: str = "GRCh38"
    species: str = "Homo sapiens"
    subject_id: Optional[str] = None
    # Reuse a current normalized parquet instead of re-reading the VCF. For an author re-running
    # one module over several genomes that is most of the wall-clock; the web UI's Start Analysis
    # makes the same choice through the staleness test above.
    reuse_normalized: bool = True
    source_tag: str = "cli"
    # PGS Catalog scores the report computes and shows in its polygenic-scores section (RM16).
    pgs_ids: list[str] = Field(default_factory=list)
    # The sample column to read when the VCF holds several samples. Saved in the sample's details before the
    # run (`assets.save_vcf_sample`), so normalization and every later run read the same column.
    vcf_sample: Optional[str] = None

    @property
    def sample_name(self) -> str:
        return sample_name_from_vcf(self.vcf_path)

    @property
    def partition_key(self) -> str:
        return f"{self.user_name}/{self.sample_name}"


class AnnotationOutcome(BaseModel):
    """What one run did, read back from disk after it finished."""

    run_id: str
    success: bool
    job_name: str
    partition_key: str
    normalized_reused: bool
    sample_output_dir: str
    modules_dir: str
    manifest_path: Optional[str] = None
    report_path: Optional[str] = None
    skipped_modules: dict[str, str] = Field(default_factory=dict)
    failed_modules: dict[str, str] = Field(default_factory=dict)
    total_variants_annotated: Optional[int] = None
    total_variants_restored: Optional[int] = None
    modules_read: Optional[int] = Field(None, description="Modules this run read, of `modules_asked`")
    modules_asked: Optional[int] = None
    steps: list[StepStats] = Field(default_factory=list, description="What Dagster recorded of each finished step")
    error: Optional[str] = None
    started_at: str
    finished_at: str


def select_job(request: AnnotationRequest, instance: DagsterInstance) -> tuple[str, bool]:
    """Return ``(job_name, normalized_reused)`` for this request."""
    if request.ensembl:
        return ENSEMBL_JOB, False
    if request.reuse_normalized:
        normalized = get_user_output_dir() / request.partition_key / "user_vcf_normalized.parquet"
        if normalized_parquet_is_current(instance, request.partition_key, normalized):
            return REUSE_NORMALIZED_JOB, True
    return FULL_JOB, False


def normalize_config(vcf_path: Path, sex: Optional[str] = None) -> dict[str, Any]:
    """The ``user_vcf_normalized`` config of a run that reads this file."""
    return {"config": {"vcf_path": str(vcf_path), **({"sex": sex} if sex else {})}}


def build_run_config(request: AnnotationRequest, job_name: str) -> dict[str, Any]:
    """The ``ops``-keyed run config for *job_name* (asset jobs take ``ops``, never ``assets``)."""
    vcf = str(request.vcf_path)
    hf_config: dict[str, Any] = {
        "vcf_path": vcf,
        "user_name": request.user_name,
        "sample_name": request.sample_name,
        "modules": request.modules,
        "species": request.species,
        "reference_genome": request.reference_genome,
        "sex": request.sex,
    }
    if request.subject_id:
        hf_config["subject_id"] = request.subject_id

    ops: dict[str, Any] = {
        "user_hf_module_annotations": {"config": hf_config},
        "user_ancestry": {"config": {"species": request.species, "declared_build": request.reference_genome}},
        "user_longevity_report": {
            "config": {
                "user_name": request.user_name,
                "sample_name": request.sample_name,
                "modules": request.modules,
                "pgs_ids": request.pgs_ids,
            }
        },
    }
    if job_name != REUSE_NORMALIZED_JOB:
        ops["user_vcf_normalized"] = normalize_config(request.vcf_path, request.sex)
    if job_name == ENSEMBL_JOB:
        ops["user_annotated_vcf_duckdb"] = {
            "config": {
                "vcf_path": vcf,
                "user_name": request.user_name,
                "sample_name": request.sample_name,
            }
        }
    return {"ops": ops}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def latest_report(reports_dir: Path, not_before: Optional[float] = None) -> Optional[Path]:
    """Newest ``*.html`` report, optionally only one written at or after *not_before* (epoch)."""
    if not reports_dir.exists():
        return None
    reports = [p for p in reports_dir.glob("*.html") if not_before is None or p.stat().st_mtime >= not_before]
    if not reports:
        return None
    return max(reports, key=lambda p: p.stat().st_mtime)


def failure_reason(error: Any) -> str:
    """What the step itself raised, for the person waiting. Dagster wraps the asset's exception, and the wrapper's own
    message ("Error occurred while executing op …") says nothing. A refusal of this app's own is its sentence alone (a
    file of several samples, a build it cannot read); any other exception keeps its class name, which is then most of
    what is known."""
    raised = getattr(error, "cause", None) or error
    name, separator, message = (raised.message or "").strip().partition(": ")
    if name.startswith("just_dna_pipelines.") and message:
        return message
    return f"{name.rpartition('.')[2]}{separator}{message}"


def run_annotation(
    request: AnnotationRequest,
    instance: DagsterInstance,
    defs: Definitions,
    run_id: Optional[str] = None,
) -> AnnotationOutcome:
    """Execute one sample's annotation in this process and report what it produced.

    *defs* is passed in rather than imported here because building it runs module discovery (which
    can hit the network), and importing this module must stay cheap for ``annotate --help``.

    Must run in a process that owns its own Polars pool (a CLI or the MCP worker), never inside
    the ASGI server or the MCP server itself.
    """
    started = datetime.now(timezone.utc)
    sample_out = get_user_output_dir() / request.partition_key
    refused = species_refusal(request.species, request.modules)
    if refused:
        # A module for another species never starts a run (RM22): no partition, no job, nothing written.
        return AnnotationOutcome(
            run_id=run_id or "", success=False, job_name="", partition_key=request.partition_key,
            normalized_reused=False, sample_output_dir=str(sample_out), modules_dir=str(sample_out / "modules"),
            error=refused, started_at=started.isoformat(), finished_at=_utc_now(),
        )
    existing = instance.get_dynamic_partitions(user_vcf_partitions.name)
    if request.partition_key not in existing:
        instance.add_dynamic_partitions(user_vcf_partitions.name, [request.partition_key])
    if request.vcf_sample:
        save_vcf_sample(instance, request.partition_key, request.vcf_sample)

    error: Optional[str] = None
    result = None
    with sample_run_lock(sample_out):
        # This run's own start, taken once the lock is held: the report and manifest it reports are told from an
        # earlier run's by this time, and the wait for the lock is exactly when another run writes its own. Taken
        # before the wait, a run that then failed reported the other run's report and modules as its result.
        started = datetime.now(timezone.utc)
        # Inside the lock: whether the normalized file can be reused depends on the run before this one.
        job_name, reused = select_job(request, instance)
        job_def = defs.resolve_job_def(job_name)
        try:
            result = job_def.execute_in_process(
                run_config=build_run_config(request, job_name),
                instance=instance,
                run_id=run_id,
                raise_on_error=False,
                tags={"dagster/partition": request.partition_key, "source": request.source_tag},
            )
        except Exception as exc:  # config errors raise before a run exists; report, do not crash
            error = f"{type(exc).__name__}: {exc}"

    success = bool(result is not None and result.success)
    if result is not None and not success:
        failures = [
            f"{event.step_key}: {failure_reason(event.event_specific_data.error)}"
            for event in result.all_events
            if event.is_step_failure and event.event_specific_data is not None
        ]
        error = "; ".join(failures) or "run failed without a step failure event"

    modules_dir = sample_out / "modules"
    manifest_path = modules_dir / "manifest.json"
    report = latest_report(sample_out / "reports", not_before=started.timestamp() - 1)

    outcome = AnnotationOutcome(
        run_id=result.run_id if result is not None else (run_id or ""),
        success=success,
        job_name=job_name,
        partition_key=request.partition_key,
        normalized_reused=reused,
        sample_output_dir=str(sample_out),
        modules_dir=str(modules_dir),
        report_path=str(report) if report else None,
        steps=step_stats(result.all_events) if result is not None else [],
        error=error,
        started_at=started.isoformat(),
        finished_at=_utc_now(),
    )
    # A manifest older than this run belongs to a previous one; reading it would report stale work.
    if manifest_path.exists() and manifest_path.stat().st_mtime >= started.timestamp() - 1:
        manifest = AnnotationManifest.model_validate_json(manifest_path.read_text())
        outcome.manifest_path = str(manifest_path)
        outcome.skipped_modules = dict(manifest.skipped_modules)
        outcome.failed_modules = dict(manifest.failed_modules)
        outcome.total_variants_annotated = manifest.total_variants_annotated
        outcome.total_variants_restored = manifest.total_variants_restored
        read = {m.module for m in manifest.modules}
        # "<module> (haplotype pairs)" names a part of a module that was read, not one more module.
        left_out = {name for name in (*manifest.skipped_modules, *manifest.failed_modules) if " (" not in name} - read
        outcome.modules_read, outcome.modules_asked = len(read), len(read) + len(left_out)
    return outcome


if __name__ == "__main__":
    # `process.create_dagster_storage_first`: the launchers create Dagster's storage here, in a child, before they
    # start anything that opens it.
    ensure_dagster_home()
