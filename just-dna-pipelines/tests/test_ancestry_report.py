"""The ancestry models' stored answers in a report (`annotation/ancestry_report.py`, `ancestry_section.html.j2`;
Anton, 2026-12-24: "Do you also add ancestry to the report html?"). Answers are written with the store's own
`write_record`, keyed on a normalized file made for the test, and read back through the API's reader."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

import pytest
from markupsafe import escape

from just_dna_pipelines.ancestry import results
from just_dna_pipelines.annotation import ancestry_report
from just_dna_pipelines.ancestry.models import (
    ANCIENT_MIXTURE,
    EUROPEAN_GROUP_READINGS,
    EUROPEAN_POPULATION,
    FINE_POPULATION,
    GNOMAD_MIXTURE,
    MIXTURE_READING,
    MODELS,
    NEANDERTHAL_COMPARISON,
    NEANDERTHAL_READING,
    NEANDERTHAL_SHARE,
    SUPERPOPULATION,
)
from just_dna_pipelines.ancestry.results import ModelRecord, normalized_key, write_record
from just_dna_pipelines.annotation.ancestry_report import (
    PALETTE,
    ancestry_cards,
    ancestry_models_view,
    distance_words,
    NOT_CLOSE_NOTE,
    percent_words,
    short_name,
)
from just_dna_pipelines.annotation.ancestry_words import PLACED, PLAIN, TESTED
from just_dna_pipelines.annotation.report_check import parse_html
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
    colour = [{r["label"]: r["colour"] for r in p["answer"]["rows"]} for p in mixture]
    # The three European groups are one row, first in the ranking; a share of nothing is grey.
    assert colour[0]["eur"] == colour[1]["eur"] == PALETTE[0]
    assert colour[0]["eas"] == colour[1]["eas"] != PALETTE[1]
    by_label = [{r["label"]: r["colour"] for r in p["answer"]["rows"]} for p in view[FINE_POPULATION.id]["people"]]
    shared = set(by_label[0]) & set(by_label[1])
    assert shared and all(by_label[0][x] == by_label[1][x] for x in shared)


def test_a_mixtures_groups_stand_in_one_order_for_everyone(two_people) -> None:
    """Anton, 2026-12-25, of the ancient mixture: "why red is first in livia and second in anton"."""
    _store(two_people[0][1], GNOMAD_MIXTURE.id, _mixture({"nfe": 0.40, "eas": 0.44, "afr": 0.16}))
    _store(two_people[1][1], GNOMAD_MIXTURE.id, _mixture({"nfe": 0.50, "eas": 0.42, "afr": 0.08}))
    people = next(m for m in ancestry_models_view(two_people) if m["id"] == GNOMAD_MIXTURE.id)["people"]
    for person in people:
        rows = [r for r in person["answer"]["rows"] if not r["part"]]
        assert [r["label"] for r in rows] == ["eur", "eas", "afr"]
        assert [r["colour"] for r in rows] == list(PALETTE[:3])


def test_a_genome_far_from_the_panel_is_told_so_once_and_only_in_the_fold(two_people) -> None:
    fine = next(m for m in ancestry_models_view(two_people) if m["id"] == FINE_POPULATION.id)
    assert [p["answer"]["uncertain"] for p in fine["people"]] == [True, False]
    assert fine["said"] == [NOT_CLOSE_NOTE]
    in_sight, fold = _sight_and_fold(_page(ancestry_models=ancestry_models_view(two_people)))
    assert str(escape(NOT_CLOSE_NOTE)) in fold and str(escape(NOT_CLOSE_NOTE)) not in in_sight


def test_every_share_is_in_the_fold_s_table(two_people) -> None:
    mixture = next(m for m in ancestry_models_view(two_people) if m["id"] == GNOMAD_MIXTURE.id)
    stored = ({"nfe": 0.78, "fin": 0.17, "asj": 0.05, "eas": 0.0}, {"nfe": 0.62, "asj": 0.24, "fin": 0.14, "eas": 0.0})
    for person, shares in zip(mixture["people"], stored):
        rows = person["answer"]["rows"]
        assert {r["label"]: r["share"] for r in rows if r["part"]} == {g: x for g, x in shares.items() if g != "eas"}
        assert [r["label"] for r in rows if not r["part"]] == ["eur", "eas"]
    name = {g.id: g.name for g in GNOMAD_MIXTURE.groups}
    table = {line["head"]: line["cells"] for line in mixture["table"]}
    for group in stored[0]:
        assert table[name[group]] == [percent_words(shares[group]) for shares in stored]
    assert table["Positions used"] == ["95 of 100"] * 2 and table["Computed"] == ["2026-12-24"] * 2


def test_the_european_groups_are_one_share_with_the_three_folded_and_other_shares_untouched() -> None:
    """The fit read a Romanian as 24 % "Ashkenazi" and a Ukrainian as 17 % "Finnish" (Anton, 2026-12-25)."""
    row = lambda group, share: {"group": group, "name": group, "share": share, "low": 0.1, "high": 0.2}
    merged, parts = ancestry_report.merged_shares([row("mid", 0.09), row("asj", 0.24), row("nfe", 0.62), row("fin", 0.05)])
    assert [r["group"] for r in merged] == ["eur", "mid"] and merged[0]["share"] == pytest.approx(0.91)
    assert merged[0]["low"] is None and merged[1]["low"] == 0.1          # the parts' ranges do not add up to one
    assert [r["group"] for r in parts] == ["nfe", "asj", "fin"]
    ancient = [row("steppe", 0.4), row("farmer", 0.6)]                    # a model without these groups is left alone
    assert ancestry_report.merged_shares(ancient) == (ancient[::-1], [])
    assert set(ancestry_report.EUROPEAN_GROUPS) == {g.id for g in GNOMAD_MIXTURE.groups if g.region == "EUR"} == {"nfe", "fin", "asj"}


def test_the_european_share_and_its_range_are_the_result_s_own_coarse_shares_when_it_has_them(tmp_path: Path) -> None:
    """One source of the sum: the backend's `coarse_shares`, whose range comes from the bootstrap draws summed per
    draw. The numbers here are made so that the page's own summing would say otherwise (0.91 with no range), which is
    what a result stored without the field still gets."""
    row = lambda group, share, low, high: {"group": group, "name": f"like gnomAD's {group} group", "share": share, "low": low, "high": high}
    shares = [row("nfe", 0.62, 0.55, 0.70), row("asj", 0.24, 0.17, 0.30), row("mid", 0.09, 0.05, 0.13), row("fin", 0.05, 0.01, 0.09)]
    coarse = [{"id": "EUR", "name": "the backend's long name", "short_name": "European", "share": 0.9, "low": 0.88,
               "high": 0.93, "members": ["asj", "fin", "nfe"]},
              {"id": "mid", "name": "like gnomAD's mid group", "short_name": "Middle Eastern", "share": 0.09, "low": 0.05,
               "high": 0.13, "members": ["mid"]}]
    merged, parts = ancestry_report.merged_shares(shares, coarse)
    assert [(r["group"], r["share"], r["low"], r["high"]) for r in merged] == [("eur", 0.9, 0.88, 0.93), ("mid", 0.09, 0.05, 0.13)]
    assert merged[0]["name"] == "like gnomAD's European groups together" and merged[0]["short"] == "European"
    assert merged[1] is shares[2] and [r["group"] for r in parts] == ["nfe", "asj", "fin"]  # the parts are the result's rows
    alone, _ = ancestry_report.merged_shares(shares)  # stored before the field existed: summed here, no range
    assert (alone[0]["group"], alone[0]["low"]) == ("eur", None) and alone[0]["share"] == pytest.approx(0.91)

    with_field, without = _sample(tmp_path, "new"), _sample(tmp_path, "old")
    stored = {**_mixture({}), "shares": shares, "reading": MIXTURE_READING}
    _store(with_field, GNOMAD_MIXTURE.id, {**stored, "coarse_shares": coarse})
    _store(without, GNOMAD_MIXTURE.id, stored)
    people = {p["label"]: p["answer"] for p in next(
        m for m in ancestry_models_view([("New", with_field, None), ("Old", without, None)]) if m["id"] == GNOMAD_MIXTURE.id)["people"]}
    new, old = people["New"]["rows"][0], people["Old"]["rows"][0]
    assert (new["label"], new["share"], new["interval"]) == ("eur", 0.9, "88 % to 93 %")
    assert (old["label"], old["interval"]) == ("eur", "") and old["share"] == pytest.approx(0.91)
    assert new["colour"] == old["colour"] == PALETTE[0]  # one row, one colour, whichever way it was summed
    assert [r["label"] for r in people["New"]["rows"] if r["part"]] == [r["label"] for r in people["Old"]["rows"] if r["part"]] == ["nfe", "asj", "fin"]
    html = _page(ancestry_models=ancestry_models_view([("New", with_field, None)]))
    assert "(88 % to 93 %)" in html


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


def _sight_and_fold(html: str) -> tuple[str, str]:
    """The Ancestry section's HTML outside its one fold, and the fold's."""
    section = html[html.index('id="ancestry"'):]
    section = section[:section.index("</section>")]
    assert section.count("<details") == 1 and "<details open" not in section
    start, end = section.index("<details"), section.index("</details>")
    return section[:start] + section[end:], section[start:end]


def _words(html: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


def _european(ranked: list[tuple[str, float]], words: str) -> dict:
    name = {g.id: g.name for g in EUROPEAN_POPULATION.groups}
    return {"ranked": [{"label": g, "name": name[g], "probability": p} for g, p in ranked], "broad_group": "EUR",
            "broad_group_name": "European", "distance": None, "close_to_panel": None, "confidence_words": words,
            "reading": f"Closest to {name[ranked[0][0]]}, and who else is.", "note": "",
            "sites": {"panel": 100, "used": 95, "observed": 40, "absent_read_as_reference": 55, "unusable": 5}}


@pytest.fixture()
def family(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, Path, None]]:
    """Two people with one strong answer, one with a weak one, one of another continent, one with no answer."""
    monkeypatch.setattr(results, "can_run", lambda model: True)
    people = [(label, _sample(tmp_path, label), None) for label in ("Dad", "Mom", "Livia", "Mei", "New")]
    ranked = {"Dad": ([("eastern_european", 0.98), ("Russian", 0.015)], "strong"),
              "Mom": ([("eastern_european", 0.93), ("CEU_GBR", 0.05)], "strong"),
              "Livia": ([("TSI", 0.69), ("eastern_european", 0.12), ("IBS", 0.04)], "weak")}
    for label, folder, _ in people[:4]:
        group = "EAS" if label == "Mei" else "EUR"
        _store(folder, SUPERPOPULATION.id, {"ranked": [{"label": group, "name": {"EAS": "East Asian", "EUR": "European"}[group],
                                                        "probability": 0.97}], "broad_group": group, "confident": True})
        if label in ranked:
            _store(folder, EUROPEAN_POPULATION.id, _european(*ranked[label]))
            _store(folder, ANCIENT_MIXTURE.id, {**_mixture({}), "reading": "Rough shares.", "shares": [
                {"group": g.id, "name": g.name, "share": x, "low": x - 0.03, "high": x + 0.03}
                for g, x in zip(ANCIENT_MIXTURE.groups, (0.16, 0.40, 0.44))]})
    return people


def test_a_card_holds_the_answer_and_its_bars_and_nothing_else(family) -> None:
    """Anton, 2026-12-28, of a tab repeating its explanations under each person: "Just give ancestry results and all
    small stuff will be hidden"."""
    cards = {c["label"]: c for c in ancestry_cards(ancestry_models_view(family))}
    assert [(c["answer"] or {}).get("short") for c in cards.values()] == [
        "Eastern European", "Eastern European", "Tuscan", "East Asian", None]
    assert [label for label, c in cards.items() if c["uncertain"]] == ["Livia"]
    assert [r["label"] for r in cards["Livia"]["rows"]] == ["TSI", "eastern_european"]     # 4 % is the fold's
    assert [r["label"] for r in cards["Dad"]["rows"]] == ["eastern_european"]
    assert not cards["Mei"]["ancient"] and len(cards["Dad"]["ancient"]) == 3

    in_sight, fold = _sight_and_fold(_page(ancestry_models=ancestry_models_view(family)))
    # The whole of what is in sight, word for word: a sentence or a number added there fails here.
    group, ancient = "Model: Nearest European reference group ", (
        "Ancient ancestry Steppe herders 44 % Early farmers 40 % Hunter-gatherers 16 % Model: Ancient sources of European ancestry")
    seen = _words(in_sight[in_sight.index("<h2>"):])
    assert seen == ("Ancestry Dad Eastern European, 98 % Eastern European 98 % " + group + ancient
                    + " Mom Eastern European, 93 % Eastern European 93 % North-western European 5 % " + group + ancient
                    + " Livia Tuscan, 69 % Uncertain Tuscan 69 % Eastern European 12 % " + group + ancient
                    + " Mei East Asian, 97 % East Asian 97 % Model: Continental group New No answer yet")
    assert "New: not computed for this file yet" in _words(fold)


def test_an_explanation_stands_once_however_many_people_share_it(family) -> None:
    html = _page(ancestry_models=ancestry_models_view(family))
    _, fold = _sight_and_fold(html)
    for model in MODELS.values():
        assert fold.count(f"<h3>{escape(model.title)}</h3>") == 1
        for text in PLAIN[model.id]:
            assert html.count(str(escape(text))) == fold.count(str(escape(text))) == 1


def test_every_answer_in_sight_names_a_model_the_fold_explains(family) -> None:
    """Anton, 2026-12-28: "if we have several models of ancestry we have to specify from which model each data comes from"."""
    in_sight, fold = _sight_and_fold(_page(ancestry_models=ancestry_models_view(family)))
    named = [_words(x).removeprefix("Model: ") for x in re.findall(r'<p class="anc-source">.*?</p>', in_sight)]
    european, ancient, continental = EUROPEAN_POPULATION.title, ANCIENT_MIXTURE.title, SUPERPOPULATION.title
    assert named == [european, ancient] * 3 + [continental]
    assert in_sight.count("<ol") == len(named) and all(f"<h3>{escape(m)}</h3>" in fold for m in named)


def test_who_else_gets_an_answer_is_a_table_for_the_answers_given_here(family) -> None:
    european = next(m for m in ancestry_models_view(family) if m["id"] == EUROPEAN_POPULATION.id)
    assert [p["group"] for p in european["placed"]] == ["Eastern European", "Tuscan"]
    _, fold = _sight_and_fold(_page(ancestry_models=ancestry_models_view(family)))
    assert "Russians 51 49" in _words(fold) and "Greeks 36 36" in _words(fold) and "Norwegians" not in fold


def test_the_fold_s_sentences_hold_one_number_at_most_and_its_figures_are_the_registry_s() -> None:
    """Anton, 2026-12-28, of a paragraph full of counts: "if it is numbers we visualize, if it is text it should be nice
    and clear". Each figure of the tables stands in the model's own account."""
    assert set(PLAIN) == set(TESTED) == set(MODELS) and set(PLACED) <= {g.id for g in EUROPEAN_POPULATION.groups}
    for model in MODELS.values():
        for sentence in re.split(r"(?<=[.])\s+", " ".join(PLAIN[model.id])):
            assert len(re.findall(r"\d+", sentence)) <= 1, sentence
        account = " ".join((*model.details.model_dump().values(), *model.caveats))
        for _, people, result in TESTED[model.id]:
            for figure in re.findall(r"[\d.,]*\d", f"{people} {result}"):
                assert figure in account, (model.id, figure)
    account = " ".join((*EUROPEAN_POPULATION.details.model_dump().values(), *EUROPEAN_POPULATION.caveats,
                        *EUROPEAN_GROUP_READINGS.values()))
    for group, rows in PLACED.items():
        for people, tested, placed in rows:
            assert 0 < placed <= tested and re.search(rf"\b{tested}\b", account) and re.search(rf"\b{placed}\b", account), people


def test_one_person_s_card_does_not_name_them(family) -> None:
    in_sight, _ = _sight_and_fold(_page(ancestry_models=ancestry_models_view(family[:1])))
    assert "<h3>" not in in_sight and "Eastern European, 98 %" in in_sight


def test_a_stale_answer_says_whether_the_file_or_the_model_changed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = _sample(tmp_path, "anton")
    _store(folder, GNOMAD_MIXTURE.id, _mixture({"nfe": 1.0}))
    people = [("Anton", folder, None)]
    assert "Run it again" not in _page(ancestry_models=ancestry_models_view(people))
    monkeypatch.setitem(MODELS, GNOMAD_MIXTURE.id, GNOMAD_MIXTURE.model_copy(update={"version": GNOMAD_MIXTURE.version + 1}))
    newer_model = _page(ancestry_models=ancestry_models_view(people))
    assert "the model has changed since this was computed" in newer_model and "this file last changed" not in newer_model
    (folder / NORMALIZED_PARQUET_NAME).write_bytes(b"PAR1 normalized again PAR1")
    newer_file = _page(ancestry_models=ancestry_models_view(people))  # a new file is said first, whatever the model
    assert "computed before this file last changed" in newer_file and "the model has changed" not in newer_file


def _page(**context) -> str:
    ctx = {"report_title": "R", "report_description": "", "preview_row_limit": 10, "user_name": "t", "sample_name": "s",
           "longevity": None, "other_modules": [], "pgx_modules": [], "credits": [], "module_provenance": [],
           "module_exclusions": [], "module_display_names": {}}
    ctx.update(context)
    return report_environment().get_template("longevity_report.html.j2").render(**ctx)


def test_a_stale_answer_says_so_on_its_card(family) -> None:
    (family[0][1] / NORMALIZED_PARQUET_NAME).write_bytes(b"PAR1 normalized again PAR1")
    cards = ancestry_cards(ancestry_models_view(family))
    assert [c["label"] for c in cards if c["stale"]] == ["Dad"]
    in_sight, _ = _sight_and_fold(_page(ancestry_models=ancestry_models_view(family)))
    assert in_sight.count("Out of date: run it again") == 1


def test_every_ancestry_table_is_cards_on_a_phone(family) -> None:
    """At 390 px all six tables of a seven-person page ran to 677 px: the script that makes cards did not ask for them
    (the model reviewer, 2027-01-01)."""
    html = _page(ancestry_models=ancestry_models_view(family))
    (section,) = [n for n in parse_html(html).find_all("section") if n.attrs.get("id") == "ancestry"]
    tables = section.find_all("table")
    assert tables and all("anc-table" in (t.parent.attrs.get("class") or "").split() and t.find_all("thead") for t in tables)
    (asked,) = re.findall(r'const PHONE_CARD_TABLES = "([^"]+)"', html)
    assert ".anc-table table" in asked.split(", ")


def test_a_page_without_answers_has_no_ancestry_section() -> None:
    assert 'id="ancestry"' not in _page(ancestry_models=[])
    assert 'id="ancestry"' not in _page()


def test_a_sample_of_another_species_is_said_to_be_not_assessed(two_people) -> None:
    people = [two_people[0], ("Rex", two_people[1][1], "Dog (Canis lupus familiaris)")]
    rex = [m["people"][1] for m in ancestry_models_view(people)]
    assert {p["status"] for p in rex} == {"not_assessed"} and all(p["reason"] for p in rex)


def _share(share: float, low: float, high: float) -> dict:
    return {"share": share, "low": low, "high": high, "error": round((high - low) / 3.92, 4),
            "comparison": [{"name": n, "people": k, "share": s} for n, k, s in NEANDERTHAL_COMPARISON],
            "markers": {"in_table": 100, "used": 95, "called": 60, "restored": 35, "absent": 5, "unreadable": 0},
            "reading": NEANDERTHAL_READING, "note": ""}


def test_the_neanderthal_share_is_in_the_fold_with_its_range_and_the_groups_averages(family) -> None:
    _store(family[0][1], NEANDERTHAL_SHARE.id, _share(0.0177, 0.0109, 0.0245))
    _store(family[1][1], NEANDERTHAL_SHARE.id, _share(0.0209, 0.0144, 0.0274))
    in_sight, fold = _sight_and_fold(_page(ancestry_models=ancestry_models_view(family)))
    assert "Neanderthal" not in in_sight and "1.8 % (1.1 to 2.5 %)" in fold and "2.1 % (1.4 to 2.7 %)" in fold
    assert all(f"{name} {people} {ancestry_report.tenths_words(mean)} %" in _words(fold) for name, people, mean in NEANDERTHAL_COMPARISON)


def test_a_model_whose_files_are_not_here_says_so_in_the_fold(two_people, monkeypatch: pytest.MonkeyPatch) -> None:
    # The test's own word on whether the model's file is here, never this machine's cache.
    monkeypatch.setattr(results, "is_installed", lambda model: False)
    monkeypatch.setattr(results, "not_installed_reason", lambda model: f"{model.title} is not installed on this machine")
    in_sight, fold = _sight_and_fold(_page(ancestry_models=ancestry_models_view(two_people)))
    assert "Neanderthal share is not installed on this machine" in fold and "not installed" not in in_sight


@pytest.mark.parametrize(("x", "words"), [(0.0177, "1.8"), (0.0125, "1.3"), (0.0009, "0.1"), (0.0, "0.0"), (0.0739, "7.4")])
def test_a_small_share_is_rounded_as_the_tab_rounds_it(x: float, words: str) -> None:
    assert ancestry_report.tenths_words(x) == words
