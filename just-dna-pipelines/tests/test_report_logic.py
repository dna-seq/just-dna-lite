"""Tests for report generation logic (just_dna_pipelines.annotation.report_logic)."""

import json

import polars as pl
from phenotype_fixtures import compile_fixture, probe_local

from just_dna_pipelines.annotation.hf_modules import read_module_provenance
from just_dna_pipelines.annotation.module_prs import declared_scores, module_prs_view
from just_dna_pipelines.annotation.glance_findings import glance_findings, glance_table
from just_dna_pipelines.annotation.report_logic import _annotated_rows


def test_annotated_rows_keeps_weightless_module_matches():
    """Regression: weight-less modules (superhuman, ClinVar gene panels) carry weight=None on
    every variant. The report must not filter on weight or it shows 0 annotated variants even when
    the annotation matched (the v1->v2 superhuman '0 annotated' report bug, 2026-07)."""
    df = pl.DataFrame({
        "rsid": ["rs1", "rs2", "rs3"],
        "genotype": [["G", "G"], ["C", "T"], ["A", "A"]],
        # rs1/rs2 matched the module (module/conclusion/state populated); rs3 is an at-position
        # non-match from the left join (all module columns null).
        "module": ["superhuman", "superhuman", None],
        "conclusion": ["Low odor production", "Malaria resistance", None],
        "state": ["significant", "significant", None],
        "weight": [None, None, None],  # weight-less module
    })
    kept = _annotated_rows(df)
    assert kept.height == 2, kept
    assert set(kept["rsid"].to_list()) == {"rs1", "rs2"}
    # the old, buggy criterion would have dropped everything
    assert df.filter(pl.col("weight").is_not_null()).height == 0


def test_annotated_rows_unchanged_for_weighted_modules():
    """A weighted module (e.g. longevitymap) keeps exactly its matched rows — no regression."""
    df = pl.DataFrame({
        "rsid": ["rs1", "rs2"],
        "module": ["longevitymap", None],   # rs2 = at-position non-match
        "conclusion": ["assoc", None],
        "state": ["risk", None],
        "weight": [1.5, None],
    })
    kept = _annotated_rows(df)
    assert kept["rsid"].to_list() == ["rs1"]
    # for a weighted module this matches the legacy weight-based criterion
    assert kept.height == df.filter(pl.col("weight").is_not_null()).height


import pytest
from urllib.parse import unquote

from just_dna_pipelines.annotation.report_logic import (
    _variant_color,
    _variant_sign,
    _weight_color,
)


@pytest.mark.parametrize(
    "weight, state, expected_sign",
    [
        (1.5, None, 1),           # weighted module: sign from weight
        (-2.0, None, -1),
        (0.0, "protective", 1),   # weight-less protective (superhuman) -> beneficial via state
        (None, "protective", 1),
        (None, "risk", -1),       # weight-less risk (ClinVar gene panels)
        (None, "significant", 0), # 'significant' is not a direction -> neutral
        (None, None, 0),
        (2.0, "risk", 1),         # a real weight wins over state
    ],
)
def test_variant_sign_weight_then_state(weight, state, expected_sign):
    assert _variant_sign(weight, state) == expected_sign


def test_variant_color_protective_is_green_at_zero_weight():
    green = _variant_color(None, "protective")
    red = _variant_color(None, "risk")
    assert green.startswith("rgba(0,") and "160" in green   # protective -> green
    assert red.startswith("rgba(180,")                      # risk -> red
    assert _variant_color(None, "significant") == "transparent"  # no direction
    # a weighted variant still colors by its weight
    assert _variant_color(0.5, None) == _weight_color(0.5)


from just_dna_pipelines.annotation.report_logic import _effective_direction


@pytest.mark.parametrize(
    "weight, state, direction, expected_sign",
    [
        # 0.5 era: direction column empty, benefit derived from state (unchanged behavior)
        (None, "protective", "", 1),
        (None, "protective", None, 1),
        (None, "risk", "", -1),
        # 1.0 era: state dropped, direction is authoritative
        (None, None, "protective", 1),
        (None, None, "risk", -1),
        (None, None, "neutral", 0),
        (None, None, "unknown", 0),
        # populated direction wins over a (transitional) state
        (None, "risk", "protective", 1),
        # a real weight still wins over everything (weighted modules)
        (1.5, None, None, 1),
        (-2.0, "protective", "protective", -1),
    ],
)
def test_variant_sign_prefers_direction_then_state(weight, state, direction, expected_sign):
    assert _variant_sign(weight, state, direction) == expected_sign


def test_effective_direction_bridges_both_schemas():
    # authored direction present -> used verbatim (1.0)
    assert _effective_direction("protective", None, None) == "protective"
    # direction empty -> derived from legacy state (0.5)
    assert _effective_direction("", "protective", None) == "protective"
    assert _effective_direction(None, "risk", None) == "risk"
    # 'significant' + weight sign refinement, via the format's own leaf
    assert _effective_direction("", "significant", 0.7) == "protective"
    assert _effective_direction("", "significant", -0.7) == "risk"


def test_a_contested_direction_carries_no_sign_and_no_colour():
    """Format 0.7 (RM150) added `contested` to `VALID_DIRECTIONS`: the sources disagree about the
    *sign*, where `unknown` means nobody assessed it. It is a finding, not a direction, so it must
    not be coloured or counted as either benefit or risk — and it is authored-only, never derived
    from a legacy `state`, so a 0.5 artifact can never read it."""
    from just_dna_format.vocab import VALID_DIRECTIONS
    assert "contested" in VALID_DIRECTIONS
    assert _effective_direction("contested", "risk", 0.0) == "contested"
    assert _variant_sign(None, "risk", "contested") == 0
    assert _variant_color(None, "risk", "contested") == "transparent"
    # every member of the vocabulary maps to a sign the report can act on
    for member in VALID_DIRECTIONS:
        assert _variant_sign(None, None, member) in (-1, 0, 1)
    # and the word reaches the reader rather than being folded into "unknown"
    row = {"rsid": "rs1", "gene": "G", "genotype": ["A", "T"], "module": "m",
           "weight": None, "state": "risk", "direction": "contested"}
    html = _render(other_modules=[_module_data([_build_variant(row, {})])])
    assert "Contested" in html


def test_variant_color_direction_only_is_green():
    # a 1.0-style row (state gone, direction set, no weight) still colors green/red
    assert _variant_color(None, None, "protective").startswith("rgba(0,")
    assert _variant_color(None, None, "risk").startswith("rgba(180,")


# --------------------------------------------------------- 0.4 table families in the report

from just_dna_pipelines.annotation.report_logic import (
    _clin_sig_label,
    _effective_clin_sig,
    _evidence_rank,
    _genotype_alleles,
    _genotype_str,
    _zygosity,
)


@pytest.mark.parametrize(
    "genotype, expected_str, expected_zygosity",
    [
        # weights.parquet spells a genotype as a list of alleles
        (["G", "G"], "G/G", "hom"),
        (["C", "T"], "C/T", "het"),
        # the 0.4 families (pharm_variants and friends) carry the authored string. Splitting it
        # character-wise produced "G///G" and read zygosity off the separator.
        ("G/G", "G/G", "hom"),
        ("C/T", "C/T", "het"),
        # single-allele calls on MT/chrY have no zygosity to report
        (["A"], "A", ""),
        ("A", "A", ""),
        (None, "", ""),
    ],
)
def test_genotype_helpers_accept_both_representations(genotype, expected_str, expected_zygosity):
    assert _genotype_str(genotype) == expected_str
    assert _zygosity(genotype) == expected_zygosity


def test_genotype_alleles_drops_empty_fragments():
    """A trailing or doubled separator must not become a phantom allele."""
    assert _genotype_alleles("G//G") == ["G", "G"]
    assert _genotype_alleles("G/") == ["G"]


def _row_clin_sig_label(row: dict) -> str:
    """What the report shows for a parquet row: the effective tier, rendered.

    `_build_variant` does exactly this pair — `_effective_clin_sig` to settle the tier across the
    format transition, then `_clin_sig_label` to render it — so the tests below exercise the same
    path the report takes rather than a display helper on its own.
    """
    return _clin_sig_label(
        _effective_clin_sig(
            row.get("clin_sig"), row.get("pathogenic"), row.get("benign"), row.get("clinvar")
        )
    )


def test_clin_sig_prefers_typed_column_over_booleans():
    """The ClinVar panels set pathogenic=True for both pathogenic and likely_pathogenic.
    Keying the report on the boolean collapses those two calls; clin_sig does not."""
    assert _row_clin_sig_label({
        "clin_sig": "likely_pathogenic",
        "clinvar": True,
        "pathogenic": True,
        "benign": False,
    }) == "Likely pathogenic"
    assert _row_clin_sig_label({"clin_sig": "pathogenic", "pathogenic": True}) == "Pathogenic"
    assert _row_clin_sig_label({"clin_sig": "uncertain_significance"}) == "Uncertain significance"


def test_clin_sig_falls_back_to_booleans_when_typed_column_empty():
    assert _row_clin_sig_label({"clin_sig": None, "pathogenic": True}) == "Pathogenic"
    assert _row_clin_sig_label({"clin_sig": "", "benign": True}) == "Benign"
    assert _row_clin_sig_label({}) == ""


def test_a_clinvar_record_that_is_neither_pathogenic_nor_benign_is_vus():
    """Not "" — a ClinVar record with both calls false is uncertain significance.

    This is the format's own `clin_sig_from_booleans` leaf rather than a rule of ours, and it is
    the one case where deriving beats reporting nothing: the variant *was* reviewed, and saying so
    is different from saying nothing is known.
    """
    assert _row_clin_sig_label({"clinvar": True}) == "Uncertain significance"
    assert _row_clin_sig_label({"clinvar": True, "pathogenic": False, "benign": False}) == (
        "Uncertain significance"
    )


def test_evidence_rank_orders_clinpgx_tiers_strongest_first():
    levels = ["2B", "1A", "3", "1B", "2A", "4"]
    assert sorted(levels, key=_evidence_rank, reverse=True) == ["1A", "1B", "2A", "2B", "3", "4"]
    # every non-pharmacogenomics module carries an empty level and must not outrank a real one
    assert _evidence_rank("") < _evidence_rank("4")
    assert _evidence_rank(None) < _evidence_rank("4")
    assert _evidence_rank("nonsense") < _evidence_rank("4")


# ============================================================ 0.5 contract: the annotations join

from pathlib import Path

from just_dna_pipelines.annotation.hf_modules import ModuleInfo
from just_dna_pipelines.annotation.report_logic import (
    _annotations_keying,
    _build_variant,
    _effective_clin_sig,
    _genotype_join_key,
    build_report_credits,
    load_annotated_weights,
    load_module_credits,
)

V1_PORT = Path(__file__).resolve().parents[2] / "data" / "interim" / "v1_port"


def _weights_frame() -> pl.DataFrame:
    """Two variants; rs1 is poly-effect (two real annotations), rs2 has one."""
    return pl.DataFrame(
        {
            "rsid": ["rs1", "rs2"],
            "variant_key": ["rs1", "rs2"],
            "genotype": [["A", "G"], ["C", "C"]],
            "phased": [False, False],
            "module": ["m", "m"],
            "weight": [1.0, -1.0],
            "state": ["risk", "protective"],
        }
    )


def _annotations_frame(era: str) -> pl.DataFrame:
    """The same two variants' annotations, spelled the way each artifact generation spells them."""
    base = {
        "rsid": ["rs1", "rs1", "rs2"],
        "gene": ["G1", "G1", "G2"],
        "category": ["lipids", "lipids", "insulin"],
        "phenotype": ["p1", "p2", "p3"],
    }
    if era == "rsid":
        return pl.DataFrame(base)
    base["variant_key"] = ["rs1", "rs1", "rs2"]
    if era == "variant_key":
        return pl.DataFrame(base)
    # 0.6 / RM80: the annotation is keyed by the genotype it applies to
    base["genotype"] = ["A/G", "G/G", "C/C"]
    return pl.DataFrame(base)


@pytest.mark.parametrize("era", ["rsid", "variant_key", "genotype"])
def test_annotations_join_never_inflates_the_variant_count(tmp_path, era):
    """Regression: joining annotations on rsid fanned a poly-effect variant out into one report row
    per annotation. Measured on real data at coronary 81 -> 231 (x2.85), lipidmetabolism x2.73,
    vo2max x2.15 — silently inflating total_variants and every count derived from it."""
    weights_path = tmp_path / "m_weights.parquet"
    _weights_frame().write_parquet(weights_path)
    ann_path = tmp_path / "annotations.parquet"
    _annotations_frame(era).write_parquet(ann_path)

    info = ModuleInfo(
        name="m", repo_id="local", path=str(tmp_path),
        lead_table="weights", lead_url=str(weights_path),
        weights_url=str(weights_path), annotations_url=str(ann_path),
    )

    out = load_annotated_weights(weights_path, "m", info)
    assert out.height == 2, f"{era} keying inflated {2} rows to {out.height}"
    # the annotation actually landed
    assert set(out["gene"].to_list()) == {"G1", "G2"}


def test_annotations_keying_is_detected_from_the_columns_present():
    """Three generations of artifact are in circulation at once, so the key is detected, not assumed."""
    schema = pl.Schema({"genotype": pl.List(pl.String), "variant_key": pl.String})
    assert _annotations_keying(
        ["variant_key", "genotype"], ["variant_key", "genotype", "gene"], schema
    ) == "genotype"
    assert _annotations_keying(
        ["variant_key", "genotype"], ["variant_key", "gene"], schema
    ) == "variant_key"
    assert _annotations_keying(["rsid"], ["rsid", "gene"], schema) == "rsid"
    # a 0.4-family lead table stores the genotype as a string, so it cannot take the genotype key
    str_schema = pl.Schema({"genotype": pl.String, "variant_key": pl.String})
    assert _annotations_keying(
        ["variant_key", "genotype"], ["variant_key", "genotype"], str_schema
    ) == "variant_key"


def test_genotype_join_key_matches_the_compilers_round_trip():
    """The rebuilt key must be the spelling `reverse_module` re-emits: phased keeps authored order,
    unphased is sorted. Ground truth is the compiler's own splitter, not a hardcoded string."""
    from just_dna_compiler.compiler import _split_genotype

    for authored, phased in [("A|G", True), ("G|A", True), ("A/G", False), ("C/C", False), ("A", False)]:
        alleles = _split_genotype(authored)
        assert _genotype_join_key(alleles, phased) == authored, authored

    # phase is not folded away: A|G and G|A stay distinct keys
    assert _genotype_join_key(["A", "G"], True) != _genotype_join_key(["G", "A"], True)
    # unphased is, because the grammar requires the sorted spelling
    assert _genotype_join_key(["G", "A"], False) == _genotype_join_key(["A", "G"], False) == "A/G"


# ============================================================ clin_sig as the primary clinical axis


def test_clin_sig_column_wins_over_the_lossy_booleans():
    """The booleans cannot express `likely_pathogenic`. Our ClinVar panels populate the column AND
    the booleans, so reading the boolean rendered 214,827 likely_pathogenic rows identically to
    402,174 pathogenic ones."""
    assert _effective_clin_sig("likely_pathogenic", True, False, True) == "likely_pathogenic"
    assert _effective_clin_sig("likely_benign", False, True, True) == "likely_benign"


def test_clin_sig_is_derived_when_only_the_legacy_booleans_are_present():
    assert _effective_clin_sig("", True, False, True) == "pathogenic"
    assert _effective_clin_sig(None, False, True, True) == "benign"
    assert _effective_clin_sig(None, False, False, True) == "uncertain_significance"
    # nothing established -> nothing said, rather than a fabricated default
    assert _effective_clin_sig(None, None, None, None) == ""
    assert _effective_clin_sig(None, False, False, False) == ""


# ==================================================== render-if-present: the axes our corpus lacks

import urllib.parse

from just_dna_pipelines.annotation.report_logic import (
    _AUTHORED_AXES,
    TABLE_PREVIEW_ROWS,
    build_module_report_data,
    apply_directionality,
    build_pharmacogenomics_report_data,
    module_authors_weights,
    module_is_directional,
    report_environment,
    report_filename_stem,
    report_title_for_modules,
)


def _render(**context) -> str:
    env = report_environment()
    ctx = {
        "report_title": "Synthetic Report",
        "report_description": "Synthetic report description.",
        # Read from the module rather than restated, so the preview cut-off has one definition
        # across the Python side, the pre-collapsed markup, and the inline JS constant.
        "preview_row_limit": TABLE_PREVIEW_ROWS,
        "user_name": "t", "sample_name": "s", "longevity": None,
        "other_modules": [], "pgx_modules": [], "credits": [],
        "module_provenance": [], "module_exclusions": [],
        "module_display_names": {},
    }
    ctx.update(context)
    return env.get_template("longevity_report.html.j2").render(**ctx)


def _module_data(variants: list[dict]) -> dict:
    return {
        "module_name": "synthetic", "display_name": "Synthetic",
        "variants": variants,
        "summary": {"total_variants": len(variants), "directional": apply_directionality(variants),
                    "weighted": any(v["weight"] for v in variants),
                    "total_positive": 0, "total_negative": 0, "total_weight": 0.0},
    }


# --- Direction: a signed weight is only good or bad when the module says so ---------------------

def _trait_row(rsid: str, weight: float, direction: str) -> dict:
    return {"rsid": rsid, "gene": "G", "genotype": ["A", "T"], "module": "m",
            "weight": weight, "state": "significant", "direction": direction}


@pytest.mark.parametrize("directions,expected", [
    (["unknown", "neutral", "unknown"], False),   # a personality/taste module: signs mean "more of the trait"
    (["unknown", "risk", "neutral"], True),       # one real direction makes the module evaluative
    (["protective", "neutral"], True),
])
def test_a_module_is_evaluative_only_when_a_row_has_a_direction(directions, expected) -> None:
    variants = [_build_variant(_trait_row(f"rs{i}", w, d), {})
                for i, (w, d) in enumerate(zip([0.4, -0.3, 0.2], directions))]
    signed_colours = [v["weight_color"] for v in variants]
    assert apply_directionality(variants) is expected
    if expected:
        assert [v["weight_color"] for v in variants] == signed_colours
    else:
        assert {v["weight_color"] for v in variants} == {"transparent"}
        assert any(c != "transparent" for c in signed_colours), "the fixture must carry colours to strip"


@pytest.mark.parametrize(("directions", "kept"), [
    (["unknown", "neutral", "contested"], ["", "", "contested"]),
    (["risk", "neutral", "contested"], ["risk", "neutral", "contested"]),
], ids=["trait-module", "evaluative-module"])
def test_a_trait_module_shows_no_placeholder_direction(directions: list[str], kept: list[str]) -> None:
    """just-dna-curation's review of sleep_rhythm_quirks 1.0.0 (2026-11-30): the detail panel and the
    AI prompt said "Direction: Neutral" on rows whose prose said which way the trait moves. A trait
    module's direction is a placeholder on every row; `contested` is a finding and stays."""
    variants = [_build_variant(_trait_row(f"rs{i}", w, d), {})
                for i, (w, d) in enumerate(zip([0.4, -0.3, 0.2], directions))]
    apply_directionality(variants)
    assert [v["direction"] for v in variants] == kept
    for v in variants:
        prompts = {urllib.parse.unquote(link["url"]) for link in v["ai_explain_links"]}
        assert prompts and all(("Direction:" in p) is bool(v["direction"]) for p in prompts)
    html = _render(other_modules=[_module_data(variants)])
    assert ("<th>Direction</th><td>The module marks this result as neither higher nor lower risk</td>" in html) is ("neutral" in kept)


def test_a_trait_module_renders_no_positive_or_negative_boxes() -> None:
    trait = _module_data([_build_variant(_trait_row("rs1", 0.4, "unknown"), {}),
                          _build_variant(_trait_row("rs2", -0.3, "neutral"), {})])
    html = _render(other_modules=[trait])
    assert '<div class="label">Positive, of' not in html and '<div class="label">Net weight</div>' not in html
    assert "not counted as positive or negative" in html
    risky = _module_data([_build_variant(_trait_row("rs1", 0.4, "risk"), {})])
    html = _render(other_modules=[risky])
    assert '<div class="label">Positive, of' in html and "not counted as positive or negative" not in html


def test_report_identity_uses_the_curated_single_module_name():
    assert report_title_for_modules(["longevitymap"]) == "Longevity Variants"
    assert report_filename_stem(["longevitymap"]) == "longevity_variants"
    assert report_title_for_modules(["coronary"]) == "Coronary Artery Disease"
    assert report_filename_stem(["coronary"]) == "coronary_artery"


def test_multi_module_report_identity_is_neutral():
    modules = ["longevitymap", "coronary"]
    assert report_title_for_modules(modules) == "Genomic Analysis Report"
    assert report_filename_stem(modules) == "report"


def test_variant_tables_show_ten_rows_and_offer_open_all_at_the_bottom():
    variants = []
    for index in range(TABLE_PREVIEW_ROWS + 2):
        row = {
            "rsid": f"rs{index}",
            "gene": "GENE",
            "genotype": ["A", "T"],
            "module": "synthetic",
            "weight": 0.5,
            "state": "risk",
        }
        variants.append(_build_variant(row, {}))

    html = _render(other_modules=[_module_data(variants)])

    row_count = TABLE_PREVIEW_ROWS + 2
    assert (
        f"Showing first <strong>{TABLE_PREVIEW_ROWS}</strong> of {row_count} rows" in html
    )
    assert html.count('class="variant-summary preview-overflow"') == 2
    assert ">Open all</button>" in html
    assert "toggleTableRows" in html
    table_start = html.index('<table class="ui variants">')
    table_end = html.index("</table>", table_start)
    toolbar = html.index('<div class="table-toolbar">', table_end)
    assert toolbar > table_end


def test_each_rsid_row_links_four_ai_assistants_with_variant_context():
    row = {
        "rsid": "rs429358",
        "gene": "APOE",
        "genotype": ["C", "T"],
        "module": "synthetic",
        "weight": -0.8,
        "state": "risk",
        "conclusion": "Associated with altered lipid transport.",
    }
    variant = _build_variant(row, {"rs429358": [{"pmid": "123456"}]})

    assert [link["provider"] for link in variant["ai_explain_links"]] == [
        "chatgpt",
        "claude",
        "perplexity",
        "grok",
    ]
    decoded_prompts = [
        urllib.parse.unquote(link["url"].split("q=", maxsplit=1)[1])
        for link in variant["ai_explain_links"]
    ]
    assert len(set(decoded_prompts)) == 1
    prompt = decoded_prompts[0]
    assert "RSID: rs429358" in prompt
    assert "Gene: APOE" in prompt
    assert "My genotype: C/T" in prompt
    assert "Supporting PubMed IDs: 123456" in prompt
    assert "do not diagnose or recommend treatment" in prompt

    html = _render(other_modules=[_module_data([variant])])
    assert "<th>AI explain<span" in html
    assert html.count('class="ai-explain-link ') == 4
    for provider in ("ChatGPT", "Claude", "Perplexity", "Grok"):
        assert f"Ask {provider} to explain rs429358" in html
    assert 'viewBox="0 0 512 512"' in html
    # The glyphs are defined once and referenced per row. Inlining the paths in every row cost
    # ~5 kB a variant (1 MB on a 206-variant report) for four copies of the same four icons.
    assert html.count("M210.484 312.759L343.465 210.383") == 1
    assert html.count('<use href="#ai-icon-') == 4
    assert "M14.234 10.162 22.977 0" not in html
    header = re.search(r'<table class="ui variants">\s*<thead>(.*?)</thead>', html, re.S).group(1)
    assert f'colspan="{header.count("<th")}"' in html


def test_ai_explain_cell_has_no_external_links_without_an_rsid():
    variant = _build_variant(
        {"rsid": "", "gene": "GENE", "genotype": ["A", "T"], "weight": 0.2},
        {},
    )

    assert variant["ai_explain_links"] == []
    html = _render(other_modules=[_module_data([variant])])
    assert "<th>AI explain<span" in html
    assert 'class="ai-explain-link ' not in html


# ==================================================== the web UI's local-model button

import math
import re

from just_dna_pipelines.annotation.report_logic import (
    AI_EXPLAIN_ASSISTANTS,
    LOCAL_MODEL_EXPLAIN_SNIPPET,
    _build_phenotype_ai_links,
    _build_phenotype_ai_prompt,
    _build_variant_ai_prompt,
)

# Characters a naive encoder mangles: `+` reads back as a space, `&` and `#` end the parameter.
_AWKWARD_CONCLUSION = "Carriers of A+B differ by 5% & more #1; see ?q=x"


@pytest.mark.parametrize("provider,base_url", AI_EXPLAIN_ASSISTANTS)
def test_every_assistant_link_carries_the_whole_question_in_q(provider: str, base_url: str) -> None:
    """The local-model button sends the question it reads from a sibling link's `q` parameter.

    The served report gets the button from just_dna_lite.local_llm, and it keeps no copy of the question of
    its own, so every base URL must end in `?q=` and the parameter must decode to the full prompt.
    """
    assert base_url.endswith("?q="), f"{provider}'s link would hide the question from the local-model button"
    variant = _build_variant(
        {"rsid": "rs429358", "gene": "APOE", "genotype": ["C", "T"], "weight": -0.8,
         "conclusion": _AWKWARD_CONCLUSION},
        {},
    )
    phenotype = {"gene": "ABO", "status": "called", "phenotype": "Blood group A+",
                 "readings": [{"phenotype": "Blood group A+", "conclusions": [_AWKWARD_CONCLUSION]}],
                 "sites": [{"rsid": "rs8176719", "chrom": "9", "start": 133257521, "ref": "T",
                            "observed": ["T", "TC"], "evidence": "called"}]}
    for links, prompt in (
        (variant["ai_explain_links"], _build_variant_ai_prompt(variant)),
        (_build_phenotype_ai_links("Blood groups", phenotype), _build_phenotype_ai_prompt("Blood groups", phenotype)),
    ):
        url = next(link["url"] for link in links if link["provider"] == provider.lower())
        query = urllib.parse.urlsplit(url).query
        # parse_qs decodes `+` as a space, exactly like the browser's URLSearchParams.
        assert urllib.parse.parse_qs(query, keep_blank_values=True) == {"q": [prompt]}
        assert _AWKWARD_CONCLUSION in prompt


def test_a_rendered_report_has_the_hooks_the_local_model_button_needs() -> None:
    """The snippet appends to every `.ai-explain-links` and reads `q` from an `a.ai-explain-link`."""
    snippet = LOCAL_MODEL_EXPLAIN_SNIPPET.read_text(encoding="utf-8")
    assert 'querySelectorAll(".ai-explain-links")' in snippet
    assert 'querySelectorAll("a.ai-explain-link[href]")' in snippet
    assert 'searchParams.get("q")' in snippet
    # The answer is model output: it reaches the page as text, never as markup.
    assert "innerHTML" not in snippet
    # Served verbatim, never rendered by Jinja.
    assert "{{" not in snippet and "{%" not in snippet

    variants = [
        _build_variant({"rsid": f"rs{i}", "gene": "APOE", "genotype": ["C", "T"], "weight": 0.1}, {})
        for i in (1, 2)
    ]
    html = _render(other_modules=[_module_data(variants)])
    assert html.count('<div class="ai-explain-links" data-q="') == len(variants)
    for i in (1, 2):
        start = html.index(f"Ask ChatGPT to explain rs{i}.")
        container = html[html.rindex('<div class="ai-explain-links"', 0, start):html.index("</div>", start)]
        # The question once, on the container; each link only its base URL, which the page completes on use
        # (RM14: four copies per row were 69% of a 41 MB report).
        assert f"RSID%3A%20rs{i}" in re.search(r'data-q="([^"]+)"', container).group(1)
        hrefs = re.findall(r'<a\s+class="ai-explain-link [a-z]+"\s+href="([^"]+)"', container)
        assert hrefs == [base for _, base in AI_EXPLAIN_ASSISTANTS]
    assert 'var stored = container.getAttribute("data-q");' in snippet
    # The page's own function puts the repeated sentences back; an older report has none, and needs none.
    assert "window.wholeQuestion(stored)" in snippet and "function wholeQuestion(q)" in html
    # The generator never writes the button: only the backend adds it, while serving.
    assert "JUST_DNA_LOCAL_LLM" not in html and "local-llm-panel" not in html


def test_a_populated_0_5_axis_reaches_the_html():
    """The test that keeps the deferral honest.

    Every module in our corpus is a Gen-I port authored against 0.2 and mechanically uplifted, so
    these axes are empty everywhere — that is a property of the corpus, not of the format. A newly
    authored module will carry them, and this fails the day the view model or the macro starts
    dropping a populated column, which is the defect this whole pass exists to undo.
    """
    populated = {
        "effect_size": "1.42", "effect_measure": "OR", "effect_allele": "T",
        "stat_significance": "genome_wide", "negatives": "raised risk of inflammatory bowel disease",
        "trait_efo_id": "EFO:0001645", "flags": "low_coverage",
        "priority": "high", "population": "European", "p_value": "3e-9",
    }
    row = {"rsid": "rs1", "gene": "G", "genotype": ["A", "T"], "module": "m",
           "weight": 0.5, "state": "risk", **populated}
    variant = _build_variant(row, {})

    # the view model carries every one
    for axis, value in populated.items():
        assert variant[axis] == value, axis

    html = _render(other_modules=[_module_data([variant])])
    for axis, value in populated.items():
        assert value in html, f"{axis}={value!r} never reached the rendered report"
    # `negatives` is the format's adverse/trade-off counterpart to `conclusion`, not a scope limit.
    assert "Possible downsides" in html and "Does not apply to" not in html


def test_the_0_7_study_columns_render_as_a_pair_and_only_when_present():
    """`statistical_test` (RM140) and `confidence`/`confidence_unit` (RM160) are optional study
    columns. Render-if-present at the *column* level: a variant whose studies carry neither gets
    the four-column table it always had, and `confidence` never renders without its unit."""
    bare = [{"pmid": "111", "population": "EUR", "p_value": "1e-5", "conclusion": "c",
             "study_design": "GWAS", "statistical_test": "", "confidence": "",
             "confidence_unit": ""}]
    rich = bare + [{"pmid": "222", "population": "EAS", "p_value": "2e-5", "conclusion": "d",
                    "study_design": "meta-analysis", "statistical_test": "logistic regression",
                    "confidence": "accepted", "confidence_unit": "civic_evidence_status"}]
    row = {"rsid": "rs1", "gene": "G", "genotype": ["A", "T"], "module": "m",
           "weight": 0.5, "state": "risk"}

    html_bare = _render(other_modules=[_module_data([_build_variant(row, {"rs1": bare})])])
    assert "<th>Analysis</th>" not in html_bare
    assert "Source confidence" not in html_bare

    html_rich = _render(other_modules=[_module_data([_build_variant(row, {"rs1": rich})])])
    assert "<th>Analysis</th>" in html_rich and "logistic regression" in html_rich
    assert "Source confidence" in html_rich
    assert "accepted" in html_rich and "civic_evidence_status" in html_rich


def test_a_pharm_variant_citation_renders_beside_its_evidence_grade():
    """`pharm_variants.pmid` (0.7, RM132) cites this row's own claim; `evidence_level` is somebody
    else's grading of it. Different axes: both rows, and the citation links PubMed."""
    row = {"rsid": "rs4149056", "gene": "SLCO1B1", "genotype": "C/C", "module": "m",
           "weight": 0.0, "drug": "simvastatin", "evidence_level": "1A", "pmid": "24918167"}
    variant = _build_variant(row, {})
    assert variant["pmid"] == "24918167"
    html = _render(other_modules=[_module_data([variant])])
    assert "https://pubmed.ncbi.nlm.nih.gov/24918167/" in html
    # The grade in words, its code after it, never the bare code (Anton, 2026-12-23: "wtf is 1A?").
    assert "Guideline-backed (ClinPGx level 1A)" in html and "<td>1A</td>" not in html

    # a weights-led row states no pmid of its own and gets no citation row
    plain = _build_variant({"rsid": "rs1", "gene": "G", "genotype": ["A", "T"], "module": "m",
                            "weight": 0.5, "state": "risk"}, {})
    assert plain["pmid"] == ""
    assert "<th>Citation</th>" not in _render(other_modules=[_module_data([plain])])


def test_a_discordant_clinical_call_is_badged_and_nothing_picks_a_side(tmp_path):
    """Format 0.7 (RM130): `clin_sig_concordance.parquet` says whether the authorities consulted
    agree with each other, per `(variant_key, genotype)`. `discordant` renders an "Authorities
    disagree" note beside the module's own tier; every other member, and a module without the
    table, renders nothing — an authority that could not be consulted is not agreement, and its
    absence is not a finding. No module we hold carries the table yet (no reference example does
    either), so the fixture is built from the format's own row model: the model is the contract."""
    from just_dna_format.concordance import ClinSigConcordanceRow
    from just_dna_pipelines.annotation.report_logic import load_annotated_weights

    weights = pl.DataFrame({
        "rsid": ["rs1", "rs2", "rs3", "rs4"],
        "variant_key": ["rs1", "rs2", "rs3", "rs4"],
        "genotype": [["T", "A"], ["G", "G"], ["C", "T"], ["A", "A"]],
        "phased": [False, False, False, False],
        "module": ["m"] * 4,
        "weight": [0.0] * 4,
        "clin_sig": ["pathogenic", "benign", "likely_pathogenic", "pathogenic"],
        "conclusion": ["c1", "c2", "c3", "c4"],
    })
    weights_path = tmp_path / "m_weights.parquet"
    weights.write_parquet(weights_path)

    rows = [
        # authored `A/T` is the sorted spelling `_genotype_key_expr` rebuilds from ["T", "A"]
        ClinSigConcordanceRow(variant_key="rs1", genotype="A/T", authored_clin_sig="pathogenic",
                              authority_concordance="discordant", authored_position="matches_some",
                              opposed=True, checked_at="2026-09-21T00:00:00Z"),
        ClinSigConcordanceRow(variant_key="rs2", genotype="G/G", authored_clin_sig="benign",
                              authority_concordance="concordant", authored_position="matches_all",
                              opposed=False, checked_at="2026-09-21T00:00:00Z"),
        ClinSigConcordanceRow(variant_key="rs3", genotype="C/T", authored_clin_sig="likely_pathogenic",
                              authority_concordance="unchecked", authored_position="unchecked",
                              opposed=False, checked_at="2026-09-21T00:00:00Z"),
        # a discordant record for a genotype the module does not carry must not leak onto rs4
        ClinSigConcordanceRow(variant_key="rs4", genotype="A/G", authored_clin_sig="pathogenic",
                              authority_concordance="discordant", authored_position="matches_none",
                              opposed=False, checked_at="2026-09-21T00:00:00Z"),
    ]
    concordance_path = tmp_path / "clin_sig_concordance.parquet"
    pl.DataFrame([r.model_dump() for r in rows]).write_parquet(concordance_path)

    info = ModuleInfo(name="m", repo_id="local", path=str(tmp_path), lead_table="weights",
                      lead_url=str(weights_path), concordance_url=str(concordance_path))
    enriched = load_annotated_weights(weights_path, "m", info)
    assert enriched.height == weights.height, "the concordance join must not fan rows out"
    variants = {v["rsid"]: v for v in (_build_variant(r, {}) for r in enriched.iter_rows(named=True))}

    assert variants["rs1"]["clin_sig_contested"] is True and variants["rs1"]["clin_sig_opposed"] is True
    for rsid in ("rs2", "rs3", "rs4"):
        assert variants[rsid]["clin_sig_contested"] is False, rsid

    html = _render(other_modules=[_module_data(list(variants.values()))])
    assert html.count("Authorities disagree") == 1
    assert "crosses the pathogenic/benign line" in html
    # the module's own tier still renders beside the badge, and no winner is named
    assert "Pathogenic" in html

    # the same module without the table: no badge, no crash, same row count
    bare = ModuleInfo(name="m", repo_id="local", path=str(tmp_path), lead_table="weights",
                      lead_url=str(weights_path))
    plain = load_annotated_weights(weights_path, "m", bare)
    assert plain.height == weights.height
    assert all(not _build_variant(r, {})["clin_sig_contested"] for r in plain.iter_rows(named=True))


def test_a_lead_table_the_concordance_key_cannot_be_built_from_is_skipped_not_failed(tmp_path):
    """`_genotype_key_expr` reads `phased`; a lead table without it must be a logged skip, not a
    `ColumnNotFoundError` that costs the module its whole report section."""
    from just_dna_pipelines.annotation.report_logic import _join_concordance

    lead = pl.DataFrame({"rsid": ["rs1"], "variant_key": ["rs1"], "genotype": [["A", "T"]],
                         "module": ["m"], "weight": [0.0]}).lazy()
    concordance = pl.DataFrame({"variant_key": ["rs1"], "genotype": ["A/T"],
                                "authority_concordance": ["discordant"], "opposed": [True]}).lazy()
    out = _join_concordance(lead, concordance, "m").collect()
    assert out.height == 1
    assert "clin_sig_concordance" not in out.columns


def test_an_expanded_locus_is_labelled_in_the_report():
    """`locus_count > 1` is stated to the reader rather than silently rendered as a finding.

    One authored row for an rsID that resolves onto N positions becomes N rows, at most one of which
    is the variant the module is about. Restoration withholds these outright — an unobserved hom-ref
    row at N loci fabricates N results — but a *called* row was really sequenced and really carries
    that genotype, so it is labelled instead of discarded.
    """
    row = {"rsid": "rs1170991098", "gene": "SHOX", "genotype": ["A", "C"], "module": "m",
           "weight": 0.5, "state": "risk", "locus_count": 2, "locus_index": 1}
    variant = _build_variant(row, {})
    assert variant["locus_count"] == 2
    html = _render(other_modules=[_module_data([variant])])
    assert "Position ambiguous" in html
    assert "resolves to 2 positions" in html


@pytest.mark.parametrize("locus_count", [None, 1], ids=["pre_0_6_absent", "not_expanded"])
def test_an_unexpanded_locus_says_nothing(locus_count):
    """`None` is every module we have published; `1` is the ordinary 0.6 row. Neither is a caveat.

    `None` must not be coalesced to `1` and `1` must not read as an ambiguity — a row rendered with
    this caveat when the position is not ambiguous undermines the one case where it is true.
    """
    row = {"rsid": "rs1", "gene": "G", "genotype": ["A", "T"], "module": "m",
           "weight": 0.5, "state": "risk", "locus_count": locus_count}
    variant = _build_variant(row, {})
    html = _render(other_modules=[_module_data([variant])])
    assert "Position ambiguous" not in html


def test_a_declared_weighting_reaches_the_provenance_table():
    """`manifest.weighting` (format 0.6, RM92) is shown verbatim beside the version and digest.

    The report prints a per-module net weight, and `weight` is a bare float with no unit column — so
    before 0.6 the artifact could not say what scale that number is on and a reader had no way to
    interpret it. Free text, rendered as written, never parsed.
    """
    row = {
        "name": "coronary", "display_name": "Coronary", "version": "2.1.0",
        "digest": "sha256:abcdef0123456789", "digest_short": "abcdef012345",
        "lead_table": "weights", "source_url": "hf://x",
        "weighting": "scale: log odds ratio · note: not comparable with other modules",
    }
    html = _render(module_provenance=[row])
    assert "How the module weighs its results" in html
    assert "scale: log odds ratio" in html
    assert "not comparable with other modules" in html


def test_an_undeclared_weighting_renders_not_stated_rather_than_blank():
    """Absent means the module has not said, which is **not** "these weights are comparable".

    A blank cell reads as "nothing to report here"; every other tri-state column in this table says
    *Not stated* for the same reason, and this one carries the same weight of meaning.
    """
    row = {
        "name": "longevitymap", "display_name": "Longevity Map", "version": "",
        "digest": "", "digest_short": "", "lead_table": "weights", "source_url": "",
        "weighting": "",
    }
    html = _render(module_provenance=[row])
    assert "How the module weighs its results" in html
    assert "Not stated" in html


def test_an_empty_axis_emits_no_row_rather_than_an_empty_one():
    """The converse. Absent means render nothing, never a fabricated default or a blank row."""
    row = {"rsid": "rs1", "gene": "G", "genotype": ["A", "T"], "module": "m",
           "weight": 0.5, "state": "risk"}
    variant = _build_variant(row, {})
    html = _render(other_modules=[_module_data([variant])])
    for label in ("Effect size", "Effect measure", "Trait ontology term (EFO or MONDO)", "Possible downsides"):
        assert label not in html, f"{label} rendered a row for an absent value"


def test_the_template_renders_direction_not_the_raw_state():
    """Format 1.0 removes `state`; the report must key on the derived direction instead."""
    row = {"rsid": "rs1", "gene": "G", "genotype": ["A", "T"], "module": "m",
           "weight": None, "state": "protective"}
    variant = _build_variant(row, {})
    assert variant["direction"] == "protective"
    html = _render(other_modules=[_module_data([variant])])
    assert "<th>Direction</th>" in html
    assert "<th>State</th>" not in html


def test_clin_sig_tier_is_what_the_report_shows():
    row = {"rsid": "rs1", "genotype": ["A", "T"], "module": "m", "weight": None,
           "clin_sig": "likely_pathogenic", "pathogenic": True, "clinvar": True}
    variant = _build_variant(row, {})
    html = _render(other_modules=[_module_data([variant])])
    assert "Likely pathogenic" in html
    # the old rendering collapsed the tier to a bare "(Pathogenic)"
    assert "Yes (Pathogenic)" not in html


# ============================================== pharmacogenomics: a 0.4-family lead table's report

pytestmark_v1 = pytest.mark.skipif(
    not (V1_PORT / "pharmgkb" / "pharm_variants.parquet").exists(),
    reason="v1_port modules not built (uv run pipelines v1-port pharmgkb)",
)


@pytestmark_v1
def test_pharmacogenomics_report_groups_by_drug_and_ranks_by_evidence(tmp_path):
    """A pharmacogenomics module states no weights, so |weight| ordering leaves it in scan order.
    The unit a reader acts on is the drug, and the ranking axis is the ClinPGx evidence level."""
    src = pl.read_parquet(V1_PORT / "pharmgkb" / "pharm_variants.parquet")
    # stand in for the engine's output: the matched subset, named the way it names outputs
    matched = src.head(200)
    weights_path = tmp_path / "pharmgkb_weights.parquet"
    matched.write_parquet(weights_path)

    info = ModuleInfo(
        name="pharmgkb", repo_id="local", path=str(V1_PORT / "pharmgkb"),
        lead_table="pharm_variants", lead_url=str(weights_path),
        sources_url=str(V1_PORT / "pharmgkb" / "sources.parquet"),
    )
    data = build_pharmacogenomics_report_data(weights_path, "pharmgkb", info)

    assert data["drugs"], "no drug groups built"
    # every matched variant lands in exactly one group
    assert sum(d["total_count"] for d in data["drugs"]) == data["summary"]["total_variants"]
    assert data["summary"]["total_variants"] == matched.height

    # groups are ordered by their strongest evidence, strongest first
    ranks = [_evidence_rank(d["best_evidence"]) for d in data["drugs"]]
    assert ranks == sorted(ranks, reverse=True)
    # and within a group too
    for d in data["drugs"]:
        inner = [_evidence_rank(v["evidence_level"]) for v in d["variants"]]
        assert inner == sorted(inner, reverse=True), d["drug"]

    # the strongest tier present in the source is the one that leads the report
    best_in_source = max(_evidence_rank(x) for x in matched["evidence_level"].to_list())
    assert _evidence_rank(data["drugs"][0]["best_evidence"]) == best_in_source

    # it weighs nothing and states no direction, so no row shows "Weight 0.0" and no AI prompt is told "Module weight:
    # 0.0" or "Direction: unknown" (just-dna-curation's lead, 2026-12-22: all 433 Drug Response rows of the pair did)
    rows = [v for d in data["drugs"] for v in d["variants"]]
    assert rows and all(v.get("weight_shown") is False for v in rows)
    prompts = [unquote(link["url"]) for v in rows for link in v.get("ai_explain_links") or []]
    assert prompts and not any("Module weight" in q or "Direction: unknown" in q for q in prompts)


@pytestmark_v1
def test_pharmacogenomics_variants_survive_the_0_4_genotype_string(tmp_path):
    """pharm_variants keeps the authored genotype string; treating it as characters produced
    'G///G' and read zygosity off the separator."""
    src = pl.read_parquet(V1_PORT / "pharmgkb" / "pharm_variants.parquet").head(50)
    weights_path = tmp_path / "pharmgkb_weights.parquet"
    src.write_parquet(weights_path)
    info = ModuleInfo(name="pharmgkb", repo_id="local", path=str(tmp_path),
                      lead_table="pharm_variants", lead_url=str(weights_path))
    data = build_pharmacogenomics_report_data(weights_path, "pharmgkb", info)

    rendered = [v for d in data["drugs"] for v in d["variants"]]
    authored = src["genotype"].to_list()
    for v in rendered:
        assert "//" not in v["genotype_str"]
        assert v["zygosity"] in ("hom", "het", "")
    # zygosity agrees with the authored string it came from
    by_pair = {(v["rsid"], v["genotype_str"]) for v in rendered}
    for rsid, gt in zip(src["rsid"].to_list(), authored):
        if gt:
            assert (rsid, gt) in by_pair or "|" in gt


@pytestmark_v1
def test_credits_list_only_the_annotation_layer(tmp_path):
    """SCHEMAS.md SourceRow: only the `annotation` layer carries the derivative-work obligation. A
    reference consulted to place a coordinate (Ensembl, layer `resolution`) is recorded for
    provenance without tainting the module's terms, so crediting it would misstate what is owed."""
    info = ModuleInfo(
        name="pharmgkb", repo_id="local", path=str(V1_PORT / "pharmgkb"),
        lead_table="pharm_variants",
        lead_url=str(V1_PORT / "pharmgkb" / "pharm_variants.parquet"),
        sources_url=str(V1_PORT / "pharmgkb" / "sources.parquet"),
    )
    credits = load_module_credits("pharmgkb", info)

    raw = pl.read_parquet(V1_PORT / "pharmgkb" / "sources.parquet")
    expected = set(raw.filter(pl.col("layer") == "annotation")["source"].to_list())
    assert {c["source"] for c in credits} == expected
    # the resolution-layer source is present in the artifact but deliberately not credited
    assert "ensembl" in set(raw["source"].to_list())
    assert "ensembl" not in {c["source"] for c in credits}

    clinpgx = next(c for c in credits if c["source"] == "clinpgx")
    assert clinpgx["license"] == "CC-BY-SA-4.0"
    assert clinpgx["share_alike"] is True
    assert clinpgx["commercial_use"] is False
    assert clinpgx["attribution"]


@pytestmark_v1
def test_credits_are_deduplicated_across_modules_but_keep_who_used_them(tmp_path):
    infos = {
        name: ModuleInfo(
            name=name, repo_id="local", path=str(V1_PORT / "pharmgkb"),
            lead_table="pharm_variants",
            lead_url=str(V1_PORT / "pharmgkb" / "pharm_variants.parquet"),
            sources_url=str(V1_PORT / "pharmgkb" / "sources.parquet"),
        )
        for name in ("a", "b")
    }
    credits = build_report_credits(["a", "b"], infos)
    # two modules on the same upstream release owe one attribution, not two
    assert len(credits) == 1
    assert credits[0]["modules"] == ["a", "b"]


def test_credits_absent_when_the_module_has_no_sources_table(tmp_path):
    """A 0.3 module published before sources.parquet existed must not break the report."""
    info = ModuleInfo(name="old", repo_id="local", path=str(tmp_path),
                      lead_table="weights", lead_url=str(tmp_path / "w.parquet"))
    assert load_module_credits("old", info) == []
    assert build_report_credits(["old"], {"old": info}) == []


def test_weightless_lead_family_does_not_raise_on_the_weight_sum(tmp_path):
    """`annotated.select("weight").sum()` raised ColumnNotFoundError for any lead family with no
    weight column — latent while only longevitymap took that path, live once routing changed."""
    from just_dna_pipelines.annotation.report_logic import build_longevity_report_data

    pl.DataFrame({
        "rsid": ["rs1"], "genotype": ["C/C"], "module": ["m"],
        "gene": ["G"], "category": ["lipids"], "conclusion": ["c"],
    }).write_parquet(tmp_path / "m_weights.parquet")
    info = ModuleInfo(name="m", repo_id="local", path=str(tmp_path),
                      lead_table="pharm_variants", lead_url=str(tmp_path / "m_weights.parquet"))

    data = build_longevity_report_data(tmp_path / "m_weights.parquet", "m", info)
    assert data["summary"]["total_variants"] == 1
    assert data["summary"]["total_weight"] == 0.0
    assert data["summary"]["weighted"] is False


# =============================================== end to end, against a real sample when present

REAL_SAMPLE = Path(
    "/data/just-dna-lite/output/users/anonymous/M8UBMVNLH.hard-filtered/user_vcf_normalized.parquet"
)


@pytest.mark.skipif(
    not REAL_SAMPLE.exists() or not (V1_PORT / "pharmgkb" / "pharm_variants.parquet").exists(),
    reason="real sample or v1_port pharmgkb not present on this machine",
)
def test_pharmgkb_on_a_real_genome_produces_a_drug_keyed_section(tmp_path):
    """The measured end-to-end case: pharmgkb matches 63 rows on this sample, and every one must
    survive into a drug group. Pinned to the engine's own count rather than a literal, so the test
    tracks the module rather than a snapshot of it."""
    from just_dna_pipelines.annotation.hf_logic import annotate_vcf_with_module_weights

    src = V1_PORT / "pharmgkb"
    info = ModuleInfo(
        name="pharmgkb", repo_id="local", path=str(src), lead_table="pharm_variants",
        lead_url=str(src / "pharm_variants.parquet"),
        sources_url=str(src / "sources.parquet"),
    )
    out = tmp_path / "pharmgkb_weights.parquet"
    _, matched, _ = annotate_vcf_with_module_weights(
        pl.scan_parquet(REAL_SAMPLE), "pharmgkb", out, join_on="rsid", module_info=info
    )
    assert matched > 0, "engine matched nothing — the 0.4 genotype join regressed"

    data = build_pharmacogenomics_report_data(out, "pharmgkb", info)
    # nothing is lost between the engine and the report
    assert data["summary"]["total_variants"] == matched
    assert sum(d["total_count"] for d in data["drugs"]) == matched
    # the strongest evidence leads
    assert data["drugs"][0]["best_evidence"] == "1A"
    ranks = [_evidence_rank(d["best_evidence"]) for d in data["drugs"]]
    assert ranks == sorted(ranks, reverse=True)
    # a real PGx result names genes, not just rsids
    assert any(d["genes"] for d in data["drugs"])


from just_dna_pipelines.annotation.hf_modules import MODULE_INFOS
from just_dna_pipelines.annotation.resources import get_user_output_dir

_PAIR_PHARMGKB = get_user_output_dir() / "cohort-review" / "antonkulaga" / "modules" / "just_dna_seq__pharmgkb_weights.parquet"


@pytest.mark.skipif(not _PAIR_PHARMGKB.exists() or "just_dna_seq__pharmgkb" not in MODULE_INFOS,
                    reason="no run of the installed pharmgkb module on Anton's public genome on this machine")
def test_a_drug_response_section_shows_no_weight_and_no_placeholder_direction() -> None:
    """just-dna-curation's lead, 2026-12-22: every Drug Response row of the Anton and Livia pair showed "Weight 0.0",
    and its AI prompt said "Module weight: 0.0" and "Direction: unknown", 433 of 433. The module weighs nothing and states
    no direction; the variant sections' rules (no weight, no placeholder direction) now apply to it too."""
    data = build_pharmacogenomics_report_data(_PAIR_PHARMGKB, "just_dna_seq__pharmgkb", MODULE_INFOS["just_dna_seq__pharmgkb"])
    rows = [v for d in data["drugs"] for v in d["variants"]]
    assert rows and all(v.get("weight_shown") is False for v in rows)
    prompts = [unquote(link["url"]) for v in rows for link in v.get("ai_explain_links") or []]
    assert prompts and not any("Module weight" in q or "Direction: unknown" in q for q in prompts)


# ============================================================================
# Which module bytes produced the report (AnnotationManifest provenance)
# ============================================================================

from just_dna_pipelines.annotation.hf_modules import (
    AnnotationManifest,
    ModuleOutputMapping,
)
from just_dna_pipelines.annotation.report_logic import (
    _module_outputs_from_manifest,
    _read_annotation_manifest,
    build_module_exclusions,
    build_module_provenance,
    generate_longevity_report,
)


def _write_run_manifest(modules_dir: Path, *modules: ModuleOutputMapping) -> None:
    manifest = AnnotationManifest(
        user_name="u", sample_name="s", source_vcf="/x.vcf",
        output_dir=str(modules_dir), modules=list(modules),
    )
    (modules_dir / "manifest.json").write_text(manifest.model_dump_json(indent=2))


def test_the_report_reads_back_the_module_version_that_produced_it(tmp_path):
    """A rendered report must be tie-able to the module bytes behind it.

    The manifest is the only carrier: the parquet next to it says nothing about which version of
    which module wrote it, so a republished module silently changes what a saved report means.
    """
    _write_run_manifest(
        tmp_path,
        ModuleOutputMapping(
            module="coronary", lead_table="weights", version="2.1.0",
            digest="sha256:0123456789abcdef0123456789abcdef",
            source_url="/registered/coronary",
        ),
    )
    outputs = _module_outputs_from_manifest(tmp_path)
    assert outputs["coronary"].version == "2.1.0"

    rows = build_module_provenance(["coronary"], outputs, {})
    assert rows[0]["version"] == "2.1.0"
    assert rows[0]["digest_short"] == "0123456789ab"   # readable prefix of the Merkle root
    assert rows[0]["digest"].startswith("sha256:")     # the full value stays available

    html = _render(module_provenance=rows)
    assert "Modules in this report" in html
    assert "2.1.0" in html
    assert "0123456789ab" in html


def test_an_unstated_version_renders_as_not_stated_rather_than_as_unversioned(tmp_path):
    """`None` means the acquisition path never said, which is not the same as 'no version'.

    An HF-discovered module has no manifest fetched at all, so both fields are genuinely unknown;
    rendering that as a blank or as "v0" would assert something the run cannot support.
    """
    _write_run_manifest(
        tmp_path, ModuleOutputMapping(module="longevitymap", lead_table="weights")
    )
    rows = build_module_provenance(
        ["longevitymap"], _module_outputs_from_manifest(tmp_path), {}
    )
    assert (rows[0]["version"], rows[0]["digest"], rows[0]["digest_short"]) == ("", "", "")

    html = _render(module_provenance=rows)
    assert "Not stated" in html


def test_a_run_with_no_manifest_still_reports_its_modules(tmp_path):
    """The report is also generated from a directory of parquets alone — that must not crash,
    and the lead table still falls back to the discovered ModuleInfo (the pre-existing contract)."""
    assert _module_outputs_from_manifest(tmp_path) == {}

    info = ModuleInfo(
        name="pharmgkb", repo_id="local", path=str(tmp_path),
        lead_table="pharm_variants", lead_url=str(tmp_path / "pharm_variants.parquet"),
        source_url="hf://datasets/just-dna-seq/annotators/pharmgkb",
    )
    rows = build_module_provenance(["pharmgkb"], {}, {"pharmgkb": info})
    assert rows[0]["lead_table"] == "pharm_variants"
    assert rows[0]["source_url"] == "hf://datasets/just-dna-seq/annotators/pharmgkb"
    assert rows[0]["version"] == ""


def test_a_stale_parquet_cannot_hide_this_runs_skipped_outcome(tmp_path, monkeypatch):
    """A module skipped *this* run must not be re-rendered from a parquet an earlier run left.

    The output directory is reused across runs, so `{module}_weights.parquet` outliving the run that
    wrote it is ordinary. Deciding what to render by globbing the directory therefore reports last
    week's rows under this week's heading, and — worse here — hides the skip that is the only honest
    thing this run has to say about the module. The manifest is the authority for one run; the
    directory is only its history.
    """
    reason = (
        "pgx: the module exposes only rsid + genotype join keys, but this VCF carries no rsIDs"
    )
    manifest = AnnotationManifest(
        user_name="u",
        sample_name="s",
        source_vcf="/sample.vcf",
        output_dir=str(tmp_path),
        modules=[],
        skipped_modules={"pgx": reason},
    )
    (tmp_path / "manifest.json").write_text(manifest.model_dump_json(indent=2))
    # The leftover. Its deliberately incomplete schema would raise if the report ever loaded it, so
    # this asserts the guard rather than merely that the rows went unrendered.
    pl.DataFrame({"stale": [True]}).write_parquet(tmp_path / "pgx_weights.parquet")

    monkeypatch.setattr(
        "just_dna_pipelines.annotation.report_logic.discover_hf_modules", dict
    )
    report = generate_longevity_report(
        tmp_path,
        tmp_path / "report.html",
        module_names=["pgx"],
        user_name="u",
        sample_name="s",
    )
    html = report.read_text(encoding="utf-8")

    assert "Modules not read in this run" in html
    assert reason in html
    assert "No annotated variants were found for this module" not in html
    # The run manifest sits beside the report, even when no module was read (RM17).
    record = json.loads((tmp_path / "report.manifest.json").read_text(encoding="utf-8"))
    assert record["report"] == "report.html" and record["rows"] == [] and record["sample"] == "s"




# --- Phenotype readings: what a lay reader chooses between (docs/REPORT_VOICE.md) ---------------

from just_dna_pipelines.annotation.report_logic import factor_shared_sentences, phenotype_readings


def _cand(a: str, b: str, phenotype: str, conclusion: str, structural: bool = False) -> dict:
    return {"haplotype_a": a, "haplotype_b": b, "phenotype": phenotype, "conclusion": conclusion,
            "direction": "neutral", "clin_sig": None, "not_assessable": structural}


def test_readings_group_allele_pairs_by_result() -> None:
    """Two allele pairs giving one result are one reading; the pairs stay for the professional fold."""
    shared = "You have both. Same text."
    cands = [
        _cand("Ce", "cE", "C+ c+ E+ e+", shared),
        _cand("CE", "ce", "C+ c+ E+ e+", shared),
        _cand("Ce", "ce", "C+ c+ E- e+", "Other text."),
    ]
    readings = phenotype_readings(cands)
    assert [r["phenotype"] for r in readings] == ["C+ c+ E+ e+", "C+ c+ E- e+"]
    assert readings[0]["diplotypes"] == ["Ce/cE", "CE/ce"]
    assert readings[0]["conclusions"] == [shared]  # identical conclusions are shown once


def test_readings_carry_the_structural_flag() -> None:
    readings = phenotype_readings([_cand("RHD", "RHD", "RhD positive", "x."),
                                   _cand("RHD", "RHD_deletion", "RhD positive", "x.", structural=True)])
    assert readings[0]["needs_structural_call"] is True


def test_shared_sentences_are_factored_out_once() -> None:
    """Sentences every reading shares are returned once; each reading keeps only what differs."""
    general = "Rh markers are proteins on red cells. They matter in pregnancy."
    readings = phenotype_readings([
        _cand("ce", "ce", "C- c+ E- e+", f"You carry c and e. {general}"),
        _cand("Ce", "ce", "C+ c+ E- e+", f"You carry C, c and e. This is less certain. {general}"),
    ])
    shared = factor_shared_sentences(readings)
    assert shared == ["Rh markers are proteins on red cells.", "They matter in pregnancy."]
    assert [r["distinct"] for r in readings] == [
        ["You carry c and e."],
        ["You carry C, c and e. This is less certain."],
    ]
    # Nothing is lost: each reading's distinct text plus the shared text reproduces its conclusion.
    for r in readings:
        assert " ".join(r["distinct"] + shared) == r["conclusions"][0]


def test_single_reading_is_not_factored() -> None:
    readings = phenotype_readings([_cand("A", "B", "Blood group AB", "One. Two.")])
    assert factor_shared_sentences(readings) == []
    assert readings[0]["distinct"] == ["One. Two."]


def test_phenotype_ai_links_carry_the_result_and_every_site() -> None:
    """A phenotype card's AI prompt names the possibilities and every defining position as read."""
    import urllib.parse

    from just_dna_pipelines.annotation.report_logic import AI_EXPLAIN_ASSISTANTS, _build_phenotype_ai_links

    readings = phenotype_readings([_cand("ce", "ce", "Rh markers C- c+ E- e+", "x."),
                                   _cand("Ce", "ce", "Rh markers C+ c+ E- e+", "y.")])
    gene = {
        "gene": "RHCE", "status": "ambiguous", "phenotype": None, "topic": "Rh markers", "readings": readings,
        "sites": [
            {"rsid": "rs676785", "chrom": "1", "start": 25408711, "ref": "G", "observed": None, "evidence": "no_call"},
            {"rsid": "rs609320", "chrom": "1", "start": 25390874, "ref": "C", "observed": ["C", "C"], "evidence": "restored_hom_ref"},
        ],
    }
    links = _build_phenotype_ai_links("Blood Groups (ABO and Rh)", gene)
    assert [link["provider"] for link in links] == [p.lower() for p, _ in AI_EXPLAIN_ASSISTANTS]
    prompt = urllib.parse.unquote(links[0]["url"].split("=", 1)[1])
    for needle in ("RHCE", "rs676785", "rs609320", "C/C", "no data", *(r["phenotype"] for r in readings)):
        assert needle in prompt
    assert "Do not diagnose" in prompt


@pytest.mark.parametrize("directions,states,expected", [
    (["unknown", "neutral"], ["significant", "ref"], False),     # every row trait-like
    (["neutral", "protective"], ["neutral", "protective"], True),  # one protective row anywhere in the module
    ([None, None], ["risk", "neutral"], True),                   # a 0.5 artifact: derived from the legacy state
])
def test_direction_is_a_property_of_the_whole_module(tmp_path, directions, states, expected) -> None:
    """A reader who matched only a module's neutral rows still reads a module that has a direction."""
    lead = tmp_path / "weights.parquet"
    pl.DataFrame({"rsid": ["rs1", "rs2"], "weight": [0.5, 0.0], "direction": directions, "state": states},
                 schema_overrides={"direction": pl.String}).write_parquet(lead)
    info = ModuleInfo(name="m", repo_id="r", path=str(tmp_path), lead_url=str(lead))
    assert module_is_directional("m", info) is expected
    matched_only_neutral = [_build_variant(_trait_row("rs2", 0.3, "neutral"), {})]
    assert apply_directionality(matched_only_neutral, module_is_directional("m", info)) is expected


@pytest.mark.parametrize("weights,expected", [
    ([None, None], False),   # Longevity Map 2.0.0: `weighting.scale: none`, ranked by tier, no weight authored
    ([0.0, 0.0], False),     # zeros are no weight either
    ([0.0, 0.5], True),      # one authored weight anywhere in the module
])
def test_weighting_is_a_property_of_the_whole_module(tmp_path, weights, expected) -> None:
    lead = tmp_path / "weights.parquet"
    pl.DataFrame({"rsid": ["rs1", "rs2"], "weight": weights, "direction": ["protective", "risk"]},
                 schema_overrides={"weight": pl.Float64}).write_parquet(lead)
    info = ModuleInfo(name="m", repo_id="r", path=str(tmp_path), lead_url=str(lead))
    assert module_authors_weights("m", info) is expected


def test_a_lead_table_without_a_weight_column_authors_no_weights(tmp_path) -> None:
    lead = tmp_path / "weights.parquet"
    pl.DataFrame({"rsid": ["rs1"], "direction": ["risk"]}).write_parquet(lead)
    assert module_authors_weights("m", ModuleInfo(name="m", repo_id="r", path=str(tmp_path), lead_url=str(lead))) is False


def test_a_directional_module_without_weights_renders_no_net_weight() -> None:
    """Protective and risk rows are still counted; a sum of weights the module never authored is not shown."""
    unweighted = _module_data([_build_variant(_trait_row("rs1", 0.0, "protective"), {}),
                               _build_variant(_trait_row("rs2", 0.0, "risk"), {})])
    html = _render(other_modules=[unweighted])
    # No lower-/higher-risk count boxes (Anton's call A, 2026-12-21); "Positive" read as a positive test (RM14).
    assert "risk version, of" not in html and "Positive, of" not in html
    assert '<div class="label">Net weight</div>' not in html
    weighted = _module_data([_build_variant(_trait_row("rs1", 0.4, "risk"), {})])
    assert '<div class="label">Net weight</div>' in _render(other_modules=[weighted])


@pytest.mark.parametrize("directions,expected", [
    (["protective", "neutral"], {"protective"}),          # lactase persistence: protective only
    (["protective", "risk", "neutral"], {"protective", "risk"}),
    (["neutral", "unknown"], set()),
])
def test_module_directions_names_the_evaluative_directions_the_lead_table_has(tmp_path, directions, expected) -> None:
    lead = tmp_path / "weights.parquet"
    pl.DataFrame({"rsid": [f"rs{i}" for i in range(len(directions))], "direction": directions}).write_parquet(lead)
    info = ModuleInfo(name="m", repo_id="r", path=str(tmp_path), lead_url=str(lead))
    assert report_logic.module_directions("m", info) == frozenset(expected)
    assert report_logic.module_is_directional("m", info) is bool(expected)
    assert report_logic.module_directions("m", None) is None


def test_a_module_marking_only_protective_versions_is_not_counted_in_risk_words() -> None:
    """Lactose 2.0.0 marks persistence protective and nothing risk; "Higher-risk version" framed a trait
    as a risk (just-dna-curation's model reviewer, 2026-12-18)."""
    module = _module_data([_build_variant(_trait_row("rs1", 0.0, "protective"), {}),
                           _build_variant(_trait_row("rs2", 0.0, "neutral"), {})])
    module["summary"]["risk_authored"] = False
    html = _render(other_modules=[module])
    assert "Version the module marks protective, of 2 read" in html
    assert "risk version" not in html.lower()
    module["summary"]["risk_authored"] = True
    # A module marking risk counts no sides either (Anton's call A, 2026-12-21).
    assert "risk version, of" not in _render(other_modules=[module]).lower()


def test_a_section_read_entirely_by_inference_says_so_first_and_counts_nothing_of_zero() -> None:
    """Lactose 2.0.0 on both genomes: six rows, all inferred, under "matched 6 variants" and "0 Lower-risk
    version, of 0 read" (the model reviewer, 2026-12-18)."""
    rows = [_build_variant(_trait_row(f"rs{i}", 0.0, "protective"), {}) for i in (1, 2, 3)]
    module = _module_data(rows)
    module["summary"]["total_restored"] = 3
    html = _render(other_modules=[module])
    assert "Nothing in this section was read from your file. All 3 results" in " ".join(html.split())
    assert 'data-read="0" data-inferred="3"' in html
    assert "matched 3" not in html and "of 0 read" not in html
    module["summary"]["total_restored"] = 1
    mixed = " ".join(_render(other_modules=[module]).split())
    assert "has 2 results read from your file and 1 inferred, not read" in mixed


def test_a_manifest_that_fails_validation_still_reports_its_stated_version(tmp_path) -> None:
    """A registry install whose namespace breaks the format's rule (`author-A`) used to lose its whole
    manifest, so the report said Not stated for a version and digest the file states plainly."""
    compiled = compile_fixture("fut2_secretor", tmp_path / "fut2")
    manifest = json.loads((compiled / "manifest.json").read_text())
    manifest["identity"] = {"namespace": "author-A", "name": "fut2_secretor", "version": "2.1.0",
                            "canonical_id": "author-A/fut2_secretor@2.1.0"}
    (compiled / "manifest.json").write_text(json.dumps(manifest))
    version, digest, _ = read_module_provenance(probe_local(compiled, "fut2_secretor"))
    assert version == "2.1.0"
    assert digest == manifest["artifact"]["digest"] and digest


from just_dna_pipelines.annotation.analytics import inject_umami_tracker
from just_dna_pipelines.annotation import report_logic
from just_dna_pipelines.annotation import run_manifest
from just_dna_pipelines.annotation.restoration import EVIDENCE_CALLED, EVIDENCE_COLUMN, EVIDENCE_RESTORED, FLANK_COLUMN


@pytest.mark.parametrize("builder", ["build_longevity_report_data", "build_module_report_data"])
def test_inferred_rows_are_listed_but_left_out_of_net_weight_and_counts(tmp_path: Path, builder: str) -> None:
    """RM12: in one coronary 2.1.0 report restored rows made about half the net weight. They stay in
    the table and in the Inferred count, and the sums are over the rows the VCF actually showed."""
    rows = pl.DataFrame({
        "rsid": ["rs1", "rs2", "rs3", "rs4"], "genotype": ["A/G", "C/C", "T/T", "G/G"], "module": ["m"] * 4,
        "gene": ["G1", "G2", "G3", "G4"], "category": ["lipids"] * 4, "conclusion": ["c"] * 4,
        "weight": [0.5, -0.25, 1.0, -2.0], "state": ["risk", "protective", "risk", "protective"],
        EVIDENCE_COLUMN: [EVIDENCE_CALLED, EVIDENCE_CALLED, EVIDENCE_RESTORED, EVIDENCE_RESTORED],
    })
    path = tmp_path / "m_weights.parquet"
    rows.write_parquet(path)
    info = ModuleInfo(name="m", repo_id="local", path=str(tmp_path), lead_url=str(path))

    summary = getattr(report_logic, builder)(path, "m", info)["summary"]

    called = rows.filter(pl.col(EVIDENCE_COLUMN) == EVIDENCE_CALLED)
    assert summary["total_variants"] == rows.height  # every row is still listed
    assert summary["total_restored"] == rows.height - called.height
    assert summary["total_weight"] == pytest.approx(called["weight"].sum())
    assert summary["total_positive"] + summary["total_negative"] == called.height


@pytest.mark.parametrize(
    ("url", "shown"),
    [
        ("/home/someone/data/interim/registered_modules/coronary_rc", report_logic.LOCAL_MODULE_SOURCE),
        ("just-dna-seq/annotators", "just-dna-seq/annotators"),  # the HF shorthand of a published module
        ("file:///tmp/mod", report_logic.LOCAL_MODULE_SOURCE),
        ("C:/Users/someone/mods/x", report_logic.LOCAL_MODULE_SOURCE),
        ("hf://datasets/just-dna-seq/annotators/coronary", "hf://datasets/just-dna-seq/annotators/coronary"),
        ("https://module-registry.just-dna.life/m/x", "https://module-registry.just-dna.life/m/x"),
        ("", ""),
    ],
)
def test_a_report_never_prints_a_local_module_path(url: str, shown: str) -> None:
    """RM12: Technical details printed `data/interim/registered_modules`; a report is passed on."""
    assert report_logic._shareable_source(url) == shown


def test_a_relative_local_module_path_is_not_printed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "data/interim/registered_modules/coronary_rc").mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    assert report_logic._shareable_source("data/interim/registered_modules/coronary_rc") == report_logic.LOCAL_MODULE_SOURCE


def test_a_null_study_field_renders_empty_not_none(tmp_path: Path) -> None:
    """RM12: legacy study rows showed the conclusion as the word "None"."""
    pl.DataFrame({
        "rsid": ["rs1"], "genotype": ["A/G"], "module": ["m"], "gene": ["G"], "category": ["lipids"],
        "conclusion": ["c"], "weight": [0.5], "state": ["risk"],
    }).write_parquet(tmp_path / "m_weights.parquet")
    pl.DataFrame({
        "rsid": ["rs1"], "pmid": ["123"], "population": [None], "p_value": [None], "conclusion": [None],
        "study_design": [None],
    }, schema_overrides={c: pl.String for c in ("population", "p_value", "conclusion", "study_design")}).write_parquet(
        tmp_path / "studies.parquet")
    info = ModuleInfo(name="m", repo_id="local", path=str(tmp_path), lead_url=str(tmp_path / "m_weights.parquet"),
                      studies_url=str(tmp_path / "studies.parquet"))
    studies = report_logic.load_studies_for_variants(["rs1"], "m", info)
    (study,) = studies["rs1"]
    assert study["pmid"] == "123"
    assert all(study[k] == "" for k in ("population", "p_value", "conclusion", "study_design"))


@pytest.mark.parametrize(("report_title", "title", "shown"), [
    ("Your genes and statins", "Statin response genetics", "Statin response genetics"),
    ("Your genes and medicines", "Your genes and medicines", "Medicines"),
    ("Your genes and your skin, hair and eye colour", "", "Skin, hair and eye colour"),
    ("Coronary Artery Disease", "Coronary", "Coronary Artery Disease"),
    ("", "Eyes and ears", "Eyes and ears"), ("", "", ""),
])
def test_no_module_is_headed_your_genes_and(tmp_path: Path, report_title: str, title: str, shown: str) -> None:
    assert report_logic.plain_module_title(report_title, title) == shown


def test_a_paper_with_no_pubmed_id_keeps_its_doi_and_counts_as_a_paper(tmp_path: Path) -> None:
    """Longevity Map writes the id "NONE" for a preprint: its link led to pubmed.ncbi.nlm.nih.gov/NONE (2026-12-25)."""
    pl.DataFrame({"rsid": ["rs1", "rs1"], "pmid": ["NONE", "123"], "doi": ["10.21203/rs.3.rs-1/v1", None]}).write_parquet(
        tmp_path / "studies.parquet")
    info = ModuleInfo(name="m", repo_id="local", path=str(tmp_path), lead_url=str(tmp_path / "w.parquet"),
                      studies_url=str(tmp_path / "studies.parquet"))
    studies = report_logic.load_studies_for_variants(["rs1"], "m", info)["rs1"]
    assert [(s["pmid"], s["doi"]) for s in studies] == [("", "10.21203/rs.3.rs-1/v1"), ("123", "")]
    assert report_logic._evidence_summary(studies)["papers"] == 2


@pytest.mark.parametrize(("weighting", "shown"), [(None, False), ("log odds per allele", True)], ids=["unstated", "stated"])
@pytest.mark.parametrize("builder", ["build_longevity_report_data", "build_module_report_data"])
def test_net_weight_shows_only_when_the_module_states_its_scale(
    tmp_path: Path, builder: str, weighting: str | None, shown: bool
) -> None:
    """RM14: a sum of weights whose unit the module never states (Longevity Map's) was the first big
    number of its report; both independent readings of the public genomes' reports asked it gone."""
    path = tmp_path / "m_weights.parquet"
    pl.DataFrame({
        "rsid": ["rs1"], "genotype": ["A/G"], "module": ["m"], "gene": ["G"], "category": ["lipids"],
        "conclusion": ["c"], "weight": [0.5], "state": ["risk"],
    }).write_parquet(path)
    info = ModuleInfo(name="m", repo_id="local", path=str(tmp_path), lead_url=str(path), manifest_weighting=weighting)
    assert getattr(report_logic, builder)(path, "m", info)["summary"]["weighted"] is shown


@pytest.mark.parametrize(("weight", "shown"), [(None, False), (0.5, True)], ids=["weightless", "weighted"])
@pytest.mark.parametrize("builder", ["build_longevity_report_data", "build_module_report_data"])
def test_a_weightless_module_shows_no_row_weight(tmp_path: Path, builder: str, weight: float | None, shown: bool) -> None:
    """just-dna-curation's review of Big Five 3.0.0 (2026-11-30): a module that authors no weights
    showed "0.0" on every row, read as "no effect", and told the AI prompt "Module weight: 0.0"."""
    path = tmp_path / "m_weights.parquet"
    pl.DataFrame({
        "rsid": ["rs1"], "genotype": ["A/G"], "module": ["m"], "gene": ["G"], "category": ["lipids"],
        "conclusion": ["c"], "weight": [weight], "state": ["risk"],
    }, schema_overrides={"weight": pl.Float64}).write_parquet(path)
    info = ModuleInfo(name="m", repo_id="local", path=str(tmp_path), lead_url=str(path),
                      manifest_weighting="log odds per allele" if shown else None)
    data = getattr(report_logic, builder)(path, "m", info)
    variants = data["variants"] if "variants" in data else [v for c in data["categories"].values() for v in c["variants"]]
    (variant,) = variants
    prompts = [urllib.parse.unquote(link["url"]) for link in variant["ai_explain_links"]]
    assert prompts and all(("Module weight:" in p) is shown for p in prompts)
    html = _render(other_modules=[{**_module_data([variant]), "summary": {**_module_data([variant])["summary"], "weighted": shown}}])
    # A weightless module has no Weight column at all (RM14: an empty column on every row read as
    # missing data), and its detail row spans the header's remaining 8 cells.
    cell = re.search(r'<td class="weight-cell"[^>]*>(.*?)</td>', html, re.S)
    assert (cell is not None and cell.group(1).strip() != "") is shown
    assert ("<th>Weight</th>" in html) is shown
    header = re.search(r'<table class="ui variants">\s*<thead>(.*?)</thead>', html, re.S).group(1)
    detail = re.search(r'<tr class="variant-detail"[^>]*><td colspan="(\d+)"', html).group(1)
    assert int(detail) == header.count("<th")


@pytest.mark.parametrize(("axis", "value", "shown"), [
    ("flags", ["tier:B", "also_in:coronary"], "evidence tier B (module's scale); also in the module " + report_logic.get_module_display_name("coronary")),
    ("flags", ["pleiotropic", "phased", "conditional"],
     "affects more than one trait; depends on which copy of the chromosome carries each allele; "
     "depends on another variant or condition"),
    ("flags", ["tier:", "analysis:Martian"], ""),  # tokens not worded are never shown (2026-12-20)
    ("flags", [], ""),
    ("trait_efo_id", ["EFO_0004784", "EFO_0007660"], "EFO_0004784, EFO_0007660"),
    ("flags", None, ""),
    ("priority", 3, 3),
    ("stat_significance", "unknown", ""),
    ("stat_significance", "not_significant", "not significant"),
    ("stat_significance", "suggestive", "suggestive"),
], ids=["prefixes", "reserved", "unknown-hidden", "empty", "efo-list", "null", "scalar",
        "significance-unstated", "significance-words", "significance-kept"])
def test_a_list_valued_axis_renders_as_text_not_a_python_list(tmp_path: Path, axis: str, value: object, shown: object) -> None:
    """RM14: `Flags ['tier:B']` (Python's list repr) on about 1,700 rows of one public genome's report."""
    path = tmp_path / "m_weights.parquet"
    pl.DataFrame({
        "rsid": ["rs1"], "genotype": ["A/G"], "module": ["m"], "gene": ["G"], "category": ["lipids"],
        "conclusion": ["c"], "weight": [0.5], "state": ["risk"], axis: [value],
    }, schema_overrides={"flags": pl.List(pl.String), "trait_efo_id": pl.List(pl.String), "priority": pl.Int64}).write_parquet(path)
    info = ModuleInfo(name="m", repo_id="local", path=str(tmp_path), lead_url=str(path))
    (variant,) = report_logic.build_module_report_data(path, "m", info)["variants"]
    assert variant[axis] == shown
    html = _render(other_modules=[_module_data([variant])])
    assert "[&#39;" not in html and "['" not in html


def test_an_inferred_row_says_one_sentence_and_links_the_explanation(tmp_path: Path) -> None:
    """RM14: the full inferred-genotype paragraph stood on every inferred row, about 1,400 per public
    genome's report. Each row now says it in one sentence and links the one explanation."""
    path = tmp_path / "m_weights.parquet"
    pl.DataFrame({
        "rsid": ["rs1", "rs2", "rs3"], "genotype": ["A/A", "C/C", "A/G"], "module": ["m"] * 3, "gene": ["G"] * 3,
        "category": ["lipids"] * 3, "conclusion": ["c"] * 3, "weight": [0.5, 0.2, 0.1], "state": ["risk"] * 3,
        EVIDENCE_COLUMN: [EVIDENCE_RESTORED, EVIDENCE_RESTORED, EVIDENCE_CALLED], FLANK_COLUMN: [120, 4500, None],
    }).write_parquet(path)
    info = ModuleInfo(name="m", repo_id="local", path=str(tmp_path), lead_url=str(path))
    variants = report_logic.build_module_report_data(path, "m", info)["variants"]
    html = _render(other_modules=[_module_data(variants)])
    restored = sum(1 for v in variants if v["restored"])
    assert html.count('href="#inferred"') == restored == 2
    assert html.count('id="inferred"') == 1
    assert html.count("cannot tell the two apart") == 1
    assert "120 bp away" in html and "4500 bp away" in html


@pytest.mark.parametrize("with_rows", [True, False], ids=["results", "empty-panel"])
def test_a_module_section_says_how_many_positions_it_read_and_why_not_the_rest(with_rows: bool) -> None:
    """RM14 item 6: Big Five read 1,519 of its 1,569 positions on one genome and the report never said
    so; an empty panel read as an all-clear."""
    coverage = {"sites": 1569, "read": 1519, "other_genotype": 2, "quality_filtered": 8, "hard_region": 30,
                "no_nearby_call": 10, "restoration_off": 0, "unexplained": 0}
    notes = report_logic.module_coverage_notes([{"name": "synthetic", "coverage": coverage},
                                                {"name": "rsid_only", "coverage": None}])
    assert set(notes) == {"synthetic"}
    assert [r["count"] for r in notes["synthetic"]["reasons"]] == [2, 8, 30, 10]
    variants = [_build_variant({"rsid": "rs1", "gene": "G", "genotype": ["A", "T"], "module": "m", "weight": 0.5,
                                "state": "risk", "direction": "risk"}, {})] if with_rows else []
    html = _render(other_modules=[_module_data(variants)], coverage_notes=notes)
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))
    assert "This module looks at 1,569 variants in the DNA; 1,519 are in your report and 50 are not." in text
    assert "Why 50 of this module's variants are not in your report" in text
    # Plain words (the maintainer, 2026-12-13): none of the lab terms reach the reader in this box.
    box = re.sub(r"<[^>]+>", " ", re.search(r'<p class="section-intro coverage-note">.*?</details>', html, re.S).group(0))
    # Visible with the folds closed: inside "How to read this section" a curator read the variants not in the
    # report as unaccounted for (Bones, joints and pain 0.1.0, 2026-12-23).
    before = html[:html.index('<p class="section-intro coverage-note">')]
    assert before.count("<details") == before.count("</details>")
    for term in ("call", "genotype", "quality filter", "map", "position"):
        assert not re.search(rf"\b{term}", box), term
    for reason in notes["synthetic"]["reasons"]:
        assert f"{reason['count']:,}: {reason['text']}." in text
    assert ("No annotated variants were found for this module." in text) is not with_rows


def test_the_ai_prompt_marks_an_inferred_genotype_lists_a_paper_once_and_names_weights_only_when_shown() -> None:
    """just-dna-curation's review of sleep_rhythm_quirks 1.0.0 (2026-11-30): an inferred A/A reached the
    assistant as "My genotype: A/A", one PMID repeated per study row, and a weightless module's prompt
    still spoke of a module weight."""
    variant = _build_variant({"rsid": "rs1", "gene": "G", "genotype": ["A", "A"], "module": "m", "weight": None,
                              "state": "neutral", "genotype_evidence": "restored_hom_ref", "restored_flank_bp": 40},
                             {"rs1": [{"pmid": "30804566"}, {"pmid": "30804566"}, {"pmid": "123"}]})
    report_logic.apply_weight_visibility([variant], False)
    prompt = report_logic._build_variant_ai_prompt(variant)
    assert "My genotype: A/A (inferred:" in prompt
    assert "Supporting PubMed IDs: 30804566, 123" in prompt
    assert "module weight" not in prompt.lower()
    called = _build_variant({"rsid": "rs2", "gene": "G", "genotype": ["A", "G"], "module": "m", "weight": 0.5,
                             "state": "risk"}, {})
    prompt = report_logic._build_variant_ai_prompt(called)
    assert "My genotype: A/G\n" in prompt and "module weight is not an absolute clinical risk" in prompt


@pytest.mark.parametrize("effect_allele", ["T", None], ids=["stated", "unstated"])
def test_the_alt_alleles_are_named_as_the_records_and_the_studied_allele_reaches_the_prompt(
    effect_allele: str | None,
) -> None:
    """just-dna-curation's review of sleep_rhythm_quirks 1.0.0 (2026-11-30): "Module alternate alleles:
    A/C/T" beside a conclusion about T against G. The column holds every ALT of the variant record,
    and the allele the study counted never reached the prompt."""
    variant = _build_variant({"rsid": "rs1", "gene": "NADK", "genotype": ["G", "T"], "module": "m", "weight": 0.1,
                              "state": "risk", "ref": "G", "alts": ["A", "C", "T"], "effect_allele": effect_allele}, {})
    prompt = report_logic._build_variant_ai_prompt(variant)
    assert "Module alternate alleles" not in prompt
    assert "Alternate alleles known at this position (from the module's variant record; not all were studied): A/C/T" in prompt
    assert ("Effect allele (the allele the study counted): T" in prompt) is (effect_allele is not None)
    html = _render(other_modules=[_module_data([variant])])
    assert ">Known alt alleles</th>" in html and "Module alt alleles" not in html


@pytest.mark.parametrize("phenotype", ["Two C: slightly more napping", None, ""], ids=["stated", "null", "empty"])
def test_the_module_result_for_a_genotype_is_a_column_and_reaches_the_prompt(phenotype: str | None) -> None:
    """RM14: the module's per-genotype headline (`annotations.phenotype`) never reached the report; a
    reader saw only the long conclusion behind a click. Shown only when some row states one."""
    variant = _build_variant({"rsid": "rs1", "gene": "G", "genotype": ["C", "C"], "module": "m", "weight": 0.1,
                              "state": "risk", "phenotype": phenotype}, {})
    stated = bool(phenotype)
    assert variant["phenotype"] == (phenotype or "")
    prompt = report_logic._build_variant_ai_prompt(variant)
    assert (f"Module's result for this genotype: {phenotype}" in prompt) is stated
    html = _render(other_modules=[_module_data([variant])])
    assert ("<th>Finding<span" in html) is stated
    if stated:
        assert f'<td class="finding-cell" data-label="Finding">{phenotype}</td>' in html
    header = re.search(r'<table class="ui variants">\s*<thead>(.*?)</thead>', html, re.S).group(1)
    detail = re.search(r'<tr class="variant-detail"[^>]*><td colspan="(\d+)"', html).group(1)
    assert int(detail) == header.count("<th")


def test_a_weightless_module_lists_its_strongest_tier_first(tmp_path: Path) -> None:
    """just-dna-curation's review of Big Five 3.0.0 (2026-11-30): rows ordered by rsid, not by the
    module's evidence tier. The rsids here run against the tiers, so an rsid order fails."""
    rows = [("rs1", ["tier:C"]), ("rs2", ["also_in:x", "tier:B"]), ("rs3", []), ("rs4", ["tier:A"]),
            ("rs5", ["tier:S"]), ("rs6", ["tier:A", "pleiotropic"])]
    path = tmp_path / "m_weights.parquet"
    pl.DataFrame({
        "rsid": [r for r, _ in rows], "genotype": ["A/G"] * len(rows), "module": ["m"] * len(rows),
        "gene": ["G"] * len(rows), "conclusion": ["c"] * len(rows), "weight": [None] * len(rows),
        "state": ["neutral"] * len(rows), "flags": [f for _, f in rows],
    }, schema_overrides={"weight": pl.Float64, "flags": pl.List(pl.String)}).write_parquet(path)
    info = ModuleInfo(name="m", repo_id="local", path=str(tmp_path), lead_url=str(path))
    variants = report_logic.build_module_report_data(path, "m", info)["variants"]
    assert [v["rsid"] for v in variants] == ["rs5", "rs4", "rs6", "rs2", "rs1", "rs3"]
    assert [v["tier"] for v in variants] == ["S", "A", "A", "B", "C", ""]


def test_tier_orders_before_weight(tmp_path: Path) -> None:
    """Anton, 2026-12-21: sort by tier, then effect size; a weight only breaks ties."""
    path = tmp_path / "m_weights.parquet"
    pl.DataFrame({
        "rsid": ["rs1", "rs2"], "genotype": ["A/G"] * 2, "module": ["m"] * 2, "gene": ["G"] * 2,
        "conclusion": ["c"] * 2, "weight": [0.1, 0.9], "state": ["risk"] * 2,
        "flags": [["tier:A"], ["tier:C"]],
    }, schema_overrides={"flags": pl.List(pl.String)}).write_parquet(path)
    info = ModuleInfo(name="m", repo_id="local", path=str(tmp_path), lead_url=str(path))
    assert [v["rsid"] for v in report_logic.build_module_report_data(path, "m", info)["variants"]] == ["rs1", "rs2"]


@pytest.mark.parametrize(("categories", "expected"), [
    (["Napping", "Insomnia", "Napping", "", "Handedness"],
     [("Napping", [0, 2]), ("Insomnia", [1]), ("Handedness", [4]), ("Other", [3])]),
    (["Napping", "Napping", ""], None),
    (["", None, ""], None),
], ids=["three-traits", "one-trait", "none"])
def test_a_multi_trait_module_groups_its_rows_by_category(categories: list[str | None], expected) -> None:
    """RM14: sleep_rhythm_quirks put seven traits in one table of 364 rows. 1.0.2 names the trait in
    `annotations.category`; two or more categories make one table each, in the rows' order."""
    variants = [_build_variant({"rsid": f"rs{i}", "gene": "G", "genotype": ["A", "G"], "module": "m",
                                "weight": None, "state": "neutral", "category": c}, {})
                for i, c in enumerate(categories)]
    groups = report_logic.group_by_category(variants)
    if expected is None:
        assert groups is None
        return
    assert [(g["title"], [variants.index(v) for v in g["variants"]]) for g in groups] == expected
    assert sum(len(g["variants"]) for g in groups) == len(variants)
    html = _render(other_modules=[{**_module_data(variants), "groups": groups}])
    headings = re.findall(r'<h3 class="module-group"[^>]*>(.*?) · (\d+) variants?</h3>', html)
    assert [(t, int(n)) for t, n in headings] == [(t, len(i)) for t, i in expected]
    tbodies = re.findall(r'<tbody id="(syntheticGroup\d+TBody)">', html)
    assert len(tbodies) == len(set(tbodies)) == len(expected)


def test_the_module_builder_groups_by_the_annotations_category(tmp_path: Path) -> None:
    weights = tmp_path / "m_weights.parquet"
    pl.DataFrame({
        "rsid": ["rs1", "rs2", "rs3"], "genotype": ["A/G"] * 3, "module": ["m"] * 3, "gene": ["G"] * 3,
        "conclusion": ["c"] * 3, "weight": [None] * 3, "state": ["neutral"] * 3,
        "flags": [["tier:B"], ["tier:A"], ["tier:C"]],
    }, schema_overrides={"weight": pl.Float64, "flags": pl.List(pl.String)}).write_parquet(weights)
    annotations = tmp_path / "annotations.parquet"
    pl.DataFrame({
        "rsid": ["rs1", "rs2", "rs3"], "variant_key": ["rs1", "rs2", "rs3"], "genotype": ["A/G"] * 3,
        "module": ["m"] * 3, "gene": ["G"] * 3, "conclusion": ["c"] * 3, "negatives": [""] * 3,
        "phenotype": ["A/G: napping in between", "A/G: insomnia in between", "A/G: napping in between"],
        "category": ["Napping", "Insomnia", "Napping"],
    }).write_parquet(annotations)
    info = ModuleInfo(name="m", repo_id="local", path=str(tmp_path), lead_url=str(weights),
                      annotations_url=str(annotations))
    data = report_logic.build_module_report_data(weights, "m", info)
    assert [v["rsid"] for v in data["variants"]] == ["rs2", "rs1", "rs3"]
    assert [(g["title"], [v["rsid"] for v in g["variants"]]) for g in data.get("groups") or []] == [
        ("Insomnia", ["rs2"]), ("Napping", ["rs1", "rs3"])]
    html = _render(other_modules=[{**data, "display_name": "M"}])
    assert '<h3 class="module-group" id="module-m-insomnia">Insomnia · 1 variant</h3>' in html


def test_read_rows_come_before_inferred_ones_and_show_their_tier(tmp_path: Path) -> None:
    """just-dna-curation's review of coronary 2.2.0 (2026-12-01): an inferred hom-ref row with a risk
    state ("1.9x risk") stood 8th, above sequenced results, and a row's tier showed only when expanded."""
    path = tmp_path / "m_weights.parquet"
    pl.DataFrame({
        "rsid": ["rs1", "rs2", "rs3"], "genotype": ["A/A", "A/G", "A/G"], "module": ["m"] * 3, "gene": ["G"] * 3,
        "conclusion": ["c"] * 3, "weight": [-1.9, 0.2, -0.1], "state": ["risk", "protective", "risk"],
        "flags": [["tier:C"], ["tier:A"], []],
        "genotype_evidence": ["restored_hom_ref", "called", "called"], "restored_flank_bp": [300, None, None],
    }, schema_overrides={"flags": pl.List(pl.String), "restored_flank_bp": pl.Int64}).write_parquet(path)
    info = ModuleInfo(name="m", repo_id="local", path=str(tmp_path), lead_url=str(path),
                      manifest_weighting="log odds")
    data = report_logic.build_module_report_data(path, "m", info)
    # Read rows first; among them the higher-risk read row leads (issue 46), the inferred one stays last.
    assert [v["rsid"] for v in data["variants"]] == ["rs3", "rs2", "rs1"]
    html = _render(other_modules=[{**data, "display_name": "M"}])
    badges = re.findall(r'<span class="tier-badge tier-\w+"[^>]*>(\w+)</span>', html)
    assert badges == ["A", "C"]


def test_drug_response_counts_read_positions_and_lists_read_drugs_first(tmp_path: Path) -> None:
    """RM14 item 4: Drug Response opened on 10 inferred rows of 10 on a public genome, and its
    "Variants matched", "Drugs affected" and "Guideline-level" counted annotation rows, mostly inferred.
    Here warfarin's only result is inferred at 1A; clopidogrel's read result is 2A on one position
    annotated for two drugs."""
    rows = [  # rsid, genotype, gene, drug, level, evidence
        ("rs1", "A/A", "VKORC1", "warfarin", "1A", "restored_hom_ref"),
        ("rs2", "A/G", "CYP2C19", "clopidogrel", "2A", "called"),
        ("rs2", "A/G", "CYP2C19", "citalopram", "1A", "called"),
        ("rs3", "C/C", "CYP2C19", "clopidogrel", "1B", "restored_hom_ref"),
    ]
    path = tmp_path / "pgx_weights.parquet"
    pl.DataFrame({
        "rsid": [r[0] for r in rows], "genotype": [r[1] for r in rows], "gene": [r[2] for r in rows],
        "drug": [r[3] for r in rows], "evidence_level": [r[4] for r in rows], "module": ["pgx"] * 4,
        "genotype_evidence": [r[5] for r in rows], "restored_flank_bp": [100, None, None, 200],
    }, schema_overrides={"restored_flank_bp": pl.Int64}).write_parquet(path)
    info = ModuleInfo(name="pgx", repo_id="local", path=str(tmp_path), lead_table="pharm_variants",
                      lead_url=str(path))
    data = build_pharmacogenomics_report_data(path, "pgx", info)
    assert [d["drug"] for d in data["drugs"]] == ["citalopram", "clopidogrel", "warfarin"]
    summary = data["summary"]
    assert (summary["positions_read"], summary["positions_inferred"]) == (1, 2)
    assert (summary["total_drugs"], summary["drugs_read"], summary["guideline_drugs"]) == (3, 2, 1)
    clopidogrel = data["drugs"][1]
    assert [v["rsid"] for v in clopidogrel["variants"]] == ["rs2", "rs3"]
    assert clopidogrel["best_evidence"] == "2A"
    html = _render(pgx_modules=[{**data, "display_name": "PGx"}])
    assert "1 of the 3 drugs below have inferred results only" in html
    assert '<div class="number">2</div><div class="label">Inferred positions</div>' in html
    assert "Nothing here was read from your file" in html           # warfarin: inferred only
    # A comparison writes this section once per person, and the sentence names them (the seven-person cohort, 2026-12-22).
    named = _render(pgx_modules=[{**data, "display_name": "PGx · Dad", "person_label": "Dad"}])
    assert "Nothing here was read from Dad&#39;s file" in named or "Nothing here was read from Dad's file" in named
    assert "Nothing here was read from your file" not in named


@pytest.mark.parametrize(("clin_sig", "genotype", "evidence", "said"), [
    ("pathogenic", ["C", "T"], "called", True),
    ("likely_pathogenic", ["C", "T"], "called", True),
    ("pathogenic", ["T", "T"], "called", False),
    ("pathogenic", ["C", "T"], "restored_hom_ref", False),
    ("risk_factor", ["C", "T"], "called", False),
    ("uncertain_significance", ["C", "T"], "called", False),
], ids=["p-het", "lp-het", "p-hom", "p-inferred", "risk-factor", "vus"])
def test_one_read_copy_of_a_pathogenic_variant_explains_carrier_status(
    clin_sig: str, genotype: list[str], evidence: str, said: bool,
) -> None:
    """RM14 item 3: one copy of a recessive variant (ABCA4 retinopathy, OCA2 albinism on a public genome)
    rendered as raw ClinVar text, read as a disease finding. The format carries no mode of inheritance,
    so the row says what one copy means either way and who can tell which applies."""
    variant = _build_variant({"rsid": "rs61751374", "gene": "ABCA4", "genotype": genotype, "module": "pathogenic",
                              "weight": None, "state": "risk", "clin_sig": clin_sig, "genotype_evidence": evidence,
                              "restored_flank_bp": 50 if evidence != "called" else None}, {})
    html = _render(other_modules=[_module_data([variant])])
    assert ("<tr><th>Inheritance</th>" in html) is said
    assert "If the condition needs two copies" not in html and "genetic counsellor can say" not in html
    prompt = report_logic._build_variant_ai_prompt(variant)
    assert ("I carry one copy of this variant." in prompt) is said


@pytest.mark.parametrize("evidence", ["called", "restored_hom_ref"])
def test_an_inferred_rows_conclusion_and_result_hold_only_if_the_assumption_does(evidence: str) -> None:
    """just-dna-curation's review of coronary 2.3.1 (2026-12-01): Livia's rs1333049 was assumed G/G
    inside a 9p21 stretch her VCF calls heterozygous throughout, and its row said "lower-risk version"
    as a finding. An inferred row's conclusion and result are the module's text for the assumed
    genotype, so they say they hold only if it is right."""
    inferred = evidence == "restored_hom_ref"
    variant = _build_variant({"rsid": "rs1333049", "gene": "CDKN2B-AS1", "genotype": ["G", "G"], "module": "m",
                              "weight": 0.1, "state": "protective", "conclusion": "You carry the lower-risk version.",
                              "phenotype": "Two G: lower risk", "genotype_evidence": evidence,
                              "restored_flank_bp": 156 if inferred else None}, {})
    html = _render(other_modules=[_module_data([variant])])
    assert ("<th>Conclusion, if the assumed genotype is right</th>" in html) is inferred
    assert ("<th>Conclusion</th>" in html) is not inferred
    assert ('<span class="restored-note">If assumed: </span>Two G: lower risk' in html) is inferred


# --- The opening summary (RM14 item 1) -----------------------------------------------------------

def _summary_row(rsid: str, gene: str, genotype: list[str], evidence: str = "called", **extra) -> dict:
    return {"rsid": rsid, "gene": gene, "genotype": genotype, "module": "m", "weight": extra.pop("weight", 0.0),
            "state": extra.pop("state", "risk"), "genotype_evidence": evidence,
            "restored_flank_bp": 50 if evidence != "called" else None, **extra}


def _summary_module(name: str, rows: list[dict]) -> dict:
    data = _module_data([_build_variant(r, {}) for r in rows])
    data["module_name"] = name
    data["display_name"] = name.capitalize()
    report_logic.set_row_anchors(data["variants"], name)  # as `apply_risk_order` leaves a real module's rows
    return data


def _pgx_module(rows: list[dict]) -> dict:
    variants = [_build_variant(r, {}) for r in rows]
    drugs: dict[str, dict] = {}
    for v in variants:
        drugs.setdefault(v["drug"], {"drug": v["drug"], "variants": [], "genes": [v["gene"]]})["variants"].append(v)
    return {"module_name": "pharmgkb", "display_name": "Drug response", "drugs": list(drugs.values()),
            "summary": {"positions_read": sum(not v["restored"] for v in variants),
                        "positions_inferred": sum(v["restored"] for v in variants)}}


def test_the_opening_summary_names_top_tier_or_pathogenic_results_read_first_and_inferred_apart() -> None:
    """Both readings of the public genomes' reports (2026-11-30): the clotting variant and the ClinVar
    carrier findings sat after thousands of trait rows. The first screen names them, never a lower tier or
    a row with no direction. An inferred top-tier row or guideline drug is listed too, under a heading of
    its own and marked (Anton, 2026-12-23: "Why do we exclude inferred results? We should just have to mark
    them"), never among the read ones; an inferred pathogenic row is never named."""
    clinical = _summary_module("pathogenic", [
        _summary_row("rs61751374", "ABCA4", ["A", "G"], clin_sig="pathogenic", clinvar=True,
                     phenotype="autosomal recessive ABCA4-related retinopathy|not provided|Retinitis pigmentosa"),
        _summary_row("rs1", "HOMP", ["T", "T"], clin_sig="likely_pathogenic"),
        _summary_row("rs2", "INFP", ["G", "G"], "restored_hom_ref", clin_sig="pathogenic"),
        _summary_row("rs3", "VUS", ["A", "G"], clin_sig="uncertain_significance"),
    ])
    thrombo = _summary_module("thrombophilia", [
        _summary_row("rs6025", "F5", ["C", "T"], weight=-1.5, flags=["tier:S"],
                     conclusion="CT carriers have 3.5-4.4x risk of thrombosis. Oral contraceptives add to it."),
        _summary_row("rs4", "TIERA", ["C", "T"], weight=-1.5, flags=["tier:A"]),
        _summary_row("rs5", "INFS", ["C", "C"], "restored_hom_ref", weight=-1.5, flags=["tier:S"]),
        _summary_row("rs6", "NEUS", ["C", "T"], weight=0.0, state="neutral", direction="neutral", flags=["tier:S"]),
    ])
    # The same read variant in a second module is named once, with both modules.
    other = _summary_module("cardio", [_summary_row("rs61751374", "ABCA4", ["A", "G"], clin_sig="pathogenic", clinvar=True)])
    pgx = _pgx_module([
        _summary_row("rs4244285", "CYP2C19", ["A", "G"], drug="clopidogrel", evidence_level="1A"),
        _summary_row("rs7", "VKORC1", ["C", "C"], "restored_hom_ref", drug="warfarin", evidence_level="1A"),
        _summary_row("rs8", "SLCO1B1", ["C", "T"], drug="simvastatin", evidence_level="2A"),
    ])
    s = report_logic.build_opening_summary(None, [clinical, thrombo, other], [pgx], [], {}, {})

    assert [(f["gene"], f["one_copy"]) for f in s["clinvar"]] == [("ABCA4", True), ("HOMP", False)]
    abca4 = s["clinvar"][0]
    assert abca4["conditions"] == ["autosomal recessive ABCA4-related retinopathy", "Retinitis pigmentosa"]
    assert [m["name"] for m in abca4["modules"]] == ["pathogenic", "cardio"]
    # ClinVar is named only where the row is marked as in ClinVar: from format 0.13 `clin_sig` and the
    # pathogenic flag mirror any source's call (RM640, RM641; #50). HOMP's call carries no such mark.
    assert [(f["gene"], f["in_clinvar"]) for f in s["clinvar"]] == [("ABCA4", True), ("HOMP", False)]
    assert [(f["gene"], f["sentence"]) for f in s["strong"]] == [("F5", "CT carriers have 3.5-4.4x risk of thrombosis.")]
    assert [(d["drug"], d["evidence"]) for d in s["drugs"]] == [("clopidogrel", "1A")]
    assert [f["gene"] for f in s["inferred_strong"]] == ["INFS"]
    assert [(d["drug"], d["evidence"]) for d in s["inferred_drugs"]] == [("warfarin", "1A")]
    panels = {p["display_name"]: (p["read"], p["inferred"]) for p in s["panels"]}
    assert panels == {"Pathogenic": (3, 1), "Thrombophilia": (3, 1), "Cardio": (1, 0), "Drug response": (2, 1)}

    html = _render(other_modules=[clinical, thrombo, other], opening_summary=s)
    assert html.index('id="summary"') < html.index('id="module-pathogenic"')
    assert "one copy of a variant ClinVar lists as\n                pathogenic." in html
    # a row its module marks without ClinVar is never said to be ClinVar's (issue 50)
    assert "two copies of a variant its module marks as\n                likely pathogenic" in html
    assert "ClinVar lists as\n                likely pathogenic" not in html
    # every condition ClinVar lists is shown, under words saying whose list it is (Anton, 2026-12-24)
    assert "ClinVar lists this variant for 2 conditions" in html
    assert "<td>autosomal recessive ABCA4-related retinopathy</td>" in html and "<td>Retinitis pigmentosa</td>" in html
    # each result links to its own row, whose id is in the page; a drug leads to the drug's own block
    assert abca4["row"] and f'id="{abca4["row"]}"' in html and f"revealRow(event, '{abca4['row']}')" in html
    f5 = s["strong"][0]
    assert f5["row"] and f'id="{f5["row"]}"' in html
    clopidogrel = s["drugs"][0]
    assert clopidogrel["drug_anchor"].startswith("drug-")
    assert f'href="#{clopidogrel["drug_anchor"]}">clopidogrel</a>' in html
    assert 'title="HGNC: CYP2C19 (opens in a new tab)"' in html
    # the condition is named recessive, so the summary says carrier outright, never both branches (Anton, 2026-12-22)
    assert "Carrier: recessive condition, one copy</span>" in html
    assert "If the condition is recessive" not in html and "can tell which applies" not in html
    glance = html.split('id="module-pathogenic"')[0]
    assert "INFP" not in glance
    # every inferred result sits after the read ones, under its own heading, each carrying the badge
    read_part, inferred_part = glance.split('id="glance-inferred"')
    inferred_part = inferred_part.split("What each section read")[0]
    assert "F5" in read_part and "INFS" not in read_part
    assert read_part.split('id="summary"')[1].count('class="restored-badge"') == 1  # the introduction's own
    assert "INFS" in inferred_part and "F5" not in inferred_part
    assert "warfarin" in inferred_part and "clopidogrel" not in inferred_part and "warfarin" not in read_part
    assert inferred_part.count('class="restored-badge"') == 2  # the row and the drug line
    assert "are not listed here" not in glance and "marked <span" in " ".join(glance.split())


@pytest.mark.parametrize(("conditions", "zygosity", "kind", "label"), [
    (["Autosomal recessive OCA2-related disorders", "Albinism"], "het", "recessive", "Carrier: recessive condition, one copy"),
    (["autosomal recessive ABCA4-related retinopathy"], "hom", "recessive", "Recessive condition, two copies"),
    (["Autosomal dominant polycystic kidney disease"], "het", "dominant", "Dominant condition, one copy: one is enough"),
    (["X-linked recessive ichthyosis"], "het", "x_linked", "X-linked condition, one copy"),
    (["Autosomal recessive deafness", "Autosomal dominant deafness"], "het", "mixed", "Recessive and dominant forms listed, one copy"),
    (["Leprosy, susceptibility to, 1", "Hepatitis C virus, susceptibility to"], "het", "unknown", "One copy; inheritance not stated by ClinVar"),
    ([], "het", "unknown", "One copy; inheritance not stated by ClinVar"),
])
def test_a_clinvar_finding_states_the_inheritance_its_condition_names_give(conditions, zygosity, kind, label) -> None:
    """Anton, 2026-12-22, of "Autosomal recessive OCA2-related disorders ... If the condition is recessive, one copy
    usually means ... if it is dominant ... A genetic counsellor or doctor can tell which applies": the name says
    recessive and the report knows the copies, so it gives one label, its meaning on hover; where the names say
    neither, the label says that."""
    assert report_logic.inheritance_of(conditions) == kind
    shown = report_logic.inheritance_label(kind, zygosity)
    # what the copies mean is said per condition, by each condition's own name (Livia, 2026-12-24)
    per = report_logic.inheritance_label(kind, zygosity, conditions)["per_condition"]
    assert [c["name"] for c in per] == conditions
    assert all(c["kind"] == report_logic.inheritance_of([c["name"]]) for c in per)
    assert all(c["meaning"] == report_logic.copies_meaning(c["kind"], zygosity) for c in per)
    assert shown["label"] == label and shown["kind"] == kind and shown["hint"]
    assert "counsellor" not in shown["hint"] and "doctor" not in shown["hint"]


_CF = "Cystic fibrosis, autosomal recessive"


def _cf_row(rsid: str, gene: str, start: int, gt: str = "0/1", ps: int | None = None, chrom: str = "7") -> dict:
    return _summary_row(rsid, gene, ["G", "A"], clin_sig="pathogenic", clinvar=True, phenotype=_CF,
                        chrom=chrom, start=start, ref="G", alt="A", GT=gt, PS=ps)


def _two_variant_summary(*modules: tuple[str, list[dict]]) -> tuple[dict, list[dict]]:
    """Each module's rows built and relabelled as the report builds them, then At a glance over them."""
    built = [_summary_module(name, rows) for name, rows in modules]
    report_logic.apply_two_variant_genes([v for m in built for v in m["variants"]])
    return report_logic.build_opening_summary(None, built, [], [], {}, {}), built


@pytest.mark.parametrize("modules, labels", [
    # Two different one-copy variants in one recessive gene, unphased: not two carrier results (issue 55).
    ([("pathogenic", [_cf_row("rs113993960", "CFTR", 117559590), _cf_row("rs75527207", "CFTR", 117587806)])],
     {"rs113993960": "Two variants in this gene, one copy of each", "rs75527207": "Two variants in this gene, one copy of each"}),
    # One alone stays a carrier.
    ([("pathogenic", [_cf_row("rs113993960", "CFTR", 117559590)])],
     {"rs113993960": "Carrier: recessive condition, one copy"}),
    # Two in different genes: each its own carrier result.
    ([("pathogenic", [_cf_row("rs113993960", "CFTR", 117559590), _cf_row("rs80338939", "GJB2", 20189511, chrom="13")])],
     {"rs113993960": "Carrier: recessive condition, one copy", "rs80338939": "Carrier: recessive condition, one copy"}),
    # One variant listed by two modules counts once.
    ([("pathogenic", [_cf_row("rs113993960", "CFTR", 117559590)]), ("cancer", [_cf_row("rs113993960", "CFTR", 117559590)])],
     {"rs113993960": "Carrier: recessive condition, one copy"}),
    # Phased in one phase set, on opposite copies: both copies affected.
    ([("pathogenic", [_cf_row("rs113993960", "CFTR", 117559590, "0|1", 117500000),
                      _cf_row("rs75527207", "CFTR", 117587806, "1|0", 117500000)])],
     {"rs113993960": "Two variants in this gene, one on each copy", "rs75527207": "Two variants in this gene, one on each copy"}),
    # Phased in one phase set, on the same copy: the other copy is intact.
    ([("pathogenic", [_cf_row("rs113993960", "CFTR", 117559590, "0|1", 117500000),
                      _cf_row("rs75527207", "CFTR", 117587806, "0|1", 117500000)])],
     {"rs113993960": "Carrier: two variants on the same copy", "rs75527207": "Carrier: two variants on the same copy"}),
    # Phased, but in two phase sets: the file does not settle it.
    ([("pathogenic", [_cf_row("rs113993960", "CFTR", 117559590, "0|1", 117500000),
                      _cf_row("rs75527207", "CFTR", 117587806, "1|0", 117580000)])],
     {"rs113993960": "Two variants in this gene, one copy of each", "rs75527207": "Two variants in this gene, one copy of each"}),
], ids=["two-in-one-gene", "one-alone", "two-genes", "one-in-two-modules", "phased-each-copy", "phased-same-copy",
        "two-phase-sets"])
def test_two_variants_in_one_recessive_gene_are_not_two_carrier_results(modules, labels) -> None:
    """GitHub issue 55: two different one-copy pathogenic CFTR rows were each labelled Carrier and "not expected to
    have the condition", and nothing said both were in one gene; on opposite copies they can cause it. The summary
    and every row say the same, the other variant is named, and the badge is a carrier's green only when the file
    places both on one copy."""
    s, built = _two_variant_summary(*modules)
    assert {f["rsid"]: f["inheritance"]["label"] for f in s["clinvar"]} == labels
    rows = {v["rsid"]: v["inheritance"] for m in built for v in m["variants"]}
    assert {rsid: i["label"] for rsid, i in rows.items()} == labels
    for rsid, label in labels.items():
        pair = rows[rsid].get("two_variants")
        assert (pair is not None) is label.startswith(("Two variants", "Carrier: two"))
        if pair:
            others = set(labels) - {rsid}
            assert set(pair["others"]) == others and all(o in rows[rsid]["hint"] for o in others)
            assert "CFTR" in rows[rsid]["hint"]
            assert (rows[rsid]["kind"] == "recessive") is (pair["phase"] == "same_copy")
            assert "not expected to have the condition" not in rows[rsid]["hint"]
    html = _render(other_modules=built, opening_summary=s)
    for label in set(labels.values()):
        assert f"{label}</span>" in html


_TTN = "Dilated cardiomyopathy 1G|Autosomal recessive limb-girdle muscular dystrophy type 2J"


@pytest.mark.parametrize("gene, phenotype, genotype, evidence, carrier", [
    ("OCA2", "Autosomal recessive OCA2-related disorders|Albinism", ["A", "G"], "called", True),
    ("MUTYH", "Familial adenomatous polyposis 2", ["A", "G"], "called", True),    # the gene settles what the name leaves out
    ("TTN", _TTN, ["A", "G"], "called", False),                                 # a dominant heart disease in the same list
    ("CLCN1", "Congenital myotonia, autosomal dominant form|Congenital myotonia, autosomal recessive form", ["A", "G"], "called", False),
    ("IL10", "Leprosy, susceptibility to, 1", ["A", "G"], "called", False),     # not the gene's recessive disease
    ("BRCA1", "Hereditary breast ovarian cancer syndrome", ["A", "G"], "called", False),
    ("NOSUCHGENE", "Some condition", ["A", "G"], "called", False),              # nothing settles it: it stays a risk
    ("OCA2", "Autosomal recessive OCA2-related disorders", ["A", "A"], "called", False),
    ("OCA2", "Autosomal recessive OCA2-related disorders", ["A", "G"], "restored_hom_ref", False),
])
def test_one_copy_for_a_recessive_condition_is_a_carrier_result_and_no_higher_risk(gene, phenotype, genotype, evidence, carrier) -> None:
    """Anton, 2026-12-28: "there is NO higher risk for me, but higher risk for my possible kids. We need other visual
    marker". Whatever the names and the gene do not settle stays marked as a risk."""
    v = _build_variant(_summary_row("rs1", gene, genotype, evidence, clin_sig="pathogenic", clinvar=True, phenotype=phenotype), {})
    risky = report_logic.apply_risk_order([v], True, "m")
    read = evidence == "called"
    assert v["carrier"] is carrier and v["higher_risk"] is (read and not carrier) and bool(risky) is v["higher_risk"]
    html = _render(other_modules=[_module_data([v])])
    row = html.split('class="variant-summary', 1)[1].split(">", 1)[0]
    assert ("carrier-row" in row) is carrier and ("risk-row" in row) is v["higher_risk"]
    assert (">Carrier: matters for children</span>" in html) is carrier
    assert ("Not a higher risk for a person with one copy" in html) is carrier


@pytest.mark.parametrize("second_gt, risk", [("1|0", True), ("0|1", False)], ids=["each-copy", "same-copy"])
def test_two_variants_in_one_gene_are_a_risk_again_unless_both_sit_on_one_copy(second_gt, risk) -> None:
    rows = [_build_variant(r, {}) for r in (_cf_row("rs113993960", "CFTR", 117559590, "0|1", 1), _cf_row("rs75527207", "CFTR", 117587806, second_gt, 1))]
    assert all(v["carrier"] for v in rows)
    report_logic.apply_two_variant_genes(rows)
    assert len(report_logic.apply_risk_order(rows, True, "m")) == (2 if risk else 0)
    assert all(v["carrier"] is not risk for v in rows)


def test_a_common_susceptibility_shows_a_neutral_mark_on_its_row_and_at_a_glance(monkeypatch) -> None:
    """IL10 rs1800896 on two copies: no red on the row, none in the glance table, and its hint says how common it is."""
    names = "Leprosy, susceptibility to, 1|Hepatitis C virus, susceptibility to"
    module = _summary_module("pathogenic", [_summary_row(
        "rs1800896", "IL10", ["C", "C"], clin_sig="pathogenic", clinvar=True, weight=-1.0, phenotype=names, chrom="1",
        start=206773552, ref="T", conclusion=f"ClinVar: pathogenic (1★) — {names} | genotype: homozygous (two copies)")])
    monkeypatch.setattr(report_logic, "allele_frequencies", lambda loci, cache=None: {locus: 0.4006 for locus in loci})
    report_logic.apply_common_susceptibilities(module["variants"])
    module["risk_rows"] = report_logic.apply_risk_order(module["variants"], True, "pathogenic")
    row = _render(other_modules=[module]).split("<tbody", 1)[1]
    assert ">Linked to susceptibility</span>" in row and "Higher risk</span>" not in row.split("</tbody>")[0]
    assert "about 40 in 100 copies" in row
    summary = report_logic.build_opening_summary(None, [module], [], [], {}, {})
    table = glance_table(glance_findings([{"label": n, "s": summary} for n in ("Anna", "Ben")]))
    cells = [c for section in table for r in section["rows"] for c in r["cells"] if c]
    assert cells and all(c["tone"] == "" for c in cells)


def test_an_uncertain_reading_is_marked_in_the_higher_risk_list_and_at_a_glance() -> None:
    """The model reviewer, 2026-12-30: the mark stood in the table only, so the overview named a doubtful result plainly."""
    def row(rsid: str, gene: str, **reads: object) -> dict:
        return {**_summary_row(rsid, gene, ["C", "T"], clin_sig="pathogenic", clinvar=True, weight=-1.0, phenotype="Condition",
                               conclusion="ClinVar: pathogenic (2★)"), **_called(ref="C", alt="T", **reads)}
    module = _summary_module("pathogenic", [row("rs1", "DOUBTFUL", DP=9, AD=[8, 1]), row("rs2", "SURE")])
    module["risk_rows"] = report_logic.apply_risk_order(module["variants"], True, "pathogenic")
    summary = report_logic.build_opening_summary(None, [module], [], [], {}, {})
    second = _summary_module("traits", [_summary_row("rs9", "OTHER", ["A", "G"])])  # At a glance needs two sections
    html = _render(other_modules=[module, second], opening_summary=summary)
    entries = [li for li in re.findall(r"<li>.*?</li>", html, re.S) if "DOUBTFUL" in li or "SURE" in li]
    glance = [li for li in entries if "ClinVar lists" in li]
    chips = [li for li in entries if li not in glance]
    assert len(glance) == 2 and len(chips) >= 2, entries
    for li in chips + glance:
        assert ("uncertain reading" in li and "only 9 reads" in li) is ("DOUBTFUL" in li)
    # side by side the mark stands in the cell of the person it is about, and in no one else's
    module["variants"][0]["caller"]["weak"], sure = [], summary
    fine = report_logic.build_opening_summary(None, [module], [], [], {}, {})
    table = glance_table(glance_findings([{"label": "Anna", "s": sure}, {"label": "Ben", "s": fine}]))
    cells = {r["f"]["gene"]: [bool(c["weak"]) for c in r["cells"]] for part in table for r in part["rows"]}
    assert cells == {"DOUBTFUL": [True, False], "SURE": [False, False]}


def test_a_clinvar_line_joined_with_bars_is_shown_as_a_list() -> None:
    """Anton, 2026-12-28: "exceptionaly hard to read, all those conditions separated by "|" line"."""
    names = "Myopathy|Myotonia levior|not provided|Tip-toe gait"
    v = _build_variant(_summary_row("rs1", "CLCN1", ["C", "T"], clin_sig="pathogenic", clinvar=True, phenotype=names,
                                    conclusion=f"ClinVar: pathogenic (2★) — {names} | genotype: heterozygous (one copy)"), {})
    html = _render(other_modules=[_module_data([v])])
    assert all(f"<td>{name}</td>" in html for name in ("Myopathy", "Myotonia levior", "Tip-toe gait"))
    assert "Myopathy|" not in html.split("<tbody", 1)[1].split("data-q")[0] and "Conditions ClinVar lists" in html


def test_an_inferred_or_two_copy_finding_never_pairs_up() -> None:
    """Only read one-copy findings pair: an inferred row carries no reading, and two copies of one variant is
    already the recessive label's own case."""
    hom = _cf_row("rs75527207", "CFTR", 117587806)
    hom["genotype"] = ["A", "A"]
    s, _ = _two_variant_summary(("pathogenic", [_cf_row("rs113993960", "CFTR", 117559590), hom]))
    assert {f["rsid"]: f["inheritance"]["label"] for f in s["clinvar"]} == {
        "rs113993960": "Carrier: recessive condition, one copy", "rs75527207": "Recessive condition, two copies"}


def test_an_opening_summary_with_no_finding_says_so_and_still_lists_every_section() -> None:
    trait = _summary_module("bigfive", [_summary_row("rs1", "G", ["A", "T"], weight=0.2, state="significant",
                                                     direction="unknown", flags=["tier:S"])])
    neutral = _summary_module("vo2max", [_summary_row("rs2", "H", ["A", "T"], "restored_hom_ref", weight=0.2,
                                                      state="protective", flags=["tier:A"])])
    s = report_logic.build_opening_summary(None, [trait, neutral], [], [], {"vo2max": {"sites": 9, "read": 4}}, {})
    assert not any(v for k, v in s.items() if k != "panels")
    html = " ".join(_render(other_modules=[trait, neutral], opening_summary=s).split())
    assert "No module found a result, read from your file or inferred," in html
    assert 'id="glance-inferred"' not in html
    assert "<td>4 of 9</td>" in html and "<td>not counted</td>" in html
    uncounted = report_logic.build_opening_summary(None, [trait, neutral], [], [], {}, {})
    assert "Module positions read" not in _render(other_modules=[trait, neutral], opening_summary=uncounted)


def test_medical_sections_come_before_trait_sections() -> None:
    trait = {"module_name": "bigfive", "summary": {"directional": False}, "variants": [{"clin_sig": ""}]}
    first = {"module_name": "coronary", "summary": {"directional": True}, "variants": []}
    second = {"module_name": "vo2max", "summary": {"directional": True}, "variants": [{"clin_sig": ""}]}
    clinvar = {"module_name": "pathogenic", "summary": {"directional": True}, "variants": [{"clin_sig": "pathogenic"}]}
    order = report_logic.medical_sections_first([trait, first, second, clinvar])
    assert [m["module_name"] for m in order] == ["pathogenic", "coronary", "vo2max", "bigfive"]


@pytest.mark.parametrize("evidences", [["called", "restored_hom_ref"], ["restored_hom_ref"], ["called"]],
                         ids=["both", "inferred-only", "read-only"])
def test_inferred_rows_are_folded_under_the_read_table(evidences: list[str]) -> None:
    """RM14 item 2: about 1,400 inferred rows per public-genome report sat in the tables beside read ones
    and led some of them. Read rows stay in the table; inferred ones go in a fold under it, with the
    same columns."""
    variants = [
        _build_variant({"rsid": f"rs{i}", "gene": "G", "genotype": ["A", "T"] if e == "called" else ["A", "A"],
                        "module": "m", "weight": 0.5, "state": "risk", "phenotype": "Result text",
                        "genotype_evidence": e, "restored_flank_bp": 50 if e != "called" else None}, {})
        for i, e in enumerate(evidences)
    ]
    html = _render(other_modules=[_module_data(variants)])
    fold = html.split('<details class="inferred-fold">')
    has_read, has_inferred = "called" in evidences, "restored_hom_ref" in evidences
    assert (len(fold) == 2) is has_inferred
    assert ('id="syntheticTBody"' in html) is has_read
    assert ("Nothing here was read from your file" in html) is (not has_read)
    if has_inferred:
        folded = fold[1].split("</details>")[0]
        inferred_rsid = f"rs{evidences.index('restored_hom_ref')}"
        assert 'id="syntheticTBodyInferred"' in folded and inferred_rsid in folded
        assert "1 inferred result:" in folded
    if has_read:
        table = html.split('id="syntheticTBody"')[1].split("</tbody>")[0]
        assert f"rs{evidences.index('called')}" in table and "Inferred" not in table
    # Both tables keep one column set: every detail row spans the same width.
    assert len(set(re.findall(r'colspan="(\d+)"', html))) == 1



def test_positive_and_negative_are_said_out_of_the_read_rows() -> None:
    """RM14 item 5: Positive and Negative counted read rows beside a total that included inferred ones,
    so neither number had a denominator the reader could see."""
    variants = [_build_variant(_trait_row("rs1", 0.4, "protective"), {}),
                _build_variant(_trait_row("rs2", -0.4, "risk"), {}),
                _build_variant({**_trait_row("rs3", 0.4, "protective"), "genotype": ["A", "A"],
                                "genotype_evidence": "restored_hom_ref", "restored_flank_bp": 50}, {})]
    data = _module_data(variants)
    data["summary"].update(total_positive=1, total_negative=1, total_restored=1)
    html = _render(other_modules=[data])
    assert '<div class="number">2</div><div class="label">Read from your file</div>' in html
    assert '<div class="label">Positive, of 2 read</div>' in html and '<div class="label">Negative, of 2 read</div>' in html


def test_the_variant_table_counts_copies_of_the_effect_allele() -> None:
    """The maintainer (2026-12-13), of the "same" / "different" column: "Can we just give real values?"
    The cell counts the copies carrying the study's effect allele; without one it shows a dash."""
    variants = [_build_variant({"rsid": "rs1", "gene": "G", "genotype": ["A", "A"], "module": "m", "effect_allele": "A"}, {}),
                _build_variant({"rsid": "rs2", "gene": "G", "genotype": ["A", "T"], "module": "m", "effect_allele": "T"}, {}),
                _build_variant({"rsid": "rs3", "gene": "G", "genotype": ["C", "C"], "module": "m", "effect_allele": "T"}, {}),
                _build_variant({"rsid": "rs4", "gene": "G", "genotype": ["A", "T"], "module": "m"}, {}),
                _build_variant({"rsid": "rs5", "gene": "G", "genotype": ["A"], "module": "m", "effect_allele": "A"}, {})]
    assert [v["effect_copies"] for v in variants] == [2, 1, 0, None, None]
    html = _render(other_modules=[_module_data(variants)])
    # The count sits in the expanded row; the Finding carries it in the collapsed one (FORMATS.md).
    assert "<td>2 of 2 (A)</td>" in html and "<td>0 of 2 (T)</td>" in html
    assert ">same</span>" not in html and ">different</span>" not in html
    assert ">Copies of the version the study measured</th>" in html
    # The effect allele stands out in the genotype cell (the maintainer: "a color (or bold)").
    assert '<td class="genotype-cell" data-label="Your genotype">A/<strong class="effect-allele"' in html and ">T</strong>" in html
    assert variants[3]["genotype_marks"] == []  # no effect allele named: the genotype as it is


import shutil
import subprocess

# A DOM just large enough for the report's table script: rows with text, a class list, a detail
# sibling, and a status span. The script under test is the one the rendered report ships.
_FAKE_DOM_JS = r"""
function classList() { const s = new Set(); return {
    add: c => s.add(c), remove: c => s.delete(c), contains: c => s.has(c),
    toggle: (c, on) => { if (on === undefined) on = !s.has(c); on ? s.add(c) : s.delete(c); return on; } }; }
const input = JSON.parse(require("fs").readFileSync(0, "utf8"));
const rows = [];
input.rows.forEach(function(r, i) {
    const row = { textContent: r.text, classList: classList(), hasAttribute: a => a === "data-preview-row",
                  querySelector: () => null };
    if (i >= input.limit) row.classList.add("preview-overflow");
    const detail = { textContent: r.detail, classList: classList(), hasAttribute: () => false };
    detail.classList.add("variant-detail");
    row.nextElementSibling = detail;
    rows.push(row, detail);
});
const status = { innerHTML: "" };
const toggle = { hidden: false, getAttribute: () => "false" };
global.window = { addEventListener: () => {}, scrollY: 0 };
global.document = {
    addEventListener: () => {},
    getElementById: id => id === "t" ? { children: rows } : id === "tStatus" ? status : null,
    querySelector: () => toggle,
};
eval(input.script);
const out = [];
input.queries.forEach(function(q) {
    filterTableRows({ value: q }, "t");
    const summary = rows.filter(r => r.hasAttribute("data-preview-row"));
    out.push({ shown: summary.map((r, i) => !r.classList.contains("search-miss") && !r.classList.contains("preview-overflow")),
               status: status.innerHTML, toggle_hidden: toggle.hidden });
});
console.log(JSON.stringify(out));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node to run the report's script")
def test_the_table_search_shows_every_match_and_clearing_it_restores_the_preview() -> None:
    """RM14 item 9: tables of up to ~1,000 rows had no search. A query matches a row's own text or its
    details (a drug or conclusion lives only there), lifts the preview limit, and hides the toggle;
    an empty query puts the preview back."""
    limit = report_logic.TABLE_PREVIEW_ROWS
    n = limit + 5
    variants = [_build_variant({"rsid": f"rs{i}", "gene": "APOE" if i in (1, n - 1) else "LPA",
                                "genotype": ["A", "T"], "module": "m"}, {}) for i in range(n)]
    html = _render(other_modules=[_module_data(variants)])
    assert html.count('class="table-search"') == 1
    script = next(s for s in re.findall(r"<script>(.*?)</script>", html, re.S) if "filterTableRows" in s)
    rows = [{"text": f"rs{i} {'APOE' if i in (1, n - 1) else 'LPA'}", "detail": "warfarin" if i == 3 else ""}
            for i in range(n)]
    payload = json.dumps({"script": script, "rows": rows, "limit": limit,
                          "queries": ["apoe", "Warfarin", "nothing-like-this", ""]})
    run = subprocess.run(["node", "-e", _FAKE_DOM_JS], input=payload, capture_output=True, text=True)
    assert run.returncode == 0, run.stderr[-2000:]
    result = json.loads(run.stdout)
    apoe, drug, none_, cleared = result
    assert [i for i, s in enumerate(apoe["shown"]) if s] == [1, n - 1]  # past the preview limit too
    assert apoe["status"] == f"<strong>2</strong> of {n} rows match" and apoe["toggle_hidden"]
    assert [i for i, s in enumerate(drug["shown"]) if s] == [3]
    assert not any(none_["shown"]) and none_["status"].startswith("<strong>0</strong>")
    assert cleared["shown"] == [i < limit for i in range(n)] and not cleared["toggle_hidden"]
    assert cleared["status"] == f"Showing first <strong>{limit}</strong> of {n} rows"


def test_a_short_table_has_no_search_box() -> None:
    variants = [_build_variant({"rsid": "rs1", "gene": "G", "genotype": ["A", "T"], "module": "m"}, {})]
    assert 'class="table-search"' not in _render(other_modules=[_module_data(variants)])


def _assertion(start: int, alt: str, clin_sig: str, stars: int | None, condition: str = "c") -> dict:
    return {"chrom": "1", "start": start, "ref": "G", "alt": alt, "clin_sig": clin_sig, "review_stars": stars,
            "review_status": "criteria_provided,_single_submitter", "condition": condition}


def test_clinvar_review_stars_come_from_the_record_making_the_rows_own_call() -> None:
    """RM14: a one-star single submission (Livia's IL10 entry) read the same as an expert panel's call.
    Records are joined on position and carried allele, never on `variant_key` (published ClinVar modules
    key rows by rsID, the assertion table by coordinate id); only records making the row's own call count."""
    weights = pl.DataFrame({
        "chrom": ["1", "1", "1"], "start": [100, 200, 300], "ref": ["G", "G", "G"],
        "genotype": [["A", "G"], ["G", "G"], ["A", "G"]], "rsid": ["rs1", "rs2", "rs3"],
        "variant_key": ["rs1", "rs2", "rs3"],
    }, schema_overrides={"start": pl.UInt32}).lazy()
    assertions = pl.DataFrame([
        _assertion(100, "A", "pathogenic", 1, "b"), _assertion(100, "A", "pathogenic", 3, "a"),
        _assertion(100, "A", "benign", 4),          # carried allele, another call: never shown
        _assertion(100, "T", "pathogenic", 4),      # an allele the sample does not carry
        _assertion(200, "A", "pathogenic", 2),      # hom-ref sample: nothing carried
        _assertion(300, "A", "pathogenic", None),   # a not_found row has no stars
    ]).lazy()
    joined = report_logic._join_clinical_assertions(weights, assertions, "m").collect()
    assert joined.height == 3 and joined["rsid"].to_list() == ["rs1", "rs2", "rs3"]
    reviews = {r["rsid"]: report_logic._best_assertion(r[report_logic._ASSERTIONS_COLUMN], "pathogenic")
               for r in joined.to_dicts()}
    assert reviews["rs1"]["stars"] == 3 and reviews["rs1"]["records"] == 2
    assert reviews["rs1"]["review_status"] == "criteria provided, single submitter"
    assert reviews["rs2"] is None and reviews["rs3"] is None
    assert report_logic._best_assertion(joined.to_dicts()[0][report_logic._ASSERTIONS_COLUMN], "") is None

    one_star = {"stars": 1, "stars_text": "one submitter", "review_status": "criteria provided, single submitter", "records": 1}
    row = {"rsid": "rs1", "gene": "IL10", "genotype": ["A", "G"], "module": "m", "clin_sig": "pathogenic",
           report_logic._ASSERTIONS_COLUMN: [{**_assertion(100, "A", "pathogenic", 1)}]}
    variant = _build_variant(row, {})
    assert variant["clinvar_review"] == one_star
    data = _module_data([variant])
    other = {**_module_data([]), "module_name": "other"}
    html = _render(other_modules=[data, other],
                   opening_summary=report_logic.build_opening_summary(None, [data, other], [], [], {}, {}))
    assert html.count('aria-label="1 of 4 ClinVar review stars"') == 2  # the details and At a glance
    assert "&#9733;&#9734;&#9734;&#9734;" in html and "not yet confirmed by another" in html
    assert "<th>ClinVar review</th>" not in _render(other_modules=[_module_data([_build_variant(
        {k: v for k, v in row.items() if k != report_logic._ASSERTIONS_COLUMN}, {})])])


def test_a_lead_table_without_coordinates_gets_no_clinvar_review() -> None:
    weights = pl.DataFrame({"rsid": ["rs1"], "genotype": [["A", "G"]]}).lazy()
    joined = report_logic._join_clinical_assertions(weights, pl.DataFrame([_assertion(1, "A", "pathogenic", 2)]).lazy(), "m")
    assert report_logic._ASSERTIONS_COLUMN not in joined.collect_schema().names()


_LINK_DOM_JS = r"""
const input = JSON.parse(require("fs").readFileSync(0, "utf8"));
const listeners = [];
global.window = { addEventListener: () => {}, scrollY: 0 };
global.document = { addEventListener: (type, fn) => listeners.push([type, fn]), getElementById: () => null };
eval(input.script);
const container = { getAttribute: a => a === "data-q" ? input.q : null };
const out = [];
input.events.forEach(function(type) {
    const attrs = { href: input.base };
    const link = { getAttribute: a => attrs[a], setAttribute: (a, v) => { attrs[a] = v; },
                   closest: sel => sel === ".ai-explain-links" ? container : null };
    const target = { closest: sel => sel === "a.ai-explain-link" ? link : null };
    listeners.filter(l => l[0] === type).forEach(l => { l[1]({ target: target }); l[1]({ target: target }); });
    out.push(attrs.href);
});
console.log(JSON.stringify({ out: out, types: listeners.map(l => l[0]) }));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node to run the report's script")
def test_an_assistant_link_gets_its_rows_question_when_used() -> None:
    """The page carries each row's question once (`data-q`); a link pressed, focused or right-clicked gets
    exactly `base + question`, once however often the event fires, so the assistant receives what the four
    full URLs used to carry."""
    variant = _build_variant({"rsid": "rs1", "gene": "APOE", "genotype": ["C", "T"], "weight": 0.1}, {})
    html = _render(other_modules=[_module_data([variant])])
    script = next(s for s in re.findall(r"<script>(.*?)</script>", html, re.S) if "completeAssistantLink" in s)
    link = variant["ai_explain_links"][0]
    events = ["mousedown", "touchstart", "focusin", "contextmenu", "click"]
    stored = re.search(r'data-q="([^"]+)"', html).group(1)  # as the page holds it, the repeated sentences marked
    assert "!0" in stored and len(stored) < len(link["q"]) / 2
    payload = json.dumps({"script": script, "q": stored, "base": link["base"], "events": events})
    run = subprocess.run(["node", "-e", _LINK_DOM_JS], input=payload, capture_output=True, text=True)
    assert run.returncode == 0, run.stderr[-2000:]
    result = json.loads(run.stdout)
    assert result["out"] == [link["url"]] * len(events)
    assert link["url"] == link["base"] + link["q"]


def test_the_repeated_sentences_leave_every_question_and_come_back_whole() -> None:
    """RM14 item 10: each of the four sentences is on the page once, whichever question it belongs to, and a mark
    can never be read out of a question's own text, an exclamation mark and digit included."""
    parts = report_logic.shared_question_parts()
    assert not any("!" in part for part in parts)
    one_copy = _build_variant({"rsid": "rs1", "gene": "APOE", "genotype": ["C", "T"], "weight": 0.1,
                               "conclusion": "Beware!0 of !3 marks"}, {}) | {"one_copy_pathogenic": True}
    gene = {"gene": "ABO", "status": "called", "phenotype": "A", "readings": [], "sites": []}
    marks = {}
    for name, question in (("variant", report_logic._build_variant_ai_links(one_copy)[0]["q"]),
                           ("gene", _build_phenotype_ai_links("Blood groups", gene)[0]["q"])):
        stored = report_logic.with_shared_parts(question)
        marks[name] = re.findall(r"!(\d)", stored)
        assert re.sub(r"!(\d)", lambda m: parts[int(m.group(1))], stored) == question
    assert marks == {"variant": ["0", "1", "2"], "gene": ["3"]}
    html = _render(other_modules=[_module_data([_build_variant(
        {"rsid": f"rs{i}", "genotype": ["C", "T"], "weight": 0.1}, {}) for i in range(3)])])
    assert [html.count(part) for part in parts] == [1, 1, 1, 1]


def test_stripping_indentation_keeps_every_token_and_the_scripts_working() -> None:
    """RM14 item 10: the template's indentation and blank lines were a third of a 25 MB report. Stripping
    them must leave every whitespace-separated token as it was, and must not reach a whitespace-sensitive
    element (none exists in the report; a new one would need rendering outside the strip)."""
    variants = [_build_variant({"rsid": f"rs{i}", "gene": "APOE", "genotype": ["C", "T"], "module": "m",
                                "weight": 0.1, "conclusion": "Line one.\n    Line two."}, {}) for i in range(15)]
    html = _render(other_modules=[_module_data(variants)])
    stripped = report_logic.strip_indentation(html)
    assert len(stripped) < len(html)
    assert re.sub(r"\s+", " ", stripped) == re.sub(r"\s+", " ", html)
    assert not re.search(r"\n[ \t]", stripped) and "\n\n" not in stripped
    assert not re.search(r"<(pre|textarea)\b", html)


def test_a_phenotype_section_says_how_many_of_its_positions_were_read() -> None:
    """RM14 item 6: a phenotype module's row in *What each section read* said "not counted", so a module
    whose positions were mostly missing read like one that found nothing. It counts the positions its
    results combine (`members`), read from the file against all."""
    evidences = ["called", "called", "restored_hom_ref", "no_call"]
    pheno = {"module_name": "apoe", "display_name": "APOE", "genes": [{"gene": "APOE", "status": "called", "phenotype": "e3/e3", "sites": []}],
             "members": [{"gene": "APOE", "evidence": e} for e in evidences]}
    empty = {**pheno, "module_name": "abo", "display_name": "ABO", "members": []}
    panels = {p["display_name"]: p for p in report_logic.build_opening_summary(None, [], [], [pheno, empty], {}, {})["panels"]}
    assert (panels["APOE"]["sites"], panels["APOE"]["sites_read"]) == (len(evidences), evidences.count("called"))
    assert (panels["ABO"]["sites"], panels["ABO"]["sites_read"]) == (None, None)


def test_an_empty_clinvar_panel_says_what_it_looked_for_and_what_it_cannot_see(monkeypatch) -> None:
    """RM14 item 6: an empty ClinVar section said "No annotated variants were found", which reads as an
    all-clear. The module's own lead table says how many positions it lists as (likely) pathogenic,
    through the effective clin_sig (column first, else the booleans), counted once per position."""
    lead = pl.DataFrame({
        "chrom": ["1", "1", "2", "3", "4", "5"],
        "start": [10, 10, 20, 30, 40, 50],
        "clin_sig": ["pathogenic", "pathogenic", "likely_pathogenic", None, "benign", None],
        "pathogenic": [True, True, False, True, False, None],
    })
    tables = {"panel": lead, "trait": lead.drop("clin_sig", "pathogenic")}
    monkeypatch.setattr(report_logic, "scan_module_table", lambda name, table, module_info=None: tables[name].lazy())
    info = object()
    assert report_logic.clinvar_panel_positions("panel", info) == 3   # 1:10 once, 2:20, 3:30 by boolean
    assert report_logic.clinvar_panel_positions("trait", info) == 0
    assert report_logic.clinvar_panel_positions("panel", None) is None

    empty = {**_module_data([]), "module_name": "cancer"}
    empty["summary"]["clinvar_panel_positions"] = 3
    html = _render(other_modules=[empty])
    assert "Your file shows none of the variants this panel lists as disease-causing" in html
    assert "Positions on this panel: 3." in html and "not a clean bill of health" in html
    assert "No annotated variants were found for this module." not in html
    # "That is reassuring" said more than a variant-only file proves (model reviewer, 2026-12-18).
    assert "reassuring" not in html
    assert "clear result at" not in html  # no coverage counted: no calls sentence, never a zero
    # A comparison speaks of each person's file, never "your file" (astra's review of the cohort report, 2026-12-22).
    for labels, opening in ((["Anton", "Livia"], "Neither file (Anton and Livia) shows any of the variants"),
                            (["Anton", "Livia", "Dad"], "None of the 3 files (Anton and Livia and Dad) shows any of the variants")):
        compared = " ".join(_render(other_modules=[empty], comparison_labels=labels, sample_name=" and ".join(labels)).split())
        assert opening in compared
        # The panel's own sentences (How to read this report, written for one reader, is not this test's).
        for yours in ("Your file shows none", "lists only where your DNA", "run in your family"):
            assert yours not in compared, yours
        assert "not a clean bill of health for anyone here" in compared and "<strong>Samples</strong>" in compared
    # Each person's clear-result count, read from coverage keyed by person; one without coverage says nothing.
    coverage = {"cancer@Anton": {"called": 2, "sites": 3}}
    compared = " ".join(_render(other_modules=[empty], comparison_labels=["Anton", "Livia"], coverage_notes=coverage,
                                sample_name="Anton and Livia").split())
    assert "Anton&#39;s file gives a clear result at 2 of the panel&#39;s 3 positions" in compared.replace("'", "&#39;")
    assert "Livia's file gives" not in compared and "Your file gives" not in compared
    assert "<strong>Sample</strong>" in _render(other_modules=[empty], sample_name="Anton")
    coverage ={"sites": 57_643, "read": 2, "other_genotype": 31, "called": 31}
    notes = report_logic.module_coverage_notes([{"name": "cancer", "coverage": coverage}])
    counted = _render(other_modules=[empty], coverage_notes=notes)
    assert "gives a clear result at 31 of the panel&#39;s 57,643" in counted or \
        "gives a clear result at 31 of the panel's 57,643" in counted
    assert f"At the other {57_643 - 31:,} it has no" in counted
    trait = {**_module_data([]), "module_name": "bigfive"}
    assert "No annotated variants were found for this module." in _render(other_modules=[trait])
    directional = {**_module_data([]), "module_name": "coronary"}
    directional["summary"]["directional"] = True
    assert [m["module_name"] for m in report_logic.medical_sections_first([trait, directional, empty])] == [
        "cancer", "coronary", "bigfive"]


# --- RM14: weightless modules and calls a module does not cover ------------------------------------

def _uncovered_module(tmp_path: Path) -> tuple[Path, ModuleInfo]:
    """A run's rows: one authored match, one inferred match, and one call at a module position whose
    genotype the module has no entry for (the position join keeps it, with no module columns)."""
    sample = tmp_path / "m_weights.parquet"
    pl.DataFrame({
        "chrom": ["1", "1", "1"], "start": [100, 150, 200], "rsid": ["rs1", "rs3", None],
        "genotype": ["A/G", "C/C", "G/T"], "module": ["m", "m", None], "conclusion": ["c1", "c3", None],
        "weight": [None, None, None], "state": ["risk", "neutral", None], "direction": ["risk", "neutral", None],
        "genotype_evidence": ["called", "restored_hom_ref", "called"],
    }, schema_overrides={"start": pl.UInt32, "weight": pl.Float64}).write_parquet(sample)
    lead = tmp_path / "weights.parquet"
    pl.DataFrame({
        "chrom": ["chr1", "chr1", "chr1", "chr1"], "start": [100, 150, 200, 200],
        "rsid": ["rs1", "rs3", "rs2", "rs2"],
        "genotype": [["A", "G"], ["C", "C"], ["C", "C"], ["C", "G"]],
    }, schema_overrides={"start": pl.UInt32}).write_parquet(lead)
    annotations = tmp_path / "annotations.parquet"
    pl.DataFrame({"rsid": ["rs1", "rs2", "rs3"], "gene": ["G1", "G2", "G3"]}).write_parquet(annotations)
    info = ModuleInfo(name="m", repo_id="local", path=str(tmp_path), lead_url=str(lead),
                      annotations_url=str(annotations))
    return sample, info


def test_a_called_genotype_the_module_does_not_cover_is_listed_not_dropped(tmp_path: Path) -> None:
    """just-dna-curation's review of Big Five 3.0.1 and sleep_rhythm_quirks 1.0.2: such a call was in
    the run's rows and missing from the HTML, so the counts fell short with nothing said (RM14)."""
    sample, info = _uncovered_module(tmp_path)
    data = report_logic.build_module_report_data(sample, "m", info)
    rows = pl.read_parquet(sample)
    matched = rows.filter(pl.col("module").is_not_null()).height
    # Every row of the run is accounted for: in the table, or in the list of uncovered calls.
    assert len(data["variants"]) == matched
    assert len(data["variants"]) + len(data["uncovered"]) == rows.height
    (u,) = data["uncovered"]
    # Its contig is folded to the run's spelling; the lead table's own genotypes there are named.
    assert u == {"chrom": "1", "start": 200, "rsids": ["rs2"], "gene": "G2", "genotype": "G/T",
                 "module_genotypes": ["C/C", "C/G"]}
    html = _render(other_modules=[{**_module_data(data["variants"]), "uncovered": data["uncovered"]}])
    assert "called, not covered by this module" in html
    assert "1 genotype called in your file that this module does not cover" in html
    # Never matched to a nearby authored genotype: the call is shown as written.
    assert "<code>G/T</code>" in html


@pytest.mark.parametrize("gt, alleles, listed", [
    ("./.", [], False), ("./1", ["G"], False), ("1/2", ["G", "T"], True), ("2", ["T"], True)])
def test_an_incomplete_genotype_is_not_listed_as_a_call(gt: str, alleles: list[str], listed: bool) -> None:
    """A half-empty `./1` holds one letter and was listed as called, not covered; an empty one as a blank."""
    rows = pl.DataFrame({"chrom": ["1"], "start": [200], "ref": ["C"], "GT": [gt], "genotype": [alleles],
                         "module": [None], "genotype_evidence": ["called"]},
                        schema_overrides={"start": pl.UInt32, "module": pl.String, "genotype": pl.List(pl.String)})
    assert bool(report_logic.uncovered_calls(rows, "m", None)) is listed


def test_no_uncovered_list_without_coordinates(tmp_path: Path) -> None:
    sample = tmp_path / "m_weights.parquet"
    pl.DataFrame({"rsid": ["rs1"], "genotype": ["A/G"], "module": [None], "genotype_evidence": ["called"]},
                 schema_overrides={"module": pl.String}).write_parquet(sample)
    assert report_logic.uncovered_calls(pl.read_parquet(sample), "m", None) == []


@pytest.mark.parametrize(("size", "measure", "expected"), [
    (2.0, "OR", math.log(2.0)), (0.5, "OR", math.log(2.0)), (-0.3, "beta", 0.3), (None, "OR", 0.0),
    (0.0, "OR", 0.0), (float("nan"), "beta", 0.0),
])
def test_effect_magnitude_puts_ratios_on_a_log_scale(size: float | None, measure: str, expected: float) -> None:
    assert report_logic._effect_magnitude({"effect_size": size, "effect_measure": measure}) == pytest.approx(expected)


def test_a_weightless_module_orders_by_tier_then_direction_then_effect(tmp_path: Path) -> None:
    """Coronary 2.3.6 (every weight empty): within a tier the order fell to rsID, so a moderate PCSK9
    row stood 70th of 164 behind neutral ones (just-dna-curation's review, RM14)."""
    path = tmp_path / "m_weights.parquet"
    rows = {  # rsid: (tier, direction, effect size as OR); named so rsID order is the wrong one
        "rs1": ("tier:A", "neutral", 3.0),
        "rs2": ("tier:A", "risk", 1.1),
        "rs3": ("tier:A", "protective", 0.5),
        "rs4": ("tier:B", "risk", 4.0),
    }
    pl.DataFrame({
        "rsid": list(rows), "genotype": ["A/G"] * len(rows), "module": ["m"] * len(rows),
        "conclusion": ["c"] * len(rows), "weight": [None] * len(rows),
        "state": [d for _, d, _ in rows.values()], "direction": [d for _, d, _ in rows.values()],
        "flags": [[t] for t, _, _ in rows.values()], "effect_size": [e for _, _, e in rows.values()],
        # The allele each study measured: without one the effect cell says the study's version cannot be matched
        # to the reader's, and such a row is no longer marked higher or lower risk (2026-12-23).
        "effect_measure": ["OR"] * len(rows), "effect_allele": ["G"] * len(rows),
    }, schema_overrides={"weight": pl.Float64}).write_parquet(path)
    info = ModuleInfo(name="m", repo_id="local", path=str(tmp_path), lead_url=str(path))
    order = [v["rsid"] for v in report_logic.build_module_report_data(path, "m", info)["variants"]]
    # Higher-risk rows first (issue 46), then lower-risk, then the rest; within each, tier, then the larger effect.
    assert order == ["rs2", "rs4", "rs3", "rs1"]


def test_a_directional_weightless_module_counts_without_a_verdict() -> None:
    variants = [_trait_row("rs1", 0.0, "risk")]
    data = _module_data(variants)
    data["summary"] = {**data["summary"], "directional": True, "weighted": False}
    html = _render(other_modules=[data])
    assert "Higher-risk version, of" not in html and "Positive, of" not in html
    assert "The rows are not added up" in html and "The counts above" not in html
    weighted = {**data, "summary": {**data["summary"], "weighted": True}}
    assert "Positive, of" in _render(other_modules=[weighted])


@pytest.mark.parametrize(("traits", "indexed"), [(3, True), (2, False)])
def test_a_module_of_several_traits_opens_on_an_index(traits: int, indexed: bool) -> None:
    """sleep_rhythm_quirks' reviewer: seven traits read better from a short index than a risk summary (RM14)."""
    groups = [{"title": f"Trait {i}", "variants": [_trait_row(f"rs{i}", 0.0, "neutral")]} for i in range(traits)]
    data = {**_module_data([g["variants"][0] for g in groups]), "groups": groups}
    html = _render(other_modules=[data])
    assert ("Traits in this module:" in html) is indexed
    if indexed:
        # each index link reaches its own heading, named after the trait and never numbered by position: one shared
        # link landed on different traits in two people's reports (the module seat's click-through, 2026-12-23)
        assert all(f'href="#module-synthetic-trait-{i}"' in html and f'id="module-synthetic-trait-{i}"' in html
                   for i in range(traits))
        swapped = {**data, "groups": groups[::-1]}
        assert all(f'id="module-synthetic-trait-{i}">Trait {i} ' in _render(other_modules=[swapped]) for i in range(traits))


@pytest.mark.parametrize(("tiers", "said", "unsaid"), [
    # The scale is named, and so are the grades this module uses: "S strongest" over a module with no S read as if
    # it had some (the module seat's substitute reviewer, sleep 1.0.9, 2026-12-24).
    (["tier:S", "tier:B"], "from S, the strongest, down to D, the weakest: reported once and not confirmed, or tested again and not found. This module uses B, S", "S strongest, then A to D"),
    (["tier:B", "tier:C"], "This module uses B, C", "S strongest"),
    (["tier:G", "tier:E", "tier:N"], "This module uses E, G, N", "S strongest, then A to D"),
    (["tier:S", "tier:G"], "This module uses G, S", "S strongest, then A to D"),
    ([], None, "evidence grade"),
], ids=["s-to-d", "no-s", "own-letters", "mixed", "no-tier"])
def test_the_tier_legend_names_the_grades_the_module_uses(tiers, said, unsaid) -> None:
    """Statin 0.3.0 (the module seat, 2026-12-23): the legend explained S and A to D over tiers G, E and N."""
    variants = [_build_variant({**_trait_row(f"rs{i}", 0.0, "risk"), "flags": [t]}, {}) for i, t in enumerate(tiers)] or [
        _build_variant(_trait_row("rs9", 0.0, "risk"), {})]
    html = " ".join(_render(other_modules=[_module_data(variants)]).split())
    assert unsaid not in html and (said is None or said in html)


_DOG = {"label": "dog", "common_name": "dog", "scientific_name": "Canis lupus familiaris"}


def test_an_animal_module_s_key_is_its_own_ladder_with_the_untested_positions_letters() -> None:
    """Six cats (the reviewer, 2026-12-28): F11 stood untested at F under a key of A and S that called S the strongest."""
    row = _build_variant({**_trait_row("rs1", 0.0, "risk"), "flags": ["tier:A"]}, {})
    mod = {**_module_data([row]), "unread": [{"tier": "F", "gene": "F11", "rsid": "", "chrom": "B1", "start": 1,
                                             "trait_label": "Bleeding", "why": []}], "unread_count": 1}
    key = " ".join(_render(other_modules=[mod], other_species=_DOG).split("<main", 1)[1].split()).split('<ul class="tier-key">')[1].split("</ul>")[0]
    assert re.findall(r"<strong>(\w):</strong>", key) == ["F", "A"]                     # strongest first, only those used
    assert "from S, the strongest" not in _render(other_modules=[mod], other_species=_DOG)
    assert '<ul class="tier-key">' not in _render(other_modules=[mod])                  # a person's module keeps its scale
    assert [t for t in sorted("DBASF", key=lambda t: report_logic._tier_rank(t, True))] == ["F", "S", "A", "B", "D"]
    assert [t for t in sorted("DBASF", key=report_logic._tier_rank)] == ["S", "A", "B", "D", "F"]


@pytest.mark.parametrize(("cells", "explained"), [(["not applicable"] * 2, False), (["not applicable", "50 %"], True)])
def test_the_heritability_bars_are_explained_only_where_a_section_has_them(cells, explained) -> None:
    mod = _module_data([_build_variant(_trait_row("rs1", 0.0, "risk"), {})])
    mod["groups"] = [{"title": f"Trait {i}", "description": [], "variants": mod["variants"],
                      "heritability": {"found": True, "genes": cell, "spots": cell, "meaning": "m"}} for i, cell in enumerate(cells)]
    assert ("What heritability means" in _render(other_modules=[mod])) is explained


@pytest.mark.parametrize(("title", "slug"), [
    ("Fractures (any site)", "fractures-any-site"), ("  Übergewicht & BMI ", "bergewicht-bmi"), ("LDL-C", "ldl-c"),
    ("", "other"), (None, "other"), ("···", "other"),
])
def test_a_heading_s_anchor_is_made_of_its_words(title, slug) -> None:
    assert report_logic.anchor_slug(title) == slug


@pytest.mark.parametrize(("design", "shown"), [
    ("gwas", "genome-wide scan (GWAS)"), ("gwas_meta_analysis", "genome-wide scan (GWAS) meta-analysis (several studies pooled)"),
    ("meta-analysis of gwas", "meta-analysis (several studies pooled) of genome-wide scan (GWAS)"), ("GWAS", "genome-wide scan (GWAS)"), ("Mr Smith's cohort", "Mr Smith's cohort"), ("case-control", "case-control"), ("", ""), (None, ""),
    ("gwast", "gwast"), ("rct", "RCT"),
])
def test_a_study_design_code_is_written_as_the_acronym_it_is(design, shown) -> None:
    """The module seat's click-through, 2026-12-23: "gwas" in lower case under Study design on every study row."""
    assert report_logic.study_design_words(design) == shown


def test_the_expanded_row_opens_pubmed_in_a_new_tab_and_words_an_unassessed_agreement() -> None:
    """The module seat's click-through, 2026-12-23: a PubMed link in the same tab lost every open row; a bare
    "unknown" stood as the Evidence cell's third line on 79 rows; "sends nothing anywhere" beside a script request."""
    studies = [{"pmid": str(n), "population": "European", "study_design": "gwas", "statistical_test": "",
                "confidence": None, "confidence_unit": None, "conclusion": ""} for n in (111, 222)]
    v = _build_variant(_trait_row("rs1", 0.0, "risk"), {"rs1": studies})
    html = " ".join(_render(other_modules=[_module_data([v])]).split())
    links = re.findall(r'<a href="https://pubmed\.ncbi\.nlm\.nih\.gov/\d+/"[^>]*>', html)
    assert links and all('target="_blank"' in a and 'rel="noopener"' in a for a in links)
    assert "<td>genome-wide scan (GWAS)</td>" in html and "<td>gwas</td>" not in html
    assert 'class="agreement-label">unknown<' not in html
    assert html.count("agreement between papers not assessed</small>") == 1
    assert "sends nothing anywhere" not in html and "sends none of your DNA or results anywhere." in html
    assert "visit-counting script" not in html
    # A file a person keeps loads no statistics script; the server that shows a report adds it, and says so.
    page = _render(other_modules=[_module_data([v])])
    assert "data-website-id" not in page and "stats/script.js" not in page
    served = inject_umami_tracker(page)
    assert served.count("data-website-id=") == 1
    assert " ".join(served.split()).count("request one small visit-counting script") == 1
    assert inject_umami_tracker(served) == served
    # "More details" is the combined results' control; a variant row opens with "+"
    assert "<strong>More details</strong>" not in html


# --- RM16: polygenic scores in tables of their own -------------------------------------------------

def _prs_row(pgs_id: str, trait: str, status: str | None, means: str | None = None, **extra: object) -> dict:
    return {"pgs_id": pgs_id, "trait": trait, "percentile": "73.4", "reference_panel_ancestry": "EUR",
            "variants_matched": 900, "variants_total": 1000, "curation_status": status,
            "higher_percentile_means": means, **extra}


def test_prs_results_are_read_from_the_checkpoint_beside_the_sample(tmp_path: Path) -> None:
    from just_dna_pipelines.prs_files import PRS_CHECKPOINT_FILENAME
    assert report_logic.load_prs_results(tmp_path) == []  # none computed
    rows = [_prs_row("PGS000001", "Height", "resolved", "taller")]
    (tmp_path / PRS_CHECKPOINT_FILENAME).write_text(json.dumps(rows))
    assert report_logic.load_prs_results(tmp_path) == rows
    (tmp_path / PRS_CHECKPOINT_FILENAME).write_text(json.dumps({"rows": rows}))
    assert report_logic.load_prs_results(tmp_path) == []  # not a list of rows: absent, never half-read


def test_prs_scores_group_by_trait_and_show_only_curated_directions() -> None:
    rows = [
        _prs_row("PGS000002", "Type 2 diabetes", "in_review", "higher risk"),
        _prs_row("PGS000003", "height", "resolved", "taller"),
        _prs_row("PGS000001", "Type 2 diabetes", "resolved", "higher risk"),
        _prs_row("PGS000004", "Coffee intake", None, None, percentile_reliable=False,
                 percentile_caveat="few variants found"),
        {"trait": "No id"},  # a row without a score id is not a score
    ]
    traits = report_logic.build_prs_section(rows)
    assert [t["trait"] for t in traits] == ["Coffee intake", "height", "Type 2 diabetes"]
    diabetes = {s["pgs_id"]: s for s in traits[2]["scores"]}
    assert list(diabetes) == ["PGS000001", "PGS000002"]
    # A direction reaches the reader only from a resolved curation; in review it is said so.
    assert diabetes["PGS000001"]["curated"] and diabetes["PGS000001"]["higher_means"] == "higher risk"
    assert not diabetes["PGS000002"]["curated"] and "curated" in diabetes["PGS000002"]["higher_means"]
    assert diabetes["PGS000001"]["matched"] == "900 of 1,000"
    html = _render(prs_traits=traits)
    section = html[html.index('id="polygenic-scores"'):html.index('id="about"')]
    assert 'href="https://www.pgscatalog.org/score/PGS000001/"' in section
    assert "few variants found" in section
    assert section.count('<table class="ui prs-scores">') == len(traits)
    # Beside a module section it is a section of its own, with a tab of its own; the list of contents is gone
    # (Livia, 2026-12-24: the tabs name every section).
    beside = _render(prs_traits=traits, other_modules=[_module_data([_trait_row("rs1", 0.0, "neutral")])])
    assert 'id="polygenic-scores" data-tab-label="Polygenic scores"' in beside and "Report contents" not in beside
    # How to read this report is the first thing on a tabbed report, folded, and holds the badge glossary
    assert beside.index('id="about"') < beside.index('id="polygenic-scores"')
    assert '<details class="about-fold">' in beside and "<dt>frameshift</dt>" in beside
    assert '<details class="about-fold">' not in html and html.count('id="about"') == beside.count('id="about"') == 1
    # The opening summary names the section with its score count (RM16).
    summary = {"findings": [], "panels": []}
    opened = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", _render(prs_traits=traits, opening_summary=summary,
        other_modules=[_module_data([_trait_row("rs1", 0.0, "neutral")])])))
    assert "Polygenic scores 4 scores for 3 traits" in opened


def test_no_prs_section_without_scores() -> None:
    html = _render(prs_traits=[])
    assert 'id="polygenic-scores"' not in html and 'href="#polygenic-scores"' not in html


def test_a_local_copy_of_a_published_module_names_its_registry_identity(tmp_path: Path) -> None:
    """just-dna-curation's reviewer: a polygon download read "a module that is not published"."""
    published = ModuleInfo(name="sleep", repo_id="local", path=str(tmp_path),
                           manifest_published_at="2026-12-13T06:50:20Z", manifest_namespace="test-ns")
    text = report_logic._shareable_source(str(tmp_path), published, "1.0.3")
    assert text == "This computer: a copy of test-ns/sleep 1.0.3, published to a module registry on 2026-12-13"
    assert str(tmp_path) not in text
    bare = ModuleInfo(name="sleep", repo_id="local", path=str(tmp_path))
    # No registry identity: a local installation, with nothing said about publication.
    assert report_logic._shareable_source(str(tmp_path), bare) == report_logic.LOCAL_MODULE_SOURCE
    assert "publish" not in report_logic.LOCAL_MODULE_SOURCE
    # A remote source is shown as it is, whatever the manifest says.
    assert report_logic._shareable_source("hf://datasets/o/r", published, "1.0.3") == "hf://datasets/o/r"


# --- Effect bars, evidence summary and the technical fold (the maintainer, 2026-12-14) ------------

import html as html_lib

from just_dna_pipelines.annotation.report_logic import _build_variant, _evidence_summary, apply_effect_bars


def _effect_row(rsid: str, genotype: list[str], size: float | None, measure: str | None, *, allele: str = "T",
                direction: str = "risk", trait: str = "MONDO_1", unit: str | None = "per copy of the effect allele",
                flags: list[str] | None = None) -> dict:
    return {"rsid": rsid, "gene": "G", "genotype": genotype, "module": "m", "weight": 0.0, "state": "significant",
            "direction": direction, "effect_size": size, "effect_measure": measure, "effect_allele": allele,
            "trait_efo_id": trait, "effect_unit": unit, "flags": flags or ["tier:B"]}


def test_a_bar_is_scaled_to_its_own_table_not_to_another_of_the_same_trait() -> None:
    """The model reviewer on thrombophilia: a carrier's bar was scaled to the largest effect of another table, though
    the page calls a full bar the largest of "this table"."""
    rows = [_build_variant({**_effect_row(rsid, ["T", "T"], size, "OR"), "category": table}, {})
            for rsid, size, table in [("rs1", 1.2, "Common"), ("rs2", 1.1, "Common"), ("rs3", 14.0, "Rare")]]
    apply_effect_bars(rows)
    offsets = [r["effect_bar"]["offset"] for r in rows]
    assert offsets[0] == offsets[2] == 1.0
    assert offsets[1] == pytest.approx(math.log(1.1) / math.log(1.2), abs=1e-3)


@pytest.mark.parametrize("unit, shown", [
    ("hours of sleep duration, per copy of G", "+0.013 hours of sleep duration"),
    ("per copy of the effect allele", "+0.013; the module gives no unit"),
])
def test_a_person_with_no_copy_reads_the_letter_and_the_beta_s_unit(unit: str, shown: str) -> None:
    """The module seat's sleep review, 2026-12-24: a card read "(+0.013 per copy in the study)" without its unit, and
    named the "effect allele", a term no reader was told."""
    rows = [_build_variant(_effect_row("rs1", ["C", "C"], 0.013, "beta", allele="G", unit=unit), {}),
            _build_variant(_effect_row("rs2", ["G", "G"], 0.02, "beta", allele="G", unit=unit), {})]
    apply_effect_bars(rows)
    text = rows[0]["effect_bar"]["text"]
    assert text == f"0 copies of G, the version studied (each copy: {shown})"
    assert "effect allele" not in text


def test_an_odds_ratio_bar_is_copies_times_log_or_scaled_to_the_largest_two_copy_effect() -> None:
    rows = [_build_variant(_effect_row("rs1", ["T", "T"], 2.0, "OR"), {}),
            _build_variant(_effect_row("rs2", ["C", "T"], 1.1, "OR"), {}),
            _build_variant(_effect_row("rs3", ["C", "C"], 1.5, "OR", direction="neutral"), {}),
            _build_variant(_effect_row("rs4", ["T", "T"], 0.5, "OR", direction="protective"), {})]
    assert apply_effect_bars(rows) is True
    span = 2 * max(abs(math.log(x)) for x in (2.0, 1.1, 1.5, 0.5))
    for v, copies, size in zip(rows, (2, 1, 0, 2), (2.0, 1.1, 1.5, 0.5)):
        assert v["effect_bar"]["offset"] == pytest.approx(copies * math.log(size) / span, abs=1e-4)
        assert 0 <= v["effect_bar"]["left"] and v["effect_bar"]["left"] + v["effect_bar"]["width"] <= 100 + 1e-9
    assert rows[0]["effect_bar"]["tone"] == "risk" and rows[3]["effect_bar"]["tone"] == "protective"
    assert rows[2]["effect_bar"]["width"] == 0 and rows[2]["effect_bar"]["tone"] == "neutral"
    assert rows[3]["effect_bar"]["offset"] < 0 < rows[0]["effect_bar"]["offset"]
    assert "4× the odds, 2 copies (2× the odds each)" in rows[0]["effect_bar"]["text"] and "OR" not in rows[0]["effect_bar"]["text"]
    assert rows[2]["effect_bar"]["text"].startswith("0 copies of ")
    assert "effect allele" not in rows[2]["effect_bar"]["text"]
    assert "no change" not in rows[2]["effect_bar"]["text"]


def test_betas_share_a_scale_only_within_one_trait_and_unit() -> None:
    rows = [_build_variant(_effect_row("rs1", ["T", "T"], 0.1, "beta", trait="EFO_1", unit="score per copy"), {}),
            _build_variant(_effect_row("rs2", ["T", "T"], 5.0, "beta", trait="EFO_1", unit="cm per copy"), {}),
            _build_variant(_effect_row("rs3", ["C", "T"], -0.05, "beta", trait="EFO_1", unit="score per copy"), {})]
    apply_effect_bars(rows)
    # Each unit's largest two-copy effect reaches the edge: centimetres never shrink the score rows.
    assert rows[0]["effect_bar"]["offset"] == pytest.approx(1.0)
    assert rows[1]["effect_bar"]["offset"] == pytest.approx(1.0)
    assert rows[2]["effect_bar"]["offset"] == pytest.approx(-0.25)
    assert rows[0]["effect_bar"]["unit"] == "score per copy"


@pytest.mark.parametrize(("size", "measure", "allele", "flags"), [
    (None, "OR", "T", None),                    # no measured size
    (1.3, "NR", "T", None),                     # a measure the format says is not reported
    (1.3, "OR", "", None),                      # no effect allele to count
    (1.3, "OR", "T", ["strand_unconfirmed"]),   # orientation not confirmed
    (-1.0, "OR", "T", None),                    # an impossible ratio
], ids=["no-size", "NR", "no-allele", "strand", "negative-ratio"])
def test_a_row_without_a_usable_effect_has_no_bar(size, measure, allele, flags) -> None:
    v = _build_variant(_effect_row("rs1", ["C", "T"], size, measure, allele=allele, flags=flags), {})
    assert apply_effect_bars([v]) is False
    assert v["effect_bar"] is None
    html = _render(other_modules=[_module_data([v])])
    assert 'class="effect-bar-key"' not in html and 'class="effect-bar-fill' not in html


def test_a_trait_module_bar_is_neutral_and_the_key_says_so() -> None:
    # a trait that is no disease (an EFO measurement): neither end is the bad one, whatever the number's sign
    rows = [_build_variant(_effect_row(f"rs{i}", ["T", "T"], 0.2, "beta", direction="neutral", trait="EFO_0004340"), {})
            for i in range(2)]
    data = _module_data(rows)   # applies the module's directionality first
    apply_effect_bars(rows)
    assert {v["effect_bar"]["tone"] for v in rows} == {"neutral"}
    html = _render(other_modules=[data])
    assert "Every bar here is grey:" in html and "effect-bar-fill tone-risk" not in html


def test_the_bar_is_the_first_column_and_the_database_fields_are_folded() -> None:
    v = _build_variant({**_effect_row("rs1", ["C", "T"], 1.2, "OR"), "ref": "C", "alts": ["T"],
                        "conclusion": "One T: slightly higher risk.", "method": "GWAS", "priority": "0.3"}, {})
    apply_effect_bars([v])
    html = _render(other_modules=[_module_data([v])])
    header = re.search(r'<table class="ui variants">\s*<thead>(.*?)</thead>', html, re.S).group(1)
    names = [re.sub(r"<[^>]+>", "", n) for n in re.findall(r"<th[^>]*>(.*?)</th>", header)]
    assert names[:2] == ["Details", "Gene"] and names.index("Effect") > names.index("Your genotype")
    assert "Ref allele" not in names and "Known alt alleles" not in names
    detail = html.split('class="variant-detail"')[1].split("</td></tr>\n    </tbody>")[0]
    assert detail.index("One T: slightly higher risk.") < detail.index("Technical details")
    fold = html_lib.unescape(detail.split('<details class="technical-fold">')[1])
    for label in ("Ref allele", "Known alt alleles", "Method", "Priority, on the module's own scale",
                  "Effect measure", "Trait ontology term (EFO or MONDO)"):
        assert f">{label}</th>" in fold
    # Whom the measure compares and whose the method is (the module seat's sleep review, 2026-12-24).
    assert "each copy compared with one copy fewer of the T version" in fold or "compared with people" in fold
    assert "GWAS (how the source study found this position" in fold
    assert html.count('class="effect-bar-key"') == 1
    assert int(re.search(r'<tr class="variant-detail"[^>]*><td colspan="(\d+)"', html).group(1)) == header.count("<th")


def test_the_evidence_cell_counts_papers_and_analyses_and_never_guesses_a_population() -> None:
    studies = [{"pmid": "1", "ancestry": ["EUR"]}, {"pmid": "1", "ancestry": ["EAS"]}, {"pmid": "2", "ancestry": []},
               {"pmid": "", "ancestry": []}]
    summary = _evidence_summary(studies)
    assert (summary["papers"], summary["analyses"], summary["agreement"]) == (2, 4, "unknown")
    assert summary["population"] == "East Asian, European; 2 studies uncoded"
    assert summary["population_coverage"] == "partial" and summary["ancestry_codes"] == ["EAS", "EUR"]
    assert _evidence_summary([{"pmid": "7", "ancestry": ["EUR"]}, {"pmid": "7", "ancestry": ["EUR"]}])["agreement"] \
        == "single source"
    assert _evidence_summary([{"pmid": "9", "ancestry": [], "population": ""}])["population"] \
        == "Population not specified"
    assert _evidence_summary([]) is None
    v = _build_variant(_effect_row("rs1", ["C", "T"], 1.2, "OR"), {"rs1": [
        {"pmid": "1", "population": "", "conclusion": "", "study_design": "", "ancestry": ["EUR"]},
        {"pmid": "1", "population": "", "conclusion": "", "study_design": "", "ancestry": []}]})
    html = _render(other_modules=[_module_data([v])])
    cell = re.search(r'<td class="evidence-cell" data-label="Evidence">(.*?)</td>', html, re.S).group(1)
    assert "1 paper, 2 analyses" in cell and "European" in cell


def test_the_inferred_count_is_explained_in_one_plain_sentence() -> None:
    v = _build_variant(_effect_row("rs1", ["C", "C"], 1.2, "OR"), {})
    data = _module_data([v])
    data["summary"]["total_restored"] = 1
    html = _render(other_modules=[data])
    assert "Inferred, not read" in html
    assert "Inferred means your file has no entry at that position" in html


def test_a_directional_bar_shades_from_grey_and_keeps_the_result_text() -> None:
    rows = [_build_variant({**_effect_row("rs1", ["T", "T"], 3.0, "OR"), "phenotype": "Moderately higher risk"}, {}),
            _build_variant({**_effect_row("rs2", ["C", "T"], 3.0, "OR"), "phenotype": "Slightly higher risk"}, {}),
            _build_variant({**_effect_row("rs3", ["T", "T"], 0.2, "beta", direction="neutral", trait="EFO_9"),
                            "phenotype": "A bit more of the trait"}, {})]
    apply_effect_bars(rows)
    full, half, trait = (v["effect_bar"]["colour"] for v in rows)
    red = lambda c: int(c[1:3], 16)  # noqa: E731
    assert red(full) > red(half) and full == "#dc2626"
    assert trait == "#9ca3af"
    html = _render(other_modules=[_module_data(rows)])
    summaries = re.findall(r'<tr class="variant-summary.*?</tr>', html, re.S)
    assert "Moderately higher risk" in summaries[0] and "shown by the bar" not in html


def test_no_dosage_bar_without_a_per_copy_model() -> None:
    """The model reviewer, 2026-12-14: rs5742904's carrier OR 7.0 drawn as a per-copy bar. (An inferred genotype
    had no bar either until Anton asked for one, 2026-12-24: `test_an_inferred_genotype_gets_a_bar_...`.)"""
    unit = None
    v = _build_variant(_effect_row("rs5742904", ["C", "T"], 7.0, "OR", unit=unit), {})
    assert apply_effect_bars([v]) is False
    assert v["effect_bar"] is None and v["effect_reported"] == "study figure: 7× the odds"
    html = _render(other_modules=[_module_data([v])])
    # the row without its "how it was measured" cell, which names the study's model in its own words
    row_text = re.sub(r"<[^>]+>", " ", html.split('class="variant-summary')[1].split("</tr>")[0].split('<td class="measure-cell"')[0])
    per = "per" if unit == "per copy of the effect allele" else "for allele"  # "per T" only with a per-copy model
    assert f"Study: 7× the odds {per} T" in html and "per copy" not in row_text  # the study's value; the tooltip names the reason
    assert "OR 7" not in row_text and "as reported" not in html  # issue 47: no acronym, no "as reported"
    assert "How to read the effect bars" not in html and "no change" not in html
    # A table with study figures and no bar still has a key for its Effect column (the lead, 2026-12-24).
    key = re.sub(r"\s+", " ", html.split("How to read the effect column</summary>")[1].split("</details>")[0])
    assert "<li><strong>A grey dot</strong> places that figure" in key and "is not multiplied by your copies" in key


def test_a_poor_per_copy_model_flag_shows_the_study_value_with_its_caveat_and_no_bar() -> None:
    """The model reviewer, 2026-12-15: Skin 0.3.2 states per-copy units at MC1R red-hair sites whose additive model
    fits poorly; rs1805006's OR 2.97 must not become 8.82 for two copies. A row without the flag keeps its bar."""
    flagged = _build_variant(_effect_row("rs1805006", ["T", "T"], 2.97, "OR", unit="per copy of the effect allele",
                                         flags=["dosage_model_poor"]), {})
    plain = _build_variant(_effect_row("rs1805007", ["C", "T"], 2.0, "OR", unit="per copy of the effect allele"), {})
    assert apply_effect_bars([flagged, plain]) is True
    assert flagged["effect_bar"] is None and plain["effect_bar"] is not None
    assert flagged["effect_reported"] == "study figure: 2.97× the odds (per-copy model fits poorly)"
    assert "dosage_model_poor" in flagged["effect_missing"]
    # The manifest's reason tells it apart from strand uncertainty (the reviewer, 2026-12-15).
    strand = _build_variant(_effect_row("rs9", ["T", "T"], 2.97, "OR", flags=["strand_unconfirmed"]), {})
    apply_effect_bars([strand])
    assert strand["effect_reported"] == "study figure: 2.97× the odds" and "strand_unconfirmed" in strand["effect_missing"]
    assert strand["effect_missing"] != flagged["effect_missing"]
    html = _render(other_modules=[_module_data([flagged, plain])])
    assert "Study: <strong>2.97×</strong> the odds per T" in html  # a per-copy model is stated, only a poor fit and "per-copy model fits poorly" in html and "OR 8.8" not in html


@pytest.mark.parametrize(("size", "shown"), [(1.04702, "1.05"), (2.97, "2.97"), (1.00041, "1.0004"),
                                             (0.99962, "0.9996"), (12.345, "12.3"), (1234.5, "1234")])
def test_a_headline_shows_at_most_three_significant_digits_and_technical_details_keep_the_study_s(size: float,
                                                                                            shown: str) -> None:
    """The lead, 2026-12-24: "1.04702× the odds" in a collapsed cell; at most three digits, more only where three
    would read as no effect; the *Study estimate* line too (2026-12-25). The study's own digits are Technical
    details' Effect size and the manifest's `study_value`."""
    v = _build_variant(_effect_row("rs7", ["C", "T"], size, "OR", unit=None), {})
    apply_effect_bars([v])
    assert v["effect_reported"] == f"study figure: {shown}× the odds"
    assert v["effect_study"]["number"] == shown and v["effect_study"]["label"].startswith(f"Study: {shown}×")
    assert v["effect_study"]["raw"].startswith(f"{shown}×") and v["effect_study_value"] == f"{size:.6g}"
    html = _render(other_modules=[_module_data([v])])
    assert re.search(rf"<th>Effect size</th>\s*<td>{re.escape(str(size))}</td>", html)


@pytest.mark.parametrize(("genotype", "copies"), [(["C", "C"], 0), (["C", "T"], 1), (["T", "T"], 2)])
@pytest.mark.parametrize(("unit", "stated"), [("per copy of the effect allele", False),
                                              ("number of painful sites, per copy of the effect allele", True)])
def test_a_shift_without_a_unit_says_the_module_gives_none(genotype: list[str], copies: int, unit: str,
                                                           stated: bool) -> None:
    """Bones 0.1.1 showed "-0.014, 1 copy" with nothing saying of what (the lead, 2026-12-25)."""
    v = _build_variant(_effect_row("rs7", genotype, -0.014, "beta", unit=unit), {})
    apply_effect_bars([v])
    assert v["effect_copies"] == copies
    assert ("the module gives no unit" in v["effect_bar"]["text"]) is not stated


@pytest.mark.parametrize(("value", "null", "shown"), [
    (1.0425, 1, "1.04"), (0.996, 1, "0.996"), (1.0, 1, "1"), (1.19, 1, "1.2"), (0.0041, 0, "0.0041"),
    (-0.00049, 0, "-0.00049"), (7.0, 1, "7"), (1.00001, 1, "1.00001"),
])
def test_an_effect_number_never_rounds_onto_or_across_no_effect(value, null, shown) -> None:
    text = report_logic._effect_number(value, null)
    assert text == shown
    assert value == null or (float(text) - null) * (value - null) > 0


def test_the_collapsed_row_shows_a_short_unit_and_the_key_names_it() -> None:
    long_unit = ("personality trait score per copy of the effect allele, as each cohort scored the trait; "
                 "the scale is not stated (pmid-42686911#q1)")
    v = _build_variant(_effect_row("rs1", ["C", "T"], -0.0241, "beta", direction="neutral", unit=long_unit), {})
    apply_effect_bars([v])
    html = _render(other_modules=[_module_data([v])])
    row = html.split('class="variant-summary')[1].split("</tr>")[0]
    assert "pmid-" not in row and "-0.024, 1 copy" in row
    key = html.split('class="effect-bar-key"')[1].split("</div>")[0]
    # the key names the whole unit without its dose clause, as *How it was measured* does (the lead, 2026-12-24)
    assert "Units: personality trait score." in key and "pmid-" not in key


def test_the_bar_key_folds_its_exceptions_and_stacks_on_a_phone() -> None:
    """On a phone the sample bar took half the width beside a long text (the model reviewer, 2026-12-28)."""
    v = _build_variant(_effect_row("rs1", ["C", "T"], 0.1, "beta", direction="neutral", unit="cm per copy"), {})
    apply_effect_bars([v])
    html = _render(other_modules=[_module_data([v])])
    key = html.split('class="effect-bar-key"')[1].split("</div>")[0]
    shown, folded = key.split("<summary>Why some rows have no bar</summary>")
    assert "no bar where the study gave no size" in folded and "gave no size" not in shown
    # Short points first, the finer rules in a fold of their own; all closed as the page opens (Anton, 2026-12-29).
    points = shown.split("<details>")[0]
    assert points.count("<li>") >= 4 and "<p>" not in points and "times the copies" not in points
    assert max(len(re.sub(r"<[^>]+>", "", p)) for p in points.split("</li>")) < 180
    assert "<summary>How the bars are worked out</summary>" in shown and "times the copies you have" in shown
    assert not re.search(r'<details class="section-howto effect-key-fold"[^>]*\bopen\b', html)
    assert re.search(r"max-width: 600px\) \{ \.effect-bar-key \{ flex-direction: column", html)


def test_the_key_names_a_unit_with_commas_whole() -> None:
    """The lead's hold on sleep (2026-12-24): the key cut a unit at its first comma, "a step between the answers
    never or rarely", leaving out the answers that give the scale its meaning."""
    unit = ("a step between the answers never or rarely, sometimes, usually or always, per copy of the effect "
            "allele (pmid-1#q1)")
    v = _build_variant(_effect_row("rs1", ["C", "T"], 0.031, "beta", direction="neutral", unit=unit), {})
    apply_effect_bars([v])
    html = _render(other_modules=[_module_data([v])])
    key = html.split('class="effect-bar-key"')[1].split("</div>")[0]
    units = key.split("Units: ")[1].split(".")[0]
    assert units == "a step between the answers never or rarely, sometimes, usually or always"
    assert "pmid-" not in key
    # the key and the row's *How it was measured* name one unit
    measure = html.split('class="measure-cell"')[1].split("</td>")[0]
    assert f"({units})" in measure


def test_every_module_row_follows_the_shared_column_order() -> None:
    """just-dna-curation docs/FORMATS.md, "The report every module shares" (2026-12-14): Gene, Your genotype
    (read directly / inferred), Phenotype (the row's trait, else the module's), Finding, Bar, Evidence. Anton
    found Sleep's report had no Phenotype column."""
    called = _build_variant({**_effect_row("rs1", ["C", "T"], 1.2, "OR"), "category": "Restless legs",
                             "phenotype": "Restless legs: 1 T (OR 1.2 each)"},
                            {"rs1": [{"pmid": "1", "population": "", "conclusion": "", "study_design": "",
                                      "ancestry": ["EUR"]}]})
    inferred = _build_variant({**_effect_row("rs2", ["C", "C"], 1.2, "OR"), "phenotype": "Reference"}, {})
    inferred["restored"] = True
    rows = [called, inferred]
    report_logic.apply_weight_visibility(rows, False)
    apply_effect_bars(rows)
    report_logic.apply_trait_labels(rows, "Sleep and rhythm")
    assert [v["trait_label"] for v in rows] == ["Restless legs", "Sleep and rhythm"]
    html = _render(other_modules=[_module_data(rows)])
    header = re.search(r'<table class="ui variants">\s*<thead>(.*?)</thead>', html, re.S).group(1)
    names = [re.sub(r"<[^>]+>", "", n) for n in re.findall(r"<th[^>]*>(.*?)</th>", header)]
    # Tier is its own column after Gene where rows carry one (Anton, 2026-12-21); how the effect was measured and
    # against whom follows Evidence where some row states a size (Anton, 2026-12-24).
    assert [n for n in names if n != "Evidence tier"] == ["Details", "Gene", "Your genotype", "Phenotype", "Finding", "Effect", "Evidence", "How it was measured", "AI explain"]
    # every column name but Details carries an "i" that explains it
    assert header.count('class="col-info"') == len(names) - 1
    read_row = html.split('id="syntheticTBody"')[1].split("</tr>")[0]
    assert "read directly" in read_row and "Restless legs</td>" in read_row
    assert "Restless legs: 1 T (OR 1.2 each)" in read_row and "single source" in read_row
    folded = html.split('id="syntheticTBodyInferred"')[1].split("</tr>")[0]
    assert "inferred</span>" in folded and "read directly" not in folded and "Sleep and rhythm</td>" in folded
    for detail in re.findall(r'<tr class="variant-detail"[^>]*><td colspan="(\d+)"', html):
        assert int(detail) == len(names)


@pytest.mark.parametrize(("studies", "unit"), [
    ([{"effect_unit": "OR per copy of the effect allele", "effect_allele": "T"}], "OR per copy of the effect allele"),
    ([{"effect_unit": "OR per copy of the effect allele", "effect_allele": "C"}], ""),       # another allele
    ([{"effect_unit": "OR per copy", "effect_allele": "T"}, {"effect_unit": "carriers vs non-carriers",
                                                            "effect_allele": "T"}], ""),     # studies disagree
    ([{"effect_unit": "", "effect_allele": "T"}], ""),
], ids=["one-unit", "other-allele", "two-units", "blank"])
def test_a_row_without_a_unit_takes_its_studies_unit_for_its_own_allele(studies, unit) -> None:
    """The model reviewer, 2026-12-14: "Use study effect_unit for this iteration"."""
    filled = [{"pmid": str(i), "population": "", "conclusion": "", "study_design": "", "ancestry": [], **s}
              for i, s in enumerate(studies)]
    v = _build_variant(_effect_row("rs1", ["C", "T"], 1.3, "OR", unit=None), {"rs1": filled})
    assert v["effect_unit"] == unit
    apply_effect_bars([v])
    assert (v["effect_bar"] is not None) is bool(unit)


@pytest.mark.parametrize(("flags", "restored", "unit", "reason"), [
    (["strand_unconfirmed"], False, "per copy", "orientation as unconfirmed"),
    (None, False, None, "structured study unit is missing"),
], ids=["strand", "no-model"])
def test_a_value_shown_as_reported_says_its_own_reason(flags, restored, unit, reason) -> None:
    """The model reviewer, 2026-12-14: Skin 0.2.1 told 38 rows "the module states no per-copy model", while
    rs17184180 states one and lacks a bar only for its unconfirmed strand."""
    v = _build_variant(_effect_row("rs17184180", ["T", "T"], 0.271, "beta", unit=unit, flags=flags), {})
    v["restored"] = restored
    apply_effect_bars([v])
    html = _render(other_modules=[_module_data([v])])
    tip = re.search(r'data-kind="[a-z]+" title="No effect is drawn for you: ([^"]*)">', html)
    assert tip is not None and reason in tip.group(1)
    others = {"orientation as unconfirmed", "structured study unit is missing"} - {reason}
    assert not any(o in tip.group(1) for o in others)


@pytest.mark.parametrize("restored", [False, True], ids=["read", "inferred"])
def test_an_inferred_genotype_gets_a_bar_drawn_paler_and_marked(restored: bool) -> None:
    """Anton, 2026-12-24: "why do you not draw progress bars for inferred? ... they have to have progress bars".
    The bar is the same length and colour rule as a read one; only its mark differs, on the page and in the key."""
    v = _build_variant(_effect_row("rs17184180", ["T", "T"], 0.271, "beta", unit="per copy"), {})
    v["restored"] = restored
    apply_effect_bars([v])
    bar = v["effect_bar"]
    assert bar is not None and bar["inferred"] is restored and v["effect_missing"] is None
    read = _build_variant(_effect_row("rs17184180", ["T", "T"], 0.271, "beta", unit="per copy"), {})
    apply_effect_bars([read])
    assert {k: bar[k] for k in ("offset", "left", "width", "text")} == {k: read["effect_bar"][k] for k in ("offset", "left", "width", "text")}
    html = _render(other_modules=[_module_data([v])])
    cells = re.findall(r'<div class="effect-bar-cell"( data-inferred="1")?><span class="effect-bar( inferred)?"', html)
    assert cells and all((bool(a), bool(b)) == (restored, restored) for a, b in cells)
    assert ("so a weaker reading: " in html) is restored
    assert ("A pale bar with a dashed edge</strong> is less certain" in html) is restored


def test_a_scale_keeps_its_named_ends_and_shows_under_the_effect_header() -> None:
    """Anton, 2026-12-14 (through the model reviewer): Skin's sign hid its meaning, because the short unit cut
    "(blue)" and "(dark brown)" with the source key."""
    unit = "points on a self-rated 0 (blue) to 6 (dark brown) eye colour scale per copy (pmid-33692100#q1)"
    assert report_logic.short_unit(unit) == "points on a self-rated 0 (blue) to 6 (dark brown) eye colour scale per copy"
    assert report_logic.short_unit("odds ratio per copy (doi-10.1_x#q2), with more") == "odds ratio per copy"
    v = _build_variant(_effect_row("rs1", ["C", "T"], 0.271, "beta", direction="neutral", unit=unit), {})
    apply_effect_bars([v])
    html = _render(other_modules=[_module_data([v])])
    header = re.search(r'<table class="ui variants">\s*<thead>(.*?)</thead>', html, re.S).group(1)
    assert "0 (blue) to 6 (dark brown)" in header and "higher end" in header and "pmid-" not in header
    w = _build_variant(_effect_row("rs2", ["C", "T"], 0.1, "beta", direction="neutral", unit="cm per copy"), {})
    apply_effect_bars([v, w])
    html = _render(other_modules=[_module_data([v, w])])
    header = re.search(r'<table class="ui variants">\s*<thead>(.*?)</thead>', html, re.S).group(1)
    assert 'class="effect-scale"' not in header  # two units: the key lists both, the header names neither
    key = html.split('class="effect-bar-key"')[1].split("</div>")[0]
    assert "; cm." in key and "dark brown" in key


@pytest.mark.parametrize(("kind", "unit", "ends"), [
    ("beta", "points on a self-rated 0 (blue) to 6 (dark brown) eye colour scale per copy (pmid-1#q1)",
     ("−\u00a0blue", "+\u00a0dark brown")),
    ("beta", "score per copy", ("−\u00a0lower", "+\u00a0higher")),
    ("log-ratio", "", ("−\u00a0lower odds", "+\u00a0higher odds")),
], ids=["named-ends", "plain-beta", "ratio"])
def test_each_bar_labels_both_ends_from_the_unit_only(kind, unit, ends) -> None:
    """Anton, 2026-12-14: both ends labelled on the bar itself, visible without expanding or hovering."""
    assert report_logic.bar_ends(kind, unit) == ends


def test_the_end_labels_render_on_the_bar_in_the_row() -> None:
    unit = "points on a self-rated 0 (blue) to 6 (dark brown) eye colour scale per copy"
    v = _build_variant(_effect_row("rs1", ["C", "T"], 0.271, "beta", direction="neutral", unit=unit), {})
    apply_effect_bars([v])
    html = _render(other_modules=[_module_data([v])])
    row = html.split('class="variant-summary')[1].split("</tr>")[0]
    assert '<span class="effect-bar-ends"><span>−\u00a0blue</span><span>+\u00a0dark brown</span></span>' in row
    assert ".effect-bar-ends span { white-space: nowrap; }" in html
    # The ends are exactly as wide as the bar and never stretch to the cell.
    bar_w = re.search(r"\.effect-bar \{[^}]*width: ([0-9.]+rem)", html).group(1)
    ends = re.search(r"\.effect-bar-ends \{([^}]*)\}", html).group(1)
    assert f"width: {bar_w}" in ends and "align-self: flex-start" in ends


@pytest.mark.parametrize(("unit", "states"), [
    ("odds ratio per copy of the effect allele for a low tan response", True),
    ("points on a self-rated 0 (blue) to 6 (dark brown) eye colour scale per copy", True),
    ("SD of the coded hair colour scale (blond lowest, black highest); per copy not stated", False),
    ("per copy (assumed)", False),
    ("per allele? unclear from the paper", False),
    ("carriers vs non-carriers", False),
    ("trait score per copy of the effect allele, as each cohort scored it; the scale is not stated (pmid-1#q1)", True),
    ("", False),
    ("years of life per G allele in self (the parental estimate doubled)", True),
    ("odds ratio per T allele", True),
    ("per Gene", False),
    ("Martingale residual of a Cox model of own survival per C (13-T) allele", True),
    ("odds ratio of inguinal hernia for the effect allele; the study does not say whether this is per copy", False),
    ("odds ratio for the risk allele; the paper doesn't state per copy or per carrier", False),
    ("change in the score per copy of T; the study does not say the unit", True),
], ids=["or-per-copy", "eye-per-copy", "not-stated", "assumed", "unclear", "carrier", "scale-doubt-only", "blank",
        "per-named-allele", "per-named-allele-or", "not-a-letter", "named-allele-with-a-note",
        "does-not-say", "does-not-state", "unit-doubt-only"])
def test_only_an_unqualified_per_copy_unit_counts_as_additive(unit, states) -> None:
    """The model reviewer, 2026-12-14: "per copy not stated" passed as per copy on 107 draft Skin rows."""
    assert report_logic._states_per_copy({"effect_unit": unit}) is states


def test_a_variant_table_lets_headers_wrap_and_gives_finding_room() -> None:
    """Anton, 2026-12-14 ("why do we have clipping?"): a nowrap Effect header with its scale was 617-760 px wide."""
    unit = "points on a self-rated 0 (blue) to 6 (dark brown) eye colour scale per copy"
    v = _build_variant({**_effect_row("rs1", ["C", "T"], 0.271, "beta", direction="neutral", unit=unit),
                        "phenotype": "Eye colour: 1 T (+0.27 points/copy)"}, {})
    apply_effect_bars([v])
    html = _render(other_modules=[_module_data([v])])
    assert "table.ui.variants thead th { white-space: normal; }" in html
    assert re.search(r"\.effect-scale \{[^}]*max-width: 13rem;[^}]*white-space: normal", html)
    assert '<td class="finding-cell" data-label="Finding">Eye colour: 1 T' in html


@pytest.mark.parametrize(("category", "words"), [
    ("heart_vessels", "Heart vessels"), ("lipids", "Lipids"), ("Restless legs", "Restless legs"),
    ("Tanning (European)", "Tanning (European)"), ("", ""), ("DNA_repair", "DNA_repair"),
])
def test_a_category_slug_reads_as_words_and_text_stays_as_written(category, words) -> None:
    """longevity-loci issue 9, point 6 (option a): slugs as section headings read as words."""
    assert report_logic.category_words(category) == words
    rows = [_build_variant({**_effect_row("rs1", ["C", "T"], 1.2, "OR"), "category": "heart_vessels"}, {}),
            _build_variant({**_effect_row("rs2", ["C", "T"], 1.2, "OR"), "category": "brain"}, {})]
    assert [g["title"] for g in report_logic.group_by_category(rows)] == ["Heart vessels", "Brain"]
    report_logic.apply_trait_labels(rows, "Longevity Map")
    assert [v["trait_label"] for v in rows] == ["Heart vessels", "Brain"]


@pytest.mark.parametrize(("studies", "coverage", "population"), [
    ([{"pmid": "1", "ancestry": ["EUR"], "population": "x"}, {"pmid": "2", "ancestry": ["EAS"], "population": "y"}],
     "coded", "East Asian, European"),
    ([{"pmid": "1", "ancestry": ["EUR"], "population": "x"}, {"pmid": "2", "ancestry": [], "population": "y"}],
     "partial", "European; 1 study uncoded"),
    ([{"pmid": "1", "ancestry": [], "population": "European; Asian"},
      {"pmid": "2", "ancestry": [], "population": "CARDIoGRAM 2011, European ancestry (22,233 cases)"}],
     "text", "European; CARDIoGRAM 2011, European ancestry (population not coded)"),
    ([{"pmid": "1", "ancestry": [], "population": ""}], "missing", "Population not specified"),
], ids=["coded", "partial", "text-only", "missing"])
def test_the_evidence_population_says_how_it_is_known(studies, coverage, population) -> None:
    """Anton, coronary 1.1.3 (rs4977574): "Population not specified" beside a studies table listing
    "European; Asian". Not specified only when the studies state neither codes nor text."""
    summary = _evidence_summary(studies)
    assert summary["population_coverage"] == coverage and summary["population"] == population


def test_an_animal_s_evidence_names_the_breed_without_a_note_about_codes() -> None:
    """The model reviewer, Dog traits 0.1.7: all 38 rows ended "(population not coded)" beside the breed they name. The
    codes are human ancestries, which no study of dogs can state."""
    studies = [{"pmid": "1", "ancestry": [], "population": "Labrador Retrievers (310 dogs)"}]
    assert _evidence_summary(studies, animals=True) == {
        **_evidence_summary(studies), "population": "Labrador Retrievers"}
    assert _evidence_summary(studies)["population"] == "Labrador Retrievers (population not coded)"


def test_a_row_takes_the_unit_of_the_study_whose_estimate_it_carries() -> None:
    """The model reviewer, Skin 0.3.1: rs12913832's OR 0.74 is the tanning study's, beside a hair-colour beta and
    skin betas in other units; with several units the row got none and showed 'no per-copy model'."""
    studies = [
        {"pmid": "1", "population": "", "conclusion": "", "study_design": "", "ancestry": [], "effect_allele": "A",
         "effect_size": 0.499, "effect_measure": "beta", "effect_unit": "SD of the hair colour scale per copy"},
        {"pmid": "2", "population": "", "conclusion": "", "study_design": "", "ancestry": [], "effect_allele": "A",
         "effect_size": 0.74, "effect_measure": "OR", "effect_unit": "odds ratio per copy for a low tan response"},
        {"pmid": "3", "population": "", "conclusion": "", "study_design": "", "ancestry": [], "effect_allele": "A",
         "effect_size": 0.21, "effect_measure": "beta", "effect_unit": "3-level skin darkness per copy"},
    ]
    v = _build_variant(_effect_row("rs12913832", ["A", "A"], 0.74, "OR", allele="A", unit=None), {"rs12913832": studies})
    assert v["effect_unit"] == "odds ratio per copy for a low tan response"
    apply_effect_bars([v])
    assert v["effect_bar"] is not None and "0.548× the odds, 2 copies" in v["effect_bar"]["text"]
    w = _build_variant(_effect_row("rs1", ["A", "A"], 0.33, "OR", allele="A", unit=None), {"rs1": studies})
    assert w["effect_unit"] == ""  # no study carries 0.33 and the rest disagree: nothing taken


def _unit_study(pmid: str, allele: str, size: float, measure: str, unit: str, proxy: str | None = None) -> dict:
    return {"pmid": pmid, "population": "", "conclusion": "", "study_design": "", "ancestry": ["EUR"],
            "effect_allele": allele, "effect_size": size, "effect_measure": measure, "effect_unit": unit,
            "proxy_rsid": proxy}


@pytest.mark.parametrize("turned", [False, True], ids=["as-exported", "reversed"])
@pytest.mark.parametrize(("row_says", "studies_say", "unit"), [
    ("significant", ("significant", "not_significant"), "SD of the combined dental score per copy"),
    ("not_significant", ("significant", "not_significant"), "SD of DMFS per copy"),
    ("significant", ("significant", "significant"), ""),      # not settled: no unit, never the first study's
    ("", ("significant", "not_significant"), ""),
    ("significant", ("", ""), ""),
], ids=["combined", "exam-alone", "still-a-tie", "row-silent", "studies-silent"])
def test_one_paper_s_same_number_for_two_outcomes_is_told_apart_by_the_row_s_significance(
        row_says, studies_say, unit, turned) -> None:
    """Gut 0.3.11, rs263771 and rs55769264: one paper prints 0.018 for the combined dental score and for the teeth
    examined alone (just-dna-curation's model reviewer, 2026-12-26)."""
    studies = [{"effect_unit": u, "effect_allele": "A", "effect_size": 0.018, "effect_measure": "beta", "pmid": "31235808",
                "stat_significance": said}
               for u, said in zip(("SD of the combined dental score per copy", "SD of DMFS per copy"), studies_say)]
    v = _build_variant({"rsid": "rs263771", "gene": "G", "genotype": ["A", "A"], "module": "m", "weight": 0.0,
                        "effect_allele": "A", "effect_size": 0.018, "effect_measure": "beta", "stat_significance": row_says},
                       {"rs263771": studies[::-1] if turned else studies})
    assert v["effect_unit"] == unit


def test_a_row_carrying_a_studys_estimate_for_the_other_allele_takes_its_per_copy_unit() -> None:
    """Coronary 2.4.1, MECOM rs11721038 (the model reviewer, 2026-12-18): the row's OR 0.956 per C copy is
    PMID 36474045's 1.046 per T copy, inverted; the other study is a proxy's beta on another allele. The row read
    "as reported" with "missing or does not say per copy" under an OR-per-copy headline."""
    studies = [_unit_study("35915156", "A", 0.04, "beta", "log odds of CAD per copy of the effect allele",
                           proxy="rs16853198"),
               _unit_study("36474045", "T", 1.0460232469360264, "OR", "odds ratio per copy of the effect allele")]
    row = _effect_row("rs11721038", ["C", "T"], 0.956001697791291, "OR", allele="C", unit=None,
                      direction="protective")
    v = _build_variant(row, {"rs11721038": studies})
    assert v["effect_unit"] == "odds ratio per copy of the effect allele"
    apply_effect_bars([v])
    assert v["effect_bar"] is not None and not v.get("effect_reported") and not v.get("effect_missing")


@pytest.mark.parametrize(("theirs", "measure", "taken"), [
    (1.0460232469360264, "OR", True),   # reciprocal of a ratio
    (1.05, "OR", False),                # near, not the inverse
    (-0.045, "beta", True),             # negation of a difference
    (0.045, "beta", False),             # same sign is not the other allele's estimate
])
def test_only_an_exact_inverse_from_the_other_allele_lends_its_unit(theirs: float, measure: str, taken: bool) -> None:
    ours = 1 / 1.0460232469360264 if measure == "OR" else 0.045
    studies = [_unit_study("1", "T", theirs, measure, "per copy of the effect allele")]
    v = _build_variant(_effect_row("rs1", ["C", "T"], ours, measure, allele="C", unit=None), {"rs1": studies})
    assert (v["effect_unit"] == "per copy of the effect allele") is taken


@pytest.mark.parametrize(("theirs", "ours", "taken"), [
    (0.73, 1.37, True), (0.75, 1.33, True), (1.41, 0.71, True),   # bones 0.1.6, rounded for readers
    (0.75, 1.34, False), (0.73, 1.4, False), (1.41, 1.41, False),   # another figure, or the same one not turned
])
def test_a_turned_ratio_rounded_for_print_still_finds_its_study(theirs: float, ours: float, taken: bool) -> None:
    """Bones 0.1.6 (the module seat, 2026-12-26): the module counts the other allele and prints 1/0.75 as 1.33; a
    second study in log odds leaves the row no unit of its own, so the Finding said per copy and the page did not."""
    studies = [_unit_study("1", "T", theirs, "OR", "odds ratio per copy of the effect allele"),
               _unit_study("2", "T", 0.36648, "beta", "log odds per copy of the effect allele")]
    v = _build_variant(_effect_row("rs1", ["C", "T"], ours, "OR", allele="C", unit=None), {"rs1": studies})
    assert (v["effect_unit"] == "odds ratio per copy of the effect allele") is taken


def test_a_tier_d_row_without_a_size_says_so_in_the_modules_terms() -> None:
    """The model reviewer, Longevity Map 3.0.1: 72 tier D rows read 'no measured size'."""
    v = _build_variant({**_effect_row("rs1", ["C", "T"], None, None), "flags": ["tier:D"]}, {})
    sized = _build_variant(_effect_row("rs2", ["C", "T"], 1.2, "OR"), {})
    apply_effect_bars([v, sized])
    assert v["effect_missing"].startswith("no estimate given")
    html = _render(other_modules=[_module_data([v, sized])])
    assert "no estimate: evidence tier D" in html and "no measured size" not in html


def test_a_modules_own_polygenic_scores_render_in_its_section_apart_from_the_variant_rows() -> None:
    """RM16 (Anton, 2026-12-16): scores a module declares in pgs.parquet show in its own section, in a table of
    their own; one under the module's match-rate floor says not assessed and why."""

    pgs = pl.DataFrame({"pgs_id": ["PGS000018", "PGS000337"], "trait_efo_id": ["EFO_0001645"] * 2,
                        "training_ancestry": ["EUR", "EAS"], "match_rate_floor": [0.8, 0.8],
                        "research_tier": ["research_only"] * 2})
    scored = [{"pgs_id": i, "percentile": 82.4, "percentile_reliable": True, "percentile_caveat": "",
               "match_rate": m, "variants_matched": 9, "variants_total": 10, "reference_panel_ancestry": "EUR",
               "trait_reported": "Coronary artery disease", "curation_status": "resolved",
               "higher_percentile_means": "Higher risk"} for i, m in (("PGS000018", 0.95), ("PGS000337", 0.5))]
    data = _module_data([_build_variant(_effect_row("rs1", ["C", "T"], 1.2, "OR"), {})])
    data["module_name"] = "coronary"
    data["pgs_scores"] = module_prs_view(declared_scores(pgs), scored, "EUR")
    html = _render(other_modules=[data])
    section = html.split('id="module-coronary"')[1].split("</section>")[0]
    table = section.split('id="module-coronary-pgs"')[1]
    assert "PGS000018" in table and ">82<" in table.replace("<br>", "<")
    assert "Not assessed" in table and "under the module&#39;s floor of 80%" in table
    assert "trained in people of East Asian ancestry, not in your ancestry (European)" in table
    variants = section.split('id="module-coronary-pgs"')[0]
    assert "PGS000018" not in variants                                          # never mixed into variant rows


def test_one_person_s_assessed_scores_are_drawn_as_charts_over_their_table(monkeypatch: pytest.MonkeyPatch) -> None:
    """Anton, 2026-12-25: "i need proper distribution charts". A comparison had them, one person's report a table only."""
    pgs = pl.DataFrame({"pgs_id": ["PGS000018", "PGS000337"], "trait_efo_id": ["EFO_1"] * 2, "match_rate_floor": [0.8, 0.8]})
    scored = [{"pgs_id": i, "percentile": 82.4, "match_rate": m, "variants_matched": 9, "variants_total": 10,
               "trait_reported": "Grip"} for i, m in (("PGS000018", 0.95), ("PGS000337", 0.5))]
    asked: list[dict] = []

    def charts(per_person: dict) -> dict:
        asked.append(per_person)
        return {"PGS000018": {"trait": "Grip", "image": "data:image/svg+xml;base64,AAAA", "spec": "{}"}}

    monkeypatch.setattr(report_logic, "score_charts", charts)
    data = _module_data([_build_variant(_effect_row("rs1", ["C", "T"], 1.2, "OR"), {})])
    data["pgs_scores"] = module_prs_view(declared_scores(pgs), scored, "EUR")
    assert report_logic.draw_score_charts([data, {"module_name": "no scores"}]) is True
    assert [[r["pgs_id"] for r in rows] for rows in asked[0].values()] == [["PGS000018"]]      # under its floor: not drawn
    html = _render(other_modules=[data], has_score_charts=True)
    assert html.count('<figure class="score-chart"') == 1 and 'marked "You"' in html
    assert html.index('class="score-chart-spec"') < html.index('class="ui prs-scores module-pgs"')
    assert "asks a public file server" in html
    assert report_logic.draw_score_charts([{"module_name": "no scores"}]) is False and len(asked) == 1


# --- The module's own description heads its section and a single-module report (model reviewer, 2026-12-18)

def _module_with_display(tmp_path: Path, description: str, title: str = "Own Title") -> Path:
    compiled = compile_fixture("fut2_secretor", tmp_path / "own")
    path = compiled / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["display"] = {**(manifest.get("display") or {}), "title": title, "report_title": title,
                           "description": description}
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return compiled


@pytest.mark.parametrize("name", ["lipidmetabolism", "gut_liver_teeth_unconfigured"])
def test_a_modules_own_description_wins_over_a_modules_yaml_default(tmp_path: Path, name: str) -> None:
    """lipidmetabolism 3.0.1 states its overlap warning in its description; the repo's modules.yaml default
    ("Lipid metabolism and cardiovascular risk variants") hid it, and an unconfigured module's page header read
    "Annotation module: <name>"."""
    own = "DNA spots linked to LDL and HDL cholesterol. Results overlap with the coronary module."
    compiled = _module_with_display(tmp_path, own)
    info = ModuleInfo(name=name, repo_id="r", path=str(compiled), lead_url=str(compiled / "weights.parquet"))
    assert report_logic.module_display(name, info)[1] == own
    assert report_logic.module_display(name, None)[1] == report_logic.get_module_description(name)


def test_a_modules_own_report_title_wins_and_an_empty_own_description_falls_back(tmp_path: Path) -> None:
    """vo2max 3.0.2 retitled its report so no heading is a bare acronym; the modules.yaml default
    ("VO2max / Athletic Performance") kept the old one on every page (2026-12-21). With no local manifest the
    configured title still holds."""
    compiled = _module_with_display(tmp_path, "", title="Fitness: oxygen use and training gains")
    info = ModuleInfo(name="vo2max", repo_id="r", path=str(compiled), lead_url=str(compiled))
    title, description = report_logic.module_display("vo2max", info)
    assert title == "Fitness: oxygen use and training gains" != report_logic.get_module_display_name("vo2max")
    assert description == report_logic.get_module_description("vo2max") != ""
    assert report_logic.module_display("vo2max", None)[0] == report_logic.get_module_display_name("vo2max")


def test_a_title_or_description_that_differs_from_the_default_is_logged_with_its_source(tmp_path: Path, monkeypatch) -> None:
    """A default standing in for, or giving way to, a module's own value is said where a builder sees it
    (just-dna-curation, 2026-12-21)."""
    compiled = _module_with_display(tmp_path, "", title="Fitness: oxygen use and training gains")
    info = ModuleInfo(name="vo2max", repo_id="r", path=str(compiled), lead_url=str(compiled))
    logged: list[dict] = []
    monkeypatch.setattr(report_logic, "log_message", lambda **fields: logged.append(fields))
    report_logic.module_display("vo2max", info)
    seen = {m["key"]: m for m in logged if m.get("message_type") == "module_display_source"}
    assert seen["title"]["shown"] == "module" and seen["title"]["module_value"] == "Fitness: oxygen use and training gains"
    assert seen["description"]["shown"] == "modules.yaml default" and seen["description"]["module_value"] == ""


# --- A row with an rsID whose study is keyed by position (eyes_ears 0.1.1, GTF2E2 rs35740987; 2026-12-18)

def test_a_position_keyed_study_reaches_a_row_that_carries_an_rsid(monkeypatch) -> None:
    """The deletion 8:30596692 CA>C has rsID rs35740987 on its variant rows; its study is keyed by position
    (rsid null). Looked up by the rsID alone, the row showed no evidence (the model reviewer, 2026-12-18)."""
    studies = pl.DataFrame({
        "rsid": [None, "rs35740987", None],
        "chrom": ["8", "8", "17"], "start": [30596692, 30596692, 47617876], "ref": ["CA", "CA", "AT"],
        "pmid": ["33627673", "1", "2"], "conclusion": ["by position", "by rsid", "elsewhere"],
    })
    monkeypatch.setattr(report_logic, "_scan_optional_module_table", lambda *a, **k: studies.lazy())
    annotated = pl.DataFrame({"rsid": ["rs35740987", "rs35740987"], "chrom": ["8", "8"],
                              "start": [30596692, 30596692], "ref": ["CA", "CA"]})
    loci = report_logic._annotated_loci(annotated)
    assert loci == ["8:30596692:CA"]
    found = report_logic.load_studies_for_variants(["rs35740987"], "eyes_ears", object(), loci=loci)
    row = {"chrom": "8", "start": 30596692, "ref": "CA"}
    assert [s["pmid"] for s in report_logic._row_studies(found, "rs35740987", row)] == ["1", "33627673"]
    # A row without an rsID still finds its own position's study, and only that one.
    assert [s["pmid"] for s in report_logic._row_studies(found, None, row)] == ["33627673"]
    assert report_logic._row_studies(found, "rs999", {"chrom": "1", "start": 5, "ref": "A"}) == []


# --- A size drawn without a personal bar: the study's estimate, never the reader's (model reviewer, 2026-12-18)

def _skin_row(rsid: str, genotype: list[str], allele: str, unit: str, flags: list[str]) -> dict:
    return _effect_row(rsid, genotype, -0.064, "beta", allele=allele, direction="neutral", unit=unit, flags=flags)


def test_an_unresolved_allele_shows_no_effect_and_a_dosage_unknown_beta_says_its_direction() -> None:
    """Skin 0.4.1: rs2835660 (strand_unconfirmed) and rs7405453 (dosage model unknown) both read "beta −0.064 as
    reported". The first must draw and say nothing about the reader; the second says the study's direction, and
    both keep the raw value and its scale in the details."""
    unresolved = _build_variant(_skin_row("rs2835660", ["C", "C"], "G", "points on a 0-6 eye colour scale per copy",
                                          ["tier:A", "strand_unconfirmed"]), {})
    unknown = _build_variant(_skin_row("rs7405453", ["A", "G"], "A",
                                       "SD of the coded hair colour scale (blond lowest, black highest); dosage model unknown",
                                       ["tier:A"]), {})
    apply_effect_bars([unresolved, unknown])
    assert unresolved["effect_bar"] is None and unresolved["effect_study"]["kind"] == "unresolved"
    assert unknown["effect_bar"] is None and unknown["effect_study"]["kind"] == "words"
    # The model reviewer: "In the study, the A version was linked to lighter hair" (blond lowest, black highest).
    assert unknown["effect_study"]["text"].startswith("In the study, the A version was linked to values toward blond")
    assert "dot" not in unknown["effect_study"]["text"]
    assert "mirror letters" in unresolved["effect_study"]["text"]  # C/G: why the match is unresolved
    html = _render(other_modules=[_module_data([unresolved, unknown])])
    cells = " ".join(c.split("</td>")[0] for c in html.split('<td class="effect-column" data-label="Effect">')[1:])
    assert cells and "as reported" not in cells and "0.064" not in cells
    assert 'data-kind="unresolved"' in html and "cannot be matched to yours" in html
    assert html.count('class="study-estimate-raw"') == 2 and "scale: -0.064; SD of the coded hair colour scale" in html
    assert "<td class=\"study-estimate-raw\">beta " not in html  # never the bare acronym first (the module seat, 2026-12-23)
    # An unresolved allele never gets the reader's allele count either.
    unresolved_cell = html.split('data-kind="unresolved"')[1].split("</div>")[0]
    assert "You carry" not in unresolved_cell


@pytest.mark.parametrize("category, trait, size, expected", [
    ("Glaucoma (open-angle), further loci from biobanks worldwide", "MONDO_0005338", 1.04,
     "was linked to a higher chance of glaucoma (open-angle)."),
    ("IBS", "MONDO_0005052", -0.2, "was linked to a lower chance of IBS."),
    ("", "MONDO_0005338", 0.09, "was linked to a higher chance of the disease studied."),
    # A measurement keeps its "value" wording: only a disease is said as a chance.
    ("Corneal thickness", "EFO_0004786", 0.5, "was linked to a higher value (the paper's"),
])
def test_a_disease_beta_without_a_scale_is_said_as_a_chance(category: str, trait: str, size: float,
                                                              expected: str) -> None:
    """Eyes and ears 0.1.3: "a higher value" beside a scale-unstated Beta for glaucoma was hard to read (the model
    reviewer, 2026-12-19); a disease row says the chance, the scale stays in the details."""
    unit = 'the paper\'s "Beta" for the effect allele (scale not stated)'
    row = _build_variant({**_effect_row("rs1", ["C", "T"], size, "beta", direction="neutral", trait=trait, unit=unit),
                          "category": category}, {})
    apply_effect_bars([row])
    study = row["effect_study"]
    assert study["kind"] == "words" and study["text"].startswith(f"In the study, the T version {expected}")
    assert "Beta" in study["raw"] and f"{size:g}" in study["raw"]


def test_a_ratio_without_a_per_copy_model_is_a_study_dot_with_the_allele_count_apart() -> None:
    """An odds ratio the module does not state per copy is placed as the study gave it, centred on 1, never
    multiplied by the reader's copies; the reader's count is its own line, and an inferred one says so."""
    risk = _build_variant(_effect_row("rs1", ["T", "T"], 1.30, "OR", unit=None), {})
    low = _build_variant(_effect_row("rs2", ["C", "T"], 0.80, "OR", unit="effect size, model not stated"), {})
    inferred = _build_variant({**_effect_row("rs3", ["C", "C"], 1.10, "OR", unit=None),
                               "genotype_evidence": EVIDENCE_RESTORED}, {})
    barred = _build_variant(_effect_row("rs4", ["C", "T"], 1.2, "OR"), {})
    apply_effect_bars([risk, low, inferred, barred])
    assert barred["effect_bar"] is not None and barred["effect_study"] is None
    dots = {v["rsid"]: v["effect_study"] for v in (risk, low, inferred)}
    assert all(d["kind"] == "dot" for d in dots.values())
    assert dots["rs2"]["left"] < 50 < dots["rs3"]["left"] < dots["rs1"]["left"] <= 100
    assert dots["rs1"]["label"] == "Study: 1.3× the odds for allele T"   # never 1.3² for T/T, and no per-copy claim
    assert dots["rs3"]["label"] == "Study: 1.1× the odds for allele T"
    html = _render(other_modules=[_module_data([risk, low, inferred, barred])])
    assert "You carry 2 of 2 T" in html and "Inferred, not read: 0 of 2 T" in html
    assert html.count('class="effect-dot"') == 3
    # The numbered ends say what they measure (the module seat's review, 2026-12-24: "0.21" and "4.72" bare).
    assert html.count("Scale: the odds in the study") == 3 and "1× · no difference" in html
    # Nor is it the module's highest figure: a scale is a table's (eyes_ears 0.3.3 said 7.15 where MEPE has 12.3).
    assert "highest figure in this module" not in html
    # A reader with no copy is told the figure is not about them; one with a copy keeps the study's direction.
    assert dots["rs1"]["side"] == "Higher odds" and dots["rs3"]["side"] == "about people who carry it"
    assert html.count("so this figure is not about you") == 1


@pytest.mark.parametrize("name, expected, unwanted", [
    ("Your genes and thinking", "<strong>Your genes and thinking</strong> matched", "The <strong>Your"),
    ("Lipid Metabolism", "The <strong>Lipid Metabolism</strong> module matched", None),
])
def test_a_module_title_opening_with_your_takes_no_article(name, expected, unwanted) -> None:
    """The module seat's review, 2026-12-24: "The Your genes and thinking module has 17 results"."""
    row = _build_variant(_effect_row("rs1", ["C", "T"], 1.2, "OR"), {})
    apply_effect_bars([row])
    module = _module_data([row])
    module["display_name"] = name
    html = _render(other_modules=[module])
    squashed = " ".join(html.split())
    assert expected in squashed, "the section's opening line names the module wrongly"
    if unwanted:
        assert unwanted not in squashed, "an article stands before a title that opens with Your"


# --- A plain-language explanation under each trait heading (the maintainer, through the model reviewer, 2026-12-18)

_TRAIT_README = """# Gut

## How this works

Shared text.

## Haemorrhoids

Swollen veins at the lower end of the gut.
They are common.

Second paragraph.

### Gallstones

Hard lumps that form in the gallbladder.

## Limits

Not a trait.
"""


@pytest.mark.parametrize(("rows", "inferred"), [
    ([("rs1", "Haemorrhoids")], False),
    ([("rs1", "Haemorrhoids"), ("rs2", "Haemorrhoids"), ("rs3", "Gallstones")], False),
    ([("rs1", "Haemorrhoids"), ("rs3", "Gallstones")], True),
], ids=["one-variant", "several", "all-inferred"])
def test_each_trait_heading_carries_its_readme_explanation_once_before_its_table(tmp_path, rows, inferred) -> None:
    (tmp_path / "README.md").write_text(_TRAIT_README, encoding="utf-8")
    variants = []
    for rsid, category in rows + [("rs9", "Tooth decay")]:
        v = _build_variant({**_trait_row(rsid, 0.0, "risk"), "category": category}, {})
        v["restored"] = inferred
        variants.append(v)
    groups = report_logic.describe_groups(report_logic.group_by_category(variants), tmp_path)
    by_title = {g["title"]: g["description"] for g in groups}
    assert by_title["Haemorrhoids"] == ["Swollen veins at the lower end of the gut. They are common.", "Second paragraph."]
    assert by_title.get("Gallstones", ["Hard lumps that form in the gallbladder."]) == ["Hard lumps that form in the gallbladder."]
    assert by_title["Tooth decay"] == []  # no section: nothing invented
    module = {**_module_data(variants), "groups": groups}
    if inferred:
        module["summary"]["total_restored"] = len(variants)
    html = _render(other_modules=[module])
    assert html.count("Swollen veins at the lower end of the gut.") == 1
    heading = html.index('id="module-synthetic-haemorrhoids"')
    text = html.index("Swollen veins at the lower end of the gut.")
    table = html.index("<table", heading)
    assert heading < text < table


def test_no_readme_or_no_module_dir_means_no_trait_text(tmp_path) -> None:
    v = [{**_build_variant(_trait_row("rs1", 0.0, "risk"), {}), "category": c} for c in ("A", "B")]
    assert all(g["description"] == [] for g in report_logic.describe_groups(report_logic.group_by_category(v), tmp_path))
    assert all(g["description"] == [] for g in report_logic.describe_groups(report_logic.group_by_category(v), None))


_TRAIT_LIST_README = """# Gut

## What each trait is

Each entry says what the trait is.

- **Irritable bowel syndrome (IBS):** a long-lasting gut condition with belly pain and changed bowel habits.
  It is common.
- **Gallstones:** hard lumps in the gallbladder.
- **Liver iron:** iron stored in the liver.
- **Liver iron (MRI):** iron measured by MRI.

## Limits

Not a trait.
"""


@pytest.mark.parametrize(("category", "expected"), [
    ("Gallstones", ["Hard lumps in the gallbladder."]),                          # exact
    ("Irritable bowel syndrome", ["A long-lasting gut condition with belly pain and changed bowel habits. It is common."]),
    ("Liver iron", ["Iron stored in the liver."]),                              # exact wins over the expansion
    ("Tooth decay", []),                                                         # absent: nothing invented
], ids=["exact", "expansion", "exact-before-loose", "absent"])
def test_the_what_each_trait_is_list_gives_each_trait_its_text(tmp_path, category, expected) -> None:
    """The interim source agreed with the model reviewer (2026-12-19): bold list labels ending in a colon,
    wrapped prose; the category matched exactly first, then allowing an expansion such as (IBS)."""
    (tmp_path / "README.md").write_text(_TRAIT_LIST_README, encoding="utf-8")
    assert report_logic.readme_trait_text(tmp_path, [category]) == expected


def test_a_label_that_wraps_is_an_entry_of_its_own(tmp_path) -> None:
    """cat_traits 0.1.2: a bold label over two lines was lost and its text ended up under the entry above. An item whose
    bold words are no label ("**Note** ... **that:**") and a plain item give nothing and add nothing."""
    (tmp_path / "README.md").write_text("""# Cat

## What each trait is

- **Bladder stones:** stones of cystine.
- **Anaemia: red blood cells break down early, in bouts that can be mild or
  severe:** a change in PKLR breaks an
  enzyme.
- **Note** this list is short, and
  **that:** is all.
- A plain item
  that wraps.
""", encoding="utf-8")
    assert report_logic.readme_trait_entries(tmp_path) == {
        "Bladder stones": "Stones of cystine.",
        "Anaemia: red blood cells break down early, in bouts that can be mild or severe":
            "A change in PKLR breaks an enzyme.",
    }


def test_a_what_each_section_is_list_is_read_the_same_way(tmp_path) -> None:
    """lipidmetabolism 3.0.4 heads its list "What each section is"; a label may hold a colon of its own."""
    readme = _TRAIT_LIST_README.replace("## What each trait is", "## What each section is").replace(
        "- **Gallstones:**", "- **Heart disease and cholesterol: rare strong changes (PCSK9, LPA):** big effects.\n"
                             "- **Gallstones:**")
    (tmp_path / "README.md").write_text(readme, encoding="utf-8")
    assert report_logic.readme_trait_text(tmp_path, ["Gallstones"]) == ["Hard lumps in the gallbladder."]
    assert report_logic.readme_trait_text(
        tmp_path, ["Heart disease and cholesterol: rare strong changes (PCSK9, LPA)"]) == ["Big effects."]
    assert report_logic.readme_trait_text(tmp_path, ["Not a trait"]) == []


def _study_only_rows(flags: list[str]) -> list[dict]:
    rows = [_build_variant({**_summary_row(f"rs{i}", f"GENE{i}", ["C", "T"], state="neutral", direction="neutral", phenotype="1 T copy"),
                            "effect_size": size, "effect_measure": "OR", "effect_allele": "T", "trait_efo_id": "MONDO_0008315",
                            "effect_unit": "odds ratio per copy of the effect allele", "flags": flags}, {})
            for i, size in enumerate((1.26, 1.05))]
    report_logic.apply_effect_bars(rows)
    return rows


def test_a_row_flagged_study_estimate_only_gives_the_study_figure_once_and_nothing_personal() -> None:
    """Cancer risk's pilot asks for "No personal odds" (just-dna-curation's model reviewer, 2026-12-28)."""
    usual, only = _study_only_rows(["tier:B"]), _study_only_rows(["tier:B", "study_estimate_only"])
    assert all(v["effect_bar"] for v in usual) and report_logic.standout_rows(usual)
    assert not any(v["effect_bar"] or v["effect_study"] or v["effect_reported"] for v in only)
    assert report_logic.standout_rows(only) == [] and [v["effect_copies"] for v in only] == [1, 1]
    assert only[0]["measure_note"]["how"] == "1.26× the odds, per copy of T"
    assert usual[0]["measure_note"]["how"] == "Odds, per copy of T"
    table = _render(other_modules=[_module_data(only)]).split("<main", 1)[1]
    assert table.count("1.26× the odds, per copy of T") == 1 and 'class="effect-column"' not in table
    assert "effect-bar-fill" not in table and "What stands out" not in table and "study-only-note" in table
    assert "does not work it out for you." in table


def test_whom_a_module_applies_to_stands_above_its_summary_and_on_its_empty_page(tmp_path) -> None:
    (tmp_path / "README.md").write_text("# M\n\n## Who this applies to\n\nProstate cancer associations in research.\n\n"
                                        "Applies only to people with a prostate.\n\n## Other\n\nx\n")
    said = report_logic.readme_section(tmp_path, report_logic.APPLIES_TO_HEADING)
    assert said == ["Prostate cancer associations in research.", "Applies only to people with a prostate."]
    full = _render(other_modules=[{**_module_data(_study_only_rows([])), "applies_to": said}])
    assert full.index("Applies only to people with a prostate.") < full.index('class="summary-card"')
    empty = _render(other_modules=[{**_module_data([]), "applies_to": said}])
    assert empty.index("Applies only to people with a prostate.") < empty.index('class="no-results"')
    assert "Who this applies to" not in _render(other_modules=[_module_data([])]).split("<main", 1)[1]


def test_a_module_of_one_section_shows_its_title_and_text_above_the_table(tmp_path) -> None:
    """Cancer risk 0.1.0 says of its one section that a result applies only to someone who has a prostate; the page
    left the section's text out, since only a module of several sections got one (2026-12-28)."""
    (tmp_path / "README.md").write_text(_TRAIT_LIST_README, encoding="utf-8")
    rows = [{**_build_variant(_trait_row(f"rs{i}", 0.0, "neutral"), {}), "category": "Gallstones"} for i in (1, 2)]
    one = report_logic.only_section(rows, tmp_path)
    assert one == {"title": "Gallstones", "description": ["Hard lumps in the gallbladder."]}
    html = _render(other_modules=[{**_module_data(rows), "only_section": one}])
    heading, text = html.index('-gallstones">Gallstones</h3>'), html.index("Hard lumps in the gallbladder.")
    assert heading < text < html.index("rs1", text)
    # Several sections, none, or one the README does not describe: no such heading.
    assert report_logic.only_section([rows[0], {**rows[1], "category": "Liver iron"}], tmp_path) is None
    assert report_logic.only_section([{**rows[0], "category": None}], tmp_path) is None
    assert report_logic.only_section([{**rows[0], "category": "Tooth decay"}], tmp_path) is None
    assert report_logic.only_section([], tmp_path) is None


def test_an_ambiguous_trait_entry_shows_nothing(tmp_path) -> None:
    (tmp_path / "README.md").write_text(_TRAIT_LIST_README.replace("- **Liver iron:** iron stored in the liver.\n", ""),
                                        encoding="utf-8")
    # "Liver iron" now matches only "Liver iron (MRI)" loosely: one entry, taken.
    assert report_logic.readme_trait_text(tmp_path, ["Liver iron"]) == ["Iron measured by MRI."]
    two = _TRAIT_LIST_README.replace("- **Gallstones:**", "- **Liver iron (CT):** iron by CT.\n- **Gallstones:**")
    (tmp_path / "README.md").write_text(two.replace("- **Liver iron:** iron stored in the liver.\n", ""), encoding="utf-8")
    assert report_logic.readme_trait_text(tmp_path, ["Liver iron"]) == []


# --- Statin 0.2.0 (the model reviewer, 2026-12-19): an assumed call is not "read", an undecided gene is not "no drug"

def _slco(status: str, evidences: list[str], phenotype: str = "Normal Function") -> dict:
    return {"module_name": "statin_response", "display_name": "Statin Response",
            "genes": [{"gene": "SLCO1B1", "status": status, "phenotype": phenotype if status == "called" else "",
                       "called_conclusions": [f"{phenotype}. Typical exposure."], "rules": [],
                       "sites": [{"evidence": e} for e in evidences]}],
            "members": [{"gene": "SLCO1B1", "evidence": e} for e in evidences]}


@pytest.mark.parametrize(("status", "evidences", "where"), [
    ("called", [EVIDENCE_CALLED, EVIDENCE_RESTORED], "phenotype_calls"),          # partly read: a read result
    ("called", [EVIDENCE_RESTORED] * 35, "inferred_calls"),                       # SIMHIFQTILQ: none listed, all assumed
    ("ambiguous", [EVIDENCE_CALLED, EVIDENCE_RESTORED], "phenotype_undecided"),   # Anton, the partial control
    ("not_assessable", ["no_call"] * 35, "phenotype_undecided"),                  # the missing control
], ids=["partly-read", "all-assumed", "ambiguous", "nothing-read"])
def test_a_combined_result_lands_in_the_summary_by_what_was_read(status, evidences, where) -> None:
    summary = report_logic.build_opening_summary(None, [], [], [_slco(status, evidences)], {}, {})
    lists = {k: summary[k] for k in ("phenotype_calls", "inferred_calls", "phenotype_undecided")}
    assert [k for k, v in lists.items() if v] == [where]
    two = [{**_module_data([_build_variant(_trait_row(r, 0.0, "risk"), {})]), "module_name": name}
           for r, name in (("rs1", "one"), ("rs2", "two"))]  # At a glance opens a report of several sections
    html = " ".join(_render(opening_summary=summary, other_modules=two).split())
    assert "At a glance" in html
    assert "and no drug with a prescribing guideline" not in html
    if evidences == [EVIDENCE_RESTORED] * 35:
        # Anton, 2026-12-22: on a whole-genome file the result is known and shown, with how it was read; it was hidden
        # as "function unknown" from 2026-12-19
        assert "all 35 positions are absent from the file and read as the usual letters, not read directly" in html
        assert "function unknown" not in html and "Normal Function" in html
        # Anton and the model reviewer, 2026-12-23 (statin 0.3.0): it stands under the inferred heading, marked,
        # never under a sentence saying inferred results are left out, and the section table counts it as inferred
        assert "are not listed here" not in html and f"<h3 class=\"summary-heading\">{report_logic.GENE_RESULTS_TITLE}</h3>" not in html
        inferred = html.split('id="glance-inferred"')[1].split("What each section read")[0]
        assert "Normal Function" in inferred and 'class="restored-badge"' in inferred
        assert [(p["read"], p["inferred"]) for p in summary["panels"]] == [(0, 1)]
    if where == "phenotype_calls":
        assert [(p["read"], p["inferred"]) for p in summary["panels"]] == [(1, None)]
        assert 'id="glance-inferred"' not in html
    if where == "phenotype_undecided":
        assert "whether a prescribing guideline applies to you cannot be said from it" in html


def test_a_gene_whose_definition_could_not_be_applied_is_said_apart_from_what_the_file_left_undecided() -> None:
    """Format 0.14: an open position of the module that could not be placed withholds the gene. That is the
    module's fault, not the person's file (the second reader, 2026-12-25)."""
    reason = "*2 may carry any of A,G at rs58973490, which the module gives no place for"
    withheld = _slco("not_assessable", [EVIDENCE_CALLED, EVIDENCE_CALLED])
    withheld["genes"][0]["definition_unread"] = [reason]
    summary = report_logic.build_opening_summary(None, [], [], [withheld], {}, {})
    assert summary["phenotype_undecided"] == []
    assert [(f["gene"], f["reasons"]) for f in summary["phenotype_unapplied"]] == [("SLCO1B1", [reason])]
    two = [{**_module_data([_build_variant(_trait_row(r, 0.0, "risk"), {})]), "module_name": name}
           for r, name in (("rs1", "one"), ("rs2", "two"))]
    html = " ".join(_render(opening_summary=summary, other_modules=two).split())
    assert '<h3 class="summary-heading">Not decided: the module\'s own definition could not be applied</h3>' in html
    assert "the module's own definition of SLCO1B1 could not be applied" in html
    assert "The fault is in the module." in html
    assert '<h3 class="summary-heading">Not decided from your file</h3>' not in html
    assert "cannot be said from it" not in html
    assert "and no drug with a prescribing guideline" not in html
    # The same gene left undecided by the file keeps the file's heading, and the two never share a line.
    by_file = report_logic.build_opening_summary(
        None, [], [], [_slco("not_assessable", ["no_call"] * 3)], {}, {})
    assert by_file["phenotype_unapplied"] == [] and len(by_file["phenotype_undecided"]) == 1
    # The question an assistant gets says whose fault it is.
    gene = {"gene": "SLCO1B1", "status": "not_assessable", "readings": [], "sites": [], "definition_unread": [reason]}
    prompt = report_logic._build_phenotype_ai_prompt("Medicines", gene)
    assert "could not be read from my DNA file" not in prompt
    assert "This is not about my DNA file: the module's own definition of this gene could not be applied" in prompt
    assert reason in prompt


def test_a_strand_unconfirmed_row_marks_and_counts_nothing_on_the_readers_genotype() -> None:
    """Lipid rs28601761 (the model reviewer, 2026-12-19): bolded a letter "the study measured" with no effect shown."""
    v = _build_variant(_effect_row("rs28601761", ["G", "G"], 0.0834, "beta", allele="C",
                                   flags=["tier:A", "strand_unconfirmed"]), {})
    plain = _build_variant(_effect_row("rs2", ["C", "G"], 0.0834, "beta", allele="C"), {})
    assert v["effect_copies"] is None and not any(m["effect"] for m in v["genotype_marks"])
    assert plain["effect_copies"] == 1 and any(m["effect"] for m in plain["genotype_marks"])
    apply_effect_bars([v, plain])
    html = _render(other_modules=[_module_data([v])])
    assert 'class="effect-allele"' not in html.split("<style>")[0] + html.split("</style>")[-1]
    assert "Copies of the version the study measured" not in html


@pytest.mark.parametrize(("genotype", "allele", "settled"), [
    (["A", "T"], "A", True), (["A", "T"], "T", True), (["C", "G"], "G", True),   # one of each mirror letter
    (["T", "T"], "A", False), (["A", "A"], "A", False),                           # 0 or 2: the strand decides
    (["C", "T"], "T", False),                                                     # not mirror letters
])
def test_one_copy_of_each_mirror_letter_is_one_copy_whichever_strand(genotype: list[str], allele: str,
                                                                    settled: bool) -> None:
    """The model reviewer's case on Bones, joints and pain (2026-12-23): reversing the strand turns the study's A into
    T, and a reader with one of each has one copy either way, so the effect is drawn once; the letter stays unmarked."""
    v = _build_variant(_effect_row("rs11000138", genotype, 1.043, "OR", allele=allele,
                                   flags=["tier:A", "strand_unconfirmed"]), {})
    assert v["strand_settled"] is settled
    assert not any(m["effect"] for m in v["genotype_marks"])
    assert report_logic.unmatched_to_reader(v) is not settled
    apply_effect_bars([v])
    if not settled:
        assert v["effect_copies"] is None and not v.get("effect_bar")
        return
    # The bar says why it stands where the key says no bar stands (the lead, 2026-12-24), and so does the key.
    assert v["effect_copies"] == 1 and v["effect_bar"]["text"] == "1.043× the odds, 1 copy whichever strand the study used"
    html = _render(other_modules=[_module_data([v])])
    assert "One copy of the version studied, whichever strand was used" in html
    assert "except at a position read as one copy of each of two mirror letters" in re.sub(r"\s+", " ", html)
    assert 'class="effect-allele"' not in html.split("<style>")[0] + html.split("</style>")[-1]
    assert "cannot be matched to yours" not in html


def test_study_dots_are_scaled_by_their_own_table_and_hover_texts_name_no_field() -> None:
    """Sleep 1.0.12's review, 2026-12-25: one restless legs row set the scale of the insomnia and handedness tables."""
    legs = _build_variant({**_effect_row("rs1", ["T", "T"], 4.72, "OR", unit=None), "category": "Restless legs"}, {})
    small = _build_variant({**_effect_row("rs2", ["T", "T"], 1.30, "OR", unit=None), "category": "Insomnia"}, {})
    apply_effect_bars([legs, small])
    assert legs["effect_study"]["ends"][1] == "4.72" and small["effect_study"]["ends"][1] == "1.30"
    assert legs["effect_study"]["left"] == small["effect_study"]["left"] == 100
    assert "(effect_unit)" in small["effect_missing"]                      # the run manifest keeps the field's name
    assert "(effect_unit)" not in _render(other_modules=[_module_data([legs, small])])


def test_every_reader_of_a_mirror_position_gets_the_same_explanation() -> None:
    """Sleep 1.0.12's review, 2026-12-25: A/A read "could not confirm which strand", A/T beside it "mirror letters"."""
    row = {**_effect_row("rs9", ["A", "A"], 1.2, "OR", allele="A", flags=["strand_unconfirmed"]), "ref": "A", "alts": ["T"]}
    v = _build_variant(row, {})
    apply_effect_bars([v])
    assert "mirror letters" in v["effect_study"]["text"]


@pytest.mark.parametrize("genotype", [["C", "G"], ["G", "C"]])
def test_a_protective_beta_on_a_one_of_each_site_is_drawn_once_with_its_unit(genotype: list[str]) -> None:
    """Bones rs10888692 (the model reviewer, 2026-12-23): C/G read, the study's C, beta -0.0143 per copy, protective."""
    unit = "change in the number of painful body sites per copy of the effect allele"
    v = _build_variant(_effect_row("rs10888692", genotype, -0.0143, "beta", allele="C", direction="protective",
                                   unit=unit, flags=["tier:B", "strand_unconfirmed"]), {})
    apply_effect_bars([v])
    bar = v["effect_bar"]
    assert v["strand_settled"] and v["effect_copies"] == 1 and not any(m["effect"] for m in v["genotype_marks"])
    assert bar["effect"] == pytest.approx(-0.0143) and bar["tone"] == "protective" and bar["model"] == "per_copy"
    assert bar["unit"] == report_logic.short_unit(unit) and bar["text"].endswith(", 1 copy whichever strand the study used")
    assert report_logic._reader_sign(v) == report_logic._variant_sign(0.0, "significant", "protective")


# --- Heritability beside every table (issue 44; the maintainer, 2026-12-20) ------------------------

_HERITABILITY_README = """# Lipids

## How heritable is it

One row per report section.

| Report section | Genes overall (twin or family studies) | Common DNA spots | What it means |
|---|---|---|---|
| LDL cholesterol | about 66 % (adult twins) | not yet found | Moderate to high |
| HDL cholesterol | about 27 % (adult twins) | not yet found | Low to moderate |
| Irritable bowel syndrome (IBS) | about 25 % | about 6 % | Low |

## Limits

| Report section | not | a | heritability row |
"""


@pytest.mark.parametrize(("names", "expected"), [
    (["LDL cholesterol"], "about 66 % (adult twins)"),                 # exact
    (["HDL cholesterol"], "about 27 % (adult twins)"),                 # its own row, never LDL's
    (["irritable bowel syndrome"], "about 25 %"),                      # expansion set aside, case ignored
    (["Triglycerides"], None),                                         # no row: not found, never a neighbour
    (["heritability row"], None),                                      # another section's table is not read
], ids=["exact", "own-row", "expansion", "absent", "other-section"])
def test_each_section_reads_its_own_heritability_row(tmp_path, names, expected) -> None:
    (tmp_path / "README.md").write_text(_HERITABILITY_README, encoding="utf-8")
    h = report_logic.heritability_for(report_logic.readme_heritability(tmp_path), names, only_table=False)
    assert h.get("genes") == expected
    assert h["found"] is (expected is not None)


def test_a_one_table_module_takes_its_only_row_and_a_grouped_one_does_not(tmp_path) -> None:
    """Coronary has one blank category and one README row, "Coronary artery disease"."""
    (tmp_path / "README.md").write_text(
        "## How heritable is it\n\n| Report section | Genes overall | Common DNA spots | What it means |\n|---|---|---|---|\n"
        "| Coronary artery disease | 40 to 60 % | 30 to 36 % | Moderate |\n", encoding="utf-8")
    table = report_logic.readme_heritability(tmp_path)
    assert report_logic.heritability_for(table, ["Coronary"], only_table=True)["genes"] == "40 to 60 %"
    assert report_logic.heritability_for(table, ["Coronary"], only_table=False) == {"found": False}
    assert report_logic.readme_heritability(None) == []


_COMMONNESS_README = """# Bones

## How common is it

Each figure is for the people named beside it.

| Report section | How common | Population | Source |
|---|---|---|---|
| Migraine headaches | 43 in 100 women get it | households in the United States | PMID 18644028 |
| Breaking a hip | 12 in 100 women, from age 50 on | Canada; twice that in Malmö | PMID 21557096, PMID 11095169 |
| Grip (weak) | half at age 80 | Great Britain | a national register, 2015 |
| No figure | | nobody | PMID 1 |

## Limits

| Another table | of | four | cells |
"""


@pytest.mark.parametrize(("names", "common", "pmids", "source"), [
    (["Migraine headaches"], "43 in 100 women get it", ["18644028"], ""),
    (["Breaking a hip"], "12 in 100 women, from age 50 on", ["21557096", "11095169"], ""),
    (["grip"], "half at age 80", [], "a national register, 2015"),   # expansion set aside; a source that is no paper
    (["Back pain"], None, None, None),                                # no row: said as no figure, never a neighbour's
    (["No figure"], None, None, None),                                # an empty cell is no figure
    (["Another table"], None, None, None),
], ids=["one-paper", "two-papers", "no-paper", "absent", "empty-cell", "other-table"])
def test_each_section_reads_how_common_its_condition_is(tmp_path, names, common, pmids, source) -> None:
    """Anton, 2026-12-24: an odds figure beside nothing says little."""
    (tmp_path / "README.md").write_text(_COMMONNESS_README, encoding="utf-8")
    c = report_logic.commonness_for(report_logic.readme_commonness(tmp_path), names, only_table=False)
    assert c["found"] is (common is not None)
    assert (c.get("common"), c.get("pmids"), c.get("source")) == (common, pmids, source)


def test_how_common_a_condition_is_stands_above_its_table_and_only_where_the_module_says_it(tmp_path) -> None:
    (tmp_path / "README.md").write_text(_COMMONNESS_README, encoding="utf-8")
    table = report_logic.readme_commonness(tmp_path)
    page = lambda c: _render(other_modules=[{**_module_data([_build_variant(_trait_row("rs1", 0.0, "risk"), {})]),  # noqa: E731
                                             "commonness": c}])
    html = page(report_logic.commonness_for(table, ["Breaking a hip"], only_table=False))
    label = html.split('data-commonness="found">')[1].split("</div>")[0]
    assert "12 in 100 women, from age 50 on" in label and "Who was counted: Canada; twice that in Malmö." in label
    assert all(f'href="https://pubmed.ncbi.nlm.nih.gov/{i}/"' in label for i in ("21557096", "11095169"))
    assert html.index('data-commonness="found"') < html.index('class="table-shell')
    assert 'data-commonness="missing"' in page(report_logic.commonness_for(table, ["Back pain"], only_table=False))
    # A module with no such table shows no label at all, rather than an absence on every section.
    assert report_logic.commonness_for(report_logic.readme_commonness(None), ["Back pain"], only_table=True) is None
    assert "data-commonness=" not in page(None)


@pytest.mark.parametrize(("genes", "spots", "parts", "none"), [
    ("about 66 %", "about 6 %", ["genes overall about 66 %", "common DNA spots about 6 %"], []),
    ("about 66 %", "not yet found", ["genes overall about 66 %"], ["common DNA spots"]),
    ("Not yet found", "about 6 %", ["common DNA spots about 6 %"], ["genes overall"]),
    ("not yet found", " NOT YET FOUND ", [], ["genes overall", "common DNA spots"]),
    ("not yet found in twins", "", ["genes overall: no estimate available for this trait: in twins"], ["common DNA spots"]),
    ("Not yet found (a study quotes 16 % for any pain)", "about 6 %",
     ["genes overall: no estimate available for this trait (a study quotes 16 % for any pain)", "common DNA spots about 6 %"], []),
    ("not yet found; the nearest measure is 48 to 55 %", "about 6 %",
     ["genes overall: no estimate available for this trait; the nearest measure is 48 to 55 %", "common DNA spots about 6 %"], []),
    ("not yet found for gripping weakly; the nearest is 48 %", "about 6 %",
     ["genes overall: no estimate available for gripping weakly; the nearest is 48 %", "common DNA spots about 6 %"], []),
], ids=["both", "spots-missing", "genes-missing", "neither", "longer-cell-kept", "bracket-kept", "clause-kept", "own-trait-kept"])
def test_a_heritability_cell_with_no_estimate_is_said_as_no_estimate_published(genes, spots, parts, none) -> None:
    """The curator, 2026-12-23: "genes overall not yet found · common DNA spots not yet found" reads as "no genes
    found"; what is missing is a published estimate. Only the contract's exact cell is reworded."""
    w = report_logic.heritability_words({"found": True, "genes": genes, "spots": spots, "meaning": "Low"})
    assert (w["parts"], w["none"], w["meaning"]) == (parts, none, "Low")
    html = _render(other_modules=[{**_module_data([_build_variant(_trait_row("rs1", 0.0, "risk"), {})]),
                                   "heritability": {"found": True, "genes": genes, "spots": spots, "meaning": "Low"}}])
    label = html.split('class="heritability-label" data-heritability="found">')[1].split('<div class="table-shell')[0]
    # one bar per kind of estimate (Anton, 2026-12-24); a kind with no estimate says so beside an empty bar
    assert label.count('class="her-row"') == 2 and "not yet found" not in label.lower()
    for bar in w["bars"]:
        row = label.split(f'data-kind="{bar["name"]}"')[1].split("</div>")[0]
        # an empty bar exactly where the cell gives no figure to draw; the contract's bare cell reads "no estimate published"
        assert bar["text"] in row and ("her-empty" in row) is (bar["low"] is None)
        assert (bar["text"] == report_logic.HERITABILITY_NO_ESTIMATE) is (bar["name"] in none)
        if bar["note"]:
            assert bar["note"] in re.sub(r"&#3[49];", "'", row) or bar["note"].split()[0] in row
    assert report_logic.heritability_words(None)["found"] is False
    assert report_logic.heritability_words({"found": False}) == {"found": False, "parts": [], "none": [], "meaning": ""}


_HERITABILITY_CSV = """category,kind,low,high,status,groups,pmid,note
LDL cholesterol,common_variants,0.2,0.2,found,ldl_lead,111,"from common spots, ""a fifth"", quoted"
LDL cholesterol,twin_or_family,0.4,0.6,found,ldl_lead,222,twins
Triglycerides,,,,unknown,,,no study read yet
Dupuytren's disease,share_of_heritable,0.67,0.67,found,dup_lead,333,a share of what is inherited
Dupuytren's disease,twin,0.8,0.8,found,dup_lead,444,
Dupuytren's disease,twin,0.6,0.7,found,dup_lead2,,a second study
Odd,common_variants,12,12,found,,,a figure that is no share
"""


@pytest.mark.parametrize(("cell", "other_scale"), [
    ("67 % (common spots account for two thirds of the 80 % that is inherited, as the source study quotes)", True),
    ("67 % of what is inherited, not of the differences between people", True),
    ("4.4 % (the share common spots explain, not everything inherited)", False),
    ("about 6 %", False),
])
def test_a_readme_share_of_what_is_inherited_is_never_drawn_on_the_scale_of_the_differences(cell, other_scale) -> None:
    """The module seat's reviewer on Bones, 2026-12-24: Dupuytren's 67 % of what is inherited stood on the same bar as
    the twin 80 % of the differences between people."""
    bar = report_logic.heritability_bar("common DNA spots", "measured from common DNA spots", cell)
    assert (bar["low"] is None) is other_scale and (bar.get("scale") == "inherited") is other_scale
    if other_scale:
        assert bar["text"].startswith("67 % of the inherited part")
    # the twin column is never read this way, whatever it says
    assert report_logic.heritability_bar("genes overall", "twin or family studies", cell)["low"] is not None


@pytest.mark.parametrize(("unit", "short"), [
    ("napping frequency (Never/rarely, Sometimes, Usually), per copy of G", "napping frequency (Never/rarely, Sometimes, Usually)"),
    ("odds ratio per copy, from a meta-analysis", "odds ratio per copy"),
    ("SD units; per copy not stated", "SD units"),
    ("points (pmid-1#q1), per copy", "points"),
    ("eye colour 0 (blue) to 6 (dark brown)", "eye colour 0 (blue) to 6 (dark brown)"),
])
def test_a_short_unit_ends_at_the_first_clause_outside_brackets(unit, short) -> None:
    assert report_logic.short_unit(unit) == short


@pytest.mark.parametrize(("cell", "bound"), [
    ("under 20 %", True),
    ("< 0.2 (one small twin study)", True),
    ("at least 40 %", True),
    ("Less than 10 %; most of the variation is not inherited", True),
    ("20 %", False),
    ("about 20 %", False),
    ("15 to 20 %", False),
])
def test_a_heritability_bound_is_said_in_words_never_drawn_as_a_value(cell, bound) -> None:
    """The module seat's reviewer on Bones, 2026-12-24: "under 20 %" was drawn as an exact 20 % bar."""
    bar = report_logic.heritability_bar("genes overall", "twin or family studies", cell)
    assert (bar["low"] is None) is bound and (bar.get("scale") == "bound") is bound
    if bound:
        assert bar["text"] and bar["text"] in cell


@pytest.mark.parametrize(("cell", "low", "high", "text", "beside"), [
    # The published cell, word for word: "at least" is about who was studied.
    ("62 % (between 55 and 68 %, in 1,137 pairs of Danish twins where at least one had it)", 62, 62, "62 %", "where at least one had it"),
    ("at least 62 % (Danish twins)", None, None, "at least 62 %", "Danish twins"),
    ("62 % at least (Danish twins)", None, None, "at least 62 %", "Danish twins"),
    ("85 % (at most)", None, None, "at most 85 %", "at most"),
    ("85 % (twins, an upper value from twin studies)", None, None, "at most 85 %", "upper value"),
    ("62 % (twins; the lower limit of the interval is 55 %)", 62, 62, "62 %", "lower limit"),
    # Published cells whose later numbers are ages or another measure.
    ("69 % among people aged 35 to 60 (an earlier family study)", 69, 69, "69 %", "among people aged 35 to 60"),
    ("46 % in women, and 17 to 39 % of cases run in families (quoted)", 46, 46, "46 %", "17 to 39 % of cases"),
    ("46 % in women and 57 % in men (a twin study)", 46, 46, "46 %", "in women and 57 % in men"),
    ("70 % in people over 60", 70, 70, "70 %", "in people over 60"),
    ("in 2 studies, 40 %", None, None, "in 2 studies, 40 %", ""),
])
def test_a_heritability_cell_is_its_first_figure_and_a_bound_only_beside_it(cell, low, high, text, beside) -> None:
    """just-dna-curation's model reviewer, Heart and vessels 0.1.6, 2026-12-28: 62 % was shown as "at least 62 %"."""
    bar = report_logic.heritability_bar("genes overall", "twin or family studies", cell)
    assert (bar["low"], bar["high"], bar["text"]) == (low, high, text)
    assert beside in bar["note"]


@pytest.mark.parametrize(("cell", "note"), [
    ("Barrett's oesophagus: about 17 % (a share of the risk, if 1.6 % get it). Gullet cancer: about 12 %",
     "Barrett's oesophagus (a share of the risk, if 1.6 % get it). Gullet cancer: about 12 %"),
    ("bad cholesterol: about 66 % (Chinese adult twins)", "Bad cholesterol (Chinese adult twins)"),
    ("bad cholesterol: about 66 % in adults (twins)", "Bad cholesterol (in adults (twins))"),
    ("bad cholesterol: about 66 %", "Bad cholesterol"),
])
def test_a_named_heritability_figure_keeps_its_brackets_in_pairs(cell, note) -> None:
    """What follows the figure is bracketed once: a sentence after the cell's own bracket left a stray ")" on the
    Gut comparison page (the model reviewer, 2026-12-29)."""
    [bar] = report_logic.heritability_bars("common DNA spots", "measured from common DNA spots", cell)
    assert bar["note"] == note


@pytest.mark.parametrize(("bound", "text"), [("at_most", "at most 20 %"), ("at_least", "at least 20 %"), ("", None)])
def test_a_bound_in_the_heritability_file_is_words_never_a_bar(bound, text) -> None:
    """just-dna-curation's `bound` column (654670471): Bones' twin "under 20 %" is a ceiling, not a measurement."""
    bar = report_logic.estimate_bar({"category": "Fractures", "kind": "twin_or_family", "low": "0.2", "high": "0.2",
                                     "status": "found", "bound": bound, "short": "Breaking a bone, twins, at most 20 %"})
    if text:
        assert bar["low"] is None and bar["scale"] == "bound" and bar["text"] == text
    else:
        assert bar["low"] == bar["high"] == 20.0


def test_the_heritability_file_gives_one_bar_per_line_and_never_a_zero(tmp_path) -> None:
    """just-dna-curation's module seat, 2026-12-24 (115e3734, 654536035): `heritability.csv` holds the figures; a
    section with no figure says which absence it is, and a share of the inherited part never shares the scale."""
    (tmp_path / "README.md").write_text(_HERITABILITY_README, encoding="utf-8")
    (tmp_path / report_logic.HERITABILITY_FILE).write_text(_HERITABILITY_CSV, encoding="utf-8")
    table = report_logic.readme_heritability(tmp_path)
    (tmp_path / "readme_only").mkdir()
    (tmp_path / "readme_only" / "README.md").write_text(_HERITABILITY_README, encoding="utf-8")
    readme_sections = {r["section"] for r in report_logic.readme_heritability(tmp_path / "readme_only")}
    file_sections = {"LDL cholesterol", "Triglycerides", "Dupuytren's disease", "Odd"}
    # every README row stays, every section of the file gets a row, each once
    assert {r["section"] for r in table} == readme_sections | file_sections
    assert len(table) == len({r["section"] for r in table})

    ldl = report_logic.heritability_words(report_logic.heritability_for(table, ["LDL cholesterol"], only_table=False))
    assert [(b["source_kind"], b["low"], b["high"], b["text"]) for b in ldl["bars"]] == [
        ("twin_or_family", 40.0, 60.0, "40 to 60 %"), ("common_variants", 20.0, 20.0, "20 %")]   # twin first
    assert ldl["meaning"]   # the README's prose stays beside the file's figures

    trig = report_logic.heritability_words(report_logic.heritability_for(table, ["Triglycerides"], only_table=False))
    assert [(b["low"], b["text"]) for b in trig["bars"]] == [(None, "not known")]

    dup = report_logic.heritability_words(report_logic.heritability_for(table, ["Dupuytren's disease"], only_table=False))
    assert [b["source_kind"] for b in dup["bars"]] == ["twin", "twin", "share_of_heritable"]
    other_scale = dup["bars"][-1]
    assert other_scale["low"] is None and other_scale["scale"] == "inherited" and "67 %" in other_scale["text"]
    odd = report_logic.heritability_words(report_logic.heritability_for(table, ["Odd"], only_table=False))
    assert odd["bars"][0]["low"] is None   # 12 is not a share from 0 to 1, so it is not drawn

    html = _render(other_modules=[{**_module_data([_build_variant(_trait_row("rs1", 0.0, "risk"), {})]),
                                   "heritability": report_logic.heritability_for(table, ["Dupuytren's disease"], only_table=False)}])
    label = html.split('data-heritability="found">')[1].split('<div class="table-shell')[0]
    rows = label.split('class="her-row"')[1:]
    assert len(rows) == 3
    assert rows[0].count('class="her-fill"') == 1 and "PubMed 444" in rows[0]
    assert "her-bar" not in rows[2] and "her-other-scale" in rows[2]   # words only, no bar, not even an empty one
    assert 'href="https://pubmed.ncbi.nlm.nih.gov/333/"' in rows[2]
    assert report_logic.heritability_estimates(None) == {} and report_logic.heritability_estimates(tmp_path / "none") == {}
    assert all(b["short"] == "" for bars in report_logic.heritability_estimates(tmp_path).values() for b in bars)


def test_one_regions_share_is_words_only_and_a_short_cell_is_printed_beside_its_figure(tmp_path) -> None:
    """just-dna-curation's lead, 171b8462: a fourth kind, `one_region`, shares a scale with nothing, and the optional
    `short` column is what a reader meets beside the bar."""
    (tmp_path / report_logic.HERITABILITY_FILE).write_text(
        "category,kind,low,high,status,groups,pmid,note,short\n"
        "Eye colour,one_region,0.74,0.74,found,eye,555,the OCA2 and HERC2 stretch,one stretch explains most of it\n"
        "Eye colour,twin_or_family,0.9,0.9,found,eye,,,twins\n", encoding="utf-8")
    bars = report_logic.heritability_estimates(tmp_path)["Eye colour"]
    assert [b["source_kind"] for b in bars] == ["twin_or_family", "one_region"]
    region = bars[1]
    assert region["low"] is None and region["scale"] == "region" and region["text"].startswith("74 % of the differences")
    html = _render(other_modules=[{**_module_data([_build_variant(_trait_row("rs1", 0.0, "risk"), {})]),
                                   "heritability": report_logic.heritability_for(
                                       report_logic.readme_heritability(tmp_path), ["Eye colour"], only_table=False)}])
    rows = html.split('data-heritability="found">')[1].split('<div class="table-shell')[0].split('class="her-row"')[1:]
    assert "her-bar" not in rows[1] and "one stretch explains most of it" in rows[1]
    assert "her-fill" in rows[0] and ">twins<" in rows[0]


# The columns the 0.16.0 compiler writes for `heritability.csv` (`module` first, then `HeritabilityRow`'s).
_HERITABILITY_TABLE_SCHEMA = {
    **dict.fromkeys(("module", "category", "trait", "population", "status", "bound", "pmid", "doi", "caption", "note",
                     "kind"), pl.String), "low": pl.Float64, "high": pl.Float64}


def _heritability_table(module_dir: Path, rows: list[dict]) -> None:
    pl.DataFrame([{**dict.fromkeys(_HERITABILITY_TABLE_SCHEMA), "module": "m", **row} for row in rows],
                 schema=_HERITABILITY_TABLE_SCHEMA).write_parquet(module_dir / report_logic.HERITABILITY_TABLE)


def test_the_formats_heritability_table_is_read_and_goes_before_the_old_file(tmp_path) -> None:
    """Format 0.16 (RM648): the facts come as `heritability.parquet` with other words and columns. Read as the old file
    is, its stated figures would vanish from a report without an error."""
    (tmp_path / report_logic.HERITABILITY_FILE).write_text(_HERITABILITY_CSV, encoding="utf-8")
    rows = [
        {"category": "Lipids", "status": "estimated", "trait": "HDL", "kind": "common_variants", "low": 0.0, "high": 0.0,
         "pmid": "NONE", "doi": "10.1101/2024.01.01.24300001", "caption": "a measured zero"},
        {"category": "Lipids", "status": "estimated", "trait": "LDL", "population": "Danish twins",
         "kind": "twin_or_family", "low": 0.655, "high": 0.655, "pmid": "30498476"},
        {"category": "Lipids", "status": "not_estimated", "trait": "Lp(a)", "note": "nobody has published one"},
        {"category": "Acne", "status": "estimated", "kind": "twin_or_family", "low": 0.85, "high": 0.85,
         "bound": "at_most", "pmid": "36922633"},
        {"category": "Blood group", "status": "not_applicable", "note": "A blood group is read, not estimated"},
    ]
    _heritability_table(tmp_path, rows)
    found = report_logic.heritability_estimates(tmp_path)
    assert set(found) == {row["category"] for row in rows}   # nothing of the old file beside it
    twin, zero, absent = found["Lipids"]
    assert (twin["low"], twin["high"], twin["text"], twin["caption"]) == (65.5, 65.5, "65.5 %", "LDL, Danish twins")
    assert (zero["low"], zero["text"], zero["caption"], zero["pmid"]) == (0.0, "0 %", "a measured zero", "")
    assert absent["low"] is None and absent["text"] == report_logic.HERITABILITY_NO_ESTIMATE and absent["caption"] == "Lp(a)"
    (acne,) = found["Acne"]
    assert acne["low"] is None and acne["text"] == "at most 85 %"

    table = report_logic.readme_heritability(tmp_path)
    module = _module_data([_build_variant(_trait_row("rs1", 0.0, "risk"), {})])
    def label(section: str) -> str:
        html = _render(other_modules=[{**module, "heritability": report_logic.heritability_for(table, [section], only_table=False)}])
        return html.split('class="heritability-label"')[1].split('<div class="table-shell')[0]
    drawn = label("Lipids").split('class="her-row"')[1:]
    assert 'style="width: 65.5%"' in drawn[0] and "pubmed.ncbi.nlm.nih.gov/30498476/" in drawn[0]
    # A paper outside PubMed is linked by its DOI, never as PubMed's "NONE"; what was measured stays in the fold.
    assert "https://doi.org/10.1101/2024.01.01.24300001" in drawn[1] and "pubmed" not in drawn[1].lower().replace("not in pubmed", "")
    assert "Measured: HDL." in drawn[1] and 'class="her-fill"' in drawn[1] and "her-empty" not in drawn[1]
    assert "her-empty" in drawn[2]
    plain = label("Blood group")
    assert 'data-heritability="not-applicable"' in plain and "A blood group is read" in plain and "her-bar" not in plain


def test_two_rows_for_one_section_are_ambiguous(tmp_path) -> None:
    (tmp_path / "README.md").write_text(_HERITABILITY_README.replace(
        "| HDL cholesterol |", "| LDL cholesterol (LDL) | about 50 % | x | y |\n| HDL cholesterol |"), encoding="utf-8")
    table = report_logic.readme_heritability(tmp_path)
    assert report_logic.heritability_for(table, ["ldl cholesterol (direct)"], only_table=False) == {"found": False}


@pytest.mark.parametrize("grouped", [True, False], ids=["grouped", "one-table"])
def test_every_table_shows_its_heritability_with_rows_closed(tmp_path, grouped) -> None:
    (tmp_path / "README.md").write_text(_HERITABILITY_README, encoding="utf-8")
    cats = ["LDL cholesterol", "Triglycerides", "LDL cholesterol"] if grouped else ["HDL cholesterol"] * 2
    variants = [_build_variant({**_trait_row(f"rs{i}", 0.0, "risk"), "category": c}, {}) for i, c in enumerate(cats)]
    groups = report_logic.describe_groups(report_logic.group_by_category(variants), tmp_path)
    table = report_logic.readme_heritability(tmp_path)
    module = {**_module_data(variants), "groups": groups,
              "heritability": report_logic.heritability_for(table, [cats[0], "Synthetic"], only_table=True)}
    html = _render(other_modules=[module])
    labels = [(state, rest.split('<div class="table-shell')[0]) for state, rest in
              re.findall(r'class="heritability-label" data-heritability="(\w+)">(.*?)(?=class="heritability-label"|\Z)', html, re.S)]
    tables = html.count('<table')
    assert len(labels) == (2 if grouped else 1) and tables >= len(labels)
    if grouped:
        assert [state for state, _ in labels] == ["found", "missing"]
        assert "about 66 %" in labels[0][1] and "Moderate to high" in labels[0][1]
        # no README row: the module gives no estimate, said as that, never as nothing found
        assert "this module gives no estimate" in labels[1][1] and "%" not in labels[1][1]
        # a cell the README fills with "not yet found" (the curator, 2026-12-23: read as "no genes were found")
        assert "about 66 %" in labels[0][1] and "(adult twins)" in labels[0][1]
        assert 'style="width: 66.0%"' in labels[0][1]                      # the figure drawn, 0 to 100 %
        assert report_logic.HERITABILITY_NO_ESTIMATE in labels[0][1].split('data-kind="common DNA spots"')[1]
        assert "one figure for the whole table" in labels[0][1]                    # the whole trait's, said in the label
        assert "not yet found" not in html
        # The label sits under its heading and before its table, outside any row a reader must open.
        heading = html.index('id="module-synthetic-triglycerides"')
        assert heading < html.index('data-heritability="missing"') < html.index("<table", heading)
    else:
        assert labels[0][0] == "found" and "about 27 %" in labels[0][1]
    assert html.count('class="section-intro heritability-note"') == 1


def test_the_manifest_records_each_tables_heritability(tmp_path) -> None:
    (tmp_path / "README.md").write_text(_HERITABILITY_README, encoding="utf-8")
    variants = [_build_variant({**_trait_row(f"rs{i}", 0.0, "risk"), "category": c}, {})
                for i, c in enumerate(["LDL cholesterol", "Triglycerides"])]
    section = {**_module_data(variants), "groups": report_logic.describe_groups(report_logic.group_by_category(variants), tmp_path)}
    records = run_manifest._label_records("synthetic", section, "heritability")
    assert [(r["table"], r["found"], r.get("genes")) for r in records] == [
        ("LDL cholesterol", True, "about 66 % (adult twins)"), ("Triglycerides", False, None)]


# --- Higher-risk rows red and first, reachable from the summary (issue 46; the maintainer, 2026-12-20) ----

def _risk_row(rsid: str, state: str, priority: str = "", restored: bool = False, weight: float = 0.0) -> dict:
    v = _build_variant({"rsid": rsid, "gene": "F5", "genotype": ["A", "G"], "module": "m", "weight": weight,
                        "state": state, "priority": priority, "phenotype": f"finding {rsid}"}, {})
    v["restored"] = restored
    return v


def test_read_higher_risk_rows_come_first_by_priority_and_inferred_ones_are_never_marked() -> None:
    variants = [_risk_row("rs1", "neutral", "high"), _risk_row("rs2", "risk", "low"),
                _risk_row("rs3", "protective", "high"), _risk_row("rs4", "risk", "high"),
                _risk_row("rs5", "risk", "high", restored=True), _risk_row("rs6", "risk", "medium")]
    risky = report_logic.apply_risk_order(variants, True, "thrombophilia")
    assert [v["rsid"] for v in variants] == ["rs4", "rs6", "rs2", "rs3", "rs1", "rs5"]
    assert [v["rsid"] for v in risky] == ["rs4", "rs6", "rs2"]
    assert not variants[-1]["higher_risk"] and "risk_anchor" not in variants[-1]
    assert len({v["risk_anchor"] for v in risky}) == 3
    # Same rule as the summary card's count: read rows with a negative sign.
    assert len(risky) == sum(1 for v in report_logic._called(variants)
                             if report_logic._variant_sign(v["weight"], v["state"], v.get("direction")) < 0)


def test_a_read_protective_row_is_tinted_green_and_badged_and_an_inferred_one_is_not() -> None:
    """Anton, 2026-12-24: protective rows get what higher-risk rows have in red. Only rows read from the file,
    by the module's own direction; a row is never both."""
    variants = [_risk_row("rs1", "neutral", "high"), _risk_row("rs3", "protective", "high"),
                _risk_row("rs4", "risk", "high"), _risk_row("rs7", "protective", "high", restored=True)]
    for v in variants:
        v["phenotype"] = f"{v['rsid']} finding"
    report_logic.apply_risk_order(variants, True, "thrombophilia")
    assert {v["rsid"] for v in variants if v["lower_risk"]} == {"rs3"}
    assert not any(v["lower_risk"] and v["higher_risk"] for v in variants)
    html = _render(other_modules=[_module_data(variants)])
    rows = {m.group(2): m.group(1) for m in re.finditer(r'<tr class="variant-summary([^"]*)".*?(rs\d) finding', html, re.S)}
    assert "protective-row" in rows["rs3"] and "risk-row" not in rows["rs3"]
    assert "risk-row" in rows["rs4"] and "protective-row" not in rows["rs4"]
    assert "protective-row" not in rows["rs1"] and "protective-row" not in rows["rs7"]
    assert html.count('<span class="protective-badge">Protective</span>') == 1


def _called(**fields: object) -> dict:
    return {"ref": "G", "alt": "A", "GT": "0/1", "GQ": 99, "DP": 40, "AD": [21, 19], "qual": 50.0, "filter": "PASS",
            "PS": None, **fields}


@pytest.mark.parametrize(("fields", "reasons"), [
    ({}, []),
    ({"DP": 14}, ["only 14 reads"]),
    ({"DP": 15}, []),
    ({"GQ": 19}, ["GQ 19"]),
    ({"GQ": 20}, []),
    ({"AD": [31, 9]}, ["only 22% of the reads"]),
    ({"AD": [30, 10]}, []),                      # exactly a quarter is not under a quarter
    ({"GT": "1/1", "AD": [1, 39]}, []),          # one letter twice: no share to judge
    ({"GT": "1|2", "alt": "A|T", "AD": [0, 36, 4]}, ["only 10% of the reads"]),
    ({"DP": 8, "GQ": 5, "AD": [7, 1]}, ["only 8 reads", "GQ 5", "only 12% of the reads"]),
    ({"filter": "VQSRTrancheSNP99.90to100.00", "DP": 9}, ["low quality (VQSRTrancheSNP99.90to100.00)", "only 9 reads"]),
    ({"filter": "."}, []),                       # no filter was applied: nothing said, so nothing low
    ({"filter": None}, []),
    ({"DP": None, "GQ": None, "AD": None}, []),  # a field the file does not state is unknown, never low
], ids=["fine", "few-reads", "depth-at-limit", "low-gq", "gq-at-limit", "uneven", "share-at-limit", "hom", "two-alts",
        "all-three", "failed-filter", "no-filter-applied", "filter-unstated", "unstated"])
def test_a_reading_is_weak_only_for_what_the_caller_states(fields: dict, reasons: list[str]) -> None:
    """Anton, 2026-12-24: the caller's confidence must be shown. One reason per fact, in order, none for a gap."""
    got = report_logic.caller_confidence(_called(**fields))
    assert got is not None and len(got["weak"]) == len(reasons)
    assert all(want in said for want, said in zip(reasons, got["weak"]))


def test_a_result_the_module_marks_for_one_sex_says_so_in_its_badge_and_chip() -> None:
    """The model reviewer, 2026-12-29: one copy at a dog's SLC3A1 matters in males, and a female's page said "Higher
    risk". The row stays marked and counted; only the module's own mark changes the words."""
    marks = {"rs1": ["tier:A", "males_only"], "rs2": ["females_only"], "rs3": ["tier:A"], "rs4": ["males_only", "females_only"]}
    rows = [_build_variant(_effect_row(r, ["G", "T"], None, None, flags=f) | {"phenotype": "Bladder stones"}, {}) for r, f in marks.items()]
    module = _module_data(rows)
    module["risk_rows"] = report_logic.apply_risk_order(rows, True, "synthetic")
    assert len(module["risk_rows"]) == 4
    html = _render(other_modules=[module])
    said = re.findall(r'<span class="risk-badge">([^<]*)</span>', html)
    assert sorted(said) == ["Higher risk", "Higher risk", "Higher risk in females", "Higher risk in males"]
    assert re.findall(r"<small>(in (?:fe)?males)</small></a>", html) == ["in males", "in females"]
    assert "matters in males only" in html


@pytest.mark.parametrize(("sex", "flag", "genotype", "chrom", "badge"), [
    ("male", "males_only", ["G", "T"], "10", "Higher risk"),
    ("female", "males_only", ["G", "T"], "10", "Carrier: matters for children"),
    ("male", "females_only", ["G", "T"], "10", "Carrier: matters for children"),
    ("", "males_only", ["G", "T"], "10", "Higher risk in males"),
    ("male", "females_only", ["T", "T"], "chrM", None),     # a man passes no mitochondrial DNA on
], ids=["same-sex", "other-sex", "other-sex-man", "unknown-sex", "mitochondrial"])
def test_a_result_for_one_sex_is_red_only_in_that_sex(sex, flag, genotype, chrom, badge) -> None:
    """Anton, 2026-12-29: "we show as red only the sex matches, otherwise it is just carrier for kids risks"."""
    row = _build_variant(_effect_row("rs1", genotype, 1.8, "OR", unit="per copy", flags=["tier:S", flag])
                         | {"phenotype": "Bladder stones", "chrom": chrom, "effect_allele": "T", "direction": "risk"}, {})
    assert report_logic._reader_sign(row) < 0
    report_logic.apply_sample_sex([row], sex)
    module = _module_data([row])
    module["risk_rows"] = report_logic.apply_risk_order([row], True, "synthetic")
    apply_effect_bars([row])
    red = badge is not None and badge.startswith("Higher risk")
    assert bool(module["risk_rows"]) == red == (row["effect_bar"] is not None) == (report_logic._reader_sign(row) < 0)
    assert bool(report_logic.standout_rows([row])) == red
    glance = report_logic.build_opening_summary(None, [module], [], [], {}, {})
    assert bool(glance["strong"]) == red
    html = _render(other_modules=[module])
    assert re.findall(r'<span class="(?:risk|carrier)-badge"[^>]*>([^<]*)</span>', html) == ([badge] if badge else [])
    assert ("Matters in" in html) == (not red)


def test_a_study_only_result_for_one_sex_stays_plain_in_it_and_is_a_carrier_result_in_the_other() -> None:
    """Prostate cancer's places: no red and no ranking for a man, and a woman is told only what she can pass on."""
    def row(genotype: list[str]) -> dict:
        return _build_variant(_effect_row("rs1", genotype, 1.8, "OR", unit="per copy",
                                          flags=["tier:B", "study_estimate_only", "males_only"])
                              | {"effect_allele": "T", "direction": "neutral", "state": "neutral"}, {})
    for sex, genotype, carrier in (("male", ["G", "T"], False), ("female", ["G", "T"], True), ("female", ["G", "G"], False)):
        v = row(genotype)
        report_logic.apply_sample_sex([v], sex)
        assert report_logic.apply_risk_order([v], True, "m") == [] and v["carrier"] is carrier


def test_the_caller_numbers_name_each_letter_and_an_inferred_genotype_has_none() -> None:
    got = report_logic.caller_confidence(_called(GT="1|2", alt="A|T", AD=[0, 36, 4], PS=1234))
    assert got["reads_per_letter"] == [{"letter": "G", "reads": 0}, {"letter": "A", "reads": 36}, {"letter": "T", "reads": 4}]
    assert got["phased"] is True and got["phase_set"] == 1234 and got["minor_share"] == 0.1
    assert report_logic.caller_confidence(_called(**{report_logic.EVIDENCE_COLUMN: report_logic.EVIDENCE_RESTORED})) is None
    assert report_logic.caller_confidence({"ref": "G"}) is None


def test_a_weak_reading_is_marked_in_the_row_and_its_numbers_sit_in_the_details() -> None:
    weak = _build_variant({**_effect_row("rs1", ["G", "A"], 1.3, "OR", unit="per copy"), **_called(DP=9, AD=[8, 1])}, {})
    fine = _build_variant({**_effect_row("rs2", ["G", "A"], 1.3, "OR", unit="per copy"), **_called()}, {})
    assert len(weak["caller"]["weak"]) == 2 and fine["caller"]["weak"] == []
    apply_effect_bars([weak, fine])
    html = _render(other_modules=[_module_data([weak, fine])])
    assert html.count('class="weak-call"') == 1 and html.count("An uncertain reading: only 9 reads") == html.count("An uncertain reading of the DNA here: only 9 reads") == 1  # the mark's hint, the details
    assert html.count('<tr class="caller-row">') == 2
    assert "G: 21, A: 19, the rarer letter in 48% of them" in html and "G: 8, A: 1, the rarer letter in 11% of them" in html
    # a field the file does not state shows nothing, never a zero or "not recorded"
    bare = _build_variant({**_effect_row("rs3", ["G", "A"], 1.3, "OR", unit="per copy"), **_called(GQ=None, qual=None)}, {})
    apply_effect_bars([bare])
    line = re.search(r'<ul class="caller-list">(.*?)</ul>', _render(other_modules=[_module_data([bare])]), re.S).group(1)
    assert "40 reads here" in line and "confidence in the letters" not in line and "call quality" not in line and "not recorded" not in line
    # the parts are markup, never a tag shown as text (sleep 1.0.9's 332 rows showed "<span title=...>")
    assert "&lt;" not in line and '<span title="How many sequencing reads' in line
    full = re.search(r'<ul class="caller-list">(.*?)</ul>', html, re.S).group(1)
    assert "&lt;" not in full and full.count("<span title=") >= 4 and " · " in full


def test_a_trait_module_marks_nothing() -> None:
    variants = [_risk_row("rs1", "risk"), _risk_row("rs2", "neutral")]
    assert report_logic.apply_risk_order(variants, False, "m") == []
    assert not any(v["higher_risk"] for v in variants)


_REVEAL_DOM_JS = r"""
const input = JSON.parse(require("fs").readFileSync(0, "utf8"));
const fold = { open: false, parentElement: null };
fold.closest = () => null;
function previewRow(cls) { const c = new Set(cls); return { hasAttribute: a => a === "data-preview-row",
    classList: { remove: x => c.delete(x), contains: x => c.has(x) } }; }
const row = previewRow(input.classes);
Object.assign(row, { closest: s => input.in_fold ? fold : null,
              scrollIntoView: () => {}, focused: false, focus: function() { this.focused = true; } });
// The table: one row in the preview, one still past it, then the row the link opens.
const tbody = { id: "t", children: [previewRow([]), previewRow(["preview-overflow"]), row] };
row.parentElement = tbody;
const status = { innerHTML: "Showing first 1 of 3 rows" };
global.window = { addEventListener: () => {} };
global.history = { replaceState: () => {} };
global.document = { addEventListener: () => {}, querySelector: () => null,
    getElementById: id => id === input.id ? row : id === "tStatus" ? status : null };
eval(input.script);
let prevented = false;
revealRow({ preventDefault: () => { prevented = true; } }, input.id);
console.log(JSON.stringify({ hidden: row.classList.contains("preview-overflow"), open: fold.open, focused: row.focused,
                             prevented, status: status.innerHTML }));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node to run the report's script")
def test_every_counted_higher_risk_row_is_listed_linked_and_reachable_past_the_preview() -> None:
    n = report_logic.TABLE_PREVIEW_ROWS + 3
    variants = [_risk_row(f"rs{i}", "risk", "high") for i in range(n)] + [_risk_row("rs99", "neutral")]
    directional = report_logic.apply_directionality(variants)
    risky = report_logic.apply_risk_order(variants, directional, "thrombophilia")
    module = _module_data(variants)
    module["summary"].update(total_negative=len(risky), directional=True)
    module["risk_rows"] = risky
    html = _render(other_modules=[module])
    listed = re.findall(r'<a href="#(risk-thrombophilia-\d+)" onclick="revealRow', html)
    assert listed == [v["risk_anchor"] for v in risky] and len(listed) == n
    for v in risky:  # each listed row exists, is red, focusable and badged
        row = re.search(rf'<tr class="([^"]*)" id="{v["risk_anchor"]}" tabindex="-1"', html)
        assert row and "risk-row" in row.group(1)
    assert html.count('<span class="risk-badge">Higher risk</span>') == n
    last = re.search(rf'<tr class="([^"]*)" id="{risky[-1]["risk_anchor"]}"', html).group(1)
    assert "preview-overflow" in last  # past the preview: only the script brings it into view
    # The list says its own count (the card's count boxes are gone: Anton's call A, 2026-12-21).
    assert f'id="module-synthetic-risk" aria-label="Higher-risk results read from your file"><p>Higher-risk results read from your file ({n})</p>' in html
    script = next(s for s in re.findall(r"<script>(.*?)</script>", html, re.S) if "revealRow" in s)
    payload = json.dumps({"script": script, "id": risky[-1]["risk_anchor"], "classes": ["variant-summary", "risk-row", "preview-overflow"], "in_fold": True})
    run = subprocess.run(["node", "-e", _REVEAL_DOM_JS], input=payload, capture_output=True, text=True)
    assert run.returncode == 0, run.stderr[-2000:]
    # The table's status counts the opened row: it said "Showing first 10" over row 12.
    assert json.loads(run.stdout) == {"hidden": False, "open": True, "focused": True, "prevented": True,
                                      "status": "Showing <strong>2</strong> of 3 rows"}


# --- A carrier estimate is drawn for the reader's own genotype, in words (issue 47; the maintainer, 2026-12-20) ---

@pytest.mark.parametrize(("unit", "genotype", "drawn", "text"), [
    ("odds ratio per carrier of one copy (heterozygotes), against non-carriers", ["C", "T"], 1.0,
     "4.22× the odds for carriers of one copy, like you"),
    ("odds ratio for carriers vs non-carriers", ["T", "T"], 1.0, "4.22× the odds for carriers, like you"),
    ("odds ratio for carriers vs non-carriers", ["C", "C"], 0.0, "You carry no T: the study's 4.22× the odds is for carriers"),
    ("odds ratio per carrier of one copy (heterozygotes), against non-carriers", ["T", "T"], None, None),
], ids=["heterozygote-estimate", "carrier-homozygote", "non-carrier", "other-genotype"])
def test_a_genotype_level_estimate_is_drawn_for_the_readers_genotype_never_per_copy(unit, genotype, drawn, text) -> None:
    """Factor V Leiden in thrombophilia 3.0.1: the study's OR 4.22 for heterozygotes, against non-carriers, showed as
    "OR 4.22 as reported", the module's strongest finding with no picture (Anton, 2026-12-20)."""
    v = _build_variant(_effect_row("rs6025", genotype, 4.22, "OR", unit=unit), {})
    other = _build_variant(_effect_row("rs9", ["C", "T"], 1.5, "OR"), {})  # per copy: its two-copy reach is 2 ln 1.5
    apply_effect_bars([v, other])
    if drawn is None:
        assert v["effect_bar"] is None and "not your genotype" in v["effect_missing"]
        assert v["effect_study"]["kind"] == "dot" and "another genotype" in v["effect_study"]["text"]
        return
    bar = v["effect_bar"]
    assert bar["model"] == "genotype" and bar["text"] == text and "OR" not in bar["text"]
    # Never multiplied: the reader's figure is 4.22 whatever the copies; the table's edge is the largest reach.
    assert bar["offset"] == pytest.approx(drawn * math.log(4.22) / max(math.log(4.22), 2 * math.log(1.5)))
    html = _render(other_modules=[_module_data([v, other])])
    assert 'for carriers" is the study' in html and "as reported" not in html


def test_the_details_name_a_ratio_in_words() -> None:
    v = _build_variant(_effect_row("rs1", ["C", "T"], 4.22, "OR", unit=None), {})
    apply_effect_bars([v])
    assert v["effect_study"]["raw"] == "4.22× the odds" and v["effect_measure_words"] == "odds ratio (OR)"
    assert report_logic.ratio_words("HR") == report_logic.ratio_words("RR") == "the risk"


# --- drug_response 0.1.0 presentation (the model reviewer, 2026-12-20) ---------------------------------------------

def _drug_candidate(context: str, middle: str) -> dict:
    return {"haplotype_a": "*1", "haplotype_b": "*17", "phenotype": "Rapid Metabolizer", "not_assessable": False,
            "conclusion": f"Clopidogrel arrives switched off. You carry a faster version. {middle} "
                          f"This test reads five places."}


def test_a_called_result_drops_the_panel_restatement_and_says_shared_sentences_once() -> None:
    panel_line = {"haplotype_a": "*1", "haplotype_b": "*17", "phenotype": "Rapid Metabolizer", "not_assessable": False,
                  "conclusion": "CYP2C19 *1/*17: Rapid Metabolizer"}
    rows = [panel_line, _drug_candidate("ACS", "For a heart attack the advice is 75 mg."),
            _drug_candidate("NVI", "After a stroke the guideline gives no advice.")]
    texts = report_logic.called_conclusions(rows, "CYP2C19")
    assert not any(t.startswith("CYP2C19 *1/*17") for t in texts) and len(texts) == 2
    parts = report_logic.factor_conclusions(texts)
    assert parts["lead"] == ["Clopidogrel arrives switched off. You carry a faster version."]
    assert parts["own"] == ["For a heart attack the advice is 75 mg.", "After a stroke the guideline gives no advice."]
    assert parts["tail"] == ["This test reads five places."]
    # Every sentence survives exactly once: nothing a reader needs is dropped by the factoring.
    said = " ".join(parts["lead"] + parts["own"] + parts["tail"])
    assert all(s in said for t in texts for s in report_logic._SENTENCE_SPLIT.split(t))
    assert report_logic.factor_conclusions(texts[:1]) == {"lead": [], "own": texts[:1], "tail": []}


@pytest.mark.parametrize(("code", "words"), [
    ("CVI ACS PCI", "heart attack or unstable chest pain (ACS)"),
    ("CVI non-ACS non-PCI", "neither a heart attack nor a procedure on a heart artery"),
    ("NVI", "stroke or mini-stroke"),
    ("something new", None),
])
def test_a_clinical_context_code_is_said_in_words_without_the_code(code, words) -> None:
    text = report_logic.clinical_context_words(code)
    if words is None:
        assert text == code
    else:
        assert words in text and "CPIC" not in text and code not in text


def test_a_result_is_headed_by_the_module_s_plain_line_only_where_every_pair_agrees_on_it() -> None:
    pair = lambda line, held=False: {"conclusion_concise": line, "not_assessable": held}
    assert report_logic.plain_result([pair("Switched on less than usual."), pair(None)]) == "Switched on less than usual"
    assert report_logic.plain_result([pair("Less"), pair("Much less")]) == ""
    assert report_logic.plain_result([pair("Less"), pair("Much less", held=True)]) == "Less"
    assert report_logic.plain_result([pair("x" * 200)]) == "" and report_logic.plain_result([]) == ""


def test_the_assistant_question_names_no_empty_list_and_repeats_no_sentence() -> None:
    withheld = {"gene": "CYP2C19", "status": "not_assessable", "readings": [], "sites": [
        {"rsid": "rs4244285", "chrom": "10", "start": 94781859, "ref": "G", "observed": None, "evidence": "no_call",
         "dropped": {"qual": 12.4}}]}
    prompt = report_logic._build_phenotype_ai_prompt("Medicines", withheld)
    assert "could not be read from my DNA file" in prompt and "possible results" not in prompt
    assert "reference G): read too weakly to use" in prompt
    fits = {**withheld, "readings": [{"phenotype": "A", "conclusions": []}, {"phenotype": "B", "conclusions": []}]}
    assert "possible results: A; B" in report_logic._build_phenotype_ai_prompt("Medicines", fits)
    shared = "This test reads five places."
    called = {"gene": "CYP2C19", "status": "called", "phenotype": "P", "sites": [], "readings": [
        {"phenotype": "P", "conclusions": [f"For a stroke use another drug. {shared}", f"For a heart attack use another drug. {shared}"]}]}
    prompt = report_logic._build_phenotype_ai_prompt("Medicines", called)
    assert prompt.count(shared) == 1 and "For a stroke" in prompt and "For a heart attack" in prompt


def test_a_result_for_several_medicines_names_each_of_them_whatever_their_order() -> None:
    """drug_response 0.2.0: of two people with one result, one read of citalopram only and the other of clopidogrel only."""
    rows = [{"drug": "clopidogrel", "clinical_context": c, "concise": "Clopidogrel switched on: usual or more"} for c in ("ACS", "NVI")]
    rows += [{"drug": d, "concise": f"{d.capitalize()} cleared faster than usual."} for d in ("omeprazole", "citalopram")]
    line = "Citalopram and omeprazole cleared faster than usual; clopidogrel switched on: usual or more"
    assert report_logic.medicines_line(rows) == report_logic.medicines_line(rows[::-1]) == line
    assert report_logic.medicines_line(rows[:2]) == "" and report_logic.medicines_line([]) == ""      # one medicine: its own line
    other = [*rows[:1], {"drug": "warfarin", "concise": "A lower dose is usual"}, {"drug": "aspirin", "concise": None}]
    assert report_logic.medicines_line(other) == "Clopidogrel switched on: usual or more; warfarin: A lower dose is usual"


def test_a_pair_repeated_by_drug_rows_is_listed_once() -> None:
    rows = [{**_drug_candidate("x", "A."), "conclusion": f"c{i}"} for i in range(3)]
    readings = report_logic.phenotype_readings(rows)
    assert readings[0]["diplotypes"] == ["*1/*17"]


@pytest.mark.parametrize(("value", "shown"), [(1.05, "1.05"), (1.025, "1.025"), (1.02532, "1.03"), (1.1025, "1.1"), (0.995, "0.995"), (1.004, "1.004"),
                                              (4.22, "4.22"), (11.45, "11"), (0.5476, "0.548")])
def test_a_ratio_in_the_bar_keeps_two_decimals_and_its_side_of_one(value, shown) -> None:
    """eyes_ears 0.2.0 rs612969: the Finding said 1.05, the bar 1.1 (the model reviewer, 2026-12-20)."""
    assert report_logic._ratio_number(value) == shown


def test_a_long_genotype_wraps_in_its_cell() -> None:
    v = _build_variant({"rsid": "rs71900142", "gene": "G", "genotype": ["ACGTACGTACGTACGTACGT", "ACGTACGTACGTACGTACGT"],
                        "module": "m"}, {})
    html = _render(other_modules=[_module_data([v])])
    assert '<td class="genotype-cell" data-label="Your genotype">' in html and "td.genotype-cell { white-space: normal; overflow-wrap: anywhere; }" in html


# --- A report of several sections is tabbed (Anton, 2026-12-20) ---------------------------------------------------

def _two_module_report() -> str:
    a = {**_module_data([_build_variant(_trait_row("rs1", 0.0, "risk"), {})]), "module_name": "alpha", "display_name": "Alpha"}
    b = {**_module_data([_build_variant(_trait_row("rs2", 0.0, "risk"), {})]), "module_name": "beta", "display_name": "Beta"}
    return _render(other_modules=[a, b])


def test_a_multi_section_report_marks_its_tabs_and_a_single_one_does_not() -> None:
    html = _two_module_report()
    assert '<main class="report-main" data-tabbed>' in html
    assert 'id="module-alpha" data-tab-label="Alpha"' in html and 'id="module-beta" data-tab-label="Beta"' in html
    assert 'id="about" data-tab="overview"' in html  # technical needs module provenance, absent here
    single = _render(other_modules=[_module_data([_build_variant(_trait_row("rs1", 0.0, "risk"), {})])])
    assert '<main class="report-main">' in single and '<main class="report-main" data-tabbed>' not in single


_TABS_DOM_JS = r"""
const input = JSON.parse(require("fs").readFileSync(0, "utf8"));
function el(tag, attrs) {
    const e = {tagName: tag, attrs: Object.assign({}, attrs || {}), children: [], hidden: false, parent: null,
        classList: {s: new Set(), add(c) { this.s.add(c); }, contains(c) { return this.s.has(c); },
            toggle(c, on) { if (on) this.s.add(c); else this.s.delete(c); }},
        listeners: {}, get id() { return this.attrs.id || ""; },
        hasAttribute(n) { return n in this.attrs; }, getAttribute(n) { return n in this.attrs ? this.attrs[n] : null; },
        setAttribute(n, v) { this.attrs[n] = String(v); }, addEventListener(k, f) { this.listeners[k] = f; },
        appendChild(c) { c.parent = this; this.children.push(c); }, insertBefore(c) { c.parent = this; this.children.unshift(c); },
        contains(x) { while (x) { if (x === this) return true; x = x.parent; } return false; },
        querySelector() { return null; },
        querySelectorAll(sel) { const out = []; const walk = n => n.children.forEach(c => { if (c.className === "report-tab") out.push(c); walk(c); }); walk(this); return out; },
        offsetTop: 0, offsetHeight: input.barHeight || 40, style: {setProperty() {}}};
    return e;
}
const main = el("main", {"data-tabbed": ""});
main.classList.add("report-main");
const ids = {};
input.sections.forEach(function(s) {
    const sec = el("section", s.attrs); main.appendChild(sec); ids[s.attrs.id] = sec;
    (s.rows || []).forEach(function(r) { const row = el("tr", {id: r}); sec.appendChild(row); ids[r] = row; });
});
global.location = {hash: input.hash || ""};
global.history = {replaceState: () => {}};
global.window = {addEventListener: () => {}, scrollTo: () => {}, innerHeight: input.windowHeight};
global.document = {
    querySelector: sel => sel === "main.report-main[data-tabbed]" ? main : null,
    getElementById: id => ids[id] || null, createElement: tag => el(tag), addEventListener: () => {},
};
eval(input.script);
setupReportTabs();
const shown = () => main.children.filter(c => c.tagName === "section" && !c.hidden).map(c => c.id);
const out = {tabs: main.children[0].children.map(b => b.textContent), first: shown(), tall: main.children[0].classList.contains("tall")};
const row = ids[input.row]; row.classList = {remove: () => {}, contains: () => false}; row.closest = () => null; row.scrollIntoView = () => {}; row.focus = () => {};
revealRow({preventDefault: () => {}}, input.row);
out.afterReveal = shown();
console.log(JSON.stringify(out));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node to run the report's script")
def test_the_tabs_open_on_the_overview_and_a_risk_link_opens_its_modules_tab() -> None:
    html = _two_module_report()
    script = next(s for s in re.findall(r"<script>(.*?)</script>", html, re.S) if "setupReportTabs" in s)
    sections = [{"attrs": {"id": "summary", "data-tab": "overview"}},
                {"attrs": {"id": "module-alpha", "data-tab-label": "Alpha"}},
                {"attrs": {"id": "module-beta", "data-tab-label": "Beta"}, "rows": ["risk-beta-1"]},
                {"attrs": {"id": "technical", "data-tab": "overview"}}]
    payload = json.dumps({"script": script, "sections": sections, "row": "risk-beta-1"})
    run = subprocess.run(["node", "-e", _TABS_DOM_JS], input=payload, capture_output=True, text=True)
    assert run.returncode == 0, run.stderr[-2000:]
    out = json.loads(run.stdout)
    assert out["tabs"] == ["Overview", "Alpha", "Beta"]
    assert out["first"] == ["summary", "technical"]       # the overview: its sections at the top and the bottom
    assert out["afterReveal"] == ["module-beta"]          # a link to a row opens that module's tab


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node to run the report's script")
def test_sections_of_one_label_share_one_tab() -> None:
    """A comparison writes Drug Response once per person, each section with its person's heading and the shared tab
    label: one tab opens all of them, not one tab each (the seven-person cohort, 2026-12-22)."""
    html = _two_module_report()
    script = next(s for s in re.findall(r"<script>(.*?)</script>", html, re.S) if "setupReportTabs" in s)
    sections = [{"attrs": {"id": "summary", "data-tab": "overview"}},
                {"attrs": {"id": "module-alpha", "data-tab-label": "Alpha"}},
                {"attrs": {"id": "module-pgx-0", "data-tab-label": "Drug Response"}},
                {"attrs": {"id": "module-pgx-1", "data-tab-label": "Drug Response"}, "rows": ["risk-pgx-1"]}]
    payload = json.dumps({"script": script, "sections": sections, "row": "risk-pgx-1"})
    run = subprocess.run(["node", "-e", _TABS_DOM_JS], input=payload, capture_output=True, text=True)
    assert run.returncode == 0, run.stderr[-2000:]
    out = json.loads(run.stdout)
    assert out["tabs"] == ["Overview", "Alpha", "Drug Response"]
    assert out["afterReveal"] == ["module-pgx-0", "module-pgx-1"]    # a row in the second opens both, as one tab


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node to run the report's script")
@pytest.mark.parametrize("bar, window, tall", [(183, 1080, False), (225, 900, False), (264, 900, True), (307, 700, True)])
def test_a_tab_bar_over_a_quarter_of_the_window_scrolls_away(bar, window, tall) -> None:
    """The larger tabs (Anton, 2026-12-25) must not pin a bar that takes the reading room he asked for on 2026-12-22."""
    html = _two_module_report()
    script = next(s for s in re.findall(r"<script>(.*?)</script>", html, re.S) if "setupReportTabs" in s)
    sections = [{"attrs": {"id": "summary", "data-tab": "overview"}},
                {"attrs": {"id": "module-alpha", "data-tab-label": "Alpha"}},
                {"attrs": {"id": "module-beta", "data-tab-label": "Beta"}, "rows": ["risk-beta-1"]}]
    payload = json.dumps({"script": script, "sections": sections, "row": "risk-beta-1", "barHeight": bar, "windowHeight": window})
    run = subprocess.run(["node", "-e", _TABS_DOM_JS], input=payload, capture_output=True, text=True)
    assert run.returncode == 0, run.stderr[-2000:]
    assert json.loads(run.stdout)["tall"] is tall
    assert ".report-tabs:not(.tall) { position: sticky;" in html


_PHONE_TABLES_JS = r"""
const input = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const cell = (c) => { const attrs = {}; return {colSpan: c.span || 1, rowSpan: c.rows || 1, textContent: c.text || '', attrs,
  hasAttribute: (k) => k in attrs, setAttribute: (k, v) => { attrs[k] = v; }, querySelector: () => null}; };
const tables = input.tables.map(t => { const classes = new Set(t.classes);
  return {classes, classList: {add: (c) => classes.add(c)},
    tHead: t.head ? {rows: t.head.map(r => ({cells: r.map(cell)}))} : null,
    tBodies: [{rows: t.body.map(r => ({cells: r.map(cell)}))}]}; });
global.document = {addEventListener: () => {}, getElementById: () => null,
  querySelectorAll: (sel) => sel.startsWith('table.ui:not') ? tables.filter(t => t.classes.has('ui') && !t.classes.has('variants') && !t.classes.has('detail-table')) : []};
global.window = {addEventListener: () => {}, location: {hash: ''}};
eval(input.script);
labelPhoneTables();
console.log(JSON.stringify(tables.map(t => ({cards: t.classes.has('phone-cards'),
  labels: t.tBodies[0].rows.map(r => r.cells.map(c => c.attrs['data-label'] ?? null)),
  empty: t.tBodies[0].rows.map(r => r.cells.map(c => 'data-empty' in c.attrs))}))));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node to run the report's script")
def test_on_a_phone_every_other_table_names_each_cell_after_its_column() -> None:
    """Below 600 px a table that is not a variant table reads as cards, each cell labelled from its header: the summary
    panels and the comparison's overview were 760 to 1,100 px wide on a 390 px phone (Anton, 2026-12-22)."""
    html = _two_module_report()
    script = next(s for s in re.findall(r"<script>(.*?)</script>", html, re.S) if "labelPhoneTables" in s)
    tables = [
        {"classes": ["ui", "summary-panels"],
         "head": [[{"text": "Section", "rows": 2}, {"text": "Read", "span": 2}], [{"text": " Anton "}, {"text": "Livia"}]],
         "body": [[{"text": "Coronary"}, {"text": "3"}, {"text": " "}], [{"text": "note", "span": 3}]]},
        {"classes": ["ui", "variants"], "head": [[{"text": "Gene"}]], "body": [[{"text": "APOE"}]]},
        {"classes": ["ui", "plain"], "head": None, "body": [[{"text": "x"}]]},
    ]
    payload = json.dumps({"script": script, "tables": tables})
    run = subprocess.run(["node", "-e", _PHONE_TABLES_JS], input=payload, capture_output=True, text=True)
    assert run.returncode == 0, run.stderr[-2000:]
    summary, variants, headless = json.loads(run.stdout)
    # the lowest header cell over each column, merged cells counted; a full-width cell keeps none
    # an empty cell is no line of its card (a study with no population read "POPULATION" and nothing, 2026-12-24)
    assert summary == {"cards": True, "labels": [["Section", "Anton", "Livia"], [None]],
                       "empty": [[False, False, True], [False]]}
    assert variants == {"cards": False, "labels": [[None]], "empty": [[False]]}           # variant tables have their own cards
    assert headless == {"cards": False, "labels": [[None]], "empty": [[False]]}


@pytest.mark.parametrize(("flags", "shown"), [
    (["tier:B", "also_in:gut_liver_teeth"], f"evidence tier B (module's scale); also in the module {report_logic.get_module_display_name('gut_liver_teeth')}"),
    (["locus_overlap:rs34232196"], "shares its stretch of DNA with the variant rs34232196"),
    (["weak_evidence", "selection_on_same_data"], "evidence for this finding is limited; the same people were used to "
                                                  "select the variant and estimate its effect, so the estimate may be too large"),
    (["overlapping_signal"], "nearby variants may reflect the same signal, so do not add their effects"),
    (["ancestry_specific:AFR"], "the evidence for this finding is specific to people of African ancestry"),
    (["ancestry_specific:AFR,EAS"], "the evidence for this finding is specific to people of African or East Asian ancestry"),
    (["eur_only_evidence", "limited_panel"], "the evidence comes from studies of people of European ancestry only; "
                                             "the test reads only some of the places that define this result"),
    (["locus_overlap:lipidmetabolism"], f"shares its stretch of DNA with {report_logic.get_module_display_name('lipidmetabolism')}"),
    (["curator_note_x", "pleiotropic"], "affects more than one trait"),       # an unknown token is never shown
    (["curator_note_x"], ""),
])
def test_flags_reach_a_reader_only_in_words(flags, shown) -> None:
    """Curation flags are metadata; a raw token with a colon reads as an internal code (2026-12-20)."""
    assert report_logic._axis_text("flags", flags) == shown


def test_tier_is_a_column_and_the_higher_risk_list_folds_past_eight() -> None:
    """Anton, 2026-12-21: tier as its own column; the higher-risk list compact, not a long list."""
    n = 11
    variants = [_risk_row(f"rs{i}", "risk", "high") for i in range(n)]
    for v in variants:
        v["tier"] = "A"
    risky = report_logic.apply_risk_order(variants, report_logic.apply_directionality(variants), "m")
    module = _module_data(variants)
    module["summary"].update(total_negative=n, directional=True)
    module["risk_rows"] = risky
    html = _render(other_modules=[module])
    assert re.findall(r"<th[^>]*>(\w[\w ]*)(?:<span[^>]*></span>)?</th>", html)[:3] == ["Details", "Gene", "Evidence tier"]
    assert html.count('<td class="tier-cell"><span class="tier-badge tier-a"') == n
    chips = html[html.index('class="risk-list"'):]
    chips = chips[:chips.index("</nav>")]
    assert chips.count("onclick=\"revealRow") == n and "and 3 more" in chips


def test_the_section_shows_one_line_before_its_table_and_folds_the_rest() -> None:
    """Three simulated readers (2026-12-21): six paragraphs stood before the first row. Only 'not a score' stays
    visible; the explanations fold; a Phenotype column the same on every row is not shown; an effect is said once."""
    variants = [_build_variant(_effect_row(f"rs{i}", ["C", "T"], 1.04 + i / 100, "OR"), {}) for i in range(3)]
    variants[0]["restored"] = True
    apply_effect_bars(variants)
    module = _module_data(variants)
    module["summary"].update(directional=True, weighted=False, total_restored=1)
    html = _render(other_modules=[module])
    section = html[html.index('id="module-synthetic"'):]
    before_table = section[:section.index("<table")]
    visible = re.sub(r"<details.*?</details>", "", before_table, flags=re.S)
    assert "not added up into a score" in visible and "Inferred means" not in visible and "How to read this section" in before_table
    assert "<th title=\"The trait this result is about.\">Phenotype</th>" not in html
    assert re.search(r"1\.\d+× the odds, 1 copy<", html) and "per copy)" not in html



@pytest.mark.parametrize(("flag", "shown"), [
    ("analysis:EUR-like", "measured in people of mainly European ancestry"),
    ("analysis:Transancestry", "measured in people of several ancestries together"),
    ("analysis:Martian", ""),
    ("replicated_earlier", "an earlier study reported this spot too, but the two studies share some of the same "
                           "people, so it is not an independent confirmation"),
    ("in_lead_set:neuroticism/rs111273167", "part of a group of nearby spots the study counted together for "
                                            "neuroticism; the group's lead spot is rs111273167"),
    ("in_lead_set:neuroticism", ""),
    ("source_table_missing:turley2018_supplement", "we could not reach the table that would confirm this spot's "
     "earlier result (turley2018 supplement), so it is unconfirmed rather than contradicted"),
])
def test_big_five_flags_read_in_the_curators_words(flag, shown) -> None:
    """Every token the curated modules emit (the curator's census, 2026-12-21) has words; a malformed value none."""
    assert report_logic._axis_text("flags", [flag]) == shown


def _bar_row(rsid: str, gene: str, kind: str, effect: float, tone: str = "risk", anchor: str = "",
             trait: str = "Module") -> dict:
    return {"rsid": rsid, "gene": gene, "trait_label": trait, "risk_anchor": anchor, "direction": tone,
            "effect_bar": {"kind": kind, "effect": effect, "tone": tone, "text": f"{rsid} text"}}


def _study_row(rsid: str, log: float, copies: object, restored: bool = False) -> dict:
    return {"rsid": rsid, "gene": "", "trait_label": "Module", "direction": "risk", "restored": restored,
            "effect_bar": None, "effect_copies": copies,
            "effect_study": {"kind": "dot", "log": log, "number": "6.5", "words": "the odds", "per": "for allele",
                             "allele": "A"}}


def test_standout_rows_names_the_largest_ratio_effects_read() -> None:
    """Anton's call B, 2026-12-21: the table keeps tier then effect size; one line names the largest read effects.
    Ratios only (a beta's units differ by trait), a zero effect adds nothing, rows without a bar (inferred or unsized)
    never stand out, ties keep the table's order, and a one-trait module's name is not repeated."""
    rows = [
        _bar_row("rs1", "A", "log-ratio", 0.10),
        {"rsid": "rs2", "gene": "B", "effect_bar": None},          # inferred, or no per-copy model
        _bar_row("rs3", "C", "beta", 5.0),                          # another scale: never compared
        _bar_row("rs4", "D", "log-ratio", -0.70, tone="protective", trait="Stroke"),
        _bar_row("rs5", "E", "log-ratio", 0.0),                     # no copy of the effect allele
        _bar_row("rs6", "F", "log-ratio", 0.40, anchor="risk-m-1"),
        _bar_row("rs7", "G", "log-ratio", -0.40),                   # ties rs6 on |effect|: table order keeps rs6 first
    ]
    out = report_logic.standout_rows(rows, "Module")
    assert [r["v"]["rsid"] for r in out] == ["rs4", "rs6", "rs7"]
    assert len(out) == report_logic.STANDOUT_ROWS
    assert [r["phenotype"] for r in out] == ["Stroke", "", ""]
    assert out[1]["v"]["risk_anchor"] == "risk-m-1" and out[0]["tone"] == "protective"
    assert report_logic.standout_rows(rows, "Module", limit=10)[-1]["v"]["rsid"] == "rs1"
    assert report_logic.standout_rows([rows[1], rows[2], rows[4]], "Module") == []

    # Most modules state no per-copy model: a read row's study ratio stands out when the reader carries the allele.
    studies = [_study_row("rs20", 1.9, 1), _study_row("rs21", 2.5, 0), _study_row("rs22", 2.6, 2, restored=True),
               _study_row("rs23", 3.0, None), _study_row("rs24", 0.0, 1)]
    out = report_logic.standout_rows(rows + studies, "Module")
    assert [r["v"]["rsid"] for r in out] == ["rs20", "rs4", "rs6"]
    assert out[0]["text"] == "study: 6.5× the odds for allele A" and out[0]["copies"] == 1
    assert out[1]["copies"] is None  # a drawn bar's text already says the reader's copies


def test_a_paper_s_two_analyses_that_would_print_the_same_line_are_one_line_saying_two() -> None:
    same = {"pmid": "23900608", "population": "European", "study_design": "case_control", "statistical_test": "logistic"}
    out = report_logic.once_per_study([{**same, "effect_size": 4.22}, {**same, "effect_size": 11.45}, {**same, "population": "Asian"}])
    assert [(s["population"], s["analyses_alike"]) for s in out] == [("European", 2), ("Asian", 1)]
    v = _build_variant(_effect_row("rs6025", ["C", "T"], 4.22, "OR", unit="per copy"), {})
    v["studies"] = [dict(same), dict(same)]
    html = _render(other_modules=[_module_data([v])])
    assert html.count("2 analyses with the same details") == 1 and html.count('data-analyses="2"') == 1


def test_two_positions_side_by_side_take_one_place_among_the_largest_effects() -> None:
    """rs4977574 and rs2891168, 45 bases apart, took two of three places (coronary 2.4.8, Son 2, 2026-12-25)."""
    row = lambda rsid, start, effect, trait="T", chrom="9": {
        "rsid": rsid, "chrom": chrom, "start": start, "trait_label": trait, "direction": "risk",
        "effect_bar": {"kind": "log-ratio", "effect": effect, "text": f"{rsid} text"}}
    rows = [row("rs1", 1000, 0.5), row("rs2", 1045, 0.5), row("rs3", 1045, 0.4, trait="Other"),
            row("rs4", 1000, 0.3, chrom="8"), row("rs5", 1000 + report_logic.STANDOUT_NEAR_BP + 1, 0.2), row("rs6", None, 0.1)]
    out = report_logic.standout_rows(rows, "T", limit=10)
    assert [r["v"]["rsid"] for r in out] == ["rs1", "rs3", "rs4", "rs5", "rs6"]
    assert [(n["v"]["rsid"], n["apart"]) for n in out[0]["near"]] == [("rs2", 45)]
    assert all(r["near"] == [] for r in out[1:])
    # One disease under two headings is one trait; two diseases under one heading are not.
    pair = [{**row("rs1", 1000, 0.5, trait="Clots"), "trait_efo_id": "MONDO_1"}, {**row("rs2", 9000, 0.4, trait="Clots, smaller"), "trait_efo_id": "MONDO_1"}]
    assert len(report_logic.standout_rows(pair, "T")) == 1
    pair[1].update(trait_label="Clots", trait_efo_id="MONDO_2")
    assert len(report_logic.standout_rows(pair, "T")) == 2


def test_a_one_copy_figure_says_so_beside_a_reader_with_two_copies() -> None:
    unit = "odds ratio per carrier of one copy (heterozygotes), against non-carriers"
    v = _build_variant(_effect_row("rs6025", ["T", "T"], 4.22, "OR", unit=unit), {})
    v["effect_allele"], v["effect_copies"] = "T", 2
    est = report_logic._study_estimate(v)
    assert est["label"] == "Study: 4.22× the odds for carriers of one copy of T"


@pytest.mark.parametrize("unit, group", [
    ("odds ratio of alcohol-related cirrhosis in heavy drinkers per copy of the effect allele", "heavy drinkers"),
    ("odds ratio of alcohol-related cirrhosis in heavy drinkers per copy of the effect allele; logistic regression per cohort",
     "heavy drinkers"),
    ("hazard ratio of pain in the knee in women over 50 per copy", "women over 50"),
    ("odds ratio of pain in the knee per copy of the effect allele", ""),
    ("odds ratio of otosclerosis per copy of the effect allele; generalized mixed model on dosage in each cohort", ""),
    ("odds ratio of a parent reaching the 90th percentile age, per A allele in the participant", ""),
    ("log hazard protection per A allele in self (positive = longer life)", ""),
    ("change in the study's neuroticism score per copy of the effect allele, in men", ""),
    ("", ""),
])
def test_a_ratios_unit_names_the_people_it_was_measured_in(unit: str, group: str) -> None:
    assert report_logic.studied_group(unit) == group


def test_a_standout_says_whom_its_figure_is_about() -> None:
    """Gut 0.3.10: 2.07 times the odds of alcohol-related cirrhosis was measured among heavy drinkers only."""
    data = _module_data([_trait_row("rs1", 0.0, "risk")])
    data["standouts"] = report_logic.standout_rows([
        {"rsid": "rs1", "direction": "risk", "effect_unit": "odds ratio of cirrhosis in heavy drinkers per copy",
         "effect_bar": {"effect": 0.7, "text": "2.07× the odds", "kind": "log-ratio"}},
        {"rsid": "rs2", "direction": "risk", "effect_unit": "odds ratio of gallstones per copy",
         "effect_bar": {"effect": 0.3, "text": "1.35× the odds", "kind": "log-ratio"}}], "Module")
    html = _render(other_modules=[data])
    assert "(2.07× the odds, among heavy drinkers)" in html
    assert "(1.35× the odds)" in html


def test_the_standouts_line_renders_with_links_only_to_anchored_rows() -> None:
    data = _module_data([_trait_row("rs1", 0.0, "risk")])
    data["standouts"] = report_logic.standout_rows(
        [_bar_row("rs9", "LPA", "log-ratio", 0.9, anchor="risk-m-1"), _bar_row("rs8", "", "log-ratio", 0.5)], "Module")
    html = _render(other_modules=[data])
    assert "What stands out:" in html and "the 2 largest effects read from your file are" in html
    assert "revealRow(event, 'risk-m-1')" in html and "rs9 text" in html and "rs8 text" in html
    data["standouts"][0]["copies"] = 2  # a study's figure: the template says whose copies, here the reader's
    assert "rs9 text, you carry 2" in _render(other_modules=[data])
    data["standouts"][0]["copies"] = None
    assert html.count('class="standout standout-') == 2
    data["standouts"][1]["v"]["gene"] = "APOE"  # a gene Ensembl names after the section was built still shows
    assert '<span class="standout standout-risk">APOE <small>rs8</small>' in _render(other_modules=[data])
    data["standouts"][1]["phenotype"] = "The well-known inherited clotting changes"  # a table's heading, quoted
    assert ", in “The well-known inherited clotting changes”)" in _render(other_modules=[data])
    data["standouts"] = []
    assert "What stands out" not in _render(other_modules=[data])


def test_a_module_discovery_no_longer_knows_is_read_from_the_source_its_run_recorded(tmp_path) -> None:
    """Longevity Map 3.0.1 from a review folder rendered with no studies ("No study of these results gives a
    population" beside 690 studies coded EUR; Anton, 2026-12-21): the report now reads the run's own source."""
    collection = tmp_path / "review"
    (collection / "revmod").mkdir(parents=True)
    pl.DataFrame({"rsid": ["rs1"], "genotype": ["A/G"], "weight": [0.1]}).write_parquet(collection / "revmod" / "weights.parquet")
    known = ModuleInfo(name="known", repo_id="r", path=str(tmp_path), lead_url=str(tmp_path / "x.parquet"))
    outputs = [ModuleOutputMapping(module="revmod", source_url=str(collection)),
               ModuleOutputMapping(module="known", source_url=str(collection)),          # discovery's entry wins
               ModuleOutputMapping(module="gone", source_url=str(tmp_path / "missing")),  # a folder no longer there
               ModuleOutputMapping(module="remote", source_url="https://example.org/mods")]
    manifest = AnnotationManifest(user_name="u", sample_name="s", source_vcf="v.vcf", modules=outputs)
    merged = report_logic.with_run_sources({"known": known}, manifest)
    assert set(merged) == {"known", "revmod"}
    assert merged["known"] is known
    assert report_logic.local_module_dir(merged["revmod"]) == collection / "revmod"
    assert report_logic.with_run_sources({"known": known}, None) == {"known": known}


def test_a_module_s_skipped_checks_are_named_with_why(tmp_path) -> None:
    """The curator, 2026-12-23: a check that did not run met the reader as nothing at all. The two reasons are told
    apart: nothing to compare against is the module's gap, nothing to check does not apply."""
    manifest = {"verification": {"checks": [
        {"check": "variant_impact_agreement", "skipped": "no_reference", "source": "alphagenome_avi", "detail": "d"},
        {"check": "clinical_significance", "skipped": "nothing_to_check", "source": "clinvar", "detail": None},
        {"check": "citation_existence", "skipped": None, "source": "pubmed"},
        {"check": "odd", "skipped": "some_new_reason"}]}}
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    found = report_logic.skipped_checks(tmp_path)
    assert [(c["check"], c["reason"], c["source"]) for c in found] == [
        ("variant impact agreement", "no_reference", "alphagenome avi"),
        ("clinical significance", "nothing_to_check", "clinvar"), ("odd", "some_new_reason", "")]
    assert "no reference to compare against" in found[0]["words"] and found[1]["words"].startswith("does not apply")
    assert found[2]["words"] == "not run (some new reason)" and found[0]["detail"] == "d"
    assert report_logic.skipped_checks(None) == [] and report_logic.skipped_checks(tmp_path / "absent") == []
    (tmp_path / "manifest.json").write_text("{not json", encoding="utf-8")
    assert report_logic.skipped_checks(tmp_path) == []
    html = _render(other_modules=[_module_data([])], module_provenance=[
        {"name": "m", "display_name": "M", "skipped_checks": found}, {"name": "n", "display_name": "N"},
        {"name": "o", "display_name": "O", "skipped_checks": found[1:2]}])
    cells = [c.split("</td>")[0] for c in html.split('class="cell-wrap skipped-checks">')[1:]]
    assert "Variant impact agreement</strong> (a comparison with alphagenome avi): not run" in cells[0]
    # A check with nothing to check is counted in one line, named in its tooltip, never a line of its own.
    assert "does not apply" not in cells[0] and "1 other had nothing to check" in cells[0]
    assert 'title="Clinical significance"' in cells[0] and cells[0].count("<strong>") == 2
    assert "None recorded as skipped" in cells[1]
    assert "1 other had nothing to check" in cells[2] and "None recorded" not in cells[2] and "<strong>" not in cells[2]


@pytest.mark.parametrize("reason", ["no_credential", "no_client"])
def test_a_check_the_author_s_computer_could_not_run_says_so_and_never_blames_the_module(tmp_path, reason: str) -> None:
    """Format 0.15's two new reasons (upstream RM689, RM711) printed as their bare names before."""
    manifest = {"verification": {"checks": [{"check": "variant_impact_agreement", "skipped": reason}]}}
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    words = report_logic.skipped_checks(tmp_path)[0]["words"]
    assert words.startswith("not run: the author's computer") and reason.replace("_", " ") not in words


def test_a_row_the_study_cannot_be_matched_to_is_neither_marked_nor_counted_higher_risk() -> None:
    """The module seat's review of Bones, joints and pain, 2026-12-23: a red Higher risk badge over "The study's
    version cannot be matched to yours ... No effect is shown for you", and the row counted and listed."""
    def row(rsid: str, **more) -> dict:
        return {"rsid": rsid, "weight": 0.0, "state": "significant", "direction": "risk", "restored": False,
                "priority": "high", **more}
    matched = row("rs1", effect_size=1.3, effect_measure="OR", effect_allele="T")
    strand = row("rs2", effect_size=1.3, effect_measure="OR", effect_allele="T", no_bar="strand_unconfirmed")
    no_allele = row("rs3", effect_size=1.3, effect_measure="OR", effect_allele="")
    unsized = row("rs4")  # a ClinVar-style finding: a direction, no size, nothing to match
    rows = [strand, no_allele, matched, unsized]
    risky = report_logic.apply_risk_order(rows, True, "m")
    assert [v["rsid"] for v in risky] == ["rs1", "rs4"]
    assert [v["rsid"] for v in rows[:2]] == ["rs1", "rs4"]  # the marked rows lead
    for v in (strand, no_allele):
        assert not v["higher_risk"] and not v["lower_risk"] and "risk_anchor" not in v
        assert report_logic.unmatched_to_reader(v) and report_logic._reader_sign(v) == 0
    assert report_logic._reader_sign(matched) < 0 and report_logic._reader_sign(unsized) < 0
    # The effect cell's own rule and this one agree: the same rows read "cannot be matched".
    for v in (strand, no_allele):
        full = {**v, "effect_unit": "", "genotype": ["A", "T"], "ref": "A", "alts": ["T"]}
        assert "cannot be matched to yours" in report_logic._study_estimate(full)["text"]


def test_a_studies_table_with_no_conclusion_anywhere_has_no_conclusions_column() -> None:
    template = report_environment().from_string(
        '{% from "longevity_report.html.j2" import studies_table with context %}{{ studies_table(v, "t") }}')
    study = {"pmid": "1", "population": "p", "study_design": "gwas", "conclusion": ""}
    empty = template.render(preview_row_limit=10, v={"studies": [study, dict(study, pmid="2")]})
    assert "Conclusions" not in empty and empty.count("<td") == 6
    some = template.render(preview_row_limit=10, v={"studies": [study, dict(study, pmid="2", conclusion="It replicated.")]})
    assert "<th>Conclusions</th>" in some and "It replicated." in some and some.count("<td") == 8


def test_each_text_of_a_possibility_keeps_its_own_paragraph() -> None:
    """Several pairs fit, and each possible result carries one text per drug: the sentences every possibility shares
    are said once, and what is left of each text stays a paragraph of its own, in order (statin 0.3.0: five drugs'
    sentences ran together into one paragraph)."""
    shared = "The gene moves statins into the liver."
    usual = [f"{shared} For {drug}: the usual dose is right." for drug in ("simvastatin", "atorvastatin")]
    unknown = [f"{shared} For {drug}: the guideline gives no advice." for drug in ("simvastatin", "atorvastatin")]
    readings = [{"phenotype": "Normal Function", "conclusions": list(usual)},
                {"phenotype": "Indeterminate", "conclusions": list(unknown)},
                {"phenotype": "Shared only", "conclusions": [shared]}]

    assert report_logic.factor_shared_sentences(readings) == [shared]
    assert readings[0]["distinct"] == [text.removeprefix(shared).strip() for text in usual]
    assert readings[1]["distinct"] == [text.removeprefix(shared).strip() for text in unknown]
    assert readings[2]["distinct"] == []


def test_a_row_whose_study_cannot_be_matched_states_no_direction_in_its_details() -> None:
    """The module seat, Bones, joints and pain, 2026-12-23: the effect cell said "No effect is shown for you" and the
    opened row still said Direction "Risk". Where the effect is withheld the direction is said as unknown; a
    matched row keeps its own."""
    matched = _build_variant(_trait_row("rs1", 0.3, "risk"), {})
    unmatched = {**_build_variant(_trait_row("rs2", 0.3, "risk"), {}), "no_bar": "strand_unconfirmed"}
    assert report_logic.unmatched_to_reader(unmatched) and not report_logic.unmatched_to_reader(matched)
    html = _render(other_modules=[_module_data([matched, unmatched])])
    directions = re.findall(r"<th>Direction</th><td>(.*?)</td>", html, re.S)
    assert sorted(d.split(":")[0] for d in directions) == ["Risk", "Unknown for this genotype"]


@pytest.mark.parametrize(("row", "how", "versus"), [
    ({"effect_size": 1.3, "effect_measure": "OR", "effect_allele": "T", "effect_unit": "per copy of the effect allele"},
     "Odds, per copy of T", "each copy compared with one copy fewer of the T version"),
    ({"effect_size": 4.2, "effect_measure": "OR", "effect_allele": "T", "effect_unit": "heterozygotes against non-carriers"},
     "Odds, for carriers of one copy of T", "compared with people who do not carry the T version"),
    ({"effect_size": 1.48, "effect_measure": "OR", "effect_allele": "T",
      "effect_unit": "odds ratio per carrier of two copies (homozygotes), against the others (recessive model)"},
     "Odds, for carriers of two copies of T", "compared with everyone else in the study, people with one copy included"),
    ({"effect_size": 2.1, "effect_measure": "OR", "effect_allele": "T", "effect_unit": "homozygotes, recessive model"},
     "Odds, for carriers of two copies of T", "compared with everyone else in the study, people with one copy included"),
    ({"effect_size": 2.1, "effect_measure": "OR", "effect_allele": "T", "effect_unit": "odds ratio for homozygotes"},
     "Odds, for carriers of two copies of T", "the comparison group is not given by the module"),
    ({"effect_size": 2.1, "effect_measure": "OR", "effect_allele": "T", "effect_unit": "odds ratio for carriers"},
     "Odds, for carriers of T", "compared with people who do not carry the T version"),
    ({"effect_size": -3, "effect_measure": "beta", "effect_allele": "C", "effect_unit": "percent change, e2 carriers against e3"},
     "A shift in a measured value (percent change, e2 carriers against e3), for carriers of C", "compared with e3"),
    ({"effect_size": 1.2, "effect_measure": "HR", "effect_allele": "C", "effect_unit": ""},
     "Risk, for the C version",
     "The study reported this figure for the C version. It did not say how the result differs between people with one copy and people with two."),
    ({"effect_size": 0.96, "effect_measure": "OR", "effect_allele": "AT", "ref": "A", "alts": ["AT"], "genotype_str": "A/AT",
      "effect_unit": "odds ratio of diverticular disease for the risk allele; the study does not say whether this is per copy"},
     "Odds, for the longer version",
     "The study reported this figure for the longer version. It did not say how the result differs between people with one copy and people with two."),
    ({"effect_size": 0.2, "effect_measure": "beta", "effect_allele": "A", "effect_unit": "cm, per copy of the effect allele"},
     "A shift in a measured value (cm), per copy of A", "each copy compared with one copy fewer of the A version"),
    ({"effect_size": 2.0, "effect_measure": "OR", "effect_allele": "", "effect_unit": ""},
     "Odds, for the version studied",
     "The study reported this figure for the version studied. It did not say how the result differs between people with one copy and people with two."),
])
def test_a_row_says_how_its_effect_was_measured_and_against_whom(row, how, versus) -> None:
    """Anton, 2026-12-24: an odds figure says nothing without what it is compared with. Only what the module states:
    the model is read from the unit by the rules the bars use, and no starting chance is given."""
    note = report_logic.measure_note(row)
    assert (note["stated"], note["how"], note["versus"]) == (True, how, versus)
    assert (" per copy" in note["how"]) is report_logic._states_per_copy(row)


@pytest.mark.parametrize("row", [{"effect_size": None, "effect_measure": "OR"}, {"effect_size": 1.2, "effect_measure": ""}, {}])
def test_a_row_with_no_size_says_the_module_gives_none(row) -> None:
    assert report_logic.measure_note(row) == {"stated": False, "ratio": False, "how": "No size given by the module", "versus": ""}


@pytest.mark.parametrize(("measure", "has_odds"), [("OR", True), ("beta", False)])
def test_heritability_is_explained_against_an_odds_figure_only_where_the_module_has_one(measure: str, has_odds: bool) -> None:
    """The module seat's reviewer, 2026-12-24: "What heritability means" explained an odds ratio on a module of
    betas. Text for something a module lacks is not rendered."""
    v = _build_variant(_effect_row("rs1", ["C", "T"], 1.3 if has_odds else 0.2, measure, unit="per copy"), {})
    apply_effect_bars([v])
    assert v["measure_note"]["ratio"] is has_odds
    note = re.search(r'class="section-intro heritability-note">(.*?)</p>', _render(other_modules=[_module_data([v])]), re.S).group(1)
    assert ("odds figure" in note) is has_odds and "how much of that difference this module's spots explain" in note


def test_a_modules_description_stands_under_its_heading_in_a_tabbed_report_only() -> None:
    """The module seat's reviewer, 2026-12-24: "a research preview" was nowhere on the cohort page. A single-module
    report already carries the description in its page header."""
    mod = {**_module_data([_build_variant(_trait_row("rs1", 0.0, "neutral"), {})]), "description": "A research preview of schooling."}
    other = {**_module_data([_build_variant(_trait_row("rs2", 0.0, "neutral"), {})]), "module_name": "other", "display_name": "Other"}
    tabbed = _render(other_modules=[mod, other])
    assert '<p class="section-intro module-description">A research preview of schooling.</p>' in tabbed
    assert 'class="section-intro module-description"' not in _render(other_modules=[mod])


@pytest.mark.parametrize(("cell", "low", "high", "text"), [
    ("about 72 % (family studies; 0.59 for another measure)", 72.0, 72.0, "about 72 %"),
    ("48 to 55 %", 48.0, 55.0, "48 to 55 %"),
    ("30-50%", 30.0, 50.0, "30 to 50 %"),
    ("0.59", 59.0, 59.0, "59 %"),
    ("high", None, None, "high"),
    ("12 studies", None, None, "12 studies"),              # a number that is no share is never drawn
    ("60 to 40 %", None, None, "60 to 40 %"),              # a range the wrong way round is not guessed at
    ("not yet found", None, None, report_logic.HERITABILITY_NO_ESTIMATE),
])
def test_a_heritability_figure_is_drawn_only_where_the_cell_opens_with_one(cell, low, high, text) -> None:
    bar = report_logic.heritability_bar("genes overall", "twin or family studies", cell)
    assert (bar["low"], bar["high"], bar["text"]) == (low, high, text)
    assert bar["text"] + " " + bar["note"] != " " and (bar["note"] in cell)   # nothing of the cell is dropped



@pytest.mark.parametrize(("direction", "trait", "offset", "tone"), [
    ("neutral", "MONDO_0005148", 0.4, "risk"),          # a disease, the reader's copies raise the odds
    ("neutral", "MONDO_0005148", -0.4, "protective"),
    (None, "MONDO_0005148", 0.4, "risk"),
    ("neutral", "MONDO_0005148", 0.0, "neutral"),       # no copy of the counted letter
    ("contested", "MONDO_0005148", 0.4, "neutral"),     # the module says the direction is disputed
    ("neutral", "EFO_0004340", 0.4, "neutral"),         # a trait that is no disease: neither end is the bad one
    ("neutral", "", 0.4, "neutral"),
    ("protective", "MONDO_0005148", 0.4, "protective"), # the module's own direction is never overruled
    ("risk", "EFO_0004340", -0.4, "risk"),
])
def test_a_disease_bar_without_a_module_direction_is_coloured_by_which_way_the_readers_copies_move_it(direction, trait, offset, tone) -> None:
    """Anton, 2026-12-24, of a grey thrombophilia bar at 1.68× the odds: higher risk red, lower green, in every
    module, except where a direction is no good or bad."""
    assert report_logic.bar_tone({"direction": direction, "trait_efo_id": trait}, offset) == tone


def test_a_drawn_disease_bar_takes_its_colour_from_the_readers_copies() -> None:
    rows = [_build_variant({**_effect_row("rs1", ["C", "T"], 1.68, "OR", unit="per copy of the effect allele"),
                            "direction": "neutral", "trait_efo_id": trait}, {}) for trait in ("MONDO_0005148", "EFO_0004340")]
    for v in rows:
        v["direction"] = "neutral"
    apply_effect_bars(rows)
    assert [v["effect_bar"]["tone"] for v in rows] == ["risk", "neutral"]
    assert rows[0]["effect_bar"]["colour"] != rows[1]["effect_bar"]["colour"]


@pytest.mark.parametrize(("readme", "said"), [
    ("# M\n\n## How the rows were chosen\n\n- **Tiers.** A: repeated (2 rows). E: a candidate gene,\n  pooled (1 row).\n"
     "- **Effect alleles.** As printed.\n", "A: repeated (2 rows). E: a candidate gene, pooled (1 row)."),
    ("# M\n\n- **Tier:** G is a guideline.\n", "G is a guideline."),
    ("# M\n\nThe tier says what kind of evidence stands behind a row. **G** is a guideline.\n",
     "The tier says what kind of evidence stands behind a row. G is a guideline."),
    ("# M\n\n- **Effect alleles.** As printed.\n", ""),
], ids=["list-item-in-any-section", "colon-label", "paragraph", "none"])
def test_the_module_s_tier_key_is_read_wherever_its_readme_states_it(tmp_path, readme, said) -> None:
    """The lead, 654686412: cognitive 3.0.0 defines A, B and E as a list item under "How the rows were chosen", and
    the report said the module explains none of its letters."""
    (tmp_path / "README.md").write_text(readme, encoding="utf-8")
    assert report_logic.readme_tier_text(tmp_path) == said


_LETTERS_README = """# M

## What the evidence letters mean

The letter says how well a result is supported, never how large its effect is.

| Letter | What it means |
|---|---|
| G | A **guideline** acts on it, "first" & foremost. |
| N | Well tested and not found. |

## What is in it

| Letter | What it means |
|---|---|
| X | Another table. |
"""


@pytest.mark.parametrize(("readme", "read"), [
    (_LETTERS_README, {"intro": "The letter says how well a result is supported, never how large its effect is.",
                       "rows": [["G", 'A guideline acts on it, "first" & foremost.'], ["N", "Well tested and not found."]]}),
    ("# M\n\n## What the evidence letters mean\n\nNo table yet.\n", {}),
    ("# M\n\n- **Tier:** G is a guideline.\n", {}),
    ("", {}),
], ids=["table", "no-table", "other-key", "empty"])
def test_a_module_s_own_table_of_its_evidence_letters_is_read(tmp_path, readme, read) -> None:
    """Anton, 2026-12-23: an information button beside the evidence letters; the table is the module's (2027-01-02)."""
    (tmp_path / "README.md").write_text(readme, encoding="utf-8")
    assert report_logic.readme_tier_letters(tmp_path) == read


def test_the_evidence_letters_open_the_module_s_own_table_and_no_other_module_s(tmp_path) -> None:
    (tmp_path / "README.md").write_text(_LETTERS_README, encoding="utf-8")
    key = report_logic.readme_tier_letters(tmp_path)
    variants = [_build_variant({**_trait_row("rs1", 0.0, "risk"), "flags": ["tier:G"]}, {})]
    html = _render(other_modules=[{**_module_data(variants), "tier_letters": key}])
    attributes = re.findall(r'<section[^>]* data-tier-letters="([^"]*)"', html)
    assert [json.loads(html_lib.unescape(a)) for a in attributes] == [key]           # whole, quotes and ampersand included
    legend = html.split('<ul class="tier-key">')[1].split("</ul>")[0]
    assert re.findall(r"<strong>(\w):</strong>", legend) == ["G", "N"]
    assert not re.search(r"<section[^>]* data-tier-letters", _render(other_modules=[_module_data(variants)]))


def test_no_tier_tooltip_states_a_fixed_scale() -> None:
    """An E badge was explained by "S the strongest, then A, B, C, D" (the lead, 654686412)."""
    variants = [_build_variant({**_trait_row("rs1", 0.0, "risk"), "flags": ["tier:E"]}, {})]
    html = " ".join(_render(other_modules=[_module_data(variants)]).split())
    assert "S the strongest" not in html and "from S, its strongest" not in html
    assert "this module's own letters" in html


@pytest.mark.parametrize(("unit", "shown"), [
    ("a step between the answers slow, steady and brisk, per copy of the effect allele",
     "a step between the answers slow, steady and brisk"),
    ("the usual spread between people in how steady their reactions were, per copy of the effect allele)",
     "the usual spread between people in how steady their reactions were"),
    ("points (pmid-1#q1) per copy of T", "points"),
    ("cm of height", "cm of height"),
    ("", ""),
], ids=["scale-with-commas", "long-with-stray-bracket", "source-key", "no-dose", "blank"])
def test_how_it_was_measured_keeps_the_whole_unit_but_its_dose(unit, shown) -> None:
    """The module seat's substitute reviewer, sleep 1.0.9: the unit was cut at its first comma, or dropped past 60."""
    assert report_logic.measured_unit(unit) == shown
    row = {"effect_measure": "beta", "effect_size": 0.1, "effect_allele": "T", "effect_unit": unit}
    assert (f"({shown})" in report_logic.measure_note(row)["how"]) is bool(shown)


def test_a_readme_cell_naming_several_traits_gives_a_named_bar_for_each() -> None:
    """The module seat's substitute reviewer, lipid 3.0.10, 2026-12-24: one unnamed "about 66 %" stood over every lipid."""
    cell = ("bad cholesterol: about 66 % (Chinese adult twins); good cholesterol: about 27 % (Chinese adult twins); "
            "blood fats: 54 to 65 % (twins raised together and apart, as cited by Williams 2020)")
    bars = report_logic.heritability_bars("genes overall", "twin or family studies", cell)
    assert [b["trait"] for b in bars] == ["bad cholesterol", "good cholesterol", "blood fats"]
    assert [(b["low"], b["high"]) for b in bars] == [(66.0, 66.0), (27.0, 27.0), (54.0, 65.0)]
    assert bars[0]["note"] == "Bad cholesterol (Chinese adult twins)"
    # a single figure, named or not, is one bar; a cell of words only is one bar with no figure
    assert len(report_logic.heritability_bars("genes overall", "twin or family studies", "about 66 %")) == 1
    one = report_logic.heritability_bars("genes overall", "twin or family studies", "bad cholesterol: about 66 %")
    assert len(one) == 1 and one[0]["trait"] == "bad cholesterol" and one[0]["low"] == 66.0
    assert report_logic.heritability_bars("common DNA spots", "measured from common DNA spots", "not yet found")[0]["low"] is None


# --- A unit that says no rule is stated for two copies states no genotype model (the lead, Skin, 2026-12-24) ------

_HAIR_UNIT = ("In the usual spread of that scale (blond lowest, black highest), with no stated rule for what two "
              "copies do")


@pytest.mark.parametrize("unit", [
    _HAIR_UNIT,
    "Odds ratio, without a stated model for homozygotes",
    "Odds ratio; no rule given for carriers",
], ids=["skin-hair-colour", "without-stated", "no-rule-given"])
def test_a_unit_denying_a_copy_rule_states_no_genotype_model(unit) -> None:
    """Skin's 105 Hair colour rows read "with no stated rule for what two copies do" as an estimate for people with two
    copies: a reader with none saw "the study's -0.064 is for carriers of two copies"."""
    assert report_logic.genotype_model_copies({"effect_unit": unit}) is None
    for genotype in (["C", "C"], ["C", "T"], ["T", "T"]):
        v = _build_variant(_effect_row("rs12913832", genotype, -0.064, "BETA", unit=unit), {})
        apply_effect_bars([v])
        shown = json.dumps([v.get("effect_bar"), v.get("effect_study")])
        assert "two copies" not in shown and "another genotype" not in shown and "carriers" not in shown


@pytest.mark.parametrize(("unit", "model"), [
    ("odds ratio for homozygotes against non-carriers", {2}),
    ("odds ratio for carriers of one copy; the scale is not stated", None),
    ("odds ratio for heterozygotes against people with no copy", {1}),
])
def test_an_affirmative_copy_phrase_still_states_its_model(unit, model) -> None:
    got = report_logic.genotype_model_copies({"effect_unit": unit})
    assert (set(got) if got else None) == model


@pytest.mark.parametrize(("genes", "spots", "shown", "numbers"), [
    ("68 to 95 % (twins)", "43 %", True, {"twin": "68 to 95 %", "spots": "43 %"}),
    ("80 %", "67 % of what is inherited", False, None),        # another scale: no second bar to differ from
    ("80 %", "not yet found", False, None),
    ("under 20 %", "9 %", False, None),                        # a bound is words, not a figure to compare
    ("40 %", "45 %", True, None),                              # not lower here, so no gap is named
    ("bad cholesterol: 66 %; good cholesterol: 27 %", "20 %", True, None),   # which trait the 20 % is about is unsaid
])
def test_why_twin_and_common_dna_figures_differ_is_said_only_where_both_are_drawn(genes, spots, shown, numbers) -> None:
    """Anton, 2026-12-25: "if we have SNP heritability and twin one maybe we should also explain why they differ"."""
    gap = report_logic.heritability_words({"found": True, "genes": genes, "spots": spots, "meaning": "High"})["gap"]
    assert bool(gap) is shown and (gap.get("numbers") if gap else None) == numbers


def test_the_modules_data_file_gets_the_same_explanation_and_never_a_sum() -> None:
    def line(kind: str, low: str) -> dict:
        return report_logic.estimate_bar({"kind": kind, "low": low, "high": low, "status": "found"})
    words = report_logic.heritability_words({"found": True, "estimates": [line("twin_or_family", "0.8"), line("common_variants", "0.38")]})
    assert words["gap"]["numbers"] == {"twin": "80 %", "spots": "38 %"}
    label = report_logic.report_environment().get_template("longevity_report.html.j2").module.heritability_label(
        {"found": True, "estimates": [line("twin_or_family", "0.8"), line("common_variants", "0.38")]})
    assert "Why the two figures differ" in label and "Here it is 80 % from twin or family studies and 38 %" in label
    assert "Why the two figures differ" not in report_logic.report_environment().get_template(
        "longevity_report.html.j2").module.heritability_label({"found": True, "estimates": [line("twin_or_family", "0.8")]})


def test_a_score_is_joined_to_the_one_section_about_its_trait() -> None:
    """The lipid page's scores stood in a block no section pointed to, under the catalogue's acronyms (2026-12-25)."""
    def group(title: str, *traits: str) -> dict:
        return {"title": title, "category": title, "variants": [{"trait_efo_id": t} for t in traits]}

    groups = [group("Good cholesterol", "EFO_HDL", "EFO_HDL"), group("More spots", "EFO_HDL", "EFO_LDL"),
              group("Blood fats", "EFO_TG"), group("Blood fats, rare", "EFO_TG"), group("Untold", "")]
    scores = [{"pgs_id": "PGS000001", "trait_efo_ids": ["EFO_HDL"]}, {"pgs_id": "PGS000002", "trait_efo_ids": ["EFO_LDL"]},
              {"pgs_id": "PGS000003", "trait_efo_ids": ["EFO_TG"]}, {"pgs_id": "PGS000004", "trait_efo_ids": []}]
    report_logic.link_scores_to_sections("lipid", groups, scores)
    report_logic.link_scores_to_sections("lipid", groups, scores)                       # twice lists a score once
    assert groups[0]["scores"] == [{"pgs_id": "PGS000001", "anchor": "module-lipid-pgs-PGS000001"}]
    assert scores[0]["section_title"] == "Good cholesterol" and scores[0]["section_anchor"] == "module-lipid-good-cholesterol"
    # LDL has only a mixed section, triglycerides two of its own, the last score states no trait: none is guessed.
    assert all("section_title" not in s for s in scores[1:]) and all("scores" not in g for g in groups[1:])
    report_logic.link_scores_to_sections("lipid", None, scores)


def test_a_study_s_figure_for_two_copies_keeps_its_digits() -> None:
    """Factor V Leiden, two copies: the cell read "11×" beside the module's "11.45×" (thrombophilia 3.0.7, 2026-12-25)."""
    row = {"effect_measure": "OR", "effect_allele": "T", "effect_unit": ""}
    two = report_logic._effect_bar_text(row, 2, math.log(11.45), "log-ratio", frozenset({2}))
    assert two.startswith("11.45× the odds for carriers of two copies")
    assert report_logic._effect_bar_text(row, 1, math.log(4.22), "log-ratio", frozenset({1})).startswith("4.22× the odds")
    # A figure added up from a per-copy one is not the study's, and claims no such precision.
    assert "11.45" not in report_logic._effect_bar_text(row, 2, math.log(11.45) / 2, "log-ratio")


@pytest.mark.parametrize(("genotype", "studied", "matched"), [
    (["A", "T"], "A", True), (["T", "T"], "A", False), (["A", "T"], "G", False), (["A", "T"], "", False)])
def test_a_mirror_row_without_a_size_is_matched_by_its_study_s_letter(genotype: list[str], studied: str,
                                                                     matched: bool) -> None:
    """Brain ageing 0.1.0, rs11688767 A/T (2026-12-25): the headline gave a direction, the details "cannot be matched"."""
    row = {**_effect_row("rs11688767", genotype, None, None, allele=None, unit=None,
                         flags=["strand_unconfirmed"]), "ref": "A", "alts": ["T"]}
    v = _build_variant(row, {"rs11688767": [{"pmid": "1", "effect_allele": studied}]})
    apply_effect_bars([v])
    html = _render(other_modules=[_module_data([v])])
    assert report_logic.unmatched_to_reader(v) is not matched
    assert ("One copy of the version studied, whichever strand was used" in html) is matched
    assert ("version cannot be matched to it" in html) is not matched


@pytest.mark.parametrize(("ref", "alts", "allele", "word"), [
    ("TAGAAAAAAA", ["T"], "T", "the shorter version"), ("T", ["TA"], "TA", "the longer version"),
    ("TAG", ["T"], "TAG", "the longer version"), ("C", ["T"], "T", "T")])
def test_the_dose_of_an_insertion_or_deletion_names_its_length_not_a_letter(ref: str, alts: list[str], allele: str,
                                                                           word: str) -> None:
    """rs5827412 (Brain ageing 0.1.0): "Odds, per copy of T" beside the headline's "1 shortened"."""
    row = {**_effect_row("rs5827412", [alts[0], ref], 1.04, "OR", allele=allele), "ref": ref, "alts": alts}
    assert report_logic.measure_note(_build_variant(row, {}))["how"] == f"Odds, per copy of {word}"


@pytest.mark.parametrize(("unit", "drawn"), [("odds ratio, carriers against non-carriers", True),
                                             ("odds ratio, homozygotes against non-carriers", False),
                                             ("odds ratio, heterozygotes against non-carriers", False)])
def test_an_estimate_for_a_number_of_copies_is_not_the_reader_s_where_the_number_is_unknown(unit: str, drawn: bool) -> None:
    """Two equal letters on X: "11x for carriers of two copies, like you" would be false for a man."""
    row = {"rsid": "rs1", "gene": "F9", "chrom": "X", "start": 139_530_000, "genotype": ["G", "G"], "module": "m",
           "weight": 0.1, "state": "risk", "effect_allele": "G", "effect_size": 1.3, "effect_measure": "OR", "effect_unit": unit}
    v = _build_variant(row, {})
    apply_effect_bars([v])
    assert bool(v["effect_bar"]) is drawn
    assert drawn or "one copy and two the same way" in v["effect_missing"]
    autosome = _build_variant(row | {"chrom": "1"}, {})
    apply_effect_bars([autosome])
    assert bool(autosome["effect_bar"]) is ("hetero" not in unit)


@pytest.mark.parametrize(("chrom", "start", "genotype", "one_possible"), [
    ("X", 139_530_000, ["G", "G"], True),
    ("chrX", 139_530_000, ["G", "G"], True),
    ("X", 139_530_000, ["A", "G"], False),      # two different letters are two copies
    ("X", 1_000_000, ["G", "G"], False),        # the end X shares with Y: a man has two copies there
    ("X", 155_800_000, ["G", "G"], False),
    ("X", 2_781_480, ["G", "G"], True),         # one base past the shared end
    ("1", 139_530_000, ["G", "G"], False),
    (None, None, ["G", "G"], False),
])
def test_two_equal_letters_on_x_are_not_called_two_copies_for_everyone(chrom, start, genotype, one_possible) -> None:
    """A file writes a man's single X as two equal letters, and the page told him "2 of 2" (just-dna-curation,
    2026-12-26). The report does not know the sex, so it says both, wherever it counts the copies."""
    row = {"rsid": "rs1", "gene": "F9", "chrom": chrom, "start": start, "genotype": genotype, "module": "m",
           "weight": 0.1, "state": "risk", "effect_allele": "G", "effect_size": 1.3, "effect_measure": "OR"}
    study = _build_variant(row, {})
    drawn = _build_variant(row | {"rsid": "rs2", "effect_unit": "per copy of the effect allele"}, {})
    apply_effect_bars([study, drawn])
    copies = genotype.count("G")
    assert study["x_pair"] is one_possible and study["effect_copies"] == copies
    # Nothing is doubled where the two letters may be one copy, in the words or in the bar's length (the model reviewer,
    # Big Five 3.2.19, 2026-12-27).
    bar = drawn["effect_bar"]
    assert ("per copy; the file does not show whether it is one copy or two" in bar["text"]) is one_possible and ("2 copies" in bar["text"]) is (
        copies == 2 and not one_possible)
    assert bar["effect"] == pytest.approx(math.log(1.3) * (1 if one_possible else copies))
    assert abs(bar["offset"]) == pytest.approx(0.5 if one_possible else copies / 2, abs=1e-3)
    assert ("one in a person with a single X" in report_logic._build_variant_ai_prompt(study)) is one_possible
    html = " ".join(_render(other_modules=[_module_data([study])]).split())
    keyed = " ".join(_render(other_modules=[_module_data([drawn])]).split())
    assert ("there the number and the bar show the effect per copy" in keyed) is one_possible
    assert f"{copies} of 2" in html
    assert ("1 of 1 for a person with a single X chromosome" in html) is one_possible


def test_no_copy_on_x_needs_no_note() -> None:
    """None of two is none of one, so the note only lengthened the line (a real clots page, 2026-12-26)."""
    variant = _build_variant({"rsid": "rs1", "gene": "F9", "chrom": "X", "start": 139_530_000, "genotype": ["A", "A"],
                              "module": "m", "weight": 0.1, "state": "risk", "effect_allele": "G"}, {})
    html = " ".join(_render(other_modules=[_module_data([variant])]).split())
    assert "0 of 2 (G)" in html and "single X" not in html


@pytest.mark.parametrize(("kind", "label"), [
    ("x_linked", "X-linked condition, two copies, or the only one with a single X"),
    ("unknown", "Two copies, or the only one with a single X; inheritance not stated by ClinVar"),
])
def test_a_clinvar_finding_on_x_says_the_two_letters_may_be_one_copy(kind: str, label: str) -> None:
    assert report_logic.inheritance_label(kind, "hom", single_x=True)["label"] == label
    assert "single X" not in report_logic.inheritance_label(kind, "hom")["label"]
    assert "single X" not in report_logic.inheritance_label(kind, "het", single_x=True)["label"]


@pytest.mark.parametrize(("evidence", "status", "said"), [
    (["called", "restored_hom_ref", "restored_hom_ref"], "called", "partly inferred. 2 of 3 positions"),
    (["called", "restored_hom_ref"], "ambiguous", "partly inferred. 1 of 2 positions"),
    (["restored_hom_ref", "restored_hom_ref"], "called", ": inferred. 2 of 2 positions"),
    (["called", "called"], "called", None),
    (["called", "no_call"], "called", None),    # not read is not assumed: its own line says "no data"
    (["restored_hom_ref"], "no_match", None),
])
def test_the_question_about_a_gene_result_says_it_is_partly_inferred(evidence, status, said) -> None:
    """The page marks such a result *partly inferred*; the question to an assistant said it only position by position."""
    gene = {"gene": "CYP2C19", "status": status, "phenotype": "Switches clopidogrel on less",
            "readings": [{"phenotype": "Switches clopidogrel on less", "conclusions": ["It is so."]}],
            "sites": [{"rsid": f"rs{i}", "chrom": "10", "start": i, "ref": "G", "observed": ["G", "G"], "evidence": e}
                      for i, e in enumerate(evidence, 1)]}
    prompt = report_logic._build_phenotype_ai_prompt("Drug response", gene)
    assert ("How sure the reading is" in prompt) is (said is not None)
    if said:
        assert said in prompt
        assert prompt.index("Result:") < prompt.index("How sure the reading is") < prompt.index("Positions read")


def test_a_findings_conditions_are_grouped_by_the_copies_each_needs_with_how_common_each_is() -> None:
    """The TTN change is listed for a heart disease one copy can cause and for a muscle disease that needs two."""
    names = "Dilated cardiomyopathy 1G|Autosomal recessive limb-girdle muscular dystrophy type 2J|TTN-related disorder|See cases"
    v = _build_variant(_summary_row("rs1", "TTN", ["C", "T"], clin_sig="pathogenic", clinvar=True, phenotype=names,
                                    conclusion=f"ClinVar: pathogenic (2★) — {names} | genotype: heterozygous (one copy)"), {})
    assert not v["carrier"]
    report_logic.apply_risk_order([v], True, "demo")
    assert v["higher_risk"]
    html = _render(other_modules=[_module_data([v])])
    table = html.split('<table class="condition-table">', 1)[1].split("</table>")[0]
    order = ["One copy can be enough", "Higher risk", "Dilated cardiomyopathy 1G", "Two copies needed", "Carrier: matters for children", "type 2J", "Other terms in ClinVar", "TTN-related disorder"]
    assert [table.index(text) for text in order] == sorted(table.index(text) for text in order)
    # The figure is Orphanet's for a disease it names otherwise, which one tap shows; the unknown ones say so.
    assert "in 1,000,000 have it now</summary>Counted for" in table and table.count(">No estimate in this report<") == 2
    assert "See cases" not in table and html.count("orphadata.com") == 1
    # The row's own label names the condition it is about, never the one that needs two copies.
    finding = html.split('<td class="finding-cell"', 1)[1].split("</td>")[0]
    assert "Higher risk</span> Dilated cardiomyopathy 1G<br>" in finding and "Other terms in ClinVar are in the details" in finding
    assert "recessive" not in finding and "TTN-related" not in finding
    # The grouped list says it all: no "Direction: Risk" and no sentence on both patterns beside it.
    details = html.split('<table class="condition-table">', 1)[1].split('<td class="finding-cell"')[0]
    assert "<th>Direction</th>" not in details and "<th>Inheritance</th>" not in details


@pytest.mark.parametrize(("gene", "names", "common", "inherited"), [
    ("TTN", "Dilated cardiomyopathy 1G|Autosomal recessive limb-girdle muscular dystrophy type 2J", True, True),
    ("TTN", "Dilated cardiomyopathy 1G", False, True),    # no figure for it, but its inheritance is known
    ("TTN", "TTN-related disorder", False, False),       # nothing known of it: neither source is named
], ids=["figure-and-mode", "mode-only", "neither"])
def test_a_clinvar_table_names_only_the_sources_of_what_it_shows(gene, names, common, inherited) -> None:
    v = _build_variant(_summary_row("rs1", gene, ["C", "T"], clin_sig="pathogenic", clinvar=True, phenotype=names,
                                    conclusion=f"ClinVar: pathogenic (2★) — {names} | genotype: heterozygous (one copy)"), {})
    html = _render(other_modules=[_module_data([v])])
    assert ("How common each condition is:" in html) is common and ("orphadata.com" in html) is common
    assert ("How it is inherited:" in html) is inherited


def test_a_finding_of_one_group_keeps_its_whole_wording_and_its_direction() -> None:
    names = "Dilated cardiomyopathy 1G"
    v = _build_variant(_summary_row("rs1", "TTN", ["C", "T"], clin_sig="pathogenic", clinvar=True, phenotype=names,
                                    direction="risk", conclusion="x"), {})
    report_logic.apply_risk_order([v], True, "demo")
    html = _render(other_modules=[_module_data([v])])
    finding = html.split('<td class="finding-cell"', 1)[1].split("</td>")[0]
    assert names in finding and "Other terms" not in finding and "<th>Direction</th>" in html


def test_a_condition_one_copy_can_cause_keeps_the_finding_from_being_a_carrier_result() -> None:
    from just_dna_pipelines.annotation import condition_facts
    facts = condition_facts.condition_facts("TTN", ["Dilated cardiomyopathy 1G"])
    assert [f.mode for f in facts] == ["dominant"]
    assert report_logic.finding_inheritance(["Dilated cardiomyopathy 1G", "Autosomal recessive TTN disease"], "TTN") != "recessive"


def test_another_species_gene_of_the_same_name_gets_a_plain_list() -> None:
    env = report_logic.report_environment(human_links=False)
    assert env.filters["condition_groups"](["Dilated cardiomyopathy 1G"], "TTN") == []


@pytest.mark.parametrize("parts", [
    None,                                                                                             # built from the readings
    {"lead": ["Slow."], "own": ["One.", "Two."], "tail": [], "own_for": ["*1/*4", "*17/*4"], "fits": 2},   # two pairs fit
])
def test_a_called_gene_s_question_says_whose_file_it_is(parts: dict | None) -> None:
    """The list naming each text's pair took over the word for whose file it is: "read from [] DNA file" (2026-12-29)."""
    gene = {"gene": "CYP2C19", "status": "called", "phenotype": "Slow",
            "readings": [{"phenotype": "Slow", "conclusions": ["One."], "diplotypes": ["*1/*4"]}], "sites": []}
    prompt = report_logic._build_phenotype_ai_prompt("Medicines", gene | ({"conclusion_parts": parts} if parts else {}))
    assert "Positions read from my DNA file:" in prompt
    assert ("If the gene versions are *17/*4: Two." in prompt) == bool(parts)


def test_each_cell_of_the_glance_table_names_its_person_and_the_others_are_counted() -> None:
    """On a phone a finding is a card with a line per person: the line needs the name, and whoever has no such result is
    counted in one line (the model reviewer, 2027-01-02: two fixed columns left a sliver of the first person)."""
    module = _summary_module("pathogenic", [_summary_row("rs1", "SURE", ["C", "T"], clin_sig="pathogenic", clinvar=True,
                                                         weight=-1.0, phenotype="Condition", conclusion="ClinVar: pathogenic (2★)")])
    module["risk_rows"] = report_logic.apply_risk_order(module["variants"], True, "pathogenic")
    has = report_logic.build_opening_summary(None, [module], [], [], {}, {})
    none = {**has, "clinvar": []}
    people = ["Anna", "Ben", "Cleo"]

    def cells(*summaries: dict) -> tuple[list[tuple[str, bool]], list[str]]:
        listed = [{"label": n, "s": s} for n, s in zip(people, summaries)]
        found = glance_findings(listed)
        html = _render(other_modules=[module, _module_data([])], comparison_overview={"sections": [], "people": []},
                       opening_summaries=listed, glance_findings=found, glance_table=glance_table(found))
        row = html.split('<tbody data-kind="variants">')[1].split("</tbody>")[0]
        return ([(name, "gt-empty" in css) for name, css in re.findall(r'<td data-label="([^"]*)" class="(gt-person[^"]*)"', row)],
                re.findall(r'<td class="gt-others">([^<]*)</td>', row))

    assert cells(has, none, none) == ([("Anna", False), ("Ben", True), ("Cleo", True)], ["None from the other 2 files"])
    assert cells(has, has, none)[1] == ["None from the other file"]
    assert cells(has, has, has) == ([(n, False) for n in people], [])
