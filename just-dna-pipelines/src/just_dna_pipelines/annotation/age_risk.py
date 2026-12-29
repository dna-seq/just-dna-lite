"""The report's *Ages and risks* tab: when conditions are first recorded, beside the strongest variant each person has.

Anton, 2026-12-28, of the paper's figure: people should see it "from real ui", with each person's present age as a
dotted line. The ages (`condition_ages.tsv`, written by `scripts/build_condition_ages.py`) are England's, from records of
3.9 million people (Kuan et al. 2019, PMID 31650125, CC BY 4.0); where England has none, Finland's hospital registers', a
middle age each for women and men, in a group of their own, since the two count differently; a condition neither has stays
with that said ("all conditions should be visible on the figure, not only top", Anton, the same day). A condition is found
by the row's ontology term, never by its words.

The odds are the report's own bar for the row (`report_logic.apply_effect_bars`): the person's copies against carrying
no copy, so a figure stated for carriers is never multiplied per copy, and a row whose strand is unconfirmed or whose
per-copy model fits poorly has none. The paper's figure divides by a population's average instead; the page says which
it shows. One variant per condition is shown, and nothing is added up. A birth date (`SampleDetails.birth_date`) is
optional; the page prints the age only.
"""

import csv
import json
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Optional

import polars as pl
from pydantic import BaseModel

from just_dna_pipelines.annotation.restoration import VCF_FACET_NAME
from just_dna_pipelines.annotation.sample_sex import read_sex

TABLE = Path(__file__).with_name("condition_ages.tsv")
#: The age axis, in years.
AXIS_END = 90
SOURCE_PMID = "31650125"
#: The groups of rows, in the order shown.
GROUPS = ("england", "finland", "none")
#: A note naming the one sex a condition is counted in, and that sex as a sample's details spell it.
ONE_SEX = {"men only": "male", "women only": "female"}
#: One condition alone is no timeline.
MIN_CONDITIONS = 2


class ConditionAges(BaseModel):
    """When one condition is first recorded. England gives the middle age, the middle half of people and how many have it;
    Finland a middle age for women and one for men; ``note`` says where the records or the studies count something else."""

    condition: str
    trait_ids: frozenset[str]
    note: str = ""
    per_100000: Optional[int] = None
    age_median: Optional[float] = None
    age_q1: Optional[float] = None
    age_q3: Optional[float] = None
    finland_women: Optional[float] = None
    finland_men: Optional[float] = None

    @property
    def source(self) -> str:
        """The group the condition is listed in, one of `GROUPS`."""
        if self.age_median is not None:
            return "england"
        return "none" if self.finland_women is None and self.finland_men is None else "finland"

    @property
    def only_in(self) -> str:
        """The one sex the condition is counted in, "" for both."""
        return ONE_SEX.get(self.note, "")

    @property
    def order(self) -> tuple[int, float, str]:
        """By group, then youngest first."""
        ages = [a for a in (self.age_median, self.finland_women, self.finland_men) if a is not None]
        return GROUPS.index(self.source), sum(ages) / len(ages) if ages else 0, self.condition


@lru_cache(maxsize=1)
def condition_ages() -> tuple[ConditionAges, ...]:
    """Every condition of the table: England's ages, Finland's, then those without, youngest first in each."""
    with TABLE.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader((line for line in handle if not line.startswith("#")), delimiter="\t"))
    read = (ConditionAges(**{k: v for k, v in row.items() if v} | {"trait_ids": frozenset(row["trait_ids"].split("|"))})
            for row in rows)
    return tuple(sorted(read, key=lambda c: c.order))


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
            "module": best["module_name"], "module_title": best["module_title"],
            "row": best.get("row")}


def _marks(condition: ConditionAges) -> dict:
    """What the age axis draws for a condition: England's bar and dot, or Finland's two marks, or nothing."""
    if condition.source == "england":
        q1, q3 = condition.age_q1, condition.age_q3
        return {"median": round(condition.age_median), "q1": round(q1), "q3": round(q3), "at": place(condition.age_median),
                "left": place(q1), "width": round(place(q3) - place(q1), 2)}
    return {"sexes": [{"who": who, "age": round(age), "at": place(age)}
                      for who, age in (("women", condition.finland_women), ("men", condition.finland_men)) if age is not None]}


def ages_view(people: list[tuple[str, list[dict], str]], today: date,
              rows_at: Optional[dict[tuple[str, str], str]] = None, sexes: Optional[list[str]] = None) -> Optional[dict]:
    """The tab's rows, or None where fewer than `MIN_CONDITIONS` conditions have a result for anyone.

    ``people`` holds a label, the person's module sections (`build_report_context`'s ``other_modules``) and their birth
    date ("" when none was given). ``rows_at`` is a comparison's own address of each row, by module and the row's
    `row_anchor`: a person's single report numbers its rows otherwise, and a link to an address the page lacks opens nothing.
    ``sexes`` holds each person's (`known_sexes`): a condition counted in the other sex alone is ``other_sex``, with no figure.
    """
    rows: list[dict] = []
    each = [[{**v, "module_name": m["module_name"], "module_title": m["display_name"],
              "row": v.get("row_target") if rows_at is None else rows_at.get((m["module_name"], v.get("row_anchor")))}
             for m in modules for v in m.get("variants") or [] if v.get("trait_efo_id")] for _, modules, _ in people]
    for condition in condition_ages():
        cells = [strongest([v for v in variants if _terms(v) & condition.trait_ids]) for variants in each]
        if all(cell["status"] == "no_result" for cell in cells):
            continue
        if condition.only_in and sexes:
            cells = [{"status": "other_sex"} if sex and sex != condition.only_in else cell for cell, sex in zip(cells, sexes, strict=True)]
            if all(cell["status"] in ("no_result", "other_sex") for cell in cells):
                continue
        rows.append({"condition": condition.condition, "note": condition.note, "source": condition.source,
                     "per_100000": condition.per_100000, "cells": cells, **_marks(condition)})
    if len(rows) < MIN_CONDITIONS:
        return None
    ages = [{"label": label, "age": age, "at": place(age)}
            for label, _, born in people if (age := age_on(born, today)) is not None]
    groups = [{"source": source, "rows": found} for source in GROUPS if (found := [r for r in rows if r["source"] == source])]
    return {"rows": rows, "groups": groups, "labels": [label for label, _, _ in people], "ages": sorted(ages, key=lambda a: a["age"]),
            "ticks": [{"age": n, "at": place(n)} for n in range(0, AXIS_END + 1, 10)],
            "on": f"{today.day} {today:%B %Y}", "source_pmid": SOURCE_PMID}


def birth_dates(sample_dirs: list[Path], sample_details: object) -> list[str]:
    """Each folder's saved birth date, "" where the folder is no sample of this app or none was given."""
    ids = [sample_details.sample_id_of(folder) for folder in sample_dirs]
    saved = sample_details.read_details_many([i for i in dict.fromkeys(ids) if i])
    return [saved[i].birth_date if i else "" for i in ids]


def known_sexes(sample_dirs: list[Path], sample_details: object) -> list[str]:
    """Each folder's sex, "male" or "female": the one saved with the sample, else what its genome shows
    (`sample_sex.read_sex`), "" where neither says."""
    ids = [sample_details.sample_id_of(folder) for folder in sample_dirs]
    saved = sample_details.read_details_many([i for i in dict.fromkeys(ids) if i])
    return [_sex(folder, (saved[i].sex or "") if i else "") for folder, i in zip(sample_dirs, ids)]


def _sex(folder: Path, given: str) -> str:
    if given.strip():
        word = given.strip().lower()
        return word if word in ONE_SEX.values() else ""  # another word the person chose is not overruled by the genome
    normalized, facet = folder / "user_vcf_normalized.parquet", folder / VCF_FACET_NAME
    if not (normalized.is_file() and facet.is_file()):
        return ""
    if not {"chrom", "start", "ref", "alt", "GT", "DP"} <= set(pl.scan_parquet(normalized).collect_schema().names()):
        return ""
    return (read_sex(normalized, json.loads(facet.read_text(encoding="utf-8"))).sex or "").lower()
