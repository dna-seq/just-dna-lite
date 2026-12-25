"""Family labels: the relation two samples' labels imply, its agreement with an estimate, and a pedigree file."""

from __future__ import annotations

from itertools import combinations
from typing import Optional

import pytest

from just_dna_pipelines.family import (
    CLOSENESS,
    COMPATIBLE,
    DIFFERENT_PERSON_MIN_IBS0,
    FAMILY_ROLE_LABELS,
    RELATION_WORDS,
    FamilyLabels,
    agreement,
    expected_relation,
    link_problem,
    normal_role,
    parse_pedigree,
    pedigree_labels,
)

# A three-generation family by links alone: grandparents, their two children, a partner, a grandchild, a half sibling.
LINKED = {
    "u/grandpa": FamilyLabels(),
    "u/grandma": FamilyLabels(),
    "u/dad": FamilyLabels(father="u/grandpa", mother="u/grandma"),
    "u/aunt": FamilyLabels(father="u/grandpa", mother="u/grandma"),
    "u/mum": FamilyLabels(),
    "u/kid": FamilyLabels(father="u/dad", mother="u/mum"),
    "u/sister": FamilyLabels(father="u/dad", mother="u/mum"),
    "u/other_mum": FamilyLabels(),
    "u/half": FamilyLabels(father="u/dad", mother="u/other_mum"),
}


@pytest.mark.parametrize(("a", "b", "relation"), [
    ("u/kid", "u/dad", "parent_child"),
    ("u/mum", "u/kid", "parent_child"),
    ("u/kid", "u/sister", "full_siblings"),
    ("u/dad", "u/aunt", "full_siblings"),
    ("u/kid", "u/half", "second_degree"),
    ("u/kid", "u/grandpa", "second_degree"),
    ("u/grandma", "u/sister", "second_degree"),
    ("u/dad", "u/mum", "unrelated"),
    ("u/grandpa", "u/grandma", "unrelated"),
    ("u/kid", "u/aunt", None),              # an aunt is not derived: no label decides it
    ("u/mum", "u/other_mum", None),
    ("u/mum", "u/grandpa", None),
])
def test_pedigree_links_give_the_expected_relation_either_way_round(a: str, b: str, relation: Optional[str]) -> None:
    for first, second in ((a, b), (b, a)):
        expected = expected_relation(first, second, LINKED)
        assert expected.relation == relation
        assert expected.source == ("pedigree_links" if relation else "")
        assert bool(expected.words) == bool(relation)


def _role(role: str, family: str = "F1") -> FamilyLabels:
    return FamilyLabels(family_id=family, family_role=role)


@pytest.mark.parametrize(("a", "b", "relation"), [
    (_role("father"), _role("child"), "parent_child"),
    (_role("child"), _role("mother"), "parent_child"),
    # Everything else is a pairing a correct family holds in more than one relation, so nothing is expected.
    (_role("father"), _role("mother"), None),               # a couple may be related
    (_role("sibling"), _role("mother"), None),              # whose sibling is not said
    (_role("child"), _role("child"), None),                 # full or half siblings, or cousins
    (_role("child"), _role("sibling"), None),
    (_role("grandparent"), _role("child"), None),
    (_role("grandparent"), _role("father"), None),
    (_role("father"), _role("father"), None),
    (_role("other_relative"), _role("child"), None),
    (_role("unknown"), _role("child"), None),
    (_role("unrelated"), _role("child"), None),
    (_role("child"), _role("father", family="F2"), None),   # two family ids may be two branches of one family
    (_role("child"), _role("child", family="F2"), None),
    (_role("child", family=""), _role("father", family=""), None),      # roles mean nothing without a family
    (_role("child", family=""), _role("father"), None),
    (FamilyLabels(), FamilyLabels(), None),
])
def test_roles_alone_expect_only_a_parent_with_a_child_of_the_same_family(a: FamilyLabels, b: FamilyLabels,
                                                                          relation: Optional[str]) -> None:
    for first, second in ((a, b), (b, a)):
        expected = expected_relation("x/a", "x/b", {"x/a": first, "x/b": second})
        assert (expected.relation, expected.source) == (relation, "family_roles" if relation else "")


# A pedigree file of three generations and two branches, as PLINK writes one.
BIG_FAM = """F grandpa 0 0 1 0
F grandma 0 0 2 0
F dad grandpa grandma 1 0
F uncle grandpa grandma 1 0
F mum 0 0 2 0
F aunt_in_law 0 0 2 0
F kid dad mum 1 0
F kid2 dad mum 2 0
F cousin uncle aunt_in_law 1 0
F stepmum 0 0 2 0
F half dad stepmum 1 0
"""
#: What each pair of that family truly is, where the links can say it; every other pair must be left unknown.
BIG_TRUTH = {
    frozenset(("kid", "dad")): "parent_child", frozenset(("kid", "mum")): "parent_child",
    frozenset(("kid2", "dad")): "parent_child", frozenset(("kid2", "mum")): "parent_child",
    frozenset(("dad", "grandpa")): "parent_child", frozenset(("dad", "grandma")): "parent_child",
    frozenset(("uncle", "grandpa")): "parent_child", frozenset(("uncle", "grandma")): "parent_child",
    frozenset(("cousin", "uncle")): "parent_child", frozenset(("cousin", "aunt_in_law")): "parent_child",
    frozenset(("half", "dad")): "parent_child", frozenset(("half", "stepmum")): "parent_child",
    frozenset(("kid", "kid2")): "full_siblings", frozenset(("dad", "uncle")): "full_siblings",
    frozenset(("kid", "half")): "second_degree", frozenset(("kid2", "half")): "second_degree",
    frozenset(("kid", "grandpa")): "second_degree", frozenset(("kid", "grandma")): "second_degree",
    frozenset(("kid2", "grandpa")): "second_degree", frozenset(("kid2", "grandma")): "second_degree",
    frozenset(("half", "grandpa")): "second_degree", frozenset(("half", "grandma")): "second_degree",
    frozenset(("cousin", "grandpa")): "second_degree", frozenset(("cousin", "grandma")): "second_degree",
    frozenset(("grandpa", "grandma")): "unrelated", frozenset(("dad", "mum")): "unrelated",
    frozenset(("dad", "stepmum")): "unrelated", frozenset(("uncle", "aunt_in_law")): "unrelated",
}


@pytest.mark.parametrize("absent", [(), ("dad",), ("dad", "mum"), ("grandpa", "grandma"), ("uncle",), ("stepmum",),
                                    ("mum", "stepmum", "aunt_in_law")])
def test_a_correct_family_from_a_pedigree_file_is_never_expected_to_be_what_it_is_not(absent: tuple[str, ...]) -> None:
    """The review's false alarms: uncle and nephew read "full siblings" from their roles, a grandfather and a
    grandchild "parent and child" when the father was not uploaded, half siblings and cousins "full siblings"
    as two children of one family. Whoever is uploaded, every expectation the labels give is the true one."""
    rows = parse_pedigree(BIG_FAM)
    sample_of = {r.individual: f"u/{r.individual}" for r in rows if r.individual not in absent}
    labels = pedigree_labels(rows, sample_of)
    for a, b in combinations(sorted(sample_of), 2):
        expected = expected_relation(f"u/{a}", f"u/{b}", labels).relation
        truth = BIG_TRUTH.get(frozenset((a, b)))
        assert expected in (None, truth), (a, b, expected, truth, absent)
    if not absent:      # with everyone there, each relation the links can say is said
        said = {frozenset((a, b)): expected_relation(f"u/{a}", f"u/{b}", labels).relation
                for a, b in combinations(sorted(sample_of), 2)}
        assert {k: v for k, v in said.items() if v} == BIG_TRUTH


def test_half_siblings_with_one_parent_unnamed_are_not_expected_to_be_full_siblings() -> None:
    labels = {"u/a": FamilyLabels(family_id="F", family_role="child", father="u/dad"),
              "u/b": FamilyLabels(family_id="F", family_role="child", father="u/dad"),
              "u/dad": FamilyLabels(family_id="F", family_role="father")}
    assert expected_relation("u/a", "u/b", labels).relation is None
    assert expected_relation("u/a", "u/dad", labels).relation == "parent_child"


@pytest.mark.parametrize(("labels", "everyone", "problem"), [
    (FamilyLabels(father="u/me"), {}, "cannot be its own father"),
    (FamilyLabels(mother="u/me"), {}, "cannot be its own mother"),
    (FamilyLabels(father="u/p", mother="u/p"), {}, "both the father and the mother"),
    (FamilyLabels(father="u/ghost"), {}, "u/ghost, is not a sample"),
    (FamilyLabels(father="u/p"), {"u/p": FamilyLabels(mother="u/me")}, "its own ancestor"),
    (FamilyLabels(father="u/p"), {"u/p": FamilyLabels(father="u/q"), "u/q": FamilyLabels(mother="u/me")},
     "its own ancestor"),
    (FamilyLabels(father="u/p", mother="u/q"), {"u/p": FamilyLabels(father="u/q")}, ""),   # odd, and no cycle
    (FamilyLabels(father="u/p"), {"u/p": FamilyLabels(father="u/q"), "u/q": FamilyLabels(father="u/p")}, ""),
    (FamilyLabels(), {}, ""),
])
def test_parent_links_that_cannot_be_are_named(labels: FamilyLabels, everyone: dict, problem: str) -> None:
    """The last-but-one case holds a cycle among the ancestors that this sample is no part of: walking it ends."""
    found = link_problem("u/me", labels, everyone, known={"u/p", "u/q", "u/me"})
    assert (problem in found) if problem else found == ""


def test_a_link_decides_before_a_role_does() -> None:
    """Labelled siblings by role, but one is linked as the other's parent: the link names samples, so it wins."""
    labels = {"x/a": FamilyLabels(family_id="F", family_role="child", father="x/b"),
              "x/b": FamilyLabels(family_id="F", family_role="child")}
    expected = expected_relation("x/a", "x/b", labels)
    assert (expected.relation, expected.source) == ("parent_child", "pedigree_links")
    # A sample with no labels at all is simply unlabelled, not an error.
    assert expected_relation("x/a", "x/nobody", labels).relation is None


#: An opposite-homozygote share only another person's file gives, and one a damaged file of the right person gives.
ANOTHER_PERSON, DAMAGED = 0.08, 0.03


def test_agreement_is_four_valued_and_names_a_disagreement_plainly() -> None:
    assert agreement(None, "unrelated") == ("no_label", "")
    assert agreement(None, None) == ("no_label", "")
    assert agreement("parent_child", None) == ("not_assessed", "")
    assert agreement("parent_child", "parent_child")[0] == "agrees"
    assert agreement("parent_child", "unrelated", ibs0=ANOTHER_PERSON) == (
        "disagrees", "labelled parent and child, DNA says unrelated")
    # A parent's file under a sibling label: a low opposite share is parent and child on any reading.
    assert agreement("full_siblings", "parent_child") == (
        "disagrees", "labelled full siblings, DNA says parent and child")
    assert DAMAGED < DIFFERENT_PERSON_MIN_IBS0 < ANOTHER_PERSON


#: What a correct family can measure for each label: realised sharing varies around a degree's mean, a couple
#: may be distant relatives, and an estimate that cannot tell parent and child from siblings fits either.
FITS = {
    "duplicate_or_identical_twin": {"duplicate_or_identical_twin"},
    "parent_child": {"parent_child", "first_degree"},
    "full_siblings": {"full_siblings", "first_degree"},
    "first_degree": {"parent_child", "full_siblings", "first_degree"},
    "second_degree": {"second_degree", "third_degree"},
    "third_degree": {"second_degree", "third_degree", "unrelated"},
    "unrelated": {"unrelated", "third_degree", "second_degree"},
}
FIRST = {"parent_child", "full_siblings", "first_degree"}


def test_a_label_is_met_by_every_estimate_a_correct_family_can_give() -> None:
    assert set(FITS) == set(RELATION_WORDS) == set(COMPATIBLE) == set(CLOSENESS)
    for expected in RELATION_WORDS:
        for estimated in RELATION_WORDS:
            verdict, words = agreement(expected, estimated, ibs0=ANOTHER_PERSON)
            assert (verdict == "agrees") == (estimated in FITS[expected]), (expected, estimated)
            assert RELATION_WORDS[expected] in words and RELATION_WORDS[estimated] in words
    # A label of unrelated is contradicted only by a close estimate, and by it on any reading.
    for bound in (False, True):
        assert {e for e in RELATION_WORDS if agreement("unrelated", e, bound, DAMAGED)[0] == "disagrees"} == {
            "parent_child", "full_siblings", "first_degree", "duplicate_or_identical_twin"}


@pytest.mark.parametrize("expected", sorted(FIRST))
def test_a_first_degree_label_is_contradicted_only_by_another_persons_file(expected: str) -> None:
    """A true parent and child whose file lost a tenth, a fifth, three tenths of its heterozygous calls read
    full siblings, second degree, third degree at a stated depth of 30, each once shown as a red disagreement.
    Nothing in a file proves how completely it was read, so only what a different person gives contradicts:
    unrelated, with the opposite-homozygote share of strangers."""
    for estimated in ("full_siblings", "second_degree", "third_degree"):
        if estimated in FITS[expected]:
            continue
        for ibs0 in (DAMAGED, ANOTHER_PERSON, None):
            verdict, words = agreement(expected, estimated, ibs0=ibs0)
            assert verdict == "not_assessed" and "does not contradict the label" in words, (estimated, ibs0)
    assert agreement(expected, "unrelated", ibs0=ANOTHER_PERSON)[0] == "disagrees"
    assert agreement(expected, "unrelated", ibs0=DIFFERENT_PERSON_MIN_IBS0)[0] == "disagrees"
    assert agreement(expected, "unrelated", ibs0=DAMAGED)[0] == "not_assessed"      # near zero, yet few opposites
    assert agreement(expected, "unrelated")[0] == "not_assessed"                    # the share is not known
    assert agreement(expected, "unrelated", lower_bound=True, ibs0=ANOTHER_PERSON)[0] == "not_assessed"
    assert agreement(expected, "duplicate_or_identical_twin", ibs0=0.0)[0] == "disagrees"   # one file twice


def test_an_estimate_that_can_only_read_low_never_contradicts_a_label_by_reading_lower() -> None:
    """Two exomes of two kits read a true parent and child as unrelated: every error pulls the estimate down."""
    for expected in RELATION_WORDS:
        for estimated in RELATION_WORDS:
            clean = agreement(expected, estimated, ibs0=ANOTHER_PERSON)[0]
            bounded = agreement(expected, estimated, lower_bound=True, ibs0=ANOTHER_PERSON)[0]
            if clean == "agrees":
                assert bounded == "agrees"
            elif CLOSENESS[estimated] < CLOSENESS[expected]:
                assert bounded == "not_assessed", (expected, estimated)
            elif expected in FIRST and estimated == "full_siblings":
                assert bounded == clean == "not_assessed"
            else:                                   # closer than labelled: no error in a file does that
                assert bounded == "disagrees", (expected, estimated)
    verdict, words = agreement("parent_child", "unrelated", lower_bound=True, ibs0=ANOTHER_PERSON)
    assert verdict == "not_assessed" and "does not contradict the label" in words
    assert agreement("unrelated", "parent_child", lower_bound=True)[0] == "disagrees"


@pytest.mark.parametrize(("stored", "role"), [
    ("father", "father"), ("Mother", "mother"), ("other relative", "other_relative"), ("Other-Relative", "other_relative"),
    ("", ""), (None, ""), ("godfather", ""), ("  child ", "child"),
])
def test_a_stored_role_outside_the_vocabulary_reads_as_not_given(stored: Optional[str], role: str) -> None:
    assert normal_role(stored) == role
    assert role == "" or role in FAMILY_ROLE_LABELS


FAM = """\
ASH HG002 HG003 HG004 1 0
ASH HG003 0 0 1 0
ASH HG004 0 0 2 0

HAN HG005 HG006 HG007 1 -9
"""
PSAM = """\
## a comment
#IID\tPAT\tMAT\tSEX\tSuperPop
HG002\tHG003\tHG004\t1\tEUR
HG003\t0\t0\t1\tEUR
"""


def test_a_fam_file_and_a_psam_file_are_read_alike() -> None:
    fam = parse_pedigree(FAM)
    assert [(r.family_id, r.individual, r.father, r.mother, r.sex) for r in fam] == [
        ("ASH", "HG002", "HG003", "HG004", "Male"), ("ASH", "HG003", "", "", "Male"),
        ("ASH", "HG004", "", "", "Female"), ("HAN", "HG005", "HG006", "HG007", "Male")]
    psam = parse_pedigree(PSAM)
    assert [(r.family_id, r.individual, r.father, r.mother, r.sex) for r in psam] == [
        ("", "HG002", "HG003", "HG004", "Male"), ("", "HG003", "", "", "Male")]
    with pytest.raises(ValueError, match="line 2"):
        parse_pedigree("F1 A 0 0 1 0\nnot a pedigree line\n")
    with pytest.raises(ValueError, match="no IID"):
        parse_pedigree("#FID\tSEX\nF1\t1\n")
    assert parse_pedigree("") == []


def test_pedigree_rows_become_labels_with_links_to_the_samples_found() -> None:
    """HG007 has no sample here: the link to it is left out, never written as a name that is no sample."""
    sample_of = {"HG002": "u/son", "HG003": "u/dad", "HG004": "u/mum", "HG005": "u/han_son", "HG006": "u/han_dad"}
    labels = pedigree_labels(parse_pedigree(FAM), sample_of)
    assert labels == {
        "u/son": FamilyLabels(family_id="ASH", family_role="child", father="u/dad", mother="u/mum"),
        "u/dad": FamilyLabels(family_id="ASH", family_role="father"),
        "u/mum": FamilyLabels(family_id="ASH", family_role="mother"),
        "u/han_son": FamilyLabels(family_id="HAN", family_role="child", father="u/han_dad", mother=""),
    }
    # The labels a pedigree gives say what the pedigree says.
    assert expected_relation("u/son", "u/dad", labels).relation == "parent_child"
    assert expected_relation("u/dad", "u/mum", labels).relation == "unrelated"
    assert expected_relation("u/son", "u/han_son", labels).relation is None       # two family ids prove nothing
