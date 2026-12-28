"""What is known of each condition a ClinVar finding names: how it is inherited and how common it is.

Anton, 2026-12-28, of ClinVar's "a|b|c" lists: "exceptionaly hard to read". A finding's conditions differ: one TTN
change is listed for a heart disease where one copy is enough and for a muscle disease that needs two, so each is
said for itself. The table (`condition_facts.tsv.gz`, `scripts/build_condition_facts.py`) holds GenCC's modes (CC0) by
gene and disease, and Orphanet's frequencies (CC BY 4.0). A condition it does not know has None, never a neighbour's
figure or its gene's mode.
"""

import csv
import gzip
from functools import lru_cache
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel

TABLE = Path(__file__).with_name("condition_facts.tsv.gz")
#: The credit Orphanet's licence asks for, shown wherever a figure with ``source`` "Orphanet" is.
FREQUENCY_SOURCE = "Orphanet (orphadata.com, CC BY 4.0)"
MODE_SOURCE = "GenCC (thegencc.org, CC0)"
#: What ClinVar writes where a submitter named no condition.
NO_CONDITION = frozenset({"not provided", "not specified", "see cases", ""})

Mode = Literal["recessive", "dominant", "x_linked", "both"]


class ConditionFacts(BaseModel):
    """One condition of a finding. ``mode`` is ``both`` where the gene's disease of this name has recessive and
    dominant forms. ``meaning`` says what ``how_common`` counts ("have it now", "of newborns", "carry the change") and
    is shown with it; ``counted`` is the disease the figure is about, which may be worded otherwise than ``name``;
    ``source`` is "Orphanet" or a paper ("PMID 32347951")."""

    name: str
    mode: Optional[Mode] = None
    how_common: Optional[str] = None
    meaning: Optional[str] = None
    where: Optional[str] = None
    counted: Optional[str] = None
    source: Optional[str] = None


@lru_cache(maxsize=1)
def _table() -> dict[str, dict[str, str]]:
    with gzip.open(TABLE, "rt", encoding="utf-8", newline="") as handle:
        return {row["name"]: row for row in csv.DictReader(handle, delimiter="\t", quoting=csv.QUOTE_NONE)}


def _mode(name: str, gene: str, modes: str) -> Optional[Mode]:
    """The condition's mode: as its own name says it, else as GenCC states it for this gene and disease."""
    said = name.lower()
    stated = {m for m in ("recessive", "dominant") if m in said} | ({"x_linked"} if "x-linked" in said else set())
    if "x_linked" in stated:
        return "x_linked"
    known = stated or {m.partition(":")[2] for m in modes.split(",") if m.partition(":")[0] == gene}
    if len(known) == 1:
        return next(iter(known))  # type: ignore[return-value]
    return "both" if known == {"recessive", "dominant"} else None


def condition_facts(gene: Optional[str], names: list[str]) -> list[ConditionFacts]:
    """One entry per condition in the order given, each name once, those that name no condition left out."""
    found: dict[str, ConditionFacts] = {}
    for name in (n.strip() for n in names):
        if name.lower() in NO_CONDITION or name.lower() in found:
            continue
        row = _table().get(name) or {}
        common = {k: row.get(k) or None for k in ("how_common", "meaning", "where", "counted", "source")}
        found[name.lower()] = ConditionFacts(name=name, mode=_mode(name, gene or "", row.get("modes") or ""), **common)
    return list(found.values())
