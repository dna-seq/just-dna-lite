"""A VCF read, quality-filtered and written as the normalized parquet every annotation path reads.

`normalize_vcf` is the whole of `user_vcf_normalized`'s work, without Dagster, so tests and scripts run
the same code the asset runs. It writes two files into the output directory, each through a temp name
replaced at the end: the normalized parquet, and `restoration.FILTERED_OUT_SITES_NAME`, the positions of
the records the quality filter dropped (restoration must not read them as absent).
"""
from pathlib import Path

import polars as pl
from pydantic import BaseModel, Field

from just_dna_pipelines.annotation.chromosomes import (
    rewrite_chromosome_column_strip_chr_prefix,
)
from just_dna_pipelines.annotation.restoration import FILTERED_OUT_SITES_NAME
from just_dna_pipelines.io import read_vcf_file, resolve_split_multiallelic_genotypes
from just_dna_pipelines.module_config import QualityFilters, build_quality_filter_expr

NORMALIZED_PARQUET_NAME = "user_vcf_normalized.parquet"


class NormalizationResult(BaseModel):
    """What `normalize_vcf` wrote and counted."""

    output_path: Path
    filtered_out_path: Path
    row_count: int
    rows_before_filter: int | None = None
    filtered_out_sites: int = 0
    split_rows_resolved: int = 0
    split_groups_resolved: int = 0
    split_groups_skipped: dict[str, int] = Field(default_factory=dict)


def normalize_vcf(
    vcf_path: Path,
    filters: QualityFilters,
    output_dir: Path,
    run_tag: str,
    compression: str = "zstd",
    info_fields: list[str] | None = None,
    format_fields: list[str] | None = None,
) -> NormalizationResult:
    """Read `vcf_path`, filter it by `filters`, and write the normalized parquet into `output_dir`.

    `run_tag` names the temp files (one set per run: two runs of one sample can overlap, and a shared
    temp name made one read the other's half-written file). The last replace wins.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / NORMALIZED_PARQUET_NAME
    lf = read_vcf_file(
        vcf_path,
        info_fields=info_fields,
        save_parquet=None,
        with_formats=True,
        format_fields=format_fields,
    )
    names = lf.collect_schema().names()
    if "id" in names and "rsid" not in names:
        lf = lf.rename({"id": "rsid"})
    if "chrom" in names:
        lf = rewrite_chromosome_column_strip_chr_prefix(lf, chrom_col="chrom")

    rows_before_filter: int | None = None
    filter_expr = build_quality_filter_expr(filters, lf.collect_schema().names())
    # `filter` keeps only rows where the expression is true, so a null verdict is a drop too.
    filtered_out_lf = (
        lf.filter(~filter_expr.fill_null(False)) if filter_expr is not None else lf.head(0)
    ).select("chrom", "start").unique().sort(["chrom", "start"])
    if filter_expr is not None:
        rows_before_filter = lf.select(pl.len()).collect().item()
        lf = lf.filter(filter_expr)

    temp_output_path = output_path.with_name(f"{output_path.stem}.{run_tag}.tmp{output_path.suffix}")
    lf.sink_parquet(str(temp_output_path), compression=compression)
    # Resolved from the written parquet, not the VCF: finding the shared positions scans the frame
    # twice, and a second VCF parse would cost more than this rewrite.
    resolved_lf, split = resolve_split_multiallelic_genotypes(pl.scan_parquet(str(temp_output_path)))
    if split.rows_resolved:
        split_path = temp_output_path.with_name(f"{output_path.stem}.{run_tag}.split.tmp{output_path.suffix}")
        resolved_lf.sink_parquet(str(split_path), compression=compression)
        split_path.replace(temp_output_path)
    row_count = pl.scan_parquet(str(temp_output_path)).select(pl.len()).collect().item()

    filtered_out_path = output_dir / FILTERED_OUT_SITES_NAME
    filtered_out_temp = filtered_out_path.with_name(
        f"{filtered_out_path.stem}.{run_tag}.tmp{filtered_out_path.suffix}"
    )
    filtered_out_lf.sink_parquet(str(filtered_out_temp), compression=compression)
    filtered_out_count = pl.scan_parquet(str(filtered_out_temp)).select(pl.len()).collect().item()
    # Replaced right before the parquet, so a sample that never had a record gets none until its
    # parquet is complete; a missing record turns restoration off (hf_logic), never on.
    filtered_out_temp.replace(filtered_out_path)
    temp_output_path.replace(output_path)

    return NormalizationResult(
        output_path=output_path,
        filtered_out_path=filtered_out_path,
        row_count=row_count,
        rows_before_filter=rows_before_filter,
        filtered_out_sites=filtered_out_count,
        split_rows_resolved=split.rows_resolved,
        split_groups_resolved=split.groups_resolved,
        split_groups_skipped=split.groups_skipped,
    )
