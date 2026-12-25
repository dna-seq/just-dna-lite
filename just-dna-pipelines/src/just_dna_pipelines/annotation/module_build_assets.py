"""Dagster asset and job that compile a person's own module and register it on this machine.

``registered_custom_module`` runs ``module_registry.register_custom_module`` (validate, provision the Ensembl resolver,
compile, write ``modules.yaml``, refresh discovery) for one spec folder. A run is about a module, not a sample, so it
has partitions of its own (``custom_module_partitions``, the module's name): building a module again is a new run of the
same partition, and Dagster keeps its history.
"""

from pathlib import Path
from typing import Any

from dagster import (
    AssetExecutionContext,
    AssetSelection,
    DynamicPartitionsDefinition,
    Failure,
    MetadataValue,
    Output,
    asset,
    define_asset_job,
)

from just_dna_pipelines.annotation.configs import ModuleBuildConfig
from just_dna_pipelines.annotation.utils import resource_summary_hook
from just_dna_pipelines.module_registry import CUSTOM_MODULES_DIR, register_custom_module
from just_dna_pipelines.runtime import resource_tracker

MODULE_BUILD_ASSET = "registered_custom_module"
MODULE_BUILD_JOB = "build_module_job"

#: One partition per module name, added as its first build starts.
custom_module_partitions = DynamicPartitionsDefinition(name="custom_modules")


def module_build_run_config(spec_dir: str) -> dict[str, Any]:
    """The ``ops``-keyed run config of ``build_module_job``."""
    return {"ops": {MODULE_BUILD_ASSET: {"config": {"spec_dir": spec_dir}}}}


@asset(
    name=MODULE_BUILD_ASSET,
    description="A person's own annotation module, compiled from its spec and registered on this machine.",
    compute_kind="compiler",
    group_name="module_store",
    partitions_def=custom_module_partitions,
    io_manager_key="user_asset_io_manager",
    metadata={"partition_type": "module", "output_format": "parquet", "storage": "registered modules"},
)
def registered_custom_module(context: AssetExecutionContext, config: ModuleBuildConfig) -> Output[Path]:
    context.log.info(f"Compiling {context.partition_key} from {config.spec_dir}")
    with resource_tracker("Module build", context=context):
        result = register_custom_module(Path(config.spec_dir))
    for warning in result.warnings:
        context.log.warning(warning)
    if not result.success:
        raise Failure(description="; ".join(result.errors) or "compile failed without an error message")
    module_dir = result.output_dir or CUSTOM_MODULES_DIR / context.partition_key
    return Output(
        module_dir,
        metadata={
            "partition_key": MetadataValue.text(context.partition_key),
            "module_dir": MetadataValue.path(str(module_dir.absolute())),
            "warnings": MetadataValue.int(len(result.warnings)),
            "stats": MetadataValue.json(result.stats),
        },
    )


build_module_job = define_asset_job(
    name=MODULE_BUILD_JOB,
    selection=AssetSelection.assets(MODULE_BUILD_ASSET),
    description="Compile an uploaded module spec and register the module on this machine.",
    tags={"module": "build", "multi-user": "true"},
    hooks={resource_summary_hook},
)
