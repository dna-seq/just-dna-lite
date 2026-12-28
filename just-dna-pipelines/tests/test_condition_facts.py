"""Each condition of a ClinVar finding is described for itself (Anton, 2026-12-28)."""

import csv
import gzip

import pytest

from just_dna_pipelines.annotation.condition_facts import TABLE, condition_facts


def _modes(gene: str, *names: str) -> list[str | None]:
    return [c.mode for c in condition_facts(gene, list(names))]


def test_one_finding_with_a_dominant_and_a_recessive_condition_says_each() -> None:
    """The TTN change the report called a carrier result: its heart disease needs one copy only."""
    assert _modes("TTN", "Dilated cardiomyopathy 1G", "Autosomal recessive limb-girdle muscular dystrophy type 2J",
                  "TTN-related disorder") == ["dominant", "recessive", None]


@pytest.mark.parametrize("gene, name, mode", [
    ("MUTYH", "Familial adenomatous polyposis 2", "recessive"),  # the name does not say it
    ("CYP21A2", "21-Hydroxylase-Deficient Congenital Adrenal Hyperplasia", "recessive"),  # met by its OMIM number
    ("NF1", "Neurofibromatosis, type 1", "dominant"),  # met by its words
    ("CLCN1", "Congenital myotonia, autosomal dominant form", "dominant"),
    ("IL10", "Leprosy, susceptibility to, 1", None),  # IL10's recessive bowel disease is another disease
    ("BRCA2", "Hereditary cancer-predisposing syndrome", None),  # a group of diseases
    (None, "Familial adenomatous polyposis 2", None),  # a disease of another gene is not this finding's
])
def test_the_mode_is_the_conditions_own(gene: str | None, name: str, mode: str | None) -> None:
    assert [c.mode for c in condition_facts(gene, [name])] == [mode]


def test_empty_names_and_repeats_are_left_out_and_the_order_stays() -> None:
    names = ["Usher syndrome type 1F", "not provided", " ", "See cases", "usher syndrome type 1F", "Made-up disease"]
    facts = condition_facts("PCDH15", names)
    assert [c.name for c in facts] == ["Usher syndrome type 1F", "Made-up disease"]
    assert facts[1].model_dump(exclude={"name"}) == dict.fromkeys(("mode", "how_common", "meaning", "where", "counted", "source"))


def test_every_frequency_says_what_it_counts_and_of_what() -> None:
    with gzip.open(TABLE, "rt", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle, delimiter="\t", quoting=csv.QUOTE_NONE))
    assert len({r["name"] for r in rows}) == len(rows)
    for r in rows:
        assert bool(r["how_common"]) == bool(r["meaning"]) == bool(r["counted"]) == bool(r["source"]), r
        assert r["how_common"] or r["modes"], r


def test_a_frequency_is_the_diseases_own() -> None:
    """Orphanet files semantic dementia under frontotemporal dementia's OMIM number, and counts people with malaria."""
    dementia, malaria, albinism = condition_facts("MAPT", [
        "Frontotemporal dementia", "Malaria, susceptibility to", "Tyrosinase-positive oculocutaneous albinism"])
    assert dementia.counted != "Semantic dementia"
    assert malaria.how_common is None
    assert albinism.how_common and "albinism" in albinism.counted.lower()


def test_a_figure_of_people_who_carry_a_change_says_so_and_is_not_given_to_one_gene() -> None:
    """Carrying the change is not having the illness, and a figure for four genes together is not one gene's."""
    whole, one_gene = condition_facts("MSH6", ["Lynch syndrome", "Lynch syndrome 5"])
    assert (whole.meaning, whole.source) == ("carry the change", "PMID 32347951")
    assert one_gene.source != whole.source
