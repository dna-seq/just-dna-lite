"""A comparison's At a glance: one record per finding, every person's result kept (Anton, 2026-12-27)."""

import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

from just_dna_pipelines.annotation import report_logic
from just_dna_pipelines.annotation.glance_findings import CONDITIONS_SHOWN, _short_label, glance_findings, glance_table
from just_dna_pipelines.annotation.report_logic import inheritance_label, inheritance_of

KINDS = ("clinvar", "strong", "inferred_strong", "drugs", "inferred_drugs", "phenotype_calls", "inferred_calls",
         "phenotype_undecided", "phenotype_unapplied")


def _clinvar(rsid: str, conditions: list[str], zygosity: str = "het", stars: int = 0, module: str = "clinvar") -> dict:
    return {"gene": rsid.upper(), "rsid": rsid, "genotype_str": "C/T" if zygosity == "het" else "T/T", "zygosity": zygosity,
            "clin_sig_label": "Pathogenic", "conditions": conditions, "in_clinvar": True, "row": f"row-{rsid}",
            "review": {"stars": stars, "stars_text": "words"} if stars else None,
            "modules": [{"name": module, "display_name": module, "anchor": f"module-{module}"}],
            "inheritance": inheritance_label(inheritance_of(conditions), zygosity, conditions)}


def _strong(rsid: str, genotype: str, sentence: str, direction: str = "risk") -> dict:
    return {"gene": "G", "rsid": rsid, "genotype_str": genotype, "direction": direction, "sentence": sentence,
            "row": f"row-{rsid}", "modules": [{"name": "m", "display_name": "M", "anchor": "module-m"}]}


def _call(gene: str, headline: str, all_assumed: bool = False, assumed: int = 0) -> dict:
    return {"gene": gene, "headline": headline, "sentence": "You carry one copy.", "display_name": "PGX", "anchor": "module-pgx-0",
            "all_assumed": all_assumed, "assumed": assumed, "positions": 3, "from_chip": False}


def _drug(name: str, row: str = "") -> dict:
    return {"drug": name, "genes": ["VKORC1"], "gene_links": [{"gene": "VKORC1", "url": None}], "anchor": "module-d",
            "drug_anchor": None, "drug_row": row or None}


def _people(**each: dict) -> list[dict]:
    return [{"label": label, "s": {**{k: [] for k in KINDS}, **s}} for label, s in each.items()]


def _named(rows: list[dict]) -> list[str]:
    return [p["label"] for r in rows for p in r["people"]]


def test_a_shared_variant_is_one_row_naming_everyone_and_keeping_the_best_review() -> None:
    shared = ["Colon cancer"]
    found = glance_findings(_people(Dad={"clinvar": [_clinvar("rs1", shared, stars=1)]}, Mom={},
                                    Son={"clinvar": [_clinvar("rs1", shared, stars=2, module="cancer")]}))["variants"]
    assert len(found) == 1 and _named(found) == ["Dad", "Son"]
    assert found[0]["review"]["stars"] == 2 and [m["name"] for m in found[0]["modules"]] == ["clinvar", "cancer"]


def test_two_copies_come_first_and_never_share_a_row_with_one_copy() -> None:
    recessive = ["Autosomal recessive deafness"]
    found = glance_findings(_people(A={"clinvar": [_clinvar("rs1", recessive), _clinvar("rs2", ["Dominant ataxia"])]},
                                    B={"clinvar": [_clinvar("rs1", recessive, "hom")]}))["variants"]
    assert [(f["rsid"], f["zygosity"]) for f in found] == [("rs1", "hom"), ("rs2", "het"), ("rs1", "het")]


@pytest.mark.parametrize("n", range(0, 9))
def test_the_fold_loses_no_condition_and_never_hides_a_single_one(n: int) -> None:
    conditions = [f"Condition {i}" for i in range(n)]
    f = glance_findings(_people(A={"clinvar": [_clinvar("rs1", conditions)]}))["variants"][0]
    assert [c["name"] for c in f["first_conditions"] + f["more_conditions"]] == conditions
    assert len(f["more_conditions"]) != 1 and len(f["first_conditions"]) <= CONDITIONS_SHOWN + 1


def test_a_condition_one_copy_can_cause_is_never_behind_the_fold() -> None:
    conditions = ["Myopathy", "Gait", "Palsy", "Weakness", "Myotonia, autosomal recessive", "Myotonia, autosomal dominant"]
    f = glance_findings(_people(A={"clinvar": [_clinvar("rs1", conditions)]}))["variants"][0]
    assert [c["kind"] for c in f["first_conditions"]] == ["dominant", "recessive"]
    assert {c["name"] for c in f["more_conditions"]} == set(conditions[:4])


def test_each_genotype_keeps_its_own_sentence_and_an_inferred_one_is_marked() -> None:
    f = glance_findings(_people(A={"strong": [_strong("rs1", "A/G", "You carry one copy of your A version.")]},
                                B={"inferred_strong": [_strong("rs1", "G/G", "You have two copies.", "protective")]}))["strong"]
    assert len(f) == 1
    assert [(o["text"], o["direction"], [(p["label"], p["inferred"]) for p in o["people"]]) for o in f[0]["outcomes"]] == [
        ("This person carries one copy of their A version.", "risk", [("A", False)]),
        ("This person has two copies.", "protective", [("B", True)])]


def test_a_gene_lists_decided_and_undecided_people_once_each() -> None:
    undecided = {"gene": "CYP2C9", "display_name": "PGX", "anchor": "module-pgx-2", "status": "ambiguous", "positions": 3}
    genes = glance_findings(_people(A={"phenotype_calls": [_call("CYP2C9", "Usual", assumed=1)]}, C={"phenotype_undecided": [undecided]},
                                    B={"inferred_calls": [_call("CYP2C9", "Usual", True, 3)]}))["genes"]
    assert len(genes) == 1 and [o["decided"] for o in genes[0]["outcomes"]] == [True, False]
    assert sorted(_named(genes[0]["outcomes"])) == ["A", "B", "C"]
    assert [p["inferred"] for p in genes[0]["outcomes"][0]["people"]] == [False, True]


def test_an_undecided_gene_says_what_every_pair_that_fits_has_in_common() -> None:
    def undecided(common: str) -> dict:
        return {"phenotype_undecided": [{"gene": "TPMT", "display_name": "PGX", "anchor": "module-pgx", "status": "ambiguous",
                                         "positions": 3, "in_common": common}]}
    common = "Every pair of versions that fits has at least one copy of TPMT that does not work."
    gf = glance_findings(_people(A=undecided(common), B=undecided(""), C=undecided(common)))
    meanings = glance_table(gf)[0]["rows"][0]["meanings"]
    assert [(common in m["text"], m["people"]) for m in meanings] == [(True, ["A", "C"]), (False, ["B"])]


def test_a_medicine_read_for_one_person_shows_the_others_as_inferred_or_absent() -> None:
    m = glance_findings(_people(A={"drugs": [_drug("warfarin", "row-w")]}, B={"inferred_drugs": [_drug("Warfarin"), _drug("codeine")]}, C={}))["medicines"]
    assert [[c and c["mark"] for c in d["cells"]] for d in m["read"]] == [["read", "inferred", None]]
    assert [d["drug"] for d in m["inferred"]] == ["codeine"]


def test_every_entry_of_every_person_is_in_the_page_once() -> None:
    rng = random.Random(7)
    people = {}
    for label in ("A", "B", "C", "D"):
        rs = rng.sample(["rs1", "rs2", "rs3", "rs4", "rs5"], 3)
        people[label] = {"clinvar": [_clinvar(r, ["Colon cancer"], rng.choice(["het", "hom"])) for r in rs],
                         "strong": [_strong(rs[0], rng.choice(["A/G", "A/A"]), "You carry it.")],
                         "drugs": [_drug(d) for d in rng.sample(["w", "x", "y", "z"], 2)]}
    gf = glance_findings(_people(**people))
    assert sorted((f["rsid"], p["label"]) for f in gf["variants"] for p in f["people"]) == sorted(
        (e["rsid"], label) for label, s in people.items() for e in s["clinvar"])
    assert sorted((f["rsid"], p["label"], p["genotype_str"]) for f in gf["strong"] for o in f["outcomes"] for p in o["people"]) == sorted(
        (e["rsid"], label, e["genotype_str"]) for label, s in people.items() for e in s["strong"])
    assert sorted((d["drug"], label) for d in gf["medicines"]["read"] for label, c in zip(gf["labels"], d["cells"]) if c) == sorted(
        (e["drug"], label) for label, s in people.items() for e in s["drugs"])


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_a_click_on_a_person_puts_their_findings_first_and_a_second_click_restores_the_order() -> None:
    template = (Path(report_logic.__file__).parent / "templates" / "longevity_report.html.j2").read_text()
    source = template[template.index("function sortGlance"):]
    source = source[:source.index("\n}\n") + 3]
    script = source + """
const cell = (kind) => ({ textContent: kind, querySelector: () => kind === "none" ? {} : null, classList: { contains: (c) => c === "gt-" + kind } });
const row = (name, kind) => ({ cells: [{ textContent: name }, {}, {}, cell(kind)] });
const heading = { cells: [] };
const body = { rows: [heading, row("TTN", "none"), row("APOE", "inferred"), row("F5", "read"), row("LPA", "risk"), row("ABO", "read")],
               appendChild(r) { this.rows = this.rows.filter((x) => x !== r).concat([r]); } };
const heads = [0, 1].map(() => ({ a: {}, hasAttribute(k) { return k in this.a; }, setAttribute(k, v) { this.a[k] = v; }, removeAttribute(k) { delete this.a[k]; } }));
heads.forEach((h) => h.parentElement = { querySelectorAll: () => heads });
globalThis.document = { querySelectorAll: () => [body] };
const out = [];
for (const [head, column] of [[1, 3], [1, 3], [0, 0]]) {
    sortGlance({ parentElement: heads[head] }, column);
    out.push([body.rows[0] === heading, body.rows.slice(1).map((r) => r.cells[0].textContent), heads.map((h) => "aria-sort" in h.a)]);
}
console.log(JSON.stringify(out));
"""
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    assert json.loads(done.stdout) == [
        [True, ["LPA", "F5", "ABO", "APOE", "TTN"], [False, True]],     # higher risk, read, inferred, none
        [True, ["TTN", "APOE", "F5", "LPA", "ABO"], [False, False]],
        [True, ["ABO", "APOE", "F5", "LPA", "TTN"], [True, False]]]


def test_the_table_has_one_row_per_variant_and_a_cell_for_each_person_who_has_it() -> None:
    recessive = ["Autosomal recessive deafness"]
    gf = glance_findings(_people(A={"clinvar": [_clinvar("rs1", recessive)]}, B={"clinvar": [_clinvar("rs1", recessive, "hom")]}, C={},
                                 D={"phenotype_calls": [_call("APOE", "APOE ε3/ε4")]}))
    table = {g["kind"]: g["rows"] for g in glance_table(gf)}
    assert list(table) == ["variants", "genes"] and len(table["variants"]) == 1
    row = table["variants"][0]
    assert [c and (c["main"], c["sub"]) for c in row["cells"]] == [("one copy", "C/T"), ("two copies", "T/T"), None, None]
    assert [n["text"] for n in row["notes"]] == ["Two copies are needed: one makes a carrier"]
    assert [c and c["tone"] for c in row["cells"]] == ["", "risk", None, None]        # a carrier is not marked as at risk
    assert table["genes"][0]["cells"][3]["main"] == "ε3/ε4"


@pytest.mark.parametrize("gene, headline, short", [
    ("SLCO1B1", "SLCO1B1 works at the usual rate (Normal Function)", "Normal Function"),
    ("APOE", "APOE ε2/ε4", "ε2/ε4"), ("ABO", "Blood group A", "Blood group A"), ("APOE", "APOE", "APOE")])
def test_a_gene_result_is_shortened_to_its_label(gene: str, headline: str, short: str) -> None:
    assert _short_label(gene, headline) == short


def test_every_person_and_finding_of_the_records_is_in_the_table() -> None:
    gf = glance_findings(_people(A={"drugs": [_drug("w")], "strong": [_strong("rs1", "A/G", "x")]},
                                 B={"inferred_drugs": [_drug("w"), _drug("z")], "inferred_strong": [_strong("rs1", "G/G", "y")]}))
    table = {g["kind"]: g["rows"] for g in glance_table(gf)}
    assert [[c and c["inferred"] for c in r["cells"]] for r in table["medicines"]] == [[False, True], [None, True]]
    assert [[c["sub"], c["inferred"]] for c in table["strong"][0]["cells"]] == [["A/G", False], ["G/G", True]]
