"""A ClinVar row's condition names read as words in every cell, and stay separate where they are counted."""

import pytest

from just_dna_pipelines.annotation.report_logic import _build_variant, _conditions, condition_words

RAW = "Hereditary cancer-predisposing syndrome|not provided|Familial adenomatous polyposis 2|Colon cancer"
NAMES = ["Hereditary cancer-predisposing syndrome", "Familial adenomatous polyposis 2", "Colon cancer"]


@pytest.mark.parametrize(("raw", "shown"), [
    (RAW, "; ".join(NAMES)),
    ("not provided|not specified", "Condition not provided"),
    ("Two C: slightly more napping", "Two C: slightly more napping"),
    ("", ""),
])
def test_condition_words(raw: str, shown: str) -> None:
    assert condition_words(raw) == shown


def test_a_built_row_shows_words_and_keeps_its_names_apart() -> None:
    row = _build_variant({"rsid": "rs587781864", "gene": "MUTYH", "genotype": ["C", "T"], "phenotype": RAW}, {})
    assert row["phenotype"] == "; ".join(NAMES)
    assert _conditions(row) == NAMES
