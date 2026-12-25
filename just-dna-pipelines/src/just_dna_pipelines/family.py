"""Family labels on samples, the relation they imply for a pair, and whether the DNA agrees.

A person labels a sample with its place in a family: a family id, a role, and links to the samples of its father
and mother, as a PED file does. From the labels of two samples follows the relation they are *said* to have
(`expected_relation`); `just_dna_pipelines.kinship` estimates the relation the files *show*; `agreement` sets the two
side by side. A disagreement is the finding this exists for: a file uploaded under the wrong name, a swapped
sample, a label typed wrong. It is never a statement about parentage beyond "the files and the labels differ".

**A disagreement is shown in red, so it must be one a correct family cannot produce.** Three rules follow.
Expected relations come from pedigree links wherever either sample has one; roles alone give an expectation only
for a father or a mother with a child of the same family id, and nothing otherwise (two "children" of one family
may be half siblings or cousins, a "father" may be the other's grandfather or uncle, two family ids may be two
branches of one family). Agreement is by compatible sets, not equality (`COMPATIBLE`): a label of second degree
is met by an estimate of second or third degree, a label of unrelated is contradicted only by a first-degree or
duplicate estimate. And an estimate that can only understate relatedness (`lower_bound`: a shallow file, two
exomes whose kits are unknown, a lifted file) never contradicts a label by reading lower than it.

This module imports nothing heavy; the sample details, the API and the report all load it.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Literal, Optional

from pydantic import BaseModel, Field

Relation = Literal["duplicate_or_identical_twin", "parent_child", "full_siblings", "first_degree", "second_degree",
                   "third_degree", "unrelated"]

#: A relation in a reader's words, short enough for a table cell and a sentence ("labelled parent and child, DNA
#: says unrelated"). docs/KINSHIP.md says what each degree covers.
RELATION_WORDS: dict[str, str] = {
    "duplicate_or_identical_twin": "the same person or identical twins",
    "parent_child": "parent and child",
    "full_siblings": "full siblings",
    # First degree, the two not told apart: named by the estimate when its reading cannot decide (docs/KINSHIP.md).
    "first_degree": "parent and child, or full siblings",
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

#: The estimates each labelled relation is met by. Anything else contradicts the label.
COMPATIBLE: dict[str, frozenset[str]] = {
    "duplicate_or_identical_twin": frozenset({"duplicate_or_identical_twin"}),
    "parent_child": frozenset({"parent_child", "first_degree"}),
    "full_siblings": frozenset({"full_siblings", "first_degree"}),
    "first_degree": frozenset({"parent_child", "full_siblings", "first_degree"}),
    # A grandparent, a half sibling, an aunt or uncle share a quarter on average and less or more in fact.
    "second_degree": frozenset({"second_degree", "third_degree"}),
    "third_degree": frozenset({"second_degree", "third_degree", "unrelated"}),
    # Two people labelled unrelated may be distant relatives (a related couple): only a close estimate contradicts.
    "unrelated": frozenset({"unrelated", "third_degree", "second_degree"}),
}
#: Against a first-degree label only the reading a *different person* gives is a disagreement: unrelated, and
#: with at least this share of opposite homozygotes among the informative sites. Nothing in a file proves how
#: completely it was read, and a true parent and child whose file lost calls reads as siblings, second or third
#: degree with a low share: 0.010, 0.020 and 0.031 with 10, 20 and 30 % of the child's heterozygous calls gone
#: (a public genome; with 40 % gone the file's own balance of calls refuses it). Two unrelated people read
#: 0.073 to 0.087 within one ancestry and up to 0.12 across two (docs/KINSHIP.md). The cut is about twice the
#: worst damaged true pair measured and under every unrelated pair measured.
DIFFERENT_PERSON_MIN_IBS0 = 0.06
_FIRST_DEGREE = frozenset({"parent_child", "full_siblings", "first_degree"})

#: How close each relation is, to say whether an estimate reads lower than a label.
CLOSENESS: dict[str, int] = {"unrelated": 0, "third_degree": 1, "second_degree": 2, "parent_child": 3,
                             "full_siblings": 3, "first_degree": 3, "duplicate_or_identical_twin": 4}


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
        if labels.father and labels.mother and {labels.father, labels.mother} == {a_id, b_id}:
            return "unrelated", "they are linked as the father and the mother of one child"
    return None


def _in_a_pedigree(sample_id: str, labels: FamilyLabels, everyone: Mapping[str, FamilyLabels]) -> bool:
    """Whether links place the sample: it names a parent, or another sample names it as one."""
    return bool(_parents(labels)) or any(sample_id in _parents(other) for other in everyone.values())


def _from_roles(a: FamilyLabels, b: FamilyLabels) -> Optional[tuple[Relation, str]]:
    """What two roles alone say: a father or a mother with a child of the same family id, and nothing else.
    Every other pairing of roles is one a correct family can hold in more than one relation."""
    ra, rb = normal_role(a.family_role), normal_role(b.family_role)
    if not a.family_id or a.family_id != b.family_id:
        return None
    if (ra in _PARENTS and rb == "child") or (rb in _PARENTS and ra == "child"):
        return "parent_child", "one is labelled a parent and the other a child of one family"
    return None


def expected_relation(a_id: str, b_id: str, everyone: Mapping[str, FamilyLabels]) -> Expected:
    """The relation the labels of samples ``a_id`` and ``b_id`` imply, or none (``relation`` None: unknown, not
    checked). ``everyone`` holds the labels of every sample that may be named (the cohort's members): a
    grandparent is found through the parent between.

    Links decide wherever either sample is placed by one (`_in_a_pedigree`): what they do not say is then
    unknown, and roles are not asked, since a pedigree file's "father" is someone's father, not this sample's.
    """
    a, b = everyone.get(a_id, FamilyLabels()), everyone.get(b_id, FamilyLabels())
    linked = _from_links(a_id, a, b_id, b, everyone)
    if linked is not None:
        return Expected(relation=linked[0], source="pedigree_links", words=linked[1])
    if _in_a_pedigree(a_id, a, everyone) or _in_a_pedigree(b_id, b, everyone):
        return Expected()
    by_role = _from_roles(a, b)
    if by_role is not None:
        return Expected(relation=by_role[0], source="family_roles", words=by_role[1])
    return Expected()


def link_problem(sample_id: str, labels: FamilyLabels, everyone: Mapping[str, FamilyLabels],
                 known: frozenset[str] | set[str]) -> str:
    """Why ``sample_id`` cannot carry these parent links, or ``""``.

    ``everyone`` holds the labels saved for the samples the links reach (the ancestors), ``known`` the sample
    ids that exist. Refused: a sample as its own parent, one sample as both parents, a parent that is no sample
    of this installation, and a link that would make the sample its own ancestor.
    """
    for word, parent in (("father", labels.father), ("mother", labels.mother)):
        if not parent:
            continue
        if parent == sample_id:
            return f"{sample_id} cannot be its own {word}"
        if parent not in known:
            return f"the {word}, {parent}, is not a sample of this installation"
    if labels.father and labels.father == labels.mother:
        return f"{labels.father} is given as both the father and the mother"
    seen: set[str] = set()
    frontier = list(_parents(labels))
    while frontier:
        ancestor = frontier.pop()
        if ancestor == sample_id:
            return f"{sample_id} would be its own ancestor: one of the samples above it is linked as its descendant"
        if ancestor in seen:
            continue
        seen.add(ancestor)
        frontier.extend(_parents(everyone.get(ancestor, FamilyLabels())))
    return ""


def agreement(expected: Optional[str], estimated: Optional[str], lower_bound: bool = False,
              ibs0: Optional[float] = None) -> tuple[Agreement, str]:
    """Whether the estimated relation meets the labelled one, and one plain sentence.

    ``estimated`` is None when the DNA estimate is missing or was not assessed. The label is met by any estimate
    in its `COMPATIBLE` set. An estimate *closer* than the label is a disagreement on any reading: no fault in
    a file makes two people look more related. An estimate *lower* than the label is a disagreement only when
    no fault in a file explains it:

    * never on a ``lower_bound`` reading (two exomes of unknown kits, a lifted or shallow file);
    * against a first-degree label, only an estimate of unrelated with an opposite-homozygote share ``ibs0`` of
      `DIFFERENT_PERSON_MIN_IBS0` or more, the reading another person's file gives. Siblings, second or third
      degree under a parent-and-child label is what a file that lost calls reads, and is ``not_assessed``.
    """
    if expected is None:
        return "no_label", ""
    if estimated is None:
        return "not_assessed", ""
    said = f"labelled {RELATION_WORDS[expected]}"
    if estimated in COMPATIBLE[expected]:
        if expected == estimated:
            return "agrees", f"{said}, and the DNA says the same"
        return "agrees", f"{said}; the DNA says {RELATION_WORDS[estimated]}, which fits"
    understated = (f"{said}; the DNA reads {RELATION_WORDS[estimated]}, but files can make two people look less "
                   "related than they are, so that does not contradict the label")
    if expected in _FIRST_DEGREE and estimated == "full_siblings":      # of a parent and child whose file lost calls
        return "not_assessed", understated
    if CLOSENESS[estimated] < CLOSENESS[expected]:
        another_person = estimated == "unrelated" and ibs0 is not None and ibs0 >= DIFFERENT_PERSON_MIN_IBS0
        if lower_bound or (expected in _FIRST_DEGREE and not another_person):
            return "not_assessed", understated
    return "disagrees", f"{said}, DNA says {RELATION_WORDS[estimated]}"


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

    The role is for a reader, the links are what is checked: father or mother when a matched sample names the
    person as one, else child when one of its parents is matched, else not given (a grandfather whose child was
    not uploaded is nobody's father among these samples).
    """
    fathers = {r.father for r in rows if r.father and r.individual in sample_of}
    mothers = {r.mother for r in rows if r.mother and r.individual in sample_of}
    labels: dict[str, FamilyLabels] = {}
    for row in rows:
        if row.individual not in sample_of:
            continue
        role = ("father" if row.individual in fathers else "mother" if row.individual in mothers
                else "child" if row.father in sample_of or row.mother in sample_of else "")
        labels[sample_of[row.individual]] = FamilyLabels(
            family_id=row.family_id, family_role=role,
            father=sample_of.get(row.father, ""), mother=sample_of.get(row.mother, ""))
    return labels
