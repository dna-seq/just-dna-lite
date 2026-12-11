"""RM15 spike: just-dna-lite's normalization (polars-bio) against just_vcf.load, on one VCF.

Counts only, never a row. Run with just-vcf layered in, since it is not a dependency yet:

    JUST_VCF_CACHE_DIR=/data/just-dna-cache/just-vcf nice -n 18 \
        uv run --no-cache --with-editable /data/sources/just-vcf python -I scripts/vcf_reader_parity.py VCF OUT_DIR

Contig names are folded on both sides through normalize_chrom before the join. 2026-12-11, at just-vcf
456841c: antku_small and Anton's genome equal on every row; Livia's equal on 4,657,289 rows, 10,494 kept
only by ours, each INFO/DP >= 10 with FORMAT/DP < 10 (just-vcf S3, S6).
"""
import json
import resource
import sys
import time
from pathlib import Path

import just_vcf
import polars as pl
from just_dna_format.vrs import normalize_chrom
from just_dna_pipelines.annotation.chromosomes import (
    rewrite_chromosome_column_strip_chr_prefix,
)
from just_dna_pipelines.io import read_vcf_file, resolve_split_multiallelic_genotypes
from just_dna_pipelines.module_config import (
    MODULES_CONFIG,
    QualityFilters,
    build_quality_filter_expr,
)

vcf = Path(sys.argv[1]); out = Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
filters = MODULES_CONFIG.quality_filters or QualityFilters()
print("filters", filters.model_dump())

def finish(lf: pl.LazyFrame, tag: str) -> tuple[pl.DataFrame, int, int]:
    expr = build_quality_filter_expr(filters, lf.collect_schema().names())
    before = lf.select(pl.len()).collect().item()
    kept = lf.filter(expr) if expr is not None else lf
    p = out / f"{tag}.parquet"
    kept.sink_parquet(p)
    return pl.read_parquet(p), before, 0

t = time.time()
old = read_vcf_file(vcf, save_parquet=None, with_formats=True)
old = old.rename({"id": "rsid"})
old = rewrite_chromosome_column_strip_chr_prefix(old, chrom_col="chrom")
old_df, old_before, _ = finish(old, "old")
old_df, split = resolve_split_multiallelic_genotypes(old_df.lazy())
old_df = old_df.collect()
t_old = time.time() - t

t = time.time()
loaded = just_vcf.load(vcf)
fac = loaded.facets.collect()
flagged = loaded.calls.filter(pl.col("split_signal").is_not_null()).select(pl.len()).collect().item()
if flagged:
    loaded = just_vcf.rejoin_split(loaded)
c = loaded.calls
gt_txt = pl.col("gt").list.eval(pl.element().cast(pl.String).fill_null(".")).list.join(
    pl.when(pl.col("phased").list.get(1, null_on_oob=True).fill_null(False)).then(pl.lit("|")).otherwise(pl.lit("/")))
new = c.select(
    pl.col("chrom"),
    pl.col("pos").alias("start"), pl.col("end_pos").alias("end"),
    pl.col("ids").list.join(";").fill_null("").alias("rsid"),
    pl.col("source_ref").alias("ref"),
    pl.col("alts").list.join("|").alias("alt"),
    pl.col("qual").cast(pl.Float64),
    pl.col("filters").list.join(";").fill_null("").alias("filter"),
    pl.col("dp").cast(pl.Int32).alias("DP"),
    pl.col("gq").cast(pl.Int32).alias("GQ"),
    gt_txt.alias("GT"),
    pl.col("gt_alleles").list.drop_nulls().list.sort().alias("genotype"),
)
new_df, new_before, _ = finish(new, "new")
t_new = time.time() - t

key = ["chrom", "start", "ref", "alt"]

def fold(df: pl.DataFrame) -> pl.DataFrame:
    """Contig names through the format's normalize_chrom, as the annotation engine reads them."""
    names = df["chrom"].unique().to_list()
    return df.with_columns(pl.col("chrom").replace({c: normalize_chrom(c) for c in names if c is not None}))

o = fold(old_df.with_columns(pl.col("alt").str.replace_all("<NON_REF>", "<*>", literal=True)))
new_df = fold(new_df)
j = o.join(new_df, on=key, how="full", suffix="_new", coalesce=True, nulls_equal=True)
primary = [str(i) for i in range(1, 23)] + ["X", "Y", "MT"]
only_old = j.filter(pl.col("GT_new").is_null() & pl.col("GT").is_not_null()).height
only_new = j.filter(pl.col("GT").is_null() & pl.col("GT_new").is_not_null()).height
both = j.filter(pl.col("GT").is_not_null() & pl.col("GT_new").is_not_null())
geno_diff = both.filter(pl.col("genotype") != pl.col("genotype_new")).height
gt_diff = both.filter(pl.col("GT") != pl.col("GT_new")).height
rsid_diff = both.filter(pl.col("rsid") != pl.col("rsid_new")).height
res = {
    "file": vcf.name, "facet": fac.select("assembly_label", "assembly_label_basis", "absence_means").to_dicts(),
    "dropped_fields": fac["dropped_fields"].to_list() if "dropped_fields" in fac.columns else None,
    "warnings": len(loaded.warnings),
    "old": {"rows_raw": old_before, "kept": old_df.height, "split_resolved": split.rows_resolved, "secs": round(t_old, 1), "cols": old_df.columns},
    "new": {"rows_raw": new_before, "kept": new_df.height, "split_flagged": flagged, "secs": round(t_new, 1),
            "blocks": loaded.blocks.select(pl.len()).collect().item()},
    "keys_only_old": only_old, "keys_only_new": only_new, "keys_both": both.height,
    "primary_only_old": j.filter(pl.col("GT_new").is_null() & pl.col("GT").is_not_null() & pl.col("chrom").is_in(primary)).height,
    "primary_only_new": j.filter(pl.col("GT").is_null() & pl.col("GT_new").is_not_null() & pl.col("chrom").is_in(primary)).height,
    "genotype_differs": geno_diff, "GT_differs": gt_diff, "rsid_differs": rsid_diff,
    "maxrss_gb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6, 2),
}
print(json.dumps(res, indent=1, default=str))
j.write_parquet(out / "joined.parquet")
