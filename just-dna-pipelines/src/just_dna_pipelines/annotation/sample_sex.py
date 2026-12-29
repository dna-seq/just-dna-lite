"""A sample's sex as its genome shows it, for a sample whose sex nobody has given (Anton, 2026-12-26: "can we not detect
male female from genomes if they are not manually set?").

It is read from the number of X chromosomes alone, by just-vcf's own measurement and thresholds
(`just_vcf.karyotype`, measured on whole genomes of people of known sex): the share of heterozygous calls on X and the
depth of X against chromosome 20, which must agree where both are there. One X reads Male, two read Female.

Chromosome Y is left out on purpose. This works on the normalized parquet, whose quality filter has dropped the
shallow calls, and what stays on a woman's Y is reads that belong elsewhere at full depth: one two-X genome's Y read
0.37 of chromosome 20's depth in its VCF and 1.23 after the filter, which is "XXY". So a person with XXY reads Female here and one with a single X and no Y reads Male, which the page says.

The answer is shown where no sex was given and is never saved over one. No analysis reads it; the report's *Ages and
risks* does, for a condition counted in one sex alone (`age_risk.known_sexes`), and so does a result that matters in one.

A dog is read by depth alone (`_dog`): X past its shared end against chromosome 20. The cuts were set on the 219 public
dogs of EVA PRJEB24066, run through this app's depth filter: with chromosome 20 read 20 times or more, one X gave at
most 0.72 and two gave at least 0.95, and nothing lay between. Eleven of them have a recorded sex that could be matched
by name; nine agree, and the two that do not (LJ2, LJ8, recorded female) show one X by depth and by their few
heterozygous calls. The heterozygous share is no line of its own in a dog: inbred females reach 0.01. No other animal
has been tested, so none is answered.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal, Mapping, Optional

import polars as pl
from just_vcf.karyotype import DEPTH_REFERENCE_CHROM, XCopies, estimate, measure
from just_vcf.schema import CallsetType, ContentFilter
from pydantic import BaseModel

from just_dna_pipelines.species import HUMAN_ID

DOG_ID = "canis_lupus_familiaris"
DOG_X_FROM = 7_000_000             # X's shared end with Y stops near 6.6 Mb
DOG_ONE_X_MAX, DOG_TWO_X_MIN, DOG_TWO_X_MAX = 0.80, 0.90, 1.25
DOG_MIN_DEPTH = 20                 # under it the depth filter lifts a single X towards two (0.89 at 15 to 20)
DOG_MIN_SITES = 1_000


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


def _dog(normalized: Path, facet: Mapping[str, Any]) -> SexReading:
    """A dog's sex from the depth of its X against chromosome 20."""
    if facet.get("callset_type") != CallsetType.WGS.value:
        return SexReading(basis="Read for whole genomes of dogs only.")
    x = (pl.col("chrom") == "X") & (pl.col("start") >= DOG_X_FROM)
    auto = pl.col("chrom") == DEPTH_REFERENCE_CHROM
    found = (pl.scan_parquet(normalized).filter((x | auto) & pl.col("DP").is_not_null())
             .select(x_n=x.sum(), auto_n=auto.sum(), x_dp=pl.col("DP").filter(x).mean(),
                     auto_dp=pl.col("DP").filter(auto).mean(),
                     one_letter=(x & ~pl.col("GT").str.contains(r"[/|]")).sum()).collect().row(0, named=True))
    if min(found["x_n"], found["auto_n"]) < DOG_MIN_SITES:
        return SexReading(basis="The file has too few calls with a read depth on chromosome X or 20 to tell.")
    ratio = found["x_dp"] / found["auto_dp"]
    if ratio <= DOG_ONE_X_MAX:
        return SexReading(sex="Male", basis="Read from chromosome X: the file shows one copy.")
    if (DOG_TWO_X_MIN <= ratio <= DOG_TWO_X_MAX and found["auto_dp"] >= DOG_MIN_DEPTH
            and found["one_letter"] <= found["x_n"] / 2):
        return SexReading(sex="Female", basis="Read from chromosome X: the file shows two copies.")
    return SexReading(basis="The file does not settle how many X chromosomes there are.")


def read_sex(normalized: Path, facet: Mapping[str, Any]) -> SexReading:
    """The sex the sample's normalized file shows. `facet` is the record normalization keeps beside it."""
    if facet.get("species") == DOG_ID:
        return _dog(normalized, facet)
    if facet.get("species") not in (None, HUMAN_ID):
        return SexReading(basis="Read for people and dogs only.")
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
