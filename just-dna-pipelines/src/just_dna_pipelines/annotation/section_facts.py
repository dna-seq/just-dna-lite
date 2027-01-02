"""How common the condition of a report section is, at what age it comes, and women against men.

Anton, 2026-12-28: an odds figure says little unless the condition's own frequency stands beside it. The table
(`section_facts.tsv`, just-dna-curation's `scout/leads/how-common-age-sex.tsv`, one line per module and report
section) gives each figure with the people it was counted in, what it counts and the paper it was read from. A
section it does not hold has None, never another section's figure; "not found" is a search that found nothing.

A module's own README table ("How common is it") comes first for how common a section's condition is, so a figure the
curators correct reaches the reader with the module's next version (just-dna-curation's lead, 2027-01-02); this table
still gives the age, women against men, and the sections without a README row (`with_readme`).
"""

import csv
import re
from functools import lru_cache
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel

TABLE = Path(__file__).with_name("section_facts.tsv")
NOT_FOUND = "not found"
#: A section of several conditions: a figure of one of them, the README's too, stands above its table, never on its rows.
MIXED = "mixed"
#: How well the figure's condition fits the section's, where it does not fit well.
FIT_NOTES = {"near": "The figure is for the nearest condition that has one, not exactly this one.",
             "fair": "The figure fits this condition only roughly."}


class Stated(BaseModel):
    """One statement with whom it was counted in and its paper."""

    text: str
    counted: Optional[str] = None
    pmid: Optional[str] = None
    more_pmids: list[str] = []


class SectionFacts(BaseModel):
    """``how_common`` is None only for a section the table does not hold: said as unknown, never left out."""

    name: str
    how_common: Optional[Stated] = None
    meaning: Optional[str] = None
    age: Optional[Stated] = None
    women_men: Optional[Stated] = None
    fit: Optional[Literal["good", "fair", "near", "mixed"]] = None
    fit_note: Optional[str] = None


@lru_cache(maxsize=1)
def _table() -> dict[tuple[str, str], dict[str, str]]:
    with TABLE.open(encoding="utf-8", newline="") as handle:
        return {(row["module"], row["section"].lower()): row
                for row in csv.DictReader(handle, delimiter="\t", quoting=csv.QUOTE_NONE)}


def _stated(text: str, counted: str, pmid: str) -> Optional[Stated]:
    if not text or text.lower() == NOT_FOUND:
        return None
    return Stated(text=text, counted=counted or None, pmid=pmid if re.fullmatch(r"\d+", pmid or "") else None)


def covers(module: str) -> bool:
    """Whether the table holds any section of this module (its bare name, or its install key `namespace__name`)."""
    return any(name == _bare(module) for name, _ in _table())


def _bare(module: str) -> str:
    return module.rpartition("__")[2]


def section_facts(module: str, section: str) -> Optional[SectionFacts]:
    """The facts of one section of one module; the name alone where the table has other sections of the module and
    not this one; None for a module it does not hold.

    The table shortens a long section name ("Insomnia" for "Insomnia: trouble sleeping, as people described it"), so
    its name must open the section's and end at a word there; the longest such name is taken. "Stroke from a clot" is
    no "Stroke: a blood clot or a bleed" and stays unknown."""
    if not covers(module):
        return None
    if not section:  # a module of one condition names none on its rows: the table's only line for it, else nothing
        only = [row for (name, _), row in _table().items() if name == _bare(module)]
        return _facts(only[0]["section"], only[0]) if len(only) == 1 else None
    name, wanted = section.strip().partition(": ")[0], section.strip().lower()
    held = [key for key in _table() if key[0] == _bare(module) and wanted.startswith(key[1])
            and not wanted[len(key[1]):][:1].isalnum()]
    if not held:
        return SectionFacts(name=name)
    row = _table()[max(held, key=lambda key: len(key[1]))]
    return _facts(name, row)


def _facts(name: str, row: dict[str, str]) -> SectionFacts:
    return SectionFacts(name=name, how_common=_stated(row["how_common"], row["population"], row["pmid"]),
                        meaning=row["meaning"] or None, age=_stated(row["age"], row["age_counted"], row["age_pmid"]),
                        women_men=_stated(row["women_men"], row["women_men_counted"], row["women_men_pmid"]),
                        fit=row["fit"], fit_note=FIT_NOTES.get(row["fit"]))


def with_readme(facts: Optional[SectionFacts], section: str, row: Optional[dict]) -> Optional[SectionFacts]:
    """``facts`` with the module's own README row for how common the condition is (`report_logic.commonness_for`), its
    text being whole sentences' worth, so it takes no ``meaning``. Without a row, and for a mixed section, as it was."""
    if not row or not row.get("found") or (facts and facts.fit == MIXED):
        return facts
    name = facts.name if facts else (section or row["section"]).strip().partition(": ")[0]
    first, *more = row["pmids"] or [None]
    stated = Stated(text=row["common"], counted=row["population"] or None, pmid=first, more_pmids=more)
    # How well the figure fits the condition is known for the table's paper only, so it is said of that paper's figure.
    same_paper = bool(facts and facts.how_common and facts.how_common.pmid in row["pmids"])
    return SectionFacts(name=name, how_common=stated, age=facts.age if facts else None,
                        women_men=facts.women_men if facts else None, fit=facts.fit if same_paper else None,
                        fit_note=facts.fit_note if same_paper else None)
