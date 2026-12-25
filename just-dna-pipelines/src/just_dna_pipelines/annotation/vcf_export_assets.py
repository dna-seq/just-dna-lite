"""
Dagster assets for exporting annotated parquets to VCF format.

Produces per-module VCF files, an optional Ensembl VCF, and a combined
VCF with all annotations packed into INFO fields.
"""

from pathlib import Path
from typing import Any, Optional

from dagster import (
    AssetExecutionContext,
    MetadataValue,
    Output,
    asset,
)

from just_dna_pipelines.annotation.assets import user_vcf_normalized, user_vcf_partitions
from just_dna_pipelines.annotation.configs import VcfExportConfig
from just_dna_pipelines.annotation.hf_assets import user_hf_module_annotations
from just_dna_pipelines.annotation.module_prs import NORMALIZED_PARQUET_NAME
from just_dna_pipelines.annotation.resources import get_user_output_dir
from just_dna_pipelines.annotation.vcf_export_logic import (
    VCF_EXPORTS_DIRNAME,
    export_sample_vcfs,
)
from just_dna_pipelines.runtime import resource_tracker

VCF_EXPORT_ASSET = "user_vcf_exports"
VCF_EXPORT_JOB = "export_vcf_job"


def vcf_export_run_config(modules: Optional[list[str]], compression: str, combined: bool) -> dict[str, Any]:
    """The ``ops``-keyed run config of ``export_vcf_job``."""
    return {"ops": {VCF_EXPORT_ASSET: {"config": {
        "compression": compression, "combined": combined, **({"modules": list(modules)} if modules is not None else {}),
    }}}}


@asset(
    name=VCF_EXPORT_ASSET,
    description=(
        "Export annotated parquets to VCF format. Produces per-module VCF files, "
        "an optional Ensembl-annotated VCF, and a combined VCF with all annotations "
        "packed into INFO fields."
    ),
    compute_kind="vcf_export",
    group_name="user_exports",
    partitions_def=user_vcf_partitions,
    io_manager_key="user_asset_io_manager",
    # Read from the sample's folder and not loaded by the IO manager, which refuses a file that is not there: the
    # normalized genome is needed for the combined file alone, and the module files are worth writing without it.
    deps=[user_hf_module_annotations, user_vcf_normalized],
    metadata={
        "partition_type": "user",
        "output_format": "vcf",
        "storage": "output",
    },
)
def user_vcf_exports(
    context: AssetExecutionContext,
    config: VcfExportConfig,
) -> Output[Path]:
    """Export annotated parquets to VCF format.

    Output directory::

        data/output/users/{partition_key}/vcf_exports/
            {module}_annotated.vcf.gz
            ensembl_annotated.vcf.gz   (if Ensembl parquet exists)
            all_annotations.vcf.gz     (combined, unless ``combined`` is false or the normalized genome is gone)
    """
    logger = context.log
    partition_key = context.partition_key

    logger.info(f"VCF export for partition: {partition_key}")

    if "/" in partition_key:
        user_name, sample_name = partition_key.split("/", 1)
    else:
        user_name = partition_key
        sample_name = ""

    user_name = config.user_name or user_name
    sample_name = config.sample_name or sample_name

    sample_dir = get_user_output_dir() / partition_key
    modules_dir = sample_dir / "modules"
    if not modules_dir.is_dir():
        raise FileNotFoundError(f"{partition_key} has no module results to export (no {modules_dir})")
    export_dir = sample_dir / VCF_EXPORTS_DIRNAME
    normalized_path = sample_dir / NORMALIZED_PARQUET_NAME
    if config.combined and not normalized_path.exists():
        logger.warning(f"No combined file: {partition_key} has no {NORMALIZED_PARQUET_NAME}")

    with resource_tracker("VCF Export", context=context):
        exported = export_sample_vcfs(
            modules_dir,
            sample_dir,
            export_dir,
            normalized_parquet=normalized_path,
            modules=config.modules or None,
            compression=config.compression,
            combined=config.combined,
        )
        for item in exported:
            logger.info(f"  {item.name}: {item.rows} variants")
        exported_files = [item.name for item in exported]

    total_size_mb = sum(
        f.stat().st_size for f in export_dir.iterdir() if f.is_file() and not f.name.startswith(".")
    ) / (1024 * 1024)

    metadata_dict = {
        "partition_key": MetadataValue.text(partition_key),
        "user_name": MetadataValue.text(user_name),
        "sample_name": MetadataValue.text(sample_name),
        "export_dir": MetadataValue.path(str(export_dir.absolute())),
        "exported_files": MetadataValue.text(", ".join(exported_files)),
        "file_count": MetadataValue.int(len(exported_files)),
        "total_size_mb": MetadataValue.float(round(total_size_mb, 2)),
        "compression": MetadataValue.text(config.compression),
        "combined": MetadataValue.bool(config.combined),
    }

    logger.info(
        f"VCF export complete: {len(exported_files)} files, "
        f"{total_size_mb:.2f} MB total"
    )

    return Output(export_dir, metadata=metadata_dict)
