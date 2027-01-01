"""The PGS Catalog's scores to choose from, searched by name, trait and curated concept (Anton, 2026-12-21: the cohort's
Polygenic scores tab "similar to current UI ... datagrid with selection").

One just-prs `PRSCatalog` per process, built on the first request (about 2 s) and reused: its search matches a
score's id, names, reported trait and EFO terms, plus every word of the query among the labels and aliases of its
curated concept ("night owl" finds chronotype). Scores just-prs quarantines are left
out, as there. Each row says whether a percentile can be given (``percentile_available``: the score has a reference
distribution), since a score without one is scored with a match rate and a caveat only (PGS000018, 2026-12-22).
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterable
from typing import Literal, Optional, get_args

import httpx
import polars as pl
from just_prs import resolve_cache_dir
from just_prs.enrich import _compute_z_score
from just_prs.ontology import TraitMetadataIndex, normalize_trait_id
from just_prs.prs_catalog import PRSCatalog
from just_prs.trait_search import group_aliases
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


class CatalogUnavailable(RuntimeError):
    """The catalog's files are not on this computer and could not be downloaded; the message is for the person."""


def _with_reference(built: PRSCatalog) -> frozenset[str]:
    """The ids with a reference distribution. The file is downloaded when this computer has none: the previous
    interface fetched it as it started, and nothing else does before the first score is computed (2026-12-29)."""
    try:
        frame = built.reference_distributions(REFERENCE_PANEL, allow_network=False)
    except FileNotFoundError:
        frame = built.reference_distributions(REFERENCE_PANEL)
    ids = frozenset(frame.select("pgs_id").unique().collect()["pgs_id"].to_list())
    if not ids:  # just-prs answers a failed download with an empty table
        raise FileNotFoundError("the reference distributions could not be downloaded")
    return ids


def catalog() -> tuple[PRSCatalog, frozenset[str]]:
    """The process's catalog and the ids with a reference distribution, built once; a failure is never kept, so the
    next request tries again."""
    global _CATALOG, _WITH_REFERENCE
    with _LOCK:
        if _CATALOG is None or _WITH_REFERENCE is None:
            built = PRSCatalog(cache_dir=resolve_cache_dir())
            try:
                ids = _with_reference(built)
                built.search("", genome_build=GENOME_BUILD).select(pl.len()).collect()  # fetches the list of scores
            except (OSError, httpx.HTTPError) as exc:
                raise CatalogUnavailable(
                    "The list of polygenic scores is not on this computer yet and could not be downloaded (from "
                    "huggingface.co or ftp.ebi.ac.uk). Check the internet connection and open the list again."
                ) from exc
            _CATALOG, _WITH_REFERENCE = built, ids
        return _CATALOG, _WITH_REFERENCE


def curated_directions(pgs_ids: Iterable[str]) -> dict[str, dict[str, object]]:
    """just-prs's curated direction of each of *pgs_ids* as published today (`SCORE_DIRECTION_COLUMNS`), an id it does
    not curate left out. Read from the curation tables alone, so saved scores can be shown before the list of scores is
    on this computer; without the tables nothing is curated."""
    with _LOCK:
        built = _CATALOG
    frame = (built or PRSCatalog(cache_dir=resolve_cache_dir())).score_directions()
    return {str(row["pgs_id"]): row for row in frame.filter(pl.col("pgs_id").is_in(list(pgs_ids))).iter_rows(named=True)}


def heritability_rows(trait_ids: list[str]) -> list[dict]:
    """just-prs's population estimates of how heritable these traits are, one row per study group and source; empty when
    none is mapped or the table can be neither read nor downloaded."""
    with _LOCK:
        built = _CATALOG
    try:
        return (built or PRSCatalog(cache_dir=resolve_cache_dir())).heritability_for_trait(trait_ids)
    except (OSError, httpx.HTTPError):
        return []


#: What a figure of how common a disease is counts (just-prs's `POPULATION_PREVALENCE_TYPES`), in words.
PREVALENCE_WORDS: dict[str, str] = {"lifetime": "chance of getting it over a lifetime",
                                    "point": "share of people who have it or have had it"}
_SEX_WORDS = {"male": "men", "female": "women"}
ABSOLUTE_RISK_BASIS = "absolute_risk_basis"


def _basis_words(figure: dict) -> str:
    """What one row of just-prs's table of how common diseases are counts: which share, of whom, where, whose."""
    people = _SEX_WORDS.get(figure.get("sex") or "", "women and men")
    age = str(figure.get("age_range") or "").strip()
    country = str(figure.get("source_detail") or "").split(",")[0].strip()
    of = ", ".join(x for x in (people, f"ages {age}" if age[:1].isdigit() else age, country) if x)
    return f"{PREVALENCE_WORDS[figure['prevalence_type']]} ({of}; {figure.get('source') or 'source not stated'})"


def with_absolute_risk(rows: list[dict], sex_of: Callable[[], str], ancestry: str) -> list[dict]:
    """*rows* of one person, each with just-prs's absolute risk at the percentile the row shows, and what the figure
    counts (`ABSOLUTE_RISK_BASIS`).

    Worked out when read, never saved with the score: it follows the percentile shown (which `just_prs_scorer` may
    have placed anew) and today's table of how common each disease is, and scores saved earlier get it too. *sex_of*
    answers "male", "female" or "" where not known; it is asked only for a disease with a figure of one sex, since
    finding it reads the sample's record and may read its genome. just-prs takes the other sex's figure when a
    disease has only that one (breast, prostate), so a figure of one sex is shown to that sex alone, the reason given to everyone else. Nothing
    is downloaded; without the table, or for a figure whose row cannot be told, a row carries no absolute risk."""
    with _LOCK:
        built = _CATALOG
    prs = built or PRSCatalog(cache_dir=resolve_cache_dir())
    path, listed = prs.metadata_dir / "trait_prevalence.parquet", prs.metadata_dir / "scores.parquet"
    if not (path.is_file() and listed.is_file()):
        return rows
    index = TraitMetadataIndex(pl.read_parquet(path), "efo_id")
    traits = {i: str(t or "").split(",") for i, t in pl.scan_parquet(listed).select("pgs_id", "trait_efo_id")
              .filter(pl.col("pgs_id").is_in([str(r.get("pgs_id")) for r in rows])).collect().iter_rows()}
    return [{**row, **_absolute_risk(prs, index, traits.get(str(row.get("pgs_id")), []), row, sex_of, ancestry)}
            for row in rows]


def _absolute_risk(prs: PRSCatalog, index: TraitMetadataIndex, trait_ids: list[str], row: dict,
                   sex_of: Callable[[], str], ancestry: str) -> dict:
    # A figure saved with the row (the previous interface did) belongs to another day's table: always replaced.
    none = {"absolute_risk_percent": None, "population_average_percent": None, "risk_ratio_value": None,
            "absolute_risk_text": "", "absolute_risk_status": "unavailable"}
    z_score = _compute_z_score(row.get("percentile"))
    if z_score is None:
        return none
    requested = [i for raw in trait_ids if (i := normalize_trait_id(raw)) is not None]
    listed = index.rows(index.expand(requested))
    sex = sex_of() if any(f["sex"] for f in listed) else ""
    bundle = prs.absolute_risk_bundle(str(row["pgs_id"]), z_score, sex=sex or None, selected_ancestry=ancestry,
                                      allow_network=False)
    best = bundle.best_estimate
    if best is None:
        return {**none, "absolute_risk_status": str(bundle.status), "odds_ratio_vs_average": bundle.odds_ratio_vs_average}
    figures = [f for f in listed if f["source"] == best.prevalence_source
               and f["prevalence"] == best.population_prevalence and f["prevalence_type"] in PREVALENCE_WORDS]
    if not figures:
        return none
    figure = next((f for f in figures if f["sex"] in (None, sex)), None)
    if figure is None:
        only = _SEX_WORDS.get(figures[0]["sex"], figures[0]["sex"])
        return {**none, ABSOLUTE_RISK_BASIS: f"not shown: the figure for this disease is for {only} only"
                                     + ("" if sex else ", and this person's sex is not known")}
    mine, average = best.absolute_risk * 100, best.population_prevalence * 100
    return {"absolute_risk_percent": mine, "population_average_percent": average, "risk_ratio_value": best.risk_ratio,
            "absolute_risk_status": str(bundle.status),
            "absolute_risk_text": f"{mine:.1f}% (pop. avg: {average:.1f}%)", ABSOLUTE_RISK_BASIS: _basis_words(figure)}


def distributions() -> pl.DataFrame:
    """The reference panel's distribution per score and superpopulation, what a chart draws its curves from;
    collected once per process."""
    global _DISTRIBUTIONS
    prs, _ = catalog()
    with _LOCK:
        if _DISTRIBUTIONS is None:
            _DISTRIBUTIONS = prs.reference_distributions(REFERENCE_PANEL, allow_network=False).collect()
        return _DISTRIBUTIONS


def _text(value: object) -> str:
    return "" if value is None else str(value)


# What the table filters (`just_dna_lite.api.table_filters`) become once they know the columns: a predicate, or None.
RowFilter = Callable[[pl.Schema], Optional[pl.Expr]]
ScoreSort = Literal["concept", "pgs_id", "n_variants", "quality_label", "higher_percentile_means"]
TraitSort = Literal["trait", "also_known_as", "n_scores", "n_with_percentile"]
# Best last, so descending puts the best first; a label not listed here sorts last either way.
_QUALITY_ORDER = {"very low": 0, "low": 1, "moderate": 2, "high": 3}


def _blank_last(expr: pl.Expr) -> pl.Expr:
    """Text ordered without regard to case, an empty cell as null, so it sorts last in both directions."""
    text = expr.cast(pl.String).str.strip_chars().str.to_lowercase()
    return pl.when(text != "").then(text)


def _score_sort_key(sort: ScoreSort) -> pl.Expr:
    """What a column of the score picker shows, as something to order by (the trait cell shows the curated concept,
    else the reported trait, else the score's name)."""
    if sort == "concept":
        return pl.coalesce(_blank_last(pl.col(c)) for c in ("concept_label", "trait_reported", "name"))
    if sort == "quality_label":
        return _blank_last(pl.col(sort)).replace_strict(_QUALITY_ORDER, default=None, return_dtype=pl.Int64)
    if sort == "higher_percentile_means":
        return pl.when(pl.col("curation_status") == "resolved").then(_blank_last(pl.col(sort)))
    return pl.col(sort)


def _filled(name: str) -> pl.Expr:
    """A text column with its empty cells as null, so "is empty" finds them."""
    text = pl.col(name).cast(pl.String)
    return pl.when(text.str.strip_chars() != "").then(text)


def _kept(shown: pl.DataFrame, where: Optional[RowFilter]) -> pl.Series:
    """Which rows of *shown*, a frame of the columns a reader sees, the filters keep."""
    keep = where(shown.schema) if where else None
    return shown.select((pl.lit(True) if keep is None else keep).alias("keep"))["keep"]


def _shown_scores(frame: pl.DataFrame) -> pl.DataFrame:
    """The score picker's columns as its cells read; the trait cell holds the concept and the reported trait."""
    return frame.select(
        pl.concat_str([_filled("concept_label"), _filled("trait_reported"), _filled("name")], separator=" · ",
                      ignore_nulls=True).alias("concept"),
        "pgs_id", "n_variants", _filled("quality_label").alias("quality_label"),
        pl.when(pl.col("curation_status") == "resolved").then(_filled("higher_percentile_means"))
        .alias("higher_percentile_means"))


def search_scores(query: str, limit: int, offset: int, sort: Optional[ScoreSort] = None,
                  descending: bool = False, where: Optional[RowFilter] = None) -> PrsScorePage:
    """Scores matching *query* (all when empty), one page of them: those whose reported trait or curated concept
    names the query first (a "height" search once opened on BMI scores matched through other terms), then curated
    ones, then by id. *sort* orders the whole list by a column instead, empty cells last; *where* keeps the rows whose shown cells it allows."""
    prs, with_reference = catalog()
    term = query.strip().lower()
    named = (pl.col("trait_reported").str.to_lowercase().str.contains(term, literal=True).fill_null(False)
             | pl.col("concept_label").str.to_lowercase().str.contains(term, literal=True).fill_null(False))
    frame = (prs.search(query, genome_build=GENOME_BUILD)
             .with_columns((named if term else pl.lit(False)).alias("_named"),
                           pl.col("curation_status").eq("resolved").fill_null(False).alias("_resolved"))
             .sort(["_named", "_resolved", "pgs_id"], descending=[True, True, False])
             .collect())
    if where:
        frame = frame.filter(_kept(_shown_scores(frame), where))
    if sort:
        frame = frame.sort(_score_sort_key(sort), descending=descending, nulls_last=True, maintain_order=True)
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


TraitGroupBy = Literal["concept", "ontology", "reported"]
_TRAIT_GROUPS: dict[str, pl.DataFrame] = {}


class PrsTrait(BaseModel):
    trait: str = Field(description="The group's label: the curated concept, else the mapped ontology term, else the "
                                   "reported trait (by `group_by`)")
    also_known_as: str = Field(description="Other names of the group's scores, a short selection")
    pgs_ids: list[str]
    n_scores: int
    n_with_percentile: int = Field(description="Scores with a reference distribution, so a percentile can be given")


class PrsTraitPage(BaseModel):
    total: int
    traits: list[PrsTrait]


def _trait_label(group_by: TraitGroupBy) -> pl.Expr:
    """The PRS tab's group label (the curated concept, else the EFO term, else the reported trait)."""
    reported = pl.col("trait_reported").fill_null("").cast(pl.String)
    efo = pl.col("trait_efo").fill_null("").cast(pl.String)
    if group_by == "reported":
        return pl.when(reported != "").then(reported).otherwise(efo).alias("trait")
    ontology = pl.when(efo != "").then(efo).otherwise(reported)
    if group_by == "concept":
        concept = pl.col("concept_label").fill_null("").cast(pl.String)
        return pl.when(concept != "").then(concept).otherwise(ontology).alias("trait")
    return ontology.alias("trait")


def _trait_groups(group_by: TraitGroupBy) -> pl.DataFrame:
    """Every trait group of the catalog, largest first, built once per grouping."""
    prs, with_reference = catalog()
    with _LOCK:
        if group_by not in _TRAIT_GROUPS:
            scores = prs.search("", genome_build=GENOME_BUILD).with_columns(_trait_label(group_by)).collect()
            scores = scores.filter(pl.col("trait") != "")
            grouped = (scores.group_by("trait")
                       .agg(pl.col("pgs_id").sort().alias("pgs_ids"),
                            pl.col("pgs_id").is_in(list(with_reference)).sum().cast(pl.Int64).alias("n_with_percentile"))
                       .with_columns(pl.col("pgs_ids").list.len().alias("n_scores")))
            aliases = group_aliases(prs.search_terms(), scores.select("pgs_id", "trait"))
            _TRAIT_GROUPS[group_by] = (grouped.join(aliases, on="trait", how="left")
                                       .with_columns(pl.col("also_known_as").fill_null(""))
                                       .sort(["n_scores", "trait"], descending=[True, False]))
        return _TRAIT_GROUPS[group_by]


def search_traits(query: str, group_by: TraitGroupBy, limit: int, offset: int, sort: Optional[TraitSort] = None,
                  descending: bool = False, where: Optional[RowFilter] = None) -> PrsTraitPage:
    """Trait groups as the PRS tab's By trait table lists them: a group is kept whole when its label or any of its
    scores matches the query (the score search, synonyms included). *sort* orders the whole list by a column, empty
    cells last, instead of largest first; *where* keeps the rows whose shown cells it allows."""
    groups = _trait_groups(group_by)
    term = query.strip()
    if term:
        prs, _ = catalog()
        ids = prs.search(term, genome_build=GENOME_BUILD).select("pgs_id").collect()["pgs_id"]
        groups = groups.filter(pl.col("trait").str.to_lowercase().str.contains(term.lower(), literal=True)
                               | pl.col("pgs_ids").list.eval(pl.element().is_in(ids.implode())).list.any())
    if where:
        shown = groups.select(_filled(c).alias(c) if groups.schema[c] == pl.String else c for c in get_args(TraitSort))
        groups = groups.filter(_kept(shown, where))
    if sort:
        key = _blank_last(pl.col(sort)) if sort in ("trait", "also_known_as") else pl.col(sort)
        groups = groups.sort(key, descending=descending, nulls_last=True, maintain_order=True)
    page = groups.slice(offset, limit)
    return PrsTraitPage(total=groups.height, traits=[
        PrsTrait(trait=r["trait"], also_known_as=r["also_known_as"], pgs_ids=r["pgs_ids"], n_scores=r["n_scores"],
                 n_with_percentile=r["n_with_percentile"]) for r in page.iter_rows(named=True)])
