"""Whether a row's variant goes with a nearby gene's activity, as GTEx v8 measured it (RM19)."""

import json
import re
from pathlib import Path

import polars as pl
import pytest
from just_dna_enricher.gtex_eqtl import lookup_eqtl
from just_dna_enricher.locations import GTEX_EQTL_TISSUES, default_gtex_eqtl_cache_dir, resolve_gtex_eqtl_reference

from just_dna_pipelines.annotation.report_logic import _build_variant, report_environment
from just_dna_pipelines.annotation.variant_expression import (
    GTEX_NOTICE,
    TISSUE_WORDS,
    apply_variant_expression,
    eqtls_at,
    expression_view,
)

# chr1:100 C>T: tested, linked. chr1:200 G>A: tested, no link. chr1:5,000,000 A>G: listed, no gene within reach.
# chr1:300 CA>C: a deletion, linked. chr1:400 is not on the list.
GENE1, GENE2 = "ENSG00000000001", "ENSG00000000002"


@pytest.fixture
def cache(tmp_path: Path) -> Path:
    data = tmp_path / "gtex" / "data"
    data.mkdir(parents=True)
    sites = [("1", 100, "C", "T"), ("1", 200, "G", "A"), ("1", 300, "CA", "C"), ("1", 5_000_000, "A", "G")]
    pl.DataFrame(sites, orient="row", schema=["chrom", "start", "ref", "alt"]).write_parquet(data / "tested_variants.parquet")
    pl.DataFrame([(f"{GENE1}.3", "Liver", "1", 1000), (f"{GENE1}.3", "Whole_Blood", "1", 1000), (f"{GENE1}.3", "Lung", "1", 1000),
                  (f"{GENE2}.1", "Liver", "1", 900_000)], orient="row",
                 schema=["gene_id", "tissue", "chrom", "tss"]).write_parquet(data / "tested_genes.parquet")
    pl.DataFrame([("1", 100, "C", "T", f"{GENE1}.3", "ALPHA", "Liver", 0.5, 0.1, 1e-9),
                  ("1", 100, "C", "T", f"{GENE1}.3", "ALPHA", "Whole_Blood", -0.2, 0.1, 1e-6),
                  ("1", 100, "C", "T", f"{GENE2}.1", "BETA", "Liver", 0.3, 0.1, 1e-7),
                  ("1", 300, "CA", "C", f"{GENE1}.3", "ALPHA", "Lung", 0.4, 0.1, 1e-8)], orient="row",
                 schema=["chrom", "start", "ref", "alt", "gene_id", "gene_symbol", "tissue", "slope", "slope_se", "pval_nominal"]
                 ).write_parquet(data / "significant.parquet")
    (tmp_path / "gtex" / "LICENSE.txt").write_text("notice", encoding="utf-8")
    (tmp_path / "gtex" / "release.json").write_text(json.dumps({
        "builder_version": "0.14.2", "built_at": "2026-12-24T00:00:00+00:00", "dataset": "gtex_v8", "genome_build": "GRCh38",
        "source_release": "v8",
        "row_counts": {"significant.parquet": 4, "tested_genes.parquet": 4, "tested_variants.parquet": 4}}), encoding="utf-8")
    assert resolve_gtex_eqtl_reference(tmp_path / "gtex", load_dotenv_file=False) is not None
    return tmp_path / "gtex"


def _same_as_the_enricher(cache: Path, locus: tuple[str, int, str, str], answer: dict) -> None:
    theirs = lookup_eqtl(cache, chrom=locus[0], start=locus[1], ref=locus[2], alt=locus[3])
    assert (answer["state"], answer["effect_allele"], sum(answer["tested"].values())) == (
        theirs.state, theirs.effect_allele, theirs.tested_pairs), locus
    assert sorted((e["gene_id"], e["tissue"], e["slope"]) for e in answer["effects"]) == sorted(
        (e.gene_id.split(".")[0], e.tissue, e.slope) for e in theirs.significant), locus


def test_one_pass_over_a_table_gives_the_enrichers_own_answers(cache: Path) -> None:
    states = {
        ("chr1", 100, "C", "T"): "significant",
        ("1", 100, "T", "C"): "significant",      # a substitution written the other way round is the same variant
        ("1", 100, "C", "G"): "untested",         # another letter at a listed position is not
        ("1", 200, "G", "A"): "tested_null",
        ("1", 300, "CA", "C"): "significant",
        ("1", 300, "C", "CA"): "untested",        # the mirrored event of a deletion is another variant
        ("1", 5_000_000, "A", "G"): "untested",   # on the list, but no tested gene within reach
        ("1", 400, "A", "G"): "untested",
    }
    found = eqtls_at(list(states), cache)
    assert {locus: a["state"] for locus, a in found.items()} == states
    for locus, answer in found.items():
        _same_as_the_enricher(cache, locus, answer)


def test_an_allele_that_is_no_placed_allele_is_not_asked(cache: Path) -> None:
    assert eqtls_at([("1", 100, "C", "<DEL>"), ("1", 100, "", "T"), ("1", 100, "C", "C")], cache) == {}


@pytest.mark.parametrize("damage", ["absent", "short", "no_release"])
def test_a_snapshot_that_cannot_be_read_says_nothing_never_untested(cache: Path, damage: str, tmp_path: Path) -> None:
    if damage == "short":  # a parquet cut short still has a footer: only the row count tells
        path = cache / "data" / "significant.parquet"
        pl.read_parquet(path).head(1).write_parquet(path)
    elif damage == "no_release":
        (cache / "release.json").unlink()
    assert eqtls_at([("1", 100, "C", "T")], tmp_path / "nowhere" if damage == "absent" else cache) == {}


def _words(cache: Path, locus: tuple[str, int, str, str], **row: object) -> str:
    return " ".join(expression_view(eqtls_at([locus], cache)[locus], **row)["sentences"])


def test_the_direction_is_said_for_the_rows_own_letter(cache: Path) -> None:
    at = ("1", 100, "C", "T")
    for_t = _words(cache, at, gene="ALPHA", effect_allele="T")
    assert "With each copy of T, the ALPHA gene was more active in 1 tissue (liver) and less active in 1 tissue (blood)." in for_t
    # The study counted the other letter: every direction turns round with it.
    for_c = _words(cache, at, gene="ALPHA", effect_allele="C")
    assert "With each copy of C, the ALPHA gene was more active in 1 tissue (blood) and less active in 1 tissue (liver)." in for_c
    # Mirror letters: which letter the study counted is not known, so GTEx's own is named.
    assert _words(cache, at, gene="ALPHA", effect_allele="C", strand_unconfirmed=True) == for_t
    assert "BETA (1 tissue)" in for_t and "not proof of a cause" in for_t


def test_no_link_and_not_tested_are_never_the_same_words(cache: Path) -> None:
    null = _words(cache, ("1", 200, "G", "A"), gene="ALPHA", gene_id=GENE1)
    assert null == "No link was found with the activity of any of the 2 nearby genes tested."
    untested = _words(cache, ("1", 400, "A", "G"), gene="ALPHA")
    assert "did not test this variant" in untested and "No link" not in untested
    # The module's gene has no link while a neighbour does, was not tested at all, or cannot be placed.
    at = ("1", 300, "CA", "C")
    assert _words(cache, at, gene="BETA", gene_id=GENE2).startswith(
        "No link was found with the activity of the BETA gene, tested in 1 tissue. It does go with the activity of ALPHA (1 tissue).")
    assert _words(cache, at, gene="GAMMA", gene_id="ENSG00000000009").startswith("The GAMMA gene was not tested with this variant.")
    assert _words(cache, at, gene="GAMMA").startswith("GTEx lists no link with the activity of the GAMMA gene.")


def test_a_gene_gtex_knows_by_an_older_name_is_found_by_its_id(cache: Path) -> None:
    rows = [{"chrom": "1", "start": 100, "ref": "C", "alt": "T", "effect_allele": "T", "gene": "NEWNAME",
             "biology": {"gene": "NEWNAME", "gene_id": GENE1}},
            {"chrom": "1", "start": 100, "ref": "C", "alt": "G/T", "effect_allele": "", "gene": "ALPHA"}]
    assert apply_variant_expression(rows, cache) == 1  # two alternate letters and none named by the study: no guess
    assert "the ALPHA gene was more active" in rows[0]["expression"]["sentences"][0] and rows[1]["expression"] is None


def test_every_tissue_of_the_lane_has_plain_words() -> None:
    assert set(TISSUE_WORDS) == GTEX_EQTL_TISSUES and len(set(TISSUE_WORDS.values())) == len(GTEX_EQTL_TISSUES)


@pytest.mark.parametrize("shown", [True, False])
def test_the_page_shows_the_row_and_gtexs_notice_together(cache: Path, shown: bool) -> None:
    row = _build_variant({"rsid": "rs1", "gene": "ALPHA", "genotype": ["C", "T"], "module": "m", "weight": 0.0, "effect_allele": "T",
                          "state": "significant", "chrom": "1", "start": 100, "ref": "C", "alts": ["T"]}, {})
    if shown:
        assert apply_variant_expression([row], cache) == 1
    module = {"module_name": "m", "display_name": "M", "variants": [row],
              "summary": {"total_variants": 1, "directional": False, "weighted": False, "total_positive": 0,
                          "total_negative": 0, "total_weight": 0.0, "total_restored": 0}}
    html = report_environment().get_template("longevity_report.html.j2").render(
        report_title="T", user_name="u", sample_name="s", preview_row_limit=50, other_modules=[module], expression_shown=shown)
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))
    assert ("the ALPHA gene was more active in 1 tissue (liver)" in text) is shown
    assert (GTEX_NOTICE in text) is shown


_REAL = default_gtex_eqtl_cache_dir(load_dotenv_file=False)


@pytest.mark.skipif(resolve_gtex_eqtl_reference(_REAL, load_dotenv_file=False) is None, reason="no GTEx snapshot on this machine")
def test_the_real_snapshot_agrees_with_the_enrichers_reader() -> None:
    loci = [("22", 43945024, "C", "T"), ("9", 22125504, "G", "C"), ("1", 109274968, "G", "T"), ("1", 109274968, "T", "G")]
    found = eqtls_at(loci)
    assert set(found) == set(loci)
    for locus, answer in found.items():
        _same_as_the_enricher(_REAL, locus, answer)
