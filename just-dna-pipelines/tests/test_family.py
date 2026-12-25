"""Family labels: the relation two samples' labels imply, its agreement with an estimate, and a pedigree file."""

from __future__ import annotations

from typing import Optional

import pytest

from just_dna_pipelines.family import (
    FAMILY_ROLE_LABELS,
    RELATION_WORDS,
    FamilyLabels,
    agreement,
    expected_relation,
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
    (_role("father"), _role("mother"), "unrelated"),
    (_role("father"), _role("child"), "parent_child"),
    (_role("sibling"), _role("mother"), "parent_child"),
    (_role("child"), _role("child"), "full_siblings"),
    (_role("child"), _role("sibling"), "full_siblings"),
    (_role("grandparent"), _role("child"), "second_degree"),
    (_role("grandparent"), _role("father"), None),          # whose parent is not said
    (_role("father"), _role("father"), None),
    (_role("other_relative"), _role("child"), None),
    (_role("unknown"), _role("child"), None),
    (_role("child"), _role("child", family="F2"), "unrelated"),
    (_role("child", family=""), _role("father", family=""), None),      # roles mean nothing without a family
    (_role("child", family=""), _role("father"), None),
    (_role("unrelated", family=""), _role("father"), "unrelated"),
    (FamilyLabels(), FamilyLabels(), None),
])
def test_roles_within_a_family_give_the_expected_relation(a: FamilyLabels, b: FamilyLabels,
                                                          relation: Optional[str]) -> None:
    for first, second in ((a, b), (b, a)):
        expected = expected_relation("x/a", "x/b", {"x/a": first, "x/b": second})
        assert (expected.relation, expected.source) == (relation, "family_roles" if relation else "")


def test_a_link_decides_before_a_role_does() -> None:
    """Labelled siblings by role, but one is linked as the other's parent: the link names samples, so it wins."""
    labels = {"x/a": FamilyLabels(family_id="F", family_role="child", father="x/b"),
              "x/b": FamilyLabels(family_id="F", family_role="child")}
    expected = expected_relation("x/a", "x/b", labels)
    assert (expected.relation, expected.source) == ("parent_child", "pedigree_links")
    # A sample with no labels at all is simply unlabelled, not an error.
    assert expected_relation("x/a", "x/nobody", labels).relation is None


def test_agreement_is_four_valued_and_names_a_disagreement_plainly() -> None:
    assert agreement(None, "unrelated") == ("no_label", "")
    assert agreement(None, None) == ("no_label", "")
    assert agreement("parent_child", None) == ("not_assessed", "")
    assert agreement("parent_child", "parent_child")[0] == "agrees"
    assert agreement("parent_child", "unrelated") == ("disagrees", "labelled parent and child, DNA says unrelated")
    # First-degree both, yet not the same claim: a child labelled as a sibling is worth a look.
    assert agreement("full_siblings", "parent_child") == (
        "disagrees", "labelled full siblings, DNA says parent and child")
    for expected in RELATION_WORDS:
        for estimated in RELATION_WORDS:
            verdict, words = agreement(expected, estimated)
            assert verdict == ("agrees" if expected == estimated else "disagrees")
            assert RELATION_WORDS[expected] in words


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
    assert expected_relation("u/son", "u/han_son", labels).relation == "unrelated"
