"""GIAB HG002 v4.2.1: the GRCh37 benchmark lifted to GRCh38 through each chain, against the GRCh38 benchmark.

Usage: liftover_ground_truth.py GIAB_DIR OUT_DIR STORE CHAIN_DIR

GIAB_DIR holds GIAB's v4.2.1 HG002 files (NISTv4.2.1/GRCh37 and /GRCh38 on GIAB's FTP):
`HG002_GRCh37_1_22_v4.2.1_benchmark.vcf.gz`, `HG002_GRCh38_1_22_v4.2.1_benchmark.vcf.gz` and
`HG002_GRCh38_1_22_v4.2.1_benchmark_noinconsistent.bed`. STORE is a just-vcf reference store with one
GRCh37 and one GRCh38 collection (`pipelines prepare-liftover` makes one); CHAIN_DIR holds
`GRCh37_to_GRCh38.chain.gz` (Ensembl) and `hg19ToHg38.over.chain.gz` (UCSC). Results: OUT_DIR/summary.json.
Every row is normalized by just-dna-lite's `normalize_vcf` with no quality filter. A lifted row counts
only inside the GRCh38 benchmark regions (noinconsistent BED). Buckets: exact (chrom, start, ref, alt,
genotype in the truth), same position other call, position absent (split: hom-ref after a REF/ALT swap,
which the truth never lists, and the rest).
"""
import json
import sys
from pathlib import Path

import polars as pl
from just_dna_format.vrs import normalize_chrom

from just_dna_pipelines.annotation.liftover import LiftoverInputs
from just_dna_pipelines.annotation.normalization import normalize_vcf
from just_dna_pipelines.module_config import QualityFilters

giab, out, store, chains = (Path(arg) for arg in sys.argv[1:5])
CHAINS = {"ensembl": chains / "GRCh37_to_GRCh38.chain.gz", "ucsc": chains / "hg19ToHg38.over.chain.gz"}
NO_FILTER = QualityFilters(pass_filters=None, min_depth=None, min_qual=None)
KEY = ["chrom", "start", "ref", "alt", "genotype"]


def frame(path: Path) -> pl.DataFrame:
    return (
        pl.read_parquet(path, columns=["chrom", "start", "ref", "alt", "genotype"])
        .with_columns(pl.col("genotype").list.join("/").alias("genotype"))
    )


def run(name: str, vcf: Path, lift: LiftoverInputs | None) -> pl.DataFrame:
    target = out / name
    parquet = target / "user_vcf_normalized.parquet"
    if not parquet.exists():
        result = normalize_vcf(vcf, NO_FILTER, target, run_tag=name, liftover=lift)
        (target / "result.json").write_text(result.model_dump_json(indent=1))
    return frame(parquet)


def bed(path: Path) -> pl.DataFrame:
    raw = pl.read_csv(path, separator="\t", has_header=False, new_columns=["chrom", "s", "e"], schema_overrides={"chrom": pl.String})
    names = {c: normalize_chrom(c) for c in raw["chrom"].unique().to_list()}
    return raw.with_columns(pl.col("chrom").replace(names)).sort("chrom", "s")


def inside(rows: pl.DataFrame, regions: pl.DataFrame) -> pl.DataFrame:
    rows = rows.with_columns((pl.col("start").cast(pl.Int64) - 1).alias("_p")).sort("chrom", "_p")
    joined = rows.join_asof(regions.rename({"s": "_p"}).with_columns(pl.col("_p").cast(pl.Int64)), on="_p", by="chrom", strategy="backward")
    return joined.filter(pl.col("e").is_not_null() & (pl.col("_p") < pl.col("e"))).drop("_p", "e")


truth = run("grch38", giab / "HG002_GRCh38_1_22_v4.2.1_benchmark.vcf.gz", None)
regions = bed(giab / "HG002_GRCh38_1_22_v4.2.1_benchmark_noinconsistent.bed")
truth_pos = truth.select("chrom", "start").unique()
summary: dict = {"truth_rows": truth.height}
lifted: dict[str, pl.DataFrame] = {}
for chain_name, chain in CHAINS.items():
    rows = run(f"lift_{chain_name}", giab / "HG002_GRCh37_1_22_v4.2.1_benchmark.vcf.gz", LiftoverInputs(chain=chain, reference=store))
    lifted[chain_name] = rows
    scored = inside(rows, regions).with_columns(
        kind=pl.when((pl.col("ref").str.len_chars() == 1) & (pl.col("alt").str.len_chars() == 1)).then(pl.lit("snv")).otherwise(pl.lit("indel")),
        homref=pl.col("genotype").str.split("/").list.set_difference(pl.concat_list(pl.col("ref"))).list.len() == 0)
    exact = scored.join(truth, on=KEY, how="semi")
    rest = scored.join(truth, on=KEY, how="anti")
    same_pos = rest.join(truth_pos, on=["chrom", "start"], how="semi")
    absent = rest.join(truth_pos, on=["chrom", "start"], how="anti")
    counts = {
        "lifted_rows": rows.height,
        "in_truth_regions": scored.height,
        "exact": exact.group_by("kind").len().sort("kind").rows(),
        "same_position_other_call": same_pos.group_by("kind", "homref").len().sort("kind", "homref").rows(),
        "position_absent": absent.group_by("kind", "homref").len().sort("kind", "homref").rows(),
        "result": json.loads((out / f"lift_{chain_name}" / "result.json").read_text()) | {"facet": None},
    }
    summary[chain_name] = counts
    same_pos.write_parquet(out / f"{chain_name}_same_pos.parquet")
    absent.write_parquet(out / f"{chain_name}_absent.parquet")

only_e = lifted["ensembl"].join(lifted["ucsc"], on=KEY, how="anti")
only_u = lifted["ucsc"].join(lifted["ensembl"], on=KEY, how="anti")
for label, part in {"only_ensembl": only_e, "only_ucsc": only_u}.items():
    part.write_parquet(out / f"{label}.parquet")
    inr = inside(part, regions)
    summary[label] = {
        "rows": part.height,
        "in_truth_regions": inr.height,
        "exact_in_truth": inr.join(truth, on=KEY, how="semi").height,
        "by_chrom": part.group_by("chrom").len().sort("len", descending=True).head(8).rows(),
    }
(out / "summary.json").write_text(json.dumps(summary, indent=1, default=str))
print(json.dumps(summary, indent=1, default=str))
