"""The defects an independent review found in the model caller (RM24), each as the case that showed it.

The modules are the synthetic fixtures of ``test_model_caller.py`` (invented coefficients). Every test here was
run against the code before its fix and failed there, except the mixed-path test (12), which covers a path
that had no test and passes on both.
"""

import json
import logging
import shutil
from pathlib import Path

import polars as pl
import pytest
from just_dna_compiler.compiler import compile_module

from phenotype_fixtures import FIXTURES_DIR, probe_local

from just_dna_pipelines.annotation import hf_logic, hf_modules, model_caller, report_logic
from just_dna_pipelines.annotation.configs import HfModuleAnnotationConfig
from just_dna_pipelines.annotation.hf_modules import AnnotationManifest, ModuleInfo, ModuleOutputMapping
from just_dna_pipelines.annotation.model_caller import (
    ModelDefinition,
    call_model_module,
    load_model_definitions,
    predict_model,
    read_terms,
)
from just_dna_pipelines.annotation.phenotype_caller import GeneDefinition, gather_site_evidence
from just_dna_pipelines.annotation.report_check import check_report
from just_dna_pipelines.annotation.report_logic import (
    build_model_report_data,
    generate_longevity_report,
    model_reading_sentence,
    report_environment,
)
from just_dna_pipelines.annotation.restoration import build_restoration_context
from just_dna_pipelines.annotation.run_manifest import build_run_manifest, run_manifest_path

MODELS = Path(__file__).parent / "fixtures" / "models"
SITE_1 = ("1", 1000000, "A", "G")
SITE_2 = ("2", 2000000, "C", "T")
SCORE_FULL = [("3", 3000000, "G", "A", "0/1"), ("4", 4000000, "T", "C", "0/1"), ("5", 5000000, "C", "G", "1/1")]


def _compile(name: str, root: Path) -> ModuleInfo:
    out = root / name
    compile_module(MODELS / name, out, resolve_with_ensembl=True, ensembl_cache=None)
    return probe_local(out, name)


@pytest.fixture(scope="module")
def colour_info(tmp_path_factory) -> ModuleInfo:
    return _compile("toy_colour", tmp_path_factory.mktemp("models"))


@pytest.fixture(scope="module")
def score_info(tmp_path_factory) -> ModuleInfo:
    return _compile("toy_score", tmp_path_factory.mktemp("models"))


@pytest.fixture(scope="module")
def colour(colour_info: ModuleInfo) -> ModelDefinition:
    return load_model_definitions("toy_colour", colour_info)[0]


@pytest.fixture(scope="module")
def score(score_info: ModuleInfo) -> ModelDefinition:
    return load_model_definitions("toy_score", score_info)[0]


def _rows(records) -> pl.DataFrame:
    """(chrom, start, ref, alt, GT[, rsid]) tuples as a normalized-parquet-shaped frame; GT may be haploid."""
    rows = []
    for chrom, start, ref, alt, gt, *rest in records:
        pool = [ref] + alt.split(",")
        rows.append({"chrom": chrom, "start": start, "rsid": rest[0] if rest else None, "ref": ref, "alt": alt,
                     "filter": "PASS", "GT": gt, "genotype": sorted(pool[int(i)] for i in gt.split("/"))})
    return pl.DataFrame(rows, schema_overrides={"start": pl.UInt32, "rsid": pl.String, "genotype": pl.List(pl.String)})


def _predict(definition: ModelDefinition, records):
    vcf = _rows(records).lazy()
    return predict_model(definition, read_terms(vcf, definition, build_restoration_context(vcf, 10_000)), None)


def _with_term(definition: ModelDefinition, index: int, **changes) -> ModelDefinition:
    terms = list(definition.terms)
    terms[index] = terms[index].model_copy(update=changes)
    return definition.model_copy(update={"terms": terms})


# 1. A term found by its rsID at another anchor.

def test_an_indel_found_by_rsid_at_another_anchor_is_counted_in_the_terms_spelling(colour) -> None:
    """The module spells the insertion 9:133257520 G>GC, the file 9:133257521 T>TC under the same rsID. Two
    copies in the file are two copies of the term's GC, as they are when the file carries no ID and the indel
    window finds the record."""
    respelled = _with_term(colour, 0, key="9:133257520", chrom="9", start=133257520, ref="G", alts=["GC"],
                           effect_allele="GC", rsid="rs8176719")
    counted = {}
    for label, rsid in (("by rsID", "rs8176719"), ("by the indel window", None)):
        rows = _predict(respelled, [("9", 133257521, "T", "TC", "1/1", rsid), (*SITE_2, "0/1")])
        site = next(i for i in rows[0].inputs if i.rsid == "rs8176719")
        counted[label] = (site.observed, site.dosage, rows[0].status)
    assert counted["by rsID"] == counted["by the indel window"] == (["GC", "GC"], 2, "called")


def test_a_letter_the_term_does_not_list_withholds_the_model(colour) -> None:
    rows = _predict(colour, [("1", 1000000, "A", "T", "0/1"), (*SITE_2, "0/1")])
    assert {r.status for r in rows} == {"not_assessed"} and all(r.probability is None for r in rows)
    assert "rs900000001" in rows[0].reason and "T" in rows[0].reason


def test_another_event_under_the_sites_rsid_is_not_read_as_the_sites_reference_letter(colour) -> None:
    """A deletion AT>A filed under the rsID of the A>G site: its `A` is the deletion, not the site's reference
    letter, so it must not come back spelled as one of the site's own letters (which would count as zero copies
    of G, read from the file)."""
    term = colour.terms[0]
    rows = _predict(colour, [("1", 999999, "AT", "A", "0/1", term.rsid), (*SITE_2, "0/1")])
    site = next(i for i in rows[0].inputs if i.rsid == term.rsid)
    assert site.matched_by == "rsid" and site.observed == sorted(["A", "AT>A"]) and site.dosage is None
    assert {r.status for r in rows} == {"not_assessed"} and "AT>A" in rows[0].reason


def test_the_diplotype_callers_sites_found_by_rsid_are_respelled_too() -> None:
    """The reader is the diplotype caller's own: ABO's rs8176719 by rsID reads as the module spells it."""
    meta = {"9:133257520": {"rsid": "rs8176719", "ref": "G", "requires_callable": None, "alleles": {"G", "GC"}}}
    gene = GeneDefinition(gene="ABO", haplotype_alleles={}, site_meta=meta, structural_alleles=set())
    vcf = _rows([("9", 133257521, "T", "TC", "0/1", "rs8176719")]).lazy()
    (site,) = gather_site_evidence(vcf, gene, build_restoration_context(vcf, 10_000))
    assert (site.matched_by, site.observed) == ("rsid", ["G", "GC"])


# 2. An effect allele outside ref and alts.

def test_an_effect_allele_that_is_neither_ref_nor_alt_is_refused(colour, tmp_path: Path) -> None:
    odd = _with_term(colour, 0, effect_allele="T")
    vcf = _rows([(*SITE_1, "0/1"), (*SITE_2, "0/1")]).lazy()
    rows = predict_model(odd.model_copy(update={"unusable": model_caller._unreadable_terms(odd)}),
                         read_terms(vcf, odd, build_restoration_context(vcf, 10_000)), None)
    assert {r.status for r in rows} == {"not_assessed"}
    assert "rs900000001" in rows[0].reason and "neither" in rows[0].reason


# 4. An identity model with unread positions.

def _render(entries: list[dict]) -> str:
    html = report_environment().get_template("longevity_report.html.j2").render(
        report_title="T", user_name="u", sample_name="s", preview_row_limit=50, model_modules=entries)
    return " ".join(html.split())


def _entries(tmp_path: Path, name: str, info: ModuleInfo, records) -> list[dict]:
    vcf = _rows(records).lazy()
    modules_dir = tmp_path / "modules"
    call_model_module(vcf, name, info, build_restoration_context(vcf, 10_000), modules_dir / f"{name}_model.parquet")
    manifest = AnnotationManifest(user_name="u", sample_name="s", source_vcf="s.vcf", modules=[
        ModuleOutputMapping(module=name, lead_table="model_terms", kind="model", model_path="x")])
    return build_model_report_data(manifest, modules_dir, {name: info})


def test_a_score_from_part_of_the_model_is_not_plain_called(score) -> None:
    (row,) = _predict(score, SCORE_FULL[:2])
    assert row.status == "partial" and row.missing_sites == ["rs900000013"]
    assert row.linear_predictor == pytest.approx(0.3)


def test_a_partial_score_says_what_was_not_read_and_is_not_set_against_a_reference(score_info, tmp_path) -> None:
    text = _render(_entries(tmp_path, "toy_score", score_info, SCORE_FULL[:2]))
    assert "All 3 positions were read directly" not in text
    assert "2 of the 3 positions were read directly from your file" in text
    assert "1 could not be read" in text and "rs900000013" in text
    assert "standard deviations" not in text
    assert "not compared with the published reference" in text


def test_the_reading_sentence_never_says_all_when_a_position_is_unread() -> None:
    both = model_reading_sentence(3, 1, 1, ["rs1"])
    assert both.startswith("1 of the 3 positions was read directly from your file.")
    assert "1 is not listed in your file and is assumed to match the reference genome" in both
    assert "1 could not be read (rs1) and adds nothing to the score" in both
    assert "All" not in model_reading_sentence(3, 2, 0, ["rs1"])


def test_a_partial_score_is_recorded_as_partial_and_passes_the_check(score_info, tmp_path) -> None:
    entries = _entries(tmp_path, "toy_score", score_info, SCORE_FULL[:2])
    (model,) = entries[0]["models"]
    assert model["status"] == "partial" and model["reference_lines"] == [] and model["reference_withheld"]


# 5. A tie on the largest probability.

def test_a_tie_on_the_largest_probability_names_no_most_likely_outcome(colour, colour_info, tmp_path) -> None:
    # No copies counted at either site and constants 0 / -1 / (reference) 0: blue and brown tie.
    tied = colour.model_copy(update={"constants": {"blue": 0.0, "intermediate": -1.0}})
    rows = _predict(tied, [(*SITE_1, "0/0"), (*SITE_2, "1/1")])
    probabilities = {r.outcome: r.probability for r in rows}
    assert probabilities["blue"] == pytest.approx(probabilities["brown"])
    assert probabilities["blue"] > probabilities["intermediate"]
    assert [r.outcome for r in rows if r.most_likely] == []
    modules_dir = tmp_path / "modules"
    model_caller.write_predictions(rows, modules_dir / "toy_colour_model.parquet")
    manifest = AnnotationManifest(user_name="u", sample_name="s", source_vcf="s.vcf", modules=[
        ModuleOutputMapping(module="toy_colour", lead_table="model_terms", kind="model", model_path="x")])
    text = _render(build_model_report_data(manifest, modules_dir, {"toy_colour": colour_info}))
    assert "Most likely" not in text and "most likely outcome for you is" not in text
    assert "No outcome is more likely than the others: blue and brown are level at 42%" in text


# 6. No weight to cover.

def test_a_model_without_weight_and_an_unread_site_is_not_assessed_not_an_error(score) -> None:
    weightless = score.model_copy(update={
        "terms": [t.model_copy(update={"coefficients": {"": 0.0}}) for t in score.terms]})
    (row,) = _predict(weightless, SCORE_FULL[:2])
    assert row.status == "not_assessed" and "rs900000013" in row.reason


# 7. One letter where two are expected.

def test_a_single_letter_at_an_autosomal_site_withholds_the_model(colour) -> None:
    rows = _predict(colour, [(*SITE_1, "1"), (*SITE_2, "0/1")])
    assert {r.status for r in rows} == {"not_assessed"}
    assert "rs900000001" in rows[0].reason and "one letter" in rows[0].reason


# 8. A model beside haplotype pairs, and a model without its meta table.

@pytest.fixture(scope="module")
def pairs_and_model(tmp_path_factory) -> ModuleInfo:
    """The vendored APOE pair module with the toy model's two tables added: phenotype-led, with a model."""
    root = tmp_path_factory.mktemp("mixed")
    spec = root / "spec" / "apoe_epsilon"
    shutil.copytree(FIXTURES_DIR / "apoe_epsilon", spec)
    for name in ("model_terms.csv", "meta.csv"):
        shutil.copy(MODELS / "toy_colour" / name, spec / name)
    for stale in ("verification.json", "published.json", "provenance.json"):
        (spec / stale).unlink(missing_ok=True)
    out = root / "compiled" / "apoe_epsilon"
    compile_module(spec, out, resolve_with_ensembl=True, ensembl_cache=None)
    return probe_local(out, "apoe_epsilon")


def _engine(tmp_path: Path, monkeypatch, info: ModuleInfo, records) -> tuple[AnnotationManifest, Path]:
    monkeypatch.setitem(hf_logic.MODULE_INFOS, info.name, info)
    monkeypatch.setattr(hf_modules, "DISCOVERED_MODULES", [*hf_modules.DISCOVERED_MODULES, info.name])
    normalized = tmp_path / "sample.parquet"
    _rows(records).write_parquet(normalized)
    out_dir = tmp_path / "modules"
    config = HfModuleAnnotationConfig(vcf_path=str(normalized), user_name="t", modules=[info.name], output_dir=str(out_dir))
    manifest, _ = hf_logic.annotate_vcf_with_all_modules(logging.getLogger("t"), normalized, config, "t", "sample", normalized)
    return manifest, out_dir


APOE_AND_TOY = [("19", 44908684, "T", "C", "0/1"), ("19", 44908822, "C", "T", "0/1"), (*SITE_1, "0/1"), (*SITE_2, "0/1")]


def test_a_phenotype_led_module_with_a_model_gets_both(pairs_and_model, tmp_path, monkeypatch) -> None:
    assert hf_modules.module_kind(pairs_and_model) == "phenotype"
    manifest, out_dir = _engine(tmp_path, monkeypatch, pairs_and_model, APOE_AND_TOY)
    (entry,) = manifest.modules
    assert entry.kind == "phenotype" and entry.phenotypes_path is not None
    assert entry.model_path is not None and (out_dir / "apoe_epsilon_model.parquet").exists()
    assert manifest.model_predictions == {"apoe_epsilon": {"called": 1}} and manifest.total_models_predicted == 1
    assert manifest.phenotype_calls["apoe_epsilon"] == {"called": 1}


def test_model_terms_without_the_meta_table_are_recorded_not_dropped(pairs_and_model, tmp_path, monkeypatch) -> None:
    manifest, out_dir = _engine(tmp_path, monkeypatch, pairs_and_model.model_copy(update={"meta_url": None}), APOE_AND_TOY)
    assert not (out_dir / "apoe_epsilon_model.parquet").exists()
    assert list(manifest.skipped_modules) == ["apoe_epsilon (prediction model)"]
    assert "meta table" in manifest.skipped_modules["apoe_epsilon (prediction model)"]
    assert [m.module for m in manifest.modules] == ["apoe_epsilon"]  # its pairs stand


# 9. Duplicate terms, and model rows that disagree.

def _edited(info: ModuleInfo, root: Path, table: str, edit) -> ModuleInfo:
    """A copy of a compiled module with one parquet rewritten (the compiler refuses these shapes, a file need not)."""
    copy = root / info.name
    shutil.copytree(info.path, copy)
    edit(pl.read_parquet(copy / f"{table}.parquet")).write_parquet(copy / f"{table}.parquet")
    return probe_local(copy, info.name)


def test_two_terms_for_one_position_and_outcome_are_refused(colour_info, tmp_path) -> None:
    def twice(terms: pl.DataFrame) -> pl.DataFrame:
        again = terms.filter((pl.col("rsid") == "rs900000001") & (pl.col("phenotype") == "blue"))
        return pl.concat([terms, again.with_columns(coefficient=pl.lit(9.0))])

    (definition,) = load_model_definitions("toy_colour", _edited(colour_info, tmp_path, "model_terms", twice))
    assert definition.unusable is not None and "rs900000001" in definition.unusable and "two terms" in definition.unusable


@pytest.mark.parametrize(("column", "value", "said"), [("sex", "female", "sex"), ("link", "identity", "link")])
def test_model_rows_that_disagree_are_refused(colour_info, tmp_path, column: str, value: str, said: str) -> None:
    def last_row_differs(meta: pl.DataFrame) -> pl.DataFrame:
        index = pl.int_range(pl.len())
        return meta.with_columns(pl.when(index == pl.len() - 1).then(pl.lit(value)).otherwise(pl.col(column)).alias(column))

    (definition,) = load_model_definitions("toy_colour", _edited(colour_info, tmp_path, "meta", last_row_differs))
    assert definition.unusable is not None and said in definition.unusable and "disagree" in definition.unusable


# 10. One finding per prediction when there is no manifest.

def test_without_a_manifest_a_prediction_gets_one_finding(colour_info, tmp_path) -> None:
    entries = _entries(tmp_path, "toy_colour", colour_info, [(*SITE_1, "0/1"), (*SITE_2, "0/1")])
    html = report_environment().get_template("longevity_report.html.j2").render(
        report_title="T", user_name="u", sample_name="s", preview_row_limit=50, model_modules=entries)
    report = tmp_path / "toy_20261223_120000.html"
    report.write_text(html, encoding="utf-8")
    assert not run_manifest_path(report).exists()
    findings = [f for f in check_report(report, layout=False) if f.check == "prediction"]
    assert [f.outcome for f in findings] == ["not_assessed"]
    report.write_text(html.replace('<span class="model-pct">48%</span>', '<span class="model-pct">84%</span>'), encoding="utf-8")
    assert [f.outcome for f in check_report(report, layout=False) if f.check == "prediction"] == ["failed"]


# 11. The module's calling threshold.

def _with_readme(info: ModuleInfo, root: Path, accuracy: str) -> ModuleInfo:
    copy = root / info.name
    shutil.copytree(info.path, copy)
    (copy / "README.md").write_text(f"# Toy\n\n## How accurate is it\n\n{accuracy}\n\n## How this works\n\nCounts.\n",
                                    encoding="utf-8")
    return probe_local(copy, info.name)


@pytest.mark.parametrize(("line", "expected"), [
    ("Calling threshold: 0.7", 0.7), ("- **Calling threshold:** 0.7", 0.7), ("calling threshold: 70%", 0.7),
    ("Calling threshold: 1.7", None), ("Calling threshold: high", None), ("The calling threshold: 0.7 is usual", None),
])
def test_the_calling_threshold_is_read_from_its_own_line(tmp_path, line: str, expected) -> None:
    (tmp_path / "README.md").write_text(f"## How accurate is it\n\nRight for 9 in 10.\n{line}\n\n## Other\n\nCalling threshold: 0.2\n",
                                        encoding="utf-8")
    assert report_logic.model_calling_threshold(tmp_path) == expected
    assert report_logic.model_calling_threshold(tmp_path / "absent") is None


HET_BOTH = [(*SITE_1, "0/1"), (*SITE_2, "0/1")]  # blue 48%, intermediate 29%, brown 23%


def test_under_the_modules_threshold_no_outcome_is_named(colour_info, tmp_path) -> None:
    info = _with_readme(colour_info, tmp_path / "m", "Right for 9 in 10 made-up people.\n\nCalling threshold: 0.7")
    entries = _entries(tmp_path, "toy_colour", info, HET_BOTH)
    (model,) = entries[0]["models"]
    assert model["best"] is None and model["below_threshold"] and model["threshold"] == 0.7
    html = report_environment().get_template("longevity_report.html.j2").render(
        report_title="T", user_name="u", sample_name="s", preview_row_limit=50, model_modules=entries)
    text = " ".join(html.split())
    assert "Most likely" not in text and "most likely outcome for you" not in text and "leaning" not in text
    assert "name an outcome only when its probability reaches 70%" in text
    assert "The largest probability for you is 48%, which is under that, so the model gives no result for you" in text
    assert "blue 48%, intermediate 29%, brown 23%" in text
    assert 'data-most-likely="' not in html and 'data-calling-threshold="0.7"' in html
    assert "model-outcome model-top" not in html
    # The accuracy paragraph stays; the threshold line is worded by the section, not printed raw.
    assert "Right for 9 in 10 made-up people." in text and "Calling threshold: 0.7" not in text
    # check-report: consistent as rendered; naming the largest outcome under the threshold is caught.
    report = tmp_path / "toy_20261223_120000.html"
    report.write_text(html, encoding="utf-8")
    manifest = build_run_manifest(report_path=report, sample_name="s", module_provenance=[], registry_ids={},
                                  sections=[], model_sections=entries)
    assert (manifest["predictions"][0]["most_likely"], manifest["predictions"][0]["calling_threshold"]) == (None, 0.7)
    run_manifest_path(report).write_text(json.dumps(manifest), encoding="utf-8")
    assert [f.outcome for f in check_report(report, layout=False) if f.check == "prediction"] == ["passed"]
    report.write_text(html.replace('data-calling-threshold="0.7"', 'data-calling-threshold="0.7" data-most-likely="blue"'),
                      encoding="utf-8")
    (finding,) = [f for f in check_report(report, layout=False) if f.check == "prediction"]
    assert finding.outcome == "failed" and "under the module's threshold" in finding.detail


def test_at_or_over_the_threshold_the_outcome_is_named_without_a_leaning_note(colour_info, tmp_path) -> None:
    info = _with_readme(colour_info, tmp_path / "m", "Calling threshold: 0.4")
    entries = _entries(tmp_path, "toy_colour", info, HET_BOTH)
    (model,) = entries[0]["models"]
    assert model["best"]["label"] == "blue" and not model["below_threshold"] and not model["leaning_only"]
    text = _render(entries)
    assert "Most likely: blue (48%)" in text and "leaning" not in text
    assert "This reaches the 40% the model's authors ask for before an outcome is named" in text


def test_without_a_threshold_under_one_half_is_still_a_leaning(colour_info, tmp_path) -> None:
    text = _render(_entries(tmp_path, "toy_colour", colour_info, HET_BOTH))
    assert "Most likely: blue (48%)" in text and "read this as a leaning, not an answer" in text


# 12. The mixed path: a module with variant rows and a model.

@pytest.fixture(scope="module")
def variants_and_model(tmp_path_factory) -> ModuleInfo:
    """The vendored variant module (variants.csv) with the toy model's two tables in place of its meta table."""
    root = tmp_path_factory.mktemp("variants_and_model")
    spec = root / "spec" / "pleiotropy_tradeoff"
    shutil.copytree(MODELS.parent / "meta" / "pleiotropy_tradeoff", spec)
    for name in ("model_terms.csv", "meta.csv"):
        shutil.copy(MODELS / "toy_colour" / name, spec / name)
    (spec / "verification.json").unlink(missing_ok=True)
    out = root / "compiled" / "pleiotropy_tradeoff"
    compile_module(spec, out, resolve_with_ensembl=True, ensembl_cache=None)
    return probe_local(out, "pleiotropy_tradeoff")


def test_a_module_with_variant_rows_and_a_model_gets_both(variants_and_model, tmp_path, monkeypatch) -> None:
    info = variants_and_model
    assert info.lead_table == "weights" and hf_modules.module_kind(info) == "variant"
    assert hf_modules.has_prediction_model(info)
    monkeypatch.setattr(report_logic, "discover_hf_modules", lambda: {**hf_logic.MODULE_INFOS, info.name: info})
    manifest, out_dir = _engine(tmp_path, monkeypatch, info, [("6", 160589086, "A", "G", "0/1"), *HET_BOTH])
    (entry,) = manifest.modules
    assert manifest.skipped_modules == {} and manifest.failed_modules == {}
    assert entry.kind == "variant" and entry.weights_path is not None and entry.model_path is not None
    # The variant rows: the one authored genotype the file carries at rs10455872, matched to its own row.
    weights = pl.read_parquet(out_dir / "pleiotropy_tradeoff_weights.parquet")
    matched = weights.filter(pl.col("module").is_not_null())
    authored = pl.read_parquet(Path(info.path) / "weights.parquet").filter(pl.col("rsid") == "rs10455872")
    assert matched["rsid_pleiotropy_tradeoff"].to_list() == ["rs10455872"]
    assert matched["conclusion"].to_list() == [c for c in authored["conclusion"] if c.startswith("One copy")]
    assert manifest.total_variants_annotated == 1
    # The model: the hand-worked softmax of test_model_caller.py for g = 1, c = 1, counted apart from the rows.
    frame = pl.read_parquet(out_dir / "pleiotropy_tradeoff_model.parquet")
    assert dict(zip(frame["outcome"], frame["probability"])) == pytest.approx(
        {"blue": 0.481024, "intermediate": 0.291756, "brown": 0.227220}, abs=1e-5)
    assert manifest.model_predictions == {"pleiotropy_tradeoff": {"called": 1}} and manifest.total_models_predicted == 1
    # The report: the variant section under the module's anchor, the prediction under its own, both in the manifest.
    report = generate_longevity_report(out_dir, tmp_path / "report.html", module_names=[info.name])
    html = report.read_text(encoding="utf-8")
    assert 'id="module-pleiotropy_tradeoff"' in html and 'id="module-pleiotropy_tradeoff-model"' in html
    assert "(prediction)" in html and "Most likely: blue (48%)" in " ".join(html.split())
    run = json.loads(run_manifest_path(report).read_text(encoding="utf-8"))
    assert [(r["module"], r["status"], r["most_likely"]) for r in run["predictions"]] == [("pleiotropy_tradeoff", "called", "blue")]
    assert not [f for f in check_report(report, layout=False) if f.outcome == "failed"]
