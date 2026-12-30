"""The variants that move one person's one polygenic score most, as a table to download (the old PRS tab's extract).

``uv run`` as a process of its own (``python -m just_dna_pipelines.annotation.score_variants``): a whole genome's
genotypes and just-prs's reference letters are read into memory for it, which the API gives back by the process ending.
"""

import sys
from pathlib import Path
from typing import Optional

import polars as pl
from just_prs import resolve_cache_dir
from just_prs.contributions import extract_prs_contributions
from just_prs.prs_catalog import PRSCatalog
from pydantic import BaseModel

from just_dna_pipelines.annotation.module_prs import _genotypes, partial_file, rows_the_curve_counted
from just_dna_pipelines.prs_files import shared_catalog
from just_dna_pipelines.runtime import load_env

#: What just-prs's join reads of a genotype file.
GENOTYPE_COLUMNS: tuple[str, ...] = ("chrom", "pos", "ref", "alt", "GT", "genotype", "rsid", "filter")


class ScoreVariantsRequest(BaseModel):
    """One extract: the sample's normalized parquet, the score, how many variants (none: all) and where to."""

    normalized: Path
    pgs_id: str
    top: Optional[int] = None
    restore: bool = True
    output: Path


def write_score_variants(asked: ScoreVariantsRequest) -> float:
    """Write the score's *top* variants by the size of what each adds to this person's score, largest first, as a
    parquet or, by the output's name, a CSV. Read the way `module_prs.just_prs_scorer` reads the score, so all of them
    add up to it; the sum of the rows written is returned.

    The genotypes are handed over as just-prs names them: given the parquet itself it looks for ``pos``, which
    polars-bio calls ``start``, and fails."""
    catalog = shared_catalog(PRSCatalog, resolve_cache_dir())
    restore = asked.restore and not partial_file(asked.normalized)
    universe, off_panel = rows_the_curve_counted(catalog, restore)
    genotypes = _genotypes(asked.normalized, off_panel)
    names = genotypes.collect_schema().names()
    parquet = asked.output.with_suffix(".parquet")
    result = extract_prs_contributions(
        asked.normalized, asked.pgs_id, genome_build="GRCh38", cache_dir=resolve_cache_dir() / "scores",
        pgs_id=asked.pgs_id, genotypes_lf=genotypes.select([c for c in GENOTYPE_COLUMNS if c in names]),
        reference_restoration=restore,
        reference_universe=universe,
        top_n=asked.top, output=parquet, sample_build="GRCh38",
        strand_flips=catalog.resolve_strand_flips(None, "GRCh38"))
    if asked.output.suffix == ".csv":
        pl.read_parquet(parquet).write_csv(asked.output)
        parquet.unlink()
    return result.score


if __name__ == "__main__":
    load_env()
    write_score_variants(ScoreVariantsRequest.model_validate_json(sys.argv[1]))
