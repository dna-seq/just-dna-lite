"""Dagster asset and job for how a group of samples is related, by their DNA (RM29).

``user_kinship_estimates`` estimates every pair of a group (``kinship.cohort_kinship``): one run for the group, since
each genome is read once for all its pairs, so it has partitions of its own (``user_kinship_partitions``, keyed like a
comparison's: the same people are one partition whatever order they came in). Each pair is stored beside the samples,
where the relatedness routes and the comparison report read it; a pair already stored for these files is reused. With
a capture kit's regions the answer is another one, stored nowhere: those pairs are in the run's log.
"""

from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Optional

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

from just_dna_pipelines.annotation.assets import user_vcf_normalized
from just_dna_pipelines.annotation.configs import KinshipConfig
from just_dna_pipelines.annotation.run_progress import give_answer
from just_dna_pipelines.annotation.utils import resource_summary_hook
from just_dna_pipelines.kinship import cohort_kinship, read_regions
from just_dna_pipelines.runtime import resource_tracker

KINSHIP_ASSET = "user_kinship_estimates"
KINSHIP_JOB = "estimate_kinship_job"

#: Materialization metadata: the pairs that could not be assessed, each `[a, b, reason]`; absent when all could.
UNASSESSED_PAIRS_KEY = "pairs_not_assessed"

#: One partition per user and group of samples (``compare_assets.comparison_partition_key``), added as a run starts.
user_kinship_partitions = DynamicPartitionsDefinition(name="user_kinship_groups")


def kinship_run_config(sample_ids: Sequence[str], sample_dirs: Sequence[str], species: Sequence[Optional[str]],
                       force: bool = False, names: Sequence[str] = (), regions: Optional[Path] = None) -> dict[str, Any]:
    """The ``ops``-keyed run config of ``estimate_kinship_job``."""
    return {"ops": {KINSHIP_ASSET: {"config": {
        "sample_ids": list(sample_ids), "sample_dirs": list(sample_dirs), "species": [s or "" for s in species],
        "force": force, "names": list(names),
        **({"regions": str(regions.resolve())} if regions is not None else {}),
    }}}}


@asset(
    name=KINSHIP_ASSET,
    description="How every two of a group of samples are related, estimated from their genomes (KING-robust). An "
                "estimate and a check that files are whose they are said to be, never a paternity test.",
    compute_kind="kinship",
    group_name="user_scores",
    partitions_def=user_kinship_partitions,
    # Which samples a group holds is in its config: the dependency is on the asset, as a comparison's is.
    deps=[AssetDep(user_vcf_normalized, partition_mapping=AllPartitionMapping())],
    io_manager_key="user_asset_io_manager",
    metadata={"partition_type": "kinship", "output_format": "json", "storage": "output"},
)
def user_kinship_estimates(context: AssetExecutionContext, config: KinshipConfig) -> Output[Path]:
    context.log.info(f"Estimating how {', '.join(config.sample_ids)} are related")
    folders = [Path(d) for d in config.sample_dirs]
    with resource_tracker("Relatedness", context=context):
        pairs = cohort_kinship(folders, names=config.names or config.sample_ids,
                               species=[s or None for s in config.species] or None, force=config.force,
                               regions=read_regions(Path(config.regions)) if config.regions else None)
    give_answer(pairs)
    if config.regions:
        context.log.info(f"Read inside the regions of {config.regions}; these pairs are not stored beside the samples:")
        for p in pairs:
            if p.status == "computed":
                context.log.info(f"{p.a} and {p.b}: {p.relation_words}, kinship {p.kinship:.4f}, {p.sites} sites")
    unassessed = [[p.a, p.b, p.reason] for p in pairs if p.status != "computed"]
    for a, b, reason in unassessed:
        context.log.warning(f"{a} and {b} not assessed: {reason}")
    return Output(
        folders[0].parent,
        metadata={
            "partition_key": MetadataValue.text(context.partition_key),
            "samples": MetadataValue.json(dict(zip(config.sample_ids, config.sample_dirs, strict=True))),
            "pairs": MetadataValue.int(len(pairs)),
            "pairs_estimated": MetadataValue.int(len(pairs) - len(unassessed)),
            "relations": MetadataValue.json(dict(Counter(p.relation for p in pairs if p.status == "computed"))),
            **({UNASSESSED_PAIRS_KEY: MetadataValue.json(unassessed)} if unassessed else {}),
        },
    )


estimate_kinship_job = define_asset_job(
    name=KINSHIP_JOB,
    selection=AssetSelection.assets(KINSHIP_ASSET),
    description="Estimate how a group of samples is related, every two of them, from their normalized genomes.",
    tags={"scores": "kinship", "multi-user": "true"},
    hooks={resource_summary_hook},
)
