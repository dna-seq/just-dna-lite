"""A cohort's polygenic scores, side by side (RM20 part d; Anton, 2026-12-21: a cohort has the same parts as a sample,
its polygenic scores among them).

Scores come from two places beside each person's sample folder: the ones a PRS job scored for a cohort
(``module_prs.score_ids_cached``, one file per score id under ``prs_scores/``, each against the person's own
inferred superpopulation) and, for an id none of those holds, the row the Reflex UI's PRS tab saved
(``prs_results.json``). Each cell says which, so a reader never mixes a cohort scoring with an older one unawares.
Reading scores nothing: a missing cell stays empty until a job scores it.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field

from just_dna_pipelines.annotation.module_prs import NORMALIZED_PARQUET_NAME, PRS_SCORES_DIRNAME, cached_score
from just_dna_pipelines.annotation.resources import get_user_output_dir
from just_dna_pipelines.prs_files import PGS_ID_PATTERN, PRS_CHECKPOINT_FILENAME


class PrsCell(BaseModel):
    """One person's result for one score."""

    percentile: Optional[float] = Field(None, description="Within the reference group; None when not computed")
    reliable: Optional[bool] = None
    caveat: str = ""
    match_rate: Optional[float] = Field(None, description="Share of the score's variants found in the file")
    ancestry: str = Field("", description="The reference group it was read against")
    source: Literal["cohort", "prs_tab"] = Field(description="A cohort PRS job, or the old UI's PRS tab")


class CohortPrsScore(BaseModel):
    """One PGS Catalog score across the cohort's people."""

    pgs_id: str
    trait: str = ""
    higher_percentile_means: str = Field("", description="just-prs's curated reading; empty unless resolved")
    curation_status: str = ""
    results: dict[str, Optional[PrsCell]] = Field(description="Per member sample id; None when not scored")


class CohortPrs(BaseModel):
    members: list[str]
    not_ready: dict[str, str] = Field(default_factory=dict, description="Member → why it cannot be scored yet")
    scores: list[CohortPrsScore]


def sample_dir(sample_id: str) -> Path:
    user, sample = sample_id.split("/", 1)
    return get_user_output_dir() / user / sample


def not_ready_reason(sample_id: str) -> Optional[str]:
    """Why the member cannot be scored yet, or None when its normalized file is there."""
    if (sample_dir(sample_id) / NORMALIZED_PARQUET_NAME).exists():
        return None
    return "not prepared yet: annotate it first (download it first if the cohort lists it as not downloaded)"


def _checkpoint_rows(folder: Path) -> dict[str, dict]:
    path = folder / PRS_CHECKPOINT_FILENAME
    if not path.is_file():
        return {}
    rows = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        return {}
    return {str(r.get("pgs_id") or "").strip().upper(): r for r in rows if isinstance(r, dict)}


def _number(value: object) -> Optional[float]:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _cell(row: dict, source: Literal["cohort", "prs_tab"]) -> PrsCell:
    reliable = row.get("percentile_reliable")
    return PrsCell(percentile=_number(row.get("percentile")), reliable=reliable if isinstance(reliable, bool) else None,
                   caveat=str(row.get("percentile_caveat") or ""), match_rate=_number(row.get("match_rate")),
                   ancestry=str(row.get("ancestry") or row.get("reference_panel_ancestry") or ""), source=source)


def cohort_prs(members: list[str]) -> CohortPrs:
    """Every score any member has, each member's cell from a cohort job first, else from the PRS tab."""
    cohort_rows: dict[str, dict[str, dict]] = {}
    tab_rows: dict[str, dict[str, dict]] = {}
    ids: set[str] = set()
    for member in members:
        folder = sample_dir(member)
        scored_ids = [p.stem for p in (folder / PRS_SCORES_DIRNAME).glob("PGS*.json") if PGS_ID_PATTERN.match(p.stem)]
        cohort_rows[member] = {i: r for i in scored_ids if (r := cached_score(folder, i)) is not None}
        tab_rows[member] = {i: r for i, r in _checkpoint_rows(folder).items() if PGS_ID_PATTERN.match(i)}
        ids |= set(cohort_rows[member]) | set(tab_rows[member])

    scores = []
    for pgs_id in sorted(ids):
        described = next((rows[pgs_id] for rows in (*cohort_rows.values(), *tab_rows.values()) if pgs_id in rows), {})
        results: dict[str, Optional[PrsCell]] = {}
        for member in members:
            if pgs_id in cohort_rows[member]:
                results[member] = _cell(cohort_rows[member][pgs_id], "cohort")
            elif pgs_id in tab_rows[member]:
                results[member] = _cell(tab_rows[member][pgs_id], "prs_tab")
            else:
                results[member] = None
        status = str(described.get("curation_status") or "")
        scores.append(CohortPrsScore(
            pgs_id=pgs_id,
            trait=str(described.get("trait_reported") or described.get("trait") or ""),
            higher_percentile_means=str(described.get("higher_percentile_means") or "") if status == "resolved" else "",
            curation_status=status,
            results=results,
        ))
    not_ready = {m: r for m in members if (r := not_ready_reason(m)) is not None}
    return CohortPrs(members=members, not_ready=not_ready, scores=scores)
