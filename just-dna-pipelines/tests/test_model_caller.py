"""The model caller (RM24): a module's ``model_terms`` evaluated for a sample, through the engine and the report.

The two fixtures under ``tests/fixtures/models/`` are synthetic spec directories (invented positions and
coefficients, nothing published), compiled at test time with the installed compiler so the caller reads a real
artifact. Expected probabilities are worked by hand from the authored coefficients:

``toy_colour`` (multinomial_logit, reference outcome brown), with g = copies of G at rs900000001 (A>G) and
c = copies of C at rs900000002 (C>T, the counted letter is the reference one):

    blue          1.0 - 0.5 g + 0.25 c
    intermediate -1.0 + 0.75 g + 0.5 c
    brown         0

``toy_score`` (identity, weight_coverage_floor 0.5): 0.4 A(rs900000011) - 0.1 T(rs900000012) + 0.5 G(rs900000013).
"""

import json
import logging
import shutil
from pathlib import Path
from typing import Optional

import polars as pl
import pytest
from just_dna_compiler.compiler import compile_module

from phenotype_fixtures import probe_local

from just_dna_pipelines.annotation import hf_logic, hf_modules, report_logic
from just_dna_pipelines.annotation.configs import HfModuleAnnotationConfig
from just_dna_pipelines.annotation.hf_modules import ModuleInfo, has_prediction_model, module_kind
from just_dna_pipelines.annotation.model_caller import (
    MODEL_PREDICTION_SCHEMA,
    ModelDefinition,
    OutcomePrediction,
    _unreadable_terms,
    call_model_module,
    load_model_definitions,
    predict_model,
    read_terms,
    softmax_probabilities,
    write_predictions,
)
from just_dna_pipelines.annotation.report_check import check_report
from just_dna_pipelines.annotation.report_logic import (
    generate_longevity_report,
    model_reading_sentence,
    probability_text,
)
from just_dna_pipelines.annotation.restoration import CallsetScope, RestorationContext, build_restoration_context
from just_dna_pipelines.annotation.run_manifest import run_manifest_path

FIXTURES = Path(__file__).parent / "fixtures" / "models"
SITE_1 = ("1", 1000000, "A", "G")  # rs900000001, counted letter G (the ALT)
SITE_2 = ("2", 2000000, "C", "T")  # rs900000002, counted letter C (the REF)
# A called variant close to each site, so a whole-genome callset may read an absent site as reference.
NEIGHBOURS = [("1", 1000400, "T", "C", "0/1"), ("2", 2000400, "G", "A", "0/1")]


def _compile(name: str, root: Path) -> ModuleInfo:
    out = root / name
    compile_module(FIXTURES / name, out, resolve_with_ensembl=True, ensembl_cache=None)
    readme = FIXTURES / name / "README.md"
    if readme.exists() and not (out / "README.md").exists():
        shutil.copy(readme, out / "README.md")
    return probe_local(out, name)


@pytest.fixture(scope="module")
def colour_info(tmp_path_factory) -> ModuleInfo:
    return _compile("toy_colour", tmp_path_factory.mktemp("models"))


@pytest.fixture(scope="module")
def score_info(tmp_path_factory) -> ModuleInfo:
    return _compile("toy_score", tmp_path_factory.mktemp("models"))


@pytest.fixture(scope="module")
def colour(colour_info: ModuleInfo) -> ModelDefinition:
    (definition,) = load_model_definitions("toy_colour", colour_info)
    return definition


@pytest.fixture(scope="module")
def score(score_info: ModuleInfo) -> ModelDefinition:
    (definition,) = load_model_definitions("toy_score", score_info)
    return definition


def _rows(records: list[tuple[str, int, str, str, str]]) -> pl.DataFrame:
    """A normalized-parquet-shaped frame from (chrom, start, ref, alt, GT) tuples."""
    rows = []
    for chrom, start, ref, alt, gt in records:
        pool = [ref] + alt.split(",")
        rows.append({"chrom": chrom, "start": start, "rsid": None, "ref": ref, "alt": alt, "filter": "PASS",
                     "GT": gt, "genotype": sorted(pool[int(i)] for i in gt.split("/"))})
    return pl.DataFrame(rows, schema_overrides={"start": pl.UInt32, "genotype": pl.List(pl.String)})


def _wgs(vcf: pl.LazyFrame) -> RestorationContext:
    """A context that restores, as on a whole-genome variant-only callset."""
    base = build_restoration_context(vcf, 10_000)
    return RestorationContext(called_sites=base.called_sites, mode=base.mode, scope=CallsetScope.WGS,
                              scope_reason="forced for this test", max_flank_bp=10_000)


def _predict(definition: ModelDefinition, records, restore: bool = False,
             sex: Optional[str] = None) -> list[OutcomePrediction]:
    vcf = _rows(records).lazy()
    context = _wgs(vcf) if restore else build_restoration_context(vcf, 10_000)
    return predict_model(definition, read_terms(vcf, definition, context), sex)


def _by_outcome(rows: list[OutcomePrediction]) -> dict[str, float]:
    return {r.outcome: r.probability for r in rows}


class TestDefinition:
    def test_a_compiled_model_module_is_routed_as_a_model(self, colour_info: ModuleInfo) -> None:
        assert colour_info.lead_table == "model_terms"
        assert has_prediction_model(colour_info) and module_kind(colour_info) == "model"

    def test_without_the_meta_table_there_is_no_link_so_it_is_unsupported(self, colour_info: ModuleInfo) -> None:
        assert module_kind(colour_info.model_copy(update={"meta_url": None})) == "unsupported"

    def test_the_definition_is_the_authored_model(self, colour: ModelDefinition) -> None:
        authored = pl.read_csv(FIXTURES / "toy_colour" / "model_terms.csv")
        constants = authored.filter(pl.col("covariate") == "constant")
        loci = authored.filter(pl.col("covariate").is_null())
        assert colour.link == "multinomial_logit" and colour.reference == "brown"
        assert colour.outcomes == ["blue", "intermediate", "brown"]
        assert colour.constants == dict(zip(constants["phenotype"], constants["coefficient"]))
        assert {t.rsid for t in colour.terms} == set(loci["rsid"])
        got = {(t.rsid, outcome): c for t in colour.terms for outcome, c in t.coefficients.items()}
        assert got == {(r["rsid"], r["phenotype"]): r["coefficient"] for r in loci.iter_rows(named=True)}
        assert colour.training_ancestry == ["EUR"] and colour.unusable is None


class TestMultinomialLogit:
    # Hand-worked: exp() of each linear predictor over their sum (the reference outcome's predictor is 0).
    @pytest.mark.parametrize(("records", "predictors", "expected"), [
        # g = 1, c = 1: blue 0.75, intermediate 0.25. exp: 2.117000, 1.284025, 1; sum 4.401025.
        ([(*SITE_1, "0/1"), (*SITE_2, "0/1")], {"blue": 0.75, "intermediate": 0.25, "brown": 0.0},
         {"blue": 0.481024, "intermediate": 0.291756, "brown": 0.227220}),
        # g = 2, c = 0: blue 0.0, intermediate 0.5. exp: 1, 1.648721, 1; sum 3.648721.
        ([(*SITE_1, "1/1"), (*SITE_2, "1/1")], {"blue": 0.0, "intermediate": 0.5, "brown": 0.0},
         {"blue": 0.274069, "intermediate": 0.451862, "brown": 0.274069}),
        # g = 2, c = 1: blue 0.25, intermediate 1.0. exp: 1.284025, 2.718282, 1; sum 5.002307.
        ([(*SITE_1, "1/1"), (*SITE_2, "0/1")], {"blue": 0.25, "intermediate": 1.0, "brown": 0.0},
         {"blue": 0.256687, "intermediate": 0.543406, "brown": 0.199908}),
    ])
    def test_probabilities_are_the_hand_worked_softmax(self, colour, records, predictors, expected) -> None:
        rows = _predict(colour, records)
        assert {r.status for r in rows} == {"called"} and {r.reason for r in rows} == {None}
        assert {r.outcome: r.linear_predictor for r in rows} == pytest.approx(predictors)
        assert _by_outcome(rows) == pytest.approx(expected, abs=1e-5)
        assert sum(r.probability for r in rows) == pytest.approx(1.0)
        assert [r.outcome for r in rows if r.most_likely] == [max(expected, key=expected.get)]
        assert [r.outcome for r in rows if r.is_reference] == ["brown"]
        assert all(r.sites == 2 and r.sites_called == 2 and r.sites_inferred == 0 for r in rows)

    def test_each_row_carries_its_inputs_and_what_they_add(self, colour) -> None:
        rows = {r.outcome: r for r in _predict(colour, [(*SITE_1, "0/1"), (*SITE_2, "1/1")])}
        blue = {i.rsid: i for i in rows["blue"].inputs}
        assert (blue["rs900000001"].observed, blue["rs900000001"].dosage) == (["A", "G"], 1)
        assert (blue["rs900000002"].observed, blue["rs900000002"].dosage) == (["T", "T"], 0)
        assert {i.evidence for i in blue.values()} == {"called"}
        assert blue["rs900000001"].contribution == pytest.approx(-0.5) and blue["rs900000002"].contribution == 0
        # The reference outcome has no coefficient at any position, so nothing is added there.
        assert {i.coefficient for i in rows["brown"].inputs} == {None}

    def test_an_absent_site_on_a_genome_is_read_as_reference_and_says_so(self, colour) -> None:
        """No record at either site of a whole-genome callset: both are restored hom-ref. g = 0, and c = 2
        because the counted letter at rs900000002 is the reference one. blue 1.5, intermediate 0.0:
        exp 4.481689, 1, 1; sum 6.481689."""
        rows = _predict(colour, NEIGHBOURS, restore=True)
        assert {r.status for r in rows} == {"inferred"}
        assert _by_outcome(rows) == pytest.approx({"blue": 0.691439, "intermediate": 0.154281, "brown": 0.154281}, abs=1e-5)
        inputs = {i.rsid: i for i in rows[0].inputs}
        assert {i.evidence for i in inputs.values()} == {"restored_hom_ref"}
        assert (inputs["rs900000001"].dosage, inputs["rs900000002"].dosage) == (0, 2)
        assert all(i.restored_flank_bp == 400 for i in inputs.values())
        assert all(r.sites_called == 0 and r.sites_inferred == 2 for r in rows)

    def test_one_read_and_one_restored_site_is_inferred_not_called(self, colour) -> None:
        # g = 1 read, c = 2 restored: blue 1.0, intermediate 0.75. exp 2.718282, 2.117000, 1; sum 5.835282.
        rows = _predict(colour, [(*SITE_1, "0/1"), NEIGHBOURS[1]], restore=True)
        assert {r.status for r in rows} == {"inferred"}
        assert _by_outcome(rows) == pytest.approx({"blue": 0.465836, "intermediate": 0.362793, "brown": 0.171371}, abs=1e-5)
        assert all(r.sites_called == 1 and r.sites_inferred == 1 for r in rows)

    def test_a_site_neither_called_nor_restorable_is_not_assessed_and_named(self, colour) -> None:
        """The same callset without restoration: rs900000002 is unread. Counting it as zero copies would give
        blue 0.5 and a confident answer; the model is withheld instead."""
        rows = _predict(colour, [(*SITE_1, "0/1")])
        assert {r.status for r in rows} == {"not_assessed"}
        assert [r.outcome for r in rows] == ["blue", "intermediate", "brown"]
        assert all(r.probability is None and r.linear_predictor is None and not r.most_likely for r in rows)
        assert all(r.missing_sites == ["rs900000002"] for r in rows)
        assert "rs900000002" in rows[0].reason and "1 of 2" in rows[0].reason
        unread = next(i for i in rows[0].inputs if i.rsid == "rs900000002")
        assert (unread.evidence, unread.dosage, unread.contribution) == ("no_call", None, None)

    def test_a_record_with_another_ref_at_the_position_is_not_this_site(self, colour) -> None:
        # An indel anchored on the same base is a different event; the site itself stays unread.
        rows = _predict(colour, [("1", 1000000, "AT", "A", "0/1"), (*SITE_2, "0/1")])
        assert {r.status for r in rows} == {"not_assessed"} and rows[0].missing_sites == ["rs900000001"]

    @pytest.mark.parametrize("records", [
        [(*SITE_1, "0/1"), (*SITE_2, "0/1")], [(*SITE_1, "1/1"), (*SITE_2, "1/1")], [(*SITE_1, "0/1"), (*SITE_2, "1/1")]])
    def test_a_term_that_states_no_other_letters_is_read_all_the_same(self, colour, records) -> None:
        """Skin and looks 0.5.0 names each position by rsID and its counted letter; the compiler fills `ref` and
        leaves `alts` empty. An empty list read as "no other letter exists" withheld both its models from everyone,
        whether the counted letter is the reference one (rs900000002) or not (rs900000001)."""
        unstated = colour.model_copy(update={"terms": [t.model_copy(update={"alts": []}) for t in colour.terms]})
        assert _unreadable_terms(unstated) is None
        assert _predict(unstated, records) == _predict(colour, records)
        assert {r.status for r in _predict(unstated, records)} == {"called"}

    def test_with_no_other_letters_stated_a_third_letter_is_no_copy_and_an_indel_is_not_counted(self, colour) -> None:
        unstated = colour.model_copy(update={"terms": [t.model_copy(update={"alts": []}) for t in colour.terms]})
        rows = _predict(unstated, [("1", 1000000, "A", "G,T", "1/2"), (*SITE_2, "0/1")])
        assert next(i for i in rows[0].inputs if i.rsid == "rs900000001").dosage == 1 and rows[0].status == "called"
        rows = _predict(unstated, [("1", 1000000, "A", "AT", "0/1"), (*SITE_2, "0/1")])
        assert {r.status for r in rows} == {"not_assessed"} and "AT at rs900000001" in rows[0].reason

    def test_a_stated_list_of_letters_still_refuses_a_letter_outside_it(self, colour) -> None:
        rows = _predict(colour, [("1", 1000000, "A", "T", "0/1"), (*SITE_2, "0/1")])
        assert {r.status for r in rows} == {"not_assessed"} and "T at rs900000001" in rows[0].reason

    @pytest.mark.parametrize(("sample", "status", "said"), [
        (None, "not_assessed", "sex is not recorded"), ("male", "not_assessed", "recorded as male"),
        ("female", "called", None)])
    def test_a_model_for_one_sex_needs_the_samples_sex(self, colour, sample, status, said) -> None:
        rows = _predict(colour.model_copy(update={"sex": "female"}), [(*SITE_1, "0/1"), (*SITE_2, "0/1")], sex=sample)
        assert {r.status for r in rows} == {status}
        assert (said in rows[0].reason) if said else rows[0].reason is None

    def test_a_term_on_a_sex_chromosome_is_not_assessed(self, colour, tmp_path) -> None:
        on_x = colour.model_copy(update={"terms": [colour.terms[0].model_copy(update={"chrom": "X"}), colour.terms[1]]})
        assert _unreadable_terms(colour) is None
        why = _unreadable_terms(on_x)
        assert "rs900000001" in why and "sex chromosome" in why
        out = tmp_path / "x_model.parquet"
        write_predictions(predict_model(on_x.model_copy(update={"unusable": why}), {}), out)
        frame = pl.read_parquet(out)
        assert set(frame["status"]) == {"not_assessed"} and set(frame["reason"]) == {why}
        assert frame["probability"].null_count() == frame.height == 3

    def test_softmax_is_stable_for_large_predictors(self) -> None:
        got = softmax_probabilities({"a": 1000.0, "b": 999.0, "c": 0.0})
        assert got["a"] == pytest.approx(0.731059, abs=1e-5) and got["c"] == pytest.approx(0.0)


class TestIdentity:
    FULL = [("3", 3000000, "G", "A", "0/1"), ("4", 4000000, "T", "C", "0/1"), ("5", 5000000, "C", "G", "1/1")]

    def test_the_score_is_the_weighted_sum_with_no_probability(self, score) -> None:
        # 0.4 * 1 (A) - 0.1 * 1 (T) + 0.5 * 2 (G) = 1.3
        (row,) = _predict(score, self.FULL)
        assert (row.link, row.status, row.outcome, row.probability) == ("identity", "called", None, None)
        assert row.linear_predictor == pytest.approx(1.3) and row.weight_coverage == pytest.approx(1.0)

    def test_a_starting_value_is_added_to_the_sum(self, score) -> None:
        """Format 0.16 (RM757): an identity model may state one `constant` row, read under the outcome ""."""
        (row,) = _predict(score.model_copy(update={"constants": {"": -2.0}}), self.FULL)
        assert row.status == "called" and row.linear_predictor == pytest.approx(1.3 - 2.0)

    def test_above_the_modules_floor_the_score_is_given_and_the_gap_named(self, score) -> None:
        # rs900000013 (weight 0.5 of 1.0) unread: coverage 0.5 meets the authored floor of 0.5. 0.4 - 0.1 = 0.3.
        # The score is given, as a score from part of the model: "partial", never plain "called".
        (row,) = _predict(score, self.FULL[:2])
        assert row.status == "partial" and row.linear_predictor == pytest.approx(0.3)
        assert row.missing_sites == ["rs900000013"] and row.weight_coverage == pytest.approx(0.5)

    def test_below_the_floor_it_is_not_assessed(self, score) -> None:
        (row,) = _predict(score, self.FULL[1:2])
        assert row.status == "not_assessed" and row.linear_predictor is None
        assert row.missing_sites == ["rs900000011", "rs900000013"] and "50%" in row.reason


def test_an_empty_module_writes_typed_empty_columns(tmp_path: Path) -> None:
    out = tmp_path / "empty_model.parquet"
    write_predictions([], out)
    frame = pl.read_parquet(out)
    assert frame.height == 0 and dict(frame.schema) == MODEL_PREDICTION_SCHEMA


def test_the_parquet_has_one_row_per_outcome(colour_info, tmp_path: Path) -> None:
    vcf = _rows([(*SITE_1, "0/1"), (*SITE_2, "0/1")]).lazy()
    path, predicted = call_model_module(vcf, "toy_colour", colour_info, build_restoration_context(vcf, 10_000),
                                        tmp_path / "toy_colour_model.parquet")
    frame = pl.read_parquet(path)
    assert predicted == 1 and frame["outcome"].to_list() == ["blue", "intermediate", "brown"]
    assert frame["probability"].sum() == pytest.approx(1.0) and frame["inputs"].list.len().to_list() == [2, 2, 2]


@pytest.mark.parametrize(("probability", "text"), [(0.004, "under 1%"), (0.481, "48%"), (0.995, "over 99%"), (0.5, "50%")])
def test_a_probability_is_never_shown_as_zero_or_certain(probability: float, text: str) -> None:
    assert probability_text(probability) == text


def test_the_reading_sentence_counts_what_was_inferred() -> None:
    assert model_reading_sentence(2, 2, 0) == "All 2 positions were read directly from your file."
    assert model_reading_sentence(6, 5, 1).startswith("5 of the 6 positions were read directly from your file. The other one")
    assert model_reading_sentence(2, 0, 2).startswith("None of the 2 positions was read directly")


def _engine(tmp_path: Path, monkeypatch, infos: dict[str, ModuleInfo], records, restore: bool = False):
    """The real engine on a small callset, with the compiled modules injected into discovery."""
    for name, info in infos.items():
        monkeypatch.setitem(hf_logic.MODULE_INFOS, name, info)
    monkeypatch.setattr(hf_modules, "DISCOVERED_MODULES", [*hf_modules.DISCOVERED_MODULES, *infos])
    monkeypatch.setattr(report_logic, "discover_hf_modules", lambda: {**hf_logic.MODULE_INFOS, **infos})
    if restore:
        real = hf_logic.build_restoration_context

        def forced(*args, **kwargs) -> RestorationContext:
            base = real(*args, **kwargs)
            return RestorationContext(called_sites=base.called_sites, mode=base.mode, scope=CallsetScope.WGS,
                                      scope_reason="forced for this test", max_flank_bp=10_000)

        monkeypatch.setattr(hf_logic, "build_restoration_context", forced)
    normalized = tmp_path / "sample.parquet"
    _rows(records).write_parquet(normalized)
    out_dir = tmp_path / "modules"
    config = HfModuleAnnotationConfig(vcf_path=str(normalized), user_name="t", modules=list(infos), output_dir=str(out_dir))
    manifest, _ = hf_logic.annotate_vcf_with_all_modules(logging.getLogger("t"), normalized, config, "t", "sample", normalized)
    return manifest, out_dir


class TestEngineDispatch:
    def test_a_model_module_is_evaluated_not_skipped(self, colour_info, tmp_path: Path, monkeypatch) -> None:
        manifest, out_dir = _engine(tmp_path, monkeypatch, {"toy_colour": colour_info}, [(*SITE_1, "0/1"), (*SITE_2, "0/1")])
        assert manifest.skipped_modules == {} and manifest.failed_modules == {}
        assert (out_dir / "toy_colour_model.parquet").exists()
        assert not (out_dir / "toy_colour_weights.parquet").exists()
        entry = next(m for m in manifest.modules if m.module == "toy_colour")
        assert (entry.kind, entry.lead_table) == ("model", "model_terms") and entry.model_path is not None
        assert manifest.model_predictions == {"toy_colour": {"called": 1}} and manifest.total_models_predicted == 1
        # A prediction is never folded into the variant or phenotype totals.
        assert (manifest.total_variants_annotated, manifest.total_phenotypes_called) == (0, 0)
        frame = pl.read_parquet(out_dir / "toy_colour_model.parquet")
        assert dict(zip(frame["outcome"], frame["probability"])) == pytest.approx(
            {"blue": 0.481024, "intermediate": 0.291756, "brown": 0.227220}, abs=1e-5)

    def test_a_model_that_cannot_be_read_is_recorded_as_not_assessed(self, colour_info, tmp_path, monkeypatch) -> None:
        manifest, out_dir = _engine(tmp_path, monkeypatch, {"toy_colour": colour_info}, [(*SITE_1, "0/1")])
        assert manifest.model_predictions == {"toy_colour": {"not_assessed": 1}} and manifest.total_models_predicted == 0
        assert manifest.failed_modules == {} and (out_dir / "toy_colour_model.parquet").exists()

    def test_a_failure_in_the_model_caller_is_recorded_for_that_module(self, colour_info, tmp_path, monkeypatch) -> None:
        def broken(*args, **kwargs):
            raise RuntimeError("terms unreadable")

        monkeypatch.setattr(hf_logic, "call_model_module", broken)
        manifest, _ = _engine(tmp_path, monkeypatch, {"toy_colour": colour_info}, [(*SITE_1, "0/1")])
        assert manifest.failed_modules == {"toy_colour": "RuntimeError: terms unreadable"} and manifest.modules == []


class TestReport:
    def _report(self, tmp_path, monkeypatch, infos, records, restore=False) -> Path:
        _manifest, out_dir = _engine(tmp_path, monkeypatch, infos, records, restore)
        return generate_longevity_report(out_dir, tmp_path / "report.html", module_names=list(infos))

    def test_the_section_says_the_outcome_each_probability_and_how_it_was_read(self, colour_info, tmp_path, monkeypatch) -> None:
        report = self._report(tmp_path, monkeypatch, {"toy_colour": colour_info}, [(*SITE_1, "0/1"), NEIGHBOURS[1]], restore=True)
        html = report.read_text(encoding="utf-8")
        text = " ".join(html.split())
        assert "Toy colour model" in html and 'id="module-toy_colour"' in html
        assert "Most likely: blue (47%)" in text
        assert "most likely outcome for you is <strong>blue</strong>, with a probability of 47%" in text
        assert "intermediate 36%, brown 17%" in text
        assert "No outcome is more likely than not" in text
        assert "statistical prediction from 2 positions" in text
        assert "1 of the 2 positions was read directly from your file. The other one is not listed" in text
        assert "named the right outcome for 9 in 10" in text  # the module README's stated accuracy
        assert "built from people of European ancestry" in text
        assert text.index("How each position was read") < text.index("A probability describes how often")
        assert html.count('class="model-position"') == 2 and html.count('data-evidence="restored_hom_ref"') == 1
        manifest = json.loads(run_manifest_path(report).read_text(encoding="utf-8"))
        (record,) = manifest["predictions"]
        assert (record["module"], record["model"], record["status"], record["most_likely"]) == ("toy_colour", "toy", "inferred", "blue")
        assert {o["outcome"]: o["shown"] for o in record["outcomes"]} == {"blue": "47%", "intermediate": "36%", "brown": "17%"}
        assert sum(o["probability"] for o in record["outcomes"]) == pytest.approx(1.0)
        assert [(i["rsid"], i["genotype"], i["effect_copies"], i["call_status"]) for i in record["inputs"]] == [
            ("rs900000001", "A/G", 1, "called"), ("rs900000002", "C/C", 2, "inferred")]
        assert [m["name"] for m in manifest["modules"]] == ["toy_colour"]
        assert [f for f in check_report(report, layout=False) if f.check == "prediction"][0].outcome == "passed"
        assert not [f for f in check_report(report, layout=False) if f.outcome == "failed"]

    @pytest.mark.parametrize(("old", "new", "said"), [
        ('<span class="model-pct">47%</span>', '<span class="model-pct">74%</span>', "shows '74%'"),
        ('data-most-likely="blue"', 'data-most-likely="brown"', "names 'brown' most likely"),
        ('data-sites-inferred="1"', 'data-sites-inferred="0"', "states 0 inferred positions"),
        ('data-status="inferred"', 'data-status="called"', "the manifest records inferred"),
    ])
    def test_each_tampering_of_a_prediction_is_caught(self, colour_info, tmp_path, monkeypatch, old, new, said) -> None:
        report = self._report(tmp_path, monkeypatch, {"toy_colour": colour_info}, [(*SITE_1, "0/1"), NEIGHBOURS[1]], restore=True)
        html = report.read_text(encoding="utf-8")
        assert html.count(old) == 1
        report.write_text(html.replace(old, new), encoding="utf-8")
        failed = [f for f in check_report(report, layout=False) if f.outcome == "failed"]
        assert [f.check for f in failed] == ["prediction"] and said in failed[0].detail

    def test_a_withheld_prediction_shows_its_reason_and_no_probability(self, colour_info, tmp_path, monkeypatch) -> None:
        report = self._report(tmp_path, monkeypatch, {"toy_colour": colour_info}, [(*SITE_1, "0/1")])
        html = report.read_text(encoding="utf-8")
        text = " ".join(html.split())
        assert "This prediction could not be made from your file" in text and "rs900000002" in text
        assert "Most likely" not in text and 'class="model-outcome' not in html
        assert 'data-evidence="no_call"' in html
        (record,) = json.loads(run_manifest_path(report).read_text(encoding="utf-8"))["predictions"]
        assert (record["status"], record["outcomes"], record["missing_sites"]) == ("not_assessed", [], ["rs900000002"])
        assert not [f for f in check_report(report, layout=False) if f.outcome == "failed"]

    def test_an_identity_model_shows_its_score_against_the_published_reference(self, colour_info, score_info, tmp_path, monkeypatch) -> None:
        records = [(*SITE_1, "0/1"), (*SITE_2, "0/1"), *TestIdentity.FULL]
        report = self._report(tmp_path, monkeypatch, {"toy_colour": colour_info, "toy_score": score_info}, records)
        text = " ".join(report.read_text(encoding="utf-8").split())
        assert "Your score: 1.3" in text
        # (1.3 - 0.5) / 0.25 = 3.2
        assert "published average is 0.5 with a standard deviation of 0.25, so your score is 3.2 standard deviations above" in text
        assert "does not state how accurate the model was" in text  # toy_score has no README
        assert 'data-tab-label="Toy colour model"' in text and 'data-tab-label="Toy score model"' in text
        assert not [f for f in check_report(report, layout=False) if f.outcome == "failed"]
