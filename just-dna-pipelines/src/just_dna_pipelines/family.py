"""Family labels on samples, the relation they imply for a pair, and whether the DNA agrees.

A person labels a sample with its place in a family: a family id, a role, and links to the samples of its father
and mother, as a PED file does. From the labels of two samples follows the relation they are *said* to have
(`expected_relation`); `just_dna_pipelines.kinship` estimates the relation the files *show*; `agreement` sets the two
side by side. A disagreement is the finding this exists for: a file uploaded under the wrong name, a swapped
sample, a label typed wrong. It is never a statement about parentage beyond "the files and the labels differ".

Links come first: they name samples, so nothing is guessed. Roles within one family id are read only when no link
decides the pair. This module imports nothing heavy; the sample details, the API and the report all load it.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Literal, Optional

from pydantic import BaseModel, Field

Relation = Literal["duplicate_or_identical_twin", "parent_child", "full_siblings", "second_degree", "third_degree",
                   "unrelated"]

#: A relation in a reader's words, short enough for a table cell and a sentence ("labelled parent and child, DNA
#: says unrelated"). docs/KINSHIP.md says what each degree covers.
RELATION_WORDS: dict[str, str] = {
    "duplicate_or_identical_twin": "the same person or identical twins",
    "parent_child": "parent and child",
    "full_siblings": "full siblings",
    "second_degree": "second-degree relatives",
    "third_degree": "third-degree relatives",
    "unrelated": "unrelated",
}

FamilyRole = Literal["", "father", "mother", "child", "sibling", "grandparent", "other_relative", "unrelated",
                     "unknown"]

FAMILY_ROLE_LABELS: dict[str, str] = {
    "father": "Father",
    "mother": "Mother",
    "child": "Child",
    "sibling": "Sibling",
    "grandparent": "Grandparent",
    "other_relative": "Other relative",
    "unrelated": "Unrelated",
    "unknown": "Unknown",
}

Agreement = Literal["agrees", "disagrees", "no_label", "not_assessed"]
AGREEMENT_LABELS: dict[str, str] = {
    "agrees": "The labels and the DNA agree",
    "disagrees": "The labels and the DNA disagree",
    "no_label": "No label says how the two are related",
    "not_assessed": "The DNA estimate is not there to compare",
}
ExpectedFrom = Literal["", "pedigree_links", "family_roles"]

FAMILY_KEYS: tuple[str, ...] = ("family_id", "family_role", "family_note", "father", "mother")

_PARENTS = frozenset({"father", "mother"})
_CHILDREN = frozenset({"child", "sibling"})


class FamilyLabels(BaseModel):
    """One sample's family labels; an empty string is a label not given."""

    family_id: str = ""
    family_role: str = ""
    family_note: str = ""
    father: str = Field("", description="The father's sample id (user/sample)")
    mother: str = Field("", description="The mother's sample id (user/sample)")


class Expected(BaseModel):
    """The relation two samples' labels imply; ``relation`` is None when no label decides it."""

    relation: Optional[Relation] = None
    source: ExpectedFrom = ""
    words: str = ""


def normal_role(value: object) -> str:
    """A stored role as the vocabulary spells it; anything else (a record written by hand) reads as not given."""
    text = str(value or "").strip().lower().replace(" ", "_").replace("-", "_")
    return text if text in FAMILY_ROLE_LABELS else ""


def _parents(labels: FamilyLabels) -> set[str]:
    return {p for p in (labels.father, labels.mother) if p}


def _from_links(a_id: str, a: FamilyLabels, b_id: str, b: FamilyLabels,
                everyone: Mapping[str, FamilyLabels]) -> Optional[tuple[Relation, str]]:
    if b_id in _parents(a) or a_id in _parents(b):
        return "parent_child", "one is linked as the other's parent"
    if a.father and a.mother and b.father and b.mother:
        if (a.father, a.mother) == (b.father, b.mother):
            return "full_siblings", "both are linked to the same father and mother"
        if a.father == b.father or a.mother == b.mother:
            return "second_degree", "they are linked to one parent in common (half siblings)"
    for child_id, child, other_id in ((a_id, a, b_id), (b_id, b, a_id)):
        for parent in _parents(child):
            if parent in everyone and other_id in _parents(everyone[parent]):
                return "second_degree", "one is linked as the parent of the other's parent"
    for labels in everyone.values():
        if {labels.father, labels.mother} == {a_id, b_id}:
            return "unrelated", "they are linked as the father and the mother of one child"
    return None


def _from_roles(a: FamilyLabels, b: FamilyLabels) -> Optional[tuple[Relation, str]]:
    ra, rb = normal_role(a.family_role), normal_role(b.family_role)
    if "unrelated" in (ra, rb):
        return "unrelated", "one is labelled unrelated"
    if not a.family_id or not b.family_id:
        return None
    if a.family_id != b.family_id:
        return "unrelated", "they are labelled as of two families"
    roles = {ra, rb}
    if roles == _PARENTS:
        return "unrelated", "they are labelled the father and the mother of one family"
    if roles & _PARENTS and roles & _CHILDREN and ra != rb:
        return "parent_child", "one is labelled a parent and the other a child of one family"
    if ra in _CHILDREN and rb in _CHILDREN:
        return "full_siblings", "both are labelled children of one family"
    if "grandparent" in roles and roles & _CHILDREN and ra != rb:
        return "second_degree", "one is labelled a grandparent and the other a child of one family"
    return None


def expected_relation(a_id: str, b_id: str, everyone: Mapping[str, FamilyLabels]) -> Expected:
    """The relation the labels of samples ``a_id`` and ``b_id`` imply. ``everyone`` holds the labels of every
    sample that may be named (the cohort's members): a grandparent is found through the parent between."""
    a, b = everyone.get(a_id, FamilyLabels()), everyone.get(b_id, FamilyLabels())
    linked = _from_links(a_id, a, b_id, b, everyone)
    if linked is not None:
        return Expected(relation=linked[0], source="pedigree_links", words=linked[1])
    by_role = _from_roles(a, b)
    if by_role is not None:
        return Expected(relation=by_role[0], source="family_roles", words=by_role[1])
    return Expected()


def agreement(expected: Optional[str], estimated: Optional[str]) -> tuple[Agreement, str]:
    """Whether the labelled and the estimated relation agree, and one plain sentence for a disagreement.

    ``estimated`` is None when the DNA estimate is missing or was not assessed. The two agree only when they
    are the same relation: parent and child against full siblings is a disagreement worth a look, though both
    are first-degree.
    """
    if expected is None:
        return "no_label", ""
    if estimated is None:
        return "not_assessed", ""
    if expected == estimated:
        return "agrees", f"labelled {RELATION_WORDS[expected]}, and the DNA says the same"
    return "disagrees", f"labelled {RELATION_WORDS[expected]}, DNA says {RELATION_WORDS[estimated]}"


# --- A pedigree file ------------------------------------------------------------------------------------------------


class PedigreeRow(BaseModel):
    """One person of a pedigree file; an empty string is a field the file leaves out or writes as ``0``."""

    family_id: str = ""
    individual: str
    father: str = ""
    mother: str = ""
    sex: str = ""


_PEDIGREE_COLUMNS = {"fid": "family_id", "iid": "individual", "pat": "father", "mat": "mother", "sex": "sex"}
_PEDIGREE_SEX = {"1": "Male", "2": "Female", "m": "Male", "f": "Female", "male": "Male", "female": "Female"}


def _stated(value: str) -> str:
    return "" if value in ("0", "", "NA", "-9", ".") else value


def parse_pedigree(text: str) -> list[PedigreeRow]:
    """The people of a PLINK pedigree file: a ``.fam`` or ``.ped`` (no header; family, individual, father, mother,
    sex, then anything) or a ``.psam`` (a header line starting ``#FID`` or ``#IID`` naming its columns).

    ``0`` means not given. A line with too few columns raises ``ValueError`` naming it, so a file of another
    kind is refused instead of half read.
    """
    rows: list[PedigreeRow] = []
    columns: Optional[list[str]] = None
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        cells = line.split()
        if line.startswith("#"):
            if cells[0].lower() in ("#fid", "#iid"):
                columns = [_PEDIGREE_COLUMNS.get(c.lstrip("#").lower(), "") for c in cells]
                if "individual" not in columns:
                    raise ValueError(f"line {number}: the header names no IID column")
            continue
        if columns is None:
            if len(cells) < 5:
                raise ValueError(f"line {number}: a pedigree line has at least five columns "
                                 "(family, individual, father, mother, sex)")
            given = dict(zip(("family_id", "individual", "father", "mother", "sex"), cells))
        else:
            if len(cells) < len(columns):
                raise ValueError(f"line {number}: {len(cells)} columns where the header names {len(columns)}")
            given = {name: cell for name, cell in zip(columns, cells) if name}
        rows.append(PedigreeRow(
            family_id=_stated(given.get("family_id", "")), individual=given["individual"],
            father=_stated(given.get("father", "")), mother=_stated(given.get("mother", "")),
            sex=_PEDIGREE_SEX.get(given.get("sex", "").lower(), ""),
        ))
    return rows


def pedigree_labels(rows: list[PedigreeRow], sample_of: Mapping[str, str]) -> dict[str, FamilyLabels]:
    """Each matched person's labels, keyed by sample id. ``sample_of`` maps a pedigree's individual id to the
    sample id it is on this machine; a parent the mapping does not hold is left out of the link.

    The role is read from the file's own links: named as someone's father or mother, else a child when it has a
    parent, else not given.
    """
    fathers = {r.father for r in rows if r.father}
    mothers = {r.mother for r in rows if r.mother}
    labels: dict[str, FamilyLabels] = {}
    for row in rows:
        if row.individual not in sample_of:
            continue
        role = ("father" if row.individual in fathers else "mother" if row.individual in mothers
                else "child" if row.father or row.mother else "")
        labels[sample_of[row.individual]] = FamilyLabels(
            family_id=row.family_id, family_role=role,
            father=sample_of.get(row.father, ""), mother=sample_of.get(row.mother, ""))
    return labels
