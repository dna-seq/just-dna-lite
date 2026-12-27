"""Dagster asset and job for a sample's ancestry models (RM23).

``user_ancestry`` runs the named models of ``ancestry.models`` for one sample (``ancestry.run_models``) and keeps each
answer in ``<sample>/ancestry.json``, where every reader finds it; an answer already stored for this file is reused. A
model whose published files are not on this machine yet is downloaded here first. A model that gave no answer
(``not_assessed``) does not fail the run: the run says which and why.

Every job that writes a report selects this asset and the report depends on it, so a report cannot be written
without its ancestry having been asked for (Anton, 2026-12-28: "stuff like ancestry should be in dagster assets, so
it cannot be 'we forgot' as DAG is computed and cached"). There an error of a model costs the answer, never the
report: it is logged and named in the run. In ``compute_ancestry_job``, asked for ancestry alone, it fails the run.
"""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Optional

from dagster import (
    AssetExecutionContext,
    AssetSelection,
    DagsterLogManager,
    MetadataValue,
    Output,
    asset,
    define_asset_job,
)

from just_dna_pipelines.ancestry.compute import run_models
from just_dna_pipelines.ancestry.results import ANCESTRY_FILENAME, ModelRecord
from just_dna_pipelines.annotation.assets import saved_sample_statement, user_vcf_normalized, user_vcf_partitions
from just_dna_pipelines.annotation.configs import AncestryConfig
from just_dna_pipelines.annotation.resources import get_user_output_dir
from just_dna_pipelines.annotation.run_progress import SHORTFALL_KEY, give_answer
from just_dna_pipelines.annotation.utils import resource_summary_hook
from just_dna_pipelines.runtime import resource_tracker
from just_dna_pipelines.sample_ancestry import NORMALIZED_PARQUET_NAME

ANCESTRY_ASSET = "user_ancestry"
ANCESTRY_JOB = "compute_ancestry_job"


def ancestry_run_config(model_ids: list[str], sample_dir: str, *, intervals: bool = False,
                        species: Optional[str] = None, declared_build: Optional[str] = None,
                        force: bool = False) -> dict[str, Any]:
    """The ``ops``-keyed run config of ``compute_ancestry_job``; what is not stated is read from the details."""
    stated = {"species": species, "declared_build": declared_build}
    return {"ops": {ANCESTRY_ASSET: {"config": {
        "model_ids": list(model_ids), "intervals": intervals, "force": force, "sample_dir": sample_dir,
        **{key: value for key, value in stated.items() if value is not None},
    }}}}


def bring_ancestry_up_to_date(sample_dirs: Sequence[Path], log: DagsterLogManager) -> None:
    """Every model's answer for each sample a comparison reads, before it reads them: an answer that is current is
    reused, so only a sample annotated before reports asked for ancestry costs anything. The species is the one its
    annotation run recorded. An error costs that sample its answer, never the comparison."""
    for sample_dir in sample_dirs:
        if not (sample_dir / NORMALIZED_PARQUET_NAME).is_file():
            log.warning(f"No ancestry for {sample_dir.name}: its folder has no {NORMALIZED_PARQUET_NAME}")
            continue
        manifest = sample_dir / "modules" / "manifest.json"
        species = json.loads(manifest.read_text(encoding="utf-8")).get("species") if manifest.is_file() else None
        try:
            records = run_models(sample_dir, species=species, fetch_missing=True)
        except Exception as exc:
            log.error(f"No ancestry for {sample_dir.name}: {exc!r}", exc_info=True)
            continue
        for record in records:
            if record.status != "computed":
                log.info(f"{sample_dir.name}: {record.model} not assessed ({record.reason})")


@asset(
    name=ANCESTRY_ASSET,
    description="Ancestry models run for one sample: its broad group, the nearest reference populations and the "
                "ancestry mixtures, each stored with its model's version.",
    compute_kind="ancestry",
    group_name="user_scores",
    partitions_def=user_vcf_partitions,
    deps=[user_vcf_normalized],
    io_manager_key="user_asset_io_manager",
    metadata={"partition_type": "user", "output_format": "json", "storage": "output"},
)
def user_ancestry(context: AssetExecutionContext, config: AncestryConfig) -> Output[Path]:
    sample_dir = Path(config.sample_dir) if config.sample_dir else get_user_output_dir() / context.partition_key
    saved = saved_sample_statement(context.instance, context.partition_key)
    records: list[ModelRecord] = []
    failed = ""
    with resource_tracker("Ancestry models", context=context):
        try:
            records = run_models(sample_dir, config.model_ids or None, species=config.species or saved.species or None,
                                 declared_build=config.declared_build or saved.reference_genome or None,
                                 intervals=config.intervals, force=config.force, fetch_missing=True)
        except Exception as exc:
            if context.run.job_name == ANCESTRY_JOB:
                raise
            failed = f"ancestry failed: {exc!r}"
            context.log.error(f"{failed}. The report is written without it.", exc_info=True)
    give_answer(records)
    unassessed = {r.model: r.reason for r in records if r.status != "computed"}
    missing = "not assessed: " + "; ".join(f"{m} ({why})" for m, why in unassessed.items()) if unassessed else ""
    if missing:
        context.log.warning(missing)
    missing = failed or missing
    path = sample_dir / ANCESTRY_FILENAME
    return Output(
        path,
        metadata={
            "partition_key": MetadataValue.text(context.partition_key),
            "ancestry_file": MetadataValue.path(str(path.absolute())),
            "models": MetadataValue.json({r.model: r.status for r in records}),
            "model_versions": MetadataValue.json({r.model: r.model_version for r in records}),
            **({SHORTFALL_KEY: MetadataValue.text(missing)} if missing else {}),
        },
    )


compute_ancestry_job = define_asset_job(
    name=ANCESTRY_JOB,
    selection=AssetSelection.assets(ANCESTRY_ASSET),
    description="Run ancestry models for one sample from its normalized genome.",
    tags={"scores": "ancestry", "multi-user": "true"},
    hooks={resource_summary_hook},
)
