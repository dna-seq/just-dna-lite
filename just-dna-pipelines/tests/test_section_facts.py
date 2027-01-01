"""How common a report section's condition is (`annotation/section_facts.py`)."""

from pathlib import Path

import pytest

from just_dna_pipelines.annotation import compare_report, report_logic, section_facts as sf
from test_compare_report import _built, _module, _page, _row


def test_every_figure_says_what_it_counts_in_whom_and_from_which_paper() -> None:
    for (module, section), row in sf._table().items():
        facts = sf.section_facts(module, row["section"])
        assert facts and facts.how_common and facts.meaning, (module, section)
        assert facts.how_common.counted and facts.how_common.pmid, (module, section)
        for said in (facts.age, facts.women_men):
            # True by what the words mean, so no study counted it.
            by_meaning = ("present from birth", "only people who have a prostate")
            assert said is None or said.text in by_meaning or (said.counted and said.pmid), (module, section)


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


def test_a_section_of_several_conditions_has_no_figure_of_one_of_them() -> None:
    """"1 in 300" (inherited very high cholesterol) stood on LPA, APOC3 and CETP rows, none of which is about it (the
    model reviewer, 2026-12-29). The module's own line above the table says which condition its figure is for."""
    mixed = sf.section_facts("just_dna_curation__lipidmetabolism", "Rare strong changes to cholesterol and heart risk")
    assert mixed.name == "Rare strong changes to cholesterol and heart risk" and mixed.how_common is None and mixed.age is None


MODULE = "just_dna_seq__bones_joints_pain"
HAND = "Dupuytren's disease: fingers that slowly curl into the palm"
COUNT = "How many health problems add up with age"


def _rows(categories: list[str]) -> list[dict]:
    rows = [_row(f"rs{i}", ["A", "G"]) for i, _ in enumerate(categories, 1)]
    for row, category in zip(rows, categories):
        row["category"] = category
    report_logic.apply_section_conditions(rows, MODULE)
    return rows


def _comparison(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, categories: list[str]) -> str:
    built = {n: _built([_module(_rows(categories), MODULE)], {MODULE: ("1.0.0", "sha256:a")}) for n in ("a", "b")}
    monkeypatch.setattr(compare_report.report_logic, "build_report_context", lambda modules_dir, **_: built[modules_dir.parent.name])
    for name in built:
        (tmp_path / name / "modules").mkdir(parents=True)
    return _page(compare_report.write_comparison([tmp_path / "a", tmp_path / "b"], ["Anton", "Livia"], tmp_path / "out"))


def test_a_comparison_shows_each_rows_own_condition_and_its_papers_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Two conditions in one table: the one without a figure says so and never borrows the other's."""
    html = _comparison(tmp_path, monkeypatch, [HAND, COUNT])
    cells = [part.split("</td>")[0] for part in html.split('<td class="condition-cell"')[1:]]
    known, unknown = ([c for c in cells if name in c] for name in ("<strong>Dupuytren", f"<strong>{COUNT}"))
    assert known and all("29 in 100 at 75" in c and "rises with age" in c and "more often in men" in c for c in known)
    assert all("No estimate in this report" in c and "in 100" not in c for c in unknown)
    # Who was counted and the paper: in the opened row, once for everyone there.
    assert html.count("Counted in: southern Sweden") == len(known)


def test_a_meaning_that_is_its_own_sentence_follows_a_full_stop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Most meanings finish the figure's sentence ("have it now"); one that opens with a capital stands alone."""
    html = _comparison(tmp_path / "joined", monkeypatch, [HAND])
    joined = sf.section_facts(MODULE, HAND).meaning
    assert f"</b> {joined}." in html
    own = sf.SectionFacts(name="A", how_common=sf.Stated(text="1 in 100 people"), meaning="The cancer is not counted")
    monkeypatch.setattr(report_logic, "section_facts", lambda *_: own)
    html = _comparison(tmp_path / "own", monkeypatch, [HAND])
    assert "<b>1 in 100 people</b>. The cancer is not counted." in html


def test_a_table_without_any_figure_shows_no_condition_column(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    html = _comparison(tmp_path, monkeypatch, [COUNT])
    assert '<td class="condition-cell"' not in html and '<th class="condition-head-cell"' not in html
