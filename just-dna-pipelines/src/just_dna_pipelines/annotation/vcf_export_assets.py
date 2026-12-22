"""
Dagster assets for exporting annotated parquets to VCF format.

Produces per-module VCF files, an optional Ensembl VCF, and a combined
VCF with all annotations packed into INFO fields.
"""

from pathlib import Path

from dagster import (
    AssetExecutionContext,
    AssetIn,
    MetadataValue,
    Output,
    asset,
)

from just_dna_pipelines.annotation.assets import user_vcf_partitions
from just_dna_pipelines.annotation.configs import VcfExportConfig
from just_dna_pipelines.annotation.resources import get_user_output_dir
from just_dna_pipelines.annotation.vcf_export_logic import (
    VCF_EXPORTS_DIRNAME,
    export_sample_vcfs,
)
from just_dna_pipelines.runtime import resource_tracker


@asset(
    description=(
        "Export annotated parquets to VCF format. Produces per-module VCF files, "
        "an optional Ensembl-annotated VCF, and a combined VCF with all annotations "
        "packed into INFO fields."
    ),
    compute_kind="vcf_export",
    group_name="user_exports",
    partitions_def=user_vcf_partitions,
    io_manager_key="user_asset_io_manager",
    ins={
        "user_hf_module_annotations": AssetIn(),
        "user_vcf_normalized": AssetIn(),
    },
    metadata={
        "partition_type": "user",
        "output_format": "vcf",
        "storage": "output",
    },
)
def user_vcf_exports(
    context: AssetExecutionContext,
    user_hf_module_annotations: Path,
    user_vcf_normalized: Path,
    config: VcfExportConfig,
) -> Output[Path]:
    """Export annotated parquets to VCF format.

    Output directory::

        data/output/users/{partition_key}/vcf_exports/
            {module}_annotated.vcf.gz
            ensembl_annotated.vcf.gz   (if Ensembl parquet exists)
            all_annotations.vcf.gz     (combined)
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

    modules_dir = user_hf_module_annotations
    if not modules_dir.is_dir():
        modules_dir = modules_dir.parent

    sample_dir = get_user_output_dir() / partition_key
    export_dir = sample_dir / VCF_EXPORTS_DIRNAME

    normalized_path = user_vcf_normalized
    if normalized_path.is_dir():
        candidates = list(normalized_path.glob("*.parquet"))
        if candidates:
            normalized_path = candidates[0]

    with resource_tracker("VCF Export", context=context):
        exported = export_sample_vcfs(
            modules_dir,
            sample_dir,
            export_dir,
            normalized_parquet=normalized_path,
            modules=config.modules or None,
            compression=config.compression,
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
    }

    logger.info(
        f"VCF export complete: {len(exported_files)} files, "
        f"{total_size_mb:.2f} MB total"
    )

    return Output(export_dir, metadata=metadata_dict)
