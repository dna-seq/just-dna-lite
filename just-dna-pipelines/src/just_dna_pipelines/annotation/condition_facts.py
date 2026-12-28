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


#: The heading each mode is listed under, in the order a reader needs them: what one copy can cause first.
GROUP_TITLES: tuple[tuple[Optional[Mode], str], ...] = (
    ("dominant", "One copy can be enough"),
    ("x_linked", "On the X chromosome: one copy can be enough for a male"),
    ("both", "One copy can be enough in some forms, two are needed in others"),
    ("recessive", "Two copies needed"),
    (None, "Not stated how many copies it takes"),
)


class ConditionGroup(BaseModel):
    """The conditions of one finding that need the same number of copies."""

    mode: Optional[Mode]
    title: str
    conditions: list[ConditionFacts]


def condition_groups(names: list[str], gene: Optional[str]) -> list[ConditionGroup]:
    """A finding's conditions by how many copies each needs; empty where no name names a condition."""
    facts = condition_facts(gene, names)
    groups = [ConditionGroup(mode=mode, title=title, conditions=[c for c in facts if c.mode == mode]) for mode, title in GROUP_TITLES]
    found = [g for g in groups if g.conditions]
    if len(found) > 1 and found[-1].mode is None:
        found[-1].title = "Other terms in ClinVar: not stated how many copies each takes"
    return found


def sources_line(rows: list[dict]) -> str:
    """Where the condition lists of a ClinVar table's rows take their facts from, naming only what is shown there: a
    table with no figure in it named the sources of its figures (Livia's four variants, 2026-12-28)."""
    shown = [c for v in rows if v.get("conclusion") and v.get("clinvar")
             for g in condition_groups(v.get("conditions") or [], v.get("gene")) for c in g.conditions]
    said = [f"How common each condition is: the paper named beside it, else {FREQUENCY_SOURCE}."] if any(c.how_common for c in shown) else []
    if any(c.mode for c in shown):
        said.append(f"How it is inherited: {MODE_SOURCE}.")
    return " ".join(said)


def higher_risk_conditions(names: list[str], gene: Optional[str]) -> list[str]:
    """Of a finding read in one copy, the conditions its *Higher risk* is about: those one copy can cause, named only
    where the same variant is also listed for others, so that the label is never read as being about a condition that
    needs two copies (just-dna-curation's model reviewer, 2026-12-28)."""
    groups = condition_groups(names, gene)
    return [c.name for g in groups if g.mode == "dominant" for c in g.conditions] if len(groups) > 1 else []


def specific_finding(variant: dict) -> list[str]:
    """The conditions a row's *Higher risk* is about where its variant is also listed for others; empty elsewhere. The
    row then names these alone and its details list the rest: read on a phone, the whole list looked like one long
    higher-risk list, recessive form included (just-dna-curation's model reviewer, 2026-12-28)."""
    if not variant.get("higher_risk") or not variant.get("one_copy_pathogenic"):
        return []
    return higher_risk_conditions(variant.get("conditions") or [], variant.get("gene"))


def one_copy_can_cause(names: list[str], gene: Optional[str]) -> bool:
    """Whether some condition of the finding is known to need one copy only, so that a person with one copy is never
    called just a carrier."""
    return any(c.mode in ("dominant", "x_linked", "both") for c in condition_facts(gene, names))
