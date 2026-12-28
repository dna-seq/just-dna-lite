"""How common a report section's condition is (`annotation/section_facts.py`)."""

import pytest

from just_dna_pipelines.annotation import section_facts as sf


def test_every_figure_says_what_it_counts_in_whom_and_from_which_paper() -> None:
    for (module, section), row in sf._table().items():
        facts = sf.section_facts(module, row["section"])
        assert facts and facts.how_common and facts.meaning, (module, section)
        assert facts.how_common.counted and facts.how_common.pmid, (module, section)
        for said in (facts.age, facts.women_men):
            assert said is None or (said.counted and said.pmid), (module, section)


def test_a_shortened_name_opens_the_sections_own_and_the_longest_one_wins() -> None:
    full = "Dupuytren's disease: fingers that slowly curl into the palm"
    facts = sf.section_facts("just_dna_seq__bones_joints_pain", full)
    assert facts.name == "Dupuytren's disease" and facts.how_common.pmid == "24263394"
    long = sf.section_facts("thrombophilia", "Blood clots in the veins, from a second large study")
    assert long.how_common.text == sf._table()[("thrombophilia", "blood clots in the veins, from a second")]["how_common"]
    # A name that only starts with the same letters is another condition.
    assert sf.section_facts("bones_joints_pain", "Dupuytren's diseases of old").how_common is None


@pytest.mark.parametrize("section", ["Stroke from a clot that travelled from the heart", "Eye colour"])
def test_a_section_without_a_figure_is_unknown_never_its_neighbours(section: str) -> None:
    facts = sf.section_facts("brain_ageing", section)
    assert facts.name == section and facts.how_common is None and facts.age is None and facts.women_men is None


def test_a_module_the_table_does_not_hold_gets_no_facts() -> None:
    assert sf.section_facts("just_dna_seq__vo2max", "Fitness") is None


def test_a_module_of_one_condition_is_read_without_a_section() -> None:
    assert sf.section_facts("just_dna_seq__coronary", "").name == "Coronary artery disease"
    assert sf.section_facts("bones_joints_pain", "") is None


def test_not_found_is_no_figure() -> None:
    napping = sf.section_facts("sleep_rhythm_quirks", "Napping: how often people said they nap during the day")
    assert napping.how_common and napping.age is None and napping.women_men is None
