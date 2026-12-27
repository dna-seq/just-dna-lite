"""Dagster asset and job for a report comparing several samples (RM20).

``user_comparison_report`` is one run over a group of samples, so it has partitions of its own
(``user_comparison_partitions``, one per user and group compared, ``comparison_partition_key``) and depends on
``user_hf_module_annotations``, whose partitions are the samples. It reads what each sample's latest annotation wrote
in its ``modules/`` folder and annotates nothing.

The page and its manifest go where ``compare_report.write_comparison`` puts them, ``<user>/comparisons/``: a comparison
is written under a new name each time, and the materialization's ``report_path`` names the one a run wrote.
"""

import hashlib
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from dagster import (
    AllPartitionMapping,
    AssetDep,
    AssetExecutionContext,
    AssetSelection,
    DynamicPartitionsDefinition,
    MetadataValue,
    Output,
    asset,
    define_asset_job,
)

from just_dna_pipelines.annotation.ancestry_assets import bring_ancestry_up_to_date, user_ancestry
from just_dna_pipelines.annotation.compare_report import write_comparison
from just_dna_pipelines.annotation.configs import ComparisonConfig
from just_dna_pipelines.annotation.hf_assets import user_hf_module_annotations
from just_dna_pipelines.annotation.utils import resource_summary_hook
from just_dna_pipelines.runtime import resource_tracker

COMPARISON_ASSET = "user_comparison_report"
COMPARISON_JOB = "compare_samples_job"

#: One partition per user and group of samples compared, added when the comparison starts.
user_comparison_partitions = DynamicPartitionsDefinition(name="user_comparisons")

#: A longer partition key is shortened to its first sample, how many more there are, and a hash of them all.
MAX_PARTITION_KEY = 160


def comparison_partition_key(user: str, sample_ids: Sequence[str]) -> str:
    """``user/sampleA+sampleB``: the same group of samples is the same partition whatever order they came in, so
    Dagster keeps one history for it. A sample of another user keeps its full id."""
    names = sorted(sample_id.removeprefix(f"{user}/") for sample_id in sample_ids)
    key = f"{user}/{'+'.join(names)}"
    if len(key) <= MAX_PARTITION_KEY:
        return key
    digest = hashlib.sha256("\n".join(names).encode("utf-8")).hexdigest()[:8]
    return f"{user}/{names[0][:80]}+{len(names) - 1} more ({digest})"


def comparison_run_config(sample_dirs: Sequence[str], labels: Sequence[str], out_dir: str,
                          user_name: str) -> dict[str, Any]:
    """The ``ops``-keyed run config of ``compare_samples_job``."""
    return {"ops": {COMPARISON_ASSET: {"config": {
        "sample_dirs": list(sample_dirs), "labels": list(labels), "out_dir": out_dir, "user_name": user_name,
    }}}}


@asset(
    name=COMPARISON_ASSET,
    description="HTML report comparing several samples side by side, written from each one's latest module "
                "annotations. Where a module's version differs between them, its section says so.",
    compute_kind="report",
    group_name="user_reports",
    partitions_def=user_comparison_partitions,
    # Which samples a comparison reads is in its config, and a partition of one kind cannot name partitions of the
    # other: the dependency is on the asset, and the run's metadata names the samples.
    deps=[AssetDep(user_hf_module_annotations, partition_mapping=AllPartitionMapping()),
          AssetDep(user_ancestry, partition_mapping=AllPartitionMapping())],
    io_manager_key="user_asset_io_manager",
    metadata={"partition_type": "comparison", "output_format": "html", "storage": "output",
              "report_type": "comparison"},
)
def user_comparison_report(context: AssetExecutionContext, config: ComparisonConfig) -> Output[Path]:
    context.log.info(f"Comparing {', '.join(config.labels)}")
    with resource_tracker("Compare samples", context=context):
        bring_ancestry_up_to_date([Path(d) for d in config.sample_dirs], context.log)
        path = write_comparison([Path(d) for d in config.sample_dirs], config.labels, Path(config.out_dir),
                                user_name=config.user_name)
    manifest = json.loads(path.with_suffix(".manifest.json").read_text(encoding="utf-8"))
    context.log.info(f"Comparison written: {path}")
    if manifest["versions_differ"]:
        context.log.warning(f"Module versions differ, marked in the report: {', '.join(manifest['versions_differ'])}")
    return Output(
        path,
        metadata={
            "partition_key": MetadataValue.text(context.partition_key),
            "report_path": MetadataValue.path(str(path.absolute())),
            "report_size_kb": MetadataValue.float(round(path.stat().st_size / 1024, 1)),
            "samples": MetadataValue.json(dict(zip(config.labels, config.sample_dirs, strict=True))),
            "modules": MetadataValue.json(manifest["modules"]),
            "versions_differ": MetadataValue.json(manifest["versions_differ"]),
        },
    )


compare_samples_job = define_asset_job(
    name=COMPARISON_JOB,
    selection=AssetSelection.assets(COMPARISON_ASSET),
    description="Write one report comparing several samples from their existing module annotations.",
    tags={"report": "comparison", "multi-user": "true"},
    hooks={resource_summary_hook},
)
