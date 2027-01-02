"""How common a report section's condition is (`annotation/section_facts.py`)."""

from pathlib import Path

import pytest

from just_dna_pipelines.annotation import compare_report, report_logic, section_facts as sf
from test_compare_report import _built, _module, _page, _row


def test_every_figure_says_what_it_counts_in_whom_and_from_which_paper() -> None:
    for (module, section), row in sf._table().items():
        if row["fit"] == sf.MIXED:
            continue  # a section of several conditions: its line says that no one figure is its own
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


def _readme(tmp_path: Path, rows: str) -> list[dict]:
    (tmp_path / "README.md").write_text(
        "# M\n\n## How common is it\n\nWords.\n\n| Report section | How common | Population | Source |\n|---|---|---|---|\n"
        + rows + "\n\n## Next\n", encoding="utf-8")
    return report_logic.readme_commonness(tmp_path)


def test_the_modules_own_figure_comes_first_and_the_table_keeps_age_and_sex(tmp_path: Path) -> None:
    """A figure the curators correct in the README reaches the reader without a second copy to edit."""
    common = _readme(tmp_path, f"| {HAND} | 77 in 100 | pirates | PMID 111, PMID 222 |")
    rows = [{"category": HAND}, {"category": COUNT}, {"category": "Osteoarthritis of the hip"}]
    report_logic.apply_section_conditions(rows, MODULE, common)
    hand, count, hip = (r["section_condition"] for r in rows)
    assert hand["how_common"] == {"text": "77 in 100", "counted": "pirates", "pmid": "111", "more_pmids": ["222"]}
    held = sf.section_facts(MODULE, HAND)
    assert hand["age"] == held.age.model_dump() and hand["women_men"] == held.women_men.model_dump()
    assert hand["meaning"] is None and hand["name"] == held.name
    assert count["how_common"] is None                                                    # in neither: unknown
    assert hip == sf.section_facts(MODULE, "Osteoarthritis of the hip").model_dump()      # the table's own


def test_a_module_the_table_does_not_hold_is_read_from_its_readme_alone(tmp_path: Path) -> None:
    common = _readme(tmp_path, "| Hiccups: the long kind | 3 in 100 | sailors | PMID 9 |\n| Sneezing | 4 in 100 | sailors | PMID 8 |")
    rows = [{"category": "Hiccups: the long kind"}, {"category": "Yawning"}]
    report_logic.apply_section_conditions(rows, "someone__hiccups", common)
    assert rows[0]["section_condition"]["name"] == "Hiccups" and rows[0]["section_condition"]["how_common"]["text"] == "3 in 100"
    assert rows[1]["section_condition"]["name"] == "Yawning" and rows[1]["section_condition"]["how_common"] is None
    report_logic.apply_section_conditions(rows, "someone__hiccups", [])
    assert all(r["section_condition"] is None for r in rows)


@pytest.mark.parametrize(("pmid", "kept"), [("1", True), ("2", False)])
def test_how_well_a_figure_fits_is_said_only_of_the_paper_it_was_judged_on(pmid: str, kept: bool) -> None:
    held = sf.SectionFacts(name="A", how_common=sf.Stated(text="1 in 9", pmid="1"), fit="near", fit_note=sf.FIT_NOTES["near"])
    shown = sf.with_readme(held, "A", {"found": True, "section": "A", "common": "2 in 9", "population": "x", "pmids": [pmid]})
    assert shown.how_common.text == "2 in 9" and (shown.fit_note == held.fit_note) is kept


def test_a_mixed_section_takes_no_figure_from_the_readme_either(tmp_path: Path) -> None:
    mixed = "Rare strong changes to cholesterol and heart risk"
    rows = [{"category": mixed}]
    report_logic.apply_section_conditions(rows, "x__lipidmetabolism", _readme(tmp_path, f"| {mixed} | 1 in 300 | 42 studies | PMID 5 |"))
    assert rows[0]["section_condition"]["how_common"] is None


def test_a_readme_figure_is_drawn_with_all_its_papers_and_no_stray_words(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    common = _readme(tmp_path, f"| {HAND} | 77 in 100 have it | pirates | PMID 111, PMID 222 |")
    monkeypatch.setattr(report_logic, "section_facts", lambda module, section: sf.with_readme(
        sf.section_facts(module, section), section, report_logic.commonness_for(common, [section], only_table=False)))
    html = _comparison(tmp_path / "page", monkeypatch, [HAND])
    cell = html.split('<td class="condition-cell"')[1].split("</td>")[0]
    assert "77 in 100 have it" in cell and "None" not in cell and "29 in 100" not in cell
    assert "<b>77 in 100 have it</b>. <small>Counted in: pirates.</small>" in html
    assert "pubmed.ncbi.nlm.nih.gov/111/" in html and "pubmed.ncbi.nlm.nih.gov/222/" in html
