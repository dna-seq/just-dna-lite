"""The report's *Ages and risks* tab: when conditions are first diagnosed, beside the strongest variant each person has.

Anton, 2026-12-28, of the paper's figure: people should see it "from real ui", with each person's present age as a
dotted line. The ages (`condition_ages.tsv`) are England's, from records of 3.9 million people (Kuan et al. 2019, PMID
31650125, CC BY 4.0), one line per condition some module reads, found by the row's ontology term, never by its words.

The odds are the report's own bar for the row (`report_logic.apply_effect_bars`): the person's copies against carrying
no copy, so a figure stated for carriers is never multiplied per copy, and a row whose strand is unconfirmed or whose
per-copy model fits poorly has none. The paper's figure divides by a population's average instead; the page says which
it shows. One variant per condition is shown, and nothing is added up. A birth date (`SampleDetails.birth_date`) is
optional; the page prints the age only.
"""

import csv
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic import BaseModel

TABLE = Path(__file__).with_name("condition_ages.tsv")
#: The age axis, in years.
AXIS_END = 90
SOURCE_PMID = "31650125"
#: One condition alone is no timeline.
MIN_CONDITIONS = 2


class ConditionAges(BaseModel):
    """When one condition is first recorded: the middle age and the middle half of people, and how many have it."""

    condition: str
    trait_ids: frozenset[str]
    england_term: str
    studies_counted: str = ""
    per_100000: int
    age_median: float
    age_q1: float
    age_q3: float


@lru_cache(maxsize=1)
def condition_ages() -> tuple[ConditionAges, ...]:
    """Every condition of the table, youngest first."""
    with TABLE.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader((line for line in handle if not line.startswith("#")), delimiter="\t"))
    return tuple(sorted((ConditionAges(**{**row, "trait_ids": frozenset(row["trait_ids"].split("|"))}) for row in rows),
                        key=lambda c: (c.age_median, c.condition)))


def age_on(born: str, today: date) -> Optional[int]:
    """Whole years from an ISO birth date to ``today``; None without one, or for a date that is none or lies ahead."""
    try:
        birth = date.fromisoformat((born or "").strip())
    except ValueError:
        return None
    years = today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))
    return years if years >= 0 else None


def place(age: float) -> float:
    """An age's place on the axis, in percent."""
    return round(100 * min(max(age, 0), AXIS_END) / AXIS_END, 2)


def _terms(variant: dict) -> set[str]:
    value = variant.get("trait_efo_id") or ""
    parts = value if isinstance(value, (list, tuple)) else str(value).replace("|", ",").split(",")
    return {str(part).strip().replace(":", "_") for part in parts if str(part).strip()}


def strongest(variants: list[dict]) -> dict:
    """What one person's cell shows for a condition: ``status`` is ``shown`` (the variant raising the odds most),
    ``none`` (odds are stated, none is raised), ``not_stated`` (no row says how the odds change per copy) or
    ``no_result`` (the person has no row for it)."""
    if not variants:
        return {"status": "no_result"}
    barred = [v for v in variants if (v.get("effect_bar") or {}).get("kind") == "log-ratio"]
    if not barred:
        return {"status": "not_stated"}
    best = max(barred, key=lambda v: v["effect_bar"]["effect"])
    if best["effect_bar"]["effect"] <= 0:
        return {"status": "none"}
    return {"status": "shown", "gene": best.get("gene") or "", "rsid": best.get("rsid") or "",
            "genotype": best.get("genotype_str") or "", "text": best["effect_bar"]["text"],
            "effect": best["effect_bar"]["effect"], "inferred": bool(best["effect_bar"].get("inferred")),
            "module": best["module_name"], "module_title": best["module_title"]}


def ages_view(people: list[tuple[str, list[dict], str]], today: date) -> Optional[dict]:
    """The tab's rows, or None where fewer than `MIN_CONDITIONS` conditions have a result for anyone.

    ``people`` holds a label, the person's module sections (`build_report_context`'s ``other_modules``) and their birth
    date ("" when none was given).
    """
    rows: list[dict] = []
    each = [[{**v, "module_name": m["module_name"], "module_title": m["display_name"]}
             for m in modules for v in m.get("variants") or [] if v.get("trait_efo_id")] for _, modules, _ in people]
    for condition in condition_ages():
        cells = [strongest([v for v in variants if _terms(v) & condition.trait_ids]) for variants in each]
        if all(cell["status"] == "no_result" for cell in cells):
            continue
        rows.append({"condition": condition.condition, "studies_counted": condition.studies_counted,
                     "england_term": condition.england_term, "per_100000": condition.per_100000,
                     "median": round(condition.age_median), "q1": round(condition.age_q1), "q3": round(condition.age_q3),
                     "at": place(condition.age_median), "left": place(condition.age_q1),
                     "width": round(place(condition.age_q3) - place(condition.age_q1), 2), "cells": cells})
    if len(rows) < MIN_CONDITIONS:
        return None
    ages = [{"label": label, "age": age, "at": place(age)}
            for label, _, born in people if (age := age_on(born, today)) is not None]
    return {"rows": rows, "labels": [label for label, _, _ in people], "ages": sorted(ages, key=lambda a: a["age"]),
            "ticks": [{"age": n, "at": place(n)} for n in range(0, AXIS_END + 1, 10)],
            "on": f"{today.day} {today:%B %Y}", "source_pmid": SOURCE_PMID}


def birth_dates(sample_dirs: list[Path], sample_details: object) -> list[str]:
    """Each folder's saved birth date, "" where the folder is no sample of this app or none was given."""
    ids = [sample_details.sample_id_of(folder) for folder in sample_dirs]
    saved = sample_details.read_details_many([i for i in dict.fromkeys(ids) if i])
    return [saved[i].birth_date if i else "" for i in ids]
