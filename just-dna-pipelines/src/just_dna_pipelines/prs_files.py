"""Where a sample's PRS results live on disk, shared by the web UI (writer) and the report (reader).

Kept free of heavy imports: the web UI's compute workers import it, and `report_logic` runs module
discovery when it is imported.
"""

import functools
import os
import re
import threading
from pathlib import Path
from typing import Any, Callable, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

#: The PRS checkpoint beside each sample's normalized parquet (the previous interface wrote it; nothing does now).
PRS_CHECKPOINT_FILENAME = "prs_results.json"

#: A PGS Catalog score id, as a run asks for one (`annotate --pgs`, the MCP's `start_annotation`).
PGS_ID_PATTERN = re.compile(r"^PGS\d{6}$")

#: The most score ids one request may name (a PRS job, or the scores of an annotation run): `JUST_DNA_PRS_MAX_IDS`.
#: The limit is about time, not memory. Measured on a whole genome (2026-12-25, 4 cores): a batch peaks near 3 GB
#: whether it holds 1 genome-wide score or 200 ids, and 200 ids took 12.7 minutes for one person. A job holds the
#: one heavy-job slot until it ends, for each person of a cohort in turn, so a request is kept to what ends within
#: minutes a person; a larger set is sent as several requests, which queue and can each be cancelled.
MAX_PGS_IDS_ENV = "JUST_DNA_PRS_MAX_IDS"
DEFAULT_MAX_PGS_IDS = 200
#: How many ids go to just-prs in one batch (`JUST_DNA_PRS_CHUNK_SIZE`): each chunk's rows are cached before the
#: next starts, and a job's progress moves once a chunk. A fixed count, since memory follows the largest score and
#: not the number of scores; 20 small scores take about 30 s, 20 genome-wide ones under 3 minutes, and the 2 to 5 s
#: each batch spends before its first score stays under a tenth of the run.
PRS_CHUNK_SIZE_ENV = "JUST_DNA_PRS_CHUNK_SIZE"
DEFAULT_PRS_CHUNK_SIZE = 20

_SHARED_CATALOG_LOCK = threading.Lock()
_SHARED_CATALOG: Optional[tuple[Callable[..., Any], Path, Any]] = None


def shared_catalog(factory: Callable[..., Any], cache_dir: Path) -> Any:
    """The process's one just-prs catalog, ``factory(cache_dir=cache_dir)`` built at the first request.

    A catalog remembers what it has read, a table it could not fetch included. A comparison of several people
    asked for a new one per person and per step, and each tried the PGS Catalog's development-ancestry sheet
    again: the same failure four times in one report. ``factory`` is `just_prs.PRSCatalog`, passed by the caller
    so that this module stays free of the import.
    """
    global _SHARED_CATALOG
    with _SHARED_CATALOG_LOCK:
        held = _SHARED_CATALOG
        if held is None or held[0] is not factory or held[1] != cache_dir:
            held = _SHARED_CATALOG = (factory, cache_dir, factory(cache_dir=cache_dir))
        return held[2]


def _positive_setting(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    return max(1, int(raw)) if raw.isdigit() else default


def max_pgs_ids() -> int:
    """The most score ids one request may name (`JUST_DNA_PRS_MAX_IDS`, default 200)."""
    return _positive_setting(MAX_PGS_IDS_ENV, DEFAULT_MAX_PGS_IDS)


def prs_chunk_size() -> int:
    """How many score ids are scored in one batch (`JUST_DNA_PRS_CHUNK_SIZE`, default 20)."""
    return _positive_setting(PRS_CHUNK_SIZE_ENV, DEFAULT_PRS_CHUNK_SIZE)


def check_pgs_id_count(pgs_ids: list[str]) -> None:
    """ValueError when one request names more score ids than `max_pgs_ids()`, saying to split it."""
    limit = max_pgs_ids()
    if len(pgs_ids) > limit:
        raise ValueError(
            f"{len(pgs_ids)} polygenic scores in one request; at most {limit} are scored at once. Send them as "
            f"several requests of up to {limit}: each waits its turn and can be cancelled on its own. "
            f"({MAX_PGS_IDS_ENV} changes the limit.)")


def normalize_pgs_ids(pgs_ids: list[str]) -> list[str]:
    """PGS Catalog ids as asked for, upper-cased, de-duplicated in order; a malformed id raises ValueError."""
    out: list[str] = []
    for raw in pgs_ids:
        pgs_id = raw.strip().upper()
        if not PGS_ID_PATTERN.match(pgs_id):
            raise ValueError(f"not a PGS Catalog score id: {raw!r} (expected PGS followed by six digits)")
        if pgs_id not in out:
            out.append(pgs_id)
    return out


#: How a row saved before just-prs 0.12.7 names a prevalence that is a study's share of cases, in its
#: ``absolute_risk_detail``. That share follows how the study recruited, not how common the trait is.
_STUDY_SHARE_SOURCE = re.compile(r"Prevalence source: (gwas_catalog_cohort|pgs_eval_cohort)\b")
#: The values just-prs 0.12.7 writes for such a row (`just_prs.absolute_risk.NO_POPULATION_PREVALENCE`,
#: `just_prs.models.AbsoluteRiskStatus`), restated because this module stays free of heavy imports; a test holds them equal.
RISK_WITHHELD_TEXT = "N/A (no population prevalence)"
RISK_WITHHELD_STATUS = "withheld_no_population_prevalence"
RISK_WITHHELD_DETAIL = (
    "Absolute risk withheld: the only prevalence for this trait is a study's share of cases, which follows how the "
    "study recruited, not how common the trait is in the population")
_HERITABILITY_RISK = re.compile(r", risk=[^,|]*, ratio=[^,|]*")


def withhold_study_share_risk(row: dict[str, Any]) -> dict[str, Any]:
    """A saved PRS row without an absolute risk measured against a study's share of cases (GitHub issue 56).

    just-prs up to 0.12.6 saved such figures ("39.1% (pop. avg: 9.9%)"); 0.12.7 gives none. Every reader of saved
    rows passes them through here, so a result computed earlier loses the figure without being scored again. The
    score, the percentile and every other field stay; a row of another source is returned as it is.
    """
    if not _STUDY_SHARE_SOURCE.search(str(row.get("absolute_risk_detail") or "")):
        return row
    withheld = {
        **row, "absolute_risk": RISK_WITHHELD_TEXT, "absolute_risk_detail": RISK_WITHHELD_DETAIL,
        "absolute_risk_status": RISK_WITHHELD_STATUS, "absolute_risk_percent": None, "absolute_risk_method": "",
        "population_average_percent": None, "risk_ratio_value": None, "risk_agreement": "",
        "risk_estimate_methods": [], "risk_estimates_by_method": {},
    }
    if isinstance(row.get("heritability_metrics"), list):
        withheld["heritability_metrics"] = [
            {**metric, "risk": RISK_WITHHELD_TEXT, "ratio": "N/A"} for metric in row["heritability_metrics"]]
    if row.get("heritability_detail"):
        withheld["heritability_detail"] = _HERITABILITY_RISK.sub("", str(row["heritability_detail"]))
    return withheld


#: The field of a saved row naming the just-prs that computed it. A row without it was saved before 0.12.8.
SCORED_WITH_FIELD = "just_prs"
#: The first just-prs that scores a file's dominant and recessive rows as such, as PLINK2 does.
DOMINANCE_FIXED_IN = (0, 12, 8)
_DOMINANCE_SCORES = Path(__file__).with_name("prs_dominance_scores.txt")


@functools.cache
def dominance_scores() -> frozenset[str]:
    """The scores with dominant or recessive rows, from the list kept beside this module."""
    lines = _DOMINANCE_SCORES.read_text(encoding="utf-8").splitlines()
    return frozenset(line.strip() for line in lines if line.strip() and not line.startswith("#"))


def is_outdated_score(row: dict[str, Any]) -> bool:
    """Whether a saved row's score is one an older just-prs computed wrongly: a score with dominant or recessive
    rows, saved by a just-prs before 0.12.8 or by one the row does not name."""
    if str(row.get("pgs_id") or "").strip().upper() not in dominance_scores():
        return False
    version = tuple(int(n) for n in re.findall(r"\d+", str(row.get(SCORED_WITH_FIELD) or ""))[:3])
    return version < DOMINANCE_FIXED_IN


def readable_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The saved rows that may be shown: **every reader of `prs_results.json` takes them from here**. An outdated
    score is left out, so it reads as not computed yet; a risk against a study's share of cases is withheld."""
    return [withhold_study_share_risk(row) for row in rows if not is_outdated_score(row)]

#: The superpopulations just-prs gives a percentile against (`EnrichedPRSResult.pct_<code>`).
SUPERPOPULATIONS: tuple[str, ...] = ("AFR", "AMR", "EAS", "EUR", "SAS")

#: One file per score id beside the sample (`module_prs.score_ids_cached`): a cohort's people each scored for the ids
#: asked, kept apart so a second cohort asking other ids never overwrites the first's (RM20, the lead, 2026-12-22).
PRS_SCORES_DIRNAME = "prs_scores"


class ScoreBasis(BaseModel):
    """How a person chose to have scores read (the old PRS tab's two choices): the reference group they are compared
    with, and whether a whole genome's missing positions count. The default is what a report and every scoring that
    states nothing use. Each other choice keeps its results in a folder of its own under ``prs_scores/``, so looking
    at one never changes the default results or a report."""

    model_config = ConfigDict(frozen=True)

    against: Optional[str] = Field(None, description="Compare with this reference group (AFR, AMR, EAS, EUR, SAS); "
                                   "none: each person's own, inferred from their genome")
    as_read: bool = Field(False, description="Count only the positions the file lists. By default a position a whole "
                          "genome's file does not list counts as the usual letters")

    @field_validator("against")
    @classmethod
    def _known_group(cls, value: Optional[str]) -> Optional[str]:
        code = (value or "").strip().upper()
        if code and code not in SUPERPOPULATIONS:
            raise ValueError(f"{value!r} is no reference group: give one of {', '.join(SUPERPOPULATIONS)}")
        return code or None

    @property
    def is_default(self) -> bool:
        return self.against is None and not self.as_read

    def folder(self, sample_dir: Path) -> Path:
        base = sample_dir / PRS_SCORES_DIRNAME
        return base if self.is_default else base / f"{self.against or 'own'}{'-as_read' if self.as_read else ''}"


#: Each person's own reference group, a whole genome's missing positions read as the usual letters.
DEFAULT_BASIS = ScoreBasis()
