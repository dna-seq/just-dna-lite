"""The report's *Ages and risks* tab (`annotation/age_risk.py`) and the optional birth date behind its dotted line."""

import re
import json
import math
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import polars as pl
import pytest
from pydantic import ValidationError

from just_dna_pipelines.annotation import age_risk, report_logic
from just_dna_pipelines.annotation.age_risk import AXIS_END, GROUPS, age_on, ages_view, condition_ages, known_sexes, place, strongest
from just_dna_pipelines.annotation.report_logic import apply_effect_bars, report_environment
from just_dna_pipelines.annotation.restoration import VCF_FACET_NAME
from just_dna_pipelines.annotation.sample_sex import SexReading
from just_dna_pipelines.lite_mcp.samples import SampleDetailsChange

TODAY = date(2026, 12, 28)


def row(trait: str, size: float, genotype: str, unit: str = "odds ratio per copy of the effect allele", **more: object) -> dict:
    return {"trait_efo_id": trait, "gene": "GENE", "rsid": "rs1", "genotype_str": genotype, "effect_allele": "T",
            "effect_copies": genotype.split("/").count("T"), "effect_size": size, "effect_measure": "OR",
            "effect_unit": unit, "direction": "risk", "studies": [], **more}


def module(*rows: dict, name: str = "clots") -> dict:
    variants = list(rows)
    apply_effect_bars(variants)
    return {"module_name": name, "display_name": name.title(), "variants": variants}


def test_each_ontology_term_names_one_condition_and_the_ages_are_in_order() -> None:
    terms = [t for c in condition_ages() for t in c.trait_ids]
    assert len(terms) == len(set(terms))
    assert {c.source for c in condition_ages()} == set(GROUPS)
    for c in condition_ages():
        if c.source == "england":
            assert 0 <= c.age_q1 <= c.age_median <= c.age_q3 <= AXIS_END, c.condition
            assert c.finland_women is None and c.finland_men is None, "two countries' ages are never mixed in a row"
        else:
            assert c.per_100000 is None and c.age_q1 is None, c.condition
    assert [c.order for c in condition_ages()] == sorted(c.order for c in condition_ages())


@pytest.mark.parametrize(("born", "age"), [
    ("2000-12-28", 26), ("2000-12-29", 25), ("2000-02-29", 26), ("", None), ("not a date", None), ("2027-01-01", None)])
def test_age_is_counted_in_whole_years(born: str, age: int | None) -> None:
    assert age_on(born, TODAY) == age


def test_a_place_never_leaves_the_axis() -> None:
    assert (place(-3), place(0), place(AXIS_END), place(104)) == (0, 0, 100, 100)


def test_a_figure_for_carriers_is_not_multiplied_and_a_per_copy_one_is() -> None:
    carrier = module(row("EFO_0004286", 4.2, "C/T", "odds ratio for carriers of one copy"))["variants"]
    assert strongest([{**v, "module_name": "m", "module_title": "M"} for v in carrier])["effect"] == pytest.approx(math.log(4.2))
    two = module(row("EFO_0004286", 1.3, "T/T"))["variants"]
    assert strongest([{**v, "module_name": "m", "module_title": "M"} for v in two])["effect"] == pytest.approx(2 * math.log(1.3))


def test_the_strongest_raising_variant_is_shown_and_each_absence_says_what_it_is() -> None:
    strong, weak = row("MONDO_0005277", 1.5, "C/T", rsid="rs_strong"), row("MONDO_0005277", 1.1, "T/T", rsid="rs_weak")
    lowering = row("MONDO_0005346", 0.8, "T/T")
    unstated = row("MONDO_0011438", 1.9, "T/T", "odds ratio; the dosage model is not stated")
    flagged = row("MONDO_0005012", 9.0, "T/T", no_bar="strand_unconfirmed")
    view = ages_view([("A", [module(weak, strong, lowering, unstated, flagged)], "")], TODAY)
    cells = {r["condition"]: r["cells"][0] for r in view["rows"]}
    assert cells["Migraine"]["status"] == "shown" and cells["Migraine"]["rsid"] == "rs_strong"
    assert cells["Gallstones"]["status"] == "none"
    assert cells["Acne"]["status"] == "not_stated"
    assert cells["Melanoma"]["status"] != "shown"
    assert "Glaucoma" not in cells


def test_one_condition_alone_makes_no_tab() -> None:
    assert ages_view([("A", [module(row("MONDO_0005277", 1.5, "C/T"))], "1990-01-01")], TODAY) is None


def render(people: list[tuple[str, list[dict], str]], labels: list[str] | None, sexes: list[str] | None = None) -> str:
    return report_environment().get_template("ages_section.html.j2").render(
        ages=ages_view(people, TODAY, sexes=sexes), comparison_labels=labels,
        module_icon_svg=lambda icon: "")


def test_a_condition_without_england_s_age_stays_and_names_its_source() -> None:
    """Anton, 2026-12-28: "all conditions should be visible on the figure, not only top"."""
    rows = [row("MONDO_0005277", 1.5, "C/T"), row("MONDO_0006629", 1.2, "C/T"), row("MONDO_0005315", 1.1, "C/T")]
    view = ages_view([("A", [module(*rows)], "")], TODAY)
    assert [(g["source"], [r["condition"] for r in g["rows"]]) for g in view["groups"]] == [
        ("england", ["Migraine"]), ("finland", ["Osteoarthritis of the hip"]), ("none", ["Breaking any bone"])]
    page = render([("Ana", [module(*rows)], "")], None)
    hip, bone = (page[page.index(f'data-condition="{name}"'):] for name in ("Osteoarthritis of the hip", "Breaking any bone"))
    assert "Middle age in Finland: women 68, men 65" in hip and 'class="ages-half"' not in hip
    assert "no age found" in bone and "ages-sex" not in bone and "risteys" in page
    assert 'data-topic="Ages from Finland"' in page, "the tab's list of topics names the group, without its explanation"
    england = render([("Ana", [module(rows[0], row("MONDO_0005346", 1.3, "C/T"))], "")], None)
    assert "ages-group" not in england and "Risteys" not in england


def test_every_condition_with_a_result_is_a_row() -> None:
    rows = [row(sorted(c.trait_ids)[0], 1.2, "C/T") for c in condition_ages()]
    page = render([("Ana", [module(*rows)], "")], None)
    assert page.count("data-condition=") == len(condition_ages())


def test_the_page_shows_ages_and_never_a_birth_date() -> None:
    mods = [module(row("MONDO_0005277", 1.5, "C/T"), row("EFO_0004286", 4.2, "C/T", "odds ratio for carriers of one copy"))]
    page = render([("Ana", mods, "1990-03-04"), ("Bo", mods, ""), ("Cy", mods, "1950-01-01")], ["Ana", "Bo", "Cy"])
    read = re.sub(r'<[^>]+>', '', page).replace('&nbsp;', ' ')
    assert "Ana, 36" in read and "Cy, 76" in read and "Bo, " not in page
    assert "1990" not in page and "1950" not in page
    assert "compared with carrying no copy" in page
    alone = render([("Ana", mods, "")], None)
    assert "ages-now" not in alone and "Add a birth date" in alone


def test_each_age_has_a_line_of_its_own_on_the_side_with_more_room() -> None:
    """Long names at 35 and 40 ran over the head of the column beside the axis (the cohort report of 30 December 2026)."""
    mods = [module(row("MONDO_0005277", 1.5, "C/T"), row("MONDO_0005346", 1.3, "C/T"))]
    people = [("Livia", mods, "1991-01-01"), ("Anton", mods, "1986-01-01"), ("Old", mods, "1940-01-01")]
    page = render(people, [p[0] for p in people])
    marks = re.findall(r'<em class="ages-now( before)?" style="--at: ([\d.]+)%; --row: (\d+)"><span>\w+</span>,&nbsp;\d+</em>', page)
    assert len(marks) == 3 and len({line for _, _, line in marks}) == 3
    assert all(bool(before) == (float(at) > 50) for before, at, _ in marks) and {before for before, _, _ in marks} == {"", " before"}


def test_each_variant_opens_its_own_row() -> None:
    """Every link went to the module's heading (the model reviewer, 2026-12-28)."""
    clot = row("EFO_0004286", 4.2, "C/T", "odds ratio for carriers of one copy", row_anchor="row-clots-a", row_target="risk-clots-1")
    migraine = row("MONDO_0005277", 1.5, "C/T", row_anchor="row-clots-b", row_target="row-clots-b")
    alone = render([("Ana", [module(clot, migraine)], "")], None)
    assert 'href="#risk-clots-1" onclick="revealRow(event, \'risk-clots-1\')"' in alone and 'href="#row-clots-b"' in alone
    assert "data-person" not in alone and 'href="#module-clots"' not in alone
    # In a comparison a person's own `row_target` is not an address of the page: only the comparison's is.
    people = [("Ana", [module(clot, migraine)], ""), ("Bo", [module(clot, migraine)], "")]
    view = ages_view(people, TODAY, {("clots", "row-clots-a"): "risk-clots-7"})
    page = report_environment().get_template("ages_section.html.j2").render(
        ages=view, comparison_labels=["Ana", "Bo"], module_icon_svg=lambda icon: "")
    assert page.count('href="#risk-clots-7"') == 2 and "risk-clots-1" not in page
    assert page.count('href="#module-clots"') == 2, "a row the comparison does not hold leads to the module"
    assert page.count('data-person="Bo"') == 2


def test_the_people_scroll_beside_the_row_s_own_columns() -> None:
    """Anton, 2026-12-28: the first columns stay and only the samples scroll."""
    mods = [module(row("MONDO_0005277", 1.5, "C/T"), row("EFO_0004286", 1.2, "C/T"))]
    page = render([(name, mods, "") for name in ("Ana", "Bo", "Cy")], ["Ana", "Bo", "Cy"])
    head, rows = page.index('class="ages-top"'), page.index('class="ages-scroll" tabindex="0"')
    assert head < page.index('class="ages-person"') < rows < page.index("data-condition=")
    assert page.count("<div") == page.count("</div>") and page.count("<span") == page.count("</span>")


@pytest.mark.parametrize("bad", ["04.03.1990", "1990-02-30", "1700-01-01", (date.today() + timedelta(days=1)).isoformat()])
def test_a_birth_date_that_is_no_past_day_is_refused(bad: str) -> None:
    with pytest.raises(ValidationError):
        SampleDetailsChange(birth_date=bad)


def test_a_birth_date_can_be_given_cleared_or_left_alone() -> None:
    assert SampleDetailsChange(birth_date=" 1990-03-04 ").birth_date == "1990-03-04"
    assert SampleDetailsChange(birth_date="").birth_date == ""
    assert SampleDetailsChange(sex="Female").birth_date is None


def test_a_condition_counted_in_one_sex_is_not_shown_as_the_other_s_result() -> None:
    prostate = next(c for c in condition_ages() if c.condition == "Prostate cancer")
    rows = [row(next(iter(prostate.trait_ids)), 1.4, "C/T"), row("MONDO_0005277", 1.5, "C/T"), row("MONDO_0005346", 1.2, "C/T")]
    people = [("A", [module(*rows)], ""), ("B", [module(*rows)], ""), ("C", [module(*rows)], "")]
    view = ages_view(people, TODAY, sexes=["male", "female", ""])
    cells = {r["condition"]: [c["status"] for c in r["cells"]] for r in view["rows"]}
    assert cells["Prostate cancer"] == ["shown", "other_sex", "shown"], "an unknown sex keeps the result"
    assert cells["Migraine"] == ["shown"] * 3
    assert "Prostate cancer" not in [r["condition"] for r in ages_view(people[1:2], TODAY, sexes=["female"])["rows"]]
    page = render(people, ["A", "B", "C"], ["male", "female", ""])
    assert page.count("does not apply: men only") == 1


def test_a_saved_sex_comes_before_the_genome_s(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folders = [tmp_path / name for name in ("given", "other_word", "read", "no_file")]
    for folder in folders[:3]:
        folder.mkdir()
        pl.DataFrame({c: ["1"] for c in ("chrom", "start", "ref", "alt", "GT", "DP")}).write_parquet(folder / "user_vcf_normalized.parquet")
        (folder / VCF_FACET_NAME).write_text("{}", encoding="utf-8")
    monkeypatch.setattr(age_risk, "read_sex", lambda normalized, facet: SexReading(sex="Male"))
    details = SimpleNamespace(
        sample_id_of=lambda folder: folder.name,
        read_details_many=lambda ids: {i: SimpleNamespace(sex={"given": "Female", "other_word": "Other"}.get(i)) for i in ids})
    assert known_sexes(folders, details) == ["female", "", "male", ""]


#: Runs the page's own `scrollTogether` on two strips whose places can be set and whose scroll events are sent by hand,
#: as a browser sends them after the place moved. The heads' strip may be able to go less far than the rows'.
_SCROLL_JS = """
const strip = (max) => { let at = 0; const heard = []; return { get scrollLeft() { return at; },
  set scrollLeft(v) { const to = Math.min(max, Math.max(0, v)); if (to !== at) { at = to; queue.push(heard); } },
  scrollWidth: 1000, clientWidth: 400, firstChild: {style: {}}, addEventListener(kind, f) { heard.push(f); } }; };
const queue = [], settle = () => { for (let n = 0; queue.length; n++) { if (n > 50) throw new Error("the strips never come to rest"); queue.shift().forEach(f => f()); } };
const input = JSON.parse(require("fs").readFileSync(0, "utf8"));
const rows = strip(600), heads = strip(input.heads_max), bar = strip(600);
eval(input.script + "; scrollTogether(rows, heads, bar, () => {}, {});");
const seen = [];
for (const [part, to] of input.moves) { ({rows, heads, bar})[part].scrollLeft = to; settle(); seen.push([heads.scrollLeft, rows.scrollLeft, bar.scrollLeft]); }
console.log(JSON.stringify(seen));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node to run the report's script")
@pytest.mark.parametrize(("heads_max", "moves", "seen"), [
    (600, [("heads", 220), ("rows", 300), ("heads", 0), ("bar", 90)], [[220] * 3, [300] * 3, [0] * 3, [90] * 3]),
    (590, [("rows", 600), ("bar", 500)], [[590, 600, 600], [500] * 3]),
])
def test_the_names_and_their_columns_move_together(heads_max: int, moves: list, seen: list) -> None:
    """The browser's own search moves the names' strip alone; the rows stayed, 220 px off (2026-12-29)."""
    page = (Path(report_logic.__file__).parent / "templates" / "longevity_report.html.j2").read_text(encoding="utf-8")
    script = page[page.index("function scrollTogether("):]
    script = script[:script.index("\n}\n") + 2]
    run = subprocess.run(["node", "-e", _SCROLL_JS], input=json.dumps({"script": script, "heads_max": heads_max, "moves": moves}),
                         capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    assert json.loads(run.stdout) == seen
