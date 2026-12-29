"""A sample's sex as its genome shows it, for a sample whose sex nobody has given (Anton, 2026-12-26: "can we not detect
male female from genomes if they are not manually set?").

It is read from the number of X chromosomes alone, by just-vcf's own measurement and thresholds
(`just_vcf.karyotype`, measured on whole genomes of people of known sex): the share of heterozygous calls on X and the
depth of X against chromosome 20, which must agree where both are there. One X reads Male, two read Female.

Chromosome Y is left out on purpose. This works on the normalized parquet, whose quality filter has dropped the
shallow calls, and what stays on a woman's Y is reads that belong elsewhere at full depth: one two-X genome's Y read
0.37 of chromosome 20's depth in its VCF and 1.23 after the filter, which is "XXY". So a person with XXY reads Female here and one with a single X and no Y reads Male, which the page says.

The answer is shown where no sex was given and is never saved over one. No analysis reads it; the report's *Ages and
risks* does, for a condition counted in one sex alone (`age_risk.known_sexes`).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal, Mapping, Optional

import polars as pl
from just_vcf.karyotype import DEPTH_REFERENCE_CHROM, XCopies, estimate, measure
from just_vcf.schema import CallsetType, ContentFilter
from pydantic import BaseModel

from just_dna_pipelines.species import HUMAN_ID


class SexReading(BaseModel):
    """`sex` is None when the file does not settle it; `basis` says from what it was read, or why it was not."""

    sex: Optional[Literal["Male", "Female"]] = None
    basis: str = ""


def _calls(normalized: pl.LazyFrame) -> pl.LazyFrame:
    """The normalized parquet's rows in the columns `just_vcf.karyotype.measure` reads. The rows are those the quality
    filter kept, so none carries a failed filter, and `ref` is read on every one."""
    alts = pl.col("alt").fill_null("").str.split("|").list.filter(pl.element() != "")
    texts = pl.List(pl.String)
    return normalized.select(
        "chrom",
        pl.col("start").alias("pos"),
        alts.alias("alts"),
        pl.concat_list(pl.col("ref"), alts).alias("source_alleles"),
        pl.col("GT").str.replace_all("|", "/", literal=True).str.split("/")
        .list.eval(pl.element().cast(pl.Int32, strict=False)).alias("gt"),
        pl.col("DP").alias("dp"),
    ).with_columns(
        pl.col("source_alleles").list.gather(pl.col("gt"), null_on_oob=True).alias("gt_alleles"),
        pl.lit(None, dtype=pl.List(pl.Int32)).alias("ad"),     # only for a balance the answer does not use
        pl.lit("assay").alias("evidence_basis"),
        pl.lit(None, dtype=texts).alias("filters"),
        pl.lit(None, dtype=texts).alias("sample_filters"),
        pl.lit(None, dtype=pl.String).alias("split_signal"),
        pl.lit(None, dtype=pl.String).alias("ref_check"),
    )


def read_sex(normalized: Path, facet: Mapping[str, Any]) -> SexReading:
    """The sex the sample's normalized file shows. `facet` is the record normalization keeps beside it."""
    if facet.get("species") not in (None, HUMAN_ID):
        return SexReading(basis="Read for human genomes only.")
    kind = CallsetType(facet["callset_type"]) if facet.get("callset_type") else None
    lf = pl.scan_parquet(normalized)
    if kind is not CallsetType.ARRAY:
        # X, and the chromosome its depth is set against; a chip's X is set against all its other chromosomes.
        lf = lf.filter(pl.col("chrom").is_in(["X", DEPTH_REFERENCE_CHROM]))
    label = facet.get("assembly_label")
    found = estimate(measure(_calls(lf), label), "normalized", label, kind,
                     content_filter=ContentFilter(facet["content_filter"]) if facet.get("content_filter") else None)
    het = found.x_heterozygosity
    if found.x_copies is None:
        return SexReading(basis=f"The file does not settle how many X chromosomes there are ({found.x_copies_reason}).")
    if found.x_copies is XCopies.ONE:
        return SexReading(sex="Male", basis="Read from chromosome X: the file shows one copy.")
    if het is not None and het.haploid_alt_sites > het.diploid_alt_sites:
        # The caller wrote one X, and only depth says two. The filter drops shallow calls, which lifts the depth of a
        # single X in a thinly read genome, so this is no answer.
        return SexReading(basis="The file does not settle how many X chromosomes there are (its caller wrote one, the depth shows two).")
    return SexReading(sex="Female", basis="Read from chromosome X: the file shows two copies.")
