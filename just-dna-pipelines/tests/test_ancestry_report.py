"""The ancestry models' stored answers in a report (`annotation/ancestry_report.py`, `ancestry_section.html.j2`;
Anton, 2026-12-24: "Do you also add ancestry to the report html?"). Answers are written with the store's own
`write_record`, keyed on a normalized file made for the test, and read back through the API's reader."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

import pytest
from markupsafe import escape

from just_dna_pipelines.annotation import ancestry_report
from just_dna_pipelines.ancestry.models import FINE_POPULATION, GNOMAD_MIXTURE, MODELS, SUPERPOPULATION
from just_dna_pipelines.ancestry.results import ModelRecord, normalized_key, write_record
from just_dna_pipelines.annotation.ancestry_report import (
    PALETTE,
    ancestry_models_view,
    distance_gauge,
    distance_words,
    NOT_CLOSE_NOTE,
    percent_words,
    short_name,
)
from just_dna_pipelines.annotation.report_logic import report_environment
from just_dna_pipelines.sample_ancestry import NORMALIZED_PARQUET_NAME


def _sample(root: Path, name: str) -> Path:
    folder = root / name
    folder.mkdir(parents=True)
    (folder / NORMALIZED_PARQUET_NAME).write_bytes(b"PAR1" + name.encode() + b"PAR1")
    return folder


def _store(folder: Path, model_id: str, result: dict) -> None:
    key = normalized_key(folder)
    assert key is not None
    write_record(folder, ModelRecord(model=model_id, model_version=MODELS[model_id].version, status="computed",
                                     computed_at=datetime(2026, 12, 24, 14, tzinfo=timezone.utc).isoformat(),
                                     normalized_file=key, result=result))


def _fine(ranked: list[tuple[str, float]], close: bool) -> dict:
    name = {g.id: g.name for g in FINE_POPULATION.groups}
    return {"ranked": [{"label": label, "name": name[label], "probability": p} for label, p in ranked],
            "broad_group": "EUR", "broad_group_name": "European",
            "broad_groups": [{"group": "EUR", "name": "European", "probability": 0.95}],
            "distance": 9.3, "distance_threshold": 7.7, "close_to_panel": close,
            "note": "" if close else "This genome is not close to any population in the panel: far.",
            "sites": {"panel": 100, "used": 90, "observed": 50, "absent_read_as_reference": 40, "unusable": 10}}


def _mixture(shares: dict[str, float]) -> dict:
    name = {g.id: g.name for g in GNOMAD_MIXTURE.groups}
    return {"shares": [{"group": g, "name": name[g], "share": s, "low": None, "high": None} for g, s in shares.items()],
            "markers": {"in_table": 100, "used": 95, "called": 60, "restored": 35, "absent": 5, "unreadable": 0},
            "converged": True, "reading": "A share is like a group, never evidence of that ancestry."}


@pytest.fixture()
def two_people(tmp_path: Path) -> list[tuple[str, Path, None]]:
    anton, livia = _sample(tmp_path, "anton"), _sample(tmp_path, "livia")
    eur = [g.id for g in FINE_POPULATION.groups if g.region == "EUR"]
    _store(anton, FINE_POPULATION.id, _fine([(eur[0], 0.92), (eur[1], 0.05)], close=False))
    _store(livia, FINE_POPULATION.id, _fine([(eur[2], 0.89), (eur[0], 0.06)], close=True))
    _store(anton, GNOMAD_MIXTURE.id, _mixture({"nfe": 0.78, "fin": 0.17, "asj": 0.05, "eas": 0.0}))
    _store(livia, GNOMAD_MIXTURE.id, _mixture({"nfe": 0.62, "asj": 0.24, "fin": 0.14, "eas": 0.0}))
    return [("Anton", anton, None), ("Livia", livia, None)]


def test_nothing_computed_shows_nothing(tmp_path: Path) -> None:
    assert ancestry_models_view([("Anton", _sample(tmp_path, "a"), None)]) == []


def test_every_model_is_listed_and_one_not_computed_says_so(two_people) -> None:
    view = ancestry_models_view(two_people)
    assert [m["id"] for m in view] == list(MODELS)
    superpop = next(m for m in view if m["id"] == SUPERPOPULATION.id)
    assert {p["status"] for p in superpop["people"]} <= {"not_computed", "not_installed"}
    assert [p["label"] for p in superpop["people"]] == ["Anton", "Livia"]


def test_a_group_has_one_colour_for_everyone_assigned_as_the_answers_rank_them(two_people) -> None:
    # Both close to the panel here: a genome that is not names no population, so it has no row to compare.
    eur = [g.id for g in FINE_POPULATION.groups if g.region == "EUR"]
    _store(two_people[0][1], FINE_POPULATION.id, _fine([(eur[0], 0.92), (eur[1], 0.05)], close=True))
    view = {m["id"]: m for m in ancestry_models_view(two_people)}
    mixture = view[GNOMAD_MIXTURE.id]["people"]
    colour = [{r["label"]: r["colour"] for r in p["answer"]["rows"] + p["answer"]["small"]} for p in mixture]
    # The three European groups are one row, first in the ranking; a share of nothing is grey.
    assert colour[0]["eur"] == colour[1]["eur"] == PALETTE[0]
    assert colour[0]["eas"] == colour[1]["eas"] != PALETTE[1]
    # The stacked bar holds the shares there are, largest first, in the rows' colours.
    stack = mixture[1]["answer"]["stack"]
    assert [r["label"] for r in stack] == ["eur"]
    fine = view[FINE_POPULATION.id]["people"]
    by_label = [{r["label"]: r["colour"] for g in p["answer"]["regions"] for r in g["rows"]} for p in fine]
    shared = set(by_label[0]) & set(by_label[1])
    assert shared and all(by_label[0][x] == by_label[1][x] for x in shared)


def test_a_fine_answer_leads_with_the_broad_group_and_says_when_a_genome_is_not_close(two_people) -> None:
    fine = next(m for m in ancestry_models_view(two_people) if m["id"] == FINE_POPULATION.id)["people"]
    anton, livia = fine[0]["answer"], fine[1]["answer"]
    assert (anton["lead"], anton["muted"]) == ("not_close", True)
    assert (livia["lead"], livia["muted"]) == ("closest", False)
    assert anton["broad"] == "European" and anton["note"] == NOT_CLOSE_NOTE
    assert anton["fine"] and livia["fine"] and anton["panel_size"] == len(FINE_POPULATION.groups)
    assert [g["name"] for g in livia["regions"]] == ["European"] and livia["regions"][0]["words"] == "95 %"


def test_a_close_genome_with_one_listed_population_still_has_it_in_the_details(two_people) -> None:
    only = next(g.id for g in FINE_POPULATION.groups if g.region == "EUR")
    _store(two_people[1][1], FINE_POPULATION.id, _fine([(only, 0.97)], close=True))
    fine = next(m for m in ancestry_models_view(two_people) if m["id"] == FINE_POPULATION.id)["people"]
    assert fine[1]["answer"]["show_list"] and [r["label"] for g in fine[1]["answer"]["regions"] for r in g["rows"]] == [only]


def test_a_share_under_one_percent_is_set_apart_and_every_share_is_kept(two_people) -> None:
    mixture = next(m for m in ancestry_models_view(two_people) if m["id"] == GNOMAD_MIXTURE.id)["people"]
    for person, stored in zip(mixture, ({"nfe": 0.78, "fin": 0.17, "asj": 0.05, "eas": 0.0},
                                        {"nfe": 0.62, "asj": 0.24, "fin": 0.14, "eas": 0.0})):
        a = person["answer"]
        assert {r["label"] for r in a["rows"] + a["small"]} == {"eur", "eas"}
        assert {r["label"]: r["share"] for r in a["parts"]} == {g: x for g, x in stored.items() if g != "eas"}
        assert all(r["share"] >= 0.01 for r in a["rows"]) and all(r["share"] < 0.01 for r in a["small"])
        assert [r["label"] for r in a["small"]] == ["eas"]


def test_the_european_groups_are_one_share_with_the_three_folded_and_other_shares_untouched() -> None:
    """The fit read a Romanian as 24 % "Ashkenazi" and a Ukrainian as 17 % "Finnish" (Anton, 2026-12-25)."""
    row = lambda group, share: {"group": group, "name": group, "share": share, "low": 0.1, "high": 0.2}
    merged, parts = ancestry_report.merged_shares([row("mid", 0.09), row("asj", 0.24), row("nfe", 0.62), row("fin", 0.05)])
    assert [r["group"] for r in merged] == ["eur", "mid"] and merged[0]["share"] == pytest.approx(0.91)
    assert merged[0]["low"] is None and merged[1]["low"] == 0.1          # the parts' ranges do not add up to one
    assert [r["group"] for r in parts] == ["nfe", "asj", "fin"]
    ancient = [row("steppe", 0.4), row("farmer", 0.6)]                    # a model without these groups is left alone
    assert ancestry_report.merged_shares(ancient) == (ancient[::-1], [])


@pytest.mark.parametrize(("name", "short"), [
    ("North-western European (Utah residents of northern and western European ancestry)", "North-western European"),
    ("Tuscan in Italy (1000 Genomes and HGDP)", "Tuscan in Italy"),
    ("like gnomAD's Finnish group", "like gnomAD's Finnish group"),
    ("(bracket first)", "(bracket first)"),
    ("Ōkinawan in Japan (HGDP)", "Ōkinawan in Japan"),
])
def test_a_long_name_is_shortened_before_its_bracket(name: str, short: str) -> None:
    assert short_name(FINE_POPULATION, "not-a-listed-group", name) == short


@pytest.mark.parametrize(("distance", "words"), [
    (6.0, "within the panel's range"), (7.6, "just within the panel's range"), (7.7, "just within the panel's range"),
    (7.9, "just beyond the panel's range"), (9.3, "beyond the panel's range"),
])
def test_a_near_distance_reads_as_near(distance: float, words: str) -> None:
    assert distance_words(distance, 7.7) == words


def test_the_gauge_marks_the_limit_and_clamps_a_far_dot() -> None:
    near, far = distance_gauge(7.6, 7.7), distance_gauge(30.0, 7.7)
    assert near["limit_at"] == far["limit_at"] == round(100 / 1.5, 1)
    assert near["dot_at"] < near["limit_at"] and not near["beyond"]
    assert far["dot_at"] == 100.0 and far["beyond"]
    assert distance_gauge(None, 7.7) is None and distance_gauge(5.0, None) is None


def test_a_model_s_text_folds_under_one_visible_sentence(two_people) -> None:
    for m in ancestry_models_view(two_people):
        model = MODELS[m["id"]]
        assert m["headline"] == model.caveats[0]
        assert m["other_caveats"] == list(model.caveats[1:])
    html = _page(ancestry_models=ancestry_models_view(two_people))
    section = html[html.index('id="ancestry"'):]
    for model in MODELS.values():
        visible = f'<p class="anc-headline">{escape(model.caveats[0])}</p>'
        assert section.count(visible) == 1
        # Every other caveat sits after the visible line, inside the fold.
        start = section.index(visible)
        fold = section[start:section.index("</details>", start)]
        assert "How this model works and its limits" in fold
        assert all(str(escape(c)) in fold for c in model.caveats[1:])
    # Outside its fold the mixture's line is said once, above the people, never again in a person's block.
    mixture = section[section.index(f'<p class="anc-headline">{escape(GNOMAD_MIXTURE.caveats[0])}</p>'):]
    people = mixture[mixture.index("</details>"):]
    assert str(escape(GNOMAD_MIXTURE.caveats[0])) not in people


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.inside, self.depth, self.text = False, 0, []

    def handle_starttag(self, tag, attrs):
        if tag == "section" and ("id", "ancestry") in attrs:
            self.inside = True
        if self.inside and tag == "section":
            self.depth += 1

    def handle_endtag(self, tag):
        if self.inside and tag == "section":
            self.depth -= 1
            self.inside = self.depth > 0

    def handle_data(self, data):
        if self.inside:
            self.text.append(data)


def _page(**context) -> str:
    ctx = {"report_title": "R", "report_description": "", "preview_row_limit": 10, "user_name": "t", "sample_name": "s",
           "longevity": None, "other_modules": [], "pgx_modules": [], "credits": [], "module_provenance": [],
           "module_exclusions": [], "module_display_names": {}, "umami_script_tag": ""}
    ctx.update(context)
    return report_environment().get_template("longevity_report.html.j2").render(**ctx)


def test_the_page_shows_each_person_s_answer_in_its_colours(two_people) -> None:
    html = _page(ancestry_models=ancestry_models_view(two_people))
    parser = _Text()
    parser.feed(html)
    text = " ".join(" ".join(parser.text).split())
    assert 'data-tab-label="Ancestry"' in html
    assert "Good enough for polygenic scores." in text and "Not a match for commercial ancestry services" in text
    assert "Broad group: European . This model cannot say more" in text.replace("European.", "European .")
    # No population stands outside the closed Technical details, for the close genome as for the other.
    outside = re.sub(r"<summary>Technical details</summary>.*?Positions read", "", html, flags=re.S)
    assert html.count("<summary>Technical details</summary>") == 2
    for share in (0.92, 0.89):
        assert percent_words(share) in html and percent_words(share) not in outside
    assert "Closest in the panel:" not in text and f"Nearest of the panel's {len(FINE_POPULATION.groups)} populations" in text.replace("&#39;", "'")
    assert text.count("A share is like a group, never evidence of that ancestry.") == 2
    assert percent_words(0.78) in text and percent_words(0.24) in text
    assert f"background: {PALETTE[0]}" in html and 'class="anc-stack"' in html
    assert "Not computed for this file yet" in text
    for name in ("Anton", "Livia"):
        assert f'data-person="{name}"' in html


def test_a_page_without_answers_has_no_ancestry_section() -> None:
    assert 'id="ancestry"' not in _page(ancestry_models=[])
    assert 'id="ancestry"' not in _page()


def test_a_sample_of_another_species_is_said_to_be_not_assessed(two_people) -> None:
    people = [two_people[0], ("Rex", two_people[1][1], "Dog (Canis lupus familiaris)")]
    rex = [m["people"][1] for m in ancestry_models_view(people)]
    assert {p["status"] for p in rex} == {"not_assessed"} and all(p["reason"] for p in rex)
