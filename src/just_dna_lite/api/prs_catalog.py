"""The PGS Catalog's scores to choose from, searched as the Reflex PRS tab searches (Anton, 2026-12-21: the cohort's
Polygenic scores tab "similar to current UI ... datagrid with selection").

One just-prs `PRSCatalog` per process, built on the first request (about 2 s) and reused: its search matches a
score's id, names, reported trait and EFO terms, plus every word of the query among the labels and aliases of its
curated concept ("night owl" finds chronotype), as the Reflex trait search does. Scores just-prs quarantines are left
out, as there. Each row says whether a percentile can be given (``percentile_available``: the score has a reference
distribution), since a score without one is scored with a match rate and a caveat only (PGS000018, 2026-12-22).
"""

from __future__ import annotations

import threading
from typing import Optional

import polars as pl
from just_prs import resolve_cache_dir
from just_prs.prs_catalog import PRSCatalog
from pydantic import BaseModel, Field

GENOME_BUILD = "GRCh38"
REFERENCE_PANEL = "1000g"

_LOCK = threading.Lock()
_CATALOG: Optional[PRSCatalog] = None
_WITH_REFERENCE: Optional[frozenset[str]] = None
_DISTRIBUTIONS: Optional[pl.DataFrame] = None


class PrsScoreRow(BaseModel):
    pgs_id: str
    name: str = ""
    trait: str = Field("", description="The trait as the publication reports it")
    trait_efo: str = ""
    concept: str = Field("", description="just-prs's curated concept label; empty when not curated")
    n_variants: Optional[int] = None
    quality_label: str = ""
    curation_status: str = ""
    higher_percentile_means: str = Field("", description="Curated reading; empty unless resolved")
    percentile_available: bool = Field(description="The score has a reference distribution, so a percentile is given")


class PrsScorePage(BaseModel):
    total: int
    scores: list[PrsScoreRow]


def catalog() -> tuple[PRSCatalog, frozenset[str]]:
    """The process's catalog and the ids with a reference distribution, built once."""
    global _CATALOG, _WITH_REFERENCE
    with _LOCK:
        if _CATALOG is None or _WITH_REFERENCE is None:
            built = PRSCatalog(cache_dir=resolve_cache_dir())
            ids = built.reference_distributions(REFERENCE_PANEL, allow_network=False).select("pgs_id").unique().collect()
            _CATALOG, _WITH_REFERENCE = built, frozenset(ids["pgs_id"].to_list())
        return _CATALOG, _WITH_REFERENCE


def distributions() -> pl.DataFrame:
    """The reference panel's distribution per score and superpopulation, what a chart draws its curves from (the
    PRS tab reads the same frame, `prs_ui.mixin._chart_distributions`); collected once per process."""
    global _DISTRIBUTIONS
    prs, _ = catalog()
    with _LOCK:
        if _DISTRIBUTIONS is None:
            _DISTRIBUTIONS = prs.reference_distributions(REFERENCE_PANEL, allow_network=False).collect()
        return _DISTRIBUTIONS


def _text(value: object) -> str:
    return "" if value is None else str(value)


def search_scores(query: str, limit: int, offset: int) -> PrsScorePage:
    """Scores matching *query* (all when empty), one page of them: those whose reported trait or curated concept
    names the query first (a "height" search once opened on BMI scores matched through other terms), then curated
    ones, then by id."""
    prs, with_reference = catalog()
    term = query.strip().lower()
    named = (pl.col("trait_reported").str.to_lowercase().str.contains(term, literal=True).fill_null(False)
             | pl.col("concept_label").str.to_lowercase().str.contains(term, literal=True).fill_null(False))
    frame = (prs.search(query, genome_build=GENOME_BUILD)
             .with_columns((named if term else pl.lit(False)).alias("_named"),
                           pl.col("curation_status").eq("resolved").fill_null(False).alias("_resolved"))
             .sort(["_named", "_resolved", "pgs_id"], descending=[True, True, False])
             .collect())
    page = frame.slice(offset, limit)
    rows = []
    for r in page.iter_rows(named=True):
        status = _text(r.get("curation_status"))
        rows.append(PrsScoreRow(
            pgs_id=r["pgs_id"], name=_text(r.get("name")), trait=_text(r.get("trait_reported")),
            trait_efo=_text(r.get("trait_efo")), concept=_text(r.get("concept_label")),
            n_variants=r.get("n_variants"), quality_label=_text(r.get("quality_label")), curation_status=status,
            higher_percentile_means=_text(r.get("higher_percentile_means")) if status == "resolved" else "",
            percentile_available=r["pgs_id"] in with_reference,
        ))
    return PrsScorePage(total=frame.height, scores=rows)
